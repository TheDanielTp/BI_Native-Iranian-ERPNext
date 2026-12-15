const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const source = fs.readFileSync(
  path.join(
    __dirname,
    "../rahparvaz/rah_parvaz/report/iranian_statement_of_financial_position/iranian_statement_of_financial_position.js"
  ),
  "utf8"
);
const style = { textContent: "" };
const settings = {
  filters: [],
  initial_depth: 3,
  formatter() {},
  onload() {},
  get_accounting_dimension_options: () => ["", "Cost Center", "Project"],
};
const context = {
  $: {
    extend: (_deep, _target, original) => ({
      ...original,
      filters: [...original.filters],
    }),
  },
  erpnext: { financial_statements: settings, utils: { add_dimensions() {} } },
  frappe: {
    query_reports: {},
    utils: { escape_html: (text) => text },
  },
  document: { getElementById: () => style },
  __: (text) => text,
};
vm.createContext(context);
vm.runInContext(source, context);
assert.equal(context.parse_position_level("۳"), 3);
assert.equal(context.parse_position_level("٣"), 3);

const report_settings =
  context.frappe.query_reports["Iranian Statement of Financial Position"];
// ERPNext's Balance Sheet filter, before the template choice.
const filter_names = report_settings.filters.map((filter) => filter.fieldname);
assert.ok(
  filter_names.indexOf("group_by_dimension") !== -1 &&
    filter_names.indexOf("group_by_dimension") <
      filter_names.indexOf("report_template")
);
assert.ok(
  !report_settings.filters.some(
    (filter) => filter.fieldname === "presentation_mode"
  )
);
assert.equal(
  report_settings.filters.find(
    (filter) => filter.fieldname === "show_account_details"
  ).depends_on,
  "eval:doc.report_template"
);

const rows = [0, 1, 2, 3, 2, 1, null, 0].map((indent, rowIndex) =>
  Object.assign([{ content: String(rowIndex + 1) }], {
    meta: { indent, rowIndex },
  })
);
const calls = [];
let show_parents = 1;
let show_lower = 0;
const report = {
  _iranian_position_level: 3,
  data: [
    ...Array(6).fill({}),
    { statement_total: 1 },
    { statement_separator: 1 },
  ],
  get_filter_value: (fieldname) =>
    fieldname === "show_lower_levels" ? show_lower : show_parents,
  datatable: {
    rowmanager: {
      datamanager: {
        getRows: () => rows,
        getRow: (index) => rows[index],
        getColumnIndexById: () => 0,
        rowViewOrder: rows.map((row) => row.meta.rowIndex),
      },
      setTreeDepth: (depth) => calls.push(["depth", depth]),
      showRows: (indices) => calls.push(["rows", Array.from(indices)]),
    },
  },
  $report: {
    addClass: (name) => calls.push(["class", name]),
    toggleClass: (name, value) => calls.push(["toggle", name, value]),
  },
  $tree_footer: {
    find: () => ({ val: (value) => calls.push(["footer", value]) }),
  },
};

context.apply_position_level(report);
assert.ok(calls.some(([kind, depth]) => kind === "depth" && depth === 2));
assert.match(style.textContent, /data-indent="0"/);
assert.match(style.textContent, /data-indent="1"/);
// Parent levels are bold; their background comes from the shared table style.
assert.match(
  style.textContent,
  /data-indent="0"\] \.dt-cell__content \{ font-weight: 600; \}/
);
assert.match(
  style.textContent,
  /data-indent="1"\] \.dt-cell__content \{ font-weight: 600; \}/
);
assert.doesNotMatch(style.textContent, /color-mix/);
assert.equal(rows[6][0].content, "7");
assert.equal(rows[7][0].content, "");

calls.length = 0;
show_parents = 0;
context.apply_position_level(report);
assert.deepEqual(
  calls.find(([kind]) => kind === "rows"),
  ["rows", [2, 4, 6, 7]]
);
assert.ok(!calls.some(([kind]) => kind === "depth"));

report._iranian_position_level = 1;
calls.length = 0;
context.apply_position_level(report);
assert.deepEqual(
  calls.find(([kind]) => kind === "rows"),
  ["rows", [0, 6, 7]]
);

report._iranian_position_level = 3;
show_lower = 1;
calls.length = 0;
context.apply_position_level(report);
assert.deepEqual(
  calls.find(([kind]) => kind === "rows"),
  ["rows", [2, 3, 4, 6, 7]]
);
assert.ok(
  calls.some(
    ([kind, name, value]) =>
      kind === "toggle" &&
      name === "iranian-position-no-expand" &&
      value === false
  )
);
show_lower = 0;

const column = { fieldname: "account_title", link_onclick: "old" };
const rendered = report_settings.formatter(
  null,
  0,
  column,
  { statement_total: 1, account_title: "مجموع دارایی‌ها" },
  () => "",
  null
);
assert.match(rendered, /iranian-position-heading/);
assert.equal(column.link_onclick, null);
const separator = report_settings.formatter(
  null,
  0,
  { fieldname: "account_title" },
  { statement_separator: 1 },
  () => "",
  null
);
assert.match(separator, /iranian-position-separator/);
const detail_column = { fieldname: "account_title" };
const detail = report_settings.formatter(
  "موجودی نزد بانکها",
  0,
  detail_column,
  {
    account: "11102 - موجودی نزد بانکها - ورسک",
    account_title: "موجودی نزد بانکها",
    statement_account: 1,
  },
  () => "",
  null
);
assert.match(detail, />موجودی نزد بانکها<\/a>/);
assert.ok(!detail.endsWith("11102 - موجودی نزد بانکها</a>"));
assert.match(detail, /open_general_ledger/);
const group = report_settings.formatter(
  null,
  0,
  { fieldname: "account_title" },
  {
    account: "111 - ...",
    account_title: "موجودی نقد و بانک",
    statement_account: 1,
    is_group: 1,
  },
  () => "",
  null
);
assert.match(group, /class="iranian-position-heading"/);
report._iranian_position_level = 4;
context.apply_position_level(report);
assert.match(style.textContent, /dt-row:has\(\.iranian-position-separator\)/);
assert.match(style.textContent, /background: var\(--dt-cell-bg\)/);
assert.match(style.textContent, /visibility: hidden/);
assert.match(
  style.textContent,
  /data-indent="2"\] \.dt-cell__content \{ font-weight: 600; \}/
);
assert.doesNotMatch(style.textContent, /color-mix/);
console.log("Iranian financial-position UI checks passed");

// Onload fills empty period dates from the selected years before ERPNext's onload, which
// would otherwise fill them after the load and run the report again.
(async () => {
  const YEARS = {
    "1404-1405": { year_start_date: "2025-03-21", year_end_date: "2026-03-20" },
    "1405-1406": { year_start_date: "2026-03-21", year_end_date: "2027-03-20" },
  };
  const order = [];
  const fresh = {
    ...context,
    erpnext: {
      ...context.erpnext,
      financial_statements: {
        ...settings,
        filters: [],
        onload: () => order.push(["erpnext onload", { ...values }]),
      },
    },
    frappe: {
      query_reports: {},
      utils: context.frappe.utils,
      model: {
        with_doc: async (_doctype, name) => order.push(["with_doc", name]),
        get_doc: (_doctype, name) => YEARS[name],
      },
    },
  };
  const values = { from_fiscal_year: "1404-1405", to_fiscal_year: "1405-1406" };
  const position = {
    _iranian_position_wrapped: true,
    get_filter_value: (name) => values[name],
    get_filter: (name) => ({ set_value: async (value) => (values[name] = value) }),
  };
  // A fresh copy of the script, with a stub as ERPNext's onload.
  vm.createContext(fresh);
  vm.runInContext(source, fresh);
  const loaded = fresh.frappe.query_reports["Iranian Statement of Financial Position"];
  await loaded.onload(position);
  assert.deepEqual(order.at(-1), [
    "erpnext onload",
    {
      from_fiscal_year: "1404-1405",
      to_fiscal_year: "1405-1406",
      period_start_date: "2025-03-21",
      period_end_date: "2027-03-20",
    },
  ]);

  // Dates a link gives stay, and no year is fetched for them.
  order.length = 0;
  Object.assign(values, { period_start_date: "2025-04-01", period_end_date: "2025-06-30" });
  await loaded.onload(position);
  assert.deepEqual(order, [["erpnext onload", { ...values }]]);
  assert.equal(loaded.rahparvaz_statement_year, true);
})().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
