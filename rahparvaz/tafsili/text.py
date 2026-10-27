"""Persian text normalisation for matching what a person types against codes and titles.

Keyboards and legacy data mix the Arabic and Persian forms of a letter (ي/ی, ك/ک), the digit sets, the
zero-width non-joiner, spaces and diacritics. Matching must not depend on any of that. The same function
normalises the stored title (kept in ``Tafsili Leaf.title_key`` so it can be indexed) and the typed text.
"""

import re

_DIGITS = {ord(p): str(i) for i, p in enumerate("۰۱۲۳۴۵۶۷۸۹")}
_DIGITS.update({ord(a): str(i) for i, a in enumerate("٠١٢٣٤٥٦٧٨٩")})
_LETTERS = {
	ord("ي"): "ی",
	ord("ى"): "ی",
	ord("ئ"): "ی",
	ord("ك"): "ک",
	ord("ة"): "ه",
	ord("ۀ"): "ه",
	ord("أ"): "ا",
	ord("إ"): "ا",
	ord("ٱ"): "ا",
	ord("ؤ"): "و",
}
_SPACES = {
	ord("\u200c"): " ",
	ord("\u00a0"): " ",
	ord("\u200f"): None,
	ord("\u200e"): None,
	ord("\u200d"): None,
}
_MARKS = re.compile("[\u064b-\u065f\u0670\u0640]")  # diacritics and tatweel
_WHITESPACE = re.compile(r"\s+")


def normalize_digits(text):
	"""Persian and Arabic-Indic digits as ASCII."""
	return (text or "").translate(_DIGITS)


def normalize_text(text):
	"""One spelling for matching: ASCII digits, one form of each letter, no diacritics, single spaces, lower case."""
	text = normalize_digits(text).translate(_LETTERS).translate(_SPACES)
	return _WHITESPACE.sub(" ", _MARKS.sub("", text)).strip().casefold()


def title_key(title):
	"""The stored search key of a leaf title (at most 140 characters, the column length)."""
	return normalize_text(title)[:140]
