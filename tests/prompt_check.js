// Checks the phone's Prompting controls with web/app.js loaded headless (a small DOM
// stub and a fake server; no browser, nothing real is touched): the second footer
// switch, the message box under an open chat, greyed Send while the chat works, the
// notes that take the box's place, a Send that goes and one that doesn't, drafts kept
// per chat, and the "from your phone" label.
// Run: node tests/prompt_check.js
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

const byId = {};
const document = {
  hidden: false,
  body: { scrollHeight: 0, className: "" },
  getElementById: (id) => byId[id] || (byId[id] = new El(id)),
  createElement: (t) => new El("", t),
  createTextNode: (t) => { const e = new El("", "#text"); e.textContent = t; return e; },
  createDocumentFragment: () => new El("", "#fragment"),
  addEventListener() {},
};
// starting hidden, as in index.html
byId.composer = new El("composer"); byId.composer.hidden = true;
const store = { kp_project: "mn" };
const localStorage = { getItem: (k) => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); } };

const server = { on: new Set(), promptOn: new Set(), promptable: new Set(["mn"]) };
const posts = [];
let sendState = { show: "box", can: true, hint: "Goes into this chat on your Mac \u00B7 7 of 10 left today" };
let promptReply = { status: 200, body: { ok: true, left: 6 } };
let detailInterrupted = false;   // the open chat's last turn was interrupted
const savedDrafts = {};   // the fake Mac's drafts.json
const timeline = [
  { id: "1", who: "you", text: "first", ago: "5m ago" },
  { id: "2", who: "kiro", text: "done", ago: "4m ago" },
  { id: "3", who: "you", text: "from the phone", ago: "1m ago", phone: true },
];
const PROJECTS = [{ key: "mn", name: "main", chats: 2, working: 0, needs: 0, approvable: true, left: "no expiry", until: null }];
const stateNow = () => ({ approvals: server.on.size > 0, on: Array.from(server.on), arming: [], pending: [],
                          promptOn: Array.from(server.promptOn), promptable: Array.from(server.promptable), promptLeft: 7 });
function reply(data, status) {
  status = status || 200;
  return Promise.resolve({ ok: status < 400, status, json: () => Promise.resolve(data) });
}
function fetch(url, opts) {
  if (opts && opts.method === "POST") {
    const body = JSON.parse(opts.body || "{}");
    posts.push({ url, body });
    if (url === "/api/prompting") {
      if (body.on && server.promptable.has(body.project) && server.on.has(body.project)) server.promptOn.add(body.project);
      if (!body.on) server.promptOn.delete(body.project);
      return reply({ project: body.project, on: server.promptOn.has(body.project) });
    }
    if (url === "/api/prompt") return promptReply.reject ? Promise.reject(new TypeError("Failed to fetch")) : reply(promptReply.body, promptReply.status);
    if (url === "/api/draft") { if ((body.text || "").trim()) savedDrafts[body.chatId] = body.text; else delete savedDrafts[body.chatId]; return reply({ ok: true }); }
    return reply({});
  }
  if (url === "/api/projects") return reply({ projects: PROJECTS.map((p) => Object.assign({}, p, { on: server.on.has(p.key) })) });
  if (url.indexOf("/api/chats") === 0) return reply({ chats: [], folders: [], project: { key: "mn", approvable: true, left: "no expiry" }, state: stateNow() });
  if (url.indexOf("/api/chat?") === 0) {
    const id = decodeURIComponent(url.split("id=")[1]);
    return reply({ id, title: "chat " + id, state: "idle", ago: "1m ago", timeline, project: "mn", projectName: "main", send: sendState,
                   draft: savedDrafts[id] || "", canStop: false, canRestore: true, interrupted: detailInterrupted });
  }
  if (url === "/api/state") return reply(stateNow());
  return Promise.reject(new Error("unexpected " + url));
}

const ctx = vm.createContext({
  document, localStorage, fetch, console,
  window: { scrollTo() {}, innerHeight: 800, scrollY: 0, location: { reload() {} } },
  setInterval: () => 1, clearInterval() {}, setTimeout, clearTimeout,
});
vm.runInContext(fs.readFileSync(path.join(__dirname, "..", "web", "app.js"), "utf8"), ctx, { filename: "app.js" });

const flush = () => new Promise((r) => setTimeout(r, 30));
const pr = () => byId["pr-switch"];
const prOn = () => pr().className.indexOf(" on") >= 0;
const fails = [];
function check(name, ok, info) {
  console.log((ok ? "PASS " : "FAIL ") + name + (ok || info == null ? "" : "  [" + info + "]"));
  if (!ok) fails.push(name);
}
function type(s) { byId["compose-text"].value = s; byId["compose-text"].fire("input"); }

(async () => {
  await flush();
  // 1. approvals off: Prompting greyed out, tapping does nothing
  check("approvals off: Prompting greyed out", pr().disabled === true && !prOn(), pr().className);
  check("approvals off: its label faint", byId["pr-label"].className.indexOf("faint") >= 0, byId["pr-label"].className);
  pr().onclick(); await flush();
  check("greyed switch: tap sends nothing", posts.length === 0, JSON.stringify(posts));

  // 2. approvals on: Prompting can be switched on
  server.on.add("mn"); ctx.pollState(); await flush();
  check("approvals on: Prompting enabled, still off", pr().disabled === false && !prOn(), pr().className);
  pr().onclick(); await flush();
  const p1 = posts[posts.length - 1] || {};
  check("tap switches Prompting on for this workspace", p1.url === "/api/prompting" && p1.body.project === "mn" && p1.body.on === true, JSON.stringify(p1));
  check("switch shows on", prOn(), pr().className);

  // 3. not enabled on the Mac: greyed out even with approvals on
  server.promptable.delete("mn"); server.promptOn.delete("mn"); ctx.pollState(); await flush();
  check("not enabled on the Mac: greyed out", pr().disabled === true, pr().className);
  server.promptable.add("mn"); server.promptOn.add("mn"); ctx.pollState(); await flush();

  // 4. open a chat: the box, Send off until you type
  ctx.openDetail("c1"); await flush();
  check("open chat: the box shows", byId.composer.hidden === false && byId["compose-box"].hidden === false, byId.composer.hidden);
  check("body marked composing (room for the box)", document.body.className === "composing", document.body.className);
  check("no line under the box (the page never builds a hint)", !("compose-hint" in byId));
  check("the prompts left show beside Prompting, and nothing else", byId["pr-desc"].textContent === "7 prompts left", byId["pr-desc"].textContent);
  check("empty box where the phone can't listen (no speech here): a greyed arrow", byId["compose-send"].className.indexOf("idle") >= 0 && byId["compose-send"].disabled === true, byId["compose-send"].className);
  type("fix the README");
  check("typing turns Send on", byId["compose-send"].disabled === false);
  check("typing turns it into the send arrow", byId["compose-send"].className.indexOf("ready") >= 0, byId["compose-send"].className);
  // pictures come from the paperclip's sheet now; holding the arrow opens nothing (and a hold never sends)
  let picks = 0; byId["attach-input"].click = () => { picks++; };
  byId.clip.onclick();
  check("the paperclip opens its sheet", byId["att-sheet"].hidden === false && byId["att-scrim"].hidden === false);
  byId["att-photos"].onclick();
  check("...Photos opens the picture picker and closes the sheet", picks === 1 && byId["att-sheet"].hidden === true, String(picks));
  byId["compose-send"].fire("pointerdown"); await new Promise((r) => setTimeout(r, 650));
  byId["compose-send"].fire("pointerup");
  check("holding the arrow opens nothing", picks === 1, String(picks));
  const sentBefore = posts.filter((p) => p.url === "/api/prompt").length;
  byId["compose-send"].onclick(); await flush();
  check("...and the tap that ends a hold does not send", posts.filter((p) => p.url === "/api/prompt").length === sentBefore);

  // 5. Send goes: posted, box cleared, toast
  byId["compose-send"].onclick(); await flush();
  const p2 = posts[posts.length - 1] || {};
  check("Send posts the chat and the text", p2.url === "/api/prompt" && p2.body.chatId === "c1" && p2.body.text === "fix the README", JSON.stringify(p2));
  check("after it goes the box is cleared", byId["compose-text"].value === "", byId["compose-text"].value);
  check("no toast says it went to the Mac (the cleared box and the new bubble are the sign)", !byId.toast || byId.toast.hidden !== false, byId["toast-msg"] ? byId["toast-msg"].textContent : "no toast");

  // 6. the chat is working: Send greyed even with text
  sendState = { show: "box", can: false, hint: "Kiro is working. Send unlocks when it's done." };
  ctx.pollDetail(); await flush();
  type("one more thing");
  check("working: Send greyed with text in the box", byId["compose-send"].disabled === true);
  check("typing a fresh message: the box isn't violet", byId["compose-text"].className === "compose-text", byId["compose-text"].className);
  byId["compose-send"].onclick(); await flush();
  check("working: tapping Send posts nothing", posts.filter((p) => p.url === "/api/prompt").length === 1);

  // 7. a Send the Mac refuses: the reason shows, the draft stays
  sendState = { show: "box", can: true, hint: "Goes into this chat on your Mac \u00B7 6 of 10 left today" };
  ctx.pollDetail(); await flush();
  promptReply = { status: 400, body: { error: "Kiro started working. Try again when it's done." } };
  byId["compose-send"].onclick(); await flush();
  check("refused: the reason shows in a toast", byId.toast.hidden === false && byId["toast-msg"].textContent.indexOf("started working") >= 0,
        byId["toast-msg"].textContent);
  check("refused: the draft stays", byId["compose-text"].value === "one more thing", byId["compose-text"].value);
  promptReply = { reject: true };
  byId["compose-send"].onclick(); await flush();
  check("the Mac unreachable: plain words, not \"Failed to fetch\"", byId["toast-msg"].textContent === "Couldn't reach the Mac. Try again.", byId["toast-msg"].textContent);
  check("...and the draft stays", byId["compose-text"].value === "one more thing", byId["compose-text"].value);
  promptReply = { status: 200, body: { ok: true, left: 5 } };

  // 8. drafts are kept on the Mac, per chat
  ctx.openDetail("c2"); await flush();
  const d1 = posts.filter((p) => p.url === "/api/draft").pop() || {};
  check("leaving a chat saves its draft on the Mac", d1.body && d1.body.chatId === "c1" && d1.body.text === "one more thing", JSON.stringify(d1));
  check("another chat starts with an empty box", byId["compose-text"].value === "", byId["compose-text"].value);
  type("for c2");
  ctx.openDetail("c1"); await flush();
  check("back on the first chat its draft is back from the Mac", byId["compose-text"].value === "one more thing", byId["compose-text"].value);
  check("a draft you left: the box is violet", byId["compose-text"].className.indexOf("draft") >= 0, byId["compose-text"].className);
  check("...and stays violet as you edit it", (type("one more thing!"), byId["compose-text"].className.indexOf("draft") >= 0), byId["compose-text"].className);
  type("");
  check("emptying the box: no longer violet", byId["compose-text"].className === "compose-text", byId["compose-text"].className);
  type("one more thing");

  // 8b. pictures waiting to go stay with their chat while you leave and come back
  ctx.attachments.push({ file: {}, name: "a.jpg", size: 10, url: null });
  ctx.attachments.push({ file: {}, name: "b.jpg", size: 20, url: null });
  ctx.openDetail("c2"); await flush();
  check("another chat starts with no pictures", ctx.attachments.length === 0, String(ctx.attachments.length));
  ctx.openDetail("c1"); await flush();
  check("back on the first chat its two pictures are back", ctx.attachments.length === 2 && ctx.attachments[0].name === "a.jpg", String(ctx.attachments.length));
  ctx.closeDetail(); ctx.openDetail("c1"); await flush();
  check("leaving to the list and coming back keeps them too", ctx.attachments.length === 2, String(ctx.attachments.length));

  // 9. a note instead of the box
  sendState = { show: "note", note: "Prompting isn't enabled for main.", sub: "Enable it on the Mac:", cmd: "prompting enable main" };
  ctx.pollDetail(); await flush();
  check("note: box hidden, note shown", byId["compose-box"].hidden === true && byId["compose-note"].hidden === false);
  check("note: the Mac command is shown", byId["compose-note-cmd"].hidden === false && byId["compose-note-cmd"].textContent === "prompting enable main",
        byId["compose-note-cmd"].textContent);
  sendState = { show: "note", note: "Open this chat on your Mac to send to it.", sub: "Only chats open in a Kiro window can take a message." };
  ctx.pollDetail(); await flush();
  check("note without a command hides the command line", byId["compose-note-cmd"].hidden === true);

  // 9b. holding your message: Copy always, Restore where the Mac allows it
  ctx.pollDetail(); await flush();
  ctx.enterSelect({ id: "3", who: "you", text: "from the phone" });
  check("holding a message opens the bar", byId["msg-actions"].hidden === false);
  check("...with Restore where the Mac allows it", byId["msa-restore"].hidden === false);
  ctx.openRestore();
  check("...and Restore opens its sheet", (byId["restore-sheet"].className || "").indexOf("open") >= 0, byId["restore-sheet"].className);
  ctx.exitSelect();
  // Kiro's reply: holding it offers Copy, never Restore, and Copy takes its whole text
  ctx.enterSelect({ id: "2", who: "kiro", text: "done\n\nsecond line" });
  check("holding Kiro's reply opens the bar", byId["msg-actions"].hidden === false);
  check("...with Copy only: no Restore on Kiro's reply, even where restoring is allowed", byId["msa-restore"].hidden === true);
  ctx.openRestore();
  check("...and the restore sheet can't open from it", (byId["restore-sheet"].className || "").indexOf("open") < 0, byId["restore-sheet"].className);
  check("...Copy takes the reply's whole text", ctx.selMsg && ctx.selMsg.text === "done\n\nsecond line", JSON.stringify(ctx.selMsg));
  ctx.exitSelect();
  const kiroMsg = byId.timeline.children.find((m) => (m.className || "").indexOf("msg kiro") === 0);
  check("Kiro's replies listen for a hold", !!kiroMsg && !!kiroMsg.listeners && !!kiroMsg.listeners.touchstart && !!kiroMsg.attrs && kiroMsg.attrs["data-mid"] === "2",
        kiroMsg && JSON.stringify(Object.keys(kiroMsg.listeners || {})));
  // tapping a held message again lets it go: Kiro's replies and your phone messages alike
  const phoneMsg = byId.timeline.children.find((m) => m.attrs && m.attrs["data-mid"] === "3");
  byId.timeline.getElementsByClassName = (c) => byId.timeline.children.filter((m) => m.classList.contains(c));
  const barOpen = () => byId["msg-actions"].hidden === false;
  const press = (m) => { m.fire("pointerdown"); if (m.listeners.touchstart) m.listeners.touchstart({ touches: [{ clientX: 5, clientY: 5 }] }); };
  const lift = (m) => { if (m.listeners.touchend) m.listeners.touchend({}); m.fire("click"); };
  press(kiroMsg); await new Promise((r) => setTimeout(r, 600));
  check("holding Kiro's reply with a finger opens the bar", barOpen() && ctx.selMsg && ctx.selMsg.id === "2", JSON.stringify(ctx.selMsg));
  lift(kiroMsg);
  check("...and lifting the finger after the hold keeps it open", barOpen() && ctx.selMsg && ctx.selMsg.id === "2", JSON.stringify(ctx.selMsg));
  press(kiroMsg); lift(kiroMsg);
  check("tapping the held Kiro reply again closes the bar", !barOpen() && ctx.selMsg === null, JSON.stringify(ctx.selMsg));
  check("...and takes its blue ring off", !kiroMsg.classList.contains("sel"), kiroMsg.className);
  phoneMsg.fire("pointerdown"); phoneMsg.oncontextmenu({ preventDefault() {} }); phoneMsg.fire("click");
  check("holding your phone message opens the bar, and the click after the hold keeps it", barOpen() && ctx.selMsg && ctx.selMsg.id === "3", JSON.stringify(ctx.selMsg));
  press(phoneMsg); lift(phoneMsg);
  check("tapping your held phone message again closes the bar", !barOpen() && ctx.selMsg === null, JSON.stringify(ctx.selMsg));
  kiroMsg.fire("pointerdown"); kiroMsg.oncontextmenu({ preventDefault() {} }); kiroMsg.fire("click");
  phoneMsg.fire("pointerdown"); phoneMsg.oncontextmenu({ preventDefault() {} }); phoneMsg.fire("click");
  check("holding a second message moves the blue ring: only one is ringed", phoneMsg.classList.contains("sel") && !kiroMsg.classList.contains("sel"),
        kiroMsg.className + " | " + phoneMsg.className);
  press(kiroMsg); lift(kiroMsg);
  check("tapping another message while one is held closes the bar", !barOpen() && ctx.selMsg === null && !phoneMsg.classList.contains("sel"), JSON.stringify(ctx.selMsg));
  press(kiroMsg); lift(kiroMsg);
  check("a tap with nothing held opens nothing", !barOpen() && ctx.selMsg === null, JSON.stringify(ctx.selMsg));
  delete byId.timeline.getElementsByClassName;
  ctx.lastControl = { canStop: false, canRestore: false };
  ctx.enterSelect({ id: "3", who: "you", text: "from the phone" });
  check("where the Mac doesn't allow it: the bar offers Copy only", byId["msg-actions"].hidden === false && byId["msa-restore"].hidden === true);
  ctx.openRestore();
  check("...and the restore sheet can't be opened", (byId["restore-sheet"].className || "").indexOf("open") < 0, byId["restore-sheet"].className);
  ctx.exitSelect();

  // 9c. Interrupted: the bar says so in red, a red note ends the chat, and Resume sends "resume"
  detailInterrupted = true;
  sendState = { show: "box", can: true, hint: "Goes into this chat on your Mac \u00B7 5 of 10 left today" };
  ctx.pollDetail(); await flush();
  const note = byId.timeline.children.find((m) => m.className === "int-note");
  check("Interrupted: the bar is red", byId.sub.className.indexOf("interrupted") >= 0 && byId.sub.textContent.indexOf("Interrupted") === 0, byId.sub.className + " " + byId.sub.textContent);
  check("...a red note ends the chat", !!note && note.textContent.indexOf("Kiro stopped before it was done.") >= 0);
  const go = note && note.children.find((x) => x.className === "int-go");
  check("...with a Resume button where the box can send", !!go && go.textContent === "Resume", go && go.textContent);
  const before = posts.filter((p) => p.url === "/api/prompt").length;
  if (go) { go.onclick(); await flush(); }
  const lastP = posts.filter((p) => p.url === "/api/prompt").pop() || {};
  check("...Resume sends \"resume\" to that chat", posts.filter((p) => p.url === "/api/prompt").length === before + 1
        && lastP.body && lastP.body.text === "resume" && lastP.body.chatId === "c1", JSON.stringify(lastP));
  sendState = { show: "note", note: "Prompting is off here.", sub: "Tap On at the top to switch it on." };
  ctx.pollDetail(); await flush();
  const note2 = byId.timeline.children.find((m) => m.className === "int-note");
  check("...where it can't send: the note without Continue", !!note2 && !note2.children.some((x) => x.className === "int-go"));
  detailInterrupted = false;
  sendState = { show: "box", can: true, hint: "Goes into this chat on your Mac \u00B7 5 of 10 left today" };
  ctx.pollDetail(); await flush();
  check("...not interrupted: no note", !byId.timeline.children.some((m) => m.className === "int-note"));

  // 9d. restoring a message that came with pictures puts the pictures back in the box, not only the words
  const withPics = "look at these\n\nAttached from my phone (in this workspace; open them with your file reader):\n"
    + "- .kiro-phone-uploads/2026-12-17 101500 shot one.png\n- .kiro-phone-uploads/2026-12-17 101501 shot two.jpg";
  const picPaths = [".kiro-phone-uploads/2026-12-17 101500 shot one.png", ".kiro-phone-uploads/2026-12-17 101501 shot two.jpg"];
  const restoreWithPics = async () => {
    ctx.lastControl = { canStop: false, canRestore: true };
    ctx.enterSelect({ id: "3", who: "you", text: withPics, phone: true });
    ctx.doRestore(); await flush();
  };
  await restoreWithPics();
  check("restore with pictures: the words go back in the box", byId["compose-text"].value === "look at these", byId["compose-text"].value);
  check("...and its two pictures go back too (in place of what was attached)", ctx.attachments.length === 2
        && ctx.attachments[0].name === "shot one.png" && ctx.attachments[1].name === "shot two.jpg", JSON.stringify(ctx.attachments.map((a) => a.name)));
  const chip = byId["attach-chips"].children[0];
  check("...as chips in the box, with no made-up size", !!chip && chip.children[1].children.length === 1 && chip.children[1].children[0].textContent === "shot one.png",
        chip && JSON.stringify(chip.children[1].children.map((c) => c.textContent)));
  check("...and Send is ready", byId["compose-send"].className.indexOf("ready") >= 0 && byId["compose-send"].disabled === false, byId["compose-send"].className);
  // a picture deleted on the Mac meanwhile: the Mac refuses, and the restored pictures come off the box
  promptReply = { status: 400, body: { error: "A picture went missing on the Mac. Attach it again." } };
  byId["compose-send"].onclick(); await flush();
  check("a restored picture gone from the Mac: the reason shows", byId["toast-msg"].textContent.indexOf("went missing") >= 0, byId["toast-msg"].textContent);
  check("...and the restored pictures come off the box (the phone has no copy to send)", ctx.attachments.length === 0, String(ctx.attachments.length));
  check("...the words stay", byId["compose-text"].value === "look at these", byId["compose-text"].value);
  promptReply = { status: 200, body: { ok: true, left: 4 } };
  await restoreWithPics();
  const upBefore = posts.filter((p) => p.url.indexOf("/api/upload") === 0).length;
  byId["compose-send"].onclick(); await flush();
  const sentPics = posts.filter((p) => p.url === "/api/prompt").pop() || {};
  check("Send names the same pictures on the Mac again", sentPics.body && sentPics.body.text === "look at these"
        && JSON.stringify(sentPics.body.files) === JSON.stringify(picPaths), JSON.stringify(sentPics.body));
  check("...without sending them up a second time", posts.filter((p) => p.url.indexOf("/api/upload") === 0).length === upBefore);
  check("...and the box empties after it goes", byId["compose-text"].value === "" && ctx.attachments.length === 0, byId["compose-text"].value + " / " + ctx.attachments.length);
  sendState = { show: "box", can: true, hint: "Goes into this chat on your Mac \u00B7 5 of 10 left today" };
  ctx.pollDetail(); await flush();

  // 10. "from your phone"
  const metas = byId.timeline.children.map((m) => (m.children[0] ? m.children[0].children[0].textContent : ""));
  check("a phone message is labelled", metas[2] === "You from your phone", JSON.stringify(metas));
  check("other messages are not", metas[0] === "You" && metas[1] === "Kiro", JSON.stringify(metas));

  // 11. back to the list: the box goes away
  ctx.closeDetail(); await flush();
  check("list view: no box", byId.composer.hidden === true && document.body.className === "", document.body.className);

  // 12. approvals off: Prompting shows off (the server switched it off)
  server.on.delete("mn"); server.promptOn.delete("mn"); ctx.pollState(); await flush();
  check("approvals off: Prompting off and greyed", !prOn() && pr().disabled === true, pr().className);

  console.log(fails.length ? "\n" + fails.length + " FAILED" : "\nALL PASSED");
  process.exit(fails.length ? 1 : 0);
})();
