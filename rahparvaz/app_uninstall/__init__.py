"""Uninstall every custom app of a site, from a button on "Installed Applications" (System Manager only).

- ``api``: what the browser may call. Every call checks the role, and starting or cancelling also checks the password.
- ``password``: the uninstall password, kept as a hash.
- ``policy``: which apps are taken, in which order, and what the result is called. Reads nothing.
- ``inventory``: what is installed where, and what an app's removal deletes.
- ``disk``: which directories and backup copies may be deleted.
- ``folder``: a run's files (state, log, cancel request) and the lock that allows one run at a time.
- ``bench_ops``: the real operations, through Frappe's and bench's own commands.
- ``runner``: the process that does the work. It loads everything it needs first, because it deletes this package.
- ``report``: the text of the email and of the Activity Log entry.

``docs/app_uninstall.md`` describes the feature and lists exactly what it deletes.
"""
