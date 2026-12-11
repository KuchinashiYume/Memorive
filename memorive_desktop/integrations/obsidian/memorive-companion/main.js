/* Made by tools/package_companions.py from integrations/shared and plugin.source.js: change those. */
'use strict';
/* The texts of the companions in Chinese, English and Japanese; a plugin follows the language of its app. */
const MEMO_STRINGS = {
  // panel
  'panel.connecting': ['正在连接 Memo', 'Connecting to Memo', 'Memo に接続しています'],
  'panel.notConnected': ['还没有连接', 'Not connected', '未接続'],
  'panel.online': ['Memo 已打开，可以提问和处理', 'Memo is open: questions and processing work', 'Memo は起動中です。質問と処理ができます'],
  'panel.offline': ['Memo 没有打开：可以检索，提问和处理会等它打开', 'Memo is closed: search works, questions and processing wait for it', 'Memo は起動していません。検索はできますが、質問と処理は起動後に始まります'],
  'view.title': ['Memo 研究', 'Memo research', 'Memo リサーチ'],
  'scope.paper': ['这篇', 'This paper', 'この文献'],
  'scope.note': ['这份', 'This file', 'このファイル'],
  'scope.project': ['整个项目', 'Whole project', 'プロジェクト全体'],
  'now.none': ['没有选中资料，下面的检索和提问针对整个项目', 'Nothing is selected: search and questions are about the whole project', '資料が選ばれていません。検索と質問はプロジェクト全体が対象です'],
  'now.parts': ['共 {n} 份：正文、附件和笔记', '{n} parts: text, attachments and notes', '{n} 件：本文、添付、ノート'],
  // states
  'state.none': ['未加入', 'Not in the project', '未追加'],
  'state.active': ['可检索', 'Searchable', '検索できます'],
  'state.changed': ['来源已变化', 'The source changed', '出典が変更されています'],
  'state.unavailable': ['找不到来源', 'The source is missing', '出典が見つかりません'],
  'state.processing': ['处理中', 'Being processed', '処理中'],
  'state.processed': ['已处理', 'Processed', '処理済み'],
  'state.failed': ['处理未完成', 'Processing failed', '処理未完了'],
  'state.ocr': ['扫描件，需要 OCR', 'A scan: needs OCR', 'スキャン文書：OCR が必要'],
  // actions
  'action.import': ['加入项目', 'Add to the project', 'プロジェクトに追加'],
  'action.more': ['查看可加入的', 'See what can be added', '追加できるものを見る'],
  'action.process': ['处理成卡片和分析', 'Make a card and an analysis', 'カードと分析を作る'],
  'action.retry': ['重试', 'Try again', '再試行'],
  'action.again': ['再试一次', 'Try again', 'もう一度'],
  'action.update': ['更新资料', 'Update', '更新'],
  'action.openMemo': ['打开 Memo', 'Open Memo', 'Memo を開く'],
  'action.memoryFolder': ['记忆文件夹', 'Memory folder', '記憶フォルダー'],
  'tip.memoryFolder': ['打开记忆文件夹', 'Open the memory folder', '記憶フォルダーを開く'],
  'action.cancel': ['取消', 'Cancel', 'キャンセル'],
  'action.copy': ['复制', 'Copy', 'コピー'],
  'action.draft': ['提交为知识草稿', 'Submit as a knowledge draft', '知識の下書きとして提出'],
  'action.remove': ['移出', 'Remove', '外す'],
  'action.check': ['核对数值', 'Check the numbers', '数値を確認'],
  'action.hide': ['收起', 'Hide', '閉じる'],
  'action.askThis': ['就这段提问', 'Ask about this', 'この部分を質問'],
  'tip.update': ['重新读取已加入、有变化的资料', 'Read again what was added and has changed', '追加済みで変更のある資料を読み直します'],
  'tip.process': ['处理成卡片和分析', 'Process into cards and an analysis', 'カードと分析に処理'],
  'tip.search': ['本机检索（Enter）', 'Search this computer (Enter)', 'この PC 内を検索（Enter）'],
  'tip.ask': ['由模型回答（Ctrl+Enter）', 'The model answers (Ctrl+Enter)', 'モデルが回答します（Ctrl+Enter）'],
  'tip.agent': ['交给 Memo 里设置的 Agent，适合长任务', 'For longer work: handed to the agent set in Memo', '長い作業向け：Memo で設定したエージェントに渡します'],
  'tip.check': ['选中回答里的一句，查它的数值在原文哪张表、哪一格', 'Select a sentence of the answer: where its numbers stand in the paper\'s tables', '回答の一文を選ぶと、その数値が原文のどの表のどのセルにあるかを調べます'],
  'tip.draft': ['送去审核', 'Send for review', '確認に送る'],
  'tip.remove': ['移出项目', 'Remove from project', 'プロジェクトから外す'],
  // asking
  'ask.placeholder': ['检索或提问…', 'Search or ask…', '検索または質問…'],
  'ask.search': ['检索', 'Search', '検索'],
  'ask.ask': ['提问', 'Ask', '質問'],
  'ask.agent': ['交给 Agent', 'Hand to agent', 'エージェントへ'],
  'ask.searching': ['正在检索…', 'Searching…', '検索中…'],
  'ask.sent': ['已提问，正在等回答…', 'Asked; waiting for the answer…', '質問しました。回答を待っています…'],
  'ask.agentSent': ['已交给 Agent，结果会回到这个会话', 'Handed to the agent; the result comes back to this conversation', 'エージェントに渡しました。結果はこの会話に戻ります'],
  'found.some': ['找到 {n} 段', '{n} excerpts', '{n} 件見つかりました'],
  'found.none': ['没有找到', 'Nothing found', '見つかりませんでした'],
  'found.hint': ['请换个说法，或直接提问', 'Try other words, or just ask', '言い方を変えるか、直接質問してください'],
  'place.page': ['第 {page} 页', 'p. {page}', '{page} ページ'],
  'place.line': ['第 {from} 行', 'line {from}', '{from} 行'],
  'place.lines': ['第 {from}–{to} 行', 'lines {from}–{to}', '{from}–{to} 行'],
  'annotation.comment': ['我的评论：', 'My comment: ', '自分のコメント：'],
  'material.paper': ['论文原文', 'Paper', '論文本文'],
  'material.document': ['原始文档', 'Document', '原本'],
  'material.note': ['我的笔记', 'My note', '自分のノート'],
  'material.annotation': ['我的批注', 'My annotation', '自分の注釈'],
  'material.bibliography': ['书目', 'Bibliography', '書誌'],
  'material.other': ['项目资料', 'Project material', 'プロジェクト資料'],
  'thread.choose': ['选择会话', 'Choose a conversation', '会話を選ぶ'],
  'thread.new': ['新会话', 'New conversation', '新しい会話'],
  'thread.busy': ['正在回答…', 'Answering…', '回答中…'],
  // bringing in
  'offer.looking': ['正在查看…', 'Looking…', '確認しています…'],
  'offer.unchanged': ['已加入，没有变化', 'Added, unchanged', '追加済み（変更なし）'],
  'offer.annotations': ['{n} 条批注', '{n} annotations', '注釈 {n} 件'],
  'offer.noFile': ['只有书目，没有全文', 'Bibliography only, no full text', '書誌のみ（全文なし）'],
  'offer.confirm': ['加入所选', 'Add the selected', '選択を追加'],
  'offer.done': ['已加入 {n} 份', '{n} added', '{n} 件を追加しました'],
  'offer.partly': ['{n} 份没有加入：', '{n} could not be added: ', '{n} 件を追加できませんでした：'],
  'offer.inApp': ['已送到 Memo，请在「连接与同步」里确认（{n} 份）', 'Sent to Memo: confirm it under Connections & sync ({n})', 'Memo に送りました。「接続と同期」で確認してください（{n} 件）'],
  'warn.FIELD_SHORTENED': ['过长的书目已截短', 'a long field was shortened', '長い項目を短縮しました'],
  'warn.ANNOTATIONS_SHORTENED': ['批注太多，只取前 2000 条', 'too many annotations: the first 2000', '注釈が多いため先頭の 2000 件のみ'],
  'update.reading': ['正在更新…', 'Updating…', '更新中…'],
  'update.done': ['已更新，{n} 份有变化', 'Up to date; {n} had changed', '更新しました（変更 {n} 件）'],
  // results
  'outputs.title': ['卡片和分析', 'Card and analysis', 'カードと分析'],
  'outputs.none': ['还没有。加入项目并处理以后出现在这里。', 'Nothing yet. Add the paper and have it processed.', 'まだありません。追加して処理すると、ここに表示されます。'],
  'outputs.keepNote': ['写进结果笔记', 'Write into the results note', '結果ノートに書き込む'],
  'outputs.keepChild': ['写进子笔记', 'Write into a child note', '子ノートに書き込む'],
  'outputs.kept': ['已写入，你自己写的内容没有动', 'Written; your own text was left as it is', '書き込みました。自分で書いた部分はそのままです'],
  'outputs.conflict': ['这份笔记里由 Memo 写的部分被改过，没有覆盖，已另存一份', "The part Memo keeps was edited, so it was not overwritten: a new note was made", 'Memo の部分が編集されていたため上書きせず、別に保存しました'],
  'answer.insert': ['写进笔记', 'Write into a note', 'ノートに書く'],
  'answer.child': ['存进子笔记', 'Save as a child note', '子ノートに保存'],
  'answer.saved': ['已存成笔记', 'Saved as a note', 'ノートに保存しました'],
  'answer.inserted': ['已写进当前笔记', 'Written into the open note', '開いているノートに書き込みました'],
  'quote.insert': ['插入引用', 'Insert quotation', '引用を挿入'],
  'quote.copy': ['复制引用', 'Copy quotation', '引用をコピー'],
  'quote.inserted': ['引用已插入', 'Quotation inserted', '引用を挿入しました'],
  'done.copied': ['已复制', 'Copied', 'コピーしました'],
  'done.removed': ['已移出：{title}', 'Removed: {title}', '外しました：{title}'],
  'done.sent': ['已提交', 'Sent', '送信しました'],
  'done.processing': ['已开始处理，用 Memo 里保存的模型与审核设置', "Processing has begun, with Memo's saved settings", '処理を始めました。Memo の設定を使います'],
  // the numbers of a selected sentence checked against the paper (panel.js check)
  'check.select': ['先选中回答里的一句，再点「核对数值」', 'Select a sentence of the answer, then Check the numbers', '回答の一文を選んでから「数値を確認」を押してください'],
  'check.title': ['核对原文', 'Checked against the paper', '原文との照合'],
  'check.byAnswer': ['选中的字不是单独一句，或这句没标来源：按整条回答的引用查', 'The selected words are not one sentence, or it cites nothing: checked with all the sources of the answer', '選んだ文字が一文に収まらないか出典がないため、回答のすべての出典で調べました'],
  'check.version': ['查的是第 {n} 版回答，不是现在这版', 'Checked in version {n} of the answer, not the current one', '回答の第 {n} 版で調べました（現在の版ではありません）'],
  'check.unavailable': ['有 {n} 处引用读不到（已删、已变或没有权限）', '{n} cited excerpts cannot be read (removed, changed or not allowed)', '引用のうち {n} か所は読めません（削除、変更、または権限なし）'],
  'check.gap.no_value': ['这句里没有数值', 'The sentence states no number', 'この文に数値はありません'],
  'check.gap.nothing_cited': ['没有能读的引用，也没指定论文', 'No cited excerpt can be read and no paper is given', '読める引用がなく、文献も指定されていません'],
  'check.gap.card_only': ['项目里只有卡片，没有论文正文', 'The project holds only the card, not the paper text', 'プロジェクトにはカードだけで、本文がありません'],
  'check.matches': ['对得上', 'Matches', '一致'],
  'check.mismatch': ['对不上', 'Does not match', '不一致'],
  'check.located': ['找到了，句子没点名行或列', 'Found; the sentence names no row or column', '見つかりました。文は行も列も指定していません'],
  'check.candidates': ['{n} 处都有，句子分不开', 'In {n} places the sentence does not tell apart', '{n} か所にあり、文では区別できません'],
  'check.derived': ['原文没有，是两格之差', 'Not in the paper: the difference of two cells', '原文にはなく、2 つのセルの差です'],
  'check.difference': ['由 {a} − {b} 得出', 'From {a} − {b}', '{a} − {b} から'],
  'check.not_found': ['读过的正文里没有', 'Not in the text read', '読んだ本文にはありません'],
  'check.not_read': ['读不到论文正文', 'The paper text cannot be read', '本文が読めません'],
  'check.outside': ['表外', 'Outside a table', '表の外'],
  'check.uncited': ['句子没引这段', 'not cited by the sentence', '文はこの部分を引用していません'],
  'check.named': ['句子点名的格：', 'Cells the sentence names:', '文が指定するセル：'],
  'check.mismatch.table': ['句子点的是别的表，或用了别的表表题里的条件', "The sentence names another table, or a condition of another table's caption", '文は別の表、または別の表の表題の条件を指しています'],
  'check.mismatch.row': ['句子点名的是同表另一行', 'The sentence names another row of this table', '文はこの表の別の行を指しています'],
  'check.mismatch.column': ['句子点名的是同表另一列', 'The sentence names another column of this table', '文はこの表の別の列を指しています'],
  'check.otherTable': ['「{terms}」是 {table} 表题里的条件，本表没有', '“{terms}” is a condition of the caption of {table}, not of this table', '「{terms}」は {table} の表題の条件で、この表にはありません'],
  'check.mismatch.unit': ['原句的单位与原表不同', 'The unit in the sentence differs from the table', '文の単位が表の単位と異なります'],
  'check.missing.unit': ['无法从原表核实这个单位', 'The unit could not be verified in the table', '表からこの単位を確認できません'],
  'check.missing.page': ['没有页码', 'No page number', 'ページ番号なし'],
  'check.missing.table': ['不在表里，或表没有表题', 'Not in a table, or the table has no caption', '表の中にないか、表に表題がありません'],
  'draft.claim': ['结论', 'Claim', '結論'],
  'draft.scope': ['适用范围', 'Scope', '適用範囲'],
  'draft.limitations': ['局限与待核实', 'Limitations', '限界・要確認事項'],
  'draft.unstated': ['未写明', 'Not stated', '記載なし'],
  'draft.submit': ['提交草稿', 'Submit the draft', '下書きを提出'],
  'draft.done': ['已提交，请在 Memo 的知识回流里审核', "Submitted: review it under knowledge in Memo", '提出しました。Memo の知識の確認で審査してください'],
  'draft.sources': ['交的来源', 'Sources to send', '送る出典'],
  'outputs.answer': ['回到原答', 'Back to the answer', '元の回答へ'],
  'thread.then': ['草稿取自这条回答当时的一版：', 'The draft was taken from this answer as it was then:', '下書きはこの回答の当時の版から取りました：'],
  'draft.unselected': ['没有选中这条回答里的句子，勾选要交的来源', 'No sentence of this answer is selected: tick the sources to send', 'この回答の文が選ばれていません。送る出典を選んでください'],
  'draft.places': ['选中的字在回答里有 {n} 处，勾选要交的来源', 'The selected words occur {n} times in the answer: tick the sources to send', '選んだ文字は回答に {n} か所あります。送る出典を選んでください'],
  'draft.unfound': ['回答里找不到选中的字，勾选要交的来源', 'The selected words are not in the answer: tick the sources to send', '選んだ文字が回答に見つかりません。送る出典を選んでください'],
  'draft.uncited': ['选中的句子没有标来源，勾选要交的来源', 'The selected sentences cite no source: tick the sources to send', '選んだ文には出典がありません。送る出典を選んでください'],
  'draft.sentences': ['选区跨 {n} 句，已勾上这几句的来源', 'The selection spans {n} sentences: their sources are ticked', '選択は {n} 文にまたがります。それらの出典を選びました'],
  // lists
  'documents.title': ['项目里的资料', 'In the project', 'プロジェクトの資料'],
  'documents.filter': ['按标题筛选', 'Filter by title', 'タイトルで絞り込む'],
  'documents.more': ['还有 {n} 份，请筛选', '{n} more: use the filter', 'ほか {n} 件。絞り込んでください'],
  'tasks.title': ['需要留意', 'Needs attention', '確認が必要'],
  'tasks.import': ['导入 {done} / {total}', 'Added {done} of {total}', '追加 {done} / {total}'],
  'tasks.ask': ['提问', 'Question', '質問'],
  'tasks.agent': ['Agent 任务', 'Agent task', 'エージェントの作業'],
  'tasks.process': ['文献处理', 'Processing', '文献処理'],
  'tasks.process_retry': ['重试处理', 'Processing again', '処理の再試行'],
  'tasks.waiting': ['正在排队', 'Queued', '待機中'],
  'tasks.needsMemo': ['等 Memo 打开以后开始', 'Begins when Memo is open', 'Memo の起動後に始まります'],
  // connecting
  'connect.choose': ['选择要用的连接：', 'Choose a connection:', '使う接続を選んでください：'],
  'connect.none': ['还没有连接。在 Memo 的「设置 → 研究问答与连接 → 资料来源」里连接一个，再回来。', 'No connection yet. Connect one in Memo under Settings → Research Chat & Connections → Where papers come from, then come back.', '接続がまだありません。Memo の「設定 → 研究チャットと接続 → 資料の取り込み元」で接続してください。'],
  'connect.settings': ['打开插件设置', 'Open the plugin settings', 'プラグイン設定を開く'],
  // settings
  'settings.program': ['Memorive.exe', 'Memorive.exe', 'Memorive.exe'],
  'settings.programHelp': ['安装版会自动找到，便携版请填路径', 'An installed Memorive is found by itself; for a portable one give its path', 'インストール版は自動で見つかります。ポータブル版は場所を入力してください'],
  'settings.found': ['已找到：{path}', 'Found: {path}', '見つかりました：{path}'],
  'settings.notFound': ['没有找到，请填路径', 'Not found: give its path', '見つかりません。場所を入力してください'],
  'settings.connection': ['连接', 'Connection', '接続'],
  'settings.connectionHelp': ['请在 Memorive「连接与同步」里创建', 'Create it in Memorive under Connections & sync', 'Memorive の「接続と同期」で作成してください'],
  'settings.none': ['未选择', 'None chosen', '未選択'],
  'settings.folder': ['结果笔记的文件夹', 'Folder for result notes', '結果ノートのフォルダー'],
  'settings.workspace': ['研究工作区', 'Research workspace', '研究ワークスペース'],
  'settings.workspaceHelp': ['一般不用填', 'Usually left empty', '通常は空欄のままで構いません'],
  'settings.check': ['检测', 'Check', '確認'],
  'settings.ok': ['已连接，{n} 个连接可用', 'Connected, {n} connections', '接続しました（{n} 件）'],
  'settings.saved': ['已保存', 'Saved', '保存しました'],
  // the app's commands and menus
  'command.open': ['打开 Memo 侧栏', 'Open the Memo panel', 'Memo パネルを開く'],
  'command.memoryFolder': ['打开这个项目的记忆文件夹', "Open this project's memory folder", 'このプロジェクトの記憶フォルダーを開く'],
  'command.search': ['用选中的文字在 Memo 里检索', 'Search Memo for the selected text', '選択した文字を Memo で検索'],
  'command.ask': ['就选中的文字提问', 'Ask about the selected text', '選択した文字について質問'],
  'command.add': ['把当前文件加入 Memo 项目', 'Add this file to the Memo project', 'このファイルを Memo プロジェクトに追加'],
  'menu.add': ['加入 Memo 项目', 'Add to the Memo project', 'Memo プロジェクトに追加'],
  'menu.addMany': ['加入 Memo 项目（{n} 份）', 'Add to the Memo project ({n})', 'Memo プロジェクトに追加（{n} 件）'],
  'menu.search': ['在 Memo 项目里找', 'Find in the Memo project', 'Memo プロジェクトで探す'],
  'menu.ask': ['就这句提问', 'Ask about this', 'この文について質問'],
  'column.title': ['Memo', 'Memo', 'Memo'],
  // what went wrong
  'error.other': ['没有完成：{code}', 'It did not work: {code}', '完了できませんでした：{code}'],
  'error.PROJECT_FOLDER_NOT_FOUND': ['这个项目还没有记忆文件夹，请打开一次 Memo 再试', 'This project has no memory folder yet: open Memo once and try again', 'このプロジェクトにはまだ記憶フォルダーがありません。Memo を一度開いてからお試しください'],
  'error.NOT_A_DATA_FOLDER': ['这个工作区不在 Memorive 的资料文件夹里，没有记忆文件夹', 'This workspace is not in a Memorive data folder, so it has no memory folder', 'このワークスペースは Memorive のデータフォルダーにないため、記憶フォルダーがありません'],
  'error.PROGRAM_NOT_FOUND': ['没有找到 Memorive，请在插件设置里填写程序路径', 'Memorive was not found: give its path in the plugin settings', 'Memorive が見つかりません。プラグイン設定で場所を指定してください'],
  'error.PROGRAM_TIMEOUT': ['Memorive 没有响应，请重试', 'Memorive did not answer, try again', 'Memorive が応答しません。もう一度お試しください'],
  'error.PROGRAM_ENDED': ['Memorive 没有完成这次请求，请确认版本是 2.00 或更新', 'Memorive did not complete the request: version 2.00 or newer is needed', 'Memorive が要求を完了できませんでした。2.00 以降が必要です'],
  'error.MEMO_WORKSPACE_NOT_INITIALIZED': ['还没有研究工作区，请先打开一次 Memo', 'There is no research workspace yet: open Memo once', '研究ワークスペースがありません。先に Memo を一度開いてください'],
  'error.PANEL_NOT_OPEN': ['请先打开右侧栏里的 Memo 一栏', 'Open the Memo section of the item pane first', '先に右のパネルの Memo を開いてください'],
  'error.CONNECTION_NOT_FOUND': ['这个连接已不存在，请重新选择', 'This connection is gone, choose another', 'この接続はなくなりました。選び直してください'],
  'error.CONNECTION_DISABLED': ['连接已暂停，请在 Memo 的「连接与同步」里启用', 'The connection is paused: switch it on in Memo under Connections & sync', '接続は停止中です。Memo の「接続と同期」で有効にしてください'],
  'error.CONNECTION_CHANGED_REPREVIEW': ['连接设置变了，请重新查看一次', 'The connection changed, look again', '接続の設定が変わりました。もう一度確認してください'],
  'error.PREVIEW_CONFLICT': ['这次预览已过期，请重新查看', 'This preview is out of date, look again', 'この確認は古くなりました。やり直してください'],
  'error.PREVIEW_SELECTION_INVALID': ['请至少勾选一份', 'Tick at least one', '一つ以上選んでください'],
  'error.PREVIEW_SOURCE_CHANGED': ['文件在预览以后变了，请重新查看', 'The file changed after you looked, look again', '確認後にファイルが変わりました。やり直してください'],
  'error.OUTPUT_SELECTION_INVALID': ['请至少勾选一项', 'Tick at least one', '一つ以上選んでください'],
  'error.DRAFT_EVIDENCE_REQUIRED': ['请至少勾选一份来源', 'Tick at least one source', '出典を一つ以上選んでください'],
  'error.DRAFT_EVIDENCE_NOT_IN_ANSWER': ['勾选的来源不在这条回答里', 'A ticked source is not one of this answer', '選んだ出典はこの回答のものではありません'],
  'error.ANSWER_VERSION_NOT_FOUND': ['这条回答已改过，找不到当时那一版', 'The answer was changed and that version cannot be found', 'この回答は変更され、その版が見つかりません'],
  'error.CONNECTOR_SELECTION_REQUIRED': ['这里没有可以加入的资料', 'There is nothing here that can be added', '追加できる資料がありません'],
  'error.CONNECTOR_FILE_FORMAT_UNSUPPORTED': ['不支持这种文件（可用 PDF、Markdown、TXT）', 'This kind of file is not supported (PDF, Markdown and TXT are)', 'この形式には対応していません（PDF、Markdown、TXT のみ）'],
  'error.SOURCE_TOO_LARGE': ['文件超过 24 MB', 'The file is larger than 24 MB', 'ファイルが 24 MB を超えています'],
  'error.SOURCE_OUTSIDE_VAULT': ['文件不在允许的文件夹里。附件放在别处时，请在 Memo 的连接里添加附件文件夹', 'The file is outside the allowed folders. If attachments are kept elsewhere, add that folder to the connection in Memo', '許可したフォルダーの外にあります。添付を別の場所に置いている場合は、Memo の接続にそのフォルダーを追加してください'],
  'error.SOURCE_ROOT_UNAVAILABLE': ['资料文件夹现在打不开', 'The folder cannot be reached now', 'フォルダーを開けません'],
  'error.SOURCE_PRIVATE_DIRECTORY': ['隐藏的文件夹不会读取', 'Hidden folders are not read', '隠しフォルダーは読み取りません'],
  'error.SOURCE_LINK_REJECTED': ['不读取指向别处的链接', 'Links to other places are not read', '別の場所へのリンクは読み取りません'],
  'error.SOURCE_PDF_UNREADABLE': ['PDF 损坏，读不出来', 'The PDF is damaged', 'PDF が壊れています'],
  'error.PDF_PASSWORD_REQUIRED': ['PDF 有密码', 'The PDF has a password', 'PDF にパスワードがあります'],
  'error.SOURCE_IS_MEMORIVE_DATA': ['这是 Memorive 自己写的记录（项目的记忆文件夹），不能作为资料加入', "This is a record Memorive wrote itself (a project's memory folder) and cannot be added as material", 'これは Memorive 自身が書いた記録（プロジェクトの記憶フォルダー）なので、資料として追加できません'],
  'error.ATTACHMENT_MISSING': ['文件不在本机，请先下载', 'The file is not on this computer: download it first', 'ファイルがこの PC にありません。先にダウンロードしてください'],
  'error.ATTACHMENT_REQUIRED': ['没有可以处理的 PDF', 'There is no PDF to process', '処理できる PDF がありません'],
  'error.DOCUMENT_SOURCE_CHANGED': ['来源已变化，请先「更新资料」', 'The source changed: update first', '出典が変更されています。先に「更新」してください'],
  'error.RESULT_SOURCE_CHANGED': ['处理结果的文件变了，请在 Memo 里查看', 'The result files changed, see Memo', '結果のファイルが変わっています。Memo で確認してください'],
  'error.PAPER_NOT_IN_PROJECT': ['这份还没有加入项目。先加入，或切到「整个项目」', 'This is not in the project yet. Add it, or switch to the whole project', 'まだ追加されていません。追加するか「プロジェクト全体」に切り替えてください'],
  'error.QUESTION_INVALID': ['先写点什么', 'Write something first', '先に入力してください'],
  'error.THREAD_NOT_FOUND': ['这个会话不存在，或是临时会话', 'The conversation is gone, or a temporary one', 'この会話は存在しないか、一時的な会話です'],
  'error.THREAD_BUSY': ['这个会话正在回答，请稍等', 'This conversation is being answered, wait a little', 'この会話は回答中です。少しお待ちください'],
  'error.THREAD_ARCHIVED': ['这个会话已归档', 'The conversation is archived', 'この会話はアーカイブ済みです'],
  'error.CHAT_MODEL_UNAVAILABLE': ['Memo 里的问答模型不可用', "Memo's chat model is not available", 'Memo の質問モデルが使えません'],
  'error.AGENT_MODEL_UNAVAILABLE': ['Memo 里还没有可用的 Agent', 'No agent is available in Memo', 'Memo に使えるエージェントがありません'],
  'error.AGENT_RUNNER_UNAVAILABLE': ['Memo 里还没有可用的 Agent', 'No agent is available in Memo', 'Memo に使えるエージェントがありません'],
  'error.WRITEBACK_DISABLED': ['请在 Memo 的「连接与同步」里打开「允许插件回写」', 'Allow writing back in Memo under Connections & sync', 'Memo の「接続と同期」で書き戻しを許可してください'],
  'error.WRITEBACK_HOST_NORMALIZATION_CONFLICT': ['笔记保存以后和预期不同，请重试', 'The note was saved differently, try again', 'ノートの保存結果が想定と異なります。もう一度お試しください'],
  'error.NOTE_CHANGED': ['笔记刚刚被修改，请重试', 'The note was just edited, try again', 'ノートが編集されました。もう一度お試しください'],
  'error.NOTE_FOLDER_INVALID': ['结果文件夹必须在当前仓库里', 'The folder must be inside this vault', 'フォルダーは現在の保管庫の中にしてください'],
  'error.EVIDENCE_STALE': ['来源已变化，这段原文不再对得上', 'The source changed, the excerpt no longer matches', '出典が変更され、この箇所は一致しません'],
  'error.EVIDENCE_VERSION_CONFLICT': ['来源已变化，这段原文不再对得上', 'The source changed, the excerpt no longer matches', '出典が変更され、この箇所は一致しません'],
  'error.EVIDENCE_INACTIVE': ['来源已变化或已移出', 'The source changed or was removed', '出典が変更されたか、外されています'],
  'error.TOPIC_CHANGED_DURING_REQUEST': ['研究主题里的一句话刚刚被改了，请再问一次', 'A statement of the research topic was just changed: ask again', '研究テーマの記述が変更されました。もう一度質問してください'],
  'error.MEMO_IO_ERROR': ['Memo 现在读写不了资料，请稍后再试', 'Memo cannot read or write its data just now, try again', 'Memo が現在データを読み書きできません。しばらくしてからお試しください'],
  'error.EVIDENCE_NOT_FOUND': ['原版本当前无法定位', 'The version that was cited cannot be found now', '引用した版は現在見つかりません'],
  'error.MEMO_DESKTOP_PROCESSOR_REQUIRED': ['请先打开 Memo', 'Open Memo first', '先に Memo を開いてください'],
  'error.INBOX_WORKFLOW_NOT_READY': ['请先在 Memo 里给流程配好模型和密钥', 'Set up the workflow’s models and keys in Memo first', '先に Memo で処理のモデルとキーを設定してください'],
  'error.UPDATE_MAINTENANCE_IN_PROGRESS': ['Memo 正在更新或搬资料，请稍后', 'Memo is being updated or is moving its data, try later', 'Memo は更新中かデータの移動中です。しばらくお待ちください'],
};
function memoTexts(language) {
  const at = /^zh/i.test(language) ? 0 : /^ja/i.test(language) ? 2 : 1;
  return (key, values) => {
    const row = MEMO_STRINGS[key];
    let text = row ? row[at] : key;
    for (const [k, v] of Object.entries(values || {})) text = text.split('{' + k + '}').join(String(v));
    return text;
  };
}
/* What the reader is told of an error: the sentence for its code, or the code. */
function memoExplain(t, error) {
  const code = String((error && error.message) || error || '').trim().split(':')[0];
  if (MEMO_STRINGS['error.' + code]) return t('error.' + code);
  return /^[A-Z][A-Z0-9_]+$/.test(code) ? t('error.other', { code }) : String((error && error.message) || error);
}
/* Calls to Memorive as lines to a process of it, which ends by itself soon after the last one (companion.serve). A process answers
   one call after the other: those that can take long (bringing papers in) have a process of their own, and time is counted only
   for the call that is being answered.

   start(heard, ended) begins a process and gives {write(text), kill(), close()}: heard(text) takes what it prints, ended(errors)
   its end. timers: {setTimeout, clearTimeout} of the app. */
const MEMO_LONG = { preview: 30, commit: 120, retry: 120, update: 30, refresh: 30 }; // minutes; two for every other call
var MemoBridge = class {
  constructor(start, timers) { Object.assign(this, { start, timers, number: 0, lanes: {} }); }
  call(method, params) {
    const name = method in MEMO_LONG ? 'long' : 'quick', lane = this.lanes[name] = this.lanes[name] || { open: new Map(), process: null, begun: null };
    return new Promise((resolve, reject) => {
      const id = ++this.number;
      this.send(lane, { id, resolve, reject, minutes: MEMO_LONG[method] || 2, line: JSON.stringify({ id, method: 'connector.' + method, params: params || {} }) + '\n' });
    });
  }
  async send(lane, call) {
    try {
      if (!lane.process) await (lane.begun = lane.begun || this.begin(lane).finally(() => { lane.begun = null; }));
      lane.open.set(call.id, call);
      if (lane.open.size === 1) this.watch(lane);
      lane.process.write(call.line);
    } catch (e) { lane.open.delete(call.id); call.reject(e); }
  }
  async begin(lane) {
    let rest = '';
    const process = {};
    const heard = text => {
      rest += text;
      for (let at; (at = rest.indexOf('\n')) >= 0;) {
        const line = rest.slice(0, at);
        rest = rest.slice(at + 1);
        let answer;
        try { answer = JSON.parse(line); } catch (e) { continue; }
        const call = lane.open.get(answer.id);
        if (!call) continue;
        lane.open.delete(call.id);
        this.watch(lane);
        if (answer.error) call.reject(Error(answer.error)); else call.resolve(answer.result);
      }
    };
    const ended = errors => {
      if (process.over) return;
      process.over = true;
      if (lane.process !== process) return;
      lane.process = null;
      this.timers.clearTimeout(lane.timer);
      const code = (errors.trim().match(/[A-Z][A-Z0-9_]{3,}$/) || [])[0], calls = [...lane.open.values()];
      lane.open.clear();
      // It had ended for want of calls while this one was on its way: asked once more.
      for (const call of calls) if (!errors.trim() && !call.again) { call.again = true; this.send(lane, call); } else call.reject(Error(code || 'PROGRAM_ENDED'));
    };
    Object.assign(process, await this.start(heard, ended));
    if (process.over) throw Error('PROGRAM_ENDED');
    lane.process = process;
  }
  watch(lane) {
    this.timers.clearTimeout(lane.timer);
    const [first] = lane.open.values();
    if (!first) return;
    lane.timer = this.timers.setTimeout(() => {
      const { process } = lane, calls = [...lane.open.values()];
      lane.process = null;
      lane.open.clear();
      process.kill();
      for (const call of calls) call.reject(Error('PROGRAM_TIMEOUT'));
    }, first.minutes * 60000);
  }
  stop() { for (const lane of Object.values(this.lanes)) if (lane.process) { lane.process.close(); lane.process = null; } }
};
/* The panel of the Memorive companions, the same in Obsidian and in Zotero: the paper at hand, questions about it or about
   the whole project, what was found and answered with links back, and what the project holds. It asks Memorive when it is
   opened, when the reader does something or the app says something changed, and again and again only while it waits for an
   answer. What did not change is not drawn again, so a choice being made, a text being written and the place scrolled to stay.

   MemoPanel(root, host). The host is the app's side of it:
     call(method, params)      a connector.* call (bridge)
     t(key, values)            a text of strings.js
     current()                 the paper at hand: {title, keys: [source keys it can be known by], item_key?, can_import} or null
     offer()                   what bringing it in would send: {items: [...]} for connector.preview
     open(found)               show an excerpt in its place (the answer of connector.open)
     insert(quote) / quoteLabel     put a quotation into the reader's text; null when there is no place for one
     saveAnswer(note)          keep an answer as a note of the app; its format is host.format
     keepOutputs(document, output_ids)   write results into the note Memorive keeps for a paper
     markdown(element, text)   show markdown
     settle()                  tell Memorive at once of changes it waited with: an answer rests on the files as they are
     titled                    the app shows the title of the paper itself
     copy(text), openMemo(), settings(), visible() */
function MemoPanel(root, host) {
  const doc = root.ownerDocument, win = doc.defaultView || globalThis, t = host.t;
  const state = { scope: 'paper', have: {}, documents: [], tasks: { jobs: [], actions: [] }, threads: [], thread: null, threadId: null,
    waiting: null, busy: 0, connection: null, online: false, timer: null, closed: false, outputsOf: null, preview: null, shown: 'none' };
  const STATES = { active: 'state.active', changed: 'state.changed', unavailable: 'state.unavailable' };

  function el(parent, tag, text, cls, attrs) {
    const e = doc.createElementNS('http://www.w3.org/1999/xhtml', tag);
    if (text != null) e.textContent = text;
    if (cls) e.className = cls;
    for (const [k, v] of Object.entries(attrs || {})) e.setAttribute(k, v);
    if (parent) parent.append(e);
    return e;
  }
  function button(parent, text, act, cls, tip) {
    const b = el(parent, 'button', text, cls || 'memo-button', { type: 'button', ...(tip ? { title: tip } : {}) });
    b.addEventListener('click', async event => {
      event.preventDefault();
      b.disabled = true;
      try { await act(b); } catch (e) { say(e); } finally { b.disabled = false; }
    });
    return b;
  }
  function clear(e) { while (e.firstChild) e.firstChild.remove(); return e; }
  function say(what, quiet) {
    const text = what instanceof Error || (what && what.message) ? host.explain(what) : what;
    ui.status.textContent = text || '';
    ui.status.className = 'memo-status' + (what && what.message && !quiet ? ' memo-warn' : '');
  }

  // ---- the parts of the panel
  root.classList.add('memo-panel');
  const ui = {};
  ui.head = el(root, 'div', null, 'memo-head');
  ui.project = el(ui.head, 'span', t('panel.connecting'), 'memo-project');
  ui.tools = el(ui.head, 'span', null, 'memo-tools');
  button(ui.tools, t('action.update'), () => update(), 'memo-link', t('tip.update'));
  button(ui.tools, t('action.openMemo'), () => host.openMemo(), 'memo-link');
  // A host that can open a folder on this computer offers the project's memory folder (Obsidian).
  if (host.openMemoryFolder) button(ui.tools, t('action.memoryFolder'), async () => { try { await host.openMemoryFolder(); } catch (e) { say(e); } }, 'memo-link', t('tip.memoryFolder'));
  ui.connect = el(root, 'div', null, 'memo-connect');
  ui.body = el(root, 'div', null, 'memo-body');
  ui.now = el(ui.body, 'div', null, 'memo-now');
  ui.offer = el(ui.body, 'div', null, 'memo-offer');
  ui.scope = el(ui.body, 'div', null, 'memo-scope', { role: 'group' });
  ui.scopes = { paper: button(ui.scope, host.paperLabel, () => scope('paper'), 'memo-choice'), project: button(ui.scope, t('scope.project'), () => scope('project'), 'memo-choice') };
  ui.question = el(ui.body, 'textarea', null, 'memo-question', { rows: '2', placeholder: t('ask.placeholder'), 'aria-label': t('ask.placeholder') });
  ui.question.addEventListener('keydown', event => {
    if (event.key !== 'Enter' || event.shiftKey || event.isComposing) return;
    event.preventDefault();
    (event.ctrlKey || event.metaKey ? ask('ask') : search()).catch(say);
  });
  ui.question.addEventListener('input', () => { ui.question.rows = Math.min(8, Math.max(2, ui.question.value.split('\n').length)); });
  ui.ask = el(ui.body, 'div', null, 'memo-row');
  button(ui.ask, t('ask.search'), () => search(), 'memo-button', t('tip.search'));
  button(ui.ask, t('ask.ask'), () => ask('ask'), 'memo-button memo-main', t('tip.ask'));
  button(ui.ask, t('ask.agent'), () => ask('agent'), 'memo-button', t('tip.agent'));
  ui.status = el(ui.body, 'p', '', 'memo-status', { role: 'status' });
  ui.threads = el(ui.body, 'select', null, 'memo-threads', { 'aria-label': t('thread.choose') });
  ui.threads.addEventListener('change', () => { state.threadId = ui.threads.value || null; state.have.thread = null; state.thread = null; state.back = null; show('thread'); refresh(['thread']).catch(say); });
  ui.found = el(ui.body, 'div', null, 'memo-found');
  ui.thread = el(ui.body, 'div', null, 'memo-thread');
  ui.outputs = section('outputs.title', () => outputs());
  ui.documents = section('documents.title', () => drawDocuments());
  ui.tasks = section('tasks.title', () => drawTasks());

  function section(title, opened) {
    const box = el(ui.body, 'details', null, 'memo-section'), head = el(box, 'summary', t(title));
    const body = el(box, 'div');
    box.addEventListener('toggle', () => { if (box.open) Promise.resolve(opened()).catch(say); });
    return { box, head, body, title };
  }

  // ---- what it shows
  function mine() {
    const now = host.current();
    if (!now) return [];
    return state.documents.filter(d => now.keys.includes(d.source_key) || (now.item_key && d.item_key === now.item_key));
  }
  function usable(documents) { return documents.filter(d => d.state === 'active'); }
  function scope(value) {
    state.scope = value;
    for (const [k, b] of Object.entries(ui.scopes)) { b.classList.toggle('memo-on', k === value); b.setAttribute('aria-pressed', String(k === value)); }
  }
  function show(what) {
    state.shown = what;
    ui.found.hidden = what !== 'found';
    ui.thread.hidden = what !== 'thread';
  }
  function chip(parent, text, kind) { return el(parent, 'span', text, 'memo-chip' + (kind ? ' memo-chip-' + kind : '')); }
  function stage(d) {
    if (d.state !== 'active') return [t(STATES[d.state] || 'state.changed'), 'warn'];
    const p = d.processing;
    if (p && p.control_state === 'SUCCEEDED') return [t('state.processed'), 'good'];
    if (p && (p.state === 'FAILED' || p.control_state === 'FAILED')) return [t('state.failed'), 'warn'];
    if (p) return [t('state.processing'), ''];
    return d.needs_ocr ? [t('state.ocr'), 'warn'] : [t('state.active'), 'good'];
  }
  function drawNow() {
    const now = host.current(), docs = mine(), box = clear(ui.now);
    if (!now) { el(box, 'p', t('now.none'), 'memo-muted'); ui.scopes.paper.hidden = true; scope('project'); return; }
    ui.scopes.paper.hidden = false;
    const line = el(box, 'div', null, host.titled ? 'memo-row' : 'memo-title');
    if (!host.titled) el(line, 'span', now.title, 'memo-name', { title: now.title });
    if (docs.length) chip(line, ...stage(docs.find(d => d.path) || docs[0])); else chip(line, t('state.none'));
    const row = host.titled ? line : el(box, 'div', null, 'memo-row');
    if (now.can_import) button(row, t(docs.length ? 'action.more' : 'action.import'), () => offer(), docs.length ? 'memo-link' : 'memo-button memo-main');
    const paper = docs.find(d => d.path && /\.pdf$/i.test(d.path));
    if (paper && paper.state === 'active' && !paper.processing) button(row, t('action.process'), () => act({ kind: 'process', source_id: paper.id }), 'memo-button', t('tip.process'));
    if (paper && paper.processing && stage(paper)[0] === t('state.failed')) button(row, t('action.retry'), () => act({ kind: 'process_retry', source_id: paper.id }));
    if (!docs.length) scope('project'); else if (state.follow !== now.title) scope('paper');
    state.follow = docs.length ? now.title : null;
    if (docs.length > 1) el(row, 'span', t('now.parts', { n: docs.length }), 'memo-muted');
  }
  function drawHead() {
    const c = state.connection;
    ui.project.textContent = c ? c.project_name || c.name : t(state.chosen === false ? 'panel.notConnected' : 'panel.connecting');
    ui.project.title = c ? t(state.online ? 'panel.online' : 'panel.offline') : '';
    ui.project.className = 'memo-project ' + (state.online ? 'memo-live' : 'memo-off');
  }
  function drawThreads() {
    if (doc.activeElement === ui.threads) return; // a choice is being made
    clear(ui.threads);
    ui.threads.hidden = !state.threads.length && !state.threadId;
    el(ui.threads, 'option', t('thread.new'), null, { value: '' });
    const known = state.threads.some(x => x.id === state.threadId);
    if (state.threadId && !known && state.thread) el(ui.threads, 'option', state.thread.title, null, { value: state.threadId });
    for (const x of state.threads) el(ui.threads, 'option', x.title, null, { value: x.id });
    ui.threads.value = state.threadId || '';
  }
  function drawThread() {
    const th = state.thread, box = clear(ui.thread), led = state.back && state.back.thread_id === th?.id ? state.back : null;
    if (!th) return;
    let ledTo = null;
    for (const m of th.messages) {
      const card = el(box, 'article', null, 'memo-message memo-' + m.role);
      if (m.role === 'user') { el(card, 'p', m.text, 'memo-asked'); continue; }
      const body = el(card, 'div', null, 'memo-answer');
      host.markdown(body, m.text);
      sources(card, m.citations || []);
      if (led && m.id === led.message_id) { ledTo = card; if ((m.answer_version || 1) !== led.answer_version) then(card, led); }
      const row = el(card, 'div', null, 'memo-row');
      button(row, host.saveLabel, async () => { say(await host.saveAnswer(await host.call('answer', { thread_id: th.id, message_id: m.id, format: host.format }))); });
      button(row, t('action.copy'), async () => { host.copy((await host.call('answer', { thread_id: th.id, message_id: m.id, format: 'markdown' })).text); say(t('done.copied')); }, 'memo-link');
      if ((m.citations || []).length) button(row, t('action.draft'), () => draft(card, m, th), 'memo-link', t('tip.draft'));
      button(row, t('action.check'), () => check(card, m, th), 'memo-link', t('tip.check'));
    }
    if (led && !ledTo) then(box, led);
    if (th.busy) el(box, 'p', t('thread.busy'), 'memo-muted memo-wait');
    if (led && led.scroll) { led.scroll = false; (ledTo || box.lastElementChild).scrollIntoView({ block: 'nearest' }); }
    const last = box.lastElementChild;
    if (last && state.jump) { state.jump = false; last.scrollIntoView({ block: 'nearest' }); }
  }
  /* The sentences a draft was taken from, as they were, under an answer that has changed since (or the conversation, when the
     answer is not shown in it now). */
  function then(parent, led) {
    if (!led.sentences.length) return;
    el(parent, 'p', t('thread.then'), 'memo-muted');
    for (const s of led.sentences) el(parent, 'p', s, 'memo-quote');
  }
  function place(r) {
    return r.page ? t('place.page', { page: r.page }) : !r.line_start ? '' : r.line_end > r.line_start ? t('place.lines', { from: r.line_start, to: r.line_end }) : t('place.line', { from: r.line_start });
  }
  function sources(parent, list) {
    if (!list.length) return;
    const box = el(parent, 'ol', null, 'memo-sources');
    list.forEach((c, i) => {
      const li = el(box, 'li');
      button(li, '[' + (i + 1) + '] ' + c.title + (place(c) ? ' · ' + place(c) : ''), () => go(c), 'memo-link', c.text.slice(0, 300));
    });
  }
  async function go(ref) {
    try { await host.open(await host.call('open', { evidence_id: ref.id, expected_hash: ref.content_hash })); } catch (e) { say(e); }
  }
  function drawFound(rows, query) {
    const box = clear(ui.found);
    el(box, 'p', t(rows.length ? 'found.some' : 'found.none', { n: rows.length }), 'memo-muted');
    for (const r of rows) {
      const card = el(box, 'article', null, 'memo-card'), line = el(card, 'div', null, 'memo-title');
      chip(line, t('material.' + (r.material || 'other')), r.material === 'note' || r.material === 'annotation' ? 'own' : '');
      button(line, r.title, () => go(r), 'memo-link memo-name');
      if (place(r)) el(line, 'span', place(r), 'memo-muted');
      if (r.annotation) {
        if (r.annotation.highlight) el(card, 'p', r.annotation.highlight, 'memo-quote');
        if (r.annotation.comment) el(card, 'p', t('annotation.comment') + r.annotation.comment);
      } else el(card, 'p', r.text.length > 420 ? r.text.slice(0, 420) + '…' : r.text, 'memo-text');
      const row = el(card, 'div', null, 'memo-row');
      button(row, host.quoteLabel, async () => { const f = await host.call('open', { evidence_id: r.id, expected_hash: r.content_hash }); say(await host.insert(f)); }, 'memo-link');
      button(row, t('action.askThis'), () => { quote(r.annotation ? r.annotation.highlight || r.annotation.comment : r.text.slice(0, 300)); }, 'memo-link');
    }
    if (!rows.length && query) el(box, 'p', t('found.hint'), 'memo-muted');
    show('found');
  }
  function drawDocuments() {
    const list = state.documents, s = ui.documents;
    s.head.textContent = t(s.title) + ' · ' + list.length;
    if (!s.box.open) return;
    if (!s.filter) {
      s.filter = el(s.body, 'input', null, 'memo-filter', { type: 'search', placeholder: t('documents.filter') });
      s.filter.addEventListener('input', drawDocuments);
      s.list = el(s.body, 'div');
    }
    const words = s.filter.value.toLowerCase(), rows = list.filter(d => d.title.toLowerCase().includes(words));
    clear(s.list);
    for (const d of rows.slice(0, 200)) {
      const row = el(s.list, 'div', null, 'memo-item');
      button(row, d.title, () => host.reveal(d), 'memo-link memo-name', d.path || d.title);
      chip(row, ...stage(d));
      button(row, t('action.remove'), async () => { await host.call('remove', { source_ids: [d.id] }); say(t('done.removed', { title: d.title })); await refresh(['documents']); }, 'memo-link memo-quiet', t('tip.remove'));
    }
    if (rows.length > 200) el(s.list, 'p', t('documents.more', { n: rows.length - 200 }), 'memo-muted');
  }
  function drawTasks() {
    const s = ui.tasks, { jobs, actions } = state.tasks;
    const bad = jobs.filter(j => ['ERROR', 'PARTIAL', 'INTERRUPTED'].includes(j.status)),
      open = actions.filter(a => ['QUEUED', 'RUNNING', 'ERROR', 'INTERRUPTED'].includes(a.status));
    s.box.hidden = !bad.length && !open.length;
    s.head.textContent = t(s.title) + ' · ' + (bad.length + open.length);
    if (!s.box.open) return;
    clear(s.body);
    for (const j of bad) {
      const card = el(s.body, 'article', null, 'memo-card');
      el(card, 'p', t('tasks.import', { done: j.done, total: j.total }));
      for (const e of j.errors.slice(0, 5)) el(card, 'p', (state.documents.find(d => d.id === e.source_id) || {}).title ? state.documents.find(d => d.id === e.source_id).title + '：' + host.explain(Error(e.error)) : host.explain(Error(e.error)), 'memo-muted');
      button(el(card, 'div', null, 'memo-row'), t('action.retry'), async () => { await host.call('retry', { job_id: j.id }); await refresh(); });
    }
    for (const a of open) {
      const card = el(s.body, 'article', null, 'memo-card');
      el(card, 'p', t('tasks.' + a.kind) + (a.question ? '：' + a.question : ''));
      el(card, 'p', a.error ? host.explain(Error(a.error)) : t(state.online ? 'tasks.waiting' : 'tasks.needsMemo'), 'memo-muted');
      const row = el(card, 'div', null, 'memo-row');
      if (['ERROR', 'INTERRUPTED'].includes(a.status)) button(row, t('action.retry'), async () => { await host.call('action_retry', { action_id: a.id }); await refresh(); });
      if (a.status === 'QUEUED' && !state.online) button(row, t('action.openMemo'), () => host.openMemo());
    }
  }

  // ---- what the reader does
  async function offer(what) {
    const box = clear(ui.offer);
    el(box, 'p', t('offer.looking'), 'memo-muted');
    let p;
    try { p = await host.call('preview', await (what || host.offer)()); } catch (e) { clear(box); throw e; }
    state.preview = p;
    clear(box);
    const boxes = [];
    for (const row of p.items) {
      const label = el(box, 'label', null, 'memo-pick'), check = el(label, 'input', null, null, { type: 'checkbox' });
      check.checked = row.change === 'new' || row.change === 'updated';
      check.disabled = row.change === 'blocked';
      const said = el(label, 'span');
      el(said, 'span', row.title);
      const parts = [];
      if (row.change === 'blocked') parts.push(host.explain(Error(row.problem)));
      else {
        if (row.change === 'unchanged') parts.push(t('offer.unchanged'));
        if (row.annotations && row.annotations.length) parts.push(t('offer.annotations', { n: row.annotations.length }));
        if (!row.path && !row.note) parts.push(t('offer.noFile'));
        for (const w of row.warnings || []) if (w === 'FIELD_SHORTENED' || w === 'ANNOTATIONS_SHORTENED') parts.push(t('warn.' + w));
      }
      if (parts.length) el(said, 'small', parts.join(' · '), row.change === 'blocked' ? 'memo-warn' : 'memo-muted');
      boxes.push([check, row.source_id]);
    }
    const line = el(box, 'div', null, 'memo-row');
    button(line, t('offer.confirm'), async () => {
      const chosen = boxes.filter(([c]) => c.checked).map(([, id]) => id);
      if (!chosen.length) throw Error('PREVIEW_SELECTION_INVALID');
      const job = await host.call('commit', { preview_id: p.id, preview_hash: p.preview_hash, selected_ids: chosen });
      clear(box);
      const wrong = job.steps.filter(s => s.error);
      say(wrong.length ? t('offer.partly', { n: wrong.length }) + host.explain(Error(wrong[0].error)) : t('offer.done', { n: job.steps.length }));
      await refresh();
    }, 'memo-button memo-main');
    button(line, t('action.cancel'), () => { clear(box); }, 'memo-link');
  }
  function chosen() {
    if (state.scope !== 'paper') return undefined;
    const ids = usable(mine()).map(d => d.id);
    if (!ids.length) throw Error('PAPER_NOT_IN_PROJECT');
    return ids;
  }
  function words() {
    const text = ui.question.value.trim();
    if (!text) { ui.question.focus(); throw Error('QUESTION_INVALID'); }
    return text;
  }
  async function search() {
    const query = words();
    say(t('ask.searching'));
    await host.settle();
    const r = await host.call('search', { query, limit: 8, ...(chosen() ? { source_ids: chosen() } : {}) });
    say('');
    drawFound(r.results, query);
  }
  async function act(params) {
    const a = await host.call('queue', { ...params, request_id: host.random() });
    say(t(state.online ? 'done.sent' : 'tasks.needsMemo'));
    state.waiting = a.id;
    await refresh(['tasks', 'documents']);
    return a;
  }
  async function ask(kind) {
    const question = words();
    await host.settle();
    const ids = chosen();
    show('thread');
    await act({ kind, question, thread_id: state.threadId, ...(ids ? { source_ids: ids } : {}) });
    ui.question.value = '';
    ui.question.rows = 2;
    say(t(state.online ? kind === 'agent' ? 'ask.agentSent' : 'ask.sent' : 'tasks.needsMemo'));
  }
  /* A text of the reader's: to be found as it is, or quoted above a question still to be written. */
  function quote(text, find) {
    ui.question.value = find ? text : text.split('\n').map(l => '> ' + l).join('\n') + '\n\n';
    ui.question.rows = Math.min(8, ui.question.value.split('\n').length);
    ui.question.focus();
    if (ui.question.setSelectionRange) ui.question.setSelectionRange(ui.question.value.length, ui.question.value.length);
    if (find) return search();
  }
  /* A knowledge draft of an answer, bound to the version shown. A sentence selected in the answer brings only the sources it
     cites (connector.cite); where that is not clear (nothing selected, the words found twice, sentences without sources) none is
     ticked, and the reader ticks what to send or cancels. */
  async function draft(card, m, th) {
    if (card.querySelector('.memo-draft')) return;
    const version = m.answer_version || 1, picked = selected(card.querySelector('.memo-answer'));
    const found = picked ? await host.call('cite', { thread_id: th.id, message_id: m.id, answer_version: version, text: picked })
      : { sources: m.citations, chosen: [], places: 0, sentences: [] };
    const form = el(card, 'div', null, 'memo-draft');
    const field = (key, value, rows) => {
      const area = el(form, 'textarea', null, 'memo-question', { rows: String(rows), placeholder: t(key), 'aria-label': t(key) });
      area.value = value;
      return area;
    };
    const claim = field('draft.claim', (picked || m.text.slice(0, 600)).replace(/\s*\[\d+\]/g, ''), 3), where = field('draft.scope', '', 1), limits = field('draft.limitations', '', 1);
    const why = !picked ? 'draft.unselected' : found.places > 1 ? 'draft.places' : !found.places ? 'draft.unfound'
      : !found.chosen.length ? 'draft.uncited' : found.sentences.length > 1 ? 'draft.sentences' : 'draft.sources';
    el(form, 'p', t(why, { n: found.places > 1 ? found.places : found.sentences.length }), 'memo-muted');
    const boxes = found.sources.map((c, i) => {
      const label = el(form, 'label', null, 'memo-pick', { title: c.text.slice(0, 300) }), check = el(label, 'input', null, null, { type: 'checkbox' });
      check.checked = found.chosen.includes(c.id);
      el(label, 'span', '[' + (i + 1) + '] ' + c.title + (place(c) ? ' · ' + place(c) : ''));
      return [check, c.id];
    });
    const line = el(form, 'div', null, 'memo-row');
    button(line, t('draft.submit'), async () => {
      const ids = boxes.filter(([c]) => c.checked).map(([, id]) => id);
      if (!ids.length) throw Error('DRAFT_EVIDENCE_REQUIRED');
      await host.call('draft', { title: th.title.slice(0, 100), claim: claim.value, scope: where.value || t('draft.unstated'), limitations: limits.value || t('draft.unstated'),
        evidence_ids: ids, answer: { thread_id: th.id, message_id: m.id, answer_version: version, ...(picked ? { text: picked } : {}) } });
      form.remove();
      say(t('draft.done'));
    }, 'memo-button memo-main');
    button(line, t('action.cancel'), () => form.remove(), 'memo-link');
  }
  /* The numbers of a sentence selected in an answer checked against the paper's own text (connector.check_sentence): for
     each number where it stands (table, row, column, page; the original sentence when it is out of a table), whether that
     matches the row, column and table the sentence names, every place it could be when the sentence does not tell them
     apart, and what is missing. Shown under the answer, where a draft is written; checking again shows the new check.
     Each place and cell opens its excerpt. Nothing is written. */
  const CHECKED = { matches: 'good', mismatch: 'warn', not_found: 'warn', not_read: 'warn' };
  async function check(card, m, th) {
    const picked = selected(card.querySelector('.memo-answer'));
    const found = picked && await host.call('check_sentence', { thread_id: th.id, message_id: m.id, answer_version: m.answer_version || 1, text: picked });
    const old = card.querySelector('.memo-check');
    if (old) old.remove();
    const box = el(card, 'div', null, 'memo-check'), head = el(box, 'div', null, 'memo-title');
    el(head, 'span', t('check.title'), 'memo-name');
    button(head, t('action.hide'), () => box.remove(), 'memo-link memo-quiet');
    if (!found) { el(box, 'p', t('check.select'), 'memo-muted'); return; }
    el(box, 'p', found.sentence, 'memo-quote');
    const notes = [...(found.cited_by === 'answer' ? [t('check.byAnswer')] : []), ...(found.current ? [] : [t('check.version', { n: found.answer_version })]),
      ...(found.read_scope.unavailable.length ? [t('check.unavailable', { n: found.read_scope.unavailable.length })] : []),
      ...found.gaps.map(g => t('check.gap.' + g))];
    for (const n of notes) el(box, 'p', n, 'memo-muted');
    for (const v of found.values) checked(box, v);
  }
  function checked(box, v) {
    const part = el(box, 'div', null, 'memo-card'), line = el(part, 'div', null, 'memo-title');
    el(line, 'span', v.value + (v.unit || ''), 'memo-name');
    chip(line, t('check.' + v.status, { n: v.places.length }), CHECKED[v.status]);
    for (const p of v.places) stands(part, p);
    for (const d of v.derived) {
      el(part, 'p', t('check.difference', { a: d.inputs[0].value, b: d.inputs[1].value }), 'memo-muted');
      for (const c of d.inputs) cell(part, c);
    }
    // The cells the sentence names, where its words would lead: beside a number found elsewhere or not at all.
    if (v.status !== 'matches' && v.status !== 'derived' && v.named_cells.length) {
      el(part, 'p', t('check.named'), 'memo-muted');
      for (const c of v.named_cells) cell(part, c);
    }
  }
  const caption = table => table ? table.split(/[.:：]\s/)[0].slice(0, 40) : '';
  const opens = r => () => go({ id: r.evidence_id, content_hash: r.content_hash });
  function stands(part, p) {
    const at = [caption(p.table), p.row, p.column, p.page ? t('place.page', { page: p.page }) : ''].filter(Boolean).join(' · ') || t('check.outside');
    const line = el(part, 'div', null, 'memo-row');
    button(line, at, opens(p), 'memo-link', p.table || '');
    if (!p.cited) el(line, 'span', t('check.uncited'), 'memo-muted');
    const sentence = (p.ranges || []).find(r => r.role === 'sentence');
    if (sentence) el(part, 'p', Array.from(p.text).slice(sentence.start, sentence.end).join(''), 'memo-quote');
    // A row with more cells than its table has headings: those cells have no column name (sentence_check.py).
    if (p.row_cells && p.row_cells.length > 1) el(part, 'p', p.row_cells.map(c => [c.column, c.value].filter(Boolean).join(' ')).join(' · '), 'memo-muted');
    for (const k of p.mismatch || []) el(part, 'p', t('check.mismatch.' + k), 'memo-warn');
    for (const o of p.other_tables || []) el(part, 'p', t('check.otherTable', { terms: o.terms.join(', '), table: caption(o.table) }), 'memo-warn');
    for (const k of p.missing || []) el(part, 'p', t('check.missing.' + k), 'memo-muted');
  }
  function cell(part, c) {
    const at = [caption(c.table), c.row, c.column, c.page ? t('place.page', { page: c.page }) : ''].filter(Boolean).join(' · ');
    button(el(part, 'div', null, 'memo-row'), at + ' = ' + c.value + (c.conditions && c.conditions.length ? ' (' + c.conditions.join(', ') + ')' : ''), opens(c), 'memo-link', c.table || '');
  }
  /* The words the reader selected inside an answer; none when the selection reaches outside it. */
  function selected(body) {
    const s = win.getSelection ? win.getSelection() : null;
    return s && s.rangeCount && body.contains(s.anchorNode) && body.contains(s.focusNode) ? String(s).trim() : '';
  }
  async function outputs() {
    const s = ui.outputs, d = mine().find(x => x.path) || mine()[0], body = clear(s.body);
    if (!d) { el(body, 'p', t('outputs.none'), 'memo-muted'); return; }
    const found = await host.call('outputs', { source_id: d.id }), items = found.items.filter(i => !i.empty);
    clear(body);
    if (!items.length) { el(body, 'p', t('outputs.none'), 'memo-muted'); return; }
    const boxes = [];
    for (const i of items) {
      const part = el(body, 'details', null, 'memo-output'), head = el(part, 'summary'), check = el(head, 'input', null, null, { type: 'checkbox', 'aria-label': i.title });
      check.checked = true;
      check.addEventListener('click', event => event.stopPropagation());
      el(head, 'span', i.title);
      host.markdown(el(part, 'div', null, 'memo-answer'), i.markdown);
      if (i.answer) button(el(part, 'div', null, 'memo-row'), t('outputs.answer'), () => back(i.answer), 'memo-link');
      boxes.push([check, i.id]);
    }
    button(el(body, 'div', null, 'memo-row'), host.keepLabel, async () => {
      const ids = boxes.filter(([c]) => c.checked).map(([, id]) => id);
      if (!ids.length) throw Error('OUTPUT_SELECTION_INVALID');
      say(await host.keepOutputs(d, ids));
    }, 'memo-button memo-main');
  }
  /* Back to the answer a draft was taken from: its conversation, scrolled to it. */
  async function back(answer) {
    Object.assign(state, { back: { ...answer, scroll: true }, threadId: answer.thread_id, thread: null });
    state.have.thread = null;
    show('thread');
    await refresh(['threads', 'thread']);
    if (state.threadId !== answer.thread_id) throw Error('THREAD_NOT_FOUND');
  }
  async function update() {
    say(t('update.reading'));
    const changed = await host.catchUp();
    await refresh();
    say(t('update.done', { n: changed }));
  }

  // ---- what it asks, and when
  async function refresh(parts) {
    if (state.closed) return;
    parts = parts || ['documents', 'tasks', 'threads', 'thread'];
    if (!host.connected()) { await connect(); return; }
    let v;
    try { v = await host.call('view', { parts, have: Object.fromEntries(Object.entries(state.have).filter(([, s]) => s)), ...(state.threadId ? { thread_id: state.threadId } : {}) }); }
    catch (e) {
      if (e.message === 'THREAD_NOT_FOUND') { Object.assign(state, { threadId: null, thread: null }); return refresh(parts); }
      if (e.message !== 'CONNECTION_NOT_FOUND') throw e;
      await host.choose(null);
      return connect();
    }
    if (state.closed) return;
    state.connection = v.connection;
    state.online = v.desktop_online;
    ui.connect.hidden = true;
    ui.body.hidden = false;
    drawHead();
    let documents = false;
    for (const part of parts) {
      if (!v[part]) continue;
      state.have[part] = v[part].stamp;
      if (!('items' in v[part])) continue;
      state[part] = v[part].items;
      if (part === 'documents') documents = true;
      else ({ tasks: drawTasks, threads: drawThreads, thread: drawThread })[part]();
    }
    if (documents) { host.known(state.documents); drawNow(); drawDocuments(); }
    try { await followed(); } finally { plan(); }
  }
  async function followed() {
    const a = state.waiting && state.tasks.actions.find(x => x.id === state.waiting);
    if (!a) return;
    if (a.status === 'ERROR') { state.waiting = null; say(Error(a.error)); return; }
    if (a.kind === 'process' || a.kind === 'process_retry') { if (a.status === 'DISPATCHED') { state.waiting = null; say(t('done.processing')); } return; }
    if (a.thread_id && a.thread_id !== state.threadId) { state.threadId = a.thread_id; state.have.thread = null; state.jump = true; await refresh(['threads', 'thread']); }
    if (a.answer === 'COMPLETE') { state.waiting = null; state.jump = true; say(''); state.have.thread = null; await refresh(['thread', 'threads']); }
    else if (a.answer && !['QUEUED', 'RUNNING'].includes(a.answer)) { state.waiting = null; say(Error(a.answer_error || a.answer)); }
  }
  function plan() {
    if (state.timer) win.clearTimeout(state.timer);
    state.timer = null;
    const following = state.documents.some(d => d.processing && !['SUCCEEDED', 'FAILED', 'CANCELLED'].includes(d.processing.control_state) && d.processing.state !== 'FAILED');
    const pause = state.waiting || (state.thread && state.thread.busy) ? state.online ? 1500 : 6000 : following ? 10000 : 0;
    if (!pause || state.closed) return;
    state.timer = win.setTimeout(() => {
      state.timer = null;
      if (!host.visible()) return plan();
      refresh(following ? ['tasks', 'thread', 'documents'] : ['tasks', 'thread']).catch(e => { say(e); plan(); });
    }, pause);
  }
  async function connect() {
    ui.body.hidden = true;
    ui.connect.hidden = false;
    const box = clear(ui.connect);
    drawHead();
    const found = await host.look();
    state.chosen = !!found.chosen;
    drawHead();
    clear(box);
    if (found.error) {
      el(box, 'p', host.explain(found.error), 'memo-warn');
      button(box, t('connect.settings'), () => host.settings());
      button(box, t('action.again'), () => refresh(), 'memo-link');
      return;
    }
    if (found.chosen) return refresh();
    el(box, 'p', t(found.connections.length ? 'connect.choose' : 'connect.none'));
    for (const c of found.connections) button(el(box, 'div', null, 'memo-item'), c.name + ' · ' + c.project_name, async () => { await host.choose(c); await refresh(); }, 'memo-button', c.root);
    const row = el(box, 'div', null, 'memo-row');
    button(row, t('action.openMemo'), () => host.openMemo());
    button(row, t('action.again'), () => refresh(), 'memo-link');
  }

  show('none');
  scope('paper');
  return {
    state, ui, refresh, search, quote, connect, offer,
    changed() { drawNow(); if (ui.outputs.box.open) outputs().catch(say); },
    ask(text, now) { scope('project'); return quote(text, now); },
    say,
    close() { state.closed = true; if (state.timer) win.clearTimeout(state.timer); clear(root); },
  };
}
/* Many items as the parts several calls take. */
function memoParts(items) {
  const parts = [];
  let size = 0;
  for (const item of items) {
    const n = JSON.stringify(item).length, last = parts[parts.length - 1];
    if (last && last.length < 500 && size + n < 3000000) { last.push(item); size += n; } else { parts.push([item]); size = n; }
  }
  return parts;
}
/* The Obsidian side of the Memorive companion: the panel (shared/panel.js) in the right sidebar, commands and menus, and what
   the vault does followed in Memorive. main.js is made of the files of shared/ and this one
   (tools/package_companions.py). It starts Memorive.exe on this computer and sends nothing anywhere itself. */
const { Plugin, PluginSettingTab, Setting, Notice, MarkdownView, MarkdownRenderer, ItemView, TFile, TFolder, Component, getLanguage, normalizePath } = require('obsidian');
const { spawn, execFile } = require('child_process');
const fs = require('fs'), path = require('path'), { createHash, randomUUID } = require('crypto');
const VIEW = 'memorive-research-sidebar', FORMATS = ['md', 'txt', 'pdf'];
const textHash = text => createHash('sha256').update(JSON.stringify(text), 'utf8').digest('hex');

/* A process of Memorive (MemoBridge). */
function begin(program, workspace, heard, ended) {
  if (!program || !path.isAbsolute(program) || !fs.existsSync(program)) throw Error('PROGRAM_NOT_FOUND');
  const child = spawn(program, ['--memo-agent', ...(workspace ? ['--workspace', workspace] : []), '--connector-serve'], { windowsHide: true, shell: false, stdio: ['pipe', 'pipe', 'pipe'] });
  let errors = '';
  child.stdout.setEncoding('utf8');
  child.stderr.setEncoding('utf8');
  child.stdout.on('data', heard);
  child.stderr.on('data', text => { errors = (errors + text).slice(-400); });
  child.on('error', e => ended(String(e)));
  child.on('close', () => ended(errors));
  child.stdin.on('error', () => {});
  return { write: text => child.stdin.write(text), kill: () => child.kill(), close: () => child.stdin.end() };
}

/* Where Setup put Memorive, as Windows knows it. */
function installed() {
  return new Promise(resolve => execFile('reg', ['query', 'HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\Memorive', '/v', 'InstallLocation'], { windowsHide: true, timeout: 8000 }, (error, out) => {
    const found = !error && /InstallLocation\s+REG_SZ\s+(.+)/.exec(out), file = found && path.join(found[1].trim(), 'Memorive.exe');
    resolve(file && fs.existsSync(file) ? file : '');
  }));
}

class MemoView extends ItemView {
  constructor(leaf, plugin) { super(leaf); this.plugin = plugin; }
  getViewType() { return VIEW; }
  getDisplayText() { return this.plugin.t('view.title'); }
  getIcon() { return 'book-open-check'; }
  async onOpen() {
    this.contentEl.empty();
    this.panel = MemoPanel(this.contentEl.createDiv(), this.plugin.host(this));
    this.panel.refresh().catch(e => this.panel.say(e));
  }
  async onClose() { if (this.panel) this.panel.close(); this.panel = null; }
}

class MemoSettings extends PluginSettingTab {
  constructor(app, plugin) { super(app, plugin); this.plugin = plugin; }
  display() {
    const { containerEl, plugin } = this, t = plugin.t, s = plugin.settings;
    containerEl.empty();
    const program = new Setting(containerEl).setName(t('settings.program')).setDesc(t('settings.programHelp'));
    program.addText(x => x.setPlaceholder(plugin.found || '').setValue(s.helper).onChange(async v => { s.helper = v.trim(); plugin.bridge.stop(); await plugin.saveData(s); }));
    program.addButton(b => b.setButtonText(t('settings.check')).onClick(async () => {
      try {
        plugin.found = await installed();
        const list = await plugin.connections();
        new Notice(t('settings.ok', { n: list.length }));
        this.display();
      } catch (e) { new Notice(plugin.explain(e)); }
    }));
    program.setDesc(t('settings.programHelp') + ' ' + (s.helper ? '' : plugin.found ? t('settings.found', { path: plugin.found }) : t('settings.notFound')));
    const connection = new Setting(containerEl).setName(t('settings.connection')).setDesc(t('settings.connectionHelp'));
    connection.addDropdown(d => {
      d.addOption(s.connection || '', s.connectionName || t('settings.none'));
      plugin.connections().then(list => { for (const c of list) if (c.id !== s.connection) d.addOption(c.id, c.name + ' · ' + c.project_name); }).catch(() => {});
      d.setValue(s.connection || '').onChange(async id => { const c = (await plugin.connections()).find(x => x.id === id); if (c) { await plugin.choose(c); plugin.eachPanel(p => p.refresh()); } });
    });
    new Setting(containerEl).setName(t('settings.folder')).addText(x => x.setValue(s.outputFolder).onChange(async v => { s.outputFolder = v; await plugin.saveData(s); }));
    new Setting(containerEl).setName(t('settings.workspace')).setDesc(t('settings.workspaceHelp')).addText(x => x.setValue(s.workspace).onChange(async v => { s.workspace = v.trim(); plugin.bridge.stop(); await plugin.saveData(s); }));
  }
}

module.exports = class MemoriveCompanion extends Plugin {
  async onload() {
    this.settings = Object.assign({ helper: '', workspace: '', connection: '', connectionName: '', outputFolder: 'Memorive' }, await this.loadData());
    const language = typeof getLanguage === 'function' ? getLanguage() : (window.localStorage && window.localStorage.getItem('language')) || 'en';
    this.t = memoTexts(language);
    this.explain = error => memoExplain(this.t, error);
    this.found = await installed();
    this.base = this.app.vault.adapter.getBasePath();
    try { this.real = fs.realpathSync.native(this.base); } catch (e) { this.real = this.base; }  // where a folder link leads, as Memorive knows it
    this.sources = new Map();
    this.bridge = new MemoBridge((heard, ended) => begin(this.settings.helper || this.found, this.settings.workspace, heard, ended), { setTimeout: (act, ms) => setTimeout(act, ms), clearTimeout: timer => clearTimeout(timer) });
    this.register(() => this.bridge.stop());
    this.registerView(VIEW, leaf => new MemoView(leaf, this));
    this.addSettingTab(new MemoSettings(this.app, this));
    this.addRibbonIcon('book-open-check', this.t('view.title'), () => this.openPanel());
    this.commands();
    this.follow();
  }

  // ---- the panel's side of Obsidian
  host(view) {
    const plugin = this, t = this.t;
    const component = new Component();
    component.load();
    view.register(() => component.unload());
    return {
      t, explain: this.explain, format: 'markdown', paperLabel: t('scope.note'), saveLabel: t('answer.insert'), keepLabel: t('outputs.keepNote'),
      get quoteLabel() { return plugin.editor() ? t('quote.insert') : t('quote.copy'); },
      call: (method, params) => plugin.call(method, params),
      random: () => randomUUID(),
      connected: () => !!plugin.settings.connection,
      look: () => plugin.look(),
      choose: c => plugin.choose(c),
      known: documents => plugin.know(documents),
      current() {
        const file = plugin.current();
        return file && { title: file.basename, keys: [plugin.key(file.path)], can_import: true };
      },
      offer: async () => ({ items: [await plugin.item(plugin.current())] }),
      open: found => plugin.openFound(found),
      reveal: document => plugin.reveal(document),
      openMemoryFolder: () => plugin.openMemoryFolder(),
      insert: found => plugin.insertQuote(found),
      saveAnswer: note => plugin.saveAnswer(note),
      keepOutputs: (document, ids) => plugin.keepOutputs(document, ids),
      settle: () => plugin.settle(),
      catchUp: async () => (await plugin.call('refresh')).changed.length,
      // Without the languages of code blocks: for some of them another plugin would run what a model wrote (dataviewjs).
      markdown: (element, text) => { MarkdownRenderer.render(plugin.app, text.replace(/^(\s*(?:`{3,}|~{3,})).*$/gm, '$1'), element, plugin.current() ? plugin.current().path : '', component); },
      copy: text => navigator.clipboard.writeText(text),
      openMemo: () => plugin.openMemo(),
      settings: () => { plugin.app.setting.open(); plugin.app.setting.openTabById(plugin.manifest.id); },
      visible: () => view.contentEl.isShown ? view.contentEl.isShown() : true,
    };
  }
  async openPanel() {
    const { workspace } = this.app;
    let leaf = workspace.getLeavesOfType(VIEW)[0];
    if (!leaf) { leaf = workspace.getRightLeaf(false); await leaf.setViewState({ type: VIEW, active: true }); }
    workspace.revealLeaf(leaf);
    return leaf.view && leaf.view.panel;
  }
  eachPanel(act) { for (const leaf of this.app.workspace.getLeavesOfType(VIEW)) if (leaf.view && leaf.view.panel) Promise.resolve(act(leaf.view.panel)).catch(e => leaf.view.panel.say(e)); }
  /* The note that is being written: the one opened last, not one that is only read. */
  editor() {
    const leaf = this.app.workspace.getMostRecentLeaf(), view = leaf && leaf.view;
    return view instanceof MarkdownView && view.file && view.getMode() === 'source' ? view.editor : null;
  }
  current() { const file = this.app.workspace.getActiveFile(); return file && FORMATS.includes(file.extension) ? file : null; }

  // ---- Memorive
  call(method, params) {
    if (!this.settings.connection) return Promise.reject(Error('CONNECTION_NOT_FOUND'));
    return this.bridge.call(method, { connection_id: this.settings.connection, ...(params || {}) });
  }
  async connections() { return (await this.bridge.call('connections')).connections.filter(c => c.provider === 'obsidian' && c.enabled); }
  async look() {
    try {
      const all = await this.connections(), same = all.filter(c => this.isVault(c.root));
      if (same.length === 1) { await this.choose(same[0]); return { chosen: true }; }
      return { connections: same.length ? same : all };
    } catch (error) { return { error }; }
  }
  isVault(folder) {
    const real = p => { try { return fs.realpathSync.native(p).toLowerCase(); } catch (e) { return path.resolve(p).toLowerCase(); } };
    return real(folder) === real(this.base);
  }
  async choose(c) { Object.assign(this.settings, { connection: c ? c.id : '', connectionName: c ? c.name + ' · ' + c.project_name : '' }); await this.saveData(this.settings); }
  openMemo() {
    const program = this.settings.helper || this.found;
    if (!program) throw Error('PROGRAM_NOT_FOUND');
    spawn(program, [], { detached: true, stdio: 'ignore' }).unref();
  }

  // ---- files
  key(p) { return p.split('/').join('\\'); }
  know(documents) { this.sources = new Map(documents.map(d => [d.source_key, d])); }
  /* A file as it is brought in: a note with what its properties say. */
  async item(file) {
    if (!file) throw Error('CONNECTOR_SELECTION_REQUIRED');
    const item = { title: file.basename, path: path.join(this.real, file.path) };
    const cache = file.extension === 'md' && this.app.metadataCache.getFileCache(file), p = (cache && cache.frontmatter) || {};
    const one = v => (v == null || typeof v === 'object' ? '' : String(v)), many = v => (Array.isArray(v) ? v : v ? String(v).split(/[;,、]/) : []).map(x => one(x).trim()).filter(Boolean);
    const title = one(p.title).trim();
    if (title) item.title = title;
    const authors = many(p.authors || p.author), year = one(p.year || p.date).slice(0, 10), doi = one(p.doi || p.DOI), key = one(p.citekey || p.citationKey || p['citation-key']);
    const tags = many(p.tags || p.tag).map(x => x.replace(/^#/, ''));
    return { ...item, ...(authors.length ? { authors } : {}), ...(year ? { year } : {}), ...(doi ? { doi } : {}), ...(key ? { citation_key: key } : {}), ...(tags.length ? { tags } : {}) };
  }
  files(list) {
    // What Memorive wrote itself is brought in only when its folder or a note of it is chosen: it is no note of the reader's.
    const own = normalizePath(this.settings.outputFolder || 'Memorive');
    const found = new Map(), add = f => {
      if (f instanceof TFile) { if (FORMATS.includes(f.extension)) found.set(f.path, f); }
      else if (f instanceof TFolder) for (const c of f.children) if (!c.name.startsWith('.') && c.path !== own) add(c);
    };
    for (const f of list) add(f);
    return [...found.values()];
  }
  async add(list) {
    const files = this.files(list);
    if (!files.length) throw Error('CONNECTOR_SELECTION_REQUIRED');
    const panel = await this.openPanel();
    if (!this.settings.connection) { await panel.refresh(); if (!this.settings.connection) return; }
    const items = await Promise.all(files.map(f => this.item(f)));
    if (files.length <= 100) { await panel.offer(async () => ({ items })); return; }
    // A large folder is looked through in Memorive's window, which has the room for it.
    panel.say(this.t('offer.looking'));
    let n = 0;
    for (const part of memoParts(items)) {
      const { counts } = await this.call('preview', { items: part, confirm_in_app: true });
      n += counts.new + counts.updated;
    }
    panel.say(this.t(n ? 'offer.inApp' : 'offer.unchanged', { n }));
    if (n) this.openMemo();
  }
  follow() {
    const changed = new Set(), moves = [];
    let timer = null;
    const soon = () => { clearTimeout(timer); timer = setTimeout(() => send().catch(() => {}), 1500); };
    // At once, with what is written in an open note and not saved yet.
    this.settle = async () => {
      clearTimeout(timer);
      for (const { view } of this.app.workspace.getLeavesOfType('markdown')) if (view && view.file && view.save && mine(view.file.path)) { await view.save(); changed.add(view.file.path); }
      await send();
    };
    const send = async () => {
      if (!moves.length && !changed.size) return;
      const moved = moves.splice(0), edited = [...changed];
      changed.clear();
      if (!this.settings.connection) return;
      if (moved.length) await this.call('moved', { moves: moved });
      const files = edited.map(p => this.app.vault.getAbstractFileByPath(p)).filter(f => f instanceof TFile);
      if (files.length) await this.call('update', { items: await Promise.all(files.map(f => this.item(f))) });
      if (edited.length > files.length) await this.call('refresh');
      this.eachPanel(p => p.refresh(['documents']));
    };
    const mine = p => this.sources.has(this.key(p));
    this.registerEvent(this.app.vault.on('modify', f => { if (mine(f.path)) { changed.add(f.path); soon(); } }));
    this.registerEvent(this.app.vault.on('delete', f => { if (mine(f.path)) { changed.add(f.path); soon(); } }));
    this.registerEvent(this.app.vault.on('rename', (f, old) => {
      if (!(f instanceof TFile) || !mine(old)) return;
      const d = this.sources.get(this.key(old));
      this.sources.delete(this.key(old));
      this.sources.set(this.key(f.path), d);
      moves.push({ from: old, to: f.path });
      soon();
    }));
    this.registerEvent(this.app.workspace.on('active-leaf-change', () => this.eachPanel(p => p.changed())));
    this.registerEvent(this.app.workspace.on('file-open', () => this.eachPanel(p => p.changed())));
    this.register(() => clearTimeout(timer));
    // What changed while Obsidian was closed: once, a little after it opened.
    this.app.workspace.onLayoutReady(() => {
      const later = setTimeout(async () => {
        if (!this.settings.connection) return;
        try { await this.call('refresh'); this.know((await this.call('view', { parts: ['documents'] })).documents.items); } catch (e) { /* the panel says it when it is opened */ }
      }, 6000);
      this.register(() => clearTimeout(later));
    });
  }

  // ---- showing and writing
  async openFound(found) {
    if (found.path) { await this.app.workspace.openLinkText(found.path.split('\\').join('/') + (found.page && /\.pdf$/i.test(found.path) ? '#page=' + found.page : ''), '', false); return; }
    if (found.uri) { window.open(found.uri); return; }
    require('electron').shell.openPath(found.file);
  }
  /* The project's memory folder (projects/[P-…] <name>/ in Memorive's data folder), opened in Explorer. */
  async openMemoryFolder() {
    const found = await this.call('memory_folder');
    if (!found.path) throw Error(found.reason || 'PROJECT_FOLDER_NOT_FOUND');
    const failed = await require('electron').shell.openPath(found.path);
    if (failed) throw Error('PROJECT_FOLDER_NOT_FOUND');
    return found.path;
  }
  reveal(document) {
    const file = document.source_key && this.app.vault.getAbstractFileByPath(document.source_key.split('\\').join('/'));
    if (!(file instanceof TFile)) throw Error('ATTACHMENT_MISSING');
    return this.app.workspace.getLeaf(false).openFile(file);
  }
  quotation(found) {
    const name = found.title + (found.page ? ', ' + this.t('place.page', { page: found.page }) : ''), said = found.annotation ? found.annotation.highlight || found.annotation.comment : found.text;
    const link = !found.link ? name : found.link.startsWith('[[') ? found.link + '|' + name.replace(/[|\]]/g, '/') + ']]' : '[' + name.replace(/[[\]]/g, '') + '](' + found.link + ')';
    return '> ' + said.trim().split('\n').join('\n> ') + '\n>\n> — ' + link + '\n';
  }
  async insertQuote(found) {
    const editor = this.editor(), text = this.quotation(found);
    if (!editor) { await navigator.clipboard.writeText(text); return this.t('done.copied'); }
    editor.replaceSelection('\n' + text + '\n');
    return this.t('quote.inserted');
  }
  async saveAnswer(note) {
    const editor = this.editor();
    // Put into the reader's own note, the answer is text of theirs: Memorive gives it no properties there.
    if (editor) { editor.replaceSelection('\n' + note.text.replace(/^# /, '## ') + '\n'); return this.t('answer.inserted'); }
    const file = await this.newNote(note.title, note.text);
    await this.properties(file, note.properties);
    await this.app.workspace.getLeaf(true).openFile(file);
    return this.t('answer.saved');
  }
  folder() {
    const folder = normalizePath(this.settings.outputFolder || 'Memorive');
    if (folder === '/' || folder.split('/').some(p => !p || p === '..' || p.startsWith('.'))) throw Error('NOTE_FOLDER_INVALID');
    return folder;
  }
  async newNote(title, text) {
    const folder = this.folder(), name = title.replace(/[\\/:*?"<>|#^[\]]/g, ' ').replace(/\s+/g, ' ').trim().slice(0, 80) || 'Memo';
    await this.makeFolder(folder);
    let target = folder + '/' + name + '.md';
    for (let n = 2; this.app.vault.getAbstractFileByPath(target); n++) target = folder + '/' + name + ' ' + n + '.md';
    return this.app.vault.create(target, text);
  }
  /* Memorive's own keys (memo_…) in the header of a note it wrote; keys the reader added stay as they are. */
  async properties(file, values) {
    if (!values) return;
    await this.app.fileManager.processFrontMatter(file, header => {
      for (const [key, value] of Object.entries(values)) if (key.startsWith('memo_')) header[key] = value;
    });
  }
  async makeFolder(folder) {
    let at = '';
    for (const part of folder.split('/')) { at = at ? at + '/' + part : part; if (!this.app.vault.getAbstractFileByPath(at)) await this.app.vault.createFolder(at); }
  }
  async keepOutputs(document, output_ids, other) {
    const vault = this.app.vault, folder = this.folder(), name = document.title.replace(/[\\/:*?"<>|#^[\]]/g, ' ').replace(/\s+/g, ' ').trim().slice(0, 80);
    const target = other || folder + '/' + name + ' (Memo).md';
    const file = vault.getAbstractFileByPath(target), existing = file ? await vault.read(file) : '';
    const plan = await this.call('writeback_prepare', { source_id: document.id, external_note_id: target, existing_text: existing, output_ids });
    if (plan.status === 'CONFLICT') {
      if (other) throw Error('NOTE_CHANGED');
      await this.keepOutputs(document, output_ids, folder + '/' + name + ' (Memo ' + Date.now() + ').md');
      return this.t('outputs.conflict');
    }
    if (file) await vault.process(file, text => { if (textHash(text) !== plan.expected_text_hash) throw Error('NOTE_CHANGED'); return plan.text; });
    else { await this.makeFolder(folder); await vault.create(target, plan.text); }
    const written = await vault.read(vault.getAbstractFileByPath(target));
    if (textHash(written) !== plan.text_hash) throw Error('NOTE_CHANGED');
    await this.call('writeback_ack', { plan_id: plan.id, text_hash: plan.text_hash });
    // After the receipt: the next write-back reads the header with the note, outside Memorive's block.
    await this.properties(vault.getAbstractFileByPath(target), plan.properties);
    return this.t('outputs.kept');
  }

  // ---- commands and menus
  commands() {
    const t = this.t, fail = e => new Notice(this.explain(e));
    const selected = async (editor, now) => { const text = editor.getSelection().trim(), panel = await this.openPanel(); if (text && panel) await panel.ask(text, now); };
    this.addCommand({ id: 'open-workbench', name: t('command.open'), callback: () => this.openPanel().catch(fail) });
    this.addCommand({ id: 'open-memory-folder', name: t('command.memoryFolder'), callback: () => this.openMemoryFolder().catch(fail) });
    this.addCommand({ id: 'research-selection', name: t('command.search'), editorCheckCallback: (checking, editor) => { const has = !!editor.getSelection().trim(); if (has && !checking) selected(editor, true).catch(fail); return has; } });
    this.addCommand({ id: 'ask-selection', name: t('command.ask'), editorCheckCallback: (checking, editor) => { const has = !!editor.getSelection().trim(); if (has && !checking) selected(editor, false).catch(fail); return has; } });
    this.addCommand({ id: 'send-current-note', name: t('command.add'), checkCallback: checking => { const file = this.current(); if (file && !checking) this.add([file]).catch(fail); return !!file; } });
    const menu = (m, list) => {
      const n = this.files(list).length;
      if (n) m.addItem(i => i.setTitle(n > 1 ? t('menu.addMany', { n }) : t('menu.add')).setIcon('book-open-check').onClick(() => this.add(list).catch(fail)));
    };
    this.registerEvent(this.app.workspace.on('file-menu', (m, file) => menu(m, [file])));
    this.registerEvent(this.app.workspace.on('files-menu', (m, files) => menu(m, files)));
    this.registerEvent(this.app.workspace.on('editor-menu', (m, editor) => {
      if (!editor.getSelection().trim()) return;
      m.addItem(i => i.setTitle(t('menu.search')).setIcon('search').onClick(() => selected(editor, true).catch(fail)));
      m.addItem(i => i.setTitle(t('menu.ask')).setIcon('message-circle').onClick(() => selected(editor, false).catch(fail)));
    }));
  }
};
