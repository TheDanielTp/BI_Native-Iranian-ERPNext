"""Build the desk theme stylesheets from their templates.

Usage: python scripts/themes/build_themes.py [firuzeh|lajevard|zarrin ...]

Each theme's colours live in scripts/themes/<theme>_template.css. Its ornaments (the
page pattern and the sidebar tile) are SVGs drawn here and URL-encoded into the
template's @@NAME@@ placeholders, so a pattern is changed here, not in the output. The
result is written to rahparvaz/public/css/<theme>_theme.css; edit the template, never
the generated file. With no arguments every theme is rebuilt.
"""

import sys
from pathlib import Path
from urllib.parse import quote

HERE = Path(__file__).resolve().parent
OUTPUT = HERE.parents[1] / "rahparvaz/public/css"


def url(svg):
	return 'url("data:image/svg+xml,' + quote(svg, safe="/:='. -,") + '")'


# --- Firuzeh ---------------------------------------------------------------------------


# Page: a girih lattice, diamonds joined by fine lines, saffron dots where they meet.
def girih(line, line_opacity, dot, dot_opacity):
	corners = "".join(f"<circle cx='{x}' cy='{y}' r='1.4'/>" for x, y in ((0, 0), (48, 0), (0, 48), (48, 48)))
	return url(
		f"<svg xmlns='http://www.w3.org/2000/svg' width='48' height='48' viewBox='0 0 48 48'>"
		f"<g fill='none' stroke='{line}' stroke-opacity='{line_opacity}'>"
		f"<path d='M24 0v8M24 40v8M0 24h8M40 24h8'/><path d='M24 14l10 10-10 10-10-10z'/></g>"
		f"<g fill='{dot}' fill-opacity='{dot_opacity}'>{corners}</g></svg>"
	)


# Sidebar: the eight-point star (khatam), two crossed squares, with corner ticks.
def khatam(color, opacity):
	return url(
		f"<svg xmlns='http://www.w3.org/2000/svg' width='56' height='56' viewBox='0 0 56 56'>"
		f"<g fill='none' stroke='{color}' stroke-opacity='{opacity}'><path d='M17 17h22v22H17z'/>"
		f"<path d='M28 12.4 43.6 28 28 43.6 12.4 28z'/><path d='M0 6 6 0M50 0l6 6M56 50l-6 6M6 56 0 50'/>"
		f"</g></svg>"
	)


FIRUZEH = {
	"GIRIH_LIGHT": girih("#0e8c88", "0.075", "#c8963e", "0.32"),
	"GIRIH_DARK": girih("#2bb3ad", "0.07", "#ddb468", "0.26"),
	"KHATAM_LIGHT": khatam("#0a6b68", "0.13"),
	"KHATAM_DARK": khatam("#ffffff", "0.08"),
}


# --- Lajevard --------------------------------------------------------------------------


def star(x, y, s):
	k = s * 0.28
	return (
		f"M{x} {y - s}L{x + k:.2f} {y - k:.2f}L{x + s} {y}L{x + k:.2f} {y + k:.2f}"
		f"L{x} {y + s}L{x - k:.2f} {y + k:.2f}L{x - s} {y}L{x - k:.2f} {y - k:.2f}Z"
	)


STARS = [
	(18, 22, 3.2),
	(71, 9, 2.2),
	(102, 47, 3.6),
	(44, 63, 2.4),
	(86, 96, 2.8),
	(14, 94, 2.0),
	(58, 112, 1.8),
]
DOTS = [
	(37, 31, 1.0),
	(93, 20, 0.8),
	(64, 40, 0.7),
	(9, 58, 0.9),
	(112, 79, 1.0),
	(30, 82, 0.7),
	(73, 73, 0.9),
	(47, 100, 0.8),
	(106, 113, 0.7),
]


# Page: gold flecks in lapis (zar), four-point stars and dots scattered over a 120px tile.
def zar(color, star_opacity, dot_opacity):
	paths = "".join(star(*p) for p in STARS)
	circles = "".join(f"<circle cx='{x}' cy='{y}' r='{r}'/>" for x, y, r in DOTS)
	return url(
		f"<svg xmlns='http://www.w3.org/2000/svg' width='120' height='120' viewBox='0 0 120 120'>"
		f"<path d='{paths}' fill='{color}' fill-opacity='{star_opacity}'/>"
		f"<g fill='{color}' fill-opacity='{dot_opacity}'>{circles}</g></svg>"
	)


# Sidebar: a jadval, the ruled gold border of an illuminated page. Beside the sidebar's
# gold edge rule runs a string of small lozenges and beads, so the panel's labels sit on
# plain ground. The tile is symmetric, so it reads the same on either edge; it is placed
# on the content-facing edge (--rp-edge-side) and repeated down the panel.
def jadval(color, line_opacity, opacity):
	return (
		url(
			f"<svg xmlns='http://www.w3.org/2000/svg' width='12' height='22' viewBox='0 0 12 22'>"
			f"<path d='M6 0v22' fill='none' stroke='{color}' stroke-opacity='{line_opacity}' stroke-width='0.8'/>"
			f"<g fill='{color}' fill-opacity='{opacity}'><path d='M6 7.4 8.4 11 6 14.6 3.6 11z'/>"
			f"<circle cx='6' cy='0' r='1.1'/><circle cx='6' cy='22' r='1.1'/></g></svg>"
		)
		+ " var(--rp-edge-side) top / 12px 22px repeat-y"
	)


LAJEVARD = {
	"ZAR_LIGHT": zar("#b8913a", "0.30", "0.34"),
	"ZAR_DARK": zar("#d9b45c", "0.20", "0.24"),
	"JADVAL": jadval("#e3c06a", "0.3", "0.5"),
	"JADVAL_ON_LIGHT": jadval("#a07d1c", "0.35", "0.6"),
}


# --- Zarrin ----------------------------------------------------------------------------


# Page: a hairline gold grid with a small diamond at every crossing (Art Deco in spirit).
def grid(color, line_opacity, diamond_opacity):
	return url(
		f"<svg xmlns='http://www.w3.org/2000/svg' width='44' height='44' viewBox='0 0 44 44'>"
		f"<path d='M0 .5h44M.5 0v44' fill='none' stroke='{color}' stroke-opacity='{line_opacity}'/>"
		f"<path d='M.5 -2.5 3.5 .5 .5 3.5 -2.5 .5zM44.5 -2.5 47.5 .5 44.5 3.5 41.5 .5z"
		f"M.5 41.5 3.5 44.5 .5 47.5 -2.5 44.5zM44.5 41.5 47.5 44.5 44.5 47.5 41.5 44.5z'"
		f" fill='{color}' fill-opacity='{diamond_opacity}'/></svg>"
	)


# Sidebar: a diagonal lattice of fine gold lozenges with a dot at each centre.
def lattice(color, line_opacity, dot_opacity):
	return url(
		f"<svg xmlns='http://www.w3.org/2000/svg' width='28' height='28' viewBox='0 0 28 28'>"
		f"<path d='M14 0 28 14 14 28 0 14z' fill='none' stroke='{color}' stroke-opacity='{line_opacity}'/>"
		f"<circle cx='14' cy='14' r='1.3' fill='{color}' fill-opacity='{dot_opacity}'/></svg>"
	)


ZARRIN = {
	"GRID_LIGHT": grid("#a8841f", "0.07", "0.22"),
	"GRID_DARK": grid("#d4af37", "0.055", "0.2"),
	"LATTICE_LIGHT": lattice("#8a6a12", "0.14", "0.3"),
	"LATTICE_DARK": lattice("#d4af37", "0.13", "0.34"),
}


THEMES = {"firuzeh": FIRUZEH, "lajevard": LAJEVARD, "zarrin": ZARRIN}


def build(theme):
	css = (HERE / f"{theme}_template.css").read_bytes().decode("utf-8")
	for key, value in THEMES[theme].items():
		css = css.replace(f"@@{key}@@", value)
	if "@@" in css or css.count("{") != css.count("}"):
		raise SystemExit(f"{theme}: unfilled placeholder or unbalanced braces")
	target = OUTPUT / f"{theme}_theme.css"
	target.write_bytes(css.encode("utf-8"))
	print(f"wrote {target.relative_to(HERE.parents[1])}")


if __name__ == "__main__":
	for name in sys.argv[1:] or THEMES:
		build(name)
