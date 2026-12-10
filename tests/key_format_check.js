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
const el = (id) => ({ id, value: "", textContent: "", disabled: false, focus() {}, select() {},
                      addEventListener(type, fn) { handlers[id + ":" + type] = fn; } });
const els = { form: el("form"), key: el("key"), go: el("go"), err: el("err") };
vm.runInContext(script, vm.createContext({
  document: { getElementById: (id) => els[id] }, window: { location: { reload() {} } },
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

reset(); input.value = "ABCD"; fire("insertCompositionText", true);
check("nothing changes while the keyboard is composing", input.value, "ABCD");
handlers["key:compositionend"]();
check("then it formats", input.value, "ABCD-");

console.log(fails.length ? "\n" + fails.length + " FAILED" : "\nALL PASSED");
process.exit(fails.length ? 1 : 0);
