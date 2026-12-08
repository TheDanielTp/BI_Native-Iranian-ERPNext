"""Build the desk theme stylesheets from their templates.

Usage: python scripts/themes/build_themes.py [firuzeh|lajevard|zarrin|golab ...]

Each theme's colours live in scripts/themes/<theme>_template.css. Its ornaments (the
page pattern and the sidebar tile) are SVGs drawn here and URL-encoded into the
template's @@NAME@@ placeholders, so a pattern is changed here, not in the output. Its
palette (PALETTES) recolours Frappe's own hue ramps, read from the bench (see
palette.py), into @@RAMPS_LIGHT@@ / @@RAMPS_DARK@@, and the chart tones of each hue
family into @@CHART_TONES_LIGHT@@ / @@CHART_TONES_DARK@@. The result is written to
rahparvaz/public/css/<theme>_theme.css; edit the template, never the generated file.
With no arguments every theme is rebuilt.
"""

import sys
from pathlib import Path
from urllib.parse import quote

import palette

HERE = Path(__file__).resolve().parent
OUTPUT = HERE.parents[1] / "rahparvaz/public/css"


def url(svg):
	return 'url("data:image/svg+xml,' + quote(svg, safe="/:='. -,") + '")'


# --- Firuzeh ---------------------------------------------------------------------------


# Page: a girih lattice, diamonds joined by fine lines, jade dots where they meet.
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
	"GIRIH_LIGHT": girih("#0e8c88", "0.075", "#2e8a5e", "0.32"),
	"GIRIH_DARK": girih("#2bb3ad", "0.07", "#6cc79a", "0.26"),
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


# Page: silver flecks on lapis paper (noghre-afshan), four-point stars and dots scattered
# over a 120px tile.
def afshan(color, star_opacity, dot_opacity):
	paths = "".join(star(*p) for p in STARS)
	circles = "".join(f"<circle cx='{x}' cy='{y}' r='{r}'/>" for x, y, r in DOTS)
	return url(
		f"<svg xmlns='http://www.w3.org/2000/svg' width='120' height='120' viewBox='0 0 120 120'>"
		f"<path d='{paths}' fill='{color}' fill-opacity='{star_opacity}'/>"
		f"<g fill='{color}' fill-opacity='{dot_opacity}'>{circles}</g></svg>"
	)


# Sidebar: the page's four-point star, small and set in a regular half-drop grid with a
# bead between, so it reads as a fine texture under the panel's labels.
def star_grid(color, star_opacity, dot_opacity):
	beads = "".join(f"<circle cx='{x}' cy='{y}' r='0.9'/>" for x, y in ((0, 0), (26, 0), (0, 26), (26, 26)))
	return url(
		f"<svg xmlns='http://www.w3.org/2000/svg' width='26' height='26' viewBox='0 0 26 26'>"
		f"<path d='{star(13, 13, 3.4)}' fill='{color}' fill-opacity='{star_opacity}'/>"
		f"<g fill='{color}' fill-opacity='{dot_opacity}'>{beads}</g></svg>"
	)


LAJEVARD = {
	"AFSHAN_LIGHT": afshan("#6b7da8", "0.30", "0.36"),
	"AFSHAN_DARK": afshan("#c3cde6", "0.16", "0.2"),
	"STARS_DARK": star_grid("#c3cde6", "0.16", "0.22"),
	"STARS_ON_LIGHT": star_grid("#23408e", "0.2", "0.28"),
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


# --- Golab -----------------------------------------------------------------------------

# (x, y, scale, rotation) of the blossoms and of the loose petals on a 200px tile.
BLOSSOMS = [(34, 40, 1.05, 10), (138, 28, 0.75, 40), (164, 124, 1.1, -15), (70, 138, 0.8, 25)]
PETALS = [(92, 74, 0.8, 70), (22, 104, 0.6, 150), (118, 178, 0.75, 20), (182, 70, 0.6, 110)]
PETAL = "M0 0C-3.4 -1.8 -3.6 -6.6 -.9 -7.4L0 -6.6 .9 -7.4C3.6 -6.6 3.4 -1.8 0 0z"


# Page: small five-petal rose blossoms and loose petals scattered over the paper.
def blossom(color, opacity, heart, heart_opacity):
	petals = "".join(f"<path d='{PETAL}' transform='rotate({angle})'/>" for angle in range(0, 360, 72))
	flowers = "".join(
		f"<use href='#f' transform='translate({x} {y}) rotate({r}) scale({s})'/>" for x, y, s, r in BLOSSOMS
	)
	loose = "".join(
		f"<path d='{PETAL}' transform='translate({x} {y}) rotate({r}) scale({s})'/>" for x, y, s, r in PETALS
	)
	hearts = "".join(f"<circle cx='{x}' cy='{y}' r='{1.5 * s:.2f}'/>" for x, y, s, _r in BLOSSOMS)
	return url(
		f"<svg xmlns='http://www.w3.org/2000/svg' width='200' height='200' viewBox='0 0 200 200'>"
		f"<defs><g id='f'>{petals}</g></defs><g fill='{color}' fill-opacity='{opacity}'>{flowers}{loose}</g>"
		f"<g fill='{heart}' fill-opacity='{heart_opacity}'>{hearts}</g></svg>"
	)


# Sidebar: rosewater drops in a half-drop grid, small enough to sit under the labels.
def drops(color, opacity):
	drop = "M0 -4.2C1.5 -1.9 2.6 -.5 2.6 1.1A2.6 2.6 0 0 1 -2.6 1.1C-2.6 -.5 -1.5 -1.9 0 -4.2z"
	return url(
		f"<svg xmlns='http://www.w3.org/2000/svg' width='28' height='28' viewBox='0 0 28 28'>"
		f"<g fill='{color}' fill-opacity='{opacity}'><path d='{drop}' transform='translate(7 8)'/>"
		f"<path d='{drop}' transform='translate(21 22) scale(.7)'/></g></svg>"
	)


GOLAB = {
	"BLOSSOM_LIGHT": blossom("#d8477f", "0.1", "#915f99", "0.2"),
	"BLOSSOM_DARK": blossom("#f596b7", "0.06", "#c9a0d0", "0.14"),
	"DROPS_LIGHT": drops("#b02e69", "0.13"),
	"DROPS_DARK": drops("#f6bfd1", "0.1"),
}


THEMES = {"firuzeh": FIRUZEH, "lajevard": LAJEVARD, "zarrin": ZARRIN, "golab": GOLAB}


# --- Palettes ---------------------------------------------------------------------------

# Each of Frappe's hue families moves to (palette hue in OKLCH degrees, chroma scale).
# Red, orange, amber, yellow and green keep their meaning (statuses) as theme-tuned tones;
# the others become palette colours.
PALETTES = {
	# Turquoise and jade, with petrol blue and sea-glass.
	"firuzeh": {
		"red": (25, 0.68),
		"orange": (48, 0.74),
		"amber": (62, 0.68),
		"yellow": (72, 0.62),
		"green": (158, 0.9),
		"teal": (189, 1.0),
		"cyan": (203, 0.85),
		"blue": (232, 0.6),
		"violet": (248, 0.55),
		"purple": (215, 0.5),
		"pink": (172, 0.55),
	},
	# Lapis and silver-blue, with ultramarine, indigo and azure.
	"lajevard": {
		"red": (22, 0.68),
		"orange": (48, 0.72),
		"amber": (62, 0.66),
		"yellow": (72, 0.6),
		"green": (165, 0.62),
		"teal": (222, 0.65),
		"cyan": (236, 0.7),
		"blue": (266, 1.0),
		"violet": (284, 0.85),
		"purple": (298, 0.6),
		"pink": (262, 0.35),
	},
	# Gold and black, with bronze, rose gold and warm graphite.
	"zarrin": {
		"red": (28, 0.72),
		"orange": (55, 0.75),
		"amber": (80, 0.95),
		"yellow": (90, 0.9),
		"green": (125, 0.55),
		"teal": (95, 0.25),
		"cyan": (90, 0.15),
		"blue": (80, 0.1),
		"violet": (60, 0.3),
		"purple": (45, 0.4),
		"pink": (35, 0.5),
	},
	# Damask rose, with mauve, plum and lilac. Red is turned to brick so that a warning
	# never reads as the theme's own pink.
	"golab": {
		"red": (32, 0.85),
		"orange": (52, 0.74),
		"amber": (66, 0.66),
		"yellow": (78, 0.6),
		"green": (152, 0.5),
		"teal": (330, 0.62),
		"cyan": (312, 0.6),
		"blue": (318, 0.6),
		"violet": (302, 0.6),
		"purple": (334, 0.62),
		"pink": (358, 0.95),
	},
}
# The hue families desk_themes.js asks the theme for when a chart requests a colour.
CHART_FAMILIES = ("red", "orange", "yellow", "green", "teal", "blue", "purple", "pink")


def palette_values(theme, ramps):
	spec = PALETTES[theme]
	light = ramps["light"]

	def tones(step):
		return " ".join(f"--rp-chart-{f}: {palette.tone(spec, light, f, step)};" for f in CHART_FAMILIES)

	return {
		"RAMPS_LIGHT": palette.ramp_css(spec, ramps["light"]),
		"RAMPS_DARK": palette.ramp_css(spec, ramps["dark"]),
		"CHART_TONES_LIGHT": tones(600),
		"CHART_TONES_DARK": tones(400),
	}


def build(theme, ramps):
	css = (HERE / f"{theme}_template.css").read_bytes().decode("utf-8")
	for key, value in {**THEMES[theme], **palette_values(theme, ramps)}.items():
		css = css.replace(f"@@{key}@@", value)
	if "@@" in css or css.count("{") != css.count("}"):
		raise SystemExit(f"{theme}: unfilled placeholder or unbalanced braces")
	target = OUTPUT / f"{theme}_theme.css"
	target.write_bytes(css.encode("utf-8"))
	print(f"wrote {target.relative_to(HERE.parents[1])}")


if __name__ == "__main__":
	frappe_ramps = palette.frappe_ramps(HERE)
	for name in sys.argv[1:] or THEMES:
		build(name, frappe_ramps)
