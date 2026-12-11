'use strict';
// Checks media/float.js (the floating window's page) in jsdom: folders belong to a
// project, and Agent Focus groups them under each project. jsdom isn't part of Kiro
// Phone, so this is skipped where it isn't installed (npm install jsdom to run it).
// Run: node session-folders/tests/page-check.js
const assert = require('assert');
const fs = require('fs');
const path = require('path');
let JSDOM;
try {
  ({ JSDOM } = require('jsdom'));
} catch (e) {
  console.log('skipped: jsdom is not installed');
  process.exit(0);
}

const script = fs.readFileSync(path.join(__dirname, '..', 'media', 'float.js'), 'utf8');
const dom = new JSDOM(
  '<!DOCTYPE html><body><div class="bar"><button id="new-folder" type="button">New folder</button></div><div id="list"></div></body>',
  { runScripts: 'outside-only' },
);
const { window } = dom;
const { document } = window;
const sent = [];
let savedState;
window.acquireVsCodeApi = () => ({
  // Like the real postMessage, pass a copy across, not the page's own object.
  postMessage: (m) => sent.push(JSON.parse(JSON.stringify(m))),
  getState: () => savedState,
  setState: (s) => {
    savedState = JSON.parse(JSON.stringify(s));
  },
});
window.eval(script);

assert.deepStrictEqual(sent.shift(), { type: 'ready' }, 'asks for the state on load');

const evil = '<img src=x onerror="window.pwned=1">';
const grouped = {
  type: 'state',
  grouped: true,
  projects: [
    {
      key: 'al',
      label: 'alpha',
      folders: [
        { id: 'f1', name: 'Reviews', sessions: [{ id: 's1', title: 'Review round', meta: 'Nov 13', running: false, tooltip: 'Review round' }] },
        { id: 'f2', name: evil, sessions: [] },
      ],
      loose: [
        { id: 's2', title: evil, meta: '11:47', running: true, tooltip: 't' },
        { id: 's3', title: 'Sign-in work', meta: 'Nov 19', running: false, tooltip: 't' },
      ],
    },
    {
      key: 'be',
      label: 'beta',
      folders: [{ id: 'f3', name: 'Beta folder', sessions: [] }],
      loose: [{ id: 's4', title: 'Beta chat', meta: 'Nov 3', running: false, tooltip: 't' }],
    },
    { key: 'none', label: 'Nothing here', folders: [], loose: [] },
  ],
};
window.dispatchEvent(new window.MessageEvent('message', { data: grouped }));

const headers = () => [...document.querySelectorAll('.header')];
const rows = () => [...document.querySelectorAll('.row')];
const labelOf = (h) => h.querySelector('.label').textContent;
const groupOf = (name) => headers().find((h) => labelOf(h) === name).closest('.group');

// Each project: a heading, its folders, then its "Not in a folder". An empty project is left out.
assert.deepStrictEqual([...document.querySelectorAll('.section-label')].map((n) => n.textContent), ['alpha', 'beta']);
assert.deepStrictEqual(
  [...document.getElementById('list').children].map((n) => (n.classList.contains('section-label') ? `# ${n.textContent}` : labelOf(n.querySelector('.header')))),
  ['# alpha', 'Reviews', evil, 'Not in a folder', '# beta', 'Beta folder', 'Not in a folder'],
);
assert.deepStrictEqual(headers().map((h) => h.querySelector('.count').textContent), ['1', '0', '2', '0', '1']);
assert.strictEqual(rows().length, 4);
assert.strictEqual(document.querySelectorAll('img').length, 0, 'titles are text, not HTML');
assert.strictEqual(window.pwned, undefined);
assert.strictEqual(document.querySelectorAll('.placeholder').length, 2, 'empty folders say Empty');
assert.strictEqual(rows()[1].querySelector('.dot') !== null, true, 'running conversation shows a dot');
// Remove button only on conversations inside a folder; rename/delete only on folders.
assert.strictEqual(rows()[0].querySelectorAll('.act').length, 2);
assert.strictEqual(rows()[1].querySelectorAll('.act').length, 1);
assert.strictEqual(headers()[0].querySelectorAll('.act').length, 2);
assert.strictEqual(headers()[2].querySelectorAll('.act').length, 0, 'Not in a folder has no folder buttons');

// Click a conversation: open. Click its move button: move only.
rows()[2].click();
assert.deepStrictEqual(sent.shift(), { type: 'open', id: 's3' });
rows()[2].querySelector('.act').click();
assert.deepStrictEqual(sent.shift(), { type: 'move', id: 's3' });
assert.strictEqual(sent.length, 0, 'button click does not also open');
rows()[0].querySelectorAll('.act')[1].click();
assert.deepStrictEqual(sent.shift(), { type: 'remove', id: 's1' });
headers()[0].querySelectorAll('.act')[0].click();
assert.deepStrictEqual(sent.shift(), { type: 'renameFolder', id: 'f1' });
headers()[1].querySelectorAll('.act')[1].click();
assert.deepStrictEqual(sent.shift(), { type: 'deleteFolder', id: 'f2' });
assert(headers()[1].closest('.group').querySelector('.rows').hidden === false, 'button click does not toggle');
document.getElementById('new-folder').click();
assert.deepStrictEqual(sent.shift(), { type: 'newFolder' });

// Enter on a conversation opens it.
rows()[3].dispatchEvent(new window.KeyboardEvent('keydown', { key: 'Enter', bubbles: true }));
assert.deepStrictEqual(sent.shift(), { type: 'open', id: 's4' });

// Collapse a project's "Not in a folder"; the choice is remembered per project.
headers()[4].click();
assert.strictEqual(headers()[4].closest('.group').querySelector('.rows').hidden, true);
assert.strictEqual(headers()[4].getAttribute('aria-expanded'), 'false');
assert.deepStrictEqual(savedState, { collapsed: ['loose:be'] });
assert.strictEqual(headers()[2].closest('.group').querySelector('.rows').hidden, false, 'alpha’s stays open');
window.dispatchEvent(new window.MessageEvent('message', { data: grouped }));
assert.strictEqual(headers()[4].closest('.group').querySelector('.rows').hidden, true, 'stays collapsed after an update');

// Arrow keys skip rows hidden inside a collapsed group.
headers()[2].focus();
document.getElementById('list').dispatchEvent(new window.KeyboardEvent('keydown', { key: 'ArrowDown', bubbles: true }));
assert.strictEqual(document.activeElement, rows()[1]);
headers()[3].focus();
document.getElementById('list').dispatchEvent(new window.KeyboardEvent('keydown', { key: 'ArrowDown', bubbles: true }));
assert.strictEqual(document.activeElement, headers()[4]);
document.getElementById('list').dispatchEvent(new window.KeyboardEvent('keydown', { key: 'ArrowDown', bubbles: true }));
assert.strictEqual(document.activeElement, headers()[4], 'nothing below a collapsed last group');

// Drag and drop.
function fakeTransfer() {
  return {
    types: [],
    data: {},
    dropEffect: '',
    effectAllowed: '',
    setData(k, v) {
      this.data[k] = v;
      if (!this.types.includes(k)) this.types.push(k);
    },
    getData(k) {
      return this.data[k] || '';
    },
  };
}
function fire(node, type, dataTransfer) {
  const event = new window.Event(type, { bubbles: true, cancelable: true });
  Object.defineProperty(event, 'dataTransfer', { value: dataTransfer });
  node.dispatchEvent(event);
  return event;
}
// A alpha conversation onto a alpha folder's header: accepted.
let dt = fakeTransfer();
fire(rows()[2], 'dragstart', dt);
assert(rows()[2].classList.contains('dragging'));
const over = fire(headers()[0], 'dragover', dt);
assert.strictEqual(over.defaultPrevented, true, 'own project’s folder accepts the drop');
assert(headers()[0].closest('.group').classList.contains('drop'), 'folder is highlighted');
fire(headers()[0], 'drop', dt);
assert.deepStrictEqual(sent.shift(), { type: 'drop', ids: ['s3'], folderId: 'f1' });
assert.strictEqual(document.querySelectorAll('.drop').length, 0, 'highlight cleared');
fire(rows()[2], 'dragend', dt);
// ...onto beta's folder: refused, not highlighted, nothing sent.
dt = fakeTransfer();
fire(rows()[2], 'dragstart', dt);
const across = fire(groupOf('Beta folder').querySelector('.header'), 'dragover', dt);
assert.strictEqual(across.defaultPrevented, false, 'another project’s folder refuses it');
assert.strictEqual(document.querySelectorAll('.drop').length, 0, 'and is not highlighted');
fire(groupOf('Beta folder').querySelector('.header'), 'drop', dt);
assert.strictEqual(sent.length, 0, 'nothing sent');
fire(rows()[2], 'dragend', dt);
// A filed conversation onto its own project's "Not in a folder": out of its folder.
dt = fakeTransfer();
fire(rows()[0], 'dragstart', dt);
const alphaLoose = headers()[2].closest('.group').querySelector('.rows');
fire(alphaLoose, 'dragover', dt);
fire(alphaLoose, 'drop', dt);
assert.deepStrictEqual(sent.shift(), { type: 'drop', ids: ['s1'], folderId: null });
fire(rows()[0], 'dragend', dt);
// ...but not onto beta's.
dt = fakeTransfer();
fire(rows()[0], 'dragstart', dt);
const betaLoose = headers()[4];
assert.strictEqual(fire(betaLoose, 'dragover', dt).defaultPrevented, false);
fire(betaLoose, 'drop', dt);
assert.strictEqual(sent.length, 0);
fire(rows()[0], 'dragend', dt);
// Project headings aren't drop targets.
dt = fakeTransfer();
fire(rows()[0], 'dragstart', dt);
assert.strictEqual(fire(document.querySelector('.section-label'), 'dragover', dt).defaultPrevented, false);
fire(rows()[0], 'dragend', dt);
// Something that isn't one of our conversations (a file from Finder) is refused.
const foreign = { types: ['Files'], getData: () => '', dropEffect: '' };
assert.strictEqual(fire(headers()[0], 'dragover', foreign).defaultPrevented, false);
fire(headers()[0], 'drop', foreign);
assert.strictEqual(sent.length, 0);

// A project's own window: that project only, no headings.
window.dispatchEvent(new window.MessageEvent('message', { data: { type: 'state', grouped: false, projects: [grouped.projects[0]] } }));
assert.strictEqual(document.querySelectorAll('.section-label').length, 0, 'no project heading');
assert.deepStrictEqual(headers().map(labelOf), ['Reviews', evil, 'Not in a folder']);
// ...with nothing in it yet.
window.dispatchEvent(new window.MessageEvent('message', { data: { type: 'state', grouped: false, projects: [{ key: 'be', label: 'beta', folders: [], loose: [] }] } }));
assert.strictEqual(document.querySelector('.empty').textContent, 'No conversations or folders in this project yet.');

// No conversations at all in Agent Focus.
window.dispatchEvent(new window.MessageEvent('message', { data: { type: 'state', grouped: true, projects: [] } }));
assert.strictEqual(document.querySelector('.empty').textContent, 'No Kiro conversations found.');
// Junk messages and malformed projects are ignored.
window.dispatchEvent(new window.MessageEvent('message', { data: { type: 'other' } }));
window.dispatchEvent(new window.MessageEvent('message', { data: null }));
assert.strictEqual(document.querySelector('.empty').textContent, 'No Kiro conversations found.');
window.dispatchEvent(new window.MessageEvent('message', { data: { type: 'state', grouped: true, projects: [null, { label: 'no key' }, { key: 'k', label: 'K', folders: 'x', loose: [{ id: 'z', title: 'Z', meta: '' }] }] } }));
assert.deepStrictEqual(headers().map(labelOf), ['Not in a folder']);
assert.strictEqual(rows().length, 1);

console.log('page checks passed');
