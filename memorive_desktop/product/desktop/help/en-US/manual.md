# Memorive User Guide

v3.00 · December 2026

> The figures in this guide show the real Memorive interface. The papers, authors, data, conversations, and notes in the figures are fictional and were created for the demonstration.

## Summary

Memorive is a local research workspace where you can verify findings and pick up where you left off. Organize and compare sources in a project, open citations to check the original, and save conclusions for your next study. Add papers, web conversations, and notes. AI turns them into cards, and analyses when you want them, with each item linked to its source and page. Click a citation in an answer to read the original. Save conclusions after checking them, and they will be available the next time you ask a question. Connected Agents such as Claude Code and Codex can search these materials, read the originals, and make cards of papers when you ask. They can also record what you did and why you made a decision, so you can pick up on another day or with another tool (beta).

This guide follows material through four steps: Read (bring it in), Organize (prepare it), Verify (ask and check), and Keep (save it). The quick start comes first, followed by Agent use, Obsidian and Zotero, models, and everyday use. If you are short on time, start with [3.1](#31-five-minutes-ask-about-a-paper). You can get your first answer with citations in five minutes.

## Contents

- **[1 Introduction](#1-introduction)**<br>[1.1 What Memorive Does](#11-what-memorive-does) · [1.2 The Path One Item Takes](#12-the-path-one-item-takes) · [1.3 How to Read This Guide](#13-how-to-read-this-guide)
- **[2 Preparation](#2-preparation)**<br>[2.1 System Requirements and Installation](#21-system-requirements-and-installation) · [2.2 Two Types of Models](#22-two-types-of-models) · [2.3 Three Model Setups](#23-three-model-setups) · [2.4 The Interface](#24-the-interface)
- **[3 Quick Start](#3-quick-start)**<br>[3.1 Five Minutes: Ask About a Paper](#31-five-minutes-ask-about-a-paper) · [3.2 Thirty Minutes: Complete the Whole Process](#32-thirty-minutes-complete-the-whole-process) · [3.3 Connect an Agent](#33-connect-an-agent)
- **[4 Read: Bring In Your Material](#4-read-bring-in-your-material)**<br>[4.1 Inbox](#41-inbox) · [4.2 Local Conversations](#42-local-conversations) · [4.3 Web Conversations](#43-web-conversations) · [4.4 Add Files Directly in Research Chat](#44-add-files-directly-in-research-chat)
- **[5 Organize: Prepare Material for Use](#5-organize-prepare-material-for-use)**<br>[5.1 Processing Steps](#51-processing-steps) · [5.2 Files After Processing](#52-files-after-processing) · [5.3 Check Against the Original](#53-check-against-the-original) · [5.4 Numeric Checks and Logic Review](#54-numeric-checks-and-logic-review) · [5.5 Conversation Refinement](#55-conversation-refinement) · [5.6 Errors and Reprocessing](#56-errors-and-reprocessing)
- **[6 Verify: Ask Questions and Check Answers](#6-verify-ask-questions-and-check-answers)**<br>[6.1 Projects and Materials](#61-projects-and-materials) · [6.2 Ask a Question](#62-ask-a-question) · [6.3 Open Citations and Check Claims](#63-open-citations-and-check-claims) · [6.4 Retrieval and Weights](#64-retrieval-and-weights) · [6.5 When No Material Is Found](#65-when-no-material-is-found) · [6.6 Answer Versions](#66-answer-versions) · [6.7 Temporary Conversations and Archives](#67-temporary-conversations-and-archives)
- **[7 Keep: Save What You Confirm](#7-keep-save-what-you-confirm)**<br>[7.1 Save as Knowledge](#71-save-as-knowledge) · [7.2 Revise, Retract, and Review](#72-revise-retract-and-review) · [7.3 Memory](#73-memory) · [7.4 Reports](#74-reports) · [7.5 Messages and Work Log](#75-messages-and-work-log)
- **[8 Use Memorive with an Agent](#8-use-memorive-with-an-agent)**<br>[8.1 Why It Matters, What Works Now, and What Comes Next](#81-why-it-matters-what-works-now-and-what-comes-next) · [8.2 Connect](#82-connect) · [8.3 Search and Read the Original](#83-search-and-read-the-original) · [8.4 Resume Earlier Work (Beta)](#84-resume-earlier-work-beta) · [8.5 Hand a Question to an Agent from Research Chat](#85-hand-a-question-to-an-agent-from-research-chat) · [8.6 memo-research Skill](#86-memo-research-skill) · [8.7 Write Your Own Scripts: Developer Mode and API](#87-write-your-own-scripts-developer-mode-and-api)
- **[9 Obsidian and Zotero](#9-obsidian-and-zotero)**<br>[9.1 What Each App Does](#91-what-each-app-does) · [9.2 Connect and Install the Plugins](#92-connect-and-install-the-plugins) · [9.3 In Zotero](#93-in-zotero) · [9.4 In Obsidian](#94-in-obsidian) · [9.5 What the Plugin Panel Can Do](#95-what-the-plugin-panel-can-do) · [9.6 What Stays in Memorive](#96-what-stays-in-memorive)
- **[10 Models](#10-models)**<br>[10.1 Three Ways to Connect Models](#101-three-ways-to-connect-models) · [10.2 Command-Line Tools and Subscriptions](#102-command-line-tools-and-subscriptions) · [10.3 Assign a Model to Each Step](#103-assign-a-model-to-each-step) · [10.4 Test Model Connection](#104-test-model-connection)
- **[11 Everyday Use](#11-everyday-use)**<br>[11.1 Appearance, Desktop Assistant, and Notifications](#111-appearance-desktop-assistant-and-notifications) · [11.2 Where Your Data Lives](#112-where-your-data-lives) · [11.3 Privacy: What Is Sent and to Whom](#113-privacy-what-is-sent-and-to-whom) · [11.4 Update and Uninstall](#114-update-and-uninstall)
- **[12 Common Problems and Limitations](#12-common-problems-and-limitations)**
- **[Appendix A　Settings Reference](#appendix-asettings-reference)**
- **[Appendix B　Messages and Errors](#appendix-bmessages-and-errors)**
- **[Appendix C　Formats and Limits](#appendix-cformats-and-limits)**
- **[Appendix D　Keyboard Shortcuts](#appendix-dkeyboard-shortcuts)**
- **[Appendix E　Glossary](#appendix-eglossary)**

## 1 Introduction

### 1.1 What Memorive Does

You may remember a number from a paper without remembering which paper it came from or whether you checked it. AI can read a paper quickly. A summary that loses its links to the original is hard to use with confidence.

Memorive is a local research workspace for verifying findings and picking up where you left off. First, verify. Every item it organizes links to the source, so you can open the original anytime. Second, continue. Conclusions you review and confirm are saved and found alongside the originals when you ask a new question. One Agent can also pick up the progress recorded by another (beta). AI reads, organizes, and answers. You decide what to keep.

Agents need both of these, too. Claude Code and Codex can write code and drafts and run analyses. They do not know which papers you have read, so they rely on memory for citations. On another day or in another tool, they also lose track of your progress and why you made decisions. Memorive aims to give Agents long-term memory and a source of additional knowledge. [Section 8](#8-use-memorive-with-an-agent) describes what it does today.

### 1.2 The Path One Item Takes

![Figure 1](figures/1-2-walk.jpg)

*Figure 1　The four steps for one item, using Paper A in Table 1.*

| Step | What happens | Page | In this guide |
|---|---|---|---|
| Read | Bring in papers, conversations, and notes. Keep the originals. | **Inbox**, **Sessions** | [Section 4](#4-read-bring-in-your-material) |
| Organize | Convert documents to text, build Card files, and check numbers. With analysis on, also write Analysis reports. | **Current Tasks**, **Library** | [Section 5](#5-organize-prepare-material-for-use) |
| Verify | Ask a question, open the cited sources, and check each claim. | **Research Chat** | [Section 6](#6-verify-ask-questions-and-check-answers) |
| Keep | Confirmed conclusions go into the knowledge base and take part in the next search. | **Knowledge** in **Research Chat** | [Section 7](#7-keep-save-what-you-confirm) |
| Use with an Agent | The Agent looks up material, makes cards, and resumes earlier work. | In tools such as Claude Code and Codex | [Section 8](#8-use-memorive-with-an-agent) |

One example runs through this guide: a project called "Sleep and Memory" with three fictional papers.

*Table 1　Fictional papers used in this guide*

| ID | Paper | What it says |
|---|---|---|
| A | Sleep and working memory in adults (n = 1,200) | The study surveyed 1,200 adults. Those who slept under six hours a night scored 12% lower on working memory than those who slept seven to eight hours (page 4). |
| B | Short sleep and working memory by age group | The association held in people under 60. In people aged 60 and over, the difference was not significant, p = 0.21 (page 7). |
| C | One night without sleep and working memory (n = 86) | An experiment with 86 people who went one night without sleep. |

### 1.3 How to Read This Guide

- Try it out: Read [2.1](#21-system-requirements-and-installation) and [3.1](#31-five-minutes-ask-about-a-paper).
- Follow the whole process: Read [Section 2](#2-preparation) and [Section 3](#3-quick-start), then work through [Section 4](#4-read-bring-in-your-material) to [Section 7](#7-keep-save-what-you-confirm).
- Use Claude Code or Codex regularly: Read [2.1](#21-system-requirements-and-installation), [3.1](#31-five-minutes-ask-about-a-paper), [3.3](#33-connect-an-agent), and [Section 8](#8-use-memorive-with-an-agent).
- Look up a feature: Use the contents, the settings reference in [Appendix A](#appendix-asettings-reference), or the messages and errors in [Appendix B](#appendix-bmessages-and-errors).

## 2 Preparation

### 2.1 System Requirements and Installation

You need Windows 10 22H2 or Windows 11, x64. The main window requires at least 960 × 640. Make sure your display can fit it at your current scaling. The installer is `Memorive-Setup-<version>-x64.exe`, about 95 MB. Once installed, Memorive takes about 190 MB. The vector component, needed to search by meaning, is a separate download ([2.2](#22-two-types-of-models)).

The installer has no Windows code signature. Double-clicking it may show a security prompt. To check its integrity, run the following command in PowerShell, with `<version>` replaced by the version you downloaded, and compare the result with `SHA256SUMS.txt` on the download page.

```powershell
Get-FileHash -Algorithm SHA256 .\Memorive-Setup-<version>-x64.exe
```

Follow the installer. Pay attention to these steps:

| Step | What to look for |
|---|---|
| **Welcome** | Use the globe icon to choose 中文, English, or 日本語. Your first installation sets the Memorive interface language. |
| **System check** | You need .NET Framework 4.8, Microsoft WebView2, and Visual C++ v14 x64 (14.51.36247 or later). If anything is missing, follow the prompts to install it from Microsoft, then click **Check again**. Python and the other runtimes come with the installer. |
| **Installation location** | Choose a folder. The program goes in `App` and your data in `Data`. To use separate locations, expand **Advanced: separate folders for the program and user data**. |
| **External tools** | The installer checks which command-line tools and local model software are present and leaves them untouched. Sign in and enable them later. |

![Figure 2](figures/2-1-setup.jpg)

*Figure 2　Step 3 of the installer. Choose a folder to hold the program and data in separate subfolders.*

If Memorive is already installed, the new installer uses the existing locations and updates only the program. To move your data, see [11.2](#112-where-your-data-lives). To move the program, see [11.4](#114-update-and-uninstall).

For the portable edition, extract the entire folder, then run `Memorive.exe`. You cannot use **Change its place** in this edition. Move the whole folder if you need to move it.

### 2.2 Two Types of Models

Memorive uses the models you connect.

| Model | What it does | Where to get it |
|---|---|---|
| Chat model | Reads and writes. It produces Card, checks material, writes Analysis, and answers questions. | An API, a command-line tool, or a local model ([10.1](#101-three-ways-to-connect-models)) |
| Embedding model (optional) | Finds passages with similar meanings. It converts a passage into a series of numbers, with similar numbers for passages of similar meaning. | Two are recognized now: bge-m3 (locally, Ollama's `bge-m3`, which needs no key, or a cloud provider's `BAAI/bge-m3`) and Qwen3-VL-Embedding-8B (cloud, `Qwen/Qwen3-VL-Embedding-8B`). |

Embeddings are off by default on new installations, and you can search by text. To use embeddings, install the vector component first.

**Install the vector component.** From the download page, get `Memorive-<version>-vectors.zip`, about 36 MB. Extract it into the folder of `Memorive.exe`, so that the `Memorive-vectors` folder stands beside `Memorive.exe`, and restart Memorive. The component and Memorive must be the same version. When you update Memorive, replace the component with the matching version.

If the component is missing or its version does not match, **Workflow Model Mapping** says so. Processing then skips embedding, and new papers are searched by text. Vectors already computed and the models you chose are kept, and they work again once the component is in place.

Scans require a model that can read images. Memorive reads text PDFs directly.

For a question about one paper ([3.1](#31-five-minutes-ask-about-a-paper)), one chat model is enough. For processing and admission ([3.2](#32-thirty-minutes-complete-the-whole-process)), assign models to the review steps you enable as well. If you turn on analysis (07), assign a model to it too.

### 2.3 Three Model Setups

Use chat models to write and check Cards and Analysis. Different model families can help catch mistakes.

*Table 2　Three model setups*

| | I. All on this computer | II. Subscription | III. API only |
|---|---|---|---|
| Best for | Your material must stay on this computer and you have a GPU with ample memory. | You already subscribe to Claude or ChatGPT. | You want to install nothing and pay for what you use. |
| **Write Card and Analysis**<br>Chat model | qwen3.8:27b<br>(Alibaba's Qwen, running locally) | Claude Code<br>(Claude's command-line tool) | DeepSeek<br>(cloud API) |
| **Check Card and Analysis**<br>Chat model from another provider | gemma4:26b<br>(Google's Gemma, running locally) | Codex<br>(ChatGPT's command-line tool) | A model from another provider<br>(for example, Qwen on SiliconFlow) |
| **Vector search**<br>Optional · Embedding model | bge-m3<br>(small enough to run without a GPU) | bge-m3<br>(same as the first setup, running locally) | bge-m3<br>(hosted by a provider such as SiliconFlow) |
| Cost | None | No additional cost | Pay per use |
| Keep in mind | Models use GPU memory. Choose ones that fit. | Subscriptions have usage limits. | Material goes to the provider ([11.3](#113-privacy-what-is-sent-and-to-whom)). |

In **Settings** → **Workflow Model Mapping**, assign models for writing and review. In a new install, 07 Analysis is off and processing stops at the Card. For Analysis reports, select 07, turn it on, and choose a model. For vector search, install the vector component ([2.2](#22-two-types-of-models)), then open **Embedding**, turn on **Use vector search**, choose a verified model and click **Save**.

**I. All on this computer.** Install Ollama and use PowerShell to download the writing and review models. Larger models need more video memory.

```powershell
ollama pull qwen3.8:27b
ollama pull gemma4:26b
```

If you want local vector search, install the vector component ([2.2](#22-two-types-of-models)) and download bge-m3. Under **Settings** → **Local model**, click **Discover models** and assign your models.

Some local models cannot write a Card. Writing one requires copying each passage ID exactly. In testing, gemma4:26b failed both attempts and qwen3.8:27b passed. gemma4:26b worked for checking. Before switching to another model, try it on a short paper.

**II. Subscription.** Connect Claude Code and Codex as in [10.2](#102-command-line-tools-and-subscriptions). Text search works without installing Ollama.

**III. API only.** Follow [10.1](#101-three-ways-to-connect-models) to add services for writing and review, such as DeepSeek and Qwen. An embedding service is optional.

You can mix the setups or start with one and switch later.

### 2.4 The Interface

Click a page in the left column to switch to it. The center shows its content. The panel on the right stays collapsed until you open an item.

| Page and purpose | What it looks like |
|---|---|
| **Research Chat**<br>The page you see first.<br>Create projects, ask questions, check citations,<br>and review knowledge.<br>See [Section 6](#6-verify-ask-questions-and-check-answers) and [Section 7](#7-keep-save-what-you-confirm). | ![Research Chat](figures/2-4-chat.jpg) |
| **Inbox**<br>Add papers and files, preview them,<br>and queue them for processing. See [4.1](#41-inbox). | ![Inbox](figures/2-4-inbox.jpg) |
| **Current Tasks**<br>See which step each paper has reached<br>and reprocess from a step. See [Section 5](#5-organize-prepare-material-for-use). | ![Current Tasks](figures/2-4-tasks.jpg) |
| **Messages**<br>See what finished, what failed,<br>and what needs your attention. See [7.5](#75-messages-and-work-log). | ![Messages](figures/2-4-messages.jpg) |
| **Sessions**<br>Local Codex and Claude Code conversations<br>and conversations recorded on the web.<br>See [4.2](#42-local-conversations), [4.3](#43-web-conversations), and [5.5](#55-conversation-refinement). | ![Sessions](figures/2-4-sessions.jpg) |
| **Library**<br>Processed papers and their files.<br>Check them against the original. See [5.2](#52-files-after-processing) and [5.3](#53-check-against-the-original). | ![Library](figures/2-4-library.jpg) |
| **Work Log**<br>See what you did each day. See [7.5](#75-messages-and-work-log). | ![Work Log](figures/2-4-work-log.jpg) |
| **Settings**<br>Models, retrieval, storage, and appearance.<br>See [Appendix A](#appendix-asettings-reference) for each category. | ![Settings](figures/2-4-settings.jpg) |

The buttons at the top of the window collapse the left, right, and bottom panels. See [Appendix D](#appendix-dkeyboard-shortcuts) for shortcuts. The bottom panel is empty for now.

There are three modes at the top right of Settings. **Normal Mode** shows common settings. **Advanced Configuration** exposes more fields. **Developer Mode** lets you edit structured configuration. Use Normal Mode for everyday work. Click **Save** after editing. **Revert to Saved** discards unsaved changes. **Reset this section** restores the current section's defaults.

## 3 Quick Start

Each step tells you what to do, what to expect, and what to try if you do not see it.

### 3.1 Five Minutes: Ask About a Paper

You need a PDF and a working chat model ([10.1](#101-three-ways-to-connect-models)).

**Step 1　Create a project.** Open **Research Chat**. Click **New project** next to **Project** on the left. Name it "Sleep and Memory."

What you see: The project appears in the list with **＋ New chat** below it.

**Step 2　Add the paper to the conversation.** Click **＋ New chat** and drag Paper A's PDF into the input box at the bottom.

What you see: A tag for the paper appears above the input box. The materials panel on the right shows **Ready**.

If it does not appear: **Could not read the file** usually means it is a scan with no text. Switch to a model that reads images and click **Retry**. Split files larger than 64 MB first.

**Step 3　Select a model.** Click the model name below the input box and choose one.

If you do not see it: If the list is empty, configure a model in Settings first ([10.1](#101-three-ways-to-connect-models)). The first option, **Search only**, finds excerpts without calling a model or incurring charges.

**Step 4　Ask a question.** Type "How many people did this study survey? How much lower were the scores for people who slept less?" and send it.

What you see: **Answering…** appears first. The answer follows, with numbers like [1] after its sentences:

> The study surveyed 1,200 adults [1]. People who slept under six hours a night scored 12% lower on working memory [1].

If you do not see it: If the answer says it found no material, see [6.5](#65-when-no-material-is-found). For an error, see [Appendix B](#appendix-bmessages-and-errors).

**Step 5　Open [1].**

What you see: **Citations** opens on the right to the original passage on page 4. You can see “1,200” and “12%” there. Click **Open externally** to open the file in another app.

![Figure 3](figures/3-1-answer.jpg)

*Figure 3　Click any number in the answer to see the original passage on the right.*

You have completed Read and Verify. This paper is only in this project. To make a Card and keep the paper for later, start in the Inbox ([3.2](#32-thirty-minutes-complete-the-whole-process)).

### 3.2 Thirty Minutes: Complete the Whole Process

Use Paper B to go from the Inbox to saved knowledge. The figures and answers come from a complete run with the first setup in Table 2. All models ran locally on a GPU with 24 GB of memory.

**Step 1　Configure the models.** Choose a setup from [2.3](#23-three-model-setups). To see an Analysis report this time, select 07 in **Workflow Model Mapping** and turn on its switch (off by default in a new install).

What you see. Enabled steps show **Ready**. The path goes around 02 when it shows **Disabled**. While 07 is off, 06 and 08 show **Skipped with analysis**.

If you do not see it: **Needs setup** means the step has no model. If you see **Configuration error**, open the step and read the details on the right.

**Step 2　Put the paper in the Inbox.** Open **Inbox**. Drag Paper B in and click it to check that you added the right file.

**Step 3　Start processing.** Turn on **Auto Run** at the top of the Inbox.

What you see: The paper appears in **Current Tasks** with a running status and progress such as “3/10 steps.” Open it to watch the steps turn green. Paper B is only 8 pages and takes 4 minutes and 46 seconds. Longer papers take more time.

If a step stops with **Execution Error**, click it and read the details on the right, then see [5.6](#56-errors-and-reprocessing). Often the model cannot do that step. Try again with another model.

**Step 4　Check against the original.** Open **Library** and select the paper. Open Card.md and Analysis.md in that order. Check three things: whether the numbers in the Card match the source (ages 18 to 79, age 60, p = 0.21), whether the page numbers are right, and whether the Analysis overstates the findings. Click **Confirm review** when done.

What you see: **Review confirmed** appears. The status changes from **Awaiting review** to **Review passed**.

If you do not see it: If the button is disabled and you see **Open Card.md and Analysis.md first**, one of the files has yet to be opened.

**Step 5　Add the paper to the project.** Open **Research Chat** and choose **Project sources** from the ··· menu for "Sleep and Memory." Click + on the right, choose **Choose from the library**, and select Paper B.

What you see: The paper's tag appears above the input box, and **1 sources · with project** below it.

**Step 6　Ask a question.** Select a model. Type "Does the link between short sleep and working memory also hold for people aged 60 and over?" and send it. A local model takes about one minute.

What you see: The answer treats the two groups separately. Each sentence has a numbered citation:

> Among adults under 60, short sleep was associated with working memory scores. Among adults aged 60 and over, the difference was not significant (p = 0.21) [3].

Open [3]. The sentence from page 7 of the paper appears on the right.

**Step 7　Ask a model from another provider to check.** Switch to a model from another provider (gemma4:26b here), type "Check the previous answer," and send it.

What you see: Each sentence shows whether the source supports it and why. Chinese sentences paired with English papers now mostly show **Needs review**. Read the reason ([6.3](#63-open-citations-and-check-claims)).

If there is no eligible model, the one you selected may be from the same provider as the answering model, or its provider may not be recognizable by name. Memorive recognizes DeepSeek, Claude, GPT, Gemini, Qwen, Kimi, and Gemma.

**Step 8　Save as knowledge.** Switch back to the first model and type "Turn the conclusion about people aged 60 and over into knowledge I can save."

What you see: **Conclusion to save** appears below the answer. Open it and check the claim, scope, and limitations. Click **Save to knowledge**. The item appears under **Knowledge** on the right, marked **Searchable**.

If you do not see it: A conclusion to save appears only for questions that ask to organize, save, or compare.

**Step 9　Ask again.** Start a new conversation and ask "Does short sleep affect working memory in people aged 60 and over? Answer using confirmed knowledge."

What you see: The [1] after the answer points to "The association between short sleep and working memory is not significant in people aged 60 and over." This is the item you saved. Open it and follow it back to page 7 of the paper.

![Figure 4](figures/3-2-again.jpg)

*Figure 4　Ask again in another conversation. The answer cites the knowledge you confirmed.*

The paper has gone through Read, Organize, Verify, and Keep. You can use it the next time you ask a question.

### 3.3 Connect an Agent

You need the project from [3.1](#31-five-minutes-ask-about-a-paper) with one paper, and a working Claude Code installation on this computer.

**Step 1　Connect.** Go to **Settings** → **Agent Access** and select **Normal Mode** at the upper right. Click the magnifier **Find agents** at the upper right, then turn on the switch on the Claude Code row.

What you see: The dot at the left of the row is yellow. Hover over it to see **Waiting: it takes effect once the agent is opened again**. Memorive has added itself to Claude Code's MCP servers and installed the research Skill.

If the switch turns back off, the dot turns red and the line below the list says which step did not finish (hovering over the red dot shows it too). Do what it says and turn it on again. If Claude Code is not listed, see [8.2](#82-connect).

A newly connected Agent can read every project, import papers, and make cards with the models you configured. Making a card calls a model. To let it only read, change its permission to **Read only** ([8.2](#82-connect)).

**Step 2　Ask a question.** Reopen Claude Code, allow it to use memorive, and say:

> Use the memorive tools to find how much lower working memory scores were in people who slept less. Give the page number.

What you see: It searches, reads the passage, and answers 12% and page 4. The page number is a link. Click it to open that passage of the original in Memorive. The dot in **Agent Access** is now green and says **Connected: it can read evidence**.

If the tool is missing, reopen Claude Code. If access is disabled, see [8.2](#82-connect). If it finds no material, ask it to try English search terms.

The Agent can also find the paper you added directly to the conversation in [3.1](#31-five-minutes-ask-about-a-paper). See [Section 8](#8-use-memorive-with-an-agent) for what it can access and how it can resume work.

## 4 Read: Bring In Your Material

There are four ways to bring material in. Each suits a different kind of material:

| Material | Where to add it | Does it become a Card? |
|---|---|---|
| Papers you want to keep | Inbox ([4.1](#41-inbox)) | Yes |
| Conversations with AI coding tools | Sessions ([4.2](#42-local-conversations)) | You can refine them. |
| AI conversations on the web | Browser extension ([4.3](#43-web-conversations)) | You can refine them. |
| Files you only want to ask a question or two about | Add them directly in Research Chat ([4.4](#44-add-files-directly-in-research-chat)) | Only after **Add to library** |

For Obsidian notes and Zotero papers, see [Section 9](#9-obsidian-and-zotero).

### 4.1 Inbox

Drag files in or click **Add files** at the top right. You can add PDF, Word, PowerPoint, Excel, images, TXT, Markdown, and JSON ([Appendix C](#appendix-cformats-and-limits)). Memorive leaves the original file in place and keeps its own copy. It processes identical content only once. Click an item to preview it on the right.

![Figure 5](figures/4-1-inbox.jpg)

*Figure 5　The Inbox. Check that you added the right file before processing.*

- **When processing starts.** Use **Auto Run** at the top. When it is off, papers wait in the queue. When it is on, papers process in order. See progress in **Current Tasks**. The first time, leave it off, add a familiar paper, choose the models ([10.3](#103-assign-a-model-to-each-step)), and turn it on.
- **Models not set.** A step this run will use is missing a model or key, so this paper stays queued. Steps that are off do not count. Set it up under **Settings** → **Workflow Model Mapping** ([10.3](#103-assign-a-model-to-each-step)).
- **Logic analysis.** It is off by default. Select it in the details for this paper ([5.4](#54-numeric-checks-and-logic-review)). Your choice is fixed when the task starts, which can happen immediately with Auto Run enabled. Turn off Auto Run before making the selection.
- **Where to store papers.** After adding another storage location ([11.2](#112-where-your-data-lives)), select it at the top. Processing takes place in the built-in location. After success, Memorive moves the whole paper to the selected location.
- **Remove a paper.** You can undo the removal while this instance of Memorive is open. If the paper is processing, stop the task before removing it.

### 4.2 Local Conversations

Conversations in Codex and Claude Code are stored on this computer. Open **Sessions** and click **Sync Codex / Claude** to list them. Sync again after you continue a conversation in the original tool. Memorive can only read those sessions. You can use **Remove Local Record** for a conversation recorded from the web. The original on the website stays there.

### 4.3 Web Conversations

Use the browser extension to record your AI conversations on the web. It supports Edge, Chrome, and Brave.

**Install the extension** (first time only):

1. Go to **Settings** → **Conversation Refinement** → **Web recording**. Choose the browser and click **Connect a browser**. Memorive opens the extension folder and the browser's extensions page.
2. On the extensions page, turn on **Developer mode**. Click **Load unpacked** and select the folder that opened.
3. Wait for **Web recording** to show **Connected** and for both dots to turn green. After an extension update, click **Reload** once on the extensions page.

**Record a conversation**:

1. Open the conversation to save and wait for the page to load. Click the extension button on the toolbar, then **Start recording**.
2. Scroll slowly from start to finish. The pop-up shows **N messages · N s left**. Recording lasts at most 10 minutes.
3. Click **Stop and save**. Return to **Sessions** and refresh. The conversation appears in the list.

![Figure 6](figures/4-4-record.jpg)

*Figure 6　Recording a web conversation. The conversation is fictional. The extension pop-up at the upper right shows 14 recorded messages.*

Sites with long conversations show only the visible portion, so scroll through the whole conversation. If you scroll too fast, the pop-up says that N additional messages could not be placed and were left out. Record again more slowly to update the same record. If a site redesign cuts off part of a capture, click **Test read** to see how many messages it can read on the page. The test does not save them.

The extension reads only the text, code, and links displayed on the page. It does not read cookies or call site APIs. It first saves the recording to the browser's Downloads folder. Memorive moves it away after importing.

Supported sites: ChatGPT, Claude, Gemini, DeepSeek, Kimi, Copilot, Perplexity, Qwen, Doubao, Tongyi Qianwen, Yuanbao, ERNIE Bot, Zhipu Qingyan, Poe, Le Chat, Grok.

### 4.4 Add Files Directly in Research Chat

Drag PDF, Word, Markdown, TXT, JSON, or an image (PNG, JPG, WebP) into the input box and ask about it (see [Appendix C](#appendix-cformats-and-limits) for size and count limits). Images and scanned PDFs need a model that can read images. Files added here are for Research Chat.

To keep one, select **Add to library** under the attachment in the materials panel on the right. It gets a card from the processing steps in Settings, like a paper from the Inbox ([5.1](#51-processing-steps)), and the attachment stays in the conversation. The line below it shows where it stands:

| It says | Meaning |
|---|---|
| **Making the card** | Processing. Progress is in **Current Tasks**. |
| **In the library** | Done. Click the icon after it to open the paper in the Library. |
| **No card yet** | The original can be read; its card is not made yet. If it says no model is available to make the card, choose a model ([10.3](#103-assign-a-model-to-each-step)) and select **Add to library** again. |
| **The card was not finished**, **Cancelled** | Click the icon after it to see the reason or retry in **Current Tasks**. |
| **Could not be added to the library** | Click the icon after it to check the Inbox. |
| **Removed from the library** | The paper in the Inbox was later removed (moved to the trash or deleted). This can happen at any stage. To add it again, select **Add to library** after it. |

## 5 Organize: Prepare Material for Use

### 5.1 Processing Steps

A paper goes through nine steps, numbered 01 to 09 on the page. There are also two checks, data analysis marked D and logic review marked L.

*Table 3　Processing steps*

| Step | What it does | What it uses | Can you turn it off? |
|---|---|---|---|
| 01 **Document processing** | Convert to text, clean it, and split it into chunks. | Local processing. Scanned or textless pages can go to a model that reads images. | No |
| D **Data analysis** | List the numbers in the paper and check them against rules. | Local program, calls no model | Yes, before it starts |
| 02 **Embedding** | Generate vectors for search. Off by default. | Embedding model. Needs the vector component ([2.2](#22-two-types-of-models)) | Yes. Skipped when the component is missing |
| 03 **Generate cards** | Put the paper's key points into a Card. | Chat model | No |
| 04 **Review cards** | Check the Card against the original, and whether comparisons use the right table. | Chat model | Yes |
| 05 **Card admission** | Apply rules to decide whether the Card can be used. | Local rules | No |
| 06 **Prepare analysis materials** | Select passages from the paper text. 02 can also help retrieval. | Paper text or model from 02 | Follows 07 |
| 07 **Analysis** | Write the Analysis report. | Chat model | Yes; off in a new install |
| 08 **Review analysis** | Check that the Analysis conclusions match the cited passages. | Chat model | Yes; skipped when 07 is off |
| 09 **Human judgment** | Review the results. | You | No |
| L **Logic review** | Check the paper's reasoning. | A separate chat model you choose, connected in any of the three ways | Select per paper |

For 04 and 08, use a model different from the previous step if possible. The same model still works, and the step keeps a triangular warning. Turn off 04 and the Card goes straight into the library with its fields marked "unchecked."

When checking comparisons, Memorive also compares their numbers with the numbered tables of the paper. If a comparison states one condition, such as pH 7, and its number comes from the matching table of another condition, such as pH 4, it is flagged. The page says **the check found a problem** and lists the numbers and table numbers of both. The original number is kept as written. Memorive cannot tell when the condition is not in a table's caption or header, when a table has no number, or when the Card and the caption use different names. Check these against the original.

Whether a paper gets an Analysis depends on the 07 switch in **Settings** → **Workflow Model Mapping**. With 07 off, the Card goes to human judgment (09) when it is done. 06 and 08 are skipped with analysis and show **Skipped with analysis**. The 08 switch keeps its setting and applies again when you turn 07 back on. No analysis model is needed and no Analysis.md is written. New installs start with 07 off. Upgrades from v2.00 or v2.01 keep 07 on, as before. A paper made as a base card can get an analysis later in the Library ([5.3](#53-check-against-the-original)).

Open a paper in **Current Tasks** to see the workflow and the model for each step. Click a step to read its status and any error on the right. The task keeps the settings it started with. For a step that has yet to start, you can change the model or retry count or turn an optional step on or off for this task.

When a paper's result differs from the workflow in Settings, a short word appears. Point to it to read the full text:

| It says | Meaning | Where it appears |
|---|---|---|
| **Base card** | No analysis by setting; there is only the Card. | **Current Tasks**, the Inbox's **Processed** list, the paper's row in the Library |
| **Review skipped** | 04 or 08 was skipped by setting. | **Current Tasks**, the Inbox's **Processed** list, the paper's row in the Library |
| **Missing files: n** | n of the files this run should have produced are missing. Point to it to see which. | **Current Tasks**, the paper's row in the Library |
| **Delivery failed** | All steps finished, but handing the files to the Library failed. | **Current Tasks** |
| **Unreachable** | The location of the finished files cannot be reached now ([11.2](#112-where-your-data-lives)). | **Current Tasks** |
| **Not registered** | The Card is saved but not yet among the Card versions ([5.3](#53-check-against-the-original)). Refreshing the Library adds it without calling a model. | **Current Tasks** |

![Figure 7](figures/5-1-tasks.jpg)

*Figure 7　Current Tasks during Analysis. Open a step to see the model it uses or the error that occurred.*

### 5.2 Files After Processing

When processing finishes, the Library holds these files:

| File | Contents |
|---|---|
| PDF.pdf | The original. Use it as the reference when checking. |
| RawMD.md | The original converted to Markdown, with a page marker before each page. Data analysis and logic review read it. |
| CleanMD.md | RawMD with repeated lines such as headers and footers removed and broken sentences rejoined. The content stays the same. The Card comes from this file. |
| Chunks.jsonl | Small chunks from CleanMD. Each has an ID that Card and Analysis use to point to the original. |
| Card.md | What the paper itself says: research question, subjects, methods, comparison conditions, key numbers and units, results, authors' conclusions, scope, limitations the authors identify, and future work. Each point links to its place in the original. |
| Analysis.md | An interpretation based on the Card and the original. Written only when 07 is on. |
| DataReview.md | Results of the numeric checks ([5.4](#54-numeric-checks-and-logic-review)). On disk it is `checks/history/<report id>.md` in the paper's folder, and the latest one is also saved as `checks/data.md`. Papers processed earlier are listed the same way, and their files stay as they are. |
| Logic review report.md | Results of the reasoning review. Available only if you selected logic review ([5.4](#54-numeric-checks-and-logic-review)). On disk it is `checks/history/<report id>.md` in the paper's folder, and the latest one is also saved as `checks/logic.md`. |

![Figure 8](figures/5-3-library.jpg)

*Figure 8　The Library. Papers are on the left, and files for the selected paper are on the right. The label after each check report gives its conclusion in a word ([5.4](#54-numeric-checks-and-logic-review)).*

RawMD, CleanMD, Card, and Analysis are Markdown files you can open in any editor. Add the paper to a research project ([6.1](#61-projects-and-materials)) and these files go with it. They are available for questions and Agent searches.

### 5.3 Check Against the Original

**Read the Card.** Open a paper in the Library. At the top of the right panel is **Card**, folded to one line. Open it to see the research question, main findings, key data with how they were measured, and limitations and conditions. The rest is under **More fields**. Each entry lists its places in the paper. Click one to read that passage of the original, and for a PDF click **Show the page**. The check result appears beside each entry:

| Label | Meaning |
|---|---|
| checked | Step 04 checked it and found no problem. |
| place to be checked | The content may be right, but the recorded place does not match. |
| the check found a problem | It does not match the original or another table. Open it to see where. |
| not checked; read the source before citing | It has not been checked. |

Check it against the original as follows:

1. Check the subjects, sample size, units, and comparison conditions against the corresponding page in the original. If a field says "not found," check whether the paper omits it or the extraction missed it.
2. If there is an Analysis, open it. Check the citation for each sentence. Look for claims that treat correlation as causation or apply results about one group to everyone.
3. Click **Confirm review**. If the button is gray, its tip names the files to open first: **Open Card.md first** for a paper with only a card, **Open Card.md and Analysis.md first** for one with an analysis. If a file is gone, it says **Analysis.md is gone; the review cannot be confirmed**. Memorive records that you saw this version. It asks you to review again if the files change.

**Write notes.** Beside each Card entry you can note whether you will use it and why. Choose a **Project**, then press the pencil **Write notes beside the entries**. A **＋** appears beside each entry. Notes belong to that project. They do not go into the Card or search, and no Agent can read them. When the paper is carded again, a note follows its entry if the entry is still there. Otherwise it waits at the end of the Card under **To be linked again**. You can click **Open the earlier passage** and link the note to a new entry yourself.

**Card versions.** Each time a paper gets a Card, a version is added under **Card versions**, with its number and whether a task made it or an Agent handed it back ([8.3](#83-search-and-read-the-original)). Select an earlier one and click **Restore as current** to return to it. A project keeps using the Card it was given and does not switch to a newer one by itself.

**Ask an analysis.** A paper whose task made no analysis (its **Processing** shows **Base card**) has an **Ask an analysis** section below **Card** in its details. Write a question in **Ask the card one question** and press Enter or click the icon on the right. It runs as a new task through 06 to 08 as set in Settings. The question appears at the top of the list below with **Queued**. Click **Go to the task** to follow it in **Current Tasks**. Each question makes one analysis version, newest first, each with its own Analysis.md. The section stays after an analysis is made, so you can ask again. A paper whose task made an analysis has no question box. Versions already made are still listed.

- **Review.** Open a version's Analysis.md, then click its ✓ to confirm. A confirmed version leaves this section and joins the file list below, after the card's own files: one row per version, **Analysis.md** with the time it was made, newest first. Hover over it to see the question you asked. Versions not yet confirmed, or whose file is gone, stay in this section. **Basic Information** · **Status** shows how many analyses based on the current card await review. Those marked **From an earlier card** do not count. After the card is confirmed, it says **Card confirmed · Analyses to review: N**.
- **Cannot send.** The line below the question box names what is missing: **“Analysis” has no model chosen** or **The model of “Analysis” has no API key**. The same is listed for Analysis check (08) while it is on. Set it up in **Workflow Model Mapping** ([10.3](#103-assign-a-model-to-each-step)). If the paper's passages are missing, the section does not appear. When versions were already made, the question box's place says **This paper’s passages are missing; no analysis can be asked**.
- **07 off.** No question box appears. Versions already made stay listed and can be reviewed. With no version in the section and no question waiting, the section does not appear. The switch applies only to the question box on the page. Agents can still ask an analysis.

**Layout and tables.** To check the tables and layout block by block, go to **Settings** → **Workflow Model Mapping** and click 01. In **Structure parsing** on the right, choose **Native parser** or **Local Marker parser** (set up the Marker runtime first). Then process a new paper. Open **Structure & sources** for the paper in the Library to see the original page for each block. You can add a note to blocks you check.

### 5.4 Numeric Checks and Logic Review

Both checks run as part of processing. They read RawMD and leave Card and Analysis unchanged. Data analysis checks numbers. Logic review checks reasoning.

| | **Data analysis** | **Logic review** |
|---|---|---|
| What it checks | Whether the numbers agree: stated equations, n/N (%) in tables, ranges for p, SD, and SE, and explicitly stated SE = SD/√n | Whether comparisons use the same people, measures, and denominators. Whether a correlation is presented as a cause, a nonsignificant result as no difference, or repeated measurements as independent samples. Whether passages contradict and whether conclusions go beyond the design and results. |
| What it uses | Local program, calls no model | The chat model selected in **Workflow Model Mapping**. Reads the full text or reads in sections. |
| Which papers | Runs by default for every paper. Turn it off before it starts ([5.1](#51-processing-steps)) | Papers selected for logic review in the Inbox ([4.1](#41-inbox)) |
| Which checks run automatically | In **Workflow Model Mapping**, select D. Under **Automatic checks**, turn off the kinds you do not want and set **Automatic checks per paper at most** (1 to 200). Applies from the next task. | — |
| How to check in more detail | In the Inbox, click **Numeric check rules**. Enter the values, the source sentence, and the conditions. You can also check subtotals, SD and SE, two expressions of the same quantity, means of discrete quantities, test statistics and p-values, confidence intervals and p-values, and summaries of raw values. | Use a more capable model or give your local model more context. |
| What it cannot check | Images and supplemental material that was not added. Insufficient conditions are marked **Insufficient information**. | Same. A section the model did not read in full does not count as checked. |

The reports appear among the paper's files in the Library, in the paper's language. The label after each report gives the result in a word, and its color follows. **No concerns** (green) means the checked material raised no significant concern. **To clarify** (yellow) means there is something to clarify. **Concerns** (red) marks a significant concern backed by evidence and appears only in logic analysis. **Limited** means the review was incomplete and has no red, yellow, or green. **Outdated** means the input or task version behind the report has changed. Hover over the label for the full sentence, and click it to inspect each finding.

![Figure 9](figures/5-4-report.jpg)

*Figure 9　A logic review finding for fictional Paper B. A significant result for people under 60 and a nonsignificant result for people aged 60 and over do not establish a difference between groups. The entry shows the claim, reason, alternative explanation, two quoted source sentences, and missing material, in that order. Open **Calculation record** in the report to see it.*

After reading a finding, record your opinion below the report: **Explained**, **Confirmed report issue**, **Needs material**, or **Deferred**. Those notes are separate. The generated report stays unchanged. If logic review stops or fails, Card and Analysis are unaffected. A request already sent will not be sent again automatically. Click again to retry.

### 5.5 Conversation Refinement

Turn a long conversation into a one-page brief. First choose a model in **Settings** → **Conversation Refinement**. Open the conversation and click **Refine**. It goes to the Inbox queue.

The brief has sections for overview, decisions, next steps, results and progress, items to confirm, risks, and AI suggestions. Click #n after an item to see what was said, then click again to jump to it in the conversation. Turn off **Extract Tasks** or **Extract Risks** to omit **Next steps** or **Risks**.

![Figure 10](figures/5-5-brief.jpg)

*Figure 10　Conversation refinement. Click #3 to see the original words below.*

Three rules help you review the result:

- Decisions and next steps that cite none of your messages go into **AI suggestions · not adopted**.
- If a number in an entry does not appear in its cited messages, it is marked **Number not found in the cited messages**.
- Keys, tokens, and email addresses are masked.

You can edit the wording, click **Adopt** for an AI suggestion, and enter a **Conclusion** for an item to confirm. **Version history** tracks each edit so you can compare versions and restore one. Refine again after the conversation continues to add a new version. Switch with ‹ 1 / 2 ›. When you finish reviewing, open the version in the Library and click **Confirm review**.

### 5.6 Errors and Reprocessing

Start with the step where the task stopped:

| Where it stops | Likely cause | What to do |
|---|---|---|
| 01 Missing body text or tables | A scan or a complex layout | Choose a model that reads images, or check the original first. |
| 02 or vector-based 06 fails | Embedding service or capacity problem | Retry, or confirm **Continue with paper text**. A retry at 06 reuses admitted Cards. |
| 03, 07 Incomplete output | The model cannot write the whole result in one call. | Reprocess to generate in sections, or choose a model with more capacity. |
| 06 Some material was dropped | The Analysis model could not fit it. Messages says how many evidence blocks were dropped. | Choose a model with more context and reprocess from 06. |

**Reprocess from a step.** Click **Retry from this step** on the step with an error or **Restart from this step** on a completed step. Click again to confirm. Memorive creates a new task and skips earlier successful steps. The old record remains in **Task history**. If a task for the paper is already running, wait for it to finish.

**Make a Card again.** In **Current Tasks**, click **Task history** and open the paper's task. Click 03, then **Restart from this step**. Everything from 03 on is done again with the models of that task, which calls those models. The new Card becomes the current version in the Library, and the old one stays under **Card versions**. To give a project the new Card, click + in **Project sources**, choose **Choose from the library**, and tick the paper again.

**Retry with another model.** Click the step with the error. On the right, click **Replace** next to **Current Model** and select a model. Click **Retry from this step** at the upper right, then confirm. The new task uses the selected model for this step and skips earlier successful steps. The change applies once and leaves **Workflow Model Mapping** unchanged.

**Remove a failed task you no longer need.** Open the failed step and click **Delete the failed task** at the upper right. The paper returns to **Queued** in the Inbox. It will wait there. Turn **Auto Run** off and back on to start again with the current settings. A paper that succeeded earlier still counts as complete if only this reprocessing attempt failed.

**A paper stopped partway through.** Each Library row has a status dot. Hover over it to see **Execution Error**, **Cancelled**, **Paused**, or **Running**. The task icon beside it opens the task that processed the paper. Such a paper shows any review reports already generated and offers no **Confirm review** action.

**When a model is called again.** Memorive skips successful steps and scanned pages it already read. If it cannot tell whether the last request succeeded, it says **The last request has an unknown outcome; retrying calls the model again** and retries only after you tick the box. Transient errors cause automatic retries up to the count you set, from 0 to 10, with a default of 2.

## 6 Verify: Ask Questions and Check Answers

### 6.1 Projects and Materials

Research Chat separates work by project. Each project has its own conversations, materials, knowledge, and memory. Other projects cannot see them.

**Add material** from three sources:

- **Processed papers** do not enter a project automatically. Click **Project sources** in the ··· menu next to the project. Click + in the materials panel, choose **Choose from the library**, and select the papers you want.
- **Obsidian, Zotero, or a folder.** Go to **Settings** → **Research Chat** → **Where papers come from** to connect it ([Section 9](#9-obsidian-and-zotero)).
- **Files added directly to a conversation** ([4.4](#44-add-files-directly-in-research-chat)).

![Figure 11](figures/6-1-add.jpg)

*Figure 11　Add a processed paper to a project. Open the project's ··· menu, click + in the materials panel, and select the paper.*

**Choose what this conversation uses.** New conversations enable **Search project materials automatically** by default and search the whole project. To ask about a few papers, select **Choose from this project** from the + menu in the input box. Turn off the top switch and leave only those papers selected. The line below the input box says how many sources the question will use.

![Figure 12](figures/6-1-scope.jpg)

*Figure 12　To ask about only the selected papers, turn off **Search project materials automatically**.*

**When files change.** Memorive looks over a project's connected folder again when you open the materials panel or return to the window. Unchanged files are not read again. A file that cannot be read shows why on its row, such as **The PDF has a password** or **A scanned PDF without a text layer**, with **Retry** beside it.

**Find a paper or an earlier answer.** The box at the top of Research Chat is always there (Ctrl+K). As you type, the conversations on the left are filtered, and a list below the box shows papers in the Library, by short name, title, author, or DOI, and earlier answers. Click a paper to open it in the Library, or an answer to open its conversation at that answer. This calls no model.

### 6.2 Ask a Question

Be specific about what to compare, under what conditions, and whether you need numbers. For example:

> Based on these two papers, how strong is the link between short sleep and poorer working memory? Which groups does it hold for?

After you send the question, Memorive finds material and then asks the model to answer:

1. **Generate search terms.** The chat model turns your question into terms likely to appear in the paper, in the language of the source. This lets you ask in Chinese about English papers. The model receives your question, earlier questions, and the source language. It receives no source text. If term generation fails, search uses the words in the question.
2. **Find excerpts.** Search by words and separately by numbers and rare words. Vector search adds matches where vectors exist. Text search still covers the other passages.
3. **Build the request.** Include the most relevant excerpts in full. For the rest, include the matching part. With only a few sources, Memorive also includes full pages. Choose the amount in Settings. **Concise** uses about 16,000 characters, **Balanced** uses 40,000, and **Thorough** uses 64,000. **Balanced** with a local model uses 24,000 characters.
4. **Answer.** The model can cite only excerpts it receives. If the answer is invalid, such as an empty response or a citation to an excerpt it did not receive, Memorive asks again. It makes at most three attempts total.

Below the answer are the model and the time it took. Open **Context used** to see the search terms, how many excerpts came from each paper, and how many requests were made.

![Figure 13](figures/6-2-answer.jpg)

*Figure 13　One question. Open **Context used**. The first line shows how many memories and characters were used, the second the search terms, and the excerpt count for each paper follows below.*

- **Read only the source at no cost.** Choose **Search only** as the model. It lists matching excerpts without generating an answer.
- **Compare two papers.** Select at least two different papers and say what to compare.
- **Ask a follow-up.** Try "What about people aged 60 and over?" Memorive refers to the earlier conversation. It uses the most recent 4, 8, or 16 entries under **Concise**, **Balanced**, or **Thorough**. Earlier entries become a summary with sources. Set a custom amount in **Advanced Configuration** → **Models & chat**.
- **Waiting.** Model tasks share one queue. If papers are being processed, the question waits for those papers to finish. The screen keeps showing **Answering…** in the meantime.
- **Stop.** The provider still counts a request already sent to a model. The answer is discarded.

### 6.3 Open Citations and Check Claims

The numbered citations appear in a list below the answer. Click a number to see its source passage on the right, with the paper and page or line number above it. Click **Open externally** to open the original in another app.

![Figure 14](figures/6-3-open.jpg)

*Figure 14　Open [2]. The answer says "people aged 60 and over were unaffected." The source says "the difference was not significant (p = 0.21)."*

Check six things: who was studied, how many people took part, what the researchers did, the units, what the comparison was, and how strong the authors' claim was. The illustrated answer goes too far. A nonsignificant difference does not establish an absence of effect. The claim should say "no significant difference was observed in people aged 60 and over."

**Ask another model to check.** Switch the conversation to a model from a different provider. If Claude answered, use DeepSeek or GPT. Type "Check the previous answer" or "Check claim 3 of the previous answer." The model compares each sentence with its cited text, assigns a label, and explains its reason. The labels are **Supported**, **Partial support**, **Unsupported**, **Conflicting evidence**, and **Needs review**. This step costs money. Unchecked sentences show **Not reviewed** in **Context used**. Read the original to decide whether it supports the claim.

![Figure 15](figures/6-3-review.jpg)

*Figure 15　Ask another model to review sentence 3. It points out that the source does not establish that the group was "unaffected."*

When you ask in Chinese about an English paper, the program checks only the numbers and units. If every one matches, it shows the model's verdict. Otherwise it marks the claim **Needs review** and explains the mismatch in numbers or units. Check the original in that case.

Two related requests work without a model. "What evidence is still missing from the previous answer?" lists what was found for subjects and conditions, methods and baselines, samples, results, and limitations. "Look for samples in the previous answer" searches that aspect again. You can ask for limitations, methods, results, or conditions instead.

A collapsed section labeled **AI background · not checked against your material** contains general knowledge from the model. Do not use it as evidence.

### 6.4 Retrieval and Weights

These settings determine which excerpts come first when a search finds many. You can leave them alone for everyday use. **Settings** → **Retrieval & Weights** appears only in **Advanced Configuration**. Select it at the upper right to choose one of four presets, see how much each factor contributes, create rules, or test how a question's ranking changes.

| Preset | When to use it |
|---|---|
| **Balanced research** | Default. Balances relevance to the question with the material you have already collected. |
| **Find source passages** | Find a term, a number, or a particular passage. |
| **Compare papers** | Compare several papers together. |
| **Reuse research notes** | Give more weight to material marked important and knowledge you confirmed. |

![Figure 16](figures/6-4-presets.jpg)

*Figure 16　Four presets. **Applies to** can apply to all projects or only one project.*

**Paper search in one project.** When an Agent searches a project's papers, each project can set how many papers it returns, how many excerpts of each, which preset it uses, and whether your recent questions count. Anything not set uses the default: 8 papers, 2 excerpts each, and the preset of the weights above. Choose the project under **Applies to**. Below, under **Paper search**, set **Papers per search**, **Excerpts per paper**, **Preset**, and **Record recent questions**, and save the page. For **Preset**, **The weights below** follows the weights. You can also ask an Agent to change them ([8.3](#83-search-and-read-the-original)). They do not affect answers in Research Chat.

### 6.5 When No Material Is Found

If the project has no material that can answer the question, the answer explains what is missing and where to look. It does not supply numbers from memory.

![Figure 17](figures/6-5-nothing.jpg)

*Figure 17　The project has no paper about noise. The answer explains what is missing. General knowledge appears in the collapsed **AI background** section.*

If you know the material is there, check these in order:

1. Is the paper in this project ([6.1](#61-projects-and-materials))? Add it manually after processing.
2. Is **Search project materials automatically** on?
3. Ask again using the paper's wording, or use terms from the paper directly.
4. Text search is a normal option. Check the relevant model if **Context used** reports a problem generating search terms or accessing the embedding model.
5. If document processing (01) missed the main text, process the paper before asking again.

### 6.6 Answer Versions

- **Retry** answers again using the same material and adds a version. Switch with ‹ 2 / 2 ›. Retrying an earlier question opens a new branch. The answers after it stay on the original branch. If you see **The topic's conditions changed; ask again with the current materials**, the memory, materials, or model changed. Ask the question again.
- **Edit** the answer directly and press Ctrl+Enter to save. Each save creates a version. Compare, copy, or restore versions in **Version history**. If the answer was already edited elsewhere, both versions are kept.

![Figure 18](figures/6-7-versions.jpg)

*Figure 18　An edited answer. The right side lists each version. Red marks text found only in the old version. Green marks text found only in the current version.*

### 6.7 Temporary Conversations and Archives

**Temporary conversations.** Choose **New temporary chat** in the conversation list. When you close and reopen Memorive, it is gone. Files added to it and Agent handoff folders made for it are also removed. Plugins and connected Agent clients cannot see it.

**Archives.** A conversation is archived automatically after 30 days without being opened, or if it has more than 100 messages, including hidden older versions. You can still find and open it and restore it from **Archived chats**. Pinned conversations, open conversations, and ones awaiting an answer are excluded.

![Figure 19](figures/6-8-list.jpg)

*Figure 19　Left: projects and conversations, including the temporary conversation "Quick Question." Right: archived conversations.*

## 7 Keep: Save What You Confirm

### 7.1 Save as Knowledge

When a question asks you to "compare," "summarize the conclusion," or "save as knowledge," or when an Agent returns an answer, **Conclusion to save** appears below. Expand it before deciding. Check the claim, who it applies to, and its limitations.

![Figure 20](figures/7-1-proposal.jpg)

*Figure 20　A **Conclusion to save** entry. Check the claim, scope, and limitations, then click **Save to knowledge**.*

Click **Save to knowledge** to make the item searchable. Later questions can use it like a paper, and Memorive marks it as confirmed knowledge. If no suggestion appears, select evidence in **Citations** on the right and click **Knowledge feedback** to write one. Save the draft and review it in **Knowledge**. If a draft has a citation issue, Memorive holds it back, and **Knowledge** says **Some drafts failed the check**. The answer is kept.

### 7.2 Revise, Retract, and Review

**Knowledge** on the right holds all drafts and confirmed knowledge. There are three types: synthesis, concepts and methods, and annotations and supplements.

![Figure 21](figures/7-2-knowledge.jpg)

*Figure 21　The **Knowledge** panel. The top item is confirmed. The bottom item awaits your decision. Click **Evidence 1** or **Evidence 2** to see the original.*

- **Revise or review** opens a new version. Select a source that is still valid. Confirming the new version retires the previous one.
- **Retract knowledge** stops future use of the item.
- **Importance and records** lets you mark how important it is and add a note. The **Reuse research notes** preset gives important items more weight.
- Memorive prompts you to review again when the review period is up (180 days by default) or a cited source changes.

**Why it says so.** When you save, reject, or retract an item, you can give a reason or leave it blank. Below each item are the reason given, whether an Agent proposed it, and when it was accepted, rejected, retracted, or replaced by a newer version. An item without a reason says **Not recorded**. When you later ask an Agent "Why does this say so?", this is what it reads ([8.3](#83-search-and-read-the-original)).

### 7.3 Memory

Memory holds background about you and the project, such as "Use SI units in answers and keep English terms." Some memories apply to all projects. Others apply to one project. Research Chat refers to them. Save conclusions about papers under Knowledge, where they have evidence.

In **Settings** → **Research Chat**, click **Manage memories** on the **Memory** row. Write one sentence, choose its scope, and save it. Turn off **Use confirmed memories** to leave them out of answers. These memories are for Research Chat. Agents keep separate work records, described in [8.4](#84-resume-earlier-work-beta).

![Figure 22](figures/7-3-memory.jpg)

*Figure 22　Saved memories. Each shows where it applies.*

### 7.4 Reports

**Daily, weekly, and monthly reports** use UTC+08:00 and summarize the last complete period: newly processed papers, refined conversations, and failures. Memorive skips a period with no new results and catches up after launch if it was closed. First go to **Settings** → **Workflow Model Mapping**. Switch to each report workflow and choose a model. Then set the times in **Settings** → **Notifications**. Reports are in the Memorive documents in the Library.

![Figure 23](figures/7-4-times.jpg)

*Figure 23　When reports are generated.*

### 7.5 Messages and Work Log

**Messages** has four categories: processing failure (red), needs attention (yellow), task complete, and general notice. Open red and yellow messages and click **Confirm**. You can use **Mark All Read** for the others. Click **Go** to open the task or step.

![Figure 24](figures/7-5-messages.jpg)

*Figure 24　Messages. Red dots mark failures and yellow dots need your attention.*

**Work Log** lists your activity by day. Each entry links to its task or to a file in the Library.

![Figure 25](figures/7-5-worklog.jpg)

*Figure 25　Work Log.*

## 8 Use Memorive with an Agent

### 8.1 Why It Matters, What Works Now, and What Comes Next

Agents such as Claude Code and Codex have two limitations. They do not know which papers and notes you have on your computer, so they rely on memory and may invent citations. On another day or in another tool, they lose track of your progress and the reasons for earlier decisions.

Memorive aims to give Agents long-term memory and a source of additional knowledge. They can find the originals in the material you collect and pick up their work with you on another day or in another tool. Each record shows its author and source. Edits keep the old version. What it can do today:

| What you can do | Where to read | Status |
|---|---|---|
| Let an Agent find your material and read the original text and page numbers | [8.3](#83-search-and-read-the-original) | Released |
| Ask an Agent to make a card of a paper, or to hand back a card it made | [8.3](#83-search-and-read-the-original) | Released |
| Let an Agent record progress and decisions to resume later | [8.4](#84-resume-earlier-work-beta) | Beta |
| Hand a question to an Agent from Research Chat | [8.5](#85-hand-a-question-to-an-agent-from-research-chat) | Released |
| Use a Skill that teaches Agent tools to read papers with evidence | [8.6](#86-memo-research-skill) | Released |
| Connect your own script | [8.7](#87-write-your-own-scripts-developer-mode-and-api) | Released |

![Figure 26](figures/8-1-agents.jpg)

*Figure 26　Memorive in the middle, with your material on the left and your Agent tools on the right.*

The Agent and your material are on this computer. They communicate through a small program bundled with Memorive, which the Agent starts and stops. It uses no key and no network. Page links in an answer point to this computer (`127.0.0.1`) and do not open on another one. It works with the main window closed.

### 8.2 Connect

Go to **Settings** → **Agent Access** and select **Normal Mode** at the upper right. Click the magnifier **Find agents** at the upper right. Each Agent found on this computer gets a row. Turn on its switch to connect it. Memorive adds itself to the Agent's MCP servers and installs the memo-research Skill for it ([8.6](#86-memo-research-skill)). Reopen any running Agent so it sees Memorive's tools. Both command-line and desktop versions are found. For a desktop version, hovering over the dot also shows **(desktop app)**.

![Figure 27](figures/8-2-connect.jpg)

*Figure 27　Normal Mode: one row per Agent found. Turn on a switch to connect that Agent.*

How Memorive adds itself depends on the Agent:

| Agent | How |
|---|---|
| Codex | With its own `mcp add` command when the command line is here. With only the ChatGPT desktop app, Memorive writes the `config.toml` both of them read |
| Claude Code | With its own `mcp add` command, at user scope, so it works in any folder. Without the command line, with the copy that comes with the Claude desktop app |
| Claude Desktop | The chat and Cowork of the Claude desktop app. Memorive writes `claude_desktop_config.json`. Restart the app afterward. This row installs no Skill |
| Antigravity, GitHub Copilot, CodeBuddy | With its command when it is there, else in its MCP config file |
| Grok Build, OpenCode | In its MCP config file |
| DeepSeek Harness | Memorive writes `cordis.patch.yml` of its desktop and headless profiles |

Memorive backs up a config file before writing it, and writes or removes only the memorive entry. If Memorive cannot add itself to an Agent, the row has a copy button. Hover over it to see where to paste. If you paste into `.mcp.json` in a project folder, leave that file out when pushing the folder to GitHub. It contains a path on your computer.

For an Agent not listed, expand **Add another agent**, enter its name, and click **Add**. It is connected once added. Copy its configuration from its row into its own MCP configuration.

Turn the switch off to disconnect. The access is turned off, Memorive is removed from the Agent's MCP servers, and the Skill moves to the backups. If a switch does not finish, it returns to off, the row's dot turns red, and the line below the list says which step did not finish. Hovering over the red dot shows it too.

The dot shows what the Agent found the last time it started Memorive:

| Dot | Text | What to do |
|---|---|---|
| Yellow | Waiting: it takes effect once the agent is opened again | Reopen the Agent |
| Yellow | Connected: its projects hold no material yet | Add papers to a project ([6.1](#61-projects-and-materials)) |
| Green | Connected: it can read evidence | — |
| Red | Connected without permission to read | Change its permission (see below) |
| Red | Connected, but no evidence could be opened | Check that the storage location of the original is connected ([11.2](#112-where-your-data-lives)) |

An Agent can also connect itself. Tell it "Connect yourself to Memorive." It runs Memorive's connect command, which does what the switch does and gives the same permission. The command and each Agent's id are in the Agent guide shipped with the program, `integrations/developer/MEMORIVE_AGENT.md`.

**What it can do.** Each Agent has its own access entry, so the records show who wrote them. There are four permissions:

| Permission | What it can do | Calls a model |
|---|---|---|
| **Make cards** | Search and read the original. Import papers into a project. Submit jobs: make cards, ask an analysis, or ask a question in Research Chat | Yes, the models you configured. Cloud APIs charge by usage |
| **Read only** | Search, read the original, and see new project activity | No |
| **Carry on (beta)** | As Read only, and read and write the project's work memory ([8.4](#84-resume-earlier-work-beta)) | No |
| **Drafts** | As Read only, and submit knowledge drafts and hand back cards. They count only after you confirm them | No |

**A newly connected Agent gets Make cards.** It reads every project, including ones you create later. To let it only read, select **Advanced Configuration** at the upper right, open its row, choose **Read only** under **Permissions**, and save. To stop all Agents from submitting jobs, turn off **Allow automated job submissions** under **Automation** below. It is on by default. Entries from v2.01 keep the permission they had. To combine permissions, or to give only some projects, use Developer Mode ([8.7](#87-write-your-own-scripts-developer-mode-and-api)).

**What you write in Zotero.** Agents do not get your highlights, comments, and child notes by default, even when they read every project. To give them, open the row in **Advanced Configuration** and turn on **Zotero private notes**. The Agent can then read them by paper, and it can tell the words you marked from the comments you wrote. **Send to models** is a separate switch. Only with it on does Memorive include these notes when it calls a model for the Agent. A Zotero library connected later needs switching on again.

![Figure 28](figures/8-2-access.jpg)

*Figure 28　Advanced Configuration: open a row to choose its permission. **Automation** is folded below.*

### 8.3 Search and Read the Original

After connecting, ask the Agent directly:

> Use the material in Memorive to answer: How much lower were working memory scores in people who slept less? Give the page number.

It lists the projects, searches, and retrieves original excerpts. Before writing a number, it rereads the excerpt by ID. Each excerpt shows a title. Papers have page numbers and notes have line numbers. Page numbers in the answer are links. Click one on this computer and Memorive opens that passage of the original. If the window is closed, it opens by itself.

You can also say:

| Say to it | What it does |
|---|---|
| "Under what condition was the 5.71% in Table 3 measured?" | Finds the entry in the paper's Card, then checks the table, row, column, and condition in the original |
| "Are the numbers in this sentence right?", with a sentence | Looks up each number in the paper's tables and says whether it matches. If a condition in the sentence stands only in the caption of another table on the same page, it says the number belongs to another table. It compares numbers and words only. The meaning is yours to judge |
| "Why does this knowledge say so?" | Reads the reasons written at the time and your decisions ([7.2](#72-revise-retract-and-review)) |
| "From now on, give me five papers a time in this project" | Changes the project's paper search ([6.4](#64-retrieval-and-weights)). It shows you the values before and after and changes them once you agree. You can undo it. It needs the `preferences` permission from Developer Mode |
| "What did I note on this paper?" | Reads what you wrote in Zotero. Turn on **Zotero private notes** first ([8.2](#82-connect)) |

It words its answers in the style chosen in **Settings** → **User**. After you change the style, its next answer follows.

![Figure 29](figures/8-3-search.jpg)

*Figure 29　Claude Code looks up material in Memorive (fictional demonstration). It lists projects, searches, then rereads one excerpt.*

| Topic | What to know |
|---|---|
| Search terms | Use the language of the paper. Search matches words by default. If Chinese terms do not find an English paper, ask the Agent to translate them into English. |
| Results per search | 8 excerpts by default, up to 24. Each can run to about 1,800 characters. A set of 24 can exceed 40,000 characters. If it does not fit in Claude Code, Claude Code saves it to a file and reads that. Each search covers one project |
| Cards made by v2.x | Key numbers, conditions, and outlook lead back to the original entry by entry. The research question, main findings, conclusion, object of study, comparisons, and some of the methods have no stored quote. The Agent can read them but has to search for the original passage. After you make the Card again ([5.6](#56-errors-and-reprocessing)), every entry carries a quote, or the reason it has none. |
| What it can find | Papers added to the project, Card and Analysis files, attachments, Obsidian notes, and confirmed knowledge. |
| What it finds only if you allow it | Highlights, comments, and child notes in Zotero ([8.2](#82-connect)). |
| What it cannot find | Papers outside the project, unauthorized projects, Research Chat history and memory, the notes you write beside Card entries, conversations in Sessions, and temporary conversations. |

**Ask it to make a card.** With the **Make cards** permission, you can say "Make cards of the three PDFs in this folder." The papers must be in one of the project's connections ([9.2](#92-connect-and-install-the-plugins)). The Agent previews them, imports them, and submits them one by one. They use the models in **Workflow Model Mapping**, and **Current Tasks** shows their progress. If Memorive is closed, the jobs wait for it to open. If no model is set for cards, the Agent can ask whether to use the Codex you are signed in to on this computer. If you agree, it sets **Generate cards** (03) to `gpt-5.6-luna` of Codex, on your Codex subscription. If no review model was chosen, **Review cards** (04) is turned off until you choose one. **Messages** then has **An agent set the card model**, saying which model is used and whether 04 was turned off.

**Ask it to hand back a card it made.** After an Agent has read a paper, you can say "Hand your card back to Memorive." It needs the **Drafts** permission. Each entry must carry the paper's own words. Memorive looks for every quote in the original and adds the card to **Card versions** ([5.3](#53-check-against-the-original)) only when it finds them all. Otherwise it keeps the card as a lead and says which entries failed. This calls no model. A card taken in this way has not been checked and does not replace the current one. In the Library, open it under **Cards from Agents**, then click **Adopt as the current card**.

**What the model receives.** On Memorive's side, searching papers, looking up cards, and reading the original stay on this computer and call no model. **Make cards** uses models in two places. Jobs it submits use the model you set for each step. If the project uses vector search or semantic scoring with a cloud model, its general search sends the question to that service. An Agent puts what it reads into its own conversation, where its model processes it. For Codex that means OpenAI, and for Claude Code, Anthropic. If you switch providers, the selected provider receives it. This can include project names, titles, source text, your notes (those in Zotero only if you allow it), pages and line numbers, and local paths that contain your Windows username. Leave anything you want to keep from it out of your projects. To show it only some projects, change the entry's `projects` in Developer Mode.

### 8.4 Resume Earlier Work (Beta)

Claude Code gets partway through investigating an error. The next day, open Codex and say "Continue." It knows where work stopped, what might be wrong, and what to do next. The first Agent records this in Memorive and the next one reads it.

After connecting, open the Agent's row in **Advanced Configuration** under **Settings** → **Agent Access** and switch it to **Carry on (beta)** ([8.2](#82-connect)). This permission does not import papers or submit jobs. To give both, combine them in Developer Mode. Tell the Agent "Record this in Memorive" or "Continue yesterday's work." If two items match, it lists their names for you to choose.

![Figure 30](figures/8-4-work.jpg)

*Figure 30　Claude Code records progress on Monday. Codex resumes on Wednesday (fictional demonstration).*

A project contains work items, each with a name, status (active, paused, or done), and next step. Each work item contains records:

| Record | What it captures | Example |
|---|---|---|
| Progress | What was done and what happened | Changed the read order. The error persists. |
| Assessment | Its view, including a suspicion | The cache may still need clearing. |
| Decision | What you decided, with your original words | "Use the second approach." |
| Discussion | A proposal still open | Whether to switch libraries |
| Convention | How you want work done | "Show me before you merge." |
| Lesson | Something useful elsewhere | The API returns at most 32 items per call. |

Each record shows the Agent that wrote it, when it wrote it, and what it relied on, such as your words or a file. Ask the Agent to correct a mistake. The previous version is retained.

**Connect your own project folder.** A research project can connect to a folder on your computer, such as a code repository. Once connected, Memo writes two things to that folder.

- `.memorive/project.json` records the project ID and the locations of `STATE.md`, `conventions.md`, and `inbox.md`.
- A short English section between two markers in `AGENTS.md` tells the Agent to read `STATE.md` and `conventions.md` first. It lists the tools for resuming and recording work and says to use `inbox.md` when Memo is closed. If a `CLAUDE.md` exists in the folder or a parent folder (Claude Code then does not read `AGENTS.md`), Memo writes the same section to the folder's `CLAUDE.md` as well.

Go to **Settings** → **Research Chat**, select **Advanced Configuration** at the upper right, and find **Memory folder** under **Memory**. (In Normal Mode, **Manage memories** on the **Memory** row leads to the same place.) On the project's row, click **Project folders**, then **Choose a folder to connect**. After you choose a folder, Memo lists every file it will change and writes only when you click **Connect**. It leaves the text outside the markers intact, and after you click **Disconnect** the files are as they were. The section contains no local paths. Paths are only in `.memorive/project.json`, which its own `.gitignore` keeps out of Git. A public repository therefore gets only the instructions. Open Claude Code or Codex in the folder and it will read where to resume your work. After you move your data, Memo updates the links on its next start and carries over notes not yet filed from the old `inbox.md`.

Four things to know:

1. **Ask it to check conventions before merging, pushing, deleting, or publishing.** Say "Check the conventions in Memorive first." If you open a new window and immediately ask it to merge, it will not check on its own.
2. **Search old records in the language they were written in.** It matches words. A Chinese query will not find an English record.
3. **A record from one Agent can reach another Agent's model.** Records live on your computer and Research Chat does not use them. If Codex reads a record Claude Code wrote, it sends it to OpenAI.
4. **Keep passwords and keys out of records.** Memorive has no page to view, edit, or delete work records yet. The older version stays even if you ask an Agent to remove its contents.

**Help us test.** This feature is in beta. These four cases need the most testing.

| What to test | How to test |
|---|---|
| Continue with another Agent | Have one Agent record a piece of work. A day later, switch to another and say “Continue that work.” See whether it knows what was done and what comes next |
| Follow a convention | Record a convention such as “Show me before you merge.” Later, ask for related work and say “Check the conventions in Memorive first.” See whether the Agent follows it |
| Keep old topics out of unrelated work | Do something unrelated in the same project. See whether the Agent brings up old records anyway |
| Flag evidence changes correctly | Ask the Agent to record an assessment based on a passage in a project note. Edit the note in Obsidian or Zotero and see whether the Agent reports that the evidence changed when you resume. Delete the note and see whether it reports that the evidence is missing. Records based on untouched notes should have no flag. The next time the Agent records work, the project's `STATE.md` lists how many supporting sources changed or went missing under the unfinished work |

If a test goes wrong, use the [issue template](https://github.com/KuchinashiYume/Memorive/issues/new?template=memory-beta.yml) on GitHub. Tell the author what you did, what you expected, what happened, and which two Agents you used. The **Local report** field is optional. To fill it in, have the Agent call `memo_work_report` and paste its output as returned. It contains only counts of work items, records, and changed evidence, without names or text. Leave out API keys, passwords, and private content. If a record contains private information, describe it in your own words.

### 8.5 Hand a Question to an Agent from Research Chat

For a question that takes a lot of reading or computation, hand it off from Research Chat. In the conversation, click **Hand to an Agent** at the upper right. With one Agent connected, the question goes to it. With several, choose one from the menu. With none, the button is grayed out and its tip says **Connect an Agent first** ([8.2](#82-connect)).

- **Codex, Claude Code.** It works in the background. The answer and citations return to this conversation for review. Memorive does not save answers with mismatched citations.
- **Other Agents**, or when the Codex or Claude Code command is not on this computer. **Continue in desktop agent** appears below the conversation. Describe the question clearly and click the copy button **Copy prompt**. Memorive prepares a folder with the conversation, copies of the material, the research Skill, and `START_HERE.md`. It copies the prompt too. Paste and send it in that Agent. When it finishes, it returns the answer to this conversation. Click the folder button **Open handoff folder** to see the files. Preparing the folder sends nothing and calls no model. If **Zotero private notes** is off for that Agent ([8.2](#82-connect)), the folder leaves out what you wrote in Zotero.

![Figure 31](figures/8-5-handoff.jpg)

*Figure 31　A handoff to a desktop Agent. The question for further research is at the top. Expand **Handoff content** to see its prompt.*

The returned answer becomes a new version after you review and adopt it. Confirm separately if it should enter the knowledge base. The Agents you can hand to are the ones switched on in **Settings** → **Agent Access**.

### 8.6 memo-research Skill

The research Skill bundled with Memorive teaches Agents to read papers from evidence. Find the passages first, cite the original after each sentence, and check the answer before returning it. Leave gaps where the material supplies no evidence.

Memorive installs it when you turn on an Agent's switch in **Settings** → **Agent Access** ([8.2](#82-connect)), backing up the current copy before replacing it. Turning the switch off moves it to the backups. Research Chat also includes it in a handoff ([8.5](#85-hand-a-question-to-an-agent-from-research-chat)). It can be installed for Claude Code, Codex, Grok Build, Antigravity, GitHub Copilot, OpenCode, DeepSeek Harness, and CodeBuddy. It works without Python installed. Claude Desktop has no Skills folder of its own, so it does not get this copy.

### 8.7 Write Your Own Scripts: Developer Mode and API

**Edit settings as one document.** Switch to developer mode in **Settings** → **Agent Access**. Every access entry and the automation are in one JSON document. Memorive checks it before saving. An entry you take out is deleted on save. Developer mode of **Settings** → **Research Chat** has another document with the conversation settings, access entries, and automation. Neither contains keys.

![Figure 32](figures/8-7-developer.jpg)

*Figure 32　In developer mode, the entire settings page is one JSON document.*

**Combine permissions, or give only some projects.** In each entry, `projects` lists project ids, and `["*"]` means all of them. `scopes` lists permissions:

| In `scopes` | What it allows |
|---|---|
| `read`, `events` | Search and read the original. See new project activity |
| `work` | Read and write work memory |
| `draft` | Submit knowledge drafts and hand back cards |
| `import` | Import papers |
| `automation` with `model` | Submit jobs that use the models you configured |
| `preferences` | Change a project's paper search |
| `export`, `writeback` | Export results. Write back to notes |

**API.** Scripts can read and write research projects with the same permissions. They can list projects, search, read cards and originals, check a sentence, import, read events, submit knowledge drafts and cards, and submit jobs. This is API 1.9.0, and earlier methods still work. Each entry is granted on its own and can be disabled anytime. The program includes API documentation and Python and JavaScript examples. Choose **Settings** → **About & version** → **Developer interfaces** → **Open SDK folder**. Submitting jobs also needs **Allow automated job submissions** under **Automation** to be on. If no answer comes back from a submission, look it up with the same request id to see whether it arrived, with no need to submit it again.

## 9 Obsidian and Zotero

Zotero manages bibliography and originals. Obsidian manages your notes. Memorive manages outputs derived from the originals, checks, and knowledge you have confirmed. Read, write, and organize in Zotero and Obsidian. Process, check, and confirm in Memorive.

### 9.1 What Each App Does

| Task | App |
|---|---|
| Collect papers, manage bibliography (author, year, journal, DOI), and remove duplicates | Zotero |
| Classify and tag papers | Zotero |
| Read PDFs, highlight, and annotate | Zotero |
| Insert citations and format references when writing | Zotero |
| Sync, use multiple computers, and share group libraries | Zotero |
| Write, link, and organize notes | Obsidian |
| Turn PDFs into text with page numbers, cards, and analyses | Memorive |
| Check citations and numbers, and review logic | Memorive |
| Ask questions with citations and keep confirmed knowledge | Memorive |
| Let Agents search the material | Memorive |

Memorive also works without Zotero and Obsidian. Use the Library to list materials, see processing status, and open originals.

### 9.2 Connect and Install the Plugins

In **Settings** → **Research Chat** → **Where papers come from**, click Obsidian or Zotero. For an ordinary folder, click **Folder**. Choose one of the vaults or data folders detected on the right, or browse to one if it is not listed. Save. The connection belongs to the open research project. Then install the plugin.

- **Obsidian.** Click **Install into the vault**. In Obsidian, open **Settings** → **Community plugins** and enable Memorive Companion. It writes only three files in the vault's `.obsidian/plugins/memorive-companion` folder.
- **Zotero.** Click **Show the file to install**. In Zotero, go to **Tools** → **Plugins**, click the gear at the upper right, and choose **Install Plugin From File**.

![Figure 33](figures/9-1-connection.jpg)

*Figure 33　Connect an Obsidian vault, then install its plugin.*

**Process several papers at once.** Papers already imported through a connection can be carded together. Select **Advanced Configuration** at the upper right. Under **Sources**, in **Connections & sync**, open the connection and click **Process several papers**. Tick the papers and click **Preview the processing**. The preview runs nothing. It shows which papers can be processed and which company's model each step uses, which already have a card that will be kept, and what is missing for the others. Click **Process the papers ticked** to queue them, up to 200 at a time. If you change the workflow or its models after the preview, preview again.

The plugins find Memorive and its connection automatically. In the portable edition, set the path to `Memorive.exe` once in the plugin settings. The plugins store no keys and communicate only with the local copy of Memorive. Obsidian 1.5 or later and Zotero 10.0 are supported.

### 9.3 In Zotero

- **Zotero supplies the bibliography.** For a paper from Zotero, the Library builds a short name from its item: first author's last name, year, and short title, for example “Zhang2024 Sleep and Memory.” The details show the full title, authors, year, and DOI. Search by short name, author, or DOI in the Library. Edits in Zotero update the short name on the next sync. To choose your own name, click the pencil in the upper right of the details. Your name is kept. Clear it and save to resume automatic naming. The **Short name** row in **Basic Information** says where the name came from: **From the bibliography**, **From the file name**, or **Set by you**.
- **Use Zotero's categories and tags.** Memorive does not keep a separate set.
- **Annotate in Zotero.** Annotations and child notes for a paper added to the project come in with it. Search in Research Chat and the plugins labels them “Annotation” or “Note.” Whether an Agent may read them is a separate setting ([8.2](#82-connect)).
- **Read PDFs in the Zotero reader.** Open a citation in an answer to jump to that page in Zotero. To check the source, compare with the original in Memorive ([5.3](#53-check-against-the-original)).
- **Leave PDFs in Zotero.** After it turns a PDF from Zotero or Obsidian into cards and analyses, Memorive keeps no second copy. The file in Zotero or Obsidian is the original. Memorive records its location, fingerprint, and size, and keeps the text, cards, and analyses as before. The Library and Inbox preview flag changes to the original.
  - **Original missing.** The file is gone. You can read only the version of the text saved in Memorive. If a Zotero attachment was renamed or moved, Memorive can find it by item. It may show as missing until the plugin syncs. A PDF renamed or moved in Obsidian counts as missing.
  - **Source changed.** The original differs from the version that was processed and needs review. To use the new version, reprocess it yourself. For a Zotero attachment, click the reprocess icon next to **Source changed** in the Library. The new Zotero file is processed as a separate paper. The old paper and cards are kept. You can see progress in the Inbox. If Zotero has not synced the new version, the icon prompts you to sync in Zotero first.

  Memorive still keeps a copy of a file dragged directly into the Inbox.
- **Write back to a child note.** Save an answer to the paper's child note. A line reads “Memorive keeps the text above up to date; below is yours.” Memorive replaces only the section above it. If you edited that section, it saves a separate copy and preserves your edits. Notes written by the plugin carry the `Memorive` tag and are not read back in as material.

If linked attachments are stored elsewhere, add that folder to the connection. Group libraries also work.

### 9.4 In Obsidian

- **Your notes stay yours.** Memorive creates its own notes for answers and processing results. When you add a whole folder, it skips the folder holding saved answers. It adds content to an open note only when you choose **Write into a note** or **Insert quotation**. The content goes at the cursor.
- **Memorive's notes include properties.** The fields at the top of the file start with `memo_`.

| Property | Meaning |
|---|---|
| `memo_kind` | An answer (answer) or a paper's processing results (paper) |
| `memo_status` | Answer citations can be unreviewed (unchecked), verified (checked), or flagged for review (needs_review). A paper's original can be current (active), changed (changed), or missing (unavailable) |
| `memo_version` | Version |
| `memo_basis` | Notes or files used as evidence |
| `memo_basis_changed` | Whether the material behind an answer changed later (for paper notes, see `memo_status`) |
| `memo_written` and `memo_reviewed` | Date written and date checked |
| `memo_id` | ID in Memorive |

Properties you added stay intact. In Bases, list answers whose `memo_status` is needs_review or whose `memo_basis_changed` is true. For papers, filter for `memo_status` equal to changed. Answers inserted into your own note do not get these properties.

- **Citations jump back to notes.** When an answer cites one of your notes, open the citation to go to that passage in Obsidian.
- **Changes carry over.** An added note is read again automatically after editing, renaming, or moving it. Removing it from the project leaves the original file alone.
- **Memory folder.** Click **Memory folder** at the top of the panel (or “Open this project's memory folder” in the command palette). It opens the project folder in Memorive, with confirmed knowledge, background memories, Research Chat conversations and answers, and project work memory. To read it in Obsidian, use “Open another vault” → “Open folder as vault” and open it as a separate vault. The knowledge files are Markdown with properties, which you can list in Bases. Keep three things in mind.
  1. Memorive writes the files. You can read and search them. Change a knowledge item's status or forget a memory in Memorive. A later write may replace manual edits. You can edit your own `conventions.md` directly.
  2. Do not delete, rename, or move these files in Obsidian, even into a subfolder. On its next start, Memorive will treat the record as deleted.
  3. Forgetting something in Memorive does not remove traces in Obsidian. `.obsidian/workspace.json` records recently opened files, and sync or Git can keep copies. Keep this folder out of sync and out of Git.

  These are Memorive's own records and cannot be added back to a project as material.

### 9.5 What the Plugin Panel Can Do

In Obsidian, click the book icon on the left. In Zotero, use the Memo section in the right pane. It is also available in the PDF reader.

| What to do | How to do it | Cost |
|---|---|---|
| Add to a project | Click **Add to the project** in the panel or right-click and choose **Add to the Memo project**. Multiple Zotero items or a whole collection, or more than 100 files added at once in Obsidian, go to Memorive for review and confirmation | None |
| Search | Type and press Enter. Each excerpt shows whether it comes from a paper, your note, or an annotation. Click its title to jump to the source | None. Search runs locally |
| Ask about this paper or the project | Use **Ask** or Ctrl+Enter while Memorive is open | Uses your configured chat model |
| Make cards and analyses | Click **Make a card and an analysis** on an added PDF. View the results in the panel when processing finishes | Uses the workflow models |
| Save the answer as a note | **Write into a note**, or **Save as a child note** in Zotero | None |
| Check the numbers in an answer | Select a sentence of the answer and click **Check the numbers**. It shows the table, row, column, and page of each number and whether it matches the sentence. Click to read the original | Free. Runs on this computer |
| Submit a knowledge draft | Select a sentence and click **Submit as a knowledge draft**. Only the sources that sentence cites go with it. If nothing is selected or its sources are unclear, tick them yourself. The draft has **Back to the answer** | Free |
| Hand off to an Agent | Click **Hand to agent** for a long task | Uses a connected Agent |

![Figure 34](figures/9-2-panel.jpg)

*Figure 34　Left: search in Zotero returns excerpts from papers, annotations, and notes. Right: ask in Obsidian and use **Write into a note** to save the answer.*

Obsidian imports `.md`, `.txt`, and `.pdf` files. Zotero imports PDF attachments, annotations, notes, and bibliography. Each file can be up to 24 MB. New files in a folder are not added automatically.

Select text and use **Find in the Memo project** or **Ask about this**. In Obsidian these are in the editor's right-click menu. In Zotero they appear in the reader's pop-up after selection. External images in answers appear only as links.

### 9.6 What Stays in Memorive

Use the Memorive window to check citations one by one ([6.3](#63-open-citations-and-check-claims)), compare cards and analyses with the original ([5.3](#53-check-against-the-original)), run numeric checks and logic review ([5.4](#54-numeric-checks-and-logic-review)), confirm, revise, or retract knowledge ([7.1](#71-save-as-knowledge), [7.2](#72-revise-retract-and-review)), watch processing or start again from a failed step ([5.6](#56-errors-and-reprocessing)), choose a model for each step ([10.3](#103-assign-a-model-to-each-step)), or grant Agent access ([8.2](#82-connect)).

Only you can click **Save to knowledge** in the window. Agents can look up material and record work. They cannot click this button, so every entry in the knowledge base has your confirmation.

## 10 Models

### 10.1 Three Ways to Connect Models

![Figure 35](figures/10-1-routes.jpg)

*Figure 35　Three ways to connect models.*

**API.** Go to **Settings** → **Model Services & API** and click **Add**. Enter the provider, key, API format, and address, then click **Secure Save**. You can choose a model after saving. On the service card, click **Read models**, search the list, and click a model to save the choice. You can also type the model ID given by your provider.

- For official endpoints, select **Official endpoint (automatic)**. You can leave the address blank. For another provider, select a compatible format and enter the HTTPS address it supplies.
- When entering a model ID, copy it exactly from the provider. For your own service, use a provider name you recognize.
- Under **Thinking**, choose **Follow the model** to use the provider's default. Models that allow toggling show **Thinking on** and **Thinking off**. The provider's reasoning strengths are listed when available.
- **Advanced Configuration** exposes more options. Leave **Reasoning strength** blank to follow the model, or enter on, off, an effort value, or a number as the thinking budget. Leave **Maximum output** blank for the default. Under **Authentication**, choose **By interface format**, Bearer, or x-api-key. **Preview request** shows the destination, headers, and body without sending anything. Both modes edit the same setting, so changes in one appear in the other.
- In **Developer Mode**, you can write a request template for a connection. Under the editor, use **Insert credential reference** to insert a reference to the saved key. **Preview the request at the cursor** shows what the entry at the cursor would send. A service card using a template shows **Developer template in use**. Click **Use the built-in configuration** to go back to the built-in setup.
- The key goes into Windows Credential Manager. It stays out of the settings file.

**API relays.** Add a relay as a regular API service. Select **OpenAI compatible / Proxy** as the format, or the Anthropic or Gemini format if the relay uses it. Enter its HTTPS address in **API endpoint**, such as `https://…/v1`. Copy the model ID from its model list. The relay must meet three conditions:

| Requirement | If it fails |
|---|---|
| The model list contains the model ID you entered. | Validation fails and shows **Model ID unavailable**. |
| The model name in the answer matches the one you entered. | The request returns `STRUCTURED_CHAT_RETURNED_MODEL_MISMATCH`. |
| The response includes usage (token counts). | The request returns `STRUCTURED_CHAT_TOKEN_EVIDENCE_MISSING`. |

The content you send reaches the relay first. See the relay's bill for costs. Some relays keep the name and substitute a cheaper model.

**Command-line tools.** Use your existing subscriptions for tools such as Codex and Claude Code. See [10.2](#102-command-line-tools-and-subscriptions).

**Local models.** Start Ollama, LM Studio, vLLM, or similar software. Go to **Settings** → **Local model** and click **Discover models**. If none appear, enter the address manually. Only `127.0.0.1` and `::1` are accepted. Local models have no API fees and use your GPU memory and time.

Saving, appearing in the list, and passing validation are separate. To validate an API, Memorive fetches the model list once and checks that your model is in it. It makes no model call. CLI validation sends a question. For 401 or 403, check the key and permissions. For 404, check the address and model ID. For a timeout, check **Settings** → **Network & Proxy**.

### 10.2 Command-Line Tools and Subscriptions

**What a command line is.** You use a command line by typing a line in a window and pressing Enter. The computer carries out the command and prints the result in the window. Windows includes PowerShell. Press the Win key, type PowerShell, and press Enter to open it.

![Figure 36](figures/10-2-parts.jpg)

*Figure 36　A command line has several parts.*

One way to use Claude Code and Codex is to type commands here. After installation, enter `claude` and follow the browser sign-in prompts. For Codex, use `codex`. Sign in with the subscribed account, such as Claude Pro or Max, or ChatGPT Plus or Pro. Here is what you see after installing and signing in:

![Figure 37](figures/10-2-terminal.jpg)

*Figure 37　Claude Code in PowerShell (fictional demonstration). The first line checks the version. The second asks one question and exits.*

**What it does in Memorive.** You can **use your subscription**. An API bills by usage and requires a key. A CLI tool uses the subscription you already pay for, with no key or separate bill. Processing papers means reading long texts, so this can save money if you subscribe. Install and sign in once. Memorive then runs it in the background and you select it like any other model.

**Connect a tool:**

1. Install the tool using its official instructions. Memorive recognizes Codex CLI, Claude Code, Gemini CLI, Qwen Code, Kimi Code, CodeBuddy Code, and GitHub Copilot CLI.
2. Open PowerShell. Enter the tool's name (`claude`, `codex`) and sign in once. Ask a question and check that it answers.
3. Go to **Settings** → **CLI Access**. Open the tool's **Details** and turn on **Enable**. Click **Add a model**, enter a name you recognize and the exact model ID shown in the tool, and click **Save and verify**.
4. When the status shows **Enabled · Available**, you can select it in workflows ([10.3](#103-assign-a-model-to-each-step)), Research Chat, and reviews.

![Figure 38](figures/10-2-cli.jpg)

*Figure 38　Codex and Claude Code are connected, with a model added to each.*

A few things to know:

- Subscriptions have usage limits. If you hit a limit, wait until it resets or select another model for the step.
- The tool handles its own installation, sign-in, and upgrades. If it stops working after an upgrade, validate it again in **Details**.
- For a tool without built-in support, click **Add custom CLI** and specify the command, arguments, how to pass input, and how to read output.

### 10.3 Assign a Model to Each Step

**Settings** → **Workflow Model Mapping** lists every step. Click a step to select its model, fallback model, and retry count on the right. You can turn optional steps on or off there. At the top, switch to the workflow for daily, weekly, or monthly reports. The model for conversation refinement is under **Conversation Refinement** ([5.5](#55-conversation-refinement)). See [2.3](#23-three-model-setups) for three ready-made setups. Changes apply to tasks that start later.

![Figure 39](figures/10-3-flow.jpg)

*Figure 39　Each step uses its own model. Mix the three connection methods.*

A few tips:

- For Card generation (03), pick a model that copies accurately. For Analysis (07), pick a model that fits long inputs. For checks (04 and 08), pick models from different providers.
- 02 needs the vector component ([2.2](#22-two-types-of-models)). Turning off 02 keeps its binding and existing vectors. Research follows 02 by default. In research weights you can turn embeddings off or select a separate model. Check global and project choices to turn them off everywhere.
- Turning off both checks costs less and removes a layer of review.
- Turn off analysis (07) to make Cards only. No analysis model is needed, and 06 and 08 are skipped with it ([5.1](#51-processing-steps)). A model that is not set up does not hold back processing as long as this run does not use it.

### 10.4 Test Model Connection

To check that a step's model works now, click the step in **Settings** → **Workflow Model Mapping**, then click **Test model connection** on the right. Memorive tries the connection the way its service is normally verified, the same for APIs, command-line tools, and local models. It asks no questions and uses none of your material.

Memorive no longer shows costs or tokens. See your provider's bill for what you spent.

## 11 Everyday Use

### 11.1 Appearance, Desktop Assistant, and Notifications

![Figure 40](figures/11-1-looks.jpg)

*Figure 40　Appearance and accessibility.*

| What to change | Where | What to know |
|---|---|---|
| Interface language and font size | **Appearance & Accessibility** | Changing the language affects the interface, messages, and newly generated content. Existing answers and reports stay as they are. Papers always keep their original language. |
| Expression packs | **Appearance & Accessibility** | Provide expressions for the empty page of Research Chat, loading animations, and the desktop assistant. You can switch packs, remove them, or install your own from a folder containing `pack.json` and images. See **How to make a pack**. To hide them, turn on **Hide all expressions**. |
| Desktop assistant (desktop pet) | **Application Behavior** | A small face on the desktop moves when a task starts, finishes, or fails. It lets you know there is a message. Right-click to open Memorive, your three shortcuts, or Settings, or to hide it temporarily. |
| Notifications | **Notifications** | Task completion, errors, approval requests, weekly reports, sounds, and quiet hours. **Hide file and task names** applies to Windows notifications and desktop assistant bubbles. |
| Close the window or start with Windows | **Application Behavior** | Choose whether closing exits or minimizes to the tray, and whether tasks continue in the background. Memorive opens on the last page, with panels open or closed as you left them. |

### 11.2 Where Your Data Lives

The program and data are in separate folders. Data includes settings, conversations, tasks, embeddings, research text, and paper files in Memorive's built-in storage location.

**Your data is stored as files.** Projects, conversations and answers, knowledge, work memory, and imported conversations are ordinary files in the data folder. Open them in a text editor. `projects/` has one folder per project, and `library/sessions/` has one per imported conversation. The database indexes those files and can be rebuilt from them. The data folder's `README.md` explains the folders and which files you can edit. `AGENTS.md` is for Agents and is written in English. Memo rewrites its copies at startup. The README follows the interface language. Memo leaves any same-named files you placed there untouched. Use Memorive to edit or delete records. The only files you can edit by hand are `conventions.md` and `inbox.md` in a project folder (see [8.4](#84-resume-earlier-work-beta)).

**Storage locations.** If papers outgrow one drive, put paper files on another drive. Settings, conversations, research text, and embeddings stay in the built-in location. Open **Settings** → **Documents & External Viewing** → **Storage locations**:

![Figure 41](figures/11-2-storage.jpg)

*Figure 41　Two storage locations, one on an external drive.*

- Click **Add storage location** and choose a folder. If it is nonempty, Memorive creates `Memorive-Library`.
- Choose **Make default for new imports** to store future imports there. To move existing papers, select them in the Library and click **Move to**. Memorive copies and verifies each file. It removes the old file after confirming the copy matches.
- **Remove from the list; files stay** takes the location out of the list and leaves its files in place. Add the same folder again to reconnect it.
- If a drive is disconnected, the Library shows **Not connected**. Research Chat can still search and cite material there. It cannot open the files. If the drive letter changed, click **Point to its new place**.
- A paper's original takes space only once on a drive. The copy in the Inbox, the one used for processing, and the one among the outputs are the same read-only file. If you annotate it in a reader, save a separate copy. To remove duplicates left by an older version, click **Merge duplicate originals** at the upper right of **Storage locations**, then click again to start. Files open in another program or on a drive without support are left alone. You can try again later.

**Change the data location.** To move the entire data folder, click **Change its place** on the built-in row. Choose a folder, check it, and start the move. Other features pause during the move. You can cancel. Memorive reopens after the move finishes.

- Memorive keeps the original data and adds a date to its name. After you verify the move, click **Delete the old data** yourself.
- If power fails or you close the app midway, the next launch reports an unfinished move. You can continue, choose another folder, or delete the incomplete copy.
- If an Agent is connected, a research task is running, or you have unsaved changes, Memorive asks you to resolve that first.

**Back up your data.** Memorive has no separate backup feature. Exit Memorive. Copy the whole data folder and each added storage location. Find the data folder on the built-in row under **Storage locations**. To restore it, exit Memorive and put the backup in its original place. Always exit before copying. Some files cannot be copied while it is open, and the restored data may fail to open.

On the first start after upgrading from an older version, Memo backs up the entire old research database to `workspace\research_workspace\research_workspace_v1.before-files.sqlite3` before exporting records to files. When a damaged database is rebuilt, the old file stays beside it under `research_workspace_v1.damaged-<n>.sqlite3`. If you tell Memo to forget a memory or conversation, it also clears the same record's original text from these retained databases. A copy too damaged to open and clean is reported in the runtime log on each startup. You can delete that file yourself.

**Move to another computer.**

1. Exit Memorive on the old computer. Copy the data folder and all added storage locations to a drive on the new computer.
2. Run the installer on the new computer. In step 3, expand **Advanced: separate folders for the program and user data**. Choose the copied data folder in **User data location**.
3. Open Memorive. Papers, conversations, knowledge, and settings are there. Enter API keys again, sign in to CLI tools again, reinstall local models, and reconnect Agent tools, the browser extension, and the Obsidian and Zotero plugins.
4. If a storage drive letter changed, click **Point to its new place** under **Storage locations**.

To take only the settings, use **User Configuration** in **Settings** → **Privacy, Logs & Storage** to export them. Import them on the new computer. Keys are excluded. Enter them again after import.

### 11.3 Privacy: What Is Sent and to Whom

| Action | What leaves the computer | Recipient |
|---|---|---|
| Process a paper | The text needed for each step and images of scanned pages | The model for the step |
| Use Research Chat | Question, earlier conversation, and retrieved excerpts | The chat model |
| Generate search terms | Question, earlier questions, and source language | The model generating the terms |
| Vector search | Question when both 02 and chat use cloud services. Relevant text when a separate cloud service computes embeddings. | Selected embedding service |
| Look up additional bibliographic data in the app | The paper DOI | Public bibliography services such as Crossref |
| Run logic review | The full paper or sections | The model you selected for it |
| Refine a conversation | Conversation content with keys and email addresses masked first | The refinement model |
| Generate reports | Compiled material | The selected model |
| Update checks | Only fetch public version information | GitHub |
| Search in a plugin | Nothing | — |
| Agent searches or resumes work | Originals, notes, work records it reads, and local file locations | The model used by that Agent |
| Jobs an Agent submits | The same as when you process papers or ask questions yourself | The model of that step |
| Ask another model to check an answer | Sentences from the answer and the excerpts they cite | The chat model selected at that time |

For a local model, the corresponding row stays on this computer. With a relay, the outgoing data reaches the relay first. Keys are in Windows Credential Manager. You can keep logs for 7, 30, or 90 days, export a diagnostic package, and clear the cache.

Before sharing screenshots, logs, or a diagnostic package, check for private content and keys.

### 11.4 Update and Uninstall

**Update.** Open **Settings** → **About & version** → **Software updates**. **Check for updates automatically** checks only for a new official release. It does not download or install it automatically.

1. If a version is available, click **Review download**, then **Download update**. If a full installer is needed, Memorive asks first. Click **Download full package**.
2. When you see **Download verified. Open the assistant, then exit this instance normally.**, click **Update after exit** and exit Memorive normally. The update assistant installs it. Reopen Memorive to see **Update complete.**
3. If installation fails, click **Open recovery assistant** to roll back to the previous version. **Diagnostic details** shows which step stopped.

You can also run a new installer directly. It uses the existing locations and updates only the program. **You can upgrade without uninstalling first.**

**If you use vector search and are upgrading from v2.01, read this first.** The v3.00 installer no longer includes the vector component. Download and install it after the upgrade ([2.2](#22-two-types-of-models)). Until then, newly processed papers are searched by text. Vectors already computed and the models you chose are kept.

Upgrades from v2.00 or v2.01 keep analysis (07) on, and processing works as before. For Cards only, turn off 07 in **Workflow Model Mapping** ([5.1](#51-processing-steps)).

At the first start, Cards made earlier are registered as versions ([5.3](#53-check-against-the-original)). This calls no model and leaves the originals and processed files as they are.

**From v1.03 and other earlier versions.** These upgrades have not been tested. We recommend installing the new version afresh. Before upgrading, back up as described in [11.2](#112-where-your-data-lives) under **Back up your data**.

Every update keeps a pre-update copy of the data in the data folder with `update-before` in its name, and a backup in the program folder. Each takes as much space as the data. Memorive does not clear them automatically.

**Move the program.** Uninstall first, then use the installer to install at the new location. Choose the original data folder for user data.

**Uninstall.** Find Memorive in Windows **Settings** → **Apps** and uninstall it. The uninstaller removes only the program and keeps your data. It lists the retained locations. Click a folder icon to open one. A few dozen small files totaling less than 1 MB remain in the program folder so a reinstall to the same folder can recognize it. If you do not plan to reinstall there, you can delete that folder yourself. To discard the data as well, delete the data folders yourself after uninstalling.

![Figure 42](figures/11-4-uninstall.jpg)

*Figure 42　First page of the uninstaller. All three data locations are retained.*

When reinstalling, choose the original data folder to pick up where you left off, even with a different version. If the data is damaged, Memorive explains why it cannot open it. It does not silently substitute an empty data folder.

## 12 Common Problems and Limitations

| Problem | What to do |
|---|---|
| A task is stuck on a step | Check the step's error in **Current Tasks**. If the service is unreachable, Memorive retries up to the configured count. If you need to decide, it shows **Awaiting Approval**. |
| A question has no answer yet | Check **Current Tasks**. It may be queued while papers are processing ([6.2](#62-ask-a-question)). It runs after they finish. |
| Processing finished and the answer says there is no material | See [6.5](#65-when-no-material-is-found). The paper is probably outside the project. |
| A citation will not open | **The source changed** means the source file changed or moved. Read it again as described in [Appendix B](#appendix-bmessages-and-errors), then ask again. If the paper is on another drive, check the connection |
| A scanned PDF has no text | Document processing (01) needs a model that reads images. Reprocess an existing paper from 01. Memorive cannot process password-protected PDFs. |
| Some characters in a formula appear as � | The font does not identify the characters. Memorive leaves unknown characters as shown. Check the original PDF. |
| A plugin shows a gray dot | Memorive is closed. Search works with the gray dot. To ask questions, open Memorive. |
| A web conversation is missing | Click **Test read** to see how many messages it can read. Scroll more slowly and record again. |

**Current limitations.** Windows only. The installer is unsigned. There is no scheduled backup. The browser extension records only visible content. Recognition, answers, and citations can be wrong. Check important numbers in the source.

**Report a problem.** Go to [GitHub Issues](https://github.com/KuchinashiYume/Memorive/issues). Include the version (**Settings** → **About & version**), the steps you took, what you saw, what you expected, and the model you used. Exact on-screen text or a screenshot is fine. A report that says only "A feature does not work well" does not show where it went wrong. For example:

| Hard to investigate | Possible to investigate |
|---|---|
| Search missed a passage | My project has two papers. I asked how much lower the scores were for people who slept less. The answer said it could not find the information. The sentence is on page 4 of CleanMD, but none of the passages in **Context used** came from that page. |

Remove keys, account details, and private content before sending. For security issues and other matters that should stay private, email [kuchinashiyume01@Gmail.com](mailto:kuchinashiyume01@Gmail.com).

**Make a change yourself.** Contributions are welcome. The code is on [GitHub](https://github.com/KuchinashiYume/Memorive). Memorive's own code uses the MIT license as of v2.00. The [development guide](https://github.com/KuchinashiYume/Memorive/blob/main/memorive_desktop/DEVELOPING.md) (English) shows where each part lives and which tests to run. You can open a Pull Request with the issue you fixed and how you tested it.

## Appendix A　Settings Reference

| Category | What it controls | In this guide |
|---|---|---|
| **User** | Name, avatar, and answer style (**Professional**, **Candid**, **Efficient**, **Exploratory**) | |
| **Model Services & API** | API models | [10.1](#101-three-ways-to-connect-models) |
| **Agent Access** | Which Agents are connected, what each can do, whether it may read Zotero private notes, automation | [Section 8](#8-use-memorive-with-an-agent) |
| **CLI Access** | Command-line tools | [10.2](#102-command-line-tools-and-subscriptions) |
| **Local model** | Models on this computer | [10.1](#101-three-ways-to-connect-models) |
| **Workflow Model Mapping** | Model for each step, whether to analyze, which numbers to check automatically, and the connection test | [5.1](#51-processing-steps), [5.4](#54-numeric-checks-and-logic-review), [10.3](#103-assign-a-model-to-each-step), [10.4](#104-test-model-connection) |
| **Research Chat** | Answering model, amount of material to use, current values of Paper search, Where papers come from, memory | [6.2](#62-ask-a-question), [7.3](#73-memory), [9.2](#92-connect-and-install-the-plugins) |
| **Retrieval & Weights** | Advanced Configuration only: four presets, individual weights, custom rules, a project's paper search | [6.4](#64-retrieval-and-weights) |
| **Conversation Refinement** | Refinement model, web recording | [4.3](#43-web-conversations), [5.5](#55-conversation-refinement) |
| Documents & External Viewing | Storage locations, Change its place, default folder to open | [11.2](#112-where-your-data-lives) |
| **Notifications** | Report times, notifications, quiet hours | [7.4](#74-reports), [11.1](#111-appearance-desktop-assistant-and-notifications) |
| **Application Behavior** | Desktop assistant, closing the window, startup | [11.1](#111-appearance-desktop-assistant-and-notifications) |
| **Network & Proxy** | Proxy, network check, timeouts | [10.1](#101-three-ways-to-connect-models) |
| **Privacy, Logs & Storage** | Logs, cache, settings export, diagnostic package | [11.3](#113-privacy-what-is-sent-and-to-whom) |
| **Appearance & Accessibility** | Language, fonts, expression packs, shortcuts | [11.1](#111-appearance-desktop-assistant-and-notifications) |
| **About & version** | Version, updates, documentation, API | [11.4](#114-update-and-uninstall) |

## Appendix B　Messages and Errors

| Message | What to do |
|---|---|
| **Resolve the file issue in Materials before sending.** | Go to the materials panel on the right and retry or remove that attachment. |
| **Choose a model that can read images, then retry.** | Switch to a model that can read images. |
| **The file is over 64 MB; split it first** | Split the file or process it from the Inbox. |
| **The file is encrypted; unlock it first** | Remove the password, then add it. |
| **No model is available to make the card. Choose one, then select Add to library again** | In **Workflow Model Mapping**, set up models for the steps you use ([10.3](#103-assign-a-model-to-each-step)). |
| **This format cannot be added to the library** | The attachment is for Research Chat only. For a card, use a format the Inbox accepts ([Appendix C](#appendix-cformats-and-limits)). |
| **The attachment file changed since it was added. Add it again, then add it to the library** | Remove the attachment, add it to the conversation again, then select **Add to library**. |
| **Add another paper before comparing.** | Add one more paper so there are at least two different papers. |
| **Add materials or ask about the whole project** | Turn on **Search project materials automatically**. |
| **Source changed; open Materials to read it again, then ask again** | A file in the project folder changed. Open the materials panel on the right, which looks over the folder again, and ask again. |
| **The source changed. Under Settings → Research Chat, Advanced Configuration, open Sources and click Check source updates, then ask again** | Material from Obsidian, Zotero, or a connected folder changed. Follow the steps and ask again. |
| **The source changed; read it again, then ask again: those in the project folder are read again when Materials opens; for those connected from Obsidian, Zotero or a folder, open Sources under Settings → Research Chat, Advanced Configuration, and click Check source updates** | A source changed when you asked a question, checked an answer, or opened a citation from a plugin or an Agent's link. Follow the part that fits the source. |
| **Citation is outdated; ask again** | The passage is gone, or the material was removed from the project. Ask again. |
| **The current source differs from the cited version.** | The citation points to an earlier version. Ask or search again. |
| **Vector component missing or incompatible.** | Install the component of the same version and restart ([2.2](#22-two-types-of-models)). |
| **The processing settings changed: preview again** | The workflow or its models changed after the preview. Click **Preview the processing** again ([9.2](#92-connect-and-install-the-plugins)). |
| **The last request has an unknown outcome; retrying calls the model again** | Check with the provider whether the last request was counted, then decide whether to tick the box and retry. |
| **Reading was interrupted. Retry this file.** | Click Retry. |
| **Move Memo to a shorter path and retry** | Move the data folder to a shorter path. |
| **Selected model is unavailable; check its settings** | Validate the model again in Settings. |
| **Model ID unavailable** | The provider's model list does not include the ID you entered. Use an ID from the list ([10.1](#101-three-ways-to-connect-models)). |
| Connected, but this catalog does not list this model. | Click **Read models** and choose again ([10.1](#101-three-ways-to-connect-models)) |
| This interface does not offer this model at present. | The provider does not offer this model at this endpoint. Choose another model or endpoint ([10.1](#101-three-ways-to-connect-models)) |
| `STRUCTURED_CHAT_RETURNED_MODEL_MISMATCH` | The response reports a different model name. This often happens with a relay. Use the name reported or switch services ([10.1](#101-three-ways-to-connect-models)). |
| `STRUCTURED_CHAT_TOKEN_EVIDENCE_MISSING` | The response lacks usage. This often happens with a relay. Switch services ([10.1](#101-three-ways-to-connect-models)). |
| **Another task is processing this paper; see Current Tasks.** | Wait for it to finish or check **Current Tasks**. |
| **Storage location not connected** | Connect the drive or point to the new location. |
| **The data folder was not found** | The data drive is disconnected or locked. Connect or unlock it before reopening. The data is unaffected. |
| **Save or revert your unsaved changes first** | Save Settings and any answer you are editing before moving the data. |

Messages an Agent may show:

| Message | Meaning | What to do |
|---|---|---|
| `CLIENT_DISABLED_OR_UNKNOWN` | Access was disabled or deleted, or the ID is incorrect. | Turn on its switch in **Settings** → **Agent Access**, or connect again. |
| `CLIENT_PROJECT_DENIED` | The Agent lacks access to this project. | Add the project to the entry's `projects` in Developer Mode. |
| `PROJECT_NOT_FOUND` | The Agent gave the project's name instead of its ID. | Ask the Agent to list its projects again and pass the ID. |
| `CLIENT_SCOPE_DENIED` | It lacks this permission. | If needed, choose another level in Advanced Configuration. |
| `AUTOMATION_DISABLED` | **Allow automated job submissions** is off | If you want the Agent to submit jobs, turn it on under **Automation** in Advanced Configuration |
| `CLIENT_GRANT_CHANGED` | Its permission changed after the job was submitted | Ask it to submit again |
| `CARD_VERSION_UNAVAILABLE` | The Card version the project uses cannot be read now | Check that its storage location is connected |
| `PRIVATE_NOTES_REVOKED` | **Zotero private notes** was turned off | Turn it on again if needed ([8.2](#82-connect)) |
| `EVIDENCE_STALE` | The original changed. | Ask the Agent to search again. |
| `EVIDENCE_NOT_FOUND`, `EVIDENCE_INACTIVE` | The excerpt is gone or the material was removed. | Ask the Agent to search again. |
| `MEMO_WORKSPACE_NOT_INITIALIZED` | The location in the configuration has no data. | Open Research Chat in Memorive once, then turn the switch off and on. If you pasted a configuration, copy a fresh one. |

## Appendix C　Formats and Limits

| Item | Limit |
|---|---|
| Inbox formats | PDF, .docx, .pptx, .xlsx, PNG, JPG, TIFF, TXT, Markdown, JSON. Drag up to 32 at once. |
| Research Chat attachments | PDF, .docx, Markdown, TXT, JSON, PNG, JPG, WebP. 64 MB per file, 32 per conversation. |
| Material per question | 40,000 characters, 24,000 with a local model |
| Files added by a plugin | 24 MB each |
| Process several papers | 200 papers |
| One paper search | 1 to 24 papers, 1 to 5 excerpts each. Default 8 papers, 2 excerpts each |
| Data analysis | 4 MB of text, 20,000 numeric values, 200 rules |
| Web recording | Up to 10 minutes per recording |
| Retries per step | 0 to 10, default 2 |

## Appendix D　Keyboard Shortcuts

| Keys | What they do |
|---|---|
| Ctrl+B | Collapse or expand the left navigation |
| Ctrl+Alt+B | Show or hide the right panel |
| Ctrl+J | Open or close the bottom panel (empty for now) |
| Ctrl+K | Find a paper or an earlier answer in Research Chat |
| Ctrl+S | Save in Settings |
| Ctrl+Enter | Save an edited answer or a note on a Card entry. Ask in a plugin |

## Appendix E　Glossary

| Term | Meaning |
|---|---|
| Card | Key points from one paper, each linked to the original |
| Analysis | An interpretation based on the Card and the original |
| Card version | Each time a paper gets a Card, a version is added. One of them is current ([5.3](#53-check-against-the-original)). |
| Note | What you decided about a Card entry and why, written beside it ([5.3](#53-check-against-the-original)). |
| Excerpt | A short piece of material with a page or line number. A citation points to it. |
| Embedding | A list of numbers computed from text. Similar meanings produce similar lists for finding material. Needs the vector component ([2.2](#22-two-types-of-models)). |
| Knowledge | Conclusions you confirmed, with sources |
| Memory | Background about you and the project |
| Refinement | Organizing a conversation into a brief with sections |
| Node, step | Each step of paper processing, 01 to 09 ([5.1](#51-processing-steps)) |
| RawMD, CleanMD | Text converted from the paper. RawMD is the initial conversion and CleanMD is the cleaned version ([5.2](#52-files-after-processing)). |
| Storage location | A folder for paper files. It can be on another drive. |
| Agent | An AI tool such as Codex or Claude Code that can work independently |
| Access | What an Agent may read and do in Memorive. Each Agent gets its own entry, made when you turn on its switch in **Settings** → **Agent Access**. The default permission is **Make cards**. |
| Work memory | Progress, assessments, decisions, and conventions recorded by one Agent for another to resume (beta) |
| Command-line tool | A program you use by typing in a window such as PowerShell. It uses your subscription. |
