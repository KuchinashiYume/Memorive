/* Text of the inbox page by key: one row per message, zh-CN, en-US, ja-JP (see shared/i18n.js). The older
   texts of the page are translated by their Chinese wording (shared/words.js). */
Memorive.i18n.define({
  'inbox.wait.embedding': ['向量模型不可用', 'Embedding unavailable', '埋め込みモデル利用不可'],
  // The line under the logic review choice of the chosen card (shared/review.js).
  'inbox.logic.queued': ['原文就绪后排队，使用为它选的模型。', 'Queues when the source is ready, using the model chosen for it.', '原文の準備後に、選択したモデルで実行します。'],
  'inbox.logic.frozen': ['已随任务冻结；更改只适用于新任务。', 'Frozen for this task; changes require a new task.', 'このタスクで固定済みです。変更には新しいタスクが必要です。'],
  // A queued card waiting for models (shared/review.js): the note beside its state, and on hover the note in full.
  'inbox.wait.models': ['模型未配好', 'Models not set', 'モデル未設定'],
  'inbox.wait.models.tip': ['{label}：流程里有一步还没有模型或密钥。到 设置 › 当前流程模型映射 设好。', '{label}: a step of the workflow has no model or key yet. Set them in Settings › Workflow Model Mapping.', '{label}：処理のステップにモデルかキーがまだありません。設定 › 現在のフローモデル割り当て で設定してください。'],
  // The "!" beside the automatic-run switch while queued files wait for the workflow's models (bridge.js).
  'inbox.auto.models-missing': ['流程里有一步还没有模型或密钥。到 设置 › 当前流程模型映射 设好。', 'A step of the workflow has no model or key yet. Set them in Settings › Workflow Model Mapping.', '処理のステップにモデルかキーがまだありません。設定 › 現在のフローモデル割り当て で設定してください。'],
  // Files handed to a task, newest first (inbox.projection processed, at most 100): what became of each and a way
  // to its task (bridge.js).
  'inbox.processed': ['已处理 · {count}', 'Processed · {count}', '処理済み · {count}'],
  'inbox.processed.open': ['查看任务', 'Open task', 'タスクを見る'],
  'inbox.processed.state.SUCCEEDED': ['已完成', 'Done', '完了'],
  'inbox.processed.state.FAILED': ['失败', 'Failed', '失敗'],
  'inbox.processed.state.CANCELLED': ['已取消', 'Cancelled', '取消済み'],
  'inbox.processed.state.RUNNING': ['处理中', 'Running', '処理中'],
  // The analysis choice of the chosen card (shared/review.js, inbox.set_processing_plan): the plan of this paper,
  // by default the one in the settings. {plan} is one of the two plan names below.
  'inbox.plan.label': ['做分析', 'Analyse', '分析する'],
  'inbox.plan.settings': ['按设置：{plan}。在这里改只对这篇生效。', 'From the settings: {plan}. A change here is for this paper only.', '設定どおり：{plan}。ここで変えるとこの論文だけに適用します。'],
  'inbox.plan.chosen': ['这篇：{plan}。', 'This paper: {plan}.', 'この論文：{plan}。'],
  'inbox.plan.frozen': ['已随任务冻结：{plan}。', 'Frozen with the task: {plan}.', 'タスクとともに固定：{plan}。'],
  'inbox.plan.base_card': ['只做基础卡', 'base card only', '基本カードのみ'],
  'inbox.plan.card_with_analysis': ['卡片和分析', 'card and analysis', 'カードと分析'],
});
