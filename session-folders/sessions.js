'use strict';

// Reads Kiro's chat sessions straight from disk. Kiro doesn't document this
// layout, so this module only reads, and it tolerates missing or odd fields:
//   <kiro home>/sessions/<workspace hash>/sess_<uuid>/session.json

const fs = require('fs');
const os = require('os');
const path = require('path');

const caseInsensitive = process.platform === 'darwin' || process.platform === 'win32';

function kiroHome() {
  return process.env.KIRO_HOME || path.join(os.homedir(), '.kiro');
}

function sessionsDir() {
  return path.join(kiroHome(), 'sessions');
}

function cleanPaths(paths) {
  return Array.isArray(paths) ? paths.filter((p) => typeof p === 'string' && p.length > 0) : [];
}

function normalisePaths(paths) {
  return cleanPaths(paths)
    .map((p) => {
      const resolved = path.resolve(p);
      return caseInsensitive ? resolved.toLowerCase() : resolved;
    })
    .sort();
}

function samePaths(a, b) {
  return a.length === b.length && a.every((p, i) => p === b[i]);
}

// Same wording Agent Focus uses for its project groups.
function projectLabel(folders) {
  if (!folders.length) return 'No Project';
  return folders.map((p) => path.basename(p) || p).join(' + ');
}

function toMs(value) {
  const ms = typeof value === 'number' ? value : Date.parse(value);
  return Number.isFinite(ms) ? ms : 0;
}

// Agent Focus keeps its orchestrator's sessions in ~/.kiro-manager and never
// lists them as a project, so neither do we.
const orchestratorPaths = normalisePaths([path.join(os.homedir(), '.kiro-manager')]);

// Last good parse of each session.json, keyed by path. Kiro rewrites these files
// while a chat runs, so a read can land on a half-written file. The cached copy
// keeps that session in the list until the next change event.
const cache = new Map();

async function readSession(dir) {
  const file = path.join(dir, 'session.json');
  let stat;
  try {
    stat = await fs.promises.stat(file);
  } catch {
    cache.delete(file);
    return null;
  }
  const cached = cache.get(file);
  if (cached && cached.mtimeMs === stat.mtimeMs) return cached.session;
  try {
    const data = JSON.parse(await fs.promises.readFile(file, 'utf8'));
    const title = typeof data.title === 'string' ? data.title.trim() : '';
    const folders = cleanPaths(Array.isArray(data.rootPaths) ? data.rootPaths : data.workspacePaths);
    const paths = normalisePaths(folders);
    const session = {
      id: typeof data.id === 'string' && data.id ? data.id : path.basename(dir),
      title: title || 'Untitled session',
      status: typeof data.status === 'string' ? data.status : '',
      createdMs: toMs(data.createdAt),
      updatedMs: toMs(data.lastModifiedAt) || toMs(data.createdAt) || stat.mtimeMs,
      folders,
      paths,
      projectKey: paths.join('\0'),
      project: projectLabel(folders),
    };
    cache.set(file, { mtimeMs: stat.mtimeMs, session });
    return session;
  } catch {
    return cached ? cached.session : null;
  }
}

async function readDirs(dir) {
  try {
    const entries = await fs.promises.readdir(dir, { withFileTypes: true });
    return entries.filter((e) => e.isDirectory()).map((e) => e.name);
  } catch {
    return [];
  }
}

/** Every session in every project, newest first. */
async function listAllSessions() {
  const root = sessionsDir();
  const dirs = [];
  for (const bucket of await readDirs(root)) {
    if (bucket.startsWith('.')) continue;
    for (const name of await readDirs(path.join(root, bucket))) {
      if (name.startsWith('sess_')) dirs.push(path.join(root, bucket, name));
    }
  }
  const byId = new Map();
  for (const session of await Promise.all(dirs.map(readSession))) {
    if (!session || samePaths(session.paths, orchestratorPaths)) continue;
    const seen = byId.get(session.id);
    if (!seen || seen.updatedMs < session.updatedMs) byId.set(session.id, session);
  }
  return [...byId.values()].sort((a, b) => b.updatedMs - a.updatedMs);
}

/** Groups sessions by project, sorted by project name. */
function groupByProject(sessions) {
  const groups = new Map();
  for (const session of sessions) {
    let group = groups.get(session.projectKey);
    if (!group) {
      group = { key: session.projectKey, label: session.project, sessions: [] };
      groups.set(session.projectKey, group);
    }
    group.sessions.push(session);
  }
  return [...groups.values()].sort((a, b) => a.label.localeCompare(b.label, undefined, { sensitivity: 'base' }));
}

/**
 * A project's name for a key. Taken from one of its conversations, which keep
 * the folder names' own capitals; a key with none left is named from the key.
 */
function labelForKey(key, sessions) {
  const session = sessions.find((s) => s.projectKey === key);
  if (session) return session.project;
  return projectLabel(key ? key.split('\0') : []);
}

/**
 * Every project with a conversation or a folder (`folderProjects`), as
 * { key, label }, sorted by name like Agent Focus's own groups.
 */
function listProjects(sessions, folderProjects = []) {
  const keys = new Set([...sessions.map((s) => s.projectKey), ...folderProjects]);
  return [...keys]
    .map((key) => ({ key, label: labelForKey(key, sessions) }))
    .sort((a, b) => a.label.localeCompare(b.label, undefined, { sensitivity: 'base' }));
}

module.exports = {
  kiroHome,
  sessionsDir,
  listAllSessions,
  groupByProject,
  labelForKey,
  listProjects,
  normalisePaths,
  samePaths,
};
