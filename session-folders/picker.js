'use strict';

// The Option+Shift+F pick list: a folder, then a conversation. Buttons on the
// rows move conversations between folders, and rename or delete folders, so
// sorting works from inside Agent Focus too. Agent Focus serves every project,
// so there the folders are listed under their project's name; in a project's
// own window only that project's are.

const vscode = require('vscode');
const { listAllSessions, listProjects, labelForKey } = require('./sessions');
const actions = require('./actions');

let buttons;
function getButtons() {
  if (!buttons) {
    buttons = {
      move: { iconPath: new vscode.ThemeIcon('folder'), tooltip: 'Move to Folder…' },
      remove: { iconPath: new vscode.ThemeIcon('close'), tooltip: 'Remove from Folder' },
      rename: { iconPath: new vscode.ThemeIcon('edit'), tooltip: 'Rename Folder…' },
      del: { iconPath: new vscode.ThemeIcon('trash'), tooltip: 'Delete Folder' },
    };
  }
  return buttons;
}

/**
 * Shows one list and resolves with what happened:
 * { kind: 'accept', item } | { kind: 'button', item, button } | { kind: 'hide' }.
 */
function choose({ title, placeholder, items, activeKey, matchOnDescription = false }) {
  return new Promise((resolve) => {
    const qp = vscode.window.createQuickPick();
    let done = false;
    const finish = (result) => {
      if (done) return;
      done = true;
      resolve(result);
      qp.dispose();
    };
    qp.title = title;
    qp.placeholder = placeholder;
    qp.matchOnDescription = matchOnDescription;
    qp.items = items;
    qp.onDidAccept(() => finish({ kind: 'accept', item: qp.selectedItems[0] || qp.activeItems[0] }));
    qp.onDidTriggerItemButton((e) => finish({ kind: 'button', item: e.item, button: e.button }));
    qp.onDidHide(() => finish({ kind: 'hide' }));
    qp.show();
    const active = activeKey && items.find((item) => item.key === activeKey);
    if (active) qp.activeItems = [active];
  });
}

// The row to highlight after `item` leaves the list. Project headings are
// separators, which can't be highlighted, so they are skipped.
function neighbourKey(items, item) {
  const rows = items.filter((i) => i.key);
  const i = rows.indexOf(item);
  const next = rows[i + 1] || rows[i - 1];
  return next && next.key;
}

async function runPicker({ layout, router, scope, openFloating }) {
  const b = getButtons();
  let level = 'folders';
  let folderId;
  let looseProject;
  let activeKey;
  for (;;) {
    const all = await listAllSessions();
    const here = await scope();
    layout.useSessions(all, here);
    const state = layout.read();
    const folderOf = (s) => layout.folderOf(state, s);
    const grouped = here === undefined;
    const projects = grouped
      ? listProjects(all, layout.folderProjects(state))
      : [{ key: here, label: labelForKey(here, all) }];
    const ofProject = (key) => all.filter((s) => s.projectKey === key);

    if (level === 'folders') {
      const items = [];
      if (openFloating) items.push({ key: 'float', label: '$(window) Open Folders Window', action: 'float' });
      items.push({ key: 'new', label: '$(new-folder) New Folder…', action: 'new' });
      for (const project of projects) {
        if (grouped) items.push({ label: project.label, kind: vscode.QuickPickItemKind.Separator });
        const mine = ofProject(project.key);
        for (const folder of actions.sortByName(layout.foldersOf(state, project.key))) {
          items.push({
            key: `folder:${folder.id}`,
            label: `$(folder) ${folder.name}`,
            description: String(mine.filter((s) => folderOf(s) === folder.id).length),
            folder,
            buttons: [b.rename, b.del],
          });
        }
        items.push({
          key: `loose:${project.key}`,
          label: '$(list-unordered) Not in a folder',
          description: String(mine.filter((s) => !folderOf(s)).length),
          loose: project.key,
        });
      }
      const result = await choose({ title: 'Open a conversation', placeholder: 'Choose a folder', items, activeKey });
      if (result.kind === 'hide' || !result.item) return;
      const { item } = result;
      if (result.kind === 'button') {
        activeKey = item.key;
        if (result.button === b.rename) await actions.renameFolder(layout, item.folder);
        else if (result.button === b.del && (await actions.deleteFolder(layout, item.folder))) {
          activeKey = neighbourKey(items, item);
        }
        continue;
      }
      if (item.action === 'float') {
        await openFloating();
        return;
      }
      if (item.action === 'new') {
        const project = grouped ? await actions.chooseProject(projects) : here;
        const folder = await actions.newFolder(layout, project);
        activeKey = folder ? `folder:${folder.id}` : 'new';
        continue;
      }
      if (typeof item.loose === 'string') {
        folderId = undefined;
        looseProject = item.loose;
      } else {
        folderId = item.folder.id;
        looseProject = undefined;
      }
      level = 'list';
      activeKey = undefined;
      continue;
    }

    const folder = folderId === undefined ? undefined : state.folders.find((f) => f.id === folderId);
    if (folderId !== undefined && !folder) {
      level = 'folders';
      continue;
    }
    const list = folder
      ? ofProject(folder.project).filter((s) => folderOf(s) === folder.id)
      : ofProject(looseProject).filter((s) => !folderOf(s));
    const items = [{ key: 'back', label: '$(arrow-left) Back to Folders', back: true }];
    for (const session of list) {
      items.push({
        key: session.id,
        label: session.title,
        description: actions.formatWhen(session.updatedMs),
        session,
        buttons: folder ? [b.move, b.remove] : [b.move],
      });
    }
    const looseTitle = grouped ? `Not in a folder · ${labelForKey(looseProject, all)}` : 'Not in a folder';
    const result = await choose({
      title: folder ? folder.name : looseTitle,
      placeholder: list.length ? 'Choose a conversation' : 'No conversations here yet',
      items,
      activeKey,
      matchOnDescription: true,
    });
    if (result.kind === 'hide' || !result.item) return;
    const { item } = result;
    if (result.kind === 'button') {
      let moved = false;
      if (result.button === b.move) {
        moved = !!(await actions.moveToFolder(layout, [item.session], { currentFolderId: folder && folder.id }));
      } else if (result.button === b.remove) {
        await layout.assign([item.session], undefined);
        moved = true;
      }
      activeKey = moved ? neighbourKey(items, item) : item.key;
      continue;
    }
    if (item.back) {
      level = 'folders';
      activeKey = folder ? `folder:${folder.id}` : `loose:${looseProject}`;
      continue;
    }
    await router.open(item.session);
    return;
  }
}

module.exports = { runPicker };
