// Rahparvaz desk themes: adds each theme family's Light / Night / Automatic modes to the
// Switch Theme dialog. A family's mode still sets data-theme to plain "light" or "dark",
// so all of Frappe's own styling applies; data-rp-theme="<family>" scopes the palette in
// desk_themes.css and <family>_theme.css.
(function () {
	"use strict";
	if (!frappe.ui?.ThemeSwitcher || frappe.ui.ThemeSwitcher.prototype.rahparvazThemes) return;

	// Labels are translated through rahparvaz/translations.
	const FAMILIES = {
		firuzeh: {
			light: { label: "Firuzeh Light", info: "Turquoise on warm light surfaces" },
			dark: { label: "Firuzeh Night", info: "Turquoise on deep teal surfaces" },
			automatic: {
				label: "Firuzeh Automatic",
				info: "Switches between Firuzeh Light and Firuzeh Night with the system theme",
			},
		},
		lajevard: {
			light: { label: "Lajevard Light", info: "Lapis and gold on ivory paper" },
			dark: { label: "Lajevard Night", info: "Lapis and gold on midnight blue" },
			automatic: {
				label: "Lajevard Automatic",
				info: "Switches between Lajevard Light and Lajevard Night with the system theme",
			},
		},
		zarrin: {
			light: { label: "Zarrin Light", info: "Gold on white" },
			dark: { label: "Zarrin Night", info: "Gold on black" },
			automatic: {
				label: "Zarrin Automatic",
				info: "Switches between Zarrin Light and Zarrin Night with the system theme",
			},
		},
		golab: {
			light: { label: "Golab Light", info: "Damask rose on petal paper" },
			dark: { label: "Golab Night", info: "Rose on deep mulberry" },
			automatic: {
				label: "Golab Automatic",
				info: "Switches between Golab Light and Golab Night with the system theme",
			},
		},
	};
	const root = document.documentElement;

	// "Firuzeh Light", "firuzeh light" and "firuzeh-light" all mean the same mode.
	function parse(mode) {
		const value = String(mode || "light")
			.trim()
			.toLowerCase()
			.replace(/\s+/g, "-");
		const family = Object.keys(FAMILIES).find((name) => value.startsWith(`${name}-`));
		return family
			? { family, mode: value.slice(family.length + 1), value }
			: { family: null, mode: value, value };
	}

	// desk.html writes the stored value with a space; settle on one spelling before the
	// desk starts watching this attribute.
	root.setAttribute("data-theme-mode", parse(root.getAttribute("data-theme-mode")).value);

	frappe.ui.set_theme = (theme) => {
		const { family, mode } = parse(root.getAttribute("data-theme-mode"));
		if (family) root.setAttribute("data-rp-theme", family);
		else root.removeAttribute("data-rp-theme");
		if (!theme) {
			theme =
				mode === "automatic"
					? frappe.ui.dark_theme_media_query.matches
						? "dark"
						: "light"
					: mode;
		}
		root.setAttribute("data-theme", theme);
	};
	frappe.ui.set_theme();

	const Switcher = frappe.ui.ThemeSwitcher.prototype;
	Switcher.rahparvazThemes = true;

	const fetch_themes = Switcher.fetch_themes;
	Switcher.fetch_themes = function () {
		return fetch_themes.call(this).then((themes) => {
			// Same order as Frappe's own row, so the dialog's columns line up by mode.
			for (const [family, modes] of Object.entries(FAMILIES)) {
				for (const mode of ["automatic", "light", "dark"]) {
					const { label, info } = modes[mode];
					themes.push({ name: `${family}-${mode}`, label: __(label), info: __(info) });
				}
			}
			return themes;
		});
	};

	// Core draws a preview window per card with data-theme="<theme.name>" (two windows,
	// light and dark, only for its own "automatic"). Point a family's window at the plain
	// light/dark styles plus the family scope, as the page itself would be, and give a
	// family's Automatic card both windows.
	const get_preview_html = Switcher.get_preview_html;
	Switcher.get_preview_html = function (theme) {
		const $preview = get_preview_html.call(this, theme);
		const { family, mode } = parse(theme.name);
		if (family) {
			const $window = $preview.find(".theme-preview-container").first();
			$window.attr({
				"data-theme": mode === "dark" ? "dark" : "light",
				"data-rp-theme": family,
			});
			if (mode === "automatic")
				$window.clone().attr("data-theme", "dark").insertAfter($window);
		}
		return $preview;
	};

	// --- Charts ---------------------------------------------------------------------
	// Frappe Charts writes colours inline, so a theme cannot restyle them from CSS. Every
	// chart is created through frappe.Chart, so colours are chosen there instead:
	// - no colours asked for: the theme's categorical palette (--rp-chart-1..6);
	// - colours asked for: each keeps its meaning (red stays red) but takes the theme's
	//   tone of that hue family (--rp-chart-red, -green, ...), pale requests stay pale;
	// - heatmaps: the theme's ramp (--rp-chart-heat-0..4).
	// Stock themes get the library's own colours. Charts already on screen are recoloured
	// in place when the theme changes.

	const NAMED_FAMILY = {
		red: "red",
		"light-red": "red",
		orange: "orange",
		"light-orange": "orange",
		yellow: "yellow",
		"light-yellow": "yellow",
		green: "green",
		"light-green": "green",
		teal: "teal",
		"light-teal": "teal",
		cyan: "teal",
		"light-cyan": "teal",
		blue: "blue",
		"light-blue": "blue",
		"dark-blue": "blue",
		purple: "purple",
		violet: "purple",
		"light-purple": "purple",
		pink: "pink",
		"light-pink": "pink",
		magenta: "pink",
		grey: "grey",
		gray: "grey",
		"light-grey": "grey",
		"dark-grey": "grey",
	};
	const LIBRARY_DEFAULTS = [
		"#F683AE",
		"#318AD8",
		"#48BB74",
		"#A6B1B9",
		"#F56B6B",
		"#FACF7A",
		"#44427B",
		"#5FD8C4",
		"#15CCEF",
		"#F8814F",
	];
	const LIBRARY_HEATMAP = ["#ebedf0", "#c6e48b", "#7bc96f", "#239a3b", "#196127"];

	const probe = document.createElement("span");
	function to_rgb(color) {
		probe.style.color = "";
		probe.style.color = color;
		if (!probe.style.color) return null;
		if (!probe.isConnected) document.body.append(probe);
		const m = getComputedStyle(probe).color.match(/[\d.]+/g);
		return m ? m.slice(0, 3).map(Number) : null;
	}
	const to_hex = (rgb) =>
		"#" + rgb.map((v) => Math.round(v).toString(16).padStart(2, "0")).join("");
	const mix = (a, b, t) => to_hex(a.map((v, i) => v + (b[i] - v) * t));

	function hue_family(rgb) {
		const [r, g, b] = rgb.map((v) => v / 255);
		const max = Math.max(r, g, b),
			min = Math.min(r, g, b),
			d = max - min,
			l = (max + min) / 2;
		const s = d === 0 ? 0 : d / (1 - Math.abs(2 * l - 1));
		if (s < 0.18) return "grey";
		let h = max === r ? ((g - b) / d) % 6 : max === g ? (b - r) / d + 2 : (r - g) / d + 4;
		h = (h * 60 + 360) % 360;
		if (h < 12 || h >= 345) return "red";
		if (h < 38) return "orange";
		if (h < 70) return "yellow";
		if (h < 160) return "green";
		if (h < 192) return "teal";
		if (h < 235) return "blue";
		if (h < 290) return "purple";
		return "pink";
	}

	function theme_var(name) {
		return getComputedStyle(root).getPropertyValue(`--rp-chart-${name}`).trim();
	}

	// The colours a chart should use now; null means "let the library decide".
	function chart_colors(type, requested) {
		if (!root.hasAttribute("data-rp-theme") || !theme_var("1")) return null;
		const asked = (requested || []).filter(Boolean);
		if (type === "heatmap") {
			return asked.length
				? asked.map(themed_color)
				: [0, 1, 2, 3, 4].map((i) => theme_var(`heat-${i}`));
		}
		const palette = [1, 2, 3, 4, 5, 6].map((i) => theme_var(String(i)));
		return [...asked.map(themed_color), ...palette, ...palette];
	}

	function themed_color(color) {
		const name = String(color).toLowerCase();
		const rgb = name in NAMED_FAMILY ? null : to_rgb(color);
		const family = NAMED_FAMILY[name] || (rgb && hue_family(rgb));
		const tone = family && to_rgb(theme_var(family));
		if (!tone) return color;
		// "light-blue" and other pale requests are pale for a reason (backgrounds, ranges).
		const pale =
			name.startsWith("light-") ||
			(rgb && Math.max(...rgb) + Math.min(...rgb) > 2 * 255 * 0.8);
		return pale
			? mix(
					tone,
					to_rgb(getComputedStyle(root).getPropertyValue("--card-bg").trim()) || [
						255, 255, 255,
					],
					0.55
			  )
			: to_hex(tone);
	}

	// frappe.utils.make_chart fills in Frappe's own list for a chart that names no colours.
	// That list carries no meaning, and by family its shades would turn out the same.
	function asked_colors(colors) {
		const filler = frappe.utils.get_chart_palette?.() || [];
		const filled = filler.length && colors?.length === filler.length;
		return filled && filler.every((color, i) => color === colors[i]) ? undefined : colors;
	}

	// A line through a single point draws nothing (and dashboards hide the dots), so a
	// line chart with one label, such as one fiscal year, is drawn as bars instead.
	const LINE_TYPES = ["line", "axis-mixed"];
	function point_shape(type, data) {
		if (!LINE_TYPES.includes(type || "line") || data?.labels?.length !== 1) return [type, data];
		const datasets = (data.datasets || []).map((d) =>
			d.chartType === "line" ? { ...d, chartType: "bar" } : d
		);
		return ["bar", { ...data, datasets }];
	}

	// frappe.Chart returns the library's own chart object, so methods are set on it.
	function follow_points(chart, line_type) {
		const base_update = chart.update;
		chart.update = function (data, drawing = false) {
			if (drawing || !data) return base_update.call(this, data, drawing);
			const [shape, shaped] = point_shape(line_type, data);
			// The library builds a mixed chart as a "line" chart with typed series.
			const type = shape === "axis-mixed" ? "line" : shape;
			if (type === this.type) return base_update.call(this, shaped, drawing);
			// Bars and lines are separate parts of the drawing: switching needs a full redraw.
			this.type = type;
			if (this.rawChartArgs) this.rawChartArgs.type = type;
			this.data = this.prepareData(structuredClone(shaped));
			this.draw();
		};
	}

	const live_charts = new Set();
	const BaseChart = frappe.Chart;
	frappe.Chart = class RahparvazChart extends BaseChart {
		constructor(parent, options = {}) {
			const requested = asked_colors(options.colors);
			const colors = chart_colors(options.type, requested);
			const [type, data] = point_shape(options.type, options.data);
			super(parent, { ...options, type, data, ...(colors ? { colors } : {}) });
			this.rahparvaz_requested = requested;
			this.rahparvaz_type = options.type;
			if (LINE_TYPES.includes(options.type || "line") && this.update)
				follow_points(this, options.type || "line");
			live_charts.add(new WeakRef(this));
		}
	};

	// Give a drawn chart the current theme's colours and let the library redraw it. Its
	// resize redraws read the original arguments, so those are updated too.
	function recolor(chart) {
		if (!chart.parent?.isConnected || typeof chart.draw !== "function") return false;
		const requested = chart.rahparvaz_requested;
		const colors =
			chart_colors(chart.rahparvaz_type, requested) ||
			(chart.rahparvaz_type === "heatmap" && !requested?.length
				? LIBRARY_HEATMAP
				: [...library_colors(requested), ...LIBRARY_DEFAULTS]);
		chart.colors = colors;
		if (chart.rawChartArgs) chart.rawChartArgs.colors = colors;
		chart.draw(true);
		return true;
	}

	// What the library itself would have used for requested colours (names to its hex).
	const LIBRARY_NAMED = {
		red: "#F56B6B",
		"light-red": "#F6DFDF",
		orange: "#F8814F",
		"light-orange": "#FECDB8",
		yellow: "#FACF7A",
		"light-yellow": "#FEE9BF",
		green: "#48BB74",
		"light-green": "#48BB74",
		teal: "#5FD8C4",
		"light-teal": "#D3FDF6",
		cyan: "#15CCEF",
		"light-cyan": "#DDF8FD",
		blue: "#318AD8",
		"light-blue": "#BFDDF7",
		purple: "#44427B",
		"light-purple": "#E8E8F7",
		pink: "#F683AE",
		"light-pink": "#FED7E5",
		grey: "#A6B1B9",
		"light-grey": "#F4F5F6",
	};
	const library_colors = (requested) =>
		(requested || []).filter(Boolean).map((c) => LIBRARY_NAMED[String(c).toLowerCase()] || c);

	// A timer rather than requestAnimationFrame: frames pause in background tabs, and a
	// theme switched there must still recolour the charts.
	let pending = false;
	new MutationObserver(() => {
		if (pending) return;
		pending = true;
		setTimeout(() => {
			pending = false;
			for (const ref of [...live_charts]) {
				const chart = ref.deref();
				if (!chart || !recolor(chart)) live_charts.delete(ref);
			}
		});
	}).observe(root, { attributes: true, attributeFilter: ["data-theme", "data-rp-theme"] });
})();
