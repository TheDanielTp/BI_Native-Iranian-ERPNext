// The rules of the voucher entry aids that need no form: which row takes the balancing amount, what the voucher adds to a
// line of the balance panel, what a duplicated row keeps, which descriptions are offered.
"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const SOURCE = fs.readFileSync(
  path.join(__dirname, "../rahparvaz/public/js/voucher_entry.js"),
  "utf8"
);

function load() {
  const rahparvaz = {
    voucher_entry: {},
    tafsili: { layer_fields: () => ["tafsili_1", "tafsili_2"] },
  };
  const context = {
    rahparvaz,
    window: { addEventListener() {} },
    flt: (value, digits) => {
      const number = Number(value) || 0;
      return digits === undefined ? number : Number(number.toFixed(digits));
    },
    __: (text) => text,
    frappe: { provide() {}, ui: { form: { on() {} } } },
  };
  vm.runInNewContext(SOURCE, context);
  return rahparvaz.voucher_entry;
}

const aids = load();
const row = (name, debit, credit, more = {}) => ({
  name,
  idx: Number(name),
  account_currency: "IRR",
  debit_in_account_currency: debit,
  credit_in_account_currency: credit,
  debit,
  credit,
  ...more,
});
const plan = (rows, ticked = [], table = "accounts") =>
  aids.balancing(rows, table, ticked, "IRR", 2);

test("the row without an amount takes the balancing amount", () => {
  const rows = [row("1", 1000, 0), row("2", 0, 400), row("3", 0, 0)];
  const found = plan(rows);
  assert.equal(found.row, rows[2]);
  assert.equal(found.side, "credit");
  assert.equal(found.amount, 600);
});

test("a debit is filled when the credits are more", () => {
  const found = plan([row("1", 0, 700), row("2", 200, 0), row("3", 0, 0)]);
  assert.equal(found.side, "debit");
  assert.equal(found.amount, 500);
});

test("without an empty row a new one is asked for, and typed amounts stay", () => {
  const found = plan([row("1", 1000, 0), row("2", 0, 400)]);
  assert.equal(found.row, null);
  assert.equal(found.amount, 600);
});

test("a ticked row is set to the balancing amount, whatever it holds", () => {
  const rows = [row("1", 1000, 0), row("2", 0, 400), row("3", 0, 0)];
  const found = plan(rows, ["2"]);
  assert.equal(found.row, rows[1]);
  assert.equal(found.amount, 1000);
});

test("nothing is filled when it would guess or change nothing", () => {
  assert.equal(
    plan([row("1", 5, 0), row("2", 0, 5), row("3", 0, 0)]).problem,
    "balanced"
  );
  assert.equal(
    plan([row("1", 5, 0), row("2", 0, 4)], ["1", "2"]).problem,
    "many_ticked"
  );
  assert.equal(
    plan([row("1", 5, 0), row("2", 0, 0, { account_currency: "USD" })]).problem,
    "foreign_currency"
  );
  assert.equal(
    plan([row("1", 5, 0), row("2", 0, 5), row("3", 9, 0)], ["3"]).problem,
    "others_balanced"
  );
});

test("fractions smaller than the currency are no difference", () => {
  assert.equal(
    plan([row("1", 0.1, 0), row("2", 0.2, 0), row("3", 0, 0.3)]).problem,
    "balanced"
  );
});

test("the memorandum section balances on its own fields", () => {
  const rows = [
    { name: "1", debit: 80, credit: 0 },
    { name: "2", debit: 0, credit: 0 },
  ];
  const found = plan(rows, [], "memorandum_accounts");
  assert.equal(found.row, rows[1]);
  assert.equal(found.side, "credit");
  assert.equal(found.amount, 80);
});

test("the panel adds the rows of the voucher that match the line", () => {
  const rows = [
    row("1", 100, 0, { account: "Bank", tafsili_1: "A" }),
    row("2", 0, 30, { account: "Bank", tafsili_1: "B" }),
    row("3", 0, 70, { account: "Cash" }),
  ];
  assert.equal(aids.voucher_effect(rows, "accounts", "Bank", {}), 70);
  assert.equal(
    aids.voucher_effect(rows, "accounts", "Bank", { tafsili_1: "B" }),
    -30
  );
  assert.equal(
    aids.voucher_effect(rows, "accounts", "Bank", { party: "X" }),
    0
  );
});

test("a duplicated row keeps its amounts and loses its cheque", () => {
  const original = { ...row("1", 1000, 0), cheque: "CHQ-1" };
  // What ERPNext makes of the copy in a voucher that is out by 1000.
  const copy = { ...original, credit: 1000, credit_in_account_currency: 1000 };
  aids.keep_copied_amounts(copy, original);
  assert.equal(copy.debit, 1000);
  assert.equal(copy.credit, 0);
  assert.equal(copy.credit_in_account_currency, 0);
  assert.equal(copy.cheque, null);
});

test("a new row keeps the difference ERPNext gives it", () => {
  const added = row("2", 0, 1000);
  aids.keep_copied_amounts(added, row("2", 0, 0));
  assert.equal(added.credit, 1000);
});

test("swapping moves both currencies' amounts to the other side", () => {
  assert.deepEqual(
    { ...aids.swapped(row("1", 5, 0), "accounts") },
    {
      debit_in_account_currency: 0,
      credit_in_account_currency: 5,
      debit: 0,
      credit: 5,
    }
  );
});

test("the description above comes first, and nothing is offered twice", () => {
  const rows = [
    row("1", 1, 0, { user_remark: "Rent of May" }),
    row("2", 1, 0),
    row("3", 1, 0, { user_remark: "Below" }),
  ];
  assert.deepEqual(
    [...aids.suggestions(rows, "accounts", rows[1], ["Rent", "Rent of May"])],
    ["Rent of May", "Rent"]
  );
  assert.deepEqual(
    [...aids.suggestions(rows, "accounts", rows[0], ["Rent"])],
    ["Rent"]
  );
});
