// Kiro's ghost in the app's small moments (23 Dec), headless: ghost.js's poses (static, hidden from
// screen readers, nothing loaded from outside), the same body on the sign-in page and the key screen,
// and app.js with it: the empty screens (and Boo! on a tap), the Mac out of reach after 6 s (not for a
// refusal), "Found it.", today's prompts used up, Resume all done, a chat archived, the send lift-off,
// and the hidden fly-by. Without ghost.js, every moment goes on without him. Run: node tests/ghost_check.js
"use strict";
const fs = require("fs");
const path = require("path");
const vm = require("vm");
const WEB = path.join(__dirname, "..", "web");
const read = (f) => fs.readFileSync(path.join(WEB, f), "utf8");
const fails = [];
function check(name, ok, info) {
  console.log((ok ? "PASS " : "FAIL ") + name + (ok || info === undefined ? "" : "  [" + info + "]"));
  if (!ok) fails.push(name);
}

// ---- 1. the poses ----
const G = vm.runInNewContext(read("ghost.js") + ";KPGhost");
check("ghost.js has every pose the app uses", ["tea", "read", "draft", "wave", "boo", "search", "found", "tired", "thumbs", "box", "fly"]
  .every((p) => G.poses.includes(p)), G.poses.join());
G.poses.forEach((p) => {
  const s = G.svg(p);
  check("pose " + p + ": an svg hidden from screen readers, drawing nothing from outside",
    /^<svg class="ghost g-[a-z]+" viewBox="[\d. ]+" aria-hidden="true" focusable="false">/.test(s) && s.endsWith("</svg>")
    && !/href|url\(|<script|<image|\son[a-z]+=|javascript:/i.test(s), s.slice(0, 80));
});
check("an unknown pose draws nothing", G.svg("nope") === "");
check("the sign-in page has the same ghost (its copy of the body)", read("signin.html").includes(G.PATH) && /<svg class="ghost g-box signin-ghost"/.test(read("signin.html")));
check("...and so does the key screen", read("locked.html").includes(G.PATH));

// ---- 2. the CSS: loops stay in step, and reduced motion holds him still ----
const css = read("app.css");
const block = css.slice(css.indexOf("/* ---- Kiro's ghost in the app's small moments"));
const loops = [...block.matchAll(/animation:\s*[\w-]+\s+([\d.]+)(m?s)[^;]*infinite/g)].map((m) => parseFloat(m[1]) * (m[2] === "ms" ? 1 : 1000));
check("every endless loop divides 12 s, so a rebuilt list never makes him jump", loops.length >= 8 && loops.every((ms) => 12000 % ms === 0), loops.join());
// animations off (html.calm: Settings' Animations, or the phone's reduce-motion setting): he holds still
check("animations off: no animation on him, the pill, the fly-by, the lift-off",
  /html\.calm \.gart svg, html\.calm \.gart svg \*, html\.calm \.booing, html\.calm \.fly-by, html\.calm \.lost \{ animation: none !important; \}/.test(block)
  && /html\.calm \.lift \{ display: none; \}/.test(block));
check("the page loads ghost.js before app.js", /<script src="\/ghost\.js"><\/script>\s*<script src="\/app\.js"><\/script>/.test(read("index.html")));

// ---- 3. app.js with him ----
class El {
  get classList() {
    const self = this, list = () => String(self.className || "").split(/\s+/).filter(Boolean);
    return { add(...c) { const s = list(); c.forEach((x) => { if (!s.includes(x)) s.push(x); }); self.className = s.join(" "); },
             remove(...c) { self.className = list().filter((x) => !c.includes(x)).join(" "); },
             contains(c) { return list().includes(c); }, toggle() {} };
  }
  constructor(id, tag) {
    this.id = id || ""; this.tagName = tag || "div"; this.className = ""; this._text = ""; this._html = ""; this.hidden = false;
    this.disabled = false; this.value = ""; this.style = { setProperty: (k, v) => { this.style[k] = v; } }; this.attrs = {};
    this.children = []; this.listeners = {}; this.parentNode = null;
  }
  set textContent(v) { this._text = String(v); this.children = []; }
  get textContent() { return this._text + this.children.map((c) => c.textContent).join(""); }
  set innerHTML(v) { this._html = String(v); this._text = ""; this.children = []; }
  get innerHTML() { return this._html; }
  setAttribute(k, v) { this.attrs[k] = String(v); }
  getAttribute(k) { return this.attrs[k]; }
  appendChild(c) { this.children.push(c); c.parentNode = this; return c; }
  removeChild(c) { this.children = this.children.filter((x) => x !== c); c.parentNode = null; return c; }
  addEventListener(t, fn) { (this.listeners[t] = this.listeners[t] || []).push(fn); }
  click() { (this.listeners.click || []).forEach((fn) => fn({})); if (this.onclick) this.onclick({}); }
  focus() {} blur() {} select() {}
}
const all = (e, out) => { out = out || []; out.push(e); (e.children || []).forEach((c) => all(c, out)); return out; };
const find = (root, cls) => all(root).filter((e) => (" " + e.className + " ").includes(" " + cls + " "));

function boot(opts) {
  opts = opts || {};
  const byId = {};
  const document = {
    hidden: false, listeners: {}, body: new El("body"), documentElement: new El("html"),
    getElementById: (id) => byId[id] || (byId[id] = new El(id)),
    createElement: (t) => new El("", t), createTextNode: (t) => { const e = new El("", "#text"); e.textContent = t; return e; },
    createDocumentFragment: () => new El("", "#fragment"), querySelector: () => null, querySelectorAll: () => [],
    addEventListener(t, fn) { (document.listeners[t] = document.listeners[t] || []).push(fn); },
  };
  byId.composer = new El("composer"); byId.composer.hidden = true;
  const net = { mode: "ok", chats: opts.chats || [], posts: [], detail: null };
  const reply = (data, status) => Promise.resolve({ ok: (status || 200) < 400, status: status || 200, json: () => Promise.resolve(data) });
  const state = () => ({ approvals: true, on: ["mn"], arming: [], pending: [], promptOn: ["mn"], promptable: ["mn"], promptLeft: 5 });
  function fetch(url, o) {
    if (net.mode === "offline") return Promise.reject(new TypeError("Failed to fetch"));
    if (net.mode !== "ok") return reply({ error: "x" }, net.mode);
    if (o && o.method === "POST") {
      const body = JSON.parse(o.body || "{}"); net.posts.push({ url, body });
      if (url === "/api/prompt" && net.refuse) return reply({ error: net.refuse }, 400);
      return reply({ ok: true, left: 4 });
    }
    if (url === "/api/projects") return reply({ projects: [{ key: "mn", name: "kiro-phone", chats: 1, working: 0, needs: 0, approvable: true, left: "no expiry" }] });
    if (url.indexOf("/api/chats") === 0) return reply({ chats: net.chats, folders: [], foldersAvailable: false, project: { key: "mn", approvable: true, left: "no expiry" }, state: state() });
    if (url.indexOf("/api/chat?") === 0) return reply(net.detail);
    if (url === "/api/state") return reply(state());
    return reply({});
  }
  let now = 5000000;
  const RealDate = Date;
  const FakeDate = function (...a) { return a.length ? new RealDate(...a) : new RealDate(now); };
  FakeDate.now = () => now;
  const store = { kp_project: "mn" };
  const ctx = vm.createContext({
    document, fetch, console, Date: FakeDate, setTimeout, clearTimeout, setInterval: () => 1, clearInterval() {}, Promise, JSON, Math,
    localStorage: { getItem: (k) => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); } },
    window: { scrollTo() {}, innerHeight: 800, scrollY: 0, location: { reload() {} },
              matchMedia: (q) => ({ matches: !!opts.calm && /reduce/.test(q) }) },
  });
  if (!opts.noGhost) vm.runInContext(read("ghost.js"), ctx, { filename: "ghost.js" });
  vm.runInContext(read("app.js"), ctx, { filename: "app.js" });
  return { ctx, byId, net, document, tick: (ms) => { now += ms; }, find };
}
const flush = (ms) => new Promise((r) => setTimeout(r, ms || 30));

(async () => {
  // empty screens
  let A = boot();
  await flush();
  A.ctx.pollList(); await flush();
  const emptyOf = () => find(A.byId.list, "empty")[0];
  const ghostIn = (e) => (e ? find(e, "empty-ghost")[0] : null);
  check("no chats: the ghost waves, over the words", ghostIn(emptyOf()) && /g-wave/.test(ghostIn(emptyOf()).innerHTML)
    && find(emptyOf(), "empty-msg")[0].textContent === "No chats for this project yet.", emptyOf() && emptyOf().textContent);
  check("...hidden from screen readers, so they hear only the words", ghostIn(emptyOf()).getAttribute("aria-hidden") === "true");
  check("...and his loops start where the clock says (--t), so a rebuild doesn't restart them", /^-\d+ms$/.test(ghostIn(emptyOf()).style["--t"]), ghostIn(emptyOf()).style["--t"]);
  A.net.chats = [{ id: "c1", title: "Table header fix", state: "idle", ago: "2h ago", preview: "Done.", folderId: null }];
  A.ctx.pollList(); await flush();
  const pose = (f) => { A.ctx.filter = f; A.ctx.renderList(A.ctx.lastData); const g = ghostIn(emptyOf()); return g ? g.innerHTML.match(/g-([a-z]+)/)[1] + " | " + find(emptyOf(), "empty-msg")[0].textContent : "none"; };
  check("Needs you, empty: a cup of tea", pose("needs") === "tea | Nothing needs you right now.", pose("needs"));
  check("Active, empty: reading a book", pose("active") === "read | Nothing is working or waiting right now.", pose("active"));
  check("Drafts, empty: a blank sheet and a pencil", pose("drafts") === "draft | No drafts right now.", pose("drafts"));
  A.ctx.filter = "needs"; A.ctx.renderList(A.ctx.lastData);
  const g = ghostIn(emptyOf());
  g.click();
  check("a tap on him: Boo!", /g-boo/.test(g.innerHTML) && /booing/.test(g.innerHTML), g.innerHTML.slice(0, 50));
  g.click();
  check("...a second tap meanwhile does nothing more", g.booing === true);
  await flush(760);
  check("...then back to his tea", /g-tea/.test(g.innerHTML) && !g.booing, g.innerHTML.slice(0, 50));

  // the Mac out of reach
  const lost = () => A.byId.lost;
  A.net.mode = 403; A.ctx.pollState(); await flush(); A.tick(9000); A.ctx.pollState(); await flush();
  check("a refusal (403) isn't the Mac being away: no pill", !lost() || lost().hidden !== false);
  A.net.mode = "offline"; A.ctx.pollState(); await flush();
  check("unreachable, but not for 6 s yet: no pill", !lost() || lost().hidden !== false);
  A.tick(3000); A.ctx.pollState(); await flush();
  check("...still not at 3 s", !lost() || lost().hidden !== false);
  A.tick(3500); A.ctx.pollState(); await flush();
  check("after 6 s: the ghost looks for your Mac with a torch", lost().hidden === false && /g-search/.test(A.byId["lost-art"].innerHTML)
    && A.byId["lost-msg"].textContent === "Looking for your Mac\u2026" && lost().className === "lost search", A.byId["lost-msg"].textContent);
  A.net.mode = "ok"; A.ctx.pollState(); await flush();
  check("back: \"Found it.\"", lost().hidden === false && A.byId["lost-msg"].textContent === "Found it." && /g-found/.test(A.byId["lost-art"].innerHTML));
  await flush(1700);
  check("...then the pill goes", lost().hidden === true);
  A.net.mode = 530; A.ctx.pollState(); await flush(); A.tick(7000); A.ctx.pollState(); await flush();
  check("through the tunnel a Mac that's away answers 530: that counts too", lost().hidden === false && A.byId["lost-msg"].textContent === "Looking for your Mac\u2026");
  A.net.mode = "ok"; A.ctx.pollState(); await flush(); await flush(1700);

  // toasts: Resume all done, a chat archived
  A.ctx.showToast("Archived", function () {}, "ghost-box");
  check("Archived: the ghost carries it off in a box", A.byId["toast-art"].hidden === false && /g-box/.test(A.byId["toast-art"].innerHTML)
    && A.byId["toast-msg"].textContent === "Archived" && A.byId["toast-undo"].hidden === false);
  A.ctx.showToast("Moved to Fixes", null);
  check("...an ordinary toast has no ghost", A.byId["toast-art"].hidden === true && A.byId["toast-art"].innerHTML === "");
  A.net.chats = [1, 2, 3].map((n) => ({ id: "i" + n, title: "Chat " + n, state: "idle", interrupted: true, ago: "1m ago", preview: "x", folderId: null }));
  A.ctx.filter = "all"; A.ctx.pollList(); await flush();
  A.ctx.resumeAll(["i1", "i2", "i3"]); await flush(120);
  check("Resume all, every one gone: a thumbs up", /g-thumbs/.test(A.byId["toast-art"].innerHTML) && A.byId["toast-msg"].textContent === "Resumed all 3 chats",
    A.byId["toast-msg"].textContent);
  A.ctx.resumeAll(["i1"]); await flush(120);
  check("...one chat: \"Resumed 1 chat\"", A.byId["toast-msg"].textContent === "Resumed 1 chat", A.byId["toast-msg"].textContent);
  A.net.refuse = "Kiro is working. Send unlocks when it's done.";
  A.ctx.resumeAll(["i1", "i2"]); await flush(120);
  check("...when some didn't go, the plain note instead (no thumbs up)", A.byId["toast-art"].hidden === true
    && A.byId["toast-msg"].textContent.indexOf("2 chats didn't resume") === 0, A.byId["toast-msg"].textContent);
  A.net.refuse = null;

  // the message box: today's prompts used up, and the lift-off
  A.net.detail = { id: "c1", title: "Table header fix", state: "idle", ago: "2h ago", project: "mn", projectName: "kiro-phone", draft: "", timeline: [],
                   send: { show: "note", note: "100 of 100 used today.", sub: "Sending opens again tomorrow.", left: 0, daily: 100 } };
  A.ctx.openDetail("c1"); await flush(60);
  check("100 of 100 used: the ghost out of breath beside the note", A.byId["compose-note-art"].hidden === false && /g-tired/.test(A.byId["compose-note-art"].innerHTML)
    && A.byId["compose-note"].className === "compose-note with-art", A.byId["compose-note"].className);
  A.ctx.renderComposer({ show: "note", note: "Prompting is off here.", sub: "Tap On at the top to switch it on.", left: 0, daily: 100 });
  check("...any other note: no ghost, even with none left", A.byId["compose-note-art"].hidden === true && A.byId["compose-note"].className === "compose-note");
  A.ctx.renderComposer({ show: "box", can: true, left: 5, daily: 100 });
  A.byId["compose-text"].value = "ship it";
  const before = A.byId["compose-box"].children.length;
  A.ctx.sendMessage(); await flush(60);
  const lifts = find(A.byId["compose-box"], "lift");
  check("sent: a blue arrow lifts off the button", lifts.length === 1 && lifts[0].getAttribute("aria-hidden") === "true", A.byId["compose-box"].children.length - before);
  check("...and the button itself is as it would be", !/sent|lift/.test(A.byId["compose-send"].className), A.byId["compose-send"].className);
  await flush(650);
  check("...then the arrow is gone", find(A.byId["compose-box"], "lift").length === 0);
  A.ctx.closeDetail(); await flush();

  // the hidden fly-by
  const flyBys = () => find(A.document.body, "fly-by");
  for (let i = 0; i < 4; i++) A.byId["hero-name"].click();
  check("four taps on the name: nothing", flyBys().length === 0);
  A.byId["hero-name"].click();
  check("the fifth within 2 s: the ghost flies by", flyBys().length === 1 && /g-fly/.test(flyBys()[0].innerHTML) && flyBys()[0].className === "fly-by");
  await flush(1750);
  check("...and is gone after", flyBys().length === 0);
  for (let i = 0; i < 4; i++) A.byId["hero-name"].click();
  A.tick(2500); A.byId["hero-name"].click();
  check("taps spread over more than 2 s don't count", flyBys().length === 0);

  const C = boot({ calm: true });
  await flush();
  for (let i = 0; i < 5; i++) C.byId["hero-name"].click();
  const cf = find(C.document.body, "fly-by")[0];
  check("reduced motion: he just appears and fades, no flight", !!cf && cf.className === "fly-by calm");

  // without ghost.js: every moment still works, with no ghost
  const N = boot({ noGhost: true });
  await flush(); N.ctx.pollList(); await flush();
  const ne = find(N.byId.list, "empty")[0];
  check("no ghost.js: the empty screen is just the words", !!ne && find(ne, "empty-ghost").length === 0 && ne.textContent === "No chats for this project yet.", ne && ne.textContent);
  N.ctx.showToast("Archived", function () {}, "ghost-box");
  check("...a toast just the words", N.byId["toast-art"].hidden === true && N.byId["toast-msg"].textContent === "Archived");
  N.net.mode = "offline"; N.ctx.pollState(); await flush(); N.tick(7000); N.ctx.pollState(); await flush();
  check("...the Mac out of reach: the pill with only its words", N.byId.lost.hidden === false && N.byId["lost-art"].innerHTML === ""
    && N.byId["lost-msg"].textContent === "Looking for your Mac\u2026");

  console.log(fails.length ? "\n" + fails.length + " FAILED" : "\nALL PASSED");
  process.exit(fails.length ? 1 : 0);
})();
