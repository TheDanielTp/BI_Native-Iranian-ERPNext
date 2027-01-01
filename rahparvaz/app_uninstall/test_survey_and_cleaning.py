"""What the survey finds, and each change on the disk: with real files and git repositories in a temporary directory.

Run without a site: ``env/bin/python -m unittest rahparvaz.app_uninstall.test_survey_and_cleaning``.
"""

import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from rahparvaz.app_uninstall import cleaning, survey
from rahparvaz.app_uninstall.cleaning import CleaningError
from rahparvaz.app_uninstall.fake_bench import CORE, CUSTOM, OTHER, OWN, FakeBench, TemporaryBench, git
from rahparvaz.app_uninstall.policy import english


class BenchCase(unittest.TestCase):
	def setUp(self):
		self.bench = TemporaryBench()
		self.addCleanup(self.bench.remove)
		self.work = FakeBench(self.bench, self.bench.top)

	def look(self):
		return survey.look(self.bench.root)

	def blockers(self):
		return " ".join(map(english, self.look()["blockers"]))


class TestSurvey(BenchCase):
	def test_it_finds_every_site_app_and_leftover(self):
		plan = self.look()
		self.assertEqual([site["name"] for site in plan["sites"]], [OWN, OTHER])
		self.assertEqual([site["backups"] for site in plan["sites"]], [1, 1])
		self.assertEqual([row["app"] for row in plan["apps"]], CUSTOM)
		self.assertEqual({row["app"] for row in plan["kept_apps"]}, set(CORE))
		self.assertEqual(
			plan["others"],
			[
				"archived",
				"notes about our server.txt",
				"sites/currentsite.txt",
				"sites/excluded_apps.txt",
				"sites/old-dump.sql.gz",
				"sites/assets/custom_payroll",
				"sites/assets/rahparvaz",
			],
		)
		self.assertEqual(plan["settings"], ["default_site", "our_key"])
		self.assertEqual((plan["blockers"], survey.losses(plan)), ([], []))

	def test_it_never_holds_a_password(self):
		self.bench.add_site(OWN, db_password="a site secret", encryption_key="another")
		text = json.dumps(self.look())
		self.assertNotIn("secret", text)
		self.assertNotIn("another", text)

	def test_looking_changes_nothing(self):
		before = self.bench.files()
		self.look()
		self.assertEqual(self.bench.files(), before)

	def test_the_fingerprint_follows_what_is_deleted_and_not_the_number_of_backups(self):
		before = survey.fingerprint(self.look())
		self.bench.write(f"sites/{OWN}/private/backups/20260102_010101-x-database.sql.gz", "one more")
		self.assertEqual(survey.fingerprint(self.look()), before)
		self.bench.add_site("three.localhost")
		self.assertNotEqual(survey.fingerprint(self.look()), before)

	def test_code_that_exists_only_here_is_named(self):
		self.bench.write("apps/rahparvaz/new.py", "x")
		self.bench.write("apps/rahparvaz/secret.txt", "x")
		self.bench.write("apps/rahparvaz/node_modules/a.js", "x")
		git(self.bench.app("custom_payroll"), "commit", "--allow-empty", "-m", "only here")
		self.bench.write("apps/by_hand/by_hand/hooks.py", "")
		self.bench.write("apps/erpnext/erpnext/hooks.py", "edited")
		found = {row["app"]: " ".join(map(english, row["unsaved"])) for row in survey.losses(self.look())}
		self.assertIn("1 files have changes", found["rahparvaz"])
		self.assertIn("secret.txt", found["rahparvaz"])
		self.assertNotIn("node_modules", found["rahparvaz"])
		self.assertIn("1 commits are not on a remote", found["custom_payroll"])
		self.assertIn("not a git repository", found["by_hand"])
		self.assertIn("1 files have changes", found["erpnext"])

	def test_official_and_protected_apps_stay(self):
		git(
			self.bench.app("custom_payroll"),
			"remote",
			"set-url",
			"upstream",
			"https://github.com/frappe/payments",
		)
		self.bench.write("sites/common_site_config.json", json.dumps({survey.PROTECTED_KEY: ["rahparvaz"]}))
		plan = self.look()
		self.assertEqual(plan["apps"], [])
		reasons = {row["app"]: english(row["reason"]) for row in plan["kept_apps"]}
		self.assertEqual(reasons["custom_payroll"], "Official Frappe app")
		self.assertEqual(reasons["rahparvaz"], "Protected in the configuration")

	def test_worktrees_forbid_the_run(self):
		git(self.bench.app("rahparvaz"), "worktree", "add", str(self.bench.top / "elsewhere"), "-b", "work")
		self.assertIn("apps/rahparvaz has 1 linked git worktrees", self.blockers())

	def test_a_database_that_is_not_a_sites_own_forbids_the_run(self):
		for name in ("mysql", "information_schema", "", "x`; drop database y; --", "../other"):
			with self.subTest(name=name):
				self.bench.add_site(OTHER, db_name=name)
				self.assertIn(f"The site {OTHER} can't be deleted", self.blockers())

	def test_a_copied_site_that_shares_its_database_forbids_the_run(self):
		self.bench.add_site("copy.localhost", db_name="_one")
		self.assertIn("The database _one belongs to more than one site", self.blockers())

	def test_a_database_of_the_bench_next_door_forbids_the_run(self):
		config = self.bench.top / "live-bench" / "sites" / "live.localhost" / "site_config.json"
		config.parent.mkdir(parents=True)
		config.write_text('{"db_name": "_else"}')
		self.assertEqual(self.blockers(), "")
		config.write_text('{"db_name": "_two"}')
		self.assertIn("live-bench/sites/live.localhost", self.blockers())

	def test_a_configuration_made_by_a_program_forbids_the_run(self):
		self.bench.add_site(OTHER, extra_config="some.module")
		self.assertIn("extra_config", self.blockers())

	def test_another_kind_of_database_and_a_broken_configuration_forbid_the_run(self):
		self.bench.add_site(OTHER, db_type="postgres")
		self.assertIn("only MariaDB is supported", self.blockers())
		self.bench.write(f"sites/{OTHER}/site_config.json", "{")
		self.assertIn(f"The site {OTHER} can't be deleted", self.blockers())

	def test_links_out_of_the_bench(self):
		outside = self.bench.top / "outside"
		(outside / "private").mkdir(parents=True)
		(outside / "site_config.json").write_text('{"db_name": "_x"}')
		link = self.bench.root / "sites" / "linked.localhost"
		link.symlink_to(outside)
		self.assertIn("linked.localhost is a link to", self.blockers())
		link.unlink()
		(self.bench.root / "sites" / "alias.localhost").symlink_to(self.bench.root / "sites" / OWN)
		(self.bench.root / "sites" / OWN / "private" / "scans").symlink_to(outside)
		plan = self.look()
		self.assertEqual(len(plan["sites"]), 2)
		self.assertIn("sites/alias.localhost", plan["others"])
		self.assertEqual(plan["links"], [{"link": f"sites/{OWN}/private/scans", "target": str(outside)}])

	def test_a_part_of_the_bench_that_is_a_link_forbids_the_run(self):
		(self.bench.root / "logs").rename(self.bench.top / "logs")
		(self.bench.root / "logs").symlink_to(self.bench.top / "logs")
		self.assertIn("logs is not a directory of this bench", self.blockers())

	def test_backups_outside_the_bench_are_taken_only_by_the_sites_own_name(self):
		outside = self.bench.top / "backups"
		outside.mkdir()
		self.bench.add_site(OWN, backup_path=str(outside))
		mine = [
			"20260101_010101-one_localhost-database.sql.gz",
			"20260101_010101-one_localhost-private-files.tar",
			"20260101_010101-one_localhost-site_config_backup.json",
		]
		for name in [
			*mine,
			"20260101_010101-else_localhost-database.sql.gz",
			"photos.zip",
			"one_localhost.txt",
		]:
			(outside / name).write_text("x")
		self.assertEqual(self.look()["backups_outside"], sorted(str(outside / name) for name in mine))


class TestDeleting(BenchCase):
	def test_it_refuses_what_must_stay_and_what_is_elsewhere(self):
		(self.bench.root / "sites" / "door").symlink_to(self.bench.top)
		(self.bench.top / "precious").write_text("x")
		for name in (
			*(
				".",
				"..",
				"sites/..",
				"apps/x/..",
				"",
				"../precious",
				"/etc/hosts",
				"sites/../../precious",
				"sites/door/precious",
			),
			*("apps", "sites", "env", "config", "logs", "sites/assets", "sites/common_site_config.json"),
			*("apps/frappe", "apps/erpnext", "apps/hrms", "sites/./assets"),
		):
			with self.subTest(name=name), self.assertRaises(CleaningError):
				self.work.delete(name)
		self.assertTrue((self.bench.top / "precious").exists())
		self.assertTrue(self.bench.app("frappe").exists())

	def test_a_link_goes_and_its_target_stays(self):
		target = self.bench.top / "target"
		target.mkdir()
		(target / "file").write_text("x")
		(self.bench.root / "sites" / OWN / "public" / "link").symlink_to(target)
		(self.bench.root / "apps" / "linked").symlink_to(target)
		self.work.delete("apps/linked")
		self.work.delete(f"sites/{OWN}")
		self.assertTrue((target / "file").exists())
		self.assertFalse((self.bench.root / "sites" / OWN).exists())

	def test_an_app_that_is_half_deleted_is_still_recognised(self):
		with (
			patch.object(cleaning, "_delete_tree", side_effect=KeyboardInterrupt),
			self.assertRaises(KeyboardInterrupt),
		):
			self.work.delete("apps/rahparvaz")
		plan = self.look()
		self.assertEqual([row["app"] for row in plan["apps"]], ["custom_payroll"])
		[left] = [name for name in plan["others"] if name.startswith("being-deleted-rahparvaz-")]
		self.work.delete(left)
		self.assertFalse((self.bench.root / left).exists())

	def test_the_same_for_a_directory_that_can_not_be_moved(self):
		def die_in_git(path):
			if path.name == ".git":
				(path / "HEAD").unlink()
				raise KeyboardInterrupt
			cleaning.shutil.rmtree(path)

		with patch.object(cleaning.Path, "rename", side_effect=OSError("from a Docker image")):
			with patch.object(cleaning, "_delete_tree", die_in_git), self.assertRaises(KeyboardInterrupt):
				self.work.delete("apps/rahparvaz")
			self.assertTrue((self.bench.app("rahparvaz") / ".git").exists())
			self.assertIn({"app": "rahparvaz", "unsaved": []}, self.look()["apps"])
			self.work.delete("apps/rahparvaz")
		self.assertFalse(self.bench.app("rahparvaz").exists())

	def test_the_mark_never_makes_an_official_app_go(self):
		self.bench.write("apps/erpnext/.being-deleted", "")
		self.assertNotIn("erpnext", [row["app"] for row in self.look()["apps"]])

	def test_directories_that_cannot_be_emptied_are_found_before(self):
		folder = self.bench.root / "sites" / OWN / "private" / "files"
		with patch("os.access", lambda path, mode: str(path) != str(folder)):
			self.assertEqual(self.work.cannot_delete([f"sites/{OWN}", "Procfile"]), [str(folder)])

	def test_only_a_plain_file_is_deleted_outside_the_bench(self):
		folder = self.bench.top / "folder"
		folder.mkdir()
		link = self.bench.top / "link"
		link.symlink_to(self.bench.root / "Procfile")
		for path in (folder, link, self.bench.top / "missing"):
			with self.subTest(path=path), self.assertRaises(CleaningError):
				self.work.delete_backup_outside(path)
		self.assertTrue((self.bench.root / "Procfile").exists())


class TestPuttingBack(BenchCase):
	def test_edits_new_files_stashes_commits_and_branches_go(self):
		path = self.bench.app("erpnext")
		published = git(path, "rev-parse", "HEAD")
		original = (path / "erpnext" / "hooks.py").read_text()
		self.bench.write("apps/erpnext/erpnext/hooks.py", "stashed")
		git(path, "stash", "push")
		git(path, "branch", "ours")
		self.bench.write("apps/erpnext/erpnext/hooks.py", "committed")
		git(path, "commit", "-am", "ours")
		self.bench.write("apps/erpnext/erpnext/hooks.py", "edited")
		self.bench.write("apps/erpnext/ours/new.py", "new")
		self.bench.write("apps/erpnext/node_modules/kept.js", "built")
		self.work.put_back("erpnext")
		self.assertEqual(git(path, "rev-parse", "HEAD"), published)
		self.assertEqual((path / "erpnext" / "hooks.py").read_text(), original)
		self.assertEqual(git(path, "stash", "list") + git(path, "status", "--porcelain"), "")
		self.assertEqual(git(path, "branch", "--format=%(refname:short)"), "main")
		self.assertTrue((path / "node_modules" / "kept.js").exists())

	def test_without_a_known_published_version_it_says_so_and_changes_nothing(self):
		path = self.bench.app("erpnext")
		git(path, "checkout", "-b", "ours")
		git(path, "commit", "--allow-empty", "-m", "ours")
		self.bench.write("apps/erpnext/erpnext/hooks.py", "edited")
		with self.assertRaisesRegex(CleaningError, "not known here"):
			self.work.put_back("erpnext")
		self.assertEqual((path / "erpnext" / "hooks.py").read_text(), "edited")

	def test_no_hook_of_the_repository_runs(self):
		path = self.bench.app("erpnext")
		hook = path / ".git" / "hooks" / "post-checkout"
		hook.write_text(f"#!/bin/sh\ntouch {self.bench.top}/ran\n")
		hook.chmod(0o755)
		self.bench.write("apps/erpnext/erpnext/hooks.py", "edited")
		self.work.put_back("erpnext")
		self.assertFalse((self.bench.top / "ran").exists())


class TestNames(BenchCase):
	def test_lists_settings_and_built_files_forget_the_custom_apps(self):
		self.work.clean_lists(set(CORE))
		self.work.clean_settings(["default_site", "our_key"])
		self.work.clean_assets(set(CORE))
		sites = self.bench.root / "sites"
		self.assertEqual((sites / "apps.txt").read_text().split(), CORE)
		self.assertEqual(list(json.loads((sites / "apps.json").read_text())), CORE)
		self.assertEqual(
			json.loads((sites / "common_site_config.json").read_text()),
			{"webserver_port": 8000, "db_host": "db"},
		)
		self.assertEqual(len(json.loads((sites / "assets" / "assets.json").read_text())), 3)
		left = {path.stem for path in (sites / "assets" / "locale").rglob("*.mo")}
		self.assertEqual(left, set(CORE))

	def test_a_name_in_the_configuration_is_found_only_as_a_whole(self):
		self.work.clean_settings(["default_site"])
		self.bench.write("config/nginx.conf", f"server_name {OWN};\nroot /x/not-{OTHER}-really;")
		self.assertEqual(self.work.still_named_in_config([OWN, OTHER]), [("config/nginx.conf", OWN)])


class TestRedis(BenchCase):
	def test_only_the_keys_of_these_sites_and_this_bench_go(self):
		queue = str(self.bench.root).strip("/").replace("/", "-")
		gone = [
			"_one|bootinfo",
			f"rq:job:{OWN}||1",
			f"rq:results:{OWN}||1",
			f"rq:queue:{queue}:default",
			"assets_json",
			"None|app_modules",
		]
		stay = ["_another|bootinfo", "_oneX|a", "rq:job:else.localhost||1", "rq:queue:other-bench:default"]
		keys = dict.fromkeys([*gone, *stay])
		self.bench.write("sites/common_site_config.json", '{"redis_cache": "redis://cache:1"}')
		with patch.object(cleaning.redis, "from_url", lambda url, **options: FakeRedis(keys)):
			cleaning.Bench.clean_redis(self.work, [{"name": OWN, "database": {"name": "_one"}}])
		self.assertEqual(list(keys), stay)

	def test_an_error_never_shows_the_address_with_its_password(self):
		def refuse(url, **options):
			raise cleaning.redis.ConnectionError(f"no answer from {url}")

		self.bench.write("sites/common_site_config.json", '{"redis_cache": "redis://:hidden@cache:1"}')
		with patch.object(cleaning.redis, "from_url", refuse), self.assertRaises(CleaningError) as caught:
			cleaning.Bench.clean_redis(self.work, [])
		self.assertNotIn("hidden", str(caught.exception))


class FakeRedis:
	def __init__(self, keys):
		self.keys = keys

	def __enter__(self):
		return self

	def __exit__(self, *_error):
		pass

	def scan_iter(self, match, count):
		from fnmatch import fnmatchcase

		return [key for key in self.keys if fnmatchcase(key, match.replace("\\", ""))]

	def unlink(self, *keys):
		for key in keys:
			del self.keys[key]

	def save(self):
		pass


class TestPackages(BenchCase):
	def packages(self, *rows):
		"""``rows``: (name, what it requires, the app it is installed from)."""
		return [
			SimpleNamespace(
				metadata={"Name": name},
				requires=requires,
				read_text=lambda _file, app=app: json.dumps(
					{"url": f"file:///bench/apps/{app}"} if app else {}
				),
			)
			for name, requires, app in rows
		]

	def only_for(self, apps, *rows):
		with patch.object(cleaning.importlib.metadata, "distributions", lambda: self.packages(*rows)):
			return cleaning.packages_only_for(apps, cleaning.Path("/bench/apps"))

	def test_what_only_the_custom_app_needed_goes_with_it(self):
		found = self.only_for(
			["rahparvaz"],
			("frappe", ["requests>=2"], "frappe"),
			("frappe-flow", [], "frappe/flow"),
			("Rah-Parvaz-Package", ["jdatetime", "requests", "pip", 'pytest; extra == "dev"'], "rahparvaz"),
			("jdatetime", ["jalali-core"], None),
			("jalali_core", [], None),
			("requests", [], None),
			("pytest", [], None),
			("pip", [], None),
		)
		self.assertEqual(found, ["jalali-core", "jdatetime", "rah-parvaz-package"])

	def test_the_core_packages_never_go(self):
		self.assertEqual(self.only_for(["frappe"], ("frappe", [], "frappe")), [])


if __name__ == "__main__":
	unittest.main()
