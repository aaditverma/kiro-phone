// Checks the 11 Dec batch's phone screens with web/app.js loaded headless (a small DOM stub and a
// fake server; no browser, nothing real is touched): the home's summary, Needs you first with a
// tick and a cross on each waiting command (answered at once, no undo), its countdown, the
// coloured status lines (New reply green, Draft violet), the Drafts filter, a turn's steps folded
// into one line, and screenshots sent with a message (uploaded first, then named in it).
// Run: node tests/home_check.js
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
  getElementById: (id) => byId[id] || (byId[id] = new El(id)),
  createElement: (t) => new El("", t),
  createTextNode: (t) => { const e = new El("", "#text"); e.textContent = t; return e; },
  createDocumentFragment: () => new El("", "#fragment"),
  listeners: {},
  addEventListener(t, fn) { (document.listeners[t] = document.listeners[t] || []).push(fn); },
};
// a finger going down on `el` (what the browser tells the page first): the page's own listeners run
const fingerDown = (el) => (document.listeners.pointerdown || []).forEach((fn) => fn({ target: { closest: (sel) => (el.attrs && "data-pid" in el.attrs ? el : null) } }));
byId.composer = new El("composer"); byId.composer.hidden = true;
const store = { kp_project: "mn" };
const localStorage = { getItem: (k) => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); } };

let CHATS = [
  { id: "w1", title: "Release notes", state: "waiting", waiting: "approve a command", ago: "just now", preview: "x", folderId: null, needs: 1 },
  { id: "k1", title: "Prompt limit", state: "working", activity: "editing server.py", ago: "just now", preview: "x", folderId: null },
  { id: "n1", title: "Sign-in page fixes", state: "idle", newReply: true, ago: "25m ago", preview: "Done. A wrong code now says so.", folderId: "f1" },
  { id: "d1", title: "Phone alerts", state: "idle", draft: "also check the error", draftAt: 200, ago: "40m ago", preview: "Done.", folderId: "f1" },
  { id: "d2", title: "Older draft", state: "idle", draft: "older words", draftAt: 100, ago: "2d ago", preview: "Done.", folderId: null },
  { id: "i1", title: "Install Tailscale", state: "idle", ago: "2d ago", preview: "Pushed to GitHub.", folderId: null },
];
let PENDING = [{ id: "p1", command: "git log --oneline -3", ago: "now", chatId: "w1", chatTitle: "Release notes", project: "mn",
                 projectName: "kiro-phone", left: 102, desc: "Show the last three commits" }];
const posts = [];
const uploads = [];
const promptRefusals = [];   // each entry makes the next /api/prompt fail with that message
let detail = null;
let PROMPT_ON = ["mn"];
const stateNow = () => ({ approvals: true, on: ["mn"], arming: [], pending: PENDING, promptOn: PROMPT_ON, promptable: ["mn"], promptLeft: 20 });
function reply(data, status) { status = status || 200; return Promise.resolve({ ok: status < 400, status, json: () => Promise.resolve(data) }); }
const gets = [];
function fetch(url, opts) {
  if (!opts || opts.method !== "POST") gets.push(url);
  if (opts && opts.method === "POST") {
    if (url.indexOf("/api/upload?") === 0) {
      uploads.push({ url, name: decodeURIComponent(opts.headers["X-File-Name"]), type: opts.headers["Content-Type"], body: opts.body });
      return reply({ ok: true, path: ".kiro-phone-uploads/2026-12-11 154230 " + decodeURIComponent(opts.headers["X-File-Name"]) });
    }
    const body = JSON.parse(opts.body || "{}");
    posts.push({ url, body });
    if (url === "/api/decide") { PENDING = PENDING.filter((p) => p.id !== body.id); return reply({ ok: true }); }
    if (url === "/api/prompt") {
      if (promptRefusals.length) return reply({ error: promptRefusals.shift() }, 400);   // the Mac turns this Send down
      return reply({ ok: true, left: 19 });
    }
    return reply({ ok: true });
  }
  if (url === "/api/projects") return reply({ projects: [{ key: "mn", name: "kiro-phone", chats: 6, working: 1, needs: 1, approvable: true, left: "no expiry", until: null, promptLeftDays: "5 days left" }] });
  if (url.indexOf("/api/chats") === 0) return reply({ chats: CHATS, folders: [{ id: "f1", name: "Fixes" }], foldersAvailable: true,
                                                      project: { key: "mn", approvable: true, left: "no expiry" }, state: stateNow() });
  if (url.indexOf("/api/chat?") === 0) return reply(detail);
  if (url === "/api/state") return reply(stateNow());
  return Promise.reject(new Error("unexpected " + url));
}
let now = 1000000;
const FakeDate = { now: () => now };
const ctx = vm.createContext({
  document, localStorage, fetch, console, Date: Object.assign(function () {}, FakeDate),
  window: { scrollTo() {}, innerHeight: 800, scrollY: 0, location: { reload() {} } },
  setInterval: () => 1, clearInterval() {}, setTimeout, clearTimeout,
});
vm.runInContext(fs.readFileSync(path.join(__dirname, "..", "web", "app.js"), "utf8"), ctx, { filename: "app.js" });

const flush = () => new Promise((r) => setTimeout(r, 30));
const fails = [];
function check(name, ok, info) {
  console.log((ok ? "PASS " : "FAIL ") + name + (ok || info == null ? "" : "  [" + info + "]"));
  if (!ok) fails.push(name);
}
const list = () => byId.list.children;
const heads = () => find(byId.list, "sec-head").map((e) => e.textContent);
const cardOf = (title) => find(byId.list, "card").find((c) => c.children[0] && c.children[0].children[0].textContent === title);
const lineOf = (title) => (cardOf(title) ? find(cardOf(title), "status")[0] : null);
const chipOf = (label) => byId.chips.children.find((c) => c.textContent.indexOf(label) === 0);

(async () => {
  await flush();
  ctx.pollList(); await flush();
  // 1. the home: what needs you comes first
  check("home: the big title is the workspace", byId["hero-name"].textContent === "kiro-phone", byId["hero-name"].textContent);
  check("home: amber line counts the waiting commands", byId["hero-needs"].hidden === false && byId["hero-needs"].textContent === "1 command needs you",
        byId["hero-needs"].textContent);
  check("home: the summary says what else is going on", byId["hero-sum"].textContent === "1 working \u00B7 1 new reply \u00B7 2 drafts", byId["hero-sum"].textContent);
  check("home: Needs you, then New reply, then Working, then folders", JSON.stringify(heads().slice(0, 3)) === JSON.stringify(["Needs you", "New reply", "Working"])
        && find(byId.list, "folder-name").map((e) => e.textContent).join() === "Fixes,No folder", JSON.stringify(heads()));
  const w = find(byId.list, "wcard")[0];
  check("Needs you: one card for the waiting command", find(byId.list, "wcard").length === 1);
  check("its card names the chat and shows the command", w && find(w, "wc-chat")[0].textContent === "Release notes"
        && find(w, "wc-cmd")[0].textContent === "git log --oneline -3");
  const bar = () => find(w, "wc-bar")[0], fill = () => find(w, "wc-bar")[0].children[0];
  check("inside 3 minutes: a bar and no number", find(w, "wc-left")[0].textContent === "" && bar().hidden === false, find(w, "wc-left")[0].textContent);
  check("the bar is as full as the time left (102 of 180 s)", fill().style.width === "56.7%", fill().style.width);
  now += 5000; ctx.tick();
  check("the bar drains as time passes (97 of 180 s)", fill().style.width === "53.9%", fill().style.width);
  now += 70000; ctx.tick();
  check("the last 30 seconds: the bar turns red", bar().className === "wc-bar low", bar().className);
  now -= 75000; ctx.tick();
  check("(back to 102 s) not red", bar().className === "wc-bar", bar().className);
  check("a waiting chat isn't repeated in its folder", !cardOf("Release notes"));
  check("a working chat sits under Working, line in blue words", lineOf("Prompt limit") && lineOf("Prompt limit").className === "status working"
        && lineOf("Prompt limit").textContent === "Editing server.py", lineOf("Prompt limit") && lineOf("Prompt limit").textContent);
  check("New reply: green line with the reply's start", lineOf("Sign-in page fixes").className === "status newreply"
        && lineOf("Sign-in page fixes").textContent === "New reply \u00B7 Done. A wrong code now says so.", lineOf("Sign-in page fixes").textContent);
  check("Draft: violet line with your words", lineOf("Phone alerts").className === "status draft"
        && lineOf("Phone alerts").textContent === "Draft: also check the error", lineOf("Phone alerts").textContent);
  check("an ordinary finished chat: grey line, no tags", lineOf("Install Tailscale").className === "status idle"
        && find(byId.list, "pill").length === 0, lineOf("Install Tailscale").className);
  // Interrupted (Kiro gave up mid-turn): a red group right under Needs you, a red line, and the count first in red
  const ti = ctx.lastData.chats.find((x) => x.id === "i1");
  ti.interrupted = true;
  ctx.renderList(ctx.lastData); await flush();
  // (its line also holds Resume all here, while Prompting is on: see 2c2)
  const headWords = () => heads().map((h) => h.replace(/Resume all$/, ""));
  check("Interrupted: its own red group right under Needs you", JSON.stringify(headWords().slice(0, 3)) === JSON.stringify(["Needs you", "Interrupted", "New reply"])
        && find(byId.list, "sec-head").some((e) => e._text === "Interrupted" && e.className.indexOf("sec-head interrupted") === 0), JSON.stringify(heads()));
  check("...its line is red: Interrupted, then its last words", lineOf("Install Tailscale").className === "status interrupted"
        && lineOf("Install Tailscale").textContent === "Interrupted \u00B7 Pushed to GitHub.", lineOf("Install Tailscale").textContent);
  check("...and the count under the name comes first, in red", byId["hero-sum"].children[0] && byId["hero-sum"].children[0].className === "hs-interrupted"
        && byId["hero-sum"].children[0].textContent === "1 interrupted", byId["hero-sum"].textContent);
  delete ti.interrupted;
  ctx.renderList(ctx.lastData); await flush();
  check("times are short (now, 25m)", find(cardOf("Sign-in page fixes"), "when")[0].textContent === "25m");
  const order = find(byId.list, "sec-head").map((e) => e.textContent), cards = find(byId.list, "card").map((c) => c.children[0].children[0].textContent);
  check("a new reply sits under its own heading, above Working, and not again in its folder", cards.indexOf("Sign-in page fixes") === cards.lastIndexOf("Sign-in page fixes")
        && cards.indexOf("Sign-in page fixes") < cards.indexOf("Prompt limit"), cards.join());
  check("chips: All, Active, Needs you, Drafts", byId.chips.children.map((c) => c.textContent).join("|") === "All|Active 2|Needs you 1|Drafts 2",
        byId.chips.children.map((c) => c.textContent).join("|"));
  check("the Needs you chip is amber while something waits", chipOf("Needs you").className.indexOf("has") >= 0, chipOf("Needs you").className);
  // #37: the chips rise into the header as you scroll, shrinking as they go, and back as you scroll up
  const vars = {};
  const $ = (id) => document.getElementById(id);
  $("chips").style.setProperty = (k, v) => { vars[k] = v; };
  const HERO = 170;   // where the hero ends at the top of the list
  $("hero").getBoundingClientRect = () => ({ bottom: HERO - ctx.window.scrollY });
  $("top").getBoundingClientRect = () => ({ top: 0, bottom: 60 });
  $("chips").getBoundingClientRect = () => ({ left: 0, right: 412, width: 412 });
  $("menu").getBoundingClientRect = () => ({ right: 52 });
  $("hbtn").getBoundingClientRect = () => ({ left: 352 });
  const scrollTo = (y) => { ctx.window.scrollY = y; ctx.updateScrolled(); };
  scrollTo(0);
  check("at the top: the chips at full size, the header plain", vars["--cp"] === "0" && byId.chips.className === "chips" && byId.top.className === "home",
        JSON.stringify(vars) + " " + byId.chips.className + " | " + byId.top.className);
  scrollTo(85);
  check("half way up: they follow the finger (0.5) and turn small", vars["--cp"] === "0.5" && byId.chips.className === "chips small" && byId.top.className === "home",
        JSON.stringify(vars) + " " + byId.chips.className + " | " + byId.top.className);
  check("...the big name fades as it goes", byId.hero.style.opacity === "0.2", byId.hero.style.opacity);
  scrollTo(400);
  check("scrolled past: in the header's row, with a line under it", vars["--cp"] === "1" && byId.top.className === "home chips-up", JSON.stringify(vars) + " | " + byId.top.className);
  check("...between the menu button and the dots", vars["--cl"] === "52px" && vars["--cr"] === "60px", JSON.stringify(vars));
  scrollTo(0);
  check("back at the top: full size again, no line", vars["--cp"] === "0" && byId.chips.className === "chips" && byId.top.className === "home" && byId.hero.style.opacity === "",
        JSON.stringify(vars) + " " + byId.chips.className);
  check("the chips read as before", byId.chips.children.map((c) => c.textContent).join("|") === "All|Active 2|Needs you 1|Drafts 2",
        byId.chips.children.map((c) => c.textContent).join("|"));
  ctx.renderChips([]);
  const counts = byId.chips.children.slice(1).map((c) => (c.children[0] || {}).className);
  check("a count of 0 is marked, so the small chips can hide it", counts.join("|") === "chip-n zero|chip-n zero|chip-n zero", JSON.stringify(counts));
  ctx.renderList(ctx.lastData); await flush();

  // 2. the tick answers that one command at once
  find(w, "wc-allow")[0].onclick({ stopPropagation() {} }); await flush();
  const d = posts.filter((p) => p.url === "/api/decide").pop() || {};
  check("the tick allows that one command", d.body && d.body.id === "p1" && d.body.decision === "allow", JSON.stringify(d));
  check("no undo note: the command just goes", !byId.toast || byId.toast.hidden !== false || byId["toast-msg"].textContent.indexOf("Undo") < 0);
  check("its card leaves the list", find(byId.list, "wcard").length === 0);
  PENDING = [{ id: "p2", command: "rm -rf build", ago: "now", chatId: "w1", chatTitle: "Release notes", project: "mn", projectName: "kiro-phone", left: 60 }];
  ctx.pollState(); ctx.pollList(); await flush();
  find(byId.list, "wcard")[0] && find(find(byId.list, "wcard")[0], "wc-reject")[0].onclick({ stopPropagation() {} }); await flush();
  const d2 = posts.filter((p) => p.url === "/api/decide").pop() || {};
  check("the cross rejects it", d2.body && d2.body.id === "p2" && d2.body.decision === "deny", JSON.stringify(d2));

  // 2b. a tap answers the command whose tick the finger went down on, even if the list is rebuilt
  // under the finger and a different command's tick is now where it was (the first one answered
  // on the laptop, or timed out, in between). Without this the tap allowed the next command.
  PENDING = [{ id: "pA", command: "echo first", ago: "now", chatId: "w1", chatTitle: "Release notes", project: "mn", projectName: "kiro-phone", left: 100 },
             { id: "pB", command: "echo second", ago: "now", chatId: "w1", chatTitle: "Release notes", project: "mn", projectName: "kiro-phone", left: 100 }];
  ctx.pollState(); ctx.pollList(); await flush();
  let cardsNow = find(byId.list, "wcard");
  const tickA = find(cardsNow[0], "wc-allow")[0];
  check("two waiting commands, two ticks", cardsNow.length === 2 && find(cardsNow[0], "wc-cmd")[0].textContent === "echo first", cardsNow.length);
  const decides = () => posts.filter((p) => p.url === "/api/decide").length;
  const d0 = decides();
  fingerDown(tickA);                                        // the finger goes down on the first command's tick
  PENDING = PENDING.filter((p) => p.id !== "pA");           // ...the first command is answered elsewhere
  ctx.pollState(); ctx.pollList(); await flush();
  cardsNow = find(byId.list, "wcard");
  const tickNow = find(cardsNow[0], "wc-allow")[0];         // the tick now under the finger belongs to the second command
  check("after the rebuild the spot holds the second command's tick", cardsNow.length === 1 && find(cardsNow[0], "wc-cmd")[0].textContent === "echo second");
  tickNow.onclick({ stopPropagation() {} }); await flush(); // the finger comes up
  check("the tap does NOT answer the second command", decides() === d0, JSON.stringify(posts.filter((p) => p.url === "/api/decide").slice(d0)));
  check("...and the second command is still waiting", PENDING.length === 1 && find(byId.list, "wcard").length === 1);
  await new Promise((r) => setTimeout(r, 10));              // the press was used up by that click
  fingerDown(tickNow);                                      // a proper press on the second command's tick
  find(byId.list, "wcard")[0] && find(find(byId.list, "wcard")[0], "wc-allow")[0].onclick({ stopPropagation() {} }); await flush();
  const last = posts.filter((p) => p.url === "/api/decide").pop() || {};
  check("a press and a tap on the same command's tick still answer it", decides() === d0 + 1 && last.body && last.body.id === "pB" && last.body.decision === "allow", JSON.stringify(last));
  // a rebuild of the SAME command under the finger (the ordinary 4-second refresh) must not lose the tap
  PENDING = [{ id: "pC", command: "echo third", ago: "now", chatId: "w1", chatTitle: "Release notes", project: "mn", projectName: "kiro-phone", left: 90 }];
  ctx.pollState(); ctx.pollList(); await flush();
  const tickC1 = find(find(byId.list, "wcard")[0], "wc-allow")[0];
  fingerDown(tickC1);
  ctx.pollList(); await flush();                            // rebuilt, same command
  const tickC2 = find(find(byId.list, "wcard")[0], "wc-allow")[0];
  check("(the refresh did build a new tick)", tickC2 !== tickC1);
  const d1 = decides();
  tickC2.onclick({ stopPropagation() {} }); await flush();
  check("a refresh of the same command under the finger doesn't lose the tap", decides() === d1 + 1 && (posts.filter((p) => p.url === "/api/decide").pop() || {}).body.id === "pC");
  await new Promise((r) => setTimeout(r, 10));

  // 2c. Approve all, on the Needs you line: only while 2 or more commands wait, styled as the Needs you chip;
  // one tap allows the commands shown when the finger went down, and one that arrives meanwhile keeps waiting.
  // Like the ticks, a press that began on a tick never lands on it, and one that began on it never lands on a tick.
  const P = (id, command) => ({ id, command, ago: "now", chatId: "w1", chatTitle: "Release notes", project: "mn", projectName: "kiro-phone", left: 120 });
  const needsHead = () => find(byId.list, "sec-head").find((e) => e.className.indexOf("sec-head needs") === 0);
  const allBtn = () => (needsHead() ? find(needsHead(), "sec-all")[0] || null : null);
  const press = (el) => { fingerDown(el); if (el.listeners && el.listeners.pointerdown) el.listeners.pointerdown({}); };
  const tapAll = async (el) => { el.onclick({ stopPropagation() {} }); await flush(); await new Promise((r) => setTimeout(r, 10)); };
  PENDING = [P("pE", "echo e")];
  ctx.pollState(); ctx.pollList(); await flush();
  check("one command waiting: no Approve all", !!needsHead() && !allBtn(), needsHead() && needsHead().textContent);
  PENDING = [P("pE", "echo e"), P("pF", "echo f")];
  ctx.pollState(); ctx.pollList(); await flush();
  const ab = allBtn();
  check("two waiting: \"Approve all\" on the Needs you line", !!ab && ab.textContent === "Approve all"
        && needsHead().className === "sec-head needs has-all", needsHead() && needsHead().className + " | " + needsHead().textContent);
  check("...styled as the Needs you chip (the same classes)", !!ab && ab.className === "chip needs has sec-all"
        && chipOf("Needs you").className.indexOf("chip needs has") === 0, ab && ab.className);
  const e0 = decides();
  press(find(find(byId.list, "wcard")[0], "wc-allow")[0]);   // the finger goes down on a tick...
  await tapAll(ab);                                           // ...and the click lands on Approve all
  check("a press that began on a tick doesn't approve them all", decides() === e0, JSON.stringify(posts.filter((p) => p.url === "/api/decide").slice(e0)));
  press(ab);                                                  // the finger goes down on Approve all...
  find(find(byId.list, "wcard")[0], "wc-allow")[0].onclick({ stopPropagation() {} }); await flush();
  await new Promise((r) => setTimeout(r, 10));
  check("...and one that began on Approve all doesn't land on a tick", decides() === e0);
  press(allBtn());                                            // a proper tap; a third command arrives before the finger lifts
  PENDING = PENDING.concat([P("pG", "echo g")]);
  ctx.pollState(); ctx.pollList(); await flush();
  await tapAll(allBtn());                                     // the click lands on the rebuilt button
  const allowed = posts.filter((p) => p.url === "/api/decide").slice(e0);
  check("one tap allows the two commands it showed", allowed.length === 2 && allowed.every((p) => p.body.decision === "allow")
        && allowed.map((p) => p.body.id).sort().join() === "pE,pF", JSON.stringify(allowed.map((p) => p.body)));
  check("...not the one that arrived meanwhile: it keeps waiting, on its own", PENDING.length === 1 && PENDING[0].id === "pG"
        && find(byId.list, "wcard").length === 1 && !allBtn(), JSON.stringify(PENDING.map((p) => p.id)));
  PENDING = [];
  ctx.pollState(); ctx.pollList(); await flush();

  // 2c2. Resume all (21 Dec), Approve all's counterpart on the Interrupted line: while one or more chats
  // are interrupted and Prompting is on here. One tap sends "resume" into each chat it showed, one after
  // another; one that runs again meanwhile is left alone, and one the Mac turns down is named at the end.
  const cutHead = () => find(byId.list, "sec-head").find((e) => e.className.indexOf("sec-head interrupted") === 0);
  const resumeBtn = () => (cutHead() ? find(cutHead(), "int-all")[0] || null : null);
  const resumes = () => posts.filter((p) => p.url === "/api/prompt" && p.body.text === "resume");
  const setCut = (ids) => CHATS.forEach((c) => { if (ids.includes(c.id)) { c.interrupted = true; c.state = "idle"; } else delete c.interrupted; });
  setCut(["i1"]);
  ctx.pollState(); ctx.pollList(); await flush();
  const rb1 = resumeBtn();
  check("one chat interrupted: \"Resume all\" on the Interrupted line", !!rb1 && rb1.textContent === "Resume all"
        && cutHead().className === "sec-head interrupted has-all" && rb1.getAttribute("aria-label") === "Resume all 1 chat",
        cutHead() && cutHead().className + " | " + cutHead().textContent);
  check("...in the Interrupted line's red, the Approve all shape (its own class, no amber chip)", !!rb1 && rb1.className === "chip sec-all int-all", rb1 && rb1.className);
  PROMPT_ON = [];
  ctx.pollState(); ctx.pollList(); await flush();
  check("Prompting off here: no Resume all (the line stays)", !!cutHead() && !resumeBtn(), cutHead() && cutHead().textContent);
  PROMPT_ON = ["mn"];
  setCut(["i1", "d2", "n1"]);
  ctx.pollState(); ctx.pollList(); await flush();
  check("three interrupted: it says so to a screen reader", !!resumeBtn() && resumeBtn().getAttribute("aria-label") === "Resume all 3 chats",
        resumeBtn() && resumeBtn().getAttribute("aria-label"));
  const r0 = resumes().length;
  const elsewhere = new El("", "button"); elsewhere.setAttribute("data-pid", "somewhere-else");
  fingerDown(elsewhere);                                        // the finger went down on another button...
  resumeBtn().onclick({ stopPropagation() {} }); await flush(); // ...and the click lands on Resume all
  await new Promise((r) => setTimeout(r, 10));
  check("a press that began elsewhere doesn't resume them", resumes().length === r0, JSON.stringify(resumes().slice(r0).map((p) => p.body)));
  press(resumeBtn());                                           // a proper press on Resume all...
  CHATS.find((c) => c.id === "d2").state = "working";           // ...and one of them runs again (from the laptop) before the finger lifts
  ctx.pollList(); await flush();
  promptRefusals.push("Kiro is working. Send unlocks when it's done.");   // the Mac turns the first one down
  resumeBtn().onclick({ stopPropagation() {} });
  const during = resumeBtn();
  check("while it sends: \"Resuming 1 of 3\", and it can't be tapped again", !!during && during.textContent === "Resuming 1 of 3" && during.disabled === true,
        during && during.textContent + " | " + during.disabled);
  await flush(); await flush();
  const sent = resumes().slice(r0);
  check("it sent \"resume\" to the chats it showed, in order, skipping the one running again", sent.map((p) => p.body.chatId).join() === "n1,i1",
        JSON.stringify(sent.map((p) => p.body)));
  check("...one turned down doesn't stop the rest, and the note names it and why",
        byId["toast-msg"].textContent === "\u201CSign-in page fixes\u201D didn't resume: Kiro is working. Send unlocks when it's done.", byId["toast-msg"].textContent);
  check("...then the button is back to \"Resume all\"", !!resumeBtn() && resumeBtn().textContent === "Resume all" && !resumeBtn().disabled,
        resumeBtn() && resumeBtn().textContent);
  promptRefusals.push("Couldn't reach Kiro on the Mac. Is this chat open in a Kiro window?", "Couldn't reach Kiro on the Mac. Is this chat open in a Kiro window?");
  CHATS.find((c) => c.id === "d2").state = "idle";
  setCut(["i1", "n1"]);
  ctx.pollList(); await flush();
  await new Promise((r) => setTimeout(r, 10));
  press(resumeBtn());
  resumeBtn().onclick({ stopPropagation() {} }); await flush(); await flush();
  check("two turned down for the same reason: one note with the count and the reason",
        byId["toast-msg"].textContent === "2 chats didn't resume: Couldn't reach Kiro on the Mac. Is this chat open in a Kiro window?", byId["toast-msg"].textContent);
  setCut([]);
  ctx.pollList(); await flush();
  await new Promise((r) => setTimeout(r, 10));
  check("nothing interrupted: no line and no Resume all", !cutHead() && !resumeBtn());

  // 2d. Pin Session, Archive Session and Archive Folder (21 Dec), on the phone only
  const mark = (id, f) => Object.assign(CHATS.find((x) => x.id === id), f);
  mark("i1", { pinned: true });                                       // idle: in Pinned
  mark("k1", { pinned: true });                                       // working: stays in Working, with its pin
  mark("d2", { archived: true });                                     // on its own
  mark("d1", { archived: true, archivedFolder: "mn|f1" });            // with its folder, Fixes
  CHATS.push({ id: "x1", title: "Kept in Fixes", state: "idle", ago: "1d ago", preview: "ok", folderId: "f1" });   // stays in its folder
  ctx.pollList(); await flush();
  const tops = () => { const k = byId.list.children; return k.length === 1 && k[0].tagName === "#fragment" ? k[0].children : k; };
  const top = tops();
  const at = (pred) => top.findIndex(pred);
  const isHead = (t) => (e) => (e.className || "").indexOf("sec-head") === 0 && e.textContent === t;
  const pinIx = at(isHead("Pinned1")), workIx = at(isHead("Working")), folderIx = at((e) => e.className === "folder");
  check("Pinned: its own group with its count, after Working and above the folders", pinIx > workIx && workIx >= 0 && pinIx < folderIx,
        JSON.stringify(heads()) + " " + [workIx, pinIx, folderIx]);
  check("...the pinned idle chat sits there, with a pin", !!top[pinIx + 1] && top[pinIx + 1].children[0].children[0].textContent === "Install Tailscale"
        && find(top[pinIx + 1], "pin-mark").length === 1);
  check("...a pinned chat that's working stays in Working, with its pin", !!cardOf("Prompt limit") && find(cardOf("Prompt limit"), "pin-mark").length === 1);
  const arch = top[top.length - 1];
  check("Archived: last, shut, with its count", !!arch && arch.className === "folder archived" && arch.children[0].textContent === "Archived2"
        && arch.children[1].style.display === "none", arch && arch.className + " " + (arch.children[0] || {}).textContent);
  const inFolder = (name) => { const w = top.find((e) => e.className === "folder" && e.children[0].textContent.indexOf(name) === 0); return w ? find(w, "title").map((t) => t.textContent) : []; };
  check("...archived chats leave their folders", inFolder("No folder").indexOf("Older draft") < 0 && inFolder("Fixes").indexOf("Phone alerts") < 0,
        JSON.stringify([inFolder("No folder"), inFolder("Fixes")]));
  const archBody = arch && arch.children[1] ? arch.children[1].children : [];
  check("...inside: the one archived on its own, then Fixes, archived as a folder, with its chat",
        archBody.map((e) => e.className === "arch-folder" ? "[" + e.textContent + "]" : e.children[0].children[0].textContent).join("|") === "Older draft|[Fixes1]|Phone alerts"
        && archBody[0].className.indexOf("dim") >= 0, archBody.map((e) => e.className + ":" + e.textContent).join(" | "));
  if (arch && arch.children[0].onclick) {
    arch.children[0].onclick();
    check("...a tap opens it", arch.children[1].style.display === "", arch.children[1].style.display);
    arch.children[0].onclick();
  }
  // the hold sheet
  const actsNow = () => (byId["move-acts"].children || []).map((e) => e.textContent);
  const tapAct = async (label) => { const b = (byId["move-acts"].children || []).find((e) => e.textContent === label); if (b) { b.onclick(); await flush(); } };
  const lastPost = (u) => posts.filter((p) => p.url === u).pop() || { body: {} };
  cardOf("Install Tailscale").oncontextmenu({ preventDefault() {} });
  check("hold a pinned chat: its name, then Unpin Session, Archive Session, Move to folder", byId["move-title"].textContent === "Install Tailscale"
        && JSON.stringify(actsNow()) === JSON.stringify(["Unpin Session", "Archive Session", "Move to folder"]), JSON.stringify(actsNow()));
  await tapAct("Unpin Session");
  check("...Unpin Session tells the Mac", lastPost("/api/pin").body.chatId === "i1" && lastPost("/api/pin").body.on === false, JSON.stringify(lastPost("/api/pin")));
  cardOf("Sign-in page fixes").oncontextmenu({ preventDefault() {} });
  check("hold another: Pin Session, Archive Session", JSON.stringify(actsNow().slice(0, 2)) === JSON.stringify(["Pin Session", "Archive Session"]), JSON.stringify(actsNow()));
  await tapAct("Archive Session");
  check("...Archive Session tells the Mac, and offers Undo", lastPost("/api/archive").body.chatId === "n1" && lastPost("/api/archive").body.on === true
        && byId["toast-msg"].textContent === "Archived", JSON.stringify(lastPost("/api/archive")));
  ctx.pollList(); await flush();
  const archNow = tops()[tops().length - 1];
  const oldCard = find(archNow, "card").find((c) => c.children[0].children[0].textContent === "Older draft");
  if (oldCard) oldCard.oncontextmenu({ preventDefault() {} });
  check("hold an archived chat: Pin Session, Unarchive Session", JSON.stringify(actsNow().slice(0, 2)) === JSON.stringify(["Pin Session", "Unarchive Session"]), JSON.stringify(actsNow()));
  await tapAct("Unarchive Session");
  check("...Unarchive Session tells the Mac", lastPost("/api/archive").body.chatId === "d2" && lastPost("/api/archive").body.on === false, JSON.stringify(lastPost("/api/archive")));
  // folders
  mark("d1", { archived: false, archivedFolder: null });
  ctx.pollList(); await flush();
  const fixes = tops().find((e) => e.className === "folder" && e.children[0].textContent.indexOf("Fixes") === 0);
  fixes.children[0].oncontextmenu({ preventDefault() {} });
  check("hold a folder's name: Archive Folder", byId["move-title"].textContent === "Fixes"
        && JSON.stringify(actsNow()) === JSON.stringify(["Archive Folder", "Its chats go to Archived, on the phone only."]), byId["move-title"].textContent + " " + JSON.stringify(actsNow()));
  fixes.children[0].onclick();
  check("...the click that ends the hold doesn't fold it", fixes.children[1].style.display !== "none");
  await tapAct("Archive Folder");
  check("...Archive Folder tells the Mac which folder", lastPost("/api/archive").body.folderId === "f1" && lastPost("/api/archive").body.project === "mn"
        && lastPost("/api/archive").body.on === true, JSON.stringify(lastPost("/api/archive")));
  mark("d1", { archived: true, archivedFolder: "mn|f1" });
  ctx.pollList(); await flush();
  const archF = (tops()[tops().length - 1].children[1] || { children: [] }).children.find((e) => e.className === "arch-folder");
  if (archF) archF.onclick();
  check("tap an archived folder in Archived: Unarchive Folder", byId["move-title"].textContent === "Fixes" && JSON.stringify(actsNow()) === JSON.stringify(["Unarchive Folder"]), JSON.stringify(actsNow()));
  await tapAct("Unarchive Folder");
  check("...Unarchive Folder tells the Mac", lastPost("/api/archive").body.folderId === "f1" && lastPost("/api/archive").body.on === false, JSON.stringify(lastPost("/api/archive")));
  // an archived chat whose command waits still shows in Needs you
  mark("w1", { archived: true });
  PENDING = [{ id: "pZ", command: "echo z", ago: "now", chatId: "w1", chatTitle: "Release notes", project: "mn", projectName: "kiro-phone", left: 120 }];
  ctx.pollState(); ctx.pollList(); await flush();
  check("an archived chat with a command waiting: still in Needs you", find(byId.list, "wcard").length === 1 && heads()[0].indexOf("Needs you") === 0, JSON.stringify(heads()));
  PENDING = [];
  CHATS = CHATS.filter((x) => x.id !== "x1");
  CHATS.forEach((x) => { delete x.pinned; delete x.archived; delete x.archivedFolder; });
  ctx.closeMove();
  ctx.pollState(); ctx.pollList(); await flush();
  // extra time (the away timer): more than 3 minutes left shows the number; the bar starts at 3 minutes
  PENDING = [{ id: "pD", command: "echo away", ago: "now", chatId: "w1", chatTitle: "Release notes", project: "mn", projectName: "kiro-phone", left: 600 }];
  ctx.pollState(); ctx.pollList(); await flush();
  const wd = find(byId.list, "wcard")[0];
  check("extra time: the number shows, no bar", find(wd, "wc-left")[0].textContent === "10:00" && find(wd, "wc-bar")[0].hidden === true, find(wd, "wc-left")[0].textContent);
  now += 425000; ctx.tick();                                // 175 s left
  check("at 3 minutes the number goes and the bar takes over", find(wd, "wc-left")[0].textContent === "" && find(wd, "wc-bar")[0].hidden === false
        && find(wd, "wc-bar")[0].children[0].style.width === "97.2%", find(wd, "wc-bar")[0].children[0].style.width);
  now -= 425000;
  PENDING = [];
  ctx.pollState(); ctx.pollList(); await flush();

  // 3. the Drafts filter: chats with a draft, newest draft first, violet when chosen
  chipOf("Drafts").onclick(); await flush();
  check("Drafts: only the chats with a draft, newest first", find(byId.list, "card").map((c) => c.children[0].children[0].textContent).join() === "Phone alerts,Older draft",
        find(byId.list, "card").map((c) => c.children[0].children[0].textContent).join());
  // pictures waiting to go, with no words: the chat still counts as a draft
  ctx.attachmentsBy["i1"] = [{ name: "a.png", size: 1, url: null }];
  ctx.renderList(ctx.lastData); await flush();
  check("a chat with only pictures waiting counts as a draft", find(byId.list, "card").some((c) => c.children[0].children[0].textContent === "Install Tailscale"),
        find(byId.list, "card").map((c) => c.children[0].children[0].textContent).join());
  delete ctx.attachmentsBy["i1"];
  ctx.renderList(ctx.lastData); await flush();
  check("Drafts chip is selected (violet in the CSS)", chipOf("Drafts").className.indexOf("drafts") >= 0 && chipOf("Drafts").className.indexOf("sel") >= 0,
        chipOf("Drafts").className);
  chipOf("All").onclick(); await flush();

  // 4. a chat: steps folded into one line, approvals in view, pictures in a sent message
  detail = { id: "k1", title: "Prompt limit", state: "working", ago: "now", project: "mn", projectName: "kiro-phone", draft: "",
    send: { show: "box", can: true }, timeline: [
      { id: "t1", who: "you", text: "raise the limit\n\nAttached from my phone (in this workspace; open them with your file reader):\n- .kiro-phone-uploads/2026-12-11 154230 Screenshot 1.png", ago: "3m ago", phone: true },
      { id: "t2", who: "act", text: "reading server.py", ago: "3m ago" },
      { id: "t3", who: "act", text: "editing server.py", ago: "2m ago" },
      { id: "t4", who: "kiro", text: "Raised it.", ago: "1m ago" },
      { id: "t5", who: "act", text: "asked to approve a command", ago: "1m ago" },
      { id: "t6", who: "act", text: "running the tests", ago: "now" },
    ] };
  ctx.openDetail("k1"); await flush();
  const tl = byId.timeline.children;
  const steps = find(byId.timeline, "steps");
  check("two steps fold into one line", steps.length === 2 && steps[0].textContent === "Ran 2 steps", steps.map((s) => s.textContent).join(" | "));
  check("the live one shows the newest step", steps[1].className.indexOf("live") >= 0 && steps[1].textContent === "Running the tests \u00B7 1 step so far",
        steps[1].textContent);
  check("an approval stays in view", find(byId.timeline, "wait").length === 1 && find(byId.timeline, "wait")[0].textContent === "Asked to approve a command");
  steps[0].onclick(); await flush();
  check("tapping the line opens its steps", find(byId.timeline, "steps-list").length === 1
        && find(find(byId.timeline, "steps-list")[0], "act").map((e) => e.textContent).join() === "Reading server.py,Editing server.py");
  check("a sent picture shows as a file chip, not the path", find(byId.timeline, "mfile").map((e) => e.textContent).join() === "Screenshot 1.png",
        find(byId.timeline, "mfile").map((e) => e.textContent).join());
  check("the message text keeps only your words", find(tl[0], "md")[0].textContent.indexOf("Attached") < 0);
  check("the chat header says what it's doing, in blue", byId.sub.className === "sub working" && byId.sub.textContent === "Running the tests"
        || byId.sub.textContent === "Working", byId.sub.className + " " + byId.sub.textContent);
  // 4b. a page in the background doesn't ask for its chat (the Mac would count that as seeing its reply)
  const chatAsks = () => gets.filter((u) => u.indexOf("/api/chat?") === 0).length;
  const a0 = chatAsks();
  ctx.pollDetail(); await flush();
  check("in front: each poll asks the Mac for the chat", chatAsks() === a0 + 1, chatAsks() - a0);
  document.hidden = true;
  ctx.pollDetail(); ctx.pollDetail(); await flush();
  check("in the background: no asks, so its New reply stays new", chatAsks() === a0 + 1, chatAsks() - a0);
  document.hidden = false;
  (document.listeners.visibilitychange || []).forEach((fn) => fn({})); await flush();
  check("back in front: it asks at once", chatAsks() === a0 + 2, chatAsks() - a0);

  // 5. screenshots: picked, shown above the box, uploaded first, then named in the message
  const png = { name: "Screenshot 1.png", type: "image/png", size: 412000 };
  const zip = { name: "logs.zip", type: "application/zip", size: 1000 };   // PDFs can go since 17 Dec: box_check.js
  byId["attach-input"].files = [png, zip];
  byId["attach-input"].fire("change"); await flush();
  check("a kind that can't be sent is turned away", byId["toast-msg"].textContent === "Only pictures, PDFs, Word and text files.", byId["toast-msg"].textContent);
  check("the screenshot sits above the box", byId["attach-chips"].hidden === false && find(byId["attach-chips"], "achip-name")[0].textContent === "Screenshot 1.png"
        && find(byId["attach-chips"], "achip-size")[0].textContent === "402 KB", byId["attach-chips"].hidden);
  check("Send works with just a picture", byId["compose-send"].disabled === false);
  byId["compose-text"].value = "why the old error?"; byId["compose-text"].fire("input");
  byId["compose-send"].onclick(); await flush(); await flush();
  check("the picture goes up first, to this chat", uploads.length === 1 && uploads[0].url === "/api/upload?chat=k1" && uploads[0].name === "Screenshot 1.png"
        && uploads[0].type === "image/png", JSON.stringify(uploads.map((u) => u.url)));
  const p = posts.filter((x) => x.url === "/api/prompt").pop() || {};
  check("then the message names it", p.body && p.body.text === "why the old error?" && JSON.stringify(p.body.files) === JSON.stringify([".kiro-phone-uploads/2026-12-11 154230 Screenshot 1.png"]),
        JSON.stringify(p.body));
  check("sent: the chips clear", byId["attach-chips"].hidden === true && find(byId["attach-chips"], "achip").length === 0);

  // 5b. a Send the Mac turns down after the picture went up: sending again doesn't upload it again
  ctx.pollDetail(); await flush();
  promptRefusals.push("Couldn't reach Kiro on the Mac. Is this chat open in a Kiro window?");
  byId["attach-input"].files = [png];
  byId["attach-input"].fire("change"); await flush();
  byId["compose-text"].value = "second try"; byId["compose-text"].fire("input");
  const up0 = uploads.length;
  byId["compose-send"].onclick(); await flush(); await flush();
  check("a Send the Mac turns down has uploaded the picture once", uploads.length === up0 + 1, String(uploads.length - up0));
  check("...the picture and the words stay for another try", find(byId["attach-chips"], "achip").length === 1 && byId["compose-text"].value === "second try");
  ctx.pollDetail(); await flush();
  byId["compose-send"].onclick(); await flush(); await flush();
  check("sending again doesn't upload the picture a second time", uploads.length === up0 + 1, String(uploads.length - up0));
  const p5b = posts.filter((x) => x.url === "/api/prompt").pop() || {};
  check("...and the message names the one already on the Mac", p5b.body && p5b.body.text === "second try"
        && JSON.stringify(p5b.body.files) === JSON.stringify([".kiro-phone-uploads/2026-12-11 154230 Screenshot 1.png"]), JSON.stringify(p5b.body));
  check("...and then the chips clear", find(byId["attach-chips"], "achip").length === 0);
  // the Mac says the picture is gone: the next Send puts it up again
  ctx.pollDetail(); await flush();
  promptRefusals.push("A picture went missing on the Mac. Attach it again.");
  byId["attach-input"].files = [png];
  byId["attach-input"].fire("change"); await flush();
  byId["compose-text"].value = "third try"; byId["compose-text"].fire("input");
  const up1 = uploads.length;
  byId["compose-send"].onclick(); await flush(); await flush();
  ctx.pollDetail(); await flush();
  byId["compose-send"].onclick(); await flush(); await flush();
  check("when the Mac says a picture is gone, the next Send uploads it again", uploads.length === up1 + 2, String(uploads.length - up1));
  ctx.pollDetail(); await flush();

  byId["attach-input"].files = [png, png, png, png];
  byId["attach-input"].fire("change"); await flush();
  check("three pictures at most", find(byId["attach-chips"], "achip").length === 3 && (function () { globalThis.__picks = 0; byId["attach-input"].click = function () { globalThis.__picks++; }; ctx.openPicker(); return globalThis.__picks === 0; })());
  find(byId["attach-chips"], "achip-x")[0].onclick(); await flush();
  check("✕ removes one", find(byId["attach-chips"], "achip").length === 2 && (function () { ctx.openPicker(); return globalThis.__picks === 1; })());

  console.log(fails.length ? "\n" + fails.length + " FAILED" : "\nALL PASSED");
  process.exit(fails.length ? 1 : 0);
})();
