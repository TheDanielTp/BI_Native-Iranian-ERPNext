// The dialogs of "Delete All Sites and Custom Apps": what they say, what they send, and how they follow a run.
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
const fill = (text, args) =>
  text.replace(/{(\d+)}/g, (whole, index) => (args ? args[index] : whole));
const note = (text, ...args) => ({ text, args });

// A desk that records the dialogs, buttons and calls. ``answers`` holds what each method returns or throws.
function desk(answers = {}, address = "https://erp.example.com") {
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
  const { protocol, hostname } = new URL(address);
  const context = {
    window: { location: { protocol, hostname } },
    rahparvaz: { app_uninstall: {} },
    __: fill,
    $: {
      ajax: ({ url }) => {
        const answer = answers[url.split(".").pop()];
        const failed = answer === undefined || answer instanceof Error;
        return failed
          ? Promise.reject(answer)
          : Promise.resolve({ message: answer });
      },
    },
    setInterval: (ask) => ((seen.ask = ask), 1),
    clearInterval: () => (seen.stopped = true),
    frappe: {
      provide() {},
      utils: {
        escape_html: (text) =>
          text.replace(/[&<>"]/g, (sign) => `&#${sign.charCodeAt(0)};`),
      },
      msgprint: (message) => seen.messages.push(message),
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

const LABEL = "Delete All Sites and Custom Apps";
const PHRASE = "DELETE EVERYTHING ON old-server";
const site = (name, database) => ({
  name,
  database: { name: database, host: "db", socket: null },
  backups: 4,
});
const PREVIEW = {
  site: "one.localhost",
  host: "old-server",
  bench: "/home/frappe/frappe-bench",
  container: false,
  sites: [site("one.localhost", "_one"), site("two.localhost", "_two")],
  apps: [{ app: "custom_app", unsaved: [] }],
  kept_apps: [{ app: "erpnext", reason: note("Core app") }],
  others: ["archived", "sites/<b>dump.sql"],
  backups_outside: ["/mnt/backups/one-database.sql.gz"],
  links: [{ link: "sites/one.localhost/scans", target: "/mnt/scans" }],
  settings: ["default_site"],
  blockers: [],
  losses: [],
  confirmation: PHRASE,
  temporary_password: false,
  email: { enabled: true, ready: true, recipients: ["one@example.com"] },
  active: null,
  token: "once",
};
const STATE = {
  run_id: "r1",
  status: "Running",
  site: "one.localhost",
  steps: 6,
  done: 3,
  stage: note("Deleting {0}", "archived"),
  deleted: [note("Site {0}", "two.localhost")],
  failures: [],
  remaining: [],
  report: "/home/frappe/frappe-bench-reset-runs/r1/report.txt",
};

test("a user the server does not allow gets no button", async () => {
  const { seen, refresh } = desk({ access: { allowed: false } });
  await refresh();
  assert.deepEqual(Object.keys(seen.buttons), []);
});

test("while a run is active the form shows it instead of offering another", async () => {
  const { seen, refresh } = desk({ access: { allowed: true, active: STATE } });
  await refresh();
  assert.deepEqual(Object.keys(seen.buttons), ["Show the Running Deletion"]);
});

test("the first dialog names the server and everything that goes and stays", () => {
  const html = desk().tool.preview_html(PREVIEW);
  for (const part of [
    "Server: old-server",
    "This cannot be undone, and no backup is made",
    "Sites That Are Deleted (2)",
    "one.localhost</b> (this site)",
    "_two",
    "4 files in its backup folder",
    "custom_app",
    "archived",
    "/mnt/backups/one-database.sql.gz",
    "default_site",
    "erpnext</b>: Core app",
    "/mnt/scans",
    "one@example.com",
  ]) {
    assert.ok(html.includes(part), part);
  }
  assert.ok(!html.includes("<b>dump.sql"), "a file name is never HTML");
  assert.ok(!html.includes("Docker"));
});

test("a container, and an email that can't be sent, are said beforehand", () => {
  const html = desk().tool.preview_html({
    ...PREVIEW,
    container: true,
    email: {
      enabled: true,
      ready: false,
      recipients: ["a"],
      problem: "No account",
    },
  });
  assert.ok(html.includes("Docker container"));
  assert.ok(html.includes("can't be sent by email: No account"));
});

async function opened(changes = {}, answers = {}, address = undefined) {
  const world = desk(
    {
      access: { allowed: true, active: null },
      preview: { ...PREVIEW, ...changes },
      ...answers,
    },
    address
  );
  await world.refresh();
  await world.seen.buttons[LABEL]();
  return world;
}

test("a blocked bench and the temporary password end at a message", async () => {
  for (const [changes, part] of [
    [{ blockers: [note("{0} is a link", "logs")] }, "logs is a link"],
    [
      { temporary_password: true },
      "Set an uninstall password of your own first",
    ],
  ]) {
    const { seen } = await opened(changes);
    assert.equal(seen.dialogs.length, 0);
    assert.ok(seen.messages[0].message.includes(part), part);
  }
});

test("code that would be lost needs a tick of its own", async () => {
  const losses = [{ app: "custom_app", unsaved: [note("{0} files", 3)] }];
  const { seen } = await opened({ losses });
  const [first] = seen.dialogs;
  assert.ok(first.fields_dict.lost.options.includes("custom_app</b>: 3 files"));
  first.options.primary_action({ understood: 1 });
  assert.equal(seen.dialogs.length, 1);
  first.options.primary_action({ understood: 1, accept_losses: 1 });
  assert.equal(seen.dialogs.length, 2);
});

async function confirmed(answers, address) {
  const world = await opened({}, answers, address);
  const [first] = world.seen.dialogs;
  first.options.primary_action({ understood: 0 });
  assert.equal(world.seen.dialogs.length, 1);
  first.options.primary_action({ understood: 1 });
  return { ...world, second: world.seen.dialogs[1] };
}
const TYPED = {
  code: "ABCD-EFGH",
  confirmation: PHRASE,
  password: "p",
  database_login: "root",
  database_password: "d",
};

test("nothing starts without the server's name and the server's yes", async () => {
  const { seen, second } = await confirmed({ start: new Error("wrong") });
  await second.options.primary_action({
    ...TYPED,
    confirmation: "DELETE EVERYTHING ON new-server",
  });
  assert.ok(!seen.calls.some(([name]) => name === "start"));
  await second.options.primary_action(TYPED);
  assert.equal(seen.dialogs.length, 2);
  assert.equal(second.hidden, undefined);
  assert.equal(second.values.password, "");
  assert.equal(second.values.database_password, "");
  assert.equal(second.disabled, false);
});

test("the start sends the token and the passwords, and nothing the server could be told to delete", async () => {
  const { seen, second } = await confirmed({ start: STATE });
  await second.options.primary_action(TYPED);
  const [, sent] = seen.calls.find(([name]) => name === "start");
  assert.deepEqual({ ...sent }, { ...TYPED, token: "once", accept_losses: 0 });
  assert.equal(second.hidden, true);
  assert.equal(seen.dialogs.length, 3);
});

test("the dialog says how to get the code", async () => {
  const { second } = await confirmed({});
  assert.ok(
    second.fields_dict.code.description.includes("bench new-reset-code")
  );
});

test("backups outside the bench come with a warning about other servers", () => {
  const { preview_html } = desk().tool;
  assert.ok(
    preview_html(PREVIEW).includes("If another server keeps its backups")
  );
  const without = preview_html({ ...PREVIEW, backups_outside: [] });
  assert.ok(!without.includes("If another server keeps its backups"));
});

test("no password is sent to be rated while it is typed", async () => {
  const { second } = await confirmed({});
  for (const name of ["password", "database_password"]) {
    assert.equal(second.fields_dict[name].fieldtype, "Password");
    assert.equal(second.fields_dict[name].rated, false);
  }
});

test("a page without https warns before a password is typed", async () => {
  const plain = await confirmed({}, "http://erp.example.com");
  assert.ok(plain.second.fields_dict.warning.options.includes("not encrypted"));
  for (const address of [
    "https://erp.example.com",
    "http://erp.localhost:8000",
  ]) {
    const { second } = await confirmed({}, address);
    assert.equal(second.fields_dict.warning, undefined, address);
  }
});

async function followed(answers) {
  const world = desk({ access: { allowed: true, active: STATE }, ...answers });
  await world.refresh();
  world.seen.buttons["Show the Running Deletion"]();
  const [dialog] = world.seen.dialogs;
  return {
    ...world,
    dialog,
    shown: () => dialog.fields_dict.progress.$wrapper.text,
  };
}

test("the progress says beforehand that the page will go and where the report is", async () => {
  const { shown } = await followed({});
  for (const part of [
    "width: 50%",
    "Deleting archived",
    'Site <code dir="ltr">two.localhost</code>',
    STATE.report,
  ]) {
    assert.ok(shown().includes(part), part);
  }
});

test("a file name keeps its direction and is never HTML", () => {
  const { progress_html } = desk().tool;
  const html = progress_html({
    ...STATE,
    deleted: [note("{0}", "/mnt/<b>1 2")],
  });
  assert.ok(
    html.includes('<li><code dir="ltr">/mnt/&#60;b&#62;1 2</code></li>')
  );
});

test("when the site stops answering the page says so once and stops asking", async () => {
  const { seen, dialog, shown } = await followed({ status: new Error("404") });
  for (let look = 1; look < 5; look++) {
    await seen.ask();
    assert.ok(
      shown().includes("Deleting archived"),
      "one missed answer means nothing"
    );
  }
  await seen.ask();
  assert.ok(shown().includes("This site no longer answers"));
  assert.ok(shown().includes(`cat ${STATE.report}`));
  assert.equal(seen.stopped, true);
  assert.equal(dialog.secondary.shown, false);
});

test("a run that ended while the site is still there shows what failed and what is left", async () => {
  const { seen, dialog, shown } = await followed({
    status: {
      ...STATE,
      status: "Partial",
      stage: null,
      failures: [note("The site {0} was not deleted", "one.localhost")],
      remaining: [note("apps/{0}", "custom_app")],
    },
  });
  await seen.ask();
  assert.ok(
    shown().includes(
      'The site <code dir="ltr">one.localhost</code> was not deleted'
    )
  );
  assert.ok(shown().includes("apps/custom_app"));
  assert.equal(seen.stopped, true);
  assert.equal(dialog.secondary.shown, false);
});

test("a run can be stopped only while it is active and not already asked to stop", () => {
  const { can_cancel } = desk().tool;
  assert.equal(can_cancel(STATE), true);
  assert.equal(can_cancel({ ...STATE, cancel_requested: true }), false);
  assert.equal(can_cancel({ ...STATE, status: "Success" }), false);
});

test("stopping asks for the password and keeps the run when it is wrong", async () => {
  const { seen, dialog } = await followed({ cancel: new Error("wrong") });
  dialog.cancel();
  const ask = seen.dialogs[1];
  assert.equal(ask.fields_dict.password.rated, false);
  await ask.options.primary_action({ password: "x" });
  assert.deepEqual(
    { ...seen.calls.at(-1)[1] },
    { run_id: "r1", password: "x" }
  );
  assert.equal(ask.hidden, undefined);
  assert.equal(ask.values.password, "");
});
