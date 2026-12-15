# Memorive v3.00

出典を確かめ、前の作業を引き継げるローカルの研究作業台。

[中文](../README.zh-CN.md) · [English](../README.en.md) · [日本語](../README.ja.md)

[ダウンロードとバージョン](https://github.com/KuchinashiYume/Memorive/releases) · [使用ガイド](product/desktop/help/ja-JP/manual.md) · [設計文書](product/desktop/help/ja-JP/design.md) · [問題の報告](https://github.com/KuchinashiYume/Memorive/issues)

Memorive（略称memo）はWindowsのデスクトッププログラムである。論文、Web上の会話、ノートを取り込むと、AIが論文を文献カードにまとめ、必要なら分析も書く。どの項目からも原文に戻れる。質問への回答にある引用は、原文を開いて確かめられる。確かめた結論は知識ベースに保存され、次の質問で使える。接続したClaude CodeやCodexなどのAgentも、この資料を調べ、カードを作れる。

機能と使い方は[使用ガイド](product/desktop/help/ja-JP/manual.md)、この版の変更は[リリースノート](RELEASE_NOTES.md)、インストールは[インストールと更新](INSTALL.md)を読む。このページはソースコードを手にした人に向けて書く。

## ソースの内容

| 場所 | 内容 |
| --- | --- |
| `source/memorive/` | 業務コード。デスクトップ、文書処理、研究チャット、セッション、モデル、試験、共通の基盤 |
| `ui/` | 画面のソースファイル。1枚のWebページにまとめる |
| `product/desktop/` | プログラムの入口と、同梱のヘルプ |
| `integrations/` | ObsidianとZoteroのプラグイン、研究Skill、開発者API、Agent向けのガイド |
| `installer/` | インストーラー、ランチャー、更新アシスタント |
| `tests/`、`tools/` | テスト。ビルド、パッケージ作成、マニフェストのツール |

ソースからのビルドは[ビルド手順](BUILDING.md)、コードを変える前には[開発ガイド](DEVELOPING.md)、データフォルダーのファイル形式は[DATA_FILES.md](DATA_FILES.md)を読む（いずれも英語）。

## データ

資料と設定はこのPCに保存する。クラウドモデルや外部検索を使うと、関連する内容を選んだサービスへ送る。接続したAgentが読んだ内容は、そのAgentのモデルが処理する。APIキーはWindowsの資格情報マネージャーに保存する。モデルの回答と引用には誤りがありうる。重要な内容は原文と照合する。

## 開発の進め方

プロジェクト独自のコードは**OpenAI Codex**と**Anthropic Claude Code**が生成、変更し、改良を重ねた。発起人は要件、製品設計、受け入れテストを担当し、コードは自分で書いていない。サードパーティーのコンポーネントには、それぞれの作者の表記とライセンスを残している。

## ライセンスとキャラクター素材

プロジェクト独自のコードには [MIT ライセンス](../LICENSE)を適用します。[適用範囲](LICENSING.md)をご確認ください。個人の学習・研究と非商用利用を推奨しますが、この方針はコードのライセンスに制限を追加するものではありません。

一部のキャラクター画像は『ブルーアーカイブ』を参考に AI を用いて制作した二次創作です。Memorive は個人による非公式プロジェクトで、Nexon、Nexon Games、Yostar との関係はありません。原キャラクター、名称、標章などの権利は各権利者に帰属します。デスクトップペット、表情、キャラクターアイコンには[素材に関する声明](ASSET_NOTICE.md)を別途適用します。依存コンポーネントは[第三者に関する説明](THIRD_PARTY_NOTICES.md)をご覧ください。
