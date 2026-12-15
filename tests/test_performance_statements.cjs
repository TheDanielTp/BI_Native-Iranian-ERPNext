// node tests/test_performance_statements.cjs
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const source = fs.readFileSync(
  path.join(
    __dirname,
    "..",
    "rahparvaz",
    "public",
    "js",
    "performance_statements.js"
  ),
  "utf8"
);

const context = {
  __: (text) => text,
  console,
};
context.frappe = {
  defaults: { get_user_default: () => "Test Company" },
  utils: { escape_html: (text) => String(text).replace(/</g, "&lt;") },
  db: { get_link_options: () => [] },
  provide(name) {
    const parts = name.split(".");
    let target = context;
    for (const part of parts) target = target[part] = target[part] || {};
  },
};
vm.createContext(context);
vm.runInContext(source, context);
const statements = context.rahparvaz.performance_statements;

// Amounts: Persian digits, Persian thousands separator, parentheses for negatives, dash for zero.
assert.equal(statements.amount(1234567), "۱٬۲۳۴٬۵۶۷");
assert.equal(statements.amount(-1234567), "(۱٬۲۳۴٬۵۶۷)");
assert.equal(statements.amount(0), "-");
assert.equal(statements.amount(0.4), "-");
assert.equal(statements.amount(-0.4), "-");
assert.equal(statements.amount(12.5, 2), "۱۲٫۵۰");
assert.equal(statements.amount("x"), "-");

// Settings: the filters a statement needs, and the account-detail filter only when asked.
const fieldnames = (settings) =>
  Array.from(settings.filters, (filter) => filter.fieldname);
const full = statements.settings();
assert.deepEqual(fieldnames(full), [
  "company",
  "fiscal_year",
  "view",
  "from_date",
  "to_date",
  "interim_quarter",
  "management_periodicity",
  "comparative",
  "unit",
  "account_detail_level",
  "include_opening_documents",
  "include_account_closing_documents",
  "include_closing_documents",
  "finance_book",
  "include_default_book_entries",
  "cost_center",
  "project",
]);
assert.ok(
  fieldnames(statements.settings({ nature_disclosure: true })).includes(
    "show_nature_disclosure"
  )
);
// The book-based basis is offered by the profit and loss statement only, before the view.
const books = fieldnames(statements.settings({ books: true }));
assert.equal(books[books.indexOf("view") - 1], "basis");
assert.ok(!fieldnames(full).includes("basis"));
assert.ok(
  !fieldnames(statements.settings({ account_details: false })).includes(
    "account_detail_level"
  )
);
assert.deepEqual(
  Array.from(
    full.filters.find((filter) => filter.fieldname === "view").options,
    (option) => option.value
  ),
  ["Statutory", "Interim", "Management", "Period"]
);
for (const fieldname of [
  "include_opening_documents",
  "include_closing_documents",
]) {
  assert.equal(
    full.filters.find((filter) => filter.fieldname === fieldname).default,
    0
  );
}
assert.equal(
  full.filters.find(
    (filter) => filter.fieldname === "include_default_book_entries"
  ).default,
  1
);
assert.equal(
  full.filters.find((filter) => filter.fieldname === "comparative").default,
  1
);
assert.equal(
  full.filters.find(
    (filter) => filter.fieldname === "include_account_closing_documents"
  ).default,
  0
);

// Formatter: headings have no amounts; sub-totals are bold; lines with accounts drill down.
const plain = (value) => String(value ?? "");
const amountColumn = {
  fieldname: "period_0",
  precision: 0,
  from_date: "2025-06-22",
  to_date: "2026-06-21",
};
assert.equal(
  full.formatter(5, [{ rowIndex: 0 }], amountColumn, { is_heading: 1 }, plain),
  ""
);
assert.equal(
  full.formatter(-5, [{ rowIndex: 0 }], amountColumn, { bold: 1 }, plain),
  "<b>(۵)</b>"
);
const drill = full.formatter(
  7,
  [{ rowIndex: 3 }],
  amountColumn,
  { accounts: ["A"] },
  plain
);
assert.ok(
  drill.includes('data-row="3"') &&
    drill.includes('data-from="2025-06-22"') &&
    drill.includes("۷"),
  drill
);
assert.equal(
  full.formatter("12", [{}], { fieldname: "note" }, {}, plain),
  "۱۲"
);
assert.equal(
  full.formatter("Total", [{}], { fieldname: "label" }, { bold: 1 }, plain),
  "<b>Total</b>"
);

console.log("performance statements: ok");

// Earnings per share are whole Rial whatever the statement unit.
assert.equal(
  full.formatter(
    1234.4,
    [{}],
    { fieldname: "period_0", precision: 2 },
    { per_share: 1 },
    plain
  ),
  "۱٬۲۳۴"
);
console.log("per-share formatting: ok");

// The management view's percent of revenue.
assert.equal(
  full.formatter(-12.34, [{}], { fieldname: "percent" }, {}, plain),
  "(۱۲)٪"
);
assert.equal(
  full.formatter(null, [{}], { fieldname: "percent" }, {}, plain),
  ""
);
console.log("percent formatting: ok");

// The management view's change from the year before, and the Kol rows of the breakdown.
assert.equal(
  full.formatter(8.6, [{}], { fieldname: "change" }, {}, plain),
  "۹٪"
);
// No amount is shown with a fraction, whatever the column precision.
assert.equal(
  full.formatter(
    1234.6,
    [{}],
    { fieldname: "period_0", precision: 2 },
    {},
    plain
  ),
  "۱٬۲۳۵"
);
assert.equal(
  full.formatter(
    "6110 - Salaries",
    [{}],
    { fieldname: "label" },
    { is_account: 1, is_kol: 1 },
    plain
  ),
  '<span class="text-muted"><b>۶۱۱۰ - Salaries</b></span>'
);
console.log("change and breakdown formatting: ok");

// The print templates: Frappe joins a template's code into one line, so a // comment in a
// {% %} block would silence the rest of the block (and break printing).
for (const report of [
  "iranian_profit_and_loss_statement",
  "iranian_statement_of_comprehensive_income",
]) {
  const template = fs.readFileSync(
    path.join(
      __dirname,
      "..",
      "rahparvaz",
      "rah_parvaz",
      "report",
      report,
      `${report}.html`
    ),
    "utf8"
  );
  for (const block of template.match(/\{%[\s\S]*?%\}/g) || []) {
    assert.ok(
      !/(^|[^:"'])\/\/(?!\/)/.test(block.replace(/"[^"]*"|'[^']*'/g, "")),
      `${report}: line comment in a template block`
    );
  }
}
console.log("print templates: ok");

// Loading a statement without a year: onload waits for the company's default year, so Frappe's
// run right after onload has it ("Filter missing" otherwise). No extra run is started.
(async () => {
  const calls = [];
  const values = { company: "Test Company", fiscal_year: "" };
  context.frappe.xcall = (method, args) => {
    calls.push(["xcall", method, args.company]);
    return Promise.resolve("1405");
  };
  const report = {
    _no_refresh: true,
    page: null,
    get_filter_value: (name) => values[name],
    get_filter: (name) => ({
      set_value: (value) => {
        calls.push(["set", name, value]);
        values[name] = value;
        return Promise.resolve();
      },
    }),
    set_filter_value: () => calls.push(["set_filter_value"]),
    refresh: () => calls.push(["refresh"]),
  };
  await statements.settings().onload(report);
  assert.equal(values.fiscal_year, "1405");
  assert.deepEqual(calls, [
    ["xcall", "rahparvaz.financial_reporting.statements.default_fiscal_year", "Test Company"],
    ["set", "fiscal_year", "1405"],
  ]);

  // After the load, a company change sets the year through Frappe, which runs the report.
  calls.length = 0;
  report._no_refresh = false;
  values.fiscal_year = "1404";
  await statements.set_default_year(report);
  assert.deepEqual(calls.slice(1), [["set_filter_value"]]);

  // The same year again: run the report directly, since no filter changes.
  calls.length = 0;
  values.fiscal_year = "1405";
  await statements.set_default_year(report);
  assert.deepEqual(calls.slice(1), [["refresh"]]);

  // A link's company arrives during the load, before the link's year: the company's default
  // year is not asked for, so it cannot replace the link's year later.
  calls.length = 0;
  context.frappe.xcall = (method, args) => {
    calls.push(["xcall", method, args.company]);
    return Promise.resolve("1405");
  };
  report._no_refresh = true;
  values.fiscal_year = "";
  await statements.company_changed(report);
  assert.deepEqual(calls, []);
  // Chosen by the user after the load, the company brings its default year.
  report._no_refresh = false;
  values.fiscal_year = "1404";
  await statements.company_changed(report);
  assert.deepEqual(calls.slice(1), [["set_filter_value"]]);
  const company = statements.settings().filters.find((field) => field.fieldname === "company");
  calls.length = 0;
  report._no_refresh = true;
  await company.on_change(report);
  assert.deepEqual(calls, [], "the company filter uses the load-aware handler");

  // A server error leaves the load to Frappe's own message instead of an unhandled rejection.
  context.frappe.xcall = () => Promise.reject(new Error("down"));
  report._no_refresh = true;
  await statements.set_default_year(report);
})().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
