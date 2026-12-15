/* Settings › Agent 接入 (#memo-agent-access-page): the agents that may read Memorive; the research Q&A page hands
   questions to those connected (routes/chat/agents.js). It follows the settings page's three modes (model-picker.js,
   scope 'agent-access') and is laid out as 本地模型 (settings.js, renderLocalModels):
     normal     the search button finds the agents on this computer; 添加 adds another one by its name. Each agent is a
                card with its switch: on connects it (it reads every project), off disconnects it. An agent Memorive
                cannot add itself to gets, once on, a button that copies what to put into the agent. The dot of one
                that is on says what its host found when it last loaded Memorive (agent_detect's reach).
     advanced   the same cards, each on one with the copy button, opening to the agent's permission (read only,
                continue, draft) and, for the Zotero connections of its projects at one stroke, whether it may read the
                reader's own highlights, comments and notes and whether Memorive may send them to a model for it.
                Folded below: the automation clients may start.
     developer  the whole configuration as JSON: every client and permission, each Zotero connection's grant, and the
                automation. A client taken out of it is deleted on save.
   A client is what Memorive's MCP server knows an agent by (research/workspace/developer_api.py): its name, whether it
   is on, its agent, its projects (['*']: every project), library connections, permissions and the grants of the
   reader's own Zotero notes (private_notes, research/workspace/private_notes.py). A card is an agent's
   first client; more clients of one agent, made by earlier versions, are seen in the JSON.
   The switches, 添加 and removing act at once (agents, below); a permission and the JSON wait for the settings page's
   save (participant 'developer-access').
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
 // The agents whose form has words of its own for where it goes (rs.form.where.*; the forms: agent_forms.py).
 const WHERE=['codex','claude-code','deepseek-harness'];
 const FIELDS=['name','enabled','agent','projects','connection_ids','scopes','private_notes'],SCHEMA='MemoAgentAccess-v1';
 const states={UNAVAILABLE:'历史记录已移除',PAUSED:'已暂停',CANCELLING:'正在取消',QUEUED:'排队中',RUNNING:'执行中',DISPATCHED:'已交给处理流程',COMPLETE:'已完成',ERROR:'失败',CANCELLED:'已取消',INTERRUPTED:'已中断'};
 // data: memo.developer_state; presets: the permission presets (memo.research_settings); found: the rows of the
 // table (memo.agent_detect), null before the first look, finding while one runs or after it failed. drafts: the changed clients
 // by id, 'new:…' for those to add; removed: the saved ones to delete. failed: the cards whose last switch failed, with
 // why (a message, see why). opened: the card open in advanced mode. code: the JSON as typed in developer mode while it
 // differs from what the drafts give, and whether it is wrong.
 let data=null,presets=[],found=null,finding=null,drafts=new Map(),removed=new Set(),failed=new Map(),opened=null,
   automation=null,autoDirty=false,loading=null,mode='normal',code={text:null,error:false};
 const dirty=()=>drafts.size>0||removed.size>0||autoDirty,sync=()=>Memorive.settingsBridge?.syncSaveState();
 function status(key,error=false,scope='clients',values=null){
   const n=q(scope==='clients'?'#memo-dev-status':'#memo-auto-status');
   i18n.set(n,key||null,values);
   if(!key)n.textContent='';
   n.hidden=!key;
   n.dataset.error=String(error);
 }
 const fail=(e,scope='clients')=>status(String(e).includes('REVISION_CONFLICT')?'aa.fail.conflict':'aa.fail',true,scope);
 // Why a switch or 添加 did not finish (the row's error and detail, agent_connect.Failed): what Memorive was doing, then
 // the first line the agent, its config file or Windows gave; an error without words of its own keeps the general one.
 const WHY={AGENT_COMMAND_FAILED:'aa.fail.command',AGENT_CONFIG_FAILED:'aa.fail.config',
   SKILL_INSTALL_FAILED:'aa.fail.skill',SKILL_REMOVE_FAILED:'aa.fail.skill.remove',AGENT_COMMAND_UNSAFE:'aa.fail.unsafe'};
 function why(row){
   const what=WHY[row.error];
   if(!what)return {key:'aa.fail',values:null};
   return row.detail?{key:'aa.fail.why',values:{what:{key:what},detail:row.detail}}:{key:what,values:null};
 }
 // The dot of an agent that is on, by what its host found when it last loaded Memorive (the row's reach): waiting until
 // a host has since it was switched on, then empty (nothing to read yet), evidence (it opened a source), denied (it may
 // not read) or failed.
 const REACH={waiting:'yellow',empty:'yellow',evidence:'green',denied:'red',failed:'red'};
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
 const presetLabel=c=>presetOf(c)?'rs.access.'+presetOf(c).id:'rs.access.own';

 // The agent calls, in one place (research/workspace/agent_connect.py): the table's rows (an agent of
 // skill_install.AGENTS that is here or has an access, then those added by name), switching one on and off, adding one
 // by its name; removing a row deletes its accesses. Switching on also installs the memo-research Skill and has the
 // agent add Memorive by its own command or config file; a row without either gives the form to copy.
 const agents={
  find:async()=>(await call('memo.agent_detect')).agents,
  connect:r=>call('memo.agent_connect',{id:r.id}),
  disconnect:r=>call('memo.agent_disconnect',{id:r.id}),
  add:name=>call('memo.agent_add',{name}),
  async remove(r){
    for(const c of data.clients.filter(c=>c.id===r.client_id||r.agent&&c.agent===r.agent))
      await call('memo.developer_delete',{client_id:c.id,expected_revision:c.revision});
  },
 };
 // The cards: the table's rows, each with its client as it will be saved.
 function rows(){
  const mine=new Map(clients().map(c=>[c.key,c]));
  return (found||[]).map(r=>({...r,key:r.id,c:r.client_id&&mine.get(r.client_id)||null}));
 }
 // A switch, removing: done at once, then everything read again. Why it failed stays on the card's dot and in the line
 // below the cards, since the table read again no longer has it.
 async function act(what,r){
  try{
   const row=await agents[what](r);
   if(row?.error){
     const w=why(row);
     failed.set(r.key,w);
     status(w.key,true,'clients',w.values);
   }else{
     failed.delete(r.key);
     status('');
   }
  }catch(e){
   failed.set(r.key,{key:'aa.fail',values:null});
   fail(e);
  }
  await Promise.all([load(),find()]);
  sync();
 }
 async function add(){
  const input=q('#memo-aa-add-name'),name=input.value.trim();
  if(!name)return input.focus();
  if(rows().some(r=>r.name.toLowerCase()===name.toLowerCase()))return status('aa.add.exists',true);
  try{
   const row=await agents.add(name);
   input.value='';
   if(row?.error){  // a known agent added by its name whose switch failed: its card stays, off, with why
     const w=why(row);
     failed.set(row.id,w);
     status(w.key,true,'clients',w.values);
   }else status('');
  }catch(e){fail(e);}
  await Promise.all([load(),find()]);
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
 // What goes into the agent's own configuration (the row's form); the tip then says where.
 function copyButton(r,focus){
  const b=iconButton('copy','rs.form.copy',focus,()=>Promise.resolve().then(()=>{
    copyText(r.form.text);
    i18n.set(b,'rs.form.where.'+(WHERE.includes(r.agent)?r.agent:'other'),{file:r.form.file},'tip');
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
      put(c.key,{...c,scopes:[...p.scopes],connection_ids:p.id==='cards'&&!c.connection_ids.length?['*']:c.connection_ids});
      render();
    });
    return b;
  }));
  row.append(el('span','','aa.scopes'),choices);
  inner.append(row,...notes(r));
  detail.append(inner);
  return detail;
 }
 // Advanced mode, below the permission: the reader's own Zotero highlights, comments and notes of every Zotero connection
 // of the client's projects, at one stroke: reading them, then sending them to a model, which needs reading. Each
 // connection keeps a grant of its own (developer mode sets them one by one); a switch is on when every connection's
 // is, and a dot beside it says when they differ (a Zotero library connected since has none). Off until given; reading
 // every project gives none. A grant switched off stays as read and model false, so that the agent is told it was
 // withdrawn; one switched on and off before it was saved was never given.
 function notes(r){
  const c=r.c,every=c.projects.includes('*');
  const shown=data.connections.filter(n=>n.provider==='zotero'&&(every||c.projects.includes(n.project)));
  if(!shown.length)return [];
  const saved=data.clients.find(s=>s.id===c.key)?.private_notes||[],known=new Set(data.connections.map(n=>n.id)),
    ids=new Set(shown.map(n=>n.id));
  const grant=id=>c.private_notes.find(g=>g.connection_id===id)||{read:false,model:false};
  const all=key=>shown.every(n=>grant(n.id)[key]),some=key=>shown.some(n=>grant(n.id)[key]);
  // The client's whole table with change(grant) for each shown connection; a grant of a connection removed since is not
  // written again (the save refuses a connection it cannot find).
  function give(change){
    const next=c.private_notes.filter(g=>known.has(g.connection_id));
    for(const n of shown)if(!next.some(g=>g.connection_id===n.id))next.push({connection_id:n.id,read:false,model:false});
    put(c.key,{...c,private_notes:next.map(g=>ids.has(g.connection_id)?{connection_id:g.connection_id,...change(g)}:g)
      .filter(g=>g.read||!ids.has(g.connection_id)||saved.some(s=>s.connection_id===g.connection_id))});
    render();
  }
  const differ=key=>{
    if(!some(key)||all(key))return [];
    const dot=el('span','status-dot yellow');
    i18n.set(dot,'aa.notes.some',null,'tip');
    return [dot];
  };
  // A row as the permission's above: its name on the left, its dot, count and switch on the right.
  const row=(name,parts)=>{
    const n=el('div','desktop-settings-control-row'),side=el('span','desktop-settings-inline');
    side.append(...parts);
    n.append(name,side);
    return n;
  };
  const title=el('span','','aa.notes'),count=el('span','count-badge'),
    held=shown.reduce((sum,n)=>({annotations:sum.annotations+(n.private_notes?.annotations||0),notes:sum.notes+(n.private_notes?.notes||0)}),{annotations:0,notes:0});
  Memorive.settingsControls?.help(title,i18n.text('aa.notes'),i18n.text('aa.notes.help'));
  count.textContent=String(held.annotations+held.notes);
  i18n.set(count,'aa.notes.count',held,'tip');
  const read=switchButton(all('read'),'','notes:'+r.key,value=>give(g=>({read:value,model:value&&g.model}))),
    send=switchButton(all('model'),'','notes-model:'+r.key,value=>give(()=>({read:true,model:value})));
  i18n.set(read,'aa.notes.read',null,'aria-label');
  i18n.set(send,'aa.notes.model.label',null,'aria-label');
  send.disabled=!all('read');
  return [row(title,[...differ('read'),count,read]),row(el('span','','aa.notes.model'),[...differ('model'),send])];
 }
 // One agent: its state (with "desktop app" when its desktop app is here), its name (in advanced mode with its
 // permission), the copy button, the remove button of one not found, the permission button (advanced mode) and the switch.
 function card(r){
  const c=r.c,on=r.connected,open=mode==='advanced'&&!!c&&opened===r.key;
  const box=el('article','desktop-settings-api-card'),head=el('div','desktop-settings-api-summary'),
    dot=el('span','status-dot '+(failed.has(r.key)?'red':on?REACH[r.reach.state]:'yellow')),copy=el('span','desktop-settings-api-summary-copy'),
    actions=el('span','desktop-settings-inline');
  box.dataset.agent=r.key;
  const bad=failed.get(r.key),state=on?'aa.reach.'+r.reach.state:'aa.off';
  i18n.set(dot,bad?bad.key:r.desktop?'aa.desktop':state,bad?.values||(r.desktop?{state:{key:state}}:null),'tip');
  copy.append(plain(el('strong'),r.name));
  if(mode==='advanced'&&c)copy.append(el('small','',presetLabel(c)));
  if(r.form)actions.append(copyButton(r,'copy:'+r.key));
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
  const on=(found||[]).filter(r=>r.connected).length;
  q('#memo-aa-dot').className='status-dot '+(finding==='busy'?'blue running':finding==='failed'?'red':on?'green':'yellow');
  i18n.set(q('#memo-aa-found'),finding==='busy'?'aa.found.busy':finding==='failed'?'aa.found.failed':'aa.found',
    {found:(found||[]).filter(r=>r.found).length,on});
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
 // A client's grants of Zotero notes: one per connection, model only with read (the save checks the connections).
 const grants=v=>Array.isArray(v)&&v.every(g=>g&&typeof g==='object'&&Object.keys(g).sort().join()==='connection_id,model,read'
   &&typeof g.connection_id==='string'&&typeof g.read==='boolean'&&typeof g.model==='boolean'&&(g.read||!g.model))
   &&new Set(v.map(g=>g.connection_id)).size===v.length;
 // The JSON's shape: the save checks what the clients may name (memo.developer_save).
 function adopt(text){
  const d=JSON.parse(text),saved=new Map(data.clients.map(c=>[c.id,c])),seen=new Set();
  if(Object.keys(d).sort().join()!=='automation,clients,schema_version'||d.schema_version!==SCHEMA||!Array.isArray(d.clients)
    ||typeof d.automation?.enabled!=='boolean'||!Number.isInteger(d.automation.max_queued))throw Error('CLIENT_SETTINGS_INVALID');
  const next=d.clients.map(c=>{
    // A client written without its grants of Zotero notes keeps the ones it has.
    const own={agent:'',connection_ids:[],private_notes:saved.get(c.id)?.private_notes||[],...c};
    if(Object.keys(c).some(k=>k!=='id'&&!FIELDS.includes(k))||'id' in c&&(!saved.has(c.id)||seen.has(c.id))
      ||typeof own.name!=='string'||typeof own.enabled!=='boolean'||typeof own.agent!=='string'
      ||!strings(own.projects)||!strings(own.connection_ids)||!strings(own.scopes)||!grants(own.private_notes))throw Error('CLIENT_SETTINGS_INVALID');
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
    // Clients saved by earlier versions may leave out their agent and their grants of Zotero notes.
    data={...state,clients:state.clients.map(c=>({agent:'',connection_ids:[],private_notes:[],...c}))};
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
    const added=key.startsWith('new:'),{private_notes:given,...config}=d;
    // The grants of Zotero notes go only when they changed: a client saved without them keeps the ones it has.
    if(JSON.stringify(given)!==JSON.stringify(added?[]:data.clients.find(c=>c.id===key).private_notes))config.private_notes=given;
    await call('memo.developer_save',{config,client_id:added?null:key,expected_revision:added?0:revision(key)});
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
  // What an agent switched on here may do from the start (developer_api.CARD_ACCESS), and where to make it less.
  Memorive.settingsControls?.help(q('#memo-aa-found').parentElement,'新接入的权限','新接入的 Agent 默认是「制卡」权限：能读全部项目、导入文献，还能用你配好的模型制卡和分析，会产生模型用量。只让它读：切到高级配置，点它那一行的「权限」，选「只读」后保存。');
  q('#memo-aa-detect').onclick=()=>Memorive.controls.busy(q('#memo-aa-detect'),find);
  q('#memo-aa-add').onclick=()=>Memorive.controls.busy(q('#memo-aa-add'),add);
  q('#memo-aa-add-name').addEventListener('keydown',e=>{
    if(e.key!=='Enter')return;
    e.preventDefault();
    q('#memo-aa-add').click();
  });
  // Back in this window after opening an agent again: the dots are read again, the line above the cards left as it is.
  const again=()=>{
    if(!found||finding==='busy'||document.hidden||!page.offsetParent)return;
    agents.find().then(rows=>{
      found=rows;
      if(data)render();
    },()=>{});
  };
  window.addEventListener('focus',again);
  document.addEventListener('visibilitychange',again);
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
