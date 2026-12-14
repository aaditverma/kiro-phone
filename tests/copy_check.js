// Checks code blocks on the phone (12 Dec, his "i cant scroll to copy it properly and there's no copy
// button") with web/app.js loaded headless (a small DOM stub; no browser, nothing real is touched):
// each code block in a message has a copy button that copies all of it, through the clipboard API
// over https and through Chrome's older copy command over http (home Wi-Fi); if neither works, the
// text is selected and a short note says so; inline code gets no button; code blocks wrap instead of
// scrolling sideways, and the button is a full-size tap target.
// Run: node tests/copy_check.js
"use strict";
const fs = require("fs");
const path = require("path");
const vm = require("vm");

class El {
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
  removeChild(c) { this.children = this.children.filter((x) => x !== c); return c; }
  addEventListener(t, fn) { this.listeners[t] = fn; }
  select() { this.selected = true; }
  setSelectionRange(a, b) { this.range = [a, b]; }
}
const all = (e, out) => { out = out || []; out.push(e); (e.children || []).forEach((c) => all(c, out)); return out; };
const find = (root, cls) => all(root).filter((e) => (" " + e.className + " ").indexOf(" " + cls + " ") >= 0);

const byId = {};
let execWorks = true, execSaw = null, selected = null;
const body = new El("body", "body");
const document = {
  hidden: false, body,
  documentElement: { style: { setProperty() {} } },
  getElementById: (id) => byId[id] || (byId[id] = new El(id)),
  createElement: (t) => new El("", t),
  createTextNode: (t) => { const e = new El("", "#text"); e.textContent = t; return e; },
  createDocumentFragment: () => new El("", "#fragment"),
  addEventListener() {},
  // Chrome's older copy command: it copies whatever is selected, here the hidden textarea's text
  execCommand(cmd) {
    if (cmd !== "copy" || !execWorks) return false;
    const ta = body.children.find((c) => c.tagName === "textarea" && c.selected);
    execSaw = ta ? ta.value : null;
    return !!ta;
  },
  createRange: () => ({ selectNodeContents(n) { this.node = n; } }),
};
const clip = { works: true, wrote: [] };
const ctx = vm.createContext({
  document, console,
  localStorage: { getItem: () => null, setItem() {} },
  navigator: { clipboard: { writeText: (s) => (clip.works ? (clip.wrote.push(s), Promise.resolve()) : Promise.reject(new Error("denied"))) } },
  fetch: () => Promise.reject(new Error("offline")),
  window: { scrollTo() {}, innerHeight: 800, scrollY: 0, location: { pathname: "/", search: "", reload() {} }, isSecureContext: true,
            getSelection: () => ({ removeAllRanges() {}, addRange(r) { selected = r.node; } }) },
  setInterval: () => 1, clearInterval() {}, setTimeout, clearTimeout,
});
vm.runInContext(fs.readFileSync(path.join(__dirname, "..", "web", "app.js"), "utf8"), ctx, { filename: "app.js" });

let fails = 0;
function check(name, ok, detail) {
  console.log((ok ? "ok    " : "FAIL  ") + name + (!ok && detail !== undefined ? "  -> " + JSON.stringify(detail).slice(0, 300) : ""));
  if (!ok) fails++;
}
const flush = () => new Promise((r) => setTimeout(r, 30));
const PASTE = "Read #40 in docs/FEATURES.md and backup/mocks/needs-card-compare.svg: ideas for the Needs you card to merge into the redesign.";
const MSG = "If you want the redesign chat to take it into account now, paste this there:\n\n```\n" + PASTE + "\n```\n\nAnd `inline code` stays as it is.";

(async () => {
  const md = ctx.messageBody({ id: "m1", text: MSG });
  const wraps = find(md, "md-pre-wrap"), btns = find(md, "md-copy");
  check("a code block has one copy button", wraps.length === 1 && btns.length === 1 && find(wraps[0], "md-pre")[0].textContent === PASTE,
        [wraps.length, btns.length]);
  check("inline code gets no button", find(md, "md-code").length === 1 && btns.length === 1);
  const b = btns[0];
  check("the button says what it does", b.tagName === "button" && b.getAttribute("aria-label") === "Copy" && b.type === "button");

  // 1. https (through the tunnel): the clipboard API
  b.onclick({ stopPropagation() {} }); await flush();
  check("https: the whole block is copied, exactly", clip.wrote.length === 1 && clip.wrote[0] === PASTE, clip.wrote);
  check("...and the button turns into a tick for a moment", b.className === "md-copy done" && b.getAttribute("aria-label") === "Copied");
  await new Promise((r) => setTimeout(r, 1600));
  check("...then back to the copy button", b.className === "md-copy" && b.getAttribute("aria-label") === "Copy");
  check("no toast when it worked", !byId.toast || byId.toast.hidden !== false);

  // 2. http (home Wi-Fi): no clipboard API, Chrome's older copy command does it
  ctx.window.isSecureContext = false;
  b.onclick({ stopPropagation() {} }); await flush();
  check("http: the older copy command copies it, exactly", execSaw === PASTE && clip.wrote.length === 1, execSaw);
  check("...the hidden box it used is gone again", body.children.length === 0, body.children.length);
  check("...and the tick shows", b.className === "md-copy done");
  await new Promise((r) => setTimeout(r, 1600));

  // 3. the clipboard API refuses: the older command still copies it
  ctx.window.isSecureContext = true; clip.works = false; execSaw = null;
  b.onclick({ stopPropagation() {} }); await flush();
  check("the clipboard API refusing falls back to the older command", execSaw === PASTE && b.className === "md-copy done", execSaw);
  await new Promise((r) => setTimeout(r, 1600));

  // 4. nothing can copy: the text is selected for the phone's own Copy, with a short note
  execWorks = false;
  b.onclick({ stopPropagation() {} }); await flush();
  check("nothing can copy: the block's text is selected", selected === find(wraps[0], "md-pre")[0]);
  check("...with a short note", byId.toast.hidden === false && byId["toast-msg"].textContent === "Couldn't copy. The text is selected: tap Copy.",
        byId["toast-msg"].textContent);
  check("...and no tick", b.className === "md-copy");

  // 5. it wraps instead of scrolling sideways; the button is a full-size tap target
  const css = fs.readFileSync(path.join(__dirname, "..", "web", "app.css"), "utf8");
  const rule = (sel) => { const m = css.match(new RegExp("(^|\\n)" + sel.replace(/[.]/g, "\\.") + "\\s*\\{([^}]*)\\}")); return m ? m[2] : ""; };
  const pre = rule(".md-pre-wrap .md-pre"), cp = rule(".md-copy");
  check("a code block wraps its lines", /white-space:\s*pre-wrap/.test(pre) && /overflow-wrap:\s*anywhere/.test(pre), pre);
  check("its text keeps clear of the button", /padding:\s*0\.75rem 2\.75rem/.test(pre), pre);
  check("the button is 44 px square", /width:\s*2\.75rem/.test(cp) && /height:\s*2\.75rem/.test(cp), cp);

  // 6. a write-up's code blocks get the button too
  const doc = new El("", "div");
  ctx.renderMarkdown(doc, "# Plan\n\n```\nnpm run build\n```", true);
  check("a write-up's code block has the button too", find(doc, "md-copy").length === 1);

  console.log(fails ? "FAILED: " + fails : "PASS");
  process.exit(fails ? 1 : 0);
})().catch((e) => { console.log("FAIL  crashed: " + (e && e.stack || e)); process.exit(1); });
