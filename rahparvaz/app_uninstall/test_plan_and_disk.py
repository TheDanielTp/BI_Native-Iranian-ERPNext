"""Which apps, directories and backup copies a run may take.

Run without a site: ``env/bin/python -m unittest rahparvaz.app_uninstall.test_plan_and_disk``.
"""

import gzip
import unittest
from unittest.mock import patch

from rahparvaz.app_uninstall import disk, inventory
from rahparvaz.app_uninstall.fake_bench import CORE, SITE, TemporaryBench, git
from rahparvaz.app_uninstall.policy import CORE_APPS, build_plan, english, needed_by, note

CORE_NOTES = {app: note("Core app") for app in CORE_APPS}


def plan(installed, requires, protected=None, elsewhere=None):
	return build_plan(installed, requires, {**CORE_NOTES, **(protected or {})}, "tool", elsewhere)


class TestPlan(unittest.TestCase):
	def reasons(self, result):
		return {row["app"]: english(row["reason"]) for row in result.skipped}

	def test_core_apps_are_never_taken(self):
		result = plan([*CORE, "tool"], {"tool": ["erpnext"]})
		self.assertEqual(result.order, ["tool"])
		self.assertEqual(self.reasons(result), dict.fromkeys(CORE, "Core app"))

	def test_an_app_goes_before_the_apps_it_needs(self):
		result = plan(["frappe", "base", "middle", "top"], {"middle": ["base"], "top": ["middle"]})
		self.assertEqual(result.order, ["top", "middle", "base"])

	def test_the_tools_own_app_goes_as_late_as_it_can(self):
		self.assertEqual(plan(["tool", "other"], {}).order, ["other", "tool"])
		self.assertEqual(plan(["other", "tool"], {}).order, ["other", "tool"])
		self.assertEqual(plan(["library", "tool"], {"tool": ["library"]}).order, ["tool", "library"])

	def test_what_a_protected_app_needs_stays_too(self):
		requires = {"special": ["library"], "library": ["deep"]}
		result = plan(
			["frappe", "deep", "library", "special", "free"], requires, {"special": note("Protected")}
		)
		self.assertEqual(result.order, ["free"])
		self.assertIn("special needs it", self.reasons(result)["library"])
		self.assertIn("library needs it", self.reasons(result)["deep"])

	def test_a_circle_is_skipped_and_the_rest_is_not(self):
		result = plan(["frappe", "a", "b", "c"], {"a": ["b"], "b": ["a"]})
		self.assertEqual(result.order, ["c"])
		self.assertEqual(set(self.reasons(result)), {"frappe", "a", "b"})

	def test_an_app_of_another_site_is_reported_and_not_taken(self):
		result = plan(["frappe", "tool"], {}, elsewhere={"theirs": ["two.localhost"], "nobodys": []})
		self.assertEqual(result.order, ["tool"])
		self.assertIn("two.localhost", self.reasons(result)["theirs"])
		self.assertEqual(self.reasons(result)["nobodys"], "Not installed on this site")

	def test_nothing_is_left_to_take_the_second_time(self):
		self.assertEqual(plan(CORE, {}).order, [])

	def test_what_an_app_needs_through_others(self):
		requires = {"top": ["middle"], "middle": ["base"], "base": ["top"]}
		self.assertEqual(needed_by("top", requires), {"top", "middle", "base"})


class DiskCase(unittest.TestCase):
	def setUp(self):
		self.bench = TemporaryBench({SITE: ["frappe", "custom", "custom_more"]})
		self.addCleanup(self.bench.remove)
		self.path = self.bench.app("custom")

	def problems(self, path=None):
		return [english(problem) for problem in disk.unsaved_work(path or self.path)]


class TestProtectedApps(DiskCase):
	def protected(self, configured=None):
		with patch("rahparvaz.app_uninstall.inventory.frappe") as frappe:
			frappe.conf = {inventory.PROTECTED_KEY: configured}
			found = inventory.protected_apps(self.bench.root, ["frappe", "custom", "custom_more"])
		return {app: english(reason) for app, reason in found.items()}

	def test_core_and_configured_apps(self):
		self.assertEqual(set(self.protected()), {"frappe"})
		self.assertEqual(set(self.protected(["custom"])), {"frappe", "custom"})
		self.assertEqual(set(self.protected("custom_more")), {"frappe", "custom_more"})

	def test_an_app_from_frappes_own_organisation(self):
		git(self.path, "remote", "add", "upstream", "https://github.com/frappe/payments.git")
		self.assertEqual(self.protected()["custom"], "Official Frappe app")

	def test_only_frappes_own_organisation_is_official(self):
		for url, official in {
			"https://github.com/frappe/crm": True,
			"git@github.com:frappe/crm.git": True,
			"https://someone@github.com/frappe/crm.git": True,
			"https://github.com/frappe-fans/crm": False,
			"https://example.com/github.com/frappe/crm": False,
		}.items():
			self.assertEqual(bool(disk.OFFICIAL_REMOTE.match(url)), official, url)

	def test_an_app_whose_origin_cannot_be_read_is_protected(self):
		(self.path / ".git" / "config").write_text("[broken")
		self.assertIn("could not be checked", self.protected()["custom"])


class TestDirectory(DiskCase):
	def test_a_saved_app_would_lose_nothing(self):
		(self.path / "custom" / "__pycache__").mkdir()
		(self.path / "custom" / "__pycache__" / "hooks.pyc").write_text("made again")
		self.assertEqual(self.problems(), [])

	def test_pythons_own_files_in_an_app_without_a_gitignore_are_no_work(self):
		git(self.path, "rm", "-q", ".gitignore")
		git(self.path, "commit", "-qm", "no .gitignore")
		git(self.path, "push", "-q", "origin", "HEAD")
		(self.path / "custom" / "__pycache__").mkdir()
		(self.path / "custom" / "__pycache__" / "hooks.pyc").write_text("made again")
		self.assertEqual(self.problems(), [])
		(self.path / "custom" / "dist").mkdir()
		(self.path / "custom" / "dist" / "page.js").write_text("nobody said this is made again")
		self.assertEqual(self.problems(), ["1 files have changes that are not committed"])

	def test_an_uncommitted_change(self):
		(self.path / "custom" / "new file.py").write_text("x")
		self.assertEqual(self.problems(), ["1 files have changes that are not committed"])

	def test_a_commit_that_is_not_on_a_remote_even_on_another_branch(self):
		git(self.path, "switch", "-c", "idea")
		git(self.path, "commit", "--allow-empty", "-m", "only here")
		git(self.path, "switch", "-")
		self.assertEqual(self.problems(), ["1 commits are not on a remote"])

	def test_a_stash(self):
		(self.path / "custom" / "hooks.py").write_text("changed")
		git(self.path, "stash")
		self.assertEqual(self.problems(), ["1 stashed changes"])

	def test_a_linked_worktree_protects_both_directories(self):
		linked = self.bench.root / "linked"
		git(self.path, "worktree", "add", str(linked))
		self.assertIn("1 linked worktrees depend on it", self.problems())
		self.assertEqual(self.problems(linked), ["It is a linked worktree of another repository"])

	def test_a_repository_without_a_remote(self):
		git(self.path, "remote", "remove", "origin")
		self.assertEqual(self.problems(), ["It has no git remote, so its commits exist only here"])

	def test_an_ignored_file_that_no_build_makes(self):
		(self.path / "secret.txt").write_text("notes")
		self.assertEqual(self.problems(), ["Files that git ignores exist only here: secret.txt"])

	def test_a_directory_without_git_and_one_git_cannot_read(self):
		(self.path / ".git").rename(self.path / "was-git")
		self.assertIn("not a git repository", self.problems()[0])
		(self.path / ".git").mkdir()
		self.assertIn("could not be checked", self.problems()[0])

	def test_only_a_directory_of_this_bench_is_accepted(self):
		self.assertEqual(disk.app_directory(self.bench.root, "custom"), self.path)
		self.assertIsNone(disk.app_directory(self.bench.root, "gone"))
		for name in ("../sites", "custom/custom", ".", "..", "", "/etc", "a b"):
			with self.assertRaises(ValueError, msg=name):
				disk.app_directory(self.bench.root, name)
		(self.bench.root / "apps" / "link").symlink_to(self.bench.root / "sites")
		with self.assertRaises(ValueError):
			disk.app_directory(self.bench.root, "link")


class TestBackupCopies(DiskCase):
	def backup(self, name, *header, site=SITE):
		path = self.bench.root / "sites" / site / "private" / "backups" / name
		with gzip.open(path, "wt") as file:
			file.write("\n".join(["-- begin frappe metadata", *header, "", "CREATE TABLE `x`;"]))
		return path

	def test_only_this_apps_archived_copies(self):
		mine = [self.bench.archive("custom"), self.bench.archive("custom", "2026-08-24_1")]
		self.bench.archive("custom_more")
		self.bench.archive("custom_more", "2026-09-01")
		impostor = self.bench.archive("custom", "2026-10-01")
		(impostor / "custom" / "hooks.py").write_text('app_name = "somebody_else"\n')
		(self.bench.root / "archived" / "apps" / "custom-notes").mkdir()
		(self.bench.root / "archived" / "apps" / "custom-2026-11-01").symlink_to(self.bench.root / "sites")
		self.assertEqual(disk.archived_copies(self.bench.root, "custom"), mine)

	def test_a_partial_backup_of_only_the_apps_tables(self):
		tables = ["tabCustom Thing", "tabCustom Other"]
		mine = self.backup(
			"20261230_100000-one-partial-database.sql.gz",
			"-- Backup contains: tabCustom Thing, tabCustom Other",
		)
		self.backup(
			"20261230_100001-one-partial-database.sql.gz", "-- Backup contains: tabCustom Thing, tabUser"
		)
		self.backup("20261230_100002-one-partial-database.sql.gz", "-- Backup excludes: tabCustom Thing")
		self.backup("20261230_100003-one-database.sql.gz", "-- Backup contains: tabCustom Thing")
		self.backup("20261230_100004-one-database.sql.gz")
		self.assertEqual(disk.partial_backups(self.bench.root, SITE, tables), ([mine], []))
		self.assertEqual(disk.partial_backups(self.bench.root, SITE, []), ([], []))

	def test_a_partial_backup_that_cannot_be_read_is_reported_and_not_deleted(self):
		path = self.bench.root / "sites" / SITE / "private" / "backups" / "1-one-partial-database-enc.sql.gz"
		path.write_bytes(b"encrypted")
		self.assertEqual(disk.partial_backups(self.bench.root, SITE, ["tabCustom Thing"]), ([], [path]))


class TestUsersOf(unittest.TestCase):
	def test_an_unreadable_site_is_unknown_and_not_free(self):
		sites = {"one": ["a"], "two": ["a", "b"], "three": None}
		self.assertEqual(inventory.users_of("a", sites, but="one"), (["two"], ["three"]))
		self.assertEqual(inventory.users_of("b", sites, but="two"), ([], ["three"]))


if __name__ == "__main__":
	unittest.main()
