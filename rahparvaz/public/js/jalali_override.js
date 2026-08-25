// Rah Parvaz: Jalali calendar override.
// Storage stays Gregorian (Frappe's native format) everywhere.
// This file only changes what's displayed/typed in the browser.
// Nothing in apps/frappe is modified - this monkey-patches at runtime,
// loaded via our own app's hooks.py (app_include_js).

frappe.provide("rahparvaz.jalali");

const PERSIAN_DIGITS = ["۰", "۱", "۲", "۳", "۴", "۵", "۶", "۷", "۸", "۹"];

rahparvaz.jalali.to_persian_digits = function (str) {
	return String(str).replace(/[0-9]/g, (d) => PERSIAN_DIGITS[Number(d)]);
};

rahparvaz.jalali.to_latin_digits = function (str) {
	return String(str).replace(/[۰-۹]/g, (d) => String(PERSIAN_DIGITS.indexOf(d)));
};

rahparvaz.jalali.pad2 = function (n) {
	return String(n).padStart(2, "0");
};

// Gregorian system-format string (YYYY-MM-DD) -> Jalali display string (Persian digits)
rahparvaz.jalali.gregorian_str_to_jalali_display = function (val) {
	const [gy, gm, gd] = val.split("-").map(Number);
	const j = RPJalaali.toJalaali(gy, gm, gd);
	const jalali_str = `${j.jy}/${rahparvaz.jalali.pad2(j.jm)}/${rahparvaz.jalali.pad2(j.jd)}`;
	return rahparvaz.jalali.to_persian_digits(jalali_str);
};

// Jalali display string (Persian or Latin digits, Y/M/D) -> Gregorian system-format string
rahparvaz.jalali.jalali_display_to_gregorian_str = function (val) {
	const latin = rahparvaz.jalali.to_latin_digits(val).trim();
	const parts = latin.split(/[\/\-]/).map(Number);
	if (parts.length !== 3 || parts.some((p) => Number.isNaN(p))) {
		return null; // caller falls back to original behaviour
	}
	const [jy, jm, jd] = parts;
	const g = RPJalaali.toGregorian(jy, jm, jd);
	return `${g.gy}-${rahparvaz.jalali.pad2(g.gm)}-${rahparvaz.jalali.pad2(g.gd)}`;
};

(function patch_frappe_datetime() {
	const original_str_to_user = frappe.datetime.str_to_user;
	const original_user_to_str = frappe.datetime.user_to_str;
	const original_validate = frappe.datetime.validate;

	frappe.datetime.str_to_user = function (val, only_time = false, only_date = false) {
		if (!val || only_time) {
			return original_str_to_user.call(this, val, only_time, only_date);
		}
		const is_date_only = only_date || (typeof val === "string" && val.indexOf(" ") === -1);
		if (!is_date_only) {
			// Datetime (has a time component) - not yet Jalali-converted.
			// Falls back to original (Gregorian) behaviour until we verify
			// datetime.js the same way we verified date.js.
			return original_str_to_user.call(this, val, only_time, only_date);
		}
		try {
			return rahparvaz.jalali.gregorian_str_to_jalali_display(val);
		} catch (e) {
			console.error("Jalali conversion failed for", val, e);
			return original_str_to_user.call(this, val, only_time, only_date);
		}
	};

	frappe.datetime.user_to_str = function (val, only_time = false) {
		if (!val || only_time) {
			return original_user_to_str.call(this, val, only_time);
		}
		if (typeof val === "string" && val.indexOf(" ") !== -1) {
			// Has a time component - fall back for now (see note above).
			return original_user_to_str.call(this, val, only_time);
		}
		const converted = rahparvaz.jalali.jalali_display_to_gregorian_str(val);
		if (converted === null) {
			return original_user_to_str.call(this, val, only_time);
		}
		return converted;
	};

	frappe.datetime.validate = function (d) {
		if (typeof d === "string") {
			const converted = rahparvaz.jalali.jalali_display_to_gregorian_str(d);
			if (converted !== null) return true;
		}
		return original_validate.call(this, d);
	};
})();

// Disable the Gregorian jQuery UI calendar popup for Date fields.
// Users type the Jalali date directly for now (e.g. 1405/06/02).
// A real Jalali popup widget is a separate, later step - see project notes.
frappe.ui.form.ControlDate.prototype.make_picker = function () {
	this.set_t_for_today();
};
