"""M-17: a layout formula on the rounded lines is evaluated as ERPNext's engine evaluates it."""

from frappe.tests import IntegrationTestCase

from rahparvaz.financial_reporting.statements import _formula_value


class TestFormulaValue(IntegrationTestCase):
	def test_erpnext_formula_functions(self):
		self.assertEqual(_formula_value("ceil(A / 3) + floor(B)", {"A": 10, "B": 2.7}), 6)

	def test_division_by_a_zero_line_gives_zero(self):
		self.assertEqual(_formula_value("A / B", {"A": 5, "B": 0}), 0)

	def test_ordinary_arithmetic(self):
		self.assertEqual(_formula_value("A - abs(B)", {"A": 5, "B": -2}), 3)
