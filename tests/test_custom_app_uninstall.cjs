// The dialogs of "Uninstall All Custom Apps": what they say, what they send, and when a run can be cancelled.
"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const SOURCE = fs.readFileSync(
  path.join(__dirname, "../rahparvaz/public/js/custom_app_uninstall.js"),
  "utf8"
);
const fill = (text, args = []) =>
  text.replace(/{(\d+)}/g, (_whole, index) => args[index]);
const note = (text, ...args) => ({ text, args });

// A desk that records the dialogs, buttons and calls. ``answers`` holds what each method returns or throws.
function desk(answers = {}) {
  const seen = { dialogs: [], calls: [], buttons: {}, messages: [] };
  const element = () => {
    const self = { html: (value) => ((self.text = value), self), shown: true };
    for (const name of ["removeClass", "addClass", "on", "remove"])
      self[name] = () => self;
    self.toggle = (shown) => ((self.shown = shown), self);
    return self;
  };
  class Dialog {
    constructor(options) {
      Object.assign(this, {
        options,
        values: {},
        $wrapper: element(),
        primary: element(),
        secondary: element(),
      });
      this.fields_dict = Object.fromEntries(
        options.fields.map((field) => [
          field.fieldname,
          {
            ...field,
            $wrapper: element(),
            rated: field.fieldtype === "Password",
          },
        ])
      );
      for (const field of Object.values(this.fields_dict)) {
        field.disable_password_checks = () => (field.rated = false);
      }
      seen.dialogs.push(this);
    }
    show() {}
    hide() {
      this.hidden = true;
    }
    get_primary_btn() {
      return this.primary;
    }
    get_close_btn() {
      return { show: () => (this.closable = true) };
    }
    get_secondary_btn() {
      return this.secondary;
    }
    set_secondary_action_label() {}
    set_secondary_action(action) {
      this.cancel = action;
    }
    disable_primary_action() {
      this.disabled = true;
    }
    enable_primary_action() {
      this.disabled = false;
    }
    set_value(name, value) {
      this.values[name] = value;
    }
  }
  let form;
  const context = {
    rahparvaz: { app_uninstall: {} },
    __: fill,
    $: {},
    setInterval: () => 1,
    clearInterval: () => (seen.stopped = true),
    frappe: {
      provide() {},
      utils: {
        escape_html: (text) =>
          text.replace(/[&<>"]/g, (sign) => `&#${sign.charCodeAt(0)};`),
      },
      msgprint: (message) => seen.messages.push(message),
      realtime: {
        on: (_event, callback) => (seen.realtime = callback),
        off() {},
      },
      ui: { Dialog, form: { on: (_doctype, events) => (form = events) } },
      async xcall(method, args) {
        const name = method.split(".").pop();
        seen.calls.push([name, args]);
        const answer = answers[name];
        if (answer instanceof Error) throw answer;
        return answer;
      },
    },
  };
  vm.runInNewContext(SOURCE, context);
  const frm = {
    refresh() {},
    add_custom_button(label, action) {
      seen.buttons[label] = action;
      return element();
    },
  };
  return {
    seen,
    frm,
    refresh: () => form.refresh(frm),
    tool: context.rahparvaz.app_uninstall,
  };
}

const LABEL = "Uninstall All Custom Apps";
const PREVIEW = {
  site: "one.localhost",
  apps: [
    {
      app: "custom_app",
      losses: {
        total: 12,
        records: [{ doctype: "Thing", count: 12 }],
        others: [{ doctype: "Report", count: 3 }],
      },
      directory: null,
    },
  ],
  skipped: [{ app: "erpnext", reason: note("Core app") }],
  confirmation: "UNINSTALL ALL",
  temporary_password: true,
  email: {
    enabled: true,
    ready: true,
    recipients: ["one@example.com", "two@example.com"],
  },
  active: null,
  token: "once",
};
const row = (more = {}) => ({
  app: "custom_app",
  status: "Uninstalled",
  error: null,
  directory: { status: "Removed", reason: null },
  copies: { removed: [], kept: [] },
  ...more,
});
const STATE = {
  run_id: "r1",
  status: "Running",
  site: "one.localhost",
  steps: 6,
  done: 3,
  stage: note("Checking"),
  apps: [row()],
};

test("a user the server does not allow gets no button", async () => {
  const { seen, refresh } = desk({ access: { allowed: false } });
  await refresh();
  assert.deepEqual(Object.keys(seen.buttons), []);
});

test("while a run is active the form shows it instead of offering another", async () => {
  const { seen, refresh } = desk({ access: { allowed: true, active: STATE } });
  await refresh();
  assert.deepEqual(Object.keys(seen.buttons), [
    "Show the Running Uninstallation",
  ]);
});

test("the first dialog says what is lost, that there is no backup and that it can't be undone", () => {
  const html = desk().tool.preview_html(PREVIEW);
  for (const part of [
    "This cannot be undone",
    "No backup is made",
    "permanently removed",
    "12 records",
    "Thing: 12",
    "Report: 3",
    "erpnext",
    "Core app",
    "one@example.com, two@example.com",
    "temporary uninstall password",
  ]) {
    assert.ok(html.includes(part), part);
  }
});

test("a directory that stays, and an email that can't be sent, are said beforehand", () => {
  const preview = {
    ...PREVIEW,
    apps: [
      {
        ...PREVIEW.apps[0],
        directory: note("Installed on {0}", "two.localhost"),
      },
    ],
    email: { ...PREVIEW.email, ready: false },
  };
  const html = desk().tool.preview_html(preview);
  assert.ok(html.includes("Its directory stays: Installed on two.localhost"));
  assert.ok(html.includes("can't be sent"));
});

async function confirmed(answers) {
  const world = desk({
    access: { allowed: true, active: null },
    preview: PREVIEW,
    ...answers,
  });
  await world.refresh();
  await world.seen.buttons[LABEL]();
  const [first] = world.seen.dialogs;
  first.options.primary_action({ understood: 0 });
  assert.equal(world.seen.dialogs.length, 1);
  first.options.primary_action({ understood: 1 });
  return { ...world, second: world.seen.dialogs[1] };
}

test("nothing starts without the tick, the text and the server's yes", async () => {
  const { seen, second } = await confirmed({
    start: new Error("wrong password"),
  });
  await second.options.primary_action({
    confirmation: "uninstall all",
    password: "p",
  });
  assert.ok(!seen.calls.some(([name]) => name === "start"));
  await second.options.primary_action({
    confirmation: "UNINSTALL ALL",
    password: "p",
  });
  assert.equal(seen.dialogs.length, 2);
  assert.equal(second.hidden, undefined);
  assert.equal(second.values.password, "");
  assert.equal(second.disabled, false);
});

test("the start sends the token once, and the button is off while it waits", async () => {
  const { seen, second } = await confirmed({ start: STATE });
  const waiting = second.options.primary_action({
    confirmation: "UNINSTALL ALL",
    password: "p",
  });
  assert.equal(second.disabled, true);
  await waiting;
  const starts = seen.calls
    .filter(([name]) => name === "start")
    .map(([, args]) => ({ ...args }));
  assert.deepEqual(starts, [
    { token: "once", confirmation: "UNINSTALL ALL", password: "p" },
  ]);
  assert.equal(seen.dialogs.length, 3);
});

test("what is typed into a password field is not sent to Frappe's strength check", async () => {
  const { seen, second } = await confirmed({ start: STATE });
  await second.options.primary_action({
    confirmation: "UNINSTALL ALL",
    password: "p",
  });
  seen.dialogs[2].cancel();
  const fields = seen.dialogs.flatMap((dialog) =>
    Object.values(dialog.fields_dict)
  );
  const passwords = fields.filter((field) => field.fieldtype === "Password");
  assert.equal(passwords.length, 2);
  assert.ok(passwords.every((field) => !field.rated));
});

test("cancelling asks for the password, and a wrong one leaves the run as it is", async () => {
  const { seen, second } = await confirmed({
    start: STATE,
    cancel: new Error("wrong password"),
  });
  await second.options.primary_action({
    confirmation: "UNINSTALL ALL",
    password: "p",
  });
  const progress = seen.dialogs[2];
  progress.cancel();
  const ask = seen.dialogs[3];
  assert.ok(ask.fields_dict.what.options.includes("not an undo"));
  await ask.options.primary_action({ password: "wrong" });
  assert.equal(ask.hidden, undefined);
  assert.equal(progress.secondary.shown, true);
});

test("a run can be cancelled once, while it is active and the tool is still there", () => {
  const { can_cancel } = desk().tool;
  assert.equal(can_cancel(STATE, false), true);
  assert.equal(can_cancel({ ...STATE, cancel_requested: true }, false), false);
  assert.equal(can_cancel({ ...STATE, status: "Success" }, false), false);
  assert.equal(can_cancel(STATE, true), false);
});

test("messages of another run are ignored, and the end stops the asking", async () => {
  const { seen, second } = await confirmed({ start: STATE });
  await second.options.primary_action({
    confirmation: "UNINSTALL ALL",
    password: "p",
  });
  const body = seen.dialogs[2].fields_dict.progress.$wrapper;
  seen.realtime({ ...STATE, run_id: "other", status: "Failed" });
  assert.ok(
    body.text.includes("Running") && body.text.includes("progress-bar")
  );
  assert.ok(seen.dialogs[2].closable);
  seen.realtime({ ...STATE, status: "Success", stage: null });
  assert.equal(seen.stopped, undefined); // the email is still to come
  seen.realtime({
    ...STATE,
    status: "Success",
    stage: null,
    email: { status: "Failed", error: note("no account") },
  });
  assert.equal(seen.stopped, true);
  assert.ok(body.text.includes("The email was not sent: no account"));
  assert.ok(
    body.text.includes("Run bench build") && !body.text.includes("progress-bar")
  );
});

test("what a run says is shown as text, never as html", () => {
  const evil = "<img src=x onerror=alert(1)>";
  const { progress_html, preview_html } = desk().tool;
  const state = {
    ...STATE,
    error: note("{0}", evil),
    apps: [
      row({
        app: evil,
        directory: { status: "Kept", reason: note("{0}", evil) },
        copies: { removed: [evil], kept: [{ path: evil, reason: note(evil) }] },
      }),
    ],
  };
  const preview = {
    ...PREVIEW,
    site: evil,
    skipped: [{ app: evil, reason: note(evil) }],
  };
  for (const html of [progress_html(state), preview_html(preview)])
    assert.ok(!html.includes("<img"));
});

test("an app that failed comes with the command that finishes it", () => {
  const { progress_html } = desk().tool;
  const html = progress_html({
    ...STATE,
    status: "Partial",
    stage: null,
    apps: [
      row({ app: "rahparvaz", status: "Failed", error: note("too many jobs") }),
    ],
  });
  assert.ok(
    html.includes(
      "bench --site one.localhost uninstall-app rahparvaz --yes --no-backup"
    )
  );
  assert.ok(html.includes("accepts changes again within a minute"));
});

test("while an app is being cleaned up, nothing is said about its directory yet", () => {
  const html = desk().tool.progress_html({
    ...STATE,
    apps: [row({ directory: { status: "Waiting", reason: null } })],
  });
  assert.ok(!html.includes("Directory"));
});

test("the source holds no password", () => {
  assert.ok(
    !/password\s*[:=]\s*["'`][^"'`]+["'`]/.test(
      SOURCE.replace(/set_value\("password", ""\)/g, "")
    )
  );
});
