import { isValidJalaaliDate, toGregorian, toJalaali } from "jalaali-js";

// Pure date conversions for the Jalali controls; no Frappe globals, so node can test them.
// The model and API always use ISO Gregorian dates; only what the user sees and types is Jalali.

const FA_DIGITS = "۰۱۲۳۴۵۶۷۸۹";
const AR_DIGITS = "٠١٢٣٤٥٦٧٨٩";
// Typed four-digit years in this range are Jalali (1821-2221 in Gregorian terms).
const JALALI_YEARS = [1200, 1599];
// An ISO date of this year or later is Gregorian, whatever the Jalali range says.
const FIRST_GREGORIAN_YEAR = 1700;

export const toLatin = (value) =>
	String(value).replace(/[۰-۹٠-٩]/g, (digit) => {
		const fa = FA_DIGITS.indexOf(digit);
		return String(fa >= 0 ? fa : AR_DIGITS.indexOf(digit));
	});
export const toPersian = (value) =>
	String(value).replace(/[0-9]/g, (digit) => FA_DIGITS[Number(digit)]);
export const pad = (value) => String(value).padStart(2, "0");

export function jalaliFromISO(value) {
	const match = /^([0-9]{4})-([0-9]{2})-([0-9]{2})$/.exec(String(value || ""));
	if (!match) return null;
	const date = toJalaali(Number(match[1]), Number(match[2]), Number(match[3]));
	return `${date.jy}/${pad(date.jm)}/${pad(date.jd)}`;
}

/** A typed ISO Gregorian date ("2024-05-10"), or null. */
export function gregorianISO(value) {
	const match = /^([0-9]{4})-([0-9]{2})-([0-9]{2})$/.exec(toLatin(value).trim());
	if (!match) return null;
	const [year, month, day] = match.slice(1).map(Number);
	if (year < FIRST_GREGORIAN_YEAR) return null;
	const date = new Date(Date.UTC(year, month - 1, day));
	if (date.getUTCMonth() !== month - 1 || date.getUTCDate() !== day) return null;
	return `${year}-${pad(month)}-${pad(day)}`;
}

/** A typed Jalali date ("1403/02/21" or "1403-2-21") as ISO Gregorian, or null. */
export function isoFromJalali(value) {
	const match = /^([0-9]{4})[/-]([0-9]{1,2})[/-]([0-9]{1,2})$/.exec(toLatin(value).trim());
	if (!match) return null;
	const [year, month, day] = match.slice(1).map(Number);
	if (year < JALALI_YEARS[0] || year > JALALI_YEARS[1]) return null;
	if (!isValidJalaaliDate(year, month, day)) return null;
	const date = toGregorian(year, month, day);
	return `${date.gy}-${pad(date.gm)}-${pad(date.gd)}`;
}

export function formatDate(value) {
	const date = jalaliFromISO(value);
	return date ? toPersian(date) : value;
}

/**
 * A typed date (and, for a datetime, time) as the ISO value the model stores, or null.
 * An ISO Gregorian date is taken as it is; anything else is read as Jalali.
 */
export function parseInput(value, datetime = false) {
	if (!value) return "";
	const raw = toLatin(value).trim();
	const parts = /^([^ T]+)(?:[ T]([0-9]{1,2}:[0-9]{2}(?::[0-9]{2})?))?$/.exec(raw);
	if (!parts) return null;
	const date = gregorianISO(parts[1]) || isoFromJalali(parts[1]);
	if (!date) return null;
	if (!datetime) return date;
	const time = parts[2] || "00:00:00";
	return `${date} ${time.length === 5 ? `${time}:00` : time}`;
}
