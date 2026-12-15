const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const source = fs.readFileSync(
	path.join(__dirname, "../rahparvaz/public/js/statement_switcher.js"),
	"utf8"
);

function load() {
	const routes = [];
	const context = {
		__: (text) => (text === "Financial Statements" ? "صورت‌های مالی" : text),
		frappe: {
			provide(name) {
				const [root, child] = name.split(".");
				context[root] = context[root] || {};
				context[root][child] = context[root][child] || {};
			},
			set_route: (...args) => routes.push(args),
		},
	};
	vm.createContext(context);
	vm.runInContext(source, context);
	return { switcher: context.rahparvaz.statement_switcher, routes };
}

class Page {
	constructor() {
		this.groups = [];
	}
	add_custom_button_group(label) {
		const group = { label, items: [] };
		this.groups.push(group);
		return group;
	}
	add_custom_menu_item(parent, label, click) {
		parent.items.push({ label, click });
		return label;
	}
}

const report_with = (page, values) => ({ page, get_filter_value: (name) => values[name] });

test("ERPNext's menu is left out and its other buttons kept", () => {
	const { switcher } = load();
	const page = new Page();
	switcher.without_stock_menu(report_with(page, {}), () => {
		const stock = page.add_custom_button_group("صورت‌های مالی");
		page.add_custom_menu_item(stock, "Balance Sheet", () => {});
		const other = page.add_custom_button_group("Other");
		page.add_custom_menu_item(other, "Kept", () => {});
	});
	assert.deepEqual(
		page.groups.map((group) => [group.label, group.items.map((item) => item.label)]),
		[["Other", ["Kept"]]]
	);
	assert.ok(!Object.prototype.hasOwnProperty.call(page, "add_custom_button_group"));
	assert.ok(!Object.prototype.hasOwnProperty.call(page, "add_custom_menu_item"));
});

test("the page's own methods come back after an error", () => {
	const { switcher } = load();
	const page = new Page();
	assert.throws(() =>
		switcher.without_stock_menu(report_with(page, {}), () => {
			throw new Error("stock onload failed");
		})
	);
	assert.equal(page.add_custom_button_group, Page.prototype.add_custom_button_group);
});

test("the menu lists the Iranian statements", () => {
	const { switcher } = load();
	const page = new Page();
	switcher.add(report_with(page, {}));
	assert.equal(page.groups.length, 1);
	assert.equal(page.groups[0].label, "صورت‌های مالی");
	assert.deepEqual(
		page.groups[0].items.map((item) => item.label),
		[
			"Iranian Statement of Financial Position",
			"Iranian Profit and Loss Statement",
			"Iranian Statement of Comprehensive Income",
			"Iranian Statement of Changes in Equity",
			"Iranian Statement of Cash Flows",
		]
	);
});

test("from the position statement, the performance statements get the last year", () => {
	const { switcher, routes } = load();
	const page = new Page();
	switcher.add(
		report_with(page, {
			company: "Co",
			filter_based_on: "Fiscal Year",
			from_fiscal_year: "1404",
			to_fiscal_year: "1405",
			cost_center: "Main",
			periodicity: "Yearly",
		})
	);
	page.groups[0].items[1].click();
	assert.deepEqual(JSON.parse(JSON.stringify(routes[0])), [
		"query-report",
		"Iranian Profit and Loss Statement",
		{ company: "Co", cost_center: "Main", fiscal_year: "1405" },
	]);
	page.groups[0].items[0].click();
	assert.deepEqual(JSON.parse(JSON.stringify(routes[1][2])), {
		company: "Co",
		cost_center: "Main",
		filter_based_on: "Fiscal Year",
		from_fiscal_year: "1404",
		to_fiscal_year: "1405",
	});
});

test("from a performance statement, the position statement gets that year", () => {
	const { switcher, routes } = load();
	const page = new Page();
	switcher.add(
		report_with(page, { company: "Co", fiscal_year: "1405", finance_book: "Tax", cost_center: [], project: [] })
	);
	page.groups[0].items[0].click();
	assert.deepEqual(JSON.parse(JSON.stringify(routes[0][2])), {
		company: "Co",
		finance_book: "Tax",
		filter_based_on: "Fiscal Year",
		from_fiscal_year: "1405",
		to_fiscal_year: "1405",
	});
	page.groups[0].items[2].click();
	assert.deepEqual(JSON.parse(JSON.stringify(routes[1][2])), {
		company: "Co",
		finance_book: "Tax",
		fiscal_year: "1405",
	});
});

test("a report without a page gets no menu", () => {
	const { switcher } = load();
	assert.equal(switcher.add({ get_filter_value: () => null }), undefined);
	assert.equal(switcher.without_stock_menu({}, () => 7), 7);
});
