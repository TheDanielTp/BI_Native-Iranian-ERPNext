"""Checks for the party identity fields (track T2): validation on save, the identity types, and the identity check report.

Run with ``bench --site <site> execute rahparvaz.party_identity.test_identity.run_all``. Every check runs in a savepoint.
"""

import frappe

from rahparvaz.memorandum.test_memorandum import _expect_error, _isolated
from rahparvaz.party_identity import checks, report

VALID = checks.make_national_code("123456789")
OTHER = checks.make_national_code("987654321")
LEGAL = checks.make_legal_id("1010123456")


def run_all():
	results = {}
	for check in (run_fields_check, run_validation_check, run_report_check):
		results[check.__name__] = check()
	return results


def _customer(name, **extra):
	return frappe.get_doc(
		{
			"doctype": "Customer",
			"customer_name": name,
			"customer_group": frappe.db.get_value("Customer Group", {"is_group": 0}, "name"),
			"territory": frappe.db.get_value("Territory", {"is_group": 0}, "name"),
			**extra,
		}
	)


def _supplier(name, **extra):
	return frappe.get_doc(
		{
			"doctype": "Supplier",
			"supplier_name": name,
			"supplier_group": frappe.db.get_value("Supplier Group", {"is_group": 0}, "name"),
			**extra,
		}
	)


@_isolated
def run_fields_check():
	for doctype in ("Customer", "Supplier", "Employee", "Shareholder"):
		meta = frappe.get_meta(doctype)
		assert (
			meta.has_field("ir_national_code")
			and meta.has_field("ir_postal_code")
			and meta.has_field("ir_person_type")
		), doctype
	assert frappe.get_meta("Customer").has_field("ir_legal_id") and not frappe.get_meta("Employee").has_field(
		"ir_legal_id"
	)
	return "ok"


@_isolated
def run_validation_check():
	ok = _customer("Zz Identity A", ir_national_code=VALID, ir_postal_code="1593613311").insert(
		ignore_permissions=True
	)
	assert ok.ir_national_code == VALID
	# Persian digits and separators are read as digits.
	persian = VALID.translate(str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹"))
	again = _customer("Zz Identity B", ir_national_code=f"{persian[:3]}-{persian[3:]}").insert(
		ignore_permissions=True
	)
	assert again.ir_national_code == VALID
	_expect_error(
		lambda: _customer(
			"Zz Identity C", ir_national_code=VALID[:-1] + str((int(VALID[-1]) + 1) % 10)
		).insert(ignore_permissions=True),
		"National Code is not valid",
	)
	_expect_error(
		lambda: _customer("Zz Identity D", ir_postal_code="0593613311").insert(ignore_permissions=True),
		"Postal Code",
	)
	_expect_error(
		lambda: _customer("Zz Identity E", ir_economic_code="123").insert(ignore_permissions=True),
		"Economic Code",
	)
	# The identity type decides which numbers belong to the party.
	_expect_error(
		lambda: _customer("Zz Identity F", ir_person_type="Iranian Individual", ir_legal_id=LEGAL).insert(
			ignore_permissions=True
		),
		"for a legal entity",
	)
	_expect_error(
		lambda: _customer("Zz Identity G", ir_person_type="Legal Entity", ir_national_code=VALID).insert(
			ignore_permissions=True
		),
		"for an individual",
	)
	legal = _customer(
		"Zz Identity H", ir_person_type="Legal Entity", ir_legal_id=LEGAL, ir_economic_code="41112345678901"
	).insert(ignore_permissions=True)
	assert legal.ir_legal_id == LEGAL
	_expect_error(
		lambda: _customer(
			"Zz Identity I",
			ir_person_type="Legal Entity",
			ir_legal_id=LEGAL[:-1] + str((int(LEGAL[-1]) + 1) % 10),
		).insert(ignore_permissions=True),
		"Legal Entity ID",
	)
	# A foreign national has other documents: nothing is checked.
	foreign = _customer("Zz Identity J", ir_person_type="Foreign National", ir_national_code="123").insert(
		ignore_permissions=True
	)
	assert foreign.ir_national_code == "123"
	supplier = _supplier("Zz Identity K", ir_national_code=VALID).insert(ignore_permissions=True)
	assert supplier.ir_national_code == VALID, "a person can be a customer and a supplier"
	return "ok"


@_isolated
def run_report_check():
	first = _customer("Zz Report A", ir_national_code=VALID).insert(ignore_permissions=True)
	second = _customer("Zz Report B", ir_national_code=VALID).insert(ignore_permissions=True)
	bare = _customer("Zz Report C").insert(ignore_permissions=True)
	supplier = _supplier("Zz Report D", ir_national_code=OTHER).insert(ignore_permissions=True)
	other = _customer("Zz Report E", ir_national_code=OTHER).insert(ignore_permissions=True)
	legacy = _customer("Zz Report F", ir_national_code=checks.make_national_code("314159265")).insert(
		ignore_permissions=True
	)
	frappe.db.set_value(
		"Customer", legacy.name, "ir_national_code", "1234567890"
	)  # a value that arrived without the check
	rows = report.run("Customer")
	by_party = {}
	for row in rows:
		by_party.setdefault(row["party"], []).append(row)
	assert any(
		row["severity"] == "Warning" and "same National Code" in row["detail"] for row in by_party[first.name]
	), by_party[first.name]
	assert any(row["severity"] == "Warning" for row in by_party[second.name])
	assert [row["severity"] for row in by_party[bare.name]] == ["Info"], "no identity number at all"
	assert any(
		row["severity"] == "Error" and "not valid" in row["detail"] for row in by_party[legacy.name]
	), by_party[legacy.name]
	everyone = report.run()
	assert any(row["party"] == supplier.name and "several roles" in row["detail"] for row in everyone)
	assert any(row["party"] == other.name and "several roles" in row["detail"] for row in everyone)
	assert not any(row["party"] == supplier.name for row in report.run("Customer")), (
		"the report can be narrowed to one party type"
	)
	assert report.report(frappe._dict(party_type="Customer"))[1]
	return "ok"
