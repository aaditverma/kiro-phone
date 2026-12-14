// Checks sending pictures when the connection is shaky (12 Dec), with web/app.js loaded headless (a
// small DOM stub and a fake server; no browser, nothing real is touched): a picture is copied into
// the page as soon as it's attached and that copy is what goes up; an upload whose connection drops
// is tried once more by itself; if that drops too, the toast says "Couldn't reach the Mac. Try again."
// and the words and the picture stay; the Mac turning a picture down is not retried; a picture the
// phone can't read comes off with a note.
// Run: node tests/upload_check.js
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
    this.className = ""; this._text = ""; this.hidden = false; this.disabled = false; this.value = "";
    this.style = {}; this.attrs = {}; this.children = []; this.onclick = null; this.title = ""; this.listeners = {};
  }
  set textContent(v) { this._text = String(v); this.children = []; }
  get textContent() { return this._text + this.children.map((c) => c.textContent).join(""); }
  set innerHTML(v) { this._text = ""; this.children = []; }
  get innerHTML() { return ""; }
  setAttribute(k, v) { this.attrs[k] = String(v); }
  getAttribute(k) { return this.attrs[k]; }
  appendChild(c) { this.children.push(c); return c; }
  addEventListener(t, fn) { this.listeners[t] = fn; }
  fire(t) { if (this.listeners[t]) this.listeners[t]({}); }
}
const all = (e, out) => { out = out || []; out.push(e); (e.children || []).forEach((c) => all(c, out)); return out; };
const find = (root, cls) => all(root).filter((e) => (" " + e.className + " ").indexOf(" " + cls + " ") >= 0);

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
byId.composer = new El("composer"); byId.composer.hidden = true;
const store = { kp_project: "mn" };
const localStorage = { getItem: (k) => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); } };

const CHAT = { id: "c1", title: "Login dropdown", state: "idle", ago: "3d ago", project: "mn", projectName: "main",
               timeline: [{ id: "m1", who: "kiro", text: "Done.", ago: "3d ago" }], send: { show: "box", can: true } };
const attempts = [];      // every upload request the page made
const prompts = [];
let uploadPlan = [];      // what each next upload does: "drop" (connection lost), "refuse" (the Mac says no), or "ok"
function reply(data, status) { status = status || 200; return Promise.resolve({ ok: status < 400, status, json: () => Promise.resolve(data) }); }
function fetch(url, opts) {
  if (opts && opts.method === "POST") {
    if (url.indexOf("/api/upload?") === 0) {
      attempts.push({ url, body: opts.body });
      const what = uploadPlan.shift() || "ok";
      if (what === "drop") return Promise.reject(new TypeError("Failed to fetch"));
      if (what === "refuse") return reply({ error: "Only screenshots and photos (PNG, JPG or WebP) can be sent for now." }, 400);
      return reply({ ok: true, path: ".kiro-phone-uploads/2026-12-12 104652 " + decodeURIComponent(opts.headers["X-File-Name"]) });
    }
    const body = JSON.parse(opts.body || "{}");
    if (url === "/api/prompt") { prompts.push(body); return reply({ ok: true, left: 19 }); }
    return reply({ ok: true });
  }
  if (url === "/api/projects") return reply({ projects: [{ key: "mn", name: "main", chats: 1, working: 0, needs: 0, approvable: true, left: "no expiry", on: true }] });
  if (url.indexOf("/api/chats") === 0) return reply({ chats: [], folders: [], project: { key: "mn", approvable: true }, state: stateNow() });
  if (url === "/api/state") return reply(stateNow());
  if (url.indexOf("/api/chat?") === 0) return reply(CHAT);
  return Promise.reject(new Error("unexpected " + url));
}
const stateNow = () => ({ approvals: true, on: ["mn"], arming: [], pending: [], promptOn: ["mn"], promptable: ["mn"], promptLeft: 20 });

const ctx = vm.createContext({
  document, localStorage, fetch, console, Blob,
  window: { scrollTo() {}, innerHeight: 800, scrollY: 0, location: { pathname: "/", search: "", reload() {} },
            URL: { createObjectURL: () => "blob:thumb", revokeObjectURL() {} } },
  setInterval: () => 1, clearInterval() {}, setTimeout, clearTimeout,
});
vm.runInContext(fs.readFileSync(path.join(__dirname, "..", "web", "app.js"), "utf8"), ctx, { filename: "app.js" });
ctx.UPLOAD_RETRY_MS = 5;   // the page waits 1.5 s before trying again; no need to here

let fails = 0;
function check(name, ok, detail) {
  console.log((ok ? "ok    " : "FAIL  ") + name + (!ok && detail !== undefined ? "  -> " + JSON.stringify(detail).slice(0, 300) : ""));
  if (!ok) fails++;
}
const flush = () => new Promise((r) => setTimeout(r, 40));
const picture = (name, readable) => ({
  name, type: "image/jpeg", size: 244683,
  arrayBuffer: () => (readable === false ? Promise.reject(new Error("NotReadableError")) : Promise.resolve(new Uint8Array([255, 216, 255, 224]).buffer)),
});
function attach(f) { byId["attach-input"].files = [f]; byId["attach-input"].fire("change"); }
function type(s) { byId["compose-text"].value = s; byId["compose-text"].fire("input"); }
const chips = () => find(byId["attach-chips"], "achip").length;
const toast = () => (byId.toast && byId.toast.hidden === false ? byId["toast-msg"].textContent : "");

(async () => {
  await flush();
  ctx.openDetail("c1");
  await flush();

  // 1. the connection drops once: tried again by itself, and the copy is what goes up
  attach(picture("1000115944.jpg"));
  await flush();
  type("can the login dropdown be styled?");
  uploadPlan = ["drop", "ok"];
  byId["compose-send"].onclick();
  await flush(); await flush();
  check("a dropped upload is tried once more by itself", attempts.length === 2, attempts.length);
  check("what goes up is the copy made when it was attached (a Blob), not the file again",
        attempts.every((a) => a.body instanceof Blob && a.body.type === "image/jpeg" && a.body.size === 4), attempts.map((a) => a.body && a.body.size));
  check("then the message goes, naming the picture", prompts.length === 1 && prompts[0].text === "can the login dropdown be styled?"
        && JSON.stringify(prompts[0].files) === JSON.stringify([".kiro-phone-uploads/2026-12-12 104652 1000115944.jpg"]), prompts[0]);
  check("no toast when it worked", toast() === "", toast());

  // 2. it drops twice: plain words, and nothing is lost
  await flush();
  ctx.pollDetail(); await flush();
  attach(picture("1000115944.jpg"));
  await flush();
  type("second message");
  const a0 = attempts.length, p0 = prompts.length;
  uploadPlan = ["drop", "drop"];
  byId["compose-send"].onclick();
  await flush(); await flush();
  check("two drops: two tries, then it stops", attempts.length === a0 + 2 && prompts.length === p0, [attempts.length - a0, prompts.length - p0]);
  check("the toast says it in plain words, not \"Failed to fetch\"", toast() === "Couldn't reach the Mac. Try again.", toast());
  check("the words and the picture stay for another try", byId["compose-text"].value === "second message" && chips() === 1,
        [byId["compose-text"].value, chips()]);

  // 3. the Mac turns the picture down: not tried again, its own words show
  ctx.pollDetail(); await flush();
  const a1 = attempts.length;
  uploadPlan = ["refuse"];
  byId["compose-send"].onclick();
  await flush(); await flush();
  check("the Mac saying no is not retried", attempts.length === a1 + 1, attempts.length - a1);
  check("...and its reason shows", toast().indexOf("PNG, JPG or WebP") >= 0, toast());

  // 4. a picture the phone can't read even when attached comes off with a note
  ctx.clearAttachments();
  attach(picture("broken.jpg", false));
  await flush();
  check("a picture that can't be read comes off", chips() === 0, chips());
  check("...with a short note", toast() === "Couldn't read that picture. Attach it again.", toast());

  console.log(fails ? "FAILED: " + fails : "PASS");
  process.exit(fails ? 1 : 0);
})().catch((e) => { console.log("FAIL  crashed: " + (e && e.stack || e)); process.exit(1); });
