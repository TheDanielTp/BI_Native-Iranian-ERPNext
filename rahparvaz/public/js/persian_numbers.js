// Rah Parvaz: Persian-digit display layer (Phase 1 — display only).
//
// Converts Latin digits (0-9) to Persian digits (۰-۹) in everything RENDERED
// on the desk: report cells, list views, read-only fields, document IDs,
// account codes, breadcrumbs, badges, chart labels — every digit that is shown.
//
// What it deliberately does NOT touch:
//   * <input> / <textarea> contents  (typing & parsing stay Latin — Phase 2)
//   * element attributes, ids, styles (so CSS/layout/logic are unaffected)
//   * <script> / <style> / code editors (ace)
// It rewrites already-rendered TEXT NODES only. Stored values, computations,
// filters and saves all continue to work on Latin digits — this is purely
// cosmetic, exactly like the Jalali override is for dates.
//
// Reversible: remove this file from app_include_js in hooks.py and rebuild.

frappe.provide("rahparvaz.num");

(function () {
	const FA = ["۰", "۱", "۲", "۳", "۴", "۵", "۶", "۷", "۸", "۹"];

	rahparvaz.num.to_fa = (s) => String(s).replace(/[0-9]/g, (d) => FA[+d]);
	rahparvaz.num.to_en = (s) =>
		String(s).replace(/[۰-۹]/g, (d) => String(FA.indexOf(d)));

	const LATIN_DIGIT = /[0-9]/;
	const SKIP_TAGS = new Set([
		"INPUT",
		"TEXTAREA",
		"SELECT",
		"OPTION",
		"SCRIPT",
		"STYLE",
		"CODE",
		"PRE",
	]);

	// Should we leave this text node alone?
	function in_skipped_context(node) {
		let el = node.parentNode;
		while (el && el.nodeType === 1) {
			if (SKIP_TAGS.has(el.tagName)) return true;
			if (el.isContentEditable) return true;
			const cls = el.classList;
			if (cls && (cls.contains("ace_editor") || cls.contains("ace_content")))
				return true;
			el = el.parentNode;
		}
		return false;
	}

	function convert_text_node(tn) {
		const v = tn.nodeValue;
		if (!v || !LATIN_DIGIT.test(v)) return; // nothing to do / already Persian
		if (in_skipped_context(tn)) return;
		const converted = rahparvaz.num.to_fa(v);
		if (converted !== v) tn.nodeValue = converted;
	}

	// Walk a subtree and convert every eligible text node inside it.
	function walk(root) {
		if (!root) return;
		if (root.nodeType === 3) {
			convert_text_node(root);
			return;
		}
		if (root.nodeType !== 1) return;
		if (SKIP_TAGS.has(root.tagName) || root.isContentEditable) return;
		const tw = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
		const batch = [];
		while (tw.nextNode()) batch.push(tw.currentNode);
		batch.forEach(convert_text_node);
	}

	// Debounce mutations into one pass per animation frame.
	let queue = [];
	let scheduled = false;
	function flush() {
		scheduled = false;
		const nodes = queue;
		queue = [];
		nodes.forEach(walk);
	}
	function schedule(node) {
		queue.push(node);
		if (!scheduled) {
			scheduled = true;
			requestAnimationFrame(flush);
		}
	}

	function start() {
		walk(document.body); // initial pass over whatever is already rendered

		const observer = new MutationObserver((mutations) => {
			for (const m of mutations) {
				if (m.type === "childList") {
					m.addedNodes.forEach((n) => schedule(n));
				} else if (m.type === "characterData") {
					// Our own writes re-fire this, but converted text has no Latin
					// digits so re-processing is a cheap no-op (idempotent).
					schedule(m.target);
				}
			}
		});
		observer.observe(document.body, {
			childList: true,
			subtree: true,
			characterData: true,
		});
	}

	if (document.readyState === "loading") {
		document.addEventListener("DOMContentLoaded", start);
	} else {
		start();
	}
})();
