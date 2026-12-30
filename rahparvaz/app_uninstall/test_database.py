"""Which statements reach the database server, and in which order. The connection is replaced.

Run without a site: ``env/bin/python -m unittest rahparvaz.app_uninstall.test_database``.
"""

import re
import unittest
from unittest.mock import patch

import pymysql

from rahparvaz.app_uninstall.database import DatabaseError, Server

PLACE = {"host": "db", "port": 3306, "socket": None, "ssl": None}
ADMIN_RIGHTS = ["SELECT", "DROP", "CREATE USER", "PROCESS", "SUPER"]


class FakeConnection:
	"""A server with these accounts and databases, that keeps every changing statement."""

	def __init__(self):
		self.databases = {
			"_one": {"tabDocType", "__Auth"},
			"_other": {"tabDocType", "__Auth"},
			"shop": {"orders"},
		}
		self.accounts = {"_one": {"localhost": ["\\_one"], "%": ["_one"]}}
		self.rights = {"'root'@'localhost'": ADMIN_RIGHTS}
		self.open = {"_one": [7, 8]}
		self.connections = [(1, "bench:5000", None), (2, "bench:5001", "_one"), (3, "bench:5002", "_other")]
		self.done, self.refusals, self.broken = [], 0, None

	def thread_id(self):
		return 1

	def ping(self, reconnect):
		pass

	def close(self):
		pass

	def escape(self, text):
		return "'" + text.replace("'", "\\'") + "'"

	def cursor(self):
		return FakeCursor(self)

	def answer(self, query, values):
		if "current_user()" in query:
			return [("root@localhost",)]
		if "privilege_type from" in query:
			return [(right,) for right in self.rights.get(values[0], [])]
		if "privilege_type != 'USAGE'" in query:
			return [(1,) for right in self.rights.get(values[0], []) if right != "USAGE"]
		if "schemata" in query:
			return [(1,)] if values[0] in self.databases else []
		if "information_schema.tables" in query:
			return [(table,) for table in self.databases[values[0]]]
		if "mysql.db" in query:
			return [(name,) for name in self.accounts[values[0]][values[1]]]
		if "mysql.user" in query:
			return [(host,) for host in self.accounts.get(values[0], {})]
		if "id, host, db" in query:
			return self.connections
		if "processlist" in query:
			return [(number,) for number in self.open.pop(values[1], [])]
		self.done.append(query)
		if self.broken and query.startswith(self.broken):
			raise pymysql.OperationalError(2013, "Lost connection")
		if query.startswith("drop database"):
			if self.refusals:
				self.refusals -= 1
				raise pymysql.OperationalError(1205, "Lock wait timeout exceeded")
			self.databases.pop(re.search("`(.*)`", query)[1], None)
		return []


class FakeCursor:
	def __init__(self, connection):
		self.connection, self.rows = connection, []

	def __enter__(self):
		return self

	def __exit__(self, *_error):
		pass

	def execute(self, query, values):
		self.rows = self.connection.answer(query, values)

	def fetchall(self):
		return self.rows


class DatabaseCase(unittest.TestCase):
	def setUp(self):
		self.fake = FakeConnection()
		for target, name, value in ((pymysql, "connect", lambda **options: self.fake),):
			patcher = patch.object(target, name, value)
			patcher.start()
			self.addCleanup(patcher.stop)
		self.server = Server(PLACE, "root", "secret")

	def test_the_account_is_locked_and_disconnected_before_the_database_goes(self):
		self.assertTrue(self.server.drop("_one", "_one", set()))
		done = [query for query in self.fake.done if not query.startswith("set session")]
		self.assertEqual(
			done,
			[
				"alter user '_one'@'localhost' account lock",
				"alter user '_one'@'%' account lock",
				"kill 7",
				"kill 8",
				"drop database if exists `_one`",
				"drop user if exists '_one'@'localhost'",
				"drop user if exists '_one'@'%'",
			],
		)
		self.assertEqual(set(self.fake.databases), {"_other", "shop"})

	def test_a_database_in_use_is_tried_again(self):
		self.fake.refusals = 3
		self.server.drop("_one", "_one", set())
		self.assertNotIn("_one", self.fake.databases)

	def test_when_it_cannot_be_dropped_the_site_keeps_its_account(self):
		self.fake.refusals = 1000
		with self.assertRaisesRegex(DatabaseError, "_one is still in use"):
			self.server.drop("_one", "_one", set())
		self.assertEqual(
			[query for query in self.fake.done if "lock" in query and "user" in query][-2:],
			["alter user '_one'@'localhost' account unlock", "alter user '_one'@'%' account unlock"],
		)
		self.assertFalse([query for query in self.fake.done if query.startswith("drop user")])

	def test_an_account_that_reaches_more_than_these_databases_stays(self):
		cases = {
			"another database": lambda: self.fake.accounts["_one"].update({"%": ["_one", "_other"]}),
			"every database": lambda: self.fake.rights.update({"'_one'@'%'": ["SELECT"]}),
		}
		for name, change in cases.items():
			with self.subTest(name):
				self.fake.done.clear()
				change()
				self.assertFalse(self.server.drop("_one", "_one", set()))
				self.assertFalse([query for query in self.fake.done if " user " in query])

	def test_the_administrators_own_account_never_goes(self):
		self.fake.accounts.update(root={"localhost": []}, dba={"%": []})
		self.assertEqual(self.server.own_accounts("root", {"_one"}), [])
		self.assertEqual(Server(PLACE, "dba", "secret").own_accounts("dba", {"_one"}), [])

	def test_sites_that_share_an_account_keep_it_until_the_last_one(self):
		self.fake.accounts["_one"] = {"%": ["_one", "_other"]}
		self.assertFalse(self.server.drop("_one", "_one", set()))
		self.assertFalse([query for query in self.fake.done if " user " in query])
		self.assertTrue(self.server.drop("_other", "_one", {"_one"}))
		self.assertIn("drop user if exists '_one'@'%'", self.fake.done)

	def test_a_database_that_another_computer_uses_is_refused(self):
		self.server.check(["_one"])
		self.fake.connections.append((9, "new-server:5000", "_one"))
		with self.assertRaisesRegex(DatabaseError, "_one is in use from another computer: new-server"):
			self.server.check(["_one"])

	def test_an_account_that_stays_does_not_undo_that_the_database_is_gone(self):
		self.fake.broken = "drop user"
		self.assertFalse(self.server.drop("_one", "_one", set()))
		self.assertNotIn("_one", self.fake.databases)

	def test_a_lock_that_can_not_be_taken_back_says_how_to(self):
		self.fake.refusals, self.fake.broken = 1000, "alter user '_one'@'localhost' account unlock"
		with self.assertRaisesRegex(DatabaseError, "ALTER USER '_one'@'localhost' ACCOUNT UNLOCK"):
			self.server.drop("_one", "_one", set())

	def test_a_lost_connection_is_an_ordinary_failure(self):
		self.fake.broken = "alter user"
		with self.assertRaisesRegex(DatabaseError, "Lost connection"):
			self.server.drop("_one", "_one", set())
		self.assertIn("_one", self.fake.databases)

	def test_a_database_of_something_else_is_refused(self):
		self.server.check(["_one", "missing"])
		with self.assertRaisesRegex(DatabaseError, "shop holds other tables"):
			self.server.check(["_one", "shop"])

	def test_an_ordinary_account_is_refused(self):
		self.fake.rights = {"'root'@'localhost'": ["USAGE"]}
		with self.assertRaisesRegex(DatabaseError, "not a database administrator"):
			self.server.check(["_one"])

	def test_an_error_never_holds_the_password(self):
		def refuse(**options):
			raise pymysql.OperationalError(
				1045, "Access denied for user 'root'@'localhost' (using password: YES)"
			)

		with patch.object(pymysql, "connect", refuse), self.assertRaises(DatabaseError) as caught:
			Server(PLACE, "root", "the secret itself")
		self.assertNotIn("the secret itself", str(caught.exception))
		self.assertIsNone(caught.exception.__cause__)


if __name__ == "__main__":
	unittest.main()
