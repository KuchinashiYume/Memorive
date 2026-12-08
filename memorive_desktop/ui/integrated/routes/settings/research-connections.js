/* The research connections panel in settings: the folders, Obsidian vaults, Zotero libraries and bibliography files a
   project draws on, their previews, imports and exports (memo.connection_*), and what their companions need: what they sent
   to be looked through, and getting them installed. Publishes Memorive.researchConnections. */
(() => {
 'use strict';
 const q=s=>document.querySelector(s),
   make=(tag,text,cls)=>{
     const e=document.createElement(tag);
     if(text!=null)e.textContent=text;
     if(cls)e.className=cls;
     return e;
   };
 const t=s=>Memorive.app?.translate?.(s)||s;
 const call=(m,p={})=>Memorive.service.call(m,p),
   currentProject=()=>Memorive.chat?.inspect().project||'default';
 const names={obsidian:'Obsidian',zotero:'Zotero',folder:'资料文件夹',bibliography:'书目文件'};
 const statusNames={COMPLETE:'已完成',ERROR:'需要处理',PARTIAL:'部分完成',INTERRUPTED:'已中断',QUEUED:'已排队',RUNNING:'处理中',DISPATCHED:'已交给主线',active:'可检索',changed:'来源已更新',unavailable:'来源不可用',SYNCED:'已回写',PROCESSING:'处理中',DEDUPLICATED:'已关联已有文献'};
 const statusLabel=value=>statusNames[value]?t(statusNames[value]):value;
 let data=null,
   connection=null,
   opened=false,
   timer=null,
   busy=false,
   editing=false,
   activeTab='documents',
   refreshSequence=0,
   lastNotice=null;
 const sentSeen=new Set();
 function notice(text,bad=false){
   const e=editing?editor.querySelector('#memo-connection-editor-status'):side?side.said:q('#memo-connection-status');
   if(!e)return;
   lastNotice={text,bad};
   const parts=Array.isArray(text)?text:[text];
   e.textContent=parts.map(v=>statusNames[v]?statusLabel(v):typeof v==='string'?t(v):v).join('');
   e.hidden=!e.textContent;
   e.dataset.error=String(bad);
 }
 function error(e){
   const code=String(e.message||e),errors={CONNECTION_NAME_REQUIRED:'请填写连接名称',CONNECTION_ROOT_INVALID:'请选择资料文件夹',CONNECTOR_SELECTION_REQUIRED:'请选择需要导入的资料',REVISION_CONFLICT:'连接已变化，请重新打开编辑',CONNECTION_CHANGED_REPREVIEW:'连接已变化，请重新预览资料',PREVIEW_CONFLICT:'这批资料已经处理过，请刷新',PREVIEW_SELECTION_INVALID:'请至少勾选一份',BATCH_PLAN_CHANGED:'处理设置变了，请重新预览',BATCH_CONFLICT:'这批资料已经变了，请重新预览',BATCH_ALREADY_COMMITTED:'这批已经提交过',BATCH_SELECTION_INVALID:'请勾选可以处理的资料',SOURCE_IDS_INVALID:'一次最多选 200 篇',VAULT_NOT_OPENED:'这个文件夹还没有用 Obsidian 打开过',COMPANION_FILE_MISSING:'没有找到插件安装文件'};
   const known=Object.keys(errors).find(k=>code.includes(k));
   notice(known?errors[known]:problem(code),true);
 }
 // Why one paper could not be brought in.
 const problems={ATTACHMENT_MISSING:'文件不在本机，请先下载',SOURCE_TOO_LARGE:'文件超过 24 MB',CONNECTOR_FILE_FORMAT_UNSUPPORTED:'不支持这种文件（可用 PDF、Markdown、TXT）',SOURCE_OUTSIDE_VAULT:'文件不在允许的文件夹里，可在编辑连接里添加附件文件夹',SOURCE_ROOT_UNAVAILABLE:'资料文件夹现在打不开',SOURCE_PRIVATE_DIRECTORY:'这个文件在隐藏的文件夹里',SOURCE_LINK_REJECTED:'不读取指向别处的链接',SOURCE_PDF_UNREADABLE:'PDF 损坏，读不出来',PDF_PASSWORD_REQUIRED:'PDF 有密码',PREVIEW_SOURCE_CHANGED:'文件在预览以后变了，请重新加入',DOCUMENT_SOURCE_CHANGED:'来源已变化，请先检查来源更新'};
 const problem=code=>{const key=Object.keys(problems).find(k=>String(code).includes(k));return key?t(problems[key]):String(code);};
 const icons={'选择材料并预览':'import','插件接入':'code','关闭':'close','保存连接':'save','选择文件夹':'folder-open','编辑连接':'edit','查看与导出结果':'preview','以标题提问':'message','查看主线任务':'current-task','交给主线处理':'workflow','处理多篇资料':'workflow','预览处理':'preview','重试未完成资料':'refresh','重试此请求':'refresh','关联本地附件':'file-plus','导入所选资料':'import','导出所选结果':'export','复制配置':'copy','查看并确认':'preview','不加入':'trash','移出项目':'trash','安装到仓库':'import','更新插件':'import','显示安装文件':'folder-open','添加附件文件夹':'file-plus','移除这个文件夹':'cancel'};
 function button(text,fn,cls='soft-button'){
   const kind=icons[text],
     e=make('button',kind?null:t(text),kind?`icon-button desktop-toolbar-icon desktop-toolbar-${kind==='close'?'ghost':'soft'} desktop-action-${kind}`:cls);  // closing is ghost everywhere (ui/LAYOUT.md)
   e.type='button';
   if(kind){
     e.setAttribute('aria-label',t(text));
     e.dataset.desktopTip=t(text);
   }
   e.onclick=async()=>{
     e.disabled=true;
     try{await fn();}catch(err){error(err);}finally{e.disabled=false;}
   };
   return e;
 }
 // The editor is one element: what is opened from a row opens below that row (below gives it), a new connection above the
 // list. The normal mode of the page (research-settings/modes.js) opens it in a side pane: side is the pane's body, its list and its
 // line for what is said while no editor is open.
 const editor=q('#memo-connection-editor');
 let below=()=>null,side=null;
 function placeEditor(row=below()){
   if(side&&editing)side.body.append(editor);
   else if(row)row.after(editor);else q('.memo-connections-layout').before(editor);
 }
 function closeEditor(){
   editing=false;
   placeEditor(null);
   editor.hidden=true;
   editor.replaceChildren();
 }
 function inlinePanel(title,at=()=>null){
   q('#memo-connection-status').textContent='';
   lastNotice=null;
   const d=editor;
   d.replaceChildren();
   d.hidden=false;
   editing=true;
   below=at;
   placeEditor();
   const head=make('header',null,'memo-inline-heading'),
     body=make('div',null,'desktop-settings-form-stack'),
     foot=make('footer',null,'memo-actions'),
     status=make('p',null,'memo-status');
   status.id='memo-connection-editor-status';
   status.setAttribute('role','status');
   status.hidden=true;
   head.append(make('strong',t(title)),button('关闭',closeEditor));
   d.append(head,body,status,foot);
   d.close=closeEditor;
   d.scrollIntoView({block:'nearest'});
   return {d,body,foot};
 }
 function selectTab(value){
   activeTab=value;
   for(const key of ['documents','jobs']){
     const b=q(key==='documents'?'#memo-show-documents':'#memo-show-sync-jobs'),selected=key===value;
     q('#memo-connection-'+key).hidden=!selected;
     b.setAttribute('aria-selected',String(selected));
     b.setAttribute('aria-pressed',String(selected));
     b.tabIndex=selected?0:-1;
   }
 }
 function counts(){
   const id=connection?.id;
   for(const [key,number] of [['documents',data.documents.filter(d=>d.connection_id===id).length],['jobs',data.jobs.filter(j=>j.connection_id===id).length+data.actions.filter(j=>j.connection_id===id).length]])q('[data-count="'+key+'"]').textContent=number;
   selectTab(activeTab);
 }
 function field(label,value='',type='input'){
   const wrap=make('label',null,'field-label'),el=make(type,null,type==='select'?'select':'field');
   wrap.append(make('span',t(label)),el);
   if(type!=='select')el.value=value;
   return {wrap,el};
 }
 function option(select,value,text){
   const o=make('option',t(text));
   o.value=value;
   select.append(o);
 }
 async function refresh(){
  const requestedProject=currentProject(),sequence=++refreshSequence;
  const result=await call('memo.connections_state',{project:requestedProject});
  if(requestedProject!==currentProject()||sequence!==refreshSequence)return data;
  if(data?.project&&data.project!==requestedProject)closeEditor();
  data={...result,project:requestedProject};
  connection=data.connections.find(c=>c.id===connection?.id)||data.connections[0]||null;
  render();
  side?.draw();
  return data;
 }
 function render(){
  const list=q('#memo-connections-list');
  list.replaceChildren();
  for(const c of data.connections){
    const b=button('',async()=>{
      closeEditor();
      connection=c;
      render();
    },'memo-connection-item');
    const sent=data.previews.filter(p=>p.connection_id===c.id).length;
    b.append(make('strong',c.name),make('small',(names[c.provider]?t(names[c.provider]):c.provider)+' · '+t(c.enabled?'已启用':'已暂停')+(sent?' · '+t('有资料待确认'):'')));
    b.setAttribute('aria-current',String(c.id===connection?.id));
    list.append(b);
  }
  const detail=q('#memo-connection-detail');
  if(editing&&!side){
    placeEditor(null);  // its row is made anew
    queueMicrotask(()=>editing&&placeEditor());
  }
  detail.replaceChildren();
  q('#memo-connection-actions').hidden=!connection;
  q('.memo-connection-sidebar').hidden=!data.connections.length;
  q('#memo-connection-import').disabled=!connection?.enabled;
  counts();
  if(!connection){
    q('#memo-connection-documents').replaceChildren(make('div',t('尚未添加资料连接'),'memo-connection-empty'));
    q('#memo-connection-jobs').replaceChildren(make('div',t('暂无导入或处理任务。'),'memo-connection-empty'));
    return;
  }
  detail.append(make('h3',connection.name),make('p',connection.root,'memo-connection-path'));
  const controls=make('div',null,'memo-actions');
  controls.append(make('span',t(connection.writeback?'允许结果回写':'结果回写未启用'),'memo-connection-badge'),button('编辑连接',()=>edit(connection,()=>q('#memo-connection-detail .memo-actions'))),...connection.enabled&&data.documents.some(d=>d.connection_id===connection.id&&d.state==='active'&&d.path)?[button('处理多篇资料',several)]:[],make('span',t(data.desktop_online?'Memo 已连接':'等待 Memo 处理服务'),'memo-connection-badge'));
  detail.append(controls);
  for(const p of data.previews.filter(p=>p.connection_id===connection.id)){
    const row=make('article',null,'memo-connection-row'),actions=make('div',null,'memo-actions');
    row.dataset.preview=p.id;
    row.append(make('h4',t('插件送来的资料，等你确认')),make('p',countsText(p.counts)+' · '+new Date(p.created_at).toLocaleString()));
    actions.append(button('查看并确认',()=>reviewSent(p)),button('不加入',async()=>{
      await call('memo.connection_dismiss',{preview_id:p.id});
      await refresh();
    }));
    row.append(actions);
    detail.append(row);
  }
  const docs=q('#memo-connection-documents');
  docs.replaceChildren();
  const rows=data.documents.filter(d=>d.connection_id===connection.id);
  if(!rows.length)docs.append(make('div',t('当前连接尚未导入资料。'),'memo-connection-empty'));
  for(const d of rows){
    const row=make('article',null,'memo-connection-row');
    row.dataset.document=d.id;
    row.append(make('h4',d.title),make('span',statusLabel(d.state),'memo-connection-badge'));
   row.append(make('p',d.path?d.path:'仅书目信息 · 可重新预览书目并关联附件','memo-connection-path'));
   if(d.processing)row.append(make('p',t('主线处理：')+statusLabel(d.processing.state)+(d.processing.job_id?' · '+d.processing.job_id:'')));
   const actions=make('div',null,'memo-actions');
   if(d.state==='active')actions.append(button('查看与导出结果',()=>outputs(d)),button('以标题提问',async()=>{
     await Memorive.chat.refresh();
     Memorive.app.activate('chat');
     q('#memo-question').value=d.title;
     q('#memo-question').focus();
   }));
   if(d.path&&d.state==='active')actions.append(button(d.processing?'查看主线任务':'交给主线处理',async()=>{
    if(d.processing){
      Memorive.app.activate('inbox');
      return;
    }
    const r=await call('memo.connection_queue',{connection_id:connection.id,source_id:d.id,kind:'process',request_id:crypto.randomUUID()});
    notice('已排队，使用主线已保存的模型与审核设置。');
    await refresh();
   }));
   actions.append(button('移出项目',async()=>{
     await call('memo.connection_remove',{connection_id:d.connection_id,source_ids:[d.id]});
     await refresh();
     notice(t('已移出，原文件没有动。')+' '+d.title);
   }));
    row.append(actions);
    docs.append(row);
  }
  const jobs=q('#memo-connection-jobs');
  jobs.replaceChildren();
  for(const job of data.jobs.filter(j=>j.connection_id===connection.id)){
    const row=make('article',null,'memo-connection-row'),done=job.steps.filter(s=>s.status==='COMPLETE').length;
    row.append(make('h4',statusLabel(job.status)+' · '+done+'/'+job.steps.length),make('p',t('本地导入')+' · '+(job.elapsed_ms??0)+' ms · '+t('模型 API 费用 0')));
   for(const s of job.steps.filter(s=>s.status==='ERROR'))row.append(make('p',[data.documents.find(d=>d.id===s.source_id)?.title,problem(s.error)].filter(Boolean).join(' · '),'memo-connection-warning'));
   if(['PARTIAL','ERROR','INTERRUPTED'].includes(job.status))row.append(button('重试未完成资料',async()=>{
     await call('memo.connection_retry',{job_id:job.id});
     await refresh();
   }));
    jobs.append(row);
  }
  for(const a of data.actions.filter(a=>a.connection_id===connection.id)){
    const row=make('article',null,'memo-connection-row');
    row.append(make('h4',t(a.kind==='ask'?'插件提问':a.kind==='agent'?'Agent 研究':'主线处理')+' · '+statusLabel(a.status)),make('p',a.error||a.question||'从插件或连接页面发起'));
    if(a.result?.job_id)row.append(make('p',a.result.job_id));
    if(['ERROR','INTERRUPTED'].includes(a.status))row.append(button('重试此请求',async()=>{
      await call('memo.connection_action_retry',{action_id:a.id});
      await refresh();
    }));
    jobs.append(row);
  }
  if(!jobs.children.length)jobs.append(make('div',t('暂无导入或处理任务。'),'memo-connection-empty'));
 }
 async function edit(existing,at,kind='obsidian'){
  const m=inlinePanel(existing?'编辑连接':'添加连接',at),
    name=field('连接名称',existing?.name||''),
    provider=field('软件或来源','','select'),
    root=field('允许读取的资料根目录',existing?.root||'');
  for(const [k,v] of Object.entries(names))option(provider.el,k,v);
  provider.el.value=existing?.provider||kind;
  provider.el.disabled=!!existing;
  provider.wrap.hidden=!!side;  // the pane is that of one kind
  root.el.readOnly=true;
  const choose=button('选择文件夹',async()=>{
    const r=await window.pywebview.api.memo_pick_vault();
    if(r.path)root.el.value=r.path;
  });
  choose.disabled=!!existing;
  root.wrap.classList.add('memo-path-control');
  root.wrap.append(choose);
  // The folders the two apps use on this computer, so that nobody has to look for them.
  const found=field('在这台电脑上找到的','','select'),attachments=make('div'),outside=[...existing?.attachment_roots||[]];
  found.wrap.hidden=true;
  let places={};
  const take=place=>{
    root.el.value=place?.path||'';
    if(place&&(!name.el.value||name.el.dataset.taken))Object.assign(name.el,{value:place.name}).dataset.taken='1';
    outside.splice(0,outside.length,...place?.attachments||[]);
    folders();
  };
  function offer(){
    const list=places[provider.el.value]||[];
    found.wrap.hidden=!list.length;
    found.el.replaceChildren();
    for(const p of list)found.el.add(new Option(p.path,p.path));
    found.el.add(new Option(t('其他文件夹'),''));
    root.wrap.hidden=list.length>0;
    take(list[0]);
  }
  found.el.onchange=()=>{
    const place=(places[provider.el.value]||[]).find(p=>p.path===found.el.value);
    root.wrap.hidden=!!place;
    take(place);
  };
  name.el.addEventListener('input',()=>delete name.el.dataset.taken);
  function folders(){
    attachments.hidden=provider.el.value!=='zotero';
    attachments.replaceChildren();
    const line=(path,act)=>{
      const f=field(attachments.children.length?'':'附件放在别处时的文件夹（链接的附件）',path);
      f.el.readOnly=true;
      f.wrap.classList.add('memo-path-control');
      f.wrap.append(act);
      attachments.append(f.wrap);
    };
    for(const path of outside)line(path,button('移除这个文件夹',()=>{
      outside.splice(outside.indexOf(path),1);
      folders();
    }));
    line('',button('添加附件文件夹',async()=>{
      const r=await window.pywebview.api.memo_pick_vault();
      if(r.path&&!outside.includes(r.path))outside.push(r.path);
      folders();
    }));
  }
  const enabled=make('input'),write=make('input');
  enabled.type=write.type='checkbox';
  enabled.checked=existing?.enabled??true;
  write.checked=existing?.writeback??true;
  const a=make('label',null,'switch-row'),b=make('label',null,'switch-row');
  for(const input of [enabled,write]){
    input.className='switch memo-settings-toggle';
    input.setAttribute('role','switch');
  }
  a.append(make('span',t('启用此连接')),enabled);
  b.append(make('span',t('允许插件回写 memo 管理的笔记内容')),write);
  const syncWrite=()=>{
    b.hidden=!['obsidian','zotero'].includes(provider.el.value);
    folders();
  };
  provider.el.addEventListener('change',()=>{
    syncWrite();
    if(!existing)offer();
  });
  syncWrite();
  m.body.append(provider.wrap,found.wrap,name.wrap,root.wrap,attachments,a,b);
  name.el.focus();
  if(!existing){
    places=await window.pywebview.api.memo_companion_places();
    if(m.d.contains(provider.el))offer();
  }
  m.foot.append(button('保存连接',async()=>{
    if(!name.el.value.trim()){
      name.el.focus();
      throw Error('CONNECTION_NAME_REQUIRED');
    }
    if(!root.el.value){throw Error('CONNECTION_ROOT_INVALID');}
    connection=await call('memo.connection_save',{project:currentProject(),name:name.el.value,provider:provider.el.value,root:root.el.value,enabled:enabled.checked,attachment_roots:provider.el.value==='zotero'?outside:[],writeback:['obsidian','zotero'].includes(provider.el.value)&&write.checked,connection_id:existing?.id||null,expected_revision:existing?.revision||0});
    m.d.close();
    await refresh();
    window.dispatchEvent(new Event('desktop:research-connections-changed'));
    if(!existing&&['obsidian','zotero'].includes(connection?.provider))await setup();
    else if(!existing&&side&&connection)await intake();
  },'primary-button'));
 }
 const countsText=c=>[['新资料',c.new],['更新',c.updated],['未变化',c.unchanged],['不能加入',c.blocked]].filter(([,n])=>n).map(([k,n])=>t(k)+' '+n).join(' · ');
 /* The papers of a preview: what bringing each in changes, why one cannot be, and a tick for each. more(item): parts added to its
    row; preview.said, when given, is said beside the tick for all in place of the counts. */
 function review(preview,m,more=()=>[]){
  const checks=new Map(),all=make('label',null,'memo-check'),every=make('input'),list=make('div',null,'memo-connection-preview-list');
  every.type='checkbox';
  all.append(every,make('span',preview.said||countsText(preview.counts)));
  m.body.replaceChildren(all,list);
  const said=()=>{
    const on=[...checks.values()].filter(c=>!c.disabled);
    every.checked=on.length>0&&on.every(c=>c.checked);
    every.indeterminate=!every.checked&&on.some(c=>c.checked);
  };
  every.onchange=()=>{
    for(const c of checks.values())if(!c.disabled)c.checked=every.checked;
    said();
  };
  for(const item of preview.items){
    const row=make('div',null,'memo-connection-preview-item'),check=make('input'),body=make('div'),blocked=item.change==='blocked';
    check.type='checkbox';
    check.disabled=blocked;
    check.checked=item.change==='new'||item.change==='updated';
    check.onchange=said;
    check.setAttribute('aria-label',item.title);
    if(!blocked)checks.set(item.source_id,check);
    const about=[(item.authors||[]).slice(0,3).join(', '),item.year,item.change==='unchanged'?t('已加入，没有变化'):'',item.annotations?.length?t('批注')+' '+item.annotations.length:'',item.note?t('笔记'):item.path?item.path.split(/[\\/]/).pop():blocked?'':t('仅书目 · 尚未关联全文')];
    body.append(make('strong',item.title),make('small',about.filter(Boolean).join(' · ')));
    if(blocked)body.append(make('small',problem(item.problem),'memo-connection-warning'));
    body.append(...more(item));
    row.append(check,body);
    list.append(row);
  }
  said();
  m.d.scrollIntoView({block:'center'});
  return ()=>[...checks].filter(([,c])=>c.checked).map(([id])=>id);
 }
 async function bringIn(preview,chosen,m){
   const selected_ids=chosen();
   if(!selected_ids.length)throw Error('PREVIEW_SELECTION_INVALID');
   const going=call('memo.connection_commit',{preview_id:preview.id,preview_hash:preview.preview_hash,selected_ids});
   m.d.close();
   selectTab('jobs');
   notice(t('正在导入')+' '+selected_ids.length+' '+t('项资料'));
   const r=await going;
   await refresh();
   notice([r.status,' · ',r.steps.length,' ','项资料']);
   if(!side)q('#memo-connection-jobs').scrollIntoView({block:'nearest'});
 }
 async function reviewSent(p){
   const preview=await call('memo.connection_waiting',{preview_id:p.id}),m=inlinePanel('插件送来的资料',()=>q('[data-preview="'+p.id+'"]')),chosen=review(preview,m);
   m.foot.append(button('导入所选资料',()=>bringIn(preview,chosen,m)),button('不加入',async()=>{
     await call('memo.connection_dismiss',{preview_id:p.id});
     m.d.close();
     await refresh();
   }));
 }
 /* Several papers of the connection given to the main line at once: tick them, see what each would take
    (memo.connection_batch_preview: a card kept as it is, a run under way, what is missing, where its models are and what it may
    cost at most), then queue the papers ticked that can run (memo.connection_batch_commit), with the plan the main line has now. */
 const batchStates={reuse:['green','已有卡片，沿用'],running:['blue running','已在处理'],missing:['yellow','缺少条件']},
   stepNames={'01_DOCUMENT_INGEST':'文献导入','02_CHUNK_EMBEDDING':'生成 chunk 向量嵌入','03_CARD_DISTILL':'卡片提炼','04_CARD_CROSS_CHECK':'卡片交叉检查','07_ANALYSIS':'生成分析结果','08_JUDGMENT_CROSS_CHECK':'判断交叉检查'},
   lacks={ORIGINAL_OFFLINE:'原文件现在不在本机',ORIGINAL_CHANGED:'来源已变化，请先检查来源更新',DOCUMENT_SOURCE_CHANGED:'来源已变化，请先检查来源更新',ATTACHMENT_REQUIRED:'仅书目信息，请先关联全文',OCR_MODEL_REQUIRED:'扫描页需要文字识别模型',MODEL_NOT_READY:'还没有可用的模型',TASK_FAILED:'上次处理没有完成，可在任务页重试',TASK_CANCELLED:'上次处理已取消，可在任务页重新开始'};
 const step=id=>t(stepNames[id]||id),
   money=at=>Object.entries(at).map(([code,n])=>n+' '+(code==='CNY'?'RMB':code)).join(' + '),
   costText=c=>Object.keys(c.at_most).length?t('最多约')+' '+money(c.at_most)+(c.unknown_steps.length?' · '+t('其余费用未知'):''):t(c.unknown_steps.length?'费用未知':'不产生 API 费用');
 async function several(){
   const owner=connection,docs=data.documents.filter(d=>d.connection_id===owner.id&&d.state==='active'&&d.path),
     m=inlinePanel('处理多篇资料',()=>q('#memo-connection-detail .memo-actions')),
     chosen=review({said:t('已导入的资料')+' '+docs.length,items:docs.map(d=>({source_id:d.id,title:d.title,path:d.path,change:d.processing?'kept':'new'}))},m);
   m.foot.append(button('预览处理',async()=>{
     const ids=chosen();
     if(!ids.length)throw Error('PREVIEW_SELECTION_INVALID');
     batchShown(await call('memo.connection_batch_preview',{connection_id:owner.id,source_ids:ids}),m);
   }));
 }
 function batchShown(batch,m){
   const checks=new Map(),list=make('div',null,'memo-connection-preview-list'),title=id=>data.documents.find(d=>d.id===id)?.title||'';
   for(const p of batch.papers){
     const row=make('div',null,'memo-connection-preview-item'),body=make('div');
     let lead;
     if(p.status==='ready'){
       lead=make('input');
       lead.type='checkbox';
       lead.checked=true;
       lead.setAttribute('aria-label',title(p.source_id));
       checks.set(p.source_id,lead);
     }else{
       const [tone,word]=batchStates[p.status];
       lead=make('span',null,'status-dot '+tone);
       lead.setAttribute('role','img');
       lead.setAttribute('aria-label',t(word));
       lead.dataset.desktopTip=t(word);
     }
     body.append(make('strong',title(p.source_id)));
     for(const x of p.missing||[])body.append(make('small',t(lacks[x.code]||x.code)+(x.step?Memorive.i18n.marks().colon+step(x.step):''),'memo-connection-warning'));
     if(p.status==='ready')body.append(make('small',[p.models.length?p.models.map(x=>step(x.step)+' → '+(x.where==='auto'?t('另一家的模型，运行时选定'):x.service)).join(' · '):t('全部在本机运行'),costText(p.cost)].join(' · ')));
     row.append(lead,body);
     list.append(row);
   }
   const c=batch.counts,line=[['可以处理',c.ready],['沿用',c.reuse],['处理中',c.running],['缺少条件',c.missing]].filter(([,n])=>n).map(([k,n])=>t(k)+' '+n);
   if(Object.keys(batch.cost.at_most).length)line.push(t('合计最多约')+' '+money(batch.cost.at_most));
   if(batch.cost.papers_unknown)line.push(t('费用未知')+' '+batch.cost.papers_unknown);
   m.body.replaceChildren(make('p',line.join(' · ')),list);
   m.foot.replaceChildren(c.ready?button('处理所选资料',async()=>{
     const ids=[...checks].filter(([,x])=>x.checked).map(([id])=>id);
     if(!ids.length)throw Error('PREVIEW_SELECTION_INVALID');
     const r=await call('memo.connection_batch_commit',{batch_id:batch.id,batch_hash:batch.batch_hash,source_ids:ids});
     m.d.close();
     selectTab('jobs');
     await refresh();
     notice(t('已排队')+' '+r.queued.length+(r.skipped.length?' · '+t('未排队')+' '+r.skipped.length:''));
   },'primary-button'):make('p',t('没有可以处理的资料'),'memo-status'));
 }
 /* What a companion sent a moment ago is shown at once: the reader has just asked for it there. */
 async function showSent(){
   const {waiting}=await window.pywebview.api.memo_companions_ready(),fresh=waiting.find(w=>w.age_seconds<180&&!sentSeen.has(w.id));
   for(const w of waiting)sentSeen.add(w.id);
   if(opened&&!editing&&waiting.length)await refresh();
   if(!fresh||editing)return;
   Memorive.researchSettings.open('advanced','sources');
   const projects=q('#memo-settings-project');
   if(currentProject()!==fresh.project){
     projects.value=fresh.project;
     await projects.onchange({target:projects});
   }
   connection={id:fresh.connection_id};
   await refresh();
   if(connection?.id===fresh.connection_id)await reviewSent(fresh);
 }
 async function intake(){
  if(!connection?.enabled)throw Error('请先启用连接');
  const owner=connection;
  const selected=await window.pywebview.api.memo_pick_materials();
  if(!selected.paths?.length||connection?.id!==owner.id)return;
  const bibliography=selected.paths.find(p=>/\.(ris|bib|bibtex|xml)$/i.test(p));
  if(bibliography&&selected.paths.length!==1)throw Error('书目文件请单独预览，再逐条关联附件');
  const params={connection_id:owner.id,...(bibliography?{bibliography}:{paths:selected.paths})};
  let preview=await call('memo.connection_preview',params);
  const mapping={};
  if(connection?.id!==owner.id)return;
  const m=inlinePanel('预览导入资料',()=>q('#memo-connection-actions'));
  let chosen;
  function show(){
    chosen=review(preview,m,item=>[
      ...item.attachment_suggestions?.length?[make('small',t('书目中的附件提示')+Memorive.i18n.marks().colon+item.attachment_suggestions.join(Memorive.i18n.marks().semicolon))]:[],
      ...bibliography?[button('关联本地附件',async()=>{
        const r=await window.pywebview.api.memo_pick_materials();
        if(r.paths?.[0]){
          mapping[item.source_key]=r.paths[0];
          preview=await call('memo.connection_preview',{...params,attachment_map:mapping});
          show();
        }
      })]:[]]);
  }
  show();
  m.foot.append(button('导入所选资料',()=>bringIn(preview,chosen,m)));
 }
 async function outputs(d){
   const owner=connection;
   const r=await call('memo.connection_outputs',{connection_id:owner.id,source_id:d.id}),
     m=inlinePanel(d.title,()=>q('[data-document="'+d.id+'"]')),
     checks=[];
   for(const item of r.items.filter(i=>!i.empty)){
     const label=make('label',null,'memo-check'),input=make('input');
     input.type='checkbox';
     input.checked=true;
     label.append(input,make('span',item.title));
     m.body.append(label);
     checks.push([input,item.id]);
     const details=make('details');
     details.append(make('summary',t('预览内容')),make('pre',item.markdown));
     m.body.append(details);
   }
   if(!checks.length)m.body.append(make('div',t('暂无可导出的结果'),'memo-connection-empty'));
   m.foot.append(button('导出所选结果',async()=>{
     const out=await call('memo.connection_export',{connection_id:owner.id,source_id:d.id,output_ids:checks.filter(([c])=>c.checked).map(([,id])=>id)});
     m.body.append(make('p',out.path,'memo-connection-path'));
     notice('结果已导出');
   },'primary-button'));
 }
 async function setup(){
   const owner=connection,companion=['obsidian','zotero'].includes(owner.provider),
     [config,state]=await Promise.all([window.pywebview.api.memo_agent_config(),companion?window.pywebview.api.memo_companion_state({connection_id:owner.id}):null]);
   if(connection?.id!==owner?.id)return;
   const m=inlinePanel('插件接入',()=>q('#memo-connection-actions'));
   if(companion){
     const said=owner.provider==='zotero'?'在 Zotero 的「工具 → 插件」里点右上角的齿轮，选「从文件安装插件」，用下面的安装文件。装好后右侧栏会多出 Memo 一栏，会自动连到这里。'
       :!state.installed?'插件会装进这个仓库的 .obsidian 文件夹，仓库里的笔记和其他插件不动。'
       :state.installed===state.shipped?'仓库里已经是这个版本。没有启用的话，在 Obsidian 的「设置 → 第三方插件」里启用 Memorive Companion，点左侧的书本图标打开面板，会自动连到这里。'
       :'仓库里的插件是旧版本，可以更新。更新后请重新载入一次 Obsidian。';
     const line=make('div',null,'memo-actions');
     m.body.append(make('p',t(said)));
     if(owner.provider==='zotero')line.append(button('显示安装文件',()=>window.pywebview.api.memo_companion_reveal({})));
     else if(state.installed!==state.shipped)line.append(button(state.installed?'更新插件':'安装到仓库',async()=>{
       await window.pywebview.api.memo_companion_install({connection_id:owner.id});
       await setup();
       notice('已装好');
     }));
     line.append(make('span',t('插件版本')+' '+state.shipped+(state.installed&&state.installed!==state.shipped?' · '+t('仓库里')+' '+state.installed:''),'memo-connection-badge'));
     m.body.append(line);
   }
   const rows=[['Memorive 工具',config.helper||config.mcpServers?.memo?.command||''],['研究工作区',config.workspace||''],['连接 ID',owner.id],[names[owner.provider]||'插件',owner.provider==='obsidian'?config.obsidian_plugin:owner.provider==='zotero'?config.zotero_plugin:'']];
   const byHand=make('details',null,'memo-settings-details');
   const head=make('summary',null,'desktop-settings-disclosure'),sign=make('span','›','desktop-settings-disclosure-icon');
   sign.setAttribute('aria-hidden','true');
   head.append(make('span',t('手动填写时用')),sign);
   byHand.append(head);
   byHand.open=!companion;
   for(const [label,value] of rows){
     if(!value)continue;
     const f=field(label,value);
     f.el.readOnly=true;
     f.el.dataset.desktopNoTranslate='';
     byHand.append(f.wrap);
   }
   m.body.append(byHand);
   const text=rows.filter(([,v])=>v).map(([k,v])=>t(k)+': '+v).join('\n');
   byHand.append(button('复制配置',async()=>{
     if(navigator.clipboard?.writeText)await navigator.clipboard.writeText(text);else{
       const a=make('textarea');
       a.value=text;
       m.body.append(a);
       a.select();
       if(!document.execCommand('copy'))throw Error('复制失败');
       a.remove();
     }
     notice('已复制');
   }));
 }

 // The normal mode of the page: the connections of one kind, and connecting another, in a side pane.
 async function openKind(kind,origin){
   if(editing)closeEditor();
   const title=kind==='folder'?t('资料文件夹'):names[kind],
     {body,pane}=Memorive.researchSettings.openPane(title,origin,{name:kind,own:'#memo-rs-sources',again:()=>openKind(kind,origin).catch(error)}),
     list=make('div'),said=make('p',null,'memo-rs-status'),buttons=make('div',null,'memo-rs-buttons');
   said.setAttribute('role','status');
   list.hidden=buttons.hidden=said.hidden=true;
   const act=(key,fn)=>{
     const b=make('button',null,'soft-button');
     b.type='button';
     Memorive.i18n.set(b,key);
     b.onclick=()=>fn();
     return b;
   };
   buttons.append(act('rs.source.add',()=>edit(null,()=>null,kind).catch(error)),act('rs.source.manage',()=>Memorive.researchSettings.open('advanced','sources')));
   body.append(list,buttons,said);
   const own=side={body,said,draw(){
     const rows=data.connections.filter(c=>c.provider===kind);
     list.replaceChildren(...rows.map(c=>{
       const row=make('div',null,'memo-rs-source'),words=make('span'),name=make('strong',c.name),place=make('small',c.root),actions=make('span',null,'desktop-settings-inline');
       name.dataset.desktopNoTranslate=place.dataset.desktopNoTranslate='true';
       words.append(name,place);
       const on=(label,fn)=>button(label,()=>{
         closeEditor();
         connection=c;
         return fn();
       });
       if(c.enabled)actions.append(on('选择材料并预览',intake));
       if(kind!=='folder')actions.append(on('插件接入',setup));
       row.append(words,actions);
       return row;
     }));
     list.hidden=buttons.hidden=!rows.length;
   }};
   pane.addEventListener('desktop:pane-closed',()=>{
     if(side!==own)return;
     side=null;
     if(editing)closeEditor();
   });
   await refresh();
   if(side===own&&!data.connections.some(c=>c.provider===kind))await edit(null,()=>null,kind);
 }
 function open(){Memorive.researchSettings.open('advanced','sources');}
 function close(){opened=false;}
 if(!q('#memo-connections-panel'))return;
 window.addEventListener('desktop:research-settings-tab',e=>{
   opened=e.detail.tab==='sources';
   if(opened)refresh().catch(error);
 });
 q('#memo-connection-new').onclick=()=>edit().catch(error);
 q('#memo-connection-import').onclick=()=>intake().catch(error);
 q('#memo-connection-refresh').onclick=async()=>{
   try{
     const r=await call('memo.connection_refresh',{connection_id:connection.id});
     await refresh();
     notice(t('已重新读取')+' '+r.changed.length+' · '+t('不可用')+' '+r.missing.length);
   }catch(e){error(e);}
 };
 q('#memo-connection-setup').onclick=()=>setup().catch(error);
 for(const [id,key] of [['#memo-show-documents','documents'],['#memo-show-sync-jobs','jobs']]){
   const tab=q(id);
   tab.onclick=()=>selectTab(key);
   tab.onkeydown=e=>{
     if(['ArrowLeft','ArrowRight','Home','End'].includes(e.key)){
       e.preventDefault();
       const next=e.key==='Home'?'documents':e.key==='End'?'jobs':activeTab==='documents'?'jobs':'documents';
       selectTab(next);
       q(next==='documents'?'#memo-show-documents':'#memo-show-sync-jobs').focus();
     }
   };
 }
 const helpCopy='添加 Obsidian、Zotero、资料文件夹或书目来源后，用导入图标选择材料，或在 Obsidian、Zotero 的插件里直接加入。插件一次送来很多资料时，在这里看过再确认。资料与结果显示已导入资料及导出内容；导入与任务显示进度、失败和重试。已加入的资料改动后会自动重新读取。仅读取你选择的材料；回写只修改 Memo 管理的笔记内容。';
 Memorive.settingsControls?.help(q('#memo-connections-help'),'连接与同步帮助',helpCopy);

 window.addEventListener('desktop:connections-waiting',()=>showSent().catch(()=>{}));
 // A moment after the window opened: the companions are answered from then on, and what one sent before is shown.
 const ready=()=>setTimeout(()=>showSent().catch(()=>{}),3000);
 if(window.pywebview?.api)ready();else window.addEventListener('pywebviewready',ready,{once:true});

 timer=setInterval(()=>{
   if(opened&&q('#memo-connections-panel').getClientRects().length&&!busy&&!editing)refresh().catch(error);
 },2500);
 new MutationObserver(()=>{if(opened&&data){
   render();
   if(lastNotice)notice(lastNotice.text,lastNotice.bad);
 }}).observe(document.documentElement,{attributes:true,attributeFilter:['lang']});
 Memorive.researchConnections={open,close,refresh,openKind:(kind,origin)=>openKind(kind,origin).catch(error),inspect:()=>({opened,connection_id:connection?.id,document_count:data?.documents.length||0,activeTab,editing})};
})();

