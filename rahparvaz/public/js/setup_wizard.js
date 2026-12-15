// The setup wizard's first fiscal year for Iran is the Jalali year, 1 Farvardin to the end of Esfand (accounting/charts/fiscal_year.py
// names it). ERPNext's wizard gives Iran a fixed 23 June start and ends any year 12 Gregorian months later.
frappe.provide("rahparvaz.setup");

rahparvaz.setup.IRAN = "Iran";

rahparvaz.setup.jalali_parts = function (iso) {
	const value = window.rahparvaz?.calendar?.jalaliFromISO(iso);
	return value ? value.split("/").map(Number) : null;
};

rahparvaz.setup.from_jalali = function (year, month, day) {
	if (month > 12) [year, month] = [year + 1, month - 12];
	return window.rahparvaz.calendar.isoFromJalali(`${year}/${month}/${day}`);
};

/** The day before the same Jalali date a year later: where a year that starts on ``start`` ends. */
rahparvaz.setup.jalali_year_end = function (start) {
	const parts = rahparvaz.setup.jalali_parts(start);
	if (!parts) return null;
	const [year, month, day] = parts;
	const next =
		rahparvaz.setup.from_jalali(year + 1, month, day) ||
		rahparvaz.setup.from_jalali(year + 1, month + 1, 1);
	return next && frappe.datetime.add_days(next, -1);
};

rahparvaz.setup.is_iran = function () {
	return (
		(frappe.wizard?.values?.country || frappe.defaults.get_default("country")) ===
		rahparvaz.setup.IRAN
	);
};

frappe.setup.on("before_load", function () {
	const slide = (erpnext.setup?.slides_settings || []).find(
		(item) => item.name === "organization"
	);
	if (!slide || slide.rahparvaz_jalali_year) return;
	slide.rahparvaz_jalali_year = true;

	const set_fy_dates = slide.set_fy_dates;
	slide.set_fy_dates = function (wizard_slide) {
		set_fy_dates.call(this, wizard_slide);
		const today = rahparvaz.setup.jalali_parts(frappe.datetime.get_today());
		if (!rahparvaz.setup.is_iran() || !today) return;
		const start = rahparvaz.setup.from_jalali(today[0], 1, 1);
		wizard_slide.get_field("fy_start_date").set_value(start);
		wizard_slide.get_field("fy_end_date").set_value(rahparvaz.setup.jalali_year_end(start));
	};

	const bind_events = slide.bind_events;
	slide.bind_events = function (wizard_slide) {
		bind_events.call(this, wizard_slide);
		// After ERPNext's own handler, which ends the year 12 Gregorian months later.
		wizard_slide.get_input("fy_start_date").on("change", function () {
			if (!rahparvaz.setup.is_iran()) return;
			const end = rahparvaz.setup.jalali_year_end(
				wizard_slide.form.fields_dict.fy_start_date.get_value()
			);
			if (end) wizard_slide.form.fields_dict.fy_end_date.set_value(end);
		});
	};
});
