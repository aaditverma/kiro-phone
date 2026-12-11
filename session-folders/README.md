# Kiro Session Folders

Adds a **Session Folders** tab to Kiro's activity bar. You file your conversations into your own
folders, and clicking one opens it on the Agent Focus screen.

Every folder belongs to one project. A project's window shows only that project's folders and
conversations, so a folder made in one project never appears in another project's window. Agent
Focus serves every project, so there each project is listed under its own name with its own
folders.

It's part of Kiro Phone (github.com/aaditverma/kiro-phone), whose phone app shows the same
folders and can move chats between them, but it works on its own too.

## In a normal Kiro window

- **New folder:** the folder button in the tab's title bar. The folder belongs to this window's
  project.
- **File a conversation:** drag it onto a folder, or right-click it and choose
  **Move to Folder…**. Cmd-click selects several at once.
- **Take it out again:** drag it onto the project group or empty space, or right-click it and
  choose **Remove from Folder**.
- **Open it:** click it. Agent Focus comes to the front with that conversation open, and opens
  first if it was closed.
- **Open it here instead:** right-click and choose **Open in This Window's Chat**.
- **Rename or delete a folder:** right-click it. Deleting a folder never deletes conversations.
- **Floating folders window:** the window button in the tab's title bar. Opened from here, it
  shows this project only.

The tab lists this project's folders, then its conversations not in a folder. A window with no
folder open shows the No Project conversations.

## In Agent Focus

- **Option+Shift+F** opens a list of your folders under each project's name. Pick one, then a
  conversation, and it opens. Each project also has a **Not in a folder** row.
  - The buttons on a conversation's row move it to another folder of its project (or a new one)
    or take it out of its folder.
  - The buttons on a folder's row rename or delete it. **New Folder…** is at the top and asks
    which project the folder is for.
  - After a button, the same list comes back so you can keep sorting.
- **Option+Shift+G** opens the floating folders window. It's also the first entry in the
  Option+Shift+F list.

## The floating folders window

A small window that stays on top, so it can sit next to the Agent Focus rail. In Agent Focus each
project has a heading, with its folders and its **Not in a folder** group under it.

- Click a conversation to open it in Agent Focus.
- Drag a conversation onto a folder of its own project to file it, or onto its project's
  **Not in a folder** to take it out. Another project's folders don't take it.
- Hover a row for its buttons: move or remove on conversations, rename or delete on folders.
- **New folder** is at the top. In Agent Focus it asks which project the folder is for. Click a
  folder name to collapse it.

## Projects that aren't open

Agent Focus only lists a project's conversations while that project is open in Kiro. If a
conversation's project is closed, you're offered **Open Project**. That opens it in a new
Kiro window, and the conversation opens in Agent Focus once the project has loaded.

## How it works

- Conversations are read from `~/.kiro/sessions/<hash>/sess_<id>/session.json`, or from
  `$KIRO_HOME` when that is set. The extension never writes there.
- The folders are one file, `layout.json`, in the extension's global storage, shared by every
  window. Each folder records its project: the conversation's root folders, as Kiro saves them.
  A folder from version 0.3 or earlier is given the project most of its conversations belong to.
- A click in a normal window writes a short-lived `open-request.json` next to `layout.json` and
  brings Agent Focus up. The copy of the extension running inside Agent Focus sees the file and
  opens the conversation.
- The floating window is a webview tab moved into its own window with Kiro's
  **Move Editor into New Window** command, then set to compact and always on top.
- None of the Kiro commands or files this uses are a documented API, so a Kiro update can break
  it. Kiro's usage stats count each conversation opened this way as a new session in Agent Focus.
  See `NOTES.md` in this folder.

## Install, update, remove

From the Kiro Phone folder (no Node.js needed):

```bash
cd ~/kiro-phone && ./setup --folders
```

That packs this folder with `session-folders/build.py` and installs it with Kiro's `kiro`
command. It does nothing when this version is already installed. Then reload each Kiro window
(Cmd+Shift+P → "Developer: Reload Window"), and quit Kiro (Cmd+Q) and open it again, so the Agent
Focus window loads it too.

After changing the code, raise `version` in `package.json` and run `./setup --folders` again.
To remove it: `kiro --uninstall-extension local.kiro-session-folders`.

Tests: `node session-folders/tests/check.js` runs it against a fake `vscode` module and sample
chats in a temporary folder. `node session-folders/tests/page-check.js` checks the floating
window's page in jsdom, and is skipped where jsdom isn't installed.
