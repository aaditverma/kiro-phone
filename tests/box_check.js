// Checks the message box's documents and voice (FEATURES #2 and #46, 17 Dec), with web/app.js loaded headless
// (a small DOM stub, a fake server and a fake speech recogniser; no browser, nothing real is touched): the mic
// on the round button, hold to talk, the words as you talk, letting go, slide left to cancel, slide up to lock,
// Chrome stopping after a pause, no mic on an http page; the paperclip's sheet, document chips, their limits,
// how they go up, and how a sent document shows in the chat.
// Run: node tests/box_check.js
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
const timeline = [{ id: "m1", who: "kiro", text: "Done.", ago: "3d ago" }];
const savedDrafts = {};
const uploads = [];   // every upload: its Content-Type and name
const prompts = [];
const skillCalls = [];   // every /api/skills the page asked
let skillsReply = null;  // what the Mac answers; null: an older server without the list (404)
function reply(data, status) { status = status || 200; return Promise.resolve({ ok: status < 400, status, json: () => Promise.resolve(data) }); }
function fetch(url, opts) {
  if (opts && opts.method === "POST") {
    if (url.indexOf("/api/upload?") === 0) {
      const name = decodeURIComponent(opts.headers["X-File-Name"]);
      uploads.push({ type: opts.headers["Content-Type"], name, body: opts.body });
      return reply({ ok: true, path: ".kiro-phone-uploads/2026-12-17 101500 " + name });
    }
    const body = JSON.parse(opts.body || "{}");
    if (url === "/api/prompt") { prompts.push(body); return reply({ ok: true, left: 19 }); }
    if (url === "/api/draft") { if ((body.text || "").trim()) savedDrafts[body.chatId] = body.text; else delete savedDrafts[body.chatId]; }
    return reply({ ok: true });
  }
  if (url === "/api/projects") return reply({ projects: [{ key: "mn", name: "main", chats: 1, working: 0, needs: 0, approvable: true, left: "no expiry", on: true }] });
  if (url.indexOf("/api/chats") === 0) return reply({ chats: [], folders: [], project: { key: "mn", approvable: true }, state: stateNow() });
  if (url === "/api/state") return reply(stateNow());
  if (url.indexOf("/api/chat?") === 0) {
    return reply({ id: "c1", title: "Refund page", state: "idle", ago: "3d ago", project: "mn", projectName: "main", timeline,
                   send: { show: "box", can: true }, draft: savedDrafts.c1 || "", canStop: false });
  }
  if (url.indexOf("/api/skills?") === 0) { skillCalls.push(url); return skillsReply ? reply(skillsReply) : reply({ error: "not found" }, 404); }
  return Promise.reject(new Error("unexpected " + url));
}
const stateNow = () => ({ approvals: true, on: ["mn"], arming: [], pending: [], promptOn: ["mn"], promptable: ["mn"], promptLeft: 20 });

// the phone's speech recognition, played by the test: say() sends words, end() is Chrome stopping
const recs = [];
class FakeRec {
  constructor() { this.started = 0; this.stopped = 0; this.aborted = 0; recs.push(this); }
  start() { this.started++; }
  stop() { this.stopped++; }
  abort() { this.aborted++; }
  say(...phrases) { if (this.onresult) this.onresult({ results: phrases.map((p) => Object.assign([{ transcript: p }], { isFinal: true })) }); }
  end() { if (this.onend) this.onend(); }
  fail(error) { if (this.onerror) this.onerror({ error }); }
}
const win = { scrollTo() {}, innerHeight: 800, scrollY: 0, location: { pathname: "/", search: "", reload() {} },
              URL: { createObjectURL: () => "blob:thumb", revokeObjectURL() {} }, isSecureContext: true, SpeechRecognition: FakeRec };
const ctx = vm.createContext({
  document, localStorage, fetch, console, Blob, TextDecoder, window: win, navigator: { language: "en-IN", vibrate() { return true; } },
  setInterval: () => 1, clearInterval() {}, setTimeout, clearTimeout,
});
vm.runInContext(fs.readFileSync(path.join(__dirname, "..", "web", "app.js"), "utf8"), ctx, { filename: "app.js" });

let fails = 0;
function check(name, ok, detail) {
  console.log((ok ? "ok    " : "FAIL  ") + name + (!ok && detail !== undefined ? "  -> " + JSON.stringify(detail).slice(0, 300) : ""));
  if (!ok) fails++;
}
const wait = (ms) => new Promise((r) => setTimeout(r, ms));
const flush = () => wait(40);
const bytes = (s) => new TextEncoder().encode(s).buffer;
const file = (name, type, size, body) => ({ name, type, size, arrayBuffer: () => Promise.resolve(bytes(body || "x")) });
const pdf = (name, pages, size) => file(name, "application/pdf", size, "%PDF-1.4\n" + "1 0 obj << /Type /Page >> endobj\n".repeat(pages) + "<< /Type /Pages /Count " + pages + " >>");
const jpg = (name, size) => file(name, "image/jpeg", size, "\xff\xd8\xff");
function pick(id, files) { byId[id].files = files; byId[id].fire("change"); }
function type(s) { byId["compose-text"].value = s; byId["compose-text"].fire("input"); }
const chips = () => find(byId["attach-chips"], "achip");
const toast = () => (byId.toast && byId.toast.hidden === false ? byId["toast-msg"].textContent : "");
const b = () => byId["compose-send"];
async function hold() { b().fire("pointerdown", { clientX: 380, clientY: 880, pointerId: 1 }); await wait(260); return recs[recs.length - 1]; }
function letGo() { b().fire("pointerup", {}); b().onclick(); }
(async () => {
  await flush();
  ctx.openDetail("c1");
  await flush();

  // 1. the mic, and a quick tap
  check("an empty box on a secure page: the round button is the mic", b().className === "compose-send mic" && b().disabled === false
        && b().getAttribute("aria-label") === "Hold to talk", b().className);
  b().fire("pointerdown", {}); await wait(50); letGo();
  check("a quick tap only says to hold it; nothing listens", toast() === "Hold to talk." && recs.length === 0, toast());

  // 2. hold and talk; Chrome stopping after a pause; let go
  const r1 = await hold();
  check("holding it listens: continuous, words as they come, the phone's language", recs.length === 1 && r1.started === 1
        && r1.continuous === true && r1.interimResults === true && r1.lang === "en-IN", recs.length && [r1.started, r1.lang]);
  check("...the box becomes the blue recording bar, the button the big blue one", byId.composer.className.indexOf("rec") >= 0
        && byId["rec-bar"].hidden === false && b().className === "compose-send rec", [byId.composer.className, b().className]);
  check("...with the slide-left hint and the lock above", byId["rec-hint"].hidden === false && byId["rec-lock"].hidden === false
        && /Slide left to cancel/.test(byId["rec-hint"].textContent), byId["rec-hint"].textContent);
  r1.say("can you check");
  check("your words show as you talk", byId["rec-said"].textContent === "can you check", byId["rec-said"].textContent);
  ctx.pollDetail(); await flush();
  check("a refresh of the chat keeps the recording look", b().className === "compose-send rec" && byId["rec-bar"].hidden === false, b().className);
  r1.end();
  check("Chrome stopping after a pause while you hold: it listens on", r1.started === 2, r1.started);
  r1.say("why the login page");
  check("...keeping what came before", byId["rec-said"].textContent === "can you check why the login page", byId["rec-said"].textContent);
  letGo();
  check("letting go asks the phone for the last words", r1.stopped === 1, r1.stopped);
  r1.say("why the login page shows the old error"); r1.end(); await flush();
  const said = "can you check why the login page shows the old error";
  check("...then they wait in the box, not sent", byId["compose-text"].value === said && prompts.length === 0, byId["compose-text"].value);
  check("...its edge blue", byId["compose-text"].className === "compose-text heard", byId["compose-text"].className);
  check("...the round button the send arrow", b().className === "compose-send ready" && b().disabled === false, b().className);
  check("...and the recording look gone", byId.composer.className.indexOf("rec") < 0 && byId["rec-bar"].hidden === true
        && byId["rec-hint"].hidden === true && byId["rec-lock"].hidden === true, byId.composer.className);
  await wait(1100);
  check("...kept as the chat's draft", savedDrafts.c1 === said, savedDrafts.c1);
  b().onclick(); await flush(); await flush();
  check("Send sends them", prompts.length === 1 && prompts[0].text === said, JSON.stringify(prompts));
  ctx.pollDetail(); await flush();
  check("...and the box is empty again, the mic back", byId["compose-text"].value === "" && b().className === "compose-send mic"
        && byId["compose-text"].className === "compose-text", [byId["compose-text"].value, b().className]);

  // 3. slide left cancels
  const r2 = await hold();
  r2.say("never mind");
  b().fire("pointermove", { clientX: 330, clientY: 880 });
  check("sliding left moves the hint with you", byId["rec-hint"].style.transform === "translateX(-25px)", byId["rec-hint"].style.transform);
  b().fire("pointermove", { clientX: 280, clientY: 880 });
  check("90 px left cancels: nothing listens", r2.aborted === 1 && byId["rec-bar"].hidden === true, r2.aborted);
  letGo(); await flush();
  check("...nothing goes in the box, and letting go sends nothing", byId["compose-text"].value === "" && prompts.length === 1
        && b().className === "compose-send mic", [byId["compose-text"].value, b().className]);
  // 4. slide up locks; a tap finishes; or Cancel
  const r3 = await hold();
  b().fire("pointermove", { clientX: 380, clientY: 800 });
  check("80 px up locks it: a tick on the blue button, Cancel in the hint's place, no lock", b().className === "compose-send rec locked"
        && byId["rec-lock"].hidden === true && byId["rec-hint"].textContent === "Cancel", [b().className, byId["rec-hint"].textContent]);
  letGo();
  check("...letting go then keeps it listening", r3.stopped === 0 && byId["rec-bar"].hidden === false);
  r3.say("please also check the footer");
  b().fire("pointerdown", {}); letGo();
  check("...a tap on it finishes", r3.stopped === 1, r3.stopped);
  r3.end(); await flush();
  check("...and the words wait in the box", byId["compose-text"].value === "please also check the footer", byId["compose-text"].value);
  type("");
  const r4 = await hold();
  b().fire("pointermove", { clientX: 380, clientY: 790 }); letGo();
  r4.say("scrap this");
  byId["rec-hint"].onclick(); await flush();
  check("locked, Cancel stops it and nothing goes in the box", r4.aborted === 1 && byId["compose-text"].value === ""
        && byId["rec-bar"].hidden === true && b().className === "compose-send mic", [r4.aborted, b().className]);

  // 5. Chrome on Android repeating itself
  check("a phrase sent again, longer, is kept once", ctx.heardText([[{ transcript: "hello" }], [{ transcript: "hello world" }]]) === "hello world");
  check("...separate phrases are joined", ctx.heardText([[{ transcript: "hello" }], [{ transcript: " world" }]]) === "hello world");

  // 6. the mic refused; leaving the chat while talking
  await hold();
  recs[recs.length - 1].fail("not-allowed");
  check("the phone refusing the mic: a short note, and the box as it was", toast() === "The phone didn't let this page use the mic."
        && byId["rec-bar"].hidden === true && b().className === "compose-send mic", toast());
  letGo();
  const r6 = await hold();
  r6.say("half a thought");
  ctx.closeDetail(); await flush();
  check("leaving the chat while talking stops listening", r6.aborted === 1 && byId["rec-bar"].hidden === true, r6.aborted);
  ctx.openDetail("c1"); await flush(); await flush();
  check("...and keeps nothing", byId["compose-text"].value === "", byId["compose-text"].value);

  // 7. two minutes at most; no last word after letting go
  ctx.TALK_MAX_MS = 300;
  const r7 = await hold();
  r7.say("a long one");
  await wait(400);
  check("two minutes up: it stops by itself", r7.stopped === 1, r7.stopped);
  r7.end(); await flush();
  check("...and the words wait in the box", byId["compose-text"].value === "a long one", byId["compose-text"].value);
  letGo(); await flush();
  check("...letting go afterwards sends nothing", prompts.length === 1, prompts.length);
  type(""); ctx.TALK_MAX_MS = 120000; ctx.TALK_END_MS = 100;
  const r8 = await hold();
  r8.say("short");
  letGo(); await wait(200);
  check("no last word from the phone after letting go: what came is kept", byId["compose-text"].value === "short", byId["compose-text"].value);
  type("");

  // 8. no mic where a page can't listen
  win.isSecureContext = false; ctx.updateSendButton();
  check("on the home address (http): a greyed arrow, no mic", b().className === "compose-send idle" && b().disabled === true, b().className);
  const n0 = recs.length;
  b().fire("pointerdown", {}); await wait(260); letGo();
  check("...and holding it does nothing", recs.length === n0, recs.length - n0);
  win.isSecureContext = true; delete win.SpeechRecognition; ctx.updateSendButton();
  check("...nor in a browser without speech recognition", b().className === "compose-send idle", b().className);
  win.SpeechRecognition = FakeRec; ctx.updateSendButton();
  // 9. the paperclip's sheet
  const clicks = { doc: 0, cam: 0 };
  byId["doc-input"].click = () => { clicks.doc++; }; byId["cam-input"].click = () => { clicks.cam++; };
  byId.clip.onclick();
  check("the paperclip opens its sheet", byId["att-sheet"].hidden === false && byId["att-scrim"].hidden === false);
  byId["att-scrim"].onclick();
  check("...a tap outside it closes it", byId["att-sheet"].hidden === true && byId["att-scrim"].hidden === true);
  byId.clip.onclick(); byId.clip.onclick();
  check("...so does the paperclip again", byId["att-sheet"].hidden === true);
  byId.clip.onclick(); byId["att-doc"].onclick();
  check("Document opens the phone's file picker", clicks.doc === 1 && byId["att-sheet"].hidden === true, clicks);
  byId.clip.onclick(); byId["att-camera"].onclick();
  check("Camera opens the camera", clicks.cam === 1 && byId["att-sheet"].hidden === true, clicks);

  // 10. documents wait as chips
  pick("doc-input", [pdf("Q3 report.pdf", 4, 1258291)]); await flush();
  let c = chips()[0];
  check("a PDF waits as a chip: a page with PDF on it", !!c && c.className === "achip adoc" && c.children[0].getAttribute("data-ext") === "PDF",
        c && [c.className, c.children[0].attrs]);
  check("...its name, then its pages and size", !!c && c.children[1].children[0].textContent === "Q3 report.pdf"
        && c.children[1].children[1].textContent === "4 pages \u00B7 1.2 MB", c && c.children[1].textContent);
  check("...the round button the send arrow", b().className === "compose-send ready", b().className);
  check("...and the chat's draft line says a file waits", ctx.picsOf("c1") === "1 file", ctx.picsOf("c1"));
  pick("doc-input", [file("Terms.docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document", 48000)]); await flush();
  c = chips()[1];
  check("a Word file: DOCX on its page, its size, no pages", !!c && c.children[0].getAttribute("data-ext") === "DOCX"
        && c.children[1].children[1].textContent === "47 KB", c && c.children[1].textContent);
  ctx.clearAttachments();
  pick("doc-input", [file("sheet.xlsx", "application/vnd.ms-excel", 1000)]);
  check("a kind that can't be sent: a short note, no chip", toast() === "Only pictures, PDFs, Word and text files." && chips().length === 0, toast());
  pick("doc-input", [pdf("big.pdf", 1, 21 * 1048576)]);
  check("a document over 20 MB: a short note", toast() === "That file is over 20 MB." && chips().length === 0, toast());
  pick("attach-input", [jpg("huge.jpg", 11 * 1048576)]);
  check("a picture over 10 MB: as before", toast() === "That picture is over 10 MB." && chips().length === 0, toast());
  pick("doc-input", [file("notes.md", "", 300), pdf("Q3 report.pdf", 4, 1258291), jpg("shot.jpg", 5000), file("extra.txt", "text/plain", 10)]);
  await flush();
  check("3 files at most, pictures and documents together", chips().length === 3 && toast() === "3 files at most in one message.", [chips().length, toast()]);
  check("...a picture among them still shows itself", chips()[2].className === "achip" && chips()[2].children[0].tagName === "img");
  check("...and the draft line says files", ctx.picsOf("c1") === "3 files", ctx.picsOf("c1"));
  // 11. they go up, then the message names them
  type("what does section 3 say?");
  b().onclick(); await flush(); await flush();
  check("each goes up: documents as plain bytes (text/plain is turned away), a picture as itself", uploads.length === 3
        && uploads[0].type === "application/octet-stream" && uploads[1].type === "application/octet-stream" && uploads[2].type === "image/jpeg",
        uploads.map((u) => u.type));
  const sent = prompts[prompts.length - 1] || {};
  check("...then the message names the three", sent.text === "what does section 3 say?" && JSON.stringify(sent.files) === JSON.stringify(
    [".kiro-phone-uploads/2026-12-17 101500 notes.md", ".kiro-phone-uploads/2026-12-17 101500 Q3 report.pdf", ".kiro-phone-uploads/2026-12-17 101500 shot.jpg"]),
        JSON.stringify(sent));
  check("...and the box empties", chips().length === 0 && byId["compose-text"].value === "", chips().length);

  // 12. in the chat: the document by its name, without the text copy's note
  const up = ".kiro-phone-uploads/2026-12-17 101500 ";
  timeline.push({ id: "m9", who: "you", phone: true, ago: "now", text: "what does section 3 say?\n\n"
    + "Attached from my phone (in this workspace; open them with your file reader):\n"
    + "- " + up + "Q3 report.pdf (read its text copy: " + up + "Q3 report.pdf.txt)\n- " + up + "shot.png" });
  ctx.pollDetail(); await flush();
  const mf = find(byId.timeline, "mfile");
  check("a sent PDF shows by its name, without the note about its text copy", mf.length === 2 && mf[0].className === "mfile doc"
        && mf[0].children[1].textContent === "Q3 report.pdf", mf.map((m) => [m.className, m.textContent]));
  check("...on a page with PDF on it; a picture as before", mf.length === 2 && mf[0].children[0].getAttribute("data-ext") === "PDF"
        && mf[1].className === "mfile" && mf[1].textContent === "shot.png", mf.map((m) => m.className));
  check("...and the words above them stay as typed", ctx.splitAttached(timeline[1].text).text === "what does section 3 say?");

  // 13. the / list (FEATURES #47): type / first and the chat's skills pop up, by name
  const rows = () => find(byId["skill-pop"], "skill-row").map((r) => r.textContent);
  skillsReply = { skills: ["adversarial-review", "brainstorming", "code-cleanup", "other-chats", "ui-design"] };
  type(""); type("/"); await flush();
  check("/ first in the box: the chat's skills pop up, by name", byId["skill-pop"].hidden === false
        && JSON.stringify(rows()) === JSON.stringify(skillsReply.skills.map((n) => "/" + n)), rows());
  check("...asked of the Mac, for this chat", skillCalls.length === 1 && skillCalls[0] === "/api/skills?chat=c1", skillCalls);
  type("/co");
  check("typing narrows it", JSON.stringify(rows()) === '["/code-cleanup"]', rows());
  type("/chat");
  check("...names that start with it come first, then names that have it", JSON.stringify(rows()) === '["/other-chats"]', rows());
  type("/zz");
  check("nothing matches: no list", byId["skill-pop"].hidden === true);
  type("/co");
  find(byId["skill-pop"], "skill-row")[0].onclick(); await flush();
  check("a tap puts /name and a space in the box, and the list goes", byId["compose-text"].value === "/code-cleanup "
        && byId["skill-pop"].hidden === true, byId["compose-text"].value);
  check("...ready to send", b().className === "compose-send ready", b().className);
  type("/code-cleanup look at web/app.js");
  check("past the name: no list", byId["skill-pop"].hidden === true);
  type("look at the /co");
  check("a / later in the message: no list", byId["skill-pop"].hidden === true);
  type("/");
  check("the list is kept a minute: not asked again", skillCalls.length === 1 && byId["skill-pop"].hidden === false, skillCalls.length);
  byId.clip.onclick();
  check("the paperclip's sheet and the list never show together", byId["skill-pop"].hidden === true && byId["att-sheet"].hidden === false);
  byId["att-scrim"].onclick(); type("/");
  ctx.closeDetail(); await flush();
  check("leaving the chat closes the list", byId["skill-pop"].hidden === true);
  ctx.openDetail("c1"); await flush(); await flush();
  skillsReply = null; ctx.skillsBy = {};
  type(""); type("/"); await flush();
  check("an older Mac without the list: nothing pops up", byId["skill-pop"].hidden === true && skillCalls.length === 2, skillCalls.length);
  type("");

  console.log(fails ? "FAILED: " + fails : "PASS");
  process.exit(fails ? 1 : 0);
})().catch((e) => { console.log("FAIL  crashed: " + (e && e.stack || e)); process.exit(1); });
