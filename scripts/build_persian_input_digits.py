"""Build a display-only font for Latin digits in editable controls.

Usage: python scripts/build_persian_input_digits.py /path/to/DejaVuSans.ttf

The source font is DejaVu Sans (see public/fonts/LICENSE_DEJAVU). The
generated font is intentionally limited to ten glyphs and is not used to
change document values, calculations, or exported data.
"""

from pathlib import Path
import sys

from fontTools import subset
from fontTools.ttLib import TTFont


DESTINATION = Path(__file__).resolve().parents[1] / "rahparvaz/public/fonts/persian_input_digits.woff2"


def build(source: Path) -> None:
	font = TTFont(source)
	cmap = font.getBestCmap()
	persian_glyphs = [cmap[0x06F0 + digit] for digit in range(10)]

	options = subset.Options()
	options.name_IDs = ["*"]
	subsetter = subset.Subsetter(options=options)
	subsetter.populate(unicodes=range(0x06F0, 0x06FA))
	subsetter.subset(font)

	# Keep glyph outlines, but expose them only at ASCII digit code points.
	# The browser renders Persian numerals while input.value remains ASCII.
	for table in font["cmap"].tables:
		if table.isUnicode():
			table.cmap = {0x30 + digit: glyph for digit, glyph in enumerate(persian_glyphs)}

	family = "Rahparvaz Input Digits"
	for record in font["name"].names:
		if record.nameID in (1, 4, 16):
			record.string = family.encode(record.getEncoding())
		elif record.nameID in (3, 6):
			record.string = "RahparvazInputDigits-Regular".encode(record.getEncoding())

	DESTINATION.parent.mkdir(parents=True, exist_ok=True)
	font.flavor = "woff2"
	font.save(DESTINATION)

	result = TTFont(DESTINATION)
	assert set(result.getBestCmap()) == set(range(0x30, 0x3A))
	print(f"Built {DESTINATION} ({DESTINATION.stat().st_size} bytes)")


if __name__ == "__main__":
	if len(sys.argv) != 2:
		raise SystemExit("Pass the source DejaVuSans.ttf path")
	build(Path(sys.argv[1]))
