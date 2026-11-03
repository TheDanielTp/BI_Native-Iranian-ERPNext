"""Build the display-only fonts for Latin digits in editable controls.

Usage:
	python scripts/build_persian_input_digits.py dejavu /path/to/DejaVuSans.ttf
	python scripts/build_persian_input_digits.py vazirmatn [/path/to/vazirmatn.woff2]

The default font comes from DejaVu Sans (see public/fonts/LICENSE_DEJAVU) and is used
with the stock themes. The Rahparvaz desk themes set their text in Vazirmatn (see
public/fonts/LICENSE_VAZIRMATN), so they type with Vazirmatn's numerals; that source
defaults to the app's own copy and keeps its weight axis. Each generated font is
intentionally limited to ten glyphs and is not used to change document values,
calculations, or exported data.
"""

import sys
from pathlib import Path

from fontTools import subset
from fontTools.ttLib import TTFont

FONTS = Path(__file__).resolve().parents[1] / "rahparvaz/public/fonts"
TARGETS = {
	"dejavu": (None, "persian_input_digits.woff2", "Rahparvaz Input Digits"),
	"vazirmatn": (
		FONTS / "vazirmatn.woff2",
		"persian_input_digits_vazirmatn.woff2",
		"Rahparvaz Input Digits Vazirmatn",
	),
}


def build(source: Path, destination: Path, family: str) -> None:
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

	postscript = family.replace(" ", "")
	for record in font["name"].names:
		if record.nameID in (1, 4, 16):
			record.string = family.encode(record.getEncoding())
		elif record.nameID in (3, 6):
			record.string = f"{postscript}-Regular".encode(record.getEncoding())
		elif record.nameID == 25:
			record.string = postscript.encode(record.getEncoding())

	destination.parent.mkdir(parents=True, exist_ok=True)
	font.flavor = "woff2"
	font.save(destination)

	result = TTFont(destination)
	assert set(result.getBestCmap()) == set(range(0x30, 0x3A))
	print(f"Built {destination} ({destination.stat().st_size} bytes)")


if __name__ == "__main__":
	if len(sys.argv) not in (2, 3) or sys.argv[1] not in TARGETS:
		raise SystemExit("Usage: build_persian_input_digits.py dejavu|vazirmatn [source font]")
	default_source, file_name, family = TARGETS[sys.argv[1]]
	source = Path(sys.argv[2]) if len(sys.argv) == 3 else default_source
	if source is None:
		raise SystemExit("Pass the source DejaVuSans.ttf path")
	build(source, FONTS / file_name, family)
