/* The document path in Settings and Current Task. Read the nodes of THIS diagram in order:
   settings shows a draft, a job shows its own projection (older jobs can lack the data step).
   Memorive.workflowPath owns the two SVG layers, direct links and accessible path summaries. */
(() => {
  'use strict';
  Memorive.i18n.define({
    'workflow.path': ['文献处理流程', 'Document workflow', '文献処理フロー'],
    'workflow.path.via': ['{from} 绕过 {skip}，进入 {to}', '{from} to {to}, skipping {skip}', '{from} から {skip} をスキップして {to} へ'],
    'workflow.path.omit': ['绕过 {steps}', 'Skip {steps}', '{steps} をスキップ'],
    'workflow.path.short': ['绕过 {n}', 'Skip {n}', '{n} を迂回'],
    'workflow.path.all': ['无绕过', 'No steps skipped', 'スキップなし'],
    'workflow.path.embedding': ['绕过向量化', 'Skip embedding', 'ベクトル化をスキップ'],
    'workflow.path.card-review': ['绕过准入前校核', 'Skip card review', 'カード確認をスキップ'],
    'workflow.path.judgment-review': ['绕过判断类核对', 'Skip analysis review', '分析確認をスキップ'],
    'workflow.source': ['论文原文', 'Paper text', '論文の原文'],
    'workflow.enhance': ['使用向量增强检索', 'Use vector search', 'ベクトル検索を使う'],
    'workflow.choose': ['请选择已验证的向量模型，或关闭向量化后继续。', 'Choose a verified embedding model or turn off vector search to continue.', '検証済みの埋め込みモデルを選ぶか、ベクトル化をオフにしてください。'],
    'workflow.unavailable': ['向量模型暂不可用。可关闭向量化后继续，或检查模型设置。', 'Embedding model unavailable. Turn off vector search to continue or check the model settings.', '埋め込みモデルを利用できません。ベクトル化をオフにするか、モデル設定を確認してください。'],
    'workflow.off': ['新任务将使用论文原文。已有向量会保留。', 'New tasks will use the paper text. Existing vectors are kept.', '新しいタスクでは論文の原文を使います。既存のベクトルは保持されます。'],
    'workflow.vectorContext': ['沿用 02 的向量模型整理分析材料', 'Select analysis material using the model from 02', '02 の埋め込みモデルで分析資料を選択'],
    'workflow.on': ['保存后对新任务生效。', 'Applies to new tasks after saving.', '保存後、新しいタスクに適用されます。'],
    'workflow.independent': ['研究问答仍会单独使用向量模型（{names}）。可在「检索与权重」中调整。', 'Research still uses a separate embedding model ({names}). Change this in research weights.', '研究では引き続き別の埋め込みモデルを使います（{names}）。研究の重み設定で変更できます。'],
    'workflow.checkScopes': ['未能读取研究设置，请在「检索与权重」中检查各项目的向量模型。', 'Could not read research settings. Check each project’s embedding model in research weights.', '研究設定を読み込めませんでした。研究の重み設定で各プロジェクトの埋め込みモデルを確認してください。'],
    'workflow.global': ['全局默认', 'Global default', '全体の既定値'],
    'workflow.text': ['文字检索', 'Text search', 'テキスト検索'],
    'workflow.dense': ['向量与文字检索', 'Vector and text search', 'ベクトル検索とテキスト検索'],
    'workflow.lexical': ['按文字检索，已有向量保留', 'Text search, existing vectors kept', 'テキスト検索、既存のベクトルは保持'],
    'workflow.follow': ['跟随论文处理的 02。关闭 02 时按文字检索，不补算旧论文。', 'Follows step 02. With 02 off, search uses text. Older papers are not reprocessed.', '論文処理の 02 に従います。オフの場合はテキスト検索を使います。過去の論文は再計算しません。'],
    'workflow.separate': ['独立于 02。保存后可能调用所选服务计算项目文字的向量。', 'Independent of 02. Saving may send project text to the selected service for embedding.', '02 とは独立しています。保存後、選択したサービスにプロジェクトのテキストを送信してベクトル化する場合があります。'],
    'workflow.IDLE': ['空闲', 'Idle', '待機中'],
    'workflow.RUNNING': ['计算中', 'Computing', '計算中'],
    'workflow.STOPPED': ['已停止', 'Stopped', '停止済み'],
    'workflow.ERROR': ['计算失败，可重试', 'Calculation failed. Retry available.', '計算に失敗しました。再試行できます。'],
    'workflow.UNAVAILABLE': ['向量模型暂不可用，按文字检索', 'Embedding model unavailable. Using text search.', '埋め込みモデルを利用できないため、テキスト検索を使います'],
    'workflow.coverage': ['{done} / {total} 段有向量', '{done} / {total} passages with vectors', '{done} / {total} 件の断片にベクトルあり'],
    'workflow.without': ['另有 {count} 段按文字检索', '{count} more searched by text', 'ほか {count} 件はテキスト検索'],
    'workflow.context': ['根据原文整理分析材料', 'Select analysis material from the paper text', '論文の原文から分析資料を選択'],
    'workflow.skipped': ['已跳过', 'Skipped', 'スキップ済み'],
    'workflow.skipSource': ['已跳过，使用论文原文。', 'Skipped. Using the paper text.', 'スキップ済み。論文の原文を使います。'],
    'workflow.disabled': ['已禁用，到达此步骤时将跳过。', 'Disabled. This step will be skipped when reached.', '無効です。このステップに到達するとスキップします。'],
    'workflow.sourceFailed': ['未能整理分析材料。请检查论文原文和准入卡片后重试。', 'Could not prepare the analysis material. Check the paper text and admitted card, then retry.', '分析資料を準備できませんでした。論文の原文と受け入れ済みのカードを確認して再試行してください。'],
    'workflow.runtime': ['服务或运行时管理，未提供具体容量', 'Managed by the service or runtime. Capacity not reported.', 'サービスまたは実行環境が管理しており、容量は未公開です。'],
    'workflow.saved': ['已保存的模型配置', 'Saved model settings', '保存済みのモデル設定'],
    'workflow.retryBlocked': ['未能重新执行，请刷新任务状态后重试。', 'Could not restart. Refresh the task and try again.', '再実行できませんでした。タスクの状態を更新して再試行してください。'],
    'workflow.sourceRetry': ['使用原文继续', 'Continue with paper text', '原文で続行'],
    'workflow.expected': ['预计取材 · {mode}', 'Expected source · {mode}', '予定の取得方法 · {mode}'],
    'workflow.actual': ['实际取材 · {mode}', 'Actual source · {mode}', '実際の取得方法 · {mode}'],
    'workflow.unknown': ['未记录', 'Not recorded', '記録なし'],
    'workflow.vector': ['向量检索', 'Vector search', 'ベクトル検索'],
    'workflow.fallback': ['索引读取失败，已改用原文', 'Index read failed. Used paper text.', '索引を読み込めず原文を使用'],
    'workflow.budget': ['预算 {budget} tokens，保留 {kept} 块，舍弃 {lost} 个证据块。', 'Budget {budget} tokens, {kept} blocks retained, {lost} evidence blocks omitted.', '予算 {budget} トークン、{kept} ブロックを保持、根拠 {lost} ブロックを除外。'],
    'workflow.truncated': ['材料已截断，保留约 {kept} / {total} tokens。请核对原文。', 'Material truncated to about {kept} / {total} tokens. Check the paper.', '資料を約 {kept} / {total} トークンに短縮しました。原文を確認してください。'],
    'workflow.selectToEnable': ['选择已验证的向量模型后，将为本任务开启向量化。', 'Choose a verified embedding model to enable vector search for this task.', '検証済みの埋め込みモデルを選ぶと、このタスクでベクトル化が有効になります。'],
    'workflow.inherit': ['沿用 02 · {model}', 'From 02 · {model}', '02 と共通 · {model}'],
  });
  const text = (key, values) => Memorive.i18n.text('workflow.' + key, values);
  const sides = new Map([['embedding', -1], ['card-review', 1], ['judgment-review', -1]]);
  function plan(steps) {
    const active = [], skipped = [], routes = [];
    let previous = null, omitted = [];
    for (const step of steps) {
      if (step.enabled) {
        const bypass = omitted.find(item => sides.has(item.key));
        if (previous && bypass) {
          routes.push({key:bypass.key, side:sides.get(bypass.key), from:previous, to:step, omitted});
        }
        active.push(step.number);
        previous = step;
        omitted = [];
      } else {
        skipped.push(step.number);
        omitted.push(step);
      }
    }
    return {active, skipped, routes};
  }

  function trace(route, stage, bounds, prefix, animate) {
    const {from, to, side, key} = route;
    const a = from.node.getBoundingClientRect(), b = to.node.getBoundingClientRect();
    const group = stage.querySelector('[data-bypass-route="' + key + '"]');
    const startX = a.left - bounds.left + a.width / 2, endX = b.left - bounds.left + b.width / 2;
    const startY = a.bottom - bounds.top + 1, endY = b.top - bounds.top - 2;
    const edge = (side > 0 ? Math.max(a.right, b.right) : Math.min(a.left, b.left)) - bounds.left;
    const free = side > 0 ? bounds.width - edge : edge;
    const label = group.querySelector('text');
    label.textContent = text('path.' + key);
    const viewport = stage.parentElement.getBoundingClientRect();
    const room = side > 0 ? viewport.right - bounds.left - edge : bounds.left + edge - viewport.left;
    if (room < label.getComputedTextLength() + 22) {
      label.textContent = text('path.short', {n:route.omitted.find(step => step.key === key).number});
    }
    const half = label.getComputedTextLength() / 2;
    const captionFits = room >= 2 * half + 20;
    // Include the selection outline and keep the caption centered over its own line.
    const offset = Math.min(38, free * .62);
    const lane = edge + side * (captionFits ? Math.min(room - half - 9, Math.max(offset, half + 10)) : offset);
    // Put each horizontal section in its actual gap, including when several steps are skipped.
    const first = route.omitted[0].node.getBoundingClientRect(), last = route.omitted.at(-1).node.getBoundingClientRect();
    const top = (a.bottom + first.top) / 2 - bounds.top;
    const bottom = (last.bottom + b.top) / 2 - bounds.top;
    const r = Math.min(10, (top - startY) * .75, (endY - bottom) * .75);
    const d = [
      'M', startX, startY, 'L', startX, top - r,
      'Q', startX, top, startX + side*r, top, 'L', lane - side*r, top,
      'Q', lane, top, lane, top + r, 'L', lane, bottom - r,
      'Q', lane, bottom, lane - side*r, bottom, 'L', endX + side*r, bottom,
      'Q', endX, bottom, endX, bottom + r, 'L', endX, endY
    ].join(' ');
    const [base, sweep] = group.querySelectorAll('path');
    base.setAttribute('d', d);
    sweep.setAttribute('d', d);
    label.setAttribute('y', String((top + bottom) / 2));
    label.style.visibility = captionFits ? '' : 'hidden';
    label.setAttribute('x', String(lane));
    group.style.setProperty('--desktop-' + prefix + '-path-length', String(Math.max(1, sweep.getTotalLength())));
    if (animate && !matchMedia('(prefers-reduced-motion: reduce)').matches) {
      void sweep.getBoundingClientRect();
      group.classList.add('is-activating');
    }
  }

  function bind(prefix, stage, list) {
    const layer = stage.querySelector('svg');
    const groups = [...layer.querySelectorAll('[data-bypass-route]')];
    const steps = () => [...list.querySelectorAll(':scope > li:not([hidden]) > button[data-step]')]
      .filter(node => node.dataset.step !== 'logic-review' && !node.classList.contains('paper-review-logic-node'))
      .map(node => ({node, key:node.dataset.step, enabled:node.dataset.enabled !== 'false',
        number:node.querySelector('.desktop-' + prefix + '-node-index').textContent.trim()}));
    const summary = () => {
      const {active, skipped} = plan(steps());
      return active.join(' → ') + ' · ' + (skipped.length ? text('path.omit', {steps:skipped.join(', ')}) : text('path.all'));
    };
    function draw(documentFlow, {animate = false} = {}) {
      const {routes} = plan(documentFlow ? steps() : []);
      const bounds = stage.getBoundingClientRect();
      const muted = new Set(routes.flatMap(route => [route.from, ...route.omitted].map(step => step.node.parentElement)));
      for (const li of list.children) li.classList.toggle('is-bypassed-link', muted.has(li));
      const name = step => step.number + ' ' + step.node.querySelector('strong').textContent;
      const aria = routes.map(route => text('path.via', {from:name(route.from), to:name(route.to), skip:route.omitted.map(name).join(', ')})).join(' · ');
      layer.setAttribute('aria-label', aria);
      layer.querySelector('title').textContent = aria;
      layer.classList.toggle('is-active', !!routes.length);
      layer.setAttribute('aria-hidden', String(!routes.length));
      layer.classList.toggle('is-compact', bounds.width < 600);
      if (bounds.width && bounds.height) layer.setAttribute('viewBox', [0, 0, bounds.width, bounds.height].join(' '));
      for (const group of groups) {
        const route = routes.find(item => item.key === group.dataset.bypassRoute);
        const fresh = !group.classList.contains('is-active');
        group.classList.toggle('is-active', !!route);
        group.setAttribute('aria-hidden', String(!route));
        if (!route) group.classList.remove('is-activating');
        else if (bounds.width && bounds.height) trace(route, stage, bounds, prefix, animate && fresh);
      }
    }
    return {draw, summary};
  }
  const inheritsEmbedding = node => node.configuration_source === 'INHERITED_NODE_PROFILE'
    && node.profile_source_node_id === '02_CHUNK_EMBEDDING';

  function canRetryFromSource(node) {
    if (node?.state !== 'FAILED' || node.retry_eligible !== true || node.recovery_request?.request_id) return false;
    if (node.node_id === '02_CHUNK_EMBEDDING') return node.enabled === true;
    return node.node_id === '06_CONTEXT_PACK' && inheritsEmbedding(node);
  }

  // Configuration describes the plan. Only a receipt describes the material actually used.
  function contextInfo(node, receipt) {
    const runtime = node.context_pack_runtime || receipt;
    const expected = node.configuration_source === 'SOURCE_CHUNKS' ? text('source')
      : inheritsEmbedding(node) ? text('inherit', {model:node.model || '—'}) : text('unknown');
    const kind = {SOURCE_CHUNKS:'source', VECTOR:'vector', HNSW_FALLBACK:'fallback'}[runtime?.retrieval];
    const actual = text(kind || 'unknown');
    const details = [text('actual', {mode:actual})];
    const number = value => Number.isFinite(value) ? value.toLocaleString() : '—';
    if (runtime) {
      details.push(text('budget', {budget:number(runtime.token_budget), kept:number(runtime.retained_block_count),
        lost:number(runtime.dropped_evidence_block_count)}));
      if (runtime.truncated) {
        details.push(text('truncated', {kept:number(runtime.retained_estimated_tokens), total:number(runtime.original_estimated_tokens)}));
        if (runtime.recovery_action) details.push(runtime.recovery_action);
      }
    }
    return {model:runtime || node.state === 'COMPLETED' ? actual : expected,
      config:text('expected', {mode:expected}), summary:details.join(' ')};
  }
  Memorive.workflowPath = Object.freeze({bind, plan, text, canRetryFromSource, contextInfo});
})();
