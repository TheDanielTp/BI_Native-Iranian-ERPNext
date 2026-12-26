"""Store the permanent-through date of the years that became permanent before the register kept one (HK-A25).

Such a year was locked only while its closing voucher stood: with the closing cancelled, anybody could post into it again. The
date comes from the year's own vouchers (``register.lock.permanent_range_end``). No voucher changes.

Idempotent: a year that has a date, or whose date was moved back on purpose, is left alone.
"""

from rahparvaz.register.lock import fill_missing_locks


def execute():
	fill_missing_locks()
