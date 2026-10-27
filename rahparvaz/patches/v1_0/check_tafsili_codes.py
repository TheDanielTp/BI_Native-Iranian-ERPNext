"""Before the schema of Tafsili v2: refuse to migrate when the unique keys it adds would fail.

A unique key on (company, group code) and on (group, numeric leaf code) cannot be created over duplicates,
and ``bench migrate`` would stop half-way. This patch scans first and fails with the list, so nothing is
changed until the data is cleaned.
"""

import frappe


def execute():
	problems = find_problems()
	if problems:
		frappe.throw("<br>".join(problems[:50]), title="Tafsili codes must be unique before this upgrade")


def find_problems():
	problems = []
	if not frappe.db.table_exists("Tafsili Group") or not frappe.db.table_exists("Tafsili Leaf"):
		return problems
	for company, code, count in frappe.db.sql(
		"""select company, group_code, count(*) from `tabTafsili Group`
		group by company, group_code having count(*) > 1"""
	):
		problems.append(f"{count} Tafsili groups of {company} have the code {code}")
	for group, number, count in frappe.db.sql(
		"""select tafsili_group, cast(leaf_code as unsigned), count(*) from `tabTafsili Leaf`
		where leaf_code regexp '^[0-9]+$' group by tafsili_group, cast(leaf_code as unsigned) having count(*) > 1"""
	):
		problems.append(
			f"{count} leaves of group {group} have the number {number} (01 and 1 are the same number)"
		)
	for name, code in frappe.db.sql(
		"select name, leaf_code from `tabTafsili Leaf` where leaf_code is null or leaf_code not regexp '^[0-9]{1,15}$'"
	):
		problems.append(f"Tafsili Leaf {name}: the code {code!r} is not 1-15 digits")
	return problems
