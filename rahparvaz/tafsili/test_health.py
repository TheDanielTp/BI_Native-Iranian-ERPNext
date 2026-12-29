"""Checks for the Tafsili health checks (slice A6): every check finds the problem built for it and stays quiet without.

Run with ``bench --site <site> execute rahparvaz.tafsili.test_health.run_all``. Everything runs in a savepoint in the
test company; ``run_live_check`` only reads the real companies.
"""

import frappe
from frappe.utils import nowdate

from rahparvaz.memorandum.test_memorandum import _isolated
from rahparvaz.tafsili import health
from rahparvaz.tafsili import layers as rules
from rahparvaz.tafsili.leaves import leaf_text
from rahparvaz.tafsili.sample_data import COMPANY
from rahparvaz.tafsili.test_layers import _group, _leaf, _plain_account, _set_layers
from rahparvaz.tafsili.test_stages import _gl, _party_account, _persons


def run_all():
	results = {}
	for check in (run_checks, run_report_check, run_remainder_check, run_live_check):
		results[check.__name__] = check()
	return results


def _found(check, **filters):
	return health.CHECKS[check](COMPANY, frappe._dict(filters))


def _unchecked(account, **values):
	"""A GL row as a legacy import or an old rule would have left it: no completion, no check."""
	entry = _gl(account, **values)
	entry.flags.skip_tafsili_validation = True
	return entry.insert(ignore_permissions=True)


@_isolated
def run_checks():
	group, leaves, masters = _persons()
	# Start clean: the sample company's own groups may already hold defaults and unconnected masters.
	frappe.db.sql(
		"""update `tabTafsili Group Master` master join `tabTafsili Group` grp on grp.name = master.parent
		set master.default_for_company = 0, master.default_key = null where grp.company = %s""",
		COMPANY,
	)
	frappe.db.set_value(
		"Tafsili Group Master",
		{"parent": group.name, "master_doctype": "Customer"},
		{"default_for_company": 1, "default_key": "x" * 8},
	)
	receivable = _party_account("Zz Health Receivable", "Receivable")
	_set_layers(receivable, {1: (1, [(group.name, rules.ALL, [])])})
	customer = masters["customer"]

	# postings outside the rules: a mandatory layer left empty; a leaf the layer does not allow any more
	_unchecked(receivable, party_type="Customer", party=customer)
	findings = _found("postings_outside_rules")
	assert any(
		f["account"] == receivable and "mandatory" in f["detail"] and f["count"] == 1 for f in findings
	), findings
	other = _leaf(COMPANY, _group(COMPANY, "9901", "health other").name, "1", "elsewhere").name
	_unchecked(receivable, party_type="Customer", party=customer, tafsili_1=other)
	assert any(
		f["object"] == other and "not allowed" in f["detail"] for f in _found("postings_outside_rules")
	)

	# party and leaf disagree: the customer is connected to one leaf, the posting carries another of the group
	_unchecked(receivable, party_type="Customer", party=customer, tafsili_1=leaves["loose"])
	mismatches = _found("party_vs_leaf")
	assert any(f["object"] == customer and f["count"] == 1 for f in mismatches), mismatches
	named = [leaf_text(leaves["customer"]), leaf_text(leaves["loose"])]
	assert all(" - " in text and text in str(mismatches) for text in named), (
		"accounts are named by code and title"
	)
	_unchecked(receivable, party_type="Customer", party=customer, tafsili_1=leaves["customer"])
	assert len(_found("party_vs_leaf")) == len(mismatches), "a posting that agrees is not reported"

	# masters without a leaf (default group), not counting a recorded "None"
	third = frappe.get_all(
		"Customer",
		filters={"name": ["not in", [masters["customer"], masters["customer_b"]]]},
		pluck="name",
		limit=1,
	)[0]
	assert any(group.name == f["object"] for f in _found("masters_without_leaf"))
	for name in frappe.get_all("Customer", pluck="name"):
		if not frappe.db.exists(
			"Tafsili Leaf Reference",
			{"tafsili_group": group.name, "reference_doctype": "Customer", "reference_name": name},
		):
			frappe.get_doc(
				{
					"doctype": "Tafsili Connection Skip",
					"company": COMPANY,
					"master_doctype": "Customer",
					"master_name": name,
				}
			).insert(ignore_permissions=True)
	assert not any(group.name == f["object"] for f in _found("masters_without_leaf")), (
		"a recorded None is not a gap"
	)
	assert third

	# leaves without a master (a connected group), duplicate titles, master/leaf state
	assert any(group.name == f["object"] for f in _found("leaves_without_master")), (
		"the loose leaf points to no master"
	)
	_leaf(COMPANY, group.name, "20", "علی رضایی")
	_leaf(COMPANY, group.name, "21", "علي رضایی")
	assert any("رضایی" in f["detail"] and f["count"] == 2 for f in _found("duplicate_titles")), (
		"Arabic yeh is the same name"
	)
	if frappe.get_meta("Customer").has_field("disabled"):
		frappe.db.set_value("Customer", customer, "disabled", 1)
		assert any(f["object"] == leaves["customer"] for f in _found("master_state"))
		frappe.db.set_value("Customer", customer, "disabled", 0)

	# system accounts, contrary balances, dormant leaves, a group of another company
	system = _plain_account(COMPANY, "Zz Health Round Off")
	frappe.db.set_value("Company", COMPANY, "round_off_account", system)
	_set_layers(system, {1: (1, [(group.name, rules.ALL, [])])})
	assert any(f["account"] == system for f in _found("system_accounts"))
	_unchecked(
		receivable, credit=500, debit=0, party_type="Customer", party=customer, tafsili_1=leaves["customer_b"]
	)
	assert any(
		f["object"] == leaves["customer_b"] and f["amount"] == -500 for f in _found("contrary_balances")
	)
	frappe.db.set_value("Tafsili Leaf", leaves["customer_b"], "disabled", 1)
	assert any(f["object"] == leaves["customer_b"] for f in _found("dormant_with_balance"))
	other_company = frappe.db.get_value("Company", {"name": ["!=", COMPANY]}, "name")
	foreign = _group(other_company, "9902", "health foreign")
	frappe.db.sql(
		"""insert into `tabAccount Tafsili Target` (name, parent, parenttype, parentfield, layer_number, tafsili_group, leaf_scope)
		values ('ZZ-HEALTH-T', %s, 'Account', 'tafsili_targets', 1, %s, 'All Leaves')""",
		(receivable, foreign.name),
	)
	assert any(
		f["object"] == foreign.name and f["severity"] == health.ERROR for f in _found("foreign_groups")
	)

	# a cancellation that does not net to zero on the Tafsili account (what a Payment Entry once produced)
	for debit, credit, leaf in ((10, 0, leaves["customer"]), (0, 10, None)):
		_unchecked(
			receivable, voucher_no="ZZ-CANCELLED", is_cancelled=1, debit=debit, credit=credit, tafsili_1=leaf
		)
	assert any(f["object"] == "ZZ-CANCELLED" for f in _found("unbalanced_cancellations"))
	_unchecked(
		receivable,
		voucher_no="ZZ-CANCELLED-OK",
		is_cancelled=1,
		debit=10,
		credit=0,
		tafsili_1=leaves["customer"],
	)
	_unchecked(
		receivable,
		voucher_no="ZZ-CANCELLED-OK",
		is_cancelled=1,
		debit=0,
		credit=10,
		tafsili_1=leaves["customer"],
	)
	assert not any(f["object"] == "ZZ-CANCELLED-OK" for f in _found("unbalanced_cancellations"))

	# refusals, and the run() wrapper: named checks, a cap with a "more" line
	frappe.get_doc(
		{
			"doctype": "Tafsili Refusal Log",
			"company": COMPANY,
			"voucher_type": "Journal Entry",
			"voucher_no": "ZZ",
			"code": "mandatory_no_source",
			"message": "nothing can fill it",
		}
	).insert(ignore_permissions=True, ignore_links=True)
	assert any("mandatory_no_source" in f["detail"] for f in _found("refusals"))
	rows = health.run(COMPANY, only="foreign_groups")
	assert rows and all(row["check"] == "foreign_groups" for row in rows)
	return "ok"


@_isolated
def run_report_check():
	from rahparvaz.rah_parvaz.report.tafsili_health_check.tafsili_health_check import execute

	columns, rows = execute({"company": COMPANY})
	assert {column["fieldname"] for column in columns} >= {
		"severity_label",
		"check_label",
		"detail",
		"account",
		"object",
	}
	assert all(row["check_label"] and row["severity_label"] for row in rows)
	# Errors first, then warnings, then information.
	ranks = [{"Error": 0, "Warning": 1, "Info": 2}[row["severity"]] for row in rows]
	assert ranks == sorted(ranks)
	return f"{len(rows)} rows"


@_isolated
def run_remainder_check():
	"""The Tafsili level of the trial balance shows what the group's accounts do not cover, so nothing drops out."""
	from erpnext.accounts.utils import get_fiscal_year

	from rahparvaz.rah_parvaz.report.iranian_trial_balance.iranian_trial_balance import execute

	group, leaves, masters = _persons()
	account = _party_account("Zz Remainder Receivable", "Receivable")
	_set_layers(account, {1: (0, [(group.name, rules.ALL, [])])})
	party = {"party_type": "Customer", "party": masters["customer"]}
	_unchecked(account, debit=300, credit=0, tafsili_1=leaves["customer"], **party)
	_unchecked(account, debit=0, credit=50, tafsili_1=leaves["customer_b"], **party)
	_unchecked(account, debit=70, credit=0, **party)  # a posting with no value in the layer: the remainder
	year = get_fiscal_year(nowdate(), company=COMPANY, as_dict=True)
	base = {
		"company": COMPANY,
		"fiscal_year": year.name,
		"from_date": year.year_start_date,
		"to_date": year.year_end_date,
		"column_format": "8",
		"show_zero_values": 0,
		"include_default_book_entries": 1,
	}
	_columns, rows = execute({**base, "report_level": "Tafsili Account", "tafsili_group": group.name})
	by_leaf = {row.get("tafsili_leaf"): row for row in rows[:-1]}
	assert (
		by_leaf[leaves["customer"]]["period_debit"] == 300
		and by_leaf[leaves["customer_b"]]["period_credit"] == 50
	)
	remainder = by_leaf[None]
	assert remainder["period_debit"] == 70 and remainder["account_title"], remainder
	# The Tafsili level adds up to the accounts' own level: the leaves plus the remainder are the account.
	_columns, moein = execute({**base, "report_level": "Moein", "account": account})
	own = next(row for row in moein[:-1] if row.get("account") == account)
	total = rows[-1]
	assert abs(own["period_debit"] - 370) < 0.005 and abs(own["period_credit"] - 50) < 0.005
	# The total of the Tafsili level is exactly the total of the accounts that list the group.
	assert abs(total["period_debit"] - 370) < 0.005 and abs(total["period_credit"] - 50) < 0.005, total
	return "ok"


def run_live_check():
	"""Read-only: every check runs on every real company within a few seconds and without an error."""
	import time

	results = {}
	for company in frappe.get_all("Company", pluck="name"):
		started = time.perf_counter()
		rows = health.run(company)
		results[company] = {"rows": len(rows), "seconds": round(time.perf_counter() - started, 2)}
	return results
