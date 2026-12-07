/* Settings › Agent 接入 (#memo-agent-access-page): the agents that may read Memorive, and the agent Memorive hands long
   work to. It follows the settings page's three modes (model-picker.js, scope 'agent-access') and is laid out as
   本地模型 (settings.js, renderLocalModels):
     normal     识别本机 Agent finds the agents on this computer; 添加 adds another one by its name. Each agent is a
                card with its switch: on connects it (it reads every project), off disconnects it. An agent Memorive
                cannot add itself to gets, once on, a button that copies what to put into the agent.
     advanced   the same cards, each on one with the copy button, opening to the agent's permission (read only,
                continue, draft). Folded below: 交给 Agent, the automation clients may start, the memo-research Skill
                and custom agents.
     developer  the whole configuration as JSON: every client and permission, and the automation. A client taken out
                of it is deleted on save. Below, the configuration with full access.
   A client is what Memorive's MCP server knows an agent by (research/workspace/developer_api.py): its name, whether it
   is on, its agent, its projects (['*']: every project), library connections and permissions. A card is an agent's
   first client; more clients of one agent, made by earlier versions, are seen in the JSON.
   The switches, 添加 and removing act at once (agents, below); a permission and the JSON wait for the settings page's
   save (participant 'developer-access'). The fields of 交给 Agent belong to routes/chat/agents.js,
   routes/chat/settings-form.js and skill-install.js, which find them by id.
   Publishes Memorive.developerClients (load, save, discard, openClients, inspect) and Memorive.agentAccess (open,
   clients). */
(() => {
 'use strict';
 const page=document.getElementById('memo-agent-access-page');
 if(!page||Memorive.agentAccess)return;
 const q=s=>document.querySelector(s),t=s=>Memorive.app?.translate?.(s)||s,i18n=Memorive.i18n;
 const call=(m,p={})=>Memorive.service.call(m,p);
 const el=(tag,cls='',key='',values=null)=>{
   const n=document.createElement(tag);
   if(cls)n.className=cls;
   if(key)i18n.set(n,key,values);
   return n;
 };
 const plain=(n,text)=>{  // a name: not translated
   n.textContent=text;
   n.dataset.desktopNoTranslate='true';
   return n;
 };
 // The agents a client may name (developer_api.py, agent_forms.py): each has a form of its own and a command that adds
 // Memorive to it. A client of any other agent is known by its name.
 const NAMES={codex:'Codex','claude-code':'Claude Code','deepseek-harness':'DeepSeek Harness'};
 const FIELDS=['name','enabled','agent','projects','connection_ids','scopes'],SCHEMA='MemoAgentAccess-v1';
 const states={UNAVAILABLE:'历史记录已移除',PAUSED:'已暂停',CANCELLING:'正在取消',QUEUED:'排队中',RUNNING:'执行中',DISPATCHED:'已交给处理流程',COMPLETE:'已完成',ERROR:'失败',CANCELLED:'已取消',INTERRUPTED:'已中断'};
 // data: memo.developer_state; presets: the permission presets (memo.research_settings); found: the agents found on
 // this computer, null before the first look, finding while one runs or after it failed. drafts: the changed clients
 // by id, 'new:…' for those to add; removed: the saved ones to delete. failed: the cards whose last switch failed.
 // opened: the card open in advanced mode. code: the JSON as typed in developer mode while it differs from what the
 // drafts give, and whether it is wrong.
 let data=null,presets=[],found=null,finding=null,drafts=new Map(),removed=new Set(),failed=new Set(),opened=null,
   automation=null,autoDirty=false,loading=null,mode='normal',code={text:null,error:false};
 const dirty=()=>drafts.size>0||removed.size>0||autoDirty,sync=()=>Memorive.settingsBridge?.syncSaveState();
 function status(key,error=false,scope='clients'){
   const n=q(scope==='clients'?'#memo-dev-status':'#memo-auto-status');
   i18n.set(n,key||null);
   if(!key)n.textContent='';
   n.hidden=!key;
   n.dataset.error=String(error);
 }
 const fail=(e,scope='clients')=>status(String(e).includes('REVISION_CONFLICT')?'aa.fail.conflict':'aa.fail',true,scope);
 function copyText(text){
  const area=document.createElement('textarea');
  area.value=text;
  area.style.cssText='position:fixed;opacity:0';
  document.body.append(area);
  area.select();
  const done=document.execCommand('copy');
  area.remove();
  if(!done)throw Error('COPY_FAILED');
 }

 const pick=c=>Object.fromEntries(FIELDS.map(k=>[k,c[k]]));
 const same=(a,b)=>JSON.stringify(pick(a))===JSON.stringify(pick(b));
 // The clients as they will be saved: the saved ones with their changes, less those to delete, then the new ones.
 function clients(){
   return [...data.clients.filter(c=>!removed.has(c.id)).map(c=>({...c,...drafts.get(c.id),key:c.id})),
     ...[...drafts].filter(([key])=>key.startsWith('new:')).map(([key,d])=>({...d,key}))];
 }
 // A change to a client; a change back to what is saved is none.
 function put(key,value){
   const saved=data.clients.find(c=>c.id===key);
   if(saved&&same(saved,value))drafts.delete(key);
   else drafts.set(key,pick(value));
   sync();
   status('');
 }
 const sameScopes=(a,b)=>a.length===b.length&&a.every(s=>b.includes(s));
 const presetOf=c=>presets.find(p=>sameScopes(p.scopes,c.scopes))||null;
 const reading=()=>[...presets.find(p=>p.id==='read').scopes];
 const presetLabel=c=>presetOf(c)?'rs.access.'+presetOf(c).id:'rs.access.own';
 const keyOf=c=>c.agent||'name:'+c.name.trim().toLowerCase();

 // The agent calls, in one place: finding the agents on this computer, connecting and disconnecting one, adding one by
 // its name, removing one. For now the agents found are those the Skill installer finds by their home folders
 // (memo_skill_targets, research/workspace/skill_install.py), and connecting saves the agent's client: on, every
 // project. Adding Memorive to the agent with the agent's own command is the developer API's to do once it can.
 const agents={
  find:async()=>(await window.pywebview.api.memo_skill_targets()).agents.map(a=>({id:a.id,name:a.name,own:!!NAMES[a.id]})),
  connect:r=>keep(r,{enabled:true,projects:['*']}),
  disconnect:r=>keep(r,{enabled:false}),
  add:name=>call('memo.developer_save',{config:{name,enabled:false,agent:'',projects:['*'],connection_ids:[],scopes:reading()},
    client_id:null,expected_revision:0}),
  async remove(r){
    for(const c of data.clients.filter(c=>keyOf(c)===r.key))await call('memo.developer_delete',{client_id:c.id,expected_revision:c.revision});
  },
 };
 // An agent's client, saved with a change; one not saved yet is made reading every project. The card's waiting
 // changes are saved with it.
 async function keep(r,change){
  const c=r.c,saved=c&&data.clients.find(s=>s.id===c.key);
  const config={...(c?pick(c):{name:r.name,enabled:false,agent:NAMES[r.id]?r.id:'',projects:['*'],connection_ids:[],scopes:reading()}),...change};
  await call('memo.developer_save',{config,client_id:saved?.id??null,expected_revision:saved?.revision??0});
  if(c)drafts.delete(c.key);
 }
 // The cards: the agents found, each with its first client, then the clients of agents not found (added by name, or
 // of an agent no longer on this computer).
 function rows(){
  const first=new Map();
  for(const c of clients())if(!first.has(keyOf(c)))first.set(keyOf(c),c);
  const list=(found||[]).map(a=>{
    const key=NAMES[a.id]?a.id:'name:'+a.name.toLowerCase(),c=first.get(key)||null;
    first.delete(key);
    return {key,id:a.id,name:a.name,own:a.own,found:true,c};
  });
  for(const [key,c] of first)list.push({key,id:c.agent,name:NAMES[c.agent]||c.name,own:false,found:false,c});
  return list;
 }
 // A switch, removing: done at once, then everything read again.
 async function act(what,r){
  try{
   await agents[what](r);
   failed.delete(r.key);
   status('');
  }catch(e){
   failed.add(r.key);
   fail(e);
  }
  await load();
  sync();
 }
 async function add(){
  const input=q('#memo-aa-add-name'),name=input.value.trim();
  if(!name)return input.focus();
  if(rows().some(r=>r.name.toLowerCase()===name.toLowerCase()))return status('aa.add.exists',true);
  try{
   await agents.add(name);
   input.value='';
   status('');
  }catch(e){fail(e);}
  await load();
 }

 // The parts of a card. data-focus names the control that has the focus when the cards are drawn again.
 function iconButton(action,key,focus,click,tone='soft'){
  const b=el('button',`icon-button desktop-toolbar-icon desktop-toolbar-${tone} desktop-action-${action}`);
  b.type='button';
  b.dataset.focus=focus;
  i18n.set(b,key,null,'aria-label');
  i18n.set(b,key,null,'tip');
  b.addEventListener('click',click);
  return b;
 }
 function switchButton(on,label,focus,flip){
  const b=el('button','switch');
  b.type='button';
  b.dataset.focus=focus;
  b.setAttribute('role','switch');
  b.setAttribute('aria-checked',String(on));
  b.setAttribute('aria-label',label);
  b.addEventListener('click',()=>Memorive.controls.busy(b,()=>flip(!on)));
  return b;
 }
 // What goes into the agent's own configuration (its form, or the general one of MCP); the tip then says where.
 function copyButton(c,focus){
  const b=iconButton('copy','rs.form.copy',focus,()=>Promise.resolve().then(async()=>{
    const value=await call('memo.developer_config',{client_id:c.id}),
      form=value.forms[c.agent]||{file:'',text:JSON.stringify(value.mcp,null,2)+'\n'};
    copyText(form.text);
    const where='rs.form.where.'+(NAMES[c.agent]?c.agent:'other');
    i18n.set(b,where,{file:form.file},'tip');
  }).catch(fail));
  return b;
 }
 const toggle=key=>{
  opened=opened===key?null:key;
  render();
 };
 // Advanced mode: the permission of a card's client, below it.
 function permission(r){
  const c=r.c,detail=el('div','desktop-settings-api-detail'),inner=el('div','desktop-settings-api-detail-inner'),
    row=el('div','desktop-settings-control-row'),choices=el('div','segmented'),current=presetOf(c)?.id;
  choices.setAttribute('role','radiogroup');
  i18n.set(choices,'aa.scopes',null,'aria-label');
  choices.append(...presets.map(p=>{
    const b=el('button','','rs.access.'+p.id);
    b.type='button';
    b.dataset.focus='access:'+r.key+':'+p.id;
    b.setAttribute('role','radio');
    b.setAttribute('aria-checked',String(p.id===current));
    i18n.set(b,`rs.access.${p.id}.about`,null,'tip');
    b.addEventListener('click',()=>{
      put(c.key,{...c,scopes:[...p.scopes]});
      render();
    });
    return b;
  }));
  row.append(el('span','','aa.scopes'),choices);
  inner.append(row);
  detail.append(inner);
  return detail;
 }
 // One agent: its state, its name (in advanced mode with its permission), the copy button, the remove button of one
 // not found, the permission button (advanced mode) and the switch.
 function card(r){
  const c=r.c,on=!!c?.enabled,saved=c&&data.clients.find(s=>s.id===c.key),open=mode==='advanced'&&!!c&&opened===r.key;
  const box=el('article','desktop-settings-api-card'),head=el('div','desktop-settings-api-summary'),
    dot=el('span','status-dot '+(failed.has(r.key)?'red':on?'green':'yellow')),copy=el('span','desktop-settings-api-summary-copy'),
    actions=el('span','desktop-settings-inline');
  box.dataset.agent=r.key;
  i18n.set(dot,failed.has(r.key)?'aa.fail':on?'aa.on':'aa.off',null,'tip');
  copy.append(plain(el('strong'),r.name));
  if(mode==='advanced'&&c)copy.append(el('small','',presetLabel(c)));
  if(saved?.enabled&&!drafts.has(saved.id)&&(mode==='advanced'||!r.own))actions.append(copyButton(saved,'copy:'+r.key));
  if(!r.found)actions.append(iconButton('trash','aa.remove','remove:'+r.key,()=>act('remove',r),'ghost'));
  if(mode==='advanced'){
    const b=iconButton('sliders','aa.scopes','open:'+r.key,()=>toggle(r.key));
    b.disabled=!c;
    b.setAttribute('aria-expanded',String(open));
    actions.append(b);
  }
  actions.append(switchButton(on,r.name,'switch:'+r.key,value=>act(value?'connect':'disconnect',r)));
  head.append(dot,copy,actions);
  box.append(head);
  if(mode==='advanced'&&c){
    head.setAttribute('aria-expanded',String(open));
    head.addEventListener('click',e=>{if(!e.target.closest('button'))toggle(r.key);});
    box.append(permission(r));
  }
  return box;
 }
 // The line above the cards: looking, the look failed, or how many agents were found and are connected.
 function summary(){
  const on=data?rows().filter(r=>r.c?.enabled).length:0;
  q('#memo-aa-dot').className='status-dot '+(finding==='busy'?'blue running':finding==='failed'?'red':on?'green':'yellow');
  i18n.set(q('#memo-aa-found'),finding==='busy'?'aa.found.busy':finding==='failed'?'aa.found.failed':'aa.found',
    {found:found?.length||0,on});
 }
 function render(){
  const list=q('#memo-aa-list'),focus=list.contains(document.activeElement)?document.activeElement.dataset.focus:null;
  list.replaceChildren(...rows().map(card));
  if(focus)list.querySelector(`[data-focus="${CSS.escape(focus)}"]`)?.focus();
  summary();
  if(mode==='developer')renderCode();
 }
 async function find(){
  finding='busy';
  summary();
  try{
   found=await agents.find();
   finding=null;
  }catch{finding='failed';}
  if(data)render();else summary();
 }

 // Developer mode: the clients and the automation as JSON, typed over; what parses becomes the drafts.
 const asJSON=(list,auto)=>JSON.stringify({schema_version:SCHEMA,clients:list.map(c=>({...(c.key?.startsWith('new:')?{}:{id:c.id}),...pick(c)})),
   automation:{enabled:auto.enabled,max_queued:auto.max_queued}},null,2);
 function renderCode(){
  const input=q('#memo-aa-code'),text=code.text??asJSON(clients(),automation);
  if(input.value!==text)input.value=text;
  Memorive.settingsBridge?.renderCodeEditor({input,highlight:q('#memo-aa-code-highlight'),lines:q('#memo-aa-code-lines')});
 }
 const strings=v=>Array.isArray(v)&&v.every(i=>typeof i==='string');
 // The JSON's shape: the save checks what the clients may name (memo.developer_save).
 function adopt(text){
  const d=JSON.parse(text),saved=new Map(data.clients.map(c=>[c.id,c])),seen=new Set();
  if(Object.keys(d).sort().join()!=='automation,clients,schema_version'||d.schema_version!==SCHEMA||!Array.isArray(d.clients)
    ||typeof d.automation?.enabled!=='boolean'||!Number.isInteger(d.automation.max_queued))throw Error('CLIENT_SETTINGS_INVALID');
  const next=d.clients.map(c=>{
    const own={agent:'',connection_ids:[],...c};
    if(Object.keys(c).some(k=>k!=='id'&&!FIELDS.includes(k))||'id' in c&&(!saved.has(c.id)||seen.has(c.id))
      ||typeof own.name!=='string'||typeof own.enabled!=='boolean'||typeof own.agent!=='string'
      ||!strings(own.projects)||!strings(own.connection_ids)||!strings(own.scopes))throw Error('CLIENT_SETTINGS_INVALID');
    seen.add(c.id);
    return own;
  });
  drafts.clear();
  removed=new Set([...saved.keys()].filter(id=>!seen.has(id)));
  next.forEach((c,i)=>{
    if(!c.id)drafts.set('new:'+i,pick(c));
    else if(!same(saved.get(c.id),c))drafts.set(c.id,pick(c));
  });
  automation={...automation,enabled:d.automation.enabled,max_queued:d.automation.max_queued};
  autoDirty=automation.enabled!==data.automation.enabled||automation.max_queued!==data.automation.max_queued;
 }

 function valid(){
  return !code.error&&clients().every(c=>c.name.trim()&&c.projects.length)
    &&(!autoDirty||Number.isInteger(automation.max_queued)&&automation.max_queued>=1&&automation.max_queued<=100);
 }
 function renderAutomation(){
  q('#memo-auto-enabled').setAttribute('aria-checked',String(automation.enabled));
  q('#memo-auto-limit').value=automation.max_queued;
  const list=q('#memo-auto-jobs');
  list.replaceChildren();
  for(const job of data.jobs){
    const row=el('div','desktop-settings-control-row'),who=el('span'),state=el('small');
    who.textContent=t(data.clients.find(c=>c.id===job.client_id)?.name||'自动化任务');
    state.textContent=t(states[job.status]||job.status);
    row.append(who,state);
    list.append(row);
  }
  if(!data.jobs.length){
    const none=el('p','memo-dev-empty');
    none.textContent=t('暂无自动化任务');
    list.append(none);
  }
 }
 function load(){
  loading??=(async()=>{
    const [state,settings]=await Promise.all([call('memo.developer_state'),call('memo.research_settings')]);
    // Clients saved by earlier versions may leave out their agent.
    data={...state,clients:state.clients.map(c=>({agent:'',connection_ids:[],...c}))};
    presets=settings.presets.access;
    q('#memo-api-version').textContent=`API ${data.api_version} · MCP / ${data.transport}`;
    if(!autoDirty)automation=structuredClone(data.automation);
    render();
    renderAutomation();
  })().finally(()=>{loading=null;});
  return loading;
 }
 async function save(){
  if(!valid())throw Error('CLIENT_SETTINGS_INVALID');
  const revision=id=>data.clients.find(c=>c.id===id).revision;
  try{
   for(const id of [...removed]){
    await call('memo.developer_delete',{client_id:id,expected_revision:revision(id)});
    removed.delete(id);
   }
   for(const [key,d] of [...drafts]){
    const added=key.startsWith('new:');
    await call('memo.developer_save',{config:d,client_id:added?null:key,expected_revision:added?0:revision(key)});
    drafts.delete(key);
   }
   if(autoDirty){
     automation=await call('memo.automation_save',{config:{enabled:automation.enabled,max_queued:automation.max_queued},expected_revision:automation.revision});
     autoDirty=false;
   }
   code.text=null;
   await load();
   status('');
   status('',false,'automation');
   return {status:'PASS'};
  }catch(e){
    fail(e,autoDirty&&!drafts.size&&!removed.size?'automation':'clients');
    throw e;
  }finally{sync();}
 }
 async function discard(){
   drafts.clear();
   removed.clear();
   autoDirty=false;
   code={text:null,error:false};
   status('');
   await load();
   sync();
 }
 // What the page shows in each mode; leaving developer mode drops JSON that does not parse.
 function view(){
  if(mode!=='developer')code={text:null,error:false};
  for(const n of page.querySelectorAll('[data-aa-modes]'))n.hidden=!n.dataset.aaModes.split(' ').includes(mode);
  if(data)render();
 }
 // The section opened: read, and the agents looked for the first time.
 function opening(){
  const read=load();
  if(!found&&finding!=='busy')void find();
  return read;
 }
 async function open(){
   Memorive.app.activate('settings');
   q('.desktop-settings-category[data-category="agent-access"]').click();
   await opening();
   q('#settings-primary').scrollTop=0;
 }
 function init(){
  // A save puts every button of the page back to what it was before.
  Memorive.settingsBridge.registerSaveParticipant('developer-access',{isDirty:dirty,validate:valid,save,discard,afterUnlock:()=>{if(data)render();}});
  q('#memo-aa-detect').onclick=()=>Memorive.controls.busy(q('#memo-aa-detect'),find);
  q('#memo-aa-add').onclick=()=>Memorive.controls.busy(q('#memo-aa-add'),add);
  q('#memo-aa-add-name').addEventListener('keydown',e=>{
    if(e.key!=='Enter')return;
    e.preventDefault();
    q('#memo-aa-add').click();
  });
  q('#memo-auto-enabled').onclick=()=>{
    automation.enabled=q('#memo-auto-enabled').getAttribute('aria-checked')==='true';
    autoDirty=true;
    sync();
  };
  q('#memo-auto-limit').oninput=()=>{
    automation.max_queued=Number(q('#memo-auto-limit').value);
    autoDirty=true;
    sync();
  };
  q('#memo-auto-refresh').onclick=()=>Memorive.controls.busy(q('#memo-auto-refresh'),async()=>{try{
    await load();
    status('',false,'automation');
  }catch(e){fail(e,'automation');}});
  q('#memo-api-sdk').onclick=()=>window.pywebview.api.open_developer_sdk().catch(fail);
  q('#memo-api-clients-link').onclick=()=>open();
  const input=q('#memo-aa-code');
  input.addEventListener('input',()=>{
    code.text=input.value;
    try{
      adopt(code.text);
      code.error=false;
    }catch{code.error=true;}
    status(code.error?'aa.code.invalid':'',code.error);
    sync();
    renderCode();
  });
  input.addEventListener('scroll',renderCode);
  q('#memo-aa-code-format').onclick=()=>{
    if(code.error)return;
    code.text=null;
    renderCode();
  };
  q('#memo-aa-code-diff-toggle').onclick=()=>{
    const body=q('#memo-aa-code-diff-body'),toggle=q('#memo-aa-code-diff-toggle');
    body.hidden=!body.hidden;
    toggle.setAttribute('aria-expanded',String(!body.hidden));
    if(body.hidden)return;
    body.replaceChildren(...Memorive.settingsBridge.codeDiff(asJSON(data.clients,data.automation),input.value).map(r=>{
      const line=el('div','desktop-settings-diff-row desktop-settings-diff-'+r.kind),text=el('code');
      line.append(plain(el('span'),r.marker),plain(text,r.text||' '));
      return line;
    }));
  };
  // Choosing to add a custom agent opens the fold that holds it.
  q('#memo-agent').addEventListener('change',()=>{
    if(!['codex','claude-code','codex-desktop','claude-desktop'].includes(q('#memo-agent').value))q('#memo-aa-skills').open=true;
  });
  // The fields of this page belong to its own participants and to the research one, not to the settings page's draft.
  for(const event of ['input','change'])page.addEventListener(event,e=>e.stopPropagation());
  window.addEventListener('desktop:settings-mode-changed',e=>{
    if(e.detail.scope!=='agent-access'||e.detail.mode===mode)return;
    mode=e.detail.mode;
    view();
  });
  window.addEventListener('desktop:settings-category-changed',e=>{
    if(e.detail.category!=='agent-access')return;
    Memorive.settingsView?.applySettingsMode(mode);
    view();
    opening().catch(fail);
  });
  view();
  // The desktop service answers once pywebview is ready.
  if(window.pywebview?.api?.call)load().catch(fail);
  else window.addEventListener('pywebviewready',()=>load().catch(fail),{once:true});
 }
 init();   // settings.js, loaded earlier, has published its bridge; the panel's markup is in the page
 Memorive.developerClients=Object.freeze({load,save,discard,openClients:()=>open(),
   inspect:()=>({loaded:!!data,dirty:dirty(),mode,opened,clients:data?.clients.length||0,found:found?.map(a=>a.id)??null,
     api_version:data?.api_version})});
 Memorive.agentAccess=Object.freeze({open,clients:()=>data?clients():null});
})();
