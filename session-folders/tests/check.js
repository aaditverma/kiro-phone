'use strict';
// Checks the extension against a fake `vscode` module and sample chats in a temporary
// Kiro folder ($KIRO_HOME), so it runs on any Mac and never reads your real chats.
// Folders belong to a project: two sample projects (alpha, beta) and a chat with no
// project. Run: node session-folders/tests/check.js
const Module = require('module');
const assert = require('assert');
const fs = require('fs');
const os = require('os');
const path = require('path');

// ---- Sample chats, the way Kiro saves them ----
const home = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), 'kp-sf-check-')));
process.env.KIRO_HOME = path.join(home, 'kiro');
const ALPHA = path.join(home, 'projects', 'alpha');
const BETA = path.join(home, 'projects', 'beta');
fs.mkdirSync(ALPHA, { recursive: true });
fs.mkdirSync(BETA, { recursive: true });
function writeSession(bucket, id, title, folders, minutesAgo) {
  const dir = path.join(process.env.KIRO_HOME, 'sessions', bucket, id);
  fs.mkdirSync(dir, { recursive: true });
  const when = new Date(Date.now() - minutesAgo * 60000).toISOString();
  fs.writeFileSync(path.join(dir, 'session.json'), JSON.stringify({
    id, title, rootPaths: folders, workspacePaths: folders, createdAt: when, lastModifiedAt: when, status: 'idle',
  }));
}
for (let i = 0; i < 6; i++) writeSession('alpha', `sess_alpha-${i}`, `Alpha chat ${i}`, [ALPHA], i + 1);
writeSession('beta', 'sess_beta-0', 'Beta chat', [BETA], 30);
writeSession('none', 'sess_none-0', 'Loose chat', [], 40);

const storage = path.join(home, 'storage');
const registered = {};
const executed = [];
let treeOptions;
let quickPickAnswers = [];
let qpScript = [];
let inputAnswers = [];
let warningAnswer;
let warnings = [];
let errors = [];
let isAgentFocus = false;
let panelActive = true;
const panels = [];
let endpoints = [{ windowId: 2, port: 1, token: 'x', folders: [{ path: ALPHA, label: 'alpha' }] }];
const kiroCommands = ['kiroAgent.viewSession', 'kiro.toggleStandalone', 'kiro.standalone.onSessionCreated'];

class EventEmitter {
  constructor() {
    this.listeners = [];
    this.event = (fn) => {
      this.listeners.push(fn);
      return { dispose: () => (this.listeners = this.listeners.filter((l) => l !== fn)) };
    };
  }
  fire(v) {
    this.listeners.forEach((fn) => fn(v));
  }
}
const disposable = { dispose() {} };

function createQuickPick() {
  const handlers = { accept: [], button: [], hide: [] };
  const on = (list) => (fn) => (list.push(fn), disposable);
  const qp = {
    items: [],
    activeItems: [],
    selectedItems: [],
    onDidAccept: on(handlers.accept),
    onDidTriggerItemButton: on(handlers.button),
    onDidHide: on(handlers.hide),
    show() {
      const step = qpScript.shift();
      if (!step) throw new Error(`no scripted answer for pick list "${qp.title}"`);
      setImmediate(() => step(qp));
    },
    dispose() {
      if (qp.disposed) return;
      qp.disposed = true;
      handlers.hide.forEach((f) => f());
    },
    accept(match) {
      const item = typeof match === 'function' ? qp.items.find(match) : match;
      assert(item, `no matching item in "${qp.title}"`);
      qp.selectedItems = [item];
      handlers.accept.forEach((f) => f());
    },
    press(match, tooltip) {
      const item = qp.items.find(match);
      assert(item, `no matching item in "${qp.title}"`);
      const button = (item.buttons || []).find((b) => b.tooltip === tooltip);
      assert(button, `no "${tooltip}" button on "${item.label}"`);
      handlers.button.forEach((f) => f({ item, button }));
    },
    hide() {
      qp.dispose();
    },
  };
  return qp;
}

function createWebviewPanel(viewType, title, showOptions, options) {
  const received = new EventEmitter();
  const disposed = new EventEmitter();
  const panel = {
    viewType,
    title,
    options,
    posted: [],
    revealed: 0,
    active: panelActive,
    webview: {
      html: '',
      cspSource: 'vscode-webview://fake',
      asWebviewUri: (uri) => ({ toString: () => `vscode-webview://fake${uri.fsPath}` }),
      onDidReceiveMessage: received.event,
      postMessage: async (m) => (panel.posted.push(JSON.parse(JSON.stringify(m))), true),
    },
    reveal() {
      panel.revealed++;
    },
    onDidDispose: disposed.event,
    dispose() {
      if (panel.disposed) return;
      panel.disposed = true;
      disposed.fire();
    },
    send: async (m) => {
      received.fire(m);
      await delay(150);
    },
  };
  panels.push(panel);
  return panel;
}

const fakeVscode = {
  EventEmitter,
  TreeItem: class {
    constructor(label, state) {
      this.label = label;
      this.collapsibleState = state;
    }
  },
  TreeItemCollapsibleState: { None: 0, Collapsed: 1, Expanded: 2 },
  QuickPickItemKind: { Separator: -1, Default: 0 },
  ThemeIcon: class {
    constructor(id) {
      this.id = id;
    }
  },
  DataTransferItem: class {
    constructor(value) {
      this.value = value;
    }
  },
  RelativePattern: class {},
  ViewColumn: { Active: -1 },
  Uri: {
    file: (p) => ({ fsPath: p, scheme: 'file' }),
    joinPath: (base, ...parts) => ({ fsPath: path.join(base.fsPath, ...parts), scheme: 'file' }),
  },
  window: {
    createOutputChannel: () => ({ info() {}, error: (...a) => errors.push(a), dispose() {} }),
    createTreeView: (id, opts) => {
      treeOptions = opts;
      return { dispose() {}, onDidChangeVisibility: () => disposable };
    },
    createQuickPick,
    createWebviewPanel,
    showQuickPick: async (items) => {
      const next = quickPickAnswers.shift();
      return typeof next === 'function' ? next(items) : next;
    },
    showInputBox: async (opts) => {
      const answer = inputAnswers.shift();
      if (answer === undefined) return undefined;
      return opts.validateInput(answer) ? undefined : answer;
    },
    showWarningMessage: async (message) => {
      warnings.push(message);
      return warningAnswer;
    },
    showInformationMessage: async () => {},
    showErrorMessage: async (m) => errors.push(m),
  },
  workspace: {
    workspaceFolders: [{ uri: { scheme: 'file', fsPath: ALPHA } }],
    createFileSystemWatcher: () => ({ dispose() {}, onDidCreate: () => disposable, onDidChange: () => disposable, onDidDelete: () => disposable }),
    onDidChangeWorkspaceFolders: () => disposable,
  },
  commands: {
    registerCommand: (id, fn) => {
      registered[id] = fn;
      return disposable;
    },
    getCommands: async () => kiroCommands,
    executeCommand: async (id, ...args) => {
      if (id === 'kiro.isStandaloneWindow') return isAgentFocus;
      if (id === 'kiro.agentRegistry.getAgentEndpoints') return endpoints;
      executed.push([id, ...args]);
    },
  },
};
const origLoad = Module._load;
Module._load = function (request, ...rest) {
  if (request === 'vscode') return fakeVscode;
  return origLoad.call(this, request, ...rest);
};

const ext = require('../extension.js');
const { Router } = require('../route.js');
const { listAllSessions, normalisePaths } = require('../sessions.js');
const { resolveProjects } = require('../layout.js');

function delay(ms) {
  return new Promise((r) => setTimeout(r, ms));
}
async function until(check, ms, what) {
  const end = Date.now() + ms;
  while (!check()) {
    if (Date.now() > end) throw new Error(`timed out waiting for ${what}`);
    await delay(50);
  }
}
const labels = (nodes) => nodes.map((n) => (n.kind === 'folder' ? n.folder.name : n.kind === 'session' ? n.session.id : `[${n.kind}] ${n.label}`));
const useWorkspace = (folders) => (fakeVscode.workspace.workspaceFolders = folders.map((p) => ({ uri: { scheme: 'file', fsPath: p } })));

(async () => {
  // ---- resolveProjects on its own ----
  {
    const s = (id, projectKey) => ({ id, projectKey });
    const state = {
      folders: [{ id: 'a', name: 'A' }, { id: 'b', name: 'B' }, { id: 'c', name: 'C' }, { id: 'd', name: 'D', project: 'kept' }],
      assignments: { s1: 'a', s2: 'a', s3: 'a', s4: 'b', gone: 'c' },
    };
    const sessions = [s('s1', 'p1'), s('s2', 'p2'), s('s3', 'p1'), s('s4', 'p2')];
    assert.strictEqual(resolveProjects(state, sessions, undefined), true);
    assert.deepStrictEqual(state.folders.map((f) => f.project), ['p1', 'p2', undefined, 'kept'], 'most of its chats win; an empty one waits without a fallback');
    assert.strictEqual(resolveProjects(state, sessions, 'here'), true);
    assert.strictEqual(state.folders[2].project, 'here', 'an empty one takes the window’s project');
    assert.strictEqual(resolveProjects(state, sessions, 'here'), false, 'nothing left to do');
  }

  // ---- The sample chats: alpha and one other project ----
  const all = await listAllSessions();
  const alphaKey = normalisePaths([ALPHA]).join('\0');
  const alphaChats = all.filter((s) => s.projectKey === alphaKey);
  const other = all.find((s) => s.projectKey !== alphaKey && s.folders.length === 1);
  assert(alphaChats.length >= 4 && other, 'needs at least 4 alpha chats and one from another project');
  const otherKey = other.projectKey;
  const otherPath = other.folders[0];
  const noProject = all.filter((s) => s.projectKey === '');
  console.log(`using ${alphaChats.length} alpha chats, and "${other.project}" as the other project`);

  // A 0.3 layout file: no folder has a project yet.
  fs.mkdirSync(storage, { recursive: true });
  const file = path.join(storage, 'layout.json');
  fs.writeFileSync(file, JSON.stringify({
    folders: [
      { id: 'f-review', name: 'Reviews' },
      { id: 'f-misc', name: 'Ideas' },
      { id: 'f-other', name: 'Desk stuff' },
      { id: 'f-empty', name: 'Empty one' },
    ],
    assignments: { [alphaChats[0].id]: 'f-review', [alphaChats[1].id]: 'f-misc', [other.id]: 'f-other', sess_long_gone: 'f-review' },
  }));
  const saved = () => JSON.parse(fs.readFileSync(file, 'utf8'));
  const projectOf = (id) => saved().folders.find((f) => f.id === id).project;

  // A 0.1 layout in alpha's workspaceState.
  const store = new Map([['sessionFolders.layout.v1', { folders: [{ id: 'old1', name: 'Legacy' }], assignments: { [alphaChats[2].id]: 'old1' } }]]);
  const memento = { get: (k) => store.get(k), update: async (k, v) => store.set(k, v) };
  const context = {
    subscriptions: [],
    workspaceState: memento,
    globalStorageUri: { fsPath: storage },
    extensionUri: { fsPath: path.join(__dirname, '..'), scheme: 'file' },
  };
  await ext.activate(context);
  const tree = treeOptions.treeDataProvider;
  const dnd = treeOptions.dragAndDropController;
  assert.strictEqual(projectOf('old1'), alphaKey, 'the 0.1 folder joins this window’s project');
  assert.strictEqual(projectOf('f-review'), undefined, 'nothing guessed before the conversations are read');

  // ---- 1. The old folders get their project ----
  let root = await tree.getChildren();
  assert.strictEqual(projectOf('f-review'), alphaKey);
  assert.strictEqual(projectOf('f-misc'), alphaKey);
  assert.strictEqual(projectOf('f-other'), otherKey, 'a folder of the other project’s chats is that project’s');
  assert.strictEqual(projectOf('f-empty'), alphaKey, 'an empty one stays in the window that found it');
  assert.strictEqual(saved().assignments[other.id], 'f-other', 'no assignment lost');
  console.log('old folders: ok');

  // ---- 2. alpha's window sees only alpha ----
  assert.deepStrictEqual(labels(root), ['Empty one', 'Ideas', 'Legacy', 'Reviews', '[loose] alpha']);
  const folder = (name) => root.find((n) => n.kind === 'folder' && n.folder.name === name);
  assert.deepStrictEqual(root.filter((n) => n.kind === 'folder').map((n) => n.count), [0, 1, 1, 1]);
  const loose = await tree.getChildren(root.at(-1));
  assert(loose.every((n) => n.session.projectKey === alphaKey), 'only alpha conversations');
  assert.strictEqual(loose.length, alphaChats.length - 3);
  assert(loose.every((n) => n.local), 'all from this window’s project');
  const inReview = await tree.getChildren(folder('Reviews'));
  assert.deepStrictEqual(labels(inReview), [alphaChats[0].id]);

  // Drag: the other project's conversation onto an alpha folder is refused; an alpha one is filed.
  const dt = new Map();
  const transfer = { set: (k, v) => dt.set(k, v), get: (k) => dt.get(k) };
  dnd.handleDrag([{ kind: 'session', session: other }], transfer);
  await dnd.handleDrop(folder('Ideas'), transfer);
  assert.strictEqual(saved().assignments[other.id], 'f-other', 'another project’s chat does not land here');
  dnd.handleDrag([loose[0]], transfer);
  await dnd.handleDrop(folder('Ideas'), transfer);
  assert.strictEqual(saved().assignments[loose[0].session.id], 'f-misc');
  dnd.handleDrag([loose[0]], transfer);
  await dnd.handleDrop(undefined, transfer);
  assert.strictEqual(saved().assignments[loose[0].session.id], undefined, 'empty space takes it out');

  // Move to Folder… offers only this project's folders, without the current one.
  let offered;
  quickPickAnswers = [(items) => ((offered = items.map((i) => i.label)), undefined)];
  await registered['sessionFolders.moveToFolder'](inReview[0]);
  assert.deepStrictEqual(offered, ['$(folder) Empty one', '$(folder) Ideas', '$(folder) Legacy', '$(new-folder) New Folder…']);
  // Two projects at once can't be moved together.
  await registered['sessionFolders.moveToFolder'](inReview[0], [inReview[0], { kind: 'session', session: other }]);
  assert(warnings.some((w) => w.includes('one project')));

  // New Folder makes it in this project. A name is only taken within its project.
  inputAnswers = ['Desk stuff'];
  await registered['sessionFolders.newFolder']();
  const alphaDesk = saved().folders.find((f) => f.name === 'Desk stuff' && f.project === alphaKey);
  assert(alphaDesk, 'same name as the other project’s folder is fine');
  inputAnswers = ['ideas'];
  await registered['sessionFolders.newFolder']();
  assert.strictEqual(saved().folders.filter((f) => f.name.toLowerCase() === 'ideas').length, 1, 'taken in this project');
  root = await tree.getChildren();
  assert.deepStrictEqual(labels(root).slice(0, 5), ['Desk stuff', 'Empty one', 'Ideas', 'Legacy', 'Reviews']);
  console.log('alpha window: ok');

  // ---- 3. The other project's window sees only its own ----
  useWorkspace([otherPath]);
  await tree.reload();
  root = await tree.getChildren();
  assert.deepStrictEqual(root.filter((n) => n.kind === 'folder').map((n) => n.folder.id), ['f-other']);
  assert(!root.some((n) => n.kind === 'folder' && n.folder.project === alphaKey), 'no alpha folder');
  for (const node of root.filter((n) => n.kind === 'loose')) {
    assert((await tree.getChildren(node)).every((n) => n.session.projectKey === otherKey));
  }
  // An empty window shows No Project.
  useWorkspace([]);
  await tree.reload();
  root = await tree.getChildren();
  assert(root.every((n) => n.kind === 'loose' && n.key === ''), 'only the No Project group');
  assert(noProject.length > 0, 'the sample has a chat with no project');
  assert.strictEqual(root[0].count, noProject.length);
  useWorkspace([ALPHA]);
  await tree.reload();
  console.log('other windows: ok');

  // ---- 4. The Option+Shift+F list inside Agent Focus: grouped by project ----
  isAgentFocus = true;
  let madeId;
  qpScript = [
    (qp) => {
      const seps = qp.items.filter((i) => i.kind === -1).map((i) => i.label);
      assert(seps.includes('alpha') && seps.includes(other.project), 'a heading per project');
      assert.deepStrictEqual(seps, [...seps].sort((a, b) => a.localeCompare(b, undefined, { sensitivity: 'base' })));
      assert.deepStrictEqual(qp.items.slice(0, 2).map((i) => i.label), ['$(window) Open Folders Window', '$(new-folder) New Folder…']);
      // Under alpha: its folders, then its Not in a folder row.
      const at = qp.items.findIndex((i) => i.kind === -1 && i.label === 'alpha');
      const next = qp.items.findIndex((i, n) => n > at && i.kind === -1);
      const section = qp.items.slice(at + 1, next === -1 ? undefined : next).map((i) => i.label);
      assert.deepStrictEqual(section, [
        '$(folder) Desk stuff', '$(folder) Empty one', '$(folder) Ideas', '$(folder) Legacy', '$(folder) Reviews',
        '$(list-unordered) Not in a folder',
      ]);
      const otherAt = qp.items.findIndex((i) => i.kind === -1 && i.label === other.project);
      assert.strictEqual(qp.items[otherAt + 1].folder.id, 'f-other', 'the other project’s folder sits under it');
      // New Folder… asks which project.
      quickPickAnswers = [(items) => items.find((i) => i.key === otherKey)];
      inputAnswers = ['From Agent Focus'];
      qp.accept((i) => i.action === 'new');
    },
    (qp) => {
      const made = saved().folders.find((f) => f.name === 'From Agent Focus');
      assert.strictEqual(made.project, otherKey, 'made in the project chosen');
      madeId = made.id;
      assert.strictEqual(qp.activeItems[0].key, `folder:${made.id}`, 'new folder highlighted');
      qp.accept((i) => i.loose === alphaKey);
    },
    // alpha's conversations not in a folder; Move offers only alpha's folders.
    (qp) => {
      assert.strictEqual(qp.title, 'Not in a folder · alpha');
      assert(qp.items.slice(1).every((i) => i.session.projectKey === alphaKey));
      quickPickAnswers = [
        (items) => {
          assert.deepStrictEqual(items.map((i) => i.label), [
            '$(folder) Desk stuff', '$(folder) Empty one', '$(folder) Ideas', '$(folder) Legacy', '$(folder) Reviews', '$(new-folder) New Folder…',
          ]);
          return items.find((i) => i.label === '$(folder) Empty one');
        },
      ];
      qp.press((i) => i.session, 'Move to Folder…');
    },
    (qp) => {
      assert.strictEqual(qp.activeItems[0], qp.items[1], 'next row highlighted');
      qp.accept((i) => i.back);
    },
    (qp) => {
      assert.strictEqual(qp.activeItems[0].key, `loose:${alphaKey}`);
      assert.strictEqual(qp.items.find((i) => i.key === 'folder:f-empty').description, '1');
      // Delete the new folder; the highlight moves to the next row, past the separators.
      warningAnswer = 'Delete';
      qp.press((i) => i.key === `folder:${madeId}`, 'Delete Folder');
    },
    (qp) => {
      assert(!qp.items.some((i) => i.key === `folder:${madeId}`));
      assert(qp.activeItems[0] && qp.activeItems[0].key, 'something real is highlighted');
      qp.accept((i) => i.key === 'folder:f-review');
    },
    (qp) => qp.accept((i) => i.session),
  ];
  await registered['sessionFolders.pick']();
  assert.strictEqual(qpScript.length, 0, 'every step ran');
  assert.deepStrictEqual(executed.shift(), ['kiro.standalone.onSessionCreated', alphaChats[0].id], 'click to open still works');
  assert.strictEqual(executed.length, 0);

  // From a project's window (the palette), the list has that project only and no headings.
  isAgentFocus = false;
  qpScript = [
    (qp) => {
      assert(!qp.items.some((i) => i.kind === -1), 'no headings');
      assert(qp.items.filter((i) => i.folder).every((i) => i.folder.project === alphaKey));
      qp.hide();
    },
  ];
  await registered['sessionFolders.pick']();
  console.log('pick list: ok');

  // ---- 5. The floating window in Agent Focus ----
  isAgentFocus = true;
  await registered['sessionFolders.openFloating']();
  const panel = panels[0];
  assert.deepStrictEqual(executed.splice(0), [
    ['workbench.action.moveEditorToNewWindow'],
    ['workbench.action.enableCompactAuxiliaryWindow'],
    ['workbench.action.enableWindowAlwaysOnTop'],
  ]);
  await panel.send({ type: 'ready' });
  let posted = panel.posted.at(-1);
  assert.strictEqual(posted.grouped, true);
  const shownLabels = posted.projects.map((p) => p.label);
  assert.deepStrictEqual(shownLabels, [...shownLabels].sort((a, b) => a.localeCompare(b, undefined, { sensitivity: 'base' })));
  const alphaShown = posted.projects.find((p) => p.key === alphaKey);
  const otherShown = posted.projects.find((p) => p.key === otherKey);
  assert.deepStrictEqual(alphaShown.folders.map((f) => f.name), ['Desk stuff', 'Empty one', 'Ideas', 'Legacy', 'Reviews']);
  assert.deepStrictEqual(otherShown.folders.map((f) => f.id), ['f-other']);
  assert(alphaShown.loose.length > 0 && !alphaShown.loose[0].meta.includes('alpha'), 'rows show the time only');
  const looseTotal = posted.projects.reduce((n, p) => n + p.loose.length, 0);
  console.log(`floating window: ${posted.projects.length} projects, ${looseTotal} not in a folder`);

  // An alpha conversation dropped on the other project's folder: nothing happens.
  const before = JSON.stringify(saved());
  const count = panel.posted.length;
  await panel.send({ type: 'drop', ids: [alphaShown.loose[0].id], folderId: 'f-other' });
  assert.strictEqual(JSON.stringify(saved()), before);
  assert.strictEqual(panel.posted.length, count, 'no redraw for a refused drop');
  // ...on its own project's folder: filed, and the window updates.
  await panel.send({ type: 'drop', ids: [alphaShown.loose[0].id], folderId: 'f-misc' });
  assert.strictEqual(saved().assignments[alphaShown.loose[0].id], 'f-misc');
  posted = panel.posted.at(-1);
  assert(posted.projects.find((p) => p.key === alphaKey).folders.find((f) => f.id === 'f-misc').sessions.some((s) => s.id === alphaShown.loose[0].id));
  await panel.send({ type: 'drop', ids: [alphaShown.loose[0].id], folderId: null });
  assert.strictEqual(saved().assignments[alphaShown.loose[0].id], undefined);
  // Junk is ignored.
  const junk = JSON.stringify(saved());
  await panel.send({ type: 'drop', ids: [alphaChats[3].id], folderId: 'no-such-folder' });
  await panel.send({ type: 'drop', ids: ['sess_not_real', 42], folderId: 'f-misc' });
  await panel.send({ type: 'drop', ids: 'nope', folderId: 'f-misc' });
  await panel.send({ type: 'open', id: 'sess_not_real' });
  await panel.send({ type: 'teleport', id: alphaChats[3].id });
  await panel.send(null);
  assert.strictEqual(JSON.stringify(saved()), junk);
  assert.strictEqual(executed.length, 0);
  // Move offers the conversation's own project's folders; New folder asks the project.
  quickPickAnswers = [(items) => ((offered = items.map((i) => i.label)), undefined)];
  await panel.send({ type: 'move', id: other.id });
  assert.deepStrictEqual(offered, ['$(new-folder) New Folder…'], 'the other project has only the folder it is in');
  quickPickAnswers = [(items) => items.find((i) => i.key === alphaKey)];
  inputAnswers = ['Float folder'];
  await panel.send({ type: 'newFolder' });
  assert.strictEqual(saved().folders.find((f) => f.name === 'Float folder').project, alphaKey);
  // Click a conversation: in Agent Focus it opens straight away.
  await panel.send({ type: 'open', id: alphaChats[3].id });
  assert.deepStrictEqual(executed.shift(), ['kiro.standalone.onSessionCreated', alphaChats[3].id]);
  panel.dispose();

  // ---- 6. The floating window from alpha's window: that project only ----
  isAgentFocus = false;
  await registered['sessionFolders.openFloating']();
  executed.splice(0);
  const own = panels[1];
  await own.send({ type: 'ready' });
  posted = own.posted.at(-1);
  assert.strictEqual(posted.grouped, false);
  assert.deepStrictEqual(posted.projects.map((p) => p.key), [alphaKey]);
  assert(!posted.projects[0].folders.some((f) => f.id === 'f-other'));
  inputAnswers = ['Own window'];
  await own.send({ type: 'newFolder' });
  assert.strictEqual(saved().folders.find((f) => f.name === 'Own window').project, alphaKey, 'no project question here');
  // Click from a normal window goes through Agent Focus's listener.
  const afContext = { subscriptions: [] };
  new Router(storage, { info() {}, error: (e) => errors.push(e) }).listen(afContext);
  await own.send({ type: 'open', id: alphaChats[3].id });
  assert.deepStrictEqual(executed.shift(), ['kiro.toggleStandalone']);
  await until(() => executed.length > 0, 3000, 'Agent Focus to open it');
  assert.deepStrictEqual(executed.shift(), ['kiro.standalone.onSessionCreated', alphaChats[3].id]);
  own.dispose();
  console.log('floating window: ok');

  // ---- 7. A 0.3 window writing the file again drops the projects; 0.4 puts them back ----
  const stripped = saved();
  stripped.folders = stripped.folders.map(({ id, name }) => ({ id, name }));
  fs.writeFileSync(file, JSON.stringify(stripped));
  await tree.reload(true);
  root = await tree.getChildren();
  assert.strictEqual(projectOf('f-other'), otherKey);
  assert.strictEqual(projectOf('f-review'), alphaKey);
  assert(!root.some((n) => n.kind === 'folder' && n.folder.id === 'f-other'));

  // Damaged layout file: nothing is overwritten.
  fs.writeFileSync(file, '{ not json');
  inputAnswers = ['Another'];
  await registered['sessionFolders.newFolder']();
  assert.strictEqual(fs.readFileSync(file, 'utf8'), '{ not json');
  assert.deepStrictEqual(await tree.getChildren().then((r) => r.filter((n) => n.kind === 'folder')), [], 'shows no folders');

  afContext.subscriptions.forEach((d) => d.dispose());
  context.subscriptions.forEach((d) => d.dispose && d.dispose());
  fs.rmSync(home, { recursive: true, force: true });
  console.log('all checks passed');
  process.exit(0);
})().catch((err) => {
  console.error(err);
  fs.rmSync(home, { recursive: true, force: true });
  process.exit(1);
});
