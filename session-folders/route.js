'use strict';

// Opens a conversation on the Agent Focus screen.
//
// Commands only run in the window that registered them, and the command that
// switches Agent Focus to a conversation lives in the Agent Focus window. So a
// click in a normal window writes an open request to a file in the extension's
// global storage and brings Agent Focus to the front. The copy of this
// extension running inside Agent Focus watches that file and opens the
// conversation there. All four Kiro commands below are internal, not a
// documented API.

const fs = require('fs');
const path = require('path');
const vscode = require('vscode');
const { normalisePaths, samePaths } = require('./sessions');

const OPEN_IN_AGENT_FOCUS = 'kiro.standalone.onSessionCreated';
const SHOW_AGENT_FOCUS = 'kiro.toggleStandalone';
const IS_AGENT_FOCUS = 'kiro.isStandaloneWindow';
const GET_ENDPOINTS = 'kiro.agentRegistry.getAgentEndpoints';

const REQUEST_TTL_MS = 60_000;
const PROJECT_WAIT_MS = 90_000;
const COMMAND_WAIT_MS = 20_000;
const POLL_MS = 1_500;

async function isAgentFocusWindow() {
  try {
    return (await vscode.commands.executeCommand(IS_AGENT_FOCUS)) === true;
  } catch {
    return false;
  }
}

async function hasCommand(id) {
  return (await vscode.commands.getCommands(true)).includes(id);
}

/**
 * Whether some Kiro window has the conversation's project open. Agent Focus
 * lists a project's conversations only while that project is open.
 * Returns true when it can't tell, so routing is still attempted.
 */
async function projectIsOpen(target) {
  if (!target.paths.length) return true;
  let endpoints;
  try {
    endpoints = await vscode.commands.executeCommand(GET_ENDPOINTS);
  } catch {
    return true;
  }
  if (!Array.isArray(endpoints)) return true;
  return endpoints.some((e) => {
    const folders = Array.isArray(e && e.folders) ? e.folders.map((f) => f && f.path) : [];
    return samePaths(normalisePaths(folders), target.paths);
  });
}

async function waitFor(check, ms) {
  const end = Date.now() + ms;
  for (;;) {
    if (await check()) return true;
    if (Date.now() >= end) return false;
    await delay(POLL_MS);
  }
}

function delay(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

/** Offers to open a closed project in a new Kiro window. True if it did. */
async function offerToOpenProject(target) {
  if (target.folders.length !== 1) {
    await vscode.window.showWarningMessage(
      `“${target.project}” isn't open in Kiro, so Agent Focus can't show this conversation. Open the project, then try again.`,
      { modal: true },
    );
    return false;
  }
  const choice = await vscode.window.showWarningMessage(
    `“${target.project}” isn't open in Kiro, so Agent Focus can't show this conversation yet.`,
    { modal: true },
    'Open Project',
  );
  if (choice !== 'Open Project') return false;
  await vscode.commands.executeCommand('vscode.openFolder', vscode.Uri.file(target.folders[0]), {
    forceNewWindow: true,
  });
  return true;
}

function toTarget(session) {
  return {
    id: session.id,
    title: session.title,
    folders: session.folders,
    paths: session.paths,
    project: session.project,
  };
}

class Router {
  constructor(dir, log) {
    this.dir = dir;
    this.file = path.join(dir, 'open-request.json');
    this.log = log;
    this.handled = new Set();
  }

  /** Opens `session` on the Agent Focus screen, from whichever window this is. */
  async open(session) {
    const target = toTarget(session);
    if (await isAgentFocusWindow()) {
      await this.showHere(target, { offerToOpen: true });
      return;
    }
    if (!(await hasCommand(SHOW_AGENT_FOCUS))) {
      throw new Error("this Kiro version has no Agent Focus command, so the conversation can't be sent there.");
    }
    if (!(await projectIsOpen(target)) && !(await offerToOpenProject(target))) return;
    await this.writeRequest(target);
    this.log.info(`Sent ${target.id} to Agent Focus`);
    await vscode.commands.executeCommand(SHOW_AGENT_FOCUS);
  }

  async writeRequest(target) {
    await fs.promises.mkdir(this.dir, { recursive: true });
    const request = { ...target, requestId: newRequestId(), at: Date.now() };
    const tmp = `${this.file}.${process.pid}.${Date.now()}.tmp`;
    await fs.promises.writeFile(tmp, JSON.stringify(request), 'utf8');
    await fs.promises.rename(tmp, this.file);
  }

  /** Inside the Agent Focus window: act on open requests from other windows. */
  listen(context) {
    fs.mkdirSync(this.dir, { recursive: true });
    let timer;
    const check = () => {
      clearTimeout(timer);
      timer = setTimeout(() => this.takeRequest().catch((err) => this.log.error(err)), 100);
    };
    const watcher = fs.watch(this.dir, (event, name) => {
      if (!name || name === 'open-request.json') check();
    });
    watcher.on('error', (err) => this.log.error(err));
    context.subscriptions.push({ dispose: () => (clearTimeout(timer), watcher.close()) });
    check();
    this.log.info('Listening for conversations to open in Agent Focus');
  }

  async takeRequest() {
    let request;
    try {
      request = JSON.parse(await fs.promises.readFile(this.file, 'utf8'));
    } catch {
      return;
    }
    if (!request || typeof request.id !== 'string' || typeof request.requestId !== 'string') return;
    if (this.handled.has(request.requestId)) return;
    this.handled.add(request.requestId);
    await fs.promises.rm(this.file, { force: true });
    if (typeof request.at !== 'number' || Date.now() - request.at > REQUEST_TTL_MS) {
      this.log.info(`Ignored an old request for ${request.id}`);
      return;
    }
    const target = {
      id: request.id,
      title: typeof request.title === 'string' ? request.title : '',
      folders: Array.isArray(request.folders) ? request.folders.filter((p) => typeof p === 'string') : [],
      paths: normalisePaths(request.folders),
      project: typeof request.project === 'string' ? request.project : '',
    };
    await this.showHere(target, { offerToOpen: false });
  }

  async showHere(target, { offerToOpen }) {
    let waited = false;
    if (!(await projectIsOpen(target))) {
      if (offerToOpen && !(await offerToOpenProject(target))) return;
      waited = true;
      this.log.info(`Waiting for ${target.project} to open`);
      if (!(await waitFor(() => projectIsOpen(target), PROJECT_WAIT_MS))) {
        vscode.window.showWarningMessage(
          `“${target.project}” didn't open in time, so Agent Focus can't show this conversation yet.`,
        );
        return;
      }
    }
    // Right after Agent Focus starts, its commands may not be registered yet.
    if (!(await waitFor(() => hasCommand(OPEN_IN_AGENT_FOCUS), COMMAND_WAIT_MS))) {
      throw new Error("this Kiro version has no command for opening a conversation in Agent Focus.");
    }
    await vscode.commands.executeCommand(OPEN_IN_AGENT_FOCUS, target.id);
    this.log.info(`Opened ${target.id} in Agent Focus`);
    // A project window that just opened sits in front of Agent Focus.
    if (waited) await vscode.commands.executeCommand(SHOW_AGENT_FOCUS);
  }
}

function newRequestId() {
  return Date.now().toString(36) + Math.random().toString(36).slice(2, 8);
}

module.exports = { Router, isAgentFocusWindow };
