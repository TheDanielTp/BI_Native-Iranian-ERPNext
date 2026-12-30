# Emptying the old server

How to take all custom work and all company data off a server and leave a new, empty ERPNext with HRMS on it. For a normal
bench installation, run as the user who owns the bench, from the bench's folder.

Not rehearsed from start to end yet. The commands were checked against the code of Frappe 16.56.0 and bench 5.31.0, and
`scripts/check_custom_leftovers.py` was run on a real bench.

- `SITE` is the site's name, for example `erp.example.com`. `CUSTOM_APP` is each custom app, for example `rahparvaz`.
- The **Uninstall All Custom Apps** button is not needed here. Dropping the site removes the custom apps' data with it.

## Before anything is deleted

**Get a clear yes to emptying the site** from whoever decides about this server. "ERPNext stays installed" does not say that
the books, users and files on it may go. If the old server is the fallback for the new one, wait until the new one has been
accepted.

### 1. See what is there

Copy `scripts/check_custom_leftovers.py` to the bench user's home folder on the server. It only reads.

    env/bin/python ~/check_custom_leftovers.py | tee ~/leftovers-before.txt

Read the result before you go on:

| It says | Do this |
|---|---|
| "runs in a Docker container" | Stop. In a Docker installation the apps can be part of the image, and steps 5 to 9 are different. |
| more than one site | Every site has to be moved, or the custom apps' folders can't go. |
| official files "were edited" | Keep the edits: `git -C apps/erpnext diff > ~/erpnext-edits.patch`, the same for `frappe` and `hrms`. |
| "a source that isn't the official one" | Set it before step 7: `git -C apps/erpnext remote set-url upstream https://github.com/frappe/erpnext`. Use the name that `git -C apps/erpnext remote` shows if it isn't `upstream`. |
| `excluded_apps.txt` keeps an app from being updated | Take the app's line out of `sites/excluded_apps.txt` before step 7. |

Check that the custom apps' code is safe elsewhere. Both commands must print nothing:

    git -C apps/CUSTOM_APP status --short
    git -C apps/CUSTOM_APP log --oneline --branches --not --remotes

### 2. Move the site

1. Install the same versions of Frappe, ERPNext, HRMS and the custom apps on the new server. Update there later, as a step of
   its own.
2. Save the trial balance of every company from the old site as a file. Step 3 needs it, and after the next step the old site
   can't be opened any more. Then stop entries and background jobs, so nothing is posted after the backup:

       bench --site SITE disable-scheduler
       bench --site SITE set-maintenance-mode on
       bench --site SITE backup --with-files

3. Copy the four new files in `sites/SITE/private/backups` to the new server. Create the site there, keep it from sending real
   emails while it is tested, and restore:

       bench new-site SITE
       bench --site SITE set-config mute_emails 1
       bench --site SITE restore DATABASE.sql.gz --with-public-files FILES.tar --with-private-files PRIVATE-FILES.tar

4. Put the `encryption_key` of the old `site_config.json` into the new one. Without it, saved passwords such as the email
   account's can't be read. The fourth backup file holds it, so treat that file like a password.
5. Run `bench --site SITE migrate` on the new server.

### 3. Check the new server

Compare the trial balance of every company with the file you saved, and open a few vouchers, prints and attachments. Let the
people who use it work on it, and get their acceptance. When it goes live, set `mute_emails` to 0 and run
`bench --site SITE enable-scheduler` there.

### 4. Keep the backup in two other places

Keep the four files in two places that are not the old server, and check them there:

    gzip -t DATABASE.sql.gz && echo database archive is whole
    tar tf PRIVATE-FILES.tar > /dev/null && echo files are whole

**This is the last point without damage.** To go back: `bench --site SITE set-maintenance-mode off`, then
`bench --site SITE enable-scheduler`.

## Emptying the server

### 5. Drop the old site

It asks for the database's root password. It makes one more backup, deletes the database and moves the site's folder to
`archived/sites`.

    bench drop-site SITE

Repeat it for every site that `leftovers-before.txt` names. **The data is still on the server** until step 9.

### 6. Remove the custom apps' folders

Once for each custom app. It refuses while a site still uses the app.

    bench remove-app CUSTOM_APP --no-backup

### 7. Bring Frappe, ERPNext and HRMS to the official state

    bench update --reset

This updates all three, throws away edits to their files and builds the pages again. They have to be updated together,
because each version of ERPNext and HRMS expects a matching Frappe. Files that somebody added stay. Look at them first, then
delete them, the same for `frappe` and `hrms`:

    git -C apps/erpnext clean -nd
    git -C apps/erpnext clean -fd

Then restart, because the update does not do that on every server:

    bench restart

### 8. Create the new, empty site

It asks for the database's root password and for a new Administrator password.

    bench new-site SITE --install-app erpnext --install-app hrms
    bench --site SITE enable-scheduler

With the same name, the web server's configuration stays valid. With another name, also run `bench setup nginx` and reload
nginx.

### 9. Delete the old copies

First look, and make sure the backup of step 4 is in its two places. This can't be undone.

    ls archived/apps archived/sites logs
    rm -r archived/sites/SITE
    rm -r archived/apps/CUSTOM_APP-*

Also look at `crontab -l` for backup or custom jobs, at the bench user's home folder for exports and scripts, and at any
backup service of the server. Old files in `logs` can go after the restart.

### 10. Check the result

    env/bin/python ~/check_custom_leftovers.py

"CUSTOM THINGS STILL HERE" must say "Nothing found". Then open the site: it must show ERPNext's setup wizard. Delete
`check_custom_leftovers.py` and the files step 1 wrote to the home folder.
