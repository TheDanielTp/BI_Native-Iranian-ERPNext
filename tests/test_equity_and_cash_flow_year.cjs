// The equity and cash-flow statements keep a link's year, like the other Iranian statements:
// their company filter defers to performance_statements.company_changed, and the generic year
// script leaves their year to them.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

for (const name of ["iranian_statement_of_changes_in_equity", "iranian_statement_of_cash_flows"]) {
  const source = fs.readFileSync(
    path.join(__dirname, "..", "rahparvaz", "rah_parvaz", "report", name, `${name}.js`),
    "utf8"
  );
  const calls = [];
  const context = {
    __: (text) => text,
    frappe: { query_reports: {}, defaults: { get_user_default: () => "Test Company" } },
  };
  context.rahparvaz = {
    performance_statements: {
      company_changed: (report) => calls.push(["company_changed", report]),
      set_default_year: (report) => calls.push(["set_default_year", report]),
    },
  };
  vm.createContext(context);
  vm.runInContext(source, context);
  const settings = Object.values(context.frappe.query_reports)[0];
  // Marked as an Iranian statement, so that report_fiscal_year.js doesn't fill today's year before
  // the load asks for the company's latest ended one.
  assert.equal(settings.rahparvaz_statement, true, name);
  const company = settings.filters.find((df) => df.fieldname === "company");
  const report = { name };
  company.on_change(report);
  assert.deepEqual(calls, [["company_changed", report]], name);
}
