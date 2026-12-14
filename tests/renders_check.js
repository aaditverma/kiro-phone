// Checks a chat's renders on the phone (11 Dec) with web/app.js loaded headless (a small DOM stub
// and a fake server; no browser, nothing real is touched): a card under the message for each
// render (no raw kiro-artifact line), the picture button with the count, the list it opens
// (pictures, then write-ups), the full-screen viewer (Picture N of M, swipe to the next and back,
// pinch and double-tap zoom, swipe down to close), Save (an SVG as a PNG), a write-up as a page,
// Android's back gesture closing the top one, and an approval still rising above all of it.
// Run: node tests/renders_check.js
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
    this.scrollTop = 0; this.src = ""; this.alt = ""; this.clicked = 0;
  }
  set textContent(v) { this._text = String(v); this.children = []; }
  get textContent() { return this._text + this.children.map((c) => c.textContent).join(""); }
  set innerHTML(v) { this._text = ""; this.children = []; }
  get innerHTML() { return ""; }
  setAttribute(k, v) { this.attrs[k] = String(v); }
  getAttribute(k) { return this.attrs[k]; }
  removeAttribute(k) { delete this.attrs[k]; }
  appendChild(c) { this.children.push(c); return c; }
  addEventListener(t, fn) { this.listeners[t] = fn; }
  getBoundingClientRect() { return { left: 0, top: 0, width: 400, height: 700 }; }
  getContext() { return { drawImage() {}, fillRect() {} }; }
  toBlob(cb) { cb({ size: 1 }); }
  click() { this.clicked++; saves.push({ href: this.href, download: this.download }); }
}
const all = (e, out) => { out = out || []; out.push(e); (e.children || []).forEach((c) => all(c, out)); return out; };
const find = (root, cls) => all(root).filter((e) => (" " + e.className + " ").indexOf(" " + cls + " ") >= 0);

const saves = [];
const byId = {};
const docListeners = {};
const document = {
  hidden: false,
  body: { scrollHeight: 0, className: "" },
  getElementById: (id) => byId[id] || (byId[id] = new El(id)),
  createElement: (t) => new El("", t),
  createTextNode: (t) => { const e = new El("", "#text"); e.textContent = t; return e; },
  createDocumentFragment: () => new El("", "#fragment"),
  addEventListener(t, fn) { docListeners[t] = fn; },
};
const store = {};
const localStorage = { getItem: (k) => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); } };

const P_OLD = "00000001-1111-4222-8333-000000000001", P_NEW = "00000002-1111-4222-8333-000000000002";
const DOC = "00000003-1111-4222-8333-000000000003", GONE = "00000004-1111-4222-8333-000000000004";
let pending = [];
const CHAT = {
  id: "c1", title: "chat one", state: "idle", ago: "4m ago", rendersCount: 3, project: "mn", projectName: "main",
  send: { show: "none" },
  timeline: [
    { id: "m1", who: "you", text: "draw it", ago: "6m ago" },
    { id: "m2", who: "kiro", text: "Here it is.\n\nDone.", ago: "5m ago",
      renders: [{ id: P_NEW, title: "Second drawing", kind: "picture", format: "svg" },
                { id: DOC, title: "The plan", kind: "writeup", format: "md" }] },
    { id: "m3", who: "kiro", text: "This one is gone.", ago: "4m ago",
      renders: [{ id: GONE, title: "Old name", kind: "none" }] },
  ],
};
const DOC_TEXT = "# The plan\n\nSome **words**, wrapped\nby the file. See [the timeline](TIMELINE.md).\n\n" +
  "| # | Feature | State |\n|---|---|---|\n| 1 | Cards | Built |\n| 2 | The list | Built |\n\n" +
  "- **One.** A list item that the file\n  wraps onto a second line.\n- Two.";
const LIST = { chat: "c1", items: [
  { id: P_NEW, title: "Second drawing", kind: "picture", format: "svg", when: "Today, 19:00" },
  { id: DOC, title: "The plan", kind: "writeup", format: "md", when: "Today, 18:40" },
  { id: P_OLD, title: "First drawing", kind: "picture", format: "svg", when: "Today, 18:10" },
] };
const fetched = [];
function reply(data, status) {
  status = status || 200;
  return Promise.resolve({ ok: status < 400, status, json: () => Promise.resolve(data),
                           text: () => Promise.resolve(typeof data === "string" ? data : JSON.stringify(data)) });
}
function fetch(url, opts) {
  fetched.push(url);
  if (opts && opts.method === "POST") return reply({});
  if (url === "/api/projects") return reply({ projects: [{ key: "mn", name: "main", chats: 1, working: 0, needs: 0, approvable: true, left: "no expiry" }] });
  if (url.indexOf("/api/chats") === 0) return reply({ chats: [], folders: [], project: { key: "mn", approvable: true }, state: stateNow() });
  if (url === "/api/state") return reply(stateNow());
  if (url.indexOf("/api/chat?") === 0) return reply(CHAT);
  if (url.indexOf("/api/artifacts?chat=c1") === 0) return reply(LIST);
  if (url === "/api/artifact?id=" + DOC) return reply(DOC_TEXT);
  return Promise.reject(new Error("unexpected " + url));
}
const stateNow = () => ({ approvals: true, on: ["mn"], arming: [], pending, promptOn: [], promptable: [] });

const history = { pushes: 0, backs: 0, pushState() { this.pushes++; }, back() { this.backs++; } };
const winListeners = {};
class Image {
  constructor() { this.naturalWidth = 1400; this.naturalHeight = 1000; }
  set src(v) { this._src = v; setTimeout(() => this.onload && this.onload(), 0); }
  get src() { return this._src; }
}
const ctx = vm.createContext({
  document, localStorage, fetch, console, Image,
  window: { scrollTo() {}, innerHeight: 800, scrollY: 0, history, location: { pathname: "/", search: "", reload() {} },
            addEventListener(t, fn) { winListeners[t] = fn; },
            URL: { createObjectURL: () => "blob:png-1", revokeObjectURL() {} } },
  setInterval: () => 1, clearInterval() {}, setTimeout, clearTimeout,
});
vm.runInContext(fs.readFileSync(path.join(__dirname, "..", "web", "app.js"), "utf8"), ctx, { filename: "app.js" });

let fails = 0;
function check(name, ok, detail) {
  console.log((ok ? "ok    " : "FAIL  ") + name + (!ok && detail !== undefined ? "  -> " + JSON.stringify(detail).slice(0, 300) : ""));
  if (!ok) fails++;
}
const flush = () => new Promise((r) => setTimeout(r, 30));
const touch = (xs) => ({ touches: xs.map(([x, y]) => ({ clientX: x, clientY: y })) });
const stage = () => byId["vw-stage"].listeners;
function swipe(x0, y0, x1, y1) {
  stage().touchstart(touch([[x0, y0]]));
  stage().touchmove(touch([[(x0 + x1) / 2, (y0 + y1) / 2]]));
  stage().touchmove(touch([[x1, y1]]));
  stage().touchend(touch([]));
}
function tap(x, y) { stage().touchstart(touch([[x, y]])); stage().touchend(touch([])); }
const tl = () => byId.timeline;
const open = (id) => !byId[id].hidden;

(async () => {
  await flush();
  ctx.openDetail("c1");
  await flush();

  // ---- the chat: a card under the message for each render ----
  const cards = find(tl(), "rcard");
  check("a card for each render, under its message", cards.length === 3, cards.length);
  check("no raw kiro-artifact line anywhere in the chat", tl().textContent.indexOf("kiro-artifact") < 0);
  check("the picture card: its name and Picture", cards[0] && cards[0].textContent === "Second drawingPicture", cards[0] && cards[0].textContent);
  const thumb = cards[0] && find(cards[0], "rc-thumb")[0];
  const img = thumb && thumb.children[0];
  check("its small preview loads lazily from the render's address",
        img && img.tagName === "img" && img.src === "/api/artifact?id=" + P_NEW && img.loading === "lazy", img && img.src);
  check("the write-up card", cards[1] && cards[1].textContent === "The planWrite-up" && find(cards[1], "doc").length === 1);
  check("one that can't be shown says so and can't be tapped",
        cards[2] && cards[2].className.indexOf("none") >= 0 && cards[2].textContent === "Old nameOpen it on the Mac" && !cards[2].onclick,
        cards[2] && cards[2].textContent);
  check("the picture button shows, with the count", byId.rbtn.hidden === false && byId["rbtn-count"].textContent === "3");
  check("its label says what it is", byId.rbtn.getAttribute("aria-label") === "3 renders in this chat", byId.rbtn.getAttribute("aria-label"));

  // ---- a picture, full screen ----
  cards[0].onclick({ stopPropagation() {} });
  check("tapping the card opens the viewer over the chat", open("viewer") && open("vw-stage") && !open("vw-doc"));
  check("with the picture's name and the picture", byId["vw-title"].textContent === "Second drawing" &&
        byId["vw-img"].src === "/api/artifact?id=" + P_NEW);
  check("a step in the history, so Android's back closes it", history.pushes === 1, history.pushes);
  await flush();
  check("Picture 2 of 2 (the chat's pictures, oldest first)", byId["vw-sub"].textContent === "Picture 2 of 2", byId["vw-sub"].textContent);
  check("the card's words are its name and kind, no 'tap to' line", cards[0].textContent.indexOf("Tap") < 0);
  swipe(300, 300, 120, 310);
  check("swiping left at the newest stays on it", byId["vw-title"].textContent === "Second drawing");
  swipe(100, 300, 280, 310);
  check("swiping right shows the one before", byId["vw-title"].textContent === "First drawing" &&
        byId["vw-sub"].textContent === "Picture 1 of 2" && byId["vw-img"].src === "/api/artifact?id=" + P_OLD,
        byId["vw-sub"].textContent);
  stage().touchstart(touch([[150, 300], [250, 300]]));
  stage().touchmove(touch([[100, 300], [300, 300]]));
  check("two fingers zoom in", /scale\(2\)/.test(byId["vw-img"].style.transform || ""), byId["vw-img"].style.transform);
  stage().touchend(touch([]));
  swipe(300, 300, 120, 300);
  check("zoomed in, a swipe moves the picture instead of changing it", byId["vw-title"].textContent === "First drawing");
  tap(200, 350); tap(200, 350);
  check("a double tap zooms back out", /scale\(1\)/.test(byId["vw-img"].style.transform || ""), byId["vw-img"].style.transform);
  tap(200, 350); tap(200, 350);
  check("and a double tap zooms in on that spot", /scale\(2\.5\)/.test(byId["vw-img"].style.transform || ""), byId["vw-img"].style.transform);
  tap(200, 350); tap(200, 350);

  byId["vw-save"].onclick();
  await flush();
  const last = saves[saves.length - 1] || {};
  check("Save turns a drawing into a PNG for the phone", last.download === "First drawing.png" && last.href === "blob:png-1", last);

  byId["vw-close"].onclick();
  check("x closes it and takes its step back out of the history", !open("viewer") && history.backs === 1, history.backs);
  winListeners.popstate({});   // the browser reporting that step back: nothing else closes
  check("the chat is still open", byId.detail.hidden === false && !open("viewer"));

  // ---- the list from the picture button ----
  byId.rbtn.onclick();
  await flush();
  check("the picture button opens the list", byId["rl-sheet"].className.indexOf("open") >= 0 && history.pushes === 2, history.pushes);
  check("it says what's in it", byId["rl-sub"].textContent === "2 pictures, 1 write-up", byId["rl-sub"].textContent);
  const pics = find(byId["rl-body"], "rl-pic"), docs = find(byId["rl-body"], "rl-doc");
  check("pictures first, newest first, then write-ups", pics.length === 2 && docs.length === 1 &&
        pics[0].textContent === "Second drawingToday, 19:00" && pics[1].textContent.indexOf("First drawing") === 0,
        pics.map((p) => p.textContent));
  docs[0].onclick();
  await flush();
  check("a write-up opens as a page", open("viewer") && !open("vw-stage") && open("vw-doc") &&
        byId["vw-title"].textContent === "The plan" && byId["vw-sub"].textContent === "Today, 18:40");
  const docEl = byId["vw-doc"], docText = docEl.textContent;
  check("formatted like the messages, with a sized heading", find(docEl, "md-h1").length === 1 && docText.indexOf("words") >= 0, docText);
  check("a line the file wrapped joins up (no break in the middle of a sentence)",
        docText.indexOf("words, wrapped by the file.") >= 0 && all(docEl).filter((e) => e.tagName === "br").length === 0, docText);
  check("a link reads as its words", docText.indexOf("See the timeline.") >= 0 && docText.indexOf("TIMELINE.md") < 0, docText);
  const tables = find(docEl, "md-table");
  const cellsOf = (tag) => tables.length ? all(tables[0]).filter((e) => e.tagName === tag).map((e) => e.textContent) : [];
  check("a table is a table, not rows of | signs", tables.length === 1 && cellsOf("th").join(",") === "#,Feature,State" &&
        cellsOf("td").join(",") === "1,Cards,Built,2,The list,Built" && docText.indexOf("|") < 0, { th: cellsOf("th"), td: cellsOf("td") });
  const lis = all(docEl).filter((e) => e.tagName === "li").map((e) => e.textContent);
  check("a list item the file wrapped stays one item", lis.length === 2 && lis[0] === "One. A list item that the file wraps onto a second line.", lis);
  // in a chat message nothing changes: a new line is still a new line
  const msg = ctx.messageBody({ id: "x", text: "line one\nline two\n\n| a | b |\n|---|---|" });
  check("chat messages keep their line breaks and show | as typed",
        all(msg).filter((e) => e.tagName === "br").length === 2 && find(msg, "md-table").length === 0 &&
        msg.textContent.indexOf("| a | b |") >= 0, msg.textContent);
  byId["vw-save"].onclick();
  check("Save keeps a write-up as a .md file", (saves[saves.length - 1] || {}).download === "The plan.md", saves[saves.length - 1]);
  winListeners.popstate({});
  check("Android's back closes the write-up first", !open("viewer") && byId["rl-sheet"].className.indexOf("open") >= 0);
  winListeners.popstate({});
  check("then the list", byId["rl-sheet"].className.indexOf("open") < 0);

  // ---- a picture opened from the list, then swipe down to close ----
  byId.rbtn.onclick();
  await flush();
  find(byId["rl-body"], "rl-pic")[1].onclick();
  await flush();
  check("a picture from the list: Picture 1 of 2", byId["vw-title"].textContent === "First drawing" && byId["vw-sub"].textContent === "Picture 1 of 2",
        byId["vw-sub"].textContent);
  swipe(200, 200, 205, 400);
  check("swiping down closes it, back to the list", !open("viewer") && byId["rl-sheet"].className.indexOf("open") >= 0);
  byId["rl-scrim"].onclick();
  check("tapping outside the list closes it", byId["rl-sheet"].className.indexOf("open") < 0);

  // ---- an approval arriving while a picture is open ----
  find(tl(), "rcard")[0].onclick({ stopPropagation() {} });
  pending = [{ id: "p1", chatId: "c1", chatTitle: "chat one", projectName: "main", command: "ls", left: 170 }];
  ctx.pollState();
  await flush();
  check("an approval still rises while a picture is open", byId.sheet.className.indexOf("open") >= 0 && open("viewer"));
  const css = fs.readFileSync(path.join(__dirname, "..", "web", "app.css"), "utf8");
  const z = (sel) => { const m = css.match(new RegExp("(^|\\n)" + sel.replace(/\./g, "\\.") + "\\s*\\{[^}]*z-index:\\s*(\\d+)")); return m ? +m[2] : null; };
  check("on screen: the list under the viewer, the viewer under the approval and its dimming",
        z(".rl-sheet") < z(".viewer") && z(".viewer") < z(".scrim") && z(".scrim") < z(".sheet") && z(".viewer") < z(".tucked"),
        { list: z(".rl-sheet"), viewer: z(".viewer"), scrim: z(".scrim"), sheet: z(".sheet"), tucked: z(".tucked") });

  // ---- leaving the chat ----
  ctx.closeDetail();
  check("leaving the chat closes the viewer and hides the picture button", !open("viewer") && byId.rbtn.hidden === true);

  console.log(fails ? "FAILED: " + fails : "PASS");
  process.exit(fails ? 1 : 0);
})().catch((e) => { console.log("FAIL  crashed: " + (e && e.stack || e)); process.exit(1); });
