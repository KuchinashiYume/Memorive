'use strict';
const assert = require('node:assert/strict');
global.Memorive = {};
global.document = {documentElement:{lang:'zh-CN'}};
require('../ui/integrated/shared/i18n.js');
require('../ui/integrated/shared/workflow/messages.js');
require('../ui/integrated/shared/workflow-path.js');
const {plan, contextInfo, canRetryFromSource} = Memorive.workflowPath;
const embedding = '02_CHUNK_EMBEDDING';
const context = {node_id:'06_CONTEXT_PACK', configuration_source:'INHERITED_NODE_PROFILE',
  profile_source_node_id:embedding, model:'Selected'};

function paths() {
  const pairs = [['D','03'],['03','05'],['07','09']];
  const keys = ['embedding','card-review','judgment-review'];
  for (const withData of [true,false]) {
    for (let mask=0; mask<8; ++mask) {
      const steps = ['01',...(withData ? ['D'] : []),'02','03','04','05','06','07','08','09'].map(number => {
        const i = ['02','04','08'].indexOf(number);
        return {number, key:keys[i] || number, enabled:i === -1 || !(mask & (1 << i))};
      });
      const expected = pairs.map(([a,b]) => [!withData && a === 'D' ? '01' : a,b])
        .filter((_,i) => mask & (1 << i));
      const result = plan(steps);
      assert.deepEqual(result.routes.map(r => [r.from.number,r.to.number]), expected);
      assert.ok(result.active.includes('06') && result.active.includes('07'));
      assert.deepEqual(result.skipped, ['02','04','08'].filter((_,i) => mask & (1 << i)));
      if (withData && (mask & 1)) {
        steps[1].enabled = false;
        assert.equal(plan(steps).routes[0].from.number,'01');
      }
      for (const step of steps) step.enabled = true;
      assert.deepEqual(plan(steps).routes, []);
    }
  }
}

function title() {
  const badge = {dataset:{}, removeAttribute(key) { delete this[key]; }};
  const {setTitle, text} = Memorive.workflowPath;
  for (const [language, expected] of [['zh-CN','绕过 02'],['en-US','Skip 02'],['ja-JP','02 をスキップ']]) {
    document.documentElement.lang = language;
    setTitle(badge, text('path.omit', {steps:'02'}));
    assert.equal(badge.title, expected);
    assert.equal(badge.dataset.desktopDynamicTitle, expected);
  }
  setTitle(badge, null);
  assert.equal(badge.title, undefined);
  assert.equal(badge.dataset.desktopDynamicTitle, undefined);
}

function receipt() {
  const runtime = {retrieval:'HNSW_FALLBACK', token_budget:448, retained_block_count:3,
    dropped_evidence_block_count:4, truncated:true, retained_estimated_tokens:350, original_estimated_tokens:807};
  const result = contextInfo(context,runtime);
  assert.match(result.config,/02.*Selected/);
  assert.match(result.summary,/索引读取失败.*保留 3 块.*舍弃 4 个证据块.*截断/);
  assert.ok(!/448|350|807|tokens/.test(result.summary));  // no token counts
  assert.equal(contextInfo({...context,context_pack_runtime:{retrieval:'VECTOR'}},runtime).model,'向量检索');
  assert.equal(contextInfo(context,{retrieval:null}).model,'未记录');
  assert.equal(contextInfo({state:'COMPLETED'}).model,'未记录');
  assert.equal(contextInfo({configuration_source:'SOURCE_CHUNKS'}).model,'论文原文');
  for (const [lang,label] of [['en-US','Paper text'],['ja-JP','論文の原文']]) {
    document.documentElement.lang = lang;
    const info = contextInfo(context,{retrieval:'SOURCE_CHUNKS'});
    assert.equal(info.model,label);
    assert.match(info.config,/Selected/);
    assert.ok(!info.summary.includes('{'));
  }
}

function recovery() {
  const error = {state:'FAILED', retry_eligible:true, enabled:true};
  const first = {...error,node_id:embedding};
  const later = {...error,...context};
  assert.ok(canRetryFromSource(first) && canRetryFromSource(later));
  for (const row of [{...first,enabled:false},{...later,configuration_source:'SOURCE_CHUNKS'},
    {...later,profile_source_node_id:null},{...later,retry_eligible:false},{...first,state:'DISABLED'},
    {...later,recovery_request:{request_id:'existing'}},{...error,node_id:'07_ANALYSIS'},{}]) {
    assert.equal(canRetryFromSource(row),false);
  }
}

({paths,title,receipt,recovery})[process.argv[2]]();
