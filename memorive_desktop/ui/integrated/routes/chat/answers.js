/* The open research conversation: its header, messages and answers, answer versions (edit, retry, adopt,
   history), the input box's drafts, asking (memo.ask, then memo.job_status until the answer is in) and the input
   box with its model picker. Part of Memorive.chatPage (base.js). */
(() => {
  'use strict';
  const chat=Memorive.chatPage,
    {q,t,create,call,citedTitle,showWhole,status,fail,button,ICONS,iconButton,copyText,closeMenu,openMenu,blocked,syncLocks,busy}=chat;
  const drafts=new Map(),draftRows=new Map(),draftWrites=new Map(),readingPositions=new Map();
  let renderedKey=null;
  const draftKey=()=>chat.thread?chat.thread.id+'::'+(chat.thread.branch_key||'root'):chat.project+'::new';
  function persistDraft(owner,branch,key,text){
    drafts.set(key,text);
    if(!owner)return;
    const previous=draftWrites.get(key)||Promise.resolve();
    const next=previous.catch(()=>{}).then(async()=>{
      let row=draftRows.get(key)||await call('memo.answer_draft_get',{thread_id:owner,branch_key:branch});
      if(row.text!==text)row=await call('memo.answer_draft_save',{thread_id:owner,branch_key:branch,text,expected_revision:row.revision});
      draftRows.set(key,row);
    }).catch(()=>{if(draftKey()===key)status('#memo-chat-status',t('草稿保存失败，输入仍保留在当前窗口'),true);});
    draftWrites.set(key,next);
  }
  function saveDraft(){persistDraft(chat.thread?.id,chat.thread?.branch_key||'root',draftKey(),q('#memo-question').value);}
  function loadDraft(){
    const key=draftKey();
    q('#memo-question').value=drafts.get(key)||'';
    if(!chat.thread||drafts.has(key))return;
    call('memo.answer_draft_get',{thread_id:chat.thread.id,branch_key:chat.thread.branch_key||'root'}).then(row=>{
      draftRows.set(key,row);
      if(!drafts.has(key)){
        drafts.set(key,row.text);
        if(draftKey()===key)q('#memo-question').value=row.text;
      }
    }).catch(()=>{});
  }
  function rememberReading(){if(renderedKey)readingPositions.set(renderedKey,q('#memo-transcript').scrollTop);}
  async function selectAnswer(answerId,focusAction='previous'){
    if(!chat.thread)return;
    const owner=chat.thread.id,epoch=++chat.selectionEpoch;
    saveDraft();
    rememberReading();
    closeMenu();
    const current=await call('memo.thread_get',{thread_id:owner});
    if(epoch!==chat.selectionEpoch||chat.thread?.id!==owner)return;
    const fresh=await call('memo.answer_select',{thread_id:owner,answer_id:answerId,expected_revision:current.revision});
    if(epoch!==chat.selectionEpoch||chat.thread?.id!==owner)return;
    chat.thread=fresh;
    loadDraft();
    renderThread();
    const target=[...q('#memo-transcript').querySelectorAll('[data-message-id]')].find(el=>el.dataset.messageId===answerId);
    target?.querySelector('[data-answer-action="'+focusAction+'"]')?.focus({preventScroll:true});
  }
  async function retryAnswer(message,styleId=null){
    if(blocked()||!message.retry_available)return;
    const owner=chat.thread.id,epoch=chat.selectionEpoch;
    saveDraft();
    rememberReading();
    closeMenu();
    chat.waitingForFiles=true;
    busy(true);
    try{
      const params={thread_id:owner,answer_id:message.id,request_id:crypto.randomUUID()};
      if(styleId!==null)params.style_id=styleId;
      const job=await call('memo.answer_retry',params);
      if(epoch!==chat.selectionEpoch||chat.thread?.id!==owner)return;
      chat.activeJob=job.id;
      renderThread();
      await poll();
    }finally{
      chat.waitingForFiles=false;
      if(!chat.activeJob)busy(false);
      renderComposer();
    }
  }
  function answerActions(message){
    const box=create('div',null,'memo-answer-actions'),
      versions=message.answer_variants||[],
      index=(message.variant_number||1)-1;
    if(versions.length>1)box.append(...Memorive.versionHistory.switcher(index,versions.length,{
      labels:['上一个回答','下一个回答'],
      pick:(to,action)=>selectAnswer(versions[to].id,action),
      make:(symbol,fn,action)=>{
        const b=button(symbol,fn,'memo-quiet-button');
        b.dataset.answerAction=action;
        return b;
      }}));
    const retry=iconButton('重试回答',ICONS.retry,()=>retryAnswer(message),'retry');
    retry.disabled=!message.retry_available||blocked();
    box.append(retry);
    return box;
  }
  const SOURCES={GENERATED:'最初的回答',EDIT:'修改',AUTOSAVE:'自动保存',AGENT:'采纳 Agent 回复',CLAIM_REVISION:'修订结论',RESTORE:'恢复'};
  const edited=m=>Boolean(m.saved_version_id)||(m.answer_version||1)>1;
  // The version the server holds now, from an ANSWER_VERSION_CONFLICT:<version_id> error; null for other errors.
  const conflictVersion=e=>String(e?.message||'').startsWith('ANSWER_VERSION_CONFLICT:')?String(e.message).slice(24):null;
  function versionActions(m){
    const nodes=[],edit=iconButton('修改',ICONS.edit,()=>startEdit(m),'edit');
    edit.disabled=blocked()||editing.has(m.id);
    nodes.push(edit);
    if(edited(m))nodes.push(iconButton('历史版本',ICONS.history,()=>openHistory(m),'history'));
    if(m.agent_result&&adoptTargets(m).length){
      const adopt=iconButton('采纳为新版本',ICONS.confirm,()=>chooseAdoptTarget(m,adopt),'adopt');
      adopt.disabled=blocked();
      nodes.push(adopt);
    }
    return nodes;
  }
  async function reloadThread(owner){
    const fresh=await call('memo.thread_get',{thread_id:owner});
    if(chat.thread?.id!==owner)return false;
    chat.thread=fresh;
    renderThread();
    if(versionView.answerId)void renderVersions().catch(err=>fail(err,'#memo-evidence-status'));
    return true;
  }
  const focusAnswer=(id,actionName)=>[...q('#memo-transcript').querySelectorAll('[data-message-id]')].find(el=>el.dataset.messageId===id)
    ?.querySelector('[data-answer-action="'+actionName+'"]')?.focus({preventScroll:true});

  // Editing. The draft lives in `editing` (by answer id) until it is saved or cancelled, so a re-render or a switch
  // to another conversation keeps it. It saves against the version it started from; if the answer changed meanwhile
  // the server says so and the next save goes after that newer version (both stay in the history).
  async function startEdit(m){
    const owner=chat.thread.id,history=await call('memo.answer_history',{thread_id:owner,answer_id:m.id});
    if(chat.thread?.id!==owner)return;
    editing.set(m.id,{text:m.text,original:m.text,thread:owner,base:history.current_version_id,caret:m.text.length});
    renderThread();
    focusAnswer(m.id,'editor');
  }
  function cancelEdit(m){
    editing.delete(m.id);
    renderThread();
    focusAnswer(m.id,'edit');
  }
  async function saveEdit(m){
    const draft=editing.get(m.id),owner=chat.thread.id;
    if(!draft.text.trim())throw Error('ANSWER_TEXT_INVALID');
    try{
      const result=await call('memo.answer_save',{thread_id:owner,answer_id:m.id,text:draft.text,expected_version_id:draft.base});
      editing.delete(m.id);
      if(await reloadThread(owner)){
        focusAnswer(m.id,'edit');
        status('#memo-chat-status',result.saved?'已保存为新版本':'内容没有变化');
      }
    }catch(e){
      const current=conflictVersion(e);
      if(!current)throw e;
      draft.conflict={from:draft.base,to:current};
      draft.base=current;
      renderThread();
      focusAnswer(m.id,'editor');
    }
  }
  function answerEditor(m){
    const draft=editing.get(m.id),
      box=create('div',null,'memo-answer-editor'),
      area=create('textarea'),
      bar=create('div',null,'memo-answer-editor-bar'),
      save=chat.agentIcon('保存（Ctrl+Enter）',()=>saveEdit(m),'desktop-toolbar-primary desktop-action-save');
    area.value=draft.text;
    area.setAttribute('aria-label',t('修改回答'));
    area.dataset.answerAction='editor';
    const keep=()=>{draft.text=area.value;draft.caret=area.selectionStart;};
    area.addEventListener('input',keep);
    area.addEventListener('keyup',keep);
    area.addEventListener('mouseup',keep);
    area.addEventListener('keydown',e=>{
      if(e.key==='Enter'&&(e.ctrlKey||e.metaKey)){e.preventDefault();save.click();}
      // Escape leaves only an unchanged draft; a changed one is left with the cancel button.
      else if(e.key==='Escape'&&area.value===m.text){e.preventDefault();e.stopPropagation();cancelEdit(m);}
    });
    if(draft.conflict){
      const note=create('p',t('这条回答已在别处改过，再存会存为新版本'),'memo-status');
      note.dataset.error='true';
      bar.append(note,chat.agentIcon('查看改动',()=>openHistory(m,draft.conflict.from),'desktop-action-history'));
    }
    bar.append(chat.agentIcon('取消修改',()=>cancelEdit(m),'desktop-action-cancel'),save);
    box.append(area,bar);
    return box;
  }

  // Taking an Agent's reply over: it becomes a new version of an earlier answer of the same conversation (the
  // nearest one first when there are several); the earlier text stays in that answer's history.
  function adoptTargets(reply){
    const at=chat.thread.messages.indexOf(reply);
    return chat.thread.messages.slice(0,Math.max(at,0)).filter(m=>m.role==='assistant'&&!m.agent_result).reverse();
  }
  function questionOf(answer){
    const at=chat.thread.messages.indexOf(answer);
    return chat.thread.messages.slice(0,at).reverse().find(m=>m.role==='user')?.text||'';
  }
  const excerpt=(s,n=40)=>s.length>n?s.slice(0,n)+'…':s;
  function chooseAdoptTarget(reply,anchor){
    const targets=adoptTargets(reply);
    if(targets.length===1)return adoptReply(reply,targets[0]);
    openMenu(anchor,targets.map(m=>[t('作为这条回答的新版本')+' · '+excerpt(questionOf(m)||m.text),()=>adoptReply(reply,m)]));
  }
  async function adoptReply(reply,target){
    const owner=chat.thread.id,history=await call('memo.answer_history',{thread_id:owner,answer_id:target.id});
    await call('memo.answer_adopt',{thread_id:owner,answer_id:target.id,from_message_id:reply.id,expected_version_id:history.current_version_id});
    if(await reloadThread(owner)){
      focusAnswer(target.id,'history');
      status('#memo-chat-status','已保存为新版本');
    }
  }

  // The history, in the right panel's "versions" tab: which answer, its versions newest first, then the chosen one
  // compared with the current version (red: only in the chosen version, green: only in the current one) or in full.
  const versionView={answerId:null,threadId:null,chosen:null,mode:'compare',ticket:0};
  function openHistory(m,select=null){
    Object.assign(versionView,{answerId:m.id,threadId:chat.thread.id,chosen:select,mode:'compare'});
    chat.showEvidencePanel('versions');
  }
  async function renderVersions(){
    const body=q('#memo-version-body'),mine=++versionView.ticket,
      m=chat.thread&&versionView.threadId===chat.thread.id&&chat.thread.messages.find(x=>x.id===versionView.answerId);
    body.classList.toggle('memo-centered-empty',!m);
    if(!m){
      body.replaceChildren(create('p',t('点回答下的「历史版本」'),'memo-empty-state'));
      return;
    }
    const owner=chat.thread.id,history=await call('memo.answer_history',{thread_id:owner,answer_id:m.id});
    if(!versionView.chosen||!history.versions.some(v=>v.version_id===versionView.chosen))
      versionView.chosen=history.versions.at(-2)?.version_id||history.current_version_id;
    const chosen=versionView.chosen,current=chosen===history.current_version_id,
      version=history.versions.find(v=>v.version_id===chosen),
      [full,diff]=await Promise.all([
        call('memo.answer_version_get',{thread_id:owner,answer_id:m.id,version_id:chosen}),
        current?null:call('memo.answer_diff',{thread_id:owner,answer_id:m.id,from_version_id:chosen,to_version_id:history.current_version_id})]);
    if(mine!==versionView.ticket||chat.thread?.id!==owner)return;
    const label=v=>{
      let source=t(SOURCES[v.source]||v.source);
      if(v.source==='RESTORE'){
        const from=history.versions.find(x=>x.version_id===v.restored_from);
        if(from)source+=' v'+from.number;
      }
      return 'v'+v.number+' · '+source;
    };
    const H=Memorive.versionHistory;
    const head=create('div',null,'memo-version-head');
    head.append(create('small',t('回答')+' · '+excerpt(questionOf(m)||m.text,60)));
    const list=H.list(history.versions,{chosen,id:v=>v.version_id,
      name:v=>label(v)+(v.version_id===history.current_version_id?' · '+t('当前'):''),
      details:v=>{
        const facts=[H.when(v.saved_at),v.characters.toLocaleString()+' '+t('字')];
        if(v.citation_count)facts.push(t('引用')+' '+v.citation_count);
        return [facts.join(' · '),...(v.review_inputs==='citations'?[t('仅保留引文')]:[])];
      },
      onPick:v=>{
        versionView.chosen=v.version_id;
        void renderVersions().then(()=>q('#memo-version-body .memo-history-version[aria-pressed="true"]')?.focus()).catch(err=>fail(err,'#memo-evidence-status'));
      }});
    const pane=create('section',null,'memo-history-pane'),bar=create('div',null,'memo-history-head');
    bar.append(create('h4',label(version)+(current?' · '+t('当前'):'')));
    const tools=create('div',null,'memo-history-tools');
    if(!current){
      const modes=create('div',null,'segmented desktop-icon-segmented');
      modes.setAttribute('role','group');
      modes.setAttribute('aria-label',t('查看方式'));
      for(const [key,text,icon] of [['compare','与当前比较','desktop-action-sync-code'],['full','全文','desktop-action-preview']]){
        const b=create('button',t(text),'desktop-toolbar-icon desktop-toolbar-ghost '+icon);
        b.type='button';
        b.setAttribute('aria-pressed',String(versionView.mode===key));
        b.setAttribute('aria-label',t(text));
        b.dataset.desktopTip=t(text);
        b.onclick=()=>{versionView.mode=key;void renderVersions().catch(err=>fail(err,'#memo-evidence-status'));};
        modes.append(b);
      }
      tools.append(modes);
    }
    tools.append(chat.agentIcon('复制此版本',()=>copyText(full.text),'desktop-action-copy'));
    if(!current){
      const restore=chat.agentIcon('恢复为当前版本',async()=>{
        try{
          await call('memo.answer_restore',{thread_id:owner,answer_id:m.id,version_id:chosen,expected_version_id:history.current_version_id});
        }catch(e){
          if(!conflictVersion(e))throw e;
          await renderVersions();
          throw Error('ANSWER_VERSION_CONFLICT');
        }
        versionView.chosen=null;
        if(await reloadThread(owner))status('#memo-chat-status','已恢复为新版本');
      },'desktop-action-restore');
      restore.disabled=blocked();
      tools.append(restore);
    }
    bar.append(tools);
    pane.append(bar);
    if(!current&&versionView.mode==='compare')pane.append(...diffView(diff,version));
    else pane.append(messageBody(full.text),...citationList(full.citations));
    body.replaceChildren(head,list,pane);
  }
  function citationList(citations){
    if(!citations?.length)return [];
    const box=create('ol',null,'memo-history-citations');
    for(const r of citations)box.append(create('li',r.title));
    return [create('p',t('引用'),'memo-history-label'),box];
  }
  function diffView(diff,version){
    const H=Memorive.versionHistory,text=H.diffText(diff.blocks);
    const legend=H.legend(t('只在此版本')+' · v'+version.number,t('只在当前版本'));
    const c=diff.citations,notes=[],{semicolon}=Memorive.i18n.marks();
    if(c.added.length)notes.push(t('新增引用')+' · '+c.added.map(r=>r.title).join(semicolon));
    if(c.removed.length)notes.push(t('移除引用')+' · '+c.removed.map(r=>r.title).join(semicolon));
    if(c.changed?.length)notes.push(t('引用内容有变化')+' · '+c.changed.map(r=>r.title).join(semicolon));
    if(c.reordered)notes.push(t('引用顺序有调整'));
    const same=H.unchanged(diff.blocks)&&!notes.length;
    return same?[create('p',t('与当前版本内容相同'),'memo-history-label')]:[legend,text,...notes.map(n=>create('p',n,'memo-history-label'))];
  }
const collapsed=new Set();
  const editing=new Map();
  let headerThread=null;
  // Beside the project's name: a green dot when an agent may read the project (Settings › Agent 接入,
  // routes/settings/developer-clients.js, which sends its clients each time it reads them), a hollow one when none
  // may. The tip names the agents; a click opens that section (workspace.js).
  let readers=[];
  const AGENTS={codex:'Codex','claude-code':'Claude Code','deepseek-harness':'DeepSeek Harness'};
  function drawAccess(){
    const b=q('#memo-project-access'),
      names=[...new Set(readers.filter(c=>c.enabled&&(c.projects.includes('*')||c.projects.includes(chat.project))).map(c=>AGENTS[c.agent]||c.name))];
    b.firstElementChild.className='status-dot '+(names.length?'green':'neutral');
    for(const where of ['tip','aria-label'])Memorive.i18n.set(b,names.length?'aa.project.on':'aa.project.off',{names:names.join(Memorive.i18n.marks().comma)},where);
  }
  window.addEventListener('desktop:agent-access-changed',e=>{
    readers=e.detail.clients;
    drawAccess();
  });
  function renderThreadHeader(){
    const name=chat.state?.projects.find(p=>p.id===chat.project)?.name||'研究项目';
    chat.updateAgentTip();
    q('#memo-project-crumb').textContent=name;
    drawAccess();
    q('#memo-thread-title').textContent=chat.thread?.title||t('新对话');
    showWhole(q('#memo-thread-title'));
    q('.memo-chat-toolbar').dataset.overview=String(!chat.thread);
    q('#memo-back-overview').disabled=!chat.thread;
    q('#memo-thread-menu').disabled=false;
    // The switch shows the open conversation's; going from a conversation back to the overview turns it off, so a
    // question asked in the overview starts a normal conversation (a temporary one: 新建临时对话 in a list menu).
    if(chat.thread)q('#memo-temporary').checked=!!chat.thread.temporary;
    else if(headerThread)q('#memo-temporary').checked=false;
    headerThread=chat.thread?.id||null;
    q('#memo-temporary').disabled=!!chat.activeJob;
    q('#memo-composer').dataset.archived=String(!!chat.thread?.archived);
    if(chat.thread?.archived)status('#memo-chat-status','已归档 · 在对话菜单里恢复',false,'archived');
    else if(q('#memo-chat-status')?.dataset.statusKind==='archived')status('#memo-chat-status','');
    syncLocks();
  }

  function messageBody(value){
    const body=create('div',null,'memo-message-body'),text=String(value??'');
    let offset=0;
    // Limited emphasis only: model text never becomes HTML, a URL, or an event.
    for(const match of text.matchAll(/\*\*([^*\n]+)\*\*/g)){
      body.append(document.createTextNode(text.slice(offset,match.index)));
      const strong=document.createElement('strong');
      strong.textContent=match[1];
      body.append(strong);
      offset=match.index+match[0].length;
    }
    body.append(document.createTextNode(text.slice(offset)));
    return body;
  }
  // An answer with no material (no_material.py): the answer says what is missing; the AI's background,
  // if any, follows in its own folded block, marked [AI]. An edited answer shows as written.
  function noMaterialShown(m){return m.role==='assistant'&&!!m.no_material&&String(m.text||'').startsWith(m.no_material.main_text);}
  function aiBackground(record){
    if(!record.ai_background)return document.createDocumentFragment();
    const details=create('details',null,'memo-knowledge-result memo-ai-background');
    details.open=true;
    details.append(create('summary','[AI] '+t('AI 背景 · 未经资料核实'),'desktop-settings-disclosure'),create('p',record.ai_background));
    return details;
  }
  function renderThread(){
    renderThreadHeader();
    const log=q('#memo-transcript'),
      key=draftKey(),
      same=renderedKey===key,
      oldTop=log.scrollTop,
      oldHeight=log.scrollHeight,
      nearBottom=oldHeight-oldTop-log.clientHeight<60;
    rememberReading();
    const focused=document.activeElement,
      focusMessage=focused?.closest('[data-message-id]')?.dataset.messageId,
      focusAction=focused?.dataset.answerAction;
    log.classList.toggle('memo-preserve-reading',Boolean(renderedKey));
    log.replaceChildren();
    log.dataset.threadId=chat.thread?.id||'';
    queueMicrotask(chat.syncVisibleThread);
    if(!chat.thread){
      const content=q('#memo-empty-template').content.cloneNode(true);
      content.querySelector('.desktop-home-expression-button')?.addEventListener('click',()=>q('#memo-question').focus());
      Memorive.decorations?.paintFaces(content);
      log.append(content);
    } else for(const m of chat.thread.messages){
      const row=create('article',null,'memo-message');
      row.dataset.role=m.role;
      row.dataset.messageId=m.id;
      // The speaker's name is for screen readers; a question shows as a bubble, an answer as plain text.
      const head=create('header');
      head.append(create('strong',m.role==='user'?'你':'Memorive','memo-message-speaker'));
      const copy=iconButton('复制',ICONS.copy,()=>copyText(m.text),'copy');
      copy.classList.add('memo-copy-message');
      if(m.role==='user')head.append(copy);
      row.append(head,m.role==='assistant'&&editing.has(m.id)?answerEditor(m):messageBody(noMaterialShown(m)?m.no_material.main_text:m.text));
      if(noMaterialShown(m)&&!editing.has(m.id))row.append(aiBackground(m.no_material));
      if(m.feedback_id){
        const proposal=chat.state?.feedback.find(p=>p.id===m.feedback_id);
        if(proposal){
          const details=create('details',null,'memo-knowledge-result'),
            summary=create('summary',t('可保存的结论'),'desktop-settings-disclosure');
          details.append(summary,...chat.proposalBody(proposal));
          if(proposal.state==='review_pending')details.append(button('确认加入知识',()=>chat.review(proposal),'soft-button'));
          else details.append(create('small',chat.proposalState(proposal)));
          row.append(details);
        }
      }
      renderOpportunities(row,m);
      if(m.citations?.length){
        const links=create('div',null,'memo-citations');
        m.citations.forEach((r,i)=>links.append(showWhole(button('['+(i+1)+'] '+citedTitle(r.title),()=>chat.showEvidence(r),'memo-citation'))));
        row.append(links);
      }
      if(m.role==='assistant'){
        // Under an answer, one line: its actions first, then what it was made from and what it took.
        const foot=create('div',null,'memo-message-footer'),meta=create('span',null,'memo-message-meta');
        foot.append(answerActions(m),copy,...versionActions(m));
        if(m.needs_agent)foot.append(button('继续深入 → 交给 Agent',()=>chat.handoff(),'memo-quiet-button'));
        if(m.engine)meta.append(create('span',m.engine==='evidence_only'?'资料摘录':m.engine));
        if(Number.isFinite(m.elapsed_ms)&&m.elapsed_ms>=0)meta.append(create('span',(m.elapsed_ms/1000).toFixed(1)+' s'));
        const usage=m.usage?.token_usage;
        if(usage)meta.append(create('span','Tokens · '+(usage.prompt_tokens??usage.input_tokens??'?')+' / '+(usage.completion_tokens??usage.output_tokens??'?')));
        const cached=usage?.cached_input_tokens??usage?.cache_read_input_tokens;
        if(cached>0)meta.append(create('span',t('缓存命中')+' · '+cached.toLocaleString()));
        if(m.usage&&Object.keys(m.usage).length)meta.append(create('span',t('费用')+' · '+(m.usage.actual_cost==null?t('未知'):String(m.usage.actual_cost))));
        if(edited(m))meta.append(create('span',t('已修改')));
        if(m.context)row.append(chat.contextDetails(m));
        if(meta.childElementCount)foot.append(meta);
        row.append(foot);
      }
      log.append(row);
    }
    chat.lastEvidence=chat.thread?.messages?.filter(m=>m.role==='assistant').at(-1)?.citations||[];
    chat.renderEvidence();
    const savedTop=readingPositions.get(key),
      restoreTop=same&&nearBottom&&log.scrollHeight>oldHeight?log.scrollHeight:(savedTop??oldTop);
    // Restoring a branch is positional; CSS smooth scrolling would race the
    // next switch and capture an intermediate position as the saved location.
    log.scrollTo({top:restoreTop,behavior:'instant'});
    renderedKey=key;
    if(focusMessage&&focusAction){
      const row=[...log.querySelectorAll('[data-message-id]')].find(el=>el.dataset.messageId===focusMessage);
      row?.querySelector('[data-answer-action="'+focusAction+'"]')?.focus({preventScroll:true});
      const caret=editing.get(focusMessage)?.caret;
      if(focusAction==='editor'&&caret!=null)row?.querySelector('textarea')?.setSelectionRange(caret,caret);
    }
  }
  function renderOpportunities(row,message){
    for(const item of message.opportunities||[]){
      const details=create('details',null,'memo-knowledge-result'),
        summary=create('summary',item.question,'desktop-settings-disclosure');
      details.append(summary,create('p',item.hypothesis),create('p',item.rationale),create('p',t('限制与待核实事项')+' · '+item.limitations));
      const refs=create('div',null,'memo-citations');
      (message.citations||[]).filter(r=>item.evidence_ids.includes(r.id)).forEach((r,i)=>refs.append(chat.evidenceButton(r,i)));
      details.append(refs);
      row.append(details);
    }
  }
  async function poll(){
    if(!chat.activeJob)return;
    const requested=chat.activeJob,epoch=chat.selectionEpoch,owner=chat.thread?.id;
    const ownsView=()=>chat.activeJob===requested&&chat.selectionEpoch===epoch&&chat.thread?.id===owner;
    const job=await call('memo.job_status',{job_id:requested});
    if(!ownsView())return;
    if(job.thread_id!==owner){
      chat.activeJob=null;
      busy(false);
      renderComposer();
      return;
    }
    if(job.status==='QUEUED'||job.status==='RUNNING'){
      status('#memo-chat-status',job.cancel_requested?'正在停止…':'正在回答…');
      chat.pollTimer=setTimeout(()=>poll().catch(fail),600);
      return;
    }
    try{
      if(job.status==='COMPLETE'){
        const fresh=await call('memo.thread_get',{thread_id:owner});
        if(!ownsView())return;
        saveDraft();
        chat.thread=fresh;
        loadDraft();
        await chat.refresh();
        if(ownsView()){
          renderThread();
          status('#memo-chat-status','');
        }
      }else if(job.status==='CANCELLED')status('#memo-chat-status','已停止');
      else status('#memo-chat-status',job.error||job.status,true);
    }finally{if(ownsView()){
      chat.activeJob=null;
      busy(false);
      renderComposer();
      renderThread();
    }}
  }
  async function send(e){
    e?.preventDefault();
    const question=q('#memo-question').value.trim();
    if(!question||blocked())return;
    const epoch=chat.selectionEpoch;
    saveDraft();
    chat.waitingForFiles=true;
    busy(true);
    status('#memo-chat-status','正在回答…');
    try{
      if(!chat.thread){
        const fresh=await call('memo.thread_create',{project:chat.project,temporary:q('#memo-temporary').checked});
        if(epoch!==chat.selectionEpoch)return;
        drafts.delete(chat.project+'::new');
        chat.thread=fresh;
      }
      const owner=chat.thread.id;
      if(!await chat.waitForFiles(owner)||epoch!==chat.selectionEpoch)return;
      const sentKey=draftKey(),sentBranch=chat.thread.branch_key||'root',sentText=q('#memo-question').value;
      persistDraft(owner,sentBranch,sentKey,sentText);
      const job=await call('memo.ask',{thread_id:owner,question,request_id:crypto.randomUUID(),path_token:chat.thread.path_token});
      if(drafts.get(sentKey)===sentText){
        persistDraft(owner,sentBranch,sentKey,'');
        if(draftKey()===sentKey&&q('#memo-question').value===sentText)q('#memo-question').value='';
      }
      if(epoch!==chat.selectionEpoch||chat.thread?.id!==owner)return;
      chat.activeJob=job.id;
      await chat.refresh();
      await poll();
    }catch(err){if(epoch===chat.selectionEpoch){
      busy(false);
      fail(err);
    }}finally{
      chat.waitingForFiles=false;
      renderComposer();
    }
  }
  function renderComposer(){
    if(!chat.state)return;
    const ref=chat.currentModel();
    chat.composerPicker?.render(chat.modelChoices(),ref||'');
    showWhole(q('#memo-model-label'));
    const ids=new Set(chat.thread?.artifact_ids||[]),
      groups=chat.materialGroups(chat.state.artifacts.filter(a=>ids.has(a.id))),
      host=q('#memo-attachments');
    host.replaceChildren();
    for(const group of groups){
      const a=group.items[0],card=create('div',null,'memo-attachment');
      card.dataset.artifactId=a.id;
      card.dataset.documentId=group.id;
      card.dataset.state=a.state;
      const open=button(group.title,()=>chat.previewMaterial(a),'memo-attachment-name');
      open.setAttribute('data-desktop-no-translate','');
      open.title=group.title;
      card.append(open);
      if(group.items.some(a=>a.state!=='active'))card.append(create('small',t(group.items.some(a=>a.state==='preparing')?'正在读取…':'读取失败')));
      const remove=button('×',()=>chat.removeMaterials(group.items.map(a=>a.id)),'memo-quiet-button');
      remove.setAttribute('aria-label',t('移除附件')+' '+group.title);
      remove.disabled=blocked();
      card.append(remove);
      host.append(card);
    }
    host.hidden=!groups.length;
    const count=chat.materialGroups(chat.currentMaterials()).length;
    q('#memo-composer-scope').textContent=count+' '+t('份资料')+(chat.usesProject()?' · '+t('含项目'):'');
    q('#memo-composer-scope').setAttribute('data-desktop-tip',t('本次资料'));
    q('#memo-composer-scope').setAttribute('aria-label',t('本次资料'));
    syncLocks();
    chat.renderMaterials();
    positionComposerMenu();
  }
  // The model menu opens above the input box, as a chat input's menus do: it never covers the text being written.
  // It lines up with the model button and scrolls when the space above the box is short.
  function positionComposerMenu(){
    const menu=q('#memo-composer-model-menu'),anchor=q('#memo-composer-model');
    if(!menu||menu.dataset.open!=='true')return;
    const r=anchor.getBoundingClientRect(),
      host=q('#memo-composer').getBoundingClientRect(),
      box=q('#memo-input-shell').getBoundingClientRect(),
      top=q('#memo-transcript').getBoundingClientRect().top,
      width=Math.min(320,window.innerWidth-24);
    menu.style.width=width+'px';
    menu.style.left=Math.max(12,Math.min(r.left,window.innerWidth-width-12))-host.left+'px';
    menu.style.bottom=host.bottom-box.top+6+'px';
    menu.style.maxHeight=Math.min(340,Math.max(96,box.top-top-12))+'px';
  }
  async function selectConversationModel(ref){
    if(chat.modelInFlight||chat.saveInFlight)return;
    const owner=chat.thread?.id;
    chat.modelInFlight=true;
    renderComposer();
    try{
      const params={config:{profile_ref:ref},expected_revision:chat.state.settings.revision};
      if(owner){
        const fresh=await call('memo.thread_get',{thread_id:owner});
        params.thread_id=owner;
        params.thread_revision=fresh.revision;
      }
      await call('memo.settings_save',params);
      chat.dirtyForm.delete('memo-model');
      chat.modelDraftTarget=null;
      if(owner&&chat.thread?.id===owner){
        const updated=await call('memo.thread_get',{thread_id:owner});
        if(chat.thread?.id===owner)chat.thread=updated;
      }
      await chat.refresh();
    }finally{
      chat.modelInFlight=false;
      renderComposer();
    }
  }
  Object.assign(chat,{drafts,draftRows,readingPositions,saveDraft,loadDraft,renderVersions,collapsed,editing,renderThreadHeader,renderThread,poll,send,renderComposer,positionComposerMenu,selectConversationModel});
})();
