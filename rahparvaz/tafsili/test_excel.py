"""Checks for the Excel import and export by code (slice B5).

Run with ``bench --site <site> execute rahparvaz.tafsili.test_excel.run_all``. Every check runs in a savepoint in the test
company.
"""

from io import BytesIO

import frappe

from rahparvaz.memorandum.test_memorandum import _expect_error, _isolated
from rahparvaz.tafsili import excel
from rahparvaz.tafsili.sample_data import COMPANY
from rahparvaz.tafsili.test_layers import _group, _leaf

HEADER = ["Group Code", "Leaf Code", "Title", "Disabled", "Connected Masters"]


def run_all():
	return {check.__name__: check() for check in (run_export_check, run_import_check, run_file_round_trip_check)}


def _leaves(group):
	return {row.leaf_code: row for row in frappe.get_all(
		"Tafsili Leaf", filters={"tafsili_group": group}, fields=["name", "leaf_code", "leaf_title", "disabled"])}


@_isolated
def run_export_check():
	group = _group(COMPANY, "9801", "excel export", code_width=4, masters=[{"master_doctype": "Customer"}])
	_leaf(COMPANY, group.name, "0100", "first")
	second = _leaf(COMPANY, group.name, "0200", "second")
	customer = frappe.get_all("Customer", pluck="name", limit=1)[0]
	second.append("references", {"reference_doctype": "Customer", "reference_name": customer})
	second.save(ignore_permissions=True)
	frappe.db.set_value("Tafsili Leaf", second.name, "disabled", 1)
	rows = excel.export_rows(COMPANY, group.name)
	assert rows[0] == HEADER
	assert rows[1:] == [["9801", "0100", "first", 0, ""], ["9801", "0200", "second", 1, f"Customer:{customer}"]], rows
	assert all(isinstance(cell, str) for row in rows[1:] for cell in row[:3]), "codes are text: leading zeros survive"
	everything = excel.export_rows(COMPANY)
	assert len(everything) > len(rows), "no group: every account of the company"
	return "ok"


@_isolated
def run_import_check():
	group = _group(COMPANY, "9802", "excel import", code_width=4, masters=[{"master_doctype": "Customer"}])
	manual = _group(COMPANY, "9803", "excel manual", code_mode="Manual")
	existing = _leaf(COMPANY, group.name, "0100", "old title")
	customers = frappe.get_all("Customer", pluck="name", limit=2)
	taken = _leaf(COMPANY, group.name, "0900", "owner")
	taken.append("references", {"reference_doctype": "Customer", "reference_name": customers[1]})
	taken.save(ignore_permissions=True)
	before = frappe.db.count("Tafsili Leaf")

	rows = [
		HEADER,
		["9802", "", "auto numbered", "", ""],                      # created: the group's next number
		["۹۸۰۲", "0300", "typed code, Persian group digits", "", ""],  # created with its typed code
		["9802", 400, "excel numeric code", "", ""],                 # numeric cell: the group's width restores 0400
		["9802", "0100", "new title", "", f"Customer:{customers[0]}"],  # updated: title and connection
		["9802", "0100", "new title", "", ""],                      # unchanged (same title, connection present)
		["9802", "0300", "", "1", ""],                              # existing, only the flag
		["9899", "", "nobody", "", ""],                             # unknown group
		["9802", "12a", "letters", "", ""],                         # not digits
		["", None, "", "", None],                                   # empty row: skipped silently
		["9802", "", "has a missing master", "", "Customer:no such customer"],
		["9802", "", "master of another account", "", f"Customer:{customers[1]}"],
		["9803", "", "manual group needs a code", "", ""],
		["9803", "0001", "manual group typed", "", ""],
	]
	dry = excel.import_leaves(COMPANY, rows, dry_run=True)
	assert dry["dry_run"] and frappe.db.count("Tafsili Leaf") == before, "a dry run changes nothing"
	by_row = {result["row"]: result for result in dry["rows"]}
	assert by_row[2]["status"] == "created" and by_row[2]["code"].startswith("9802/")
	assert by_row[3]["status"] == "created" and by_row[3]["code"] == "9802/0300"
	assert by_row[4]["status"] == "created" and by_row[4]["code"] == "9802/0400", by_row[4]
	assert by_row[5]["status"] == "updated" and "title" in by_row[5]["changed"] and customers[0] in by_row[5]["changed"]
	assert by_row[6]["status"] == "unchanged", "the second row for 0100 finds the title and connection already done"
	assert by_row[7]["status"] == "updated" and by_row[7]["changed"] == "disabled"
	assert by_row[8]["status"] == "error" and "does not exist" in by_row[8]["message"]
	assert by_row[9]["status"] == "error" and "digits only" in by_row[9]["message"]
	assert 10 not in by_row, "an empty row is skipped"
	assert by_row[11]["status"] == "error" and "does not exist" in by_row[11]["message"]
	assert by_row[12]["status"] == "error" and "already connected" in by_row[12]["message"]
	assert by_row[13]["status"] == "error" and "Leaf Code is required" in by_row[13]["message"]
	assert by_row[14]["status"] == "created"
	assert dry["totals"]["error"] == 5 and dry["totals"]["created"] == 4

	applied = excel.import_leaves(COMPANY, rows, dry_run=False)
	assert not applied["dry_run"] and applied["totals"] == dry["totals"], (applied["totals"], dry["totals"])
	leaves = _leaves(group.name)
	assert set(leaves) >= {"0100", "0300", "0400", "0900"} and leaves["0100"].leaf_title == "new title"
	assert any(code.isdigit() and code not in ("0100", "0300", "0400", "0900") for code in leaves), "the auto number was given"
	assert leaves["0300"].disabled == 1
	assert connection_of("Customer", customers[0], group.name) == existing.name
	assert _leaves(manual.name)["0001"].leaf_title == "manual group typed"
	# Running the same sheet again changes nothing it already did.
	again = excel.import_leaves(COMPANY, rows, dry_run=False)
	assert again["totals"].get("updated", 0) == 0 and again["totals"].get("created", 0) >= 1  # the blank-code row makes another
	_expect_error(lambda: excel.import_leaves(COMPANY, [], dry_run=True), "empty")
	_expect_error(lambda: excel.import_leaves(COMPANY, [["Title"], ["x"]], dry_run=True), "needs the columns")
	return "ok"


def connection_of(doctype, name, group):
	return frappe.db.get_value(
		"Tafsili Leaf Reference", {"tafsili_group": group, "reference_doctype": doctype, "reference_name": name}, "parent"
	)


@_isolated
def run_file_round_trip_check():
	"""A real .xlsx: exported with the header and text codes, read back by Frappe's reader, imported into another group."""
	from frappe.utils.xlsxutils import make_xlsx, read_xlsx_file_from_attached_file

	source = _group(COMPANY, "9804", "excel source", code_width=4)
	_leaf(COMPANY, source.name, "0007", "bond")
	_leaf(COMPANY, source.name, "0070", "seventy")
	data = excel.export_rows(COMPANY, source.name)
	workbook = make_xlsx(data, "Tafsili accounts")
	rows = read_xlsx_file_from_attached_file(fcontent=workbook.getvalue())
	assert [str(cell) for cell in rows[1][:3]] == ["9804", "0007", "bond"], rows[1]
	target = _group(COMPANY, "9805", "excel target", code_width=4)
	moved = [rows[0]] + [["9805", *row[1:]] for row in rows[1:]]
	result = excel.import_leaves(COMPANY, moved, dry_run=False)
	assert result["totals"] == {"created": 2}, result
	assert sorted(_leaves(target.name)) == ["0007", "0070"]
	# Excel often drops the zeros of a numeric column: the group's width brings them back.
	numeric = excel.import_leaves(COMPANY, [HEADER, ["9805", 8, "eight", "", ""]], dry_run=False)
	assert numeric["rows"][0]["code"] == "9805/0008", numeric
	assert BytesIO
	return "ok"
