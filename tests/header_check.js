// Checks the phone's header button and its sheet with web/app.js loaded headless (a small DOM
// stub and a fake server; no browser, nothing real is touched): the button's two dots (Approvals
// left, Prompting right: on, off, or not enabled) for the workspace on screen, and the same dots
// in its sheet; its sheet holds that workspace's Approvals switch (greyed and
// replaced by the Mac command on a view-only one); the side menu shows On / Off / View only and
// the days left; Log out (Disconnect before) sits at the bottom of the side menu.
// Run: node tests/header_check.js
"use strict";
const fs = require("fs");
const path = require("path");
const vm = require("vm");

class El {
  constructor(id, tag) {
    this.id = id || ""; this.tagName = tag || "div";
    this.className = ""; this._text = ""; this.hidden = false; this.disabled = false;
    this.style = {}; this.attrs = {}; this.children = []; this.onclick = null; this.title = "";
  }
  set textContent(v) { this._text = String(v); this.children = []; }
  get textContent() { return this._text + this.children.map((c) => c.textContent).join(""); }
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
const store = { kp_project: "vo" };   // start on a view-only workspace
const localStorage = {
  getItem: (k) => (k in store ? store[k] : null),
  setItem: (k, v) => { store[k] = String(v); },
};

// the fake server: main (always enabled), alpha (enabled, 7 days), site (not enabled)
const server = { on: new Set(), arming: new Set(), promptOn: new Set(), promptable: new Set() };
const posts = [];
const PROJECTS = [
  { key: "mn", name: "main", chats: 21, working: 0, needs: 0, approvable: true, left: "no expiry", until: null },
  { key: "ab", name: "alpha", chats: 1, working: 0, needs: 0, approvable: true, left: "7 days left", until: 1999999999 },
  { key: "vo", name: "site", chats: 1, working: 0, needs: 0, approvable: false, left: null, until: null },
];
let NEWS = [];   // the side menu's list (FEATURES #45)
const gets = [];
const projectsNow = () => PROJECTS.map((p) => Object.assign({}, p, { on: server.on.has(p.key), arming: server.arming.has(p.key) }));
const stateNow = () => ({ approvals: server.on.size > 0, on: Array.from(server.on), arming: Array.from(server.arming), pending: [],
                          promptOn: Array.from(server.promptOn), promptable: Array.from(server.promptable) });
function reply(data, status) {
  status = status || 200;
  return Promise.resolve({ ok: status < 400, status, json: () => Promise.resolve(data) });
}
let BATTERY = null;   // the Mac's battery as the server sends it (none before section 9)
function fetch(url, opts) {
  if (opts && opts.method === "POST") {
    const body = JSON.parse(opts.body || "{}");
    posts.push({ url, body });
    if (url === "/api/approvals") {
      const p = PROJECTS.find((x) => x.key === body.project);
      if (p && p.approvable) {
        if (body.on) server.on.add(p.key); else { server.on.delete(p.key); server.arming.delete(p.key); }
      }
      return reply({ project: body.project, on: server.on.has(body.project), approvals: server.on.has(body.project) });
    }
    if (url === "/api/disconnect") { return reply({ loggedOut: true }); }   // logout; approvals untouched
    return reply({});
  }
  gets.push(url);
  if (url === "/api/projects") return reply({ projects: projectsNow(), news: NEWS, battery: BATTERY });
  if (url.indexOf("/api/chats") === 0) {
    const key = decodeURIComponent(url.split("project=")[1] || "") || "mn";
    const p = PROJECTS.find((x) => x.key === key);
    const chats = [{ id: "c-" + key, title: "chat in " + key, state: "idle", waiting: null, activity: null,
                     preview: "hi", ago: "1m ago", folderId: null, needs: 0 }];
    return reply({ chats, folders: [], project: { key, approvable: !!(p && p.approvable), left: p ? p.left : null }, state: stateNow() });
  }
  if (url === "/api/state") return reply(stateNow());
  return Promise.reject(new Error("unexpected " + url));
}

let reloaded = false;
const ctx = vm.createContext({
  document, localStorage, fetch, console,
  window: { scrollTo() {}, innerHeight: 800, scrollY: 0, location: { reload() { reloaded = true; } } },
  setInterval: () => 1, clearInterval() {}, setTimeout, clearTimeout,
});
vm.runInContext(fs.readFileSync(path.join(__dirname, "..", "web", "app.js"), "utf8"), ctx, { filename: "app.js" });

const flush = () => new Promise((r) => setTimeout(r, 30));
const sw = () => byId["appr-switch"];
const btn = () => byId.hbtn.className;
const dots = () => byId["hdot-appr"].className.replace("hdot ", "") + "/" + byId["hdot-pr"].className.replace("hdot ", "");
const sheetDots = () => byId["ctl-dot-appr"].className.replace("hdot ", "") + "/" + byId["ctl-dot-pr"].className.replace("hdot ", "");
function row(name) {
  for (const r of byId.projects.children) {
    if (r.children[1] && r.children[1].children[0] && r.children[1].children[0].textContent === name) return r;
  }
  return null;
}
const tagOf = (name) => (row(name) ? row(name).children[2].textContent : null);
const subOf = (name) => (row(name) ? row(name).children[1].children[1].textContent : null);
const isOnSwitch = () => sw().className.indexOf(" on") >= 0;
const sheetOpen = () => byId["ctl-sheet"].className.indexOf("open") >= 0;

const fails = [];
function check(name, ok, info) {
  console.log((ok ? "PASS " : "FAIL ") + name + (ok || info == null ? "" : "  [" + info + "]"));
  if (!ok) fails.push(name);
}

(async () => {
  await flush();
  check("no footer: the page never builds one", !("footer" in byId) && !("appr-dot" in byId), Object.keys(byId).filter((k) => /footer|appr-dot/.test(k)).join());
  // 1. a view-only workspace, nothing on
  check("view only: both dots are faint rings, no words", btn().indexOf("view") >= 0 && dots() === "na/na" && !("hbtn-label" in byId), btn() + " / " + dots());
  check("view only: its label says so", /view only/.test(byId.hbtn.getAttribute("aria-label") || ""), byId.hbtn.getAttribute("aria-label"));
  byId.hbtn.onclick();
  check("tapping the button opens its sheet", sheetOpen(), byId["ctl-sheet"].className);
  check("view only: the sheet names the workspace", byId["ctl-name"].textContent === "site", byId["ctl-name"].textContent);
  check("view only: no switches, the Mac command instead", byId["ctl-switches"].hidden === true && byId["ctl-view"].hidden === false
        && byId["ctl-cmd"].textContent === "approvals enable site", byId["ctl-cmd"].textContent);
  check("view only: switch disabled", sw().disabled === true);
  byId["ctl-scrim"].onclick();
  check("tapping outside closes the sheet", !sheetOpen(), byId["ctl-sheet"].className);
  check("side menu: site is View only", tagOf("site") === "View only", tagOf("site"));
  check("side menu: main is Off, no expiry", tagOf("main") === "Off" && subOf("main") === "21 chats \u00B7 no expiry",
        tagOf("main") + " / " + subOf("main"));
  check("side menu: alpha is Off, 7 days left", tagOf("alpha") === "Off" && subOf("alpha") === "1 chat \u00B7 7 days left",
        tagOf("alpha") + " / " + subOf("alpha"));

  // 2. main switched on elsewhere; still on the view-only screen
  server.on.add("mn");
  ctx.pollState();
  await flush();
  check("view only + main on: switch stays off and greyed", !isOnSwitch() && sw().disabled === true, sw().className);
  check("view only + main on: the dots stay faint", dots() === "na/na", dots());
  check("side menu: main turns On", tagOf("main") === "On", tagOf("main"));

  // 3. tapping the greyed switch sends nothing
  sw().onclick();
  await flush();
  check("view only: tap sends no request", posts.length === 0, JSON.stringify(posts));

  // 4. an enabled workspace: its own switch
  ctx.selectProject("ab", "alpha");
  await flush();
  check("alpha: Approvals dot a grey ring, Prompting faint (not enabled)", btn().indexOf("off") >= 0 && dots() === "off/na", btn() + " / " + dots());
  check("alpha: switch enabled and off though main is on", sw().disabled === false && !isOnSwitch(), sw().className);
  check("alpha: the days left sit beside the workspace name", byId["ctl-days"].textContent.indexOf("7 days left") >= 0, byId["ctl-days"].textContent);
  check("alpha: switches shown, no Mac command", byId["ctl-switches"].hidden === false && byId["ctl-view"].hidden === true);
  sw().onclick();
  await flush();
  const last = posts[posts.length - 1] || {};
  check("alpha: tap switches alpha (not main) on", last.url === "/api/approvals" && last.body.project === "ab" && last.body.on === true,
        JSON.stringify(last));
  check("alpha: switch shows on", isOnSwitch(), sw().className);
  check("alpha: the Approvals dot turns green", btn().indexOf(" on") >= 0 && dots() === "on/na", btn() + " / " + dots());
  server.promptable.add("ab");
  ctx.pollState();
  await flush();
  check("alpha enabled for prompting on the Mac: Prompting dot a grey ring", dots() === "on/off", dots());
  server.promptOn.add("ab");
  ctx.pollState();
  await flush();
  check("alpha Prompting on: both dots green", dots() === "on/on", dots());
  check("the sheet shows the same dots by its switches", sheetDots() === "on/on", sheetDots());
  check("the button's label names both", /approvals on, prompting on/.test(byId.hbtn.getAttribute("aria-label") || ""), byId.hbtn.getAttribute("aria-label"));
  server.promptOn.delete("ab");
  ctx.pollState();
  await flush();
  check("side menu: alpha On, main still On", tagOf("alpha") === "On" && tagOf("main") === "On", tagOf("alpha") + "/" + tagOf("main"));

  // 5. arming shows in the side menu
  server.arming.add("ab");
  ctx.pollProjects();
  await flush();
  check("side menu: alpha says it starts at its next command", (subOf("alpha") || "").indexOf("starts at its next command") >= 0, subOf("alpha"));

  // 6. main works as before
  ctx.selectProject("mn", "main");
  await flush();
  check("main: switch shows on, Approvals dot green", isOnSwitch() && sw().disabled === false && dots() === "on/na", sw().className + " " + dots());
  check("main: no days left in its sheet", byId["ctl-days"].textContent === "", byId["ctl-days"].textContent);
  sw().onclick();
  await flush();
  const last2 = posts[posts.length - 1] || {};
  check("main: tap switches main off", last2.body && last2.body.project === "mn" && last2.body.on === false, JSON.stringify(last2));
  check("main: off, alpha still on", !isOnSwitch() && tagOf("main") === "Off" && tagOf("alpha") === "On",
        sw().className + " " + tagOf("main") + "/" + tagOf("alpha"));
  check("main: the Approvals dot goes back to a grey ring", dots() === "off/na", dots());

  // 7. Log out (in the side menu) logs out, reloading to the key screen; approvals are left as they are
  server.on.add("ab");   // alpha on, so we can see Log out does NOT turn it off
  ctx.selectProject("vo", "site");
  await flush();
  reloaded = false;
  byId.disconnect.onclick();
  await flush();
  check("Log out: request sent", posts[posts.length - 1].url === "/api/disconnect");
  check("Log out: approvals left untouched (logout, not stop)", server.on.has("ab"), Array.from(server.on).join());
  check("Log out: reloads to the key screen", reloaded === true);

  // 8. other workspaces' new replies and interrupted chats at the top of the side menu (FEATURES #45)
  ctx.selectProject("mn", "main");
  await flush();
  NEWS = [{ id: "n2", title: "Chapter 3", kind: "interrupted", ago: "1h ago", project: "vo", projectName: "site" },
          { id: "n1", title: "Login dropdown", kind: "reply", ago: "4m ago", project: "ab", projectName: "alpha" },
          { id: "n3", title: "Here", kind: "reply", ago: "2m ago", project: "mn", projectName: "main" }];
  ctx.pollProjects();
  await flush();
  const kids = byId.projects.children;
  const subs = kids.filter((k) => (k.className || "").indexOf("drawer-sub") === 0).map((k) => k.textContent);
  check("side menu: Interrupted, then New reply, then Projects", JSON.stringify(subs) === JSON.stringify(["Interrupted", "New reply", "Projects"]), JSON.stringify(subs));
  const items = kids.filter((k) => (k.className || "").indexOf("dnews") === 0);
  check("...only the other workspaces' chats, each with its time and workspace",
        items.map((i) => i.textContent).join("|") === "Chapter 31hsite|Login dropdown4malpha", items.map((i) => i.textContent).join("|"));
  check("...interrupted in red, new replies in green", items[0] && items[0].className === "dnews interrupted" && items[1] && items[1].className === "dnews reply");
  check("...the menu button gets its green dot", byId["menu-dot"].hidden === false && /something new/.test(byId.menu.getAttribute("aria-label") || ""));
  check("...the menu's own heading steps aside", byId["drawer-head"].hidden === true);
  check("...workspace dots: green for a new reply, red for interrupted", row("alpha") && row("alpha").children[0].className === "proj-dot fresh"
        && row("site") && row("site").children[0].className === "proj-dot interrupted", row("alpha") && row("alpha").children[0].className);
  check("...and the workspace rows still work", tagOf("alpha") === "On" && subOf("site") === "1 chat", tagOf("alpha") + " / " + subOf("site"));
  items[0].onclick();
  await flush();
  check("...tapping one opens that chat", gets.indexOf("/api/chat?id=n2") >= 0, gets.slice(-3).join(" "));
  NEWS = [NEWS[2]];
  ctx.selectProject("mn", "main");
  ctx.pollProjects();
  await flush();
  check("nothing new elsewhere: no list, no dot, the heading back", !byId.projects.children.some((k) => (k.className || "").indexOf("dnews") === 0)
        && byId["menu-dot"].hidden === true && byId["drawer-head"].hidden === false);

  // 9. the Mac's battery on the right of the Projects line (18 Dec)
  const headBat = () => (byId["drawer-head"].children || []).find((c) => (c.className || "").indexOf("dbat") === 0) || null;
  check("a server that sends no battery: nothing on the Projects line", byId["drawer-head"].textContent === "Projects" && !headBat(), byId["drawer-head"].textContent);
  BATTERY = { pct: 86, onBattery: true, charging: false, minutes: 1200, label: "86% \u00B7 20 h left" };
  ctx.pollProjects(); await flush();
  let bt = headBat();
  check("on battery: \"Mac 86% \u00B7 20 h left\" on the Projects line, in grey", !!bt && bt.className === "dbat" && bt.textContent === "Mac86% \u00B7 20 h left"
        && byId["drawer-head"].textContent.indexOf("Projects") === 0, bt && bt.className + " " + bt.textContent);
  check("...for a screen reader: \"Mac battery: 86% \u00B7 20 h left\"", !!bt && bt.getAttribute("aria-label") === "Mac battery: 86% \u00B7 20 h left");
  const icon = bt && bt.children[1];
  check("...its icon filled as far as it's charged", !!icon && icon.className === "dbat-i" && icon.children[0].style.width === "calc((100% - 3px) * 0.86)",
        icon && JSON.stringify([icon.className, icon.children[0].style]));
  BATTERY = { pct: 18, onBattery: true, charging: false, minutes: 120, label: "18% \u00B7 2 h left" };
  ctx.pollProjects(); await flush();
  check("20% or less on battery: amber", headBat() && headBat().className === "dbat low", headBat() && headBat().className);
  BATTERY = { pct: 15, onBattery: false, charging: true, minutes: null, label: "15% \u00B7 charging" };
  ctx.pollProjects(); await flush();
  bt = headBat();
  check("plugged in: a bolt, not amber, even when low", !!bt && bt.className === "dbat" && bt.children[1].className === "dbat-i plug"
        && bt.textContent === "Mac15% \u00B7 charging", bt && bt.className + " " + bt.children[1].className);
  NEWS = [{ id: "n9", title: "Login dropdown", kind: "reply", ago: "4m ago", project: "ab", projectName: "alpha" }];
  ctx.pollProjects(); await flush();
  const projHead = byId.projects.children.find((k) => k.className === "drawer-sub" && k.textContent.indexOf("Projects") === 0);
  check("with news from other workspaces: the battery moves with the Projects line", !!projHead && projHead.children.some((c) => c.className === "dbat")
        && byId["drawer-head"].hidden === true && !headBat(), projHead && projHead.textContent);
  NEWS = [];
  BATTERY = null;
  ctx.pollProjects(); await flush();
  check("a Mac with no battery: nothing again", byId["drawer-head"].textContent === "Projects" && !headBat(), byId["drawer-head"].textContent);

  console.log(fails.length ? "\n" + fails.length + " FAILED" : "\nALL PASSED");
  process.exit(fails.length ? 1 : 0);
})();
