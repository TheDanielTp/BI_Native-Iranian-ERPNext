"""Validation of the identity fields on save, and the party identity check report."""

import frappe
from frappe import _

from rahparvaz.party_identity import checks
from rahparvaz.party_identity.setup import PARTIES

INDIVIDUAL, LEGAL, FOREIGN = "Iranian Individual", "Legal Entity", "Foreign National"
RULES = (
	(
		"ir_national_code",
		checks.national_code_ok,
		"The National Code is not valid: ten digits with a correct check digit.",
	),
	(
		"ir_legal_id",
		checks.legal_id_ok,
		"The Legal Entity ID is not valid: eleven digits with a correct check digit.",
	),
	("ir_economic_code", checks.economic_code_ok, "The Economic Code must have twelve or fourteen digits."),
	("ir_registration_number", checks.registration_number_ok, "The Registration Number must be digits only."),
	(
		"ir_postal_code",
		checks.postal_code_ok,
		"The Postal Code is not valid: ten digits, not beginning with zero.",
	),
)


def normalise(doc):
	"""Persian digits and stray separators are read as plain digits in the identity fields."""
	for fieldname, _rule, _message in RULES:
		if doc.meta.has_field(fieldname) and doc.get(fieldname):
			doc.set(fieldname, checks.digits(doc.get(fieldname)) or doc.get(fieldname).strip())


def validate(doc, method=None):
	"""Refuse an identity number that cannot be right. A foreign national has none of these numbers, so none is checked."""
	if doc.doctype not in PARTIES:
		return
	normalise(doc)
	kind = doc.get("ir_person_type")
	if kind == FOREIGN:
		return
	for fieldname, rule, message in RULES:
		value = doc.get(fieldname) if doc.meta.has_field(fieldname) else None
		if not value:
			continue
		if kind == INDIVIDUAL and fieldname in ("ir_legal_id", "ir_registration_number"):
			frappe.throw(
				_("{0} is for a legal entity: this party is an individual.").format(
					_(doc.meta.get_label(fieldname))
				)
			)
		if kind == LEGAL and fieldname == "ir_national_code":
			frappe.throw(_("The National Code is for an individual: this party is a legal entity."))
		if not rule(value):
			frappe.throw(_(message))
