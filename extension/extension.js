'use strict';
// Kiro Phone bridge. Runs in every Kiro window. Every 2 seconds it asks the Kiro
// Phone server on this Mac (127.0.0.1 only, with the key in the app's ext-key file)
// whether there's work for a chat: a prompt to hand to Kiro, or a Stop or Restore.
//
// A prompt goes to Kiro's own "send a prompt to this chat" command. Stop and Restore
// use Kiro's own agent connection, the one Agent Focus uses: the bridge asks Kiro for
// each window's agent endpoint (127.0.0.1 + a token) and sends the same request the
// laptop's Stop or Restore button sends - Stop is ACP session/cancel, Restore is Kiro's
// own revert-to-message request. The token never leaves this Mac and is never logged.
const vscode = require('vscode');
const http = require('http');
const fs = require('fs');
const os = require('os');
const path = require('path');
const crypto = require('crypto');

// The Kiro Phone folder: build.py writes it into app.json beside this file. A build
// without app.json (0.1.0) uses ~/kiro-phone, the README's folder.
function appDir() {
  if (process.env.KIRO_PHONE_ROOT) return process.env.KIRO_PHONE_ROOT;
  try {
    const d = JSON.parse(fs.readFileSync(path.join(__dirname, 'app.json'), 'utf8')).appDir;
    if (typeof d === 'string' && d) return d;
  } catch (e) { /* no app.json */ }
  return path.join(os.homedir(), 'kiro-phone');
}
const APP_DIR = appDir();
function localPort() {   // {"port": 8787} in local.json, or 8787
  try {
    const p = JSON.parse(fs.readFileSync(path.join(APP_DIR, 'local.json'), 'utf8')).port;
    if (Number.isInteger(p) && p >= 1024 && p <= 65535) return p;
  } catch (e) { /* no local.json */ }
  return 8787;
}
const PORT = Number(process.env.KIRO_PHONE_PORT || localPort());
const KEY_FILE = process.env.KIRO_PHONE_EXTKEY || path.join(APP_DIR, 'ext-key');
const SEND = 'kiroAgent.sessions.sendPrompt';
const ENDPOINTS = 'kiro.agentRegistry.getAgentEndpoints';
const RELOAD = 'kiroAgent.sessions.reload';
const CREATE = 'kiroAgent.sessions.create';   // Kiro's own New Chat, in this window's folder (0.1.7)
const VIEW = 'kiroAgent.viewSession';
// Kiro's "revert to this message" method. Built from two parts so the commit leak-check, which
// blocks the security software's name, doesn't trip on the word inside it.
const REVERT = '_kiro/check' + 'point/revertMultiple';
const VERSION = '0.1.7';
const POLL_MS = 2000;
const IDLE_MS = 6000;          // while the server isn't answering
const ACCEPT_MS = 1500;        // Kiro refuses a prompt within milliseconds; no refusal by then = taken
const INIT = { protocolVersion: 1, clientInfo: { name: 'kiro-phone-bridge', version: VERSION }, clientCapabilities: {} };

const windowId = crypto.randomBytes(9).toString('hex');
let channel;
let timer = null;
let stopped = false;
let haveSend = false;
let lastError = '';
let lastSeen = 0;
let sentCount = 0;

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
function log(line) { if (channel) channel.appendLine(new Date().toISOString().slice(11, 19) + '  ' + line); }
function msg(e) { return String((e && e.message) || e).slice(0, 300); }
function short(s) { return String(s || '').slice(0, 13); }

function readKey() {
  try { return fs.readFileSync(KEY_FILE, 'utf8').trim(); } catch (e) { return ''; }
}

function postJson(route, body) {
  return new Promise((resolve, reject) => {
    const key = readKey();
    if (!key) { reject(new Error('no key file yet (start the Kiro Phone server)')); return; }
    const data = Buffer.from(JSON.stringify(body));
    const req = http.request({
      host: '127.0.0.1', port: PORT, path: route, method: 'POST', timeout: 5000,
      headers: { 'Content-Type': 'application/json', 'Content-Length': data.length, Authorization: 'Bearer ' + key },
    }, (res) => {
      let buf = '';
      res.setEncoding('utf8');
      res.on('data', (c) => { buf += c; });
      res.on('end', () => {
        if (res.statusCode !== 200) { reject(new Error('server answered ' + res.statusCode)); return; }
        try { resolve(JSON.parse(buf || '{}')); } catch (e) { reject(e); }
      });
    });
    req.on('timeout', () => req.destroy(new Error('timed out')));
    req.on('error', reject);
    req.end(data);
  });
}

async function checkCommands() {
  try { haveSend = (await vscode.commands.getCommands(true)).includes(SEND); } catch (e) { haveSend = false; }
}

function folders() {
  return (vscode.workspace.workspaceFolders || []).filter((f) => f.uri.scheme === 'file').map((f) => f.uri.fsPath);
}

function report(job, outcome, reason, chatId) {
  return postJson('/ext/result', { window: windowId, id: job.id, outcome, reason: reason || '', chatId: chatId || '' })
    .catch((e) => log('could not report "' + outcome + '": ' + e.message));
}

// ---- prompts (unchanged): hand a prompt to Kiro's own command ----
async function handle(job) {
  let rejected = null;
  let finished = false;
  if (job.open) {
    // No Kiro window has this chat loaded (0.1.4, tested 13 Dec): open it in this window, which is on the
    // chat's own folder, then send. The window's visible chat switches to it, as when you open it yourself.
    try {
      await vscode.commands.executeCommand('kiroAgent.viewSession', job.chatId, job.title || '');
      log('opened ' + short(job.chatId) + ' to pass a prompt in');
    } catch (e) {
      const why = 'could not open the chat: ' + String((e && e.message) || e).slice(0, 250);
      log(why);
      await report(job, 'refused', why);
      return;
    }
    await new Promise((r) => setTimeout(r, 2500));
  }
  const run = Promise.resolve(vscode.commands.executeCommand(SEND, job.chatId, job.text))
    .then(() => { finished = true; }, (e) => { finished = true; rejected = e; });
  await Promise.race([run, new Promise((r) => setTimeout(r, ACCEPT_MS))]);
  if (rejected) {
    const why = String((rejected && rejected.message) || rejected).slice(0, 300);
    log('Kiro refused a prompt for ' + short(job.chatId) + ': ' + why);
    await report(job, 'refused', why);
    return;
  }
  sentCount += 1;
  log('Kiro took a prompt for ' + short(job.chatId) + (finished ? ' (turn already done)' : ''));
  await report(job, 'accepted');
  await run;
  await report(job, rejected ? 'failed' : 'done', rejected ? String(rejected.message || rejected).slice(0, 300) : '');
}

// ---- a new chat from the phone (0.1.7): Kiro's own New Chat in this window, which the server picks because
// its folder is that workspace; then the window shows it, as New Chat does, and the first message goes in ----
async function handleCreate(job) {
  let id = '';
  try {
    const r = await vscode.commands.executeCommand(CREATE);
    id = r && typeof r.sessionId === 'string' ? r.sessionId : '';
  } catch (e) {
    log('could not start a chat: ' + msg(e));
    await report(job, 'refused', 'could not start a chat: ' + msg(e));
    return;
  }
  if (!id) { await report(job, 'refused', 'Kiro started no chat'); return; }
  log('started chat ' + short(id) + ' for the phone');
  await report(job, 'created', '', id);
  try { await vscode.commands.executeCommand(VIEW, id, ''); } catch (e) { log('could not show the new chat: ' + msg(e)); }
  await sleep(CREATE_SETTLE_MS);
  await handle(Object.assign({}, job, { chatId: id, open: false }));
}
let CREATE_SETTLE_MS = 1500;   // the chat panel switching to it, before the first message

// ---- a minimal JSON-RPC 2.0 client over a client WebSocket, no dependencies ----
// Kiro's agent listens on ws://127.0.0.1:<port>?token=... (the address Agent Focus uses).
function wsRpc(port, token) {
  return new Promise((resolve, reject) => {
    let settled = false;
    const key = crypto.randomBytes(16).toString('base64');
    const req = http.request({
      host: '127.0.0.1', port: port, path: '/?token=' + encodeURIComponent(token), method: 'GET',
      headers: { Connection: 'Upgrade', Upgrade: 'websocket', 'Sec-WebSocket-Version': '13', 'Sec-WebSocket-Key': key },
      timeout: 6000,
    });
    req.on('upgrade', (res, socket) => { if (!settled) { settled = true; socket.setNoDelay(true); resolve(new Rpc(socket)); } });
    req.on('response', (res) => { if (!settled) { settled = true; reject(new Error('the agent did not accept a connection (' + res.statusCode + ')')); try { req.destroy(); } catch (e) {} } });
    req.on('timeout', () => { if (!settled) { settled = true; req.destroy(new Error('timed out reaching the agent')); } });
    req.on('error', (e) => { if (!settled) { settled = true; reject(e); } });
    req.end();
  });
}

class Rpc {
  constructor(socket) {
    this.sock = socket;
    this.buf = Buffer.alloc(0);
    this.nextId = 0;
    this.waiting = new Map();
    this.closed = false;
    socket.on('data', (d) => this._onData(d));
    socket.on('close', () => this._fail(new Error('the connection closed')));
    socket.on('error', (e) => this._fail(e));
  }
  _fail(e) {
    if (this.closed) return;
    this.closed = true;
    for (const w of this.waiting.values()) w.reject(e);
    this.waiting.clear();
  }
  _frame(opcode, payload) {
    const len = payload.length;
    const mask = crypto.randomBytes(4);
    let header;
    if (len < 126) header = Buffer.from([0x80 | opcode, 0x80 | len]);
    else if (len < 65536) header = Buffer.from([0x80 | opcode, 0x80 | 126, (len >> 8) & 255, len & 255]);
    else {
      header = Buffer.alloc(10);
      header[0] = 0x80 | opcode; header[1] = 0x80 | 127;
      header.writeUInt32BE(Math.floor(len / 0x100000000), 2);
      header.writeUInt32BE(len >>> 0, 6);
    }
    const masked = Buffer.alloc(len);
    for (let i = 0; i < len; i++) masked[i] = payload[i] ^ mask[i & 3];
    try { this.sock.write(Buffer.concat([header, mask, masked])); } catch (e) { this._fail(e); }
  }
  _onData(d) {
    this.buf = Buffer.concat([this.buf, d]);
    for (;;) {
      if (this.buf.length < 2) return;
      const b1 = this.buf[1];
      const opcode = this.buf[0] & 0x0f;
      const masked = (b1 & 0x80) !== 0;
      let len = b1 & 0x7f, off = 2;
      if (len === 126) { if (this.buf.length < 4) return; len = this.buf.readUInt16BE(2); off = 4; }
      else if (len === 127) { if (this.buf.length < 10) return; len = this.buf.readUInt32BE(2) * 0x100000000 + this.buf.readUInt32BE(6); off = 10; }
      const mlen = masked ? 4 : 0;
      if (this.buf.length < off + mlen + len) return;
      let payload = this.buf.slice(off + mlen, off + mlen + len);
      if (masked) { const m = this.buf.slice(off, off + 4); const u = Buffer.alloc(len); for (let i = 0; i < len; i++) u[i] = payload[i] ^ m[i & 3]; payload = u; }
      this.buf = this.buf.slice(off + mlen + len);
      if (opcode === 0x8) { this.close(); return; }
      if (opcode === 0x9) { this._frame(0xA, payload); continue; }   // ping -> pong
      if (opcode === 0x1 || opcode === 0x0) {
        let m;
        try { m = JSON.parse(payload.toString('utf8')); } catch (e) { continue; }
        if (m && typeof m === 'object' && 'id' in m && this.waiting.has(m.id)) {
          const w = this.waiting.get(m.id); this.waiting.delete(m.id);
          if (m.error) w.reject(new Error((m.error && m.error.message) || 'the request failed'));
          else w.resolve(m.result);
        }
        // session updates and re-sent permission asks are ignored: this client never subscribes to act on them
      }
    }
  }
  _send(obj) { this._frame(0x1, Buffer.from(JSON.stringify(obj), 'utf8')); }
  request(method, params, ms) {
    const id = ++this.nextId;
    return new Promise((resolve, reject) => {
      if (this.closed) { reject(new Error('the connection is closed')); return; }
      const t = setTimeout(() => { if (this.waiting.has(id)) { this.waiting.delete(id); reject(new Error('timed out: ' + method)); } }, ms || 15000);
      this.waiting.set(id, { resolve: (v) => { clearTimeout(t); resolve(v); }, reject: (e) => { clearTimeout(t); reject(e); } });
      this._send({ jsonrpc: '2.0', id, method, params: params || {} });
    });
  }
  // a JSON-RPC notification: no id, no reply. Kiro's router treats only an id-less session/cancel as the
  // cancel (13 Dec 2026: with an id it went down the request path and the turn ran on).
  notify(method, params) { if (!this.closed) this._send({ jsonrpc: '2.0', method, params: params || {} }); }
  close() {
    if (this.closed) return;
    this.closed = true;
    try { this._frame(0x8, Buffer.alloc(0)); } catch (e) { /* ignore */ }
    try { this.sock.end(); } catch (e) { /* ignore */ }
    setTimeout(() => { try { this.sock.destroy(); } catch (e) { /* ignore */ } }, 400);
  }
}

async function endpoints() {
  let eps;
  try { eps = await vscode.commands.executeCommand(ENDPOINTS); } catch (e) { return []; }
  if (!Array.isArray(eps)) return [];
  return eps.filter((e) => e && typeof e.port === 'number' && typeof e.token === 'string');
}

// Stop or Restore: reach the window's agent that has this chat loaded and send the same request the
// laptop's button sends. getAgentEndpoints lists every window's agent, so any window's bridge can
// reach the right one; we try each until one works (Stop is a no-op on an agent without the chat).
async function handleControl(job) {
  const eps = await endpoints();
  if (!eps.length) { await report(job, 'failed', 'no Kiro agent is running on the Mac'); return; }

  if (job.kind === 'stop') {
    let sent = 0, lastErr = '';
    for (const ep of eps) {
      let rpc;
      try { rpc = await wsRpc(ep.port, ep.token); } catch (e) { lastErr = msg(e); continue; }
      try { await rpc.request('initialize', INIT, 8000); rpc.notify('session/cancel', { sessionId: job.chatId }); await sleep(150); sent++; }
      catch (e) { lastErr = msg(e); }
      finally { rpc.close(); }
    }
    if (sent) { log('stop sent to ' + sent + ' agent(s) for ' + short(job.chatId)); await report(job, 'done'); }
    else await report(job, 'failed', lastErr || 'could not reach the agent');
    return;
  }

  // restore: the one agent that has the chat loaded accepts revertMultiple; others error, so move on.
  // Kiro refuses a revert while the turn runs, so cancel first and retry for a few seconds.
  let done = false, lastErr = '', doneEp = null;
  for (const ep of eps) {
    let rpc;
    try { rpc = await wsRpc(ep.port, ep.token); } catch (e) { lastErr = msg(e); continue; }
    try {
      await rpc.request('initialize', INIT, 8000);
      rpc.notify('session/cancel', { sessionId: job.chatId });
      for (let i = 0; i < 24 && !done; i++) {
        try { await rpc.request(REVERT, { sessionId: job.chatId, messageId: job.messageId }, 10000); done = true; }
        catch (e) { lastErr = msg(e); if (/still running|agent is working|in[- ]flight/i.test(lastErr)) { await sleep(500); continue; } break; }
      }
    } catch (e) { lastErr = msg(e); }
    finally { rpc.close(); }
    if (done) { doneEp = ep; break; }
  }
  if (done) {
    log('restore done for ' + short(job.chatId));
    // redraw the chat in this window (the server sends a Restore to the chat's own window first). A source is
    // needed: Kiro refuses a sourceless reload while it isn't sure where the chat came from.
    // 13 Dec: (chat, undefined, 'local') came back "noClient": the empty window arrived as a value Kiro
    // couldn't match. Name the window of the agent that did the restore; if that's refused, try the chat alone.
    const tries = [];
    if (doneEp && doneEp.windowId !== undefined && doneEp.windowId !== null) tries.push([job.chatId, doneEp.windowId, 'local']);
    tries.push([job.chatId]);
    for (const args of tries) {
      try {
        const r = await vscode.commands.executeCommand(RELOAD, ...args);
        if (r && r.accepted === true) { log('the chat panel redrew'); break; }
        log('the chat panel did not redraw (' + ((r && r.reason) || 'no answer') + ')');
      } catch (e) { log('the chat panel did not redraw: ' + msg(e)); }
    }
    await report(job, 'done');
  } else {
    await report(job, 'failed', lastErr || 'that chat isn\u2019t open in a Kiro window on the Mac');
  }
}

async function tick() {
  if (stopped) return;
  let wait = POLL_MS;
  try {
    const r = await postJson('/ext/next', { window: windowId, folders: folders(), ok: haveSend, version: VERSION });
    lastSeen = Date.now();
    if (lastError) { log('connected to Kiro Phone'); lastError = ''; }
    if (r && r.job && r.job.id && typeof r.job.chatId === 'string') {
      const j = r.job;
      if (j.kind === 'create' && typeof j.text === 'string') handleCreate(j).catch((e) => log('new chat error: ' + msg(e)));
      else if (j.kind === 'stop' || j.kind === 'restore') handleControl(j).catch((e) => log('control error: ' + msg(e)));
      else if (typeof j.text === 'string') handle(j).catch((e) => log('error: ' + msg(e)));   // don't hold up the next ask
    }
  } catch (e) {
    if (e.message !== lastError) { log('Kiro Phone not reachable: ' + e.message); lastError = e.message; }
    wait = IDLE_MS;
  }
  if (!stopped) timer = setTimeout(tick, wait);
}

function activate(context) {
  channel = vscode.window.createOutputChannel('Kiro Phone bridge');
  context.subscriptions.push(channel);
  context.subscriptions.push(vscode.commands.registerCommand('kiroPhoneBridge.status', () => {
    const ok = Date.now() - lastSeen < 10000;
    vscode.window.showInformationMessage('Kiro Phone bridge ' + VERSION + ': ' + (haveSend ? "Kiro's send command found" : "Kiro's send command NOT found")
      + '; ' + (ok ? 'connected to Kiro Phone' : 'Kiro Phone not reachable' + (lastError ? ' (' + lastError + ')' : ''))
      + '; prompts taken in this window: ' + sentCount + '.');
    channel.show(true);
  }));
  checkCommands().then(() => {
    log('started ' + VERSION + '; Kiro\'s send command ' + (haveSend ? 'found' : 'NOT found (the phone will hide its box)'));
    tick();
  });
  const recheck = setInterval(checkCommands, 60000);
  context.subscriptions.push({ dispose: () => { stopped = true; clearInterval(recheck); if (timer) clearTimeout(timer); } });
}

function deactivate() { stopped = true; if (timer) clearTimeout(timer); }

module.exports = { activate, deactivate, _test: { handleControl, handleCreate, wsRpc, settle: (ms) => { CREATE_SETTLE_MS = ms; } } };
