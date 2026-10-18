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
	};
	const root = document.documentElement;

	// "Firuzeh Light", "firuzeh light" and "firuzeh-light" all mean the same mode.
	function parse(mode) {
		const value = String(mode || "light").trim().toLowerCase().replace(/\s+/g, "-");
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
			theme = mode === "automatic"
				? (frappe.ui.dark_theme_media_query.matches ? "dark" : "light")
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
			for (const [family, modes] of Object.entries(FAMILIES)) {
				for (const [mode, { label, info }] of Object.entries(modes)) {
					themes.push({ name: `${family}-${mode}`, label: __(label), info: __(info) });
				}
			}
			return themes;
		});
	};

	// Core builds the preview card from theme.name; point a family's card at the plain
	// light/dark styles plus the family scope, as the page itself would be.
	const get_preview_html = Switcher.get_preview_html;
	Switcher.get_preview_html = function (theme) {
		const $preview = get_preview_html.call(this, theme);
		const { family, mode } = parse(theme.name);
		if (family) {
			const is_auto = mode === "automatic";
			$preview.find("[data-is-auto-theme]").attr({
				"data-theme": is_auto ? "light" : mode,
				"data-is-auto-theme": String(is_auto),
				"data-rp-theme": family,
			});
			$preview.find(".preview-check").attr("data-theme", is_auto ? "dark" : mode);
		}
		return $preview;
	};
})();
