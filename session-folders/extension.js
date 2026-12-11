'use strict';

const fs = require('fs');
const vscode = require('vscode');
const { listAllSessions, listProjects, labelForKey, sessionsDir, normalisePaths } = require('./sessions');
const { Layout } = require('./layout');
const { Router, isAgentFocusWindow } = require('./route');
const { runPicker } = require('./picker');
const { FloatingFolders } = require('./float');
const actions = require('./actions');

const VIEW_ID = 'sessionFolders.tree';
const DRAG_MIME = 'application/vnd.code.tree.sessionfolders.tree';

// Kiro's own commands for showing a session in this window's chat panel.
// Neither is documented, so openInThisWindow checks which one exists.
const VIEW_SESSION = 'kiroAgent.viewSession';
const SWITCH_SESSION = 'kiroAgent.sessions.switch';

let log = { info: () => {}, error: (...args) => console.error(...args) };

async function activate(context) {
  log = vscode.window.createOutputChannel('Session Folders', { log: true });
  context.subscriptions.push(log);

  const storageDir = context.globalStorageUri.fsPath;
  const layout = new Layout(storageDir);
  const router = new Router(storageDir, log);

  try {
    if (await layout.migrateFrom(context.workspaceState, await scope())) {
      log.info('Moved this workspace’s folders to the shared layout');
    }
  } catch (err) {
    log.error(err);
  }

  const tree = new SessionTree(layout, scope);
  const view = vscode.window.createTreeView(VIEW_ID, {
    treeDataProvider: tree,
    dragAndDropController: new DragAndDrop(layout, tree),
    canSelectMany: true,
    showCollapseAll: true,
  });
  context.subscriptions.push(view);

  const floating = new FloatingFolders({ extensionUri: context.extensionUri, tree, layout, router, log, scope });
  context.subscriptions.push(floating);

  let timer;
  const reloadSoon = () => {
    clearTimeout(timer);
    timer = setTimeout(() => tree.reload().catch((err) => log.error(err)), 300);
  };
  context.subscriptions.push({ dispose: () => clearTimeout(timer) });

  const watcher = vscode.workspace.createFileSystemWatcher(
    new vscode.RelativePattern(vscode.Uri.file(sessionsDir()), '*/*/session.json'),
  );
  context.subscriptions.push(
    watcher,
    watcher.onDidCreate(reloadSoon),
    watcher.onDidChange(reloadSoon),
    watcher.onDidDelete(reloadSoon),
    view.onDidChangeVisibility((e) => {
      if (e.visible) reloadSoon();
    }),
    vscode.workspace.onDidChangeWorkspaceFolders(reloadSoon),
  );
  watchLayoutFile(context, storageDir, () => tree.changed());

  const register = (id, handler) => {
    context.subscriptions.push(
      vscode.commands.registerCommand(id, async (...args) => {
        try {
          await handler(...args);
        } catch (err) {
          log.error(err);
          const message = err instanceof Error ? err.message : String(err);
          vscode.window.showErrorMessage(`Session Folders: ${message}`);
        }
      }),
    );
  };

  register('sessionFolders.refresh', () => tree.reload(true));

  register('sessionFolders.newFolder', async () => {
    if (!tree.loaded) await tree.load();
    const here = await scope();
    const project =
      here !== undefined
        ? here
        : await actions.chooseProject(listProjects(tree.sessions, layout.folderProjects(layout.read())));
    if (await actions.newFolder(layout, project)) tree.changed();
  });

  register('sessionFolders.openSession', async (node) => {
    if (node && node.kind === 'session') await router.open(node.session);
  });

  register('sessionFolders.openInThisWindow', async (node) => {
    if (node && node.kind === 'session') await openInThisWindow(node.session);
  });

  register('sessionFolders.openFloating', () => floating.show());

  register('sessionFolders.pick', async () => {
    await runPicker({ layout, router, scope, openFloating: () => floating.show() });
    tree.changed();
  });

  register('sessionFolders.moveToFolder', async (node, selected) => {
    const nodes = sessionNodes(node, selected);
    if (!nodes.length) return;
    const current = new Set(nodes.map((n) => n.folderId));
    const currentFolderId = current.size === 1 ? [...current][0] : undefined;
    if (await actions.moveToFolder(layout, nodes.map((n) => n.session), { currentFolderId })) tree.changed();
  });

  register('sessionFolders.removeFromFolder', async (node, selected) => {
    const nodes = sessionNodes(node, selected);
    if (!nodes.length) return;
    await layout.assign(
      nodes.map((n) => n.session),
      undefined,
    );
    tree.changed();
  });

  register('sessionFolders.renameFolder', async (node) => {
    if (node && node.kind === 'folder' && (await actions.renameFolder(layout, node.folder))) tree.changed();
  });

  register('sessionFolders.deleteFolder', async (node) => {
    if (node && node.kind === 'folder' && (await actions.deleteFolder(layout, node.folder))) tree.changed();
  });

  // Inside the Agent Focus window, this copy of the extension opens the
  // conversations that clicks in other windows send here.
  if (await isAgentFocusWindow()) router.listen(context);
}

function deactivate() {}

// Another window may change the layout; redraw when the file changes.
function watchLayoutFile(context, dir, onChange) {
  try {
    fs.mkdirSync(dir, { recursive: true });
    let timer;
    const w = fs.watch(dir, (event, name) => {
      if (name && name !== 'layout.json') return;
      clearTimeout(timer);
      timer = setTimeout(onChange, 150);
    });
    w.on('error', (err) => log.error(err));
    context.subscriptions.push({ dispose: () => (clearTimeout(timer), w.close()) });
  } catch (err) {
    log.error(err);
  }
}

/**
 * The project this window shows: its folders' key, the same key sessions.js
 * gives a conversation ("" for a window with no folder open, which is No
 * Project). Undefined means every project: Agent Focus, which serves them
 * all, or a window whose folders aren't on this disk.
 */
async function scope() {
  if (await isAgentFocusWindow()) return undefined;
  return workspaceKey();
}

function workspaceKey() {
  const folders = vscode.workspace.workspaceFolders || [];
  if (!folders.length) return '';
  const files = folders.filter((f) => f.uri.scheme === 'file');
  if (files.length !== folders.length) return undefined;
  return normalisePaths(files.map((f) => f.uri.fsPath)).join('\0');
}

class SessionTree {
  constructor(layout, scopeOf) {
    this.layout = layout;
    this.scopeOf = scopeOf;
    this.sessions = [];
    this.here = undefined;
    this.loaded = false;
    this.emitter = new vscode.EventEmitter();
    this.onDidChangeTreeData = this.emitter.event;
  }

  changed() {
    this.emitter.fire();
  }

  async load() {
    this.sessions = await listAllSessions();
    this.here = await this.scopeOf();
    this.loaded = true;
    this.layout.useSessions(this.sessions, this.here);
    try {
      if (await this.layout.settle()) log.info('Gave each folder its project');
    } catch (err) {
      log.error(err);
    }
  }

  async reload(force = false) {
    const before = `${this.here}\n${signature(this.sessions)}`;
    await this.load();
    if (force || `${this.here}\n${signature(this.sessions)}` !== before) this.changed();
  }

  getTreeItem(node) {
    if (node.kind === 'folder') return folderItem(node);
    if (node.kind === 'loose') return looseItem(node);
    if (node.kind === 'project') return projectItem(node);
    return sessionItem(node);
  }

  async getChildren(node) {
    if (!this.loaded) await this.load();
    const state = this.layout.read();
    const here = this.here;
    const folderOf = (session) => this.layout.folderOf(state, session);
    const ofProject = (key) => this.sessions.filter((s) => s.projectKey === key);
    const toNode = (session, folderId) => ({ kind: 'session', session, folderId, local: session.projectKey === here });
    const folderNodes = (key) =>
      actions.sortByName(this.layout.foldersOf(state, key)).map((folder) => ({
        kind: 'folder',
        folder,
        count: ofProject(key).filter((s) => folderOf(s) === folder.id).length,
      }));

    if (!node) {
      if (here !== undefined) {
        // One project: its folders, then its conversations not in a folder.
        const loose = ofProject(here).filter((s) => !folderOf(s));
        const nodes = folderNodes(here);
        if (loose.length) nodes.push({ kind: 'loose', key: here, label: labelForKey(here, this.sessions), count: loose.length });
        return nodes;
      }
      // Every project, each holding its own folders and loose conversations.
      return listProjects(this.sessions, this.layout.folderProjects(state)).map((project) => ({
        kind: 'project',
        key: project.key,
        label: project.label,
        count: ofProject(project.key).length,
      }));
    }
    if (node.kind === 'folder') {
      return ofProject(node.folder.project)
        .filter((s) => folderOf(s) === node.folder.id)
        .map((s) => toNode(s, node.folder.id));
    }
    if (node.kind === 'loose') {
      return ofProject(node.key)
        .filter((s) => !folderOf(s))
        .map((s) => toNode(s, undefined));
    }
    if (node.kind === 'project') {
      const loose = ofProject(node.key)
        .filter((s) => !folderOf(s))
        .map((s) => toNode(s, undefined));
      return [...folderNodes(node.key), ...loose];
    }
    return [];
  }
}

class DragAndDrop {
  constructor(layout, tree) {
    this.layout = layout;
    this.tree = tree;
    this.dragMimeTypes = [DRAG_MIME];
    this.dropMimeTypes = [DRAG_MIME];
  }

  handleDrag(source, dataTransfer) {
    const ids = source.filter((n) => n.kind === 'session').map((n) => n.session.id);
    if (ids.length) dataTransfer.set(DRAG_MIME, new vscode.DataTransferItem(ids));
  }

  async handleDrop(target, dataTransfer) {
    const item = dataTransfer.get(DRAG_MIME);
    if (!item) return;
    let ids = item.value;
    if (typeof ids === 'string') {
      try {
        ids = JSON.parse(ids);
      } catch {
        return;
      }
    }
    if (!Array.isArray(ids) || !ids.length) return;
    const sessions = ids.map((id) => this.tree.sessions.find((s) => s.id === id)).filter(Boolean);
    if (!sessions.length) return;
    // On a folder, or a conversation inside one: file them there, if they are
    // that folder's project's (layout.assign leaves the rest alone). On a
    // project group, a loose conversation or empty space: take them out.
    let folderId;
    if (target && target.kind === 'folder') folderId = target.folder.id;
    else if (target && target.kind === 'session') folderId = target.folderId;
    if (await this.layout.assign(sessions, folderId)) this.tree.changed();
  }
}

async function openInThisWindow(session) {
  const commands = await vscode.commands.getCommands(true);
  if (commands.includes(VIEW_SESSION)) {
    await vscode.commands.executeCommand(VIEW_SESSION, session.id, session.title);
    return;
  }
  if (commands.includes(SWITCH_SESSION)) {
    const result = await vscode.commands.executeCommand(SWITCH_SESSION, session.id);
    if (result && result.accepted === false) {
      throw new Error(`Kiro didn't open the conversation (${result.reason || 'no reason given'}).`);
    }
    return;
  }
  throw new Error("this Kiro version has no command for opening a chat session, so it can't be opened here.");
}

// Right-clicking inside a multi-selection acts on the whole selection;
// right-clicking outside it acts on the clicked row only.
function sessionNodes(node, selected) {
  const nodes = Array.isArray(selected) && selected.includes(node) ? selected : [node];
  return nodes.filter((n) => n && n.kind === 'session');
}

function folderItem(node) {
  const item = new vscode.TreeItem(
    node.folder.name,
    node.count ? vscode.TreeItemCollapsibleState.Expanded : vscode.TreeItemCollapsibleState.None,
  );
  item.id = `folder:${node.folder.id}`;
  item.contextValue = 'folder';
  item.iconPath = new vscode.ThemeIcon('folder');
  item.description = String(node.count);
  return item;
}

// This window's project's conversations that aren't in a folder.
function looseItem(node) {
  const item = new vscode.TreeItem(node.label, vscode.TreeItemCollapsibleState.Expanded);
  item.id = `loose:${node.key}`;
  item.contextValue = 'project';
  item.iconPath = new vscode.ThemeIcon('root-folder');
  item.description = String(node.count);
  item.tooltip = `${node.label}: conversations not in a folder`;
  return item;
}

// A whole project, where the view shows every project.
function projectItem(node) {
  const item = new vscode.TreeItem(node.label, vscode.TreeItemCollapsibleState.Expanded);
  item.id = `project:${node.key}`;
  item.contextValue = 'project';
  item.iconPath = new vscode.ThemeIcon('root-folder');
  item.description = String(node.count);
  item.tooltip = `${node.label}: its folders and conversations`;
  return item;
}

function sessionItem(node) {
  const { session } = node;
  const item = new vscode.TreeItem(session.title, vscode.TreeItemCollapsibleState.None);
  item.id = `session:${session.id}`;
  item.contextValue = `session${node.folderId ? '.filed' : ''}${node.local ? '.local' : ''}`;
  item.iconPath = new vscode.ThemeIcon(session.status === 'in_progress' ? 'loading~spin' : 'comment-discussion');
  item.description = actions.formatWhen(session.updatedMs);
  item.tooltip = sessionTooltip(session);
  item.command = { command: 'sessionFolders.openSession', title: 'Open in Agent Focus', arguments: [node] };
  return item;
}

function sessionTooltip(session) {
  const lines = [session.title, session.project];
  if (session.updatedMs) {
    const when = new Date(session.updatedMs).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' });
    lines.push(`Last active ${when}`);
  }
  if (session.status === 'in_progress') lines.push('Running');
  return lines.join('\n');
}

function signature(sessions) {
  return sessions.map((s) => `${s.id}|${s.title}|${s.status}|${s.updatedMs}|${s.projectKey}`).join('\n');
}

module.exports = { activate, deactivate };
