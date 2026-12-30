# Emptying the whole bench

The button **Delete All Sites and Custom Apps** is on the *Installed Applications* form of a site that has `rahparvaz`. It
deletes every site of the bench, every backup and every custom app, and leaves Frappe, ERPNext and HRMS as if they had just
been installed.

**It can't be undone and it makes no backup.** The books of every company on this bench are gone afterwards. If they are
still needed, put a full backup with files and the site's `encryption_key` on another computer first
(`docs/empty_old_server.md`, steps 2 to 4).

It does not update anything and does not create a new site. The report ends with the two commands for that.

## Who can start it

All of these are needed:

1. **The user Administrator, signed in with this browser.** No role is enough. API keys, bearer tokens, somebody who
   impersonates Administrator, server scripts and background jobs are refused, although Frappe calls all of them
   Administrator too.
2. **The text `DELETE EVERYTHING ON <server name>`.** After a move the old and the new server have the same site name and the
   same passwords, so the text names the machine.
3. **The uninstall password.** The temporary one from the source can only be used to set another one. Set it with *Custom App
   Uninstall Settings → Change the Uninstall Password*, or on the server with
   `bench --site SITE set-app-uninstall-password`, which also helps when it is lost.
4. **The database administrator's password**, the one `bench new-site` and `bench drop-site` ask for.

Five wrong passwords lock both checks for five minutes. The list that was shown gives a token that works once, for 15 minutes,
in the same session, and only while the bench is still as it was shown. One run at a time.

The passwords are in no file, log, command line or error report. The process that does the work reads them from a pipe. On a
page without https the dialog warns, because then others on the network could read what is typed.

## What a run does

Nothing is deleted before all of these are checked: the bench is as it was shown, every database is one of Frappe's, the
database account may drop databases and accounts, and every directory can be emptied by this user.

1. The other sites, each with its database.
2. Archives, dumps, notes and backups outside the bench.
3. The site of the page. From here on the page can't show the progress, and the run can only be stopped on the server.
4. The custom apps with their Python packages.
5. Edits in the official apps, and everything that still names a deleted site or app.
6. The logs.
7. The same look as before the run, which must now find nothing.
8. The report, the email, and `bench restart` where Supervisor or systemd manage the processes.

If a database can't be dropped the run ends there: its site still works, and the site of the page is still there to start
again. Anything else that can't be deleted is reported, and the rest goes on.

## What is deleted

- **Sites:** each directory of `sites` with a `site_config.json`, its MariaDB database, and its database account if that
  account can use no other database.
- **Backups:** those in the sites, `archived`, any other file in the bench's own directory and in `sites`, and Frappe's backups
  of these sites in a `backup_path` outside the bench (only files with the site's name in Frappe's form).
- **Custom apps:** every directory of `apps` that is not Frappe's, its Python package, the packages only it needed, and its
  names in `apps.txt`, `apps.json`, `excluded_apps.txt` and `sites/assets`.
- **Changes in the official apps:** edits, added files, stashes, local commits and local branches.
- **The rest:** all logs, keys of `common_site_config.json` that belong to a site or an app, the sites' data in Redis, and the
  sites' names in `config/nginx.conf`.

The dialog lists all of it. Code that exists only on this server, as far as git can tell, needs a tick of its own.

## What is never deleted

- `frappe`, `erpnext`, `hrms`, any app from github.com/frappe, and apps named in `custom_app_uninstall_protected_apps`
  (`site_config.json` or `common_site_config.json`).
- Databases, accounts and Redis keys of another bench, also on the same servers.
- What a link leads to. The link goes, its target is named in the report.
- Copies in another place: another computer, a cloud service, a directory outside the bench that no `backup_path` names.

## What forbids a run

The dialog says why and gives no way to start: an app with linked git worktrees (a developer's machine), a site that is a link
to a place outside the bench, a database other than MariaDB, a configuration that can't be read, or a bench whose own
directories are links.

In Docker images that contain the custom apps, the apps come back when the container is made again. The dialog says so.

## The report

It is outside the bench: `<bench>-reset-runs/<run>/report.txt` beside the bench's directory, readable only by the bench user,
with `log.jsonl` (every step with its time) and the output of each command. It names what was deleted, what failed, what is
left and what to do next. The email has the same text and goes through the site's default outgoing account, whose details are
read before the site is deleted. An account that signs in with OAuth can't be used for it.

## Stopping a run

*Stop the Run* asks for the uninstall password. The step in hand is finished, then no other begins. What is already deleted
stays deleted. When the site is gone, the same on the server:

    kill $(pgrep -o -f '[r]ahparvaz.app_uninstall.runner')

If the process dies, start again from the page: a run takes what is still there. If the page's site is already gone, look at
`log.jsonl` and finish by hand with steps 6 to 9 of `docs/empty_old_server.md`.

## Code and tests

`rahparvaz/app_uninstall/__init__.py` lists the modules. The tests need no site and touch no real bench:

    env/bin/python -m unittest rahparvaz.app_uninstall.test_survey_and_cleaning rahparvaz.app_uninstall.test_database
    env/bin/python -m unittest rahparvaz.app_uninstall.test_runner rahparvaz.app_uninstall.test_access
    node --test tests/test_custom_app_uninstall.cjs
