// Settings (24 Dec), headless: the side menu's bottom row (Log out, then Settings; no "Enable a
// workspace" line), the Settings screen and back out of it (the back button and Android's back),
// each setting saved in this browser and doing what it says: text size, animations (Match phone,
// On, Off: html.calm), the ghost on or off, his outfit (a sheet of six, Seasonal by the date),
// buzz, and "Ask before Approve all". No light mode anywhere. Run: node tests/settings_check.js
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

// ---- the markup and styles ----
const html = read("index.html"), css = read("app.css");
const drawer = html.slice(html.indexOf('<nav id="drawer"'), html.indexOf("</nav>", html.indexOf('<nav id="drawer"')));
check("side menu: no \"Enable a workspace\" line", !/Enable a workspace/.test(drawer));
check("side menu: Log out, then Settings, in one bottom row",
  /<div class="dr-foot">\s*<button id="disconnect"[^>]*>.*Log out.*<\/button>\s*<button id="open-settings"[^>]*>.*Settings.*<\/button>\s*<\/div>/.test(drawer), drawer.slice(-400));
const code = (read("app.js") + css).replace(/\/\/[^\n]*|\/\*[\s\S]*?\*\//g, "");   // comments may say it's tabled
check("no light mode: no theme setting, no light colours", !/\btheme\b|\blight\b|prefers-color-scheme/i.test(code), (code.match(/.{20}(\btheme\b|\blight\b|prefers-color-scheme).{20}/i) || [""])[0]);
check("the phone's own reduce-motion setting is read in one place only (app.js), not in the CSS", !/prefers-reduced-motion/.test(css));

// ---- the app, headless ----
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
    this.children = []; this.listeners = {}; this.parentNode = null; this.firstChild = null;
  }
  set textContent(v) { this._text = String(v); this.children = []; this.firstChild = null; }
  get textContent() { return this._text + this.children.map((c) => c.textContent).join(""); }
  set innerHTML(v) { this._html = String(v); this._text = ""; this.children = []; this.firstChild = null; }
  get innerHTML() { return this._html; }
  setAttribute(k, v) { this.attrs[k] = String(v); }
  getAttribute(k) { return this.attrs[k]; }
  appendChild(c) { this.children.push(c); c.parentNode = this; this.firstChild = this.children[0]; return c; }
  removeChild(c) { this.children = this.children.filter((x) => x !== c); c.parentNode = null; this.firstChild = this.children[0] || null; return c; }
  addEventListener(t, fn) { (this.listeners[t] = this.listeners[t] || []).push(fn); }
  focus() {} blur() {} select() {}
}
const all = (e, out) => { out = out || []; out.push(e); (e.children || []).forEach((c) => all(c, out)); return out; };
const find = (root, cls) => all(root).filter((e) => (" " + e.className + " ").includes(" " + cls + " "));
const byText = (root, t) => all(root).filter((e) => e._text === t);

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
  byId.settings = new El("settings"); byId.settings.hidden = true;
  const pending = opts.pending || [];
  const posts = [];
  const reply = (data) => Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve(data) });
  const state = () => ({ approvals: true, on: ["mn"], arming: [], pending: pending.slice(), promptOn: ["mn"], promptable: ["mn"], promptLeft: 5 });
  function fetch(url, o) {
    if (o && o.method === "POST") {
      const body = JSON.parse(o.body || "{}"); posts.push({ url, body });
      if (url === "/api/decide") { const i = pending.findIndex((p) => p.id === body.id); if (i >= 0) pending.splice(i, 1); }
      return reply({ ok: true });
    }
    if (url === "/api/projects") return reply({ projects: [{ key: "mn", name: "kiro-phone", chats: 1, working: 0, needs: 0, approvable: true, left: "no expiry" }],
                                               kiro: { version: "1.6.42", tested: "1.6.42", differs: false } });
    if (url.indexOf("/api/chats") === 0) return reply({ chats: opts.chats || [], folders: [], foldersAvailable: false, project: { key: "mn", approvable: true, left: "no expiry" }, state: state() });
    if (url === "/api/state") return reply(state());
    return reply({});
  }
  const store = Object.assign({ kp_project: "mn" }, opts.store || {});
  const vibes = [];
  const history = [];
  let popHandler = null;
  const mq = { matches: !!opts.phoneCalm, listeners: [], addEventListener(t, fn) { this.listeners.push(fn); } };
  const RealDate = Date;
  const FakeDate = function (...a) { return a.length ? new RealDate(...a) : new RealDate(opts.today || Date.now()); };
  FakeDate.now = () => RealDate.now();
  const ctx = vm.createContext({
    document, fetch, console, setTimeout, clearTimeout, setInterval: () => 1, clearInterval() {}, Promise, JSON, Math, Date: FakeDate,
    navigator: { vibrate: (ms) => { vibes.push(ms); return true; } },
    localStorage: { getItem: (k) => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); } },
    window: {
      scrollTo() {}, innerHeight: 800, scrollY: 0, location: { reload() {}, host: "phone.example.net", protocol: "https:" },
      matchMedia: () => mq, isSecureContext: true,
      history: { pushState(st) { history.push(st); }, back() { history.pop(); if (popHandler) setTimeout(() => popHandler({}), 0); } },
      addEventListener(t, fn) { if (t === "popstate") popHandler = fn; },
    },
  });
  vm.runInContext(read("ghost.js"), ctx, { filename: "ghost.js" });
  vm.runInContext(read("app.js"), ctx, { filename: "app.js" });
  return { ctx, byId, document, store, vibes, history, posts, mq, pending, gesture: () => { history.pop(); popHandler({}); } };
}
const flush = (ms) => new Promise((r) => setTimeout(r, ms || 30));
const saved = (A) => JSON.parse(A.store.kp_settings || "{}");
const seg = (A, label) => {   // the pill of choices under a label
  const l = byText(A.byId.settings, label)[0];
  const row = l && l.parentNode && l.parentNode.parentNode;
  return row ? find(row, "set-seg")[0] : null;
};
const choose = (A, label, word) => { const s = seg(A, label); const b = s && s.children.find((c) => c._text === word); if (b) b.onclick(); return !!b; };
const chosen = (A, label) => { const s = seg(A, label); const b = s && s.children.find((c) => c.className === "on"); return b ? b._text : null; };
const switchOf = (A, label) => { const l = byText(A.byId.settings, label)[0]; const row = l && l.parentNode && l.parentNode.parentNode; return row ? find(row, "switch")[0] : null; };

(async () => {
  // opening and closing
  let A = boot();
  await flush(); A.ctx.pollList(); A.ctx.pollProjects(); await flush();
  check("the defaults: nothing changed (text, motion, ghost, buzz on, no confirm), Seasonal outfit",
    JSON.stringify(A.ctx.settings) === JSON.stringify({ text: "default", motion: "phone", ghost: true, outfit: "seasonal", buzz: true, confirmAll: false }), JSON.stringify(A.ctx.settings));
  A.ctx.openDrawer();
  A.byId["open-settings"].onclick();
  check("Settings opens from the side menu: the drawer shuts, the home hides", A.byId.drawer.className === "drawer" && A.byId.settings.hidden === false
    && A.byId.list.hidden === true && A.byId.hero.hidden === true && A.byId.chips.hidden === true);
  check("...the header says Settings, On this phone, with a back arrow and no switches button", A.byId.heading.textContent === "Settings"
    && A.byId.sub.textContent === "On this phone" && A.byId.back.hidden === false && A.byId.menu.hidden === true && A.byId.hbtn.hidden === true);
  const heads = find(A.byId.settings, "set-head").map((h) => h._text);
  check("...its groups: Look, Motion, Feel, On the Mac", heads.join() === "Look,Motion,Feel,On the Mac", heads.join());
  check("...Look holds only Text size (no theme)", !!seg(A, "Text size") && byText(A.byId.settings, "Theme").length === 0);
  check("...the workspace command moved here from the side menu", byText(A.byId.settings, "approvals enable <name>").length === 1);
  check("...this address, with Copy (through the tunnel)", byText(A.byId.settings, "phone.example.net").length === 1
    && find(A.byId.settings, "set-copy").length === 1);
  check("...and the Mac's Kiro version", byText(A.byId.settings, "1.6.42").length === 1);
  check("...one step back in the phone's history", A.history.length === 1 && A.history[0].kp === "settings");
  A.byId.back.onclick(); await flush();
  check("the back arrow: home again", A.byId.settings.hidden === true && A.byId.list.hidden === false && A.byId.hero.hidden === false
    && A.byId.back.hidden === true && A.byId.menu.hidden === false && A.byId.hbtn.hidden === false && A.byId.top.className === "home");
  check("...and the history step is taken back", A.history.length === 0);
  A.ctx.openSettings();
  A.gesture(); await flush();
  check("Android's back gesture: home again", A.byId.settings.hidden === true && A.byId.list.hidden === false && A.ctx.settingsOpen === false);

  // text size
  A.ctx.openSettings();
  check("text size: Default chosen", chosen(A, "Text size") === "Default");
  choose(A, "Text size", "Large");
  check("Large: the whole app's text grows (the root size)", A.document.documentElement.style.fontSize === "112.5%" && saved(A).text === "large",
    A.document.documentElement.style.fontSize);
  choose(A, "Text size", "Largest");
  check("Largest: 125%", A.document.documentElement.style.fontSize === "125%");
  choose(A, "Text size", "Default");
  check("Default: back to the phone's size", A.document.documentElement.style.fontSize === "");
  check("...each choice tells a screen reader which is on", seg(A, "Text size").attrs.role === "radiogroup"
    && seg(A, "Text size").children.map((b) => b.attrs["aria-checked"]).join() === "true,false,false");

  // animations
  const calm = () => A.document.documentElement.className.split(" ").includes("calm");
  check("animations, Match phone, phone moving: everything moves", chosen(A, "Animations") === "Match phone" && !calm());
  A.mq.matches = true; A.mq.listeners.forEach((fn) => fn());
  check("...the phone switches reduce motion on: everything holds still at once", calm());
  choose(A, "Animations", "On");
  check("On: moves even though the phone says reduce", !calm() && saved(A).motion === "on");
  choose(A, "Animations", "Off");
  check("Off: still, whatever the phone says", calm());
  A.mq.matches = false; A.mq.listeners.forEach((fn) => fn());
  check("...even with the phone moving again", calm());
  choose(A, "Animations", "Match phone");
  check("Match phone again: moving", !calm());

  // the ghost
  const ghostSw = () => switchOf(A, "Kiro\u2019s ghost");
  check("the ghost: on", !!ghostSw() && ghostSw().className === "switch on" && ghostSw().attrs["aria-checked"] === "true");
  ghostSw().onclick();
  check("off: saved, and the outfit row greys out", saved(A).ghost === false && find(A.byId.settings, "set-outfit")[0].disabled === true);
  A.ctx.closeSettings(); await flush();
  A.ctx.filter = "needs"; A.ctx.renderList(A.ctx.lastData);
  const e1 = find(A.byId.list, "empty")[0];
  check("...an empty screen is just the words now", !!e1 && find(e1, "empty-ghost").length === 0 && e1.textContent === "No chats for this project yet.", e1 && e1.textContent);
  A.ctx.showToast("Archived", function () {}, "ghost-box");
  check("...and a toast has no ghost", A.byId["toast-art"].hidden === true);
  A.ctx.openSettings(); ghostSw().onclick(); A.ctx.closeSettings(); await flush();
  A.ctx.renderList(A.ctx.lastData);
  check("on again: he's back", find(find(A.byId.list, "empty")[0], "empty-ghost").length === 1);

  // his outfit
  A.ctx.openSettings();
  const pick = find(A.byId.settings, "set-outfit")[0];
  check("his outfit: Seasonal, with him wearing it", /Seasonal/.test(pick.textContent) && pick.attrs["aria-label"] === "His outfit: Seasonal");
  pick.onclick();
  const sheet = all(A.document.body).find((e) => e.id === "outfit-sheet");
  const picks = sheet ? find(sheet, "set-pick") : [];
  check("a tap opens a sheet of six", !!sheet && picks.map((p) => p.textContent).join() === "Classic,Seasonal,Party hat,Shades,Witch hat,Crown",
    picks.map((p) => p.textContent).join());
  check("...the one he wears is marked", picks[1].className === "set-pick on" && picks[1].attrs["aria-pressed"] === "true");
  check("...two steps back now (Settings, the sheet)", A.history.length === 2 && A.history[1].kp === "outfit");
  picks[4].onclick(); await flush();
  check("a pick: the sheet shuts, it's saved, he wears it", !all(A.document.body).some((e) => e.id === "outfit-sheet") && saved(A).outfit === "witch"
    && /3A2F55/.test(A.ctx.KPGhost.svg("found")) && A.history.length === 1, JSON.stringify(saved(A)));
  check("...the fly-by stays bare (a hat wouldn't sit on him mid-flight)", !/3A2F55/.test(A.ctx.KPGhost.svg("fly")));
  find(A.byId.settings, "set-outfit")[0].onclick();
  A.gesture(); await flush();
  check("Android's back on the sheet shuts only the sheet", !all(A.document.body).some((e) => e.id === "outfit-sheet") && A.ctx.settingsOpen === true);
  const G = vm.runInNewContext(read("ghost.js") + ";KPGhost");
  check("Seasonal by the date: a witch hat late October, Santa until 26 Dec, a party hat for the new year, classic otherwise",
    [[9, 25], [11, 1], [11, 26], [11, 27], [11, 31], [0, 1], [0, 2], [5, 1]].map(([m, d]) => G.seasonal(new Date(2026, m, d))).join() ===
    "witch,santa,santa,classic,party,party,classic,classic", [[9, 25], [11, 1], [11, 26], [11, 27], [11, 31], [0, 1], [0, 2], [5, 1]].map(([m, d]) => G.seasonal(new Date(2026, m, d))).join());
  check("a hat makes room above him; shades don't", /viewBox="0 -18 110 124"/.test(G.svgIn("found", "crown")) && /viewBox="0 0 110 106"/.test(G.svgIn("found", "shades")));
  check("an unknown outfit is classic", (G.setOutfit("cape"), G.outfit() === "classic"));

  // buzz
  A.ctx.buzz();
  check("buzz: on, a hold buzzes", A.vibes.length === 1);
  switchOf(A, "Buzz when you hold").onclick();
  A.ctx.buzz();
  check("off: no buzz", A.vibes.length === 1 && saved(A).buzz === false);
  check("...every buzz in the app goes through it", !/navigator\.vibrate\(15\)/.test(read("app.js").replace(/function buzz\(\)[\s\S]*?\n\}/, "")));
  A.ctx.closeSettings();

  // Ask before Approve all
  const P = (id) => ({ id, command: "echo " + id, ago: "now", chatId: "w1", chatTitle: "Release notes", project: "mn", projectName: "kiro-phone", left: 120 });
  const W = [{ id: "w1", title: "Release notes", state: "waiting", waiting: "2 commands to approve", ago: "now", preview: "x", folderId: null, needs: 2 }];
  const B = boot({ chats: W, pending: [P("a"), P("b")] });
  await flush(); B.ctx.pollState(); B.ctx.pollList(); await flush();
  const allBtn = () => find(B.byId.list, "sec-all")[0];
  allBtn().onclick({ stopPropagation() {} }); await flush();
  check("Ask before Approve all off (the default): one tap approves them all", B.posts.filter((p) => p.url === "/api/decide").length === 2);
  const C = boot({ chats: W, pending: [P("a"), P("b")], store: { kp_settings: JSON.stringify({ confirmAll: true }) } });
  await flush(); C.ctx.pollState(); C.ctx.pollList(); await flush();
  const cBtn = () => find(C.byId.list, "sec-all")[0];
  cBtn().onclick({ stopPropagation() {} }); await flush();
  check("on: the first tap approves nothing and says Tap again", C.posts.filter((p) => p.url === "/api/decide").length === 0 && cBtn()._text === "Tap again"
    && /^Tap again to approve all 2 commands$/.test(cBtn().attrs["aria-label"]), cBtn() && cBtn()._text);
  cBtn().onclick({ stopPropagation() {} }); await flush();
  check("...the second tap approves them all", C.posts.filter((p) => p.url === "/api/decide").length === 2);
  const D = boot({ chats: W, pending: [P("a"), P("b")], store: { kp_settings: JSON.stringify({ confirmAll: true }) } });
  await flush(); D.ctx.pollState(); D.ctx.pollList(); await flush();
  find(D.byId.list, "sec-all")[0].onclick({ stopPropagation() {} });
  D.ctx.allArmed -= 3100; await flush(3200);
  check("...a second tap more than 3 s later only asks again", find(D.byId.list, "sec-all")[0]._text === "Approve all");

  // saved settings come back on the next visit; a broken one falls back
  const E = boot({ store: { kp_settings: JSON.stringify({ text: "largest", motion: "off", ghost: false, outfit: "crown", buzz: false, confirmAll: true }) } });
  check("a reload keeps them all", JSON.stringify(E.ctx.settings) === JSON.stringify({ text: "largest", motion: "off", ghost: false, outfit: "crown", buzz: false, confirmAll: true })
    && E.document.documentElement.style.fontSize === "125%" && E.document.documentElement.className === "calm");
  const F = boot({ store: { kp_settings: "{not json" } });
  check("a broken save: the defaults", F.ctx.settings.text === "default" && F.ctx.settings.ghost === true);
  const H = boot({ store: { kp_settings: JSON.stringify({ text: "huge", motion: "sometimes", ghost: "yes" }) } });
  check("odd values: the defaults for those", H.ctx.settings.text === "default" && H.ctx.settings.motion === "phone" && H.ctx.settings.ghost === true);

  console.log(fails.length ? "\n" + fails.length + " FAILED" : "\nALL PASSED");
  process.exit(fails.length ? 1 : 0);
})();
