# Emptying the old server

How to take all custom work and all company data off a server and leave a new, empty ERPNext with HRMS on it. For a normal
bench installation, run as the user who owns the bench, from the bench's folder.

Rehearsed from start to end on 2026-12-30 on two throwaway servers with Supervisor and background workers: two sites, the
custom apps, posted vouchers, uploads, a saved email password, hand-made fields and edited ERPNext files. The books arrived
unchanged on the new server, and on the old one no file mentioned the custom apps any more. Your server can differ, so read
each command's output before the next one.

- `SITE` is the site's name, for example `erp.example.com`. `CUSTOM_APP` is each custom app, for example `rahparvaz`.
- **With the button:** *Delete All Sites and Custom Apps* on *Installed Applications* does steps 5, 6 and 9 for the whole bench,
  after the same preparation (steps 1 to 4), and lists the commands for the rest. See `docs/app_uninstall.md`. The steps below
  are the same work by hand.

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
| official files "were edited" | An update can change `yarn.lock` files by itself; ignore those. Keep other edits: `git -C apps/erpnext diff > ~/erpnext-edits.patch`, the same for `frappe` and `hrms`. |
| "a source that isn't the official one" | Set it before step 7: `git -C apps/erpnext remote set-url upstream https://github.com/frappe/erpnext`. Use the name that `git -C apps/erpnext remote` shows if it isn't `upstream`. |
| `excluded_apps.txt` keeps an app from being updated | Take the app's line out of `sites/excluded_apps.txt` before step 7. |

The newest version 16 needs Python 3.14 and Node 24 or later. Look at yours now, because step 7 fails with older ones:

    env/bin/python --version
    node --version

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

First stop ERPNext's web and background processes. While they run they keep connections to the database open, and `drop-site`
then waits forever without a message. `sudo supervisorctl status` shows the names; leave Redis running.

    sudo supervisorctl stop frappe-bench-web: frappe-bench-workers:

Then drop the site. It asks for the database's root password, makes one more backup, deletes the database and moves the
site's folder to `archived/sites`.

    bench drop-site SITE

Repeat it for every site that `leftovers-before.txt` names. **The data is still on the server** until step 9.

### 6. Remove the custom apps' folders

Once for each custom app. It refuses while a site still uses the app. It also starts the stopped processes again.

    bench remove-app CUSTOM_APP --no-backup

`rahparvaz` brought one Python package along that nothing else needs:

    env/bin/python -m pip uninstall -y jdatetime

### 7. Bring Frappe, ERPNext and HRMS to the official state

    bench update --reset

This updates all three, throws away edits to their files, builds the pages again and restarts. They have to be updated
together, because each version of ERPNext and HRMS expects a matching Frappe. It takes 10 to 20 minutes.

**If it ends with an error, the server stays in maintenance mode.** Look:

    grep -E "maintenance_mode|pause_scheduler" sites/common_site_config.json

Both must be 0. If they are not, solve the error and run the update again. If only the restart at the very end failed, this is
enough:

    bench config set-common-config -c maintenance_mode 0 -c pause_scheduler 0
    bench restart

Files that somebody added are still there, and the update itself changes a `yarn.lock` file. Look first, then clean, the same
for `frappe` and `hrms`:

    git -C apps/erpnext clean -nd
    git -C apps/erpnext clean -fd
    git -C apps/erpnext restore .

### 8. Create the new, empty site

It asks for the database's root password and for a new Administrator password.

    bench new-site SITE --install-app erpnext --install-app hrms
    bench --site SITE enable-scheduler

With the same name, the web server's configuration stays valid. With another name, or if there were more sites, also run
`bench setup nginx` and `sudo service nginx reload`.

### 9. Delete the old copies

First look, and make sure the backup of step 4 is in its two places. This can't be undone.

    ls archived/apps archived/sites logs
    rm -r archived/sites/SITE
    rm -r archived/apps/CUSTOM_APP-*

The logs name the custom apps too. The current ones belong to root:

    find logs -type f -name "*.log.*" -delete
    sudo truncate -s 0 logs/*.log
    bench restart

Also look at `crontab -l` for backup or custom jobs, at the bench user's home folder for exports and scripts, and at any
backup service of the server.

### 10. Check the result

    env/bin/python ~/check_custom_leftovers.py

"CUSTOM THINGS STILL HERE" must say "Nothing found", and "COMPANY DATA AND OLD COPIES" may only name the logs. Then open the
site: it must show ERPNext's setup wizard. Delete `check_custom_leftovers.py` and the files step 1 wrote to the home folder.
