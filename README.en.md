<h1><img src="docs/images/readme/memorive-logo.svg" alt="Memorive" width="320"></h1>

A local research workspace where you can verify findings and pick up where you left off.

[English](README.md) · [简体中文](README.zh-CN.md) · [日本語](README.ja.md)

### [⬇ Download Memorive for Windows](https://github.com/KuchinashiYume/Memorive/releases/download/v3.01/Memorive-Setup-3.01-x64.exe)

v3.01 · Windows 10 22H2 / Windows 11 · x64 · About 95 MB · [Other downloads](#31-download) · [User Guide](memorive_desktop/product/desktop/help/en-US/manual.md) · [Design Document](memorive_desktop/product/desktop/help/en-US/design.md) · [Report an issue](https://github.com/KuchinashiYume/Memorive/issues)

Promotional video: [YouTube](https://www.youtube.com/watch?v=4xAiyLU-H48) · [bilibili](https://www.bilibili.com/video/BV1oEkpz2E1x/)　User Guide video: [YouTube](https://www.youtube.com/watch?v=k6wvgojGXss) · [bilibili](https://www.bilibili.com/video/BV1oEkpz2E1x/?p=2)

## Before Upgrading

**If you upgrade from v2.01 and use vector search, install the vector component separately afterward.** The installer no longer includes it. See [3.1](#31-download) for the download and how to install it. Without it, newly processed papers are searched by text. Vectors already computed and the models you chose are kept.

To upgrade, run the new installer. You do not need to uninstall first. Before upgrading, exit Memorive and make a copy of the whole data folder.

**v1.03 and other earlier versions cannot read a data folder upgraded to v2.00 or later.** Upgrading from them has not been tested either, so we recommend a fresh installation of the new version. To keep using an earlier version, restore your backup to a separate data folder.

## Summary

Memorive is a local research workspace. Organize and compare material in a project, open citations to check the source, and save confirmed conclusions for the next study. When you import papers, web pages, and AI conversations, Memorive keeps the originals. AI prepares paper cards and conversation briefs, and analysis reports when you want them. Cards and analyses show the pages and passages they come from. Open a citation in an answer to check the original. Conclusions you confirm go into the knowledge base and are used alongside the originals in later searches and questions.

**For Agents.** Once connected, Agents such as Claude Code and Codex can find papers in your material, read one entry of a card, and check it in the original. Click a page number in the answer to open that passage. They can also turn papers into cards for you. With permission, they read and write a project's progress, conventions, and open issues to continue earlier work (beta).

Materials and settings stay on your computer. Projects, conversations, and knowledge are ordinary files you can open directly in the data folder. Use a cloud API, a command-line tool you are signed in to on this computer, or a local model. When a step uses a cloud model, it sends the relevant material to that provider.

![Figure 1　The Memorive research loop](docs/images/readme/en-US/research-loop.png)

*Figure 1　The Memorive research loop. Materials enter from several directions and pass through Read, Organize, Verify, and Keep. Confirmed knowledge returns to the loop.*

## 1 Introduction

Research tends to accumulate in different places. PDFs go into folders, reading notes into a notes app, and ideas from AI discussions into chat histories. Later, you may remember a conclusion without knowing its source or whether you checked it. AI reads and summarizes material quickly. Once its output loses the link to its source, it is hard to use with confidence or pick up next time.

Memorive is designed around verification and continuity. For verification, cards, analyses, and answers link to their places in the originals so you can go back anytime. For continuity, conclusions you check and confirm go into the knowledge base. The next search finds them alongside the originals, giving you a place to start the next study. AI reads, organizes, and answers. You decide what to keep. Memorive is for students and researchers who compare papers repeatedly, take notes, and consult different AIs on the same research topic.

## 2 The Path One Item Takes

An item goes through four steps from import to usable knowledge: Read, Organize, Verify, and Keep (Figure 2).

![Figure 2　The processing flow](docs/images/readme/en-US/research-flow.png)

*Figure 2　The processing flow. Confirmed knowledge goes back into retrieval for future questions.*

**Read.** Import materials into **Inbox**. Preview them, then choose when to process them. You can also add a PDF, image, Word document, Markdown, or TXT file directly in Research Chat and ask about it. Select **Add to library** to keep it, and it gets a card like a paper from Inbox. You can select several papers from Zotero, Obsidian, or a folder and process them together. In **Sessions**, organize local Codex and Claude Code histories together with web conversations recorded by the browser extension. Refine them into key points, decisions, and tasks.

**Organize.** Processing produces two full-text Markdown files, one converted and one cleaned, and a paper card. With analysis turned on in Settings, there is also an analysis report. New installs do not analyze by default; upgrades keep their earlier setting. For a paper with the card only, once 07 is on, **Ask an analysis** in the Library puts one question to that card and adds an analysis you review on its own. The card records subjects, methods, key numbers, results, and limitations, and every entry opens its place in the original. You can write your own notes beside it, and earlier cards are kept when a paper is carded again. The report interprets the findings from the card. Processing has nine steps. If one fails, retry from that step. Current Tasks and Library mark papers with no analysis or a skipped review. Missing files are marked in Current Tasks and Library, and a failed delivery in Current Tasks.

**Verify.** Select several papers in one conversation to compare methods, sample conditions, results, and limitations. A new conversation searches the whole project by default. You can limit it to material added to this conversation. Click a citation in an answer to open its passage and see the page or line number. Check the numbers and conclusions against the text (Figure 3).

![Figure 3　Open a citation to see where it came from](docs/images/readme/en-US/open-citation.jpg)

*Figure 3　Open a citation to see where it came from. The paper in the figure is fictional and was created for the demonstration.*

**Keep.** Research Chat suggests conclusions to save. Check the claim, scope, and citations, then confirm it for the knowledge base. Later questions can use that background (Figure 4). When you confirm, reject, or retract it, you can write a reason to look up later. Review progress with research records, conversation briefs, and daily, weekly, and monthly reports.

![Figure 4　A confirmed conclusion goes into the knowledge base and supports a later answer](docs/images/readme/en-US/knowledge.jpg)

*Figure 4　A confirmed conclusion goes into the knowledge base and supports a later answer. The paper in the figure is fictional and was created for the demonstration.*

Memorive saves originals, versions, and generated results separately. Search to find material and use the original to verify it. See the [Design Document](memorive_desktop/product/desktop/help/en-US/design.md) for the architecture and implementation.

## 3 Quick Start

![Figure 5　Research Chat in Memorive](docs/images/readme/en-US/chat.jpg)

*Figure 5　Research Chat in Memorive. Projects and conversations are on the left, and an answer with citations is on the right. The papers in the figure are fictional and were created for the demonstration.*

### 3.1 Download

For your first installation, download the installer. Pick other files as needed.

| Purpose | Download |
| --- | --- |
| Install Memorive (recommended) | [Memorive-Setup-3.01-x64.exe](https://github.com/KuchinashiYume/Memorive/releases/download/v3.01/Memorive-Setup-3.01-x64.exe) |
| Run without installing | [Full portable package](https://github.com/KuchinashiYume/Memorive/releases/download/v3.01/Memorive-Portable-3.01-x64.zip). Extract the whole folder, then run the app. |
| Vector component (optional) | [Memorive-3.01-vectors.zip](https://github.com/KuchinashiYume/Memorive/releases/download/v3.01/Memorive-3.01-vectors.zip), about 36 MB. Needed only for vector search. Extract it into the folder of `Memorive.exe`, so that the `Memorive-vectors` folder stands beside `Memorive.exe`, and restart. It must be the same version as Memorive |
| Documentation | [PDF, Markdown, and web documentation in Simplified Chinese, English, and Japanese](https://github.com/KuchinashiYume/Memorive/releases/download/v3.01/Memorive-3.01-Documentation.zip) |
| Promotional video | [YouTube](https://www.youtube.com/watch?v=4xAiyLU-H48) · [bilibili](https://www.bilibili.com/video/BV1oEkpz2E1x/) · [HTML](https://github.com/KuchinashiYume/Memorive/releases/download/v2.00/Memorive-2.00-Promo.html) (one file. Open it in a browser to play.) |
| User Guide video | [YouTube](https://www.youtube.com/watch?v=k6wvgojGXss) · [bilibili](https://www.bilibili.com/video/BV1oEkpz2E1x/?p=2) |
| Author's expression pack (optional) | [Download](https://github.com/KuchinashiYume/Memorive/releases/download/v3.01/Memorive-3.01-Expression-Pack.zip) and unzip it, then under **Settings** → **Appearance & Accessibility** → **Expression packs** choose **Install a pack from a folder** and pick the `memorive-classic` folder. The artwork is not under the MIT License. See `ASSET_NOTICE.md` in the pack. The built-in kaomoji pack Ciallo～(∠・ω< )⌒☆ needs no download |
| Browser extension | Included with Memorive. Connect the browser in **Settings** → **Conversation Refinement** → **Web recording**. |
| Obsidian / Zotero plugins (2.1.0) | Included with Memorive. Install them in **Settings** → **Research Chat** → **Where papers come from**. Separate downloads: [Obsidian plugin](https://github.com/KuchinashiYume/Memorive/releases/download/v3.01/Memorive-Obsidian-Companion-2.1.0.zip) · [Zotero plugin](https://github.com/KuchinashiYume/Memorive/releases/download/v3.01/Memorive-Zotero-Companion-2.1.0.xpi) · [Installation instructions](memorive_desktop/integrations/README.en.md) |
| Research Skill (standalone) | [memo-research Skill](https://github.com/KuchinashiYume/Memorive/releases/download/v3.01/Memorive-Research-Skill-3.01.zip) |
| Papers in old fonts (optional) | Memorive-PDF, on the [v3.01 Release page](https://github.com/KuchinashiYume/Memorive/releases/tag/v3.01). A few papers set in old fonts, and some damaged PDFs, need it to be read in full. Ordinary papers do not. Licensed under AGPL-3.0 |
| Source code | [v3.01 desktop source](https://github.com/KuchinashiYume/Memorive/releases/download/v3.01/Memorive-3.01-desktop-source.zip) (includes the research Skill) · [Third-party dependency source](https://github.com/KuchinashiYume/Memorive/releases/download/v1.02/Memorive-1.02-third-party-sources.zip) (about 592 MB) |
| Checksums | [SHA256SUMS.txt](https://github.com/KuchinashiYume/Memorive/releases/download/v3.01/SHA256SUMS.txt) |

Find older versions on the [Releases page](https://github.com/KuchinashiYume/Memorive/releases). GitHub's automatic Source code archives contain only source. To install, use the installer in the table.

### 3.2 Install

1. You need Windows 10 22H2 or later, or Windows 11 (x64).
2. Run the installer. It has no Windows code signature, so you may see a security prompt. To verify the file, run `Get-FileHash -Algorithm SHA256 .\Memorive-Setup-3.01-x64.exe` in PowerShell and compare the result with `SHA256SUMS.txt`.
3. The installer's **System check** lists missing components (.NET Framework 4.8, WebView2 Runtime, and Visual C++ v14 x64). Follow the prompts to install them. Python is included.
4. Choose a folder for the program and data, or choose separate folders. After the first start, check where your data is stored under **Settings** → **Documents & External Viewing**.

### 3.3 Connect Models

Set up any one of these options to begin:

- **API.** Under **Settings** → **Model Services & API**, click **Add**, then enter the provider and key. Leave the address blank for an official API. For a relay or your own service, select the API format and enter the address. Save, read the model list, and select a model. Assign it after verification.
- **Command-line tools.** Install and sign in to Codex, Claude Code, or another supported tool in a terminal. Then select and validate it in **Settings** → **CLI Access**.
- **Local models.** Start a local service such as Ollama. In **Settings** → **Local model**, discover it or enter its address and load the model list.

Each step can use a different model. For example, choose an image-capable model for steps that read images. You need to arrange your own API allowance or command-line tool subscription.

### 3.4 First Run

1. In **Workflow Model Mapping**, choose models for writing and review. Embeddings are optional and off by default. Without them, Memorive still processes papers and searches the text. To use them, install the vector component first (3.1). Analysis is off by default too, so processing makes the card only. For an analysis report, select 07, turn it on, and choose a model.
2. Drag a familiar paper into **Inbox**. Check its progress in **Current Tasks**.
3. In **Library**, compare the Card with the original, and the Analysis report too when there is one. For a paper with the card only, turn 07 on and write a question in **Ask an analysis** to add an analysis.
4. Start a research conversation and add papers. Ask a specific question, such as "Compare these two papers' methods, sample conditions, and main limitations. Cite the source for each point."
5. Open citations to check the original. When the conclusions check out, add them to the knowledge base.

For the full illustrated guide, open **Settings** → **About & version** → **User Guide**. You can also read [Installation and first setup](memorive_desktop/INSTALL.md) or the [User Guide](memorive_desktop/product/desktop/help/en-US/manual.md), or watch the User Guide video.

## 4 Models, Data, and Extensions

**Models.** Memorive supports official APIs, OpenAI-compatible endpoints, API relays, locally signed-in command-line tools, and local services such as Ollama. Assign separate models to embedding, Card generation, Analysis, review, and periodic reports.

**Data and costs.** Materials and settings are stored locally. Cloud models, web reading, and external searches send the relevant material to the service you choose. Use a local model for sensitive material. API keys are stored in Windows Credential Manager and excluded from settings files. Check screenshots, logs, and exports before sharing them. Memorive does not show costs. See your provider's bill for what you spent.

**Extensions.**

- **Browser extension.** Record the conversation you are viewing on AI sites such as ChatGPT, Claude, Gemini, DeepSeek, and Kimi, then import it into **Sessions**. Supports Edge, Chrome, and Brave.
- **Obsidian and Zotero plugins.** Connect notes and bibliography items. Search, ask questions, check the numbers in a sentence of an answer, and write the results back to notes.
- **memo-research Skill.** Let Agent tools such as Codex and Claude Code read papers for you. Return results to Research Chat or use the Skill on its own.
- **Let an Agent use your material.** Turn on the switch in **Settings** → **Agent Access**. It works with the command-line and desktop versions of Agents such as Codex, Claude Code, and Claude Desktop. They can search papers, read cards and originals, check the numbers in a sentence, and hand back cards they made for you to adopt. By default, a newly connected Agent can read every project, import papers, and make cards with the models you set, which calls those models. To let it only read, set its permission to **Read only** in Advanced Configuration. Highlights, comments, and notes you write in Zotero are not given by default. You can turn the switch off at any time.
- **Expression packs.** The interface and desktop assistant get their expressions from packs. Ciallo, a set of kaomoji, is built in. The author provides another pack for optional download (3.1). You can also make one using the instructions.

## 5 Limitations

Memorive's biggest limitation is that it has had far too little real-world testing. There are many features, and people use them with different materials and workflows. One author can test only so many cases. Send problems or suggestions to [kuchinashiyume01@Gmail.com](mailto:kuchinashiyume01@Gmail.com) or [GitHub Issues](https://github.com/KuchinashiYume/Memorive/issues).

Memorive is currently Windows-only. OCR results, model answers, and citations can all be wrong. Open citations and check the original. The browser extension records only content displayed on the page, so scroll while recording long conversations. The installer has no code signature.

## 6 Related Work and Acknowledgments

Memorive's document parsing draws on Datalab's [Marker](https://github.com/datalab-to/marker), especially how it splits documents and preserves tables and layout. Thank you to its authors and contributors. You can also select Marker for local parsing. Set up its runtime and model weights separately and follow their respective licenses. For all projects used or consulted and their websites, see **About** → **Acknowledgments** on the help site.

## 7 Development and Changes

The author discussed the architecture with Claude and the project's direction with GPT. OpenAI Codex and Anthropic Claude Code wrote and iterated on all first-party code (using OpenAI ChatGPT 5.5–6.2 Sol and Anthropic Claude Opus 4.8–5.5). The author handled requirements, product design, and acceptance testing.

You can modify the code freely. First read the [developer guide](memorive_desktop/DEVELOPING.md) (English). It shows where each part lives, gives a runnable example, and lists the tests for your changes. The repository's test console launches your build of Memorive in a temporary data area to reproduce issues and check features. It clears temporary data when testing ends and leaves production data intact. Tests that call real models ask for consent first and may incur charges. See the [test console guide](memorive_console/README.md) and the [build instructions](memorive_desktop/BUILDING.md) for building from source.

## License

Starting with v2.00, the project code uses the [MIT License](LICENSE). The v1.x releases remain under AGPL-3.0-only. See the [license scope](memorive_desktop/LICENSING.md). The test console code remains AGPL-3.0-only in this version. The optional Memorive-PDF is under AGPL-3.0. The artwork in the author's expression pack is not under the MIT License. See `ASSET_NOTICE.md` in the pack.

The interface and desktop assistant use kaomoji. See the [asset notice](memorive_desktop/ASSET_NOTICE.md) for expression packs and the [third-party notices](memorive_desktop/THIRD_PARTY_NOTICES.md) for third-party components.

## Feedback

Send usage questions, bug reports, and feature requests to [GitHub Issues](https://github.com/KuchinashiYume/Memorive/issues). Include the Memorive version and steps to reproduce. Remove API keys and private content from screenshots and logs. For private feedback, security issues, or asset rights questions, email [kuchinashiyume01@Gmail.com](mailto:kuchinashiyume01@Gmail.com).

## Version History

- **v3.01**: Removed the Processed list that v3.00 added to the Inbox. A paper handed to a task is followed in Current Tasks as before and moves to Task history once it is finished. Install it over v3.00; the data is used as it is.
- **v3.00**: Agents can read each entry of a card, open the original, check a sentence, make cards, and hand cards back. One switch in Settings connects an Agent, desktop versions included. The Library opens on the card, where you can write notes and switch back to earlier cards. Several papers can be processed at once. New installations make cards only. The vector component is now a separate download, and the installer is 40% smaller. Home, Model Rankings, research opportunities, and cost displays are gone.
- **[v2.01](https://github.com/KuchinashiYume/Memorive/releases/tag/v2.01)**: Fixed the two known issues of v2.00, removed the Chinese text left in the English and Japanese interface, improved Analysis, and added a settings entry for connecting a research project to a folder of your own. It uses a v2.00 data folder as it is.
- **[v2.00](https://github.com/KuchinashiYume/Memorive/releases/tag/v2.00)**: Data is now stored as ordinary files in the data folder. Obsidian and Zotero plugins and conversation refinement were rebuilt. The browser extension now records conversations. Added expression packs, storage on other drives, and the ability for an Agent to continue earlier work (beta). Model Rankings uses Epoch AI and LMArena. The project now uses the MIT License. Back up your materials and settings before upgrading.
- **[v1.03](https://github.com/KuchinashiYume/Memorive/releases/tag/v1.03)**: Added the memo-research Skill. Add papers an Agent has read directly to Research Chat or hand off the current question to an Agent. The test console supports Simplified Chinese, English, and Japanese, with a review and results page and a shareable summary.
- **[v1.02.01](https://github.com/KuchinashiYume/Memorive/releases/tag/v1.02.01)**: Fixed settings saves and version detection.
- **[v1.02](https://github.com/KuchinashiYume/Memorive/releases/tag/v1.02)**: Literature discovery, AI updates, custom CLI tools, multilingual output, conversation archiving, and signed updates.
- **[v1.01](https://github.com/KuchinashiYume/Memorive/releases/tag/v1.01)**: First public release, with paper processing, Research Chat, and model connections.
