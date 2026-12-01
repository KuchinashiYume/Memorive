# Memorive v2.00

[Windows installer](https://github.com/KuchinashiYume/Memorive/releases/download/v2.00/Memorive-Setup-2.00-x64.exe) · [Portable package](https://github.com/KuchinashiYume/Memorive/releases/download/v2.00/Memorive-Portable-2.00-x64.zip) · [Documentation](https://github.com/KuchinashiYume/Memorive/releases/download/v2.00/Memorive-2.00-Documentation.zip) · [Checksums](https://github.com/KuchinashiYume/Memorive/releases/download/v2.00/SHA256SUMS.txt)

## What's new in v2.00


### Main Changes

- **Research Chat finds more relevant material.** A chat model generates search terms in the language of your materials. Memorive uses those terms with embeddings already computed during paper processing. You can ask in Chinese about English-language papers. Keep asking questions in projects with many sources or a long conversation history. Invalid answers are retried automatically, with at most three requests per question. If there is no material, the answer says what is missing and how to fill the gap.

- **Your data is stored as files.** Projects, Research Chat conversations and answers, knowledge, memories, Agent work records, and imported conversations are ordinary files in the data folder. Open them in a text editor. The database indexes them and can be rebuilt from the files. The data folder's `README.md` explains what each folder holds and which files you can edit. `AGENTS.md` is for Agents.

- **Let an Agent look up your material.** After you grant access in Settings, Codex and Claude Code can search the projects you choose, read original excerpts, and report page or line numbers. Search works while the main window is closed. You can revoke access at any time.

- **Research opportunities and answer versions.** Research opportunities use reviewed Card files to find disagreements, differences in conditions, and evidence gaps. They show the numbers and source locations behind each finding, and you can ask a follow-up. Each save creates an answer version you can compare or restore. You can also adopt an Agent's answer as a new version.

- **Store materials on other drives.** Add multiple storage locations and choose one when importing. Memorive moves files there after processing. You can also select several items and move them together. Questions and citations still work when the drive is disconnected. To move the main data, use **Change its place** in **Settings**. Memorive reopens automatically when the move finishes.

- **Rebuilt Obsidian and Zotero plugins.** The panel is in the Obsidian sidebar and on the right in Zotero. Add papers, notes, and annotations. Search and jump back to the source, ask about one paper or a project, and write answers back to notes. Changes, renames, and moves are picked up automatically. Zotero group libraries also work. Searches run locally and cost nothing. Memorive keeps no separate copy of PDFs added from Zotero or Obsidian. If the original disappears or changes, the Library shows **Original missing** or **Source changed**, and you can reprocess it. Zotero papers are named by first author, year, and short title, using Zotero's bibliographic record. Notes Memorive writes in Obsidian have properties starting with `memo_`. Use Bases to find answers to revisit. The panel's **Memory folder** button opens this project's knowledge, memories, and conversation files.

- **Rebuilt conversation refinement.** Turn a conversation into an overview, decisions, next steps, results and progress, items to confirm, risks, and AI suggestions. Open any item to see the messages behind it. Edit the wording, adopt a suggestion, or add a conclusion to an item awaiting confirmation. Every refinement and edit keeps a version.

- **The browser extension now records conversations.** Open a conversation, start recording, scroll through it, and stop to import it. It supports 16 sites including ChatGPT, Claude, Gemini, DeepSeek, and Kimi. Links and code are kept as shown. The extension is available in Chinese, English, and Japanese. The former site sync feature has been removed.

- **Expression packs.** Kaomoji replace character images in the interface and desktop assistant. Switch or remove packs, or make your own. Put text, images, or animations in a folder. No code is required.

- **New PDF reading engine.** Memorive now uses PDFium with its own layout code. More table rows stay intact and fewer sentences break midway. Unknown symbols appear as �, so they are no longer mistaken for other characters. A few papers set in old fonts, and some damaged PDFs, need the optional Memorive-PDF download to be read in full (see **Downloads**).

- **Install the memo-research Skill in more Agent tools.** In Settings, install it in Claude Code, Codex, Cursor, Gemini CLI, GitHub Copilot, OpenCode, DeepSeek Harness, CodeBuddy, or a folder you choose. Memorive backs up the previous copy first. When you hand a question to a desktop Agent, the handoff folder includes the same version of the Skill. The answer can return to the original conversation. Python is optional.

### Help Us Test: Continue Earlier Work (Beta)

An Agent can record in Memorive what it did, how it reached a judgment, and what you decided. Another Agent can then pick up the work. This is still in beta, and one person cannot test all cases. Please try these four.

- Can another Agent pick up where the first left off?
- Does it follow the conventions you set?
- Do old topics come up during unrelated work?
- When you resume, does it report evidence that changed or is missing? Does it incorrectly flag evidence that was left alone?

Report any problems using [this template](https://github.com/KuchinashiYume/Memorive/issues/new?template=memory-beta.yml). Leave out API keys, passwords, and private content. See User Guide 8.4 for instructions.

### Other Improvements

Paper processing and review

- Logic review and numeric checks are more accurate. They recognize quotes spanning lines and numbers with units or thousands separators. They check n/N (%) in tables using exact counts and can cross-check confidence intervals and p-values.
- Retrying a scan does not charge again for pages that were recognized successfully.
- Steps 04 and 08 can use the same model as the step they check. The page keeps a warning visible. With 04 turned off, processing still completes and the Card is marked unchecked.
- Reprocessing a paper whose text changed removes embeddings from the old text.
- Daily, weekly, and monthly reports list papers that failed processing and indicate when they later succeeded.
- A paper's original takes space only once on a drive. The originals in the Inbox, the processing area, and the outputs are the same read-only file. To merge older copies, go to **Settings** → **Documents & External Viewing** → **Storage locations** and click **Merge duplicate originals**.
- If model setup for the workflow is incomplete, Inbox cards show **Models not set**. Hover over the label to see what to do.

Research Chat

- New conversations search the whole project by default. To use only this conversation's material, turn off **Search project materials automatically**.
- Changes elsewhere in the project while an answer is running no longer invalidate it.
- Line breaks in a model answer no longer cause an error and retry.
- Page numbers from Markdown material now appear in citations.
- Temporary conversations are easier to find and show a message if they fail.
- **Retrieval & Weights** has four presets: **Balanced research**, **Find source passages**, **Compare papers**, and **Reuse research notes**. In **Advanced Configuration**, create your own rules and test the order with a question.
- When you ask another model to check the previous answer, the program checks only numbers and units if the answer and paper are in different languages, such as a Chinese answer and an English paper. It marks mismatches **Needs review**.

Models and costs

- Model Rankings now uses Epoch AI and LMArena.
- Models from local OpenAI-compatible services such as LM Studio and vLLM now work.
- **Model Services & API** has three modes. In **Normal Mode**, enter the key and read the model list. **Advanced Configuration** adds reasoning strength, maximum output, authentication, and a preview of the request. In **Developer Mode**, write a request template for an individual connection. Research Chat settings also use these three modes.
- Anthropic cache reads and writes count as input. Rejected answers count as failures. Usage is grouped by local date.

Installation, updates, and settings

- For a new installation, choose one folder for the program and data. You can also choose separate folders.
- Startup with Windows, Agent tools, and plugins keep working after an update.
- Export settings and import them on another computer.
- Interrupted conversation refinements finish the next time the app starts.
- After moving the data folder, citations, attachments, unfinished processing, and checks continue to work.
- The desktop assistant now runs in its own small window.
- The code is organized into seven functional areas. The developer guide includes runnable examples and the tests for each area.

### Before Upgrading

- **Upgrades from v1.03 and other earlier versions were not tested for v2.00. For this upgrade, we recommend downloading the new version again.**
- Back up your data and settings first. Your v1.03 settings, Inbox, processed papers, sessions, and exam records are kept. The data stays where it was.
- **Earlier Research Chat conversations carry over.** On first start, Memo writes earlier conversations and jobs to files. Each conversation gets a folder in `projects\<project>\chats\` within your data folder. In rare cases, an extremely long older conversation with thousands of messages can stall background organization of the conversation list. You can still open it and keep asking questions. Automatic archiving stops.
- **v1.03 and other earlier versions cannot read a data folder upgraded to v2.00.** Before upgrading, save a separate, complete backup of the data folder. If you still need an earlier version, restore the backup to a different data folder. Manually migrate any material added or changed after the upgrade using a format that the earlier version supports. Keep earlier versions away from an upgraded folder. If you change it in an earlier version and then open it in v2.00, forget, hide, and storage-move actions made in the earlier version will be reversed. Forgotten content will return.
- **The first start makes a full copy of the research database.** Memo exports records to files after the backup. If a damaged database must be rebuilt, the old copy is kept beside it. When you tell Memo to forget a memory or conversation, it also clears the original text of the same record in these backups. If a backup is too damaged to open or clean, each start records it in the runtime log, and you can delete that file. Find the backups in `workspace\research_workspace\` in the data folder: `research_workspace_v1.before-files.sqlite3` and `research_workspace_v1.damaged-<number>.sqlite3`.
- **Update both Obsidian and Zotero plugins to 2.0.0.** Install them from **Connections & sync**. The plugins do not update themselves. Plugin 1.0.0 still connects to v2.00 but lacks the new panel (asking about one paper, jumping back to the source, writing answers to notes, and more). Install 2.0.0 over it; you do not need to re-enter settings.
- **After updating the browser extension,** follow the instructions in **Settings** and click **Reload** once on the browser's extensions page.
- Processed papers do not enter research projects automatically. Add them in Research Chat.
- After **Merge duplicate originals**, the PDF that Memorive keeps is read-only. If you annotate it in a reader, save a separate copy.

### Unavailable in This Release

- There is no new version of the test console.
- The exam for the Analysis review role is temporarily unavailable because permission to use its questions has not been granted.
- The installer has no code signature. Windows may show a prompt.

### Known Issues

- If the app closes or crashes at the final step after processing a paper, the next launch records the task as failed and its Inbox entry stays **Processing**.
- An imported API configuration may point to a key location outside Memorive, usually because the settings file was edited by hand. If that location is empty, it shows **Reference missing**. Re-entering the key through **Edit** does not restore the connection. The new key goes into Memorive's own location, but the configuration still points to the empty location. To recover, use **Delete** on every configuration for this provider under **Model Services & API**. Add the provider again with the key, then select it again under **Workflow Model Mapping**. Deleting the configuration also deletes the key in the original location. If another program needs a key stored there, make a record of it first.

## v2.00 新内容


### 主要变化

- **研究问答找得更准。** 提问后，聊天模型先按资料语言生成检索词，再结合处理论文时算好的向量，用中文问英文论文也能找到。资料很多、聊了很久的项目也能继续提问。回答不合格时自动再问，一次提问最多发三次请求。找不到资料时会说明缺什么、怎么补。

- **资料就是文件。** 项目、研究问答的对话和回答、知识、记忆、Agent 的工作记录、导入的对话，都是资料文件夹里的普通文件，用文本编辑器就能看。数据库是它们的索引，坏了可以从文件重建。资料文件夹里的 `README.md` 说明每个文件夹是什么、哪些能手改，`AGENTS.md` 是写给 Agent 的。

- **让 Agent 查你的资料。** 在设置里授权后，Codex 和 Claude Code 可以检索你选定项目里的资料，读到原文片段，并标出页码或行号。主窗口关着也能查，授权随时能关。

- **研究机会和回答版本。** 研究机会从已审核的卡片里找出分歧、条件差异和证据缺口，写明依据的数字和原文位置，可以直接追问。每次保存回答都留下一个版本，能比较、恢复，也能把 Agent 的回答采纳成新版本。

- **资料可以放到别的盘。** 可以添加多个存储位置，导入时选好放在哪，处理完自动搬过去，也可以多选后移动。那个盘没插着时，提问和引用照常用。主数据也能在设置里“更改位置”，搬完自动重新打开。

- **Obsidian 和 Zotero 插件重做。** 面板在 Obsidian 的侧栏和 Zotero 的右侧栏，能加入论文、笔记和批注，检索并跳回原处，就单篇或整个项目提问，并把回答写回笔记。改过、改名或移动过的会自动跟上，Zotero 群组文献库也能用。检索只在本机进行，不花钱。从 Zotero、Obsidian 加进来的 PDF 不再另存一份；如果原件不见了或有变动，资料库里会标出「原件丢失」「来源变化」，可以重新处理。来自 Zotero 的论文按第一作者、年份和短题命名，题录以 Zotero 为准。Memorive 写进 Obsidian 的笔记带 `memo_` 开头的属性，用 Bases 能列出要再看的回答；面板上的「记忆文件夹」打开这个项目的知识、记忆和对话文件。

- **会话精炼重做。** 一次对话会精炼成概况、已定事项、下一步、结果与进展、待确认、风险和 AI 建议，每条都能点开看出自哪几句话。可以修改措辞、采纳建议、给待确认的问题写结论。每次精炼和修改都会保留版本。

- **浏览器插件改成录制。** 打开对话，点开始录制，滚动看一遍，停止后录入。支持 ChatGPT、Claude、Gemini、DeepSeek、Kimi 等 16 个网站，链接和代码原样保留。插件提供中、英、日三种语言。原来的“网站同步”去掉了。

- **表情包。** 界面和桌宠的角色图换成了颜文字，以表情包的形式提供，可以更换、卸载，也可以自己做：一个文件夹里放文字、图片或动图就行，不用写代码。

- **PDF 读取换了引擎。** 改用 PDFium 和自己的排版代码。表格行更完整，句子断在半截的少了，认不出的符号标成 �，不再写成别的字。少数用旧字体排的论文和个别损坏的 PDF，要另外下载可选的 Memorive-PDF 才能读全（见「下载」）。

- **memo-research Skill 能装进更多 Agent。** 设置里可以把它装进 Claude Code、Codex、Cursor、Gemini CLI、GitHub Copilot、OpenCode、DeepSeek Harness 和 CodeBuddy，也可以装到你选的文件夹；原来那份会先备份。交给桌面 Agent 时，交接文件夹里会带上同一版，回答也能回到原对话。电脑上没有 Python 也能用。

### 请你帮忙试：接着做上次的事（测试版）

Agent 可以把一件事做到哪、怎么判断的、你定了什么都记进 Memorive，下次换一个 Agent 也能接着做。这部分还在测试，作者一个人试不全，想请你帮忙看四件事：

- 换一个 Agent，能不能接上。
- 你定的约定，它有没有照做。
- 做别的事时，旧话题会不会冒出来。
- 记录依据的那段资料改了或没了，接着做时它有没有说“依据已变”“依据不在了”；没动过的，有没有被标错。

遇到不对的地方，请用[这个模板](https://github.com/KuchinashiYume/Memorive/issues/new?template=memory-beta.yml)报告。别贴 API Key、密码和私人内容。用法见使用指南 8.4。

### 其他改进

论文处理与核查

- 论文逻辑与数值核查更准：跨行引文也能识别，带单位和千分位的数值能核查，表格里的 n/N (%) 按精确计数核查，置信区间和 p 值可以互相核对。
- 扫描件重试时，已经识别成功的页不再重新付费。
- 第 04、08 步可以和被检查的步骤用同一个模型，页面上会一直显示提醒；关掉第 04 步后，论文照样能处理完，卡片会标为没有核查。
- 换过文字重新处理的论文，不会再留着旧文字的向量。
- 日报、周报、月报列出处理失败的论文，后来成功的会注明。
- 一篇论文的原件在同一块盘上只占一份空间：收件箱里的、处理用的和处理结果里的是同一个文件，并设为只读。旧版留下的多份原件，可在「设置 → 文档与外部查看」的「存储位置」里点「合并重复原件」合成一份。
- 流程还没配好模型时，收件箱的卡片上写「模型未配好」，鼠标停上去看该做什么。

研究问答

- 新对话默认检索整个项目；只用本对话的资料就关掉“自动检索本项目资料”。
- 回答期间项目里别的内容变了，回答不再作废。
- 模型回答里有换行，不再报错重来。
- Markdown 资料的页码会带进引用。
- 临时对话的入口更清楚，失败时有提示。
- 「检索与权重」有四个预设：均衡研究、原文定位、跨篇比较、积累复用；高级配置里能建自己的规则，用一个问题试排。
- 让另一个模型“核对上一条回答”时，如果回答和论文不是同一种语言（比如中文回答、英文论文），程序只核对数字和单位，对不上的标为「需复核」。

模型与费用

- 模型排行榜改用 Epoch AI 和 LMArena。
- 本机 OpenAI 兼容服务（LM Studio、vLLM 等）的模型可以用了。
- 「模型服务与 API」分三种模式：普通模式填 Key、读取模型列表；高级模式能设推理强度、最大输出和认证方式，还能预览一条请求发出去是什么样；开发者模式能为单条连接编写请求模板。研究问答的设置也按这三种模式分开。
- Anthropic 的缓存读写计入输入；被拒绝的回答计为失败；用量按本地日期统计。

安装、更新和设置

- 新装只选一个文件夹，程序和资料放在里面，也可以分开选。
- 更新以后，开机启动、Agent 和插件都照样能用。
- 设置导出后可以导入到另一台电脑。
- 中断的会话精炼，下次启动会接着收尾。
- 搬动过资料文件夹以后，引用、附件、没做完的处理和核查都能接上。
- 桌宠换成独立的小窗口。
- 代码按功能分成七个区域，开发说明附可以运行的例子和每个区域要跑的测试。

### 升级前请看

- **v2.00 没有测试从 v1.03 等旧版升级，这次版本升级建议重新下载新版本。**
- 先备份资料和设置。v1.03 的设置、收件箱、处理过的论文、会话和考试记录都会保留，资料还在原来的位置。
- **旧的研究问答对话会带过来。** 第一次启动时，memo 会把旧对话和任务写成文件，每段对话一个文件夹，放在资料文件夹的 `projects\<项目>\chats\` 里。极少数特别长的旧对话（几千条消息）会让后台整理对话列表的那一步停住：对话照样能看、能接着问，只是不再自动归档。
- **v1.03 等旧版不支持读取升级到 v2.00 的资料目录。** 升级前请另存一份完整的资料目录备份；如果还要用旧版，就把备份还原到另一个资料目录。升级后新增或修改的资料，需要自己按旧版支持的格式迁移。升级过的资料目录别再用旧版打开：用旧版改过后再开 v2.00，在旧版里做的忘掉、隐藏和搬动存储位置都会被撤回，忘掉的内容也会回来。
- **第一次启动会把资料库整份备份一次。** 备份完成后再把资料导出成文件。资料库坏了需要重建时，坏的那份会挪到一旁留着。你让 memo 忘掉一条记忆或一个对话时，这些备份里同一条的原文也会一并清掉。如果有哪份备份坏到打不开、清不了，每次启动都会写进运行日志，你可以自己删掉那份文件。它们在资料文件夹的 `workspace\research_workspace\` 里：`research_workspace_v1.before-files.sqlite3` 和 `research_workspace_v1.damaged-<数字>.sqlite3`。
- **Obsidian 和 Zotero 插件要一起换成 2.0.0**，在“连接与同步”里安装。插件不会自己更新。1.0.0 插件还能连 v2.00，但没有新面板（逐篇提问、跳回原处、写回笔记等）。2.0.0 直接覆盖安装，设置不用重填。
- **浏览器插件更新后**，按设置页的提示到浏览器的扩展页点一次重新加载。
- 处理完的论文不会自动进研究项目，要在研究问答里加。
- 点过「合并重复原件」以后，Memorive 自己留的那份 PDF 是只读的，在阅读器里加了批注要另存一份。

### 这一版没有

- 测试控制台没有新版。
- 分析复核岗位的考试暂不可用（题目没有授权）。
- 安装包没有代码签名，Windows 可能弹出提示。

### 已知问题

- 一篇论文已经处理完，程序恰好在收尾那一刻退出（关掉或崩溃）时，下次打开这篇会记成失败，收件箱里这一条停在「处理中」。
- 如果导入的设置里，某条 API 配置的 Key 指向 Memorive 以外的位置（一般是手改过的设置文件），且那个位置是空的，这条配置会显示「引用缺失」。此时点「编辑」重新填 Key 也连不上，因为新 Key 会存进 Memorive 自己的位置，而配置仍指着原来那个空位置。补救：在「模型服务与 API」里把这个服务商的配置全部「删除」，再重新添加并填 Key，然后到「当前流程模型映射」里重新选上。删除会顺带删掉原来那个位置上的 Key；如果那里存着别的程序要用的 Key，请先记下来。

## v2.00 の新機能


### 主な変更

- **研究チャットで資料を探しやすくなった。** 質問後に会話モデルが資料の言語で検索語を作る。論文処理時に計算したベクトルも使うため、英語論文について中国語で質問しても資料を見つけられる。資料が多いプロジェクトや、会話が長くなったプロジェクトでも質問を続けられる。回答が要件を満たさなければ自動で再試行する。1つの質問につき最大3回である。資料が見つからなければ、不足と補い方を伝える。

- **データはファイルとして保存する。** プロジェクト、研究チャットの会話と回答、知識、メモリ、Agentの作業記録、取り込んだ会話は、データフォルダー内の普通のファイルである。テキストエディターで読める。データベースはその索引で、壊れてもファイルから作り直せる。データフォルダーの`README.md`に、各フォルダーの内容と手で編集できるファイルを記載する。`AGENTS.md`はAgent向けである。

- **Agentに資料を調べさせる。** 設定で許可すると、CodexとClaude Codeが選んだプロジェクトの資料を検索し、原文の断片とページ番号や行番号を示せる。メインウィンドウを閉じていても検索できる。許可はいつでも取り消せる。

- **研究の機会と回答のバージョン。** 確認済みのCardから見解の相違、条件差、証拠の不足を探す。根拠の数字と原文の位置を示し、そのまま追加の質問ができる。回答は保存するたびに別の版になり、比較や復元ができる。Agentの回答も新しい版として採用できる。

- **資料を別のドライブに置ける。** 保存場所を複数追加し、取り込み時に選べる。処理後は自動で移動し、既存の項目を複数選んで移すこともできる。ドライブが未接続でも質問と引用は使える。メインのデータは設定の「場所を変更」で移せる。完了後に自動で開き直る。

- **ObsidianとZoteroのプラグインを刷新した。** ObsidianのサイドバーとZoteroの右ペインにパネルがある。論文、ノート、注釈を追加し、検索して元の場所へ戻れる。単体の論文やプロジェクト全体について質問し、回答をノートに書き戻せる。編集、改名、移動に自動で追従し、Zoteroのグループライブラリも使える。検索はローカルで行い、費用はかからない。ZoteroとObsidianから加えたPDFは別に保存しない。原本が見つからない場合や変わった場合は、資料ライブラリに「原本なし」「出典変更」と表示され、再処理できる。Zoteroから来た論文は第1著者、年、短い題名で名前を付け、書誌情報はZoteroを基準にする。MemoriveがObsidianに書くノートには`memo_`で始まるプロパティが付き、Basesで見直す回答を一覧にできる。パネルの「記憶フォルダー」で、このプロジェクトの知識、メモリ、会話のファイルを開ける。

- **会話の精製を作り直した。** 1つの会話を概要、決定事項、次の手順、結果と進捗、確認待ち、リスク、AIの提案に整理する。項目を開くと根拠となる発言が分かる。表現を修正し、提案を採用し、確認待ちの項目に結論を書ける。精製と編集のたびに版が残る。

- **ブラウザー拡張機能を記録方式に変更した。** 会話を開き、記録を始めて全体をスクロールする。停止すると取り込む。ChatGPT、Claude、Gemini、DeepSeek、Kimiなど16サイトに対応し、リンクやコードをそのまま残す。拡張機能は中国語、英語、日本語に対応する。従来のサイト同期は廃止した。

- **表情パック。** 画面とデスクトップアシスタントのキャラクター画像を顔文字に変え、表情パックとして提供する。切り替え、アンインストール、自作ができる。文字、画像、アニメーションをフォルダーに入れるだけで、コードは不要である。

- **PDF読み取りエンジンを変更した。** PDFiumと独自のレイアウト処理を使う。表の行が欠けにくくなり、文の途中で切れる箇所が減った。判別できない記号は�で示し、別の文字に置き換えない。古いフォントで組まれた一部の論文や壊れたPDFは、任意のMemorive-PDFをダウンロードすると読み切れる（「ダウンロード」を参照）。

- **memo-research Skillをより多くのAgentに入れられる。** 設定からClaude Code、Codex、Cursor、Gemini CLI、GitHub Copilot、OpenCode、DeepSeek Harness、CodeBuddy、または選んだフォルダーへ入れられる。以前の版は先にバックアップする。デスクトップ版のAgentに質問を渡すと、引き継ぎフォルダーに同じ版のSkillが入り、回答を元の会話に戻せる。PythonのないPCでも使える。

### 試してほしいこと：前の作業を続ける（ベータ版）

Agentは、作業の進み具合、判断した理由、自分が決めたことをMemoriveに記録できる。次は別のAgentでも続けられる。まだテスト中で、作者一人ではすべてを試せない。次の四つを試してほしい。

- 別のAgentに替えても作業を引き継げるか。
- 自分が決めた取り決めに従うか。
- 別の作業をしているときに古い話題を持ち出すか。
- 作業を再開したとき、記録の根拠にした箇所が変わったり見つからなくなったりしたことを知らせるか。変更していない根拠に誤って印が付かないか。

問題があれば[このテンプレート](https://github.com/KuchinashiYume/Memorive/issues/new?template=memory-beta.yml)で報告する。APIキー、パスワード、私的な内容は貼らない。使い方は使用ガイド8.4を参照。

### その他の改善

論文処理と確認

- 論理分析と数値確認の精度が上がった。行をまたぐ引用や、単位や桁区切りの付いた数値も扱う。表のn/N (%)は正確な件数で確認し、信頼区間とp値を照合できる。
- スキャンを再試行しても、読み取り済みのページには再課金しない。
- 04と08は確認対象の手順と同じモデルで実行できる。画面に警告が出続ける。04をオフにしても論文の処理は完了し、Cardは未確認になる。
- テキストが変わった論文を再処理すると、古いテキストのベクトルは残らない。
- 日次、週次、月次レポートに処理が失敗した論文を記載し、その後に成功した場合も示す。
- 一つのドライブでは、論文の原本1部ぶんだけ容量を使う。受信箱、処理用、処理結果の原本は同じ読み取り専用ファイルである。旧版に残った複数の原本は「設定」→「文書と外部表示」→「保存場所」の「重複した原本をまとめる」で一つにできる。
- フローに必要なモデルがそろっていない場合、受信箱の項目に「モデル未設定」と出る。そこにマウスを置くと次にすることが分かる。

研究チャット

- 新しい会話は既定でプロジェクト全体を検索する。会話内の資料だけを使うには「プロジェクト資料を自動検索」をオフにする。
- 回答中にプロジェクトの別の内容が変わっても、回答を無効にしない。
- モデルの回答に改行があっても、エラーや再試行は起きない。
- Markdown資料のページ番号を引用に含める。
- 一時会話を始める場所が分かりやすくなり、失敗時には案内が出る。
- 「検索と重み」には「バランス重視」「原文を探す」「論文を比較」「蓄積を活用」の4つのプリセットがある。「詳細設定」では自分でルールを作り、質問を使って並び順を試せる。
- 別のモデルに「前の回答を確認して」と頼んだとき、中国語の回答と英語の論文など、言語が異なる場合は数字と単位だけを照合する。一致しない場合は「要確認」とする。

モデルと費用

- モデルランキングの出典をEpoch AIとLMArenaに変更した。
- LM StudioやvLLMなど、ローカルのOpenAI互換サービスのモデルを利用できるようになった。
- 「モデルサービスと API」には3つのモードがある。「通常モード」ではキーを入力し、モデル一覧を読み込む。「詳細設定」では推論の強度、最大出力、認証方式を設定し、送信内容をプレビューできる。「開発者モード」では接続ごとにリクエストテンプレートを書ける。研究チャットの設定もこの3つに分かれる。
- Anthropicのキャッシュ読み取りと書き込みを入力に計上する。拒否された回答は失敗に数える。使用量はローカルの日付で集計する。

インストール、更新、設定

- 新規インストールでは1つのフォルダーにプログラムとデータを置ける。別々のフォルダーも選べる。
- 更新後もWindows起動時の実行、Agent、プラグインは引き続き使える。
- エクスポートした設定を別のPCにインポートできる。
- 中断した会話の精製は次の起動時に処理を終える。
- データフォルダーを移したあとも、引用、添付、未完了の処理や確認を引き継げる。
- デスクトップアシスタントは独立した小さなウィンドウになった。
- コードを機能ごとに7つの領域に分けた。開発ガイドには実行できる例と、各領域で実行するテストを載せた。

### アップグレード前に確認する

- **v2.00では、v1.03などの旧版からのアップグレードをテストしていない。今回のアップグレードでは、新版をダウンロードし直すことを勧める。**
- 先にデータと設定をバックアップする。v1.03の設定、受信箱、処理済みの論文、セッション、試験記録は保持され、データは元の場所に残る。
- **以前の研究チャットの会話は引き継がれる。** 初回起動時にMemoが旧会話とタスクをファイルに書き出す。会話ごとに一つのフォルダーを、データフォルダーの`projects\<プロジェクト>\chats\`に置く。数千メッセージあるごく一部の長い旧会話では、会話一覧を裏で整理する処理が止まることがある。会話を開いたり、続きを質問したりはできる。自動アーカイブは止まる。
- **v2.00にアップグレードしたデータフォルダーは、v1.03などの旧版では読み込めない。** アップグレード前にデータフォルダー全体を別にバックアップする。旧版も使う場合は、そのバックアップを別のデータフォルダーに復元する。更新後に追加・変更した資料は、旧版が対応する形式で自分で移す。移行済みのデータフォルダーは旧版で開かない。旧版で変更してからv2.00で開くと、旧版でした記録の消去、非表示、保存場所の移動が取り消され、消した内容も戻る。
- **初回起動時に研究データベース全体をバックアップする。** バックアップ後に記録をファイルに書き出す。破損したデータベースを作り直す場合は、壊れたものを別に残す。メモリや会話を忘れるようMemoに指示すると、それらのバックアップでも同じ記録の原文が消える。破損のため開いて消去できないバックアップは、毎回の起動時に実行ログに出る。そのファイルは自分で削除できる。バックアップはデータフォルダーの`workspace\research_workspace\`にある`research_workspace_v1.before-files.sqlite3`と`research_workspace_v1.damaged-<番号>.sqlite3`である。
- **ObsidianとZoteroのプラグインを両方2.0.0に更新する。** 「接続と同期」でインストールする。プラグインは自動では更新されない。1.0.0のプラグインもv2.00につながるが、新しいパネル（論文ごとの質問、元の場所へのジャンプ、ノートへの書き戻しなど）は使えない。2.0.0は上書きでインストールでき、設定を入れ直す必要はない。
- **ブラウザー拡張機能を更新したら**、「設定」の案内に従い、ブラウザーの拡張機能ページで一度「再読み込み」をクリックする。
- 処理済みの論文は研究プロジェクトに自動で入らない。研究チャットで追加する。
- 「重複した原本をまとめる」を実行すると、Memoriveが保持するPDFは読み取り専用になる。リーダーで注釈を付けたら別に保存する。

### この版に含まれないもの

- テストコンソールの新版はない。
- Analysisを照合する役割の試験は、問題の許諾がないため一時的に利用できない。
- インストーラーにコード署名はない。Windowsに警告が出る場合がある。

### 既知の問題

- 論文の処理が終わり、後処理を完了する直前にアプリを閉じたり、クラッシュしたりすると、次の起動時に失敗として記録され、受信箱の項目は「処理中」のままになる。
- 取り込んだAPI設定のキーがMemoriveの外を指す場合がある。多くは設定ファイルを手で直したことによる。参照先が空なら「参照がありません」と表示される。「編集」でキーを入れ直しても接続できない。新しいキーはMemorive自身の保存先に入るが、設定は元の空の場所を指したままである。復旧するには「モデルサービスと API」でその提供元の設定をすべて「削除」し、キーを入れて追加し直す。その後「現在のフローモデル割り当て」で選び直す。削除すると、元の保存先のキーも消える。ほかのプログラムで使うキーがあれば先に控える。

## Downloads


| File | Use |
| --- | --- |
| `Memorive-Setup-2.00-x64.exe` (about 160 MB) | Installer, recommended |
| `Memorive-Portable-2.00-x64.zip` (about 160 MB) | Portable package. Extract the whole folder, then run it |
| `Memorive-2.00-Documentation.zip` | User Guide and design document in Simplified Chinese, English, and Japanese, as PDF, Markdown, and web pages |
| `Memorive-2.00-Expression-Pack.zip` | The author's expression pack, optional. Unzip it, then under **Settings** → **Appearance & Accessibility** → **Expression packs** choose **Install a pack from a folder** and pick the `memorive-classic` folder |
| `Memorive-Obsidian-Companion-2.0.0.zip`, `Memorive-Zotero-Companion-2.0.0.xpi` | Obsidian and Zotero plugins 2.0.0. Install them from **Connections & sync** |
| `Memorive-Research-Skill-2.00.zip` | The memo-research Skill on its own. Memorive already includes it |
| `Memorive-2.00-desktop-source.zip` | Desktop source code, including the research Skill. Third-party dependency source is the same as in v1.02: [Memorive-1.02-third-party-sources.zip](https://github.com/KuchinashiYume/Memorive/releases/download/v1.02/Memorive-1.02-third-party-sources.zip) |
| `Memorive-PDF-2.00-x64.zip` (about 〔size〕) | Optional. See Memorive-PDF below |
| `Memorive-PDF-2.00-source.zip` (about 〔size〕) | Source code of Memorive-PDF |
| `SHA256SUMS.txt` | Checksums. In PowerShell, run `Get-FileHash -Algorithm SHA256 .\Memorive-Setup-2.00-x64.exe` and compare the result with this file |

## Memorive-PDF (optional)

> a few papers set in old fonts, and some damaged PDFs, are more than Memorive can read by itself. If you meet one, download `Memorive-PDF-2.00-x64.zip`, unpack it anywhere, and open `Memorive-PDF.exe` once. From then on, Memorive uses it for such PDFs. It is a separate program that uses PyMuPDF and is licensed under AGPL-3.0. Its source is `Memorive-PDF-2.00-source.zip`. It is unsigned, so Windows asks once when you first open it. Ordinary papers do not need it.

> 少数用旧字体排的论文，和个别损坏的 PDF，Memorive 自己读不全。遇到了再下载 `Memorive-PDF-2.00-x64.zip`，解压到任意位置，打开一次 `Memorive-PDF.exe`，以后 Memorive 会用它转换这样的 PDF。它是单独的程序，使用 PyMuPDF，按 AGPL-3.0 授权，源码在 `Memorive-PDF-2.00-source.zip`。没有签名，第一次打开时 Windows 会问一次。平常的论文用不到它。

> 古いフォントで組まれた一部の論文や、壊れたPDFの中には、Memorive だけでは読み切れないものがある。必要になったら`Memorive-PDF-2.00-x64.zip`をダウンロードし、好きな場所に展開して`Memorive-PDF.exe`を一度開く。以後、そうしたPDFの変換に使われる。PyMuPDFを使う別のプログラムで、ライセンスはAGPL-3.0、ソースは`Memorive-PDF-2.00-source.zip`にある。署名がないため、最初に開くときにWindowsが一度確認する。普段の論文には必要ない。

## License

From v2.00, Memorive's code is under the MIT License. Versions 1.x keep AGPL-3.0. The test console code in this release is still AGPL-3.0-only. The optional Memorive-PDF is under AGPL-3.0. The artwork in the author's expression pack is not under the MIT License. See `ASSET_NOTICE.md` in the pack.

从 v2.00 起，Memorive 的代码采用 MIT 许可证。v1.x 各版本仍按 AGPL-3.0。这一版测试控制台的代码仍采用 AGPL-3.0-only。可选的 Memorive-PDF 按 AGPL-3.0。作者附带的表情包素材不适用 MIT 许可，见包内的 `ASSET_NOTICE.md`。

v2.00から、MemoriveのコードはMITライセンスである。v1.xはAGPL-3.0のまま。この版のテストコンソールのコードはAGPL-3.0-onlyのまま。任意のMemorive-PDFはAGPL-3.0である。作者の表情パックの素材はMITライセンスの対象外で、パック内の`ASSET_NOTICE.md`を参照する。

## Earlier versions

- [v1.03](https://github.com/KuchinashiYume/Memorive/releases/tag/v1.03): the memo-research Skill; the Test Console in three languages.
- [v1.02.01](https://github.com/KuchinashiYume/Memorive/releases/tag/v1.02.01): settings-save and version-parsing fixes.
- [v1.02](https://github.com/KuchinashiYume/Memorive/releases/tag/v1.02): literature discovery, AI Updates, custom CLI connections, multilingual output, conversation archiving and signed updates.
- [v1.01](https://github.com/KuchinashiYume/Memorive/releases/tag/v1.01): first public release, with document processing, Research Chat and model connections.
