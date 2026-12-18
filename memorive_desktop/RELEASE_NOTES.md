# Memorive v3.01

[Windows installer](https://github.com/KuchinashiYume/Memorive/releases/download/v3.01/Memorive-Setup-3.01-x64.exe) · [Portable package](https://github.com/KuchinashiYume/Memorive/releases/download/v3.01/Memorive-Portable-3.01-x64.zip) · [Documentation](https://github.com/KuchinashiYume/Memorive/releases/download/v3.01/Memorive-3.01-Documentation.zip) · [Checksums](https://github.com/KuchinashiYume/Memorive/releases/download/v3.01/SHA256SUMS.txt)

## What's new in v3.01

v3.01 fixes one page of v3.00: the Inbox no longer has a Processed list.

### Fixed

- v3.00 added a **Processed** list below the Inbox. It repeated the results and errors that **Current Tasks** and **Task history** already show. It is gone: a paper handed to a task is followed in **Current Tasks** as before, and moves to **Task history** once it is finished.

### Before Upgrading

- Install v3.01 over v3.00. It uses the v3.00 data folder as it is.
- If you upgrade from v2.01, install v3.01 over v2.01 and read **Before Upgrading** of v3.00 below first. Everything there applies to v3.01. The vector component of this release is `Memorive-3.01-vectors.zip`.

## v3.01 新内容

v3.01 改正了 v3.00 的一处页面：收件箱里不再有「已处理」列表。

### 已修复

- v3.00 在收件箱下面加了一个「已处理」列表，和「当前任务」「历史任务」里的结果和报错重复。现在去掉了：交出去的论文照原来在「当前任务」看，完成后进「历史任务」。

### 升级前请看

- v3.01 直接装在 v3.00 上，资料照用。
- 从 v2.01 升级的，直接装在 v2.01 上，先看下面 v3.00 的「升级前请看」，那些都适用于 v3.01。这一版的向量组件是 `Memorive-3.01-vectors.zip`。

## v3.01の新機能

v3.01では、v3.00の画面を1か所直した。受信箱に「処理済み」の一覧はもうない。

### 修正した問題

- v3.00では受信箱の下に「処理済み」の一覧が加わり、「現在のタスク」と「タスク履歴」に出る結果やエラーと重なっていた。この一覧を外した。渡した論文はこれまでどおり「現在のタスク」で見て、終わると「タスク履歴」に移る。

### アップグレード前に確認する

- v3.01はv3.00の上にそのままインストールする。データはそのまま使える。
- v2.01からアップグレードする場合は、v2.01の上にインストールし、先に下のv3.00の「アップグレード前に確認する」を読む。そこに書いたことはすべてv3.01にも当てはまる。この版のベクトル機能は`Memorive-3.01-vectors.zip`である。

## What's new in v3.00

v3.00 lets Agents use the material you keep in Memorive. Once connected, an Agent such as Claude Code or Codex can find a paper in your research project, read one entry of its card (a key number, a limitation, a comparison), and check it in the original. Click a page number in its answer to open that passage. It can also make cards of your papers for you. On the desktop, you can process several papers at once and write notes beside a card, and the earlier cards of each paper are kept.

If you upgrade from v2.01 and use vector search, read the first item of **Before Upgrading** first.

### Main Changes

#### Agents

- **Agent Access in Settings.** Each Agent found has a row with a switch. Turn it on to connect: Memorive adds itself to the Agent's MCP servers and installs the research Skill for it. Command-line and desktop versions are both found, including Codex in the ChatGPT desktop app, the Claude desktop app, and DeepSeek Harness Desktop. The dot tells what the Agent has actually seen: waiting for it to be reopened, no material in the project yet, or evidence read. You can also tell the Agent "Connect yourself to Memorive". Access is no longer set up per project.
- **A newly connected Agent can make cards.** It reads every project, imports papers, and makes cards and analyses with the models you have set. This calls those models. To let it only read, go to **Settings** → **Agent Access**, switch to **Advanced Configuration**, open its row, and choose **Read only** under **Permissions**. Existing entries keep their permissions.
- **Open the original from an answer.** The Agent finds the paper, reads the card entry, checks it in the original, and then gives the title, page, and original words. The page number is a link. On this computer, it opens that passage in Memorive, even when the window is closed.
- **Check a sentence.** Give it a sentence, and it looks up each number in the paper's tables and says whether it matches. If a condition in the sentence stands only in the caption of another table on the same page, it says the number belongs to another table. It compares numbers and words only.
- **Ask an Agent to make cards.** It imports PDFs and submits them for processing with the models you set in **Workflow Model Mapping**. If none is set, the Agent can ask whether to use the Codex signed in on this computer. A job whose reply was lost can be found by its request number and is not submitted twice.
- **An Agent can hand back a card it made.** Every entry must carry the paper's own words. Memorive looks for each quote in the original and takes the card in as a version only when it finds them. That card is unchecked. It counts after you open it in the Library and click **Adopt as the current card**.
- **Ask why.** You can write a reason when you confirm, reject, or retract a knowledge entry. Agents can later read the reason and your decision.
- **Search preferences for each project.** Each project can set how many papers a search returns, how many excerpts of each, which preset it uses, and whether your recent questions count. Changes can be undone.
- **Answer style.** Agents answer in the style you chose in **Settings** → **User**.
- **What you write in Zotero is not given to Agents by default.** To give your highlights, comments, and child notes, turn on **Zotero private notes** in the Advanced Configuration of Agent Access.
- **One guide for Agents.** `MEMORIVE_AGENT.md`, in `integrations\developer` of the program folder, covers how to use the tools, how to read their results, and what each error code means. A connected Agent finds it by itself. The developer API is 1.9.0, and methods from 1.0.0 on still work.

#### Research Chat and Library

- **The card comes first in the Library.** Open a paper to see its research question, main findings, key numbers with their conditions, and limitations. Every entry opens its place in the original, and a PDF also shows the original page.
- **Write notes beside the card.** Beside each entry, note whether you will use it and why. Notes are kept per project. When the card is made again, a note follows its entry if the entry is still there.
- **Card versions.** Each card is a version of its paper, and you can switch back to an earlier one. An entry that is still in a later card keeps its ID, so references an Agent recorded still open.
- **Stricter card checks.** Every entry of a new card carries a quote from the paper, or the reason it has none. A comparison that states one condition while its number comes from the matching table of another is flagged for checking, with the numbers and table numbers of both. The numbers from the paper are not changed.
- **Process several papers at once.** In **Connections & sync**, click **Process several papers**. First preview which papers can be processed, which already have a card, and whose model each step uses, then submit. Up to 200 papers at a time.
- **Find a paper or an earlier answer.** The box at the top of Research Chat searches the papers in the Library and earlier answers together, without calling a model.
- **Material refreshes by itself.** When a project's connected folder changes, Memorive looks it over again. Files it cannot read are listed with the reason and **Retry**.

#### Obsidian and Zotero plugins

Both plugins are now 2.1.0:

- Select a sentence of an answer and click **Check the numbers** to see the table and cell of each number.
- Submit a selected sentence as a knowledge draft with only the sources it cites. The draft leads back to the answer it came from.

### Removed in This Version

- Home. The first start opens Research Chat. Later starts return to the last page, with panels as you left them.
- Costs and tokens everywhere. The **Billing and usage** panel at the bottom is now empty, and exchange rates are no longer fetched. See your provider's bill for what you spent.
- **Model Rankings** in the left bar, and AI updates.
- Finding new literature: **External Data Sources** and **Receive External Literature** in Settings, and **Literature Retrieval** in notifications.
- Research opportunities and **Prepare comparison**. Results found earlier remain, and the weekly report still lists their divergences.
- Model exams and scores in Workflow Model Mapping. Each step keeps **Test model connection**.
- The journal and author metrics in Retrieval & Weights, message stars, the switches **Restore Last Page at Startup** and **Remember Panel State**, and the **Refresh index** button of the materials panel.

**Retrieval & Weights** and **Test Windows Notification** are only in Advanced Configuration. **Allow Console Access** is only in Developer Mode.

### Changes from v2.10

v2.10 was not released on its own. Its changes come with v3.00.

- **New installations make cards only.** Analysis (07) is off in a new installation, so processing stops at the card and goes to your review (09). A paper processed this way shows **Base card** in **Current Tasks** and the Library.
- **Ask an analysis of a card later.** A paper without analysis has **Ask an analysis** below **Card** in its details. Write a question in **Ask the card one question**. It runs 06 to 08 as a new task. Each question makes an analysis version with its own Analysis.md, which you confirm on its own.
- **Keep a chat attachment in the Library.** Under an attachment in the materials panel on the right, click **Add to library**. It gets a card like a paper from the Inbox and stays in the conversation. Without a model to make the card it shows **No card yet**, and the original can still be read.
- **Choose which numbers are checked automatically.** In **Workflow Model Mapping**, select D. Under **Automatic checks**, turn off the kinds you do not want and set **Automatic checks per paper at most** (1 to 200).

### Before Upgrading

- **If you use vector search, install the vector component after upgrading.** The installer no longer includes it and is now about 95 MB instead of about 160 MB. Download `Memorive-3.01-vectors.zip` (about 36 MB) below. Extract it into the folder of `Memorive.exe`, so that the `Memorive-vectors` folder stands beside `Memorive.exe`, and restart. Without it, newly processed papers are searched by text. Vectors already computed and the models you chose are kept. If you do not use vector search, you do not need it.
- **Copy your data before upgrading.** Exit Memorive and make a copy of the whole data folder. We tried the upgrade with four real papers processed by v2.00, in Chinese, English, and Japanese. All cards are there, the originals and processed files are unchanged, and an Agent reads them as before. A larger library has not been tried.
- Install v3.00 over v2.01, without uninstalling first. It uses the existing data folder and adds to it:
  - **Card versions are registered.** At the first normal start, Memorive registers the cards you already have as versions, once, in the background, without calling a model. Cards made before v3.00 are not matched to other cards, so all their entries get new IDs. A card in a storage location that is not connected is registered when you connect that location again and refresh the **Library**.
  - **Each project keeps the card it took in.** A newer card of the same paper does not replace it.
  - **The entry index is built when an Agent first searches papers.** It is built again when the project takes in material.
- Analysis (07) stays on, and processing works as before. For cards only, turn off 07 in **Workflow Model Mapping**.
- If you let Agents read your Zotero annotations and notes, turn that on again in **Agent Access** after upgrading.
- If you are upgrading from v1.03 or an earlier version, read **Before Upgrading** in the [v2.00 release notes](https://github.com/KuchinashiYume/Memorive/releases/tag/v2.00) first. Everything there applies.
- The Obsidian and Zotero plugins of this version are 2.1.0. Use them with v3.00. The browser extension has not changed.
- The help PDFs are no longer installed with the program, and the PDF buttons open the GitHub project page. The web and Markdown versions still come with it.

### Known Limitations

- In cards made by v2.x, key numbers, conditions, and outlook lead back to the original entry by entry. The research question, main findings, conclusion, object of study, comparisons, and some of the methods have no stored quote, so an Agent can read them but has to search for the original passage. After you make the card again, every entry carries a quote, or the reason it has none. To do so, click **Task history** in **Current Tasks**, open the paper, click 03, then **Restart from this step**. To give a project the new card, add the paper from the Library again.
- The check of comparisons reads only numbered tables whose caption or header states the condition. It cannot tell in other cases, so compare important numbers with the original.
- When a paper's list of card versions cannot be read, `memo_paper_search` marks the paper `card_unavailable` and `memo_card_entries` answers `CARD_VERSION_NOT_FOUND`.
- While the storage location that holds a passage's original is not connected, every paper search by an Agent builds the project's entry index again and takes longer.
- There is no new version of the test console.
- The installer has no code signature. Windows may show a prompt.

## v3.00 新内容

v3.00 让 Agent 用上你在 Memorive 里的资料。Claude Code、Codex 这样的 Agent 接上以后，能在你的研究项目里找到论文，读它卡片里的一条（一个关键数字、一条局限、一组对比），回到原文核对，答案里的页码点开就是原文那一段；也能替你把论文做成卡片。桌面上能一次处理多篇论文，能在卡片旁边写取舍，每篇论文的旧卡片都留着。

从 v2.01 升级、又在用向量检索的，请先看「升级前请看」第一条。

### 主要变化

#### Agent

- **设置里的「Agent 接入」。** 识别到的 Agent 一行一个开关，打开就接上：Memorive 把自己加进它的 MCP 服务器，也给它装好研究 Skill。命令行版和桌面版都认得，包括 ChatGPT 桌面应用里的 Codex、Claude 桌面应用和 DeepSeek Harness 桌面版。圆点写着这个 Agent 实际看到了什么：等它重新打开、项目里还没有材料、能读到证据。也可以对 Agent 说「把你接入 Memorive」。不再按项目接入。
- **新接入的 Agent 默认能制卡。** 它能读全部项目、导入文献，用你配好的模型做卡片和分析，这会产生模型调用。只想让它读，到「设置 → Agent 接入」换到「高级配置」，点开那一行，「权限」选「只读」。原来的接入保持原来的权限。
- **从回答点开原文。** Agent 先找论文，再读卡片的一条，再回原文核对，最后写出题名、页码和原话。页码是一个链接，在这台电脑上点开，Memorive 打开原文那一段，窗口关着也行。
- **核对一句话。** 给它一句话，它到原文的表里查每个数字，说对得上还是对不上；句子里的条件只写在同一页另一张表的表题里的，会提示这个数属于另一张表。只比数字和字面。
- **叫 Agent 做卡片。** 它导入 PDF、提交处理，用的是你在「当前流程模型映射」里配的模型。还没配过的，Agent 可以问你要不要用这台电脑上已登录的 Codex 来做。没收到回音的任务能按请求号查回，不会重复提交。
- **Agent 交回自己做的卡片。** 每一条都要带论文原话，Memorive 在原文里逐条找，找得到才收成一个卡片版本。收进来的卡没有核对过，你在资料库打开看过、点「采用为当前卡」才算。
- **问得出为什么。** 确认、拒绝、撤回一条知识时可以写理由，Agent 以后能读到当时的理由和你的决定。
- **每个项目自己的检索偏好。** 一次给几篇论文、每篇几段、偏重哪一种、要不要参考最近问过的，每个项目可以各定各的，改过能撤销。
- **回答风格。** Agent 按你在「设置 → 用户」选的风格回答。
- **你在 Zotero 里写的默认不给 Agent。** 高亮、评论和子笔记要在「Agent 接入」的高级配置里打开「Zotero 私注」才给。
- **一份 Agent 指南。** `MEMORIVE_AGENT.md` 在程序文件夹的 `integrations\developer` 里，写着工具怎么用、结果怎么看、每个错误码是什么意思，接上的 Agent 会自己找到它。开发者接口是 1.9.0，1.0.0 起的方法照旧能用。

#### 研究问答和资料库

- **资料库里先看卡片。** 点开一篇，先看到研究问题、主要发现、关键数据和测量条件、局限，每一条都能点开原文，PDF 还能看原页。
- **在卡片旁边写取舍。** 每一条旁边可以写用不用它、为什么，按项目分开。重新做了卡片，同一条还在的，取舍跟过去。
- **卡片版本。** 每张卡是论文的一个版本，旧的能换回来。后来的卡里还有同一条的，编号不变，Agent 记下的引用照样打得开。
- **卡片核对更严。** 新做的卡片，每一条都带上原文引文，带不了的写明原因。比较项写的是一种条件、数却来自另一种条件的同类表，会标成待核，列出两张表的数和表号，不改原文的数字。
- **一次处理多篇。** 「连接与同步」里点「处理多篇资料」，先预览哪些可以处理、哪些已有卡片、每一步用哪家的模型，看过再提交，一次最多 200 篇。
- **找论文或旧回答。** 研究问答顶上一直有一个框，同时找资料库里的论文和以前的回答，不调用模型。
- **资料自动刷新。** 项目连着的文件夹改了，会自动重看一遍；读不了的文件写明原因，旁边有「重试」。

#### Obsidian 和 Zotero 插件

两个插件升到 2.1.0：

- 选中回答里的一句，点「核对数值」，看每个数字在原文哪张表、哪一格。
- 选中一句提交知识草稿，只带上这一句引的来源，草稿能回到原来的回答。

### 这一版拿掉的

- 首页。第一次打开是研究问答，以后回到上次的页面，面板开合也照上次。
- 各处的费用和 Tokens，下面的「计费与用量」面板现在是空的；也不再取汇率。花了多少看服务商的账单。
- 左栏的「模型排行榜」和 AI 近况。
- 找新文献：设置里的「外部数据来源」「接收外部文献」，通知里的「外部文献获取」。
- 研究机会和「准备张力分析」。以前找到的结果还在，周报照旧列出其中的分歧。
- 流程映射里的模型考试和分数，每一步留「测试模型连接」。
- 检索与权重里的期刊与作者指标，消息的星标，「启动时恢复上次界面」「记住面板开合状态」两个开关，资料栏的「刷新索引」按钮。

「检索与权重」和「测试 Windows 通知」只在高级配置里，「允许接入控制台」只在开发者模式里。

### v2.10 的变化

v2.10 没有单独发布，它的改动随 v3.00 一起来。

- **新装只做卡片。** 新装时分析（07）是关的，处理做到卡片就交人工判断（09）。这样处理的论文，在「当前任务」和资料库里写着「基础卡」。
- **以后再给卡片补分析。** 没做分析的论文，点开后「卡片」下面有「补分析」一节，在「一句话问这张卡」里写一个问题。它作为新任务跑 06 到 08，每问一次出一个分析版本，各有自己的 Analysis.md，各自确认。
- **研究问答里的附件可以收进资料库。** 在右边资料栏附件下面点「收进资料库」，它像收件箱里的论文一样做卡片，附件仍留在对话里。没有制卡模型时写着「未制卡」，原文照样可查。
- **自己定自动核查哪些数值。** 在「当前流程模型映射」点 D，在「自动核查」里关掉不要的几种，设「每篇最多自动核查」（1 到 200 项）。

### 升级前请看

- **在用向量检索的，升级后要另外装向量组件。** 安装包不再带它，体积从约 160 MB 降到约 95 MB。在下面下载 `Memorive-3.01-vectors.zip`（约 36 MB），解压到 `Memorive.exe` 所在的文件夹，让 `Memorive-vectors` 文件夹和 `Memorive.exe` 并排，重启就生效。没装时，新处理的论文按文字检索；已经算好的向量和选好的模型都留着。不用向量检索的，不用装。
- **升级前先留一份资料。** 退出 Memorive，把整个资料文件夹复制一份。升级用 v2.00 处理过的 4 篇真实论文试过，中文、英文、日文的都有：卡片都在，原件和处理好的文件没有变，Agent 照常读得到。更大的资料库还没试过。
- 直接用 v3.00 覆盖安装 v2.01，不用先卸载。它照用原来的资料目录，在里面添这些东西：
  - **登记卡片版本。** 第一次正常启动时，Memorive 在后台把已有的卡登记成版本，只做一次，不调用模型。v3.00 以前做的卡不和别的卡对应，条目编号都是新的。放在没连上的存储位置里的卡，等你重新连上那个位置、刷新「资料库」时再登记。
  - **项目照旧用它收的那张卡。** 同一篇论文有了更新的卡，也不会换掉。
  - **条目索引在 Agent 第一次查论文时建。** 项目收进新资料时也会重建。
- 分析（07）保持开着，处理和原来一样；只想做卡片，到「当前流程模型映射」关掉 07。
- 原来让 Agent 读 Zotero 批注和笔记的，升级后要在「Agent 接入」里重新打开。
- 从 v1.03 等旧版升级的，先看 [v2.00 说明](https://github.com/KuchinashiYume/Memorive/releases/tag/v2.00)里的「升级前请看」，那里写的都适用。
- Obsidian 和 Zotero 插件这一版是 2.1.0，要和 v3.00 一起用；浏览器插件没有变。
- 帮助的 PDF 不再随程序安装，软件里的 PDF 按钮打开 GitHub 项目页；网页版和 Markdown 照旧随程序带着。

### 已知限制

- v2.x 做的卡片，关键数字、适用条件和展望能逐条回到原文；研究问题、主要发现、结论、研究对象、比较项和一部分方法没有存引文，Agent 读得到内容，要靠搜索去找原文。重新制卡以后每一条都带引文，带不了的写明原因。做法：在「当前任务」点「历史任务」，打开这篇，点 03，再点「从此步骤重新执行」；项目要换成新卡，把这篇从资料库再加一次。
- 比较项的核对只认有编号的表，条件要写在表题或表头里；其余的认不出来，重要的数字仍要对照原文。
- 一篇论文的卡片版本列表读不出来时，`memo_paper_search` 给这篇标 `card_unavailable`，`memo_card_entries` 报 `CARD_VERSION_NOT_FOUND`。
- 某处原文所在的存储位置没连上时，Agent 每次查论文都会把这个项目的条目索引重建一遍，会慢一些。
- 测试控制台没有新版。
- 安装包没有代码签名，Windows 可能弹出提示。

## v3.00の新機能

v3.00では、Memoriveにある資料をAgentが使えるようになった。接続したClaude CodeやCodexなどのAgentは、研究プロジェクトの論文を探し、カードの項目を一つ（主要な数値、限界、比較）読み、原文に戻って確かめる。回答のページ番号をクリックすると、その箇所の原文が開く。論文のカード作りを頼むこともできる。デスクトップでは、複数の論文をまとめて処理でき、カードの横に取捨を書け、論文ごとの古いカードも残る。

v2.01から更新し、ベクトル検索を使っている場合は、先に「アップグレード前に確認する」の最初の項目を読む。

### 主な変更

#### Agent

- **設定の「Agent 接続」。** 見つかったAgentが1行ずつ並び、それぞれにスイッチがある。オンにすると接続する。MemoriveはそのAgentのMCPサーバーに自分を加え、研究Skillも入れる。コマンドライン版とデスクトップ版の両方を見つけ、ChatGPTデスクトップアプリのCodex、Claudeデスクトップアプリ、DeepSeek Harnessのデスクトップ版も含む。丸は、そのAgentが実際に何を見たかを示す。開き直すのを待っている、プロジェクトに資料がまだない、根拠を読めた、のどれかが出る。Agentに『Memoriveに接続して』と頼んでもよい。プロジェクトごとの接続はなくなった。
- **新しく接続したAgentは、既定でカードを作れる。** すべてのプロジェクトを読み、文献を取り込み、設定済みのモデルでカードと分析を作る。このときモデルを呼び出す。読み取りだけにするには、「設定」→「Agent 接続」で「詳細設定」に切り替え、その行を開き、「権限」で「読み取りのみ」を選ぶ。以前からの接続は元の権限を保つ。
- **回答から原文を開く。** Agentは論文を探し、カードの項目を読み、原文で確かめてから、題名、ページ番号、原文の言葉を書く。ページ番号はリンクで、このPCでクリックするとMemoriveがその箇所の原文を開く。ウィンドウが閉じていても開く。
- **一文を確かめる。** 文を渡すと、原文の表で数値を一つずつ調べ、合うかどうかを答える。文にある条件が同じページの別の表の表題にだけ書かれていれば、その数値は別の表のものだと知らせる。比べるのは数値と語だけである。
- **Agentにカードを作らせる。** PDFを取り込み、「現在のフローモデル割り当て」で設定したモデルで処理に出す。まだ設定がなければ、このPCでログイン済みのCodexを使うかどうかをAgentが尋ねられる。返事が届かなかったタスクは要求番号で探せるので、二重に出すことはない。
- **Agentが作ったカードを戻す。** どの項目にも論文の言葉が要る。Memoriveは原文で一つずつ探し、見つかったときだけカードの版として受け取る。受け取ったカードは未確認で、資料ライブラリで開いて読み、「現在のカードとして採用」をクリックして初めて有効になる。
- **理由を尋ねられる。** 知識を確認、却下、撤回するときに理由を書ける。Agentは後からその理由と決定を読める。
- **プロジェクトごとの検索設定。** 一度に返す論文の数、論文ごとの抜粋の数、使うプリセット、最近の質問を考慮するかを、プロジェクトごとに決められる。変更は取り消せる。
- **回答スタイル。** Agentは「設定」→「ユーザー」で選んだスタイルで答える。
- **Zoteroに自分で書いたものは、既定ではAgentに渡さない。** ハイライト、コメント、子ノートを渡すには、「Agent 接続」の詳細設定で「Zotero のプライベートメモ」をオンにする。
- **Agent向けのガイド。** プログラムフォルダーの`integrations\developer`にある`MEMORIVE_AGENT.md`に、ツールの使い方、結果の読み方、各エラーコードの意味が書いてある。接続したAgentは自分で見つける。開発者APIは1.9.0で、1.0.0以降のメソッドは引き続き使える。

#### 研究チャットと資料ライブラリ

- **資料ライブラリではカードが先に出る。** 論文を開くと、研究課題、主な発見、主要な数値と測定条件、限界が出る。どの項目からも原文を開け、PDFなら元のページも見られる。
- **カードの横に取捨を書く。** 項目ごとに、使うかどうかとその理由を書ける。プロジェクトごとに分かれる。カードを作り直しても、同じ項目が残っていれば取捨もついていく。
- **カードの版。** カードは論文の一つの版になり、古い版に戻せる。後のカードにも同じ項目があればIDは変わらず、Agentが控えた参照も開ける。
- **カードの確認を厳しくした。** 新しく作るカードは、どの項目にも原文の引用が付き、付けられないものには理由を書く。ある条件と書いてある比較項目の数値が、別の条件の同じ形の表から来ていれば、要確認の印を付け、両方の表の数値と番号を示す。原文の数値は変えない。
- **複数の論文をまとめて処理する。** 「接続と同期」で「複数の資料を処理」をクリックする。処理できるもの、すでにカードがあるもの、手順ごとにどの会社のモデルを使うかをプレビューで見てから送る。一度に200本まで。
- **論文や以前の回答を探す。** 研究チャットの上部にいつもある欄で、資料ライブラリの論文と以前の回答を同時に探せる。モデルは呼ばない。
- **資料が自動で更新される。** プロジェクトにつないだフォルダーが変わると、自動で見直す。読めないファイルには理由が出て、横に「再試行」がある。

#### ObsidianとZoteroのプラグイン

2つのプラグインは2.1.0になった。

- 回答の一文を選んで「数値を確認」をクリックすると、数値ごとに原文のどの表のどのセルにあるかが分かる。
- 選んだ一文を知識の下書きとして提出すると、その文が引く出典だけが付く。下書きから元の回答に戻れる。

### このバージョンで外したもの

- ホーム。初めて開くと研究チャットが出て、以後は前回のページに戻る。パネルの開閉も前回のままになる。
- 各所の費用とトークン数。下部の「請求と使用量」パネルは空になり、為替レートも取得しない。使った金額は提供元の請求で確認する。
- 左側の「モデルランキング」と、AIの最新動向。
- 新しい文献を探す機能。設定の「外部データソース」「外部文献を受信」と、通知の「外部文献の取得」。
- 研究の機会と「対立点の分析を準備」。以前に見つけた結果は残り、週報はその食い違いを引き続き挙げる。
- フローの割り当てのモデル試験とスコア。各手順には「モデルの接続を確認」が残る。
- 検索と重みのジャーナルと著者の指標、メッセージのスター、「起動時に前回のページを復元」「パネル状態を記憶」の2つのスイッチ、資料欄の「索引を更新」ボタン。

「検索と重み」と「Windows 通知をテスト」は詳細設定にだけあり、「コンソール接続を許可」は開発者モードにだけある。

### v2.10の変更

v2.10は単独では公開していない。その変更はv3.00に含まれる。

- **新規インストールではカードだけを作る。** 新規インストールでは分析（07）がオフで、処理はカードまで進んで人の確認（09）に回る。こうして処理した論文は、「現在のタスク」と資料ライブラリで「基本カード」と表示される。
- **カードに後から分析を加える。** 分析をしなかった論文は、詳細の「カード」の下に「追加分析」の欄がある。「このカードに一つ質問する」に質問を書くと、新しいタスクとして06〜08が実行される。質問ごとに分析の版ができ、それぞれのAnalysis.mdを別々に確認する。
- **研究チャットの添付を資料ライブラリに入れる。** 右の資料欄で添付の下にある「ライブラリに追加」をクリックする。受信箱の論文と同じようにカードができ、添付は会話に残る。カードを作るモデルがなければ「カード未作成」と出て、原文は読める。
- **自動で確認する数値を選ぶ。** 「現在のフローモデル割り当て」でDを選び、「自動確認」で不要な種類をオフにし、「1 本あたりの自動確認の上限」を設定する（1〜200項目）。

### アップグレード前に確認する

- **ベクトル検索を使っている場合は、更新後にベクトル機能を別に入れる。** インストーラーには含まれなくなり、サイズは約160 MBから約95 MBになった。下の`Memorive-3.01-vectors.zip`（約36 MB）をダウンロードし、`Memorive.exe`のあるフォルダーに展開する。`Memorive-vectors`フォルダーが`Memorive.exe`と並ぶようにして、再起動すると有効になる。入れないときは、新しく処理した論文をテキストで検索する。計算済みのベクトルと選んだモデルは残る。ベクトル検索を使わなければ要らない。
- **更新前にデータをコピーしておく。** Memoriveを終了し、データフォルダー全体をコピーする。v2.00で処理した実際の論文4本（中国語、英語、日本語）で更新を試した。カードはすべて残り、原本と処理済みのファイルは変わらず、Agentもこれまでどおり読めた。それより大きなライブラリではまだ試していない。
- v2.01の上にv3.00をそのままインストールする。先にアンインストールする必要はない。既存のデータフォルダーをそのまま使い、次のものを加える。
  - **カードの版を登録する。** 最初に通常起動したとき、Memoriveが既存のカードをバックグラウンドで版として登録する。一度だけで、モデルは呼ばない。v3.00より前のカードはほかのカードと対応付けず、項目のIDはすべて新しくなる。接続されていない保存場所のカードは、その場所を接続し直して「資料ライブラリ」を更新したときに登録する。
  - **プロジェクトは取り込んだカードを使い続ける。** 同じ論文に新しいカードができても替わらない。
  - **項目の索引は、Agentが最初に論文を探すときに作る。** プロジェクトに資料を取り込んだときにも作り直す。
- 分析（07）はオンのままで、処理は以前と同じになる。カードだけでよければ「現在のフローモデル割り当て」で07をオフにする。
- AgentにZoteroの注釈とノートを読ませていた場合は、更新後に「Agent 接続」でもう一度オンにする。
- v1.03などの旧版からは、先に[v2.00の説明](https://github.com/KuchinashiYume/Memorive/releases/tag/v2.00)の「アップグレード前に確認する」を読む。そこに書いたことはすべて当てはまる。
- ObsidianとZoteroのプラグインはこの版では2.1.0で、v3.00と一緒に使う。ブラウザー拡張機能は変わらない。
- ヘルプのPDFはインストールされなくなり、画面のPDFボタンはGitHubのプロジェクトページを開く。Web版とMarkdownは引き続き同梱する。

### 既知の制限

- v2.xで作ったカードでは、主要な数値、適用条件、展望は項目ごとに原文へ戻れる。研究課題、主な発見、結論、研究対象、比較項目と方法の一部には引用が保存されていないため、Agentは内容を読めるが、原文は検索して探す。カードを作り直すと、どの項目にも引用が付き、付けられないものには理由が書かれる。作り直すには、「現在のタスク」で「タスク履歴」をクリックし、その論文を開き、03をクリックして「このステップから再実行」をクリックする。プロジェクトのカードも新しくするには、資料ライブラリからその論文をもう一度加える。
- 比較項目の確認が読めるのは、番号があり、条件が表題か見出しに書かれた表だけである。それ以外は見つけられないので、重要な数値は原文と照合する。
- 論文のカードの版一覧が読めないとき、`memo_paper_search`はその論文に`card_unavailable`を付け、`memo_card_entries`は`CARD_VERSION_NOT_FOUND`を返す。
- 原文のある保存場所が接続されていない間は、Agentが論文を探すたびにプロジェクトの項目の索引を作り直すため、時間がかかる。
- テストコンソールの新版はない。
- インストーラーにコード署名はない。Windowsに警告が出る場合がある。

## Downloads

| File | Use |
| --- | --- |
| `Memorive-Setup-3.01-x64.exe` (about 95 MB) | Installer, recommended |
| `Memorive-Portable-3.01-x64.zip` (about 93 MB) | Portable package. Extract the whole folder, then run it |
| `Memorive-3.01-vectors.zip` (about 36 MB) | Optional, for vector search only. Extract it into the folder of `Memorive.exe`, so that `Memorive-vectors` stands beside `Memorive.exe`, and restart. It must be of the same version as Memorive |
| `Memorive-3.01-Documentation.zip` | User Guide and design document in Simplified Chinese, English, and Japanese, as PDF, Markdown, and web pages |
| `Memorive-3.01-Expression-Pack.zip` | The author's expression pack, optional. Unzip it, then under **Settings** → **Appearance & Accessibility** → **Expression packs** choose **Install a pack from a folder** and pick the `memorive-classic` folder |
| `Memorive-Obsidian-Companion-2.1.0.zip`, `Memorive-Zotero-Companion-2.1.0.xpi` | Obsidian and Zotero plugins 2.1.0. Install them from **Connections & sync** |
| `Memorive-Research-Skill-3.01.zip` | The memo-research Skill on its own. Memorive already includes it |
| `Memorive-3.01-desktop-source.zip` | Desktop source code, including the research Skill. Third-party dependency source is the same as in v1.02: [Memorive-1.02-third-party-sources.zip](https://github.com/KuchinashiYume/Memorive/releases/download/v1.02/Memorive-1.02-third-party-sources.zip) |
| `Memorive-PDF-3.01-x64.zip` (about 91 MB) | Optional. See Memorive-PDF below |
| `Memorive-PDF-3.01-source.zip` (about 194 MB) | Source code of Memorive-PDF |
| `SHA256SUMS.txt` | Checksums. In PowerShell, run `Get-FileHash -Algorithm SHA256 .\Memorive-Setup-3.01-x64.exe` and compare the result with this file |

## Memorive-PDF (optional)

> A few papers set in old fonts, and some damaged PDFs, are more than Memorive can read by itself. If you meet one, download `Memorive-PDF-3.01-x64.zip`, unpack it anywhere, and open `Memorive-PDF.exe` once. From then on, Memorive uses it for such PDFs. It is a separate program that uses PyMuPDF and is licensed under AGPL-3.0. Its source is `Memorive-PDF-3.01-source.zip`. It is unsigned, so Windows asks once when you first open it. Ordinary papers do not need it.

> 少数用旧字体排的论文，和个别损坏的 PDF，Memorive 自己读不全。遇到了再下载 `Memorive-PDF-3.01-x64.zip`，解压到任意位置，打开一次 `Memorive-PDF.exe`，以后 Memorive 会用它转换这样的 PDF。它是单独的程序，使用 PyMuPDF，按 AGPL-3.0 授权，源码在 `Memorive-PDF-3.01-source.zip`。没有签名，第一次打开时 Windows 会问一次。平常的论文用不到它。

> 古いフォントで組まれた一部の論文や、壊れたPDFの中には、Memorive だけでは読み切れないものがある。必要になったら`Memorive-PDF-3.01-x64.zip`をダウンロードし、好きな場所に展開して`Memorive-PDF.exe`を一度開く。以後、そうしたPDFの変換に使われる。PyMuPDFを使う別のプログラムで、ライセンスはAGPL-3.0、ソースは`Memorive-PDF-3.01-source.zip`にある。署名がないため、最初に開くときにWindowsが一度確認する。普段の論文には必要ない。

## License

From v2.00, Memorive's code is under the MIT License. Versions 1.x keep AGPL-3.0. The test console code in this release is still AGPL-3.0-only. The optional Memorive-PDF is under AGPL-3.0. The artwork in the author's expression pack is not under the MIT License. See `ASSET_NOTICE.md` in the pack.

从 v2.00 起，Memorive 的代码采用 MIT 许可证。v1.x 各版本仍按 AGPL-3.0。这一版测试控制台的代码仍采用 AGPL-3.0-only。可选的 Memorive-PDF 按 AGPL-3.0。作者附带的表情包素材不适用 MIT 许可，见包内的 `ASSET_NOTICE.md`。

v2.00から、MemoriveのコードはMITライセンスである。v1.xはAGPL-3.0のまま。この版のテストコンソールのコードはAGPL-3.0-onlyのまま。任意のMemorive-PDFはAGPL-3.0である。作者の表情パックの素材はMITライセンスの対象外で、パック内の`ASSET_NOTICE.md`を参照する。

## Earlier versions

- [v2.01](https://github.com/KuchinashiYume/Memorive/releases/tag/v2.01): fixes for the known issues of v2.00, English and Japanese interfaces without Chinese text, page numbers in Analysis citations, and connecting a research project to a folder of your own.
- [v2.00](https://github.com/KuchinashiYume/Memorive/releases/tag/v2.00): data stored as files, Agent access to your material, research opportunities and answer versions, storage on other drives, rebuilt Obsidian and Zotero plugins, conversation recording in the browser extension, expression packs and a new PDF engine.
- [v1.03](https://github.com/KuchinashiYume/Memorive/releases/tag/v1.03): the memo-research Skill; the Test Console in three languages.
- [v1.02.01](https://github.com/KuchinashiYume/Memorive/releases/tag/v1.02.01): settings-save and version-parsing fixes.
- [v1.02](https://github.com/KuchinashiYume/Memorive/releases/tag/v1.02): literature discovery, AI Updates, custom CLI connections, multilingual output, conversation archiving and signed updates.
- [v1.01](https://github.com/KuchinashiYume/Memorive/releases/tag/v1.01): first public release, with document processing, Research Chat and model connections.
