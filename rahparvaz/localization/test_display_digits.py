from rahparvaz.localization.display_digits import localize_html_text, to_persian


def test_persian_digits_preserve_amount_punctuation():
	assert to_persian("-15,084,100,417 ریال / ٢.٥٪") == "-۱۵,۰۸۴,۱۰۰,۴۱۷ ریال / ۲.۵٪"


def test_print_html_changes_text_only():
	source = (
		'<a href="/desk/ACC-001" title="INV-02">INV-02</a>'
		'<span>-1,234 ریال</span><input value="123">'
		"<script>const number = 42;</script>"
	)
	result = localize_html_text(source)
	assert '<a href="/desk/ACC-001" title="INV-02">INV-۰۲</a>' in result
	assert "<span>-۱,۲۳۴ ریال</span>" in result
	assert '<input value="123">' in result
	assert "<script>const number = 42;</script>" in result
