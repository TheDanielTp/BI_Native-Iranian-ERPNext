// A line chart with a single label (one fiscal year) is drawn as bars, and switches
// back and forth when its data is updated in place.
"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const SOURCE = fs.readFileSync(
  path.join(__dirname, "../rahparvaz/public/js/desk_themes.js"),
  "utf8"
);

// What frappe-charts does: frappe.Chart returns the chart object of the given type.
class LibraryChart {
  constructor(parent, options) {
    this.rawChartArgs = options;
    this.type = options.type || "line";
    this.data = options.data;
    this.updates = [];
    this.draws = 0;
  }
  prepareData(data) {
    return data;
  }
  update(data, drawing = false) {
    this.updates.push({ data, drawing });
    this.data = data;
  }
  draw() {
    this.draws += 1;
  }
}

function load() {
  const attributes = new Map();
  const root = {
    getAttribute: (name) => attributes.get(name) ?? null,
    setAttribute: (name, value) => attributes.set(name, String(value)),
    removeAttribute: (name) => attributes.delete(name),
    hasAttribute: (name) => attributes.has(name),
  };
  const frappe = {
    ui: {
      ThemeSwitcher: class {
        fetch_themes() {}
        get_preview_html() {}
      },
      dark_theme_media_query: { matches: false },
    },
    utils: { get_chart_palette: () => [] },
    Chart: class {
      constructor(parent, options) {
        if (options.type === "axis-mixed") options.type = "line";
        return new LibraryChart(parent, options);
      }
    },
  };
  const context = {
    frappe,
    __: (text) => text,
    document: {
      documentElement: root,
      createElement: () => ({ style: {} }),
      body: { append() {} },
    },
    getComputedStyle: () => ({ getPropertyValue: () => "", color: "" }),
    MutationObserver: class {
      observe() {}
    },
    WeakRef,
    structuredClone,
    setTimeout,
  };
  vm.runInNewContext(SOURCE, context);
  return frappe;
}

const series = (n, chartType) => ({
  labels: Array.from({ length: n }, (_, i) => `P${i}`),
  datasets: [
    { name: "Assets", values: Array.from({ length: n }, (_, i) => 10 + i), chartType },
    { name: "Liabilities", values: Array.from({ length: n }, (_, i) => 5 + i) },
  ],
});

test("a line chart with one label is drawn as bars", () => {
  const frappe = load();
  assert.equal(new frappe.Chart({}, { type: "line", data: series(1) }).type, "bar");
  assert.equal(new frappe.Chart({}, { data: series(1) }).type, "bar");
  assert.equal(new frappe.Chart({}, { type: "line", data: series(3) }).type, "line");
  assert.equal(new frappe.Chart({}, { type: "bar", data: series(1) }).type, "bar");
});

test("an updated chart switches between bars and a line", () => {
  const frappe = load();
  const chart = new frappe.Chart({}, { type: "line", data: series(3) });

  chart.update(series(1));
  assert.equal(chart.type, "bar");
  assert.equal(chart.rawChartArgs.type, "bar");
  assert.equal(chart.draws, 1);
  assert.equal(chart.data.labels.length, 1);

  chart.update(series(4));
  assert.equal(chart.type, "line");
  assert.equal(chart.draws, 2);

  chart.update(series(5));
  assert.equal(chart.draws, 2, "same shape: an ordinary update");
  assert.equal(chart.updates.at(-1).data.labels.length, 5);

  chart.update(series(2), true);
  assert.equal(chart.type, "line", "the library's own drawing passes through");
});

test("in a mixed chart the line series become bars for one label", () => {
  const frappe = load();
  const chart = new frappe.Chart({}, { type: "axis-mixed", data: series(1, "line") });
  assert.equal(chart.type, "bar");
  assert.equal(chart.data.datasets[0].chartType, "bar");
});

test("a mixed chart updated in place keeps the library's own type", () => {
  const frappe = load();
  const chart = new frappe.Chart({}, { type: "axis-mixed", data: series(3, "line") });
  assert.equal(chart.type, "line");

  chart.update(series(4, "line"));
  assert.equal(chart.draws, 0, "same shape: an ordinary update");
  assert.equal(chart.type, "line");

  chart.update(series(1, "line"));
  assert.equal(chart.type, "bar");
  assert.equal(chart.data.datasets[0].chartType, "bar");

  chart.update(series(3, "line"));
  assert.equal(chart.type, "line");
  assert.equal(chart.data.datasets[0].chartType, "line");
  assert.equal(chart.draws, 2);
});

test("pies are left alone", () => {
  const frappe = load();
  const chart = new frappe.Chart({}, { type: "pie", data: series(1) });
  assert.equal(chart.type, "pie");
  assert.equal(Object.hasOwn(chart, "update"), false);
});
