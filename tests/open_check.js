// Checks the link a phone alert opens (/?open=<chat id>) with web/app.js loaded
// headless (a small DOM stub and a fake server; no browser, nothing real is
// touched): it switches to that chat's workspace, opens the chat, raises the
// approval sheet for its waiting command, and drops ?open= from the address.
// Run: node tests/open_check.js
"use strict";
const fs = require("fs");
const path = require("path");
const vm = require("vm");

class El {
  // the browser's classList, on top of className (the page's restore and stop code use it)
  get classList() {
    const self = this, list = () => String(self.className || "").split(/\s+/).filter(Boolean);
    return {
      add(...cs) { const s = list(); cs.forEach((c) => { if (!s.includes(c)) s.push(c); }); self.className = s.join(" "); },
      remove(...cs) { self.className = list().filter((x) => !cs.includes(x)).join(" "); },
      contains(c) { return list().includes(c); },
      toggle(c, on) { const has = list().includes(c); const want = on === undefined ? !has : !!on; if (want !== has) { if (want) this.add(c); else this.remove(c); } return want; },
    };
  }
  constructor(id, tag) {
    this.id = id || ""; this.tagName = tag || "div";
    this.className = ""; this._text = ""; this.hidden = false; this.disabled = false;
    this.style = {}; this.attrs = {}; this.children = []; this.onclick = null; this.title = "";
  }
  set textContent(v) { this._text = String(v); this.children = []; }
  get textContent() { return this._text; }
  set innerHTML(v) { this._text = ""; this.children = []; }
  get innerHTML() { return ""; }
  setAttribute(k, v) { this.attrs[k] = String(v); }
  getAttribute(k) { return this.attrs[k]; }
  appendChild(c) { this.children.push(c); return c; }
  addEventListener() {}
}

const byId = {};
const document = {
  hidden: false,
  body: { scrollHeight: 0 },
  getElementById: (id) => byId[id] || (byId[id] = new El(id)),
  createElement: (t) => new El("", t),
  createTextNode: (t) => { const e = new El("", "#text"); e.textContent = t; return e; },
  createDocumentFragment: () => new El("", "#fragment"),
  addEventListener() {},
};
const store = { kp_project: "other" };   // the phone was last on another workspace
const localStorage = { getItem: (k) => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); } };
const CHAT = "sess_00000001-0000-4000-8000-000000000001";
const replaced = [];

const stateNow = () => ({ approvals: true, on: ["main"], arming: [],
  pending: [{ id: "p1", command: "npm run build", ago: "now", chatId: CHAT, chatTitle: "Batch build", project: "main" }] });
const reply = (data) => Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve(data) });
function fetch(url, opts) {
  if (opts && opts.method === "POST") return reply({});
  if (url === "/api/projects") return reply({ projects: [
    { key: "other", name: "other", chats: 1, working: 0, needs: 0, approvable: false, left: null, until: null },
    { key: "main", name: "main-project", chats: 1, working: 0, needs: 1, approvable: true, left: "no expiry", until: null }] });
  if (url.indexOf("/api/chats") === 0) return reply({ chats: [], folders: [], project: { key: "other", approvable: false, left: null }, state: stateNow() });
  if (url.indexOf("/api/chat?id=") === 0) return reply({ id: CHAT, title: "Batch build", state: "working", waiting: null,
    activity: null, ago: "now", timeline: [], project: "main", projectName: "main-project" });
  if (url === "/api/state") return reply(stateNow());
  return Promise.reject(new Error("unexpected " + url));
}
const ctx = vm.createContext({
  document, localStorage, fetch, console, URLSearchParams,
  window: { scrollTo() {}, innerHeight: 800, scrollY: 0,
            location: { search: "?open=" + CHAT, pathname: "/", reload() {} },
            history: { replaceState(a, b, u) { replaced.push(u); } } },
  setInterval: () => 1, clearInterval() {}, setTimeout,
});
vm.runInContext(fs.readFileSync(path.join(__dirname, "..", "web", "app.js"), "utf8"), ctx, { filename: "app.js" });

const fails = [];
function check(name, ok, info) {
  console.log((ok ? "PASS " : "FAIL ") + name + (ok || info == null ? "" : "  [" + info + "]"));
  if (!ok) fails.push(name);
}
const flush = () => new Promise((r) => setTimeout(r, 40));

(async () => {
  await flush();
  await flush();
  check("the address loses ?open=", replaced.length === 1 && replaced[0] === "/", JSON.stringify(replaced));
  check("switches to the chat's workspace", store.kp_project === "main", store.kp_project);
  check("opens the chat", byId.detail.hidden === false && byId.list.hidden === true,
        "detail " + byId.detail.hidden + " list " + byId.list.hidden);
  check("shows the chat's title", byId.heading.textContent === "Batch build", byId.heading.textContent);
  check("the approval sheet rises for its waiting command", byId.sheet.className.indexOf("open") >= 0, byId.sheet.className);
  check("the sheet shows the command", byId["sheet-cmd"].textContent === "npm run build", byId["sheet-cmd"].textContent);
  console.log(fails.length ? "\n" + fails.length + " FAILED" : "\nALL PASSED");
  process.exit(fails.length ? 1 : 0);
})();
