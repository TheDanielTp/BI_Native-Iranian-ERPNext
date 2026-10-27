import { isValidJalaaliDate, jalaaliMonthLength, toGregorian, toJalaali } from "jalaali-js";

// The model and API always use ISO Gregorian dates. Only boundary controls,
// formatters and this calendar widget use Jalali values.
const MONTHS = [
	"فروردین",
	"اردیبهشت",
	"خرداد",
	"تیر",
	"مرداد",
	"شهریور",
	"مهر",
	"آبان",
	"آذر",
	"دی",
	"بهمن",
	"اسفند",
];
const WEEKDAYS = ["ش", "ی", "د", "س", "چ", "پ", "ج"];
const FA_DIGITS = "۰۱۲۳۴۵۶۷۸۹";
const toLatin = (value) =>
	String(value).replace(/[۰-۹٠-٩]/g, (digit) => {
		const fa = FA_DIGITS.indexOf(digit);
		return String(fa >= 0 ? fa : "٠١٢٣٤٥٦٧٨٩".indexOf(digit));
	});
const toPersian = (value) => String(value).replace(/[0-9]/g, (digit) => FA_DIGITS[Number(digit)]);
const pad = (value) => String(value).padStart(2, "0");

function jalaliFromISO(value) {
	const match = /^([0-9]{4})-([0-9]{2})-([0-9]{2})$/.exec(String(value || ""));
	if (!match) return null;
	const date = toJalaali(Number(match[1]), Number(match[2]), Number(match[3]));
	return `${date.jy}/${pad(date.jm)}/${pad(date.jd)}`;
}

function isoFromJalali(value) {
	const match = /^([0-9]{3,4})[/-]([0-9]{1,2})[/-]([0-9]{1,2})$/.exec(toLatin(value).trim());
	if (!match) return null;
	const [year, month, day] = match.slice(1).map(Number);
	if (!isValidJalaaliDate(year, month, day)) return null;
	const date = toGregorian(year, month, day);
	return `${date.gy}-${pad(date.gm)}-${pad(date.gd)}`;
}

function formatDate(value) {
	const date = jalaliFromISO(value);
	return date ? toPersian(date) : value;
}

function displayDateTime(value) {
	if (!value) return "";
	const userDateTime = frappe.datetime.convert_to_user_tz(value);
	const match = /^([0-9]{4}-[0-9]{2}-[0-9]{2})[ T]([0-9]{2}:[0-9]{2}(?::[0-9]{2})?)/.exec(
		userDateTime
	);
	return match ? `${formatDate(match[1])} ${toPersian(match[2])}` : value;
}

function parseInput(value, datetime = false) {
	if (!value) return "";
	const raw = toLatin(value).trim();
	const parts = /^([^ T]+)(?:[ T]([0-9]{1,2}:[0-9]{2}(?::[0-9]{2})?))?$/.exec(raw);
	if (!parts) return null;
	let date = isoFromJalali(parts[1]);
	if (!date && /^\d{4}-\d{2}-\d{2}$/.test(parts[1]) && Number(parts[1].slice(0, 4)) >= 1700) {
		date = parts[1];
	}
	if (!date) return null;
	if (!datetime) return date;
	const time = parts[2] || "00:00:00";
	return `${date} ${time.length === 5 ? `${time}:00` : time}`;
}

function installFormatters() {
	const originalStrToUser = frappe.datetime.str_to_user.bind(frappe.datetime);
	const originalUserToStr = frappe.datetime.user_to_str.bind(frappe.datetime);
	frappe.datetime.str_to_user = function (value, onlyTime = false, onlyDate = false) {
		if (!value || onlyTime) return originalStrToUser(value, onlyTime, onlyDate);
		const raw = String(value);
		if (onlyDate && /^\d{4}-\d{2}-\d{2}(?:[ T]|$)/.test(raw))
			return formatDate(raw.slice(0, 10));
		if (/^\d{4}-\d{2}-\d{2}$/.test(raw)) return formatDate(raw);
		if (/^\d{4}-\d{2}-\d{2}[ T]/.test(raw)) return displayDateTime(raw);
		return originalStrToUser(value, onlyTime, onlyDate);
	};
	frappe.datetime.user_to_str = function (value, onlyTime = false) {
		if (onlyTime || !value) return originalUserToStr(value, onlyTime);
		const parsed = parseInput(value, String(value).includes(" "));
		return parsed || originalUserToStr(value, onlyTime);
	};
	frappe.datetime.obj_to_user = function (date) {
		return formatDate(
			`${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`
		);
	};
	frappe.datetime.global_date_format = function (date) {
		return frappe.datetime.str_to_user(date);
	};
	frappe.form.formatters.Datetime = (value) => displayDateTime(value);
	window.rahparvaz = window.rahparvaz || {};
	window.rahparvaz.calendar = { formatDate, isoFromJalali, jalaliFromISO, toLatin, toPersian };
}

class JalaliPicker {
	constructor() {
		this.$root = $('<div class="rahparvaz-jalali-picker" dir="rtl" role="dialog"></div>')
			.appendTo(document.body)
			.hide();
		this.$root.on("mousedown.rahparvaz_jalali", (event) => event.stopPropagation());
		$(document).on("mousedown.rahparvaz_jalali", (event) => {
			if (
				this.control &&
				!this.$root[0].contains(event.target) &&
				event.target !== this.control.$input[0]
			)
				this.hide();
		});
		$(window).on("resize.rahparvaz_jalali scroll.rahparvaz_jalali", () => this.position());
	}

	show(control) {
		this.control = control;
		this.rangeStart = null;
		const current = control.get_model_value?.();
		const iso = Array.isArray(current) ? current[0] : current;
		const today = frappe.datetime.nowdate();
		const enteredDate = toLatin(control.$input.val() || "").match(
			/[0-9]{3,4}[/-][0-9]{1,2}[/-][0-9]{1,2}/
		)?.[0];
		const selectedDate = enteredDate && isoFromJalali(enteredDate);
		const date =
			jalaliFromISO(String(selectedDate || iso || today).slice(0, 10)) ||
			jalaliFromISO(today);
		const [year, month] = date.split("/").map(Number);
		this.year = year;
		this.month = month;
		this.render();
		this.$root.show();
		this.position();
	}

	hide() {
		this.$root.hide();
		this.control = null;
	}

	position() {
		if (!this.control) return;
		const rect = this.control.$input[0].getBoundingClientRect();
		const above = window.innerHeight - rect.bottom < 340 && rect.top > 340;
		this.$root.css({
			position: "fixed",
			left: Math.max(8, Math.min(rect.left, window.innerWidth - 292)),
			top: above ? Math.max(8, rect.top - this.$root.outerHeight() - 4) : rect.bottom + 4,
			zIndex: 1100,
		});
	}

	move(delta) {
		const index = this.year * 12 + this.month - 1 + delta;
		this.year = Math.floor(index / 12);
		this.month = (((index % 12) + 12) % 12) + 1;
		this.render();
	}

	render() {
		const first = toGregorian(this.year, this.month, 1);
		const weekday = (new Date(Date.UTC(first.gy, first.gm - 1, first.gd)).getUTCDay() + 1) % 7;
		const days = jalaaliMonthLength(this.year, this.month);
		const $header = $('<div class="rahparvaz-jalali-header"></div>');
		$('<button type="button" dir="ltr" aria-label="ماه بعد">›</button>')
			.appendTo($header)
			.on("click", () => this.move(1));
		$("<strong></strong>")
			.text(`${MONTHS[this.month - 1]} ${toPersian(this.year)}`)
			.appendTo($header);
		$('<button type="button" dir="ltr" aria-label="ماه قبل">‹</button>')
			.appendTo($header)
			.on("click", () => this.move(-1));
		const $grid = $('<div class="rahparvaz-jalali-grid"></div>');
		for (const day of WEEKDAYS)
			$('<span class="rahparvaz-jalali-weekday"></span>').text(day).appendTo($grid);
		for (let i = 0; i < weekday; i++) $("<span></span>").appendTo($grid);
		for (let day = 1; day <= days; day++) {
			const date = toGregorian(this.year, this.month, day);
			const iso = `${date.gy}-${pad(date.gm)}-${pad(date.gd)}`;
			const control = this.control;
			const disabled =
				(control.df.min_date && iso < control.df.min_date) ||
				(control.df.max_date && iso > control.df.max_date) ||
				control.df.disabled_dates?.includes(iso);
			$('<button type="button"></button>')
				.text(toPersian(day))
				.attr("aria-label", toPersian(`${this.year}/${pad(this.month)}/${pad(day)}`))
				.prop("disabled", Boolean(disabled))
				.appendTo($grid)
				.on("click", () => this.pick(iso));
		}
		this.$root.empty().append($header, $grid);
		if (this.control.df.fieldtype === "Datetime") {
			const current = toLatin(this.control.get_input_value() || "").match(
				/([0-9]{2}:[0-9]{2}(?::[0-9]{2})?)$/
			);
			$('<input type="time" class="rahparvaz-jalali-time" step="1" aria-label="زمان">')
				.val(current ? current[1] : "00:00:00")
				.appendTo(this.$root);
		}
		$('<button type="button" class="rahparvaz-jalali-today"></button>')
			.text("امروز")
			.appendTo(this.$root)
			.on("click", () => this.pick(frappe.datetime.nowdate()));
	}

	pick(iso) {
		const control = this.control;
		if (control.df.fieldtype === "DateRange") {
			if (!this.rangeStart) {
				this.rangeStart = iso;
				return;
			}
			const [start, end] = [this.rangeStart, iso].sort();
			control.$input
				.val(__("{0} to {1}", [formatDate(start), formatDate(end)]))
				.trigger("change");
			this.hide();
			return;
		}
		if (control.df.fieldtype === "Datetime") {
			const time = this.$root.find(".rahparvaz-jalali-time").val() || "00:00:00";
			const userDateTime = `${iso} ${time.length === 5 ? `${time}:00` : time}`;
			control.set_value(frappe.datetime.convert_to_system_tz(userDateTime));
		} else {
			control.set_value(iso);
		}
		this.hide();
	}
}

function installControls() {
	const picker = new JalaliPicker();
	function attach(control) {
		control.$input.data("rahparvaz_jalali_control", control);
		control.$input.on("focus.rahparvaz_jalali click.rahparvaz_jalali", () =>
			picker.show(control)
		);
		if (control.df.fieldtype !== "DateRange") control.set_t_for_today();
	}
	for (const type of ["ControlDate", "ControlDatetime", "ControlDateRange"]) {
		const proto = frappe.ui.form[type]?.prototype;
		if (!proto) continue;
		proto.make_picker = function () {
			attach(this);
		};
	}
	// Desk may initialize report filters before app_include_js finishes loading.
	// Bind those existing controls on first interaction as well as future ones.
	$(document).on(
		"focusin.rahparvaz_jalali click.rahparvaz_jalali",
		"input[data-fieldtype='Date'], input[data-fieldtype='Datetime'], input[data-fieldtype='DateRange']",
		(event) => {
			const $input = $(event.currentTarget);
			if ($input.data("rahparvaz_jalali_control")) return;
			const fieldname = $input.attr("data-fieldname");
			const candidates = [
				...(frappe.query_report?.filters || []),
				...Object.values(window.cur_frm?.fields_dict || {}),
			];
			const control = candidates.find(
				(field) =>
					field.df?.fieldname === fieldname && field.$input?.[0] === event.currentTarget
			) || {
				$input,
				df: { fieldname, fieldtype: $input.attr("data-fieldtype") },
				get_model_value: () => parseInput($input.val()),
				set_value: (value) =>
					$input
						.val(
							$input.attr("data-fieldtype") === "Datetime"
								? displayDateTime(value)
								: formatDate(value)
						)
						.trigger("change"),
				set_t_for_today: () => {},
			};
			if (control.datepicker) {
				control.datepicker.destroy();
				control.datepicker = null;
			}
			attach(control);
			picker.show(control);
		}
	);
	const dateProto = frappe.ui.form.ControlDate.prototype;
	dateProto.set_formatted_input = function (value) {
		if (value === "Today") value = frappe.datetime.nowdate();
		if (this.$input) this.$input.val(value ? formatDate(String(value).slice(0, 10)) : "");
	};
	dateProto.parse = function (value) {
		if (!value) return "";
		return parseInput(value) || value;
	};
	dateProto.validate = function (value) {
		if (!value) return "";
		if (!/^\d{4}-\d{2}-\d{2}$/.test(value) || !frappe.datetime.validate(value)) {
			frappe.msgprint("تاریخ جلالی معتبر وارد کنید (سال/ماه/روز).");
			return "";
		}
		return value;
	};
	const datetimeProto = frappe.ui.form.ControlDatetime.prototype;
	datetimeProto.set_formatted_input = function (value) {
		if (String(value).toLowerCase() === "today" || String(value).toLowerCase() === "now") {
			value = frappe.datetime.now_datetime();
		}
		if (this.$input) this.$input.val(value ? displayDateTime(value) : "");
	};
	datetimeProto.parse = function (value) {
		const parsed = parseInput(value, true);
		return parsed ? frappe.datetime.convert_to_system_tz(parsed) : value;
	};
	datetimeProto.validate = function (value) {
		if (!value) return "";
		if (
			!/^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$/.test(value) ||
			!moment(value, "YYYY-MM-DD HH:mm:ss", true).isValid()
		) {
			frappe.msgprint("تاریخ و زمان جلالی معتبر وارد کنید.");
			return "";
		}
		return value;
	};
}

function install() {
	if (!window.frappe?.ui?.form?.ControlDatetime || !window.frappe?.form?.formatters?.Datetime) {
		setTimeout(install, 50);
		return;
	}
	installFormatters();
	installControls();
}
install();
