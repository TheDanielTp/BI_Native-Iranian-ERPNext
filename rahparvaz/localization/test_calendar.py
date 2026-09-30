"""Pure calendar-boundary tests; no site or accounting records are changed."""

import unittest
from datetime import date, timedelta
from io import StringIO

from rahparvaz.localization.calendar import (
	format_jalali,
	from_jalali,
	get_jalali_period_list,
	to_jalali,
)


class TestJalaliPeriods(unittest.TestCase):
	def periods(self, start, end, periodicity="Monthly"):
		return get_jalali_period_list(
			None, None, start, end, "Date Range", periodicity,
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
		for before, after in zip(periods, periods[1:]):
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

	def test_leap_esfand_and_year_transition(self):
		last_day = from_jalali(1403, 12, 30)
		first_day = from_jalali(1404, 1, 1)
		self.assertEqual(last_day + timedelta(days=1), first_day)
		periods = self.periods(last_day, first_day)
		self.assertEqual([(p.key, p.from_date, p.to_date) for p in periods], [
			("j1403_12", last_day, last_day),
			("j1404_01", first_day, first_day),
		])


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
