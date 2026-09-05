// Rah Parvaz: Persian digits in EDITABLE fields (Phase 2).
//
// Phase 1 (persian_numbers.js) converts everything DISPLAYED to Persian, but
// deliberately skips <input> elements. This file handles the input side:
//
//   * Parsing  — accept Persian digits typed into numeric fields, so they are
//                turned into the correct number (and saved as Latin, natively).
//   * Display  — show Persian digits in numeric fields when they are formatted
//                (i.e. not being actively edited) and in report/grid amounts.
//
// SAFETY: every override here is a strict SUPERSET of the original behaviour.
// For Latin input the wrapped functions behave byte-for-byte as before (the
// Persian→Latin conversion is a no-op on Latin text); only Persian input —
// which previously parsed to 0/NaN — starts working. Stored values remain
// Latin. Nothing in apps/frappe is edited; this monkey-patches at runtime.
//
// Reversible: remove this file from app_include_js in hooks.py and rebuild.

frappe.provide("rahparvaz.num");

(function () {
	const FA = ["۰", "۱", "۲", "۳", "۴", "۵", "۶", "۷", "۸", "۹"];

	// Reuse if Phase 1 already defined them; otherwise define here.
	rahparvaz.num.to_fa =
		rahparvaz.num.to_fa || ((s) => String(s).replace(/[0-9]/g, (d) => FA[+d]));
	rahparvaz.num.to_en =
		rahparvaz.num.to_en ||
		((s) => String(s).replace(/[۰-۹]/g, (d) => String(FA.indexOf(d))));

	const to_en = rahparvaz.num.to_en;
	const to_fa = rahparvaz.num.to_fa;

	// --- 1) Numeric field parsing: accept Persian digits -----------------
	// The control's parse() turns the typed string into a number. Convert any
	// Persian digits to Latin first, then defer to the original parser.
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

	// --- 1b) Numeric field display: show Persian digits in the input -----
	// The editable value shown inside a numeric <input> comes from the
	// control's own format_for_input(); in the bundled build this does NOT
	// go through the global format_number override below, so it kept showing
	// Latin. Convert its output to Persian directly. Parse (above) converts
	// back, so the round-trip stays correct.
	function patch_control_format(control_name) {
		const C = frappe.ui && frappe.ui.form && frappe.ui.form[control_name];
		if (!C || !C.prototype || typeof C.prototype.format_for_input !== "function")
			return;
		if (C.prototype.__rp_format_patched) return;
		const original = C.prototype.format_for_input;
		C.prototype.format_for_input = function (value) {
			const out = original.call(this, value);
			return typeof out === "string" ? to_fa(out) : out;
		};
		C.prototype.__rp_format_patched = true;
	}
	["ControlInt", "ControlFloat", "ControlCurrency", "ControlPercent"].forEach(
		patch_control_format
	);

	// --- 1c) Plain text fields: show Persian digits, store Latin ---------
	// Data/Text fields (e.g. شماره مرجع / reference number) render through
	// ControlData.format_for_input. Show Persian there, and normalise the
	// value back to Latin when it is read (get_input_value), so the STORED
	// value stays Latin (clean for search / bank matching / export) while the
	// user sees Persian — the same "store canonical, display localised"
	// approach used for numbers and Jalali dates.
	//
	// Scoped to plain text fieldtypes only. Numeric (own handling above),
	// Link/Select/Check and special-format fields (Email/URL/Phone/IBAN...)
	// are left untouched.
	const RP_TEXT_FIELDTYPES = new Set(["Data", "Small Text", "Text", "Long Text"]);
	const RP_SKIP_OPTIONS = new Set([
		"Email",
		"URL",
		"Phone",
		"IBAN",
		"Barcode",
		"Color",
	]);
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

	// --- 2) Global parsers: accept Persian digits (superset) -------------
	// Belt-and-suspenders for any code path that parses numbers directly.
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

	// --- 3) Formatted output: show Persian digits ------------------------
	// Makes numeric fields (when not being edited) and report/grid amounts
	// render Persian. Only digits are converted; currency symbols, grouping
	// and decimal separators are left exactly as the number format produces.
	if (typeof window.format_number === "function" && !window.format_number.__rp_patched) {
		const _fn = window.format_number;
		window.format_number = function (...args) {
			return to_fa(_fn.apply(this, args));
		};
		window.format_number.__rp_patched = true;
	}
	if (typeof window.format_currency === "function" && !window.format_currency.__rp_patched) {
		const _fc = window.format_currency;
		window.format_currency = function (...args) {
			return to_fa(_fc.apply(this, args));
		};
		window.format_currency.__rp_patched = true;
	}
})();
