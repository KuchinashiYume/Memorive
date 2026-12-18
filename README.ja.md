<h1><img src="docs/images/readme/memorive-logo.svg" alt="Memorive" width="320"></h1>

出典を確かめ、前の作業を引き継げるローカルの研究作業台。

[English](README.md) · [简体中文](README.zh-CN.md) · [日本語](README.ja.md)

### [⬇ Windows版Memoriveをダウンロード](https://github.com/KuchinashiYume/Memorive/releases/download/v3.01/Memorive-Setup-3.01-x64.exe)

v3.01 · Windows 10 22H2 / Windows 11 · x64 · 約95 MB · [ほかのダウンロード](#31-ダウンロード) · [使用ガイド](memorive_desktop/product/desktop/help/ja-JP/manual.md) · [設計文書](memorive_desktop/product/desktop/help/ja-JP/design.md) · [問題の報告](https://github.com/KuchinashiYume/Memorive/issues)

紹介動画：[YouTube](https://www.youtube.com/watch?v=4xAiyLU-H48) · [bilibili](https://www.bilibili.com/video/BV1oEkpz2E1x/)　使用ガイド動画：[YouTube](https://www.youtube.com/watch?v=k6wvgojGXss) · [bilibili](https://www.bilibili.com/video/BV1oEkpz2E1x/?p=2)

## アップグレード前に確認する

**v2.01から更新し、ベクトル検索を使っている場合は、更新後にベクトル機能を別に入れる。** インストーラーには含まれなくなった。ダウンロードと入れ方は[3.1](#31-ダウンロード)を参照する。入れないときは、新しく処理した論文をテキストで検索する。計算済みのベクトルと選んだモデルは残る。

新しいインストーラーをそのまま実行すれば更新できる。先にアンインストールする必要はない。更新前にMemoriveを終了し、データフォルダー全体をコピーしておく。

**v2.00以降に更新したデータフォルダーは、v1.03などの旧版では読み込めない。** 旧版からの更新もテストしていないため、新しいバージョンを入れ直すことを勧める。旧版を使い続ける場合は、バックアップを別のデータフォルダーに復元する。

## 概要

Memoriveはローカルの研究作業台である。プロジェクトの資料を整理して比較し、引用から出典を確かめ、確認した結論を次の研究に残せる。論文、ウェブページ、AIとの会話を取り込むと原本が残る。AIが文献カードと会話の精製結果にまとめ、必要なら分析レポートも書く。カードと分析には、どの原文の何ページ、どの箇所に基づくかが記される。回答の引用を開けば原文を確認できる。確かめた結論は知識ベースに保存され、次の検索や質問の際に原文と一緒に使える。

**Agentでの利用。** 接続したClaude CodeやCodexなどのAgentは、資料から論文を探し、カードの項目を一つ読み、原文に戻って確かめる。回答のページ番号をクリックすると、その箇所の原文が開く。論文をカードにすることもできる。許可すれば、プロジェクトの進捗や取り決め、未決の事項を読み書きし、前の作業を続けられる（ベータ版）。

資料と設定はPCに保存する。プロジェクト、会話、知識はデータフォルダー内にある普通のファイルで、直接開ける。モデルはクラウドAPI、PCでログイン済みのコマンドラインツール、ローカルモデルから選べる。クラウドモデルを選んだ工程では、その提供元に関連する内容を送る。

![図1　Memoriveの研究サイクル](docs/images/readme/ja-JP/research-loop.png)

*図1　Memoriveの研究サイクル。資料が周囲から入り、読む、整える、確かめる、残すを経る。確認した知識はサイクルに戻る。*

## 1 はじめに

研究で得たものは散らばりやすい。PDFはフォルダーに、読書ノートはノートアプリに、AIとの議論で出た案は会話履歴に残る。時間がたつと、結論は覚えていても、出典や確認したかどうかを思い出せない。AIは資料をすばやく読んで要約できる。出力から出典をたどれなくなると、研究で使うのも次に続きを進めるのも難しい。

Memoriveは、出典の確認と作業の引き継ぎを重視する。カード、分析、回答は原文の位置とつながり、いつでも開いて確認できる。人が確かめた結論は知識ベースに保存する。次の検索で原文と一緒に見つかり、そこから研究を続けられる。AIは読み、整理し、答える。何を残すかは人が判断する。一つの課題で何本もの論文を繰り返し比較し、ノートを取り、異なるAIに質問する学生や研究者に向いている。

## 2 資料がたどる流れ

取り込んだ資料が使える知識になるまで、読む、整える、確かめる、残すの4段階を通る（図2）。

![図2　資料の処理フロー](docs/images/readme/ja-JP/research-flow.png)

*図2　資料の処理フロー。確認済みの知識は検索に戻り、その後の質問に使われる。*

**読む。** 「受信箱」に資料を取り込む。プレビューで確認してから処理する時期を決める。研究チャットにPDF、画像、Word、Markdown、TXTを直接追加し、そのまま質問することもできる。「ライブラリに追加」を選ぶと、受信箱の論文と同じようにカードが作られる。Zotero、Obsidian、フォルダーの論文は、まとめて選んで処理できる。PC内のCodexとClaude Codeの会話や、拡張機能で記録したWeb上の会話は、「セッション管理」でまとめて扱う。要点、決定事項、やることに整理できる。

**整える。** 処理すると、変換後と整形後の全文Markdownが二つ、文献カードが一つできる。設定で分析をオンにすると、分析レポートもできる。新規インストールでは分析は初期設定でオフ、旧版からの更新では以前の設定のままになる。カードだけの論文は、07をオンにすると、資料ライブラリの「追加分析」でそのカードに質問を一つすると、分析が一つ加わり、別に確認する。カードには研究対象、方法、主要な数値、結果、限界を記録し、どの項目からも原文を開ける。横に自分の取捨を書け、作り直した論文の古いカードも残る。レポートはカードをもとに解釈を示す。処理は九つの工程に分かれ、エラーが出た工程からやり直せる。分析なしと確認の省略は「現在のタスク」と「資料ライブラリ」に表示される。ファイルの欠落は「現在のタスク」と「資料ライブラリ」に、受け渡しの失敗は「現在のタスク」に表示される。

**確かめる。** 一つの会話で複数の文献を選び、方法、標本の条件、結果、限界を比較できる。新しい会話は既定でプロジェクト全体を検索する。その会話に加えた資料のみに絞ることもできる。回答の引用をクリックすると、原文の該当箇所とページ番号または行番号が出る。数字や結論に根拠があるか、原文で確かめる（図3）。

![図3　回答の引用を開くと原文の出典が表示される](docs/images/readme/ja-JP/open-citation.jpg)

*図3　回答の引用を開くと原文の出典が表示される。図の論文は実演用の架空の論文である。*

**残す。** 研究チャットが保存する候補を出す。主張、適用範囲、引用を確かめてから知識ベースに加える。その後の質問ではこの背景も使える（図4）。確認、却下、撤回のときに理由を書いておけば、後から調べられる。研究記録、会話の精製、日次・週次・月次レポートで進捗を振り返る。

![図4　確認済みの結論を知識ベースに保存すると、次の回答の根拠になる](docs/images/readme/ja-JP/knowledge.jpg)

*図4　確認済みの結論を知識ベースに保存すると、次の回答の根拠になる。図の論文は実演用の架空の論文である。*

原文、各バージョン、生成結果は別々に保存する。検索で資料を探し、確認では原文を基準とする。各部の構成と実装は[設計文書](memorive_desktop/product/desktop/help/ja-JP/design.md)を参照する。

## 3 クイックスタート

![図5　Memoriveの研究チャット](docs/images/readme/ja-JP/chat.jpg)

*図5　Memoriveの研究チャット。左にプロジェクトと会話、右に引用付きの回答がある。図の論文は実演用の架空の論文である。*

### 3.1 ダウンロード

初回はインストーラーをダウンロードする。ほかのファイルは必要に応じて選ぶ。

| 用途 | ダウンロード |
| --- | --- |
| Memoriveをインストールする（推奨） | [Memorive-Setup-3.01-x64.exe](https://github.com/KuchinashiYume/Memorive/releases/download/v3.01/Memorive-Setup-3.01-x64.exe) |
| インストールせず使う | [完全版のポータブルパッケージ](https://github.com/KuchinashiYume/Memorive/releases/download/v3.01/Memorive-Portable-3.01-x64.zip)。フォルダー全体を展開して実行する |
| ベクトル機能（任意） | [Memorive-3.01-vectors.zip](https://github.com/KuchinashiYume/Memorive/releases/download/v3.01/Memorive-3.01-vectors.zip)、約36 MB。ベクトル検索を使うときだけ必要。`Memorive.exe`のあるフォルダーに展開し、`Memorive-vectors`フォルダーが`Memorive.exe`と並ぶようにして、再起動すると有効になる。Memoriveと同じバージョンのものを使う |
| ドキュメント | [簡体字中国語、英語、日本語のPDF、Markdown、Web版](https://github.com/KuchinashiYume/Memorive/releases/download/v3.01/Memorive-3.01-Documentation.zip) |
| 紹介動画 | [YouTube](https://www.youtube.com/watch?v=4xAiyLU-H48) · [bilibili](https://www.bilibili.com/video/BV1oEkpz2E1x/) · [HTML](https://github.com/KuchinashiYume/Memorive/releases/download/v2.00/Memorive-2.00-Promo.html)（1ファイル。ブラウザーで開くと再生できる） |
| 使用ガイド動画 | [YouTube](https://www.youtube.com/watch?v=k6wvgojGXss) · [bilibili](https://www.bilibili.com/video/BV1oEkpz2E1x/?p=2) |
| 作者の表情パック（任意） | [ダウンロード](https://github.com/KuchinashiYume/Memorive/releases/download/v3.01/Memorive-3.01-Expression-Pack.zip)して展開し、「設定」→「外観とアクセシビリティ」→「表情パック」→「フォルダーから表情パックをインストール」で`memorive-classic`フォルダーを選ぶ。素材はMITライセンスの対象外で、パック内の`ASSET_NOTICE.md`を参照する。同梱の顔文字パックCiallo～(∠・ω< )⌒☆はダウンロード不要 |
| ブラウザー拡張機能 | Memoriveに同梱。「設定」→「会話精製設定」→「ウェブ記録」でブラウザーを接続する |
| Obsidian / Zoteroプラグイン（2.1.0） | Memoriveに同梱。「設定」→「研究チャット」→「資料の取り込み元」でインストールする。単独のダウンロード：[Obsidianプラグイン](https://github.com/KuchinashiYume/Memorive/releases/download/v3.01/Memorive-Obsidian-Companion-2.1.0.zip) · [Zoteroプラグイン](https://github.com/KuchinashiYume/Memorive/releases/download/v3.01/Memorive-Zotero-Companion-2.1.0.xpi) · [インストール手順](memorive_desktop/integrations/README.ja.md) |
| 研究用Skill（単独で使う） | [memo-research Skill](https://github.com/KuchinashiYume/Memorive/releases/download/v3.01/Memorive-Research-Skill-3.01.zip) |
| 古いフォントの論文（任意） | Memorive-PDF。[v3.01のリリースページ](https://github.com/KuchinashiYume/Memorive/releases/tag/v3.01)からダウンロードする。古いフォントで組まれた一部の論文や壊れたPDFを読み切るのに使う。普段の論文には不要。ライセンスはAGPL-3.0 |
| ソースコード | [v3.01デスクトップ版ソース](https://github.com/KuchinashiYume/Memorive/releases/download/v3.01/Memorive-3.01-desktop-source.zip)（研究用Skillを含む） · [サードパーティー依存関係のソース](https://github.com/KuchinashiYume/Memorive/releases/download/v1.02/Memorive-1.02-third-party-sources.zip)（約592 MB） |
| チェックサム | [SHA256SUMS.txt](https://github.com/KuchinashiYume/Memorive/releases/download/v3.01/SHA256SUMS.txt) |

旧版は[リリースページ](https://github.com/KuchinashiYume/Memorive/releases)にある。GitHubが自動で付けるSource codeの圧縮ファイルに入っているのはソースコードだけである。インストールには上の表のインストーラーを使う。

### 3.2 インストール

1. Windows 10 22H2以降、またはWindows 11（x64）が必要である。
2. インストーラーを実行する。Windowsのコード署名がないため、セキュリティの警告が出る場合がある。ファイルを確かめるには、PowerShellで`Get-FileHash -Algorithm SHA256 .\Memorive-Setup-3.01-x64.exe`を実行し、`SHA256SUMS.txt`の値と比べる。
3. インストーラーの「システム確認」に、不足しているコンポーネント（.NET Framework 4.8、WebView2 Runtime、Visual C++ v14 x64）が出る。案内に従ってインストールする。Pythonは内蔵されている。
4. プログラムとデータを入れるフォルダーを選ぶ。別々の場所も指定できる。初回起動後に「設定」→「文書と外部表示」でデータの保存先を確かめる。

### 3.3 モデルを接続する

まず次のいずれかを設定する。

- **API。**「設定」→「モデルサービスと API」で「追加」をクリックし、提供元とキーを入力する。公式APIではアドレスを入力しない。中継や自分のサービスでは、API形式を選び、アドレスを入力する。保存後にモデル一覧を読み込んで選ぶ。検証に通ったら使い道を割り当てる。
- **コマンドラインツール。** ターミナルでCodexやClaude Codeなどをインストールし、ログインする。「設定」→「CLI 接続」で選択し、検証する。
- **ローカルモデル。** Ollamaなどのローカルサービスを起動する。「設定」→「ローカルモデル」で自動検出するか、アドレスを入力してモデル一覧を読み込む。

手順ごとに別のモデルを使える。画像を読む手順では画像対応モデルを選ぶ。APIの利用枠やコマンドラインツールの契約は自分で用意する。

### 3.4 初めて使う

1. 「現在のフローモデル割り当て」で作成と確認に使うモデルを選ぶ。ベクトル化は初期設定でオフ。オフのままでも論文の処理とテキスト検索ができる。オンにするには、先にベクトル機能を入れる（3.1）。分析も初期設定でオフで、処理はカードまで。分析レポートが必要なら07を選んでオンにし、モデルを選ぶ。
2. よく知っている論文を「受信箱」にドラッグする。「現在のタスク」で進捗を見る。
3. 「資料ライブラリ」でCardを開き、原文と比べて正確か確認する。分析した論文はAnalysisも確認する。カードだけの論文は、07をオンにして「追加分析」に質問を書くと、分析が加わる。
4. 新しい研究会話を作って文献を追加する。『この2本の文献の方法、サンプルの条件、主な限界を比べ、それぞれ出典を示す』など、具体的に質問する。
5. 引用を開いて原文を確かめる。合っていれば、結論を知識ベースに加える。

図入りの詳しい手順は「設定」→「バージョン情報」→「ユーザーガイド」で読める。[インストールと初回設定](memorive_desktop/INSTALL.md)、[使用ガイド](memorive_desktop/product/desktop/help/ja-JP/manual.md)、使用ガイド動画もある。

## 4 モデル、データ、拡張機能

**モデル。** 公式API、OpenAI互換API、中継サービス、PCでログイン済みのコマンドラインツール、Ollamaなどのローカルサービスに対応する。ベクトル化、Card生成、Analysis、確認、定期レポートには別々のモデルを選べる。

**データと費用。** 資料と設定はローカルに保存する。クラウドモデル、ウェブの読み取り、外部検索を使うと、関連する内容を選んだサービスへ送る。機密性の高い資料にはローカルモデルを使える。APIキーはWindowsの資格情報マネージャーに保存し、設定ファイルには入らない。スクリーンショット、ログ、エクスポートを共有する前に内容を確認する。Memoriveは費用を表示しない。使った金額は提供元の請求で確認する。

**拡張機能。**

- **ブラウザー拡張機能。** ChatGPT、Claude、Gemini、DeepSeek、Kimiなどで表示している会話を記録し、Memoriveの「セッション管理」に取り込む。Edge、Chrome、Braveに対応する。
- **ObsidianとZoteroのプラグイン。** ノートや文献項目を接続する。検索や質問ができ、回答の一文を選んで数値を確かめられ、結果をノートに書き戻せる。
- **memo-research Skill。** CodexやClaude CodeなどのAgentに論文を読ませる。結果を研究チャットに戻せる。Skillだけでも使える。
- **Agentに資料を使わせる。**「設定」→「Agent 接続」でスイッチをオンにする。Codex、Claude Code、Claude DesktopなどのAgentの、コマンドライン版とデスクトップ版に対応する。Agentは論文を探し、カードと原文を読み、一文の数値を確かめられる。自分で作ったカードを戻すこともでき、採用するかどうかは自分で決める。新しく接続したAgentは、既定ですべてのプロジェクトを読み、文献を取り込み、設定済みのモデルでカードを作る。このときモデルを呼び出す。読み取りだけにするには、詳細設定で権限を「読み取りのみ」にする。Zoteroに自分で書いたハイライト、コメント、ノートは既定では渡さない。スイッチはいつでもオフにできる。
- **表情パック。** 画面とデスクトップアシスタントの表情には表情パックを使う。顔文字のCialloを同梱している。作者が別のパックも用意しており、必要に応じてダウンロードできる（3.1）。手順に従って自作することもできる。

## 5 制限

Memoriveの一番の課題は、実際の利用環境でのテストがまだ足りないことである。機能が多く、使う資料や進め方も人によって異なる。作者1人で確かめられる範囲には限りがある。問題や提案は[kuchinashiyume01@Gmail.com](mailto:kuchinashiyume01@Gmail.com)または[GitHub Issues](https://github.com/KuchinashiYume/Memorive/issues)へ送る。

現在はWindows版のみである。OCR結果、モデルの回答、引用には誤りがありうる。引用を開き、原文で判断する。ブラウザー拡張機能は表示された内容だけを記録するため、長い会話は記録中にスクロールする。インストーラーにコード署名はない。

## 6 関連プロジェクトと謝辞

文献の構造解析はDatalabの[Marker](https://github.com/datalab-to/marker)を参考にした。特に文書の分割と、表やレイアウト構造の保持を参考にしている。作者と貢献者に感謝する。ローカル解析にMarkerを選ぶこともできる。実行環境とモデルの重みは別途設定し、それぞれのライセンスに従う。利用または参照した全プロジェクトとWebサイトは、ヘルプサイトの「このプロジェクトについて」→「謝辞」にある。

## 7 開発と変更

作者はClaudeとアーキテクチャを、GPTと今後の方向性を議論した。OpenAI CodexとAnthropic Claude Codeがプロジェクト独自のコードをすべて作成し、改良を重ねた（モデルはOpenAI ChatGPT 5.5–6.2 Sol、Anthropic Claude Opus 4.8–5.5）。作者は要件、製品設計、受け入れテストを担当した。

コードは自由に変更できる。変更前に[開発ガイド](memorive_desktop/DEVELOPING.md)（英語）を読む。コードの配置、実行できるサンプル、変更後に実行するテストが載っている。リポジトリのテストコンソールは、ビルドしたMemoriveを一時データ領域で起動し、問題の再現や機能確認に使う。終了後は一時データを消去し、本番データはそのまま残す。実モデルを呼ぶテストでは先に同意を求め、費用がかかる場合がある。[テストコンソールの使い方](memorive_console/README.md)を参照する。ソースからのビルドは[ビルド手順](memorive_desktop/BUILDING.md)を参照する。

## ライセンス

プロジェクトのコードはv2.00から[MITライセンス](LICENSE)を採用する。v1.xの各リリースは引き続きAGPL-3.0-onlyである。適用範囲は[ライセンスの説明](memorive_desktop/LICENSING.md)を参照する。テストコンソールのコードはこの版もAGPL-3.0-onlyである。任意のMemorive-PDFはAGPL-3.0である。作者の表情パックの素材はMITライセンスの対象外で、パック内の`ASSET_NOTICE.md`を参照する。

画面とデスクトップアシスタントの表情には顔文字を使う。表情パックは[素材に関する声明](memorive_desktop/ASSET_NOTICE.md)、サードパーティーのコンポーネントは[サードパーティーに関する通知](memorive_desktop/THIRD_PARTY_NOTICES.md)を参照する。

## フィードバック

使い方の質問、バグ報告、機能の提案は[GitHub Issues](https://github.com/KuchinashiYume/Memorive/issues)へ送る。Memoriveのバージョンと再現手順を書き、スクリーンショットやログからAPIキーと個人情報を取り除く。非公開のフィードバック、セキュリティ上の問題、素材の権利に関する連絡は[kuchinashiyume01@Gmail.com](mailto:kuchinashiyume01@Gmail.com)に送る。

## バージョン履歴

- **v3.01**：v3.00で受信箱に加わった「処理済み」の一覧を外した。渡した論文はこれまでどおり「現在のタスク」で見て、終わると「タスク履歴」に移る。v3.00の上にそのままインストールでき、データもそのまま使える。
- **v3.00**：Agentがカードの項目を一つずつ読み、原文を開き、一文を確かめ、カードを作り、作ったカードを戻せるようになった。設定のスイッチ一つでAgentを接続でき、デスクトップ版にも対応する。資料ライブラリではカードが先に出て、取捨を書き、古いカードに戻せる。複数の論文をまとめて処理できる。新規インストールは既定でカードだけを作る。ベクトル機能は別のダウンロードになり、インストーラーは4割小さくなった。ホーム、モデルランキング、研究の機会、費用の表示をなくした。
- **[v2.01](https://github.com/KuchinashiYume/Memorive/releases/tag/v2.01)**：v2.00の既知の問題2件を直し、英語と日本語の画面に残っていた中国語をなくした。文献分析を改善し、研究プロジェクトを自分のフォルダーにつなぐ入口を設定に加えた。v2.00のデータフォルダーをそのまま使う。
- **[v2.00](https://github.com/KuchinashiYume/Memorive/releases/tag/v2.00)**：データをデータフォルダー内の普通のファイルとして保存するようになった。ObsidianとZoteroのプラグイン、会話の精製を作り直し、ブラウザー拡張機能は記録方式に変更した。表情パック、別ドライブへの資料の保存、Agentによる作業の引き継ぎ（ベータ版）を追加した。モデルランキングはEpoch AIとLMArenaに替え、ライセンスはMITに変更した。アップグレード前に資料と設定をバックアップする。
- **[v1.03](https://github.com/KuchinashiYume/Memorive/releases/tag/v1.03)**：memo-research Skillを追加した。Agentが読んだ論文を研究チャットに直接追加でき、現在の質問をAgentに渡すこともできる。テストコンソールは簡体字中国語、英語、日本語に対応し、確認と結果のページ、共有用の要約が加わった。
- **[v1.02.01](https://github.com/KuchinashiYume/Memorive/releases/tag/v1.02.01)**：設定の保存とバージョン検出を修正した。
- **[v1.02](https://github.com/KuchinashiYume/Memorive/releases/tag/v1.02)**：文献発見、AIの最新動向、カスタムCLI、多言語出力、会話のアーカイブ、署名付き更新。
- **[v1.01](https://github.com/KuchinashiYume/Memorive/releases/tag/v1.01)**：初の公開版。論文処理、研究チャット、モデル接続を提供した。
