"""Earnings per share (Iranian Accounting Standard 30; Audit Organization model statements).

Basic earnings per share are the period's result divided by the weighted average number of
ordinary shares outstanding, presented in Rial and split, as Iranian statements are, into
operating and non-operating parts (each net of its share of income tax) and into
continuing and discontinued operations. Diluted earnings per share follow when a year has
dilutive potential ordinary shares.

The tax of continuing operations is allocated between the operating and non-operating
parts in proportion to their profit before tax.
"""

import frappe
from frappe import _
from frappe.utils import date_diff, flt, getdate

from rahparvaz.rah_parvaz.doctype.share_capital_movement.share_capital_movement import RETROSPECTIVE, SIGNS


def weighted_shares(company, from_date, to_date, statement_end=None):
	"""Weighted average ordinary shares outstanding between two dates.

	Bonus issues, splits and consolidations dated up to the end of the statement apply to
	every period presented in full, as if they had happened before its earliest period.
	"""
	from_date, to_date = getdate(from_date), getdate(to_date)
	statement_end = getdate(statement_end or to_date)
	days = date_diff(to_date, from_date) + 1
	total = 0.0
	for movement in frappe.get_all(
		"Share Capital Movement",
		filters={"company": company},
		fields=["movement_date", "movement_type", "number_of_shares"],
	):
		shares = SIGNS[movement.movement_type] * flt(movement.number_of_shares)
		date = getdate(movement.movement_date)
		if movement.movement_type in RETROSPECTIVE:
			if date <= statement_end:
				total += shares
		elif date <= from_date:
			total += shares
		elif date <= to_date:
			total += shares * (date_diff(to_date, date) + 1) / days
	return total


def eps_lines(run):
	"""The earnings-per-share lines of a statement run (amounts in whole Rial per share)."""
	statement_end = max(column.to_date for column in run.columns if column.fiscal_year == run.years[0].name)
	shares = [
		weighted_shares(run.company, column.from_date, column.to_date, statement_end)
		for column in run.columns
	]
	dilution = {row.fiscal_year: row for row in run.profile.get("dilution") or []}
	values = {
		key: [] for key in ("EPS_OP", "EPS_NONOP", "EPS_CONT", "EPS_DISC", "EPS", "EPS_DIL_CONT", "EPS_DIL")
	}
	for index, year in enumerate(run.columns):
		amount = {
			code: flt((run.exact.get(code) or [0] * len(run.columns))[index])
			for code in ("OP", "PBT", "TAX", "NP_CONT", "DISC", "NP")
		}
		if run.get("attribution") and amount["NP"]:
			# Consolidated: earnings per share are those of the owners of the parent; each part
			# is taken in the owners' proportion of the result.
			owners_share = run.attribution.owners[index] / amount["NP"]
			amount = {code: value * owners_share for code, value in amount.items()}
		count = shares[index]
		if count <= 0:
			run.issues.append(
				_(
					"Fiscal Year {0}: no ordinary shares are outstanding; record the company's Share Capital Movements."
				).format(year.label)
			)
			for key in values:
				values[key].append(0)
			continue
		non_operating = amount["PBT"] - amount["OP"]
		share_of_tax = amount["OP"] / amount["PBT"] if amount["PBT"] else (1.0 if amount["OP"] else 0.0)
		operating_tax = amount["TAX"] * share_of_tax
		values["EPS_OP"].append(round((amount["OP"] + operating_tax) / count))
		values["EPS_NONOP"].append(round((non_operating + amount["TAX"] - operating_tax) / count))
		values["EPS_CONT"].append(round(amount["NP_CONT"] / count))
		values["EPS_DISC"].append(round(amount["DISC"] / count))
		values["EPS"].append(round(amount["NP"] / count))
		diluting = dilution.get(year.fiscal_year)
		diluted_count = count + flt(diluting.potential_shares if diluting else 0)
		adjustment = flt(diluting.profit_adjustment if diluting else 0)
		values["EPS_DIL_CONT"].append(round((amount["NP_CONT"] + adjustment) / diluted_count))
		values["EPS_DIL"].append(round((amount["NP"] + adjustment) / diluted_count))

	lines = [_line("H_EPS", "سود پایه هر سهم", [], heading=True)]
	lines.append(_line("EPS_OP", "عملیاتی (ریال)", values["EPS_OP"], indent=1))
	lines.append(_line("EPS_NONOP", "غیرعملیاتی (ریال)", values["EPS_NONOP"], indent=1))
	lines.append(_line("EPS_CONT", "ناشی از عملیات در حال تداوم (ریال)", values["EPS_CONT"], indent=1))
	if any(values["EPS_DISC"]):
		lines.append(_line("EPS_DISC", "ناشی از عملیات متوقف‌شده (ریال)", values["EPS_DISC"], indent=1))
	lines.append(_line("EPS", "سود پایه هر سهم (ریال)", values["EPS"], bold=True))
	if any(column.fiscal_year in dilution for column in run.columns):
		lines.append(
			_line(
				"EPS_DIL_CONT",
				"سود تقلیل‌یافته هر سهم ناشی از عملیات در حال تداوم (ریال)",
				values["EPS_DIL_CONT"],
				indent=1,
			)
		)
		lines.append(_line("EPS_DIL", "سود تقلیل‌یافته هر سهم (ریال)", values["EPS_DIL"], bold=True))
	run.weighted_shares = shares
	return lines


def _line(code, label, amounts, *, heading=False, bold=False, indent=0):
	return frappe._dict(
		reference_code=code,
		label=label,
		note="",
		amounts=amounts,
		bold=bold,
		indent=indent,
		heading=heading,
		accounts=[],
		per_share=not heading,
		content=False,
	)
