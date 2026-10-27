"""Pure calendar-boundary tests; no site or accounting records are changed."""

import itertools
import unittest
from datetime import date, timedelta
from io import StringIO
from unittest.mock import patch

import frappe

from rahparvaz.localization.calendar import (
	format_jalali,
	from_jalali,
	get_jalali_period_list,
	to_jalali,
)


class TestJalaliPeriods(unittest.TestCase):
	def periods(self, start, end, periodicity="Monthly"):
		return get_jalali_period_list(
			None,
			None,
			start,
			end,
			"Date Range",
			periodicity,
			ignore_fiscal_year=True,
		)

	def test_round_trip(self):
		for day in (date(2026, 3, 20), date(2026, 3, 21), date(2026, 4, 20), date(2026, 4, 21)):
			jalali = to_jalali(day)
			self.assertEqual(from_jalali(jalali.year, jalali.month, jalali.day), day)
		self.assertEqual(format_jalali(date(2026, 3, 21)), "1405/01/01")

	def test_full_jalali_months(self):
		periods = self.periods("2026-03-21", "2026-09-29")
		self.assertEqual(len(periods), 7)
		self.assertEqual((periods[0].from_date, periods[0].to_date), (date(2026, 3, 21), date(2026, 4, 20)))
		self.assertEqual((periods[1].from_date, periods[1].to_date), (date(2026, 4, 21), date(2026, 5, 21)))
		self.assertEqual((periods[-1].from_date, periods[-1].to_date), (date(2026, 9, 23), date(2026, 9, 29)))
		self.assertEqual(len({period.key for period in periods}), len(periods))
		for before, after in itertools.pairwise(periods):
			self.assertEqual(before.to_date + timedelta(days=1), after.from_date)

	def test_partial_month_at_both_ends(self):
		periods = self.periods("2026-04-01", "2026-05-01")
		self.assertEqual((periods[0].from_date, periods[0].to_date), (date(2026, 4, 1), date(2026, 4, 20)))
		self.assertEqual((periods[1].from_date, periods[1].to_date), (date(2026, 4, 21), date(2026, 5, 1)))

	def test_year_and_quarter_boundaries(self):
		months = self.periods("2025-03-20", "2026-03-21")
		self.assertEqual(months[-2].label, "اسفند ۱۴۰۴")
		self.assertEqual(months[-1].label, "فروردین ۱۴۰۵")
		quarters = self.periods("2026-03-21", "2026-09-29", "Quarterly")
		self.assertEqual([period.key for period in quarters], ["j1405_01", "j1405_04", "j1405_07"])
		self.assertEqual(quarters[0].label, "سه‌ماهه تقویمی ۱ سال ۱۴۰۵")

	def test_leap_esfand_and_year_transition(self):
		last_day = from_jalali(1403, 12, 30)
		first_day = from_jalali(1404, 1, 1)
		self.assertEqual(last_day + timedelta(days=1), first_day)
		periods = self.periods(last_day, first_day)
		self.assertEqual(
			[(p.key, p.from_date, p.to_date) for p in periods],
			[
				("j1403_12", last_day, last_day),
				("j1404_01", first_day, first_day),
			],
		)

	def fiscal_periods(self, periodicity, first_day=1, years=1):
		fiscal_years = []
		for year in range(1404, 1404 + years):
			start = from_jalali(year, 8, first_day)
			end = from_jalali(year + 1, 8, first_day) - timedelta(days=1)
			fiscal_years.append((f"{year}-{year + 1}", start, end))

		def fiscal_year(value, company=None):
			day = date.fromisoformat(value) if isinstance(value, str) else value
			return next(fy for fy in fiscal_years if fy[1] <= day <= fy[2])

		with (
			patch(
				"rahparvaz.localization.calendar.get_fiscal_year_data",
				return_value=frappe._dict(
					year_start_date=fiscal_years[0][1],
					year_end_date=fiscal_years[-1][2],
				),
			),
			patch("rahparvaz.localization.calendar.get_fiscal_year", side_effect=fiscal_year),
		):
			return get_jalali_period_list(
				fiscal_years[0][0],
				fiscal_years[-1][0],
				None,
				None,
				"Fiscal Year",
				periodicity,
				company="Test Company",
			)

	def test_fiscal_quarters_follow_company_year(self):
		periods = self.fiscal_periods("Quarterly")
		self.assertEqual(len(periods), 4)
		self.assertEqual(
			(periods[0].from_date, periods[0].to_date),
			(
				from_jalali(1404, 8, 1),
				from_jalali(1404, 11, 1) - timedelta(days=1),
			),
		)
		self.assertEqual(periods[0].label, "سه‌ماهه ۱ سال مالی ۱۴۰۴-۱۴۰۵")
		self.assertEqual(periods[-1].to_date, from_jalali(1405, 8, 1) - timedelta(days=1))
		self.assertEqual(len({period.key for period in periods}), 4)

	def test_fiscal_halves_and_years_reset_across_years(self):
		halves = self.fiscal_periods("Half-Yearly", years=2)
		self.assertEqual(len(halves), 4)
		self.assertEqual(halves[0].to_date, from_jalali(1405, 2, 1) - timedelta(days=1))
		self.assertEqual(halves[2].label, "شش‌ماهه ۱ سال مالی ۱۴۰۵-۱۴۰۶")
		years = self.fiscal_periods("Yearly", years=2)
		self.assertEqual(len(years), 2)
		self.assertEqual(
			[period.label for period in years],
			[
				"سال مالی ۱۴۰۴-۱۴۰۵",
				"سال مالی ۱۴۰۵-۱۴۰۶",
			],
		)

	def test_fiscal_months_remain_calendar_months(self):
		months = self.fiscal_periods("Monthly", first_day=15)
		self.assertEqual(months[0].to_date, from_jalali(1404, 9, 1) - timedelta(days=1))
		self.assertEqual(months[1].from_date, from_jalali(1404, 9, 1))

	def test_fiscal_quarter_can_start_mid_month(self):
		periods = self.fiscal_periods("Quarterly", first_day=15)
		self.assertEqual(periods[0].to_date, from_jalali(1404, 11, 15) - timedelta(days=1))
		for before, after in itertools.pairwise(periods):
			self.assertEqual(before.to_date + timedelta(days=1), after.from_date)

	def test_registered_fiscal_year_end_controls_final_period(self):
		start = from_jalali(1398, 1, 1)
		nominal_end = from_jalali(1399, 1, 1) - timedelta(days=1)
		for offset in (-1, 1):
			end = nominal_end + timedelta(days=offset)
			with (
				patch(
					"rahparvaz.localization.calendar.get_fiscal_year_data",
					return_value=frappe._dict(
						year_start_date=start,
						year_end_date=end,
					),
				),
				patch(
					"rahparvaz.localization.calendar.get_fiscal_year",
					return_value=(
						"1398-1399",
						start,
						end,
					),
				),
			):
				for periodicity, expected_count in (("Yearly", 1), ("Half-Yearly", 2), ("Quarterly", 4)):
					with self.subTest(offset=offset, periodicity=periodicity):
						periods = get_jalali_period_list(
							"1398-1399",
							"1398-1399",
							None,
							None,
							"Fiscal Year",
							periodicity,
							company="Test Company",
						)
						self.assertEqual(len(periods), expected_count)
						self.assertEqual(periods[0].from_date, start)
						self.assertEqual(periods[-1].to_date, end)
						self.assertEqual(len({period.key for period in periods}), expected_count)
						for before, after in itertools.pairwise(periods):
							self.assertEqual(before.to_date + timedelta(days=1), after.from_date)

	def test_date_range_keeps_calendar_seasons_and_halves(self):
		quarters = self.periods(from_jalali(1404, 8, 1), from_jalali(1405, 7, 30), "Quarterly")
		self.assertEqual(quarters[0].to_date, from_jalali(1404, 10, 1) - timedelta(days=1))
		halves = self.periods(from_jalali(1404, 8, 1), from_jalali(1405, 7, 30), "Half-Yearly")
		self.assertEqual(halves[0].to_date, from_jalali(1405, 1, 1) - timedelta(days=1))
		self.assertEqual(halves[0].label, "شش‌ماهه تقویمی ۲ سال ۱۴۰۴")


def run_tests():
	"""Read-only bench entry point for the development site."""
	stream = StringIO()
	result = unittest.TextTestRunner(stream=stream).run(
		unittest.defaultTestLoader.loadTestsFromTestCase(TestJalaliPeriods)
	)
	if not result.wasSuccessful():
		raise AssertionError(stream.getvalue())
	return {"tests": result.testsRun, "failures": len(result.failures), "errors": len(result.errors)}


if __name__ == "__main__":
	unittest.main()
