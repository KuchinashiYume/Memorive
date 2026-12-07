/* The document path in Settings and Current Task. Read the nodes of THIS diagram in order:
   settings shows a draft, a job shows its own projection (older jobs can lack the data step).
   Memorive.workflowPath owns the two SVG layers, direct links and accessible path summaries. */
(() => {
  'use strict';
  function text(key, values) {
    const id = 'workflow.' + key;
    return Memorive.i18n.text(id, values);
  }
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

  // The shell reapplies tooltip preferences after every render. Keep its source in sync
  // with the active diagram so an earlier language or a previous job cannot reappear.
  function setTitle(element, summary) {
    if (summary) element.title = element.dataset.desktopDynamicTitle = summary;
    else {
      delete element.dataset.desktopDynamicTitle;
      element.removeAttribute('title');
    }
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
      .map(node => ({node, key:node.dataset.step, enabled:node.dataset.enabled !== 'false' && node.dataset.planned !== 'false',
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
  // One badge for what became of a document task: the task outcome (documents/workflow/outcome.py) on the
  // task page, the inbox's processed list and the library's paper rows. showOutcome(badge, outcome) fills a
  // .badge with one keyed span per part (so it follows the interface language) and hides it when there is
  // nothing to say beyond the steps themselves (a full plan that ran as set).
  function outcomeParts(value) {
    const parts = [];
    let tone = '';
    if (!value) return {parts, tone};
    const key = 'workflow.outcome.';
    if (value.plan?.kind === 'base_card') {
      parts.push({key:key + (value.control_state === 'SUCCEEDED' ? 'baseCardDone' : 'baseCard')});
    }
    if (value.control_state === 'FAILED' && value.failure_stage === 'delivery') {
      parts.push({key:key + 'deliveryFailed'});
      tone = 'red';
    }
    if (value.entry_registration?.state === 'PENDING_RECOVERY') {
      parts.push({key:key + 'registrationPending'});
      tone = tone || 'yellow';
    }
    const missing = value.missing_products || [];
    if (missing.length) {
      parts.push(missing.length > 1 ? {key:key + 'filesMissing', values:{count:missing.length}}
        : {key:key + ({'core-analysis':'analysisMissing', 'core-card':'cardMissing'}[missing[0]] || 'filesMissing'),
          values:{count:1}});
      tone = tone || 'yellow';
    } else if (Object.values(value.products || {}).some(row => row?.availability === 'OFFLINE')) {
      parts.push({key:key + 'offline'});
      tone = tone || 'yellow';
    }
    const skipped = id => ['SKIPPED_BY_USER', 'SET_TO_SKIP'].includes(value.checks?.[id]?.outcome);
    if (skipped('04_CARD_CROSS_CHECK')) parts.push({key:key + 'cardCheckSkipped'});
    if (skipped('08_JUDGMENT_CROSS_CHECK')) parts.push({key:key + 'analysisCheckSkipped'});
    return {parts, tone};
  }
  // The badge shows one word in its tone: the most pressing part (a failure, then a card not registered, then missing
  // files, then where the products are, then the base card, then skipped reviews). All the parts are on hover.
  const WORDS = [['deliveryFailed', 'workflow.outcome.word.failed'], ['registrationPending', 'workflow.outcome.word.registration'],
    ['filesMissing', 'workflow.outcome.word.missing'],
    ['analysisMissing', 'workflow.outcome.word.missing'], ['cardMissing', 'workflow.outcome.word.missing'],
    ['offline', 'workflow.outcome.word.offline'], ['baseCardDone', 'workflow.outcome.word.baseCard'],
    ['baseCard', 'workflow.outcome.word.baseCard'], ['cardCheckSkipped', 'workflow.outcome.word.skipped'],
    ['analysisCheckSkipped', 'workflow.outcome.word.skipped']];
  function showOutcome(badge, value) {
    if (!badge) return;
    const {parts, tone} = outcomeParts(value);
    badge.hidden = parts.length === 0;
    badge.classList.remove('red', 'yellow');
    if (tone) badge.classList.add(tone);
    badge.replaceChildren();
    delete badge.dataset.desktopTip;
    if (!parts.length) return;
    const [name, word] = WORDS.find(([part]) => parts.some(row => row.key.endsWith('.' + part)));
    const span = document.createElement('span');
    Memorive.i18n.set(span, word, parts.find(row => row.key.endsWith('.' + name)).values || {});
    badge.append(span);
    badge.dataset.desktopTip = parts.map(part => Memorive.i18n.text(part.key, part.values || {})).join(' · ');
  }
  Memorive.workflowPath = Object.freeze({bind, plan, text, setTitle, canRetryFromSource, contextInfo, showOutcome});
})();
