'use strict';
// Kiro Phone bridge. Runs in every Kiro window. Every 2 seconds it asks the Kiro
// Phone server on this Mac (127.0.0.1 only, with the key in the app's ext-key file)
// whether a prompt from the phone is waiting for a chat. If one is, it hands it to
// Kiro's own "send a prompt to this chat" command and reports what Kiro did.
//
// Only the window that has the chat open can send to it; any other window gets a
// clean refusal from Kiro and the server tries the next window. A busy chat refuses
// too. The bridge never opens a port, never reads chats, and logs no prompt text.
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
const POLL_MS = 2000;
const IDLE_MS = 6000;          // while the server isn't answering
const ACCEPT_MS = 1500;        // Kiro refuses within milliseconds; no refusal by then = it took the prompt

const windowId = crypto.randomBytes(9).toString('hex');
let channel;
let timer = null;
let stopped = false;
let haveSend = false;
let lastError = '';
let lastSeen = 0;
let sentCount = 0;

function log(line) { if (channel) channel.appendLine(new Date().toISOString().slice(11, 19) + '  ' + line); }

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

function report(job, outcome, reason) {
  return postJson('/ext/result', { window: windowId, id: job.id, outcome, reason: reason || '' })
    .catch((e) => log('could not report "' + outcome + '": ' + e.message));
}

async function handle(job) {
  let rejected = null;
  let finished = false;
  const run = Promise.resolve(vscode.commands.executeCommand(SEND, job.chatId, job.text))
    .then(() => { finished = true; }, (e) => { finished = true; rejected = e; });
  await Promise.race([run, new Promise((r) => setTimeout(r, ACCEPT_MS))]);
  if (rejected) {
    const why = String((rejected && rejected.message) || rejected).slice(0, 300);
    log('Kiro refused a prompt for ' + job.chatId.slice(0, 13) + ': ' + why);
    await report(job, 'refused', why);
    return;
  }
  sentCount += 1;
  log('Kiro took a prompt for ' + job.chatId.slice(0, 13) + (finished ? ' (turn already done)' : ''));
  await report(job, 'accepted');
  await run;
  await report(job, rejected ? 'failed' : 'done', rejected ? String(rejected.message || rejected).slice(0, 300) : '');
}

async function tick() {
  if (stopped) return;
  let wait = POLL_MS;
  try {
    const r = await postJson('/ext/next', { window: windowId, folders: folders(), ok: haveSend, version: '0.1.1' });
    lastSeen = Date.now();
    if (lastError) { log('connected to Kiro Phone'); lastError = ''; }
    if (r && r.job && r.job.id && r.job.chatId && typeof r.job.text === 'string') {
      handle(r.job).catch((e) => log('error: ' + e.message));   // don't hold up the next ask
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
    vscode.window.showInformationMessage('Kiro Phone bridge: ' + (haveSend ? "Kiro's send command found" : "Kiro's send command NOT found")
      + '; ' + (ok ? 'connected to Kiro Phone' : 'Kiro Phone not reachable' + (lastError ? ' (' + lastError + ')' : ''))
      + '; prompts taken in this window: ' + sentCount + '.');
    channel.show(true);
  }));
  checkCommands().then(() => {
    log('started; Kiro\'s send command ' + (haveSend ? 'found' : 'NOT found (the phone will hide its box)'));
    tick();
  });
  const recheck = setInterval(checkCommands, 60000);
  context.subscriptions.push({ dispose: () => { stopped = true; clearInterval(recheck); if (timer) clearTimeout(timer); } });
}

function deactivate() { stopped = true; if (timer) clearTimeout(timer); }

module.exports = { activate, deactivate };
