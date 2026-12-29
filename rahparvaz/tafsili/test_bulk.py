"""Checks for the bulk connection tools (slice B3).

Run with ``bench --site <site> execute rahparvaz.tafsili.test_bulk.run_all``. Every check runs in a savepoint in the test
company; the background job is called directly, with a small batch so that batching is exercised.
"""

import frappe

from rahparvaz.memorandum.test_memorandum import _expect_error, _isolated
from rahparvaz.tafsili import bulk, connection
from rahparvaz.tafsili.sample_data import COMPANY
from rahparvaz.tafsili.test_connection import _clear_defaults, _customer, _persons

PREFIX = "Zz Bulk "


def run_all():
	results = {}
	bulk.BACKGROUND = (
		False  # no commits (the checks run in a savepoint) and no queued jobs: the checks call run()
	)
	try:
		for check in (
			run_connect_check,
			run_failure_and_retry_check,
			run_disconnect_check,
			run_create_masters_check,
			run_pairs_check,
		):
			results[check.__name__] = check()
	finally:
		bulk.BACKGROUND = True
	return results


def _customers(count):
	return [_customer(f"{PREFIX}{index:03d} Customer").name for index in range(count)]


@_isolated
def run_connect_check():
	_clear_defaults()
	group = _persons()
	names = _customers(70)
	skipped = names[0]
	connection.apply_connection("Customer", skipped, [{"company": COMPANY, "action": "none"}])
	already = names[1]
	connection.apply_connection(
		"Customer", already, [{"company": COMPANY, "action": "new", "group": group.name}]
	)

	# The preview counts only what a run would do: no leaf in the group yet, no recorded None. It is limited to the
	# test customers by the name list a run can be given (the site has other customers).
	mine = [name for name in names if name not in (skipped, already)]
	assert bulk.unconnected(COMPANY, "Customer", group.name, count=True, names=names) == len(mine)
	preview = bulk.preview_connect(COMPANY, "Customer", group.name)
	assert preview["count"] >= len(mine) and preview["sample"]

	original = bulk.BATCH
	bulk.BATCH = 25  # three batches
	try:
		run_name = bulk.start_connect(COMPANY, "Customer", group.name, names=names)
		assert frappe.db.get_value("Tafsili Bulk Run", run_name, "status") == "Queued"
		bulk.run(run_name)
	finally:
		bulk.BATCH = original
	run = frappe.get_doc("Tafsili Bulk Run", run_name)
	assert (
		run.status == "Completed" and run.total == len(mine) and run.done == len(mine) and run.failed == 0
	), run.as_dict()
	assert run.started_at and run.finished_at
	for name in mine:
		leaf = connection.connections("Customer", name)
		assert len(leaf) == 1 and leaf[0]["title"] == name and leaf[0]["group"] == group.name
	assert not connection.connections("Customer", skipped), "a recorded None is respected"
	assert len(connection.connections("Customer", already)) == 1, "an existing connection is not duplicated"
	# Nothing left: a second run does nothing.
	again = bulk.start_connect(COMPANY, "Customer", group.name, names=names)
	bulk.run(again)
	assert frappe.db.get_value("Tafsili Bulk Run", again, "total") == 0
	# A cancelled run stops before its first batch.
	more = _customers(3)[0:0] or [_customer(f"{PREFIX}late Customer").name]
	cancelled = bulk.start_connect(COMPANY, "Customer", group.name, names=more)
	bulk.cancel(cancelled)
	bulk.run(cancelled)  # a cancelled run is not Queued any more: nothing happens
	assert not connection.connections("Customer", more[0])
	assert frappe.db.get_value("Tafsili Bulk Run", cancelled, "status") == "Cancelled"
	return "ok"


@_isolated
def run_failure_and_retry_check():
	_clear_defaults()
	group = _persons()
	names = _customers(6)
	frappe.db.set_value(
		"Tafsili Group", group.name, "code_mode", "Manual"
	)  # a leaf now needs a typed code: every creation fails
	run_name = bulk.start_connect(COMPANY, "Customer", group.name, names=names)
	bulk.run(run_name)
	run = frappe.get_doc("Tafsili Bulk Run", run_name)
	assert run.status == "Completed with failures" and run.failed == 6 and run.done == 0
	assert {row.master_name for row in run.failures} == set(
		names
	) and "Leaf Code is required" in run.failures[0].message
	assert not any(connection.connections("Customer", name) for name in names), (
		"a failed master leaves nothing behind"
	)
	# Fixing the cause and retrying finishes the job.
	frappe.db.set_value("Tafsili Group", group.name, "code_mode", "Auto number")
	retried = bulk.retry(run_name)
	bulk.run(retried)
	second = frappe.get_doc("Tafsili Bulk Run", retried)
	assert second.status == "Completed" and second.done == 6 and not second.failures
	assert all(len(connection.connections("Customer", name)) == 1 for name in names)
	_expect_error(lambda: bulk.retry(retried), "Nothing failed")
	return "ok"


@_isolated
def run_disconnect_check():
	_clear_defaults()
	group = _persons()
	names = _customers(5)
	run_name = bulk.start_connect(COMPANY, "Customer", group.name, names=names)
	bulk.run(run_name)
	leaves = [connection.connections("Customer", name)[0]["leaf"] for name in names]
	off = bulk.start_disconnect(
		COMPANY, "Customer", group.name, [*names[:3], _customer(f"{PREFIX}never Customer").name]
	)
	bulk.run(off)
	run = frappe.get_doc("Tafsili Bulk Run", off)
	assert run.done == 3 and run.skipped == 1 and run.status == "Completed", run.as_dict()
	assert all(frappe.db.exists("Tafsili Leaf", leaf) for leaf in leaves), "the accounts stay"
	assert not any(connection.connections("Customer", name) for name in names[:3])
	assert all(connection.connections("Customer", name) for name in names[3:])
	return "ok"


@_isolated
def run_create_masters_check():
	_clear_defaults()
	from rahparvaz.tafsili.test_layers import _group, _leaf

	group = _group(
		COMPANY,
		"9801",
		"bulk masters",
		masters=[
			{"master_doctype": "Customer"},
			{"master_doctype": "Employee"},
			{"master_doctype": "Cost Center"},
		],
	)
	leaves = [_leaf(COMPANY, group.name, str(index + 1), f"{PREFIX}leaf {index}").name for index in range(4)]
	run_name = bulk.start_create_masters(COMPANY, "Customer", group.name)
	bulk.run(run_name)
	run = frappe.get_doc("Tafsili Bulk Run", run_name)
	assert run.done == 4 and run.status == "Completed", run.as_dict()
	assert all(frappe.db.exists("Customer", {"customer_name": f"{PREFIX}leaf {index}"}) for index in range(4))
	centers = bulk.start_create_masters(COMPANY, "Cost Center", group.name)
	bulk.run(centers)
	assert frappe.db.get_value("Tafsili Bulk Run", centers, ["done", "status"]) == (4, "Completed")
	# Employees need their own form: nothing is made, each account is listed with the reason.
	employees = bulk.start_create_masters(COMPANY, "Employee", group.name)
	bulk.run(employees)
	listed = frappe.get_doc("Tafsili Bulk Run", employees)
	assert (
		listed.skipped == 4
		and listed.done == 0
		and {row.master_name for row in listed.failures} == set(leaves)
	)
	return "ok"


@_isolated
def run_pairs_check():
	_clear_defaults()
	from rahparvaz.tafsili.test_layers import _leaf

	group = _persons()
	ali = _customer(f"{PREFIX}علي رضایی")  # Arabic yeh
	sara = _customer(f"{PREFIX}Sara Smith")
	_customer(f"{PREFIX}Nobody Here")
	leaf_ali = _leaf(COMPANY, group.name, "1", f"{PREFIX}علی رضایی")
	leaf_sara = _leaf(COMPANY, group.name, "2", f"{PREFIX}sara smith")
	_leaf(COMPANY, group.name, "3", f"{PREFIX}twin")
	_leaf(COMPANY, group.name, "4", f"{PREFIX}twin")
	twin = _customer(f"{PREFIX}twin")
	pairs = [
		pair
		for pair in bulk.propose_pairs(COMPANY, "Customer", group.name)
		if pair["master"].startswith(PREFIX)
	]
	by_master = {pair["master"]: pair for pair in pairs}
	assert by_master[ali.name]["leaf"] == leaf_ali.name, "yeh and kaf do not matter"
	assert by_master[sara.name]["leaf"] == leaf_sara.name, "case does not matter"
	assert twin.name not in by_master, "a title that two accounts share is ambiguous: left to a person"
	assert f"{PREFIX}Nobody Here" not in by_master
	result = bulk.apply_pairs(COMPANY, "Customer", group.name, [by_master[ali.name], by_master[sara.name]])
	assert result == {"linked": 2, "failed": []}
	assert connection.connections("Customer", ali.name)[0]["leaf"] == leaf_ali.name
	again = [
		pair
		for pair in bulk.propose_pairs(COMPANY, "Customer", group.name)
		if pair["master"].startswith(PREFIX)
	]
	assert ali.name not in {pair["master"] for pair in again}, "linked pairs are not proposed twice"
	failed = bulk.apply_pairs(
		COMPANY, "Customer", group.name, [{"leaf": leaf_sara.name, "master": "no such customer"}]
	)
	assert failed["linked"] == 0 and failed["failed"]
	return "ok"
