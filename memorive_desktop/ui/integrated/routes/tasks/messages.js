/* Text of the current task page by key: one row per message, zh-CN, en-US, ja-JP (see shared/i18n.js). The older
   texts of the page are translated by their Chinese wording (shared/words.js). */
Memorive.i18n.define({
  // The list could not be read. The page has no refresh button: it reads again by itself every 15 seconds
  // (CURRENT_TASK_FALLBACK_REFRESH_MS in bridge.js) and each time it is opened.
  'tasks.list.failed': ['任务加载失败，稍后会自动重试', 'Tasks could not be loaded; trying again shortly', 'タスクを読み込めませんでした。しばらくすると自動で再試行します'],
});
