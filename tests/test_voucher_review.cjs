// Which document the review screen opens after one was reviewed, and which years it shows.
"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const SOURCE = fs.readFileSync(
  path.join(__dirname, "../rahparvaz/rah_parvaz/page/voucher_review/voucher_review.js"),
  "utf8"
);
const rahparvaz = { voucher_review: {} };
const frappe = { provide() {}, pages: { "voucher-review": {} } };
vm.runInNewContext(SOURCE, { rahparvaz, frappe, __: (text) => text });
const { next_waiting, Screen } = rahparvaz.voucher_review;
const rows = (...statuses) => statuses.map((status, index) => ({ name: `d${index}`, status }));
const T = "Temporary";
const R = "Reviewed";

test("the next one that waits is opened, over the reviewed ones between", () => {
  assert.equal(next_waiting(rows(T, R, R, T, T), "d1").name, "d3");
});

test("after the last one, the first that was passed over is opened", () => {
  assert.equal(next_waiting(rows(R, T, T, R), "d3").name, "d1");
});

test("the document in hand is not opened again, and none is when nothing waits", () => {
  assert.equal(next_waiting(rows(R, T, R), "d1"), null);
  assert.equal(next_waiting(rows(R, R), "d0"), null);
  assert.equal(next_waiting([], "d0"), null);
});

test("a document that left the list starts from the top", () => {
  assert.equal(next_waiting(rows(R, T), "gone").name, "d1");
});

// The screen's list, with a company whose documents are counted per year. ``asked`` holds the years it was loaded for.
function screen(counts, year) {
  const asked = [];
  let chosen = year;
  const view = Object.assign(Object.create(Screen.prototype), {
    ready: true,
    ticked: new Set(),
    cards: { scrollTop() {} },
    filters: { fiscal_year: { get_value: () => chosen, set_value: async (value) => (chosen = value) } },
    values: () => ({ company: "C", ...(chosen ? { fiscal_year: chosen } : {}) }),
    show_list() {},
    show_nothing() {},
    open() {},
  });
  frappe.xcall = async (_method, { fiscal_year }) => {
    asked.push(fiscal_year || "all");
    const count = fiscal_year
      ? counts[fiscal_year] || 0
      : Object.values(counts).reduce((sum, value) => sum + value, 0);
    return { count, enabled: true, rows: count ? [{ name: "d0" }] : [] };
  };
  return { view, asked, year: () => chosen };
}

test("with nothing in the year the screen chose, every year is shown", async () => {
  const { view, asked, year } = screen({ 1404: 3 }, "1405");
  view.suggested_year = "1405";
  await view.load();
  assert.deepEqual(asked, ["1405", "all"]);
  assert.equal(year(), "");
  assert.equal(view.answer.count, 3);
  assert.equal(view.ready, true);
});

test("a year with documents stays, also once they are all reviewed", async () => {
  const counts = { 1404: 3, 1405: 1 };
  const { view, asked, year } = screen(counts, "1405");
  view.suggested_year = "1405";
  await view.load();
  counts[1405] = 0;
  await view.load();
  assert.deepEqual(asked, ["1405", "1405"]);
  assert.equal(year(), "1405");
});

test("an empty year the user chose stays", async () => {
  const { view, asked, year } = screen({ 1404: 3 }, "1405");
  await view.load();
  assert.deepEqual(asked, ["1405"]);
  assert.equal(year(), "1405");
});

test("with nothing in any year, the list is asked for only twice", async () => {
  const { view, asked } = screen({}, "1405");
  view.suggested_year = "1405";
  await view.load();
  assert.deepEqual(asked, ["1405", "all"]);
  assert.equal(view.answer.count, 0);
});
