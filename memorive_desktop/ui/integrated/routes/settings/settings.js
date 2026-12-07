/* The settings page: loading and saving settings (settings.*), the shared save and revert of every panel
   (registerSaveParticipant), API and CLI model services and their checks, local models, refinement, the desk
   assistant, the developer editor, network tests and appearance. Publishes
   Memorive.settingsBridge (call, refresh, registerSaveParticipant, syncSaveState, notify, nativeAction,
   ...), which the other settings scripts, the chat page and app.py's self-test use, and
   Memorive.settingsText (text, language), the page's own texts by key in the three languages. The web
   recording extension is in browser-companion.js, the buttons of documents and external viewing in
   document-viewer.js, those of about and version in about.js, the reset of one category to its defaults in
   scoped-reset.js, the rules for model services in model-rules.js. */
(() => {
  'use strict';

  const root = document.getElementById('desktop-settings-preview');
  if (!root) return;

  const SETTINGS_METHODS = Object.freeze([
    'settings.leaderboard_get', 'settings.leaderboard_save', 'settings.leaderboard_refresh',
    'settings.get_contract', 'settings.get_state', 'settings.register_directory',
    'settings.external_sources_get', 'settings.external_sources_save',
    'settings.external_sources_refresh', 'settings.external_model_reference',
    'settings.cli_template_prepare', 'settings.preview', 'settings.save', 'settings.save_cli_services', 'settings.revert', 'settings.reset_scope',
    'settings.export_redacted', 'settings.import_redacted', 'settings.capability_state',
    'settings.credential_create', 'settings.credential_replace',
    'settings.credential_status', 'settings.credential_delete', 'settings.model_service_remove',
    'settings.verify_api_model', 'settings.verify_cli_model', 'settings.test_workflow_node',
    'settings.start_api_verification', 'settings.api_verification_status', 'settings.list_api_models', 'settings.preview_api_request',
    'settings.start_workflow_exam', 'settings.workflow_exam_status', 'settings.cancel_workflow_exam',
    'settings.start_cli_verification', 'settings.cli_verification_status',
    'settings.cancel_cli_verification',
    'settings.diagnostics', 'settings.support_bundle', 'settings.effect_metrics',
    'local_models.bootstrap', 'local_models.list', 'local_models.discover', 'local_models.endpoint_save',
    'local_models.endpoint_remove', 'local_models.verify', 'local_models.effect_metrics',
    'sessions.refinement_settings_get', 'sessions.refinement_settings_save',
    'assistant.preference_get', 'assistant.preference_save'
  ]);
  const nodeByStep = new Map([
    ['data-review','data_review'], ['logic-review','logic_review'], ['ingest', 'ingest'], ['embedding', 'chunk_embedding'], ['card', 'card_distill'],
    ['card-review', 'transport_review'], ['admission', 'card_admission'],
    ['context', 'context_pack'], ['analysis', 'analysis'],
    ['judgment-review', 'judgment_review'], ['human', 'human_judgment']
  ]);
  let state = null;
  let contract = null;
  let capabilityState = null;
  let effects = null;
  let localModelsState = null;
  let refinementState = null;
  let assistantPreferences = null;
  let localModelBusy = false;
  let requestSequence = 0;
  let lastReceipt = null;
  let lastMutationReceipt = null;
  let bootstrapPromise = null;
  let toastTimer = 0;
  let applyingState = false;
  let cliDraftDirty = false;
  let cliDraftServices = null, cliImportPreview = null;
  let cliSaveInFlight = false;
  let settingsSaveInFlight = false;
  let cliValidationInFlight = false;
  let apiValidationInFlight = false;
  let replacingCredentialRef = null;
  let replacingConfigId = null;
  let credentialDraftGeneration = 0;
  let settingsAppliedOnce = false;
  // Scoped display changes are not an instruction to downgrade global settings.
  let settingsModeDraft = null;
  const confirmedRiskIds = new Set();
  const developerEditorMetrics = {
    save_count: 0,
    validation_failure_count: 0,
    secret_field_block_count: 0,
    credential_write_count: 0,
    api_key_scrub_count: 0,
    last_scope: null,
    last_status: 'READY',
    last_error: null,
    dirty: { api: false, cli: false, workflow: false },
    baseline: { api: '', cli: '', workflow: '' },
    diff_open: { api: false, cli: false, workflow: false },
    syntax_token_count: { api: 0, cli: 0, workflow: 0 },
    diff_added_count: { api: 0, cli: 0, workflow: 0 },
    diff_removed_count: { api: 0, cli: 0, workflow: 0 }
  };

  // Model service rules shared with the developer editor (model-rules.js).
  const {
    modelSegmentPattern,
    apiModelPattern,
    cliModelPattern,
    apiProtocolValues,
    apiProtocolLabels,
    KIMI_API_ENDPOINTS,
    modelDescriptor,
    providerIdentity,
    isKimiService,
    applyKimiAutoDetection,
    isKnownOfficialApiProvider,
    inferApiModelCapability,
    apiConnectionState,
    modelIdentity,
    examProviderFamily,
    localModelDisplayName,
    normalizeLocalCapabilities,
  } = Memorive.settingsModelRules;
  const q = (selector) => root.querySelector(selector);
  const qa = (selector) => [...root.querySelectorAll(selector)];
  const activeSettingsMode = () => {
    const mode = q('.desktop-settings-shell')?.dataset.settingsMode;
    return ['normal', 'advanced', 'developer'].includes(mode) ? mode : 'normal';
  };
  const persistedSettingsMode = (mode) => (
    mode === 'developer' ? 'DEVELOPER' : mode === 'advanced' ? 'ADVANCED' : 'NORMAL'
  );
  const settingsDraftMode = () => settingsModeDraft ?? state?.settings?.mode ?? 'NORMAL';
  const SETTINGS_TRANSLATIONS = Object.freeze({
    'en-US': Object.freeze({
      'local.custom.title': 'Add another local service',
      'local.protocol.aria': 'View supported local model service protocols',
      'local.protocol.help': 'Memorive auto-detects common local model services. The three presets use two model-list protocols: native Ollama and OpenAI-compatible. llama.cpp is a dedicated OpenAI-compatible preset; compatible products are not limited to these brands.',
      'local.name.label': 'Display name',
      'local.name.placeholder': 'e.g. My LM Studio',
      'local.kind.label': 'Service type',
      'local.kind.ollama': 'Ollama (native API)',
      'local.kind.openai': 'OpenAI-compatible (LM Studio, vLLM, LocalAI, Jan, etc.)',
      'local.kind.llama': 'llama.cpp Server (OpenAI-compatible preset)',
      'local.endpoint.label': 'Local service address',
      'local.endpoint.help': 'Ollama uses /api/tags; the other two presets use /v1/models. Only 127.0.0.1 or ::1 is accepted.',
      'local.add': 'Add',
      'local.detect': 'Detect local services',
      'local.detecting': 'Detecting',
      'local.detecting.status': 'Detecting local services…',
      'local.adapter.ollama': 'Ollama native',
      'local.adapter.llama': 'llama.cpp · OpenAI-compatible',
      'local.adapter.openai': 'OpenAI-compatible',
      'local.verify': 'Verify model list',
      'local.verify.again': 'Verify again',
      'local.verifying': 'Verifying…',
      'local.remove': 'Remove',
      'local.reachable': 'Local service reachable',
      'local.unreachable': 'Local service not responding',
      'local.models': 'Models: {models}',
      'local.models.none': 'No models were returned.',
      'local.summary': '{services} service(s) connected, {models} model(s) available.',
      'local.summary.none': 'No available local service detected.',
      'local.detect.failed': 'Detection failed. Please try again.',
      'local.detect.complete': 'Detection complete: {models} model(s).',
      'local.detect.empty': 'Detection complete: no service responded.',
      'local.added': 'Local service added.',
      'local.already_listed': 'A service at this address is already in the list.',
      'local.verify.reachable': 'Service reachable; {models} model(s) available.',
      'local.verify.unreachable': 'Local service not responding: {error}',
      'local.removed': 'Custom local model endpoint removed.',
      'workflow.status.disabled': 'Disabled',
      'workflow.status.not-planned': 'Skipped with analysis',
      'workflow.status.conflict': 'Duplicates the upstream production model',
      'workflow.status.review-unconfigured': 'Heterogeneous reviewer not configured',
      'workflow.status.api-unconfigured': 'Saved API model not assigned',
      'workflow.status.ready': 'Ready',
      'workflow.status.model-unavailable': 'Verification required',
      'refinement.model.title': 'Refinement model',
      'refinement.model.help': 'Only saved, available models are listed. Refinement does not run until a model is configured.',
      'refinement.model.none': 'No model configured',
      'refinement.content.title': 'Refinement content',
      'refinement.content.help': '',
      'refinement.tasks.title': 'Extract tasks',
      'refinement.tasks.help': '',
      'refinement.risks.title': 'Extract risks',
      'refinement.risks.help': '',
      'refinement.saved.toast': 'Conversation refinement settings saved.',
      'assistant.title': 'Desktop assistant',
      'assistant.help': '',
      'assistant.enabled.aria': 'Enable desktop assistant',
      'assistant.show': 'Show assistant',
      'assistant.hide': 'Hide assistant',
      'assistant.status.enabled': 'Enabled; the navigation logo and these controls stay in sync.',
      'assistant.status.disabled': 'Disabled; settings are retained, but the assistant will not appear automatically.',
      'assistant.saved.toast': 'Desktop assistant settings saved and synchronized.',
      'assistant.action.shown': 'Desktop assistant shown.',
      'assistant.action.hidden': 'Desktop assistant hidden.',
      'shortcut.name.placeholder': 'Up to 20 characters'
    }),
    'ja-JP': Object.freeze({
      'local.custom.title': '別のローカルサービスを追加',
      'local.protocol.aria': '対応するローカルモデルサービスのプロトコルを表示',
      'local.protocol.help': 'Memorive は一般的なローカルモデルサービスを自動検出します。3 つのプリセットは、Ollama ネイティブと OpenAI 互換の 2 種類のモデル一覧プロトコルを使用します。llama.cpp は OpenAI 互換の専用プリセットで、対応製品はこの 3 ブランドに限定されません。',
      'local.name.label': '表示名',
      'local.name.placeholder': '例：自分の LM Studio',
      'local.kind.label': 'サービスタイプ',
      'local.kind.ollama': 'Ollama（ネイティブ API）',
      'local.kind.openai': 'OpenAI 互換（LM Studio、vLLM、LocalAI、Jan など）',
      'local.kind.llama': 'llama.cpp Server（OpenAI 互換プリセット）',
      'local.endpoint.label': 'ローカルサービスアドレス',
      'local.endpoint.help': 'Ollama は /api/tags、ほかの 2 プリセットは /v1/models を使用します。127.0.0.1 または ::1 のみ受け付けます。',
      'local.add': '追加',
      'local.detect': 'ローカルサービスを検出',
      'local.detecting': '検出中',
      'local.detecting.status': 'ローカルサービスを検出しています…',
      'local.adapter.ollama': 'Ollama ネイティブ',
      'local.adapter.llama': 'llama.cpp・OpenAI 互換',
      'local.adapter.openai': 'OpenAI 互換',
      'local.verify': 'モデル一覧を検証',
      'local.verify.again': '再検証',
      'local.verifying': '検証中…',
      'local.remove': '削除',
      'local.reachable': 'ローカルサービスに接続可能',
      'local.unreachable': 'ローカルサービスが応答しません',
      'local.models': 'モデル：{models}',
      'local.models.none': 'モデルを取得できませんでした。',
      'local.summary': '{services} 件のサービスに接続し、{models} 件のモデルを利用できます。',
      'local.summary.none': '利用可能なローカルサービスは検出されませんでした。',
      'local.detect.failed': '検出に失敗しました。もう一度お試しください。',
      'local.detect.complete': '検出完了：{models} 件のモデル。',
      'local.detect.empty': '検出完了：応答するサービスはありません。',
      'local.added': 'ローカルサービスを追加しました。',
      'local.already_listed': 'このアドレスのサービスはすでに一覧にあります。',
      'local.verify.reachable': 'サービスに接続できました。{models} 件のモデルを利用できます。',
      'local.verify.unreachable': 'ローカルサービスが応答しません：{error}',
      'local.removed': 'カスタムのローカルモデルエンドポイントを削除しました。',
      'workflow.status.disabled': '無効',
      'workflow.status.not-planned': '分析とともにスキップ',
      'workflow.status.conflict': '上流の生成モデルと重複',
      'workflow.status.review-unconfigured': '異種照合モデル未設定',
      'workflow.status.api-unconfigured': '保存済み API モデル未割り当て',
      'workflow.status.ready': '準備完了',
      'workflow.status.model-unavailable': '検証が必要',
      'refinement.model.title': '精製モデル',
      'refinement.model.help': '保存済みで利用可能なモデルだけを表示します。未設定の場合、精製は実行されません。',
      'refinement.model.none': 'モデル未設定',
      'refinement.content.title': '精製する内容',
      'refinement.content.help': '',
      'refinement.tasks.title': 'タスクを抽出',
      'refinement.tasks.help': '',
      'refinement.risks.title': 'リスクを抽出',
      'refinement.risks.help': '',
      'refinement.saved.toast': '会話精製の設定を保存しました。',
      'assistant.title': 'デスクトップ助手',
      'assistant.help': '',
      'assistant.enabled.aria': 'デスクトップ助手を有効化',
      'assistant.show': '助手を表示',
      'assistant.hide': '助手を非表示',
      'assistant.status.enabled': '有効です。ナビゲーションロゴとここでの操作は同期します。',
      'assistant.status.disabled': '無効です。設定は保持されますが、助手は自動表示されません。',
      'assistant.saved.toast': 'デスクトップ助手の設定を保存し、同期しました。',
      'assistant.action.shown': 'デスクトップ助手を表示しました。',
      'assistant.action.hidden': 'デスクトップ助手を非表示にしました。',
      'shortcut.name.placeholder': '20 文字以内'
    })
  });
  const settingsLanguage = () => {
    const raw = q('#settings-language')?.value || state?.settings?.preferences?.language || root.lang || document.documentElement.lang || 'zh-CN';
    if (String(raw).toLowerCase().startsWith('ja')) return 'ja-JP';
    if (String(raw).toLowerCase().startsWith('en')) return 'en-US';
    return 'zh-CN';
  };
  const COPY_SETTINGS = Object.freeze({"browser.title":["网页录入", "Web recording", "ウェブ記録"],"browser.help.aria":["查看网页录入说明", "About web recording", "ウェブ記録について"],"browser.progress.aria":["网页录入插件状态", "Web recording extension status", "ウェブ記録の拡張機能の状態"],"browser.progress.not-started":["未开始", "Not started", "未開始"],"browser.progress.identity":["等待浏览器连接", "Waiting for the browser", "ブラウザーの接続を待っています"],"browser.progress.setup":["正在准备浏览器组件", "Preparing the browser component", "ブラウザー用コンポーネントを準備中"],"browser.progress.error":["连接失败，请重试。", "Connection failed; try again.", "接続できませんでした。もう一度お試しください。"],"browser.error.disconnected":["浏览器插件未连接，请确认扩展已启用后重试。", "The browser extension is not connected. Make sure it is enabled, then try again.", "ブラウザーの拡張機能が接続されていません。有効になっていることを確認してから、もう一度お試しください。"],"browser.badge.unconfigured":["未配置", "Not set up", "未設定"],"browser.badge.prepared":["待连接", "Awaiting connection", "接続待ち"],"browser.badge.connected":["已连接", "Connected", "接続済み"],"browser.badge.update":["可更新", "Update available", "更新あり"],"browser.badge.incomplete":["未完成", "Not finished", "未完了"],"browser.stage.prepared":["组件已准备", "Component ready", "コンポーネント準備済み"],"browser.stage.wait-prepared":["等待准备组件", "Waiting for the component", "コンポーネントの準備待ち"],"browser.stage.connected":["{browser} 已连接", "{browser} connected", "{browser} 接続済み"],"browser.stage.connected-short":["浏览器已连接", "Browser connected", "ブラウザー接続済み"],"browser.toast.current":["已配置", "Already set up", "設定済み"],"browser.toast.load-plugin":["请在扩展页加载插件文件夹", "Load the extension folder on the extensions page", "拡張機能ページで拡張機能フォルダーを読み込んでください"],"browser.toast.prepared":["已准备组件文件夹；请在所选浏览器的扩展页加载一次。", "The component folder is ready; load it once on the chosen browser's extensions page.", "コンポーネントのフォルダーを準備しました。選んだブラウザーの拡張機能ページで一度読み込んでください。"],"browser.toast.updated":["插件文件夹已更新；请在扩展页重新加载插件。", "The extension folder is updated; reload the extension on the extensions page.", "拡張機能フォルダーを更新しました。拡張機能ページで再読み込みしてください。"],"browser.progress.manual-load":["待加载插件", "Load the extension", "拡張機能の読み込み待ち"],"browser.help":["请在浏览器中加载插件文件夹", "Load the extension folder in your browser", "ブラウザーで拡張機能フォルダーを読み込んでください"],"local.protocol.help":["发现本机模型服务", "Discover local model services", "ローカルモデルサービスを検出"],"local.endpoint.help":["Ollama 使用 /api/tags；其余两类使用 /v1/models。", "Ollama uses /api/tags; the other two use /v1/models.", "Ollama は /api/tags、他の 2 種類は /v1/models を使います。"],"local.detect":["发现模型", "Discover models", "モデルを検出"],"local.verify":["验证", "Verify", "検証"],"refinement.model.help":["请先添加可用模型", "Add an available model first", "利用可能なモデルを追加してください"],"refinement.model.help.listed":["只列出已保存、可用的模型。", "Only saved, available models are listed.", "保存済みで利用可能なモデルだけを表示します。"],"refinement.content.help":["", "", ""],"refinement.tasks.help":["", "", ""],"refinement.risks.help":["", "", ""],"refinement.status.ready":["就绪", "Ready", "準備完了"],"refinement.status.unselected":["未选择 · 请选择精炼模型", "Not selected · choose a refinement model", "未選択 · 精製モデルを選んでください"],"refinement.status.removed":["已移除 · 原来的模型已不在，请重新选择", "Removed · the chosen model is gone; choose another", "削除済み · 選んだモデルがありません。選び直してください"],"refinement.status.unavailable":["暂不可用 · 请检查模型服务", "Unavailable · check the model service", "一時的に利用不可 · モデルサービスを確認してください"],"refinement.saved.toast":["已保存", "Saved", "保存済み"],"browser.setup":["连接浏览器", "Connect browser", "ブラウザーに接続"],"browser.setup.continue":["继续连接", "Continue connecting", "接続を続ける"],"browser.setup.update":["更新浏览器扩展", "Update the extension", "拡張機能を更新"],"browser.setup.current":["浏览器已连接", "Browser connected", "ブラウザー接続済み"],"browser.stage.wait-connected":["等待插件连接", "Waiting for the extension", "拡張機能の接続待ち"],"browser.toast.identity":["网页录入插件 {version} 已连接", "Web recording extension {version} connected", "ウェブ記録の拡張機能 {version} が接続されました"],"assistant.status.enabled":["已启用", "Enabled", "有効"],"assistant.status.disabled":["已关闭", "Disabled", "無効"],"assistant.saved.toast":["已保存", "Saved", "保存済み"],"start.failed.service":["设置读取失败：本地服务未连接，请稍后再进入设置。", "Could not read the settings: the local service is not connected. Open Settings again later.", "設定を読み込めません：ローカルサービス未接続です。後で設定を開き直してください。"],"start.failed":["设置读取失败，请稍后再进入设置。", "Could not read the settings. Open Settings again later.", "設定を読み込めません。後で設定を開き直してください。"],"network.failed.timeout":["连接超时，请检查网络或代理。", "The connection timed out. Check the network or proxy.", "接続がタイムアウトしました。ネットワークまたはプロキシを確認してください。"],"network.failed.unreachable":["连不上网络，请检查网络或代理。", "Could not connect. Check the network or proxy.", "接続できません。ネットワークまたはプロキシを確認してください。"],"network.failed.proxy":["代理设置不对，请检查代理方式和地址。", "The proxy setting is not valid. Check the proxy mode and address.", "プロキシ設定が正しくありません。方式とアドレスを確認してください。"],"network.failed.timeout-setting":["超时时间要在 1 到 600 秒之间。", "The timeout must be between 1 and 600 seconds.", "タイムアウトは 1〜600 秒で指定してください。"],"network.failed.other":["检查没有完成，请检查网络或代理后再试。", "The check did not finish. Check the network or proxy and try again.", "確認を完了できませんでした。ネットワークまたはプロキシを確認して再試行してください。"],"network.failed.toast":["网络检查失败：{reason}", "Network check failed: {reason}", "ネットワーク確認に失敗しました：{reason}"]});
  const uiText = (key, fallback, params = {}) => {
    const language = settingsLanguage();
    const compact = COPY_SETTINGS[key];
    const filled = (value) => Object.entries(params).reduce((text, [name, replacement]) => text.replaceAll(`{${name}}`, String(replacement)), value);
    const value = compact ? compact[language === 'en-US' ? 1 : language === 'ja-JP' ? 2 : 0] : (SETTINGS_TRANSLATIONS[language]?.[key] || fallback);
    return Memorive.i18n.note(filled(value), filled(compact ? compact[0] : fallback));
  };
  const setText = (selector, key, fallback) => {
    const element = q(selector);
    if (element) element.textContent = uiText(key, fallback);
  };
  // The help under the refinement model's title asks for a model only while there is none to choose.
  const renderRefinementHelp = () => {
    const none = !(refinementState?.model_options || []).length;
    setText('#settings-refinement-model-title + small', none ? 'refinement.model.help' : 'refinement.model.help.listed',
      none ? '请先添加可用模型' : '只列出已保存、可用的模型。');
  };
  const applySettingsLocale = () => {
    setText('#settings-local-model-custom-title', 'local.custom.title', '添加其他本机服务');
    const protocolHelp = q('#settings-local-model-protocol-help');
    if (protocolHelp) protocolHelp.setAttribute('aria-label', uiText('local.protocol.aria', '查看支持的本机模型服务协议'));
    setText('#settings-local-model-protocol-tip', 'local.protocol.help', '自动检测常见的本机模型服务，支持 Ollama 和 OpenAI 兼容两种接口。');
    setText('#settings-local-model-name-label', 'local.name.label', '显示名称');
    setText('#settings-local-model-kind-label', 'local.kind.label', '服务类型');
    setText('#settings-local-model-endpoint-label', 'local.endpoint.label', '本机服务地址');
    setText('#settings-local-model-endpoint-help', 'local.endpoint.help', 'Ollama 使用 /api/tags；其余两类使用 /v1/models。');
    const localName = q('#settings-local-model-name');
    if (localName) localName.placeholder = uiText('local.name.placeholder', '例如 我的 LM Studio');
    const kind = q('#settings-local-model-kind');
    if (kind) {
      const labels = {
        ollama: uiText('local.kind.ollama', 'Ollama（原生 API）'),
        openai_compatible: uiText('local.kind.openai', 'OpenAI 兼容（LM Studio、vLLM、LocalAI、Jan 等）'),
        llama_cpp: uiText('local.kind.llama', 'llama.cpp Server（OpenAI 兼容预设）')
      };
      [...kind.options].forEach((option) => { if (labels[option.value]) option.textContent = labels[option.value]; });
    }
    setText('#settings-local-model-add', 'local.add', '添加');
    if (!localModelBusy) setText('[data-local-model-refresh-label]', 'local.detect', '发现模型');
    setText('#settings-refinement-model-title', 'refinement.model.title', '精炼模型');
    renderRefinementHelp();
    setText('#settings-browser-companion-title', 'browser.title', '网页录入');
    const browserHelp = q('#settings-browser-companion-help');
    if (browserHelp) browserHelp.setAttribute('aria-label', uiText('browser.help.aria', '查看网页录入说明'));
    setText('#settings-browser-companion-tip', 'browser.help', '请在浏览器中加载插件文件夹');
    q('.desktop-settings-browser-stage-grid')?.setAttribute('aria-label', uiText('browser.progress.aria', '网页录入插件状态'));
    // The setup button's words depend on the extension's state.
    companion().rerender();
    setText('#settings-refinement-content-title', 'refinement.content.title', '精炼内容');
    setText('#settings-refinement-content-title + small', 'refinement.content.help', '');
    const taskRow = q('#settings-refinement-tasks')?.closest('.switch-row');
    if (taskRow) {
      taskRow.querySelector('.switch-copy strong').textContent = uiText('refinement.tasks.title', '提取待办');
      taskRow.querySelector('.switch-copy > span:not(.desktop-refinement-help):not(.desktop-refinement-label)').textContent = uiText('refinement.tasks.help', '');
    }
    const riskRow = q('#settings-refinement-risks')?.closest('.switch-row');
    if (riskRow) {
      riskRow.querySelector('.switch-copy strong').textContent = uiText('refinement.risks.title', '提取风险');
      riskRow.querySelector('.switch-copy > span:not(.desktop-refinement-help):not(.desktop-refinement-label)').textContent = uiText('refinement.risks.help', '');
    }
    // CONVERSATION-REFINEMENT detailed design sections 3-4: typed candidates with source context,
    // human decisions, no automatic execution/ingest and no invented conclusions.
    const helpCopy={
      tasks:['记录待办项','Records to-dos','ToDo を記録します'],
      risks:['记录风险和限制', 'Records risks and limits', 'リスクと制約を記録します']
    };
    for(const [name,row] of [['tasks',taskRow],['risks',riskRow]]){
      if(!row)continue;
      let help=row.querySelector('.desktop-refinement-help');
      if(!help){
        help=document.createElement('span');
        help.className='desktop-settings-help-wrap desktop-refinement-help';
        help.innerHTML=`<span class="desktop-settings-help-trigger" role="button" tabindex="0" aria-describedby="settings-${name}-tip">?</span><span class="desktop-settings-help-tooltip" role="tooltip" id="settings-${name}-tip"></span>`;
        const label=document.createElement('span');
        label.className='desktop-refinement-label';
        const strong=row.querySelector('.switch-copy strong');
        strong.before(label);
        label.append(strong,help);
      }
      const index={'en-US':1,'ja-JP':2}[settingsLanguage()]||0;
      const tip=help.querySelector('[role=tooltip]');
      if(tip.textContent!==helpCopy[name][index])tip.textContent=helpCopy[name][index];
      help.querySelector('[role=button]').setAttribute('aria-label',row.querySelector('strong').textContent+' ?');
    }
    setText('#settings-assistant-appearance-title', 'assistant.title', '桌面助手');
    setText('#settings-assistant-appearance-help', 'assistant.help', '');
    q('#settings-assistant-enabled-appearance')?.setAttribute('aria-label', uiText('assistant.enabled.aria', '启用桌面助手'));
    setText('#settings-assistant-show', 'assistant.show', '显示');
    setText('#settings-assistant-hide', 'assistant.hide', '隐藏');
    [1, 2, 3].forEach((index) => {
      const input = q(`#settings-assistant-shortcut-name-${index}`);
      if (input) input.placeholder = uiText('shortcut.name.placeholder', '最多 20 个字符');
    });
    window.dispatchEvent(new CustomEvent('desktop:settings-locale-change', { detail: { language: settingsLanguage() } }));
  };
  Memorive.settingsText = Object.freeze({ text: uiText, language: settingsLanguage });
  const control = (id) => {
    const element = q(`#${id}`);
    if (!element) throw new Error(`SETTINGS_CONTROL_MISSING:${id}`);
    return element;
  };
  const nativeReady = () => Boolean(window.pywebview?.api?.call);

  const call = async (method, params = {}) => {
    requestSequence += 1;
    lastReceipt = {
      method,
      request_sequence: requestSequence,
      schema_version: null,
      status: 'PENDING',
      action: null,
      revision: null
    };
    let receipt;
    try {
      receipt = await Memorive.service.call(method, params);
    } catch (error) {
      lastReceipt = { ...lastReceipt, status: 'ERROR' };
      window.dispatchEvent(new CustomEvent('desktop:settings-receipt', { detail: lastReceipt }));
      throw new Error(`SETTINGS_CALL_FAILED:${method}:${error?.message || 'UNKNOWN'}`, { cause: error });
    }
    lastReceipt = {
      method,
      request_sequence: requestSequence,
      schema_version: receipt?.schema_version || null,
      status: receipt?.status || null,
      action: receipt?.action || null,
      revision: Number.isInteger(receipt?.revision) ? receipt.revision : null
    };
    if (lastReceipt.action) lastMutationReceipt = { ...lastReceipt };
    window.dispatchEvent(new CustomEvent('desktop:settings-receipt', { detail: lastReceipt }));
    return receipt;
  };

  const nativeAction = async (method, ...args) => {
    const target = window.pywebview?.api?.[method];
    if (typeof target !== 'function') throw new Error(`LOCAL_ACTION_NOT_AVAILABLE:${method}`);
    return target(...args);
  };

  const companion = () => Memorive.browserCompanion;

  const showToast = (message) => {
    const toast = q('#settings-toast');
    if (!toast) return;
    const copy = toast.querySelector('span');
    if (copy) copy.textContent = message;
    window.clearTimeout(toastTimer);
    toast.classList.remove('is-fading');
    toast.hidden = false;
    toastTimer = window.setTimeout(() => { toast.hidden = true; }, 5000);
  };

  const setCredentialDraftPending = (pending) => {
    const button = q('#settings-validate-draft');
    if (!button) return;
    button.disabled = Boolean(pending);
    button.textContent = pending ? '处理中…' : '保存';
    if (!pending) return;
    const dot = q('#settings-draft-dot');
    const status = q('#settings-draft-status');
    if (dot) dot.className = 'status-spinner';
    if (status) status.textContent = '保存中';
  };

  const resetCredentialDraftState = () => {
    setCredentialDraftPending(false);
    const dot = q('#settings-draft-dot');
    const status = q('#settings-draft-status');
    if (dot) dot.className = 'status-dot yellow';
    if (status) status.textContent = '未保存';
  };

  const settleCredentialDraftInput = () => {
    setCredentialDraftPending(false);
    const dot = q('#settings-draft-dot');
    const status = q('#settings-draft-status');
    if (dot?.classList.contains('status-spinner')) dot.className = 'status-dot yellow';
    if (status?.textContent === '保存中') {
      status.textContent = '请修正输入后重试';
    }
  };

  const credentialErrorCopy = (error) => {
    const message = String(error?.message || error || 'UNKNOWN');
    if (message.includes('CREDENTIAL_SECRET_SIZE_INVALID')) {
      return '保存失败：API Key 超过 512 个 UTF-8 字节，请检查后重试。';
    }
    if (message.includes('CREDENTIAL_INPUT_INVALID')) {
      return '保存失败：请输入有效的 API Key。';
    }
    if (message.includes('SETTINGS_REVISION_CONFLICT')) {
      return '保存失败：设置已在其他位置更新，请刷新页面后重试。';
    }
    if (message.includes('CREDENTIAL_REFERENCE_ALREADY_EXISTS')) {
      return '保存失败：检测到已有安全凭据引用，请刷新后重试。';
    }
    if (message.includes('PARAMETER_INVALID')) {
      return '保存失败：输入未通过校验，请检查服务商、API Key 与模型名称。';
    }
    return `凭据保存失败：${message}`;
  };

  const showCredentialFailure = (error) => {
    setCredentialDraftPending(false);
    const dot = q('#settings-draft-dot');
    const status = q('#settings-draft-status');
    const copy = credentialErrorCopy(error);
    if (dot) dot.className = 'status-dot red';
    if (status) status.textContent = copy;
    showToast(copy);
  };

  const setSwitch = (id, value) => {
    const control = q(`#${id}`);
    if (control) control.setAttribute('aria-checked', String(Boolean(value)));
  };
  const switchValue = (id) => q(`#${id}`)?.getAttribute('aria-checked') === 'true';

  const setSelect = (id, value) => {
    const control = q(`#${id}`);
    if (!control) return;
    control.value = String(value);
    control.dispatchEvent(new Event('change', { bubbles: true }));
  };

  let generalDraftDirty = false, aggregateSaveInFlight = false;
  const saveParticipants = new Map();
  const extraDirty = () => [...saveParticipants.values()].some(part => part.isDirty());
  const syncSaveState = () => {
    const dirty = generalDraftDirty || cliDraftDirty || extraDirty() ||
      Object.values(developerEditorMetrics.dirty).some(Boolean);
    if (dirty) Memorive.settingsView?.setDirty?.();
    else Memorive.settingsView?.setClean?.();
    if(q('#settings-revert'))q('#settings-revert').disabled=!dirty || aggregateSaveInFlight;
    if(aggregateSaveInFlight && q('#settings-save'))q('#settings-save').disabled=true;
    if(q('#settings-save') && [...saveParticipants.values()].some(part=>part.isDirty()&&part.validate?.()===false))q('#settings-save').disabled=true;
  };
  const registerSaveParticipant = (key, participant) => {
    saveParticipants.set(key, participant);
    return () => saveParticipants.delete(key);
  };
  const markClean = () => {
    generalDraftDirty = false;
    Memorive.settingsView?.setClean?.();
    const revert = q('#settings-revert');
    if (revert) revert.disabled = !extraDirty();
    if(extraDirty())Memorive.settingsView?.setDirty?.();
  };
  const markDirty = () => {
    if (applyingState || !state) return;
    generalDraftDirty = true;
    Memorive.settingsView?.setDirty?.();
    const revert = q('#settings-revert');
    if (revert) revert.disabled = false;
  };

  const setCliDraftDirty = (dirty = true) => {
    cliDraftDirty = Boolean(dirty);
    if (cliDraftDirty) markDirty();
  };

  const riskIds = (settings) => {
    const ids = [];
    for (const node of settings?.workflow?.nodes || []) {
      if (['card_admission','human_judgment','data_review'].includes(node.node_id)) continue;
      if (node.retry_count <= 1) ids.push(`RETRY_LOW:${node.node_id}:${node.retry_count}`);
      else if (node.retry_count > 5) ids.push(`RETRY_HIGH:${node.node_id}:${node.retry_count}`);
    }
    return ids.sort();
  };

  // Older profiles can still decline the window's panel writes. Enable them using the saved
  // settings and their revision, without collecting or committing any edits in the form.
  let enablingPanelMemory = null;
  const enablePanelMemory = () => {
    if (!enablingPanelMemory) enablingPanelMemory = (async () => {
      const saved = await call('settings.get_state', {});
      if (saved.settings.preferences.remember_panel_state) return;
      saved.settings.preferences.remember_panel_state = true;
      saved.settings.preferences.restore_last_view = true;
      const receipt = await call('settings.save', { settings:saved.settings, expected_revision:saved.revision,
        confirmed_risk_ids:riskIds(saved.settings) });
      if (state?.revision === saved.revision) {
        state.revision = receipt.revision;
        state.settings.preferences.remember_panel_state = true;
        state.settings.preferences.restore_last_view = true;
      }
    })().finally(() => { enablingPanelMemory = null; });
    return enablingPanelMemory;
  };

  const create = (tag, className, text) => {
    const element = document.createElement(tag);
    if (className) element.className = className;
    if (text !== undefined) element.textContent = text;
    return element;
  };

  const providerReference = (provider) => {
    if (!state?.settings) return null;
    const matchingServices = state.settings.model_services.filter(
      (service) => providerIdentity(service.provider) === providerIdentity(provider)
    );
    const references = [...new Set(matchingServices.map((service) => service.credential_ref))];
    if (references.length !== 1) return null;
    return state.settings.credential_references.find(
      (reference) => reference.credential_ref === references[0]
    ) || null;
  };

  // settings.credential_replace stores the key under Memorive's own reference and returns it. A reference
  // elsewhere (an imported settings file can carry one) moves there with every config that used it, so a
  // draft read before the call is moved the same way.
  const movedCredentialRef = (services, from, to) => {
    if (!from || !to || from === to) return;
    for (const service of services) {
      if (service.credential_ref === from) service.credential_ref = to;
      for (const [name, ref] of Object.entries(service.api_header_refs || {})) {
        if (ref === from) service.api_header_refs[name] = to;
      }
    }
  };

  const cachedWorkflowExamScore = (nodeId, identity) => {
    if (!nodeId || !identity) return null;
    const entries = state?.workflow_exam_score_catalog?.entries;
    if (!Array.isArray(entries)) return null;
    const row = entries.find((candidate) => candidate?.node_id === nodeId
      && Object.entries(identity).every(([key, value]) => candidate?.[key] === value));
    return Number.isInteger(row?.score) && row.score >= 0 && row.score <= 100
      ? row.score : null;
  };
  Memorive.workflowNodeIds = Object.fromEntries(nodeByStep);
  Memorive.workflowExamScore = cachedWorkflowExamScore;

  const configuredModelOptions = (settings) => {
    const apiOptions = (settings.model_services || []).map((service) => {
    const reference = (settings.credential_references || []).find((row) => row.credential_ref === service.credential_ref);
    const stored = reference?.status === 'STORED_UNVERIFIED';
    const stateValue = !stored || service.connection_status === 'INVALID'
      ? 'red'
      : service.connection_status === 'AVAILABLE' ? 'green' : 'yellow';
    const capabilities = [inferApiModelCapability(service.provider, service.model_name)];
    return {
      profileRef: service.config_id,
      model: modelDescriptor(service),
      modelKey: modelIdentity(service),
      examIdentity: {
        profile_kind: 'API',
        provider_family: examProviderFamily(service),
        model_name: service.model_name,
        thinking: service.thinking === true,
        tier: service.tier
      },
      capabilities,
      embeddingEligible: capabilities.includes('EMBEDDING')
        && stored && service.connection_status === 'AVAILABLE',
      rerankerEligible: capabilities.some(value => ['RERANKER', 'CHAT'].includes(value))
        && stored && service.connection_status === 'AVAILABLE',
      state: stateValue,
      note: stored ? `API · ${service.provider}` : `API · ${service.provider} · 凭据引用缺失`
    };
    });
    const cliOptions = (settings.cli_services || [])
      .filter((service) => service.enabled)
      .flatMap((service) => (service.models || []).map((model) => ({
        profileRef: model.profile_ref,
        model: model.display_name || model.model_name,
        modelKey: [model.model_name, service.adapter_id, model.thinking_mode || '',...(service.adapter_id==='command_template'?[service.config_id,model.verification?.configuration_sha256||'unverified']:[])]
          .map((value) => String(value).trim().normalize('NFKC').toLowerCase())
          .join('|'),
        examIdentity: {
          profile_kind: 'CLI',
          ...(service.adapter_id==='command_template'?{config_id:service.config_id,configuration_sha256:model.verification?.configuration_sha256||null}:{}),
          adapter_id: service.adapter_id,
          model_name: model.model_name,
          thinking_mode: model.thinking_mode || ''
        },
        capabilities: service.adapter_id==='command_template' ? [...(service.template?.capabilities?.structured_output?['CHAT']:[]),...(service.template?.capabilities?.images?['OCR']:[])] : ['CHAT'],
        embeddingEligible: false,
        rerankerEligible: (service.adapter_id === 'codex_cli' || service.adapter_id==='command_template' && service.template?.capabilities?.structured_output) && model.connection_status === 'AVAILABLE',
        state: model.connection_status === 'AVAILABLE'
          ? 'green' : model.connection_status === 'INVALID' ? 'red' : 'yellow',
        note: `CLI · ${service.display_name} · ${model.model_name}`
      })));
    const localOptions = (localModelsState?.recognized_models || []).map((model) => {
      const capabilities = normalizeLocalCapabilities(model);
      return {
        profileRef: model.profile_ref,
        model: localModelDisplayName(model),
        modelKey: `local|${model.endpoint_id}|${String(model.model_name).normalize('NFKC').toLowerCase()}`,
        examIdentity: {
          profile_kind: 'LOCAL',
          endpoint_kind: model.endpoint_kind,
          model_name: model.model_name,
          model_digest: String(model.model_digest || '').toUpperCase()
        },
        capabilities,
        embeddingEligible: capabilities.includes('EMBEDDING')
          && model.connection_status === 'AVAILABLE'
          && model.endpoint_kind === 'ollama'
          && model.exact_identity_available === true
          && model.execution_eligible === true,
        rerankerEligible: capabilities.some(value => ['RERANKER', 'CHAT'].includes(value))
          && model.connection_status === 'AVAILABLE'
          && ['loopback_reranker', 'ollama'].includes(model.endpoint_kind)
          && model.exact_identity_available === true
          && model.execution_eligible === true,
        state: model.connection_status === 'AVAILABLE' ? 'green' : 'yellow',
        note: `[本地] ${model.endpoint_name}`
      };
    });
    return [...localOptions, ...apiOptions, ...cliOptions];
  };

  const publishWorkflowConsumers = (settings, revision) => {
    const enabled = {};
    const retries = {};
    const models = {};
    const profileRefs = {};
    const fallbackProfileRefs = {};
    const profileSources = {};
    const scores = {};
    const serviceById = new Map(settings.model_services.map((service) => [service.config_id, service]));
    for (const cliService of settings.cli_services || []) {
      for (const model of cliService.models || []) {
        serviceById.set(model.profile_ref, { ...model, provider: cliService.display_name, cli: true });
      }
    }
    for (const localModel of localModelsState?.recognized_models || []) {
      serviceById.set(localModel.profile_ref, { ...localModel, local: true });
    }
    for (const node of settings.workflow.nodes) {
      const step = [...nodeByStep].find(([, nodeId]) => nodeId === node.node_id)?.[0];
      if (!step) continue;
      enabled[step] = node.enabled ?? contract?.workflow_enabled_defaults?.[node.node_id];
      retries[step] = node.retry_count;
      profileRefs[step] = node.profile_ref || '';
      fallbackProfileRefs[step] = node.fallback_profile_ref || '';
      profileSources[step] = node.profile_source_node_id || '';
      scores[step] = Number.isInteger(node.test_score) ? node.test_score : null;
      const service = serviceById.get(node.profile_ref);
      if (service) models[step] = service.cli || service.local ? (service.display_name || service.model_name) : modelDescriptor(service);
      else if (step === 'card' || step === 'analysis') models[step] = '尚未映射已配置模型';
    }
    const localModelProfiles = (localModelsState?.recognized_models || []).map((model) => ({
      ...model,
      display_name: model.display_name || `[本地] ${model.model_name}`
    }));
    const detail = {
      template: {
        revision: Math.max(1, revision + 1), enabled, retries, models,
        profileRefs, fallbackProfileRefs, profileSources, scores,
        // The data review's automatic checks (model-picker.js).
        numericReview: settings.workflow.numeric_review
      },
      configuredModelOptions: configuredModelOptions(settings),
      localModelProfiles
    };
    Memorive.localModelProfiles = localModelProfiles;
    Memorive.workflowSync = detail;
    window.dispatchEvent(new CustomEvent('desktop:workflow-config-updated', { detail }));
    return detail;
  };

  const apiReasoningControl = (service = {}) => {
    const entries = state?.api_reasoning_profiles?.[service.model_name] || [];
    const protocol = service.api_protocol || 'AUTO';
    const provider = String(service.provider || '').normalize('NFKC').toLowerCase().replace(/[^a-z0-9\u4e00-\u9fff]/g, '').replace(/apikey[a-z0-9]*$/, '');
    let host = '';
    try { host = new URL(service.api_base_url).hostname.toLowerCase(); } catch (_) { /* AUTO has no endpoint yet. */ }
    const matches = entries.filter(entry => protocol === 'AUTO'
      ? (entry.auto_provider_aliases || []).includes(provider)
      : entry.protocols.includes(protocol) && entry.origins.includes(host));
    return matches.length === 1 ? matches[0] : null;
  };

  // Request settings saved as they are (API modes): the reasoning intent, the developer's request template, the
  // output limit, how the key is sent, extra header references, and the capacity the catalog reported (the system
  // writes that one). Choices shown here come from the capability the service reports; the page makes no rule.
  const API_OPTIONAL_FIELDS = Object.freeze(['api_reasoning', 'api_request_template', 'user_max_output_tokens',
    'api_auth_mode', 'api_header_refs', 'api_catalog_capacity']);
  const reasoningThinks = (intent) => ['on', 'effort', 'budget'].includes(intent?.mode);

  // Normal mode: one plain choice, as the service reports it. Advanced mode: the strength is typed freely
  // (empty follows the model, on / off, a word, or a number as a thinking budget), the known values as suggestions.
  const reasoningChoices = (control) => {
    const choices = [{key: 'default', label: '跟随模型'}];
    if (control?.thinking_mode === 'OPTIONAL') choices.push({key: 'on', label: '开启思考'}, {key: 'off', label: '关闭思考'});
    if (control?.effort_wire) for (const value of control.effort_values || []) choices.push({key: `effort:${value}`, label: `强度 ${value}`});
    return choices;
  };
  const reasoningText = (intent) => !intent || intent.mode === 'default' ? '' : ['on', 'off'].includes(intent.mode) ? intent.mode : String(intent.value);
  const reasoningFromText = (text) => !text ? {mode: 'default'} : ['on', 'off'].includes(text) ? {mode: text}
    : /^[0-9]+$/.test(text) ? {mode: 'budget', value: Number(text)} : {mode: 'effort', value: text};

  const createReasoningEditor = (service = {}) => {
    const control = apiReasoningControl(service);
    const editor = create('div', 'desktop-settings-reasoning');
    editor.dataset.reasoningEditor = '';
    const current = service.api_reasoning;
    const touch = () => { editor.dataset.touched = 'true'; markDirty(); };

    const choices = reasoningChoices(control);
    const row = create('div', 'desktop-settings-control-row mode-normal');
    const copy = create('span');
    copy.append(create('strong', '', '思考方式'), create('small', '', control?.thinking_mode === 'ALWAYS' ? '这个模型总会思考。' : '跟随模型就用服务商的默认做法。'));
    const select = create('select', 'select');
    select.dataset.reasoningSelect = '';
    select.setAttribute('aria-label', '思考方式');
    const options = [...choices];
    const key = current ? (['effort', 'budget'].includes(current.mode) ? `effort:${current.value}` : current.mode) : '';
    if (current && !options.some((choice) => choice.key === key)) options.push({key, label: reasoningText(current)});
    if (!current && service.config_id) options.unshift({key: '', label: '沿用以前的设置'});
    for (const choice of options) {
      const option = create('option', '', choice.label);
      option.value = choice.key;
      select.append(option);
    }
    select.value = current ? key : service.config_id ? '' : 'default';
    row.append(copy, select);
    row.hidden = !service.model_name || options.length < 2;

    const advanced = create('div', 'mode-advanced desktop-settings-model-profile-grid');
    advanced.hidden = true;
    const field = (label, input) => {
      const wrap = create('label', 'field-label mode-advanced', label);
      wrap.hidden = true;
      wrap.append(input);
      return wrap;
    };
    const strength = create('input', 'field mono');
    strength.dataset.reasoningValue = '';
    strength.maxLength = 80;
    strength.autocomplete = 'off';
    strength.placeholder = '空着跟随模型';
    const values = create('datalist');
    values.id = `settings-reasoning-values-${String(service.config_id || 'draft').replace(/[^A-Za-z0-9_-]/g, '-')}`;
    strength.setAttribute('list', values.id);
    for (const value of [...(control?.thinking_mode === 'OPTIONAL' ? ['on', 'off'] : []), ...(control?.effort_values || []),
      ...(control?.recommended_budget_tokens || []).map(String)]) {
      const option = create('option');
      option.value = value;
      values.append(option);
    }
    strength.value = reasoningText(current);
    const limit = create('input', 'field mono');
    limit.type = 'number';
    limit.min = '1';
    limit.step = '1';
    limit.dataset.maxOutput = '';
    limit.placeholder = service.api_catalog_capacity ? `目录上限 ${service.api_catalog_capacity.max_tokens}` : '不填按任务需要';
    limit.value = service.user_max_output_tokens ?? '';
    const auth = create('select', 'select');
    auth.dataset.authMode = '';
    for (const [value, label] of [['AUTO', '按接口格式'], ['BEARER', 'Authorization: Bearer'], ['API_KEY', 'x-api-key']]) {
      const option = create('option', '', label);
      option.value = value;
      auth.append(option);
    }
    auth.value = service.api_auth_mode || 'AUTO';
    const strengthField = field('推理强度', strength);
    strengthField.append(values);
    advanced.append(strengthField, field('最大输出', limit), field('认证方式', auth));

    // The two views say the same thing; whichever is changed is copied into the other.
    select.addEventListener('change', () => {
      strength.value = select.value.startsWith('effort:') ? select.value.slice(7) : select.value === 'default' ? '' : select.value;
      touch();
    });
    strength.addEventListener('input', () => {
      const typed = strength.value.trim();
      const match = typed ? [...select.options].find((option) => option.value === typed || option.value === `effort:${typed}`) : select.querySelector('option[value="default"]');
      if (match) select.value = match.value;
      touch();
    });

    const preview = create('div', 'mode-advanced desktop-settings-request-preview');
    preview.hidden = true;
    const previewRow = create('div', 'desktop-settings-control-row');
    const previewCopy = create('span');
    previewCopy.append(create('strong', '', '请求预览'), create('small', '', '看看会发出去的请求。'));
    const previewButton = create('button', 'soft-button', '预览请求');
    previewButton.type = 'button';
    previewButton.dataset.previewApiRequest = '';
    previewRow.append(previewCopy, previewButton);
    const previewOut = create('pre', 'desktop-settings-code-preview mono');
    previewOut.hidden = true;
    preview.append(previewRow, previewOut);
    editor.append(row, advanced, preview);
    return editor;
  };

  // What the editor says, as fields to set and fields to remove; normal mode reads the choice, the other modes the
  // typed strength. A saved record whose preference was not touched keeps its old fields, so looking at it changes nothing.
  const readReasoningEditor = (editor, service = {}) => {
    const set = {};
    const remove = [];
    if (!editor) return {set, remove};
    const normal = (q('.desktop-settings-shell')?.dataset.settingsMode || 'normal') === 'normal';
    const chosen = editor.querySelector('[data-reasoning-select]')?.value ?? '';
    const intent = normal
      ? (chosen.startsWith('effort:') ? reasoningFromText(chosen.slice(7)) : chosen ? {mode: chosen} : null)
      : reasoningFromText(editor.querySelector('[data-reasoning-value]')?.value.trim() || '');
    if (intent && (editor.dataset.touched === 'true' || !service.config_id || service.api_reasoning)) {
      set.api_reasoning = intent;
      set.thinking = reasoningThinks(intent);
      set.thinking_mode = '';
    } else if (!service.config_id) {
      set.api_reasoning = {mode: 'default'};
    }
    const limit = editor.querySelector('[data-max-output]')?.value.trim() || '';
    if (limit) set.user_max_output_tokens = Number(limit);
    else remove.push('user_max_output_tokens');
    const auth = editor.querySelector('[data-auth-mode]')?.value || 'AUTO';
    if (auth === 'AUTO') remove.push('api_auth_mode');
    else set.api_auth_mode = auth;
    return {set, remove};
  };

  const applyReasoningEditor = (service, editor) => {
    const {set, remove} = readReasoningEditor(editor, service);
    Object.assign(service, set);
    for (const key of remove) delete service[key];
    return service;
  };

  const apiRequestCopy = Object.freeze({
    API_REASONING_INTENT_INVALID: '推理强度只能用字母、数字、点、下划线或连字符；思考预算写正整数。',
    API_REASONING_CAPABILITY_UNKNOWN: '这个模型能不能调思考还没确认，请先选「跟随模型」。',
    API_THINKING_TOGGLE_UNSUPPORTED: '这个模型不能单独开关思考。',
    API_REASONING_EFFORT_UNSUPPORTED: '这个模型不收这个推理强度。',
    API_OUTPUT_LIMIT_INVALID: '最大输出要写正整数。',
    API_OUTPUT_LIMIT_AMBIGUOUS: '模板里同时写了几种输出上限，只留一种。',
    API_OUTPUT_CAPACITY_REQUIRED: '这个接口要先验证模型，或在高级模式里填写最大输出。',
    API_REQUEST_TEMPLATE_INVALID: '开发者模板只能有 body 和 text_pointer 两项，body 是一个对象。',
    API_REQUEST_TEMPLATE_MODEL_MISMATCH: '模板里的 model 和这条配置的模型 ID 不一样。',
    API_RESPONSE_POINTER_INVALID: '响应指针要以 / 开头。'
  });
  const apiRequestErrorText = (error) => {
    const code = String(error?.code || error?.message || error || '').split(':')[0];
    return apiRequestCopy[code] || `没能生成预览：${code || '未知错误'}`;
  };

  // Developer mode: the service whose entry holds the caret is previewed beside the editor, from the JSON as typed.
  const previewDeveloperRequest = async () => {
    const input = q('#settings-api-code');
    const out = q('#settings-api-code-preview-out');
    if (!input || !out) return;
    out.hidden = false;
    let entry;
    try {
      const services = JSON.parse(input.value).model_services || [];
      const index = Math.max(0, input.value.slice(0, input.selectionStart).split('"config_id"').length - 2);
      entry = services[Math.min(index, services.length - 1)];
    } catch (_) {
      out.textContent = '编辑器里的 JSON 还不完整，改好后再预览。';
      return;
    }
    if (!entry) { out.textContent = '编辑器里没有模型服务。'; return; }
    const service = {provider: entry.provider, model_name: entry.model_name, tier: entry.tier || 'default'};
    if (entry.api_protocol && entry.api_protocol !== 'AUTO') Object.assign(service, {api_protocol: entry.api_protocol, api_base_url: entry.api_base_url});
    for (const key of API_OPTIONAL_FIELDS) if (key in entry) service[key] = entry[key];
    out.textContent = '生成中…';
    try {
      const receipt = await call('settings.preview_api_request', {
        service, ...(entry.user_max_output_tokens ? {max_output_tokens: entry.user_max_output_tokens} : {})});
      out.textContent = [`${entry.config_id} · ${receipt.protocol} · POST ${receipt.url}`,
        `${(receipt.header_names || []).join(', ')}`, '', JSON.stringify(receipt.body, null, 2)].join('\n');
    } catch (error) {
      out.textContent = apiRequestErrorText(error);
    }
  };

  const fillDeveloperRefs = () => {
    const select = q('#settings-api-code-ref');
    if (!select) return;
    const refs = (state?.settings?.credential_references || []).map((row) => row.credential_ref);
    select.replaceChildren(select.options[0] || create('option', '', '选择已保存的凭据'), ...refs.map((ref) => {
      const option = create('option', 'mono', ref);
      option.value = ref;
      return option;
    }));
  };

  const insertDeveloperRef = () => {
    const select = q('#settings-api-code-ref');
    const input = q('#settings-api-code');
    if (!select?.value || !input) return;
    const at = input.selectionStart;
    input.setRangeText(JSON.stringify(select.value), at, input.selectionEnd, 'end');
    input.dispatchEvent(new Event('input', {bubbles: true}));
    select.value = '';
    input.focus();
  };

  // The preview takes the draft as it is on the screen; it sends nothing and carries no key.
  const previewApiRequest = async (button) => {
    await bootstrap();
    const editor = button.closest('[data-reasoning-editor]');
    const out = editor?.querySelector('.desktop-settings-code-preview');
    if (!out) return;
    const card = button.closest('[data-config-id]');
    const saved = state?.settings?.model_services?.find((row) => row.config_id === (card?.dataset.configId || replacingConfigId)) || {};
    const read = (selector, fallback) => (card ? card.querySelector(selector) : null)?.value ?? fallback;
    const service = card ? {
      provider: saved.provider,
      model_name: read('[data-model-field="model_name"]', saved.model_name || '').trim(),
      api_protocol: read('[data-api-protocol]', saved.api_protocol || 'AUTO'),
      api_base_url: read('[data-api-base-url]', saved.api_base_url || '').trim().replace(/\/+$/, '')
    } : {
      provider: q('#settings-provider')?.value.trim() || '',
      model_name: q('#settings-model-name')?.value.trim() || '',
      api_protocol: q('#settings-api-protocol')?.value || 'AUTO',
      api_base_url: (q('#settings-api-base-url')?.value || '').trim().replace(/\/+$/, '')
    };
    if (service.api_protocol === 'AUTO') { delete service.api_protocol; delete service.api_base_url; }
    for (const key of ['api_request_template', 'api_header_refs', 'api_catalog_capacity', 'api_platform']) {
      if (key in saved && saved.model_name === service.model_name) service[key] = structuredClone(saved[key]);
    }
    applyReasoningEditor(service, editor);
    delete service.thinking;
    delete service.thinking_mode;
    out.hidden = false;
    out.textContent = '生成中…';
    try {
      const receipt = await call('settings.preview_api_request', {
        service, ...(service.user_max_output_tokens ? {max_output_tokens: service.user_max_output_tokens} : {})});
      out.textContent = [`${receipt.protocol} · POST ${receipt.url}`,
        `${(receipt.header_names || []).join(', ')}`, '', JSON.stringify(receipt.body, null, 2)].join('\n');
    } catch (error) {
      out.textContent = apiRequestErrorText(error);
    }
  };

  const syncDraftReasoning = () => {
    const service = {provider:q('#settings-provider')?.value || '', model_name:q('#settings-model-name')?.value.trim() || '',
      api_protocol:q('#settings-api-protocol')?.value || 'AUTO', api_base_url:q('#settings-api-base-url')?.value || ''};
    const control = apiReasoningControl(service);
    const fieldset = q('#settings-model-plan');
    if (!fieldset) return control;
    fieldset.querySelector('legend').hidden = true;
    fieldset.querySelector('.segmented').hidden = true;
    const key = [service.provider, service.model_name, service.api_protocol, service.api_base_url].join('|');
    const old = fieldset.querySelector('[data-reasoning-editor]');
    if (old?.dataset.key === key) return control;
    // Editing a saved record keeps its preference while its model stays the same.
    const saved = state?.settings?.model_services?.find((row) => row.config_id === replacingConfigId);
    const base = saved?.model_name === service.model_name ? {...saved, ...service} : {...service};
    if (saved && saved.model_name !== service.model_name) base.config_id = '';
    const editor = createReasoningEditor(base);
    editor.dataset.key = key;
    if (old) old.replaceWith(editor);
    else fieldset.append(editor);
    return control;
  };

  const createModelProfileEditor = (service, { includeExamples = false } = {}) => {
    const editor = create('div', 'mode-advanced desktop-settings-model-profile-editor');
    editor.hidden = true;
    const grid = create('div', 'desktop-settings-model-profile-grid');
    const fields = [
      ['model_name', '模型 ID', '以接口模型目录返回值为准', 128],
      ['tier', '配置标记（可选）', '只用来区分同一模型的几条配置', 80]
    ];
    for (const [field, labelText, placeholder, maximum] of fields) {
      const label = create('label', 'field-label', labelText);
      // The tier only names the entry; the strength is set in its own field below.
      const input = create('input', 'field mono');
      input.type = 'text';
      input.maxLength = maximum;
      input.autocomplete = 'off';
      input.placeholder = placeholder;
      input.value = typeof service?.[field] === 'string' ? service[field] : '';
      input.dataset.modelField = field;
      label.append(input);
      grid.append(label);
    }
    editor.append(grid);
    const connectionGrid = create('div', 'desktop-settings-model-profile-grid');
    const protocolLabel = create('label', 'field-label', '接口格式');
    const protocol = create('select', 'select');
    protocol.dataset.apiProtocol = '';
    for (const [value, label] of Object.entries(apiProtocolLabels)) {
      const option = create('option', '', label);
      option.value = value;
      protocol.append(option);
    }
    protocol.value = service?.api_protocol || 'AUTO';
    protocolLabel.append(protocol);
    const endpointLabel = create('label', 'field-label', 'API 地址');
    const endpoint = create('input', 'field mono');
    endpoint.type = 'url';
    endpoint.maxLength = 512;
    endpoint.autocomplete = 'url';
    endpoint.placeholder = 'https:' + '//relay.example.com/v1';
    endpoint.value = service?.api_base_url || '';
    endpoint.dataset.apiBaseUrl = '';
    const syncEndpoint = () => {
      endpoint.disabled = protocol.value === 'AUTO';
      if (endpoint.disabled) endpoint.value = '';
    };
    protocol.addEventListener('change', syncEndpoint);
    syncEndpoint();
    endpointLabel.append(endpoint);
    connectionGrid.append(protocolLabel, endpointLabel);
    editor.append(connectionGrid);
    if (includeExamples) {
      const examples = create('div', 'desktop-settings-model-examples');
      examples.append(create('small', '', '服务商的模型 ID'));
      editor.append(examples);
    }
    return editor;
  };

  const renderModelServices = (settings) => {
    const list = q('#settings-api-list');
    const draft = q('#settings-api-draft');
    const empty = q('#settings-api-empty');
    if (!list || !draft) return;
    list.querySelectorAll('[data-config-id]').forEach((card) => card.remove());
    const services = settings.model_services || [];
    if (empty) empty.hidden = services.length > 0;

    for (const service of services) {
      const reference = (settings.credential_references || []).find(
        (row) => row.credential_ref === service.credential_ref
      );
      const card = create('article', 'desktop-settings-api-card');
      card.dataset.configId = service.config_id;
      card.dataset.credentialRef = service.credential_ref;
      card.dataset.provider = service.provider;

      const summary = create('button', 'desktop-settings-api-summary');
      summary.type = 'button';
      summary.setAttribute('aria-expanded', 'false');
      const apiState = reference?.status !== 'STORED_UNVERIFIED' || service.connection_status === 'INVALID'
        ? 'red' : service.connection_status === 'AVAILABLE' ? 'green' : 'yellow';
      const dot = create('span', `status-dot ${apiState}`);
      dot.dataset.desktopTip = service.connection_status === 'AVAILABLE'
        ? '最小验证已通过'
        : reference?.status === 'STORED_UNVERIFIED' ? '已保存' : '凭据引用缺失';
      dot.dataset.desktopPlacement = 'top';
      const summaryCopy = create('span');
      const modelCapability = inferApiModelCapability(service.provider, service.model_name);
      const capabilityCopy = modelCapability === 'EMBEDDING'
        ? '嵌入模型'
        : modelCapability === 'RERANKER'
          ? '重排模型'
          : modelCapability === 'VISION_OCR' ? '视觉 / OCR' : '对话模型';
      summaryCopy.append(
        create('strong', '', service.model_name || service.provider),
        create('small', '', (service.model_name && service.tier)
          ? `${service.provider} · ${modelDescriptor(service)} · ${capabilityCopy}`
          : `${service.provider} · 模型描述待补充`)
      );
      summaryCopy.lastChild.dataset.words = 'parts';
      summary.append(dot, summaryCopy, create('span', '', '详情⌄'));

      const detail = create('div', 'desktop-settings-api-detail');
      detail.setAttribute('aria-hidden', 'true');
      const inner = create('div', 'desktop-settings-api-detail-inner');
      const credentialRow = create('div', 'desktop-settings-control-row');
      const credentialCopy = create('span');
      credentialCopy.append(create('strong', '', 'API Key'), create('small', '', ''));
      const credentialActions = create('span', 'desktop-settings-inline');
      credentialActions.append(create('span', 'mono', reference?.status === 'STORED_UNVERIFIED' ? '已保存' : '引用缺失'));
      const replace = create('button', 'text-button', '编辑');
      replace.type = 'button';
      replace.dataset.replaceCredential = service.config_id;
      const remove = create('button', 'text-button', '删除');
      remove.type = 'button';
      remove.dataset.deleteModelService = service.config_id;
      credentialActions.append(replace, remove);
      credentialRow.append(credentialCopy, credentialActions);

      const statusCard = create('div', 'desktop-settings-status-card neutral');
      statusCard.append(
        create('strong', '', reference?.status === 'STORED_UNVERIFIED' ? '本地引用存在' : '本地引用缺失'),
        create('span', '', '检查凭据引用')
      );
      const localCheck = create('button', 'soft-button', reference?.status === 'STORED_UNVERIFIED' ? '再次检查' : '检查本地引用');
      localCheck.type = 'button';
      localCheck.dataset.credentialStatus = service.credential_ref;
      statusCard.append(localCheck);
      const validationCard = create('div', `desktop-settings-status-card ${apiState === 'red' ? 'red' : apiState === 'green' ? 'neutral' : 'yellow'}`);
      validationCard.dataset.apiValidation = service.config_id;
      validationCard.append(
        create('strong', '', service.connection_status === 'AVAILABLE' ? '验证通过' : service.connection_status === 'INVALID' ? '验证失败' : '待验证'),
        create('span', '', '读取模型目录并核对模型 ID')
      );
      const validateApi = create('button', 'soft-button', service.connection_status === 'UNVERIFIED' ? '验证 API' : '重新验证');
      validateApi.type = 'button';
      validateApi.dataset.validateApi = service.config_id;
      validationCard.append(validateApi);
      const modelRow = create('div', 'desktop-settings-control-row');
      const modelCopy = create('span');
      modelCopy.append(create('strong', '', '模型'), create('small', 'mono', service.model_name || '还没有选，读取模型后从列表里选'));
      const listModels = create('button', 'soft-button', '读取模型');
      listModels.type = 'button';
      listModels.dataset.listApiModels = service.config_id;
      const modelActions = create('span', 'desktop-settings-inline');
      modelActions.append(listModels);
      modelRow.append(modelCopy, modelActions);
      statusCard.classList.add('desktop-settings-advanced-only');
      const catalog = create('div', 'desktop-settings-api-catalog');
      catalog.dataset.apiCatalog = service.config_id;
      catalog.hidden = true;
      const profileEditor = createModelProfileEditor(service);
      inner.append(credentialRow, modelRow, catalog, profileEditor, createReasoningEditor(service), validationCard, statusCard);
      if (service.api_request_template) {
        const template = create('div', 'desktop-settings-status-card neutral');
        template.append(create('strong', '', '已采用开发者模板'), create('span', '', '请求体按开发者模式里写的模板发送。'));
        const builtIn = create('button', 'soft-button', '改用内置配置');
        builtIn.type = 'button';
        builtIn.dataset.dropApiTemplate = service.config_id;
        template.append(builtIn);
        inner.append(template);
      }

      detail.append(inner);
      card.append(summary, detail);
      list.append(card);
    }
  };

  const connectionCopy = (status) => status === 'AVAILABLE'
    ? '可用' : status === 'INVALID' ? '验证失败' : '尚未验证';

  const cliValidationReasonCopy = Object.freeze({
    MODEL_VALIDATION_RUNNER_NOT_CONFIGURED: '当前无法验证模型。',
    EXPECTED_REVISION_CONFLICT: '设置已更新，请重新验证。',
    CLI_VALIDATION_IN_PROGRESS: '已有一个 CLI 模型正在验证，请等待完成。',
    CLI_ADAPTER_UNSUPPORTED: '当前 CLI 适配器暂不支持自动验证。',
    CLI_EXECUTABLE_NOT_FOUND: '未找到命令位置，请检查路径或系统 PATH。',
    CLI_MODEL_NOT_CONFIGURED: '请先填写模型标识。',
    CLI_MODEL_CONFIGURATION_INVALID: '模型标识或思考模式不符合该 CLI 的调用格式。',
    CLI_PROCESS_START_FAILED: 'CLI 未能启动，请检查命令位置与本机安装状态。',
    CLI_VALIDATION_TIMEOUT: '验证未在原等待时限内完成，不能据此判断登录失效。',
    CLI_VERIFICATION_CANCELLED: '已停止验证，模型仍待验证。',
    CLI_RESPONSE_INCOMPLETE: 'CLI 已退出，但没有返回完整的模型回复。',
    CLI_AUTH_REQUIRED: 'CLI 登录已失效，请在该 CLI 中重新登录后验证。',
    CLI_MODEL_UNAVAILABLE: '当前账号或 CLI 不支持这个模型，请核对模型标识。',
    CLI_RATE_LIMITED: '当前账号额度不足或请求受到限流，请稍后重试。',
    CLI_NETWORK_FAILED: 'CLI 网络连接失败，请检查网络或代理。',
    CLI_COMMAND_UNSUPPORTED: 'CLI 不支持当前参数，请检查安装版本与配置。',
    CLI_OUTPUT_LIMIT_EXCEEDED: 'CLI 返回内容超出服务限制。',
    CLI_AUTH_OR_MODEL_REQUEST_FAILED: '验证被拒绝，请检查登录状态与模型标识。',
    CLI_RESPONSE_EMPTY: 'CLI 未返回可识别结果。',
    CLI_RETURNED_MODEL_MISMATCH: 'CLI 返回的模型与当前模型标识不一致。',
    CLI_MINIMAL_PROBE_PASS: '连接成功。',
    CLI_MINIMAL_REQUEST_COMPLETED: '验证通过。',
    CLI_MINIMAL_REQUEST_COMPLETED_MODEL_NOT_EXPOSED: '连接成功，模型身份尚未核实。'
  });

  const cliValidationMessage = (receipt = {}) => (
    receipt.display_message
    || ({CLI_VERIFICATION_NOT_ASSESSED:'验证未完成，请检查 CLI 运行状态后重新验证。',
         CLI_VERIFICATION_WORKER_LOST:'验证进程已结束，未取得结果；没有自动重发请求。'}[receipt.reason])
    ||
    (receipt.reason === 'CLI_RETURNED_MODEL_MISMATCH' && receipt.available_models?.length
      ? cliValidationReasonCopy[receipt.reason] + 'CLI 报告的模型：' + receipt.available_models.join('、') : '')
    || cliValidationReasonCopy[receipt.reason]
    || (receipt.reason ? String(receipt.reason).replaceAll('_', ' ') : '待验证。')
  );

  const renderCliValidationReceipt = (profileRef, receipt = {}) => {
    const row = q(`[data-cli-profile-ref="${CSS.escape(profileRef)}"]`);
    const card = row?.querySelector('[data-cli-validation]');
    if (!card) return;
    const available = receipt.status === 'AVAILABLE';
    const invalid = receipt.status === 'INVALID';
    card.className = `desktop-settings-status-card desktop-settings-cli-model-validation ${available ? 'neutral' : invalid ? 'red' : 'yellow'}`;
    const heading = card.querySelector('strong');
    const copy = card.querySelector('[data-cli-validation-copy]');
    const button = card.querySelector('[data-validate-cli]');
    if (heading) heading.textContent = available ? '验证通过' : invalid ? '验证失败' : receipt.status === 'RUNNING' ? '正在验证' : '待验证';
    if (copy) copy.textContent = ['CLI_MINIMAL_REQUEST_COMPLETED', 'CLI_MINIMAL_PROBE_PASS'].includes(receipt.reason) ? '' : cliValidationMessage(receipt);
    if (button) {
      button.textContent = available ? '再次验证' : receipt.status === 'RUNNING' ? '验证中…' : '保存并验证';
      button.disabled = cliValidationInFlight || receipt.status === 'RUNNING';
      button.hidden = receipt.status === 'RUNNING';
    }
    card.querySelector('[data-cancel-cli-verification]')?.remove();
    if (receipt.status === 'RUNNING' && receipt.job_id) {
      const stop=create('button','soft-button','停止验证');
      stop.type='button';
      stop.dataset.cancelCliVerification=receipt.job_id;
      stop.disabled=Boolean(receipt.cancel_requested);
      if(stop.disabled)stop.textContent='正在停止…';
      stop.onclick=async()=>{
        stop.disabled=true;
        try{
          await call('settings.cancel_cli_verification',{job_id:receipt.job_id});
          stop.textContent='正在停止…';
        }catch(_){
          stop.disabled=false;
          showToast('未能停止，请重试。');
        }
      };
      card.append(stop);
    }
  };

  const createCliField = (labelText, value, field, options = {}) => {
    const label = create('label', `field-label${options.className ? ` ${options.className}` : ''}`, labelText);
    const input = create('input', `field${options.mono === false ? '' : ' mono'}`);
    input.type = 'text';
    input.value = typeof value === 'string' ? value : '';
    input.maxLength = options.maxLength || 128;
    input.autocomplete = 'off';
    if (options.placeholder) input.placeholder = options.placeholder;
    input.dataset[field] = '';
    label.append(input);
    return label;
  };

  const createCliModelRow = (service, model) => {
    const row = create('section', 'desktop-settings-cli-model-row desktop-settings-cli-model-card desktop-settings-model-profile-editor');
    row.dataset.cliProfileRef = model.profile_ref;

    const head = create('header', 'desktop-settings-cli-model-head');
    const heading = create('span', 'desktop-settings-cli-model-heading');
    heading.append(
      create('strong', '', model.display_name || model.model_name || '未命名模型'),
      create('small', 'mono', model.model_name || '尚未填写模型标识')
    );
    const remove = create('button', 'text-button', '删除');
    remove.type = 'button';
    remove.dataset.removeCliModel = model.profile_ref;
    remove.dataset.cliConfigId = service.config_id;
    head.append(heading, remove);

    const grid = create('div', 'desktop-settings-model-profile-grid');
    grid.append(
      createCliField('名称', model.display_name, 'cliModelDisplay', {
        mono: false, maxLength: 80, placeholder: '例如 GPT 5.6'
      }),
      createCliField('模型标识', model.model_name, 'cliModelName', {
        maxLength: 128, placeholder: '以 CLI 实际接受的模型标识为准'
      }),
      createCliField('思考模式（可选）', model.thinking_mode || '', 'cliModelThinking', {
        className: 'desktop-settings-cli-thinking-field', maxLength: 80, placeholder: '例如 high 或 xhigh'
      })
    );

    const validationCard = create(
      'div',
      `desktop-settings-status-card desktop-settings-cli-model-validation ${model.connection_status === 'INVALID' ? 'red' : model.connection_status === 'AVAILABLE' ? 'neutral' : 'yellow'}`
    );
    validationCard.dataset.cliValidation = model.profile_ref;
    const validationCopy = create(
      'span',
      '',
      model.connection_status === 'AVAILABLE'
        ? '已完成最小连通验证。'
        : model.connection_status === 'INVALID'
          ? '上次最小验证未通过；保存当前字段后可重试。'
          : '保存后可验证。'
    );
    validationCopy.dataset.cliValidationCopy = '';
    const validate = create('button', 'soft-button', model.connection_status === 'AVAILABLE' ? '再次验证' : '保存并验证');
    validate.type = 'button';
    validate.disabled = cliValidationInFlight;
    validate.dataset.validateCli = model.profile_ref;
    validate.dataset.cliConfigId = service.config_id;
    validationCard.append(
      create('strong', '', model.connection_status === 'AVAILABLE' ? '验证通过' : model.connection_status === 'INVALID' ? '验证失败' : '待验证'),
      validationCopy,
      validate
    );
    if(service.adapter_id==='command_template') {
      const labels={structured_output:'结构化输出',images:'图像',usage:'用量'};
      const text=Object.entries(service.template.capabilities).map(([key,declared])=>`${labels[key]}：${!declared?'未支持':model.connection_status==='INVALID'?'已失效':model.verification?.capabilities?.includes(key)?'已验证':'待测'}`).join(' · ');
      const states=create('small','',text);
      states.dataset.words='labelled parts';
      validationCard.append(states);
    }
    row.append(head, grid, validationCard);
    return row;
  };

  const renderCliServices = (settings) => {
    cliDraftServices = structuredClone(settings.cli_services || []);
    const list = q('#settings-cli-list');
    if (!list) return;
    const openConfigIds = new Set(
      [...list.querySelectorAll('[data-cli-config-id]')]
        .filter((card) => card.querySelector('.desktop-settings-api-summary')?.getAttribute('aria-expanded') === 'true')
        .map((card) => card.dataset.cliConfigId)
    );
    list.replaceChildren();
    for (const service of settings.cli_services || []) {
      const card = create('article', 'desktop-settings-api-card desktop-settings-cli-service-card');
      card.dataset.cliConfigId = service.config_id;
      card.dataset.adapterId = service.adapter_id;
      const summary = create('button', 'desktop-settings-api-summary');
      summary.type = 'button';
      const wasOpen = openConfigIds.has(service.config_id);
      summary.setAttribute('aria-expanded', String(wasOpen));
      const stateValue = service.connection_status === 'AVAILABLE'
        ? 'green' : service.connection_status === 'INVALID' ? 'red' : 'yellow';
      const summaryCopy = create('span');
      summaryCopy.append(
        create('strong', '', service.display_name),
        create('small', '', `${service.models.length} 个模型 · ${service.enabled ? '已启用' : '未启用'} · ${connectionCopy(service.connection_status)}`)
      );
      summary.append(create('span', `status-dot ${stateValue}`), summaryCopy, create('span', '', '详情⌄'));
      const detail = create('div', 'desktop-settings-api-detail');
      detail.setAttribute('aria-hidden', String(!wasOpen));
      const inner = create('div', 'desktop-settings-api-detail-inner');
      const enableRow = create('div', 'switch-row');
      const enableCopy = create('span', 'switch-copy');
      enableCopy.append(create('strong', '', '启用'), create('span', '', service.display_name));
      const enabled = create('button', 'switch');
      enabled.type = 'button';
      enabled.setAttribute('role', 'switch');
      enabled.setAttribute('aria-label', `启用 ${service.display_name}`);
      enabled.setAttribute('aria-checked', String(service.enabled));
      enabled.dataset.cliEnabled = service.config_id;
      enableRow.append(enableCopy, enabled);
      const commandCard = create('section', 'desktop-settings-cli-command-card desktop-settings-model-profile-editor');
      const executable = create('label', 'field-label', '命令位置');
      const executableInput = create('input', 'field mono');
      executableInput.value = service.executable;
      executableInput.maxLength = 260;
      executableInput.autocomplete = 'off';
      executableInput.placeholder = '路径或命令名';
      executableInput.dataset.cliExecutable = '';
      executable.append(executableInput);
      commandCard.append(executable);
      if (service.adapter_id === 'command_template') {
        commandCard.prepend(createCliField('显示名称',service.display_name,'cliServiceDisplay',{mono:false,maxLength:80}));
        const actions=create('div','desktop-settings-code-actions');
        for(const [key,label] of [['copy','复制'],['export','导出模板'],['delete','删除']]) {
          const button=create('button','text-button',label);
          button.type='button';
          button.dataset.cliTemplateAction=key;
          button.dataset.cliConfigId=service.config_id;
          actions.append(button);
        }
        const advanced=create('details','desktop-settings-local-model-advanced');
        advanced.append(create('summary','desktop-settings-disclosure','接入模板与高级设置'));
        const fields=create('div','desktop-settings-form-stack');
        fields.append(createCliField('解释器（脚本使用）',service.interpreter||'','cliInterpreter',{maxLength:260}),createCliField('共享并发组（可选）',service.concurrency_group||'','cliConcurrencyGroup',{maxLength:64}));
        for(const [key,label,value] of [['template','模板 JSON',service.template],['environment','环境变量引用 JSON',service.environment||{}]]) {
          const field=create('label','field-label',label),input=create('textarea','field mono');
          input.dataset[key==='template'?'cliTemplate':'cliEnvironment']='';
          input.rows=key==='template'?16:3;
          input.spellcheck=false;
          input.value=JSON.stringify(value,null,2);
          field.append(input);
          fields.append(field);
        }
        advanced.append(fields);
        commandCard.append(actions,advanced);
      }
      const models = create('div', 'desktop-settings-cli-models');
      models.dataset.cliModels = '';
      for (const model of service.models) models.append(createCliModelRow(service, model));
      if (!service.models.length) {
        const empty = create('div', 'desktop-settings-status-card neutral');
        empty.dataset.cliEmpty = '';
        empty.append(create('strong', '', '尚未添加模型'), create('span', '', ''));
        models.append(empty);
      }
      const add = create('section', 'desktop-settings-cli-add-model desktop-settings-cli-add-disclosure');
      const addSummary = create('button', 'desktop-settings-cli-add-summary');
      addSummary.type = 'button';
      addSummary.setAttribute('aria-expanded', 'false');
      const addHead = create('span', 'desktop-settings-cli-model-head');
      const addHeading = create('span', 'desktop-settings-cli-model-heading');
      addHeading.append(create('strong', '', '添加模型'));
      addHead.append(addHeading);
      addSummary.append(addHead, create('span', 'desktop-settings-cli-add-chevron', '⌄'));
      const addDetail = create('div', 'desktop-settings-cli-add-detail');
      addDetail.setAttribute('aria-hidden', 'true');
      const addInner = create('div', 'desktop-settings-cli-add-inner desktop-settings-model-profile-editor');
      const addGrid = create('div', 'desktop-settings-model-profile-grid');
      addGrid.append(
        createCliField('名称', '', 'cliAddDisplay', {
          mono: false, maxLength: 80, placeholder: '例如 GPT 5.6'
        }),
        createCliField('模型标识', '', 'cliAddModel', {
          maxLength: 128, placeholder: '例如 gpt-5.6'
        }),
        createCliField('思考模式（可选）', '', 'cliAddThinking', {
          className: 'desktop-settings-cli-thinking-field', maxLength: 80, placeholder: '例如 high 或 xhigh'
        })
      );
      const addButton = create('button', 'soft-button', '＋ 添加模型');
      addButton.type = 'button';
      addButton.dataset.addCliModel = service.config_id;
      const addActions = create('div', 'desktop-settings-cli-add-actions');
      addActions.append(addButton);
      addInner.append(addGrid, addActions);
      addDetail.append(addInner);
      add.append(addSummary, addDetail);
      inner.append(enableRow, commandCard, models, add);
      detail.append(inner);
      card.append(summary, detail);
      list.append(card);
    }
    setCliDraftDirty(false);
  };

  const renderLocalModels = (projection) => {
    localModelsState = projection;
    const list = q('#settings-local-model-list');
    if (!list) return;
    list.replaceChildren();
    for (const endpoint of projection?.endpoints || []) {
      const card = create('article', 'desktop-settings-api-card desktop-settings-local-model-card');
      card.dataset.endpointId = endpoint.endpoint_id;
      const summary = create('div', 'desktop-settings-api-summary');
      const dot = create('span', `status-dot ${endpoint.last_verification?.service_reachable ? 'green' : 'yellow'}`);
      const copy = create('span', 'desktop-settings-api-summary-copy');
      const adapterLabel = endpoint.adapter_family === 'OLLAMA_NATIVE'
        ? uiText('local.adapter.ollama', 'Ollama 原生')
        : endpoint.kind === 'llama_cpp'
          ? uiText('local.adapter.llama', 'llama.cpp · OpenAI 兼容')
          : uiText('local.adapter.openai', 'OpenAI 兼容');
      copy.append(
        create('strong', '', endpoint.display_name),
        create('small', 'mono', `${adapterLabel} · GET ${endpoint.model_list_path || '/v1/models'} · ${endpoint.endpoint}`)
      );
      const actions = create('span', 'desktop-settings-inline');
      const verify = create('button', 'soft-button', endpoint.last_verification
        ? uiText('local.verify.again', '再次验证')
        : uiText('local.verify', '验证模型清单'));
      verify.type = 'button';
      verify.dataset.localModelVerify = endpoint.endpoint_id;
      actions.append(verify);
      if (endpoint.user_added) {
        const remove = create('button', 'icon-button desktop-toolbar-icon desktop-toolbar-ghost desktop-action-trash');
        remove.type = 'button';
        remove.setAttribute('aria-label', uiText('local.remove', '移除'));
        remove.dataset.desktopTip = uiText('local.remove', '移除');
        remove.dataset.localModelRemove = endpoint.endpoint_id;
        actions.append(remove);
      }
      summary.append(dot, copy, actions);
      const last = endpoint.last_verification;
      if (last) {
        const status = create('div', 'desktop-settings-status-card neutral');
        status.append(create('strong', '', last.service_reachable
          ? uiText('local.reachable', '本地服务可达')
          : uiText('local.unreachable', '本地服务未响应')));
        const endpointProfiles = (projection?.recognized_models || [])
          .filter((model) => model.endpoint_id === endpoint.endpoint_id);
        if (endpointProfiles.length) {
          const results = create('details', 'desktop-settings-local-model-results');
          const resultSummary = create('summary', 'desktop-settings-local-model-results-summary');
          resultSummary.append(
            create('span', '', uiText(
              'local.models.count',
              `已识别 ${endpointProfiles.length} 个模型`,
              { models: endpointProfiles.length }
            )),
            create('span', 'desktop-settings-disclosure-icon', '›')
          );
          const resultList = create('div', 'desktop-settings-local-model-options');
          for (const model of endpointProfiles) {
            const option = create(
              'div',
              'desktop-settings-local-model-option',
              model.display_name || `[本地] ${model.model_name}`
            );
            option.dataset.profileRef = model.profile_ref;
            resultList.append(option);
          }
          results.append(resultSummary, resultList);
          status.append(results);
        } else {
          status.append(create('span', '', uiText('local.models.none', '未读取到模型。')));
        }
        card.append(summary, status);
      } else {
        card.append(summary);
      }
      list.append(card);
    }
    if (state?.settings) {
      const workflowSync = publishWorkflowConsumers(state.settings, state.revision);
      Memorive.settingsView?.setConfiguredModelOptions?.(workflowSync.configuredModelOptions);
      Memorive.settingsView?.applyWorkflow?.(workflowSync.template);
    }
    const reachable = (projection?.endpoints || []).filter((row) => row.last_verification?.service_reachable);
    const models = reachable.flatMap((row) => row.last_verification?.models || []);
    q('#settings-local-model-dot').className = `status-dot ${reachable.length ? 'green' : 'yellow'}`;
    q('#settings-local-model-status').textContent = reachable.length
      ? uiText('local.summary', `已连接 ${reachable.length} 个服务，共 ${models.length} 个模型。`, { services: reachable.length, models: models.length })
      : uiText('local.summary.none', '未检测到可用服务。');
  };

  // The chosen refinement model's state (model_state of sessions.refinement_settings_get): dot colour and text.
  const refinementModelStatus = (projection) => {
    const state = String(projection?.model_state || 'UNSELECTED').toLowerCase();
    return [state === 'ready' ? 'green' : 'yellow', uiText(`refinement.status.${state}`, '')];
  };

  const renderRefinementSettings = (projection) => {
    refinementState = projection;
    Memorive.settingsView?.setRefinementModelOptions?.(projection);
    const select = q('#settings-refinement-model');
    if (!select) return;
    const selected = projection?.settings?.profile_ref || '';
    select.replaceChildren(new Option(uiText('refinement.model.none', '未配置模型'), ''));
    for (const model of projection?.model_options || []) {
      // A model that cannot refine says why after its name; the two parts are translated one by one.
      const option = new Option([model.display_name, model.execution_eligible === true ? '' : model.disabled_reason]
        .filter(Boolean).join(' · '), model.profile_ref);
      option.dataset.words = 'parts';
      select.append(option);
    }
    select.value = [...select.options].some((option) => option.value === selected) ? selected : '';
    setSwitch('settings-refinement-tasks', projection?.settings?.include_tasks !== false);
    setSwitch('settings-refinement-risks', projection?.settings?.include_risks !== false);
    const [tone, status] = refinementModelStatus(projection);
    q('#settings-refinement-dot').className = `status-dot ${tone}`;
    q('#settings-refinement-status').textContent = status;
    renderRefinementHelp();
  };

  const renderAssistantAppearance = (enabled) => {
    setSwitch('settings-assistant-enabled', enabled);
    setSwitch('settings-assistant-enabled-appearance', enabled);
    const dot = q('#settings-assistant-appearance-dot');
    const status = q('#settings-assistant-appearance-status');
    const show = q('#settings-assistant-show');
    if (dot) dot.className = `status-dot ${enabled ? 'green' : 'yellow'}`;
    if (status) status.textContent = enabled
      ? uiText('assistant.status.enabled', '已启用')
      : uiText('assistant.status.disabled', '已关闭');
    if (show) show.disabled = !enabled;
  };

  const renderAssistantPreferences = (projection) => {
    assistantPreferences = projection;
    const preferences = projection?.preferences || {};
    renderAssistantAppearance(preferences.enabled !== false);
    const entries = Array.isArray(preferences.shortcut_entries) ? preferences.shortcut_entries : [];
    for (let index = 0; index < 3; index += 1) {
      const entry = entries[index] || {};
      const name = q(`#settings-assistant-shortcut-name-${index + 1}`);
      const target = q(`#settings-assistant-shortcut-target-${index + 1}`);
      if (name) {
        name.value = entry.name || '';
        name.dataset.savedName = entry.name || '';
        name.oninput = () => {
          const value = name.value.trim();
          const valid = Array.from(value).length <= 20 || value === name.dataset.savedName;
          name.setCustomValidity(valid ? '' : saveIssueText('ASSISTANT_SHORTCUT_NAME_TOO_LONG'));
          name.setAttribute('aria-invalid', String(!valid));
        };
        name.oninput();
      }
      if (target) target.value = entry.target || '';
    }
    if (q('#settings-assistant-reminder-scope')) {
      q('#settings-assistant-reminder-scope').value = preferences.reminder_scope || 'IMPORTANT_AND_COMPLETE';
    }
    setSwitch('settings-assistant-hide-names', preferences.hide_sensitive_names === true);
  };

  const refreshAuxiliarySettings = async ({ preserveDraft = false } = {}) => {
    const [localModels, refinement, assistant, browserCompanion] = await Promise.all([
      call('local_models.bootstrap', {}),
      call('sessions.refinement_settings_get', {}),
      call('assistant.preference_get', {}),
      nativeAction('browser_companion_status')
    ]);
    if (preserveDraft && hasPendingSettingsDraft()) return { localModels, refinement, assistant, browserCompanion };
    renderLocalModels(localModels);
    renderRefinementSettings(refinement);
    renderAssistantPreferences(assistant);
    companion().render(browserCompanion);
    return { localModels, refinement, assistant, browserCompanion };
  };

  const setLocalModelBusy = (busy) => {
    localModelBusy = busy;
    const button = q('#settings-local-model-refresh');
    const label = button?.querySelector('[data-local-model-refresh-label]');
    if (!button) return;
    button.disabled = busy;
    button.setAttribute('aria-busy', String(busy));
    if (label) label.textContent = busy
      ? uiText('local.detecting', '正在检测')
      : uiText('local.detect', '发现模型');
    if (busy) {
      q('#settings-local-model-dot').className = 'status-dot blue running';
      q('#settings-local-model-status').textContent = uiText('local.detecting.status', '正在发现模型…');
    }
  };

  const discoverLocalModels = async () => {
    if (localModelBusy) return null;
    setLocalModelBusy(true);
    try {
      const receipt = await call('local_models.discover', {});
      renderLocalModels(await call('local_models.bootstrap', {}));
      renderRefinementSettings(await call('sessions.refinement_settings_get', {}));
      showToast(receipt.reachable_endpoint_count
        ? uiText('local.detect.complete', `检测完成：${receipt.model_count} 个模型。`, { models: receipt.model_count })
        : uiText('local.detect.empty', '检测完成：没有服务响应。'));
      return receipt;
    } catch (error) {
      q('#settings-local-model-dot').className = 'status-dot red';
      q('#settings-local-model-status').textContent = uiText('local.detect.failed', '检测失败，请重试。');
      throw error;
    } finally {
      setLocalModelBusy(false);
    }
  };

  const checkApiCallReadiness = async () => {
    const target = q('#settings-api-readiness-copy');
    target.textContent = '正在检查配置';
    const projection = await nativeAction('api_call_readiness');
    target.textContent = projection.configuration_ready_count
      ? `配置检查通过 · ${projection.configuration_ready_count} 个模型`
      : '请先完善模型配置';
    return projection;
  };

  const localEndpointDraft = () => ({
      display_name: q('#settings-local-model-name').value.trim(),
      kind: q('#settings-local-model-kind').value,
      endpoint: q('#settings-local-model-endpoint').value.trim()
  });
  let localEndpointBaseline = localEndpointDraft();
  const saveLocalModelEndpoint = async () => {
    const draft = localEndpointDraft();
    if (!draft.display_name || !draft.endpoint) throw new Error('请填写本机服务名称和地址。');
    const receipt = await call('local_models.endpoint_save', draft).catch((error) => {
      if (String(error?.message || error).includes('LOCAL_MODEL_ENDPOINT_ALREADY_LISTED')) {
        throw new Error(uiText('local.already_listed', '这个地址的服务已经在列表里。'));
      }
      throw error;
    });
    renderLocalModels(await call('local_models.bootstrap', {}));
    q('#settings-local-model-name').value = '';
    localEndpointBaseline = localEndpointDraft();
    syncSaveState();
    showToast(uiText('local.added', '本机服务已添加。'));
    return receipt;
  };

  registerSaveParticipant('local-model-endpoint', {
    isDirty: () => JSON.stringify(localEndpointDraft()) !== JSON.stringify(localEndpointBaseline),
    save: saveLocalModelEndpoint,
    discard: () => {
      q('#settings-local-model-name').value = localEndpointBaseline.display_name;
      q('#settings-local-model-kind').value = localEndpointBaseline.kind;
      q('#settings-local-model-endpoint').value = localEndpointBaseline.endpoint;
      syncSaveState();
    }
  });

  const verifyLocalModel = async (endpointId) => {
    const button = qa('[data-local-model-verify]').find((node) => node.dataset.localModelVerify === endpointId);
    if (button) {
      button.disabled = true;
      button.textContent = uiText('local.verifying', '验证中…');
    }
    try {
      const receipt = await call('local_models.verify', { endpoint_id: endpointId });
      renderLocalModels(await call('local_models.bootstrap', {}));
      renderRefinementSettings(await call('sessions.refinement_settings_get', {}));
      showToast(receipt.service_reachable
        ? uiText('local.verify.reachable', `服务可达，共 ${receipt.models.length} 个模型。`, { models: receipt.models.length })
        : uiText('local.verify.unreachable', `本地服务未响应：${receipt.error_code || receipt.status}`, { error: receipt.error_code || receipt.status }));
      return receipt;
    } finally {
      if (button && document.contains(button)) {
        button.disabled = false;
        button.textContent = uiText('local.verify.again', '再次验证');
      }
    }
  };

  const removeLocalModel = async (endpointId) => {
    const receipt = await call('local_models.endpoint_remove', { endpoint_id: endpointId });
    renderLocalModels(await call('local_models.bootstrap', {}));
    renderRefinementSettings(await call('sessions.refinement_settings_get', {}));
    showToast(uiText('local.removed', '自定义本地模型端点已移除。'));
    return receipt;
  };

  const refinementDraft = () => ({
      profile_ref: q('#settings-refinement-model').value,
      include_tasks: switchValue('settings-refinement-tasks'),
      include_risks: switchValue('settings-refinement-risks')
  });

  const saveRefinementSettings = async (draft = refinementDraft(), options = {}) => {
    const receipt = await call('sessions.refinement_settings_save', draft);
    if (options.refreshAfter !== false) {
      renderRefinementSettings(await call('sessions.refinement_settings_get', {}));
    }
    if (options.announce !== false) showToast(uiText('refinement.saved.toast', '已保存'));
    return receipt;
  };

  const assistantDraft = () => ({
    enabled: switchValue('settings-assistant-enabled'),
    shortcut_entries: [1, 2, 3].map((index) => ({
      name: q(`#settings-assistant-shortcut-name-${index}`).value.trim(),
      target: q(`#settings-assistant-shortcut-target-${index}`).value.trim()
    })),
    reminder_scope: q('#settings-assistant-reminder-scope').value,
    hide_sensitive_names: switchValue('settings-assistant-hide-names')
  });

  const runAssistantAction = async (actionId, successMessage) => {
    const receipt = await nativeAction('assistant_shortcut', { action_id: actionId });
    if (receipt?.presentation_refresh_status === 'DEGRADED') {
      showToast('桌面助手已显示；任务状态将在服务恢复后自动刷新。');
    } else if (successMessage) showToast(successMessage);
    return receipt;
  };

  const saveAssistantPreferences = async (draft = assistantDraft(), options = {}) => {
    for (const [index,entry] of draft.shortcut_entries.entries()) {
      const input = q(`#settings-assistant-shortcut-name-${index+1}`);
      if (Array.from(entry.name).length > 20 && entry.name !== input?.dataset.savedName)
        throw new Error('ASSISTANT_SHORTCUT_NAME_TOO_LONG');
    }
    const receipt = await call('assistant.preference_save', draft);
    draft.shortcut_entries.forEach((entry,index)=>{
      const input=q(`#settings-assistant-shortcut-name-${index+1}`);
      if(input) {
        input.dataset.savedName=entry.name;
        input.setCustomValidity('');
      }
    });
    if (options.refreshAfter !== false) renderAssistantPreferences(receipt);
    if (options.announce !== false) showToast(uiText('assistant.saved.toast', '桌面助手设置已保存并联动。'));
    return receipt;
  };

  const applySettings = (nextState) => {
    if (!nextState?.settings) return;
    applyingState = true;
    const settings = nextState.settings;
    const preferences = settings.preferences;
    try {
      const shell = q('.desktop-settings-shell');
      const persistedMode = settings.mode === 'DEVELOPER' ? 'developer' : settings.mode === 'ADVANCED' ? 'advanced' : 'normal';
      const activeMode = settingsAppliedOnce && settingsModeDraft === null ? activeSettingsMode() : persistedMode;
      const mode = shell?.dataset.modeScope === 'workflow' && activeMode === 'advanced'
        ? 'normal' : activeMode;
      if (Memorive.settingsView?.applySettingsMode) {
        Memorive.settingsView.applySettingsMode(mode);
      } else {
        qa('#settings-mode button[data-mode]').forEach((button) => {
          button.setAttribute('aria-pressed', String(button.dataset.mode === mode));
        });
        if (shell) shell.dataset.settingsMode = mode;
      }

      q('#settings-workspace-root').value = settings.directories.workspace_root;
      q('#settings-artifact-root').value = settings.directories.artifact_root;

      setSwitch('settings-notify-complete', preferences.task_complete_notification);
      setSwitch('settings-notify-error', preferences.task_error_notification);
      setSwitch('settings-notify-approval', preferences.approval_notification);
      setSwitch('settings-notify-weekly', preferences.weekly_report_notification);
      setSwitch('settings-notify-sound', preferences.notification_sound);
      q('#settings-dnd-start').value = preferences.do_not_disturb_start;
      q('#settings-dnd-end').value = preferences.do_not_disturb_end;
      setSwitch('settings-notify-open-task', preferences.notification_open_task);

      setSelect('settings-close-behavior', preferences.close_behavior);
      setSwitch('settings-warn-close', preferences.warn_on_close_running);
      setSwitch('settings-launch-startup', preferences.launch_at_startup);
      setSwitch('settings-background-tasks', preferences.keep_tasks_in_background);

      setSelect('settings-proxy-mode', preferences.proxy_mode.toLowerCase());
      q('#settings-proxy-address').value = preferences.proxy_address;
      q('#settings-request-timeout').value = String(preferences.request_timeout_seconds);
      q('#settings-network-dot').className = 'status-dot yellow';
      q('#settings-network-status').textContent = '外部连接未检测';
      q('#settings-network-copy').textContent = '检查本地与出口网络';
      q('#settings-local-ip').textContent = '—';
      q('#settings-egress-ip').textContent = '—';
      q('#settings-egress-location').textContent = '—';

      setSelect('settings-log-level', preferences.log_level);
      setSelect('settings-retention-days', String(preferences.retention_days));
      setSelect('settings-cache-limit', String(preferences.cache_limit_mb));
      setSwitch('settings-telemetry', preferences.telemetry_enabled);
      setSelect('settings-language', preferences.language);
      control('settings-font-size').textContent = `${preferences.font_scale_percent}%`;
      setSwitch('settings-full-tooltips', preferences.show_full_tooltips);
      Memorive.app?.applyPreferences?.(preferences);
      applySettingsLocale();

      const workflowSync = publishWorkflowConsumers(settings, nextState.revision);
      Memorive.settingsView?.setConfiguredModelOptions?.(workflowSync.configuredModelOptions);
      Memorive.settingsView?.applyWorkflow?.(workflowSync.template);
      const routeBlocked = (capabilityState?.capabilities || []).some(
        (row) => row.capability_id.startsWith('model.') && row.blocked
      );
      const routeStatus = control('settings-route-status');
      const routeHeading = routeStatus.querySelector('strong');
      if (!routeHeading) throw new Error('SETTINGS_CONTROL_MISSING:settings-route-status-heading');
      routeHeading.textContent = routeBlocked ? '映射已保存 · 正式路由禁用' : '映射已保存';
      const routeCopy = control('settings-route-copy');
      if (routeBlocked && !routeCopy.textContent.includes('当前 authority 不执行模型 route')) {
        routeCopy.textContent += ' · 当前 authority 不执行模型 route';
      }
      renderModelServices(settings);
      renderCliServices(settings);
      refreshDeveloperEditors(settings, !aggregateSaveInFlight);
    } finally {
      applyingState = false;
      settingsAppliedOnce = true;
      settingsModeDraft = null;
      window.requestAnimationFrame(markClean);
    }
  };

  const hasPendingSettingsDraft = () => generalDraftDirty || cliDraftDirty || extraDirty()
    || Object.values(developerEditorMetrics.dirty).some(Boolean) || hasApiDraft();

  const refresh = async ({ apply = true, preserveDraft = true } = {}) => {
    state = await call('settings.get_state', {});
    capabilityState = state.capabilities || capabilityState;
    // Verification and other background reads may finish after editing starts.
    // Only a completed save or an explicit discard may replace that draft.
    if (preserveDraft && hasPendingSettingsDraft()) return state;
    if (apply) applySettings(state);
    await refreshAuxiliarySettings({ preserveDraft });
    return state;
  };

  const bootstrap = () => {
    if (bootstrapPromise || !nativeReady()) return bootstrapPromise;
    bootstrapPromise = (async () => {
      contract = await call('settings.get_contract', {});
      state = await call('settings.get_state', {});
      capabilityState = await call('settings.capability_state', {});
      effects = await call('settings.effect_metrics', {});
      riskIds(state.settings).forEach((id) => confirmedRiskIds.add(id));
      applySettings(state);
      await refreshAuxiliarySettings();
      return { contract, state, capabilityState, effects };
    })().catch((error) => {
      bootstrapPromise = null;
      throw error;
    });
    return bootstrapPromise;
  };

  const pendingCliModel = (card, service, used) => {
    const value = field => card.querySelector(`[data-cli-add-${field}]`)?.value.trim() || '';
    const displayName = value('display'), modelName = value('model'), thinkingMode = value('thinking');
    if (!displayName && !modelName && !thinkingMode) return null;
    if (!displayName || !modelName) throw new Error('请填写新增 CLI 模型的名称和模型标识。');
    if (!cliModelPattern.test(modelName)) throw new Error('模型标识只能使用字母、数字、点、下划线、冒号、斜杠或连字符。');
    if (thinkingMode && !modelSegmentPattern.test(thinkingMode)) throw new Error('思考模式只能使用字母、数字、点、下划线或连字符。');
    if ([...card.querySelectorAll('[data-cli-model-name]')].some(input => providerIdentity(input.value) === providerIdentity(modelName))) {
      throw new Error('此 CLI 已存在相同模型标识。');
    }
    const stem = modelName.replace(/[^A-Za-z0-9._-]+/g, '-').replace(/^-+|-+$/g, '').slice(0, 48) || 'model';
    let profileRef = `cli:${service.config_id}:${stem}`, suffix = 2;
    while (used.has(profileRef)) profileRef = `cli:${service.config_id}:${stem}-${suffix++}`;
    used.add(profileRef);
    return {profile_ref:profileRef, display_name:displayName, model_name:modelName,
      thinking_mode:thinkingMode, connection_status:'UNVERIFIED'};
  };

  const hasApiDraft = () => !q('#settings-api-draft')?.hidden && (
    Boolean(replacingCredentialRef) || ['settings-provider','settings-model-name','settings-api-key','settings-api-base-url']
      .some(id => Boolean(q(`#${id}`)?.value.trim()))
  );

  const collectCliServices = (baseline = cliDraftServices || state?.settings?.cli_services || []) => (
    structuredClone(baseline).map((service) => {
      const card = q(`[data-cli-config-id="${CSS.escape(service.config_id)}"]`);
      if (!card) return service;
      service.enabled = card.querySelector('[data-cli-enabled]')?.getAttribute('aria-checked') === 'true';
      const executable = card.querySelector('[data-cli-executable]')?.value.trim() ?? '';
      const executableUnchanged = executable === service.executable;
      service.executable = executable;
      if(service.adapter_id==='command_template') {
        service.display_name=card.querySelector('[data-cli-service-display]').value.trim();
        service.interpreter=card.querySelector('[data-cli-interpreter]').value.trim();
        service.concurrency_group=card.querySelector('[data-cli-concurrency-group]').value.trim();
        try{
          service.template=JSON.parse(card.querySelector('[data-cli-template]').value);
          service.environment=JSON.parse(card.querySelector('[data-cli-environment]').value);
        }catch(_){throw new Error('接入模板或环境变量引用 JSON 格式不正确。');}
      }
      const previousByRef = new Map(service.models.map((model) => [model.profile_ref, model]));
      service.models = [...card.querySelectorAll('[data-cli-profile-ref]')].map((row) => {
        const profileRef = row.dataset.cliProfileRef;
        const previous = previousByRef.get(profileRef);
        const modelName = row.querySelector('[data-cli-model-name]')?.value.trim() || '';
        const thinkingMode = row.querySelector('[data-cli-model-thinking]')?.value.trim() || '';
        const unchanged = executableUnchanged
          && previous?.model_name === modelName
          && previous?.thinking_mode === thinkingMode;
        return {
          profile_ref: profileRef,
          display_name: row.querySelector('[data-cli-model-display]')?.value.trim() || '',
          model_name: modelName,
          thinking_mode: thinkingMode,
          connection_status: unchanged ? previous.connection_status : 'UNVERIFIED',
          ...(service.adapter_id==='command_template'?{verification:unchanged?previous?.verification||null:null}:{})
        };
      });
      const pending = pendingCliModel(card, service,
        new Set(qa('[data-cli-profile-ref]').map(row => row.dataset.cliProfileRef)));
      if (pending) service.models.push(pending);
      service.connection_status = service.models.some((model) => model.connection_status === 'AVAILABLE')
        ? 'AVAILABLE' : service.models.some((model) => model.connection_status === 'INVALID') ? 'INVALID' : 'UNVERIFIED';
      return service;
    })
  );

  const collectSettings = () => {
    if (!state?.settings) throw new Error('SETTINGS_STATE_NOT_READY');
    [
      'settings-workspace-root', 'settings-artifact-root', 'settings-dnd-start', 'settings-dnd-end',
      'settings-close-behavior', 'settings-proxy-mode', 'settings-proxy-address',
      'settings-request-timeout', 'settings-log-level', 'settings-retention-days',
      'settings-cache-limit', 'settings-language', 'settings-font-size'
    ].forEach(control);
    const next = structuredClone(state.settings);
    next.mode = settingsDraftMode();

    next.directories.workspace_root = q('#settings-workspace-root').value.trim();
    next.directories.artifact_root = q('#settings-artifact-root').value.trim();

    const preferences = next.preferences;
    preferences.task_complete_notification = switchValue('settings-notify-complete');
    preferences.task_error_notification = switchValue('settings-notify-error');
    preferences.approval_notification = switchValue('settings-notify-approval');
    preferences.weekly_report_notification = switchValue('settings-notify-weekly');
    preferences.notifications_enabled = [
      preferences.task_complete_notification, preferences.task_error_notification,
      preferences.approval_notification, preferences.weekly_report_notification
    ].some(Boolean);
    preferences.notification_sound = switchValue('settings-notify-sound');
    preferences.do_not_disturb_start = q('#settings-dnd-start').value;
    preferences.do_not_disturb_end = q('#settings-dnd-end').value;
    preferences.notification_open_task = switchValue('settings-notify-open-task');
    preferences.restore_last_view = true;
    preferences.restore_last_document = false;
    preferences.close_behavior = q('#settings-close-behavior').value;
    preferences.warn_on_close_running = switchValue('settings-warn-close');
    preferences.launch_at_startup = switchValue('settings-launch-startup');
    preferences.keep_tasks_in_background = switchValue('settings-background-tasks');
    preferences.remember_panel_state = true;
    preferences.proxy_mode = q('#settings-proxy-mode').value.toUpperCase();
    preferences.proxy_address = q('#settings-proxy-address').value.trim();
    preferences.request_timeout_seconds = Number.parseInt(q('#settings-request-timeout').value, 10);
    preferences.log_level = q('#settings-log-level').value;
    preferences.retention_days = Number.parseInt(q('#settings-retention-days').value, 10);
    preferences.cache_limit_mb = Number.parseInt(q('#settings-cache-limit').value, 10);
    preferences.telemetry_enabled = switchValue('settings-telemetry');
    preferences.language = q('#settings-language').value;
    preferences.font_scale_percent = Number.parseInt(control('settings-font-size').textContent, 10);
    preferences.show_full_tooltips = switchValue('settings-full-tooltips');

    Memorive.settingsView.getDocumentWorkflowRows().forEach((row) => {
      const nodeId = nodeByStep.get(row.step);
      const target = next.workflow.nodes.find((item) => item.node_id === nodeId);
      if (!target) return;
      if (row.enabled) target.enabled = row.enabled !== 'false';
      const retry = Number(row.retries);
      if (Number.isInteger(retry)) target.retry_count = retry;
      if (row.modelLocked !== 'true') {
        target.profile_ref = row.profileRef || null;
        if (nodeId === 'ingest') target.fallback_profile_ref = row.fallbackProfileRef || null;
      }
      target.test_score = /^\d+$/.test(row.testScore || '')
        ? Number(row.testScore) : null;
      if (nodeId === 'data_review' && row.numericLimit) {
        next.workflow.numeric_review = {
          auto_sources: (row.numericSources || '').split(',').filter(Boolean),
          max_auto_checks: Number(row.numericLimit)
        };
      }
    });

    for (const service of next.model_services) {
      const card = q(`[data-config-id="${CSS.escape(service.config_id)}"]`);
      if (!card) continue;
      const previousDescriptor = [service.model_name || '', service.tier || '', service.thinking_mode || ''].join('|');
      const previousConnection = [service.api_protocol || 'AUTO', service.api_base_url || ''].join('|');
      for (const field of ['model_name', 'tier']) {
        service[field] = card.querySelector(`[data-model-field="${field}"]`)?.value.trim() || '';
      }
      const apiProtocol = card.querySelector('[data-api-protocol]')?.value || service.api_protocol || 'AUTO';
      const apiBaseUrl = card.querySelector('[data-api-base-url]')?.value.trim().replace(/\/+$/, '') || '';
      if (apiProtocol === 'AUTO' && !apiBaseUrl) {
        delete service.api_protocol;
        delete service.api_base_url;
      } else {
        service.api_protocol = apiProtocol;
        service.api_base_url = apiBaseUrl;
      }
      applyReasoningEditor(service, card.querySelector(':scope [data-reasoning-editor]'));
      // A connection saved before its model has neither a model nor a tier; the two go together.
      if (service.model_name) service.tier ||= 'default';
      else Object.assign(service, {tier: '', thinking_mode: ''});
      const nextConnection = [service.api_protocol || 'AUTO', service.api_base_url || ''].join('|');
      if (previousDescriptor !== [service.model_name, service.tier, service.thinking_mode].join('|')
          || previousConnection !== nextConnection) {
        service.connection_status = 'UNVERIFIED';
      }
    }
    (next.model_services || []).forEach(applyKimiAutoDetection);
    next.cli_services = collectCliServices();
    return next;
  };

  // A code the services give, in words. A code not listed shows the caller's general sentence (or "could not save"), never the code.
  const saveIssueText = (code, general = null) => {
    if (/WORKFLOW_EMBEDDING_PROFILE_REQUIRED/.test(code)) return Memorive.workflowPath.text('choose');
    if (/WORKFLOW_(API_|LOCAL_)?EMBEDDING_PROFILE_UNAVAILABLE/.test(code)) return Memorive.workflowPath.text('unavailable');
    const locale = String(state?.settings?.preferences?.language || 'zh-CN');
    const language = locale.startsWith('ja') ? 2 : locale.startsWith('en') ? 1 : 0;
    const copy = {
      DIRECTORY_OUTSIDE_ALLOWLIST:['目录尚未授权，请在文档目录设置中重新选择。','Choose the directory again in document settings to authorize it.','文書設定でフォルダーを選び直してください。'],
      DIRECTORY_MISSING:['目录不存在或已离线，请检查文档目录设置。','The directory is missing or offline; check document settings.','フォルダーが存在しないかオフラインです。文書設定を確認してください。'],
      ASSISTANT_SHORTCUT_NAME_TOO_LONG:['快捷入口名称最多 20 个字符。','Shortcut names can contain up to 20 characters.','ショートカット名は20文字以内です。'],
      SERVICE_DOWN:['本地服务未连接，请重试。','Local service disconnected. Please retry.','ローカルサービス未接続です。再試行してください。'],
      OTHER:['未能保存，请重试。','Could not save. Please retry.','保存できませんでした。再試行してください。']
    };
    const key = /APPLICATION_SERVICE_NOT_LIVE|DESKTOP_SERVICE_NOT_CONNECTED/.test(String(code)) ? 'SERVICE_DOWN' : code;
    return copy[key]?.[language] ?? general ?? copy.OTHER[language];
  };

  const saveIndependentSettings = async (draft, confirmed) => {
    const baseline = structuredClone(state.settings);
    const outcomes = [];
    // Mode, proxy and model references are one atomic dependency group.
    const connectionPreferences = ['proxy_mode','proxy_address','request_timeout_seconds'];
    const groups = [
      ['models', next => {
        for (const key of ['mode','model_services','cli_services','workflow']) next[key]=structuredClone(draft[key]);
        for (const key of connectionPreferences) next.preferences[key]=draft.preferences[key];
      }],
      ['directories', next => {next.directories=structuredClone(draft.directories);}],
      ['preferences', next => {
        for (const [key,value] of Object.entries(draft.preferences))
          if (!connectionPreferences.includes(key)) next.preferences[key]=structuredClone(value);
      }]
    ];
    let expectedRevision=state.revision;
    for (const [scope,merge] of groups) {
      const changed=structuredClone(baseline);
      merge(changed);
      if (JSON.stringify(changed)===JSON.stringify(baseline)) continue;
      try {
        const fresh=await call('settings.get_state',{});
        if (fresh.revision!==expectedRevision) throw new Error('EXPECTED_REVISION_CONFLICT');
        const next=structuredClone(fresh.settings);
        merge(next);
        const preview=await call('settings.preview',{settings:next,confirmed_risk_ids:confirmed});
        if(preview.status!=='PASS')throw new Error((preview.errors||[]).concat(preview.pending_risks||[]).join(':')||'SETTINGS_SAVE_REJECTED');
        const saved=await call('settings.save',{settings:next,expected_revision:expectedRevision,confirmed_risk_ids:confirmed});
        if(saved.status!=='PASS' && saved.action!=='SAVE')throw new Error(saved.error_code||'SETTINGS_SAVE_REJECTED');
        expectedRevision=saved.revision;
        outcomes.push({scope,status:'PASS',error_code:null});
      } catch(error) { outcomes.push({scope,status:'FAILED',error_code:saveErrorCode(error,'SAVE_FAILED')}); }
    }
    return {status:outcomes.length && outcomes.every(row=>row.status==='PASS')?'PASS':'PARTIAL',field_groups:outcomes};
  };

  const saveSettings = async (
    settings,
    successMessage = '已保存',
    options = {}
  ) => {
    const confirmed = [...confirmedRiskIds].sort();
    const preview = await call('settings.preview', { settings, confirmed_risk_ids: confirmed });
    if (preview.status !== 'PASS') {
      if (options.independentGroups) return await saveIndependentSettings(settings, confirmed);
      const reasons = [...(preview.errors || []), ...(preview.pending_risks || [])];
      if (options.announce !== false) showToast([...new Set(reasons.map((code) => saveIssueText(code, '')))].filter(Boolean).join(' · ') || uiText('save.blocked', '设置未保存，请检查输入。'));
      return preview;
    }
    const receipt = await call('settings.save', {
      settings,
      expected_revision: state.revision,
      confirmed_risk_ids: confirmed
    });
    if (options.refreshAfter !== false) await refresh({ preserveDraft:false });
    if (options.announce !== false) {
      const mapping = receipt.core_workflow_mapping;
      const unavailable = mapping?.configuration_ready === false && mapping.embedding_status === 'UNAVAILABLE';
      showToast(unavailable ? successMessage + ' · ' + Memorive.workflowPath.text('unavailable') : successMessage);
    }
    return receipt;
  };

  const cliSaveErrorCopy = Object.freeze({
    CLI_MODE_NORMAL_FORBIDDEN: 'CLI 仅提供高级配置与开发者模式。',
    EXPECTED_REVISION_INVALID: '保存版本无效，请刷新设置后重试。',
    EXPECTED_REVISION_CONFLICT: '设置已在其他位置更新，请刷新后重试。',
    CLI_SERVICES_INVALID: 'CLI 适配器集合不完整，请恢复已保存配置后重试。',
    CLI_ADAPTER_SET_MISMATCH: 'CLI 适配器集合与当前版本不一致。',
    CLI_ADAPTER_IDENTITY_DRIFT: 'CLI 适配器标识不能修改。',
    CLI_EXECUTABLE_INVALID: '请填写有效的命令位置或系统 PATH 命令名。',
    CLI_MODELS_INVALID: '每个 CLI 最多可保存 32 个模型。',
    CLI_MODEL_PROFILE_REF_INVALID: '模型内部标识冲突，请删除后重新添加。',
    CLI_MODEL_DISPLAY_NAME_INVALID: '请填写 80 个字符以内的模型名称。',
    CLI_MODEL_NAME_INVALID: '模型标识只能使用字母、数字、点、下划线、冒号、斜杠或连字符。',
    CLI_MODEL_NAME_DUPLICATE: '同一 CLI 不能保存重复的模型标识。',
    CLI_MODEL_THINKING_MODE_INVALID: '思考模式只能使用字母、数字、点、下划线或连字符。',
    WORKFLOW_PROFILE_REFERENCE_NOT_CONFIGURED: '该 CLI 模型仍被流程节点引用，请先调整当前流程模型映射。'
  });

  const cliSaveMessage = (receipt = {}) => (
    cliSaveErrorCopy[receipt.error_code]
    || `CLI 配置未保存：${receipt.error_code || receipt.status || '本地校验未通过'}`
  );

  const saveCliServices = async (options = {}) => {
    await bootstrap();
    if (cliSaveInFlight) {
      return {
        schema_version: 'SettingsCliServicesSaveReceipt-v1',
        status: 'PENDING',
        error_code: 'CLI_SAVE_IN_PROGRESS',
        persistent_mutation: false
      };
    }
    if (options.skipIfClean && !cliDraftDirty && !options.cliServices) {
      return {
        schema_version: 'SettingsCliServicesSaveReceipt-v1',
        status: 'PASS',
        action: 'NO_CHANGES',
        persistent_mutation: false,
        settings_persisted: true
      };
    }
    const mode = options.mode || settingsDraftMode();
    const persistedMode = mode === 'developer' || mode === 'DEVELOPER' ? 'DEVELOPER' : 'ADVANCED';
    const cliServices = options.cliServices
      ? structuredClone(options.cliServices)
      : collectCliServices();
    const button = q('#settings-save');
    // The Chinese wording, which shared/app.js shows in the current language. The shown text would keep the
    // language it was read in when the language changes later.
    const originalCopy = '保存';
    cliSaveInFlight = true;
    if (button) {
      button.disabled = true;
      button.textContent = '正在保存…';
      button.setAttribute('aria-busy', 'true');
    }
    try {
      let receipt = await call('settings.save_cli_services', {
        cli_services: cliServices,
        mode: persistedMode,
        expected_revision: state.revision
      });
      if (receipt?.status === 'BLOCKED' && receipt?.error_code === 'EXPECTED_REVISION_CONFLICT') {
        const freshState = await call('settings.get_state', {});
        const retry_revision = freshState?.revision;
        if (Number.isInteger(retry_revision)) {
          state = freshState;
          receipt = await call('settings.save_cli_services', {
            cli_services: cliServices,
            mode: persistedMode,
            expected_revision: retry_revision
          });
        }
      }
      if (receipt?.status !== 'PASS') {
        if (options.announce !== false) showToast(cliSaveMessage(receipt));
        return receipt;
      }
      let finalReceipt = receipt;
      try {
        await refresh({ apply: options.refreshAfter !== false, preserveDraft:false });
      } catch (_) {
        finalReceipt = {
          ...receipt,
          settings_persisted: true,
          ui_refresh_status: 'WARNING',
          ui_refresh_error_code: 'CLI_UI_REFRESH_DEFERRED'
        };
      }
      setCliDraftDirty(false);
      markClean();
      if (options.announce !== false) {
        showToast(finalReceipt.ui_refresh_status === 'WARNING'
          ? '已保存，页面刷新失败'
          : finalReceipt.runtime_effects_status === 'WARNING'
            ? '已保存，映射刷新失败'
          : '已保存');
      }
      return finalReceipt;
    } finally {
      cliSaveInFlight = false;
      if (button?.isConnected) {
        button.textContent = originalCopy;
        button.removeAttribute('aria-busy');
        button.disabled = !cliDraftDirty;
      }
      const liveButton = q('#settings-save');
      if (liveButton) {
        liveButton.textContent = '保存';
        liveButton.removeAttribute('aria-busy');
        liveButton.disabled = !cliDraftDirty;
      }
    }
  };

  const saveErrorCode = (error, fallback) => String(
    error?.message || fallback || 'UNKNOWN'
  ).toUpperCase().replace(/[^A-Z0-9_:-]+/g, '_').slice(0, 120);

  const savePrimary = async () => {
    Memorive.settingsReset.cancel();
    await bootstrap();
    // The header saves the collected draft, independent of the visible category.
    // Explicit CLI verification/editor actions still use saveCliServices().
    if (settingsSaveInFlight) {
      return {
        schema_version:'DesktopSettingsSaveAggregateReceipt-v1',
        status:'PENDING',
        error_code:'SETTINGS_SAVE_IN_PROGRESS',
        persistent_mutation:false
      };
    }
    const button = q('#settings-save');
    // The Chinese wording, which shared/app.js shows in the current language. The shown text would keep the
    // language it was read in when the language changes later.
    const originalCopy = '保存';
    const stages = {
      settings:{ status:'SKIPPED', error_code:null, revision:null },
      refinement:{ status:'SKIPPED', error_code:null, revision:null },
      assistant:{ status:'SKIPPED', error_code:null, revision:null },
      refresh:{ status:'SKIPPED', error_code:null, revision:null }
    };
    settingsSaveInFlight = true;
    if (button) {
      button.disabled = true;
      button.textContent = '正在保存…';
      button.setAttribute('aria-busy', 'true');
    }
    try {
      // Each independent persistence participant is attempted, even if another
      // one fails. Failed drafts must survive refresh and remain dirty.
      let receipt = null;
      const operations = [
        ['settings', async () => {
          const settings = collectSettings();
          receipt = hasApiDraft()
            ? await bindCredential(credentialDraftGeneration, {
                settingsDraft:settings, refreshAfter:false, announce:false, returnReceipt:true
              })
            : await saveSettings(settings, '', { refreshAfter:false, announce:false, independentGroups:true });
          if (!receipt || (receipt.status !== 'PASS' && receipt.action !== 'SAVE')) {
            throw new Error((receipt?.errors || []).join(':') || receipt?.error_code || 'SETTINGS_SAVE_REJECTED');
          }
          return receipt;
        }],
        ['refinement', () => saveRefinementSettings(refinementDraft(), {refreshAfter:false, announce:false})],
        ['assistant', () => saveAssistantPreferences(assistantDraft(), {refreshAfter:false, announce:false})]
      ];
      for (const [name, operation] of operations) {
        try {
          const result = await operation();
          if (result?.status === 'BLOCKED' || result?.status === 'FAILED' || result?.status === 'FAIL')
            throw new Error(result.error_code || 'SAVE_REJECTED');
          stages[name] = {status:'PASS', error_code:null, revision:Number.isInteger(result?.revision) ? result.revision : null};
        } catch (error) {
          stages[name] = {status:'FAILED', error_code:saveErrorCode(error, 'SAVE_FAILED'), revision:null};
        }
      }
      const failed = Object.entries(stages).filter(([name,row]) => name !== 'refresh' && row.status === 'FAILED');
      if (!failed.length) markClean();
      else {
        generalDraftDirty = true;
        syncSaveState();
      }
      try {
        // Refresh revisions after partial writes without replacing unsaved forms.
        await refresh({apply:!failed.length, preserveDraft:Boolean(failed.length)});
        stages.refresh = {status:'PASS', error_code:null, revision:null};
      } catch (error) {
        stages.refresh = {status:'WARNING', error_code:saveErrorCode(error, 'REFRESH_FAILED'), revision:null};
      }
      const anySaved = ['settings','refinement','assistant'].some(name=>stages[name].status==='PASS');
      const overall = failed.length ? (anySaved ? 'WARNING' : 'FAILED') : (stages.refresh.status==='WARNING' ? 'WARNING' : 'PASS');
      let receiptPersisted = true;
      try { await nativeAction('record_settings_save_receipt', {overall_status:overall, stages}); }
      catch (_) { receiptPersisted = false; }
      return {
        ...(receipt || {}), status:overall==='PASS' ? 'PASS' : 'PARTIAL',
        settings_persisted:stages.settings.status==='PASS', aggregate_status:overall,
        stages, field_groups:receipt?.field_groups, diagnostic_receipt_persisted:receiptPersisted
      };
    } finally {
      settingsSaveInFlight = false;
      if (button?.isConnected) {
        button.textContent = originalCopy;
        button.removeAttribute('aria-busy');
      }
    }
  };

  const save = async () => {
    if (aggregateSaveInFlight) return {status:'PENDING'};
    const pending = [...saveParticipants.entries()].filter(([,part])=>part.isDirty());
    const developer = Object.keys(developerEditorMetrics.dirty).filter(key=>developerEditorMetrics.dirty[key]);
    aggregateSaveInFlight = true;
    const controls = qa('input,select,textarea,button').map(node=>[node,node.disabled]);
    controls.forEach(([node])=>node.disabled=true);
    q('#settings-save')?.setAttribute('aria-busy','true');
    const completed = [], failures = [];
    const attempt = async (name, operation) => {
      try {
        const result = await operation();
        if (['BLOCKED','FAILED','FAIL','PARTIAL','PENDING'].includes(result?.status) || result?.aggregate_status==='WARNING') {
          const failedStages = Object.entries(result?.stages || {}).filter(([,row])=>['FAILED','WARNING'].includes(row.status));
          const passedStages = Object.entries(result?.stages || {}).filter(([key,row])=>key!=='refresh' && row.status==='PASS');
          passedStages.forEach(([key])=>completed.push(key));
          if (failedStages.length) failedStages.forEach(([key,row])=>{
            if (key==='settings' && result?.field_groups?.length) {
              result.field_groups.forEach(group=>group.status==='PASS' ? completed.push(group.scope) : failures.push(group));
            } else failures.push({scope:key,error_code:row.error_code || 'SAVE_FAILED'});
          });
          else failures.push({scope:name,error_code:result?.error_code || 'SAVE_REJECTED'});
          return;
        }
        completed.push(name);
      } catch (error) { failures.push({scope:name,error_code:saveErrorCode(error,'SAVE_FAILED')}); }
    };
    try {
      if (generalDraftDirty || cliDraftDirty || hasApiDraft() || (!pending.length && !developer.length))
        await attempt('settings', savePrimary);
      for (const scope of developer)
        await attempt(scope, () => saveDeveloper(scope, parseDeveloperInput(scope)));
      for (const [key,part] of pending) await attempt(key, async () => {
        if (part.validate?.()===false) throw new Error('INVALID_SETTINGS_INPUT');
        return await part.save();
      });
      syncSaveState();
      const lang=String(state?.settings?.preferences?.language || 'zh-CN');
      const i=lang.startsWith('ja')?2:lang.startsWith('en')?1:0;
      const labels={models:['模型与流程','Models and workflow','モデル・ワークフロー'],directories:['文档目录','Document directories','文書フォルダー'],preferences:['应用偏好','Preferences','環境設定'],settings:['常规与模型设置','General and models','一般・モデル'],refinement:['会话精炼','Refinement','セッション精製'],assistant:['快捷入口','Shortcuts','ショートカット'],refresh:['页面刷新','Page refresh','画面更新']};
      const prefix=failures.length
        ? (completed.length ? ['部分设置已保存；以下项目未完成：','Some settings were saved; unfinished: ','一部の設定を保存しました。未完了：'] : ['设置未保存：','Settings were not saved: ','設定を保存できませんでした：'])
        : ['设置已保存','Settings saved','設定を保存しました'];
      showToast(prefix[i] + failures.map(row=>(labels[row.scope]?.[i] || row.scope)+' — '+saveIssueText(row.error_code)).join(' · '));
      return {status:failures.length ? (completed.length?'PARTIAL':'FAILED'):'PASS',completed_scopes:completed,failed_scopes:failures};
    } finally {
      aggregateSaveInFlight=false;
      controls.forEach(([node,disabled])=>{if(node.isConnected)node.disabled=disabled;});
      for (const part of saveParticipants.values()) part.afterUnlock?.();
      q('#settings-save')?.removeAttribute('aria-busy');
      syncSaveState();
      Memorive.settingsIcons?.applyActions();
    }
  };

  const developerSchemas = Object.freeze({
    api: 'DesktopDeveloperApi-v2',
    cli: 'DesktopDeveloperCli-v1',
    workflow: 'DesktopDeveloperWorkflow-v1'
  });
  const developerScopeIds = Object.freeze({
    api: {
      input: 'settings-api-code', lines: 'settings-api-code-lines', dot: 'settings-api-code-dot',
      status: 'settings-api-code-status', save: 'settings-api-code-save',
      cancel: 'settings-api-code-cancel', format: 'settings-api-code-format',
      highlight: 'settings-api-code-highlight', diff: 'settings-api-code-diff',
      diffRows: 'settings-api-code-diff-rows', diffToggle: 'settings-api-code-diff-toggle'
    },
    cli: {
      input: 'settings-cli-code', lines: 'settings-cli-code-lines', dot: 'settings-cli-code-dot',
      status: 'settings-cli-code-status', save: 'settings-cli-code-save',
      cancel: 'settings-cli-code-cancel', format: 'settings-cli-code-format',
      highlight: 'settings-cli-code-highlight', diff: 'settings-cli-code-diff',
      diffRows: 'settings-cli-code-diff-rows', diffToggle: 'settings-cli-code-diff-toggle'
    },
    workflow: {
      input: 'settings-workflow-code', lines: 'settings-workflow-code-lines', dot: 'settings-workflow-code-dot',
      status: 'settings-workflow-code-status', save: 'settings-workflow-code-save',
      cancel: 'settings-workflow-code-cancel', format: 'settings-workflow-code-format',
      highlight: 'settings-workflow-code-highlight', diff: 'settings-workflow-code-diff',
      diffRows: 'settings-workflow-code-diff-rows', diffToggle: 'settings-workflow-code-diff-toggle'
    }
  });
  const developerForbiddenKeys = new Set([
    'apikey', 'secret', 'secret_input', 'credential_value',
    'password', 'token', 'access_token', 'refresh_token', 'private_key'
  ]);
  const developerPlanValues = new Set(['ECONOMY', 'STANDARD', 'HIGH_QUALITY', 'MAXIMUM']);

  const developerError = (code, detail = '') => {
    const error = new Error(`${code}${detail ? `:${detail}` : ''}`);
    error.code = code;
    return error;
  };

  const assertNoDeveloperSecretFields = (value, path = '$', allowApiKey = false) => {
    if (Array.isArray(value)) {
      value.forEach((entry, index) => assertNoDeveloperSecretFields(entry, `${path}[${index}]`, allowApiKey));
      return;
    }
    if (!value || typeof value !== 'object') return;
    Object.entries(value).forEach(([key, entry]) => {
      const normalized = key.trim().toLowerCase();
      const supportedWriteOnlyKey = normalized === 'api_key'
        && allowApiKey && /^\$\.model_services\[\d+\]$/.test(path);
      if (!supportedWriteOnlyKey && (normalized === 'api_key' || developerForbiddenKeys.has(normalized))) {
        throw developerError('DEVELOPER_SECRET_FIELD_FORBIDDEN', `${path}.${key}`);
      }
      assertNoDeveloperSecretFields(entry, `${path}.${key}`, allowApiKey);
    });
  };

  const assertDeveloperObjectKeys = (value, expected, path) => {
    if (!value || typeof value !== 'object' || Array.isArray(value)) {
      throw developerError('DEVELOPER_OBJECT_REQUIRED', path);
    }
    const expectedSet = new Set(expected);
    const unknown = Object.keys(value).find((key) => !expectedSet.has(key));
    if (unknown) throw developerError('DEVELOPER_UNKNOWN_FIELD', `${path}.${unknown}`);
    const missing = expected.find((key) => !Object.prototype.hasOwnProperty.call(value, key));
    if (missing) throw developerError('DEVELOPER_REQUIRED_FIELD_MISSING', `${path}.${missing}`);
  };

  const developerDocument = (scope, settings = state?.settings) => {
    if (!settings || !developerSchemas[scope]) throw developerError('DEVELOPER_SCOPE_INVALID', scope);
    if (scope === 'api') {
      return {
        schema_version: developerSchemas.api,
        model_services: settings.model_services.map((service) => ({
          config_id: service.config_id,
          provider: service.provider,
          credential_ref: service.credential_ref,
          model_name: service.model_name || '',
          api_protocol: service.api_protocol || 'AUTO',
          api_base_url: service.api_base_url || '',
          tier: service.tier || '',
          // Only an old entry without api_reasoning tells its thinking through thinking_mode.
          thinking_mode: 'api_reasoning' in service ? (service.thinking_mode || '') : service.thinking_mode || (service.thinking ? 'thinking' : ''),
          plan: service.plan || 'STANDARD',
          ...API_OPTIONAL_FIELDS.reduce((own, key) => (key in service ? {...own, [key]: structuredClone(service[key])} : own), {}),
          api_key: ''
        }))
      };
    }
    if (scope === 'cli') {
      return {
        schema_version: developerSchemas.cli,
        cli_services: settings.cli_services.map((service) => ({
          config_id: service.config_id,
          adapter_id: service.adapter_id,
          display_name: service.display_name,
          executable: service.executable,
          enabled: service.enabled,
          ...(service.adapter_id==='command_template'?{template:service.template,interpreter:service.interpreter||'',environment:service.environment||{},concurrency_group:service.concurrency_group||''}:{}),
          models: service.models.map((model) => ({
            profile_ref: model.profile_ref,
            display_name: model.display_name,
            model_name: model.model_name,
            thinking_mode: model.thinking_mode
          }))
        }))
      };
    }
    return {
      schema_version: developerSchemas.workflow,
      nodes: settings.workflow.nodes.map((node) => ({
        node_id: node.node_id,
        enabled: node.enabled,
        retry_count: node.retry_count,
        profile_ref: node.profile_ref,
        ...(node.node_id === 'ingest' ? {fallback_profile_ref: node.fallback_profile_ref || null} : {})
      }))
    };
  };

  const validateDeveloperDocument = (scope, value) => {
    if (!state?.settings) throw developerError('SETTINGS_STATE_NOT_READY');
    assertNoDeveloperSecretFields(value, '$', scope === 'api');
    if (scope === 'api') {
      assertDeveloperObjectKeys(value, ['schema_version', 'model_services'], '$');
      if (value.schema_version !== developerSchemas.api) throw developerError('DEVELOPER_SCHEMA_VERSION_INVALID');
      if (!Array.isArray(value.model_services)) throw developerError('DEVELOPER_MODEL_SERVICES_ARRAY_REQUIRED');
      const currentById = new Map(state.settings.model_services.map((service) => [service.config_id, service]));
      if (value.model_services.length < currentById.size) throw developerError('DEVELOPER_MODEL_SERVICE_SET_MISMATCH');
      const seenIds = new Set();
      const seenProfiles = new Set();
      value.model_services.forEach((service, index) => {
        const path = `$.model_services[${index}]`;
        assertDeveloperObjectKeys(service, [
          'config_id', 'provider', 'credential_ref', 'model_name', 'api_protocol', 'api_base_url',
          'tier', 'thinking_mode', 'plan', 'api_key', ...API_OPTIONAL_FIELDS.filter((key) => key in service)
        ], path);
        const current = currentById.get(service.config_id);
        if (current && 'api_catalog_capacity' in service
            && JSON.stringify(service.api_catalog_capacity) !== JSON.stringify(current.api_catalog_capacity)) {
          throw developerError('DEVELOPER_CATALOG_CAPACITY_READ_ONLY', path);
        }
        if (typeof service.config_id !== 'string' || service.config_id !== service.config_id.trim()
            || !modelSegmentPattern.test(service.config_id)) {
          throw developerError('DEVELOPER_CONFIG_ID_INVALID', path);
        }
        if (seenIds.has(service.config_id)) throw developerError('DEVELOPER_CONFIG_ID_DUPLICATE', path);
        seenIds.add(service.config_id);
        if (current && service.credential_ref !== current.credential_ref) {
          throw developerError('DEVELOPER_CREDENTIAL_REFERENCE_IMMUTABLE', path);
        }
        if (!current && service.credential_ref !== '') {
          throw developerError('DEVELOPER_NEW_CREDENTIAL_REFERENCE_MUST_BE_EMPTY', path);
        }
        if (typeof service.provider !== 'string' || !service.provider.trim() || service.provider.trim().length > 64) {
          throw developerError('DEVELOPER_PROVIDER_INVALID', path);
        }
        if (typeof service.model_name !== 'string' || !apiModelPattern.test(service.model_name.trim())) {
          throw developerError('DEVELOPER_MODEL_NAME_INVALID', path);
        }
        const connection = apiConnectionState(service.provider, service.api_protocol, service.api_base_url);
        if (!connection.valid) throw developerError(`DEVELOPER_${connection.code}`, path);
        if (typeof service.tier !== 'string' || !modelSegmentPattern.test(service.tier.trim())) {
          throw developerError('DEVELOPER_MODEL_TIER_INVALID', path);
        }
        if ('api_reasoning' in service && service.thinking_mode) throw developerError('DEVELOPER_THINKING_MODE_WITH_REASONING', path);
        if (!['', 'thinking'].includes(service.thinking_mode)) throw developerError('DEVELOPER_THINKING_MODE_INVALID', path);
        if (inferApiModelCapability(service.provider, service.model_name) !== 'CHAT' && service.thinking_mode) {
          throw developerError('DEVELOPER_THINKING_MODE_INVALID', path);
        }
        const profileKey = `${providerIdentity(service.provider)}|${modelIdentity(service)}`;
        if (seenProfiles.has(profileKey)) throw developerError('DEVELOPER_MODEL_PROFILE_DUPLICATE', path);
        seenProfiles.add(profileKey);
        if (!developerPlanValues.has(service.plan)) throw developerError('DEVELOPER_PLAN_INVALID', path);
        if (typeof service.api_key !== 'string' || new TextEncoder().encode(service.api_key).length > 512) {
          throw developerError('DEVELOPER_API_KEY_INVALID', path);
        }
        if (!current && !service.api_key && !providerReference(service.provider)) {
          throw developerError('DEVELOPER_API_KEY_REQUIRED', path);
        }
      });
      if ([...currentById.keys()].some((configId) => !seenIds.has(configId))) {
        throw developerError('DEVELOPER_MODEL_SERVICE_SET_MISMATCH');
      }
      return value;
    }
    if (scope === 'cli') {
      assertDeveloperObjectKeys(value, ['schema_version', 'cli_services'], '$');
      if (value.schema_version !== developerSchemas.cli) throw developerError('DEVELOPER_SCHEMA_VERSION_INVALID');
      if (!Array.isArray(value.cli_services)) throw developerError('DEVELOPER_CLI_SERVICES_ARRAY_REQUIRED');
      const currentById = new Map(state.settings.cli_services.map((service) => [service.config_id, service]));
      if (value.cli_services.length < 7 || value.cli_services.length>71) throw developerError('DEVELOPER_CLI_SERVICE_SET_MISMATCH');
      const seenProfiles = new Set();
      value.cli_services.forEach((service, index) => {
        const path = `$.cli_services[${index}]`;
        assertDeveloperObjectKeys(service, [
          'config_id', 'adapter_id', 'display_name', 'executable', 'enabled', 'models',...(service.adapter_id==='command_template'?['template','interpreter','environment','concurrency_group']:[])
        ], path);
        const current = currentById.get(service.config_id);
        if (service.adapter_id!=='command_template' && (!current || current.adapter_id !== service.adapter_id || current.display_name !== service.display_name)) {
          throw developerError('DEVELOPER_CLI_IDENTITY_IMMUTABLE', path);
        }
        if (typeof service.executable !== 'string' || (!service.executable.trim() && (service.enabled || service.adapter_id!=='command_template'))
            || service.executable.length > 260 || /[\u0000-\u001f\u007f]/.test(service.executable)) {
          throw developerError('DEVELOPER_CLI_EXECUTABLE_INVALID', path);
        }
        if (typeof service.enabled !== 'boolean') throw developerError('DEVELOPER_CLI_ENABLED_INVALID', path);
        if (!Array.isArray(service.models) || service.models.length > 32) {
          throw developerError('DEVELOPER_CLI_MODELS_INVALID', path);
        }
        const seenModelNames = new Set();
        service.models.forEach((model, modelIndex) => {
          const modelPath = `${path}.models[${modelIndex}]`;
          assertDeveloperObjectKeys(model, [
            'profile_ref', 'display_name', 'model_name', 'thinking_mode'
          ], modelPath);
          if (typeof model.profile_ref !== 'string'
              || !model.profile_ref.startsWith(`cli:${service.config_id}:`)
              || !/^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$/.test(model.profile_ref)
              || seenProfiles.has(model.profile_ref)) {
            throw developerError('DEVELOPER_CLI_PROFILE_REF_INVALID', modelPath);
          }
          seenProfiles.add(model.profile_ref);
          if (typeof model.display_name !== 'string' || !model.display_name.trim() || model.display_name.trim().length > 80) {
            throw developerError('DEVELOPER_CLI_MODEL_DISPLAY_INVALID', modelPath);
          }
          if (typeof model.model_name !== 'string' || !cliModelPattern.test(model.model_name.trim())) {
            throw developerError('DEVELOPER_CLI_MODEL_NAME_INVALID', modelPath);
          }
          const modelKey = providerIdentity(model.model_name);
          if (seenModelNames.has(modelKey)) throw developerError('DEVELOPER_CLI_MODEL_DUPLICATE', modelPath);
          seenModelNames.add(modelKey);
          if (typeof model.thinking_mode !== 'string' || (model.thinking_mode && !modelSegmentPattern.test(model.thinking_mode))) {
            throw developerError('DEVELOPER_CLI_THINKING_MODE_INVALID', modelPath);
          }
        });
      });
      if ([...currentById.values()].filter(row=>row.adapter_id!=='command_template').some((item) => !value.cli_services.some((row) => row.config_id === item.config_id))) {
        throw developerError('DEVELOPER_CLI_SERVICE_SET_MISMATCH');
      }
      return value;
    }
    if (scope !== 'workflow') throw developerError('DEVELOPER_SCOPE_INVALID', scope);
    assertDeveloperObjectKeys(value, ['schema_version', 'nodes'], '$');
    if (value.schema_version !== developerSchemas.workflow) throw developerError('DEVELOPER_SCHEMA_VERSION_INVALID');
    if (!Array.isArray(value.nodes)) throw developerError('DEVELOPER_WORKFLOW_NODES_ARRAY_REQUIRED');
    const currentById = new Map(state.settings.workflow.nodes.map((node) => [node.node_id, node]));
    if (value.nodes.length !== currentById.size) throw developerError('DEVELOPER_WORKFLOW_NODE_SET_MISMATCH');
    const configuredRefs = new Set(state.settings.model_services.map((service) => service.config_id));
    state.settings.cli_services.forEach((service) => service.models.forEach((model) => configuredRefs.add(model.profile_ref)));
    state.settings.workflow.nodes.forEach((node) => {
      if (typeof node.profile_ref === 'string') configuredRefs.add(node.profile_ref);
    });
    for (const model of localModelsState?.recognized_models || []) configuredRefs.add(model.profile_ref);
    configuredRefs.add('');
    const seenIds = new Set();
    value.nodes.forEach((node, index) => {
      const path = `$.nodes[${index}]`;
      assertDeveloperObjectKeys(node, ['node_id', 'enabled', 'retry_count', 'profile_ref', ...(node.node_id === 'ingest' ? ['fallback_profile_ref'] : [])], path);
      const current = currentById.get(node.node_id);
      if (!current || seenIds.has(node.node_id)) throw developerError('DEVELOPER_WORKFLOW_NODE_SET_MISMATCH', path);
      seenIds.add(node.node_id);
      if (typeof node.enabled !== 'boolean') throw developerError('DEVELOPER_NODE_ENABLED_INVALID', path);
      if (!Number.isInteger(node.retry_count) || node.retry_count < 0 || node.retry_count > 20) {
        throw developerError('DEVELOPER_RETRY_COUNT_INVALID', path);
      }
      if (!(node.profile_ref === null || typeof node.profile_ref === 'string')) {
        throw developerError('DEVELOPER_PROFILE_REFERENCE_INVALID', path);
      }
      if (node.node_id === 'ingest' && node.fallback_profile_ref != null && (!configuredRefs.has(node.fallback_profile_ref) || node.fallback_profile_ref === node.profile_ref)) throw developerError('DEVELOPER_PROFILE_REFERENCE_UNKNOWN', path);
      const reference = node.profile_ref === null ? '' : node.profile_ref;
      if (!configuredRefs.has(reference)) throw developerError('DEVELOPER_PROFILE_REFERENCE_UNKNOWN', path);
      const optional = ['chunk_embedding','transport_review','judgment_review','data_review','logic_review'].includes(node.node_id);
      if (!optional && node.enabled !== current.enabled) throw developerError('DEVELOPER_NODE_ENABLEMENT_LOCKED', path);
      const profileLocked = ['card_admission','human_judgment','data_review'].includes(node.node_id);
      if (profileLocked && node.profile_ref !== current.profile_ref) {
        throw developerError('DEVELOPER_PROFILE_REFERENCE_LOCKED', path);
      }
    });
    return value;
  };

  const developerStatusCopy = (error) => {
    const code = error?.code || String(error?.message || error || 'DEVELOPER_VALIDATION_FAILED').split(':')[0];
    const messages = {
      DEVELOPER_SECRET_FIELD_FORBIDDEN: '保存失败：只有 model_services 里的 api_key 能写 Key，别的密钥字段不能写。',
      DEVELOPER_UNKNOWN_FIELD: '保存失败：存在不受支持的字段，请使用当前生成的结构。',
      DEVELOPER_CATALOG_CAPACITY_READ_ONLY: '保存失败：api_catalog_capacity 由验证写入，不能在编辑器里改。',
      DEVELOPER_THINKING_MODE_WITH_REASONING: '保存失败：写了 api_reasoning 时 thinking_mode 要留空。',
      DEVELOPER_MODEL_SERVICE_SET_MISMATCH: '保存失败：不能删除已保存的模型服务；可保留现有条目或新增完整条目。',
      DEVELOPER_CREDENTIAL_REFERENCE_IMMUTABLE: '保存失败：安全凭据引用不可在代码编辑器中改写。',
      DEVELOPER_NEW_CREDENTIAL_REFERENCE_MUST_BE_EMPTY: '保存失败：新增服务的 credential_ref 必须留空，由 Windows 凭据管理器生成。',
      DEVELOPER_API_KEY_REQUIRED: '保存失败：该服务商尚无可复用凭据，请在 api_key 中写入凭据。',
      DEVELOPER_API_KEY_INVALID: '保存失败：api_key 必须是 512 个 UTF-8 字节以内的字符串。',
      DEVELOPER_CONFIG_ID_DUPLICATE: '保存失败：config_id 重复。',
      DEVELOPER_PROVIDER_DUPLICATE: '保存失败：服务商名称重复。',
      DEVELOPER_MODEL_PROFILE_DUPLICATE: '保存失败：同一服务商下已存在完全相同的模型配置。',
      DEVELOPER_API_PROTOCOL_INVALID: '保存失败：请选择受支持的接口格式。',
      DEVELOPER_API_PROVIDER_PROTOCOL_REQUIRED: '保存失败：陌生厂商或中转站需要选择兼容格式并填写 API 地址。',
      DEVELOPER_API_BASE_URL_REQUIRED: '保存失败：兼容接口需要填写 HTTPS API 地址。',
      DEVELOPER_API_BASE_URL_INVALID: '保存失败：API 地址必须是无凭据、查询参数和片段的公开 HTTPS 地址。',
      DEVELOPER_API_CONNECTION_INCOMPLETE: '保存失败：官方自动接口不能同时填写自定义 API 地址。',
      DEVELOPER_PROFILE_REFERENCE_UNKNOWN: '保存失败：节点引用了尚未保存的模型配置。',
      DEVELOPER_NODE_ENABLEMENT_LOCKED: '保存失败：此节点的启用状态由流程合同锁定。',
      DEVELOPER_PROFILE_REFERENCE_LOCKED: '保存失败：确定性节点或继承型节点不能直接改写模型。'
    };
    if (messages[code]) return messages[code];
    if (cliSaveErrorCopy[code]) return `保存失败：${cliSaveErrorCopy[code]}`;
    if (String(error?.message || '').includes('CREDENTIAL_') || String(error?.message || '').includes('SETTINGS_CALL_FAILED')) {
      return credentialErrorCopy(error);
    }
    return `保存失败：${String(error?.message || error || code)}`;
  };

  const setDeveloperStatus = (scope, status, message) => {
    const ids = developerScopeIds[scope];
    if (!ids) return;
    q(`#${ids.dot}`).className = `status-dot ${status === 'ERROR' ? 'red' : status === 'DIRTY' ? 'yellow' : 'green'}`;
    q(`#${ids.status}`).textContent = message;
    developerEditorMetrics.last_scope = scope;
    developerEditorMetrics.last_status = status;
    developerEditorMetrics.last_error = status === 'ERROR' ? message : null;
  };

  const renderDeveloperSyntax = (scope, elements = null) => {
    const ids = developerScopeIds[scope];
    const input = elements?.input || q(`#${ids.input}`);
    const highlight = elements?.highlight || q(`#${ids.highlight}`);
    if (!input || !highlight) return;
    const source = input.value || ' ';
    const pattern = /"(?:\\.|[^"\\])*"(?=\s*:)|"(?:\\.|[^"\\])*"|-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?|\b(?:true|false)\b|\bnull\b|[{}\[\],:]/g;
    const fragment = document.createDocumentFragment();
    let cursor = 0;
    let tokenCount = 0;
    for (const match of source.matchAll(pattern)) {
      if (match.index > cursor) fragment.appendChild(document.createTextNode(source.slice(cursor, match.index)));
      const token = match[0];
      const span = document.createElement('span');
      let kind = 'punctuation';
      if (token.startsWith('"')) {
        kind = /^\s*:/.test(source.slice(match.index + token.length)) ? 'key' : 'string';
      } else if (/^-?\d/.test(token)) kind = 'number';
      else if (token === 'true' || token === 'false') kind = 'boolean';
      else if (token === 'null') kind = 'null';
      span.className = `desktop-settings-json-${kind}`;
      span.textContent = token;
      fragment.appendChild(span);
      cursor = match.index + token.length;
      tokenCount += 1;
    }
    if (cursor < source.length) fragment.appendChild(document.createTextNode(source.slice(cursor)));
    highlight.replaceChildren(fragment);
    highlight.dataset.tokenCount = String(tokenCount);
    if (scope) developerEditorMetrics.syntax_token_count[scope] = tokenCount;
  };

  const developerDiff = (beforeText, afterText) => {
    const before = beforeText.split('\n');
    const after = afterText.split('\n');
    const matrix = Array.from({ length: before.length + 1 }, () => new Uint16Array(after.length + 1));
    for (let i = before.length - 1; i >= 0; i -= 1) {
      for (let j = after.length - 1; j >= 0; j -= 1) {
        matrix[i][j] = before[i] === after[j]
          ? matrix[i + 1][j + 1] + 1
          : Math.max(matrix[i + 1][j], matrix[i][j + 1]);
      }
    }
    const rows = [];
    let i = 0;
    let j = 0;
    while (i < before.length || j < after.length) {
      if (i < before.length && j < after.length && before[i] === after[j]) {
        rows.push({ kind: 'context', marker: ' ', text: before[i] });
        i += 1;
        j += 1;
      } else if (j < after.length && (i === before.length || matrix[i][j + 1] >= matrix[i + 1][j])) {
        rows.push({ kind: 'added', marker: '+', text: after[j] });
        j += 1;
      } else {
        rows.push({ kind: 'removed', marker: '−', text: before[i] });
        i += 1;
      }
    }
    return rows;
  };

  const renderDeveloperDiff = (scope) => {
    const ids = developerScopeIds[scope];
    const input = q(`#${ids.input}`);
    const container = q(`#${ids.diffRows}`);
    if (!input || !container) return;
    const rows = developerDiff(developerEditorMetrics.baseline[scope] || '', input.value);
    const fragment = document.createDocumentFragment();
    let added = 0;
    let removed = 0;
    rows.forEach((entry) => {
      const row = document.createElement('div');
      row.className = `desktop-settings-diff-row desktop-settings-diff-${entry.kind}`;
      const marker = document.createElement('span');
      marker.textContent = entry.marker;
      const code = document.createElement('code');
      code.textContent = entry.text || ' ';
      row.append(marker, code);
      fragment.appendChild(row);
      if (entry.kind === 'added') added += 1;
      if (entry.kind === 'removed') removed += 1;
    });
    container.replaceChildren(fragment);
    container.dataset.addedCount = String(added);
    container.dataset.removedCount = String(removed);
    developerEditorMetrics.diff_added_count[scope] = added;
    developerEditorMetrics.diff_removed_count[scope] = removed;
  };

  const updateDeveloperLineNumbers = (scope, elements = null) => {
    const ids = developerScopeIds[scope];
    const input = elements?.input || q(`#${ids.input}`);
    const lines = elements?.lines || q(`#${ids.lines}`);
    const highlight = elements?.highlight || q(`#${ids.highlight}`);
    const count = Math.max(1, input.value.split('\n').length);
    lines.textContent = Array.from({ length: count }, (_, index) => String(index + 1)).join('\n');
    lines.scrollTop = input.scrollTop;
    if (highlight) highlight.style.transform = `translate(${-input.scrollLeft}px, ${-input.scrollTop}px)`;
  };

  const updateDeveloperVisuals = (scope) => {
    renderDeveloperSyntax(scope);
    updateDeveloperLineNumbers(scope);
    if (developerEditorMetrics.diff_open[scope]) renderDeveloperDiff(scope);
  };

  const refreshDeveloperEditor = (scope, settings = state?.settings, force = false) => {
    if (scope === 'api') fillDeveloperRefs();
    if (!settings || (!force && developerEditorMetrics.dirty[scope])) return;
    const ids = developerScopeIds[scope];
    const input = q(`#${ids.input}`);
    if (!input) return;
    input.value = JSON.stringify(developerDocument(scope, settings), null, 2) + '\n';
    developerEditorMetrics.baseline[scope] = input.value;
    developerEditorMetrics.dirty[scope] = false;
    input.dataset.dirty = 'false';
    updateDeveloperVisuals(scope);
    setDeveloperStatus(scope, 'READY', scope === 'api'
      ? '代码已生成；api_key 留空就沿用已存的 Key。'
      : scope === 'cli'
        ? '已生成'
        : '已生成');
  };

  const refreshDeveloperEditors = (settings = state?.settings, force = false) => {
    refreshDeveloperEditor('api', settings, force);
    refreshDeveloperEditor('cli', settings, force);
    refreshDeveloperEditor('workflow', settings, force);
  };

  const parseDeveloperInput = (scope) => {
    const ids = developerScopeIds[scope];
    const input = q(`#${ids.input}`);
    try {
      return validateDeveloperDocument(scope, JSON.parse(input.value));
    } catch (error) {
      developerEditorMetrics.validation_failure_count += 1;
      if (String(error?.message || '').includes('DEVELOPER_SECRET_FIELD_FORBIDDEN')) {
        developerEditorMetrics.secret_field_block_count += 1;
      }
      const message = developerStatusCopy(error);
      setDeveloperStatus(scope, 'ERROR', message);
      throw error;
    }
  };

  const scrubDeveloperApiKeys = (documentValue, input = q('#settings-api-code')) => {
    let scrubbed = 0;
    for (const entry of documentValue?.model_services || []) {
      if (typeof entry.api_key === 'string' && entry.api_key) scrubbed += 1;
      if (entry && typeof entry === 'object') entry.api_key = '';
    }
    if (input && documentValue) input.value = JSON.stringify(documentValue, null, 2) + '\n';
    developerEditorMetrics.api_key_scrub_count += scrubbed;
    updateDeveloperVisuals('api');
    return scrubbed;
  };

  const writeDeveloperApiCredentials = async (documentValue, createdCredentialRefs) => {
    const newCredentialRefs = new Map();
    for (const entry of documentValue.model_services) {
      // Read again after each key write, which can move configs to another reference (movedCredentialRef).
      const existingService = state.settings.model_services.find((service) => service.config_id === entry.config_id);
      let credentialRef = existingService?.credential_ref
        || providerReference(entry.provider)?.credential_ref
        || null;
      let created = false;
      if (!credentialRef) {
        const orphan = state.settings.credential_references.find((reference) => (
          providerIdentity(reference.provider) === providerIdentity(entry.provider)
          && !state.settings.model_services.some((service) => service.credential_ref === reference.credential_ref)
        ));
        credentialRef = orphan?.credential_ref || null;
      }
      if (!entry.api_key) {
        if (!existingService && credentialRef) newCredentialRefs.set(entry.config_id, credentialRef);
        continue;
      }
      if (credentialRef) {
        const receipt = await call('settings.credential_replace', {
          credential_ref: credentialRef,
          secret_input: entry.api_key,
          expected_revision: state.revision
        });
        movedCredentialRef(documentValue.model_services, credentialRef, receipt.credential_ref);
        for (const [configId, ref] of newCredentialRefs) {
          if (ref === credentialRef) newCredentialRefs.set(configId, receipt.credential_ref);
        }
        credentialRef = receipt.credential_ref;
      } else {
        const receipt = await call('settings.credential_create', {
          provider: entry.provider.trim(),
          logical_key: 'primary',
          secret_input: entry.api_key,
          expected_revision: state.revision
        });
        credentialRef = receipt.credential_ref;
        created = true;
      }
      developerEditorMetrics.credential_write_count += 1;
      await refresh({ apply: false });
      if (!existingService) newCredentialRefs.set(entry.config_id, credentialRef);
      if (created) createdCredentialRefs.push(credentialRef);
    }
    return { newCredentialRefs, createdCredentialRefs };
  };

  const rollbackDeveloperCreatedCredentials = async (credentialRefs) => {
    for (const credentialRef of [...credentialRefs].reverse()) {
      try {
        await call('settings.credential_delete', {
          credential_ref: credentialRef,
          expected_revision: state.revision
        });
        await refresh({ apply: false });
      } catch (_) { /* preserve the original developer save failure */ }
    }
  };

  const saveDeveloperApi = async (documentValue) => {
    const input = q('#settings-api-code');
    let createdCredentialRefs = [];
    let receipt = null;
    let completed = false;
    try {
      const credentialWrites = await writeDeveloperApiCredentials(documentValue, createdCredentialRefs);
      const currentById = new Map(state.settings.model_services.map((service) => [service.config_id, service]));
      const next = structuredClone(state.settings);
      // Saving from the code workbench must not silently return the page to
      // normal mode. Keep the developer surface active after persistence.
      next.mode = 'DEVELOPER';
      next.model_services = documentValue.model_services.map((entry) => {
        const current = currentById.get(entry.config_id);
        const credentialRef = current?.credential_ref || credentialWrites.newCredentialRefs.get(entry.config_id);
        if (!credentialRef) throw developerError('DEVELOPER_CREDENTIAL_REFERENCE_NOT_CREATED', entry.config_id);
        const row = {
          ...(current || {}),
          config_id: entry.config_id.trim(),
          provider: entry.provider.trim(),
          credential_ref: credentialRef,
          model_name: entry.model_name.trim(),
          api_protocol: entry.api_protocol,
          api_base_url: entry.api_base_url.trim().replace(/\/+$/, ''),
          tier: entry.tier.trim(),
          thinking_mode: entry.thinking_mode,
          thinking: 'api_reasoning' in entry ? reasoningThinks(entry.api_reasoning)
            : 'api_reasoning' in (current || {}) || entry.thinking_mode === (current?.thinking_mode || '') ? Boolean(current?.thinking) : entry.thinking_mode === 'thinking',
          plan: entry.plan,
          connection_status: 'UNVERIFIED'
        };
        // A field left out of the editor is removed; the system's catalog capacity stays.
        for (const key of API_OPTIONAL_FIELDS) {
          if (key in entry) row[key] = structuredClone(entry[key]);
          else if (key !== 'api_catalog_capacity') delete row[key];
        }
        return row;
      });
      receipt = await saveSettings(
        next,
        '已保存'
      );
      if (receipt?.status !== 'PASS' && receipt?.action !== 'SAVE') {
        throw developerError('DEVELOPER_SAVE_BLOCKED', receipt?.status || 'UNKNOWN');
      }
      effects = await call('settings.effect_metrics', {});
      completed = true;
    } catch (error) {
      if (createdCredentialRefs.length) await rollbackDeveloperCreatedCredentials(createdCredentialRefs);
      const message = developerStatusCopy(error);
      setDeveloperStatus('api', 'ERROR', message);
      throw error;
    } finally {
      scrubDeveloperApiKeys(documentValue, input);
    }
    if (completed) {
      developerEditorMetrics.save_count += 1;
      developerEditorMetrics.dirty.api = false;
      refreshDeveloperEditor('api', state.settings, true);
      setDeveloperStatus('api', 'SAVED', '已保存。');
    }
    return receipt;
  };

  const saveDeveloper = async (scope, preparedDocument = null) => {
    await bootstrap();
    const documentValue = preparedDocument || parseDeveloperInput(scope);
    if (scope === 'api') return saveDeveloperApi(documentValue);
    if (scope === 'cli') {
      const currentById = new Map(state.settings.cli_services.map((service) => [service.config_id, service]));
      const cliServices = documentValue.cli_services.map((entry) => {
        const current = currentById.get(entry.config_id);
        const currentModels = new Map((current?.models||[]).map((model) => [model.profile_ref, model]));
        const models = entry.models.map((model) => {
          const prior = currentModels.get(model.profile_ref);
          const unchanged = prior?.model_name === model.model_name.trim()
            && prior?.thinking_mode === model.thinking_mode.trim();
          return {
            profile_ref: model.profile_ref,
            display_name: model.display_name.trim(),
            model_name: model.model_name.trim(),
            thinking_mode: model.thinking_mode.trim(),
            connection_status: unchanged ? prior.connection_status : 'UNVERIFIED',
            ...(entry.adapter_id==='command_template'?{verification:unchanged?prior?.verification||null:null}:{})
          };
        });
        return {
          ...current,
          ...entry,
          executable: entry.executable.trim(),
          enabled: entry.enabled,
          models,
          connection_status: models.some((model) => model.connection_status === 'AVAILABLE')
            ? 'AVAILABLE' : models.some((model) => model.connection_status === 'INVALID') ? 'INVALID' : 'UNVERIFIED'
        };
      });
      const receipt = await saveCliServices({
        cliServices,
        mode: 'developer',
        announce: false
      });
      if (receipt?.status !== 'PASS') {
        throw developerError(receipt?.error_code || 'DEVELOPER_SAVE_BLOCKED', receipt?.status || 'UNKNOWN');
      }
      effects = await call('settings.effect_metrics', {});
      developerEditorMetrics.save_count += 1;
      developerEditorMetrics.dirty.cli = false;
      refreshDeveloperEditor('cli', state.settings, true);
      setDeveloperStatus('cli', 'SAVED', 'CLI 配置已持久化；连通状态保持显式验证。');
      return receipt;
    }
    const next = collectSettings();
    const editedById = new Map(documentValue.nodes.map((node) => [node.node_id, node]));
    next.workflow.nodes = next.workflow.nodes.map((node) => ({ ...node, ...editedById.get(node.node_id) }));
    const receipt = await saveSettings(
      next,
      '已保存，新任务生效'
    );
    if (receipt?.status !== 'PASS' && receipt?.action !== 'SAVE') {
      throw developerError('DEVELOPER_SAVE_BLOCKED', receipt?.status || 'UNKNOWN');
    }
    effects = await call('settings.effect_metrics', {});
    developerEditorMetrics.save_count += 1;
    developerEditorMetrics.dirty[scope] = false;
    refreshDeveloperEditor(scope, state.settings, true);
    setDeveloperStatus(scope, 'SAVED', '本地校验与持久化均已完成。');
    return receipt;
  };

  const formatDeveloper = (scope) => {
    const value = parseDeveloperInput(scope);
    const input = q(`#${developerScopeIds[scope].input}`);
    input.value = JSON.stringify(value, null, 2) + '\n';
    updateDeveloperVisuals(scope);
    setDeveloperStatus(scope, 'DIRTY', '已格式化，未保存');
  };

  const toggleDeveloperDiff = (scope) => {
    const ids = developerScopeIds[scope];
    const panel = q(`#${ids.diff}`);
    const button = q(`#${ids.diffToggle}`);
    const open = panel.hidden;
    panel.hidden = !open;
    button.setAttribute('aria-expanded', String(open));
    button.textContent = open ? '隐藏差异' : '查看差异';
    developerEditorMetrics.diff_open[scope] = open;
    if (open) renderDeveloperDiff(scope);
  };

  Object.keys(developerScopeIds).forEach((scope) => {
    const ids = developerScopeIds[scope];
    const input = q(`#${ids.input}`);
    input.addEventListener('input', () => {
      developerEditorMetrics.dirty[scope] = true;
      syncSaveState();
      input.dataset.dirty = 'true';
      updateDeveloperVisuals(scope);
      setDeveloperStatus(scope, 'DIRTY', '代码已修改，尚未保存。');
    });
    input.addEventListener('scroll', () => updateDeveloperLineNumbers(scope));
    input.addEventListener('keydown', (event) => {
      if (event.key === 'Tab') {
        event.preventDefault();
        const start = input.selectionStart;
        input.setRangeText('  ', start, input.selectionEnd, 'end');
        input.dispatchEvent(new Event('input', { bubbles: true }));
        return;
      }
      if (event.ctrlKey && event.key.toLowerCase() === 's') {
        event.preventDefault();
        void save().catch((error) => showToast(developerStatusCopy(error)));
      }
    });
    q(`#${ids.cancel}`).addEventListener('click', () => refreshDeveloperEditor(scope, state?.settings, true));
    q(`#${ids.format}`).addEventListener('click', () => {
      try { formatDeveloper(scope); } catch (error) { showToast(developerStatusCopy(error)); }
    });
    q(`#${ids.diffToggle}`).addEventListener('click', () => toggleDeveloperDiff(scope));
    q(`#${ids.save}`).addEventListener('click', () => {
      void save().catch((error) => showToast(developerStatusCopy(error)));
    });
  });
  window.addEventListener('desktop:settings-mode-changed', (event) => {
    const scope = event.detail?.scope;
    if (event.detail?.mode === 'developer' && developerScopeIds[scope]) {
      refreshDeveloperEditor(scope, state?.settings, false);
    }
  });
  window.addEventListener('desktop:settings-mode-scope-changed', (event) => {
    const scope = event.detail?.scope;
    if (event.detail?.mode === 'developer' && developerScopeIds[scope]) {
      refreshDeveloperEditor(scope, state?.settings, false);
    }
  });

  const syncDraftApiConnectionControls = () => {
    const protocol = q('#settings-api-protocol');
    const endpoint = q('#settings-api-base-url');
    if (!protocol || !endpoint) return;
    endpoint.disabled = protocol.value === 'AUTO';
    if (endpoint.disabled) endpoint.value = '';
    const label = q('#settings-api-base-url-label');
    if (label) label.hidden = endpoint.disabled;
  };

  const syncDraftModelCapability = () => {
    const hint = q('#settings-model-capability-hint');
    if (!hint) return 'CHAT';
    const provider = q('#settings-provider')?.value || '';
    const modelName = q('#settings-model-name')?.value || '';
    const capability = inferApiModelCapability(provider, modelName);
    const copy = hint.querySelector('span:last-child');
    const dot = hint.querySelector('.status-dot');
    const descriptions = {
      CHAT: modelName ? '对话模型 · 可用于生成、分析与校核节点。' : '填写模型 ID 后显示可用的流程节点。',
      EMBEDDING: '嵌入模型 · 仅用于 向量化 节点。',
      RERANKER: '重排模型 · 用于 整理分析材料 的重排，不用于向量嵌入。',
      VISION_OCR: '视觉 / OCR 模型 · 仅用于文档摄取节点。'
    };
    if (copy) copy.textContent = descriptions[capability];
    if (dot) dot.className = `status-dot ${modelName ? 'green' : 'yellow'}`;
    const thinking = q('#settings-thinking-enabled');
    if (thinking) {
      const compatible = capability === 'CHAT';
      thinking.disabled = !compatible;
      thinking.setAttribute('aria-disabled', String(!compatible));
      if (!compatible) setSwitch('settings-thinking-enabled', false);
    }
    hint.dataset.modelCapability = capability;
    syncDraftReasoning();
    return capability;
  };

  const draftModelProfile = () => {
    syncDraftModelCapability();
    const advanced = ['advanced', 'developer'].includes(q('.desktop-settings-shell')?.dataset.settingsMode || 'normal');
    const modelName = control('settings-model-name').value.trim();
    // A saved record keeps its own tier, plan and preference while its model stays; a new model starts from
    // "follow the model". Without a model the connection is saved first and the model read from its catalog.
    const previous = state?.settings?.model_services.find(service=>service.config_id===replacingConfigId);
    const sameModel = Boolean(previous && modelName && previous.model_name === modelName);
    const profile = {
      model_name: modelName,
      api_protocol: control('settings-api-protocol').value,
      api_base_url: control('settings-api-base-url').value.trim().replace(/\/+$/, ''),
      tier: !modelName ? '' : advanced ? (control('settings-model-tier').value.trim() || 'default') : sameModel ? (previous.tier || 'default') : 'default',
      thinking_mode: sameModel ? (previous.thinking_mode || '') : '',
      plan: sameModel ? (previous.plan || 'STANDARD') : 'STANDARD'
    };
    if (modelName) {
      const {set, remove} = readReasoningEditor(q('#settings-model-plan [data-reasoning-editor]'), sameModel ? previous : {});
      Object.assign(profile, set);
      for (const key of remove) profile[key] = undefined;
    }
    return profile;
  };

  // Fields a profile marks as undefined are taken off the saved record.
  const dropUndefined = (service) => {
    for (const key of Object.keys(service)) if (service[key] === undefined) delete service[key];
    return service;
  };

  const validateDraftModelProfile = (profile, provider) => {
    const advanced = ['advanced', 'developer'].includes(q('.desktop-settings-shell')?.dataset.settingsMode || 'normal');
    if (!profile.model_name && !advanced) return apiConnectionState(provider, profile.api_protocol, profile.api_base_url).valid || showToast('陌生厂商或中转站需要选择兼容格式并填写 API 地址。');
    if (!profile.model_name) {
      showToast('请输入接口模型目录中的精确模型 ID。');
      return false;
    }
    if (advanced && (!profile.model_name || !profile.tier)) {
      showToast('请填写模型名称；未指定档位时使用模型默认。');
      return false;
    }
    if (!profile.tier || (profile.thinking_mode && !profile.model_name)) {
      showToast('模型名称与档位需要同时填写；深度思考可按需开启。');
      return false;
    }
    if (!apiModelPattern.test(profile.model_name)) {
      showToast('模型 ID 只能使用字母、数字、点、下划线、斜杠、冒号或连字符。');
      return false;
    }
    const invalidDescriptor = ['tier', 'thinking_mode']
      .map((field) => profile[field])
      .find((value) => value && !modelSegmentPattern.test(value));
    if (invalidDescriptor) {
      showToast('档位和思考模式只能使用字母、数字、点、下划线或连字符。');
      return false;
    }
    const connection = apiConnectionState(provider, profile.api_protocol, profile.api_base_url);
    if (!connection.valid) {
      const messages = {
        API_PROTOCOL_INVALID: '请选择受支持的接口格式。',
        API_PROVIDER_PROTOCOL_REQUIRED: '陌生厂商或中转站需要选择兼容格式并填写 API 地址。',
        API_BASE_URL_REQUIRED: '请输入该服务的 HTTPS API 地址。',
        API_BASE_URL_INVALID: 'API 地址必须是无凭据、查询参数和片段的公开 HTTPS 地址。',
        API_CONNECTION_INCOMPLETE: '官方自动接口不能同时填写自定义 API 地址。'
      };
      showToast(messages[connection.code] || 'API 接口配置不完整。');
      return false;
    }
    profile.api_protocol = connection.api_protocol;
    profile.api_base_url = connection.api_base_url;
    return true;
  };

  const clearProviderError = () => {
    const provider = q('#settings-provider');
    if (!provider) return;
    provider.classList.remove('is-invalid');
    provider.removeAttribute('aria-invalid');
  };

  const showProviderDuplicateError = () => {
    const provider = control('settings-provider');
    provider.classList.add('is-invalid');
    provider.setAttribute('aria-invalid', 'true');
    control('settings-draft-dot').className = 'status-dot red';
    control('settings-draft-status').textContent = '保存失败-该模型配置已存在';
    provider.focus();
    showToast('同一服务商下已经存在完全相同的模型配置。');
  };

  const resetApiDraft = async ({ close = true } = {}) => {
    for (const id of ['settings-provider', 'settings-api-key', 'settings-model-name', 'settings-model-tier', 'settings-api-base-url']) {
      control(id).value = '';
    }
    control('settings-api-protocol').value = 'AUTO';
    syncDraftApiConnectionControls();
    q('#settings-model-plan [data-reasoning-editor]')?.remove();
    resetCredentialDraftState();
    replacingCredentialRef = null;
    replacingConfigId = null;
    clearProviderError();
    syncDraftModelCapability();
    if (close) await Memorive.settingsView?.setApiDraftOpen?.(false);
  };

  const prepareCredentialDraft = async () => {
    credentialDraftGeneration += 1;
    await resetApiDraft({ close: false });
  };

  const cancelCredentialDraftOperation = async () => {
    credentialDraftGeneration += 1;
    await resetApiDraft();
    showToast('未保存的 API 草稿已取消。');
  };

  const bindCredential = async (operationGeneration = credentialDraftGeneration, options = {}) => {
    await bootstrap();
    if (operationGeneration !== credentialDraftGeneration) return null;
    const input = control('settings-api-key');
    const provider = control('settings-provider').value.trim();
    const credentialRefAtStart = replacingCredentialRef;
    const configIdAtStart = replacingConfigId;
    if (!provider || provider.length > 64) {
      showToast('请输入 1–64 个字符的服务商名称。');
      return null;
    }
    clearProviderError();
    const secretInput = input.value || '';
    const profile = draftModelProfile();
    if (!validateDraftModelProfile(profile, provider)) return null;
    const duplicate = state.settings.model_services.find(
      (service) => service.config_id !== configIdAtStart
        && providerIdentity(service.provider) === providerIdentity(provider)
        && modelIdentity(service) === modelIdentity(profile)
    );
    if (duplicate) {
      showProviderDuplicateError();
      return null;
    }
    const reusableReference = !credentialRefAtStart ? providerReference(provider) : null;
    const orphanReference = !credentialRefAtStart
      ? state.settings.credential_references.find((reference) => (
          providerIdentity(reference.provider) === providerIdentity(provider)
          && !state.settings.model_services.some(
            (service) => service.credential_ref === reference.credential_ref
          )
        ))
      : null;
    const credentialRefToWrite = credentialRefAtStart
      || reusableReference?.credential_ref
      || orphanReference?.credential_ref
      || null;
    const existing = credentialRefToWrite
      ? state.settings.credential_references.find((row) => row.credential_ref === credentialRefToWrite)
      : null;
    if (credentialRefToWrite && !existing) throw new Error('CREDENTIAL_REFERENCE_TO_REPLACE_NOT_FOUND');
    if (!secretInput && !existing) {
      showToast('首次添加该服务商时需要输入 API Key；后续模型可复用已保存凭据。');
      return null;
    }
    let createdReference = null;
    let replacedReference = null;
    let verifyAfterSave = false;
    input.value = '';
    if (credentialRefToWrite && secretInput) {
      const receipt = await call('settings.credential_replace', {
        credential_ref: existing.credential_ref,
        secret_input: secretInput,
        expected_revision: state.revision
      });
      replacedReference = receipt.credential_ref;
      // The draft edits that config further if this save fails, now under the reference the key moved to.
      if (credentialRefAtStart && replacingCredentialRef === credentialRefAtStart) replacingCredentialRef = replacedReference;
    } else if (!credentialRefToWrite) {
      const receipt = await call('settings.credential_create', {
        provider,
        logical_key: 'primary',
        secret_input: secretInput,
        expected_revision: state.revision
      });
      createdReference = receipt.credential_ref;
    }
    await refresh({ apply: false });
    const reference = state.settings.credential_references.find(
      (row) => row.credential_ref === (createdReference || replacedReference || credentialRefToWrite)
    );
    if (!reference) throw new Error('CREDENTIAL_REFERENCE_NOT_PERSISTED');

    const next = structuredClone(options.settingsDraft || state.settings);
    next.credential_references = structuredClone(state.settings.credential_references);
    movedCredentialRef(next.model_services, credentialRefToWrite, replacedReference);
    next.mode = settingsDraftMode();
    let service = configIdAtStart
      ? next.model_services.find((row) => row.config_id === configIdAtStart)
      : null;
    if (configIdAtStart && !service) throw new Error('MODEL_SERVICE_NOT_FOUND');
    if (!service) {
      const referenceSegment = reference.credential_ref.split('/').at(-2) || 'custom-v1-provider';
      let configId = `${referenceSegment}-primary`;
      const stem = referenceSegment.replace(/[^A-Za-z0-9._:-]+/g, '-');
      let suffix = 2;
      while (next.model_services.some((row) => row.config_id === configId)) configId = `${stem}-primary-${suffix++}`;
      service = {
        config_id: configId,
        provider,
        credential_ref: reference.credential_ref,
        plan: 'STANDARD',
        thinking: false,
        ...profile,
        connection_status: 'UNVERIFIED'
      };
      dropUndefined(service);
      next.model_services.push(service);
    } else {
      service.provider = provider;
      service.credential_ref = reference.credential_ref;
      dropUndefined(Object.assign(service, profile));
      // The embedding (02) and reranker (06) steps may only use a verified service, so saving this one as
      // unverified was refused and nothing on the page could be saved until it was verified. Such a service is
      // verified again right after the save instead (verifyAfterSave), which then sets its status.
      verifyAfterSave = next.workflow.nodes.some((node) => node.enabled && ['chunk_embedding', 'context_pack'].includes(node.node_id)
        && node.profile_ref === service.config_id) && service.connection_status === 'AVAILABLE';
      if (!verifyAfterSave) service.connection_status = 'UNVERIFIED';
    }
    if (isKimiService(service)) {
      applyKimiAutoDetection(service);
    } else {
      delete service.api_platform;
    }
    let saveReceipt;
    try {
      saveReceipt = await saveSettings(next, '已保存', options);
      if (saveReceipt?.status === 'BLOCKED' || saveReceipt?.schema_version === 'SettingsPreview-v1') {
        throw new Error('MODEL_CONFIGURATION_SAVE_BLOCKED');
      }
      effects = await call('settings.effect_metrics', {});
      if (options.refreshAfter === false) await refresh({ apply:false });
    } catch (error) {
      if (createdReference && state) {
        try {
          await call('settings.credential_delete', {
            credential_ref: createdReference,
            expected_revision: state.revision
          });
          await refresh();
        } catch (_) { /* preserve the original failure */ }
      }
      throw error;
    }
    if (operationGeneration === credentialDraftGeneration) await resetApiDraft();
    if (verifyAfterSave) {
      await runApiValidation(service.config_id, q(`[data-validate-api="${service.config_id}"]`) || create('button'));
    }
    return options.returnReceipt ? saveReceipt : service;
  };

  const countryFlagElement = (countryCode) => {
    const normalized = String(countryCode || '').trim().toUpperCase();
    if (!/^[A-Z]{2}$/.test(normalized)) return null;
    const namespace = ['http:', '//www.w3.org/2000/svg'].join('');
    const span = create('span', 'desktop-settings-country-flag');
    span.dataset.countryCode = normalized;
    span.setAttribute('role', 'img');
    span.setAttribute('aria-label', `${normalized} 国旗`);
    const svg = document.createElementNS(namespace, 'svg');
    svg.setAttribute('viewBox', '0 0 30 20');
    svg.setAttribute('aria-hidden', 'true');
    const shape = (tag, attributes) => {
      const node = document.createElementNS(namespace, tag);
      Object.entries(attributes).forEach(([name, value]) => node.setAttribute(name, String(value)));
      svg.appendChild(node);
      return node;
    };
    const banded = (colours, vertical = false) => colours.forEach((colour, index) => {
      const size = (vertical ? 30 : 20) / colours.length;
      shape('rect', vertical
        ? { x: index * size, y: 0, width: size + 0.1, height: 20, fill: colour }
        : { x: 0, y: index * size, width: 30, height: size + 0.1, fill: colour });
    });
    if (normalized === 'JP') {
      shape('rect', { width: 30, height: 20, fill: '#FFFFFF' });
      shape('circle', { cx: 15, cy: 10, r: 5.8, fill: '#BC002D' });
    } else if (normalized === 'CN') {
      shape('rect', { width: 30, height: 20, fill: '#DE2910' });
      shape('polygon', { points: '5,3 6.1,6.2 9.5,6.2 6.8,8.2 7.8,11.4 5,9.4 2.2,11.4 3.2,8.2 .5,6.2 3.9,6.2', fill: '#FFDE00' });
    } else if (normalized === 'US') {
      banded(['#B22234','#FFFFFF','#B22234','#FFFFFF','#B22234','#FFFFFF','#B22234','#FFFFFF','#B22234','#FFFFFF','#B22234','#FFFFFF','#B22234']);
      shape('rect', { x: 0, y: 0, width: 13, height: 10.8, fill: '#3C3B6E' });
      for (let row = 0; row < 4; row += 1) for (let column = 0; column < 5; column += 1) {
        shape('circle', { cx: 1.4 + column * 2.4, cy: 1.4 + row * 2.5, r: .45, fill: '#FFFFFF' });
      }
    } else if (normalized === 'SG') {
      banded(['#EF3340', '#FFFFFF']);
      shape('circle', { cx: 6.4, cy: 5.4, r: 3.5, fill: '#FFFFFF' });
      shape('circle', { cx: 7.8, cy: 5.4, r: 3.1, fill: '#EF3340' });
      shape('circle', { cx: 10.8, cy: 3.4, r: .55, fill: '#FFFFFF' });
      shape('circle', { cx: 11.8, cy: 5.4, r: .55, fill: '#FFFFFF' });
      shape('circle', { cx: 10.8, cy: 7.4, r: .55, fill: '#FFFFFF' });
    } else if (normalized === 'HK') {
      shape('rect', { width: 30, height: 20, fill: '#DE2910' });
      for (let index = 0; index < 5; index += 1) {
        const petal = shape('ellipse', { cx: 15, cy: 6.6, rx: 1.35, ry: 3.7, fill: '#FFFFFF' });
        petal.setAttribute('transform', `rotate(${index * 72} 15 10)`);
      }
    } else if (normalized === 'TW') {
      shape('rect', { width: 30, height: 20, fill: '#FE0000' });
      shape('rect', { width: 15, height: 10, fill: '#000095' });
      shape('circle', { cx: 7.5, cy: 5, r: 2.3, fill: '#FFFFFF' });
    } else if (normalized === 'KR') {
      shape('rect', { width: 30, height: 20, fill: '#FFFFFF' });
      shape('path', { d: 'M15 5a5 5 0 0 1 0 10 2.5 2.5 0 0 1 0-5 2.5 2.5 0 0 0 0-5z', fill: '#CD2E3A' });
      shape('path', { d: 'M15 15a5 5 0 0 1 0-10 2.5 2.5 0 0 1 0 5 2.5 2.5 0 0 0 0 5z', fill: '#0047A0' });
    } else if (normalized === 'DE') {
      banded(['#000000', '#DD0000', '#FFCE00']);
    } else if (normalized === 'FR') {
      banded(['#0055A4', '#FFFFFF', '#EF4135'], true);
    } else if (normalized === 'GB') {
      shape('rect', { width: 30, height: 20, fill: '#012169' });
      shape('path', { d: 'M0 0l30 20M30 0L0 20', stroke: '#FFFFFF', 'stroke-width': 4 });
      shape('path', { d: 'M0 0l30 20M30 0L0 20', stroke: '#C8102E', 'stroke-width': 1.8 });
      shape('path', { d: 'M15 0v20M0 10h30', stroke: '#FFFFFF', 'stroke-width': 6 });
      shape('path', { d: 'M15 0v20M0 10h30', stroke: '#C8102E', 'stroke-width': 3.2 });
    } else {
      banded(['#3E6FA4', '#FFFFFF', '#D04A4A']);
    }
    span.appendChild(svg);
    return span;
  };

  const networkTest = async () => {
    await bootstrap();
    q('#settings-network-dot').className = 'status-dot yellow';
    q('#settings-network-status').textContent = '正在检查';
    q('#settings-network-copy').textContent = '正在核对本地地址与当前 HTTPS 出口…';
    const receipt = await nativeAction('test_network_connection', {
      proxy_mode: q('#settings-proxy-mode').value.toUpperCase(),
      proxy_address: q('#settings-proxy-address').value.trim(),
      timeout_seconds: Number.parseInt(q('#settings-request-timeout').value, 10)
    });
    const passed = receipt.status === 'PASS';
    q('#settings-network-dot').className = passed ? 'status-dot green' : 'status-dot red';
    q('#settings-network-status').textContent = passed ? '网络检查通过' : '网络检查失败';
    q('#settings-local-ip').textContent = receipt.local_ip || '未识别';
    q('#settings-egress-ip').textContent = receipt.egress_ip || '未取得';
    renderNetworkLocation(receipt);
    // The service gives a code (settings_page.py _network_failure_code); the page says it in words.
    const reason = {
      NETWORK_TIMEOUT: 'network.failed.timeout', NETWORK_UNREACHABLE: 'network.failed.unreachable',
      NETWORK_PROXY_ADDRESS_INVALID: 'network.failed.proxy', NETWORK_PROXY_MODE_INVALID: 'network.failed.proxy',
      NETWORK_TIMEOUT_INVALID: 'network.failed.timeout-setting'
    }[receipt.reason_code] || 'network.failed.other';
    const reasonText = uiText(reason, COPY_SETTINGS[reason][0]);
    q('#settings-network-copy').textContent = passed
      ? `已通过 ${receipt.proxy_mode} 路径取得出口；耗时 ${receipt.elapsed_ms} ms`
      : reasonText;
    showToast(passed
      ? `网络检查完成：本地 IP ${receipt.local_ip || '未识别'}；出口 IP ${receipt.egress_ip}。`
      : uiText('network.failed.toast', '网络检查失败：{reason}', { reason: reasonText }));
    return receipt;
  };

  const renderNetworkLocation = (receipt = {}) => {
    const egressLocation = q('#settings-egress-location');
    const locationParts = [receipt.country_code, receipt.colo].filter(Boolean);
    const flag = countryFlagElement(receipt.country_code);
    egressLocation.replaceChildren(document.createTextNode(locationParts.join(' · ') || '—'));
    if (flag) egressLocation.append(document.createTextNode(' · '), flag);
    return {
      country_code: String(receipt.country_code || '').toUpperCase(),
      colo: receipt.colo || null,
      flag_present: Boolean(flag),
      svg_present: Boolean(flag?.querySelector('svg'))
    };
  };

  const previewAppearance = () => {
    if (!state?.settings) return;
    Memorive.app?.applyPreferences?.({
      ...state.settings.preferences,
      language: q('#settings-language')?.value || state.settings.preferences.language,
      font_scale_percent: Number.parseInt(q('#settings-font-size')?.textContent || '100', 10),
      show_full_tooltips: switchValue('settings-full-tooltips')
    });
    applySettingsLocale();
    if (localModelsState) renderLocalModels(localModelsState);
    companion().rerender();
    if (refinementState) {
      const empty = q('#settings-refinement-model option[value=""]');
      if (empty) empty.textContent = uiText('refinement.model.none', '未配置模型');
      q('#settings-refinement-status').textContent = refinementModelStatus(refinementState)[1];
    }
    renderAssistantAppearance(switchValue('settings-assistant-enabled-appearance'));
  };

  const testWindowsNotification = async () => {
    await bootstrap();
    const button = q('#settings-notification-test');
    button.disabled = true;
    button.textContent = '发送中…';
    try {
      const saved = await save();
      if (saved?.status === 'BLOCKED') return saved;
      const receipt = await nativeAction('test_windows_notification', {
        kind: q('#settings-notification-test-kind').value
      });
      const messages = {
        DELIVERED: 'Windows 测试通知已发送。',
        BLOCKED_DISABLED: '测试通知被当前类别开关拦截；请开启对应通知后重试。',
        BLOCKED_QUIET: '当前处于勿扰时段',
        BLOCKED_UNAVAILABLE: 'Windows 通知展示器当前不可用。'
      };
      q('#settings-notification-test-copy').textContent = messages[receipt.status]
        || `通知测试结果：${receipt.status}`;
      showToast(q('#settings-notification-test-copy').textContent);
      return receipt;
    } finally {
      button.disabled = false;
      button.textContent = '发送测试通知';
    }
  };

  const checkCredential = async (credentialRef) => {
    const receipt = await call('settings.credential_status', { credential_ref: credentialRef });
    const button = qa('[data-credential-status]').find((candidate) => candidate.dataset.credentialStatus === credentialRef);
    if (button) {
      button.textContent = receipt.status === 'STORED_UNVERIFIED' ? '再次检查' : '检查本地引用';
      const statusCard = button.closest('.desktop-settings-status-card');
      const heading = statusCard?.querySelector('strong');
      if (heading) heading.textContent = receipt.status === 'STORED_UNVERIFIED' ? '本地引用存在' : '本地引用缺失';
      statusCard?.classList.remove('yellow', 'red');
      statusCard?.classList.add('neutral');
    }
    showToast(receipt.status === 'STORED_UNVERIFIED'
      ? 'Windows 凭据引用存在；未读取凭据值，也未发送外部请求。'
      : `本地凭据状态：${receipt.status}`);
    return receipt;
  };

  const deleteModelService = async (configId) => {
    await bootstrap();
    const receipt = await call('settings.model_service_remove', {
      config_id: configId,
      expected_revision: state.revision
    });
    await refresh();
    showToast(receipt.credential_deleted
      ? '已删除这条配置和它的 Key。'
      : '已删除这个模型。');
    return receipt;
  };

  const replaceCredential = (configId) => {
    const service = state?.settings?.model_services?.find((row) => row.config_id === configId);
    const provider = control('settings-provider');
    if (service) {
      credentialDraftGeneration += 1;
      resetCredentialDraftState();
      replacingCredentialRef = service.credential_ref;
      replacingConfigId = service.config_id;
      clearProviderError();
      provider.value = service.provider;
      provider.dispatchEvent(new Event('input', { bubbles: true }));
      control('settings-model-name').value = service.model_name || '';
      control('settings-model-tier').value = service.tier || '';
      control('settings-api-protocol').value = service.api_protocol || 'AUTO';
      control('settings-api-base-url').value = service.api_base_url || '';
      syncDraftApiConnectionControls();
      q('#settings-model-plan [data-reasoning-editor]')?.remove();
      syncDraftModelCapability();
    }
    void Memorive.settingsView?.setApiDraftOpen?.(true);
    control('settings-api-key').focus();
    showToast('要换 Key 再填；不换就直接保存。');
  };

  const requireSavedValidationTarget = () => {
    if (!q('#settings-save')?.disabled) {
      showToast('请先保存当前修改，再验证已持久化的模型配置。');
      return false;
    }
    return true;
  };

  const apiValidationReasonCopy = Object.freeze({
    API_VERIFICATION_NOT_ASSESSED: '验证未完成，尚未取得接口结果。',
    API_VERIFICATION_INTERNAL_ERROR: '本地验证发生异常，尚不能判断 Key 是否有效。请查看诊断记录。',
    API_VERIFICATION_TEST_POLICY_BLOCKED: '当前运行副本带有测试限制，请使用完整应用版本后验证。',
    API_REASONING_EFFORT_UNSUPPORTED: '该接口不支持所选推理档位，请选择可用档位。',
    API_VERIFICATION_TARGET_CHANGED: '配置已变更，请重新验证。',
    API_VERIFICATION_WORKER_LOST: '验证已中断，请重新验证。',
    API_MODEL_NOT_LISTED: '当前实时模型目录中没有这个模型 ID，请核对是否已改名或下架。',
    API_PROVIDER_UNSUPPORTED: '该服务尚未选择兼容接口格式和 API 地址。',
    API_ENDPOINT_INVALID: 'API 地址无效；请使用公开 HTTPS 地址。',
    API_MODEL_NOT_CONFIGURED: '还没有选模型：先读取模型，再从列表里选一个。',
    API_MODEL_NOT_AVAILABLE: '这个接口目前不提供这个模型。',
    KIMI_PLATFORM_REQUIRED: '没能认出 Kimi 的区域，请在接口格式里选你买的那个区域。',
    API_CREDENTIAL_UNAVAILABLE: '无法读取已保存的 Windows 凭据引用。',
    API_AUTHENTICATION_REJECTED: '接口拒绝了当前凭据，请检查 API Key 和认证方式。',
    API_RATE_LIMITED: '接口暂时限流，请稍后重试。',
    API_NETWORK_OR_RESPONSE_FAILURE: '接口连接失败。',
    API_TLS_CERTIFICATE_FAILED: '接口证书验证失败。',
    API_TLS_CONNECTION_FAILED: '接口加密连接失败。',
    API_DNS_FAILED: '接口域名解析失败。',
    API_CONNECTION_TIMEOUT: '接口连接超时。',
    API_CONNECTION_REFUSED: '接口或代理拒绝连接。',
    API_SYSTEM_PROXY_UNAVAILABLE: '系统代理不可用。',
    API_SYSTEM_PROXY_RESOLUTION_FAILED: '系统代理解析失败。',
    API_CATALOG_REQUEST_FAILED: '模型目录请求失败。',
    API_CATALOG_RESPONSE_INVALID: '接口未返回受支持的模型目录格式。',
    API_CATALOG_PAGINATION_LIMIT: '模型目录太长，读到一半停下了。'
  });

  const receiptCatalogModels = (receipt) => {
    if (!Array.isArray(receipt?.available_models)) return [];
    return receipt.available_models.filter(
      (modelId, index, values) => apiModelPattern.test(modelId) && values.indexOf(modelId) === index
    ).slice(0, 50);
  };

  const renderApiValidationReceipt = (configId, receipt) => {
    const validationCard = q(`[data-api-validation="${CSS.escape(configId)}"]`);
    if (!validationCard) return;
    const heading = validationCard.querySelector('strong');
    const copy = validationCard.querySelector('span');
    const action = validationCard.querySelector('button');
    // A reply about a model the record no longer has (it was changed meanwhile) is left out.
    const savedModel = state?.settings?.model_services?.find((row) => row.config_id === configId)?.model_name;
    if (receipt?.requested_model && savedModel && receipt.requested_model !== savedModel) return;
    if (!heading || !copy || !action) return;
    const models = receiptCatalogModels(receipt);
    const suggested = models.includes(receipt?.suggested_model) ? receipt.suggested_model : null;
    delete action.dataset.useCatalogModel;
    delete action.dataset.apiConfigId;
    action.dataset.validateApi = configId;
    action.textContent = receipt.status === 'AVAILABLE' ? '重新验证' : '再次验证';
    if (receipt.status === 'NOT_RUN') {
      validationCard.classList.remove('red','neutral');
      validationCard.classList.add('yellow');
      heading.textContent = '验证未完成';
      copy.textContent = apiValidationReasonCopy[receipt.reason] || '验证结果尚未确认，请重新查看验证状态。';
      return;
    }
    if (receipt.status === 'AVAILABLE') {
      validationCard.classList.remove('red', 'yellow');
      validationCard.classList.add('neutral');
      heading.textContent = '验证通过';
      copy.textContent = `实时目录已确认模型 ID：${receipt.returned_model || receipt.requested_model || '—'}`;
      return;
    }
    validationCard.classList.remove('neutral', 'yellow');
    validationCard.classList.add('red');
    heading.textContent = receipt.reason === 'API_MODEL_NOT_LISTED' ? '模型 ID 不可用' : '验证失败';
    const reason = receipt.reason === 'API_MODEL_NOT_LISTED' && receipt.catalog_reachable
      ? '连接成功，但这个目录里没有这个模型；可以读取模型重新选。'
      : apiValidationReasonCopy[receipt.reason] || receipt.reason || '未知错误';
    const listed = models.length ? ` 实时目录：${models.slice(0, 6).join('、')}${models.length > 6 ? '…' : ''}` : '';
    copy.textContent = `${reason}${listed}`;
    copy.title = models.join('\n');
    if (suggested) {
      delete action.dataset.validateApi;
      action.dataset.useCatalogModel = suggested;
      action.dataset.apiConfigId = configId;
      action.textContent = `改用 ${suggested}`;
    }
  };

  // Reading the catalog needs only the saved connection; it sends no generation request and verifies nothing.
  const listApiModels = async (configId, button) => {
    await bootstrap();
    const box = q(`[data-api-catalog="${CSS.escape(configId)}"]`);
    if (!box) return null;
    const oldCopy = button.textContent;
    button.disabled = true;
    button.textContent = '读取中…';
    try {
      const receipt = await call('settings.list_api_models', {config_id: configId});
      renderApiCatalog(box, configId, receipt);
      return receipt;
    } finally {
      button.disabled = false;
      button.textContent = oldCopy;
    }
  };

  const renderApiCatalog = (box, configId, receipt) => {
    box.replaceChildren();
    box.hidden = false;
    const models = (receipt.available_models || []).filter((id, index, all) => apiModelPattern.test(id) && all.indexOf(id) === index);
    if (receipt.status !== 'AVAILABLE' || !models.length) {
      box.append(create('small', '', receipt.status === 'AVAILABLE' ? '目录里没有列出模型；可以在高级模式里手填模型 ID。'
        : apiValidationReasonCopy[receipt.reason] || receipt.reason || '模型目录请求失败。'));
      return;
    }
    const current = state?.settings?.model_services?.find((row) => row.config_id === configId)?.model_name || '';
    const search = create('input', 'field');
    search.type = 'search';
    search.placeholder = `搜索 ${models.length} 个模型`;
    search.setAttribute('aria-label', '搜索模型');
    const list = create('div', 'desktop-settings-api-catalog-list');
    list.setAttribute('role', 'listbox');
    const draw = () => {
      const needle = search.value.trim().toLowerCase();
      list.replaceChildren(...models.filter((id) => !needle || id.toLowerCase().includes(needle)).map((id) => {
        const item = create('button', 'desktop-settings-api-catalog-item mono', id);
        item.type = 'button';
        item.setAttribute('role', 'option');
        item.setAttribute('aria-selected', String(id === current));
        item.dataset.useCatalogModel = id;
        item.dataset.apiConfigId = configId;
        return item;
      }));
    };
    search.addEventListener('input', draw);
    draw();
    box.append(search, list);
    search.focus();
  };

  const dropApiTemplate = async (configId, button) => {
    await bootstrap();
    const next = structuredClone(state.settings);
    const service = next.model_services.find((row) => row.config_id === configId);
    if (!service) throw new Error('MODEL_SERVICE_NOT_FOUND');
    button.disabled = true;
    try {
      delete service.api_request_template;
      service.connection_status = 'UNVERIFIED';
      next.mode = settingsDraftMode();
      return await saveSettings(next, '已改用内置配置；请再次验证。');
    } finally {
      button.disabled = false;
    }
  };

  const applyCatalogModel = async (configId, modelId, button) => {
    await bootstrap();
    if (!apiModelPattern.test(modelId)) throw new Error('API_CATALOG_MODEL_INVALID');
    const next = structuredClone(state.settings);
    const service = next.model_services.find((row) => row.config_id === configId);
    if (!service) throw new Error('MODEL_SERVICE_NOT_FOUND');
    const oldCopy = button.textContent;
    button.disabled = true;
    button.textContent = '保存中…';
    try {
      if (!service.model_name) {
        service.api_reasoning = {mode: 'default'};
        service.thinking = false;
        service.thinking_mode = '';
      }
      service.model_name = modelId;
      service.tier ||= 'default';
      service.connection_status = 'UNVERIFIED';
      next.mode = settingsDraftMode();
      const receipt = await saveSettings(
        next,
        `模型 ID 已更新为“${modelId}”；请再次验证确认。`
      );
      if (receipt?.status !== 'PASS' && receipt?.action !== 'SAVE') return receipt;
      return receipt;
    } finally {
      button.disabled = false;
      button.textContent = oldCopy;
    }
  };

  // Use the verification button of the selected service, including its normal validation and busy state.
  const connectionControl = ref => {
    if (!ref) return null;
    const key = CSS.escape(ref);
    const service = q('[data-validate-api="' + key + '"], [data-validate-cli="' + key + '"]');
    if (service) return service;
    const local = localModelsState?.recognized_models?.find(model => model.profile_ref === ref);
    return local ? q('[data-local-model-verify="' + CSS.escape(local.endpoint_id) + '"]') : null;
  };

  const runApiValidation = async (configId, button) => {
    await bootstrap();
    if (!requireSavedValidationTarget()) return null;
    if (apiValidationInFlight) return null;
    apiValidationInFlight = true;
    const oldCopy = button.textContent;
    button.disabled = true;
    button.textContent = '验证中…';
    button.setAttribute('aria-busy', 'true');
    try {
      let job = await call('settings.api_verification_status', {config_id:configId});
      if (job.state !== 'RUNNING') {
        const params = {config_id:configId,idempotency_key:crypto.randomUUID()};
        try { job = await call('settings.start_api_verification', params); }
        catch (error) {
          // Uncertain IPC delivery is not permission to repeat provider metadata requests.
          job = await call('settings.api_verification_status', {idempotency_key:params.idempotency_key});
          if (job.state === 'IDLE') throw error;
        }
      }
      await refresh();
      const progress = (lost=false) => {
        const card = q(`[data-api-validation="${CSS.escape(configId)}"]`);
        if (!card) return;
        card.classList.remove('red','neutral');
        card.classList.add('yellow');
        card.querySelector('strong').textContent = '正在验证';
        card.querySelector('span').textContent = lost ? '暂时无法读取验证进度，正在重新连接。' : '正在读取模型目录…';
        card.querySelector('button').disabled = true;
      };
      if (job.state === 'RUNNING') progress();
      while (job.state === 'RUNNING') {
        await new Promise(resolve=>setTimeout(resolve,1500));
        try {
          job = await call('settings.api_verification_status', {job_id:job.job_id});
          if (job.state === 'RUNNING') progress();
        } catch (_) { progress(true); }
      }
      const receipt = job.receipt || {status:'NOT_RUN',reason:job.reason || 'API_VERIFICATION_NOT_ASSESSED'};
      await refresh();
      renderApiValidationReceipt(configId, receipt);
      const modelId = receipt.returned_model || receipt.requested_model || '';
      const suggested = receiptCatalogModels(receipt).includes(receipt.suggested_model)
        ? receipt.suggested_model : null;
      showToast(receipt.status === 'AVAILABLE'
        ? `已在当前实时模型目录中确认${modelId ? `“${modelId}”` : '该模型'}可用。`
        : suggested
          ? `当前填写的是版本/档位描述；可直接改用实时目录 ID“${suggested}”。`
          : `API 验证未通过：${apiValidationReasonCopy[receipt.reason] || receipt.reason || '未知错误'}`);
      return receipt;
    } catch (error) {
      try { await refresh(); } catch (_) { /* Do not replace missing state with a success. */ }
      renderApiValidationReceipt(configId,{status:'NOT_RUN',reason:'API_VERIFICATION_NOT_ASSESSED'});
      showToast('API 验证结果尚未确认，请重新查看验证状态。');
      return {status:'NOT_RUN',reason:'API_VERIFICATION_NOT_ASSESSED'};
    } finally {
      apiValidationInFlight = false;
      button.disabled = false;
      button.textContent = oldCopy;
      button.removeAttribute('aria-busy');
      for (const action of document.querySelectorAll('[data-validate-api]')) action.disabled = false;
    }
  };

  const runCliValidation = async (configId, profileRef, button) => {
    await bootstrap();
    if (cliValidationInFlight) {
      const pending = {
        status: 'NOT_RUN',
        reason: 'CLI_VALIDATION_IN_PROGRESS',
        persistent_mutation: false
      };
      renderCliValidationReceipt(profileRef, pending);
      showToast(cliValidationMessage(pending));
      return pending;
    }
    cliValidationInFlight = true;
    const oldCopy = button.textContent;
    for (const target of document.querySelectorAll('[data-validate-cli]')) target.disabled = true;
    button.textContent = '正在保存…';
    button.setAttribute('aria-busy', 'true');
    try {
      const saveReceipt = hasPendingSettingsDraft()
        ? await save()
        : {status:'PASS', action:'NO_CHANGES'};
      if (saveReceipt?.status !== 'PASS') {
        renderCliValidationReceipt(profileRef, {
          status: 'NOT_RUN',
          reason: saveReceipt?.error_code || 'CLI_SETTINGS_INVALID'
        });
        showToast(cliSaveMessage(saveReceipt));
        return saveReceipt;
      }
      const liveButton = q(`[data-validate-cli="${CSS.escape(profileRef)}"]`);
      if (liveButton) {
        liveButton.disabled = true;
        liveButton.textContent = '验证中…';
        liveButton.setAttribute('aria-busy', 'true');
      }
      renderCliValidationReceipt(profileRef, {status:'RUNNING', display_message:'CLI 验证正在等待结果。'});
      // Reattach to an existing worker, including after an interrupted UI connection.
      let job = await call('settings.cli_verification_status', {profile_ref:profileRef});
      if (job.state !== 'RUNNING') {
        const params={config_id:configId,profile_ref:profileRef,idempotency_key:crypto.randomUUID()};
        try { job=await call('settings.start_cli_verification',params); }
        catch (error) {
          // Resolve this exact request; an old success from the same profile is not this attempt.
          job=await call('settings.cli_verification_status',{idempotency_key:params.idempotency_key});
          if(job.state==='IDLE')throw error;
        }
      }
      await refresh();
      const progressCopy = value => ({STARTING:'正在启动 CLI…',STOPPING:'正在停止验证…',RECONNECTING:'CLI 正在重新连接…',RECEIVING:'正在接收模型回复…'}[value.stage]
        || (value.slow_response ? '尚未收到完整回复，仍在等待；可停止验证。' : '等待模型回复…'));
      const showProgress=value=>renderCliValidationReceipt(profileRef,{status:'RUNNING',job_id:value.job_id,cancel_requested:value.cancel_requested,display_message:progressCopy(value)});
      if(job.state==='RUNNING')showProgress(job);
      while (job.state==='RUNNING') {
        await new Promise(resolve=>setTimeout(resolve,1500));
        try {
          job=await call('settings.cli_verification_status',{job_id:job.job_id});
          if(job.state==='RUNNING')showProgress(job);
        } catch (_) {
          renderCliValidationReceipt(profileRef,{status:'RUNNING',job_id:job.job_id,display_message:'暂时无法读取验证进度；正在重新连接，没有重发模型请求。'});
        }
      }
      const receipt=job.receipt||{status:'NOT_RUN',reason:job.reason||'CLI_VERIFICATION_NOT_ASSESSED'};
      await refresh();
      renderCliValidationReceipt(profileRef, receipt);
      showToast(receipt.status === 'AVAILABLE'
        ? 'CLI 模型最小验证通过。'
        : receipt.status === 'INVALID'
          ? `CLI 模型验证失败：${cliValidationMessage(receipt)}`
          : cliValidationMessage(receipt));
      return receipt;
    } catch (error) {
      renderCliValidationReceipt(profileRef,{status:'NOT_RUN',display_message:'没有拿到验证结果，请检查 CLI 或连接。'});
      showToast('CLI 验证未完成，请查看验证状态。');
      return {status:'NOT_RUN',reason:'CLI_VERIFICATION_NOT_ASSESSED'};
    } finally {
      cliValidationInFlight = false;
      for (const target of document.querySelectorAll('[data-validate-cli]')) {
        target.disabled = false;
        target.textContent = target.dataset.validateCli === profileRef
          ? (target.closest('[data-cli-profile-ref]')?.querySelector('.desktop-settings-cli-model-validation.neutral') ? '再次验证' : oldCopy)
          : (target.closest('[data-cli-profile-ref]')?.querySelector('.desktop-settings-cli-model-validation.neutral') ? '再次验证' : '保存并验证');
        target.removeAttribute('aria-busy');
      }
    }
  };

  let workflowExamInFlight = false;
  let workflowExamJob = null;
  const examTerminal = job => ['COMPLETE','ERROR','CANCELLED','INTERRUPTED'].includes(job.state);
  const watchWorkflowExam = async (job, step) => {
    workflowExamJob = job;
    let connectionLost = false;
    const stop = q('#settings-exam-stop');
    stop.onclick = async () => {
      stop.disabled = true;
      try { workflowExamJob = await call('settings.cancel_workflow_exam', {job_id:job.job_id}); }
      catch (_) {
        showToast('停止请求未送达 · 可重试');
        stop.disabled = false;
      }
    };
    while (true) {
      const terminal = examTerminal(workflowExamJob);
      Memorive.examPanel?.progress(terminal ? (workflowExamJob.state === 'COMPLETE' ? 'COMPLETE' : 'ERROR') : 'RUNNING', {job:workflowExamJob,step,connectionLost});
      stop.hidden = terminal;
      stop.disabled = !!workflowExamJob.cancel_requested;
      if (terminal) return workflowExamJob.receipt || {status:'NOT_RUN',reason:workflowExamJob.reason || workflowExamJob.state};
      await new Promise(resolve => setTimeout(resolve,1500));
      try {
        workflowExamJob = await call('settings.workflow_exam_status', {job_id:job.job_id});
        connectionLost = false;
      }
      catch (_) { connectionLost = true; }
    }
  };
  const runWorkflowNodeTest = async (step, button) => {
    if (workflowExamInFlight) return null;
    await bootstrap();
    if (!requireSavedValidationTarget()) return null;
    const nodeId = nodeByStep.get(step);
    if (!nodeId) throw new Error('WORKFLOW_NODE_NOT_FOUND');
    if (step === 'embedding' && !state.settings.workflow.nodes.find(row => row.node_id === nodeId)?.enabled) return null;
    const selectedExamTier = q('#settings-exam-tier')?.value || 'FULL';
    workflowExamInFlight = true;
    Memorive.examPanel?.progress('PLANNING', {label:q('#settings-node-title')?.textContent || nodeId, nodeId,step});
    if (q('#settings-exam-tier')) q('#settings-exam-tier').disabled = true;
    const oldCopy = button.textContent;
    let examStarted = false;
    button.disabled = true;
    button.textContent = '生成计划…';
    button.setAttribute('aria-busy', 'true');
    try {
      const plan = await call('settings.test_workflow_node', {
        node_id: nodeId,
        exam_tier: selectedExamTier,
        force_exam: true,
        plan_only: true
      });
      if (plan.status !== 'READY') {
        Memorive.examPanel?.progress('ERROR');
        showToast(plan.reason === 'WORKFLOW_NODE_EXAM_SCORE_NOT_AVAILABLE' ? '这一步没有可用的考试题。' : `当前映射没有可执行考试：${plan.reason || 'NOT_AVAILABLE'}`);
        return plan;
      }
      let authorization = null;
      if (!(await Memorive.examPanel.confirmRun(plan))) return null;
      if (plan.authorization_required || plan.authorization_schema_version) {
        authorization = {schema_version:plan.authorization_schema_version, authorized:true,
          plan_sha256:plan.plan_sha256, cost_cap_cny:plan.budget_cap_cny,
          acknowledged_subscription_no_per_call_price:plan.profile_kind === 'CLI'};
        if (plan.mode === 'LIVE_Quality_CARD_DISTILLER_REFERENCE_REGRESSION') {
          delete authorization.acknowledged_subscription_no_per_call_price;
          authorization.acknowledged_non_reusable_ratio_exception = true;
        }
      }
      examStarted = true;
      button.textContent = '考试中…';
      Memorive.examPanel?.progress('RUNNING');
      const params = { node_id: nodeId, exam_tier: selectedExamTier, force_exam: true,
        idempotency_key:crypto.randomUUID(), expected_plan_sha256:plan.plan_sha256 };
      if (authorization) params.authorization = authorization;
      let job;
      try { job = await call('settings.start_workflow_exam', params); }
      catch (error) {
        // An uncertain start response is not permission to issue another exam.
        job = await call('settings.workflow_exam_status', {node_id:nodeId});
        if (!job.job_id || job.plan_sha256 !== plan.plan_sha256) throw error;
      }
      const receipt = await watchWorkflowExam(job, step);
      Memorive.examPanel?.progress(receipt.status === 'NOT_RUN' && !receipt.execution_completed ? 'ERROR' : 'COMPLETE');
      if (receipt.persistent_mutation) await refresh();
      if (!receipt.saved_mapping_changed && !receipt.tier_result_is_provisional && receipt.status !== 'NOT_RUN' && Number.isInteger(receipt.score)
          && q('button.desktop-settings-node[aria-current="true"]')?.dataset.step === step) q('#settings-node-test-score').textContent = String(receipt.score);
      const tierCopy = q('#settings-tier-result');
      const panelCopy = (text) => (Memorive.app?.translate?.(text) || text)
        .replace('{score}', String(receipt.diagnostic_score)).replace('{count}', String(receipt.cohort_panel_count));
      if (tierCopy && q('button.desktop-settings-node[aria-current="true"]')?.dataset.step === step) tierCopy.textContent = receipt.exam_tier
        ? `${receipt.exam_tier.label} · 实际覆盖 ${Math.round(receipt.exam_tier.actual_fraction * 1000) / 10}%` +
          (receipt.assessment_status==='COHORT_PENDING' ? ' · '+panelCopy('本组 {score} 分 · 已完成 {count}/3 组') : receipt.status === 'NOT_RUN' ? ' · 未取得有效评分' :
            receipt.tier_result_is_provisional ? ` · 子集成绩 ${receipt.score ?? '—'}` : '') +
          (Number.isFinite(receipt.repair_adjusted_exam_score) ? ` · 含修复扣分 ${receipt.repair_adjusted_exam_score}` : '')
        : receipt.reason === 'FROZEN_MODEL_EXAM_SCORE_REUSED'
          ? '已复用成绩' : '—';
      showToast(receipt.assessment_status==='COHORT_PENDING' ? panelCopy('本组已完成：{score} 分，完整成绩待其余组完成') : receipt.status === 'NOT_RUN'
        ? `未取得有效评分：${receipt.reason || 'NOT_ASSESSED'}`
        : receipt.tier_result_is_provisional && Number.isInteger(receipt.score)
        ? `子集成绩：${receipt.score}`
        : receipt.status === 'PASS'
        ? `测试完成：${receipt.score}`
        : receipt.status === 'FAIL'
          ? `测试未通过：${receipt.score}`
          : `未取得有效评分：${receipt.reason || 'NOT_ASSESSED'}`);
      return receipt;
    } catch (error) {
      Memorive.examPanel?.progress('ERROR');
      throw error;
    } finally {
      workflowExamInFlight = false;
      if (!examStarted) Memorive.examPanel?.progress('IDLE');
      button.disabled = false;
      button.textContent = oldCopy;
      button.removeAttribute('aria-busy');
      if (q('#settings-exam-tier')) q('#settings-exam-tier').disabled = false;
    }
  };

  const addCliModel = (configId) => {
    const card = q(`[data-cli-config-id="${CSS.escape(configId)}"]`);
    const displayInput = card?.querySelector('[data-cli-add-display]');
    const modelInput = card?.querySelector('[data-cli-add-model]');
    const thinkingInput = card?.querySelector('[data-cli-add-thinking]');
    const used = new Set(qa('[data-cli-profile-ref]').map((row) => row.dataset.cliProfileRef));
    const service = (cliDraftServices || state.settings.cli_services).find((row) => row.config_id === configId);
    let model;
    try { model = pendingCliModel(card, service, used); }
    catch (error) {
      showToast(error.message);
      return;
    }
    if (!model) {
      showToast('请填写模型名称和模型标识。');
      return;
    }
    card.querySelector('[data-cli-empty]')?.remove();
    card.querySelector('[data-cli-models]').append(createCliModelRow(service, model));
    displayInput.value = '';
    modelInput.value = '';
    if (thinkingInput) thinkingInput.value = '';
    const addSummary = card.querySelector('.desktop-settings-cli-add-summary');
    if (addSummary) {
      addSummary.setAttribute('aria-expanded', 'false');
      addSummary.nextElementSibling?.setAttribute('aria-hidden', 'true');
    }
    setCliDraftDirty(true);
    showToast(`${model.display_name} 已加入草稿`);
  };

  const removeCliModel = (profileRef) => {
    const inUse = qa('button.desktop-settings-node[data-step]')
      .some((node) => node.dataset.profileRef === profileRef);
    if (inUse) {
      showToast('该模型正在被流程节点引用；请先调整流程映射。');
      return;
    }
    const row = qa('[data-cli-profile-ref]').find((candidate) => candidate.dataset.cliProfileRef === profileRef);
    if (!row) return;
    const models = row.closest('[data-cli-models]');
    row.remove();
    if (!models.querySelector('[data-cli-profile-ref]')) {
      const empty = create('div', 'desktop-settings-status-card neutral');
      empty.dataset.cliEmpty = '';
      empty.append(create('strong', '', '尚未添加模型'), create('span', '', '展开后可为此 CLI 添加多个模型。'));
      models.append(empty);
    }
    setCliDraftDirty(true);
  };

  const revert = async () => {
    Memorive.settingsReset.cancel();
    await bootstrap();
    const receipt = await call('settings.revert', {});
    state = await call('settings.get_state', {});
    // Stay in the mode on screen: the mode is no part of the draft that is given up.
    settingsModeDraft = null;
    applySettings(state);
    Object.keys(developerScopeIds).forEach(scope=>refreshDeveloperEditor(scope,state.settings,true));
    for(const part of [...saveParticipants.values()])if(part.isDirty())await part.discard();
    generalDraftDirty=false;
    cliDraftDirty=false;
    syncSaveState();
    showToast('已恢复已保存设置');
    return receipt;
  };

  const importSettings = async () => {
    await bootstrap();
    const selected = await nativeAction('import_redacted_settings_file');
    if (selected.status !== 'SELECTED') return selected;
    const receipt = await call('settings.import_redacted', {
      payload: selected.payload,
      expected_revision: state.revision,
      confirmed_risk_ids: [...confirmedRiskIds].sort()
    });
    await refresh();
    showToast('配置已导入，凭据请在本机配置。');
    return receipt;
  };

  const installCliDraft = (services) => {
    renderCliServices({cli_services:services});
    setCliDraftDirty(true);
  };
  const cliTemplateAction = async (action,configId) => {
    await bootstrap();
    const draft=collectCliServices();
    if(action==='delete') {
      installCliDraft(draft.filter(s=>s.config_id!==configId));
      showToast('已从草稿移除；保存时检查模型引用。');
      return;
    }
    // Copy/export use the current draft through the same validated portable contract.
    const result=await call('settings.cli_template_prepare',{action,config_id:configId||null,...(['copy','export'].includes(action)?{payload:draft.find(s=>s.config_id===configId)}:{})});
    if(action==='export') {
      const receipt=await nativeAction('export_cli_template_file',draft.find(s=>s.config_id===configId));
      if(receipt.status==='EXPORTED')showToast('已导出当前模板；本机路径、凭据与验证记录不包含在内。');
    } else {
      installCliDraft([...draft,result.service]);
      showToast('已加入草稿；填写命令与模型后保存。');
    }
  };
  q('#settings-cli-import-file')?.addEventListener('change',async event=>{
    const file=event.target.files?.[0];
    event.target.value='';
    if(!file)return;
    try{
      if(file.size>262144)throw new Error('模板文件过大。');
      const result=await call('settings.cli_template_prepare',{action:'import',payload:JSON.parse(await file.text())});
      cliImportPreview=result.service;
      const panel=q('#settings-cli-import-preview');
      panel.querySelector('[data-cli-import-copy]').textContent=`${result.preview.name} · ${result.preview.model_count} 个模型 · ${result.preview.input} → ${result.preview.output} · 本机路径待填写，验证待测`;
      panel.hidden=false;
    }catch(error){showToast(error.message);}
  });

  const stopOriginal = (event) => {
    event.preventDefault();
    event.stopImmediatePropagation();
  };

  document.addEventListener('click', (event) => {
    const target = event.target.closest('button');
    if (!target || !root.contains(target)) return;
    // What failed and why, each in the page's language, joined by that language's colon.
    const fail = (prefix) => (error) => showToast([prefix, error.message].map((text) => Memorive.app?.translate?.(text) || text)
      .join(Memorive.i18n.marks().colon));

    if(target.id==='settings-cli-add'||target.dataset.cliTemplateAction){
      stopOriginal(event);
      void cliTemplateAction(target.dataset.cliTemplateAction||'new',target.dataset.cliConfigId).catch(fail('模板操作失败'));
    } else if(target.id==='settings-cli-import'){
      stopOriginal(event);
      q('#settings-cli-import-file').click();
    } else if(target.id==='settings-cli-import-cancel'){
      stopOriginal(event);
      cliImportPreview=null;
      q('#settings-cli-import-preview').hidden=true;
    } else if(target.id==='settings-cli-import-accept'){
      stopOriginal(event);
      if(cliImportPreview){
        installCliDraft([...collectCliServices(),cliImportPreview]);
        cliImportPreview=null;
      }
      q('#settings-cli-import-preview').hidden=true;
    } else if (target.id === 'settings-save') {
      stopOriginal(event);
      void save().catch(fail('设置保存失败'));
    } else if (target.id === 'settings-revert') {
      stopOriginal(event);
      void revert().catch(fail('恢复失败'));
    } else if (target.id === 'settings-reset') {
      stopOriginal(event);
      void Memorive.settingsReset.arm().catch(fail('恢复默认失败'));
    } else if (target.id === 'settings-validate-draft') {
      stopOriginal(event);
      const operationGeneration = ++credentialDraftGeneration;
      setCredentialDraftPending(true);
      void save()
        .then((result) => {
          if (operationGeneration === credentialDraftGeneration && !result) {
            settleCredentialDraftInput();
          }
        })
        .catch((error) => {
          if (operationGeneration === credentialDraftGeneration) showCredentialFailure(error);
        })
        .finally(() => {
          if (operationGeneration === credentialDraftGeneration && !q('#settings-api-draft')?.hidden) {
            setCredentialDraftPending(false);
          }
        });
    } else if (target.id === 'settings-add-api') {
      void prepareCredentialDraft().catch(fail('API 草稿打开失败'));
    } else if (target.id === 'settings-cancel-api') {
      stopOriginal(event);
      void cancelCredentialDraftOperation().catch(fail('API 草稿关闭失败'));
    } else if (target.id === 'settings-api-readiness-check') {
      stopOriginal(event);
      void checkApiCallReadiness().catch(fail('调用准备检查失败'));
    } else if (target.dataset.validateApi) {
      stopOriginal(event);
      void runApiValidation(target.dataset.validateApi, target).catch(fail('验证失败'));
    } else if (target.id === 'settings-api-code-preview') {
      stopOriginal(event);
      void previewDeveloperRequest().catch(fail('预览失败'));
    } else if (target.dataset.listApiModels) {
      stopOriginal(event);
      void listApiModels(target.dataset.listApiModels, target).catch(fail('读取模型失败'));
    } else if (target.dataset.dropApiTemplate) {
      stopOriginal(event);
      void dropApiTemplate(target.dataset.dropApiTemplate, target).catch(fail('改用内置配置失败'));
    } else if (target.dataset.previewApiRequest !== undefined) {
      stopOriginal(event);
      void previewApiRequest(target).catch(fail('预览失败'));
    } else if (target.dataset.useCatalogModel) {
      stopOriginal(event);
      void applyCatalogModel(
        target.dataset.apiConfigId,
        target.dataset.useCatalogModel,
        target
      ).catch(fail('模型 ID 更新失败'));
    } else if (target.dataset.validateCli) {
      stopOriginal(event);
      void runCliValidation(target.dataset.cliConfigId, target.dataset.validateCli, target).catch(fail('验证失败'));
    } else if (target.dataset.cliEnabled) {
      stopOriginal(event);
      target.setAttribute('aria-checked', String(target.getAttribute('aria-checked') !== 'true'));
      setCliDraftDirty(true);
    } else if (target.dataset.addCliModel) {
      stopOriginal(event);
      addCliModel(target.dataset.addCliModel);
    } else if (target.dataset.removeCliModel) {
      stopOriginal(event);
      removeCliModel(target.dataset.removeCliModel);
    } else if (target.id === 'settings-node-test') {
      stopOriginal(event);
      void runWorkflowNodeTest(target.dataset.step, target).catch(fail('节点模型测试失败'));
    } else if (target.id === 'settings-local-model-refresh') {
      stopOriginal(event);
      void discoverLocalModels().catch(fail('本地模型检测失败'));
    } else if (target.id === 'settings-local-model-add') {
      stopOriginal(event);
      void saveLocalModelEndpoint().catch(fail('本地模型端点保存失败'));
    } else if (target.dataset.localModelVerify) {
      stopOriginal(event);
      void verifyLocalModel(target.dataset.localModelVerify).catch(fail('本地模型验证失败'));
    } else if (target.dataset.localModelRemove) {
      stopOriginal(event);
      void removeLocalModel(target.dataset.localModelRemove).catch(fail('本地模型端点移除失败'));
    } else if (target.id === 'settings-browser-companion-setup') {
      stopOriginal(event);
      void companion().prepare().catch(fail('网页录入插件准备失败'));
    } else if (target.id === 'settings-network-test') {
      stopOriginal(event);
      void networkTest().catch(fail('网络检查失败'));
    } else if (target.dataset.credentialStatus) {
      stopOriginal(event);
      void checkCredential(target.dataset.credentialStatus).catch(fail('凭据状态检查失败'));
    } else if (target.dataset.deleteModelService) {
      stopOriginal(event);
      void deleteModelService(target.dataset.deleteModelService).catch(fail('模型删除失败'));
    } else if (target.dataset.replaceCredential) {
      stopOriginal(event);
      replaceCredential(target.dataset.replaceCredential);
    } else if (target.id === 'settings-notification-test') {
      stopOriginal(event);
      void testWindowsNotification().catch(fail('Windows 通知测试失败'));
    } else if (target.id === 'settings-clear-confirm') {
      stopOriginal(event);
      q('#settings-cache-confirm').hidden = true;
      void nativeAction('clear_temporary_cache').then((receipt) => {
        showToast(`已清理 ${receipt.removed_stage_directories} 项临时缓存`);
      }).catch(fail('临时缓存清理失败'));
    } else if (target.id === 'settings-open-log') {
      stopOriginal(event);
      void nativeAction('open_settings_log_directory').catch(fail('日志目录打开失败'));
    } else if (target.id === 'settings-export-support') {
      stopOriginal(event);
      void nativeAction('export_support_bundle_file').then((receipt) => {
        if (receipt.status === 'EXPORTED') showToast('诊断文件已导出');
      }).catch(fail('诊断包导出失败'));
    } else if (target.id === 'settings-export-settings') {
      stopOriginal(event);
      void nativeAction('export_redacted_settings_file').then((receipt) => {
        if (receipt.status === 'EXPORTED') showToast('配置已导出');
      }).catch(fail('配置导出失败'));
    } else if (target.id === 'settings-import-settings') {
      stopOriginal(event);
      void importSettings().catch(fail('配置导入失败'));
    } else if (target.id === 'settings-reset-layout') {
      stopOriginal(event);
      void nativeAction('reset_panel_layout').then(() => {
        q('.desktop-settings-workarea')?.style.removeProperty('--desktop-settings-primary-size');
        Memorive.frames.settings.resetSizes();
        Memorive.settingsView?.resetPaneLayout();
        showToast('面板布局已恢复设计默认值。');
      }).catch(fail('布局恢复失败'));
    } else if (target.id === 'settings-assistant-show') {
      stopOriginal(event);
      void runAssistantAction('SHOW_DESKTOP_ASSISTANT', uiText('assistant.action.shown', '桌面助手已显示。')).catch(fail('桌面助手显示失败'));
    } else if (target.id === 'settings-assistant-hide') {
      stopOriginal(event);
      void runAssistantAction('HIDE_DESKTOP_ASSISTANT', uiText('assistant.action.hidden', '桌面助手已隐藏。')).catch(fail('桌面助手隐藏失败'));
    } else if (target.id === 'settings-confirm-retry' && !target.disabled) {
      const selected = q('button.desktop-settings-node[aria-current="true"]');
      const nodeId = selected ? nodeByStep.get(selected.dataset.step) : null;
      const retry = Number.parseInt(q('#settings-retries').value, 10);
      if (nodeId && Number.isInteger(retry)) {
        confirmedRiskIds.add(`${retry <= 1 ? 'RETRY_LOW' : 'RETRY_HIGH'}:${nodeId}:${retry}`);
      }
    }
  }, true);

  root.addEventListener('change', (event) => {
    if (event.target.matches('#settings-api-code-ref')) { insertDeveloperRef(); return; }
    markDirty();
    if (event.target.closest('[data-panel="cli"]')) setCliDraftDirty(true);
    if (event.target.matches('#settings-language')) previewAppearance();
    if (event.target.matches('#settings-api-protocol')) syncDraftApiConnectionControls();
    if (event.target.matches('#settings-model-name, #settings-provider, #settings-api-protocol, #settings-api-base-url')) syncDraftModelCapability();
  });
  root.addEventListener('input', (event) => {
    if (event.target.matches('#settings-provider')) clearProviderError();
    if (event.target.matches('#settings-model-name, #settings-provider, #settings-api-protocol, #settings-api-base-url')) syncDraftModelCapability();
    if (event.target.matches('input')) markDirty();
    if (event.target.closest('[data-panel="cli"]')) {
      setCliDraftDirty(true);
      const modelCard = event.target.closest('[data-cli-profile-ref]');
      if (modelCard) {
        const heading = modelCard.querySelector('.desktop-settings-cli-model-heading');
        const displayName = modelCard.querySelector('[data-cli-model-display]')?.value.trim();
        const modelName = modelCard.querySelector('[data-cli-model-name]')?.value.trim();
        if (heading?.querySelector('strong')) heading.querySelector('strong').textContent = displayName || modelName || '未命名模型';
        if (heading?.querySelector('small')) heading.querySelector('small').textContent = modelName || '尚未填写模型标识';
      }
    }
  });
  root.addEventListener('click', (event) => {
    const modeButton = event.target.closest('#settings-mode button[data-mode]');
    const modeScope = q('.desktop-settings-shell')?.dataset.modeScope;
    // The mode only chooses what the page shows, so switching it is no change to save. Within api, cli and workflow
    // the mode in use is saved with the next real change.
    if (modeButton && !modeButton.hidden && !modeButton.disabled
      && ['api', 'cli', 'workflow'].includes(modeScope)) {
      settingsModeDraft = persistedSettingsMode(modeButton.dataset.mode);
    }
    if(event.target.closest('#settings-mode, #memo-weights-page, #memo-settings-page, #memo-agent-access-page, .memo-rs-pane')){
      syncSaveState();
      return;
    }
    if (event.target.closest('[role="switch"], [data-font-step], #settings-confirm-retry, #settings-confirm-model')) {
      window.setTimeout(markDirty, 0);
      if (event.target.closest('#settings-full-tooltips, [data-font-step]')) {
        window.setTimeout(previewAppearance, 0);
      }
      const appearanceSwitch = event.target.closest('#settings-assistant-enabled-appearance');
      const behaviorSwitch = event.target.closest('#settings-assistant-enabled');
      if (appearanceSwitch || behaviorSwitch) {
        window.setTimeout(() => {
          const enabled = (appearanceSwitch || behaviorSwitch).getAttribute('aria-checked') === 'true';
          renderAssistantAppearance(enabled);
        }, 0);
      }
    }
  });

  const closeHelpCards = (except = null) => {
    for (const trigger of document.querySelectorAll('.desktop-settings-help-trigger')) {
      if (trigger === except) continue;
      trigger.dataset.open = 'false';
      trigger.setAttribute('aria-expanded', 'false');
    }
  };
  // Locale-dependent help is created after bootstrap. Delegation includes those
  // controls without rebinding handlers every time settings are refreshed.
  document.addEventListener('click', (event) => {
    const trigger = event.target.closest('.desktop-settings-help-trigger');
    if (trigger) {
      event.preventDefault();
      event.stopPropagation();
      const open = trigger.dataset.open !== 'true';
      closeHelpCards(trigger);
      trigger.dataset.open = String(open);
      trigger.setAttribute('aria-expanded', String(open));
      if (!open) trigger.blur();
      return;
    }
    if (!event.target.closest('.desktop-settings-help-wrap')) closeHelpCards();
  });
  document.addEventListener('keydown', (event) => {
    const trigger = event.target.closest('.desktop-settings-help-trigger');
    if (trigger && ['Enter', ' '].includes(event.key)) {
      event.preventDefault();
      trigger.click();
      return;
    }
    if (event.key !== 'Escape') return;
    closeHelpCards();
    if (document.activeElement?.classList?.contains('desktop-settings-help-trigger')) {
      document.activeElement.blur();
    }
  });

  window.addEventListener('desktop:settings-mode-changed',()=>companion().rerender());
  window.addEventListener('desktop:browser-companion-updated', (event) => {
    if (event.detail && typeof event.detail === 'object') {
      companion().render(event.detail);
    }
  });

  Memorive.settingsBridge = Object.freeze({
    renderCodeEditor: (elements) => {
      renderDeveloperSyntax(null,elements);
      updateDeveloperLineNumbers(null,elements);
    },
    codeDiff: developerDiff,
    enablePanelMemory,
    connectionControl,
    notify: showToast,
    nativeAction,
    methods: SETTINGS_METHODS,
    call,
    bootstrap,
    refresh,
    collectSettings,
    collectCliServices,
    save,
    registerSaveParticipant,
    markDirty,
    syncSaveState,
    getEditState: () => ({
      ready: Boolean(state && contract && capabilityState && effects),
      dirty: Boolean(generalDraftDirty || cliDraftDirty || extraDirty() ||
        Memorive.settingsView?.getEditState?.().dirty ||
        Object.values(developerEditorMetrics.dirty).some(Boolean) ||
        (q('#settings-api-draft') && !q('#settings-api-draft').hidden)),
      saving: Boolean(aggregateSaveInFlight || settingsSaveInFlight || cliSaveInFlight ||
        Memorive.localUser?.getState?.().decoding)
    }),
    saveCliServices,
    renderCliValidationReceipt,
    bindCredential,
    diagnostics: networkTest,
    networkTest,
    renderNetworkLocation,
    developerDocument,
    validateDeveloperDocument,
    saveDeveloper,
    refreshDeveloperEditors,
    revert,
    armScopedReset: (...args) => Memorive.settingsReset.arm(...args),
    cancelScopedReset: (...args) => Memorive.settingsReset.cancel(...args),
    revision: () => state?.revision ?? null,
    inspect: () => ({
      method_count: SETTINGS_METHODS.length,
      native_transport: nativeReady(),
      bootstrapped: Boolean(state && contract && capabilityState && effects),
      revision: state?.revision ?? null,
      last_receipt: lastReceipt,
      last_mutation_receipt: lastMutationReceipt,
      external_network_calls: effects?.external_network_calls ?? 0,
      provider_calls: effects?.provider_calls ?? 0,
      credential_value_reads: effects?.credential_value_reads ?? 0,
      developer_editor: {
        ...developerEditorMetrics,
        dirty: { ...developerEditorMetrics.dirty },
        schemas: { ...developerSchemas }
      },
      sample_data_used_for_settings: false
    })
  });

  const resumeWorkflowExam = async () => {
    if (workflowExamInFlight) return;
    const job = await call('settings.workflow_exam_status', {});
    if (!job.job_id || examTerminal(job) || workflowExamInFlight) return;
    workflowExamInFlight = true;
    const step = [...nodeByStep.entries()].find(([,node]) => node === job.node_id)?.[0];
    try {
      await watchWorkflowExam(job,step);
      await refresh();
    }
    finally { workflowExamInFlight = false; }
  };
  const startSettings = async () => {
    await bootstrap();
    void refreshConsoleConnection();
  };
  const refreshConsoleConnection=async()=>{
    const status=q('#settings-console-status');
    if(!status)return;
    try{
      const value=await window.pywebview.api.get_console_connection();
      const connected=value.status==='CONNECTED';
      const lang=settingsLanguage();
      status.textContent=value.status==='PAUSED'?({'en-US':'Paused','ja-JP':'一時停止'}[lang]||'已暂停'):connected?({'en-US':'Connected','ja-JP':'接続済み'}[lang]||'已连接'):({'en-US':'Not connected','ja-JP':'未接続'}[lang]||'未连接');
      status.dataset.connectionStatus=value.status;
      const toggle=q('#settings-console-access');
      toggle.disabled=!value.can_toggle;
      toggle.setAttribute('aria-checked',String(value.access_enabled===true));
    }catch(_){
      status.textContent='连接状态暂不可用';
      status.dataset.connectionStatus='UNAVAILABLE';
    }
  };
  q('#settings-console-access')?.addEventListener('click',async event=>{
    event.preventDefault();
    event.stopPropagation();
    const button=event.currentTarget;
    button.disabled=true;
    try{
      await window.pywebview.api.set_console_connection({enabled:button.getAttribute('aria-checked')!=='true'});
    }
    catch(_){
      showToast(({'en-US':'Console connection could not be changed','ja-JP':'コンソール接続を変更できません'}[settingsLanguage()]||'无法更改控制台接入状态'));
    }
    finally{await refreshConsoleConnection();}
  });
  q('[data-category="privacy"]')?.addEventListener('click',refreshConsoleConnection);
  window.addEventListener('desktop:settings-locale-change',()=>void refreshConsoleConnection());
  // A first read that failed leaves nothing to show; entering settings again reads once more.
  const startFailed = (error) => showToast(/APPLICATION_SERVICE_NOT_LIVE|DESKTOP_SERVICE_NOT_CONNECTED/.test(String(error?.message))
    ? uiText('start.failed.service', '设置读取失败：本地服务未连接，请稍后再进入设置。')
    : uiText('start.failed', '设置读取失败，请稍后再进入设置。'));
  window.addEventListener('pywebviewready', () => {
    void startSettings().catch(startFailed);
  }, { once: true });
  window.addEventListener('desktop-integrated-route', (event) => {
    if (event.detail?.route === 'settings' && !bootstrapPromise && nativeReady()) void startSettings().catch(startFailed);
  });
  if (nativeReady()) void startSettings().catch(startFailed);
})();
