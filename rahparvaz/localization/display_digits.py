"""Change rendered HTML text to Persian numerals without changing attributes or data."""

from html.parser import HTMLParser


_PERSIAN_DIGITS = str.maketrans("0123456789٠١٢٣٤٥٦٧٨٩", "۰۱۲۳۴۵۶۷۸۹۰۱۲۳۴۵۶۷۸۹")
_RAW_ELEMENTS = {"script", "style", "textarea"}


def to_persian(value):
	return value.translate(_PERSIAN_DIGITS)


class _DisplayDigitsParser(HTMLParser):
	def __init__(self):
		super().__init__(convert_charrefs=False)
		self.parts = []
		self.raw_depth = 0

	def handle_starttag(self, tag, attrs):
		self.parts.append(self.get_starttag_text())
		if tag in _RAW_ELEMENTS:
			self.raw_depth += 1

	def handle_startendtag(self, tag, attrs):
		self.parts.append(self.get_starttag_text())

	def handle_endtag(self, tag):
		if tag in _RAW_ELEMENTS:
			self.raw_depth -= 1
		self.parts.append(f"</{tag}>")

	def handle_data(self, data):
		self.parts.append(data if self.raw_depth else to_persian(data))

	def handle_entityref(self, name):
		self.parts.append(f"&{name};")

	def handle_charref(self, name):
		self.parts.append(f"&#{name};")

	def handle_comment(self, data):
		self.parts.append(f"<!--{data}-->")

	def handle_decl(self, decl):
		self.parts.append(f"<!{decl}>")

	def handle_pi(self, data):
		self.parts.append(f"<?{data}>")


def localize_html_text(html):
	"""Only human-readable text changes; URLs, document IDs and form values do not."""
	parser = _DisplayDigitsParser()
	parser.feed(html)
	parser.close()
	return "".join(parser.parts)
