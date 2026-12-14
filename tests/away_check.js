// Checks the away timer's screens (12 Dec) with web/app.js loaded headless (a small DOM stub and a
// fake server; no browser, nothing real is touched): its row in the two-dot sheet (lengths to pick;
// while it runs, when it ends, Stop, +30 min and +1 h), the clock by the dots, "Away until 12:24" on
// the home screen, long countdowns as 1:29:58 on the home card and in the approval sheet, and a
// failed change saying so in plain words.
// Run: node tests/away_check.js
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

let AWAY = { on: false, left: 0, label: "" };
let PENDING = [];
let failNext = false;
const posts = [];
const stateNow = () => ({ approvals: true, on: ["mn"], arming: [], pending: PENDING, promptOn: [], promptable: [], promptLeft: 20, away: AWAY });
const CHATS = [{ id: "w1", title: "Login dropdown", state: "waiting", waiting: "approve a command", ago: "just now", preview: "x", folderId: null, needs: 1 }];
function reply(data, status) { status = status || 200; return Promise.resolve({ ok: status < 400, status, json: () => Promise.resolve(data) }); }
function fetch(url, opts) {
  if (opts && opts.method === "POST") {
    const body = JSON.parse(opts.body || "{}");
    posts.push({ url, body });
    if (url === "/api/away") {
      if (failNext) { failNext = false; return Promise.reject(new TypeError("Failed to fetch")); }
      if (body.stop) AWAY = { on: false, left: 0, label: "" };
      else if (body.add) AWAY = { on: true, left: AWAY.left + body.add * 60, label: "12:54" };
      else AWAY = { on: true, left: body.minutes * 60 - 2, label: "12:24" };
      return reply(AWAY);
    }
    return reply({ ok: true });
  }
  if (url === "/api/projects") return reply({ projects: [{ key: "mn", name: "main", chats: 1, working: 0, needs: 1, approvable: true, left: "no expiry", on: true }] });
  if (url.indexOf("/api/chats") === 0) return reply({ chats: CHATS, folders: [], project: { key: "mn", approvable: true, left: "no expiry" }, state: stateNow() });
  if (url === "/api/state") return reply(stateNow());
  if (url.indexOf("/api/chat?") === 0) return reply({ id: "w1", title: "Login dropdown", state: "waiting", ago: "now", project: "mn",
                                                    projectName: "main", timeline: [], send: { show: "none" } });
  return Promise.reject(new Error("unexpected " + url));
}
const ctx = vm.createContext({
  document, localStorage, fetch, console,
  window: { scrollTo() {}, innerHeight: 800, scrollY: 0, location: { pathname: "/", search: "", reload() {} } },
  setInterval: () => 1, clearInterval() {}, setTimeout, clearTimeout,
});
vm.runInContext(fs.readFileSync(path.join(__dirname, "..", "web", "app.js"), "utf8"), ctx, { filename: "app.js" });

let fails = 0;
function check(name, ok, detail) {
  console.log((ok ? "ok    " : "FAIL  ") + name + (!ok && detail !== undefined ? "  -> " + JSON.stringify(detail).slice(0, 300) : ""));
  if (!ok) fails++;
}
const flush = () => new Promise((r) => setTimeout(r, 30));
const chips = () => find(byId["away-chips"], "away-chip");
const chip = (label) => chips().find((c) => c.textContent === label);

(async () => {
  await flush(); await flush();
  ctx.openControls();
  const sw = () => byId["away-switch"];
  const isOn = () => sw().className === "switch on" && sw().getAttribute("aria-checked") === "true";
  check("the row shows once the Mac's server has the timer", byId["away-row"].hidden === false);
  ctx.applyState({ approvals: true, on: ["mn"], arming: [], pending: [], promptOn: [], promptable: [] }, true);
  check("a server not restarted since (no timer in its state): no row", byId["away-row"].hidden === true && byId["away-chips"].hidden === true);
  ctx.pollState(); await flush();

  // off: a switch like the other two, no lengths showing
  check("off: the row says it covers every workspace", byId["away-note"].textContent === "every workspace", byId["away-note"].textContent);
  check("off: the switch is off and no lengths show", !isOn() && byId["away-chips"].hidden === true, sw().className);
  check("off: no clock by the dots, no line on the home screen", byId["hdot-away"].hidden === true && byId["hero-away"].hidden === true);
  check("off: the dots button is its usual size", byId.hbtn.className.indexOf("away") < 0, byId.hbtn.className);

  // turning it on asks how long; turning it off again picks nothing; closing the sheet does the same
  const before0 = posts.length;
  sw().onclick();
  check("turning it on shows five lengths to pick", isOn() && byId["away-chips"].hidden === false
        && chips().map((c) => c.textContent).join(",") === "30 min,1 h,1 h 30,2 h,3 h", chips().map((c) => c.textContent));
  check("...and starts nothing yet", posts.length === before0);
  sw().onclick();
  check("turning it off again: no lengths, nothing started", !isOn() && byId["away-chips"].hidden === true && posts.length === before0);
  sw().onclick(); ctx.closeControls(); ctx.openControls();
  check("closing the sheet without picking leaves it off", !isOn() && byId["away-chips"].hidden === true && posts.length === before0);

  // start it
  sw().onclick();
  chip("1 h 30").onclick(); await flush();
  const p1 = posts.filter((p) => p.url === "/api/away").pop() || {};
  check("1 h 30 starts a 90-minute timer", JSON.stringify(p1.body) === JSON.stringify({ minutes: 90 }), p1.body);
  check("on: the row says when it ends", byId["away-note"].textContent === "until 12:24" && byId["away-note"].className.indexOf("on") >= 0,
        byId["away-note"].textContent);
  check("on: the switch is on, with +30 min and +1 h", isOn() && chips().map((c) => c.textContent).join(",") === "+30 min,+1 h",
        chips().map((c) => c.textContent));
  check("on: a clock by the dots", byId["hdot-away"].hidden === false && byId.hbtn.className.indexOf(" away") >= 0, byId.hbtn.className);
  check("on: \"Away until 12:24\" under the home screen's name", byId["hero-away"].hidden === false && byId["hero-away"].textContent === "Away until 12:24",
        byId["hero-away"].textContent);
  const before = chips()[0];
  ctx.pollState(); await flush();
  check("a poll that changes nothing leaves the buttons as they are (a tap isn't lost)", chips()[0] === before);

  // longer, then stop
  chip("+30 min").onclick(); await flush();
  check("+30 min makes it longer", JSON.stringify((posts.filter((p) => p.url === "/api/away").pop() || {}).body) === JSON.stringify({ add: 30 })
        && byId["away-note"].textContent === "until 12:54", byId["away-note"].textContent);
  sw().onclick(); await flush();
  check("turning the switch off ends it", JSON.stringify((posts.filter((p) => p.url === "/api/away").pop() || {}).body) === JSON.stringify({ stop: true })
        && !isOn() && byId["away-note"].textContent === "every workspace" && byId["away-chips"].hidden === true && byId["hdot-away"].hidden === true);

  // a change that doesn't reach the Mac
  failNext = true;
  sw().onclick();
  chip("2 h").onclick(); await flush();
  check("a change that doesn't reach the Mac says so in plain words", byId.toast.hidden === false && byId["toast-msg"].textContent === "Couldn't reach the Mac. Try again.",
        byId["toast-msg"].textContent);
  check("...and the lengths stay up to try again", byId["away-note"].textContent === "every workspace" && byId["away-chips"].hidden === false
        && chips().every((c) => c.disabled === false));
  ctx.closeControls();

  // the three rows: the same height, and smaller switches with the same tap area
  const css0 = fs.readFileSync(path.join(__dirname, "..", "web", "app.css"), "utf8");
  const rule = (sel) => { const m = css0.match(new RegExp("\\n" + sel.replace(/[.]/g, "\\.").replace(/::/g, "::") + " \\{([^}]*)\\}")); return m ? m[1] : ""; };
  check("every row in the sheet is the same height", /min-height:\s*3rem/.test(rule(".ctl-row")) && /padding:\s*0;/.test(rule(".ctl-row")), rule(".ctl-row"));
  check("the switches are 40 x 24 px", /width:\s*2\.5rem/.test(rule(".switch")) && /height:\s*1\.5rem/.test(rule(".switch")), rule(".switch"));
  check("...with a 48 px tall tap area", /inset:\s*-0\.75rem/.test(rule(".switch::after")), rule(".switch::after"));
  check("the knob is the same size on and off", /width:\s*1\.0625rem/.test(rule(".switch .knob")) && /height:\s*1\.0625rem/.test(rule(".switch .knob"))
        && !/width|height|margin/.test(rule(".switch.on .knob")), rule(".switch.on .knob"));

  // long countdowns
  check("countdowns: 2:54, 1:00:00, 1:29:58", ctx.clock(174) === "2:54" && ctx.clock(3600) === "1:00:00" && ctx.clock(5398) === "1:29:58",
        [ctx.clock(174), ctx.clock(3600), ctx.clock(5398)]);
  AWAY = { on: true, left: 5400, label: "12:24" };
  PENDING = [{ id: "p1", command: "npm run build", ago: "now", chatId: "w1", chatTitle: "Login dropdown", project: "mn", projectName: "main", left: 5398, desc: "Build the frontend" }];
  ctx.pollState(); await flush(); ctx.pollList(); await flush();
  const left = find(byId.list, "wc-left")[0];
  check("the home card counts down from 1:29:58", left && /^1:29:5\d$/.test(left.textContent), left && left.textContent);
  // the waiting-command card, the same size as a chat card (12 Dec): the name and the time, the command
  // under them, and \u2713 and \u2715 on the right, as tall as the card allows
  const wc = find(byId.list, "wcard")[0];
  const kids = (e) => (e ? e.children.map((c) => c.className.split(" ").filter((x) => x.indexOf("wc-") === 0).pop()).join(",") : "");
  check("the card: the text, then \u2713 and \u2715 on the right (and the draining bar, from another chat)",
        kids(wc).replace(/,wc-bar$/, "") === "wc-main,wc-allow,wc-reject", kids(wc));
  check("...the name and the time on top, the command under them", kids(wc && wc.children[0]) === "wc-top,wc-cmd"
        && kids(wc && find(wc, "wc-top")[0]) === "wc-chat,wc-left", kids(wc && wc.children[0]));
  const css = fs.readFileSync(path.join(__dirname, "..", "web", "app.css"), "utf8");
  const btn = (css.match(/\n\.wc-btn \{([^}]*)\}/) || [])[1] || "";
  check("\u2713 and \u2715 are 44 px circles that don't make the card taller",
        /width:\s*2\.75rem/.test(btn) && /height:\s*2\.75rem/.test(btn) && /margin:\s*-0\.125rem 0/.test(btn), btn);
  ctx.openDetail("w1"); await flush();
  check("the approval sheet says 1:29:58 left, then it asks on the laptop",
        /^1:29:5\d left, then it asks on the laptop/.test(byId["sheet-left"].textContent), byId["sheet-left"].textContent);
  check("in a chat the clock is by the dots too", byId["hdot-away"].hidden === false);

  console.log(fails ? "FAILED: " + fails : "PASS");
  process.exit(fails ? 1 : 0);
})().catch((e) => { console.log("FAIL  crashed: " + (e && e.stack || e)); process.exit(1); });
