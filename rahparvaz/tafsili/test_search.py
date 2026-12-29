"""Checks for the Tafsili search and code typing (slice A5): ordering, codes with or without the slash, Persian
normalisation, and the 100,000-leaf benchmark (design 9: below 30 ms per keystroke).

Run with ``bench --site <site> execute rahparvaz.tafsili.test_search.run_all``; the benchmark with
``rahparvaz.tafsili.test_search.benchmark`` (it prints the timings and rolls everything back).
"""

import time
from unittest.mock import patch

import frappe

from rahparvaz.memorandum.test_memorandum import _isolated
from rahparvaz.tafsili import layers as rules
from rahparvaz.tafsili.sample_data import COMPANY
from rahparvaz.tafsili.test_layers import _group, _leaf, _plain_account, _set_layers

LIMIT_MS = 30
NAMES = ("علی", "محمد", "فاطمه", "حسین", "زهرا", "رضا", "مریم", "احمد", "سارا", "مهدی", "نرگس", "کاوه")
FAMILIES = ("رضایی", "کریمی", "احمدی", "موسوی", "حسینی", "قاسمی", "نوری", "صادقی")


def run_all():
	results = {check.__name__: check() for check in (run_normalization_check, run_search_check)}
	timings = benchmark()
	slow = {label: ms for label, (ms, _found) in timings.items() if ms > LIMIT_MS}
	assert not slow, f"slower than {LIMIT_MS} ms at 100,000 leaves: {slow}"
	results["benchmark_ms"] = {label: ms for label, (ms, _found) in timings.items()}
	return results


def run_normalization_check():
	from rahparvaz.tafsili.text import normalize_digits, normalize_text, title_key

	assert normalize_digits("۹۸۰۱/۱٥") == "9801/15", "Persian and Arabic-Indic digits"
	assert normalize_text("  علي   كريمي ") == normalize_text("علی کریمی") == "علی کریمی", (
		"Arabic yeh and kaf"
	)
	assert normalize_text("می‌خواهم") == normalize_text("می خواهم") == "می خواهم", (
		"the zero-width non-joiner is a space"
	)
	assert normalize_text("شعبه ۱۲") == "شعبه 12"
	assert normalize_text("كَتَبَ") == normalize_text("کتب"), "diacritics"
	assert normalize_text("ABC Ltd") == "abc ltd"
	assert len(title_key("ا" * 300)) == 140
	return "ok"


@_isolated
def run_search_check():
	company = COMPANY
	big = _group(company, "9801", "search a")
	small = _group(company, "98", "search b")
	codes = {}
	for code, title in (
		("1", "مشتری یک"),
		("2", "دوم"),
		("10", "ده"),
		("15", "پانزده"),
		("100", "صد"),
		("20", "شعبه 15 تهران"),
		("30", "علی"),
		("31", "علي رضایی"),
		("32", "كريم زاده"),
		("33", "می‌خواهم"),
		("34", "شعبه ۱۲"),
	):
		codes[code] = _leaf(company, big.name, code, title).name
	zero = _leaf(company, big.name, "0007", "صفر هفت").name
	other = _leaf(company, small.name, "15", "در گروه دیگر").name
	account = _plain_account(company, "Zz Search Check")
	_set_layers(account, {1: (0, [(big.name, rules.ALL, []), (small.name, rules.ALL, [])])})

	def found(text, start=0, page_len=20):
		return [name for name, _label in rules.search_leaves(account, 1, text, start, page_len)]

	def labels(text):
		return [label for _name, label in rules.search_leaves(account, 1, text, 0, 50)]

	# Numeric order, not text order, and the label carries the code and the title.
	everything = found("")
	assert everything.index(codes["2"]) < everything.index(codes["10"]) < everything.index(codes["100"])
	assert labels("")[0].startswith("98/") or labels("")[0].startswith("9801/")
	# A code with the slash, in Persian digits, and without it (every split of the digits).
	assert found("9801/15") == [codes["15"]]
	assert found("۹۸۰۱/۱۵") == [codes["15"]]
	assert found("9801/1")[:4] == [codes["1"], codes["10"], codes["15"], codes["100"]]
	assert found("980115")[0] == codes["15"], "group 9801, leaf 15"
	assert found("9815")[0] == other, "group 98, leaf 15"
	assert found("98/15") == [other, codes["15"]], (
		"a group code typed as a prefix lists the exact group first"
	)
	# The leaf code itself, and a leading zero (0007 is number 7).
	assert found("15")[:2] == [other, codes["15"]] or found("15")[:2] == [codes["15"], other]
	assert found("0007") == [zero]
	# Best matches first: a code before a text inside a title ("شعبه 15 تهران" contains 15).
	order = found("15")
	assert order.index(codes["15"]) < order.index(codes["20"])
	# Titles: Arabic letters, the zero-width non-joiner, Persian digits all match.
	assert found("علی")[0] == codes["30"] and codes["31"] in found("علی")
	assert codes["31"] in found("علي رضایی") and codes["31"] in found("رضایی"), "a word inside a title"
	assert codes["32"] in found("کریم"), "kaf and yeh"
	assert found("می خواهم") == [codes["33"]]
	assert found("12") == [codes["34"]] or codes["34"] in found("12")
	# The exact name is always found (the link control validates a pick by searching its name).
	assert found(codes["15"]) == [codes["15"]]
	# Paging across groups, a disabled group and a disabled leaf drop out.
	first = found("", 0, 5)
	assert len(first) == 5 and found("", 5, 5)[0] not in first
	frappe.db.set_value("Tafsili Leaf", codes["1"], "disabled", 1)
	rules.clear_cache()
	assert codes["1"] not in found("")
	small.reload()
	small.disabled = 1
	small.save(ignore_permissions=True)
	assert other not in found("15")
	# Only Selected / All Except Selected still apply.
	small.disabled = 0
	small.save(ignore_permissions=True)
	_set_layers(
		account,
		{1: (0, [(big.name, rules.ONLY, [codes["2"], codes["10"]]), (small.name, rules.EXCEPT, [other])])},
	)
	assert found("") == [codes["2"], codes["10"]]
	assert found("15") == []
	# What a person types in the cell stands for one account when only one matches.
	_set_layers(account, {1: (0, [(big.name, rules.ALL, []), (small.name, rules.ALL, [])])})
	assert rules.resolve_leaf(account, 1, "980115") == codes["15"], "without the slash"
	assert rules.resolve_leaf(account, 1, "۹۸۰۱/۱۵") == codes["15"], "Persian digits with the slash"
	assert rules.resolve_leaf(account, 1, "9801/15 - پانزده") == codes["15"], (
		"a label read back from the list"
	)
	assert rules.resolve_leaf(account, 1, "9815") == other
	assert rules.resolve_leaf(account, 1, "98") is None, "ambiguous: every leaf of two groups"
	# A small group is read for any text even when the groups together are large; a large one goes through the word index.
	_leaf(company, small.name, "16", "شرکت آب و برق")
	with patch.object(rules, "_large_leaf_table", return_value=True), patch.object(rules, "LARGE", 5):
		rules.clear_cache()
		assert not rules._large_group(small.name) and rules._large_group(big.name)
		assert [label for label in labels("آب") if "آب و برق" in label], "a word of two letters"
		assert [label for label in labels("رکت") if "آب و برق" in label], "a text inside a word"
		assert rules._contains_phase("آب", big.name) is None
		assert "match(" in rules._contains_phase("رضا", big.name)[0]
	rules.clear_cache()
	return "ok"


def _bulk(group, count, start=1):
	"""Insert ``count`` leaves straight into the table (the way an import would), numbered from ``start``."""
	from rahparvaz.tafsili.text import title_key

	now = frappe.utils.now()
	for offset in range(0, count, 5000):
		rows = []
		for number in range(start + offset, start + min(offset + 5000, count)):
			title = f"{NAMES[number % len(NAMES)]} {FAMILIES[(number // 7) % len(FAMILIES)]} {number}"
			rows.append(
				(
					f"zzb{number:07d}",
					now,
					now,
					"Administrator",
					"Administrator",
					COMPANY,
					group,
					str(number),
					number,
					title,
					title_key(title),
				)
			)
		frappe.db.sql(
			"""insert into `tabTafsili Leaf`
			(name, creation, modified, modified_by, owner, company, tafsili_group, leaf_code, code_number, leaf_title, title_key)
			values """
			+ ", ".join(["(%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)"] * len(rows)),
			[value for row in rows for value in row],
		)


def _timed(account, text, repeat=5):
	best = None
	for _attempt in range(repeat):
		started = time.perf_counter()
		rows = rules.search_leaves(account, 1, text, 0, 20)
		elapsed = (time.perf_counter() - started) * 1000
		best = elapsed if best is None else min(best, elapsed)
	return round(best, 1), len(rows)


def benchmark(count=100000):
	"""Search times per keystroke at ``count`` leaves in one group (best of five, ms).

	The full-text index only sees committed rows, so this one commits its rows and removes them again.
	"""
	frappe.db.rollback()
	group = account = None
	# Deleted rows stay in a full-text index until it is optimised; earlier runs of this benchmark leave some.
	frappe.db.sql("optimize table `tabTafsili Leaf`")
	try:
		group = _group(COMPANY, "9801", "benchmark")
		account = _plain_account(COMPANY, "Zz Search Benchmark")
		_set_layers(account, {1: (0, [(group.name, rules.ALL, [])])})
		frappe.db.commit()
		_bulk(group.name, count)
		frappe.db.commit()
		frappe.db.sql("analyze table `tabTafsili Leaf`")
		rules.clear_cache()
		timings = {}
		for label, text in (
			("empty", ""),
			("one digit", "1"),
			("code prefix", "12345"),
			("slashless", "98012345"),
			("slash", "9801/12345"),
			("title word", "علی"),
			("title two words", "علی رضایی"),
			("family name only", "رضا"),
			("number in title", "5000"),
			("two letters", "رض"),
		):
			timings[label] = _timed(account, text)
		return timings
	finally:
		frappe.db.rollback()
		if group:
			frappe.db.sql("delete from `tabTafsili Leaf` where tafsili_group = %s", group.name)
			frappe.db.commit()
			frappe.db.sql("delete from `tabAccount Tafsili Target` where tafsili_group = %s", group.name)
			frappe.db.sql("delete from `tabAccount Tafsili Layer` where parent = %s", account or "")
			frappe.delete_doc("Account", account, force=True, ignore_permissions=True) if account else None
			frappe.delete_doc("Tafsili Group", group.name, force=True, ignore_permissions=True)
			frappe.db.commit()
			frappe.db.sql("optimize table `tabTafsili Leaf`")
