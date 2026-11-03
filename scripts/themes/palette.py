"""Theme palettes for Frappe's colour ramps.

Frappe draws every coloured element (status badges, avatars, alerts, danger buttons,
pills) from eleven hue ramps, --red-50 .. --pink-950, defined once for light and once
for dark in frappe/public/css/espresso/colors.css. A theme recolours all of them by
moving each hue family onto one of its own palette hues: every step keeps Frappe's
lightness (OKLCH L), so contrast and the light/dark mappings are unchanged, and takes
the palette hue with Frappe's chroma scaled by the theme.
"""

import math
import re
from pathlib import Path

FAMILIES = ("red", "orange", "amber", "yellow", "green", "teal", "cyan", "blue", "violet", "purple", "pink")
COLORS_CSS = "frappe/frappe/public/css/espresso/colors.css"


def _to_linear(c):
	c /= 255
	return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def _from_linear(c):
	return 12.92 * c if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055


def oklch(hex_color):
	r, g, b = (_to_linear(int(hex_color[i : i + 2], 16)) for i in (1, 3, 5))
	l = (0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b) ** (1 / 3)
	m = (0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b) ** (1 / 3)
	s = (0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b) ** (1 / 3)
	L = 0.2104542553 * l + 0.7936177850 * m - 0.0040720468 * s
	a = 1.9779984951 * l - 2.4285922050 * m + 0.4505937099 * s
	b_ = 0.0259040371 * l + 0.7827717662 * m - 0.8086757660 * s
	return L, math.hypot(a, b_), math.degrees(math.atan2(b_, a)) % 360


def _linear_rgb(L, C, H):
	a, b = C * math.cos(math.radians(H)), C * math.sin(math.radians(H))
	l = (L + 0.3963377774 * a + 0.2158037573 * b) ** 3
	m = (L - 0.1055613458 * a - 0.0638541728 * b) ** 3
	s = (L - 0.0894841775 * a - 1.2914855480 * b) ** 3
	return (
		4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s,
		-1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
		-0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s,
	)


def from_oklch(L, C, H):
	"""Hex for an OKLCH colour, lowering chroma until it fits in sRGB."""
	low, high = 0.0, C
	if any(not -1e-6 <= v <= 1 + 1e-6 for v in _linear_rgb(L, C, H)):
		for _ in range(24):
			mid = (low + high) / 2
			if all(-1e-6 <= v <= 1 + 1e-6 for v in _linear_rgb(L, mid, H)):
				low = mid
			else:
				high = mid
		C = low
	rgb = (min(1, max(0, _from_linear(v))) for v in _linear_rgb(L, C, H))
	return "#" + "".join(f"{round(v * 255):02x}" for v in rgb)


def frappe_ramps(start):
	"""Frappe's {"light"|"dark": {"red-500": "#e03434", ...}}, read from the bench."""
	start = Path(start).resolve()
	for folder in [start, *start.parents]:
		for candidate in (folder / COLORS_CSS, folder / "apps" / COLORS_CSS):
			if candidate.exists():
				css = candidate.read_text(encoding="utf-8")
				light, dark = re.split(r'^\[data-theme="dark"\]', css, maxsplit=1, flags=re.M)
				pattern = re.compile(rf"--((?:{'|'.join(FAMILIES)})-\d+):\s*(#[0-9a-fA-F]{{6}});")
				return {"light": dict(pattern.findall(light)), "dark": dict(pattern.findall(dark))}
	raise SystemExit(f"Cannot find {COLORS_CSS} above {start}")


def ramp_css(spec, ramp):
	"""Declarations moving each Frappe family onto the theme's (hue, chroma scale)."""
	lines = []
	for family in FAMILIES:
		hue, scale = spec[family]
		steps = sorted((k for k in ramp if k.startswith(family + "-")), key=lambda k: int(k.split("-")[1]))
		values = []
		for key in steps:
			L, C, _ = oklch(ramp[key])
			values.append(f"--{key}: {from_oklch(L, C * scale, hue)};")
		lines.append("\t" + " ".join(values))
	return "\n".join(lines).lstrip("\t")


def tone(spec, ramp, family, step):
	"""One palette tone: the theme's version of Frappe's <family>-<step>."""
	hue, scale = spec[family]
	L, C, _ = oklch(ramp[f"{family}-{step}"])
	return from_oklch(L, C * scale, hue)
