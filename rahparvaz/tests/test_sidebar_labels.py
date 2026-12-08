"""The labels a sidebar edited in a Persian desk gets back (patches.v1_1.restore_sidebar_labels)."""

from unittest import TestCase

from rahparvaz.patches.v1_1.restore_sidebar_labels import translatable_labels


def link(label, link_to, link_type="DocType", **more):
	return {"type": "Link", "label": label, "link_type": link_type, "link_to": link_to, **more}


def section(label, **more):
	return {"type": "Section Break", "label": label, **more}


SHIPPED = [
	link("Chart of Accounts", "Account"),
	section("Reports"),
	link("Profit and Loss", "Profit and Loss Statement", "Report"),
	section("Banking"),
	link("Banking", None, "URL", url="/banking"),
]


class TestSidebarLabels(TestCase):
	def test_labels_come_back_and_the_rest_stays(self):
		items = [
			link("نمودار حساب", "Account", name="a"),
			section("گزارش‌ها", name="b"),
			link("تراز آزمایشی ایرانی", "Iranian Trial Balance", "Report", name="c"),
			link("سود و زیان", "Profit and Loss Statement", "Report", name="d"),
			section("بانکداری", name="e"),
			link("بانکداری", None, "URL", url="/banking", name="f"),
			link("My own name", "Account", name="g"),
		]
		self.assertEqual(
			translatable_labels(items, SHIPPED),
			{
				"a": "Chart of Accounts",
				"b": "Reports",
				"c": "Iranian Trial Balance",
				"d": "Profit and Loss",
				"e": "Banking",
				"f": "Banking",
			},
		)

	def test_what_the_app_does_not_know_keeps_its_label(self):
		items = [
			section("بخش من", name="a"),
			link("سایت ما", None, "URL", url="https://example.com", name="b"),
		]
		self.assertEqual(translatable_labels(items, SHIPPED), {})
