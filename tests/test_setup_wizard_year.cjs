// The setup wizard's first fiscal year for Iran (rahparvaz/public/js/setup_wizard.js).
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const { pathToFileURL } = require("node:url");

(async () => {
  const { isoFromJalali, jalaliFromISO } = await import(
    pathToFileURL(path.join(__dirname, "../rahparvaz/public/js/jalali/dates.js")).href
  );
  const source = fs.readFileSync(
    path.join(__dirname, "..", "rahparvaz", "public", "js", "setup_wizard.js"),
    "utf8"
  );
  const handlers = [];
  const addDays = (iso, days) => {
    const date = new Date(`${iso}T00:00:00Z`);
    date.setUTCDate(date.getUTCDate() + days);
    return date.toISOString().slice(0, 10);
  };
  const context = { console };
  context.window = { rahparvaz: { calendar: { isoFromJalali, jalaliFromISO } } };
  context.rahparvaz = context.window.rahparvaz;
  context.frappe = {
    defaults: { get_default: () => "Iran" },
    datetime: { add_days: addDays, get_today: () => "2026-12-15" },
    setup: { on: (event, fn) => handlers.push([event, fn]) },
    provide(name) {
      let target = context;
      for (const part of name.split(".")) target = target[part] = target[part] || {};
    },
  };
  vm.createContext(context);
  vm.runInContext(source, context);
  const setup = context.rahparvaz.setup;

  // A Farvardin year ends on the last day of Esfand: 29 Esfand in a common year, 30 in a leap one.
  assert.equal(setup.jalali_year_end("2025-03-21"), "2026-03-20"); // 1404
  assert.equal(setup.jalali_year_end("2024-03-20"), "2025-03-20"); // 1403, leap
  // Any other start ends a Jalali year later, not 12 Gregorian months later.
  assert.equal(setup.jalali_year_end("2026-06-22"), "2027-06-21"); // 1 Tir 1405
  // 30 Esfand 1403 has no twin in 1404: the year ends on 29 Esfand 1404.
  assert.equal(setup.jalali_year_end("2025-03-20"), "2026-03-20");

  // The wizard proposes the current Jalali year.
  const slide = { name: "organization", set_fy_dates() {}, bind_events() {} };
  context.erpnext = { setup: { slides_settings: [slide] } };
  handlers.filter(([event]) => event === "before_load").forEach(([, fn]) => fn());
  const values = {};
  slide.set_fy_dates({ get_field: (name) => ({ set_value: (value) => (values[name] = value) }) });
  assert.deepEqual(values, { fy_start_date: "2026-03-21", fy_end_date: "2027-03-20" });

  // Another country keeps ERPNext's own dates.
  context.frappe.defaults.get_default = () => "Germany";
  const other = {};
  slide.set_fy_dates({ get_field: (name) => ({ set_value: (value) => (other[name] = value) }) });
  assert.deepEqual(other, {});
})().catch((error) => {
  console.error(error);
  process.exit(1);
});
