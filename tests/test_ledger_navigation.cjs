const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const routes = [];
const frappe = {
  set_route(...args) {
    routes.push(args);
    return args;
  },
};
const originalRoute = frappe.set_route;
const erpnext = {
  financial_statements: {
    open_general_ledger(data) {
      frappe.set_route("query-report", data.report, data.filters);
      return data.filters;
    },
  },
};

const source = fs.readFileSync(
  path.join(__dirname, "../rahparvaz/public/js/ledger_navigation.js"),
  "utf8"
);
vm.runInNewContext(source, { frappe, erpnext });

const filters = {
  company: "Test Company",
  account: ["111 - Cash"],
  from_date: "2026-01-01",
};
assert.equal(
  erpnext.financial_statements.open_general_ledger({
    report: "General Ledger",
    filters,
  }),
  filters
);
assert.deepEqual(routes.pop(), [
  "query-report",
  "Iranian Accounting Ledger",
  filters,
]);
assert.equal(frappe.set_route, originalRoute);

erpnext.financial_statements.open_general_ledger({
  report: "Accounts Receivable",
  filters,
});
assert.deepEqual(routes.pop(), [
  "query-report",
  "Accounts Receivable",
  filters,
]);
assert.equal(frappe.set_route, originalRoute);
