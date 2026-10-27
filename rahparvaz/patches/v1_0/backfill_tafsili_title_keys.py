"""The search key of every Tafsili account title (normalised for matching) and the full-text index over it.

Idempotent: only rows without a key are filled; the index is created if missing.
"""

import frappe

from rahparvaz.tafsili.text import title_key

BATCH = 2000


def execute():
	frappe.db.sql_ddl(
		"alter table `tabTafsili Leaf` add fulltext index if not exists tafsili_leaf_title_ft (title_key)"
	)
	while True:
		rows = frappe.db.sql(
			"select name, leaf_title from `tabTafsili Leaf` where title_key is null or title_key = '' limit %s",
			BATCH,
		)
		if not rows:
			break
		for name, title in rows:
			frappe.db.sql(
				"update `tabTafsili Leaf` set title_key = %s where name = %s", (title_key(title) or "-", name)
			)
		frappe.db.commit()  # nosemgrep - a long data patch commits per batch
