// Throwaway: exercises the message Markdown renderer from app.js against sample
// chat text, with a tiny DOM stub, and prints the resulting structure so we can
// eyeball that bold / code / lists / paragraphs render and snake_case survives.
// (no browser needed). Sloppy mode on purpose so eval'd declarations leak in.
const fs = require("fs");
const path = require("path");

class Node {
  constructor(tag) { this.tag = tag; this.className = ""; this.children = []; this._text = null; }
  set textContent(v) { this._text = String(v); this.children = []; }
  get textContent() { return this._text; }
  appendChild(c) { this.children.push(c); return c; }
  setAttribute(k, v) { (this.attrs = this.attrs || {})[k] = String(v); }   // a code block's copy button has a label
}
class TextNode { constructor(t) { this.tag = "#text"; this._text = String(t); } get textContent() { return this._text; } }
global.document = { createElement: (t) => new Node(t), createTextNode: (t) => new TextNode(t) };
function text(tag, cls, s) { const e = new Node(tag); if (cls) e.className = cls; if (s != null) e.textContent = s; return e; }
const expandedIds = new Set();
const LONG_CHARS = 320;

const src = fs.readFileSync(path.join(__dirname, "..", "web", "app.js"), "utf8");
const start = src.indexOf("function renderMarkdown");
const end = src.indexOf("function groupState");
if (start < 0 || end < 0) { console.error("could not locate renderer block"); process.exit(1); }
eval(src.slice(start, end));

function ser(n, depth) {
  const pad = "  ".repeat(depth);
  if (n.tag === "#text") return pad + "· " + JSON.stringify(n._text) + "\n";
  let head = pad + "<" + n.tag + (n.className ? "." + n.className.replace(/ /g, ".") : "") + ">";
  if (n._text != null) return head + " " + JSON.stringify(n._text) + "\n";
  let out = head + "\n";
  for (const c of n.children) out += ser(c, depth + 1);
  return out;
}

const sample = [
  "Done. **Reload on your phone.**",
  "",
  "Try `curl -s http://x` and *italic* and keep session_id literal.",
  "",
  "Now in a chat:",
  "- Short messages show **in full**.",
  "- Long ones get a `Read more` link.",
  "",
  "1. first",
  "2. second",
  "",
  "## A heading",
  "",
  "```",
  "code line 1",
  "code line 2",
  "```",
  "Trailing line with mask_ml and snake_case_name untouched.",
].join("\n");

const md = messageBody({ id: "x", text: sample });
process.stdout.write(ser(md, 0));
