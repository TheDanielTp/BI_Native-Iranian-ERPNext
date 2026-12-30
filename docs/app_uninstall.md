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
4. The site becomes read-only and leaves developer mode until the run ends.
5. For each app, those that need another app first:
   `bench uninstall-app <app> --yes --no-backup`, then a check that the app, its modules, doctypes and scheduled jobs are
   gone. Then, if its directory may go, `bench remove-app <app> --no-backup` and a check of `apps`, `apps.txt` and
   `apps.json`. Then its own backup copies.
6. The report is written, and sent when the email is on. The email never changes the result.

If an app fails, the apps it needs are not touched. Independent apps go on. Running it again picks up what is left.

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

    kill $(pgrep -o -f rahparvaz.app_uninstall.runner)

## Records

- `logs/custom_app_uninstall/<run>/`: `log.jsonl` (every step with its time), `state.json`, `request.json` (who, which
  apps) and the output of each command. Only the bench user can read it.
- `logs/custom_app_uninstall.log`: starts, cancels, password changes and wrong passwords, without the password.
- An Activity Log entry on the site with the report. Frappe clears those after 90 days by default.

## If the process dies

The run is shown as *Interrupted* and the site may still be read-only. On the server:

    bench --site <site> set-maintenance-mode off

On a development site also take `"developer_mode": 0` out of `site_config.json`, or set it back to 1. Then look at the log
and start again.

## Code and tests

`rahparvaz/app_uninstall/__init__.py` lists the modules. The tests need no site and touch no real app:

    env/bin/python -m unittest rahparvaz.app_uninstall.test_plan_and_disk rahparvaz.app_uninstall.test_runner rahparvaz.app_uninstall.test_access
    node --test tests/test_custom_app_uninstall.cjs
