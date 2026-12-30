"""Dropping the databases of the deleted sites, and the accounts that belong only to them.

It takes the database administrator's name and password, like ``bench drop-site``. They stay in memory: they are never part of
a command, a file or a message.
"""

import pymysql

SYSTEM_ACCOUNTS = {"", "root", "mysql", "mariadb.sys", "mysql.sys", "mysql.session", "mysql.infoschema"}
NEEDED_RIGHTS = {"SELECT", "DROP", "CREATE USER", "PROCESS"}
RIGHTS_TO_DISCONNECT = {"SUPER", "CONNECTION ADMIN", "CONNECTION_ADMIN"}
LOCK_WAIT_TIMEOUT, NO_SUCH_THREAD = 1205, 1094
SECONDS_PER_TRY, TRIES = 5, 24


class DatabaseError(Exception):
	pass


class Server:
	"""One database server, with the administrator's rights."""

	def __init__(self, database, login, password):
		self.place = place(database)
		self.login = login
		where = (
			{"unix_socket": database["socket"]}
			if database["socket"]
			else {"host": database["host"], "port": database["port"]}
		)
		ssl = {key: value for key, value in (database["ssl"] or {}).items() if value is not None} or None
		try:
			self.connection = pymysql.connect(
				**where,
				user=login,
				password=password.encode(),  # PyMySQL itself can only send Latin letters
				ssl=ssl,
				charset="utf8mb4",
				connect_timeout=10,
				autocommit=True,
			)
		except pymysql.MySQLError as error:
			raise DatabaseError(f"{self.place}: {_message(error)}") from None

	def close(self):
		self.connection.close()

	def sql(self, query, values=None):
		self.connection.ping(reconnect=True)  # the server may close it while files are being deleted
		with self.connection.cursor() as cursor:
			cursor.execute(query, values)
			return cursor.fetchall()

	# --- Before anything is deleted ---

	def check(self, names):
		"""Raise unless this account may drop databases and accounts, each of these databases is one that Frappe made, and no
		other computer uses one of them."""
		try:
			self._check(names)
		except pymysql.MySQLError as error:
			raise DatabaseError(f"{self.place}: {_message(error)}") from None

	def _check(self, names):
		user, host = self.sql("select current_user()")[0][0].rsplit("@", 1)
		rows = self.sql(
			"select privilege_type from information_schema.user_privileges where grantee = %s",
			[f"'{user}'@'{host}'"],
		)
		rights = {row[0] for row in rows}
		if not rights >= NEEDED_RIGHTS or not rights & RIGHTS_TO_DISCONNECT:
			raise DatabaseError(f"{self.place}: this account is not a database administrator")
		for name in names:
			if self.exists(name) and not self._is_frappe(name):
				raise DatabaseError(f"{self.place}: {name} holds other tables than those of a Frappe site")
			if elsewhere := self._used_from_elsewhere(name):
				raise DatabaseError(
					f"{self.place}: {name} is in use from another computer: {', '.join(elsewhere)}"
				)

	def _used_from_elsewhere(self, name):
		"""A site that was copied to another server and still has its database here would lose it."""
		rows = self.sql("select id, host, db from information_schema.processlist")
		own = self.connection.thread_id()
		here = {_computer(host) for number, host, _db in rows if number == own}
		return sorted({_computer(host) for _number, host, database in rows if database == name} - here)

	def exists(self, name):
		return bool(self.sql("select 1 from information_schema.schemata where schema_name = %s", [name]))

	def _is_frappe(self, name):
		"""It has Frappe's own tables, or none at all because creating or dropping the site stopped halfway."""
		tables = {
			row[0]
			for row in self.sql(
				"select table_name from information_schema.tables where table_schema = %s", [name]
			)
		}
		return not tables or {"tabDocType", "__Auth"} <= tables

	# --- Dropping ---

	def drop(self, name, user, gone):
		"""Drop a site's database and its account. Returns False if an account with this name stays.

		The web server and the workers may still have it open, and then MariaDB waits for them without an end. So the account
		is locked, their connections are closed, and only then the database goes. If that fails the account works again.

		:param gone: the databases this run already dropped. An account that can use any other one stays, so sites that share
			an account keep it until the last of them goes.
		"""
		try:
			accounts = self.own_accounts(user, {*gone, name})
			try:
				for account in accounts:
					self.sql(f"alter user {account} account lock")
				self._drop_database(name, user if accounts else None)
			except BaseException:
				self._unlock(accounts)
				raise
		except pymysql.MySQLError as error:
			raise DatabaseError(f"{self.place}: {name}: {_message(error)}") from None
		# The database is gone. Whatever happens to the account can't change that.
		try:
			for account in accounts:
				self.sql(f"drop user if exists {account}")
			return bool(accounts) or not self._accounts(user)
		except pymysql.MySQLError:
			return False

	def _unlock(self, accounts):
		for account in accounts:
			try:
				self.sql(f"alter user {account} account unlock")
			except pymysql.MySQLError as error:
				raise DatabaseError(
					f"{self.place}: {_message(error)}. The site can't be opened before this statement runs on the "
					f"database server: ALTER USER {account} ACCOUNT UNLOCK"
				) from None

	def _drop_database(self, name, user):
		for _attempt in range(TRIES):
			self._disconnect(name, user)
			self.sql(f"set session lock_wait_timeout = {SECONDS_PER_TRY}")
			try:
				self.sql(f"drop database if exists {_quoted(name)}")
				return
			except pymysql.MySQLError as error:
				if error.args[0] == LOCK_WAIT_TIMEOUT:
					continue
				if self.exists(name):  # otherwise only the answer was lost
					raise
				return
		raise DatabaseError(f"{self.place}: {name} is still in use")

	def _disconnect(self, name, user):
		own = self.connection.thread_id()
		rows = self.sql(
			"select id from information_schema.processlist where id != %s and (db = %s or user = %s)",
			[own, name, user],
		)
		for (number,) in rows:
			try:
				self.sql(f"kill {int(number)}")
			except pymysql.MySQLError as error:
				if error.args[0] != NO_SUCH_THREAD:
					raise

	def own_accounts(self, user, databases):
		"""The accounts with this name, ready for a statement; none if one of them has more than these databases."""
		if user.lower() in SYSTEM_ACCOUNTS or user == self.login:
			return []
		hosts = self._accounts(user)
		for host in hosts:
			grantee = f"'{user}'@'{host}'"
			everywhere = self.sql(
				"select 1 from information_schema.user_privileges where grantee = %s and privilege_type != 'USAGE'",
				[grantee],
			)
			reach = self.sql("select db from mysql.db where user = %s and host = %s", [user, host])
			if everywhere or any(row[0].replace("\\", "") not in databases for row in reach):
				return []
		return [f"{self.connection.escape(user)}@{self.connection.escape(host)}" for host in hosts]

	def _accounts(self, user):
		return [row[0] for row in self.sql("select host from mysql.user where user = %s", [user])]


def place(database):
	"""The server as people name it; the same text for every site that uses it."""
	return database["socket"] or f"{database['host']}:{database['port']}"


def _computer(host):
	"""The other end of a connection without its port. MariaDB names this computer in more than one way."""
	name = host.rsplit(":", 1)[0]
	return "localhost" if name in ("127.0.0.1", "::1") else name


def _quoted(name):
	return "`" + name.replace("`", "``") + "`"


def _message(error):
	"""What the server said. PyMySQL's own errors hold no password."""
	return str(error.args[1]) if len(error.args) > 1 else type(error).__name__
