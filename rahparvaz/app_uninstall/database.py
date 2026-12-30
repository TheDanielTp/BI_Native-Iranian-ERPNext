"""Dropping the databases of the deleted sites, and the accounts that belong only to them.

It takes the database administrator's name and password, like ``bench drop-site``. They stay in memory: they are never part of
a command, a file or a message.
"""

import time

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
				password=password,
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
		"""Raise unless this account may drop databases and accounts, and each of these databases is one that Frappe made."""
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

	def drop(self, name, user, doomed):
		"""Drop a site's database and its account.

		The web server and the workers may still have it open, and then MariaDB waits for them without an end. So the account
		is locked, their connections are closed, and only then the database goes. If that fails the account works again.

		:param doomed: the names of all the databases this run deletes. An account that can use another one stays.
		"""
		accounts = self.own_accounts(user, doomed)
		for account in accounts:
			self.sql(f"alter user {account} account lock")
		try:
			self._drop_database(name, user if accounts else None)
		except BaseException:
			for account in accounts:
				self.sql(f"alter user {account} account unlock")
			raise
		for account in accounts:
			self.sql(f"drop user if exists {account}")
		return bool(accounts) or not self._accounts(user)

	def _drop_database(self, name, user):
		for _attempt in range(TRIES):
			self._disconnect(name, user)
			self.sql(f"set session lock_wait_timeout = {SECONDS_PER_TRY}")
			try:
				self.sql(f"drop database if exists {_quoted(name)}")
			except pymysql.MySQLError as error:
				if error.args[0] != LOCK_WAIT_TIMEOUT:
					raise DatabaseError(f"{self.place}: {name}: {_message(error)}") from None
				continue
			if not self.exists(name):
				return
			time.sleep(1)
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
					raise DatabaseError(f"{self.place}: {_message(error)}") from None

	def own_accounts(self, user, doomed):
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
			if everywhere or any(row[0].replace("\\", "") not in doomed for row in reach):
				return []
		return [f"{self.connection.escape(user)}@{self.connection.escape(host)}" for host in hosts]

	def _accounts(self, user):
		return [row[0] for row in self.sql("select host from mysql.user where user = %s", [user])]


def place(database):
	"""The server as people name it; the same text for every site that uses it."""
	return database["socket"] or f"{database['host']}:{database['port']}"


def _quoted(name):
	return "`" + name.replace("`", "``") + "`"


def _message(error):
	"""What the server said. PyMySQL's own errors hold no password."""
	return str(error.args[1]) if len(error.args) > 1 else type(error).__name__
