// Hide the company abbreviation (e.g. " - RP") from Chart of Accounts tree labels.
//
// Why this is needed:
//   ERPNext v16 defines no `get_label` for the Account treeview, and the tree
//   nodes only carry the account docname ("<number> - <name> - <abbr>"). So the
//   tree renders the full docname, including the trailing " - RP".
//
// How it works:
//   erpnext's account_tree.js sets `frappe.treeview_settings["Account"] = {...}`
//   when the tree page loads. We install a property interceptor on that key
//   BEFORE the page loads (this file is in app_include_js, loaded on desk boot),
//   so the moment erpnext assigns the settings object we inject a `get_label`
//   that strips the trailing " - <abbr>" segment. The account number and name
//   are preserved; only the abbreviation is hidden — the stored docname is
//   untouched, so all links/GL references keep working.

frappe.provide("frappe.treeview_settings");

(function () {
	// Remove only the final " - <token>" (the company abbreviation). Account
	// names may themselves contain " - " (e.g. "صندوق - ریالی"), but the docname
	// always ends with the abbreviation as its last segment, and an abbreviation
	// never contains a hyphen — so stripping the last hyphen-free segment removes
	// exactly the abbreviation and nothing else.
	function clean_label(node) {
		let raw = (node && node.data && node.data.value) || (node && node.label) || "";
		raw = String(raw).replace(/\s-\s[^-]+$/, "");
		return frappe.utils.escape_html(raw);
	}

	function inject(settings) {
		if (settings && !settings.__rp_label_patched) {
			settings.get_label = clean_label;
			settings.__rp_label_patched = true;
		}
		return settings;
	}

	let current = inject(frappe.treeview_settings["Account"]);

	// Intercept future assignment by erpnext's account_tree.js.
	try {
		Object.defineProperty(frappe.treeview_settings, "Account", {
			configurable: true,
			enumerable: true,
			get() {
				return current;
			},
			set(value) {
				current = inject(value);
			},
		});
	} catch (e) {
		// If the property can't be redefined for any reason, fall back to a
		// best-effort late patch when the accounts tree route is opened.
		frappe.router.on("change", function () {
			const route = frappe.get_route();
			if (route && route[0] === "Tree" && route[1] === "Account") {
				inject(frappe.treeview_settings["Account"]);
			}
		});
	}
})();
