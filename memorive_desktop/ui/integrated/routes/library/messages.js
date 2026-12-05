/* Text of the library page by key: one row per message, zh-CN, en-US, ja-JP (see shared/i18n.js). The older
   texts of the page are translated by their Chinese wording (shared/words.js). */
Memorive.i18n.define({
  // The search in the toolbar (library.list_artifacts with search).
  // A paper's processing in the right panel: its plan, skipped checks and missing product files
  // (row.processing, documents/library/core_products.py; shown by Memorive.workflowPath.showOutcome).
  'library.processing': ['处理', 'Processing', '処理'],
  'library.search': ['搜索文献', 'Search papers', '文献を検索'],
  'library.search.field': ['短名、作者、DOI', 'Short name, author, DOI', '略称、著者、DOI'],
  'library.search.close': ['关闭搜索', 'Close search', '検索を閉じる'],
  'library.search.none': ['没有找到「{term}」', 'Nothing found for “{term}”', '「{term}」は見つかりません'],
  // The list filtered to one storage location (storage.js) that holds no papers.
  'library.location.none': ['这个存储位置里没有文献', 'No papers in this storage location', 'この保存場所に文献はありません'],

  // A paper's short name (library.rename_paper) and bibliography in the right panel.
  'library.rename': ['改短名', 'Rename', '略称を変更'],
  'library.rename.field': ['短名，清空就用自动的', 'Short name; empty uses the automatic one', '略称（空欄なら自動の略称）'],
  'library.rename.save': ['保存短名', 'Save short name', '略称を保存'],
  'library.rename.cancel': ['取消', 'Cancel', 'キャンセル'],
  'library.said.renamed': ['已改短名', 'Renamed', '略称を変更しました'],
  'library.said.automatic': ['已改回自动的短名', 'Back to the automatic short name', '自動の略称に戻しました'],
  'library.said.rename-failed': ['短名没改成：{reason}', 'Could not rename: {reason}', '略称を変更できませんでした：{reason}'],
  'library.rename.too-long': ['最长 200 个字', 'at most 200 characters', '200 文字まで'],
  'library.rename.gone': ['找不到这篇文献，请刷新', 'this paper is gone; refresh the list', 'この文献が見つかりません。再読み込みしてください'],
  'library.rename.again': ['请再试一次', 'please try again', 'もう一度お試しください'],
  'library.short-name': ['短名', 'Short name', '略称'],
  'library.short-name.edited': ['你改的', 'Set by you', 'あなたが設定'],
  'library.short-name.made': ['按书目自动起的', 'Made from the bibliography', '書誌から自動作成'],
  'library.short-name.file': ['按文件名自动起的', 'Made from the file name', 'ファイル名から自動作成'],
  'library.file-name': ['文件名', 'File name', 'ファイル名'],
  'library.paper.title': ['题名', 'Title', 'タイトル'],
  'library.paper.authors': ['作者', 'Authors', '著者'],
  'library.paper.year': ['年份', 'Year', '年'],
  'library.paper.doi': ['DOI', 'DOI', 'DOI'],
});
