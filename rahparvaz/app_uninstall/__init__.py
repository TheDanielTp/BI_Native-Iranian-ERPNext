"""Empty the whole bench, from a button on "Installed Applications": every site, database, backup and custom app.

Afterwards the bench holds Frappe, ERPNext, HRMS and no site, like a new installation. Only the user Administrator can start
it, with a one-time code from the server, the uninstall password and the database administrator's password.

- ``api``: what the browser may call, and who may call it.
- ``server_code``: the one-time code that proves access to the server.
- ``password``: the uninstall password, kept as a hash.
- ``policy``: the names that stay, the confirmation text and what a result is called. Reads nothing.
- ``survey``: what is on the bench and what a run would delete. Only looks.
- ``database``: dropping a site's database and its account.
- ``cleaning``: every other change on the disk, and Redis.
- ``mail``: the report by email, sent without a site.
- ``folder``: a run's own directory beside the bench, and the lock that allows one run at a time.
- ``runner``: the process that does the work. It never loads Frappe or a site, because it deletes them under itself.
- ``finish``: goes on with a run whose process died, on the server's command line.
- ``report``: the text of the report.

``docs/app_uninstall.md`` describes the feature and lists exactly what it deletes.
"""
