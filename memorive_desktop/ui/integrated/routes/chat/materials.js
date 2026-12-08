/* The materials of a research conversation or project: adding files or library items, the material list and a
   material's preview with its records (notes, importance, bibliography), removing materials, taking a file added to the
   conversation into the library, and the index. Part of Memorive.chatPage (base.js). */
(() => {
  'use strict';
  const chat=Memorive.chatPage,
    {q,t,create,call,errors,status,fail,button,route,dialog,field,option,changeThread,openMenu,blocked}=chat;
  // A material's records as sections on one level, each closed and showing its gist in grey: the person's notes and
  // citation records (how many, the latest note), importance (its value), the bibliography (year and journal) and
  // the history of changes. Returns the gist line under the title and the sections.
  async function materialMetadata(a){
    const value=await call('memo.material_metadata',{project:chat.project,artifact_id:a.id});
    // Saves a change to this material's records and shows the material again.
    const save=async changes=>{
      await call('memo.material_metadata_save',{project:chat.project,artifact_id:a.id,expected_revision:value.revision,changes});
      await previewMaterial(a);
    };
    // A field as a 0–100% slider with its value beside it; shown is the text before the first move.
    const asPercent=(f,shown)=>{
      Object.assign(f.input,{type:'range',min:0,max:100,className:'form-range'});
      const out=create('output',shown??f.input.value+'%');
      f.wrap.append(out);
      f.input.oninput=()=>out.textContent=f.input.value+'%';
    };
    const section=(title,...gist)=>{
      const box=create('details',null,'desktop-settings-local-model-advanced memo-metadata memo-material-section'),
        head=create('summary',t(title),'desktop-settings-disclosure'),body=create('div',null,'memo-settings-disclosure-body');
      for(const g of gist.filter(Boolean))head.append(create('small',g));
      box.append(head,body);
      return [box,body];
    };
    const bibliographic={...value.bibliography?.fields,...value.rule};
    const typeNames={'journal-article':'期刊论文','proceedings-article':'会议论文','book':'书籍','book-chapter':'书籍章节','dissertation':'学位论文','posted-content':'预印本','report':'报告','dataset':'数据集'};
    const importance=value.manual_score==null?t('未设置'):value.manual_score+'%';
    // Notes and citation records.
    const count=value.annotations.length+value.citations.length,latest=value.annotations.at(-1);
    const [records,notes]=section('批注与引用记录',count?String(count):'',latest?.text||latest?.id);
    records.classList.add('memo-material-records');
    for(const key of ['annotations','citations'])for(const item of value[key]){
      const line=create('div',null,'memo-source-row');
      line.append(create('span',(key==='citations'?({data:t('数据'),method:t('方法'),argument:t('论据')})[item.type]+' · ':'')+(item.text||item.id)),button('×',async()=>{
        await save({[key]:value[key].filter(r=>r.id!==item.id)});
      }));
      notes.append(line);
    }
    const note=field('添加记录',''),kind=create('select',null,'select');
    for(const [key,title] of [['note','批注'],['data','数据引用'],['method','方法引用'],['argument','论据引用']])option(kind,key,title);
    notes.append(note.wrap,kind,button('添加记录',async()=>{
      if(!note.input.value.trim())return;
      const key=kind.value==='note'?'annotations':'citations';
      await save({[key]:[...value[key],{id:crypto.randomUUID(),text:note.input.value,type:kind.value}]});
    },'memo-quiet-button'));
    // Importance, set by hand with a reason; a derived material's authority discount.
    const [weight,weightBody]=section('重要性',importance),
      score=field('重要性',value.manual_score??50,false),
      reason=field('调整理由',value.manual_reason);
    asPercent(score,importance);
    const actions=create('div',null,'memo-actions');
    actions.append(button('清除手动重要性',async()=>{
      await save({manual_score:null,manual_reason:''});
    },'memo-quiet-button'),button('应用',async()=>{
      await save({manual_score:Number(score.input.value),manual_reason:reason.input.value});
    },'soft-button'));
    weightBody.append(score.wrap,reason.wrap,actions);
    if(a.kind==='derived'){
      const penalty=field('权威性保留比例',Math.round((value.penalty_override??value.effective_penalty)*100),false),
        why=field('调整理由',value.penalty_reason),more=create('div',null,'memo-actions');
      asPercent(penalty);
      more.append(button('应用折扣调整',async()=>{
        await save({penalty_override:Number(penalty.input.value)/100,penalty_reason:why.input.value});
      },'soft-button'));
      weightBody.append(penalty.wrap,why.wrap,more);
    }
    // Bibliography and the journal metric the person enters with its source.
    const [info,infoBody]=section('文献信息',[bibliographic.year,bibliographic.journal].filter(v=>v!=null).join(' · '));
    for(const [key,label] of [['year','年份'],['journal','期刊'],['cited_by','被引次数'],['doc_type','文献类型']])if(bibliographic[key]!=null)infoBody.append(create('p',t(label)+' · '+(key==='doc_type'?t(typeNames[bibliographic[key]]||bibliographic[key]):bibliographic[key])));
    const jm=bibliographic.journal_metric;
    if(jm)infoBody.append(create('p',(jm.kind==='jcr_jif'?'JCR JIF':'OpenAlex · '+t('两年平均被引'))+' · '+Number(jm.value).toLocaleString(undefined,{maximumFractionDigits:2})+(jm.year?' · '+jm.year:'')));
    for(const author of bibliographic.author_metrics?.authors||[])infoBody.append(create('p',(author.name||author.id)+' · h-index '+author.h_index+' · '+(bibliographic.author_metrics.provider||'')));
    if(value.bibliography?.source)infoBody.append(create('small',value.bibliography.source+(value.bibliography.enrichment?.status==='OBSERVED'?' / OpenAlex':'')+' · '+new Date(value.bibliography.observed_at).toLocaleDateString()));
    const metricEdit=create('div',null,'memo-settings-context-fields'),
      jif=field('JCR JIF',value.rule?.journal_metric?.kind==='jcr_jif'?value.rule.journal_metric.value:'',false),
      year=field('指标年份',value.rule?.journal_metric?.year||new Date().getFullYear()-1,false),
      source=field('指标来源',value.rule?.journal_metric?.source_id||'',false),
      metricActions=create('div',null,'memo-actions');
    jif.input.type='number';
    jif.input.min=0;
    jif.input.max=10000;
    jif.input.step='any';
    year.input.type='number';
    year.input.min=1900;
    year.input.max=new Date().getFullYear();
    metricEdit.append(jif.wrap,year.wrap);
    metricActions.append(button('保存指标',async()=>{
      const rule={...value.rule};
      if(jif.input.value==='')delete rule.journal_metric;else {
        if(!source.input.value.trim())throw Error(t('请填写指标来源'));
        rule.journal_metric={kind:'jcr_jif',value:Number(jif.input.value),year:Number(year.input.value),source_id:source.input.value.trim()};
        rule.source=source.input.value.trim();
        rule.observed_at=new Date().toISOString();
      }
      await save({rule});
    },'soft-button'));
    infoBody.append(metricEdit,source.wrap,metricActions);
    const sections=[records,weight,info];
    if(value.history?.length){
      const [history,historyBody]=section('调整历史',String(value.history.length));
      for(const item of [...value.history].reverse())historyBody.append(create('p',new Date(item.changed_at).toLocaleString()+' · '+(item.manual_reason||item.penalty_reason||t('记录变更'))));
      sections.push(history);
    }
    const gist=[bibliographic.year,bibliographic.journal,bibliographic.doc_type&&t(typeNames[bibliographic.doc_type]||bibliographic.doc_type)].filter(v=>v!=null&&v!=='');
    gist.push(t('重要性')+' '+importance);
    return {gist:gist.join(' · '),sections};
  }
  async function index(){
    status('#memo-index-status','正在更新索引…');
    const r=await call('memo.index_refresh',{project:chat.project});
    await chat.refresh();
    indexStatus(r.indexed,r.failures.length);
  }
  // How many materials the project's index holds, and how many could not be indexed.
  function indexStatus(indexed,failed=0){
    status('#memo-index-status',t('已索引资料')+' · '+indexed+(failed?' · '+t('部分资料需要处理')+' '+failed:''));
  }
  // The project folder is looked over again when the materials panel opens and when the window comes back to the
  // front (evidence.js, workspace.js); files as they were are not read again. The same call is the retry for what
  // could not be read. One look at a time; a project without a folder has none to look over.
  let looking=null;
  function lookOver(){
    const p=chat.state?.projects?.find(p=>p.id===chat.project);
    if(!p?.vault||looking)return looking;
    looking=call('memo.index_refresh',{project:chat.project}).then(()=>chat.refresh())
      .catch(error=>fail(error,'#memo-evidence-status')).finally(()=>{looking=null;});
    return looking;
  }
  // What the last look could not read (memo.state index_refresh; the codes: REFRESH_FAILURES in evidence.py), said in
  // words, with a retry. A folder that is gone is said as the folder.
  function unread(f){
    const vault=chat.state.projects?.find(p=>p.id===chat.project)?.vault,
      why=create('p',null,'memo-inline-error');
    Memorive.i18n.set(why,'chat.index.'+(f.code==='NOT_FOUND'&&f.path===vault?'folder_gone':String(f.code).toLowerCase()));
    return [why,button('重试',lookOver,'memo-quiet-button')];
  }
  const LIBRARY_EMPTY='主资料库暂无可用处理产物，请先在收件箱完成文献处理。';
  async function libraryAdd(){
    const result=await call('memo.library_list'),d=dialog('从 Memo 资料库添加'),choices=[];
    d.body.append(create('p','选择当前研究问答项目需要检索的主资料库处理产物。原文件会保留；内容变化后需重新添加。'));
    if(!result.items.length)d.body.append(create('p',LIBRARY_EMPTY));
    for(const r of result.items){
      const label=create('label',null,'memo-check'),input=create('input');
      input.type='checkbox';
      label.append(input,create('span',r.title+' · '+r.kind+' · '+r.state));
      d.body.append(label);
      choices.push([input,r]);
    }
    d.footer.append(button('添加所选资料',async()=>{
      const artifacts=choices.filter(([i])=>i.checked).map(([,r])=>({id:r.id,content_hash:r.content_hash}));
      const out=await call('memo.library_add',{project:chat.project,artifacts});
      d.d.close();
      await chat.refresh();
      indexStatus(out.indexed,out.failures.length);
    },'primary-button'));
  }
  async function openMaterials(id=chat.project){
    if(id!==chat.project)await chat.switchProject(id);
    chat.showEvidencePanel('materials');
    renderMaterials();
  }

  const importing=new Map(), importFailures=new Map();
  function materialGroups(items){
    const groups=new Map();
    for(const a of items){
      const document=a.document_id||a.source_binding?.document_id||a.id;
      const key=/^[a-f0-9]{64}$/i.test(a.source_content_hash||'')?'doc_'+a.source_content_hash.toLowerCase():(/^doc_[a-f0-9]{64}$/i.test(document)?document.toLowerCase():document);
      if(!groups.has(key))groups.set(key,{id:key,title:Memorive.words.paperTitle(a.title),items:[]});
      groups.get(key).items.push(a);
    }
    return [...groups.values()];
  }
  function usesProject(){return !!(chat.thread?.include_project??(chat.thread?.scope==='project'));}
  function currentMaterials(){
    const ids=new Set(chat.thread?.artifact_ids||[]),excluded=new Set(chat.thread?.excluded_artifact_ids||[]);
    return (chat.state?.artifacts||[]).filter(a=>!excluded.has(a.id)&&['active','preparing','error'].includes(a.state)&&a.kind!=='derived'&&(!a.temporary_thread||a.temporary_thread===chat.thread?.id)&&(ids.has(a.id)||(usesProject()&&!a.temporary_thread&&a.state==='active')));
  }
  async function removeMaterials(ids){
    if(!chat.thread)return;
    const owner=chat.thread.id,updated=await changeThread('memo.material_remove',owner,{artifact_ids:ids});
    if(chat.thread?.id!==owner)return;
    chat.thread=updated;
    await chat.refresh();
    chat.renderComposer();
    showList();
  }
  // The row above the materials, beside ＋: the way to the inbox over the list, the way back over one material.
  const toolbarStart=control=>q('#memo-material-toolbar-start')?.replaceChildren(control);
  const inboxButton=()=>button('前往收件箱处理',()=>route('inbox'),'memo-quiet-button');
  function showList(){
    q('#memo-material-detail').hidden=true;
    q('#memo-material-list').hidden=false;
    toolbarStart(inboxButton());
  }
  // Empties the detail and shows it in place of the list, with the way back (to the list, or as back says).
  function showDetail(back=showList){
    chat.showEvidencePanel('materials');
    const target=q('#memo-material-detail');
    target.replaceChildren();
    target.hidden=false;
    q('#memo-material-list').hidden=true;
    toolbarStart(button('‹ '+t('返回资料'),back,'memo-quiet-button'));
    return target;
  }

  // The conversation an action works on: the open one, or a new one in this project when none is open. Returns it
  // with the selection number that shows it. Making a new one moves the selection on, so callers take the number
  // from here, not from before the call.
  async function ensureThread(){
    if(!chat.thread)return chat.newThread(chat.project);
    if(chat.thread.archived)throw Error('THREAD_ARCHIVED');
    return {thread:chat.thread,epoch:chat.selectionEpoch};
  }
  async function configureThread(changes){
    const {thread,epoch}=await ensureThread();
    if(epoch!==chat.selectionEpoch)return;
    const owner=thread.id;
    const fresh=await call('memo.thread_get',{thread_id:owner});
    if(epoch!==chat.selectionEpoch||chat.thread?.id!==owner)return;
    const updated=await call('memo.thread_configure',{thread_id:owner,expected_revision:fresh.revision,changes});
    if(epoch!==chat.selectionEpoch||chat.thread?.id!==owner)return;
    chat.thread=updated;
    await chat.refresh();
    if(epoch===chat.selectionEpoch&&chat.thread?.id===owner)chat.renderComposer();
  }
  async function importFiles(paths){
    if(!paths?.length)return {status:'CANCELLED'};
    // The files go to this conversation even if the user moves on; only the view follows the selection.
    const {thread,epoch}=await ensureThread(),owner=thread.id;
    const ownsView=()=>chat.thread?.id===owner&&chat.selectionEpoch===epoch;
    const job=await call('memo.attach_files',{thread_id:owner,paths});
    if(ownsView()){
      const fresh=await call('memo.thread_get',{thread_id:owner});
      if(ownsView()){
        chat.thread=fresh;
        await chat.refresh();
        if(ownsView())chat.showEvidencePanel('materials');
      }
    }
    const promise=(async()=>{
      let current=job;
      while(['QUEUED','RUNNING'].includes(current.status)){
        await new Promise(resolve=>setTimeout(resolve,450));
        current=await call('memo.attachment_status',{job_id:job.id});
        if(chat.thread?.id===owner){
          await chat.refresh();
          chat.renderComposer();
        }
      }
      const failures=current.items.filter(i=>i.status==='ERROR');
      importFailures.set(owner,failures);
      if(ownsView()){
        const fresh=await call('memo.thread_get',{thread_id:owner});
        if(ownsView()){
          chat.thread=fresh;
          await chat.refresh();
          if(ownsView())chat.renderComposer();
        }
      }
      return current;
    })();
    importing.set(job.id,{owner,promise});
    promise.catch(error=>{if(chat.thread?.id===owner)fail(error,'#memo-evidence-status');}).finally(()=>importing.delete(job.id));
    return job;
  }
  async function pickFiles(){
    const result=await window.pywebview.api.pick_research_files();
    if(result.paths?.length)return importFiles(result.paths);
  }
  async function waitForFiles(owner){
    const epoch=chat.selectionEpoch;
    const requests=[...importing.values()].filter(v=>v.owner===owner);
    if(requests.length){
      status('#memo-chat-status','正在准备附件…');
      await Promise.all(requests.map(v=>v.promise));
    }
    if(chat.thread?.id!==owner||epoch!==chat.selectionEpoch)return false;
    const fresh=await call('memo.thread_get',{thread_id:owner});
    if(chat.thread?.id!==owner||epoch!==chat.selectionEpoch)return false;
    chat.thread=fresh;
    await chat.refresh();
    if(chat.thread?.id!==owner||epoch!==chat.selectionEpoch)return false;
    const bad=chat.state.artifacts.filter(a=>chat.thread.artifact_ids?.includes(a.id)&&a.state!=='active');
    if(bad.length){
      chat.showEvidencePanel('materials');
      status('#memo-chat-status','');
      fail(Error('MATERIAL_NOT_READY'),'#memo-evidence-status');
      return false;
    }
    return true;
  }
  // A file added to the conversation taken into the library as a paper of its own (memo.attachment_promote), and
  // what became of it (memo.attachment_promotion; the states: research/workspace/library_intake.py). Each reading
  // is kept per attachment and read again when the list is drawn a few seconds later; while the card is being
  // made it is read again every few seconds for as long as the list shows it. Reading starts nothing. The line is
  // small text, as the line above it (shared/app.js gives a '-note' class the small type): a status dot with its
  // short word, an error in words, and icon buttons with their names as tips.
  const intake=new Map(),polling=new Set(),INTAKE_FRESH=5000,{i18n}=Memorive;
  const INTAKE_ERRORS={IMPORT_FORMAT_UNSUPPORTED:'chat.intake.error.format',ATTACHMENT_SNAPSHOT_CONFLICT:'chat.intake.error.changed'};
  const shownIntake=id=>q(`#memo-material-list .memo-intake-note[data-attachment-id="${CSS.escape(id)}"]`);
  function remember(id,project,value){
    intake.set(id,{...value,at:performance.now()});
    const line=shownIntake(id);
    if(line)fillIntake(line,intake.get(id));
    if(value.status==='PROCESSING'&&!polling.has(id)){
      polling.add(id);
      setTimeout(()=>{
        polling.delete(id);
        if(shownIntake(id))readIntake(id,project);
      },INTAKE_FRESH);
    }
  }
  // A reading that fails shows the entry as not taken in: taking it in again finds the paper it became.
  const readIntake=(id,project)=>call('memo.attachment_promotion',{project,artifact_id:id})
    .then(value=>remember(id,project,value),()=>remember(id,project,{status:'NOT_TAKEN_IN'}));
  function intakeLine(a){
    const line=create('div',null,'memo-intake-note'),known=intake.get(a.id);
    Object.assign(line.dataset,{attachmentId:a.id,project:a.project||chat.project});
    if(known)fillIntake(line,known);
    if(!known||performance.now()-known.at>INTAKE_FRESH)readIntake(a.id,line.dataset.project);
    return line;
  }
  function fillIntake(line,value){
    const {attachmentId:id,project}=line.dataset,
      said=(key,cls)=>{const e=create('span',null,cls);i18n.set(e,key);return e;},
      state=(tone,key,tip)=>{
        const e=create('span',null,'memo-intake-state');
        e.append(create('span',null,'status-dot '+tone),said(key,tone==='red'?'memo-inline-error':''));
        if(tip)i18n.set(e,tip,null,'tip');
        return e;
      },
      act=(key,icon,fn)=>{
        const b=button('',fn,'icon-button desktop-toolbar-icon desktop-toolbar-ghost desktop-action-'+icon);
        i18n.set(b,key,null,'aria-label');
        i18n.set(b,key,null,'tip');
        return b;
      };
    const take=act('chat.intake.take','import',async()=>{
      try{remember(id,project,await call('memo.attachment_promote',{project,artifact_id:id}));}
      catch(error){
        if(errors[error?.message])throw error;  // the page's status line says it (the service is not running, ...)
        line.replaceChildren(said(INTAKE_ERRORS[error?.message]||'chat.intake.error.other','memo-inline-error'),take);
      }
    });
    i18n.set(take,'chat.intake.take.tip',null,'tip');  // its name, and what taking it in does
    const openTask=(key,icon)=>act(key,icon,()=>Memorive.currentTaskBridge.openTask(value.job_id));
    const shown={
      NOT_TAKEN_IN:()=>[take],
      REMOVED:()=>[state('neutral','chat.intake.removed'),take],
      PROCESSING:()=>[state('blue','chat.intake.processing')],
      CARD_READY:()=>[state('green','chat.intake.ready'),...(value.library_locator?[act('chat.intake.open','archive',()=>Memorive.libraryBridge.openArtifactByLocator(value.library_locator))]:[])],
      CARD_NOT_MADE:()=>[state('yellow','chat.intake.waiting','chat.intake.waiting.tip'),...(value.reason==='INBOX_WORKFLOW_NOT_READY'?[said('chat.intake.reason.models')]:[]),take],
      CANCELLED:()=>[state('neutral','chat.intake.cancelled'),openTask('chat.intake.retry','refresh')],
      // A failed task is on the task page; a file the inbox could not import waits there with its reason.
      FAILED:()=>value.job_id?[state('red','chat.intake.failed.task'),openTask('chat.intake.task','current-task')]
        :[state('red','chat.intake.failed'),act('chat.intake.inbox','mail-check',()=>route('inbox'))]
    };
    line.replaceChildren(...(shown[value.status]||shown.NOT_TAKEN_IN)());
  }
  function renderMaterials(){
    if(!chat.state)return;
    const list=q('#memo-material-list');
    if(!list)return;
    list.replaceChildren();
    if(q('#memo-material-detail')?.hidden!==false)toolbarStart(inboxButton());
    const groups=materialGroups(currentMaterials()),failures=[...(chat.state.index_refresh?.failures||[])];
    list.classList.toggle('memo-centered-empty',!groups.length&&!failures.length);
    if(!groups.length&&!failures.length){
      const empty=create('div',null,'memo-empty-state');
      empty.append(create('p',t('还没有资料')));
      list.append(empty);
    }
    for(const group of groups){
      const a=group.items[0],card=create('article',null,'memo-material-row');
      card.dataset.artifactId=a.id;
      card.dataset.documentId=group.id;
      const line=create('div',null,'memo-material-line'),
        open=button(group.title,()=>previewMaterial(a),'memo-material-title');
      open.setAttribute('data-desktop-no-translate','');
      open.title=group.title;
      const remove=button('×',()=>removeMaterials(group.items.map(r=>r.id)),'icon-button memo-material-remove');
      remove.setAttribute('aria-label',t('移除资料')+' '+group.title);
      remove.setAttribute('data-desktop-tip',t('移除'));
      remove.disabled=blocked();
      line.append(open,remove);
      card.append(line);
      const failed=group.items.find(a=>a.state==='error'),preparing=group.items.some(a=>a.state==='preparing'),
        notRead=failures.find(f=>group.items.some(item=>item.id===f.artifact_id));
      if(notRead)failures.splice(failures.indexOf(notRead),1);
      // Its state as a dot with the word on hover; the page count stays as text.
      const word=failed||notRead?'读取失败':preparing?'正在读取…':'已就绪',stateLine=create('small',null,'memo-material-state'),
        dot=create('span',null,'status-dot '+(failed||notRead?'red':preparing?'blue running':'green'));
      dot.setAttribute('role','img');
      dot.setAttribute('aria-label',t(word));
      dot.setAttribute('data-desktop-tip',t(word));
      stateLine.append(dot);
      if(a.page_count)stateLine.append(create('span',t(a.page_count+' 页')));
      card.append(stateLine);
      if(failed){
        card.append(create('p',t(errors[failed.error]||'读不了这个文件，换个模型再试'),'memo-inline-error'),button('重试',()=>importFiles([failed.path]),'memo-quiet-button'));
      }else if(notRead)card.append(...unread(notRead));
      const attached=group.items.find(item=>item.kind==='attachment');
      if(attached)card.append(intakeLine(attached));
      // The whole card opens the material; its own buttons and fields keep their own clicks.
      card.onclick=e=>{if(!e?.target?.closest('button,a,input,select,textarea,label,summary'))previewMaterial(a);};
      list.append(card);
    }
    // Files of the folder that never became a material, or the folder itself: their path and why.
    for(const f of failures){
      const card=create('article',null,'memo-material-row'),name=create('strong',f.path);
      name.setAttribute('data-desktop-no-translate','');
      card.append(name,...unread(f));
      list.append(card);
    }
    for(const error of importFailures.get(chat.thread?.id)||[]){
      if(error.id)continue;
      const card=create('article',null,'memo-material-row');
      card.append(create('strong',error.name),create('p',t(errors[error.error]||'文件未能读取'),'memo-inline-error'));
      list.append(card);
    }
  }

  // A material from the top: back to the list, its title with a grey line of year, journal, type and importance,
  // the text read from it with a button to open it outside, then its records (materialMetadata).
  async function previewMaterial(a){
    const target=showDetail(),head=create('header',null,'memo-material-head');
    head.append(create('h4',Memorive.words.paperTitle(a.title)));
    target.append(head);
    if(a.state!=='active'){
      target.append(create('p',t(a.error?errors[a.error]||'文件未能读取':'正在读取…')));
      return;
    }
    const [result,records]=await Promise.all([call('memo.material_preview',{project:chat.project,artifact_id:a.id}),materialMetadata(a)]);
    if(!target.isConnected)return;
    status('#memo-evidence-status','');
    head.append(create('small',records.gist,'memo-material-gist'));
    const text=create('section',null,'memo-material-text');
    for(const ref of result.evidence){
      const place=create('div',null,'memo-material-place');
      place.append(create('small',chat.excerptPlace(ref)||t('原文摘录')));
      if(ref===result.evidence[0])place.append(button('在外部查看',()=>window.pywebview.api.memo_open_evidence({project:chat.project,evidence_id:ref.id,expected_hash:ref.content_hash}),'memo-quiet-button'));
      // The text in its own paragraphs (a blank line ends one), so the spacing is the page's, not the file's.
      const passage=create('div',null,'memo-material-passage');
      for(const part of ref.text.split(/\n\s*\n/))if(part.trim())passage.append(create('p',part.trim()));
      text.append(place,passage);
    }
    if(result.evidence.length)target.append(text);
    target.append(...records.sections);
  }
  async function libraryInline(source='library'){
    const owner=(await ensureThread()).thread.id;
    if(chat.thread?.id!==owner)return;
    const ownerProject=chat.project;
    const target=showDetail(()=>{
      showList();
      renderMaterials();
    });
    if(source==='project'){
      const row=create('label',null,'switch-row memo-project-scope-switch'),
        copy=create('span',t('自动检索本项目资料'),'switch-copy'),
        toggle=create('input',null,'switch memo-settings-toggle');
      toggle.type='checkbox';
      toggle.checked=usesProject();
      toggle.disabled=blocked();
      toggle.setAttribute('aria-label',t('自动检索本项目资料'));
      toggle.onchange=async()=>{
        const wanted=toggle.checked;
        toggle.disabled=true;
        try{
          if(chat.thread?.id!==owner)return;
          await configureThread({include_project:wanted});
          if(chat.thread?.id===owner)await libraryInline('project');
        }catch(error){
          toggle.checked=!wanted;
          fail(error,'#memo-evidence-status');
        }finally{toggle.disabled=false;}
      };
      row.append(copy,toggle);
      target.append(row);
    }
    const result=source==='library'?await call('memo.library_list'):{items:chat.state.artifacts.filter(a=>a.kind!=='derived'&&!a.temporary_thread&&a.state==='active')};
    if(chat.thread?.id!==owner)return;
    if(!result.items.length){
      target.append(create('p',source==='library'?LIBRARY_EMPTY:'项目里还没有资料'));
      return;
    }
    const search=create('input',null,'field');
    search.type='search';
    search.placeholder=t('搜索资料');
    search.setAttribute('aria-label',t('搜索资料'));
    target.append(search);
    const list=create('div',null,'memo-library-selection');
    target.append(list);
    for(const group of materialGroups(result.items)){
      const row=create('label',null,'memo-library-row'),check=create('input',null,'desktop-batch-check');
      check.type='checkbox';
      check.setAttribute('aria-label',group.title);
      row.dataset.documentId=group.id;
      const matching=()=>chat.state.artifacts.filter(a=>source==='library'?group.items.some(item=>item.id===a.external_id):group.items.some(item=>item.id===a.id));
      const picked=matching(),included=new Set(currentMaterials().map(a=>a.id));
      check.checked=group.items.length===picked.length&&picked.every(a=>included.has(a.id));
      check.indeterminate=!check.checked&&picked.some(a=>included.has(a.id));
      row.dataset.selected=String(check.checked);
      const copy=create('span',null,'memo-library-copy'),title=create('span',group.title);
      title.setAttribute('data-desktop-no-translate','');
      title.title=group.title;
      copy.append(title);
      row.append(check,copy);
      list.append(row);
      check.onchange=async()=>{
        const wanted=check.checked;
        check.disabled=true;
        try{
          let selected=matching();
          if(wanted&&source==='library'){
            const out=await call('memo.library_add',{project:ownerProject,artifacts:group.items.map(a=>({id:a.id,content_hash:a.content_hash}))});
            if(out.failures?.length)throw Error(out.failures[0].code);
            selected=out.items;
          }
          const fresh=await call('memo.thread_get',{thread_id:owner});
          let updated;
          if(wanted)updated=await call('memo.thread_configure',{thread_id:owner,expected_revision:fresh.revision,changes:{artifact_ids:[...new Set([...(fresh.artifact_ids||[]),...selected.map(a=>a.id)])]}});
          else updated=selected.length?await call('memo.material_remove',{thread_id:owner,expected_revision:fresh.revision,artifact_ids:selected.map(a=>a.id)}):fresh;
          if(chat.thread?.id!==owner)return;
          chat.thread=updated;
          await chat.refresh();
          check.indeterminate=false;
          row.dataset.selected=String(wanted);
          status('#memo-evidence-status','');
        }catch(error){
          check.checked=!wanted;
          fail(error,'#memo-evidence-status');
        }
        finally{check.disabled=false;}
      };
    }
    search.oninput=()=>{
      for(const row of list.children)row.hidden=!row.textContent.toLocaleLowerCase().includes(search.value.trim().toLocaleLowerCase());
    };
  }
  function materialMenu(anchor){
    openMenu(anchor,[['添加文件',pickFiles],['从 Memo 资料库选择',()=>libraryInline()],['从本项目资料中选择',()=>libraryInline('project')]]);
  }
  Object.assign(chat,{showList,index,indexStatus,libraryAdd,openMaterials,materialGroups,usesProject,currentMaterials,removeMaterials,ensureThread,configureThread,importFiles,pickFiles,waitForFiles,renderMaterials,previewMaterial,lookOver,materialMenu});
})();
