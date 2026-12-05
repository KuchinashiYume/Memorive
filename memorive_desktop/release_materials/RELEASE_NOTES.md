# Memorive v2.01

[Windows installer](https://github.com/KuchinashiYume/Memorive/releases/download/v2.01/Memorive-Setup-2.01-x64.exe) · [Portable package](https://github.com/KuchinashiYume/Memorive/releases/download/v2.01/Memorive-Portable-2.01-x64.zip) · [Documentation](https://github.com/KuchinashiYume/Memorive/releases/download/v2.01/Memorive-2.01-Documentation.zip) · [Checksums](https://github.com/KuchinashiYume/Memorive/releases/download/v2.01/SHA256SUMS.txt)

## What's new in v2.01

v2.01 fixes the two known issues of v2.00, removes the Chinese text left in the English and Japanese interface, improves Analysis, and adds a settings entry for connecting a research project to a folder of your own.

### Main Changes

- **Connect a research project to a folder of your own.** Go to **Settings** → **Research Chat & Connections**, select **Advanced Configuration** at the upper right, and open **Memory folder** under **Memory**. On a project's row, click **Project folders**, then **Choose a folder to connect**, for example a code repository. Memo writes `.memorive/project.json` and a marked section in `AGENTS.md`, and in `CLAUDE.md` if the folder uses one. An Agent working in the folder then reads the project's state and conventions first and records its work in Memorive. Memo lists every file it will change and writes only when you click **Connect**. Text outside the markers stays as it was, and **Disconnect** restores the files. See User Guide 8.4.

- **The English and Japanese interface no longer shows Chinese.** These now follow the interface language: the names of the two review reports among a paper's files in the **Library** (the files on disk keep their names), the step descriptions and sample models in **Current Tasks**, the name of the built-in Kaomoji expression pack, the subtitle of a conversation recorded with the browser extension, the thinking-mode hint for CLI models, the reason a model cannot be used for refinement, the **Review passed** tip, model scores from the leaderboards, and several messages in **Settings**. Text joined from parts uses ": " and ", " in English and keeps "：" and "、" in Japanese. English text uses American spelling, such as "canceled" and "recognized".

- **Analysis cites pages and stays on the question.**
  - A citation of a passage from the original shows its pages, such as "p. 4" or "pp. 4–5", in place of "unlocated". Text, web, and Office files have no page numbers, so their citations show no page. Analysis files written before v2.01 keep their text.
  - Analysis asks the model for at most 40 points that answer the question, strongest evidence first, with further places under **Suggested source locations to recheck**. Before this, a local model could copy a paper sentence by sentence into about 300 items and run for over 20 minutes.
  - When Analysis reports what the authors concluded, it keeps their hedges, such as "unlikely" or "we conjecture", in every section, **Risks and uncertainties** included.
  - In a two-column PDF, a sentence that continues at the top of the next column below a table or caption stays in one paragraph, and the table follows it. Papers processed earlier change only when you process them again.

### Fixed

- If the app closed or crashed at the last step after processing a paper, the next start recorded the task as failed, and its Inbox entry stayed **Processing**. The next start now finishes the paper without processing it again.
- An imported API configuration whose key pointed to an empty location outside Memorive showed **Reference missing**, and entering the key again through **Edit** did not restore the connection. The configuration now uses the key you entered, connects, and keeps the other changes you made in **Edit**. Memorive does not write to the other location. The workaround in the v2.00 notes is no longer needed.

### Other Improvements

- The developer API schema lists the permission that `memo.work_report` needs (`work`).
- The English and Japanese design documents use English and Japanese placeholders, including the folder tree in section 10. The design document says where the exam questions come from. User Guide 8.4 again describes connecting a project folder.

### Before Upgrading

- Install v2.01 over v2.00. It uses the v2.00 data folder as it is: nothing is converted, and your settings stay as they were. We tested this upgrade: the data folder, conversations, attached papers, Library and settings were unchanged afterwards.
- If you are upgrading from v1.03 or an earlier version, read **Before Upgrading** in the [v2.00 release notes](https://github.com/KuchinashiYume/Memorive/releases/tag/v2.00) first. Everything there applies.
- The Obsidian and Zotero plugins stay at 2.0.0, and the browser extension is unchanged.

### Unavailable in This Release

- There is no new version of the test console.
- The exam for the Analysis review role is temporarily unavailable because permission to use its questions has not been granted.
- The installer has no code signature. Windows may show a prompt.

## v2.01 新内容

v2.01 修好了 v2.00 的两个已知问题，去掉了英文、日文界面里剩下的中文，改进了文献分析，并在设置里加了把研究项目接到自己文件夹的入口。

### 主要变化

- **研究项目可以接到你自己的文件夹。** 到「设置 → 研究问答与连接」，右上角选「高级配置」，打开「记忆」里的「记忆文件夹」。在项目那一行点「项目文件夹」，再点「选择文件夹接上」，比如选一个代码仓库。memo 在里面写 `.memorive/project.json`，在 `AGENTS.md` 的标记线之间写一段；文件夹用 `CLAUDE.md` 时也写进去。在这个文件夹里干活的 Agent 会先读项目的进度和约定，做完记进 Memorive。memo 先列出要改的每个文件，点「接上」才写。标记线外面的字一个不改，点「解除连接」后文件复原。见指南 8.4。

- **英文、日文界面不再出现中文。** 下面这些改成按界面语言显示：「资料库」里论文文件中的两份核查报告名（磁盘上的文件名不变）、「当前任务」的节点说明和示例模型、内置表情包「颜文字」的名字、用浏览器插件录下的会话的副标题、CLI 模型的思考模式提示、模型不能用来精炼的原因、「复核通过」提示、排行榜上的模型分数，以及设置里的几条提示。拼起来的文字，英文用「: 」「, 」，日文保留「：」「、」。英文统一用美式拼写（canceled、recognized）。

- **文献分析标出页码，只答问到的事。**
  - 引原文段落时，引文里显示页码（如「第 4 页」「第 4–5 页」），不再显示「未定位」。文本、网页和 Office 文件没有页码，引文里就不写页。v2.01 以前写好的 Analysis 文件保持原样。
  - 分析要求模型最多列 40 条回答问题的要点，证据强的在前，其余位置放进「建议回查原文的位置」。以前本机模型会把论文逐句抄成三百来条，跑二十多分钟。
  - 转述作者的结论时，保留作者的推测语气（「不太可能」「我们推测」等），「风险与不确定性」里也一样。
  - 双栏 PDF 里，句子跨到下一栏、下一栏顶上是表格或图注时，句子连成一段，表格放在这段后面。以前处理过的论文要重新处理才会变。

### 已修复

- 一篇论文已经处理完，程序恰好在收尾那一刻退出（关掉或崩溃）时，下次打开会把任务记成失败，收件箱里这一条停在「处理中」。现在下次打开直接收尾，不重新处理。
- 导入的 API 配置的 Key 指向 Memorive 以外的空位置时，配置显示「引用缺失」，点「编辑」重填 Key 也连不上。现在配置改用你填的 Key，能连上，「编辑」里改的其他内容也会保存。原来那个位置 Memorive 不写。v2.00 说明里的补救办法不再需要。

### 其他改进

- 开发者 API 的 schema 补上了 `memo.work_report` 需要的权限（`work`）。
- 英文、日文设计文档里的占位（包括第 10 节的目录结构图）改成各自的语言。设计文档写明了考试题从哪来。指南 8.4 重新写回接项目文件夹的说明。

### 升级前请看

- 直接用 v2.01 安装包覆盖安装 v2.00。v2.01 照用 v2.00 的资料目录，不做转换，设置不变。这种升级实测过：装完后资料目录、对话、附上的论文、资料库和设置都没变。
- 从 v1.03 等旧版升级的，先看 [v2.00 说明](https://github.com/KuchinashiYume/Memorive/releases/tag/v2.00)里的「升级前请看」，那里写的都适用。
- Obsidian 和 Zotero 插件仍是 2.0.0，浏览器插件没变。

### 这一版没有

- 测试控制台没有新版。
- 分析复核岗位的考试暂不可用（题目没有授权）。
- 安装包没有代码签名，Windows 可能弹出提示。

## v2.01 の新機能

v2.01では、v2.00の既知の問題2件を直し、英語と日本語の画面に残っていた中国語をなくし、文献分析を改善した。研究プロジェクトを自分のフォルダーにつなぐ入口を設定に加えた。

### 主な変更

- **研究プロジェクトを自分のフォルダーにつなげる。** 「設定」→「研究チャットと接続」で右上の「詳細設定」を選び、「メモリ」の「メモリフォルダー」を開く。プロジェクトの行で「プロジェクトフォルダー」、続いて「つなぐフォルダーを選ぶ」をクリックし、コードリポジトリなどを選ぶ。Memoはそこに`.memorive/project.json`を書き、`AGENTS.md`のマーカーの間に一節を書く。フォルダーが`CLAUDE.md`を使う場合はそこにも書く。そのフォルダーで作業するAgentは、まずプロジェクトの進み具合と取り決めを読み、作業をMemoriveに記録する。Memoは変更するファイルを一つずつ表示し、「つなぐ」をクリックしたときだけ書き込む。マーカーの外側は変更せず、「接続を解除」すると元に戻る。ユーザーガイド8.4を参照。

- **英語と日本語の画面に中国語が出なくなった。** 次の表示が画面の言語に従う：「ライブラリ」の論文ファイルにある2つの確認レポートの名前（ディスク上のファイル名は変わらない）、「現在のタスク」の手順の説明とサンプルのモデル、内蔵の表情パック「顔文字」の名前、ブラウザー拡張機能で記録した会話のサブタイトル、CLIモデルの思考モードのヒント、モデルを精製に使えない理由、「確認済み」のヒント、ランキングのモデルのスコア、設定のいくつかのメッセージ。部分をつないだ文は、英語では「: 」「, 」を使い、日本語では「：」「、」のままにする。英語はアメリカ式のつづり（canceled、recognized）にそろえた。

- **文献分析がページを示し、問いに答える。**
  - 原文の段落を引用するとき、「位置未特定」ではなくページ（「4 ページ」「4–5 ページ」など）を示す。テキスト、ウェブ、Officeのファイルにはページ番号がないため、ページを示さない。v2.01より前に書いたAnalysisファイルはそのまま残る。
  - 分析ではモデルに、問いに答える要点を最大40件、根拠の強い順に挙げ、残りの箇所を「原文で再確認する箇所」に入れるよう求める。以前はローカルモデルが論文を一文ずつ写して約300件にし、20分以上かかることがあった。
  - 著者の結論を伝えるとき、「可能性は低い」「と推測される」のような著者の推測の言い方を残す。「リスクと不確実性」でも同じ。
  - 2段組みのPDFで、文が次の段に続き、その段の上に表や図表のキャプションがある場合、文を一つの段落につなぎ、表はその後に置く。以前に処理した論文は、処理し直したときに変わる。

### 修正した問題

- 論文の処理が終わり、後処理を完了する直前にアプリを閉じたり、クラッシュしたりすると、次の起動時に失敗として記録され、受信箱の項目は「処理中」のままになっていた。次の起動時に、処理をやり直さずに後処理を完了するようにした。
- 取り込んだAPI設定のキーがMemoriveの外の空の場所を指すと「参照がありません」と表示され、「編集」でキーを入れ直しても接続できなかった。設定は入力したキーを使って接続し、「編集」でのほかの変更も保存されるようにした。元の場所にはMemoriveは書き込まない。v2.00の説明にあった復旧の手順は不要になった。

### その他の改善

- 開発者APIのスキーマに、`memo.work_report`に必要な権限（`work`）を加えた。
- 英語版と日本語版の設計書のプレースホルダー（第10節のフォルダー構成図を含む）を、それぞれの言語にした。設計書に試験問題の出どころを書いた。ユーザーガイド8.4に、プロジェクトフォルダーをつなぐ説明を戻した。

### アップグレード前に確認する

- v2.00の上にv2.01のインストーラーをそのまま実行する。v2.01はv2.00のデータフォルダーをそのまま使い、変換はなく、設定も変わらない。このアップグレードは実際に試し、データフォルダー、会話、添付した論文、資料ライブラリ、設定が変わらないことを確かめた。
- v1.03などの旧版からアップグレードする場合は、先に[v2.00の説明](https://github.com/KuchinashiYume/Memorive/releases/tag/v2.00)の「アップグレード前に確認する」を読む。そこに書いたことはすべて当てはまる。
- ObsidianとZoteroのプラグインは2.0.0のまま、ブラウザー拡張機能も変わらない。

### この版に含まれないもの

- テストコンソールの新版はない。
- Analysisを照合する役割の試験は、問題の許諾がないため一時的に利用できない。
- インストーラーにコード署名はない。Windowsに警告が出る場合がある。

## Downloads

| File | Use |
| --- | --- |
| `Memorive-Setup-2.01-x64.exe` (about 160 MB) | Installer, recommended |
| `Memorive-Portable-2.01-x64.zip` (about 160 MB) | Portable package. Extract the whole folder, then run it |
| `Memorive-2.01-Documentation.zip` | User Guide and design document in Simplified Chinese, English, and Japanese, as PDF, Markdown, and web pages |
| `Memorive-2.01-Expression-Pack.zip` | The author's expression pack, optional. Unzip it, then under **Settings** → **Appearance & Accessibility** → **Expression packs** choose **Install a pack from a folder** and pick the `memorive-classic` folder |
| `Memorive-Obsidian-Companion-2.0.0.zip`, `Memorive-Zotero-Companion-2.0.0.xpi` | Obsidian and Zotero plugins 2.0.0, unchanged. Install them from **Connections & sync** |
| `Memorive-Research-Skill-2.01.zip` | The memo-research Skill on its own. Memorive already includes it |
| `Memorive-2.01-desktop-source.zip` | Desktop source code, including the research Skill. Third-party dependency source is the same as in v1.02: [Memorive-1.02-third-party-sources.zip](https://github.com/KuchinashiYume/Memorive/releases/download/v1.02/Memorive-1.02-third-party-sources.zip) |
| `Memorive-PDF-2.01-x64.zip` (about 91 MB) | Optional. See Memorive-PDF below |
| `Memorive-PDF-2.01-source.zip` (about 195 MB) | Source code of Memorive-PDF |
| `SHA256SUMS.txt` | Checksums. In PowerShell, run `Get-FileHash -Algorithm SHA256 .\Memorive-Setup-2.01-x64.exe` and compare the result with this file |

## Memorive-PDF (optional)

> A few papers set in old fonts, and some damaged PDFs, are more than Memorive can read by itself. If you meet one, download `Memorive-PDF-2.01-x64.zip`, unpack it anywhere, and open `Memorive-PDF.exe` once. From then on, Memorive uses it for such PDFs. It is a separate program that uses PyMuPDF and is licensed under AGPL-3.0. Its source is `Memorive-PDF-2.01-source.zip`. It is unsigned, so Windows asks once when you first open it. Ordinary papers do not need it.

> 少数用旧字体排的论文，和个别损坏的 PDF，Memorive 自己读不全。遇到了再下载 `Memorive-PDF-2.01-x64.zip`，解压到任意位置，打开一次 `Memorive-PDF.exe`，以后 Memorive 会用它转换这样的 PDF。它是单独的程序，使用 PyMuPDF，按 AGPL-3.0 授权，源码在 `Memorive-PDF-2.01-source.zip`。没有签名，第一次打开时 Windows 会问一次。平常的论文用不到它。

> 古いフォントで組まれた一部の論文や、壊れたPDFの中には、Memorive だけでは読み切れないものがある。必要になったら`Memorive-PDF-2.01-x64.zip`をダウンロードし、好きな場所に展開して`Memorive-PDF.exe`を一度開く。以後、そうしたPDFの変換に使われる。PyMuPDFを使う別のプログラムで、ライセンスはAGPL-3.0、ソースは`Memorive-PDF-2.01-source.zip`にある。署名がないため、最初に開くときにWindowsが一度確認する。普段の論文には必要ない。

## License

From v2.00, Memorive's code is under the MIT License. Versions 1.x keep AGPL-3.0. The test console code in this release is still AGPL-3.0-only. The optional Memorive-PDF is under AGPL-3.0. The artwork in the author's expression pack is not under the MIT License. See `ASSET_NOTICE.md` in the pack.

从 v2.00 起，Memorive 的代码采用 MIT 许可证。v1.x 各版本仍按 AGPL-3.0。这一版测试控制台的代码仍采用 AGPL-3.0-only。可选的 Memorive-PDF 按 AGPL-3.0。作者附带的表情包素材不适用 MIT 许可，见包内的 `ASSET_NOTICE.md`。

v2.00から、MemoriveのコードはMITライセンスである。v1.xはAGPL-3.0のまま。この版のテストコンソールのコードはAGPL-3.0-onlyのまま。任意のMemorive-PDFはAGPL-3.0である。作者の表情パックの素材はMITライセンスの対象外で、パック内の`ASSET_NOTICE.md`を参照する。

## Earlier versions

- [v2.00](https://github.com/KuchinashiYume/Memorive/releases/tag/v2.00): data stored as files, Agent access to your material, research opportunities and answer versions, storage on other drives, rebuilt Obsidian and Zotero plugins, conversation recording in the browser extension, expression packs and a new PDF engine.
- [v1.03](https://github.com/KuchinashiYume/Memorive/releases/tag/v1.03): the memo-research Skill; the Test Console in three languages.
- [v1.02.01](https://github.com/KuchinashiYume/Memorive/releases/tag/v1.02.01): settings-save and version-parsing fixes.
- [v1.02](https://github.com/KuchinashiYume/Memorive/releases/tag/v1.02): literature discovery, AI Updates, custom CLI connections, multilingual output, conversation archiving and signed updates.
- [v1.01](https://github.com/KuchinashiYume/Memorive/releases/tag/v1.01): first public release, with document processing, Research Chat and model connections.
