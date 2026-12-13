// Each financial statement gets its own settings, so one report's filters never show
// up twice in another, whichever report scripts ran before it.
"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const SOURCE = fs.readFileSync(
  path.join(__dirname, "../rahparvaz/public/js/statement_filters.js"),
  "utf8"
);

// jQuery's $.extend(target, source): every enumerable property read and assigned.
function extend(target, source) {
  for (const name in source) target[name] = source[name];
  return target;
}

function load() {
  const statements = {
    filters: [{ fieldname: "company", default: "Fund" }, { fieldname: "periodicity" }],
    name_field: "account",
    parent_field: "parent_account",
    baseData: null,
    onload() {},
  };
  const window = { erpnext: { financial_statements: statements } };
  const frappe = { query_reports: {} };
  vm.runInNewContext(SOURCE, { window, frappe });
  return { statements, frappe };
}

// What profit_and_loss_statement.js and balance_sheet.js do.
function copying_script(frappe, statements, name, own) {
  frappe.query_reports[name] = extend({}, statements);
  frappe.query_reports[name].filters.push(...own.map((fieldname) => ({ fieldname })));
  return frappe.query_reports[name];
}

// What cash_flow.js does.
function cash_flow_script(frappe, statements) {
  frappe.query_reports["Cash Flow"] = extend(statements, {
    name_field: "section",
    parent_field: "parent_section",
  });
  frappe.query_reports["Cash Flow"].filters.splice(1, 1);
  frappe.query_reports["Cash Flow"].filters.push({ fieldname: "show_opening_and_closing_balance" });
  return frappe.query_reports["Cash Flow"];
}

const names = (settings) => settings.filters.map((filter) => filter.fieldname);

test("a report script that ran first leaves nothing in the next report", () => {
  const { statements, frappe } = load();
  const pl = copying_script(frappe, statements, "Profit and Loss Statement", ["accumulated_values"]);
  const bs = copying_script(frappe, statements, "Balance Sheet", ["accumulated_values"]);
  assert.deepEqual(names(bs), ["company", "periodicity", "accumulated_values"]);
  assert.deepEqual(names(pl), ["company", "periodicity", "accumulated_values"]);
  assert.deepEqual(names(statements), ["company", "periodicity"]);
});

test("a change to one report's filter stays in that report", () => {
  const { statements, frappe } = load();
  copying_script(frappe, statements, "Balance Sheet", []).filters[0].default = "Veresk";
  assert.equal(statements.filters[0].default, "Fund");
});

test("Cash Flow keeps its own filters and settings, and leaves the shared ones alone", () => {
  const { statements, frappe } = load();
  const cf = cash_flow_script(frappe, statements);
  assert.deepEqual(names(cf), ["company", "show_opening_and_closing_balance"]);
  assert.equal(cf.name_field, "section");
  assert.notEqual(cf, statements);
  assert.deepEqual(names(statements), ["company", "periodicity"]);
  assert.equal(statements.name_field, "account");
  assert.equal(statements.parent_field, "parent_account");

  const bs = copying_script(frappe, statements, "Balance Sheet", ["accumulated_values"]);
  assert.equal(bs.name_field, "account");
  assert.deepEqual(names(bs), ["company", "periodicity", "accumulated_values"]);
});

test("ERPNext's reset in onload still renews the shared list", () => {
  const { statements, frappe } = load();
  statements.filters = [{ fieldname: "fresh" }];
  assert.deepEqual(names(copying_script(frappe, statements, "Balance Sheet", ["x"])), ["fresh", "x"]);
});

test("settings registered again, and other reports, pass through unchanged", () => {
  const { statements, frappe } = load();
  const bs = copying_script(frappe, statements, "Balance Sheet", []);
  const filters = bs.filters;
  frappe.query_reports["Balance Sheet"] = bs;
  assert.equal(frappe.query_reports["Balance Sheet"].filters, filters);
  const other = { filters: [{ fieldname: "from_date" }] };
  frappe.query_reports["General Ledger"] = other;
  assert.equal(frappe.query_reports["General Ledger"], other);
  assert.equal(frappe.query_reports["General Ledger"].filters, other.filters);
});

test("a deep copy, as the Statement of Financial Position makes, starts clean", () => {
  const { statements, frappe } = load();
  copying_script(frappe, statements, "Profit and Loss Statement", ["accumulated_values"]);
  assert.deepEqual(names(JSON.parse(JSON.stringify(statements))), ["company", "periodicity"]);
});
