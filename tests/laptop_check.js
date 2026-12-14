// Checks "Sent to laptop" on the phone screens with web/app.js loaded headless (a small DOM stub and
// a fake server; no browser, nothing real is touched): its own rose "On the laptop" section after
// Needs you, the card's line, the counts (Active yes, Needs you no), the summary under the name, the
// chat view's line and row (rose while waiting, grey once answered), and the note when an open
// chat's command runs out of time on the phone.
// Run: node tests/laptop_check.js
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
    this.style = {}; this.attrs = {}; this.children = []; this.onclick = null; this.title = ""; this.value = "";
  }
  set textContent(v) { this._text = String(v); this.children = []; }
  get textContent() { return this._text + this.children.map((c) => c.textContent).join(""); }
  set innerHTML(v) { this._text = ""; this.children = []; }
  get innerHTML() { return ""; }
  setAttribute(k, v) { this.attrs[k] = String(v); }
  getAttribute(k) { return this.attrs[k]; }
  appendChild(c) { if (c && c.tagName === "#fragment") { c.children.forEach((x) => this.children.push(x)); c.children = []; } else this.children.push(c); return c; }
  addEventListener() {}
}

const byId = {};
const document = {
  hidden: false,
  body: { scrollHeight: 0, className: "" },
  documentElement: { style: { setProperty() {} } },
  getElementById: (id) => byId[id] || (byId[id] = new El(id)),
  createElement: (t) => new El("", t),
  createTextNode: (t) => { const e = new El("", "#text"); e.textContent = t; return e; },
  createDocumentFragment: () => new El("", "#fragment"),
  addEventListener() {},
};
const store = { kp_project: "mn", kp_filter: "all" };
const localStorage = { getItem: (k) => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); } };

const server = { on: new Set(["mn"]), pending: [] };
const chats = [
  { id: "c1", title: "Tidy the settings page", state: "laptop", waiting: "Sent to laptop", activity: null, preview: "", ago: "3m ago", folderId: null, needs: 0 },
  { id: "c2", title: "Fix the tab order", state: "working", waiting: null, activity: "editing app.js", preview: "", ago: "now", folderId: null, needs: 0 },
  { id: "c3", title: "Remove Stale Text", state: "idle", waiting: null, activity: null, preview: "done", ago: "2d ago", folderId: null, needs: 0 },
  { id: "c4", title: "Set up API 8", state: "waiting", waiting: "approve a command", activity: null, preview: "", ago: "now", folderId: null, needs: 1 },
];
const details = {
  c1: { id: "c1", title: "Tidy the settings page", state: "laptop", ago: "3m ago", project: "mn", projectName: "main",
        timeline: [{ id: "1", who: "you", text: "run the tests", ago: "8m ago" },
                   { id: "2", who: "laptop", text: "npm test -- settings", note: "No answer from the phone in 3 minutes. Approve it at the Mac.", ago: "3m ago" }] },
  c3: { id: "c3", title: "Remove Stale Text", state: "idle", ago: "2d ago", project: "mn", projectName: "main",
        timeline: [{ id: "1", who: "laptop", text: "git push", note: "No answer from the phone in 3 minutes. Approve it at the Mac.", done: "answered at the Mac", ago: "2d ago" }] },
  c4: { id: "c4", title: "Set up API 8", state: "waiting", ago: "now", project: "mn", projectName: "main", timeline: [] },
};
const PROJECTS = [{ key: "mn", name: "main", chats: 4, working: 1, needs: 1, approvable: true, left: "no expiry", until: null }];
const stateNow = () => ({ approvals: server.on.size > 0, on: Array.from(server.on), arming: [], pending: server.pending,
                          promptOn: [], promptable: [] });
function reply(data, status) {
  status = status || 200;
  return Promise.resolve({ ok: status < 400, status, json: () => Promise.resolve(data) });
}
function fetch(url, opts) {
  if (opts && opts.method === "POST") return reply({});
  if (url === "/api/projects") return reply({ projects: PROJECTS.map((p) => Object.assign({}, p, { on: server.on.has(p.key) })) });
  if (url.indexOf("/api/chats") === 0) return reply({ chats, folders: [], project: { key: "mn", approvable: true, left: "no expiry" }, state: stateNow() });
  if (url.indexOf("/api/chat?") === 0) return reply(details[decodeURIComponent(url.split("id=")[1])] || { id: "x", timeline: [] });
  if (url === "/api/state") return reply(stateNow());
  return reply({});
}

const ctx = vm.createContext({
  document, localStorage, fetch, console,
  window: { scrollTo() {}, innerHeight: 800, scrollY: 0, location: { reload() {}, search: "" } },
  setInterval: () => 1, clearInterval() {}, setTimeout, clearTimeout,
});
server.pending = [{ id: "p4", command: "npm run build", chatId: "c4", chatTitle: "Set up API 8", project: "mn", left: 170, ago: "now" }];
vm.runInContext(fs.readFileSync(path.join(__dirname, "..", "web", "app.js"), "utf8"), ctx, { filename: "app.js" });

const flush = () => new Promise((r) => setTimeout(r, 40));
const fails = [];
function check(name, ok, info) {
  console.log((ok ? "PASS " : "FAIL ") + name + (ok || info == null ? "" : "  [" + info + "]"));
  if (!ok) fails.push(name);
}
function all(node, out) { out = out || []; (node.children || []).forEach((c) => { out.push(c); all(c, out); }); return out; }
const find = (root, cls) => all(root).filter((e) => (" " + e.className + " ").indexOf(" " + cls + " ") >= 0);

(async () => {
  await flush();
  ctx.pollList();
  await flush();
  const heads = find(byId.list, "sec-head").map((h) => h.textContent);
  check("home: an On the laptop section", heads.indexOf("On the laptop") >= 0, heads.join(" / "));
  check("right after Needs you, before Working", heads.indexOf("Needs you") === 0 && heads.indexOf("On the laptop") === 1
        && heads.indexOf("Working") > 1, heads.join(" / "));
  check("its heading is rose", find(byId.list, "sec-head").some((h) => h.textContent === "On the laptop" && /\blaptop\b/.test(h.className)));
  const lap = find(byId.list, "laptop").filter((e) => /\bcard\b/.test(e.className));
  check("the card has the laptop look", lap.length === 1, lap.length);
  const line = lap.length ? find(lap[0], "status")[0] : null;
  check("its line: Sent to laptop · approve it at the Mac", !!line && /\blaptop\b/.test(line.className)
        && line.textContent === "Sent to laptop \u00B7 approve it at the Mac", line && line.textContent);
  const chipText = byId.chips.children.map((c) => c.textContent);
  check("Needs you counts only what the phone can answer", chipText.indexOf("Needs you 1") >= 0, chipText.join(", "));
  check("Active counts it (it's mid-turn)", chipText.indexOf("Active 3") >= 0, chipText.join(", "));
  check("the summary under the name starts with it, in rose", byId["hero-sum"].textContent.indexOf("1 on the laptop") === 0
        && find(byId["hero-sum"], "hs-laptop").length === 1, byId["hero-sum"].textContent);

  // the Active filter lists it after what needs you
  vm.runInContext('filter = "active"; renderList(lastData);', ctx);
  const order = find(byId.list, "card").map((c) => c.children[0].children[0].textContent);
  check("Active filter: after waiting, before working", order[0] === "Set up API 8" && order[1] === "Tidy the settings page", order.join(" / "));
  vm.runInContext('filter = "all"; renderList(lastData);', ctx);

  // inside the chat
  ctx.openDetail("c1");
  await flush();
  check("chat: the line under the title", /\blaptop\b/.test(byId.sub.className) && byId.sub.textContent === "Sent to laptop \u00B7 approve it at the Mac",
        byId.sub.className + " / " + byId.sub.textContent);
  const row = find(byId.timeline, "laptop").filter((e) => /\bmsg\b/.test(e.className))[0];
  check("chat: a rose row for it", !!row && !/\bdone\b/.test(row.className), row && row.className);
  check("the row shows the command and the note", !!row && find(row, "ml-cmd")[0].textContent === "npm test -- settings"
        && /Approve it at the Mac/.test(find(row, "ml-note")[0].textContent));
  ctx.openDetail("c3");
  await flush();
  const done = find(byId.timeline, "laptop").filter((e) => /\bmsg\b/.test(e.className))[0];
  check("answered: the row turns grey and says so", !!done && /\bdone\b/.test(done.className)
        && find(done, "ml-title")[0].textContent === "Sent to laptop \u00B7 answered at the Mac" && find(done, "ml-note").length === 0,
        done && done.className);

  // the note when the open chat's command runs out of time on the phone
  ctx.openDetail("c4");
  await flush();
  document.getElementById("toast"); document.getElementById("toast-msg");   // the stub makes them on first ask
  byId.toast.hidden = true;
  server.pending = [{ id: "p4", command: "npm run build", chatId: "c4", chatTitle: "Set up API 8", project: "mn", left: 2, ago: "3m ago" }];
  ctx.pollState(); await flush();
  server.pending = [];
  ctx.pollState(); await flush();
  check("time ran out: Sent to laptop. Approve it at the Mac.", byId.toast.hidden === false
        && byId["toast-msg"].textContent === "Sent to laptop. Approve it at the Mac." && /\blaptop\b/.test(byId.toast.className),
        byId.toast.hidden + " " + byId["toast-msg"].textContent);
  byId.toast.hidden = true;
  server.pending = [{ id: "p5", command: "ls", chatId: "c4", chatTitle: "Set up API 8", project: "mn", left: 120, ago: "now" }];
  ctx.pollState(); await flush();
  server.pending = [];
  ctx.pollState(); await flush();
  check("gone with time left (answered elsewhere): no note", byId.toast.hidden === true, byId["toast-msg"].textContent);
  server.pending = [{ id: "p6", command: "ls", chatId: "c4", chatTitle: "Set up API 8", project: "mn", left: 120, ago: "now" }];
  ctx.pollState(); await flush();
  server.on.delete("mn"); server.pending = [];
  ctx.pollState(); await flush();
  check("approvals went off while it waited: the note shows", byId.toast.hidden === false
        && byId["toast-msg"].textContent === "Sent to laptop. Approve it at the Mac.");

  console.log(fails.length ? "\n" + fails.length + " FAILED" : "\nALL PASSED");
  process.exit(fails.length ? 1 : 0);
})();
