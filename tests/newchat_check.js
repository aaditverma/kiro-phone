// Checks a new chat from the phone (FEATURES #6, 23 Dec), with web/app.js loaded headless (a small DOM stub and a
// fake server; no browser, nothing real is touched): the round new-chat button on the home list (shown, greyed with
// its reason, hidden), the empty New chat screen, the / list and pictures for its workspace, Send starting it and
// opening the new chat, and the Mac refusing.
// Run: node tests/newchat_check.js
"use strict";
const fs = require("fs");
const path = require("path");
const vm = require("vm");

class El {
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
  fire(t, ev) { if (this.listeners[t]) this.listeners[t](ev || {}); }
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
byId.composer = new El("composer"); byId.composer.hidden = true;
const store = { kp_project: "mn" };
const localStorage = { getItem: (k) => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); } };
let newChat = { show: false };   // what the fake Mac says about this workspace's new-chat button
let newChatPost = { status: 200, body: { ok: true, chatId: "c9", left: 99 } };
let c9Ready = false;             // the Mac shows the new chat only a moment after it starts
const newChatPosts = [], uploads = [], skillCalls = [], chatAsks = [];
const LIST = [{ id: "c1", title: "Login dropdown", state: "idle", ago: "3d ago", project: "mn", projectName: "main" }];
function reply(data, status) { status = status || 200; return Promise.resolve({ ok: status < 400, status, json: () => Promise.resolve(data) }); }
const stateNow = () => ({ approvals: true, on: ["mn"], arming: [], pending: [], promptOn: ["mn"], promptable: ["mn"], promptLeft: 20 });
function detail(id, title) {
  return { id, title, state: "working", ago: "now", project: "mn", projectName: "main", send: { show: "box", can: false },
           timeline: [{ id: "u1", who: "you", phone: true, text: "plan a dark mode for the home screen", ago: "now" }], draft: "", canStop: false };
}
function fetch(url, opts) {
  if (opts && opts.method === "POST") {
    if (url.indexOf("/api/upload?") === 0) {
      uploads.push({ url, name: decodeURIComponent(opts.headers["X-File-Name"]) });
      return reply({ ok: true, path: ".kiro-phone-uploads/2026-12-23 101500 " + decodeURIComponent(opts.headers["X-File-Name"]) });
    }
    const body = JSON.parse(opts.body || "{}");
    if (url === "/api/newchat") { newChatPosts.push(body); return reply(newChatPost.body, newChatPost.status); }
    return reply({ ok: true });
  }
  if (url === "/api/projects") return reply({ projects: [{ key: "mn", name: "main", chats: 1, working: 0, needs: 0, approvable: true, left: "no expiry", on: true }] });
  if (url.indexOf("/api/chats") === 0) return reply({ chats: LIST, folders: [], project: { key: "mn", approvable: true }, state: stateNow(), newChat });
  if (url === "/api/state") return reply(stateNow());
  if (url.indexOf("/api/skills?") === 0) { skillCalls.push(url); return reply({ skills: ["brainstorming", "code-cleanup"] }); }
  if (url.indexOf("/api/chat?") === 0) {
    const id = decodeURIComponent(url.split("id=")[1]);
    chatAsks.push(id);
    if (id === "c9") return c9Ready ? reply(detail("c9", "Dark mode plan")) : reply({ error: "not found" }, 404);
    return reply(detail(id, "chat " + id));
  }
  return Promise.reject(new Error("unexpected " + url));
}
const win = { scrollTo() {}, innerHeight: 800, scrollY: 0, location: { pathname: "/", search: "", reload() {} },
              URL: { createObjectURL: () => "blob:thumb", revokeObjectURL() {} } };
const ctx = vm.createContext({
  document, localStorage, fetch, console, Blob, TextDecoder, window: win, navigator: { language: "en-IN", vibrate() { return true; } },
  setInterval: () => 1, clearInterval() {}, setTimeout, clearTimeout,
});
vm.runInContext(fs.readFileSync(path.join(__dirname, "..", "web", "app.js"), "utf8"), ctx, { filename: "app.js" });

let fails = 0;
function check(name, ok, detailInfo) {
  console.log((ok ? "ok    " : "FAIL  ") + name + (!ok && detailInfo !== undefined ? "  -> " + JSON.stringify(detailInfo).slice(0, 300) : ""));
  if (!ok) fails++;
}
const flush = () => new Promise((r) => setTimeout(r, 40));
function type(s) { byId["compose-text"].value = s; byId["compose-text"].fire("input"); }
const toast = () => (byId.toast && byId.toast.hidden === false ? byId["toast-msg"].textContent : "");
const b = () => byId["compose-send"];
const jpg = (name) => ({ name, type: "image/jpeg", size: 5000, arrayBuffer: () => Promise.resolve(new Uint8Array([255, 216, 255]).buffer) });
(async () => {
  await flush();
  // 1. the round button on the home list
  newChat = { show: true, can: true, left: 3, daily: 3 };
  ctx.pollList(); await flush();
  check("Prompting on and a Kiro window ready: the round new-chat button shows", byId.newchat.hidden === false
        && byId.newchat.className === "newchat" && byId.newchat.getAttribute("aria-label") === "New chat", byId.newchat.className);
  check("...and the list leaves room for it", byId.list.className.indexOf("has-new") >= 0, byId.list.className);
  newChat = { show: false };
  ctx.pollList(); await flush();
  check("Prompting off: no button", byId.newchat.hidden === true && byId.list.className.indexOf("has-new") < 0);
  newChat = { show: true, can: false, left: 0, daily: 3, note: "3 new chats today. More tomorrow." };
  ctx.pollList(); await flush();
  check("none left today: the button greys", byId.newchat.hidden === false && byId.newchat.className === "newchat off");
  byId.newchat.onclick(); await flush();
  check("...a tap says why and stays on the list", toast() === "3 new chats today. More tomorrow." && ctx.openId === null, toast());

  // 2. the New chat screen
  newChat = { show: true, can: true, left: 3, daily: 3 };
  ctx.pollList(); await flush();
  byId.newchat.onclick(); await flush();
  check("a tap opens an empty New chat", ctx.openId === "new" && byId.heading.textContent === "New chat"
        && byId.timeline.children.length === 0, [ctx.openId, byId.heading.textContent]);
  check("...in this workspace, with what's left today", byId.sub.textContent === "main \u00B7 3 of 3 left today", byId.sub.textContent);
  check("...the message box ready, the round button gone", byId.composer.hidden === false && byId["compose-box"].hidden === false
        && byId.newchat.hidden === true);
  check("...and it asks the Mac for no chat (there isn't one yet)", chatAsks.length === 0, chatAsks);
  type("/"); await flush();
  check("/ lists this workspace's skills", skillCalls[0] === "/api/skills?project=mn" && byId["skill-pop"].hidden === false, skillCalls);

  // 3. Send starts it, then the new chat opens
  type("plan a dark mode for the home screen");
  b().onclick(); await flush(); await flush();
  const p = newChatPosts[newChatPosts.length - 1] || {};
  check("Send starts it: the workspace and the words go to the Mac", p.project === "mn" && p.text === "plan a dark mode for the home screen", p);
  check("...then the new chat opens, its box empty", ctx.openId === "c9" && byId["compose-text"].value === "", [ctx.openId, byId["compose-text"].value]);
  c9Ready = true;
  ctx.pollDetail(); await flush();
  check("...and shows as soon as the Mac has it", byId.heading.textContent === "Dark mode plan", byId.heading.textContent);

  // 4. the Mac couldn't start it
  ctx.closeDetail(); await flush();
  check("back on the list, the button is there again", byId.newchat.hidden === false);
  byId.newchat.onclick(); await flush();
  type("another one");
  newChatPost = { status: 400, body: { error: "Couldn't start a chat on the Mac. Try again." } };
  b().onclick(); await flush(); await flush();
  check("the Mac couldn't start it: its reason shows", toast() === "Couldn't start a chat on the Mac. Try again.", toast());
  check("...the words stay, still a new chat", byId["compose-text"].value === "another one" && ctx.openId === "new", ctx.openId);

  // 5. a picture with the first message goes to the workspace
  newChatPost = { status: 200, body: { ok: true, chatId: "c10", left: 98 } };
  byId["attach-input"].files = [jpg("shot.jpg")]; byId["attach-input"].fire("change"); await flush();
  b().onclick(); await flush(); await flush();
  check("a picture goes up to this workspace", uploads.length === 1 && uploads[0].url === "/api/upload?project=mn", uploads);
  const p2 = newChatPosts[newChatPosts.length - 1] || {};
  check("...and the new chat's message names it", JSON.stringify(p2.files) === JSON.stringify([".kiro-phone-uploads/2026-12-23 101500 shot.jpg"])
        && p2.text === "another one", p2);
  check("...then that chat opens", ctx.openId === "c10", ctx.openId);

  console.log(fails ? "FAILED: " + fails : "PASS");
  process.exit(fails ? 1 : 0);
})().catch((e) => { console.log("FAIL  crashed: " + (e && e.stack || e)); process.exit(1); });
