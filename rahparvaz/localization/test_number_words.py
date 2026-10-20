"""Checks for the amount in Persian words. Run with ``bench --site <site> execute rahparvaz.localization.test_number_words.run_all``."""

from rahparvaz.localization.number_words import amount_in_words, persian_words

CASES = {
	0: "صفر",
	1: "یک",
	10: "ده",
	11: "یازده",
	19: "نوزده",
	20: "بیست",
	21: "بیست و یک",
	99: "نود و نه",
	100: "صد",
	101: "صد و یک",
	110: "صد و ده",
	999: "نهصد و نود و نه",
	1000: "یک هزار",
	1001: "یک هزار و یک",
	2500: "دو هزار و پانصد",
	10000: "ده هزار",
	123456: "صد و بیست و سه هزار و چهارصد و پنجاه و شش",
	1000000: "یک میلیون",
	1500000: "یک میلیون و پانصد هزار",
	1000001: "یک میلیون و یک",
	2000000000: "دو میلیارد",
	12345678901: "دوازده میلیارد و سیصد و چهل و پنج میلیون و ششصد و هفتاد و هشت هزار و نهصد و یک",
	-5: "منفی پنج",
}


def run_all():
	for number, words in CASES.items():
		assert persian_words(number) == words, (number, persian_words(number), words)
	assert persian_words(1234.6) == persian_words(1235), "a fraction is rounded"
	assert amount_in_words(1500000) == "یک میلیون و پانصد هزار ریال"
	assert amount_in_words(1500000, "تومان").endswith("تومان")
	try:
		persian_words(10**30)
	except ValueError:
		pass
	else:
		raise AssertionError("a number beyond the scales is refused")
	return f"{len(CASES)} cases"
