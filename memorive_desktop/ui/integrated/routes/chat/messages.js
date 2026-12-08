/* Text of the research chat page by key: one row per message, zh-CN, en-US, ja-JP (see shared/i18n.js). The older
   texts of the page are translated by their Chinese wording (shared/words.js). */
Memorive.i18n.define({
  // What a cited source is, written in Chinese after its name when it was indexed ("name · 原始转换文档"; the names
  // of documents/library/core_products.py), shown in the interface language (workspace.js). Card and the others
  // read the same in every language.
  // A file added to a conversation taken into the library, and what became of it (materials.js).
  'chat.intake.take': ['收进资料库', 'Add to library', 'ライブラリに追加'],
  'chat.intake.take.tip': ['收进资料库并制卡', 'Add to the library and make its card', 'ライブラリに追加してカードを作成'],
  'chat.intake.removed': ['已从资料库移出', 'Removed from the library', 'ライブラリから外されました'],
  'chat.intake.processing': ['制卡中', 'Making the card', 'カード作成中'],
  'chat.intake.ready': ['已在资料库', 'In the library', 'ライブラリにあります'],
  'chat.intake.open': ['在资料库打开', 'Open in the library', 'ライブラリで開く'],
  'chat.intake.waiting': ['未制卡', 'No card yet', 'カード未作成'],
  'chat.intake.waiting.tip': ['原文可查，卡片尚未生成', 'The original can be read; its card is not made yet', '原文は読めます。カードはまだできていません'],
  'chat.intake.reason.models': ['没有可用的制卡模型，选好模型后再点「收进资料库」', 'No model is available to make the card. Choose one, then select Add to library again', 'カードを作るモデルがありません。モデルを選んでから、もう一度「ライブラリに追加」を選んでください'],
  'chat.intake.cancelled': ['已取消', 'Cancelled', 'キャンセル済み'],
  'chat.intake.retry': ['到「当前任务」重试', 'Retry in Current Tasks', '「現在のタスク」で再試行'],
  'chat.intake.failed.task': ['制卡没有完成', 'The card was not finished', 'カードの作成が完了しませんでした'],
  'chat.intake.task': ['到「当前任务」查看', 'See it in Current Tasks', '「現在のタスク」で確認'],
  'chat.intake.failed': ['没能收进资料库', 'Could not be added to the library', 'ライブラリに追加できませんでした'],
  'chat.intake.inbox': ['到收件箱查看', 'See it in the Inbox', '受信箱で確認'],
  'chat.intake.error.format': ['这种格式不能收进资料库', 'This format cannot be added to the library', 'この形式はライブラリに追加できません'],
  'chat.intake.error.changed': ['附件文件和添加时不一样了，请重新添加后再收进资料库', 'The attachment file changed since it was added. Add it again, then add it to the library', '添付ファイルが追加時から変わっています。もう一度添付してからライブラリに追加してください'],
  'chat.intake.error.other': ['没能收进资料库，请再试一次', 'Could not add it to the library. Try again', 'ライブラリに追加できませんでした。もう一度お試しください'],
  // The hand-off button's tip (agents.js): no Agent connected, one (its name), several (a menu of them).
  'chat.handoff.none': ['先接入 Agent', 'Connect an Agent first', '先に Agent を接続'],
  'chat.handoff.to': ['交给 {name}', 'Hand to {name}', '{name} に任せる'],
  'chat.handoff': ['交给 Agent', 'Hand to an Agent', 'Agent に任せる'],
  // Why a knowledge version says what it says (knowledge.js): its reason, or that none was given; who proposed it when an
  // Agent did; the person's decisions on it. The reason box goes with saving a version and with a decision.
  'chat.knowledge.reason': ['理由', 'Reason', '理由'],
  // The box at the top of the page: library papers and earlier answers (conversations.js find).
  'chat.find': ['找论文或旧回答', 'Find a paper or an earlier answer', '論文や以前の回答を探す'],
  'chat.find.papers': ['资料库文献', 'Library papers', 'ライブラリの文献'],
  'chat.find.answers': ['研究问答', 'Research Chat', '研究チャット'],
  // Why the project folder's look-over could not read a file (memo.state index_refresh; REFRESH_FAILURES in
  // research/workspace/evidence.py), and a folder that is gone (materials.js).
  'chat.index.encrypted': ['PDF 有密码', 'The PDF has a password', 'PDF にパスワードがかかっています'],
  'chat.index.too_large': ['文件超过 24 MB', 'The file is larger than 24 MB', 'ファイルが 24 MB を超えています'],
  'chat.index.needs_ocr': ['扫描版 PDF，没有文字层', 'A scanned PDF without a text layer', 'テキスト層のないスキャン PDF です'],
  'chat.index.hidden_folder': ['在隐藏或程序的文件夹里，不读取', 'In a hidden or app folder: not read', '隠しフォルダかアプリのフォルダにあるため読みません'],
  'chat.index.outside_folder': ['指向资料文件夹以外，不读取', 'Leads outside the materials folder: not read', '資料フォルダの外を指しているため読みません'],
  'chat.index.not_found': ['找不到这个文件', 'The file is not there', 'ファイルが見つかりません'],
  'chat.index.folder_gone': ['资料文件夹现在打不开', 'The materials folder cannot be reached now', '資料フォルダに今は届きません'],
  'chat.index.unreadable': ['读取时出错', 'An error kept it from being read', '読み込み中にエラーが起きました'],
  'chat.find.none': ['没有找到', 'Nothing found', '見つかりません'],
  'chat.knowledge.reason.none': ['未记录', 'Not recorded', '未記録'],
  'chat.knowledge.proposed_by': ['{name} 提出', 'Proposed by {name}', '{name} が提案'],
  'chat.knowledge.accept': ['采用', 'Accepted', '採用'],
  'chat.knowledge.reject': ['驳回', 'Rejected', '却下'],
  'chat.knowledge.retract': ['撤回', 'Retracted', '撤回'],
  'chat.knowledge.supersede': ['被新版替代', 'Replaced by a newer version', '新しい版に置き換え'],
});
