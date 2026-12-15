"""صورت جریان‌های نقدی: the statement of cash flows (Iranian Accounting Standard 2; the Audit Organization's model statements).
HK-A10 in docs/hamkaran_gap_analysis.md.

* **Cash** is the ledger accounts of account type Cash or Bank.
* **Items.** Every other account carries a cash-flow item (``ITEM_FIELD``), inherited Kol → Moein with its own "own" tick. An
  item belongs to one activity and gives a receipts and a payments line, chosen by the direction of the cash; operations and
  income tax show one net line each.
* **Split rule.** A voucher's net cash movement is shared over its non-cash rows on the other side, in proportion to their
  amounts. Rows on the same side as the cash (a bank fee) take no share; cash rows on both sides net out, so a transfer between
  cash accounts is no flow.
* **Overrides.** A Journal Entry row or a Payment Entry can name the item itself (the same field), for what the account cannot
  tell: paying for an asset through a supplier's account.
* **Look-through accounts** (``LOOK_THROUGH_FIELD``): the cheque accounts. Cash that moves against one of them on a row naming a
  cheque is classified by the cheque's first step: that Payment Entry's own item, otherwise its party account's.
* **Exchange-rate effect:** the cash rows of Exchange Rate Revaluation and Exchange Gain Or Loss entries, outside the activities.
* **Unclassified** is what is left of the change in cash, so the statement always ties to the cash balances; the statement
  names the accounts that caused it. The balances follow the Statement of Financial Position: a closing document counts from the
  company's next opening on.
"""

import frappe
from frappe import _
from frappe.utils import cint, flt, getdate

from rahparvaz.financial_reporting import inheritance
from rahparvaz.financial_reporting.equity import ACTIVITY_SQL, NOT_ACCOUNT_CLOSING_SQL, latest_reopening
from rahparvaz.financial_reporting.statements import TOLERANCE, UNITS, _scale, statement_years
from rahparvaz.rah_parvaz.doctype.financial_reporting_profile.financial_reporting_profile import (
	get_reporting_profile,
)

ITEM_FIELD = "rahparvaz_cash_flow_item"
LOOK_THROUGH_FIELD = "rahparvaz_cash_look_through"
OWN_FIELD = "rahparvaz_own_cash_flow"
INHERITED_FIELDS = (ITEM_FIELD, LOOK_THROUGH_FIELD)
CASH_ACCOUNT_TYPES = ("Cash", "Bank")
# Journal Entry types whose cash rows are the effect of exchange-rate changes, not flows.
EXCHANGE_TYPES = ("Exchange Rate Revaluation", "Exchange Gain Or Loss")

OPERATING, INVESTING, FINANCING = "operating", "investing", "financing"
ACTIVITIES = (OPERATING, INVESTING, FINANCING)
OPERATIONS = "Operations"
# (item, activity, receipts line, payments line); a net item has one line for both directions.
ITEMS = (
	(OPERATIONS, OPERATING, "نقد حاصل از عملیات", None),
	("Income Tax", OPERATING, "پرداخت‌های نقدی بابت مالیات بر درآمد", None),
	(
		"Property, Plant and Equipment",
		INVESTING,
		"دریافت‌های نقدی حاصل از فروش دارایی‌های ثابت مشهود",
		"پرداخت‌های نقدی برای خرید دارایی‌های ثابت مشهود",
	),
	(
		"Assets Held for Sale",
		INVESTING,
		"دریافت‌های نقدی حاصل از فروش دارایی‌های غیرجاری نگهداری‌شده برای فروش",
		"پرداخت‌های نقدی بابت دارایی‌های غیرجاری نگهداری‌شده برای فروش",
	),
	(
		"Intangible Assets",
		INVESTING,
		"دریافت‌های نقدی حاصل از فروش دارایی‌های نامشهود",
		"پرداخت‌های نقدی برای خرید دارایی‌های نامشهود",
	),
	(
		"Investment Property",
		INVESTING,
		"دریافت‌های نقدی حاصل از فروش سرمایه‌گذاری در املاک",
		"پرداخت‌های نقدی برای تحصیل سرمایه‌گذاری در املاک",
	),
	(
		"Long-term Investments",
		INVESTING,
		"دریافت‌های نقدی حاصل از فروش سرمایه‌گذاری‌های بلندمدت",
		"پرداخت‌های نقدی برای تحصیل سرمایه‌گذاری‌های بلندمدت",
	),
	(
		"Short-term Investments",
		INVESTING,
		"دریافت‌های نقدی حاصل از فروش سرمایه‌گذاری‌های کوتاه‌مدت",
		"پرداخت‌های نقدی برای تحصیل سرمایه‌گذاری‌های کوتاه‌مدت",
	),
	(
		"Loans Granted",
		INVESTING,
		"دریافت‌های نقدی حاصل از استرداد تسهیلات اعطایی به دیگران",
		"پرداخت‌های نقدی بابت تسهیلات اعطایی به دیگران",
	),
	(
		"Dividends Received",
		INVESTING,
		"دریافت‌های نقدی حاصل از سود سهام",
		"پرداخت‌های نقدی بابت سود سهام دریافتی",
	),
	(
		"Interest Received",
		INVESTING,
		"دریافت‌های نقدی حاصل از سود سایر سرمایه‌گذاری‌ها و سپرده‌ها",
		"پرداخت‌های نقدی بابت سود سایر سرمایه‌گذاری‌ها",
	),
	(
		"Share Capital",
		FINANCING,
		"دریافت‌های نقدی حاصل از افزایش سرمایه",
		"پرداخت‌های نقدی بابت کاهش سرمایه",
	),
	("Share Premium", FINANCING, "دریافت‌های نقدی حاصل از صرف سهام", "پرداخت‌های نقدی بابت صرف سهام"),
	(
		"Treasury Shares",
		FINANCING,
		"دریافت‌های نقدی حاصل از فروش سهام خزانه",
		"پرداخت‌های نقدی برای خرید سهام خزانه",
	),
	("Borrowings", FINANCING, "دریافت‌های نقدی حاصل از تسهیلات", "پرداخت‌های نقدی بابت اصل تسهیلات"),
	("Interest Paid", FINANCING, "دریافت‌های نقدی بابت سود تسهیلات", "پرداخت‌های نقدی بابت سود تسهیلات"),
	(
		"Lease Liabilities",
		FINANCING,
		"دریافت‌های نقدی بابت اجاره",
		"پرداخت‌های نقدی بابت اصل و سود اقساط اجاره",
	),
	("Dividends Paid", FINANCING, "دریافت‌های نقدی بابت سود سهام پرداختنی", "پرداخت‌های نقدی بابت سود سهام"),
)
ITEM_NAMES = tuple(item for item, *_rest in ITEMS)
ITEM_ACTIVITY = {item: activity for item, activity, *_rest in ITEMS}

TITLE = "صورت جریان‌های نقدی"
HEADINGS = {
	OPERATING: "جریان‌های نقدی حاصل از فعالیت‌های عملیاتی",
	INVESTING: "جریان‌های نقدی حاصل از فعالیت‌های سرمایه‌گذاری",
	FINANCING: "جریان‌های نقدی حاصل از فعالیت‌های تأمین مالی",
}
NETS = {
	OPERATING: "جریان خالص ورود (خروج) نقد حاصل از فعالیت‌های عملیاتی",
	INVESTING: "جریان خالص ورود (خروج) نقد حاصل از فعالیت‌های سرمایه‌گذاری",
	FINANCING: "جریان خالص ورود (خروج) نقد حاصل از فعالیت‌های تأمین مالی",
}
BEFORE_FINANCING = "جریان خالص ورود (خروج) نقد قبل از فعالیت‌های تأمین مالی"
UNCLASSIFIED = "unclassified"
UNCLASSIFIED_LABEL = "جریان‌های نقدی طبقه‌بندی‌نشده"
NET_CHANGE = "خالص افزایش (کاهش) در موجودی نقد"
OPENING_CASH = "مانده موجودی نقد در ابتدای سال"
EXCHANGE = "exchange"
EXCHANGE_LABEL = "تأثیر تغییرات نرخ ارز"
CLOSING_CASH = "مانده موجودی نقد در پایان سال"
RECEIPTS, PAYMENTS = "in", "out"


def line_key(item, direction):
	"""The statement line of an item's cash in ``direction``: a net item has one."""
	net = next(payments is None for name, _a, _r, payments in ITEMS if name == item)
	return f"{item}:net" if net else f"{item}:{direction}"


def line_labels():
	"""{line key: caption} in the model statement's order, activity by activity."""
	labels = {}
	for item, _activity, receipts, payments in ITEMS:
		if payments is None:
			labels[f"{item}:net"] = receipts
		else:
			labels[f"{item}:{RECEIPTS}"] = receipts
			labels[f"{item}:{PAYMENTS}"] = payments
	return labels


# --- Account settings -------------------------------------------------------------------------------------------------------


def apply_inheritance(doc, method=None):
	"""Account ``validate``: the cash-flow item and look-through tick come from the parent account unless set on this one."""
	inheritance.inherit_fields(doc, INHERITED_FIELDS, OWN_FIELD)


def propagate(doc, method=None):
	"""Account ``on_update``: the accounts below a group that follow it take its cash-flow settings."""
	inheritance.propagate_fields(doc, INHERITED_FIELDS, OWN_FIELD)


# --- Ledger -----------------------------------------------------------------------------------------------------------------


def cash_accounts(company):
	return set(
		frappe.get_all(
			"Account",
			filters={
				"company": company,
				"is_group": 0,
				"account_type": ("in", CASH_ACCOUNT_TYPES),
				"is_memorandum": 0,
			},
			pluck="name",
		)
	)


def cash_balance(company, day, accounts, start=False):
	"""{account: balance} of the cash accounts at the end of ``day``, or at its start after its opening documents."""
	if not accounts:
		return {}
	day = getdate(day)
	dated = (
		"(gle.posting_date < %(day)s or (gle.posting_date = %(day)s and gle.is_opening = 'Yes'))"
		if start
		else "gle.posting_date <= %(day)s"
	)
	return dict(
		frappe.db.sql(
			f"""select gle.account, sum(gle.debit - gle.credit) from `tabGL Entry` gle
			where gle.company = %(company)s and gle.is_cancelled = 0 and gle.account in %(accounts)s
				and {dated} and {NOT_ACCOUNT_CLOSING_SQL}
				and (coalesce(gle.voucher_subtype, '') != 'Closing Entry' or gle.posting_date <= %(reopened)s)
			group by gle.account""",
			{
				"company": company,
				"day": day,
				"accounts": tuple(accounts),
				"reopened": latest_reopening(company, day),
			},
		)
	)


def _voucher_rows(company, from_date, to_date, cash):
	"""{(voucher type, voucher no): {"subtype", "rows": [(account, debit - credit, item, cheque)]}} of the period's vouchers that
	move cash. Journal Entries give their own rows (each may name an item or a cheque); a Payment Entry's item and cheque apply
	to all of its rows."""
	params = {"company": company, "from_date": from_date, "to_date": to_date, "cash": tuple(cash)}
	vouchers = {}
	for voucher_type, voucher_no, subtype, account, amount in frappe.db.sql(
		f"""select gle.voucher_type, gle.voucher_no, max(gle.voucher_subtype), gle.account, sum(gle.debit - gle.credit)
		from `tabGL Entry` gle
		inner join (
			select distinct gle.voucher_type, gle.voucher_no from `tabGL Entry` gle
			where gle.company = %(company)s and gle.is_cancelled = 0 and gle.account in %(cash)s
				and gle.posting_date between %(from_date)s and %(to_date)s and {ACTIVITY_SQL}
		) moved on moved.voucher_type = gle.voucher_type and moved.voucher_no = gle.voucher_no
		where gle.company = %(company)s and gle.is_cancelled = 0 and gle.posting_date between %(from_date)s and %(to_date)s
			and {ACTIVITY_SQL}
		group by gle.voucher_type, gle.voucher_no, gle.account""",
		params,
	):
		voucher = vouchers.setdefault((voucher_type, voucher_no), {"subtype": subtype, "rows": []})
		voucher["subtype"] = voucher["subtype"] or subtype
		voucher["rows"].append((account, flt(amount), None, None))

	journals = [no for kind, no in vouchers if kind == "Journal Entry"]
	if journals:
		by_entry = {}
		for parent, account, amount, item, cheque in frappe.db.sql(
			f"""select parent, account, debit - credit, {ITEM_FIELD}, cheque from `tabJournal Entry Account`
			where parenttype = 'Journal Entry' and parent in %(names)s order by idx""",
			{"names": tuple(journals)},
		):
			by_entry.setdefault(parent, []).append((account, flt(amount), item or None, cheque or None))
		for name, rows in by_entry.items():
			vouchers[("Journal Entry", name)]["rows"] = rows
	payments = [no for kind, no in vouchers if kind == "Payment Entry"]
	if payments:
		for name, item, cheque in frappe.db.sql(
			f"""select name, {ITEM_FIELD}, cheque from `tabPayment Entry` where name in %(names)s""",
			{"names": tuple(payments)},
		):
			if item or cheque:
				voucher = vouchers[("Payment Entry", name)]
				voucher["rows"] = [
					(account, amount, item or None, cheque or None)
					for account, amount, *_r in voucher["rows"]
				]
	return vouchers


class Classifier:
	"""The item of a counter row: its own, its cheque's first step's, or its account's."""

	def __init__(self, company):
		self.company = company
		self.accounts = {
			row.name: row
			for row in frappe.get_all(
				"Account", filters={"company": company}, fields=["name", ITEM_FIELD, LOOK_THROUGH_FIELD]
			)
		}
		self.cheques = {}

	def account_item(self, account):
		row = self.accounts.get(account)
		item = row and row.get(ITEM_FIELD)
		return item if item in ITEM_NAMES else None

	def item(self, account, item=None, cheque=None):
		if item in ITEM_NAMES:
			return item
		row = self.accounts.get(account)
		if row and cint(row.get(LOOK_THROUGH_FIELD)) and cheque:
			return self.cheque_item(cheque) or self.account_item(account)
		return self.account_item(account)

	def cheque_item(self, cheque):
		if cheque not in self.cheques:
			self.cheques[cheque] = self._first_step_item(cheque)
		return self.cheques[cheque]

	def _first_step_item(self, cheque):
		doc = frappe.db.get_value(
			"Cheque",
			cheque,
			["company", "cheque_type", "party_type", "party", "opening_voucher_type", "opening_voucher"],
			as_dict=True,
		)
		if not doc:
			return None
		if doc.opening_voucher_type == "Payment Entry" and doc.opening_voucher:
			step = frappe.db.get_value(
				"Payment Entry",
				doc.opening_voucher,
				[ITEM_FIELD, "payment_type", "paid_from", "paid_to"],
				as_dict=True,
			)
			if step:
				if step.get(ITEM_FIELD) in ITEM_NAMES:
					return step.get(ITEM_FIELD)
				return self.account_item(step.paid_from if step.payment_type == "Receive" else step.paid_to)
		if doc.party_type and doc.party:
			from erpnext.accounts.party import get_party_account

			return self.account_item(get_party_account(doc.party_type, doc.party, doc.company))
		return None


def flows(company, from_date, to_date, cash=None, classifier=None):
	"""The period's cash flows: {line key: amount}, the exchange-rate effect, and {account: amount} left unclassified."""
	cash = cash if cash is not None else cash_accounts(company)
	classifier = classifier or Classifier(company)
	lines, unclassified, exchange = {}, {}, 0.0
	if not cash:
		return lines, exchange, unclassified
	for voucher in _voucher_rows(company, from_date, to_date, cash).values():
		rows = voucher["rows"]
		moved = sum(amount for account, amount, *_r in rows if account in cash)
		if abs(moved) < 0.005:
			continue
		if voucher["subtype"] in EXCHANGE_TYPES:
			exchange += moved
			continue
		# The rows on the other side of the cash: a receipt is credited to them, a payment debited.
		counter = [row for row in rows if row[0] not in cash and row[1] * moved < 0]
		total = sum(abs(row[1]) for row in counter)
		if not total:
			unclassified[None] = unclassified.get(None, 0.0) + moved
			continue
		for account, amount, item, cheque in counter:
			share = moved * abs(amount) / total
			found = classifier.item(account, item, cheque)
			if found is None:
				unclassified[account] = unclassified.get(account, 0.0) + share
				continue
			key = line_key(found, RECEIPTS if share > 0 else PAYMENTS)
			lines[key] = lines.get(key, 0.0) + share
	return lines, exchange, unclassified


# --- The statement ----------------------------------------------------------------------------------------------------------


def build(filters):
	"""The statement for ``filters`` (company, fiscal_year, comparative, unit)."""
	filters = frappe._dict(filters or {})
	company = filters.get("company")
	if not company:
		frappe.throw(_("Company is required."))
	frappe.get_doc("Company", company).check_permission("read")
	if not frappe.has_permission("GL Entry", "read"):
		frappe.throw(_("You do not have permission to read accounting entries."), frappe.PermissionError)
	profile = get_reporting_profile(company)
	years = statement_years(
		company, filters.get("fiscal_year"), comparative=bool(cint(filters.get("comparative", 1)))
	)
	unit = filters.get("unit") or profile.reporting_unit or "Million Rial"
	cash = cash_accounts(company)
	classifier = Classifier(company)
	periods = []
	for year in years:
		lines, exchange, unclassified = flows(
			company, year.year_start_date, year.year_end_date, cash, classifier
		)
		periods.append(
			frappe._dict(
				year=year,
				lines=lines,
				exchange=exchange,
				unclassified=unclassified,
				opening=cash_balance(company, year.year_start_date, cash, start=True),
				closing=cash_balance(company, year.year_end_date, cash),
			)
		)
	run = frappe._dict(
		company=company,
		profile=profile,
		title=TITLE,
		years=years,
		unit=unit,
		divisor=UNITS[unit],
		periods=periods,
		cash=cash,
	)
	run.rows = _rows(run)
	run.warnings = _warnings(run)
	return run


def _rounded(run, period):
	"""The period's lines in the statement unit; operations takes the rounding, so the lines foot to the rounded balances."""
	divisor = run.divisor
	opening = sum(_scale(amount, divisor) for amount in period.opening.values())
	closing = sum(_scale(amount, divisor) for amount in period.closing.values())
	exchange = _scale(period.exchange, divisor)
	exact = sum(period.lines.values()) + period.exchange
	unclassified = _scale(sum(period.closing.values()) - sum(period.opening.values()) - exact, divisor)
	lines = {key: _scale(amount, divisor) for key, amount in period.lines.items()}
	operations = f"{OPERATIONS}:net"
	lines[operations] = (
		closing
		- opening
		- exchange
		- unclassified
		- sum(amount for key, amount in lines.items() if key != operations)
	)
	return frappe._dict(
		lines=lines, opening=opening, closing=closing, exchange=exchange, unclassified=unclassified
	)


def _row(key, label, amounts, bold=False, heading=False):
	return frappe._dict(key=key, label=label, amounts=amounts, bold=bold, is_heading=heading)


def _rows(run):
	labels = line_labels()
	overrides = {row.reference_code: row.label for row in run.profile.labels}
	rounded = [_rounded(run, period) for period in run.periods]

	def amounts(get):
		return [get(period) for period in rounded]

	def shown(values):
		return any(abs(value) >= 1 for value in values)

	rows, nets = [], {}
	for activity in ACTIVITIES:
		rows.append(
			_row(
				f"heading:{activity}",
				overrides.get(f"CF_{activity.upper()}") or HEADINGS[activity],
				[],
				heading=True,
			)
		)
		keys = [key for key in labels if ITEM_ACTIVITY[key.split(":")[0]] == activity]
		for key in keys:
			values = amounts(lambda period, key=key: period.lines.get(key, 0))
			if shown(values) or key == f"{OPERATIONS}:net":
				rows.append(_row(key, overrides.get(f"CF_{key}") or labels[key], values))
		nets[activity] = amounts(lambda period, keys=keys: sum(period.lines.get(key, 0) for key in keys))
		rows.append(
			_row(
				f"net:{activity}",
				overrides.get(f"CF_NET_{activity.upper()}") or NETS[activity],
				nets[activity],
				True,
			)
		)
		if activity == INVESTING:
			before = [nets[OPERATING][i] + nets[INVESTING][i] for i in range(len(rounded))]
			rows.append(_row("before_financing", BEFORE_FINANCING, before, True))
	unclassified = amounts(lambda period: period.unclassified)
	if shown(unclassified):
		rows.append(_row(UNCLASSIFIED, UNCLASSIFIED_LABEL, unclassified))
	change = [
		sum(nets[activity][i] for activity in ACTIVITIES) + unclassified[i] for i in range(len(rounded))
	]
	rows.append(_row("net_change", NET_CHANGE, change, True))
	rows.append(_row("opening_cash", OPENING_CASH, amounts(lambda period: period.opening)))
	exchange = amounts(lambda period: period.exchange)
	if shown(exchange):
		rows.append(_row(EXCHANGE, EXCHANGE_LABEL, exchange))
	rows.append(_row("closing_cash", CLOSING_CASH, amounts(lambda period: period.closing), True))
	return rows


def _warnings(run):
	warnings = []
	if not run.cash:
		warnings.append("این شرکت حساب نقد یا بانکی ندارد (نوع حساب Cash یا Bank).")
	accounts = {}
	for period in run.periods:
		for account, amount in period.unclassified.items():
			if abs(amount) >= TOLERANCE:
				accounts[account] = accounts.get(account, 0.0) + abs(amount)
	named = sorted((account for account in accounts if account), key=lambda account: -accounts[account])
	if named:
		warnings.append(
			"گردش وجه نقد این حساب‌ها قلم جریان نقدی ندارد و در «{0}» آمده است: {1}".format(
				UNCLASSIFIED_LABEL, "، ".join(named[:10])
			)
		)
	if None in accounts:
		warnings.append(f"بخشی از گردش وجه نقد طرف مقابلی ندارد و در «{UNCLASSIFIED_LABEL}» آمده است.")
	return warnings
