// Checks the key screen's typing aid (web/locked.html, headless): a hyphen after
// every four characters, capitals, at most 16 characters, deleting a hyphen
// doesn't put it straight back, pasting with or without hyphens gives the same,
// and nothing changes mid-composition. Run: node tests/key_format_check.js
"use strict";
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const html = fs.readFileSync(path.join(__dirname, "..", "web", "locked.html"), "utf8");
const script = html.match(/<script>([\s\S]*?)<\/script>/)[1];
const handlers = {};
const el = (id) => ({ id, value: "", textContent: "", disabled: false, hidden: false, innerHTML: "", attrs: {},
                      focus() {}, select() {}, setAttribute(k, v) { this.attrs[k] = v; },
                      classList: { add() {}, remove() {} },
                      addEventListener(type, fn) { handlers[id + ":" + type] = fn; } });
const els = {};
["form", "key", "go", "err", "ghost", "card", "done"].forEach((id) => { els[id] = el(id); });
vm.runInContext(script, vm.createContext({
  document: { getElementById: (id) => els[id] || (els[id] = el(id)), addEventListener() {} },
  window: { location: { reload() {} } }, setTimeout, clearTimeout, Promise,
  fetch: () => Promise.reject(new Error("offline")), console,
}));

const input = els.key;
const fire = (inputType, isComposing) => handlers["key:input"]({ inputType, isComposing: !!isComposing });
const reset = () => { input.value = ""; };
function type(s) { for (const ch of s) { input.value += ch; fire("insertText"); } }
function back() { input.value = input.value.slice(0, -1); fire("deleteContentBackward"); }
function paste(s) { input.value = s; fire("insertFromPaste"); }

const fails = [];
function check(name, got, want) {
  const ok = got === want;
  console.log((ok ? "PASS " : "FAIL ") + name + (ok ? "" : "  [got " + JSON.stringify(got) + ", want " + JSON.stringify(want) + "]"));
  if (!ok) fails.push(name);
}

type("abcd");
check("four characters, then a hyphen", input.value, "ABCD-");
type("efgh");
check("eight characters, two groups", input.value, "ABCD-EFGH-");
type("jklmnpqr");
check("the full key", input.value, "ABCD-EFGH-JKLM-NPQR");
type("x");
check("stops at 16 characters", input.value, "ABCD-EFGH-JKLM-NPQR");

reset(); type("abcd"); back();
check("deleting the hyphen doesn't put it straight back", input.value, "ABCD");
type("e");
check("typing on adds it again", input.value, "ABCD-E");

reset(); paste("abcdefghjklmnpqr");
check("pasting without hyphens", input.value, "ABCD-EFGH-JKLM-NPQR");
reset(); paste("ABCD-EFGH-JKLM-NPQR");
check("pasting with hyphens", input.value, "ABCD-EFGH-JKLM-NPQR");
reset(); paste(" ab cd ");
check("spaces and the like are dropped", input.value, "ABCD-");

// an authenticator code (22 Dec): up to 6 digits stay as typed, so 482913 isn't shown as 4829-13
reset(); type("4829");
check("four digits: no hyphen (it may be a code)", input.value, "4829");
type("13");
check("six digits stay as typed", input.value, "482913");
reset(); paste("482 913");
check("a pasted code with a space", input.value, "482913");
reset(); type("4829131");
check("a seventh character: the key's hyphens come back", input.value, "4829-131");
reset(); type("4829a");
check("a letter after digits: the hyphens come back", input.value, "4829-A");
reset(); type("2345"); type("6789abcdefgh");
check("a key that starts with digits still comes out whole", input.value, "2345-6789-ABCD-EFGH");
reset(); input.value = "ABCD"; fire("insertCompositionText", true);
check("nothing changes while the keyboard is composing", input.value, "ABCD");
handlers["key:compositionend"]();
check("then it formats", input.value, "ABCD-");

// The box fits the whole key on a narrow phone (11 Dec: on one, the end was cut off).
// Width of the 19-character key at the smallest text, against the room in the box at 360 px wide.
const css = html.match(/<style>([\s\S]*?)<\/style>/)[1];
const rule = (css.match(/\n\s*input\s*\{([^}]*)\}/) || [])[1] || "";
const spacing = parseFloat((rule.match(/letter-spacing:\s*([\d.]+)em/) || [])[1]);
const size = rule.match(/font-size:\s*clamp\(\s*([\d.]+)rem\s*,\s*([\d.]+)vw\s*,\s*([\d.]+)rem\s*\)/);
check("key box: letter-spacing at most .06em", spacing <= 0.06, true);
check("key box: text never below 16px (no iPhone zoom)", !!size && parseFloat(size[1]) >= 1, true);
if (size) {
  const px = Math.max(16 * parseFloat(size[1]), Math.min(16 * parseFloat(size[3]), 3.6 * parseFloat(size[2])));
  const keyWidth = 19 * px * (0.6 + spacing);                // monospace: about 0.6em a character
  const room = 360 - 2 * 14 - 2 * 16 - 2 * 10 - 2;          // page, card and box padding, border
  check("key box: the whole key fits a 360 px wide phone", keyWidth <= room, true);
}

console.log(fails.length ? "\n" + fails.length + " FAILED" : "\nALL PASSED");
process.exit(fails.length ? 1 : 0);
