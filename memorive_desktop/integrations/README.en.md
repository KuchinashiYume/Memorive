# Memorive companions

[中文](README.md) · [日本語](README.ja.md)

Use your Memorive research project in Obsidian and Zotero: add notes, papers and annotations to it, find excerpts and go back to where they are, ask about one paper or the whole project, and keep answers and results as notes. The companions talk only to Memorive on this computer and store no model keys. Searching and checking numbers happen on this computer; questions go to the chat model set in Memorive and may cost money.

This version is 2.1.0, for Windows, Obsidian 1.5 or newer and Zotero 10.0. Use it with Memorive 3.00.

## Install

1. Open Memorive and click Obsidian or Zotero under Settings → Research Chat → Where papers come from. The Obsidian vaults and the Zotero data folder of this computer are listed: choose one and save.
2. **Obsidian**: after saving, click Install into the vault, then enable Memorive Companion in Obsidian under Settings → Community plugins.
3. **Zotero**: click Show the file to install. In Zotero open Tools → Plugins, click the gear at the top right, choose Install Plugin From File and pick that file.

The companions find Memorive and their connection by themselves. For a portable Memorive, give the path of `Memorive.exe` once in the companion's settings.

## Use

**The panel**: the book icon on the left in Obsidian; the Memo section of the item pane in Zotero, also beside an open PDF.

- **Add to the project**: the paper or note at hand is added in the panel. Several Zotero items, a whole collection or a large Obsidian folder go to Memorive, where you look through them once and confirm. A damaged file or one that is not downloaded is listed with the reason and does not stop the others.
- **Search**: type and press Enter. Each excerpt says whether it is the paper, your note or your annotation; its title opens the page, the annotation or the note.
- **Ask**: Ctrl+Enter, about this paper or the whole project. Every source in an answer opens in its place. Longer work goes to the agent. Questions need Memorive to be open.
- **Check the numbers**: select a sentence of an answer and click Check the numbers. It shows the table, row, column and page of each number and whether it matches the sentence. Click to read the original.
- **Submit a knowledge draft**: select a sentence and click Submit as a knowledge draft. Only the sources that sentence cites go with it; if they cannot be told, tick them yourself. Review the draft under Knowledge in Memorive, where Back to the answer leads to the answer it came from.
- **Marked text**: search or ask from the editor's menu in Obsidian, or from the popup of the Zotero reader.
- **Card and analysis**: shown in the panel once the paper is processed; they can be written into a results note.
- **Writing back**: answers are saved as notes, results go into the note Memorive keeps. Your own text stays. If you edited the part Memorive keeps, it is not overwritten: a new note is made.

**Memory folder**: "Memory folder" at the top of the Obsidian panel (or "Open this project's memory folder" in the command palette) opens this project's folder in Memorive: its confirmed knowledge (`knowledge/`), background memory (`memory.jsonl`), research conversations and answers (`chats/`) and working memory (`work/`). To read them in Obsidian:

choose the folder under "Open another vault → Open folder as vault" in Obsidian, to open it as a vault of its own. Knowledge is Markdown with properties, so Bases can list it. These files are Memorive's own records and cannot be added to a project as material.

- Memorive writes these files and takes them as the record. Read and search them freely; change the state of knowledge or forget a memory in Memorive, since a change made by hand may be written over at the next save. `conventions.md` is yours to edit.
- Do not delete, move or rename these files in Obsidian (moving one into a subfolder counts too): at its next start Memorive takes the record as deleted.
- What you forget in Memorive cannot be taken out on Obsidian's side: `.obsidian/workspace.json`, which Obsidian makes when the folder is opened as a vault, lists recently opened files (their paths carry conversation titles), and a vault that is synced or kept in git keeps copies. Delete there what you do not want kept; better not to sync this folder or put it in git.

Notes, attachments and annotations that were added are read again when they change, and followed when they are renamed or moved. What you no longer want can be removed from the project; the file stays.

By default, an agent connected to Memorive cannot read the highlights, comments and child notes you write in Zotero. To let it, turn on Zotero private notes in Memorive under Settings → Agent Access.

If Zotero's attachments are kept elsewhere (linked files), add that folder to the connection. Group libraries work. Notes the companion writes have the tag `Memorive` and are not read in again; when a whole folder is added in Obsidian, the folder that answers are kept in is left out. Pictures from outside that an answer names are not shown, only linked.

## Privacy

The companions' settings hold a connection number and the program's path, in the app's own configuration. The companions do not use the network; what a model receives is decided by Memorive's settings.

See the [licence and AI development notice](NOTICE.md).

## Packages from source

`python memorive_desktop/tools/package_companions.py --output <new folder>` makes the Obsidian ZIP, the Zotero XPI and a list of checksums. `shared` holds the panel and the texts of both; after changing them or Obsidian's `plugin.source.js`, run it with `--build` to make the `main.js` Obsidian loads.
