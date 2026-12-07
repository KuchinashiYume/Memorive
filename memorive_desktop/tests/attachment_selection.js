// Runs the research page's real conversation and file commands (conversations.js, materials.js) against
// service replies the test controls. Adapted from Codex's codex/vm-defects test (a66876fd).
const assert = require('node:assert/strict');
const {webcrypto} = require('node:crypto');
const path = require('node:path');
global.crypto ??= webcrypto;
const calls = [], panels = [], noop = () => {};
const first = {id:'first', project:'default'}, other = {id:'other', project:'default'};
let paused, queued=false;
const chat = {
  project:'default', selectionEpoch:0, collapsed:new Set(), selected:new Set(), errors:{},
  q:() => ({setAttribute:noop, focus:noop}), busy:noop, closeMenu:noop, saveDraft:noop, loadDraft:noop,
  renderThread:noop, renderComposer:noop, refresh:async () => {}, showEvidencePanel:() => panels.push(chat.thread.id),
  call:async (method, args) => {
    calls.push([method,args]);
    if (paused?.method === method) await paused.wait;
    if (method === 'memo.attach_files') return {id:'job',status:queued?'QUEUED':'COMPLETE',items:[]};
    if (method === 'memo.attachment_status') return {id:'job',status:'COMPLETE',items:[]};
    if (method === 'memo.thread_configure') return {...first,...args.changes};
    if (['memo.thread_create','memo.thread_get'].includes(method)) return first;
    throw Error(method);
  }
};
global.Memorive = {chatPage:chat};
global.requestAnimationFrame = fn => fn();
global.window = {pywebview:{api:{}}, addEventListener:noop};
const source = path.join(__dirname,'../ui/integrated/routes/chat');
require(path.join(source,'conversations.js'));
require(path.join(source,'materials.js'));
function hold(method) {
  let resume;
  const wait = new Promise(resolve => { resume = resolve; });
  paused = {method,wait};
  return resume;
}
function switchAway() { ++chat.selectionEpoch; chat.thread=other; }
const paths = ['a.pdf','b.pdf'];
const attachCalls = () => calls.filter(([method]) => method === 'memo.attach_files').map(([,args]) => args);
async function test(scenario) {
  if (scenario === 'first-files') {
    // No conversation open: the files go to the conversation made for them, which is shown.
    await chat.importFiles(paths);
    assert.deepEqual(attachCalls(),[{thread_id:first.id,paths}]);
    assert.deepEqual(panels,[first.id]);
  } else if (scenario === 'first-settings') {
    await chat.configureThread({include_project:true});
    assert.equal(chat.thread.id,first.id);
    assert.equal(chat.thread.include_project,true);
  } else if (scenario === 'switch-during-create') {
    // The user opens another conversation while the new one is being made: the files still go to the new one,
    // and the view stays where the user went.
    const resume=hold('memo.thread_create'), pending=chat.importFiles(paths);
    switchAway(); resume(); await pending;
    assert.deepEqual(attachCalls(),[{thread_id:first.id,paths}]);
    assert.equal(chat.thread,other);
    assert.deepEqual(panels,[]);
  } else if (scenario === 'switch-during-attach') {
    chat.thread=first;
    const resume=hold('memo.attach_files'), pending=chat.importFiles(paths);
    await new Promise(resolve => setImmediate(resolve));
    switchAway(); resume(); await pending;
    assert.deepEqual(attachCalls(),[{thread_id:first.id,paths}]);
    assert.equal(chat.thread,other);
    assert.deepEqual(panels,[]);
  } else if (scenario === 'return-before-completion') {
    // Back on the conversation before its files are ready: the page refreshes when they are.
    chat.thread=first; queued=true;
    await chat.importFiles(paths);
    switchAway();
    ++chat.selectionEpoch; chat.thread=first;
    await new Promise((resolve,reject)=>{
      const timer=setTimeout(()=>reject(Error('The completed job never refreshed its owner')),3000);
      chat.refresh=async()=>{clearTimeout(timer);resolve();};
    });
  } else throw Error(scenario);
}
test(process.argv[2]).catch(error => {console.error(error);process.exitCode=1;});
