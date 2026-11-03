"""Document hooks of the layered Tafsili rules.

The work is done in ``stages`` (completion at the voucher, at the GL Entry, and the authoritative check); the hooks name
``stages`` directly. ``validate_journal_entry`` stays for the sample data, which calls it.
"""

from rahparvaz.tafsili import stages


def validate_journal_entry(doc, method=None):
	stages.complete_voucher(doc)
