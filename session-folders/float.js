'use strict';

// The floating folders window: a webview panel moved into its own small window,
// kept on top so it can sit next to the Agent Focus rail. The page itself is
// media/float.js; this side sends it the folders and acts on its clicks.

const crypto = require('crypto');
const vscode = require('vscode');
const { listProjects, labelForKey } = require('./sessions');
const actions = require('./actions');
const { isAgentFocusWindow } = require('./route');

const VIEW_TYPE = 'sessionFolders.floating';
const MOVE_TO_NEW_WINDOW = 'workbench.action.moveEditorToNewWindow';
// Both only act when the focused window is a floating (auxiliary) window.
const WINDOW_TWEAKS = ['workbench.action.enableCompactAuxiliaryWindow', 'workbench.action.enableWindowAlwaysOnTop'];

class FloatingFolders {
  constructor({ extensionUri, tree, layout, router, log, scope }) {
    this.extensionUri = extensionUri;
    this.tree = tree;
    this.layout = layout;
    this.router = router;
    this.log = log;
    // The project this window shows, or undefined for every project (Agent Focus).
    this.scope = scope;
    this.panel = undefined;
  }

  async show() {
    if (this.panel) {
      this.panel.reveal(undefined, false);
      return;
    }
    const media = vscode.Uri.joinPath(this.extensionUri, 'media');
    const panel = vscode.window.createWebviewPanel(
      VIEW_TYPE,
      'Session Folders',
      { viewColumn: vscode.ViewColumn.Active, preserveFocus: false },
      { enableScripts: true, retainContextWhenHidden: true, localResourceRoots: [media] },
    );
    this.panel = panel;
    panel.iconPath = vscode.Uri.joinPath(media, 'icon.svg');
    panel.webview.html = page(panel.webview, media);
    const subscriptions = [
      panel.webview.onDidReceiveMessage((message) => this.onMessage(message).catch((err) => this.fail(err))),
      this.tree.onDidChangeTreeData(() => this.post().catch((err) => this.log.error(err))),
    ];
    panel.onDidDispose(() => {
      subscriptions.forEach((d) => d && d.dispose && d.dispose());
      if (this.panel === panel) this.panel = undefined;
    });
    await this.moveToOwnWindow(panel);
  }

  async moveToOwnWindow(panel) {
    // The move command takes whichever editor is active, so make sure that's this panel.
    if (!(await waitFor(() => panel.active, 2000))) {
      this.log.info('The folders panel never became the active editor, so it was not moved');
      await this.notMoved(panel);
      return;
    }
    try {
      await vscode.commands.executeCommand(MOVE_TO_NEW_WINDOW);
    } catch (err) {
      this.log.error(err);
      await this.notMoved(panel);
      return;
    }
    await delay(400);
    for (const id of WINDOW_TWEAKS) {
      try {
        await vscode.commands.executeCommand(id);
      } catch (err) {
        this.log.info(`${id} failed: ${err instanceof Error ? err.message : String(err)}`);
      }
    }
    this.log.info('Opened the folders window');
  }

  // In Agent Focus the editor area is hidden, so a panel left there can't be
  // seen. In a normal window it stays usable as a tab.
  async notMoved(panel) {
    if (await isAgentFocusWindow()) {
      panel.dispose();
      vscode.window.showErrorMessage("Session Folders: the folders window couldn't be opened here.");
    } else {
      vscode.window.showWarningMessage("Session Folders couldn't open its own window, so the folders opened as a tab.");
    }
  }

  async sessions() {
    if (!this.tree.loaded) await this.tree.load();
    return this.tree.sessions;
  }

  // The projects the window shows: every one in Agent Focus, else this window's own.
  async projects(sessions, state) {
    const here = await this.scope();
    if (here !== undefined) return { grouped: false, projects: [{ key: here, label: labelForKey(here, sessions) }] };
    return { grouped: true, projects: listProjects(sessions, this.layout.folderProjects(state)) };
  }

  async post() {
    const panel = this.panel;
    if (!panel) return;
    const sessions = await this.sessions();
    const state = this.layout.read();
    const folderOf = (s) => this.layout.folderOf(state, s);
    const row = (s) => ({
      id: s.id,
      title: s.title,
      meta: actions.formatWhen(s.updatedMs),
      running: s.status === 'in_progress',
      tooltip: tooltip(s),
    });
    const { grouped, projects } = await this.projects(sessions, state);
    const shown = projects.map((project) => {
      const mine = sessions.filter((s) => s.projectKey === project.key);
      return {
        key: project.key,
        label: project.label,
        folders: actions.sortByName(this.layout.foldersOf(state, project.key)).map((folder) => ({
          id: folder.id,
          name: folder.name,
          sessions: mine.filter((s) => folderOf(s) === folder.id).map(row),
        })),
        loose: mine.filter((s) => !folderOf(s)).map(row),
      };
    });
    if (this.panel === panel) await panel.webview.postMessage({ type: 'state', grouped, projects: shown });
  }

  async onMessage(message) {
    if (!message || typeof message.type !== 'string') return;
    if (message.type === 'ready') {
      await this.post();
      return;
    }
    const sessions = await this.sessions();
    const session = typeof message.id === 'string' ? sessions.find((s) => s.id === message.id) : undefined;
    const state = this.layout.read();
    const folder = typeof message.id === 'string' ? state.folders.find((f) => f.id === message.id) : undefined;

    switch (message.type) {
      case 'open':
        if (session) await this.router.open(session);
        return;
      case 'move':
        if (!session) return;
        await actions.moveToFolder(this.layout, [session], { currentFolderId: this.layout.folderOf(state, session) });
        break;
      case 'remove':
        if (!session) return;
        await this.layout.assign([session], undefined);
        break;
      case 'drop': {
        const ids = Array.isArray(message.ids) ? message.ids.filter((id) => typeof id === 'string') : [];
        const dropped = sessions.filter((s) => ids.includes(s.id));
        if (!dropped.length) return;
        let folderId;
        if (message.folderId !== null && message.folderId !== undefined) {
          if (!state.folders.some((f) => f.id === message.folderId)) return;
          folderId = message.folderId;
        }
        // A conversation only goes into a folder of its own project; assign leaves the rest.
        if (!(await this.layout.assign(dropped, folderId))) return;
        break;
      }
      case 'newFolder': {
        const { grouped, projects } = await this.projects(sessions, state);
        const project = grouped ? await actions.chooseProject(projects) : projects[0].key;
        await actions.newFolder(this.layout, project);
        break;
      }
      case 'renameFolder':
        if (folder) await actions.renameFolder(this.layout, folder);
        break;
      case 'deleteFolder':
        if (folder) await actions.deleteFolder(this.layout, folder);
        break;
      default:
        return;
    }
    this.tree.changed();
  }

  fail(err) {
    this.log.error(err);
    const message = err instanceof Error ? err.message : String(err);
    vscode.window.showErrorMessage(`Session Folders: ${message}`);
  }

  dispose() {
    if (this.panel) this.panel.dispose();
  }
}

function tooltip(session) {
  const lines = [session.title, session.project];
  if (session.updatedMs) {
    lines.push(`Last active ${new Date(session.updatedMs).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })}`);
  }
  if (session.status === 'in_progress') lines.push('Running');
  return lines.join('\n');
}

function page(webview, media) {
  const nonce = crypto.randomBytes(16).toString('base64');
  const script = webview.asWebviewUri(vscode.Uri.joinPath(media, 'float.js'));
  const style = webview.asWebviewUri(vscode.Uri.joinPath(media, 'float.css'));
  return `<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src ${webview.cspSource}; script-src 'nonce-${nonce}';">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<link rel="stylesheet" href="${style}">
<title>Session Folders</title>
</head>
<body>
<div class="bar"><button id="new-folder" class="bar-btn" type="button">New folder</button></div>
<div id="list" role="tree" aria-label="Conversations"></div>
<script nonce="${nonce}" src="${script}"></script>
</body>
</html>`;
}

async function waitFor(check, ms) {
  const end = Date.now() + ms;
  for (;;) {
    if (check()) return true;
    if (Date.now() >= end) return false;
    await delay(50);
  }
}

function delay(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

module.exports = { FloatingFolders };
