"""Creating Tafsili accounts inside another document's save without losing that save.

A master created in a form, an import or a background job may create its leaf in the same transaction. When the
creation is refused (a duplicate code, a disabled group) the master must still be saved, so the creation runs under
a savepoint. Only validation-type errors are caught: a deadlock or a lock timeout means the database has already
rolled the whole transaction back and a later ``ROLLBACK TO SAVEPOINT`` would fail, so those propagate.
"""

import frappe

CAUGHT = (frappe.ValidationError, frappe.DuplicateEntryError)


def run_in_savepoint(label, function, *args, **kwargs):
	"""(result, None) when ``function`` succeeds, (None, error) when it was refused and its writes were undone."""
	savepoint = f"tafsili_{label}"
	shown = len(frappe.local.message_log)
	frappe.db.savepoint(savepoint)
	try:
		result = function(*args, **kwargs)
	except CAUGHT as error:
		frappe.db.rollback(save_point=savepoint)
		# No red dialog may follow a successful save of the master, and callers that read the last message
		# (POS, payroll) must not show ours.
		del frappe.local.message_log[shown:]
		from rahparvaz.tafsili.layers import clear_cache

		clear_cache()  # a rolled-back leaf must not stay valid in the request caches
		return None, error
	frappe.db.release_savepoint(savepoint)
	return result, None
