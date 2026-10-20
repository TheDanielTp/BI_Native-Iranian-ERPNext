"""The validation rules of Iranian identity numbers. Pure functions, no database: digits only after Persian digits are read."""

PERSIAN_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
LEGAL_COEFFICIENTS = (29, 27, 23, 19, 17, 29, 27, 23, 19, 17)


def digits(value):
	"""The text with Persian and Arabic-Indic digits read as Latin, and spaces, dashes and zero-width marks removed."""
	text = str(value or "").translate(PERSIAN_DIGITS)
	return "".join(ch for ch in text if ch.isdigit())


def national_code_ok(value):
	"""کد ملی: ten digits, not all the same, with the check digit of the first nine."""
	code = digits(value)
	if len(code) != 10 or len(set(code)) == 1:
		return False
	total = sum(int(code[index]) * (10 - index) for index in range(9))
	remainder = total % 11
	check = remainder if remainder < 2 else 11 - remainder
	return check == int(code[9])


def legal_id_ok(value):
	"""شناسه ملی شخص حقوقی: eleven digits with the check digit of the first ten."""
	code = digits(value)
	if len(code) != 11 or len(set(code)) == 1:
		return False
	tens = int(code[9]) + 2
	total = sum((int(code[index]) + tens) * LEGAL_COEFFICIENTS[index] for index in range(10))
	remainder = total % 11
	return (0 if remainder == 10 else remainder) == int(code[10])


def economic_code_ok(value):
	"""کد اقتصادی: twelve digits (a person) or fourteen (a legal entity). There is no public check digit."""
	return len(digits(value)) in (12, 14)


def postal_code_ok(value):
	"""کد پستی: ten digits, never beginning with zero, no digit run of four, the fifth digit not 5."""
	code = digits(value)
	if len(code) != 10 or code[0] == "0" or code[4] == "5":
		return False
	return not any(code[index] == code[index + 1] == code[index + 2] == code[index + 3] for index in range(7))


def registration_number_ok(value):
	"""شماره ثبت: digits only, one to twelve of them."""
	code = digits(value)
	return 1 <= len(code) <= 12 and code == str(value or "").translate(PERSIAN_DIGITS).strip()


def make_national_code(nine):
	"""The ten-digit code that completes nine digits (for generating test data)."""
	nine = digits(nine).zfill(9)[:9]
	total = sum(int(nine[index]) * (10 - index) for index in range(9))
	remainder = total % 11
	return nine + str(remainder if remainder < 2 else 11 - remainder)


def make_legal_id(ten):
	"""The eleven-digit id that completes ten digits (for generating test data)."""
	ten = digits(ten).zfill(10)[:10]
	tens = int(ten[9]) + 2
	total = sum((int(ten[index]) + tens) * LEGAL_COEFFICIENTS[index] for index in range(10))
	remainder = total % 11
	return ten + str(0 if remainder == 10 else remainder)
