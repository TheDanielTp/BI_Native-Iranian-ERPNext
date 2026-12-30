// The report Account Posting Sources opens on a period that has postings, and keeps the dates that a user or a link gives.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const source = fs.readFileSync(
  path.join(
    __dirname,
    "../rahparvaz/rah_parvaz/report/account_posting_sources/account_posting_sources.js"
  ),
  "utf8"
);
const THIS_YEAR = ["2026-03-21", "2026-12-30"];
const PERIODS = {
  Current: THIS_YEAR,
  Older: ["2025-03-21", "2026-03-20"],
  None: null,
};

function open(company, link = {}) {
  const context = {
    __: (text) => text,
    erpnext: { utils: { get_fiscal_year: () => ["1405", ...THIS_YEAR] } },
    frappe: {
      query_reports: {},
      defaults: { get_user_default: () => company },
      datetime: { get_today: () => THIS_YEAR[1] },
      xcall: async (_method, args) => {
        report.calls += 1;
        report.meanwhile?.();
        if (args.company === "Broken") throw new Error("no connection");
        return PERIODS[args.company];
      },
    },
  };
  vm.runInNewContext(source, context);
  const settings = context.frappe.query_reports["Account Posting Sources"];
  const values = {};
  const fields = {};
  // As Frappe does it: a filter's own handler, or else a run unless runs are held back.
  for (const df of settings.filters) {
    values[df.fieldname] = df.default;
    fields[df.fieldname] = {
      df,
      set_value: async (value) => {
        if (values[df.fieldname] === value) return;
        values[df.fieldname] = value;
        if (df.on_change) await df.on_change(report);
        else if (!report._no_refresh) report.refresh();
      },
    };
  }
  const report = {
    calls: 0,
    runs: [],
    get_filter: (name) => fields[name],
    get_filter_value: (name) => values[name],
    refresh: () =>
      report.runs.push([values.company, values.from_date, values.to_date]),
  };
  report.load = async () => {
    report._no_refresh = true;
    for (const [name, value] of Object.entries(link))
      await fields[name].set_value(value);
    await settings.onload(report);
    report._no_refresh = false;
    report.refresh();
  };
  return report;
}

test("a company with postings this year opens on this year", async () => {
  const report = open("Current");
  await report.load();
  assert.deepEqual(report.runs, [["Current", ...THIS_YEAR]]);
});

test("a company without any this year opens on its latest year, in one run", async () => {
  const report = open("Older");
  await report.load();
  assert.deepEqual(report.runs, [["Older", ...PERIODS.Older]]);
});

test("the period follows the company, both ways", async () => {
  const report = open("Older");
  await report.load();
  await report.get_filter("company").set_value("Current");
  await report.get_filter("company").set_value("Older");
  assert.deepEqual(report.runs.slice(1), [
    ["Current", ...THIS_YEAR],
    ["Older", ...PERIODS.Older],
  ]);
});

test("a link's company sets the period; a link's dates stay", async () => {
  const company = open("Current", { company: "Older" });
  await company.load();
  assert.deepEqual(company.runs, [["Older", ...PERIODS.Older]]);
  assert.equal(company.calls, 1);
  const dates = open("Current", { company: "Older", from_date: "2024-01-01" });
  await dates.load();
  assert.deepEqual(dates.runs, [["Older", "2024-01-01", THIS_YEAR[1]]]);
  assert.equal(dates.calls, 0);
});

test("dates the user chose stay when the company changes", async () => {
  const report = open("Current");
  await report.load();
  await report.get_filter("from_date").set_value("2026-06-01");
  await report.get_filter("company").set_value("Older");
  assert.deepEqual(report.runs.at(-1), ["Older", "2026-06-01", THIS_YEAR[1]]);
});

test("dates chosen while the period is looked up stay", async () => {
  const report = open("Current");
  await report.load();
  report.meanwhile = () => report.get_filter("to_date").set_value("2026-09-01");
  await report.get_filter("company").set_value("Older");
  assert.deepEqual(report.runs.at(-1), ["Older", THIS_YEAR[0], "2026-09-01"]);
});

test("without a fiscal year or a connection the dates stay and the report runs", async () => {
  for (const company of ["None", "Broken"]) {
    const report = open(company);
    await report.load();
    assert.deepEqual(report.runs, [[company, ...THIS_YEAR]]);
  }
});
