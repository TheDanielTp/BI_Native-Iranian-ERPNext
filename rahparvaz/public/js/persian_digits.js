// Persian numerals are a presentation detail. Frappe documents, APIs and
// spreadsheet numeric cells continue to use ordinary numeric/Latin values.
(function () {
	"use strict";
	if (window.rahparvazDigits?.installed) return;

	const PERSIAN = "۰۱۲۳۴۵۶۷۸۹";
	const ARABIC = "٠١٢٣٤٥٦٧٨٩";
	const toPersian = (value) =>
		value == null
			? value
			: String(value).replace(/[0-9٠-٩]/g, (digit) => {
					const index = ARABIC.indexOf(digit);
					return PERSIAN[index < 0 ? Number(digit) : index];
			  });
	const toLatin = (value) =>
		value == null
			? value
			: String(value).replace(/[۰-۹٠-٩]/g, (digit) => {
					const index = PERSIAN.indexOf(digit);
					return String(index < 0 ? ARABIC.indexOf(digit) : index);
			  });
	// A typed or pasted amount may also carry the Persian thousands (٬) and decimal (٫)
	// separators, which Frappe's number parsing does not know: "۱٬۲۳۴٬۵۶۷" would be read as 1.
	// Thousands separators only group digits, so they go; the decimal separator becomes the
	// number format's own (decimalSeparator), or "." when the format has no decimals.
	const toLatinNumber = (value, decimalSeparator) =>
		value == null || typeof value === "number"
			? value
			: toLatin(value)
					.replace(/٬/g, "")
					.replace(/٫/g, decimalSeparator || ".");
	window.rahparvazDigits = { toPersian, toLatin, toLatinNumber, installed: true };

	const skip =
		"script,style,template,noscript,textarea,code,pre,[contenteditable],.ace_editor,.CodeMirror,.monaco-editor";
	const displayAttributes = ["title", "aria-label", "placeholder"];
	function localizeSummary(element) {
		if (!element?.matches?.(".summary-value") || element.children.length) return;
		// The Rial comes after the amount (Currency IRR has symbol_on_right); a site that
		// still writes it first is matched too, and either way it is shown after.
		const match =
			/^\s*(?:ریال\s+([-−]?[0-9۰-۹٠-٩,٬.٫]+)|([-−]?[0-9۰-۹٠-٩,٬.٫]+)\s+ریال)\s*$/.exec(
				element.textContent
			);
		if (!match) return;
		const amount = toPersian(match[1] ?? match[2]);
		const number = document.createElement("bdi");
		number.dir = "ltr";
		number.className = "rahparvaz-summary-number";
		if (/^[-−]/.test(amount)) {
			number.classList.add("rahparvaz-negative-number");
			const sign = document.createElement("span");
			sign.textContent = "-";
			const digits = document.createElement("span");
			digits.textContent = amount.slice(1);
			number.append(sign, digits);
		} else {
			number.textContent = amount;
		}
		element.textContent = "";
		element.dir = "rtl";
		element.append(number, document.createTextNode(" ریال"));
	}
	function localizeElement(element) {
		if (element.closest(skip)) return;
		for (const attribute of displayAttributes) {
			const value = element.getAttribute(attribute);
			if (value && /[0-9٠-٩]/.test(value)) element.setAttribute(attribute, toPersian(value));
		}
	}
	function localizeNode(node) {
		if (node.nodeType === Node.TEXT_NODE) {
			if (node.parentElement?.closest(skip)) return;
			if (node.parentElement?.matches(".summary-value")) {
				localizeSummary(node.parentElement);
				return;
			}
			if (!/[0-9٠-٩]/.test(node.nodeValue)) return;
			node.nodeValue = toPersian(node.nodeValue);
			return;
		}
		if (node.nodeType !== Node.ELEMENT_NODE || node.closest(skip)) return;
		localizeSummary(node);
		for (const summary of node.querySelectorAll(".summary-value")) localizeSummary(summary);
		localizeElement(node);
		for (const element of node.querySelectorAll("[title],[aria-label],[placeholder]"))
			localizeElement(element);
		const walker = document.createTreeWalker(node, NodeFilter.SHOW_TEXT);
		while (walker.nextNode()) localizeNode(walker.currentNode);
	}
	function localizeHtmlText(html) {
		const template = document.createElement("template");
		template.innerHTML = html;
		const walker = document.createTreeWalker(template.content, NodeFilter.SHOW_TEXT);
		while (walker.nextNode()) localizeNode(walker.currentNode);
		return template.innerHTML;
	}

	function installDisplayObserver() {
		if (!document.body) return;
		// Keep the actual value ASCII even if the user's keyboard or a paste
		// supplies Persian/Arabic digits. The input font handles display only.
		// Capture runs before Frappe's field and report calculation handlers.
		function normalizeEditable(event) {
			const input = event.target;
			if (
				event.isComposing ||
				!(input instanceof HTMLInputElement || input instanceof HTMLTextAreaElement)
			)
				return;
			if (
				input instanceof HTMLInputElement &&
				![
					"text",
					"search",
					"tel",
					"url",
					"email",
					"number",
					"date",
					"datetime-local",
					"time",
					"month",
					"week",
				].includes(input.type)
			)
				return;
			// Passwords and authentication secrets must never be rewritten, even
			// when a "show password" button changes the native input type.
			if (
				input.type === "password" ||
				input.dataset.fieldtype === "Password" ||
				["current-password", "new-password", "one-time-code"].includes(
					input.autocomplete
				) ||
				/(?:password|passwd|pwd|secret|token)/i.test(`${input.id} ${input.name}`)
			)
				return;
			const latin = toLatin(input.value);
			if (latin === input.value) return;
			let start, end;
			try {
				start = input.selectionStart;
				end = input.selectionEnd;
			} catch (_) {
				// Native number/date inputs do not expose a text selection.
			}
			input.value = latin;
			if (start != null && end != null) input.setSelectionRange(start, end);
		}
		document.addEventListener("input", normalizeEditable, true);
		document.addEventListener("change", normalizeEditable, true);
		document.addEventListener("compositionend", normalizeEditable, true);
		const pending = new Set();
		let scheduled = false;
		function flush() {
			scheduled = false;
			for (const node of pending) {
				if (node.isConnected) localizeNode(node);
			}
			pending.clear();
		}
		function queue(node) {
			pending.add(node);
			if (!scheduled) {
				scheduled = true;
				requestAnimationFrame(flush);
			}
		}
		queue(document.body);
		new MutationObserver((records) => {
			for (const record of records) {
				if (record.type === "childList") {
					for (const node of record.addedNodes) queue(node);
				} else {
					queue(record.target);
				}
			}
		}).observe(document.body, {
			childList: true,
			characterData: true,
			attributes: true,
			attributeFilter: displayAttributes,
			subtree: true,
		});
	}

	function wrap(proto, name, transformInput, transformOutput) {
		const original = proto?.[name];
		if (typeof original !== "function" || original.__rahparvazDigits) return;
		const wrapped = function (...args) {
			if (transformInput) args[0] = transformInput.call(this, args[0]);
			const result = original.apply(this, args);
			return transformOutput ? transformOutput.call(this, result) : result;
		};
		wrapped.__rahparvazDigits = true;
		proto[name] = wrapped;
	}
	function installFrappeControls() {
		const controls = window.frappe?.ui?.form;
		const formatters = window.frappe?.form?.formatters;
		if (!controls?.ControlFloat || !controls.ControlLink || !formatters?.Currency) {
			setTimeout(installFrappeControls, 50);
			return;
		}
		for (const type of ["Int", "Float", "Percent", "Currency"]) {
			wrap(formatters, type, null, toPersian);
		}
		const renderTemplate = window.frappe.render_template;
		if (typeof renderTemplate === "function" && !renderTemplate.__rahparvazDigits) {
			window.frappe.render_template = function (template, ...args) {
				const html = renderTemplate.call(this, template, ...args);
				return template === "print_template" && typeof html === "string"
					? localizeHtmlText(html)
					: html;
			};
			window.frappe.render_template.__rahparvazDigits = true;
		}
		const int = controls.ControlInt.prototype;
		const float = controls.ControlFloat.prototype;
		const parseNumber = function (value) {
			const format = this.get_number_format?.();
			return toLatinNumber(value, window.get_number_format_info?.(format)?.decimal_str);
		};
		wrap(int, "parse", parseNumber);
		wrap(float, "parse", parseNumber);
		wrap(int, "format_for_input", null, toPersian);
		wrap(float, "format_for_input", null, toPersian);
		// Percent has its own format_for_input since Frappe 16.53 (parse is still Float's).
		wrap(controls.ControlPercent?.prototype, "format_for_input", null, toPersian);

		const data = controls.ControlData.prototype;
		wrap(data, "format_for_input", null, function (value) {
			return this.df?.fieldtype === "Data" && this.df?.options !== "URL"
				? toPersian(value)
				: value;
		});
		wrap(data, "get_input_value", null, function (value) {
			return this.df?.fieldtype === "Data" && this.df?.options !== "URL"
				? toLatin(value)
				: value;
		});

		const link = controls.ControlLink.prototype;
		wrap(link, "set_input_value", toPersian);
		wrap(link, "get_input_value", null, function (value) {
			const shown = this.$input?.val();
			return (
				this.title_value_map?.[shown] ||
				this.title_value_map?.[toLatin(shown)] ||
				toLatin(value)
			);
		});
	}

	function installReportTreeLevel() {
		if (!document.body) {
			document.addEventListener("DOMContentLoaded", installReportTreeLevel, { once: true });
			return;
		}
		const proto = window.frappe?.views?.QueryReport?.prototype;
		if (!proto) {
			const observer = new MutationObserver(() => {
				if (!document.getElementById("tree-level")) return;
				observer.disconnect();
				installReportTreeLevel();
			});
			observer.observe(document.body, { childList: true, subtree: true });
			return;
		}
		function field(report) {
			return report.$tree_footer?.find("#tree-level")?.[0];
		}
		function display(report) {
			const input = field(report);
			if (!input) return;
			// Native number inputs cannot render Persian numerals. This one is a
			// report-only depth selector, not a persisted numeric field.
			input.type = "text";
			input.inputMode = "numeric";
			input.value = toPersian(input.value);
		}
		for (const method of ["show_footer_message", "expand_all_rows", "collapse_all_rows"]) {
			wrap(proto, method, null, function (result) {
				display(this);
				return result;
			});
		}
		const original = proto.set_tree_level;
		if (typeof original === "function" && !original.__rahparvazDigits) {
			proto.set_tree_level = function (...args) {
				const input = field(this);
				if (input) input.value = toLatin(input.value);
				try {
					return original.apply(this, args);
				} finally {
					display(this);
				}
			};
			proto.set_tree_level.__rahparvazDigits = true;
		}
		if (window.frappe.query_report) display(window.frappe.query_report);
	}

	if (document.readyState === "loading") {
		document.addEventListener("DOMContentLoaded", installDisplayObserver, { once: true });
	} else {
		installDisplayObserver();
	}
	if (/^\/(desk|app)(\/|$)/.test(window.location.pathname)) {
		installFrappeControls();
		installReportTreeLevel();
	}
})();
