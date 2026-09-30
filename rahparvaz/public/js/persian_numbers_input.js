// Rah Parvaz: Persian digits in EDITABLE fields (Phase 2).
//
// Phase 1 (persian_numbers.js) converts everything DISPLAYED to Persian
// (reports, read-only values, grids) and skips <input> elements. This file
// handles the input side, with one hard rule for safety:
//
//   *** AMOUNT / NUMBER inputs must never contain Persian digits. ***
//
// Why: a numeric field's value is submitted as-is. In grid rows (e.g. Journal
// Entry) the value is committed straight from the input text, bypassing the
// control's parse(). If that text is Persian ("۱۰۰۰"), the server's Python
// reads it as 0 — a silent zero on a money field. Unacceptable for accounting.
//
// So:
//   - Numeric fields (Int/Float/Currency/Percent): the live handler normalises
//     any Persian digits the user types back to LATIN immediately, and we do
//     NOT push Persian into their formatted display. They are always Latin in
//     the box; their DISPLAYED value in reports/read-only views is still shown
//     Persian by the Phase 1 display layer.
//   - Text (Data/Text/…), Date, and Link fields: shown Persian in the box,
//     with every logic/search/stored path routed back to Latin (sections
//     1c/1e), because those values are normalised before they are used.
//
// Nothing in apps/frappe is edited; this monkey-patches at runtime.
// Reversible: remove this file from app_include_js in hooks.py and rebuild.

frappe.provide("rahparvaz.num");

(function () {
	const FA = ["۰", "۱", "۲", "۳", "۴", "۵", "۶", "۷", "۸", "۹"];

	rahparvaz.num.to_fa =
		rahparvaz.num.to_fa || ((s) => String(s).replace(/[0-9]/g, (d) => FA[+d]));
	rahparvaz.num.to_en =
		rahparvaz.num.to_en ||
		((s) => String(s).replace(/[۰-۹]/g, (d) => String(FA.indexOf(d))));

	const to_en = rahparvaz.num.to_en;
	const to_fa = rahparvaz.num.to_fa;

	// --- 1) Numeric parsing: accept Persian digits (safety net) ----------
	// If a Persian digit ever reaches a numeric control's parse(), convert it
	// to Latin first. (The live handler below already keeps numeric inputs
	// Latin; this is defence in depth for any path that does call parse.)
	function patch_control_parse(control_name) {
		const C = frappe.ui && frappe.ui.form && frappe.ui.form[control_name];
		if (!C || !C.prototype || typeof C.prototype.parse !== "function") return;
		if (C.prototype.__rp_parse_patched) return;
		const original = C.prototype.parse;
		C.prototype.parse = function (value) {
			if (typeof value === "string") value = to_en(value);
			return original.call(this, value);
		};
		C.prototype.__rp_parse_patched = true;
	}
	["ControlInt", "ControlFloat", "ControlCurrency", "ControlPercent"].forEach(
		patch_control_parse
	);

	// --- 1c) Plain text fields: show Persian digits, store Latin ---------
	// Data/Text fields (e.g. شماره مرجع) render through ControlData
	// .format_for_input. Show Persian there, and normalise back to Latin when
	// the value is read (get_input_value), so the STORED value stays Latin.
	// Scoped to plain text fieldtypes; special-format options are skipped.
	const RP_TEXT_FIELDTYPES = new Set(["Data", "Small Text", "Text", "Long Text"]);
	const RP_SKIP_OPTIONS = new Set(["Email", "URL", "Phone", "IBAN", "Barcode", "Color"]);
	function rp_is_text_convertible(df) {
		return (
			df &&
			RP_TEXT_FIELDTYPES.has(df.fieldtype) &&
			!RP_SKIP_OPTIONS.has(df.options)
		);
	}
	(function patch_text_control() {
		const C = frappe.ui && frappe.ui.form && frappe.ui.form.ControlData;
		if (!C || !C.prototype || C.prototype.__rp_text_patched) return;
		if (typeof C.prototype.format_for_input === "function") {
			const orig_fmt = C.prototype.format_for_input;
			C.prototype.format_for_input = function (value) {
				const out = orig_fmt.call(this, value);
				if (!rp_is_text_convertible(this.df)) return out;
				return typeof out === "string" ? to_fa(out) : out;
			};
		}
		if (typeof C.prototype.get_input_value === "function") {
			const orig_get = C.prototype.get_input_value;
			C.prototype.get_input_value = function () {
				const v = orig_get.call(this);
				if (!rp_is_text_convertible(this.df)) return v;
				return typeof v === "string" ? to_en(v) : v;
			};
		}
		C.prototype.__rp_text_patched = true;
	})();

	// --- 1d) Live conversion WHILE typing --------------------------------
	// Persian and Latin digits are the same length, so caret position is kept.
	//   * TO_FA fields (text, date, link): show Persian as you type. Their
	//     values are normalised to Latin elsewhere before use (1c/1e/jalali).
	//   * TO_EN fields (numeric): normalise Persian -> Latin as you type, so the
	//     amount is ALWAYS Latin and can never be submitted as a Persian string.
	// Link search boxes stay usable because Link's own search/validate paths
	// convert to Latin (section 1e); non-data inputs are skipped.
	const RP_TOFA_FIELDTYPES = new Set([
		"Data",
		"Small Text",
		"Text",
		"Long Text",
		"Date",
		"Link",
		"Dynamic Link",
	]);
	const RP_TOEN_FIELDTYPES = new Set(["Int", "Float", "Currency", "Percent"]);
	const RP_SKIP_INPUT_TYPES = new Set([
		"password",
		"email",
		"url",
		"tel",
		"number",
		"search",
		"date",
		"datetime-local",
		"time",
		"color",
		"range",
		"file",
	]);
	document.addEventListener(
		"input",
		function (e) {
			const el = e.target;
			if (!el || (el.tagName !== "INPUT" && el.tagName !== "TEXTAREA")) return;
			if (
				el.tagName === "INPUT" &&
				RP_SKIP_INPUT_TYPES.has((el.type || "").toLowerCase())
			)
				return;
			const wrapper = el.closest && el.closest(".frappe-control");
			if (!wrapper) return;
			const ft = wrapper.getAttribute("data-fieldtype");
			if (!ft) return;

			let converter = null;
			if (RP_TOFA_FIELDTYPES.has(ft)) {
				const opt = wrapper.getAttribute("data-options");
				if (opt && RP_SKIP_OPTIONS.has(opt)) return;
				converter = to_fa; // show Persian
			} else if (RP_TOEN_FIELDTYPES.has(ft)) {
				converter = to_en; // force Latin (money safety)
			} else {
				return;
			}

			const v = el.value;
			const converted = converter(v);
			if (converted === v) return;
			const start = el.selectionStart;
			const end = el.selectionEnd;
			el.value = converted;
			try {
				el.setSelectionRange(start, end);
			} catch (err) {
				/* some input types don't allow selection range */
			}
		},
		true
	);

	// --- 1e) Link fields: Persian display, Latin under the hood ----------
	// Show Persian in the box (typing via 1d, resting value via set_input_value)
	// while routing every logic path to Latin: the server search term
	// (get_search_args) and the text read on blur/validate (get_input_value).
	// Safe because the awesomplete filter is server-side and a picked
	// suggestion stores the item's own (Latin) value, not the box text.
	(function patch_link_control() {
		const C = frappe.ui && frappe.ui.form && frappe.ui.form.ControlLink;
		if (!C || !C.prototype || C.prototype.__rp_link_patched) return;
		if (typeof C.prototype.get_search_args === "function") {
			const orig_args = C.prototype.get_search_args;
			C.prototype.get_search_args = function (txt) {
				return orig_args.call(this, typeof txt === "string" ? to_en(txt) : txt);
			};
		}
		if (typeof C.prototype.get_input_value === "function") {
			const orig_get = C.prototype.get_input_value;
			C.prototype.get_input_value = function () {
				const v = orig_get.call(this);
				return typeof v === "string" ? to_en(v) : v;
			};
		}
		if (typeof C.prototype.set_input_value === "function") {
			const orig_set = C.prototype.set_input_value;
			C.prototype.set_input_value = function (value) {
				return orig_set.call(this, typeof value === "string" ? to_fa(value) : value);
			};
		}
		C.prototype.__rp_link_patched = true;
	})();

	// --- 2) Global parsers: accept Persian digits (superset, safety) -----
	if (typeof window.flt === "function" && !window.flt.__rp_patched) {
		const _flt = window.flt;
		window.flt = function (v, ...rest) {
			if (typeof v === "string") v = to_en(v);
			return _flt.call(this, v, ...rest);
		};
		window.flt.__rp_patched = true;
	}
	if (typeof window.cint === "function" && !window.cint.__rp_patched) {
		const _cint = window.cint;
		window.cint = function (v, ...rest) {
			if (typeof v === "string") v = to_en(v);
			return _cint.call(this, v, ...rest);
		};
		window.cint.__rp_patched = true;
	}
})();
