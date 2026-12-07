/* Settings › Agent 接入 (#memo-agent-access-page): which agents may work with Memorive, and the agent Memorive hands
   long work to. It follows the settings page's three modes (model-picker.js, scope 'agent-access'):
     normal     one row per agent: Codex, Claude Code, DeepSeek Harness, another one. Its switch lets the agent read
                every project; once that is saved, a button beside it copies what to put into the agent. Below, the
                agent Memorive hands long work to.
     advanced   a row opens: the projects the agent may use (all, or some) and what it may do (a preset). Folded at
                the end: the automation clients may start; the memo-research Skill and custom agents.
     developer  the whole configuration as JSON: every client and permission, and the automation. Taking a client out
                of it deletes it on save. Below, the configuration with full access.
   A client is what Memorive's MCP server knows an agent by (research/workspace/developer_api.py): its name, whether it
   is on, its agent, its projects (['*']: every project, those made later too), library connections and permissions.
   An agent's row is its first client; more clients of one agent, made by earlier versions, are seen in the JSON.
   Changes wait for the settings page's save (participant 'developer-access'); copying acts at once. The fields of
   交给 Agent belong to routes/chat/agents.js, routes/chat/settings-form.js and skill-install.js, which find them by id.
   Publishes Memorive.developerClients (load, save, discard, openClients, inspect) and Memorive.agentAccess (open,
   clients); 'desktop:agent-access-changed' tells the research page the clients each time they are read. */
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
 // The rows: the agent ('' for another one), its name, its icon (24-unit strokes, as the category icons).
 const ROWS=[
   ['codex','Codex','<path d="m8 9-3 3 3 3"/><path d="m16 9 3 3-3 3"/><path d="m14 5-4 14"/>'],
   ['claude-code','Claude Code','<rect x="3" y="5" width="18" height="14" rx="2"/><path d="m7 10 3 2-3 2"/><path d="M12 15h5"/>'],
   ['deepseek-harness','DeepSeek Harness','<circle cx="6" cy="6" r="2"/><circle cx="18" cy="6" r="2"/><circle cx="12" cy="18" r="2"/><path d="M8 6h8"/><path d="m7 8 4 8"/><path d="m17 8-4 8"/>'],
   ['','','<rect x="5" y="8" width="14" height="11" rx="3"/><path d="M12 8V5.5"/><circle cx="12" cy="4.5" r="1"/><path d="M9.5 12.5v2M14.5 12.5v2"/>']];
 const NAMES=Object.fromEntries(ROWS.filter(r=>r[0]).map(([agent,name])=>[agent,name]));
 const FIELDS=['name','enabled','agent','projects','connection_ids','scopes'],SCHEMA='MemoAgentAccess-v1';
 const states={UNAVAILABLE:'历史记录已移除',PAUSED:'已暂停',CANCELLING:'正在取消',QUEUED:'排队中',RUNNING:'执行中',DISPATCHED:'已交给处理流程',COMPLETE:'已完成',ERROR:'失败',CANCELLED:'已取消',INTERRUPTED:'已中断'};
 // data: memo.developer_state; presets: the permission presets (memo.research_settings). drafts: the changed clients by
 // id, 'new:…' for those to add; removed: the saved ones to delete. opened: the agent whose row is open (advanced).
 // code: the JSON as typed in developer mode while it differs from what the drafts give, and whether it is wrong.
 let data=null,presets=[],drafts=new Map(),removed=new Set(),opened=null,automation=null,autoDirty=false,loading=null,
   mode='normal',code={text:null,error:false};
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
 const rowOf=agent=>clients().find(c=>(c.agent||'')===agent)||null;
 const reads=(c,project)=>c.enabled&&(c.projects.includes('*')||c.projects.includes(project));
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

 // The parts of a row. data-focus names the control that has the focus when the table is drawn again.
 function icon(paths){
  const n=el('span','desktop-settings-cat-icon');
  n.setAttribute('aria-hidden','true');
  n.innerHTML=`<svg class="desktop-settings-icon" viewBox="0 0 24 24">${paths}</svg>`;
  return n;
 }
 function switchButton(on,label,focus,flip){
  const b=el('button','switch');
  b.type='button';
  b.dataset.focus=focus;
  b.setAttribute('role','switch');
  b.setAttribute('aria-checked',String(on));
  b.setAttribute('aria-label',label);
  b.addEventListener('click',()=>flip(!on));
  return b;
 }
 function switchRow(label,on,focus,flip){
  const row=el('div','switch-row'),copy=el('span','switch-copy');
  copy.append(label);
  row.append(copy,switchButton(on,label.textContent,focus,flip));
  return row;
 }
 // One choice of a few, as the plan picker of 模型服务与 API. options: [value, label key, tip key].
 function choice(key,options,current,focus,choose){
  const box=el('fieldset','desktop-settings-plan-picker memo-aa-choice'),row=el('div','segmented');
  row.setAttribute('role','radiogroup');
  row.append(...options.map(([value,label,tip])=>{
    const b=el('button','',label);
    b.type='button';
    b.dataset.focus=focus+':'+value;
    b.setAttribute('role','radio');
    b.setAttribute('aria-checked',String(value===current));
    i18n.set(b,tip,null,'tip');
    b.addEventListener('click',()=>choose(value));
    return b;
  }));
  box.append(el('legend','',key),row);
  return box;
 }
 // What goes into the agent's own configuration (its form, or the general one of MCP); the tip then says where.
 function copyButton(c){
  const b=el('button','icon-button desktop-toolbar-icon desktop-toolbar-soft desktop-action-copy');
  b.type='button';
  b.dataset.focus='copy:'+c.agent;
  i18n.set(b,'rs.form.copy',null,'aria-label');
  i18n.set(b,'rs.form.copy',null,'tip');
  b.addEventListener('click',()=>Promise.resolve().then(async()=>{
    const value=await call('memo.developer_config',{client_id:c.id}),
      form=value.forms[c.agent]||{file:'',text:JSON.stringify(value.mcp,null,2)+'\n'};
    copyText(form.text);
    const where='rs.form.where.'+(NAMES[c.agent]?c.agent:'other');
    i18n.set(b,where,{file:form.file},'tip');
  }).catch(fail));
  return b;
 }
 const projectName=id=>data.projects.find(p=>p.id===id)?.name||id;
 // Advanced mode: the projects and permissions of the open row's client.
 function details(c){
  const box=el('div','memo-aa-more'),projects=el('div','memo-rs-group'),agent=c.agent||'',all=c.projects.includes('*');
  const change=value=>{
    put(c.key,{...c,...value});
    render();
  };
  projects.append(el('span','field-label','rs.client.projects'),
    switchRow(el('strong','','aa.all'),all,'all:'+agent,on=>change({projects:on?['*']:data.projects.map(p=>p.id)})));
  // A library connection goes with the project it belongs to.
  if(!all)projects.append(...data.projects.map(p=>switchRow(plain(el('strong'),p.name),c.projects.includes(p.id),'project:'+agent+':'+p.id,
    on=>change(on?{projects:[...c.projects,p.id]}:{projects:c.projects.filter(i=>i!==p.id),
      connection_ids:c.connection_ids.filter(k=>data.connections.find(x=>x.id===k)?.project!==p.id)}))));
  box.append(projects,choice('aa.scopes',presets.map(p=>[p.id,'rs.access.'+p.id,`rs.access.${p.id}.about`]),presetOf(c)?.id,'access:'+agent,
    value=>change({scopes:[...presets.find(p=>p.id===value).scopes]})));
  return box;
 }
 // One agent: its icon and name (in advanced mode a button that opens the row), the copy button once it is saved
 // and on, and its switch. Switched on with no client yet, it gets one that reads every project.
 function row([agent,name,paths]){
  const c=rowOf(agent),line=el('div','switch-row memo-aa-row'),label=name?plain(el('strong'),name):el('strong','','rs.client.agent.other');
  line.dataset.agent=agent;
  let head;
  if(mode==='advanced'){
    head=el('button','memo-aa-open');
    head.type='button';
    head.dataset.focus='open:'+agent;
    head.disabled=!c;
    head.setAttribute('aria-expanded',String(!!c&&opened===agent));
    const about=el('small'),chevron=el('span','desktop-settings-disclosure-icon');
    if(c)about.append(c.projects.includes('*')?el('span','','aa.all'):plain(el('span'),c.projects.map(projectName).join(' · ')),' · ',
      el('span','',presetOf(c)?'rs.access.'+presetOf(c).id:'rs.access.own'));
    chevron.setAttribute('aria-hidden','true');
    chevron.textContent='›';
    head.append(icon(paths),label,about,chevron);
    head.addEventListener('click',()=>{
      opened=opened===agent?null:agent;
      render();
    });
  }else{
    head=el('span','switch-copy');
    head.append(icon(paths),label);
  }
  line.append(head);
  const saved=c&&data.clients.find(s=>s.id===c.key);
  if(saved?.enabled&&!drafts.has(saved.id))line.append(copyButton(saved));
  const flip=switchButton(!!c?.enabled,name||i18n.text('rs.client.agent.other'),'switch:'+agent,on=>{
    if(on&&!c)put('new:'+agent,{name:name||'Agent',enabled:true,agent,projects:['*'],connection_ids:[],scopes:[...presets.find(p=>p.id==='read').scopes]});
    else if(c.key.startsWith('new:')&&!on)drafts.delete(c.key);
    else put(c.key,{...c,enabled:on});
    sync();
    render();
  });
  if(mode==='normal'&&!c)i18n.set(flip,'aa.switch',null,'tip');
  line.append(flip);
  return mode==='advanced'&&c&&opened===agent?[line,details(c)]:[line];
 }
 function render(){
  const list=q('#memo-dev-clients'),focus=list.contains(document.activeElement)?document.activeElement.dataset.focus:null;
  list.replaceChildren(...ROWS.flatMap(row));
  if(focus)list.querySelector(`[data-focus="${CSS.escape(focus)}"]`)?.focus();
  if(mode==='developer')renderCode();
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
    window.dispatchEvent(new CustomEvent('desktop:agent-access-changed',{detail:{clients:data.clients}}));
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
 // Opens the section; for a project, in advanced mode, with the row open of the first agent that reads it.
 async function open({project=null}={}){
   Memorive.app.activate('settings');
   q('.desktop-settings-category[data-category="agent-access"]').click();
   await load();
   const reader=project&&clients().find(c=>reads(c,project));
   if(mode==='advanced'&&reader){
     opened=reader.agent||'';
     render();
   }
   q('#settings-primary').scrollTop=0;
 }
 function init(){
  // A save puts every button of the page back to what it was before.
  Memorive.settingsBridge.registerSaveParticipant('developer-access',{isDirty:dirty,validate:valid,save,discard,afterUnlock:()=>{if(data)render();}});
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
    load().catch(fail);
  });
  view();
  // The desktop service answers once pywebview is ready.
  if(window.pywebview?.api?.call)load().catch(fail);
  else window.addEventListener('pywebviewready',()=>load().catch(fail),{once:true});
 }
 init();   // settings.js, loaded earlier, has published its bridge; the panel's markup is in the page
 Memorive.developerClients=Object.freeze({load,save,discard,openClients:()=>open(),
   inspect:()=>({loaded:!!data,dirty:dirty(),mode,opened,clients:data?.clients.length||0,api_version:data?.api_version})});
 Memorive.agentAccess=Object.freeze({open,clients:()=>data?clients():null});
})();
