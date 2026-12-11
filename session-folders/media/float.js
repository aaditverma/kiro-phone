// The page inside the floating folders window. All text is set with
// textContent; the only HTML strings are the fixed icons below.
//
// Since 0.4 every folder belongs to one project. In Agent Focus (`grouped`)
// each project gets a heading with its own folders and its conversations not in
// a folder under it; in a project's own window only that project shows. A
// conversation can only be dropped inside its own project.
(function () {
  'use strict';

  const vscode = acquireVsCodeApi();
  const MIME = 'application/x-kiro-session-ids';
  const saved = vscode.getState() || {};
  const collapsed = new Set(Array.isArray(saved.collapsed) ? saved.collapsed : []);
  const list = document.getElementById('list');
  let state = { grouped: false, projects: [] };
  let dragIds = null;
  let dragProject = null;
  let dropGroup = null;

  const ICONS = {
    chevron: '<svg viewBox="0 0 16 16"><path d="M4 6l4 4 4-4"/></svg>',
    folder: '<svg viewBox="0 0 16 16"><path d="M1.5 3.5h4.5l1.5 1.5h7v8h-13z"/></svg>',
    loose: '<svg viewBox="0 0 16 16"><path d="M3 4.5h10M3 8h10M3 11.5h10"/></svg>',
    chat: '<svg viewBox="0 0 16 16"><path d="M2.5 3h11v7.5h-6l-3 2.5v-2.5h-2z"/></svg>',
    move: '<svg viewBox="0 0 16 16"><path d="M1.5 3.5h4.5l1.5 1.5h7v8h-13z"/><path d="M5.5 9h5M8.5 7l2 2-2 2"/></svg>',
    remove: '<svg viewBox="0 0 16 16"><path d="M4.5 4.5l7 7M11.5 4.5l-7 7"/></svg>',
    edit: '<svg viewBox="0 0 16 16"><path d="M3 13v-2l7.5-7.5 2 2L5 13z"/></svg>',
    trash: '<svg viewBox="0 0 16 16"><path d="M3 4.5h10M6.5 4.5V3h3v1.5M4.5 4.5l.7 8.5h5.6l.7-8.5"/></svg>',
  };

  function send(message) {
    vscode.postMessage(message);
  }

  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function icon(name, className) {
    const span = el('span', 'icon' + (className ? ' ' + className : ''));
    span.setAttribute('aria-hidden', 'true');
    span.innerHTML = ICONS[name];
    return span;
  }

  function actionButton(iconName, label, onClick) {
    const button = el('button', 'act');
    button.type = 'button';
    button.title = label;
    button.setAttribute('aria-label', label);
    button.appendChild(icon(iconName));
    button.addEventListener('click', (event) => {
      event.stopPropagation();
      onClick();
    });
    button.addEventListener('keydown', (event) => event.stopPropagation());
    return button;
  }

  function saveCollapsed() {
    vscode.setState({ collapsed: [...collapsed] });
  }

  function render() {
    const active = document.activeElement;
    const focusKey = active && active.dataset ? active.dataset.key : undefined;
    list.textContent = '';
    const shown = state.projects.filter((p) => p.folders.length || p.loose.length);
    if (!shown.length) {
      const text = state.grouped ? 'No Kiro conversations found.' : 'No conversations or folders in this project yet.';
      list.appendChild(el('div', 'empty', text));
      return;
    }
    for (const project of shown) {
      if (state.grouped) list.appendChild(el('div', 'section-label', project.label));
      for (const folder of project.folders) {
        list.appendChild(group({ key: 'folder:' + folder.id, kind: 'folder', label: folder.name, folderId: folder.id, project: project.key, sessions: folder.sessions }));
      }
      list.appendChild(group({ key: 'loose:' + project.key, kind: 'loose', label: 'Not in a folder', folderId: null, project: project.key, sessions: project.loose }));
    }
    if (focusKey) {
      const again = [...list.querySelectorAll('[data-key]')].find((node) => node.dataset.key === focusKey);
      if (again) again.focus();
    }
  }

  function group(g) {
    const wrap = el('div', 'group');
    const isCollapsed = collapsed.has(g.key);

    const header = el('div', 'header');
    header.tabIndex = 0;
    header.dataset.key = g.key;
    header.setAttribute('role', 'treeitem');
    header.setAttribute('aria-expanded', String(!isCollapsed));
    header.appendChild(icon('chevron', 'chevron' + (isCollapsed ? ' closed' : '')));
    header.appendChild(icon(g.kind === 'folder' ? 'folder' : 'loose'));
    header.appendChild(el('span', 'label', g.label));
    header.appendChild(el('span', 'count', String(g.sessions.length)));
    if (g.kind === 'folder') {
      const acts = el('span', 'acts');
      acts.appendChild(actionButton('edit', 'Rename folder', () => send({ type: 'renameFolder', id: g.folderId })));
      acts.appendChild(actionButton('trash', 'Delete folder', () => send({ type: 'deleteFolder', id: g.folderId })));
      header.appendChild(acts);
    }
    const toggle = () => {
      if (collapsed.has(g.key)) collapsed.delete(g.key);
      else collapsed.add(g.key);
      saveCollapsed();
      render();
    };
    header.addEventListener('click', toggle);
    header.addEventListener('keydown', (event) => {
      if (event.key === 'Enter' || event.key === ' ') {
        event.preventDefault();
        toggle();
      }
    });

    const rows = el('div', 'rows');
    rows.setAttribute('role', 'group');
    rows.hidden = isCollapsed;
    if (!g.sessions.length) rows.appendChild(el('div', 'placeholder', 'Empty'));
    for (const session of g.sessions) rows.appendChild(row(session, g));

    dropTarget(header, g, wrap);
    dropTarget(rows, g, wrap);
    wrap.append(header, rows);
    return wrap;
  }

  function row(session, g) {
    const node = el('div', 'row');
    node.tabIndex = 0;
    node.draggable = true;
    node.dataset.key = 'session:' + session.id;
    node.title = session.tooltip || session.title;
    node.setAttribute('role', 'treeitem');
    node.appendChild(session.running ? el('span', 'dot') : icon('chat'));
    node.appendChild(el('span', 'title', session.title));
    if (session.meta) node.appendChild(el('span', 'meta', session.meta));
    const acts = el('span', 'acts');
    acts.appendChild(actionButton('move', 'Move to folder', () => send({ type: 'move', id: session.id })));
    if (g.kind === 'folder') {
      acts.appendChild(actionButton('remove', 'Remove from folder', () => send({ type: 'remove', id: session.id })));
    }
    node.appendChild(acts);

    node.addEventListener('click', () => send({ type: 'open', id: session.id }));
    node.addEventListener('keydown', (event) => {
      if (event.key === 'Enter') {
        event.preventDefault();
        send({ type: 'open', id: session.id });
      }
    });
    node.addEventListener('dragstart', (event) => {
      dragIds = [session.id];
      dragProject = g.project;
      event.dataTransfer.setData(MIME, JSON.stringify(dragIds));
      event.dataTransfer.effectAllowed = 'move';
      node.classList.add('dragging');
    });
    node.addEventListener('dragend', () => {
      node.classList.remove('dragging');
      dragIds = null;
      dragProject = null;
      setDropGroup(null);
    });
    return node;
  }

  function carriesIds(event) {
    if (dragIds) return true;
    const types = event.dataTransfer ? event.dataTransfer.types : [];
    return Array.prototype.indexOf.call(types || [], MIME) !== -1;
  }

  // A conversation dragged from this page only lands inside its own project.
  function accepts(g) {
    return dragProject === null || dragProject === g.project;
  }

  function droppedIds(event) {
    try {
      const ids = JSON.parse(event.dataTransfer.getData(MIME));
      if (Array.isArray(ids)) return ids.filter((id) => typeof id === 'string');
    } catch (err) {
      // fall through to the ids remembered at dragstart
    }
    return dragIds || [];
  }

  function setDropGroup(node) {
    if (dropGroup === node) return;
    if (dropGroup) dropGroup.classList.remove('drop');
    dropGroup = node;
    if (dropGroup) dropGroup.classList.add('drop');
  }

  // g.folderId null means "take it out of its folder".
  function dropTarget(node, g, highlight) {
    node.addEventListener('dragover', (event) => {
      if (!carriesIds(event)) return;
      if (!accepts(g)) {
        setDropGroup(null);
        return;
      }
      event.preventDefault();
      event.dataTransfer.dropEffect = 'move';
      setDropGroup(highlight || node);
    });
    node.addEventListener('drop', (event) => {
      if (!carriesIds(event) || !accepts(g)) return;
      event.preventDefault();
      event.stopPropagation();
      const ids = droppedIds(event);
      setDropGroup(null);
      dragIds = null;
      dragProject = null;
      if (ids.length) send({ type: 'drop', ids, folderId: g.folderId });
    });
  }

  document.addEventListener('dragleave', (event) => {
    if (!event.relatedTarget) setDropGroup(null);
  });

  // Arrow keys move between the visible headers and rows.
  list.addEventListener('keydown', (event) => {
    if (event.key !== 'ArrowDown' && event.key !== 'ArrowUp') return;
    const items = [...list.querySelectorAll('.header, .row')].filter((node) => !node.closest('[hidden]'));
    const i = items.indexOf(document.activeElement);
    const next = items[event.key === 'ArrowDown' ? i + 1 : i - 1];
    if (next) {
      event.preventDefault();
      next.focus();
    }
  });

  document.getElementById('new-folder').addEventListener('click', () => send({ type: 'newFolder' }));

  function cleanProject(p) {
    if (!p || typeof p.key !== 'string') return null;
    return {
      key: p.key,
      label: typeof p.label === 'string' ? p.label : '',
      folders: Array.isArray(p.folders) ? p.folders.filter((f) => f && typeof f.id === 'string' && Array.isArray(f.sessions)) : [],
      loose: Array.isArray(p.loose) ? p.loose : [],
    };
  }

  window.addEventListener('message', (event) => {
    const message = event.data;
    if (!message || message.type !== 'state') return;
    state = {
      grouped: message.grouped === true,
      projects: Array.isArray(message.projects) ? message.projects.map(cleanProject).filter(Boolean) : [],
    };
    render();
  });

  send({ type: 'ready' });
})();
