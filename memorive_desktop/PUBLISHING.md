# Memorive v2.00 — publishing notes / 发布说明 / 公開手順

Project: https://github.com/KuchinashiYume/Memorive

Releases: https://github.com/KuchinashiYume/Memorive/releases

Issues: https://github.com/KuchinashiYume/Memorive/issues

## 中文

这是发布步骤，本身不上传。保留已有仓库和旧版本历史，只提交核对过的公开源码，不导入私有工作区、沙盒或运行记录。标签是 v2.00。README 默认英文，另有中文和日文。

Release 正文用 PUBLIC_RELEASE.md。附件每个单独上传：安装包、便携包、文档包、Memorive-PDF 程序和源码、Obsidian 插件、Zotero 插件、memo-research Skill、桌面源码、作者表情包、SHA256SUMS，即 `Memorive-Setup-2.00-x64.exe`, `Memorive-Portable-2.00-x64.zip`, `Memorive-2.00-Documentation.zip`, `Memorive-PDF-2.00-x64.zip`, `Memorive-PDF-2.00-source.zip`, `Memorive-Obsidian-Companion-2.0.0.zip`, `Memorive-Zotero-Companion-2.0.0.xpi`, `Memorive-Research-Skill-2.00.zip`, `Memorive-2.00-desktop-source.zip`, `Memorive-2.00-Expression-Pack.zip`, `SHA256SUMS.txt`。

v2.00 不发更新索引和签名（`memorive-update.json`、`.sig`），也没有差分包。从 v1.03 等旧版升级，是下载新安装包重新安装。`product/desktop/update_release.json` 的 `release_authorized` 保持 false。

第三方依赖源码沿用 v1.02 的 `Memorive-1.02-third-party-sources.zip`：要求附源码的依赖版本没有变。Memorive-PDF 按 AGPL-3.0，源码在它自己的源码包里。作者表情包的素材不适用 MIT，见包内的 `ASSET_NOTICE.md`。

上传后从真实下载地址取回每个文件，和 `SHA256SUMS.txt` 对一遍。旧版的附件不覆盖。

## English

These are the publishing steps; they do not upload anything. Keep the existing repository and release history. Commit only the reviewed public source, without private workspace history, sandboxes or run records. The tag is v2.00. English is the default README, with Chinese and Japanese versions.

Use PUBLIC_RELEASE.md as the Release text. Upload each asset separately: installer, portable package, documentation, the Memorive-PDF program and its source, the Obsidian plugin, the Zotero plugin, the memo-research Skill, the desktop source, the author's expression pack and SHA256SUMS, that is `Memorive-Setup-2.00-x64.exe`, `Memorive-Portable-2.00-x64.zip`, `Memorive-2.00-Documentation.zip`, `Memorive-PDF-2.00-x64.zip`, `Memorive-PDF-2.00-source.zip`, `Memorive-Obsidian-Companion-2.0.0.zip`, `Memorive-Zotero-Companion-2.0.0.xpi`, `Memorive-Research-Skill-2.00.zip`, `Memorive-2.00-desktop-source.zip`, `Memorive-2.00-Expression-Pack.zip`, `SHA256SUMS.txt`.

v2.00 publishes no update index or signature (`memorive-update.json`, `.sig`) and no delta packages. To upgrade from v1.03 or an earlier version, download the new installer and install again. `release_authorized` in `product/desktop/update_release.json` stays false.

Third-party dependency source stays the v1.02 `Memorive-1.02-third-party-sources.zip`: the versions of the dependencies that require source have not changed. Memorive-PDF is under AGPL-3.0; its source is in its own source package. The artwork in the author's expression pack is not under the MIT License; see `ASSET_NOTICE.md` in the pack.

After uploading, download every file from its published address and compare it with `SHA256SUMS.txt`. Do not replace the assets of earlier releases.

## 日本語

これは公開の手順で、これ自体はアップロードしない。既存のリポジトリと公開履歴を残し、確認済みの公開ソースだけをコミットする。私的な作業履歴、サンドボックス、実行記録は取り込まない。タグはv2.00。READMEは英語が既定で、中国語版と日本語版がある。

リリースの本文にはPUBLIC_RELEASE.mdを使う。添付ファイルは1つずつアップロードする。インストーラー、ポータブル版、ドキュメント、Memorive-PDFのプログラムとソース、Obsidianプラグイン、Zoteroプラグイン、memo-research Skill、デスクトップ版のソース、作者の表情パック、SHA256SUMSで、ファイル名は`Memorive-Setup-2.00-x64.exe`, `Memorive-Portable-2.00-x64.zip`, `Memorive-2.00-Documentation.zip`, `Memorive-PDF-2.00-x64.zip`, `Memorive-PDF-2.00-source.zip`, `Memorive-Obsidian-Companion-2.0.0.zip`, `Memorive-Zotero-Companion-2.0.0.xpi`, `Memorive-Research-Skill-2.00.zip`, `Memorive-2.00-desktop-source.zip`, `Memorive-2.00-Expression-Pack.zip`, `SHA256SUMS.txt`である。

v2.00では更新情報と署名（`memorive-update.json`、`.sig`）を公開せず、差分パッケージもない。v1.03などの旧版からは、新しいインストーラーをダウンロードしてインストールし直す。`product/desktop/update_release.json`の`release_authorized`はfalseのままにする。

サードパーティー依存関係のソースはv1.02の`Memorive-1.02-third-party-sources.zip`を使う。ソースの添付が必要な依存関係の版は変わっていない。Memorive-PDFはAGPL-3.0で、ソースは専用のソースパッケージにある。作者の表情パックの素材はMITライセンスの対象外で、パック内の`ASSET_NOTICE.md`を参照する。

アップロード後、公開されたアドレスから各ファイルを取り直し、`SHA256SUMS.txt`と照合する。旧版の添付ファイルは上書きしない。
