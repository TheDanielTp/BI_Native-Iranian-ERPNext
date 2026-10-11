"""Render typed document dates as Jalali in standard HTML/PDF prints."""

from contextlib import contextmanager

from frappe.utils.pdf import pdf_body_html as upstream_pdf_body_html

from rahparvaz.localization.export_dates import date_for_display, datetime_for_display
from rahparvaz.localization.display_digits import localize_html_text


_MISSING = object()


def _documents(doc):
	yield doc
	for field in doc.meta.get_table_fields():
		for child in doc.get(field.fieldname) or []:
			yield from _documents(child)


@contextmanager
def _jalali_formatting(doc):
	previous = []
	try:
		for record in _documents(doc):
			original = record.get_formatted
			old_attribute = record.__dict__.get("get_formatted", _MISSING)

			def formatted(fieldname, *args, _record=record, _original=original, **kwargs):
				field = _record.meta.get_field(fieldname)
				value = _record.get(fieldname)
				if field and value and field.fieldtype == "Date":
					return date_for_display(value)
				if field and value and field.fieldtype == "Datetime":
					return datetime_for_display(value)
				return _original(fieldname, *args, **kwargs)

			record.__dict__["get_formatted"] = formatted
			previous.append((record, old_attribute))
		yield
	finally:
		for record, old_attribute in reversed(previous):
			if old_attribute is _MISSING:
				record.__dict__.pop("get_formatted", None)
			else:
				record.__dict__["get_formatted"] = old_attribute


def pdf_body_html(template, args, **kwargs):
	"""Respect upstream templates and errors; change only formatted date fields."""
	doc = args.get("doc")
	if not doc or not hasattr(doc, "meta"):
		return localize_html_text(upstream_pdf_body_html(template, args, **kwargs))
	with _jalali_formatting(doc):
		return localize_html_text(upstream_pdf_body_html(template, args, **kwargs))
