'use strict';

// Folder actions shared by the sidebar tab, the Agent Focus pick list and the
// floating folders window. Every folder belongs to one project, so each action
// works inside one project.

const vscode = require('vscode');

function sortByName(folders) {
  return [...folders].sort((a, b) => a.name.localeCompare(b.name, undefined, { numeric: true, sensitivity: 'base' }));
}

function formatWhen(ms) {
  if (!ms) return '';
  const date = new Date(ms);
  const now = new Date();
  if (date.toDateString() === now.toDateString()) {
    return date.toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit' });
  }
  const options = { day: 'numeric', month: 'short' };
  if (date.getFullYear() !== now.getFullYear()) options.year = 'numeric';
  return date.toLocaleDateString(undefined, options);
}

async function askFolderName(layout, project, { value = '', exceptId } = {}) {
  const name = await vscode.window.showInputBox({
    title: exceptId ? 'Rename folder' : 'New folder',
    prompt: 'Folder name',
    value,
    validateInput: (text) => {
      const trimmed = text.trim();
      if (!trimmed) return 'Enter a name.';
      if (trimmed.length > 100) return 'Use 100 characters or fewer.';
      if (layout.nameTaken(trimmed, project, exceptId)) return 'This project already has a folder with this name.';
      return undefined;
    },
  });
  return name === undefined ? undefined : name.trim();
}

/**
 * Asks which project a new folder is for, where several are shown (Agent
 * Focus). `projects` is a list of { key, label }. Returns the key, or
 * undefined if cancelled.
 */
async function chooseProject(projects) {
  if (!projects.length) return undefined;
  if (projects.length === 1) return projects[0].key;
  const choice = await vscode.window.showQuickPick(
    projects.map((p) => ({ label: `$(root-folder) ${p.label}`, key: p.key })),
    { title: 'New folder', placeHolder: 'Which project is the folder for?' },
  );
  return choice ? choice.key : undefined;
}

/** Makes a folder in `project`. Returns it, or undefined if cancelled. */
async function newFolder(layout, project) {
  if (typeof project !== 'string') return undefined;
  const name = await askFolderName(layout, project);
  return name ? layout.addFolder(name, project) : undefined;
}

/**
 * Asks for a folder of the conversations' own project (or a new one there)
 * and files them in it. `currentFolderId` is left out of the list. Returns
 * the folder, or undefined if cancelled.
 */
async function moveToFolder(layout, sessions, { currentFolderId } = {}) {
  if (!sessions.length) return undefined;
  const project = sessions[0].projectKey;
  if (sessions.some((s) => s.projectKey !== project)) {
    await vscode.window.showWarningMessage(
      'Choose conversations from one project. A folder only holds its own project’s conversations.',
    );
    return undefined;
  }
  const picks = sortByName(layout.foldersOf(layout.read(), project))
    .filter((folder) => folder.id !== currentFolderId)
    .map((folder) => ({ label: `$(folder) ${folder.name}`, folder }));
  const choice = await vscode.window.showQuickPick([...picks, { label: '$(new-folder) New Folder…', isNew: true }], {
    title: sessions.length === 1 ? 'Move to folder' : `Move ${sessions.length} conversations to a folder`,
    placeHolder: 'Choose a folder',
  });
  if (!choice) return undefined;
  const folder = choice.isNew ? await newFolder(layout, project) : choice.folder;
  if (!folder) return undefined;
  await layout.assign(sessions, folder.id);
  return folder;
}

/** True if the folder was renamed. */
async function renameFolder(layout, folder) {
  const name = await askFolderName(layout, folder.project, { value: folder.name, exceptId: folder.id });
  if (!name || name === folder.name) return false;
  await layout.renameFolder(folder.id, name);
  return true;
}

/** True if the folder was deleted. */
async function deleteFolder(layout, folder) {
  const answer = await vscode.window.showWarningMessage(
    `Delete the folder "${folder.name}"?`,
    { modal: true, detail: 'Its conversations move out of the folder. Nothing is deleted from Kiro.' },
    'Delete',
  );
  if (answer !== 'Delete') return false;
  await layout.deleteFolder(folder.id);
  return true;
}

module.exports = {
  sortByName,
  formatWhen,
  askFolderName,
  chooseProject,
  newFolder,
  moveToFolder,
  renameFolder,
  deleteFolder,
};
