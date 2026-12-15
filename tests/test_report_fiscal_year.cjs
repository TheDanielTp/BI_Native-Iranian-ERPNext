// The fiscal-year filters of reports follow the company, and a link's filters win.
"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const SOURCE = path.join(
  __dirname,
  "../rahparvaz/public/js/report_fiscal_year.js"
);
const YEARS = {
  "1404-1405": { year_start_date: "2025-03-21", year_end_date: "2026-03-20" },
  "1405-1406": { year_start_date: "2026-03-21", year_end_date: "2027-03-20" },
  "1405-1406 F": { year_start_date: "2026-06-22", year_end_date: "2027-06-21" },
};
const COMPANY_YEAR = { Fund: "1405-1406 F", Veresk: "1405-1406", Falagh: null };
const LATEST = { Falagh: "1404-1405", Fund: "1404-1405", Veresk: "1404-1405" };
const tick = (ms = 1) => new Promise((done) => setTimeout(done, ms));

// A report as Frappe builds it: a change runs the filter's handler, or else the report.
function make_report(names, { handler, values = {}, settings = {} }) {
  class QueryReport {
    setup_filters() {
      const defaults = this.report_settings?.filters || [];
      this.filters = names.map((name) => {
        const df = defaults.find((item) => item.fieldname === name);
        const field = {
          df: {
            fieldname: name,
            options:
              { company: "Company" }[name] ||
              (/year/.test(name) ? "Fiscal Year" : ""),
          },
          value: df?.default ?? values[name],
          on_change: name === "fiscal_year" ? handler : undefined,
          get_value: () => field.value,
          set_value: async (value) => {
            this.sets = (this.sets || 0) + 1;
            await tick();
            if (field.value === value) return;
            field.value = value;
            if (field.on_change) field.on_change(this);
            else if (!this._no_refresh) this.refresh();
          },
        };
        return field;
      });
    }
    get_filter_value(name) {
      return this.filters.find((field) => field.df.fieldname === name)?.value;
    }
    async set_route_filters(options) {
      for (const field of this.filters)
        if (field.df.fieldname in (options || {}))
          await field.set_value(options[field.df.fieldname]);
    }
    async open(options) {
      await this.setup_filters();
      this._no_refresh = true;
      await this.set_route_filters(options);
      this._no_refresh = false;
      this.refresh();
      await tick(400);
    }
    refresh() {
      this.runs.push(
        names.map((name) => this.get_filter_value(name)).join("|")
      );
    }
  }
  const frappe = {
    views: { QueryReport },
    datetime: { get_today: () => "2026-12-08" },
    model: { with_doc: async (_doctype, name) => (await tick(5), YEARS[name]) },
    xcall: async (method, { company }) => {
      await tick(5);
      if (method.endsWith("default_fiscal_year")) return LATEST[company];
      return COMPANY_YEAR[company] ? [COMPANY_YEAR[company]] : null;
    },
  };
  vm.runInNewContext(fs.readFileSync(SOURCE, "utf8"), { frappe });
  const report = new QueryReport();
  report.report_settings = settings;
  report.runs = [];
  return { report, frappe };
}

const TRIAL = ["company", "fiscal_year", "from_date", "to_date"];
const FUND = {
  company: "Fund",
  fiscal_year: "1405-1406 F",
  from_date: "2026-06-22",
  to_date: "2027-06-21",
};
// ERPNext's own handler: the dates follow the year, later.
async function dates_from_year(report) {
  const year = YEARS[report.get_filter_value("fiscal_year")];
  await tick(5);
  const set = (name, value) =>
    report.filters
      .find((field) => field.df.fieldname === name)
      .set_value(value);
  report._no_refresh = true;
  await set("from_date", year.year_start_date);
  report._no_refresh = false;
  await set("to_date", year.year_end_date);
}
const trial = () =>
  make_report(TRIAL, { handler: dates_from_year, values: FUND }).report;

(async () => {
  let report = trial();
  const link = {
    company: "Veresk",
    fiscal_year: "1404-1405",
    from_date: "2025-03-21",
    to_date: "2025-06-20",
  };
  await report.open(link);
  assert.deepEqual(
    report.runs,
    ["Veresk|1404-1405|2025-03-21|2025-06-20"],
    "a link's filters win"
  );

  report = trial();
  await report.open({ company: "Veresk", fiscal_year: "1404-1405" });
  assert.deepEqual(
    report.runs,
    ["Veresk|1404-1405|2025-03-21|2026-03-20"],
    "dates follow a link's year"
  );

  report = trial();
  await report.open({ company: "Falagh" });
  assert.deepEqual(
    report.runs,
    ["Falagh|1404-1405|2025-03-21|2026-03-20"],
    "a link's company gives the year"
  );

  report = trial();
  await report.open();
  report.runs = [];
  await report.filters[0].set_value("Veresk");
  await tick(400);
  assert.deepEqual(
    report.runs,
    ["Veresk|1405-1406|2026-03-21|2027-03-20"],
    "a new company runs once"
  );
  report.runs = [];
  await report.filters[1].set_value("1404-1405");
  await tick(400);
  assert.equal(
    report.runs.at(-1),
    "Veresk|1404-1405|2025-03-21|2026-03-20",
    "the year's own handler still works"
  );

  const PAIR = ["company", "from_fiscal_year", "to_fiscal_year"];
  const pair_values = {
    company: "Fund",
    from_fiscal_year: "1405-1406 F",
    to_fiscal_year: "1405-1406 F",
  };
  ({ report } = make_report(PAIR, { values: pair_values }));
  await report.open();
  report.runs = [];
  await report.filters[0].set_value("Veresk");
  await tick(400);
  assert.deepEqual(
    report.runs,
    ["Veresk|1405-1406|1405-1406"],
    "both years follow the company"
  );

  ({ report } = make_report(PAIR, { values: pair_values }));
  await report.open({
    company: "Veresk",
    from_fiscal_year: "1404-1405",
    to_fiscal_year: "1405-1406",
  });
  assert.deepEqual(
    report.runs,
    ["Veresk|1404-1405|1405-1406"],
    "a link's range of years stays"
  );

  // The Iranian statement of financial position opens on the statements' year, the company's
  // latest ended one, like the Iranian P&L, and follows the company the same way.
  const statement = { rahparvaz_statement_year: true };
  // ERPNext's defaults give today's year; the statements' year replaces it before the filters
  // are built, so no filter changes afterwards (a change there would run the report early).
  const today = { company: "Fund", from_fiscal_year: "1405-1406 F", to_fiscal_year: "1405-1406 F" };
  const statement_settings = () => ({
    ...statement,
    filters: Object.entries(today).map(([fieldname, value]) => ({
      fieldname,
      default: value,
      options: fieldname === "company" ? "Company" : "Fiscal Year",
    })),
  });
  ({ report } = make_report(PAIR, { values: today, settings: statement_settings() }));
  await report.open();
  assert.deepEqual(report.runs, ["Fund|1404-1405|1404-1405"], "the statements' year, one run");
  assert.equal(report.sets || 0, 0, "the year is a default, not a change");
  report.runs = [];
  await report.filters[0].set_value("Veresk");
  await tick(400);
  assert.deepEqual(report.runs, ["Veresk|1404-1405|1404-1405"], "a new company, the statements' year");

  // A new company brings its year's dates for the date-range mode too.
  const PERIOD = [...PAIR, "period_start_date", "period_end_date"];
  ({ report } = make_report(PERIOD, {
    values: { ...today, period_start_date: "2026-06-22", period_end_date: "2027-06-21" },
    settings: statement_settings(),
  }));
  await report.open();
  report.runs = [];
  await report.filters[0].set_value("Veresk");
  await tick(400);
  assert.deepEqual(
    report.runs,
    ["Veresk|1404-1405|1404-1405|2025-03-21|2026-03-20"],
    "a new company, its year's dates, one run"
  );

  ({ report } = make_report(PAIR, { values: today, settings: statement_settings() }));
  await report.open({ company: "Fund", from_fiscal_year: "1405-1406 F", to_fiscal_year: "1405-1406 F" });
  assert.deepEqual(report.runs, ["Fund|1405-1406 F|1405-1406 F"], "a link's year still wins");

  // Other reports keep the year their defaults give.
  ({ report } = make_report(PAIR, { values: today }));
  await report.open();
  assert.deepEqual(report.runs, ["Fund|1405-1406 F|1405-1406 F"], "other reports keep today's year");

  console.log("report fiscal year: ok");
})().catch((error) => {
  console.error(error);
  process.exit(1);
});
