/* Settings › Agent 接入 (#memo-agent-access-page): how agents work with Memorive, in two parts.
     接入 Memorive   the clients: the agents allowed to read and write projects through Memorive's MCP server. Each is a card
                     that opens in place, as those of 模型服务与 API do: switched on or off, its name and agent, the projects and
                     library connections it may use, what it may do (a preset, or switch by switch), and the configuration
                     to put into the agent. Below them, folded, the automation clients may start and the configuration with
                     full access.
     交给 Agent      the agent Memorive hands long work to and the memo-research Skill: fields of routes/chat/agents.js,
                     routes/chat/settings-form.js and skill-install.js, which find them by id.
   Changes wait for the settings page's save (participant 'developer-access'); deleting and copying act at once.
   Publishes Memorive.developerClients (load, save, discard, openClients, inspect) and Memorive.agentAccess (open, clients);
   'desktop:agent-access-changed' tells the research page the clients each time they are read. */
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
 // What a client may do, in the groups its card shows.
 const groups={
   'rs.client.read':{read:'读取与检索',events:'读取事件'},
   'rs.client.write':{import:'导入资料',draft:'提交知识草稿',export:'导出结果',writeback:'回写笔记',work:'读写项目工作记忆（测试版）'},
   'rs.client.act':{automation:'提交自动化任务',model:'允许模型调用'}};
 const agents={codex:'Codex','claude-code':'Claude Code','deepseek-harness':'DeepSeek Harness'};
 const fields=['name','enabled','agent','projects','connection_ids','scopes'];
 const states={UNAVAILABLE:'历史记录已移除',PAUSED:'已暂停',CANCELLING:'正在取消',QUEUED:'排队中',RUNNING:'执行中',DISPATCHED:'已交给处理流程',COMPLETE:'已完成',ERROR:'失败',CANCELLED:'已取消',INTERRUPTED:'已中断'};
 // data: memo.developer_state; presets: the permission presets (memo.research_settings). drafts: the changed clients by id,
 // 'new' for the one being added. opened: the card shown open; own: the cards whose permissions are set switch by switch;
 // project: the one a new client is for, when the page was opened for a project.
 let data=null,presets=[],drafts=new Map(),opened=null,own=new Set(),automation=null,autoDirty=false,loading=null,project=null;
 const dirty=()=>drafts.size>0||autoDirty,sync=()=>Memorive.settingsBridge?.syncSaveState();
 function status(text,error=false,scope='clients'){
   const n=q(scope==='clients'?'#memo-dev-status':'#memo-auto-status');
   n.textContent=t(text);
   n.hidden=!text;
   n.dataset.error=String(error);
 }
 const fail=(e,scope='clients')=>status(String(e).includes('REVISION_CONFLICT')?'设置已变化，请重新载入后修改':String(e).includes('CLIENT_DISABLED')?'请先保存并启用此接入':'操作未完成，请检查设置后重试',true,scope);
 function iconButton(key,icon,action){
  const b=el('button','icon-button desktop-toolbar-icon desktop-toolbar-soft desktop-action-'+icon);
  b.type='button';
  i18n.set(b,key,null,'aria-label');
  i18n.set(b,key,null,'tip');
  b.addEventListener('click',()=>Promise.resolve(action(b)).catch(fail));
  return b;
 }
 // A switch row; get() says whether it is on, set(on) is told the new state.
 function switchRow(label,get,set){
  const row=el('div','switch-row'),copy=el('span','switch-copy'),button=el('button','switch');
  button.type='button';
  button.setAttribute('role','switch');
  button.setAttribute('aria-checked',String(get()));
  button.setAttribute('aria-label',label.textContent);
  button.addEventListener('click',()=>{
    const on=!get();
    button.setAttribute('aria-checked',String(on));
    set(on);
  });
  copy.append(label);
  row.append(copy,button);
  return row;
 }
 // One choice of a few, as the plan picker of 模型服务与 API. options: [value, label element, tip key or null].
 function choice(key,options,current,choose){
  const box=el('fieldset','desktop-settings-plan-picker memo-aa-choice'),legend=el('legend','',key),row=el('div','segmented');
  row.setAttribute('role','radiogroup');
  const draw=()=>{for(const b of row.children)b.setAttribute('aria-checked',String(b.dataset.value===current()));};
  row.append(...options.map(([value,label,tip])=>{
    const b=el('button');
    b.type='button';
    b.setAttribute('role','radio');
    b.dataset.value=value;
    b.append(label);
    if(tip)i18n.set(b,tip,null,'tip');
    b.addEventListener('click',()=>{
      choose(value);
      draw();
    });
    return b;
  }));
  draw();
  box.append(legend,row);
  box.draw=draw;
  return box;
 }
 const group=key=>{
  const box=el('div','memo-rs-group');
  box.append(el('span','field-label',key));
  return box;
 };

 const sameScopes=(a,b)=>a.length===b.length&&a.every(s=>b.includes(s));
 const presetOf=c=>presets.find(p=>sameScopes(p.scopes,c.scopes))||null;
 // What a client may do, as the presets call it.
 const accessName=c=>{const preset=presetOf(c);return preset?'rs.access.'+preset.id:'rs.access.own';};
 const projectName=id=>data.projects.find(p=>p.id===id)?.name||id;
 const forProject=c=>c.enabled&&c.projects.includes(project||Memorive.chat?.inspect().project||'default');

 // What goes into the agent's own configuration (its form, or the general one of MCP), where it goes, and a copy button.
 async function formOf(c){
   const value=await call('memo.developer_config',{client_id:c.id});
   return value.forms[c.agent]||{format:'json',file:'',text:JSON.stringify(value.mcp,null,2)+'\n'};
 }
 function formBlock(shown,agent){
  const block=el('div','memo-rs-form'),line=el('div','memo-rs-line'),copy=el('button','icon-button desktop-toolbar-icon desktop-toolbar-soft desktop-action-copy');
  copy.type='button';
  i18n.set(copy,'rs.form.copy',null,'aria-label');
  i18n.set(copy,'rs.form.copy',null,'tip');
  copy.addEventListener('click',()=>{
    copyText(shown.text);
    i18n.set(copy,'rs.form.copied',null,'tip');
  });
  line.append(el('span','','rs.form.where.'+(agent in agents?agent:'other'),{file:shown.file}),copy);
  block.append(line,plain(el('pre'),shown.text));
  return block;
 }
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

 // One client as a card: its summary (state dot, name, agent · projects · what it may do) opens what can be changed.
 function card(saved){
  const id=saved?.id||'new',now=()=>drafts.get(id)||saved;
  const box=el('article','desktop-settings-api-card memo-aa-card'),head=el('button','desktop-settings-api-summary'),
    dot=el('span','status-dot'),words=el('span'),name=el('strong'),about=el('small'),more=el('span'),
    detail=el('div','desktop-settings-api-detail'),inner=el('div','desktop-settings-api-detail-inner');
  box.dataset.clientId=id;
  head.type='button';
  head.setAttribute('aria-expanded','false');
  detail.setAttribute('aria-hidden','true');
  words.append(name,about);
  head.append(dot,words,more);
  head.addEventListener('click',()=>show(opened===id?null:id));
  detail.append(inner);
  box.append(head,detail);
  function summarize(){
    const c=now(),waiting=drafts.has(id);
    dot.className='status-dot '+(waiting?'yellow':c.enabled?'green':'neutral');
    i18n.set(dot,waiting?'rs.client.unsaved':c.enabled?'rs.agent.on':'rs.agent.off',null,'tip');
    name.replaceChildren(c.name.trim()?plain(el('span'),c.name):el('span','','rs.client.new'));
    const parts=plain(el('span'),[agents[c.agent]===c.name?'':agents[c.agent],...c.projects.map(projectName)].filter(Boolean).join(' · '));
    about.replaceChildren(parts,' · ',el('span','',accessName(c)));
    forms().catch(fail);
  }
  const change=(key,value)=>{
    drafts.set(id,{...now(),[key]:value});
    sync();
    status('');
    summarize();
  };
  const toggle=(key,item,on)=>change(key,on?[...new Set([...now()[key],item])]:now()[key].filter(i=>i!==item));

  const enabled=switchRow(el('strong','','aa.enabled'),()=>now().enabled,on=>change('enabled',on));
  const nameBox=el('label','field-label'),nameField=el('input','field');
  nameField.maxLength=100;
  nameField.autocomplete='off';
  nameField.value=now().name;
  nameField.addEventListener('input',()=>change('name',nameField.value));
  nameBox.append(el('span','','rs.client.name'),nameField);
  // The name follows the agent chosen while it is an agent's name.
  const agent=choice('rs.client.agent',[...Object.entries(agents).map(([value,label])=>[value,plain(el('span'),label),null]),['',el('span','','rs.client.agent.other'),null]],
    ()=>now().agent,value=>{
      const c=now(),follows=!c.name.trim()||Object.values(agents).includes(c.name);
      if(follows&&agents[value])nameField.value=agents[value];
      drafts.set(id,{...c,agent:value,name:follows&&agents[value]?agents[value]:c.name});
      sync();
      summarize();
    });
  const projects=group('rs.client.projects');
  projects.append(...data.projects.map(p=>switchRow(plain(el('strong'),p.name),()=>now().projects.includes(p.id),on=>{
    // A connection goes with the project it belongs to.
    if(!on)drafts.set(id,{...now(),connection_ids:now().connection_ids.filter(k=>data.connections.find(c=>c.id===k)?.project!==p.id)});
    toggle('projects',p.id,on);
    drawConnections();
  })));
  const connections=group('rs.client.connections');
  function drawConnections(){
    const mine=data.connections.filter(k=>now().projects.includes(k.project));
    connections.hidden=!mine.length;
    connections.replaceChildren(connections.firstChild,...mine.map(k=>switchRow(plain(el('strong'),k.name+' · '+projectName(k.project)),
      ()=>now().connection_ids.includes(k.id),on=>toggle('connection_ids',k.id,on))));
  }
  drawConnections();
  // What it may do: a preset, or each permission by its switch.
  const scopes=el('div','memo-aa-scopes');
  for(const [key,items]of Object.entries(groups)){
    scopes.append(el('small','',key));
    for(const [scope,label]of Object.entries(items)){
      const words=el('strong');
      words.textContent=t(label);
      const row=switchRow(words,()=>now().scopes.includes(scope),on=>{
        toggle('scopes',scope,on);
        access.draw();
      });
      row.dataset.scope=scope;
      scopes.append(row);
    }
  }
  const preset=()=>own.has(id)?'own':presetOf(now())?.id||'own';
  const access=choice('aa.scopes',[...presets.map(p=>[p.id,el('span','','rs.access.'+p.id),`rs.access.${p.id}.about`]),['own',el('span','','rs.access.own'),null]],preset,value=>{
    if(value==='own')own.add(id);
    else{
      own.delete(id);
      change('scopes',[...presets.find(p=>p.id===value).scopes]);
      for(const b of scopes.querySelectorAll('.switch'))b.setAttribute('aria-checked',String(now().scopes.includes(b.closest('.switch-row').dataset.scope)));
    }
    scopes.hidden=preset()!=='own';
  });
  scopes.hidden=preset()!=='own';
  // The configuration for the agent: there once the client is saved and switched on.
  const form=el('details','desktop-settings-local-model-advanced memo-settings-details memo-aa-form'),formHead=el('summary','desktop-settings-disclosure'),
    formIcon=el('span','desktop-settings-disclosure-icon'),formBody=el('div','memo-settings-disclosure-body');
  formIcon.setAttribute('aria-hidden','true');
  formIcon.textContent='›';
  formHead.append(el('span','','rs.client.forms'),formIcon);
  form.append(formHead,formBody);
  async function forms(){
    const ready=saved?.enabled&&!drafts.has(id);
    if(!ready)return formBody.replaceChildren(el('small','','rs.client.forms.later'));
    if(!form.open||formBody.querySelector('.memo-rs-form'))return;
    const shown=await formOf(saved);
    if(form.isConnected&&!drafts.has(id))formBody.replaceChildren(formBlock(shown,saved.agent));
  }
  form.addEventListener('toggle',()=>forms().catch(fail));
  const foot=el('div','memo-aa-foot');
  if(saved){
    const remove=iconButton('rs.client.delete','trash',async b=>{
      if(!Memorive.controls.confirmAction(b,'client-'+id,i18n.text('rs.client.delete.sure')))return;
      await call('memo.developer_delete',{client_id:id,expected_revision:saved.revision});
      drafts.delete(id);
      sync();
      await load();
    });
    remove.classList.add('memo-rs-delete');
    foot.append(remove);
  }else foot.append(iconButton('aa.drop','close',()=>{
    drafts.delete('new');
    opened=null;
    sync();
    render();
  }));
  inner.append(enabled,nameBox,agent,projects,connections,access,scopes,form,foot);
  box.showForm=()=>{form.open=true;};
  summarize();
  return box;
 }
 // One card open at a time, as on 模型服务与 API.
 function show(id){
  opened=id;
  for(const box of q('#memo-dev-clients').children){
    const open=box.dataset.clientId===id,head=box.querySelector('.desktop-settings-api-summary');
    head.setAttribute('aria-expanded',String(open));
    head.nextElementSibling.setAttribute('aria-hidden',String(!open));
    head.lastElementChild.textContent=open?'详情⌃':'详情⌄';
  }
 }
 function render(formToo=false){
  const list=q('#memo-dev-clients'),adding=drafts.get('new');
  list.replaceChildren(...(adding?[card(null)]:[]),...data.clients.map(card));
  if(!list.children.length)list.append(el('p','memo-dev-empty','aa.none'));
  if(opened&&!list.querySelector(`[data-client-id="${opened}"]`))opened=null;
  show(opened);
  if(formToo)list.querySelector(`[data-client-id="${opened}"]`)?.showForm();
 }
 function add(){
  if(!drafts.has('new')){
    const value={name:'',enabled:true,agent:'',projects:[project||Memorive.chat?.inspect().project||'default'],connection_ids:[],scopes:['read','events'],revision:0};
    if(!data.projects.some(p=>p.id===value.projects[0]))value.projects=[data.projects[0]?.id].filter(Boolean);
    drafts.set('new',value);
    sync();
  }
  opened='new';
  render();
  q('#memo-dev-clients [data-client-id="new"] input')?.focus();
 }
 function valid(){
  for(const d of drafts.values()){
   if(!d.name.trim()||!d.projects.length||d.connection_ids.some(id=>!d.projects.includes(data.connections.find(c=>c.id===id)?.project)))return false;
  }
  return !autoDirty||(Number.isInteger(automation.max_queued)&&automation.max_queued>=1&&automation.max_queued<=100);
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
    data=state;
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
  let added=null;
  try{
   for(const [id,d] of [...drafts]){
    const config=Object.fromEntries(fields.map(k=>[k,d[k]??'']));
    const kept=await call('memo.developer_save',{config,client_id:id==='new'?null:id,expected_revision:d.revision||0});
    drafts.delete(id);
    if(id==='new')added=kept.id;
   }
   if(autoDirty){
     automation=await call('memo.automation_save',{config:{enabled:automation.enabled,max_queued:automation.max_queued},expected_revision:automation.revision});
     autoDirty=false;
   }
   own.clear();
   // A client just added shows the configuration to put into its agent.
   if(added)opened=added;
   await load();
   if(added)render(true);
   status('');
   status('',false,'automation');
   return {status:'PASS'};
  }catch(e){
    fail(e,autoDirty?'automation':'clients');
    throw e;
  }finally{sync();}
 }
 async function discard(){
   drafts.clear();
   own.clear();
   autoDirty=false;
   await load();
   sync();
 }
 // Opens the section; for a project with no client switched on, with a new card for it.
 async function open({project:wanted=null,add:adding=false}={}){
   project=wanted;
   Memorive.app.activate('settings');
   q('.desktop-settings-category[data-category="agent-access"]').click();
   await load();
   const mine=data.clients.find(forProject);
   if(adding&&!mine)add();
   else if(mine){
     opened=mine.id;
     render();
     q(`#memo-dev-clients [data-client-id="${opened}"]`)?.scrollIntoView({block:'start'});
   }
 }
 function init(){
  // A save puts every button of the page back to what it was before.
  Memorive.settingsBridge.registerSaveParticipant('developer-access',{isDirty:dirty,validate:valid,save,discard,afterUnlock:()=>{if(data)render();}});
  q('#memo-dev-add').onclick=()=>{if(data)add();};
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
  q('#memo-dev-refresh').onclick=()=>Memorive.controls.busy(q('#memo-dev-refresh'),load).catch(fail);
  q('#memo-api-sdk').onclick=()=>window.pywebview.api.open_developer_sdk().catch(fail);
  q('#memo-api-clients-link').onclick=()=>open();
  // The fields of this page belong to its own participants and to the research one, not to the settings page's draft.
  for(const event of ['input','change'])page.addEventListener(event,e=>e.stopPropagation());
  window.addEventListener('desktop:settings-category-changed',e=>{
    if(e.detail.category==='agent-access')load().catch(fail);
    else project=null;
  });
  // The desktop service answers once pywebview is ready.
  if(window.pywebview?.api?.call)load().catch(fail);
  else window.addEventListener('pywebviewready',()=>load().catch(fail),{once:true});
 }
 init();   // settings.js, loaded earlier, has published its bridge; the panel's markup is in the page
 Memorive.developerClients=Object.freeze({load,save,discard,openClients:()=>open(),inspect:()=>({loaded:!!data,dirty:dirty(),opened,clients:data?.clients.length||0,api_version:data?.api_version})});
 Memorive.agentAccess=Object.freeze({open,clients:()=>data?.clients||null});
})();
