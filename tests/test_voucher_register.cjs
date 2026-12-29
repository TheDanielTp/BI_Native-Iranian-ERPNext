// What a draft's form says before it is submitted: a locked period, accounts that don't take the voucher's source, and the
// changer's submit with a reason.
"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const SOURCE = fs.readFileSync(
  path.join(__dirname, "../rahparvaz/public/js/voucher_register.js"),
  "utf8"
);

// ``answers``: what the server says, by the last part of the method's name.
function load(answers, doc = {}) {
  const asked = [];
  const said = [];
  const prompts = [];
  const rahparvaz = { register: {} };
  let on_refresh;
  const context = {
    rahparvaz,
    window: {},
    document: {},
    $: () => ({ on: (_event, handler) => (on_refresh = handler) }),
    __: (text) => text,
    frappe: {
      provide() {},
      utils: { escape_html: (text) => String(text).replace(/</g, "&lt;") },
      hide_msgprint() {},
      msgprint: (text) => said.push(text),
      prompt: (_field, done) => prompts.push(done),
      xcall: async (method, args) => {
        const name = method.split(".").pop();
        asked.push([name, args]);
        if (answers[name] instanceof Error) throw answers[name];
        return answers[name] ?? null;
      },
    },
  };
  vm.runInNewContext(SOURCE, context);
  const comments = [];
  const buttons = {};
  let reloads = 0;
  const frm = {
    doctype: doc.doctype || "Journal Entry",
    doc: {
      doctype: "Journal Entry",
      name: "ACC-JV-1",
      docstatus: 0,
      company: "C",
      posting_date: "2026-12-29",
      ...doc,
    },
    meta: { is_submittable: 1 },
    dirty: false,
    is_new: () => false,
    is_dirty() {
      return this.dirty;
    },
    reload_doc: () => (reloads += 1),
    dashboard: { add_comment: (text) => comments.push(text) },
    add_custom_button: (label, action) => (buttons[label] = action),
  };
  context.window.cur_frm = frm;
  return {
    rahparvaz,
    frm,
    asked,
    said,
    prompts,
    comments,
    buttons,
    reloads: () => reloads,
    refresh: () => on_refresh({}, frm),
  };
}
const settle = () => new Promise((resolve) => setImmediate(resolve));
const REASON = "Submit with a Reason";

test("a draft nothing refuses has no notice and no button", async () => {
  const form = load({});
  await form.refresh();
  await settle();
  assert.deepEqual(form.comments, []);
  assert.deepEqual(form.buttons, {});
});

test("accounts that don't take the voucher are named, and it can be submitted with a reason", async () => {
  const form = load({
    draft_info: ["Cash <b> takes only receipts.", "By hand."],
  });
  await form.refresh();
  await settle();
  assert.deepEqual(form.comments, [
    "Cash &lt;b> takes only receipts.<br>By hand.",
  ]);
  form.buttons[REASON]();
  await form.prompts[0]({ reason: "bank charge" });
  const [name, args] = form.asked.at(-1);
  assert.equal(name, "submit_with_reason");
  assert.deepEqual(
    { ...args },
    { doctype: "Journal Entry", name: "ACC-JV-1", reason: "bank charge" }
  );
  assert.equal(form.reloads(), 1);
});

test("a locked period and the sources are both said, with one button", async () => {
  const form = load({
    lock_info: "The year is closed.",
    draft_info: ["Cash."],
  });
  await form.refresh();
  await settle();
  assert.deepEqual(form.comments, ["The year is closed.", "Cash."]);
  assert.deepEqual(Object.keys(form.buttons), [REASON]);
});

test("only a journal entry is asked about its sources", async () => {
  const form = load({}, { doctype: "Payment Entry" });
  await form.refresh();
  await settle();
  assert.deepEqual(
    form.asked.map(([name]) => name),
    ["lock_info"]
  );
});

test("a server that cannot answer one question still answers the other", async () => {
  const form = load({
    lock_info: new Error("no permission"),
    draft_info: ["Cash."],
  });
  await form.refresh();
  await settle();
  assert.deepEqual(form.comments, ["Cash."]);
});

test("a changed voucher is saved before it is submitted with a reason", () => {
  const form = load({});
  form.frm.dirty = true;
  form.rahparvaz.register.submit_with_reason({
    doctype: "Journal Entry",
    name: "ACC-JV-1",
  });
  assert.deepEqual(form.said, ["Save the voucher first."]);
  assert.equal(form.prompts.length, 0);
});
