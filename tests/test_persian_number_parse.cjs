// Amounts typed or pasted with Persian digits and separators (rahparvaz/public/js/persian_digits.js).
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

// Frappe's number parsing (number_format.js): drop the format's group separator, read its
// decimal separator as ".", then parseFloat; Int fields use cint (parseInt).
const FORMATS = {
  "#,###.##": { group_sep: ",", decimal_str: "." },
  "#.###,##": { group_sep: ".", decimal_str: "," },
  "#,###": { group_sep: ",", decimal_str: "" },
};
function flt(value, format) {
  const info = FORMATS[format];
  let text = String(value).split(info.group_sep).join("");
  if (info.decimal_str && info.decimal_str !== ".")
    text = text.split(info.decimal_str).join(".");
  return parseFloat(text);
}

class ControlData {
  format_for_input(value) {
    return value;
  }
  get_input_value() {
    return "";
  }
}
class ControlFloat extends ControlData {
  constructor(format) {
    super();
    this.format = format;
  }
  get_number_format() {
    return this.format;
  }
  parse(value) {
    return flt(value, this.format);
  }
}
class ControlInt extends ControlFloat {
  parse(value) {
    return parseInt(String(value), 10);
  }
}
class ControlPercent extends ControlFloat {}
class ControlLink extends ControlData {
  set_input_value(value) {
    return value;
  }
}

const window = {
  location: { pathname: "/app/journal-entry" },
  document: { readyState: "complete", body: null, addEventListener() {} },
  setTimeout() {},
  MutationObserver: class {
    observe() {}
    disconnect() {}
  },
  get_number_format_info: (format) => FORMATS[format],
  frappe: {
    ui: {
      form: {
        ControlData,
        ControlFloat,
        ControlInt,
        ControlPercent,
        ControlLink,
      },
    },
    form: {
      formatters: {
        Int: String,
        Float: String,
        Percent: String,
        Currency: String,
      },
    },
    render_template: () => "",
  },
};
window.window = window;
vm.createContext(window);
vm.runInContext(
  fs.readFileSync(
    path.join(__dirname, "../rahparvaz/public/js/persian_digits.js"),
    "utf8"
  ),
  window
);

const { toLatinNumber } = window.rahparvazDigits;
assert.equal(toLatinNumber("۱٬۲۳۴٬۵۶۷"), "1234567");
assert.equal(toLatinNumber("۱۲٫۵", "."), "12.5");
assert.equal(toLatinNumber("۱۲٫۵", ","), "12,5");
assert.equal(toLatinNumber("۱۲٫۵", ""), "12.5");
assert.equal(toLatinNumber(12), 12);
assert.equal(toLatinNumber(null), null);

// Through the wrapped controls: the whole amount, not the part before the first separator.
assert.equal(new ControlFloat("#,###.##").parse("۱٬۲۳۴٬۵۶۷٫۵"), 1234567.5);
assert.equal(new ControlFloat("#.###,##").parse("۱٬۲۳۴٫۵"), 1234.5);
assert.equal(new ControlFloat("#,###").parse("۱۲٬۰۰۰"), 12000);
assert.equal(new ControlInt("#,###").parse("۱٬۲۳۴"), 1234);
assert.equal(new ControlFloat("#,###.##").parse("1,234.5"), 1234.5);

console.log("persian number parsing: ok");
