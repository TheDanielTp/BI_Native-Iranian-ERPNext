// Table rows are coloured in the same frame DataTable draws them, so scrolling never paints
// plain rows (the colours used to blink while scrolling).
"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const SOURCE = fs.readFileSync(
  path.join(__dirname, "../rahparvaz/public/js/table_rows.js"),
  "utf8"
);

// A row element with just what table_rows.js reads.
function row_element(rowIndex) {
  const classes = new Set();
  return {
    dataset: { rowIndex: String(rowIndex) },
    classList: {
      toggle: (name, on) => (on ? classes.add(name) : classes.delete(name)),
      contains: (name) => classes.has(name),
    },
    querySelector: () => null,
    classes,
  };
}

function load() {
  const observers = [];
  class MutationObserver {
    constructor(callback) {
      this.callback = callback;
      this.pending = [];
      observers.push(this);
    }
    observe() {}
    takeRecords() {
      const records = this.pending;
      this.pending = [];
      return records;
    }
    // A test stand-in for the browser delivering records before it paints.
    flush() {
      if (!this.pending.length) return;
      this.callback(this.takeRecords());
    }
  }

  // DataTable's renderer: restoreState is HyperList's afterRender.
  class BodyRenderer {
    constructor(instance) {
      this.instance = instance;
      this.visibleRowIndices = [];
    }
    restoreState() {
      this.instance.restored = (this.instance.restored || 0) + 1;
    }
    // HyperList's redraw while scrolling: new elements, then afterRender in the same frame.
    draw(rowIndices) {
      this.instance.elements = rowIndices.map(row_element);
      for (const observer of observers) observer.pending.push({ type: "childList" });
      this.restoreState();
      return this.instance.elements;
    }
  }
  class DataTable {
    constructor(count) {
      this.options = {};
      this.elements = [];
      this.bodyScrollable = {
        querySelectorAll: () => this.elements,
      };
      this.datamanager = {
        getData: (rowIndex) => ({ is_total_row: rowIndex === count - 1 }),
        getRow: () => ({ meta: {} }),
      };
      this.bodyRenderer = new BodyRenderer(this);
      this.bodyRenderer.visibleRowIndices = Array.from({ length: count }, (_, i) => i);
    }
    renderBody() {
      return this.bodyRenderer.draw([0, 1, 2, 3]);
    }
  }

  const frappe = {
    DataTable,
    provide(name) {
      let target = frappe;
      for (const part of name.split(".").slice(1)) target = target[part] = target[part] || {};
    },
  };
  const context = { frappe, MutationObserver, window: {}, setTimeout, Object, Map, String, Number };
  context.window.DataTable = undefined;
  vm.createContext(context);
  vm.runInContext(SOURCE, context);
  return { DataTable, observers };
}

const { DataTable, observers } = load();
const table = new DataTable(1000);
table.renderBody();
observers.forEach((observer) => observer.flush());

// While scrolling: rows 500-503 drawn anew are striped before anything else runs, that is,
// in the frame they are drawn.
const drawn = table.bodyRenderer.draw([500, 501, 502, 503]);
assert.deepEqual(
  drawn.map((element) => element.classList.contains("rahparvaz-row-alt")),
  [true, false, true, false],
  "new rows are striped in the frame they are drawn"
);

// The total row takes the strongest level, also at once.
const last = table.bodyRenderer.draw([998, 999]);
assert.equal(last[1].classList.contains("rahparvaz-row-level-0"), true, "the total row at once");

// The drawing was styled by afterRender, so the observer has nothing left to restyle.
const restyled = [];
const calls_before = table.restored;
observers.forEach((observer) => {
  const callback = observer.callback;
  observer.callback = (records) => {
    restyled.push(records.length);
    callback(records);
  };
  observer.flush();
});
assert.deepEqual(restyled, [], "no second styling of the same drawing");
assert.equal(table.restored, calls_before, "afterRender still runs DataTable's own restoreState");

// The places of the rows are worked out once per set of visible rows, not on every scroll.
const ranks = table.rahparvazRanks;
table.bodyRenderer.draw([10, 11]);
assert.equal(table.rahparvazRanks, ranks, "same visible rows, same places");
table.bodyRenderer.visibleRowIndices = [11, 10];
table.bodyRenderer.draw([10, 11]);
assert.notEqual(table.rahparvazRanks, ranks, "other visible rows, new places");
assert.equal(table.elements[1].classList.contains("rahparvaz-row-alt"), true, "row 11 now first");

console.log("table rows: ok");
