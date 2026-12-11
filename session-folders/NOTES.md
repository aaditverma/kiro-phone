# Maintainer notes (Kiro 1.4.86, checked 23 Nov 2026)

Everything below is Kiro internals, found by reading the app's bundled code. None of it is
a documented API.

- **Sessions on disk:** `~/.kiro/sessions/<hash>/sess_<uuid>/session.json` holds `id`, `title`,
  `rootPaths`, `lastModifiedAt` and `status`. `~/.kiro/session-index/*.jsonl` is an add-log per
  workspace hash, not a folder index.
- **The Agent Focus rail is hard-coded.** It's DOM built in
  `Kiro.app/Contents/Resources/app/out/vs/workbench/workbench.desktop.main.js`, under the
  `.ks-group-header` and `.ks-session-row` classes. Pins are stored under the key
  `agentFocus.pinnedSessions`. Extensions can't add to it.
- **VS Code's Agents window has groups, but it's off.** It lives in `out/vs/sessions` and has
  real session groups ("Create Group"). Kiro has it switched off, and it doesn't list Kiro sessions.
- **Ways into the rail were rejected.** Editing Kiro.app files triggers Kiro's "installation
  appears to be corrupt" checksum warning and breaks the signature, and updates erase the edit.
  Driving the rail through `remote-debugging-port` in `~/.kiro/argv.json` works without
  touching the app. It was turned down because the port gives any local program unauthenticated
  control of Kiro.
- **Agent Focus is its own window with its own extension host.** `onStartupFinished`
  extensions activate there. `kiro.isStandaloneWindow` returns true inside it.
- **`kiro.standalone.onSessionCreated(sessionId)`** is only registered in the Agent Focus window.
  It switches Agent Focus to that conversation, waiting up to 30 s for it to appear, and logs an
  "agentFocus/newSession" telemetry event.
- **`kiro.toggleStandalone`** focuses Agent Focus, or opens it if it's closed.
- **`kiro.agentRegistry.getAgentEndpoints`** lists open windows with `folders[].path`. It also
  returns each window's token, so never log the result. Agent Focus only lists a project's
  conversations while that project is open in some window.
- **`kiroAgent.viewSession(id, title)`** opens a session in the current normal window's chat.
- **Agent Focus swallows Cmd and Ctrl shortcuts.** A capture-phase keydown handler on the window
  stops every Cmd/Ctrl combination except Cmd+W/Q/C/V/X/A, Cmd+Shift+I and Cmd+Ctrl+F, plus its
  own Cmd+[, Cmd+] and Cmd+Shift+F. It also has no command palette. A shortcut for Agent Focus
  must use only Option and Shift, which is why the pick list is Option+Shift+F.
- **Agent Focus's My Tasks section isn't a way in.** It's the only part of Agent Focus that
  shows outside content. It's the "taskTracking" experiment: off by default, marked insider, and
  fed by MCP task-tracker adapters in `~/.kiro/task-adapters/*.json`. The rail only shows a count;
  the tasks are listed on a separate full-screen My Tasks page. Ruled out on 23 Nov for that reason.
- **The rail's More Actions menu is hard-coded** in the rail's `showSessionMenu`: Rename, Pin,
  Open in IDE, Open with Kiro CLI, Delete. Extensions can't add items to it.
- **Agent Focus opens auxiliary windows.** It uses compact auxiliary windows for CLI terminals,
  so a webview moved out with `workbench.action.moveEditorToNewWindow` should also work from
  there. Untested.
- **Agent Focus stores the open conversation** under `agentFocus.lastActiveSession` in
  `~/Library/Application Support/Kiro/User/globalStorage/state.vscdb` (SQLite). No command
  returns it.
- **The floating window (0.3)** relies on three workbench commands:
  - `workbench.action.moveEditorToNewWindow` takes the active editor of the active group and
    moves it into a new auxiliary window. That's why `float.js` waits for `panel.active` first.
  - `workbench.action.enableCompactAuxiliaryWindow` fires for the focused window, and only an
    auxiliary window acts on it.
  - `workbench.action.enableWindowAlwaysOnTop` returns early unless the focused window is
    auxiliary, so it can't pin the main or Agent Focus window by mistake.
  If the move fails in Agent Focus, the panel would be hidden behind the overlay, so it's closed
  with an error. In a normal window it's left as a tab.
- **Option+Shift letters type special characters on a Mac** (Option+Shift+F is "Ï"). If one of
  the shortcuts ever types into the Agent Focus chat box, that's why.
