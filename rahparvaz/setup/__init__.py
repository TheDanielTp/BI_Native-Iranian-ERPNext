"""What the app adds to other apps' doctypes, in one place, created the same way on install and on every migrate.

- ``custom_fields``: every custom field;
- ``property_setters``: every changed property;
- ``accounting_schema``: room for large Rial amounts in the ledger and the vouchers that post to it;
- ``install``: the hooks that run them, and the records the app ships (Tafsili types, account categories, layouts).

Every Custom Field and Property Setter is the app's (``module = MODULE``): it can be exported, it is removed when the app
is uninstalled, and a fresh site gets exactly what a migrated one has. The app's own DocTypes keep their fields in their
JSON.
"""

MODULE = "Rah Parvaz"
