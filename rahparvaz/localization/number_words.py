"""An amount in Persian words (مبلغ به حروف), as written on cheques and invoices.

Whole numbers only: the Iranian rial has no fraction in use. ``یک`` is written before every scale, including thousand
(``یک هزار``), as cheque-writing practice asks, so that a digit cannot be added in front of it.
"""

ONES = ("", "یک", "دو", "سه", "چهار", "پنج", "شش", "هفت", "هشت", "نه")
TEENS = ("ده", "یازده", "دوازده", "سیزده", "چهارده", "پانزده", "شانزده", "هفده", "هجده", "نوزده")
TENS = ("", "", "بیست", "سی", "چهل", "پنجاه", "شصت", "هفتاد", "هشتاد", "نود")
HUNDREDS = ("", "صد", "دویست", "سیصد", "چهارصد", "پانصد", "ششصد", "هفتصد", "هشتصد", "نهصد")
SCALES = ("", "هزار", "میلیون", "میلیارد", "تریلیون", "کوادریلیون")
AND = " و "


def _below_thousand(number):
	hundreds, rest = divmod(number, 100)
	parts = [HUNDREDS[hundreds]]
	if rest < 10:
		parts.append(ONES[rest])
	elif rest < 20:
		parts.append(TEENS[rest - 10])
	else:
		parts += [TENS[rest // 10], ONES[rest % 10]]
	return AND.join(part for part in parts if part)


def persian_words(value):
	"""The words of a whole number (a fraction is rounded to the nearest whole)."""
	number = int(round(float(value)))
	if number == 0:
		return "صفر"
	sign = "منفی " if number < 0 else ""
	number = abs(number)
	groups = []
	while number:
		number, group = divmod(number, 1000)
		groups.append(group)
	if len(groups) > len(SCALES):
		raise ValueError("The number is too large to write in words.")
	parts = []
	for index in range(len(groups) - 1, -1, -1):
		if not groups[index]:
			continue
		words = _below_thousand(groups[index])
		parts.append(f"{words} {SCALES[index]}" if SCALES[index] else words)
	return sign + AND.join(parts)


def amount_in_words(value, unit="ریال"):
	"""``persian_words`` followed by the currency unit (rial by default)."""
	return f"{persian_words(value)} {unit}".strip()
