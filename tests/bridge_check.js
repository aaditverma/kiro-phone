// The bridge's Stop and Restore against a fake Kiro agent (13 Dec 2026). Loads extension/extension.js with a fake
// `vscode` module and a fake agent WebSocket on 127.0.0.1, then checks the exact messages the agent receives:
// Stop's session/cancel must be a notification (no id) - Kiro's router ignores it as a cancel otherwise - and a
// Restore cancels, asks for the revert, then redraws the chat in this window with a source. Nothing real is touched.
// Run: node tests/bridge_check.js
"use strict";
const http = require("http");
const crypto = require("crypto");
const path = require("path");
const Module = require("module");

let pass = 0;
const fails = [];
function check(name, ok, info) {
  if (ok) { pass++; console.log("ok    " + name); } else { fails.push(name); console.log("FAIL  " + name + (info !== undefined ? "  -> " + JSON.stringify(info).slice(0, 300) : "")); }
}

// ---- a fake agent: accepts the WebSocket upgrade, records every message, answers requests ----
const got = [];
let revertReply = { result: {} };
const agent = http.createServer();
agent.on("upgrade", (req, socket) => {
  const accept = crypto.createHash("sha1").update(req.headers["sec-websocket-key"] + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").digest("base64");
  socket.write("HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: " + accept + "\r\n\r\n");
  let buf = Buffer.alloc(0);
  const send = (obj) => {
    const p = Buffer.from(JSON.stringify(obj));
    const head = p.length < 126 ? Buffer.from([0x81, p.length]) : Buffer.from([0x81, 126, p.length >> 8, p.length & 255]);
    socket.write(Buffer.concat([head, p]));
  };
  socket.on("data", (d) => {
    buf = Buffer.concat([buf, d]);
    for (;;) {
      if (buf.length < 2) return;
      const op = buf[0] & 15;
      let len = buf[1] & 127, off = 2;
      if (len === 126) { len = buf.readUInt16BE(2); off = 4; }
      if (buf.length < off + 4 + len) return;
      const mask = buf.slice(off, off + 4);
      const body = Buffer.alloc(len);
      for (let i = 0; i < len; i++) body[i] = buf[off + 4 + i] ^ mask[i & 3];
      buf = buf.slice(off + 4 + len);
      if (op === 8) { socket.end(); return; }
      if (op !== 1) continue;
      const m = JSON.parse(body.toString("utf8"));
      got.push(m);
      if ("id" in m) {
        if (m.method === "initialize") send({ jsonrpc: "2.0", id: m.id, result: { protocolVersion: 1 } });
        else if (/revertMultiple$/.test(m.method)) send(Object.assign({ jsonrpc: "2.0", id: m.id }, revertReply));
        else send({ jsonrpc: "2.0", id: m.id, error: { code: -32601, message: "Method not found" } });
      }
    }
  });
  socket.on("error", () => {});
});

// ---- a fake vscode: the agent list points at the fake agent; record every command ----
const calls = [];
let PORT = 0;
// Kiro's reload answers noClient when the window doesn't match one it knows (13 Dec, live): only "w1" does
let reloadReply = (args) => (args.length === 1 || args[1] === "w1" ? { accepted: true } : { accepted: false, reason: "noClient" });
let createReply = () => ({ sessionId: "sess_new1" });   // Kiro's New Chat (0.1.7)
const fakeVscode = {
  commands: {
    executeCommand: async (id, ...args) => {
      calls.push({ id, args });
      if (id === "kiro.agentRegistry.getAgentEndpoints") return [{ port: PORT, token: "test-token", folders: [{ path: "/w/demo" }], windowId: "w1" }];
      if (id === "kiroAgent.sessions.reload") return reloadReply(args);
      if (id === "kiroAgent.sessions.create") return createReply();
      return undefined;
    },
    getCommands: async () => [], registerCommand: () => ({ dispose() {} }),
  },
  window: { createOutputChannel: () => ({ appendLine() {}, show() {}, dispose() {} }), showInformationMessage() {} },
  workspace: { workspaceFolders: [] },
};
const origLoad = Module._load;
Module._load = function (request, parent, isMain) { return request === "vscode" ? fakeVscode : origLoad.apply(this, arguments); };
process.env.KIRO_PHONE_PORT = "9";                         // nothing listens: the bridge's reports to the server just fail quietly
process.env.KIRO_PHONE_EXTKEY = path.join(__dirname, "no-such-ext-key");
const bridge = require(path.join(__dirname, "..", "extension", "extension.js"));

(async () => {
  await new Promise((r) => agent.listen(0, "127.0.0.1", r));
  PORT = agent.address().port;
  const T = bridge._test;
  check("the bridge exposes its Stop/Restore handler for tests", T && typeof T.handleControl === "function");

  // Stop
  got.length = 0; calls.length = 0;
  await T.handleControl({ id: "j1", kind: "stop", chatId: "sess_demo" });
  const cancel = got.filter((m) => m.method === "session/cancel");
  check("Stop: the agent gets initialize first", got.length && got[0].method === "initialize" && "id" in got[0], got.map((m) => m.method));
  check("Stop: one session/cancel for the chat", cancel.length === 1 && cancel[0].params && cancel[0].params.sessionId === "sess_demo", cancel);
  check("Stop: the cancel is a notification (no id), so Kiro's router runs it as a cancel", cancel.length === 1 && !("id" in cancel[0]), cancel);

  // Restore
  got.length = 0; calls.length = 0;
  await T.handleControl({ id: "j2", kind: "restore", chatId: "sess_demo", messageId: "u1" });
  const methods = got.map((m) => m.method);
  const rv = got.filter((m) => /revertMultiple$/.test(m.method));
  check("Restore: cancel first, as a notification", got.some((m) => m.method === "session/cancel" && !("id" in m)), methods);
  check("Restore: then the revert request, with the chat and the message", rv.length === 1 && "id" in rv[0] && rv[0].params.sessionId === "sess_demo" && rv[0].params.messageId === "u1", rv);
  const reload = calls.filter((c) => c.id === "kiroAgent.sessions.reload");
  check("Restore: then the chat is redrawn, naming the window of the agent that did it", reload.length === 1 && reload[0].args[0] === "sess_demo"
        && reload[0].args[1] === "w1" && reload[0].args[2] === "local", reload);
  // that redraw refused: the bridge tries the chat alone
  got.length = 0; calls.length = 0;
  reloadReply = (args) => (args.length === 1 ? { accepted: true } : { accepted: false, reason: "noClient" });
  await T.handleControl({ id: "j2b", kind: "restore", chatId: "sess_demo", messageId: "u1" });
  const r2 = calls.filter((c) => c.id === "kiroAgent.sessions.reload");
  check("a refused redraw: the bridge tries again with just the chat", r2.length === 2 && r2[1].args.length === 1 && r2[1].args[0] === "sess_demo", r2);

  // a revert the agent refuses: no redraw
  got.length = 0; calls.length = 0;
  revertReply = { error: { code: -32000, message: "Session not found" } };
  await T.handleControl({ id: "j3", kind: "restore", chatId: "sess_other", messageId: "u9" });
  check("a refused revert: no redraw", !calls.some((c) => c.id === "kiroAgent.sessions.reload"), calls.map((c) => c.id));

  // a new chat from the phone (0.1.7): Kiro's own New Chat, then the window shows it, then the first message
  calls.length = 0;
  T.settle(10);
  await T.handleCreate({ id: "j4", kind: "create", chatId: "", text: "plan a dark mode" });
  const ids = calls.map((c) => c.id);
  check("a new chat: Kiro's own New Chat first", ids[0] === "kiroAgent.sessions.create", ids);
  check("...then the window shows it", calls.some((c) => c.id === "kiroAgent.viewSession" && c.args[0] === "sess_new1"), calls);
  const sp = calls.filter((c) => c.id === "kiroAgent.sessions.sendPrompt");
  check("...then the first message goes into that chat", sp.length === 1 && sp[0].args[0] === "sess_new1"
        && sp[0].args[1] === "plan a dark mode", sp);
  check("...in that order", ids.indexOf("kiroAgent.viewSession") < ids.indexOf("kiroAgent.sessions.sendPrompt"), ids);
  calls.length = 0;
  createReply = () => { throw new Error("no window"); };
  await T.handleCreate({ id: "j5", kind: "create", chatId: "", text: "x" });
  check("Kiro couldn't start one: no message goes anywhere", !calls.some((c) => c.id === "kiroAgent.sessions.sendPrompt"), calls.map((c) => c.id));

  agent.close();
  console.log(fails.length ? "\n" + fails.length + " FAILED" : "\nALL PASSED");
  process.exit(fails.length ? 1 : 0);
})().catch((e) => { console.log("FAIL  crashed: " + (e && e.stack || e)); process.exit(1); });
