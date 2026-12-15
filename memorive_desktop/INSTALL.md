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

1. **Download.** Get the installer or the portable package from the project's [Releases](https://github.com/KuchinashiYume/Memorive/releases), then `SHA256SUMS.txt` of the same version, and check the file against its value there. The installer has no Windows code signature, so you may see a security prompt.
2. **Install.** The globe icon on the welcome page switches between 中文, English, and 日本語. On a first installation, this also sets the interface language of Memorive. **System check** lists missing Microsoft components. Choose **x64** for Visual C++, then click **Check again**. Choose a folder: the program goes in its `App` and your data in its `Data`, or use separate locations. Extract and move the portable package as a whole folder.
3. **Set up models.** In Settings, add your own API, command-line tool, or local model. Then choose a model for each step in **Workflow Model Mapping**. Start with a paper you know well, and compare its card and citations with the original.
4. **Vector component (optional).** You need it only for vector search. Download `Memorive-<version>-vectors.zip` of the same version and extract it into the folder of `Memorive.exe`, so that the `Memorive-vectors` folder stands beside `Memorive.exe`, then restart. Without it, Memorive searches by text.
5. **Update.** Check for and download an update in **Settings** → **About & version**, then click **Update after exit**. You can also run the new installer directly, without uninstalling first. Before updating, let running tasks finish, exit Memorive, and make a copy of the whole data folder. If you have the vector component, replace it with the one of the same version afterward. If the update fails, use **Open recovery assistant** to return to the previous version. Upgrading from v1.03 or an earlier version has not been tested.
6. **Uninstall.** Uninstall it in Windows under Settings → Apps. This removes only the program. Your data stays, and the page lists where it is.

The User Guide, the design document, and the license and privacy notes are in **Settings** → **About & version**. When you report a problem, include the version, your system, the steps, and the message you saw. Do not upload your whole data folder, keys, or private content.

## 日本語

1. **ダウンロード。** プロジェクトの[Releases](https://github.com/KuchinashiYume/Memorive/releases)からインストーラーまたはポータブル版を取得し、同じバージョンの`SHA256SUMS.txt`の値とファイルを照合する。インストーラーにはWindowsのコード署名がないため、セキュリティの警告が出る場合がある。
2. **インストール。** 「ようこそ」の地球のアイコンで中文、English、日本語を切り替える。初回は、ここで選んだ言語がMemoriveの画面の言語になる。「システム確認」に不足しているMicrosoftのコンポーネントが出る。Visual C++は**x64**を選び、入れたら「再確認」をクリックする。フォルダーを一つ選ぶと、プログラムはその中の`App`、データは`Data`に入る。別々の場所にもできる。ポータブル版はフォルダー全体を展開し、移すときもフォルダーごと移す。
3. **モデルを設定する。** 設定で自分のAPI、コマンドラインツール、ローカルモデルを追加し、「現在のフローモデル割り当て」で手順ごとにモデルを選ぶ。まずよく知っている論文で、カードと引用を原文と比べる。
4. **ベクトル機能（任意）。** ベクトル検索を使うときだけ必要になる。同じバージョンの`Memorive-<バージョン>-vectors.zip`をダウンロードし、`Memorive.exe`のあるフォルダーに展開する。`Memorive-vectors`フォルダーが`Memorive.exe`と並ぶようにして、再起動すると有効になる。入れないときはテキストで検索する。
5. **更新。** 「設定」→「バージョン情報」で更新を確認してダウンロードし、「終了後に更新」をクリックする。新しいインストーラーを直接実行してもよく、先にアンインストールする必要はない。更新前に実行中のタスクを終え、Memoriveを終了し、データフォルダー全体をコピーしておく。ベクトル機能を入れている場合は、更新後に同じバージョンのものに替える。うまくいかなかったときは「復元アシスタントを開く」で元のバージョンに戻す。v1.03などの旧版からの更新はテストしていない。
6. **アンインストール。** Windowsの「設定」→「アプリ」で行う。削除されるのはプログラムだけで、データは残る。画面にデータの場所が出る。

使用ガイド、設計文書、ライセンスとプライバシーの説明は「設定」→「バージョン情報」にある。問題を報告するときは、バージョン、システム、手順、表示されたメッセージを書く。データフォルダー全体、キー、私的な内容は送らない。
