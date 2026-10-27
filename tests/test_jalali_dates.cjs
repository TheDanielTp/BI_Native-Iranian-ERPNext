// What a typed or pasted date becomes in the model (rahparvaz/public/js/jalali/dates.js).
const assert = require("node:assert/strict");
const path = require("node:path");
const { pathToFileURL } = require("node:url");

(async () => {
  const { parseInput, isoFromJalali, gregorianISO, formatDate } = await import(
    pathToFileURL(
      path.join(__dirname, "../rahparvaz/public/js/jalali/dates.js")
    ).href
  );

  // An ISO Gregorian date stays what it is (it used to be read as Jalali: 2024-05-10 became 2645).
  assert.equal(parseInput("2024-05-10"), "2024-05-10");
  assert.equal(parseInput("۲۰۲۴-۰۵-۱۰"), "2024-05-10");
  assert.equal(parseInput("2024-05-10 08:30", true), "2024-05-10 08:30:00");
  assert.equal(gregorianISO("2024-02-30"), null);
  assert.equal(parseInput("2024-02-30"), null);

  // A Jalali date, in Latin or Persian digits, with / or -.
  assert.equal(parseInput("1403/02/21"), "2024-05-10");
  assert.equal(parseInput("۱۴۰۳/۰۲/۲۱"), "2024-05-10");
  assert.equal(parseInput("1403-2-21"), "2024-05-10");
  assert.equal(parseInput("1403/02/21 10:30", true), "2024-05-10 10:30:00");
  // 1403 is a leap year, 1404 is not.
  assert.equal(parseInput("1403/12/30"), "2025-03-20");
  assert.equal(parseInput("1404/12/30"), null);
  // A pre-1700 ISO-shaped date is a Jalali one written with dashes.
  assert.equal(parseInput("1500-01-01"), isoFromJalali("1500/01/01"));

  // Not dates: three-digit or out-of-range years, nonsense.
  assert.equal(parseInput("403/1/1"), null);
  assert.equal(isoFromJalali("1100/01/01"), null);
  assert.equal(parseInput("hello"), null);
  assert.equal(parseInput(""), "");

  // Display.
  assert.equal(formatDate("2024-05-10"), "۱۴۰۳/۰۲/۲۱");

  console.log("jalali date parsing: ok");
})().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
