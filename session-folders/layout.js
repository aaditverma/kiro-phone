'use strict';

// The folder layout, shared by every Kiro window (Agent Focus included). It is
// one JSON file in the extension's own global storage, so Kiro's session files
// are never written to:
//   { "folders": [{ "id", "name", "project" }], "assignments": { "<session id>": "<folder id>" } }
//
// Since 0.4 every folder belongs to one project. `project` is the key
// sessions.js gives each conversation (`projectKey`: its root folders,
// normalised, joined by "\0"; "" for No Project), and a folder only ever holds
// conversations with that key.

const fs = require('fs');
const path = require('path');

// Version 0.1 kept the layout per workspace, in workspaceState.
const LEGACY_KEY = 'sessionFolders.layout.v1';
const MIGRATED_KEY = 'sessionFolders.layout.v1.migratedToShared';

function sanitise(raw) {
  const folders = Array.isArray(raw && raw.folders) ? raw.folders : [];
  const assignments = raw && raw.assignments && typeof raw.assignments === 'object' ? raw.assignments : {};
  const clean = {
    folders: folders
      .filter((f) => f && typeof f.id === 'string' && typeof f.name === 'string')
      .map((f) => (typeof f.project === 'string' ? { id: f.id, name: f.name, project: f.project } : { id: f.id, name: f.name })),
    assignments: {},
  };
  for (const [sessionId, folderId] of Object.entries(assignments)) {
    if (typeof folderId === 'string') clean.assignments[sessionId] = folderId;
  }
  return clean;
}

/**
 * Gives each folder that has no project yet (a 0.3 file, or one a 0.3 window
 * wrote since) the project most of its conversations belong to. A folder with
 * none of its conversations left takes `fallback`, the project of the window
 * doing this, or waits when there is none (Agent Focus). Changes `state` and
 * returns whether anything changed.
 */
function resolveProjects(state, sessions, fallback) {
  const projectOf = new Map(sessions.map((s) => [s.id, s.projectKey]));
  let changed = false;
  for (const folder of state.folders) {
    if (typeof folder.project === 'string') continue;
    const counts = new Map();
    for (const [sessionId, folderId] of Object.entries(state.assignments)) {
      if (folderId !== folder.id || !projectOf.has(sessionId)) continue;
      const key = projectOf.get(sessionId);
      counts.set(key, (counts.get(key) || 0) + 1);
    }
    let best;
    for (const [key, n] of counts) {
      if (best === undefined || n > counts.get(best)) best = key;
    }
    const project = best !== undefined ? best : fallback;
    if (typeof project !== 'string') continue;
    folder.project = project;
    changed = true;
  }
  return changed;
}

class Layout {
  constructor(dir) {
    this.dir = dir;
    this.file = path.join(dir, 'layout.json');
    // Until the conversations are known, a folder without a project stays
    // without one: guessing from nothing would put every old folder in
    // whichever window happened to start first.
    this.sessions = undefined;
    this.fallback = undefined;
  }

  /**
   * The conversations folders' projects are worked out from, and the project
   * of this window (undefined in Agent Focus). Called after every reload.
   */
  useSessions(sessions, fallback) {
    this.sessions = sessions;
    this.fallback = fallback;
  }

  // For display: an unreadable file shows as no folders.
  read() {
    try {
      return this.readStrict();
    } catch {
      return sanitise({});
    }
  }

  // For changes: refuses to go on if the file exists but can't be parsed, so a
  // bad file is never overwritten with an empty layout.
  readStrict({ resolve = true } = {}) {
    let text;
    try {
      text = fs.readFileSync(this.file, 'utf8');
    } catch (err) {
      if (err && err.code === 'ENOENT') return sanitise({});
      throw err;
    }
    let state;
    try {
      state = sanitise(JSON.parse(text));
    } catch {
      throw new Error(`the folder layout file can't be read: ${this.file}`);
    }
    if (resolve && this.sessions) resolveProjects(state, this.sessions, this.fallback);
    return state;
  }

  async write(state) {
    await fs.promises.mkdir(this.dir, { recursive: true });
    const tmp = `${this.file}.${process.pid}.${Date.now()}.tmp`;
    await fs.promises.writeFile(tmp, JSON.stringify(sanitise(state), null, 2) + '\n', 'utf8');
    await fs.promises.rename(tmp, this.file);
  }

  /** Saves the projects `resolveProjects` works out, if the file still lacks any. */
  async settle() {
    if (!this.sessions) return false;
    const state = this.readStrict({ resolve: false });
    if (!resolveProjects(state, this.sessions, this.fallback)) return false;
    await this.write(state);
    return true;
  }

  /** The folder `session` is filed in, if that folder exists and is in the session's own project. */
  folderOf(state, session) {
    const id = state.assignments[session.id];
    if (!id) return undefined;
    const folder = state.folders.find((f) => f.id === id);
    return folder && folder.project === session.projectKey ? id : undefined;
  }

  foldersOf(state, project) {
    return state.folders.filter((f) => f.project === project);
  }

  /** Every project that has a folder. */
  folderProjects(state) {
    return [...new Set(state.folders.map((f) => f.project).filter((p) => typeof p === 'string'))];
  }

  /** Folder names only need to be unique within their project. */
  nameTaken(name, project, exceptId) {
    const key = name.toLocaleLowerCase();
    return this.read().folders.some(
      (f) => f.id !== exceptId && f.project === project && f.name.toLocaleLowerCase() === key,
    );
  }

  async addFolder(name, project) {
    if (typeof project !== 'string') throw new Error('a folder needs a project');
    const state = this.readStrict();
    const folder = { id: newId(), name, project };
    state.folders.push(folder);
    await this.write(state);
    return folder;
  }

  async renameFolder(id, name) {
    const state = this.readStrict();
    const folder = state.folders.find((f) => f.id === id);
    if (!folder) return;
    folder.name = name;
    await this.write(state);
  }

  async deleteFolder(id) {
    const state = this.readStrict();
    state.folders = state.folders.filter((f) => f.id !== id);
    for (const [sessionId, folderId] of Object.entries(state.assignments)) {
      if (folderId === id) delete state.assignments[sessionId];
    }
    await this.write(state);
  }

  /**
   * Files `sessions` in the folder, or takes them out of their folders when
   * `folderId` is undefined. Only conversations of the folder's own project
   * are filed; the rest are left where they are. Returns how many changed.
   */
  async assign(sessions, folderId) {
    const state = this.readStrict();
    let folder;
    if (folderId) {
      folder = state.folders.find((f) => f.id === folderId);
      if (!folder || typeof folder.project !== 'string') return 0;
    }
    let changed = 0;
    for (const session of sessions) {
      if (folder) {
        if (session.projectKey !== folder.project) continue;
        state.assignments[session.id] = folder.id;
      } else {
        delete state.assignments[session.id];
      }
      changed++;
    }
    if (changed) await this.write(state);
    return changed;
  }

  /**
   * Copies a 0.1 per-workspace layout into the shared file once, into this
   * window's project. Folders with the same name in that project are merged.
   * The old copy stays in workspaceState as a backup.
   */
  async migrateFrom(memento, project) {
    if (typeof project !== 'string') return false;
    if (memento.get(MIGRATED_KEY)) return false;
    const legacy = sanitise(memento.get(LEGACY_KEY) || {});
    if (!legacy.folders.length) return false;
    const state = this.readStrict({ resolve: false });
    const idMap = new Map();
    for (const folder of legacy.folders) {
      const key = folder.name.toLocaleLowerCase();
      const match = state.folders.find(
        (f) => f.id === folder.id || ((f.project === project || f.project === undefined) && f.name.toLocaleLowerCase() === key),
      );
      if (match) {
        if (match.project === undefined) match.project = project;
        idMap.set(folder.id, match.id);
      } else {
        state.folders.push({ id: folder.id, name: folder.name, project });
        idMap.set(folder.id, folder.id);
      }
    }
    for (const [sessionId, folderId] of Object.entries(legacy.assignments)) {
      const target = idMap.get(folderId);
      if (target && !(sessionId in state.assignments)) state.assignments[sessionId] = target;
    }
    await this.write(state);
    await memento.update(MIGRATED_KEY, true);
    return true;
  }
}

function newId() {
  return Date.now().toString(36) + Math.random().toString(36).slice(2, 8);
}

module.exports = { Layout, newId, resolveProjects };
