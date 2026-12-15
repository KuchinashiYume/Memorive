# 安装、首次配置与更新 / Installation and updates / インストールと更新

v3.00

## 中文

1. **下载。** 从项目的 [Releases](https://github.com/KuchinashiYume/Memorive/releases) 下载安装包或便携版，再下载同一版的 `SHA256SUMS.txt`，按里面的值核对文件。安装包没有 Windows 代码签名，双击时可能弹出安全提示。
2. **安装。** 欢迎页的地球图标切换中文、English、日本語，第一次装时选的就是 Memorive 的界面语言。「系统检查」列出缺少的 Microsoft 组件，Visual C++ 选 **x64**，装好后点「重新检查」。选一个文件夹，程序放在里面的 `App`，资料放在 `Data`，也可以分开放。便携版要整个文件夹一起解压、一起搬。
3. **配模型。** 在设置里添加自己的 API、命令行工具或本地模型，再到「当前流程模型映射」给每一步选模型。先用一篇熟悉的论文，对照原文看卡片和引用。
4. **向量组件（可选）。** 用向量检索才要装。下载同一版的 `Memorive-<版本>-vectors.zip`，解压到 `Memorive.exe` 所在的文件夹，让 `Memorive-vectors` 文件夹和 `Memorive.exe` 并排，重启生效。没装时按文字检索。
5. **更新。** 到「设置 → 关于与版本」检查并下载更新，再点「退出后更新」；也可以直接运行新的安装包，不用先卸载。更新前先做完正在跑的任务，退出 Memorive，把整个资料文件夹复制一份。装了向量组件的，更新后换成同一版的组件。没有装成时，用「打开恢复助手」退回原来的版本。从 v1.03 等旧版升级没有测试过。
6. **卸载。** 在 Windows 的“设置 → 应用”里卸载。卸载只删程序，资料都留着，页面上列着它们在哪几处。

使用指南、设计文档、许可与隐私说明都在「设置 → 关于与版本」。报告问题时写明版本、系统、怎么做的和看到的提示，不要上传整个资料文件夹、密钥和私人内容。

## English

Choose the final installer or complete portable directory from the project's Releases and obtain SHA256SUMS from the same release. Match filenames and hashes; integrity checks and publisher signatures are different. Publish these update instructions only after they match the accepted final program.

1. On a fresh installation, use the inline globe control on the welcome screen to choose 中文, English or 日本語; no separate language dialog is required. The native prerequisite screen also offers this control when WebView2 is missing. Follow System Check, install **x64** Visual C++ if needed, then recheck.
2. Confirm the application and data folders. With no prior configuration, installation language becomes the first-launch default; reused data keeps its existing settings. Keep Memorive.exe, _internal and adjacent resources together in a portable directory.
3. Add your own API, CLI or local model, then select workflow models. Start with a familiar document and check its source, card, answer and citations. Packages should contain no author's private account, literature or session data.
4. For the original v1.01, first run Memorive.Update.exe from the target release and identify the existing installation and data folder. Do not uninstall first. Later, check and download in Settings → About and Version, review notes and size, and choose Update after exit. Open the assistant, exit the current instance normally, then reopen memo after the assistant finishes and check the result. A mismatched delta may use a full package instead; trust or identity failures must stop the update.
5. Finish running work and back up important material first. Read data-compatibility and recovery instructions. Application rollback is not permission to overwrite newer research records with an old backup. Afterwards confirm the version, original data location, models and recent conversations.

First-party installation and maintenance screens support three languages. Windows UAC, system pickers and Microsoft installers follow their own language settings. A temporary maintenance language does not change existing memo content-language settings. Removing the application and deleting research data are separate decisions.

Settings → About and Version includes localized guides, design and license/privacy notices. Report versions, system, reproduction steps and redacted errors; do not upload an entire data directory or credentials.

## 日本語

プロジェクトの Releases から最終公開版のインストーラーまたは完全なポータブルフォルダーを選び、同じ版の SHA256SUMS を取得します。ファイル名とハッシュを確認してください。同一性の確認と発行者の電子署名は別です。更新手順は最終プログラムの検証後に対応を確認して公開します。

1. 新規インストールでは、ようこそ画面内の地球アイコンで中文、English、日本語を選びます。言語専用のポップアップは開きません。WebView2 がない場合のネイティブ前提確認画面にも入口があります。システムチェックに従い、Visual C++ は **x64** を選んで、導入後に再確認します。
2. プログラムとデータの保存先を確認します。設定がない場合は選択言語を初回の既定値とし、既存データでは設定を保持します。ポータブル版は Memorive.exe、_internal と周辺ファイルを一緒に保持してください。
3. 自分の API、CLI、ローカルモデルと処理モデルを設定します。まず内容を知っている一つの資料で原文、カード、回答、引用を確認します。配布物に作者の私的なアカウント、文献、会話データを含めません。
4. 従来の v1.01 では対象版と同時に配布される Memorive.Update.exe を使い、既存のプログラムとデータの場所を特定します。先にアンインストールしないでください。以後は設定の「バージョン情報」で確認・取得し、説明と容量を確認して「終了後に更新」を選びます。アシスタントを開き、現在のインスタンスを通常の操作で終了し、完了後に memo を開き直して確認します。差分が合わない場合は完全パッケージを使えますが、署名・識別の失敗は回避せず停止します。
5. 実行中の作業を終え、重要な資料をバックアップします。データ互換性と復旧手順を読み、旧プログラムへの復帰を理由に新しい研究記録を古いバックアップで上書きしないでください。更新後は版、元のデータ保存先、モデル、最近の会話を確認します。

独自のインストール・保守画面は三言語に対応します。Windows UAC、システムの選択画面、Microsoft のインストーラーはそれぞれの言語規則に従います。保守中の一時的な言語選択は既存の memo の内容言語を変えません。アプリの削除と研究データの削除は別の操作です。

設定のバージョン情報に三言語のガイド、設計、ライセンス・プライバシー説明があります。不具合報告では版、環境、再現手順と機密情報を除いたエラーを伝え、資料フォルダー全体や認証情報は送らないでください。
