const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

let filters;
const frappe = {
  query_reports: {},
  query_report: { get_filter_values: () => filters },
  defaults: { get_user_default: () => null },
  datetime: { get_today: () => "2026-09-29" },
  router: {
    make_url: ([view, report]) => `/desk/${view}/${encodeURIComponent(report)}`,
  },
  utils: {
    escape_html: (value) =>
      String(value).replace(
        /[&<>"']/g,
        (char) =>
          ({
            "&": "&amp;",
            "<": "&lt;",
            ">": "&gt;",
            '"': "&quot;",
            "'": "&#39;",
          }[char])
      ),
  },
  call: () => {},
};
const erpnext = {
  utils: {
    get_fiscal_year: (_date, dates) =>
      dates ? ["1405-1406", "2026-03-21", "2027-03-20"] : "1405-1406",
  },
};
const source = fs.readFileSync(
  path.join(__dirname, "iranian_trial_balance.js"),
  "utf8"
);
vm.runInNewContext(source, {
  frappe,
  erpnext,
  __: (value) => value,
  URLSearchParams,
});
const settings = frappe.query_reports["Iranian Trial Balance"];
const report_levels = settings.filters.find(
  (filter) => filter.fieldname === "report_level"
).options;
assert(!report_levels.some((option) => option.value === "Tafsili Group"));

function get_link(level, fieldname, record) {
  filters = {
    company: "شرکت آزمون",
    fiscal_year: "1405-1406",
    from_date: "2026-09-01",
    to_date: "2026-09-29",
    column_format: "8",
    report_level: level,
    tafsili_group: "گروه نمونه",
    include_default_book_entries: 1,
  };
  const html = settings.formatter(
    record[fieldname],
    null,
    { fieldname },
    record,
    () => "default"
  );
  const match = html.match(/href="([^"]+)"/);
  assert(match, html);
  assert(html.includes(record.account_title));
  const url = new URL(match[1].replaceAll("&amp;", "&"), "http://localhost");
  return { url, params: url.searchParams };
}

const group = get_link("Group", "account", {
  account: "GROUP-1",
  account_title: "گروه",
});
assert(group.url.pathname.endsWith("/Iranian%20Trial%20Balance"));
assert.equal(group.params.get("report_level"), "Kol");
assert.equal(group.params.get("account"), "GROUP-1");
assert.equal(group.params.get("tafsili_group"), "");
assert.equal(group.params.get("company"), "شرکت آزمون");

const kol = get_link("Kol", "account", {
  account: "KOL-1",
  account_title: "کل",
});
assert.equal(kol.params.get("report_level"), "Moein");
assert.equal(kol.params.get("account"), "KOL-1");

const moein = get_link("Moein", "account", {
  account: "MOEIN-1",
  account_title: "معین",
});
assert(moein.url.pathname.endsWith("/Iranian%20General%20Ledger"));
assert.deepEqual(JSON.parse(moein.params.get("account")), ["MOEIN-1"]);
assert.equal(moein.params.get("from_date"), "2026-09-01");
assert.equal(moein.params.get("include_default_book_entries"), "1");

const leaf = get_link("Tafsili Account", "tafsili_leaf", {
  tafsili_leaf: "LEAF-1",
  account_title: "تفصیلی",
});
assert(leaf.url.pathname.endsWith("/Tafsili%20Ledger"));
assert.equal(leaf.params.get("tafsili_group"), "گروه نمونه");
assert.equal(leaf.params.get("tafsili_leaf"), "LEAF-1");

assert.equal(
  settings.formatter(
    "'Total'",
    null,
    { fieldname: "account" },
    {
      is_total_row: 1,
      account_title: "جمع",
    },
    () => "default"
  ),
  "جمع"
);
assert.equal(
  settings.formatter(
    "100",
    null,
    { fieldname: "period_debit" },
    {},
    () => "default"
  ),
  "default"
);
console.log("Iranian Trial Balance drill-down links passed");
