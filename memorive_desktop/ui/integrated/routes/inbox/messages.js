/* Text of the inbox page by key: one row per message, zh-CN, en-US, ja-JP (see shared/i18n.js). The older
   texts of the page are translated by their Chinese wording (shared/words.js). */
Memorive.i18n.define({
  // The "!" beside the automatic-run switch while queued files wait for the workflow's models (bridge.js).
  'inbox.auto.models-missing': ['流程里有一步还没有模型或密钥，排队的文件不会自动处理。到 设置 › 当前流程模型映射 设好。', 'A step of the workflow has no model or key yet, so queued files are not processed automatically. Set them in Settings › Workflow Model Mapping.', '処理のステップにモデルかキーがまだないため、待機中のファイルは自動では処理されません。設定 › 現在のフローモデル割り当て で設定してください。'],
});
