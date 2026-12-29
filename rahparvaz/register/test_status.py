"""Checks for the register's status, guards and renumbering (slices T1b and T1c).

Run with ``bench --site <site> execute rahparvaz.register.test_status.run_all``. Every check runs in a savepoint in the test company.
"""

import frappe
from frappe.utils import add_days, nowdate

from rahparvaz.memorandum.test_memorandum import _expect_error
from rahparvaz.register import core, renumber, status
from rahparvaz.register.test_register import _empty_register, _invoice, _switch
from rahparvaz.tafsili.sample_data import COMPANY
from rahparvaz.tafsili.test_matrix import World

ENTRY = "Voucher Register Entry"


def run_all():
	results = {}
	for function in (
		run_permanent_and_guard_check,
		run_final_and_reopen_check,
		run_renumber_check,
		run_correction_guard_check,
		run_update_guard_check,
	):
		results[function.__name__] = function()
	return results


def _user(email, roles):
	if frappe.db.exists("User", email):
		frappe.delete_doc("User", email, force=True, ignore_permissions=True)
	return (
		frappe.get_doc(
			{
				"doctype": "User",
				"email": email,
				"first_name": "Zz",
				"send_welcome_email": 0,
				"roles": [{"role": role} for role in roles],
			}
		)
		.insert(ignore_permissions=True)
		.name
	)


def _changer_role():
	if not frappe.db.exists("Role", "Zz Register Changer"):
		frappe.get_doc({"doctype": "Role", "role_name": "Zz Register Changer"}).insert(
			ignore_permissions=True
		)
	frappe.db.set_single_value("Voucher Register Settings", "changer_role", "Zz Register Changer")


def _year(invoice):
	return core.entry_of("Sales Invoice", invoice.name).fiscal_year


@_empty_register
def run_permanent_and_guard_check():
	w = World()
	_switch()
	today = nowdate()
	old = _invoice(w, posting_date=add_days(today, -5))
	middle = _invoice(w, posting_date=add_days(today, -3))
	recent = _invoice(w, posting_date=today)
	year = _year(old)
	preview = status.preview_permanent(COMPANY, year, add_days(today, -3))
	assert (
		preview["documents"] == 2
		and preview["balanced"]
		and (preview["first_number"], preview["last_number"]) == (1, 2)
	), preview
	status.make_permanent(COMPANY, year, add_days(today, -3))
	assert [core.entry_of("Sales Invoice", doc.name).status for doc in (old, middle, recent)] == [
		"Permanent",
		"Permanent",
		"Temporary",
	]
	assert (
		frappe.db.get_value(ENTRY, core.entry_of("Sales Invoice", old.name).name, "locked_by")
		== "Administrator"
	)
	_expect_error(lambda: status.make_permanent(COMPANY, year, add_days(today, -3)), "nothing temporary")

	# A temporary voucher cancels as always; a permanent one is refused with its number, until the changer gives a reason.
	recent.cancel()
	message = _expect_error(lambda: frappe.get_doc("Sales Invoice", old.name).cancel(), "Permanent")
	assert "document number 1" in message and "reasoned change" in message, message
	_expect_error(lambda: frappe.get_doc("Sales Invoice", middle.name).cancel(), "reasoned change")
	# A user who has the right to cancel invoices but is not the changer is refused naming the role.
	_changer_role()
	user = _user("zz.register.manager@example.com", ["Accounts Manager"])
	frappe.set_user(user)
	try:
		assert "Zz Register Changer" in _expect_error(
			lambda: frappe.get_doc("Sales Invoice", old.name).cancel(), "Only"
		)
	finally:
		frappe.set_user("Administrator")
	_expect_error(lambda: status.cancel_with_reason("Sales Invoice", old.name, " "), "Give the reason")
	status.cancel_with_reason("Sales Invoice", old.name, "customer returned the goods")
	entry = core.entry_of("Sales Invoice", old.name)
	assert entry.state == "Cancelled" and entry.register_number == 1, "the number stays, marked cancelled"
	assert "customer returned the goods" in frappe.db.get_value(ENTRY, entry.name, "trail"), (
		"the reason is in the trail"
	)
	assert frappe.flags.get("register_reason") is None
	return "ok"


@_empty_register
def run_final_and_reopen_check():
	w = World()
	_switch()
	today = nowdate()
	first = _invoice(w, posting_date=add_days(today, -4))
	second = _invoice(w, posting_date=today)
	year = _year(first)
	_expect_error(lambda: status.make_final(COMPANY, year), "not permanent yet")
	status.make_permanent(COMPANY, year, today)
	assert status.make_final(COMPANY, year) == 2
	assert [status.status_of("Sales Invoice", doc.name) for doc in (first, second)] == ["Final", "Final"]
	assert "closed" in _expect_error(
		lambda: status.cancel_with_reason("Sales Invoice", first.name, "x"), "Final"
	)
	# Only a System Manager reopens, with a reason, and the trail records it.
	user = _user("zz.register.reopen@example.com", ["Accounts Manager"])
	frappe.set_user(user)
	try:
		_expect_error(lambda: status.reopen(COMPANY, year, "Permanent", "mistake"), "System Manager")
	finally:
		frappe.set_user("Administrator")
	_expect_error(lambda: status.reopen(COMPANY, year, "Permanent", " "), "give a reason")
	assert status.reopen(COMPANY, year, "Permanent", "auditor adjustment", from_number=1, to_number=1) == 1
	reopened = core.entry_of("Sales Invoice", first.name)
	assert reopened.status == "Permanent" and "auditor adjustment" in frappe.db.get_value(
		ENTRY, reopened.name, "trail"
	)
	assert core.entry_of("Sales Invoice", second.name).status == "Final", "only the range was reopened"
	return "ok"


@_empty_register
def run_renumber_check():
	w = World()
	_switch()
	today = nowdate()
	a = _invoice(w, posting_date=today)
	b = _invoice(w, posting_date=add_days(today, -3))
	c = _invoice(w, posting_date=add_days(today, -1))
	d = _invoice(w, posting_date=today)
	year = _year(a)
	assert [core.entry_of("Sales Invoice", doc.name).register_number for doc in (a, b, c, d)] == [1, 2, 3, 4]
	preview = renumber.preview(COMPANY, year)
	assert preview["changed"] == 3, preview
	renumber.apply(COMPANY, year, "back-dated vouchers")
	numbers = {doc.name: core.entry_of("Sales Invoice", doc.name).register_number for doc in (a, b, c, d)}
	assert [numbers[doc.name] for doc in (b, c, a, d)] == [1, 2, 3, 4], (
		"posting date order, creation order within a day"
	)
	assert sorted(numbers.values()) == [1, 2, 3, 4], "the same numbers: no gap"
	assert (
		core.entry_of("Sales Invoice", a.name).daily_number == 1
		and core.entry_of("Sales Invoice", d.name).daily_number == 2
	)
	assert "back-dated vouchers" in frappe.db.get_value(
		ENTRY, core.entry_of("Sales Invoice", a.name).name, "trail"
	)
	assert renumber.preview(COMPANY, year)["changed"] == 0
	from rahparvaz.register import check

	assert [row for row in check.run(COMPANY, year) if row["check"] == "gap"] == []

	# Permanent documents keep their numbers, and so do temporary ones below them.
	e = _invoice(w, posting_date=add_days(today, -6))
	status.make_permanent(COMPANY, year, add_days(today, -3))
	permanent = {doc.name: core.entry_of("Sales Invoice", doc.name).register_number for doc in (b, e)}
	again = renumber.apply(COMPANY, year, "second pass")
	assert {doc.name: core.entry_of("Sales Invoice", doc.name).register_number for doc in (b, e)} == permanent
	assert again >= 0
	assert sorted(core.entry_of("Sales Invoice", doc.name).register_number for doc in (a, b, c, d, e)) == [
		1,
		2,
		3,
		4,
		5,
	]
	# The changer role is needed.
	_changer_role()
	user = _user("zz.register.renumber@example.com", ["Accounts Manager"])
	frappe.set_user(user)
	try:
		_expect_error(lambda: renumber.apply(COMPANY, year, "no right"), "Only")
	finally:
		frappe.set_user("Administrator")
	return "ok"


@_empty_register
def run_correction_guard_check():
	"""A Tafsili Correction over a permanent voucher needs the changer, over a final one nobody; the trail records it."""
	from rahparvaz.tafsili.test_layers import _leaf

	w = World()
	_switch()
	invoice = _invoice(w)
	year = _year(invoice)
	other = _leaf(COMPANY, w.costs.name, "77", "other center").name

	def correction():
		return frappe.get_doc(
			{
				"doctype": "Tafsili Correction",
				"company": COMPANY,
				"correction_type": "Replace",
				"posting_date": nowdate(),
				"reason": "wrong center",
				"from_leaf": w.center_leaf,
				"to_leaf": other,
				"voucher_type": "Sales Invoice",
			}
		).insert(ignore_permissions=True)

	fix = correction()
	assert fix.build_preview()["blocked"] == 0, "a temporary voucher is corrected freely"
	status.make_permanent(COMPANY, year, nowdate())
	assert correction().build_preview()["blocked"] == 0, "the System Manager is a changer"
	_changer_role()
	user = _user("zz.register.correction@example.com", ["Accounts Manager"])
	frappe.set_user(user)
	try:
		blocked = correction()
		preview = blocked.build_preview()
		assert preview["blocked"] >= 1 and "Permanent" in blocked.lines[0].problem, preview
	finally:
		frappe.set_user("Administrator")
	status.make_final(COMPANY, year)
	final = correction()
	preview = final.build_preview()
	assert preview["blocked"] >= 1 and "closed" in final.lines[0].problem
	status.reopen(COMPANY, year, "Permanent", "allow the correction")
	applied = correction()
	assert applied.build_preview()["blocked"] == 0
	applied.submit()
	trail = frappe.db.get_value(ENTRY, core.entry_of("Sales Invoice", invoice.name).name, "trail")
	assert applied.name in trail, "the correction is in the voucher's trail"
	return "ok"


@_empty_register
def run_update_guard_check():
	"""Editing an allowed field of a submitted voucher: free while temporary, written to the trail once permanent. Reposting a
	permanent voucher's ledger is refused until the changer gives a reason."""
	w = World()
	_switch()
	invoice = _invoice(w)
	field = next(
		f.fieldname
		for f in frappe.get_meta("Sales Invoice").fields
		if f.allow_on_submit and f.fieldtype in ("Data", "Small Text", "Text")
	)
	doc = frappe.get_doc("Sales Invoice", invoice.name)
	doc.set(field, "first note")
	doc.save()
	status.make_permanent(COMPANY, _year(invoice), nowdate())
	doc = frappe.get_doc("Sales Invoice", invoice.name)
	doc.set(field, "second note")
	doc.save()
	entry = core.entry_of("Sales Invoice", invoice.name).name
	assert frappe.db.get_value("Sales Invoice", invoice.name, field) == "second note"
	assert f"updated after submit: {field}" in frappe.db.get_value(ENTRY, entry, "trail")
	repost = frappe._dict(vouchers=[frappe._dict(voucher_type="Sales Invoice", voucher_no=invoice.name)])
	message = _expect_error(lambda: status.before_repost(repost), "reasoned change")
	assert "Permanent" in message, message
	frappe.flags.register_reason = "wrong income account"
	try:
		status.before_repost(repost)
	finally:
		frappe.flags.register_reason = None
	assert "wrong income account" in frappe.db.get_value(ENTRY, entry, "trail")
	return "ok"
