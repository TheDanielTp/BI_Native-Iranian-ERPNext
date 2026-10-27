"""Checks of the identity rules (no database). Run with ``bench --site <site> execute rahparvaz.party_identity.test_checks.run_all``."""

from rahparvaz.party_identity import checks


def run_all():
	valid = ["0084575948", "1234567891", "0499370899", "۰۰۸۴۵۷۵۹۴۸", "00 8457-5948"]
	for code in valid:
		assert checks.national_code_ok(code), code
	invalid = [
		"0084575949",
		"1234567890",
		"1111111111",
		"0000000000",
		"123456789",
		"12345678912",
		"",
		None,
		"abcdefghij",
	]
	for code in invalid:
		assert not checks.national_code_ok(code), code
	for nine in ("12345678", "99999999", "100200300", "5", "314159265"):
		made = checks.make_national_code(nine)
		assert checks.national_code_ok(made) or len(set(made)) == 1, made
		mutated = made[:-1] + str((int(made[-1]) + 1) % 10)
		assert not checks.national_code_ok(mutated), mutated
	# Legal ids: every generated id validates, a changed digit does not.
	for ten in ("1010123456", "1038028479", "1400765001", "2000000001", "1234567890"):
		made = checks.make_legal_id(ten)
		assert checks.legal_id_ok(made), made
		bad = made[:-1] + str((int(made[-1]) + 1) % 10)
		assert not checks.legal_id_ok(bad), bad
		assert checks.legal_id_ok(made.translate(str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")))
	assert not checks.legal_id_ok("1010123456") and not checks.legal_id_ok("11111111111")
	assert (
		checks.economic_code_ok("411123456789")
		and checks.economic_code_ok("41112345678901")
		and not checks.economic_code_ok("4111234567")
	)
	assert (
		checks.postal_code_ok("1593613311")
		and not checks.postal_code_ok("0593613311")
		and not checks.postal_code_ok("159361331")
	)
	assert not checks.postal_code_ok("1593513311"), "the fifth digit is never 5"
	assert not checks.postal_code_ok("1111113311"), "a run of four equal digits"
	assert (
		checks.registration_number_ok("12345")
		and checks.registration_number_ok("۱۲۳۴۵")
		and not checks.registration_number_ok("12-34")
	)
	return "ok"
