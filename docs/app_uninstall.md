# Uninstalling all custom apps

A System Manager can take every custom app off a site, and delete the app's directory from the bench when no other site
needs it. The button **Uninstall All Custom Apps** is on the *Installed Applications* form of a site that has `rahparvaz`.

**It can't be undone and it makes no backup.** The records of an app's doctypes are deleted with their tables. If a copy is
needed, make it by hand before the run and keep it outside the bench.

## Before the first use

- Change the password. The first one is temporary; only its hash is in the source (`password.py`). Use *Custom App
  Uninstall Settings → Change the Uninstall Password*, or on the server
  `bench --site <site> set-app-uninstall-password`, which also helps when the password is lost.
- Check *Custom App Uninstall Settings*: the report email on or off, and its recipients. The email needs a default outgoing
  Email Account.

Keys in `site_config.json`:

| Key | Meaning |
|---|---|
| `custom_app_uninstall_roles` | Roles that may use the tool, in place of System Manager |
| `custom_app_uninstall_protected_apps` | More apps that always stay |

## What a run does

1. The administrator sees the apps, the records that go and the directories that stay, and ticks a box.
2. They type `UNINSTALL ALL` and the password. The server checks the role, the text, the password, that this list was not
   used before and that the plan is still the same. Five wrong passwords lock the user out for five minutes.
3. A process of its own starts, so the run survives the removal of this app and a restart of the web server. One run per
   bench at a time: it holds `config/custom_app_uninstall.lock`.
4. The site becomes read-only and leaves developer mode until the run ends. A running web process reads the site's
   configuration only once a minute, so the run waits 65 seconds before it deletes anything. Until then somebody could
   still post a voucher. For the same reason the site accepts changes again up to a minute after the run.
5. For each app, those that need another app first:
   `bench uninstall-app <app> --yes --no-backup`, then a check that the app, its modules, doctypes and scheduled jobs are
   gone. Then, if its directory may go, `bench remove-app <app> --no-backup` and a check of `apps`, `apps.txt` and
   `apps.json`. Then its own backup copies.
6. The report is written, and sent when the email is on. The email never changes the result.

If `uninstall-app` stops halfway it gets one more try, because a half-removed app is worse than either end: its hooks still
answer every save while its tables are gone, and no Journal Entry can be posted. If the second try fails too, the report
gives the command that finishes it on the server. When the failed app is `rahparvaz`, that is the only way: the tool's own
settings and password are already gone.

If an app fails, the apps it needs are not touched. Independent apps go on. A new run takes the apps that are still on the
site. It does not come back for a directory whose app is already off the site, for example after a cancel; for that one run
`bench remove-app <app> --no-backup`.

Afterwards an administrator runs `bench build` and restarts the bench. The run does neither.

## What is deleted

- On the site: everything Frappe's `uninstall-app` deletes, that is the app's doctypes with all their records, and the
  reports, print formats, pages, workspaces, custom fields and property setters of its modules; its scheduled jobs; and
  the app as a user's start app.
- `apps/<app>`, its Python package, its lines in `apps.txt`, `apps.json` and `excluded_apps.txt`, and its link in
  `sites/assets`.
- Backup copies that belong only to a deleted app: `archived/apps/<app>-<date>`, and partial database backups of this site
  whose header names only tables of that app.

## What is never deleted

- `frappe`, `erpnext`, `hrms`, the other core apps in `policy.py`, any app from github.com/frappe, and the protected apps.
- The directory of an app that another site has installed, or when any site can't be read.
- A directory with work that exists only there: no remote, unpushed commits, stashes, uncommitted or ignored files, linked
  worktrees, or a git state that can't be read. It is reported as kept.
- Full database and file backups, partial backups that hold any other table, uploads, and the Python environment.
- Patch Log rows, and columns that custom fields added to core tables. Frappe leaves both.

## Cancelling

*Cancel the Run* asks for the same password. A wrong one changes nothing. The current step is finished, then no other
begins. What is already removed stays removed. Once `rahparvaz` itself is off the site, the page can no longer reach the
tool, so the button goes. On the server this does the same:

    kill $(pgrep -o -f '[r]ahparvaz.app_uninstall.runner')

## Records

- `logs/custom_app_uninstall/<run>/`: `log.jsonl` (every step with its time), `state.json`, `request.json` (who, which
  apps) and the output of each command. Only the bench user can read it.
- `logs/custom_app_uninstall.log`: starts, cancels, password changes and wrong passwords, without the password.
- An Activity Log entry on the site with the report. Frappe clears those after 90 days by default.

## If the process dies

The run is shown as *Interrupted* and the site may still be read-only. On the server:

    bench --site <site> set-maintenance-mode off

Then open `site_config.json` and take out `allow_reads_during_maintenance`, `developer_mode` and `max_queued_jobs`, or give
them back the values they had. The run sets all three and could not restore them. After a minute, look at the log and
start again.

## Code and tests

`rahparvaz/app_uninstall/__init__.py` lists the modules. The tests need no site and touch no real app:

    env/bin/python -m unittest rahparvaz.app_uninstall.test_plan_and_disk rahparvaz.app_uninstall.test_runner rahparvaz.app_uninstall.test_access
    node --test tests/test_custom_app_uninstall.cjs

## Tried for real

On 2026-12-30 in a throwaway bench with its own database, on copies of `rahparvaz` and `iranian_erpnext_hr` and a made-up app
that needs `rahparvaz`: two full runs on a site next to another one that kept `rahparvaz`; a run where the tool deleted its own
directory; a cancel in the browser and one after a partial deletion; a stop by SIGTERM; and a killed process. Afterwards both
sites had no leftover modules, doctypes, tables or jobs, posted Journal Entries and migrated. No background workers and no
realtime server were running, so progress by realtime messages is covered only by the tests.
