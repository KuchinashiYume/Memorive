# Memorive v3.00 preview

[Windows installer](https://github.com/KuchinashiYume/Memorive/releases/download/v3.00/Memorive-Setup-3.00-x64.exe) · [Portable package](https://github.com/KuchinashiYume/Memorive/releases/download/v3.00/Memorive-Portable-3.00-x64.zip) · [Documentation](https://github.com/KuchinashiYume/Memorive/releases/download/v3.00/Memorive-3.00-Documentation.zip) · [Checksums](https://github.com/KuchinashiYume/Memorive/releases/download/v3.00/SHA256SUMS.txt) 〔待定：预览版的标签名和文件名，打包后补〕

## What's new in v3.00 preview

In v3.00 preview, an Agent is the main way to read your papers. An Agent such as Claude Code or Codex finds a paper in your research project, reads one entry of its card (a key number, a limitation, a comparison), and reads it back in the paper. Memorive ships a one-page guide that tells the Agent how. On the desktop, you paste the ids the Agent gives and Memorive opens the same place in the paper.

### Main Changes

- **Agent Access in Settings.** Settings has a new section, **Agent Access**. Each Agent found has a switch. Turned on, the Agent reads every project, Memorive adds itself to the Agent's MCP servers, and the research Skill is installed for it. Access is no longer given per project, and the project menu no longer has **Agent access**. **Hand to an Agent** goes to the Agents connected; with several, choose one from its menu. Advanced Configuration sets each Agent's permission, and Developer Mode shows every access entry as JSON. In the list of Agents, Cursor is now Grok Build and Gemini CLI is replaced by Antigravity. **Research Chat & Connections** in Settings is now **Research Chat**.
- **A one-page guide for Agents.** The guide is `MEMORIVE_AGENT.md`, in `integrations\developer` of the program folder, beside `Memorive.exe`. Connect the Agent in **Settings** → **Agent Access** (User Guide 8.2): click **Find agents** and turn on the Agent's switch, or tell the Agent "Connect yourself to Memorive". Then hand the guide to the Agent, for example: "Follow MEMORIVE_AGENT.md and tell me under what condition the 5.71% in Table 3 was measured." A connected Agent also finds the guide by itself: `memo_capabilities` names it. The guide gives the order of the tools (`memo_paper_search`, `memo_card_entries`, `memo_read_card_entry`, `memo_read_entry_evidence`), how to tell a result read back in the paper from one read only in the card, and what each error code means. It grants no access and holds no keys. The developer API is now 1.1.0, and the tools of 1.0.0 still work.

- **Check on the desktop what the Agent found.** The Agent ends its answer with one line of ids: `project: …, paper_id: …, card_version_id: …, entry_id: …, anchor_id: …`. In **Research Chat**, open a conversation of the same project and paste the line into the field at the top of **Citations** on the right (**Paste the ids an Agent gave to open the source**). The entry opens at its place in the paper, with the card's quote in bold and the value of a table cell underlined. A dot says whether the quote was found, with the word on hover. If the project holds only the card, Memorive says the paper was not read. The field also takes the ids as JSON or inside a sentence.

- **Reading cards layer by layer is the Agent's work.** Research Chat has no view that steps from a paper to its entries and to their places. The Agent finds the paper and the entry, and the desktop opens the one entry the Agent names.

- **Each card is a version of its paper, and its entries keep their ids.** Each card a task delivers becomes a version of the paper (version 1, version 2, …). A key number, a limitation, or a comparison in the card is an entry. A later card that keeps the entry keeps its id, so ids an Agent gave still open the entry after the paper is made into a card again. The versions are kept in `library\card_versions` of the data folder. Paper folders and task files stay as they are.

### Removed in This Version

These entries are gone from the interface. The code and existing results remain.

- **Model Rankings** in the left bar, and AI updates on Home.
- Finding new literature: the **External Data Sources** and **Receive External Literature** sections of Settings, and **Literature Retrieval** in notifications.
- Research opportunities: their entry in Research Chat and their settings.
- **Prepare comparison** in the Citations panel of Research Chat.
- **Recent research interests** in Research Chat settings, and the interest boost and journal and author metrics in Retrieval & Weights.
- Model exams and their scores in Workflow Model Mapping. Each step keeps **Test model connection**.
- Message stars.
- The switches **Restore Last Page at Startup** and **Remember Panel State**. Memorive now always opens on the last page, with panels as you left them.

**Retrieval & Weights** and **Test Windows Notification** are only in Advanced Configuration. **Allow Console Access** is only in Developer Mode.

### Changes from v2.10

v2.10 was not released on its own. Its changes come with v3.00 preview.

- **New installations make cards only.** Analysis (07) is off in a new installation, so processing stops at the card and goes to your review (09). A paper processed this way shows **Base card** in **Current Tasks**, the Inbox and the Library.
- **Ask an analysis of a card later.** A paper processed without analysis has **Ask an analysis** below **Card** in its details. Write one question in **Ask the card one question**. It runs 06 to 08 as a new task, and each question makes an analysis version with its own Analysis.md, which you confirm on its own.
- **Keep an attachment in the Library.** Under a file attached in Research Chat, select **Add to library** in the materials panel. It gets a card like a paper from the Inbox and stays in the conversation. Without a model to make the card it shows **No card yet**, and the original can still be read.
- **The card comes first in the Library.** A paper's card opens in the right panel with its research question, main findings, key numbers with their conditions, and limitations, each with the places in the paper it comes from. The other fields are under **More fields**.
- **Choose which numbers are checked automatically.** In **Workflow Model Mapping**, select D. Under **Automatic checks**, turn off the kinds you do not want and set **Automatic checks per paper at most** (1 to 200).

### Before Upgrading

- Install v3.00 preview over v2.01 or v2.10, without uninstalling first. It uses the existing data folder and adds to it:
  - **Card versions are registered.** At the first normal start, Memorive registers the cards you already have as versions, once, in the background, without asking a model. Each card is read from its task's files and checked against its hash. A card made before v3.00 is not matched to any other card, so its entries get new ids. A card in a storage location that is not connected is registered when you refresh the **Library** after connecting the location again.
  - **Each project keeps the card it holds.** A research project reads the version of the card it took in. A newer card of the same paper does not replace it.
  - **The entry index is built when an Agent first searches.** A project's index of card entries is built the first time an Agent searches its papers (`memo_paper_search`), and again when the project takes in material or the workspace is rebuilt.
- From v2.01, analysis (07) stays on and processing works as before. For cards only, turn off 07 in **Workflow Model Mapping**.
- If you are upgrading from v1.03 or an earlier version, read **Before Upgrading** in the [v2.00 release notes](https://github.com/KuchinashiYume/Memorive/releases/tag/v2.00) first. Everything there applies.
- 〔待定：Obsidian、Zotero 插件和浏览器插件的版本〕

### Known Limitations

- The upgrade was tested with a sample v2.10 data folder: one sample paper with two cards, one project, and one Agent, started twice and rebuilt twice. Cards from real libraries have not been tested yet.
- When a paper's list of card versions cannot be read, `memo_paper_search` marks the paper `card_unavailable` and `memo_card_entries` answers `CARD_VERSION_NOT_FOUND`. How such a paper is given, with `card_version_id` empty, is not settled and may change in the full release.
- Each `memo_paper_search` first checks whether the project's entry index must be built again. When nothing changed it writes nothing but reads the files again. While the text of a place is in a storage location that is not connected, every search builds the project's index again.
- There is no new version of the test console.
- The installer has no code signature. Windows may show a prompt.

## v3.00 预览版新内容

v3.00 预览版里，读论文的主入口是 Agent。Claude Code、Codex 这样的 Agent 在你的研究项目里找到论文，读它卡片里的一个条目（一个关键数字、一条局限、一组对比），再回到原文核对。Memorive 随附一页指南，告诉 Agent 怎么做。在桌面上，把 Agent 给的编号贴进来，就能打开原文里的同一处。

### 主要变化

- **设置里的「Agent 接入」。** 设置新加「Agent 接入」分区：识别到的 Agent 一行一个开关，打开后它能读全部项目，Memorive 把自己加进它的 MCP 服务器，也给它装好研究 Skill。不再按项目接入，项目菜单里也不再有「接入 Agent」。「交给 Agent」交给接上的 Agent，接了几个就点开选一个。高级配置里给每个 Agent 选权限，开发者模式是全部接入的 JSON。Agent 名单里 Cursor 改叫 Grok Build，Gemini CLI 换成 Antigravity。设置里的「研究问答与连接」改名「研究问答」。
- **一页 Agent 指南。** 指南是 `MEMORIVE_AGENT.md`，在程序目录的 `integrations\developer` 里，和 `Memorive.exe` 在一起。在「设置 → Agent 接入」接上 Agent（指南 8.2）：点「识别本机 Agent」，打开它那一行的开关；也可以对 Agent 说「把你接入 Memorive」。然后把指南交给 Agent，比如说：「按 MEMORIVE_AGENT.md 的说明，查一下表 3 里 5.71% 那条是在什么条件下测的。」接上的 Agent 也能自己找到指南：`memo_capabilities` 会告诉它在哪。指南写了工具的调用顺序（`memo_paper_search`、`memo_card_entries`、`memo_read_card_entry`、`memo_read_entry_evidence`），怎样分清回原文核对过的结果和只在卡片里读到的结果，以及每个失败码是什么意思。指南本身不授权，也不含密钥。开发者接口升到 1.1.0，1.0.0 的工具照旧可用。

- **在桌面上核对 Agent 查到的。** Agent 的回答末尾有一行编号：`project: …, paper_id: …, card_version_id: …, entry_id: …, anchor_id: …`。在「研究问答」里打开同一个项目的对话，把这行贴进右边「引用」顶上的框（「贴 Agent 给的编号，回到原文」）。条目打开在原文里的位置：卡片引的原句加粗，表格里的那个值加下划线。圆点表示原句找没找到，鼠标停上去显示文字。项目里只有卡片时，会说没读原文。框里也可以贴 JSON 格式的编号，或夹在一句话里的编号。

- **一层层读卡片交给 Agent。** 研究问答里没有从论文逐层点到条目、再点到原文位置的界面。找论文、找条目是 Agent 的事，桌面打开 Agent 点名的那一条。

- **每张卡是论文的一个版本，条目的编号跟着走。** 任务交付的每张卡都成为这篇论文的一个版本（第 1 版、第 2 版……）。卡片里的一个关键数字、一条局限或一组对比是一个条目。后来的卡保留了这个条目，编号就不变，所以论文重新制卡后，Agent 以前给的编号还能打开这一条。版本存在资料目录的 `library\card_versions` 里。论文文件夹和任务的文件保持原样。

### 这一版拿掉的

界面上拿掉了下面这些入口，代码和已有的结果还留着：

- 左栏的「模型排行榜」，首页的 AI 近况。
- 找新文献：设置里的「外部数据来源」「接收外部文献」两个分区，通知里的「外部文献获取」。
- 研究机会：研究问答里的入口和它的设置。
- 研究问答引用栏里的「准备张力分析」。
- 研究问答设置里的「近期研究兴趣」，检索与权重里的兴趣加成、期刊与作者指标。
- 流程映射里的模型考试和分数；每一步留「测试模型连接」。
- 消息的星标。
- 「启动时恢复上次界面」「记住面板开合状态」两个开关：现在总是回到上次的页面，面板开合也照上次。

「检索与权重」和「测试 Windows 通知」只在高级配置里，「允许接入控制台」只在开发者模式里。

### v2.10 的变化

v2.10 没有单独发布，它的改动随 v3.00 预览版一起来。

- **新装只做卡片。** 新装时分析（07）是关的，处理做到卡片就交人工判断（09）。这样处理的论文，在「当前任务」、收件箱和资料库里写着「基础卡」。
- **以后再给卡片补分析。** 没做分析的论文，点开后「卡片」下面有「补分析」一节，在「一句话问这张卡」里写一个问题。它作为新任务跑 06 到 08，每问一次出一个分析版本，各有自己的 Analysis.md，各自确认。
- **研究问答里的附件可以收进资料库。** 在右边资料栏附件下面点「收进资料库」，它像收件箱里的论文一样做卡片，附件仍留在对话里。没有制卡模型时写着「未制卡」，原文照样可查。
- **资料库里先看卡片。** 点开一篇，右边先显示卡片：研究问题、主要发现、关键数值和测量条件、局限，每条都能点开原文出处。其余字段收在「更多字段」里。
- **自己定自动核查哪些数值。** 在「当前流程模型映射」点 D，在「自动核查」里关掉不要的几种，设「每篇最多自动核查」（1 到 200 项）。

### 升级前请看

- 直接用 v3.00 预览版覆盖安装 v2.01 或 v2.10，不用先卸载。它照用原来的资料目录，在里面添这些东西：
  - **登记卡片版本。** 第一次正常启动时，Memorive 在后台把已有的卡登记成版本，只做一次，不调模型。每张卡从它的任务文件里读，按哈希核对。v3.00 以前做的卡不和别的卡对应，条目编号都是新的。放在没连上的存储位置里的卡，等你重新连上那个位置、刷新「资料库」时再登记。
  - **项目照旧用它收的那张卡。** 研究项目读的是它当初收进来的那张卡对应的版本，同一篇论文有了更新的卡也不会换掉。
  - **条目索引在 Agent 第一次查时建。** 一个项目的卡片条目索引，在 Agent 第一次在这个项目里查论文（`memo_paper_search`）时建；项目收进新资料、研究资料重建时也会重建。
- 从 v2.01 升级的，分析（07）保持开着，处理和原来一样；只想做卡片，到「当前流程模型映射」关掉 07。
- 从 v1.03 等旧版升级的，先看 [v2.00 说明](https://github.com/KuchinashiYume/Memorive/releases/tag/v2.00)里的「升级前请看」，那里写的都适用。
- 〔待定：Obsidian、Zotero 插件和浏览器插件的版本〕

### 已知限制

- 升级只用一份 v2.10 的样本资料目录测过：一篇样本论文、两张卡、一个项目、一个 Agent，启动两次，重建两次。真实资料库里的卡还没测。
- 一篇论文的卡片版本列表读不出来时，`memo_paper_search` 给这篇标 `card_unavailable`，`memo_card_entries` 报 `CARD_VERSION_NOT_FOUND`。这种论文怎样给出（`card_version_id` 为空）还没定，正式版可能会改。
- 每次 `memo_paper_search` 都先判断这个项目的条目索引要不要重建。没有变化时不重写，但会再读一遍文件。某处原文所在的存储位置没连上时，每次查都会把整个项目的索引重建一遍。
- 测试控制台没有新版。
- 安装包没有代码签名，Windows 可能弹出提示。

## v3.00 プレビュー版の新機能

v3.00 プレビュー版では、論文を読む主な入口がAgentになる。Claude CodeやCodexなどのAgentが研究プロジェクトの論文を探し、そのカードの項目（重要な数値、限界、比較）を一つ読み、原文に戻って確かめる。Memoriveには、その手順をAgentに伝える1ページのガイドが付く。デスクトップでは、Agentが示したIDを貼ると、原文の同じ箇所が開く。

### 主な変更

- **設定の「Agent 接続」。** 設定に「Agent 接続」が加わった。見つかったAgentが1行ずつ並び、それぞれにスイッチがある。オンにするとAgentはすべてのプロジェクトを読め、MemoriveはそのAgentのMCPサーバーに自分を加え、研究Skillも入れる。プロジェクトごとの接続はなくなり、プロジェクトのメニューの「Agent アクセス」もなくなった。「Agent に任せる」は接続したAgentに渡し、複数あればメニューから選ぶ。詳細設定でAgentごとの権限を選び、開発者モードではすべてのアクセスをJSONで見られる。Agentの一覧では、CursorがGrok Buildになり、Gemini CLIはAntigravityに替わった。設定の「研究チャットと接続」は「研究チャット」になった。
- **Agent向けの1ページのガイド。** ガイドは`MEMORIVE_AGENT.md`で、プログラムフォルダーの`integrations\developer`、`Memorive.exe`と同じ場所にある。Agentは「設定」→「Agent 接続」で接続する（ユーザーガイド8.2）。「Agent を検出」をクリックし、そのAgentの行のスイッチをオンにする。Agentに「Memoriveに接続して」と頼んでもよい。そのうえでガイドをAgentに渡し、たとえば「MEMORIVE_AGENT.mdに従って、表3の5.71%がどの条件で測られたか調べて」と頼む。接続済みのAgentはガイドを自分で見つけることもできる。`memo_capabilities`がその場所を示す。ガイドには、ツールを呼ぶ順序（`memo_paper_search`、`memo_card_entries`、`memo_read_card_entry`、`memo_read_entry_evidence`）、原文で確かめた結果とカードだけで読んだ結果の見分け方、各エラーコードの意味が書いてある。ガイド自体は権限を与えず、キーも含まない。開発者APIは1.1.0になり、1.0.0のツールはこれまでどおり使える。

- **Agentが見つけたものをデスクトップで確かめる。** Agentは回答の最後に、IDを1行で示す：`project: …, paper_id: …, card_version_id: …, entry_id: …, anchor_id: …`。「研究チャット」で同じプロジェクトの会話を開き、右の「引用」の上にある欄（「Agent が示した ID を貼ると原文を開きます」）にこの行を貼る。項目が原文の該当箇所で開き、カードが引いた原文は太字、表のセルの値には下線が付く。点は原文が見つかったかどうかを示し、マウスを重ねると言葉が出る。プロジェクトにカードしかない場合は、原文を読んでいないと表示する。この欄には、JSON形式のIDや、文の中に書かれたIDも貼れる。

- **カードを階層ごとにたどるのはAgentの仕事。** 研究チャットには、論文から項目へ、項目から原文の箇所へと順にたどる画面はない。論文と項目を探すのはAgentで、デスクトップはAgentが示した一つの項目を開く。

- **カードは論文のバージョンになり、項目のIDは引き継がれる。** タスクが届けたカードは、それぞれその論文のバージョン（第1版、第2版……）になる。カードの重要な数値、限界、比較の一つ一つが項目である。後のカードがその項目を残していればIDは変わらないため、論文のカードを作り直した後も、Agentが前に示したIDでその項目を開ける。バージョンはデータフォルダーの`library\card_versions`に保存される。論文フォルダーとタスクのファイルはそのまま残る。

### このバージョンで外したもの

次の入口を画面から外した。コードと既存の結果は残っている。

- 左側の「モデルランキング」と、ホームのAIの最新動向。
- 新しい文献の受信：設定の「外部データソース」「外部文献を受信」の2つの分類と、通知の「外部文献の取得」。
- 研究の機会：研究チャットの入口とその設定。
- 研究チャットの引用欄の「対立点の分析を準備」。
- 研究チャット設定の「最近の研究関心」と、検索と重みの関心による加点、ジャーナルと著者の指標。
- フローの割り当てのモデル試験とスコア。各手順には「モデルの接続を確認」が残る。
- メッセージのスター。
- 「起動時に前回のページを復元」「パネル状態を記憶」の2つのスイッチ。今は常に前回のページに戻り、パネルの開閉も前回のままになる。

「検索と重み」と「Windows 通知をテスト」は詳細設定にだけあり、「コンソール接続を許可」は開発者モードにだけある。

### v2.10 の変更

v2.10は単独では公開していない。その変更はv3.00 プレビュー版に含まれる。

- **新規インストールではカードだけを作る。** 新規インストールでは分析（07）がオフで、処理はカードまで進んで人の確認（09）に回る。こうして処理した論文は、「現在のタスク」、受信箱、ライブラリで「基本カード」と表示される。
- **カードに後から分析を追加する。** 分析をしなかった論文は、詳細の「カード」の下に「追加分析」の欄がある。「このカードに一つ質問する」に質問を一つ書く。新しいタスクとして06〜08が実行され、質問ごとに分析の版ができる。版ごとにAnalysis.mdがあり、それぞれ確認する。
- **研究チャットの添付をライブラリに残せる。** 右の資料欄で添付の下にある「ライブラリに追加」を選ぶ。受信箱の論文と同じようにカードが作られ、添付は会話に残る。カードを作るモデルがない場合は「カード未作成」と表示され、原文は読める。
- **ライブラリではカードが先に出る。** 論文を開くと、右の欄にカードが表示される。研究課題、主な発見、重要な数値と測定条件、限界があり、それぞれ原文の出典を開ける。その他の項目は「その他の項目」にまとめてある。
- **自動で確認する数値を選べる。** 「現在のフローモデル割り当て」でDを選び、「自動確認」で不要な種類をオフにし、「1 本あたりの自動確認の上限」を設定する（1〜200項目）。

### アップグレード前に確認する

- v2.01またはv2.10の上にv3.00 プレビュー版のインストーラーをそのまま実行する。先にアンインストールする必要はない。既存のデータフォルダーをそのまま使い、次のものを加える。
  - **カードのバージョンを登録する。** 最初に通常起動したとき、Memoriveは既存のカードをバックグラウンドでバージョンとして登録する。登録は一度だけで、モデルは使わない。各カードはそのタスクのファイルから読み、ハッシュで照合する。v3.00より前に作ったカードはほかのカードと対応付けないため、項目のIDはすべて新しくなる。接続されていない保存場所にあるカードは、その場所を接続し直して「ライブラリ」を更新したときに登録する。
  - **プロジェクトは取り込んだカードを使い続ける。** 研究プロジェクトは、取り込んだカードに対応するバージョンを読む。同じ論文に新しいカードができても置き換わらない。
  - **項目のインデックスは、Agentが最初に検索したときに作る。** プロジェクトのカード項目のインデックスは、Agentがそのプロジェクトで最初に論文を検索したとき（`memo_paper_search`）に作る。プロジェクトに資料を取り込んだときや研究資料を再構築したときにも作り直す。
- v2.01からの更新では分析（07）はオンのままで、処理は以前と同じになる。カードだけでよければ「現在のフローモデル割り当て」で07をオフにする。
- v1.03などの旧版からアップグレードする場合は、先に[v2.00の説明](https://github.com/KuchinashiYume/Memorive/releases/tag/v2.00)の「アップグレード前に確認する」を読む。そこに書いたことはすべて当てはまる。
- 〔待定：Obsidian、Zotero 插件和浏览器插件的版本〕

### 既知の制限

- アップグレードは、v2.10のサンプルデータフォルダー（サンプル論文1本、カード2枚、プロジェクト1つ、Agent 1つ）で、2回起動し2回再構築して確かめた。実際のライブラリのカードではまだ試していない。
- 論文のカードのバージョン一覧が読めないとき、`memo_paper_search`はその論文に`card_unavailable`を付け、`memo_card_entries`は`CARD_VERSION_NOT_FOUND`を返す。このような論文をどう示すか（`card_version_id`が空の場合）はまだ決まっておらず、正式版で変わる可能性がある。
- `memo_paper_search`は毎回、まずプロジェクトの項目インデックスを作り直す必要があるか判断する。変化がなければ書き直さないが、ファイルは読み直す。原文のある保存場所が接続されていない間は、検索のたびにプロジェクトのインデックス全体を作り直す。
- テストコンソールの新版はない。
- インストーラーにコード署名はない。Windowsに警告が出る場合がある。

## Downloads

| File | Use |
| --- | --- |
| `Memorive-Setup-3.00-x64.exe` (about 〔待定〕 MB) | Installer, recommended |
| `Memorive-Portable-3.00-x64.zip` (about 〔待定〕 MB) | Portable package. Extract the whole folder, then run it |
| `Memorive-3.00-Documentation.zip` | User Guide and design document in Simplified Chinese, English, and Japanese, as PDF, Markdown, and web pages |
| `Memorive-3.00-Expression-Pack.zip` | The author's expression pack, optional. Unzip it, then under **Settings** → **Appearance & Accessibility** → **Expression packs** choose **Install a pack from a folder** and pick the `memorive-classic` folder |
| `Memorive-Obsidian-Companion-〔待定〕.zip`, `Memorive-Zotero-Companion-〔待定〕.xpi` | Obsidian and Zotero plugins 〔待定：版本〕. Install them from **Connections & sync** |
| `Memorive-Research-Skill-3.00.zip` | The memo-research Skill on its own. Memorive already includes it |
| `Memorive-3.00-desktop-source.zip` | Desktop source code, including the research Skill. Third-party dependency source is the same as in v1.02: [Memorive-1.02-third-party-sources.zip](https://github.com/KuchinashiYume/Memorive/releases/download/v1.02/Memorive-1.02-third-party-sources.zip) |
| `Memorive-PDF-3.00-x64.zip` (about 〔待定〕 MB) | Optional. See Memorive-PDF below |
| `Memorive-PDF-3.00-source.zip` (about 〔待定〕 MB) | Source code of Memorive-PDF |
| `SHA256SUMS.txt` | Checksums. In PowerShell, run `Get-FileHash -Algorithm SHA256 .\Memorive-Setup-3.00-x64.exe` and compare the result with this file |

## Memorive-PDF (optional)

> A few papers set in old fonts, and some damaged PDFs, are more than Memorive can read by itself. If you meet one, download `Memorive-PDF-3.00-x64.zip`, unpack it anywhere, and open `Memorive-PDF.exe` once. From then on, Memorive uses it for such PDFs. It is a separate program that uses PyMuPDF and is licensed under AGPL-3.0. Its source is `Memorive-PDF-3.00-source.zip`. It is unsigned, so Windows asks once when you first open it. Ordinary papers do not need it.

> 少数用旧字体排的论文，和个别损坏的 PDF，Memorive 自己读不全。遇到了再下载 `Memorive-PDF-3.00-x64.zip`，解压到任意位置，打开一次 `Memorive-PDF.exe`，以后 Memorive 会用它转换这样的 PDF。它是单独的程序，使用 PyMuPDF，按 AGPL-3.0 授权，源码在 `Memorive-PDF-3.00-source.zip`。没有签名，第一次打开时 Windows 会问一次。平常的论文用不到它。

> 古いフォントで組まれた一部の論文や、壊れたPDFの中には、Memorive だけでは読み切れないものがある。必要になったら`Memorive-PDF-3.00-x64.zip`をダウンロードし、好きな場所に展開して`Memorive-PDF.exe`を一度開く。以後、そうしたPDFの変換に使われる。PyMuPDFを使う別のプログラムで、ライセンスはAGPL-3.0、ソースは`Memorive-PDF-3.00-source.zip`にある。署名がないため、最初に開くときにWindowsが一度確認する。普段の論文には必要ない。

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
