// Which document the review screen opens after one was reviewed.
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
vm.runInNewContext(SOURCE, {
  rahparvaz,
  frappe: { provide() {}, pages: { "voucher-review": {} } },
});
const { next_waiting } = rahparvaz.voucher_review;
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
