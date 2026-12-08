/* The research Q&A page's projects and conversations: the list with its pages, search and archive, the row
   menus (rename, duplicate, archive, forget), switching project or conversation, and the receipts that tell the
   service which conversation is on screen. Part of Memorive.chatPage (base.js). */
(() => {
  'use strict';
  const chat=Memorive.chatPage,
    {q,t,create,call,selected,status,fail,button,dialog,field,changeThread,copyText,closeMenu,openMenu,busy}=chat;
  const viewClient=crypto.randomUUID().replaceAll('-','');
  let viewSequence=0,
    visibleThread=null,
    pageLoading=false;
  const chatIsActive=()=>Memorive.app?.inspect().active_route==='chat';
  async function viewReceipt(action,owner=null,opening=false){
    const receipt=await call('memo.thread_view',{client_id:viewClient+(opening?'_opening':''),sequence:++viewSequence,action,thread_id:owner});
    if(action==='heartbeat'&&receipt.nav_epoch!==undefined&&chat.navIndex.nav_epoch!==undefined&&receipt.nav_epoch!==chat.navIndex.nav_epoch)await chat.refresh();
    return receipt;
  }
  function syncVisibleThread(){
    const owner=chatIsActive()?chat.thread?.id||null:null;
    if(owner===visibleThread)return;
    visibleThread=owner;
    void viewReceipt(owner?'visible':'closed',owner).catch(()=>{visibleThread=null;});
  }
  async function recordDisplayed(owner,epoch){
    await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)));
    if(epoch!==chat.selectionEpoch||chat.thread?.id!==owner||!chatIsActive()||document.hidden||q('#memo-transcript').dataset.threadId!==owner)return;
    visibleThread=owner;
    await viewReceipt('displayed',owner);
  }
  // The first list's conversations, then those of the second it does not already have.
  function mergeRows(first,rest){
    const seen=new Set(first.map(r=>r.id));
    return first.concat(rest.filter(r=>!seen.has(r.id)));
  }
  async function loadNextPage(){
    if(pageLoading||!chat.navIndex?.next_cursor)return;
    const cursor=chat.navIndex.next_cursor,epoch=chat.refreshEpoch,query=chat.searchText,archived=chat.showArchived;
    pageLoading=true;
    try{
      const page=await call('memo.conversation_index',{query,archived,cursor});
      if(epoch!==chat.refreshEpoch||query!==chat.searchText||archived!==chat.showArchived)return;
      chat.navIndex={...page,threads:mergeRows(chat.navIndex.threads,page.threads)};
      renderTree();
    }finally{pageLoading=false;}
  }
  // Before another conversation or project shows: late replies for the old one are dropped,
  // its draft is kept, menus close and its job is no longer polled. Returns the new selection number.
  function leaveCurrent(){
    const epoch=++chat.selectionEpoch;
    chat.saveDraft();
    closeMenu();
    clearTimeout(chat.pollTimer);
    chat.activeJob=null;
    return epoch;
  }
  async function selectThread(row){
    const epoch=leaveCurrent();
    chat.pendingSelectionEpoch=epoch;
    busy(true);
    try{
      await viewReceipt('opening',row.id,true);
      if(epoch!==chat.selectionEpoch)return;
      let fresh=await call('memo.thread_get',{thread_id:row.id});
      if(epoch!==chat.selectionEpoch)return;
      if((chat.searchText||row.found)&&row.matching_answer_ids?.length){
        fresh=await call('memo.answer_select',{thread_id:row.id,answer_id:row.matching_answer_ids[0],expected_revision:fresh.revision});
        if(epoch!==chat.selectionEpoch)return;
      }
      clearTimeout(chat.pollTimer);
      chat.activeJob=null;
      chat.project=fresh.project;
      chat.thread=fresh;
      selected.clear();
      chat.loadDraft();
      q('#memo-local-banner').hidden=true;
      await chat.refresh();
      if(epoch===chat.selectionEpoch){
        chat.renderThread();
        await recordDisplayed(row.id,epoch);
      }
    }finally{
      if(chat.pendingSelectionEpoch===epoch){
        void viewReceipt('closed',null,true).catch(()=>{});
        chat.pendingSelectionEpoch=-1;
        busy(!!chat.activeJob);
        chat.renderThreadHeader();
        chat.renderComposer();
      }
    }
  }
  function leaveThread(){
    leaveCurrent();
    chat.thread=null;
    selected.clear();
    busy(false);
    chat.loadDraft();
    q('#memo-local-banner').hidden=true;
    status('#memo-chat-status','');
    renderTree();
    chat.renderThread();
    chat.renderComposer();
  }
  // Makes a conversation and opens it. Returns it with the selection number that shows it; that number is already
  // stale when the user moved on while it was being made.
  async function newThread(target=chat.project,temporary=q('#memo-temporary').checked){
    const epoch=leaveCurrent();
    busy(false);
    const fresh=await call('memo.thread_create',{project:target,temporary}),made={thread:fresh,epoch};
    if(epoch!==chat.selectionEpoch)return made;
    clearTimeout(chat.pollTimer);
    chat.activeJob=null;
    chat.project=target;
    chat.thread=fresh;
    chat.showArchived=false;
    q('#memo-archive-toggle').setAttribute('aria-pressed','false');
    chat.collapsed.delete(chat.project);
    selected.clear();
    chat.loadDraft();
    q('#memo-local-banner').hidden=true;
    await chat.refresh();
    if(epoch===chat.selectionEpoch){
      chat.renderThread();
      q('#memo-question').focus();
      await recordDisplayed(fresh.id,epoch);
    }
    return made;
  }
  function renderTree(){
    const tree=q('#memo-threads'),
      scrollTop=tree.scrollTop,
      focusRow=tree.contains(document.activeElement)?document.activeElement.closest('[data-thread-id]')?.dataset.threadId:null;
    tree.replaceChildren();
    for(const p of chat.navIndex.projects){
      const rows=chat.navIndex.threads.filter(r=>r.project===p.id);
      if((chat.searchText||chat.showArchived)&&!rows.length)continue;
      const group=create('section',null,'memo-project-group');
      group.dataset.projectId=p.id;
      const head=create('div',null,'memo-project-row'),
        toggle=button('',()=>{
          chat.collapsed.has(p.id)?chat.collapsed.delete(p.id):chat.collapsed.add(p.id);
          renderTree();
        },'memo-project-toggle');
      toggle.title=p.name;
      toggle.setAttribute('aria-expanded',String(!chat.collapsed.has(p.id)||!!chat.searchText||chat.showArchived));
      toggle.append(create('span',chat.collapsed.has(p.id)&&!chat.searchText&&!chat.showArchived?'›':'⌄','memo-tree-chevron'),create('span',p.name,'memo-project-name'),create('small',String(rows.length),'memo-project-count'));
      head.append(toggle);
      const projectMore=button('···',()=>projectMenu(p,projectMore),'memo-icon-action');
      projectMore.setAttribute('aria-label',t('项目操作'));
      head.append(projectMore);
      group.append(head);
      if(!chat.collapsed.has(p.id)||chat.searchText||chat.showArchived){
        const list=create('div',null,'memo-project-threads');
        for(const row of rows){
          const wrap=create('div',null,'memo-thread-row');
          wrap.dataset.threadId=row.id;
          wrap.setAttribute('aria-current',String(chat.thread?.id===row.id));
          const b=button('',()=>selectThread(row),'memo-thread');
          b.append(create('span',(row.pinned?'· ':'')+row.title,'memo-thread-name'));
          const meta=(chat.showArchived?p.name+' · ':'')+(row.excerpt||(row.temporary?t('临时对话'):t((row.question_count??Number((row.message_count/2).toFixed(0)))+' 轮')));
          b.append(create('small',meta));
          b.setAttribute('aria-current',String(chat.thread?.id===row.id));
          b.title=row.title;
          const more=button('···',()=>threadMenu(row,more),'memo-icon-action memo-thread-more');
          more.setAttribute('aria-label',t('对话操作')+' '+row.title);
          wrap.append(b,more);
          wrap.oncontextmenu=e=>{
            e.preventDefault();
            threadMenu(row,wrap,{x:e.clientX,y:e.clientY});
          };
          wrap.onkeydown=e=>{if(e.key==='ContextMenu'||e.shiftKey&&e.key==='F10'){
            e.preventDefault();
            threadMenu(row,wrap);
          }};
          list.append(wrap);
        }
        if(!rows.length)list.append(button('＋ 新对话',()=>newThread(p.id),'memo-empty-project'));
        group.append(list);
      }
      tree.append(group);
    }
    if(chat.showArchived&&!chat.navIndex.threads.length)tree.append(create('p',t('暂无归档对话'),'memo-tree-empty'));
    if(chat.searchText&&!chat.navIndex.threads.length)tree.append(create('p','没有匹配的对话','memo-tree-empty'));
    q('#memo-thread-count').textContent=chat.navIndex.threads.length+(chat.navIndex.next_cursor?'+':'')+' '+t(chat.showArchived?'条归档对话':'条对话');
    if(focusRow)tree.querySelector('[data-thread-id="'+CSS.escape(focusRow)+'"] .memo-thread')?.focus({preventScroll:true});
    tree.scrollTop=scrollTop;
    if(!chat.navIndex.threads.length&&chat.navIndex.next_cursor)setTimeout(()=>{void loadNextPage().catch(fail);},100);
  }
  function projectMenu(p,anchor){
    openMenu(anchor,[['新建对话',()=>newThread(p.id)],['重命名项目',()=>editProject(p)],['项目资料',()=>chat.openMaterials(p.id)]]);
  }
  function editProject(p=null){
    const d=dialog(p?'重命名项目':'新建项目'),f=field('项目名称',p?.name||'',false);
    d.body.append(f.wrap);
    d.footer.append(button('取消',()=>d.d.close()),button('保存',async()=>{
      const fresh=p?chat.state.projects.find(r=>r.id===p.id):null;
      const row=await call('memo.project_save',{name:f.input.value,vault:fresh?.vault||null,project:fresh?.id||null,expected_revision:fresh?.revision||0});
      d.d.close();
      await switchProject(row.id);
    },'primary-button'));
    f.input.focus();
  }
  async function mutateThread(row,changes){
    const result=await changeThread('memo.thread_update',row.id,{changes});
    if(chat.thread?.id===row.id){
      chat.thread=result;
      if(result.archived&&!chat.showArchived){
        chat.saveDraft();
        chat.thread=null;
        chat.loadDraft();
      }
    }
    await chat.refresh();
    chat.renderThread();
  }
  // In a conversation: a new conversation, temporary or not (the item shows whether the open one is). In the
  // overview (a conversation's menu in the list): a new temporary conversation, opened at once.
  function temporaryItem(){
    if(!chat.thread)return ['新建临时对话',()=>newThread(chat.project,true)];
    return ['临时对话',async()=>{
      q('#memo-temporary').checked=!q('#memo-temporary').checked;
      await newThread();
    },'',null,{checked:q('#memo-temporary').checked,disabled:!!chat.activeJob}];
  }
  function threadMenu(row,anchor,point){openMenu(anchor,[
    ['重命名',()=>{
      const d=dialog('重命名对话'),f=field('对话标题',row.title,false);
      d.body.append(f.wrap);
      d.footer.append(button('取消',()=>d.d.close()),button('保存',async()=>{
        await mutateThread(row,{title:f.input.value});
        d.d.close();
      },'primary-button'));
      f.input.focus();
      f.input.select();
    }],
    [row.pinned?'取消置顶':'置顶',()=>mutateThread(row,{pinned:!row.pinned})],
    [row.archived?'恢复到项目':'归档',()=>mutateThread(row,{archived:!row.archived})],
    ['复制对话',async()=>{
      const result=await changeThread('memo.thread_duplicate',row.id);
      chat.showArchived=false;
      await selectThread(result);
    }],
    ['导出对话文本',async()=>{
      const out=await call('memo.thread_export',{thread_id:row.id});
      const d=dialog('导出对话文本'),f=field('可复制的 Markdown',out.text);
      f.input.readOnly=true;
      f.input.style.minHeight='240px';
      d.body.append(f.wrap);
      d.footer.append(button('全选文本',()=>{
        f.input.focus();
        f.input.select();
      }),button('复制',async()=>{
        await copyText(out.text);
        status('#memo-chat-status','对话文本已复制');
        d.d.close();
      },'primary-button'));
    }],
    temporaryItem(),
    ['删除对话',()=>deleteThread(row),'memo-menu-danger','delete-thread:'+row.id]
  ],point);}
  async function deleteThread(row){
    await changeThread('memo.thread_forget',row.id);
    // Its answers being edited go with it (open or not), so closing the window does not ask about them.
    for(const [id,draft] of chat.editing)if(draft.thread===row.id)chat.editing.delete(id);
    if(chat.thread?.id===row.id){
      chat.selectionEpoch++;
      for(const key of chat.drafts.keys())if(key.startsWith(chat.thread.id+'::')){
        chat.drafts.delete(key);
        chat.draftRows.delete(key);
        chat.readingPositions.delete(key);
      }
      chat.thread=null;
      chat.loadDraft();
      chat.activeJob=null;
      busy(false);
    }
    await chat.refresh();
    chat.renderThread();
  }
  async function switchProject(value){
    const epoch=leaveCurrent();
    chat.settingsCreating=false;
    busy(false);
    chat.project=value;
    chat.thread=null;
    selected.clear();
    chat.loadDraft();
    await chat.refresh();
    if(epoch===chat.selectionEpoch)chat.renderThread();
  }
  // The box at the top of the page, always shown (Ctrl+K goes to it): what is typed narrows the conversation list as
  // before, and a list under the box shows library papers by short name, title, author or DOI (library.list_artifacts,
  // the library's own search) and earlier answers by their words (memo.conversation_index, the list's own search).
  // Nothing is indexed anew and no model is asked. A paper opens in the library; an answer opens in its conversation.
  function openSearch(open){
    const input=q('#memo-thread-search');
    if(open){
      input.focus();
      input.select();
      return;
    }
    clearTimeout(chat.searchTimer);
    input.value='';
    chat.searchText='';
    void find('');
    chat.refresh().catch(fail);
  }
  let findEpoch=0;
  async function find(term){
    const own=++findEpoch,box=q('#memo-find-results'),input=q('#memo-thread-search');
    if(!term){
      box.hidden=true;
      box.replaceChildren();
      input.setAttribute('aria-expanded','false');
      return;
    }
    const [papers,answers]=await Promise.all([
      call('library.list_artifacts',{view:'literature',search:term,status_filter:'all',kind_filter:'all',page:1,page_size:5}).then(r=>r.rows||[],()=>[]),
      call('memo.conversation_index',{query:term,archived:false}).then(r=>(r.threads||[]).slice(0,5),()=>[])]);
    if(own!==findEpoch)return;
    const item=(name,about,open)=>{
      const b=button('',async()=>{
        openSearch(false);
        await open();
      },'memo-menu-item');
      b.append(create('strong',name),...(about?[create('small',about)]:[]));
      return b;
    };
    const groups=[
      ['chat.find.papers',papers.map(r=>{
        const about=r.bibliography||{};
        return item(r.short_name||about.title||r.display_name,[(about.authors||[]).slice(0,3).join(', '),about.year].filter(Boolean).join(' · '),
          ()=>Memorive.libraryBridge.openArtifactByLocator(r.stable_locator));
      })],
      ['chat.find.answers',answers.map(r=>item(r.title||t('新对话'),r.excerpt,()=>openFound(r)))]];
    box.replaceChildren();
    for(const [key,items] of groups){
      if(!items.length)continue;
      const head=create('small');
      Memorive.i18n.set(head,key);
      box.append(head,...items);
    }
    if(!box.childElementCount){
      const none=create('small');
      Memorive.i18n.set(none,'chat.find.none');
      box.append(none);
    }
    box.hidden=false;
    input.setAttribute('aria-expanded','true');
  }
  // An answer found by its words: its conversation opens with that answer chosen and in view.
  async function openFound(row){
    await selectThread({...row,found:true});
    const id=row.matching_answer_ids?.[0];
    if(id)[...q('#memo-transcript').querySelectorAll('[data-message-id]')].find(el=>el.dataset.messageId===id)?.scrollIntoView({block:'center'});
  }
  Object.assign(chat,{chatIsActive,viewReceipt,syncVisibleThread,mergeRows,loadNextPage,selectThread,leaveThread,newThread,renderTree,editProject,temporaryItem,threadMenu,switchProject,openSearch,find});
})();
