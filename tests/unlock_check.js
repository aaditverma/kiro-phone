// Checks the key screen's flow (web/locked.html, 22 Dec), headless against a fake Mac: Kiro's ghost is
// hidden until Unlock is tapped, then checks (a magnifying glass), gives a thumbs up, shakes its head
// (the box wobbles) or sleeps while codes are paused, the same for a key as for a code; a tap skips its
// pauses; a code that signs in shows the new key once, with Copy and Continue. Run: node tests/unlock_check.js
"use strict";
const fs = require("fs");
const path = require("path");
const vm = require("vm");
const html = fs.readFileSync(path.join(__dirname, "..", "web", "locked.html"), "utf8");
const script = html.match(/<script>([\s\S]*?)<\/script>/)[1];

function classList(e) {
  const list = () => String(e.className || "").split(/\s+/).filter(Boolean);
  return {
    add(...cs) { const s = list(); cs.forEach((c) => { if (!s.includes(c)) s.push(c); }); e.className = s.join(" "); },
    remove(...cs) { e.className = list().filter((c) => !cs.includes(c)).join(" "); },
    contains(c) { return list().includes(c); },
  };
}
let handlers, els, docListeners, posts, answers, reloads, copied;
function el(id) {
  const e = { id, value: "", textContent: "", disabled: false, hidden: false, innerHTML: "", className: "", attrs: {},
              offsetWidth: 100, onclick: null, focused: 0, selected: 0 };
  e.classList = classList(e);
  e.focus = () => { e.focused++; };
  e.select = () => { e.selected++; };
  e.setAttribute = (k, v) => { e.attrs[k] = String(v); if (k === "class") e.className = String(v); };
  e.getAttribute = (k) => e.attrs[k];
  e.addEventListener = (t, fn) => { handlers[id + ":" + t] = fn; };
  return e;
}
const $ = (id) => els[id] || (els[id] = el(id));
// a fresh page, as a reload gives (after a right key the real page reloads, so it takes no more taps)
function load() {
  handlers = {}; els = {}; docListeners = {}; posts = []; answers = []; reloads = 0; copied = [];
  els.ghost = el("ghost"); els.ghost.className = "gov";   // as the page's markup starts it
  els.done = el("done"); els.done.hidden = true;
  const ctx = vm.createContext({
    document: { getElementById: $, addEventListener(t, fn) { (docListeners[t] = docListeners[t] || []).push(fn); } },
    window: { location: { reload() { reloads++; } } },
    navigator: { clipboard: { writeText(s) { copied.push(s); return Promise.resolve(); } } },
    setTimeout, clearTimeout, Promise, Date, JSON, Math, console,
    fetch(url, opts) {
      posts.push({ url, body: JSON.parse(opts.body) });
      const a = answers.shift();
      if (!a || a === "offline") return Promise.reject(new TypeError("Failed to fetch"));
      return Promise.resolve({ ok: a.status < 400, status: a.status, json: () => Promise.resolve(a.body) });
    },
  });
  vm.runInContext(script, ctx, { filename: "locked.html" });
}
load();

const fails = [];
function check(name, ok, info) {
  console.log((ok ? "PASS " : "FAIL ") + name + (ok || info === undefined ? "" : "  [" + info + "]"));
  if (!ok) fails.push(name);
}
const wait = (ms) => new Promise((r) => setTimeout(r, ms));
const ghostClass = () => $("ghost").className;
const tap = () => (docListeners.pointerdown || []).forEach((fn) => fn({}));
function submit(value) { $("key").value = value; handlers["form:submit"]({ preventDefault() {} }); }
function typeIn(s) { $("key").value += s; handlers["key:input"]({ inputType: "insertText" }); }

(async () => {
  check("before Unlock: no ghost", ghostClass() === "gov" && $("ghost").innerHTML === "", ghostClass());

  // a wrong code: it checks, then shakes its head and the box wobbles
  answers.push({ status: 403, body: { ok: false, triesLeft: 4, error: "That didn't work. 4 tries left." } });
  submit("482931");
  check("Unlock sends what was typed", posts.length === 1 && posts[0].url === "/api/unlock" && posts[0].body.key === "482931",
        JSON.stringify(posts));
  check("...the ghost floats up with its magnifying glass", ghostClass() === "gov show checking"
        && /class="rise"/.test($("ghost").innerHTML) && /class="lens"/.test($("ghost").innerHTML), ghostClass());
  check("...and the button says Checking and can't be tapped again", $("go").textContent === "Checking\u2026" && $("go").disabled === true,
        $("go").textContent);
  await wait(300);
  check("it checks for at least half a second", ghostClass() === "gov show checking", ghostClass());
  await wait(300);
  check("wrong: it shakes its head", ghostClass() === "gov show wrong", ghostClass());
  check("...the box goes red and wobbles", $("key").classList.contains("bad") && $("key").classList.contains("wob"), $("key").className);
  check("...the line says how many tries are left", $("err").textContent === "That didn't work. 4 tries left.", $("err").textContent);
  check("...and Unlock is back", $("go").textContent === "Unlock" && $("go").disabled === false);
  typeIn("2");
  check("typing again: the ghost goes and the box isn't red", ghostClass() === "gov" && !$("key").classList.contains("bad"), ghostClass());

  // a wrong key gets the same ghost (nothing says codes exist)
  answers.push({ status: 403, body: { ok: false, error: "That key is wrong or has expired." } });
  submit("ABCD-EFGH-JKLM-NPQR");
  check("a key: the same ghost checks it", ghostClass() === "gov show checking", ghostClass());
  await wait(600);
  check("...and shakes its head the same way", ghostClass() === "gov show wrong" && $("err").textContent === "That key is wrong or has expired.",
        ghostClass() + " | " + $("err").textContent);

  // codes paused: it falls asleep until they work again
  const until = Math.floor(Date.now() / 1000) + 2;
  answers.push({ status: 403, body: { ok: false, pausedUntil: until, error: "(the Mac's own wording)" } });
  submit("111111");
  check("from the head-shake straight to checking: it doesn't float up again", ghostClass() === "gov show checking"
        && !/class="rise"/.test($("ghost").innerHTML), $("ghost").innerHTML.slice(0, 40));
  await wait(600);
  const at = new Date(until * 1000).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" }).replace(/\s/g, "\u00a0");   // kept on one line
  check("paused: it falls asleep", ghostClass() === "gov show asleep" && /class="z/.test($("ghost").innerHTML), ghostClass());
  check("...the line gives the time in the phone's own clock, and says the key still works",
        $("err").textContent === "Too many tries. Codes work again at " + at + ". Your access key still works.", $("err").textContent);
  typeIn("1");
  check("...typing doesn't wake it", ghostClass() === "gov show asleep");
  await wait(2300);
  check("when codes work again it goes, and the line clears", ghostClass() === "gov" && $("err").textContent === "", ghostClass());

  // the Mac can't be reached
  answers.push("offline");
  submit("222222");
  await wait(600);
  check("offline: no ghost, and it says so", ghostClass() === "gov" && $("err").textContent === "Couldn't reach the Mac. Try again.",
        ghostClass() + " | " + $("err").textContent);

  // a right key: thumbs up, then the app
  answers.push({ status: 200, body: { ok: true } });
  submit("ABCD-EFGH-JKLM-NPQR");
  await wait(620);
  check("right: a thumbs up, the box green", ghostClass() === "gov show right" && /class="thumb"/.test($("ghost").innerHTML)
        && $("key").classList.contains("good"), ghostClass() + " | " + $("key").className);
  check("...and the button says Opening", $("go").textContent === "Opening\u2026");
  await wait(600);
  check("...then the app opens (the page reloads)", reloads === 1, reloads);

  // a right code: a tap skips the pauses, then the new key, once
  load();
  const expires = Math.floor(Date.now() / 1000) + 7 * 86400;
  answers.push({ status: 200, body: { ok: true, newKey: "K7MP-3QXR-9WTD-H2FB", expires } });
  submit("482913");
  await wait(40);
  tap();
  await wait(20);
  check("a tap skips the magnifying glass", ghostClass() === "gov show right", ghostClass());
  tap();
  await wait(20);
  check("...and the thumbs up: the new key shows", $("done").hidden === false && $("card").hidden === true, $("done").hidden);
  check("...the key, once", $("newkey").textContent === "K7MP-3QXR-9WTD-H2FB", $("newkey").textContent);
  check("...and when it lapses", $("until").textContent.indexOf("Works until ") === 0, $("until").textContent);
  check("...the heading gets the focus (a screen reader starts there)", $("done-title").focused === 1);
  $("copy").onclick();
  await wait(10);
  check("Copy key copies it", copied.join() === "K7MP-3QXR-9WTD-H2FB" && $("copy").textContent === "Copied", $("copy").textContent);
  $("cont").onclick();
  check("Continue opens the app", reloads === 1, reloads);

  // the page's own rules: reduced motion stops every animation; the ghost never takes a tap
  check("reduced motion: no animation on the ghost or the box", /@media \(prefers-reduced-motion: reduce\) \{ \.gov \*, input\.wob \{ animation: none !important; \} \}/.test(html));
  check("the ghost never takes a tap meant for the box", /\.gov \{[^}]*pointer-events: none/.test(html));
  check("the ghost is hidden from screen readers", /<svg id="ghost"[^>]*aria-hidden="true"/.test(html));
  const keyCard = html.split('<div class="card" id="card">')[1].split('<div class="card" id="done"')[0];
  check("the key screen says nothing about codes", !/authenticator|6-digit|code\b/i.test(keyCard.replace(/<code>approvals key<\/code>/, "")), keyCard.length);

  console.log(fails.length ? "\n" + fails.length + " FAILED" : "\nALL PASSED");
  process.exit(fails.length ? 1 : 0);
})();
