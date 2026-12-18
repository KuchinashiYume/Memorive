# Memorive v3.01 — publishing notes / 发布说明 / 公開手順

Project: https://github.com/KuchinashiYume/Memorive

Releases: https://github.com/KuchinashiYume/Memorive/releases

Issues: https://github.com/KuchinashiYume/Memorive/issues

## Assets / 附件 / 添付ファイル

| File | English | 中文 | 日本語 |
| --- | --- | --- | --- |
| `Memorive-Setup-3.01-x64.exe` | Installer | 安装包 | インストーラー |
| `Memorive-Portable-3.01-x64.zip` | Portable package | 便携包 | ポータブル版 |
| `Memorive-3.01-vectors.zip` | Vector component | 向量组件 | ベクトル機能 |
| `Memorive-3.01-Documentation.zip` | Documentation | 文档包 | ドキュメント |
| `Memorive-3.01-Expression-Pack.zip` | The author's expression pack | 作者表情包 | 作者の表情パック |
| `Memorive-Obsidian-Companion-2.1.0.zip` | Obsidian plugin | Obsidian 插件 | Obsidianプラグイン |
| `Memorive-Zotero-Companion-2.1.0.xpi` | Zotero plugin | Zotero 插件 | Zoteroプラグイン |
| `Memorive-Research-Skill-3.01.zip` | memo-research Skill | memo-research Skill | memo-research Skill |
| `Memorive-3.01-desktop-source.zip` | Desktop source | 桌面源码 | デスクトップ版のソース |
| `Memorive-PDF-3.01-x64.zip` | Memorive-PDF program | Memorive-PDF 程序 | Memorive-PDFのプログラム |
| `Memorive-PDF-3.01-source.zip` | Memorive-PDF source | Memorive-PDF 源码 | Memorive-PDFのソース |
| `SHA256SUMS.txt` | Checksums of all files above | 上面全部文件的校验值 | 上記の全ファイルのチェックサム |

## 中文

这是发布步骤，本身不上传。保留已有仓库和旧版本历史，只提交核对过的公开源码，不导入私有工作区、沙盒或运行记录。标签是 v3.01。README 默认英文，另有中文和日文。

Release 正文用 PUBLIC_RELEASE.md。附件按上表，每个单独上传。安装包、便携包和向量组件要出自同一次构建：Memorive 启动时核对向量组件每个文件的哈希，对不上就不加载。

v3.01 不发更新索引和签名（`memorive-update.json`、`.sig`），也没有差分包。从 v3.00 或 v2.01 升级，是下载新安装包直接装在旧版上，资料目录和设置照用；用向量检索的，再装向量组件。从 v1.03 等旧版升级，先看 v2.00 发布说明的「升级前请看」。`product/desktop/update_release.json` 的 `release_authorized` 保持 false。

第三方依赖源码沿用 v1.02 的 `Memorive-1.02-third-party-sources.zip`：要求附源码的依赖版本没有变。Memorive-PDF 按 AGPL-3.0，源码在它自己的源码包里。作者表情包的素材不适用 MIT，见包内的 `ASSET_NOTICE.md`。

上传后从真实下载地址取回每个文件，和 `SHA256SUMS.txt` 对一遍。旧版的附件不覆盖。

## English

These are the publishing steps; they do not upload anything. Keep the existing repository and release history. Commit only the reviewed public source, without private workspace history, sandboxes or run records. The tag is v3.01. English is the default README, with Chinese and Japanese versions.

Use PUBLIC_RELEASE.md as the Release text. Upload each asset in the table above separately. The installer, the portable package and the vector component must come from one build: at startup, Memorive checks the hash of every file of the vector component and does not load it when one differs.

v3.01 publishes no update index or signature (`memorive-update.json`, `.sig`) and no delta packages. To upgrade from v3.00 or v2.01, download the new installer and install it over the earlier version; the data folder and settings are used as they are. Those who use vector search then install the vector component. To upgrade from v1.03 or an earlier version, read **Before Upgrading** in the v2.00 release notes first. `release_authorized` in `product/desktop/update_release.json` stays false.

Third-party dependency source stays the v1.02 `Memorive-1.02-third-party-sources.zip`: the versions of the dependencies that require source have not changed. Memorive-PDF is under AGPL-3.0; its source is in its own source package. The artwork in the author's expression pack is not under the MIT License; see `ASSET_NOTICE.md` in the pack.

After uploading, download every file from its published address and compare it with `SHA256SUMS.txt`. Do not replace the assets of earlier releases.

## 日本語

これは公開の手順で、これ自体はアップロードしない。既存のリポジトリと公開履歴を残し、確認済みの公開ソースだけをコミットする。私的な作業履歴、サンドボックス、実行記録は取り込まない。タグはv3.01。READMEは英語が既定で、中国語版と日本語版がある。

リリースの本文にはPUBLIC_RELEASE.mdを使う。添付ファイルは上の表のとおりで、1つずつアップロードする。インストーラー、ポータブル版、ベクトル機能は同じビルドのものを使う。Memoriveは起動時にベクトル機能の全ファイルのハッシュを照合し、合わなければ読み込まない。

v3.01では更新情報と署名（`memorive-update.json`、`.sig`）を公開せず、差分パッケージもない。v3.00やv2.01からは、新しいインストーラーをダウンロードして旧版の上にインストールする。データフォルダーと設定はそのまま使われる。ベクトル検索を使う場合は、続けてベクトル機能を入れる。v1.03などの旧版からは、先にv2.00の説明の「アップグレード前に確認する」を読む。`product/desktop/update_release.json`の`release_authorized`はfalseのままにする。

サードパーティー依存関係のソースはv1.02の`Memorive-1.02-third-party-sources.zip`を使う。ソースの添付が必要な依存関係の版は変わっていない。Memorive-PDFはAGPL-3.0で、ソースは専用のソースパッケージにある。作者の表情パックの素材はMITライセンスの対象外で、パック内の`ASSET_NOTICE.md`を参照する。

アップロード後、公開されたアドレスから各ファイルを取り直し、`SHA256SUMS.txt`と照合する。旧版の添付ファイルは上書きしない。
