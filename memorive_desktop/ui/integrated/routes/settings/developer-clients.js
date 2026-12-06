/* Settings › Research Chat & Connections › Advanced Configuration › Access: the external clients, what each may do (edited in a
   side pane), and the automation they may start. Saved with the page. Publishes Memorive.developerClients. */
(() => {
 'use strict';
 const q=s=>document.querySelector(s),t=s=>Memorive.app?.translate?.(s)||s;
 const call=(m,p={})=>Memorive.service.call(m,p),
   el=(tag,text,cls)=>{
     const n=document.createElement(tag);
     if(text!==null)n.textContent=t(text);
     if(cls)n.className=cls;
     return n;
   };
 const i18n=Memorive.i18n;
 // What a client may do, in the groups its editor shows.
 const groups={
   'rs.client.read':{read:'读取与检索',events:'读取事件'},
   'rs.client.write':{import:'导入资料',draft:'提交知识草稿',export:'导出结果',writeback:'回写笔记',work:'读写项目工作记忆（测试版）'},
   'rs.client.act':{automation:'提交自动化任务',model:'允许模型调用'}};
 const agents={codex:'Codex','claude-code':'Claude Code','deepseek-harness':'DeepSeek Harness'};
 const fields=['name','enabled','agent','projects','connection_ids','scopes'];
 const states={UNAVAILABLE:'历史记录已移除',PAUSED:'已暂停',CANCELLING:'正在取消',QUEUED:'排队中',RUNNING:'执行中',DISPATCHED:'已交给处理流程',COMPLETE:'已完成',ERROR:'失败',CANCELLED:'已取消',INTERRUPTED:'已中断'};
 let data=null,drafts=new Map(),editing=null,pane=null,automation=null,autoDirty=false,loading=false;
 const dirty=()=>drafts.size>0||autoDirty,sync=()=>Memorive.settingsBridge?.syncSaveState();
 function status(text,error=false,scope='clients'){
   const n=q(scope==='clients'?'#memo-dev-status':'#memo-auto-status');
   n.textContent=t(text);
   n.hidden=!text;
   n.dataset.error=String(error);
 }
 const fail=(e,scope='clients')=>status(String(e).includes('REVISION_CONFLICT')?'设置已变化，请重新载入后修改':String(e).includes('CLIENT_DISABLED')?'请先保存并启用此接入':'操作未完成，请检查设置后重试',true,scope);
 function button(label,icon,action){
  const b=el('button',null,'icon-button desktop-toolbar-icon desktop-toolbar-soft desktop-action-'+icon);
  b.type='button';
  b.setAttribute('aria-label',t(label));
  b.dataset.desktopTip=t(label);
  b.addEventListener('click',()=>Promise.resolve(action()).catch(fail));
  return b;
 }
 function checkbox(label,key,checked,onchange){
  const row=el('label',null,'memo-dev-check'),box=el('input',null,'desktop-batch-check');
  box.type='checkbox';
  box.checked=checked;
  box.dataset.value=key;
  box.addEventListener('change',()=>onchange(box.checked));
  row.append(box,el('span',label));
  return row;
 }
 function mark(key,row){
   drafts.set(key,row);
   sync();
   status('');
 }
 function renderClients(){
  const list=q('#memo-dev-clients');
  list.replaceChildren();
  for(const saved of data.clients){
   const c=drafts.get(saved.id)||saved,row=el('div',null,'desktop-settings-control-row memo-dev-client');
   row.dataset.clientId=c.id;
   const text=el('span',null),name=el('strong',c.name);
   name.dataset.desktopNoTranslate='true';
   const about=el('small',null);
   const allowed=el('span',null);
   i18n.set(allowed,Memorive.researchSettings.accessName(c));
   about.append(Object.assign(document.createElement('span'),{textContent:[agents[c.agent]===c.name?'':agents[c.agent],...c.projects.map(id=>data.projects.find(p=>p.id===id)?.name||id)].filter(Boolean).join(' · ')}),' · ',allowed);
   about.firstChild.dataset.desktopNoTranslate='true';
   if(drafts.has(c.id)){
     const wait=el('span',null);
     i18n.set(wait,'rs.client.unsaved');
     about.append(' · ',wait);
   }
   text.append(name,about);
   const actions=el('span',null,'desktop-settings-inline');
   const enabled=el('button',null,'switch');
   enabled.type='button';
   enabled.setAttribute('role','switch');
   enabled.setAttribute('aria-label',t('启用接入')+' · '+c.name);
   enabled.setAttribute('aria-checked',String(c.enabled));
   enabled.onclick=()=>{
     mark(c.id,{...c,enabled:!c.enabled});
     renderClients();
   };
   const edit=button('编辑接入','edit',()=>editClient(c,edit));
   const copy=button('复制接入配置','copy',()=>copyConfig(c));
   copy.disabled=!c.enabled||drafts.has(c.id);
   actions.append(enabled,edit,copy);
   row.append(text,actions);
   list.append(row);
  }
  if(!data.clients.length)list.append(el('p','添加需要接入的本地工具','memo-dev-empty'));
 }
 // A client is edited in a side pane; what is changed waits to be saved with the page.
 function editClient(c=null,origin=q('#memo-dev-add')){
  const id=c?.id||'new',saved=c?data.clients.find(row=>row.id===id):null;
  const value=structuredClone(drafts.get(id)||c||{name:'',enabled:true,agent:'',projects:[Memorive.chat?.inspect().project||'default'],connection_ids:[],scopes:['read','events'],revision:0});
  value.agent??='';
  const change=(key,next)=>{
    value[key]=next;
    mark(id,value);
    renderClients();
    renderForm();
  };
  const part=key=>{
    const box=el('div',null,'memo-rs-group'),title=el('span',null,'field-label');
    i18n.set(title,key);
    box.append(title);
    return box;
  };
  const toggle=(key,item,on)=>change(key,on?[...new Set([...value[key],item])]:value[key].filter(i=>i!==item));
  const {body,actions,pane:opened}=Memorive.researchSettings.openPane(i18n.text(c?'rs.client.edit':'rs.client.new'),origin,
   {name:'client',own:'#settings-save,#settings-revert,#memo-dev-add,#memo-dev-clients .desktop-action-edit',again:()=>editClient(c&&data.clients.find(row=>row.id===id)||null)});
  i18n.set(opened.querySelector('h3'),c?'rs.client.edit':'rs.client.new');
  pane=opened;
  editing=id;
  const name=el('input',null,'field'),nameBox=el('label',null,'field-label'),nameTitle=el('span',null);
  i18n.set(nameTitle,'rs.client.name');
  name.id='memo-dev-name';
  name.maxLength=100;
  name.autocomplete='off';
  name.value=value.name;
  name.oninput=()=>change('name',name.value);
  nameBox.append(nameTitle,name);
  const agent=el('select',null,'select'),agentBox=el('label',null,'field-label'),agentTitle=el('span',null),other=el('option',null);
  i18n.set(agentTitle,'rs.client.agent');
  i18n.set(other,'rs.client.agent.other');
  other.value='';
  agent.append(...Object.entries(agents).map(([key,label])=>new Option(label,key)),other);
  agent.value=value.agent;
  agent.onchange=()=>change('agent',agent.value);
  agentBox.append(agentTitle,agent);
  const projects=part('rs.client.projects'),projectGrid=el('div',null,'memo-dev-grid');
  projectGrid.append(...data.projects.map(p=>checkbox(p.name,p.id,value.projects.includes(p.id),on=>toggle('projects',p.id,on))));
  projects.append(projectGrid);
  const connections=part('rs.client.connections'),connectionGrid=el('div',null,'memo-dev-grid');
  connectionGrid.append(...data.connections.map(k=>checkbox(k.name+' · '+(data.projects.find(p=>p.id===k.project)?.name||k.project),k.id,value.connection_ids.includes(k.id),on=>toggle('connection_ids',k.id,on))));
  if(!data.connections.length){
    const none=el('small',null);
    i18n.set(none,'rs.client.connections.none');
    connectionGrid.append(none);
  }
  connections.append(connectionGrid);
  const allowed=el('div',null,'memo-rs-scopes');
  allowed.append(...Object.entries(groups).map(([key,scopes])=>{
    const box=part(key);
    box.append(...Object.entries(scopes).map(([scope,label])=>checkbox(label,scope,value.scopes.includes(scope),on=>toggle('scopes',scope,on))));
    return box;
  }));
  const form=part('rs.client.forms'),formBody=el('div',null);
  form.append(formBody);
  async function renderForm(){
    const now=drafts.has(id)?null:saved;
    if(!now?.enabled){
      const later=el('small',null);
      i18n.set(later,'rs.client.forms.later');
      return formBody.replaceChildren(later);
    }
    const shown=await formOf(now);
    if(opened.isConnected)formBody.replaceChildren(Memorive.researchSettings.formBlock(shown,now.agent||'other'));
  }
  body.append(nameBox,agentBox,projects,connections,allowed,form);
  if(saved){
    const remove=button('删除接入','trash',async()=>{
      if(!Memorive.controls.confirmAction(remove,'client-'+id,i18n.text('rs.client.delete.sure')))return;
      await call('memo.developer_delete',{client_id:id,expected_revision:saved.revision});
      drafts.delete(id);
      closeEditor();
      sync();
      await load();
    });
    remove.classList.add('memo-rs-delete');
    i18n.set(remove,'rs.client.delete',null,'aria-label');
    i18n.set(remove,'rs.client.delete',null,'tip');
    actions.append(remove);
  }
  opened.addEventListener('desktop:pane-closed',()=>{
    if(pane!==opened)return;
    pane=null;
    editing=null;
    if(id==='new'&&!drafts.get('new')?.name.trim()){
      drafts.delete('new');
      sync();
    }
  });
  renderForm().catch(fail);
  name.focus();
 }
 // For good: the right panel button does not open it anew.
 const closeEditor=()=>{
  if(!pane)return;
  Memorive.research.close();
  Memorive.research.forget();
 };
 function valid(){
  for(const d of drafts.values()){
   if(!d.name.trim()||!d.projects.length||d.connection_ids.some(id=>!d.projects.includes(data.connections.find(c=>c.id===id)?.project)))return false;
  }
  return !autoDirty||(Number.isInteger(automation.max_queued)&&automation.max_queued>=1&&automation.max_queued<=100);
 }
 // What goes into the agent's own configuration: its form, or the general one of MCP.
 async function formOf(c){
   const value=await call('memo.developer_config',{client_id:c.id});
   return value.forms[c.agent]||{format:'json',file:'',text:JSON.stringify(value.mcp,null,2)+'\n'};
 }
 async function copyConfig(c){
   Memorive.researchSettings.copyText((await formOf(c)).text);
   status('已复制');
 }
 function renderAutomation(){
  q('#memo-auto-enabled').setAttribute('aria-checked',String(automation.enabled));
  q('#memo-auto-limit').value=automation.max_queued;
  const list=q('#memo-auto-jobs');
  list.replaceChildren();
  for(const job of data.jobs){
    const row=el('div',null,'desktop-settings-control-row');
    row.append(el('span',data.clients.find(c=>c.id===job.client_id)?.name||'自动化任务'),el('small',states[job.status]||job.status));
    list.append(row);
  }
  if(!data.jobs.length)list.append(el('p','暂无自动化任务','memo-dev-empty'));
 }
 async function load(){
  if(loading)return;
  loading=true;
  try{
    data=await call('memo.developer_state');
    q('#memo-api-version').textContent=`API ${data.api_version} · MCP / ${data.transport}`;
    if(!autoDirty)automation=structuredClone(data.automation);
    renderClients();
    renderAutomation();
  }
  finally{loading=false;}
 }
 async function save(){
  if(!valid())throw Error('CLIENT_SETTINGS_INVALID');
  try{
   for(const [id,d] of [...drafts]){
    const config=Object.fromEntries(fields.map(k=>[k,d[k]??'']));
    await call('memo.developer_save',{config,client_id:id==='new'?null:id,expected_revision:d.revision||0});
    drafts.delete(id);
    if(editing===id)closeEditor();
   }
   if(autoDirty){
     automation=await call('memo.automation_save',{config:{enabled:automation.enabled,max_queued:automation.max_queued},expected_revision:automation.revision});
     autoDirty=false;
   }
   await load();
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
   autoDirty=false;
   closeEditor();
   await load();
   sync();
 }
 const openClients=()=>Memorive.researchSettings.open('advanced','access');
 function init(){
  // A save puts every button of the page back to what it was before.
  Memorive.settingsBridge.registerSaveParticipant('developer-access',{isDirty:dirty,validate:valid,save,discard,afterUnlock:()=>{if(data)renderClients();}});
  q('#memo-dev-add').onclick=()=>editClient();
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
  q('#memo-api-clients-link').onclick=openClients;
  for(const parent of document.querySelectorAll('[data-memo-developer]')){
   for(const event of ['input','change'])parent.addEventListener(event,e=>e.stopPropagation());
  }
  window.addEventListener('desktop:research-settings-tab',e=>{if(e.detail.tab==='access')load().catch(fail);});
  // The desktop service answers once pywebview is ready.
  if(window.pywebview?.api?.call)load().catch(fail);
  else window.addEventListener('pywebviewready',()=>load().catch(fail),{once:true});
 }
 init();   // settings.js, loaded earlier, has published its bridge; the panel's markup is in the page
 Memorive.developerClients=Object.freeze({load,save,discard,openClients,inspect:()=>({loaded:!!data,dirty:dirty(),editing,clients:data?.clients.length||0,api_version:data?.api_version})});
})();

