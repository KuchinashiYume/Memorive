/* The research Q&A page starts here: wires its buttons and events, loads the page's data (refresh) and
   publishes Memorive.chat (openThread, importFiles, pickFiles, configureThread, ...), used by the inbox home, the
   settings connections panel and app.py's self-test. The page's other parts are the scripts before this one in
   routes/chat (base.js first); they share state through Memorive.chatPage. */
(() => {
  'use strict';
  const chat=Memorive.chatPage,
    {q,t,call,status,fail,action,route,option,closeMenu,openMenu,busy,chatShell,chatRoot}=chat;
  async function refresh(){
    const epoch=++chat.refreshEpoch,currentProject=chat.project,selection=chat.selectionEpoch;
    const [fresh,nav]=await Promise.all([call('memo.state',{project:currentProject,view_thread_id:chat.thread?.id||''}),call('memo.conversation_index',{query:chat.searchText,archived:chat.showArchived})]);
    if(epoch!==chat.refreshEpoch||selection!==chat.selectionEpoch)return;
    const feedbackStamp=value=>JSON.stringify((value?.feedback||[]).map(p=>[p.id,p.revision,p.state]));
    let repaint=!!chat.thread&&feedbackStamp(chat.state)!==feedbackStamp(fresh);
    const preservePages=chat.navIndex?.query===nav.query&&chat.navIndex.archived===nav.archived&&chat.navIndex.nav_epoch===nav.nav_epoch&&chat.navIndex.threads.length>50;
    if(preservePages){
      nav.threads=chat.mergeRows(nav.threads,chat.navIndex.threads);
      nav.next_cursor=chat.navIndex.next_cursor;
    }
    chat.state=fresh;
    chat.navIndex=nav;
    chat.loaded=true;
    if(!chat.viewReady){
      chat.viewReady=true;
      void chat.viewReceipt('ready').catch(()=>{chat.viewReady=false;});
    }
    for(const id of ['#memo-project','#memo-settings-project']){
      const el=q(id);
      el.replaceChildren();
      for(const p of chat.state.projects)option(el,p.id,p.name);
      el.value=chat.project;
    }
    if(chat.restoreSelection){
      chat.restoreSelection=false;
      const recent=nav.threads.find(r=>r.project===chat.project);
      if(recent){
        const restored=await call('memo.thread_get',{thread_id:recent.id});
        if(epoch!==chat.refreshEpoch||selection!==chat.selectionEpoch)return;
        chat.thread=restored;
      }
    }
    const current=chat.state.threads.find(r=>r.id===chat.thread?.id);
    if(current&&current.revision>=chat.thread.revision){
      repaint ||= current.revision!==chat.thread.revision;
      chat.thread=current;
    }
    chat.renderTree();
    const job=chat.state.jobs.find(j=>j.thread_id===chat.thread?.id&&['QUEUED','RUNNING'].includes(j.status));
    if(job&&chat.activeJob!==job.id){
      clearTimeout(chat.pollTimer);
      chat.activeJob=job.id;
      busy(true);
      chat.pollTimer=setTimeout(()=>chat.poll().catch(fail),200);
    }
    chat.renderSettings();
    chat.restoreDirty();
    chat.renderThreadHeader();
    chat.renderComposer();
    for(const id of ['#memo-chat-status','#memo-settings-status','#memo-evidence-status'])
      if(q(id)?.dataset.statusKind==='service')status(id,'');
    Memorive.settingsBridge?.syncSaveState();
    if(repaint)chat.renderThread();
  }
  function initWorkspaceControls(){
    for(const selector of ['#memo-search-toggle','#memo-history-toggle','#memo-evidence-toggle']){
      const control=q(selector);
      const sync=()=>control.setAttribute('aria-pressed',control.getAttribute('aria-expanded'));
      sync();
      new MutationObserver(sync).observe(control,{attributes:true,attributeFilter:['aria-expanded']});
    }
    action('#memo-search-toggle',()=>chat.openSearch(q('#memo-search-wrap').hidden));
    q('#memo-thread-search').addEventListener('keydown',e=>{if(e.key==='Escape'){
      e.preventDefault();
      e.stopPropagation();
      chat.openSearch(false);
    }});
    const evidenceTabs=[...document.querySelectorAll('[data-memo-evidence-tab]')];
    for(const [index,b] of evidenceTabs.entries()){
      b.addEventListener('click',()=>chat.showEvidencePanel(b.dataset.memoEvidenceTab));
      b.addEventListener('keydown',e=>{
        if(!['ArrowLeft','ArrowRight','Home','End'].includes(e.key))return;
        e.preventDefault();
        const next=e.key==='Home'?0:e.key==='End'?evidenceTabs.length-1:(index+(e.key==='ArrowRight'?1:-1)+evidenceTabs.length)%evidenceTabs.length;
        evidenceTabs[next].focus();
        chat.showEvidencePanel(evidenceTabs[next].dataset.memoEvidenceTab);
      });
    }
    q('#memo-project-materials-dialog').querySelectorAll('[data-memo-project-close],#memo-project-materials-close').forEach(b=>b.addEventListener('click',()=>q('#memo-project-materials-dialog').close()));
  }

  function init(){
    if(!q('#memo-chat-page')||!q('#memo-settings-page'))return;
    for(const id of chat.formIds){
      q('#'+id)?.addEventListener('input',()=>chat.markDirty(id));
      q('#'+id)?.addEventListener('change',()=>chat.markDirty(id));
    }
    action('#memo-library-add',chat.libraryAdd);
    q('#memo-composer').addEventListener('submit',e=>chat.send(e).catch(fail));
    q('#memo-question').addEventListener('input',chat.saveDraft);
    
    q('#memo-question').addEventListener('keydown',e=>{if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing){
      e.preventDefault();
      void chat.send().catch(fail);
    }});
    q('#memo-project').onchange=e=>chat.switchProject(e.target.value).catch(fail);
    q('#memo-settings-project').onchange=e=>chat.switchProject(e.target.value).catch(fail);
    action('#memo-new-thread',()=>chat.newThread());
    initWorkspaceControls();
    action('#memo-tree-new-project',()=>chat.editProject());
    action('#memo-back-overview',chat.leaveThread);
    action('#memo-project-access',()=>Memorive.agentAccess.open({project:chat.project}));
    action('#memo-thread-menu',()=>{
      if(chat.thread)chat.threadMenu(chat.thread,q('#memo-thread-menu'));else openMenu(q('#memo-thread-menu'),[chat.temporaryItem()]);
    });
    action('#memo-archive-toggle',async()=>{
      chat.showArchived=!chat.showArchived;
      if(chat.showArchived)chat.collapsed.clear();
      q('#memo-archive-toggle').setAttribute('aria-pressed',String(chat.showArchived));
      await refresh();
    });
    action('#memo-resume-local',()=>{
      q('#memo-local-banner').hidden=true;
      q('#memo-question').focus();
    });
    q('#memo-threads').addEventListener('scroll',()=>{
      const el=q('#memo-threads');
      if(el.scrollHeight-el.scrollTop-el.clientHeight<100)void chat.loadNextPage().catch(fail);
    });
    q('#memo-threads').addEventListener('keydown',e=>{if(['End','PageDown'].includes(e.key))void chat.loadNextPage().catch(fail);});
    q('#memo-thread-search').addEventListener('input',()=>{
      clearTimeout(chat.searchTimer);
      chat.searchTimer=setTimeout(()=>{
        chat.searchText=q('#memo-thread-search').value.trim();
        refresh().catch(fail);
      },180);
    });
    document.addEventListener('pointerdown',e=>{if(chat.menu&&!chat.menu.contains(e.target))closeMenu();});
    document.addEventListener('keydown',e=>{
      if(e.key==='Escape'&&chat.menu)closeMenu(true);
      if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='k'&&Memorive.app?.inspect().active_route==='chat'){
        e.preventDefault();
        chat.openSearch(true);
      }
    });
    action('#memo-history-toggle',()=>{
      const layout=q('#memo-layout'),show=getComputedStyle(q('.memo-conversations')).display==='none';
      layout.dataset.history=String(show);
      if(show&&innerWidth<=chat.NARROW_WIDTH){
        chat.setEvidenceOpen(false);
        layout.dataset.evidence='false';
      }
      q('#memo-history-toggle').setAttribute('aria-expanded',String(show));
      q('#memo-evidence-toggle').setAttribute('aria-expanded',layout.dataset.evidence);
      // The projects list sets the page's narrowest width (--desktop-page-min): fit the window's open panels to it.
      Memorive.frames.chat?.fit();
    });
    // The handle on the projects panel's right edge collapses it; the handle on the chat's left edge opens it again.
    for(const [handle,other] of [['#memo-history-collapse','#memo-history-expand'],['#memo-history-expand','#memo-history-collapse']]){
      action(handle,()=>{
        q('#memo-history-toggle').click();
        q(other).focus({preventScroll:true});
      });
    }
    action('#memo-evidence-toggle',()=>{
      if(q('#memo-layout').dataset.evidence==='true')chat.closeEvidence();
      else chat.showEvidencePanel(chat.materialView);
    });
    action('#memo-back-chat',()=>route('chat'));
    action('#memo-configure-models',()=>{
      route('settings');
      q('.desktop-settings-category[data-category="api"]')?.click();
    });
    action('#memo-stop',()=>call('memo.cancel',{job_id:chat.activeJob}));
    action('#memo-handoff',chat.handoff);
    action('#memo-tension',chat.tension);
    action('#memo-propose',chat.propose);
    action('#memo-refresh-index',chat.refreshMaterials);
    action('#memo-reindex',chat.index);
    action('#memo-save-settings',chat.saveSettings);
    q('#memo-custom-name').addEventListener('input',chat.stageCustomAgent);
    q('#memo-custom-kind').addEventListener('change',()=>{
      chat.stageCustomAgent();
      chat.renderAgentChoices(q('#memo-agent-model').value);
    });
    q('#memo-custom-name').addEventListener('blur',()=>{
      const invalid=chat.customAgents().some(a=>a.id===chat.effectiveAgent()&&!a.name.trim());
      q('#memo-custom-error').textContent=invalid?t('请填写 Agent 名称'):'';
      q('#memo-custom-error').hidden=!invalid;
    });
    action('#memo-remove-agent',()=>{
      const id=q('#memo-agent').value;
      chat.setAgentJSON('memo-custom-agents',chat.customAgents().filter(a=>a.id!==id));
      const configs=chat.desktopConfigs();
      delete configs[id];
      chat.setAgentJSON('memo-desktop-agents',configs);
      chat.renderAgentList('codex');
      chat.markDirty('memo-agent');
      chat.renderAgentChoices();
      chat.markDirty('memo-agent-model');
    });
    q('#memo-desktop-model').addEventListener('input',chat.recordDesktopFields);
    action('#memo-pick-agent',async()=>{
      const r=await window.pywebview.api.memo_pick_agent_app();
      if(r.path){
        q('#memo-desktop-path').value=r.path;
        chat.recordDesktopFields();
      }
    });
    action('#memo-detect-agent',async()=>{
      const apps=await window.pywebview.api.memo_desktop_apps();
      if(apps[q('#memo-agent').value]){
        q('#memo-desktop-path').value='';
        chat.recordDesktopFields();
        status('#memo-aa-status','已识别桌面应用');
      }else status('#memo-aa-status','未找到桌面应用，请选择应用文件',true);
    });
    action('#memo-pick-vault',async()=>{
      const r=await window.pywebview.api.memo_pick_vault();
      if(r.path){
        q('#memo-vault').value=r.path;
        chat.markDirty('memo-vault');
      }
    });
    action('#memo-new-project',()=>{
      chat.settingsCreating=true;
      chat.settingsProject=null;
      q('#memo-project-name').value='';
      q('#memo-vault').value='';
      chat.markDirty('memo-project-name');
      chat.markDirty('memo-vault');
      q('#memo-project-name').focus();
    });
    action('#memo-save-project',chat.saveProject);
    q('#memo-memory-scope').addEventListener('change',async()=>{
      const target=q('#memo-memory-scope').value;
      if(target.startsWith('project:')&&target.slice(8)!==chat.project)await chat.switchProject(target.slice(8));
    });
    async function loadAgentConfig(){
      const info=q('#memo-agent-info');
      if(!q('#memo-agent-config-details').open)return;
      const r=await window.pywebview.api.memo_agent_config();
      info.textContent=(q('#memo-agent').value==='codex'?r.codex_config_toml:JSON.stringify({mcpServers:r.mcpServers},null,2))+'\n\n'+t('插件与 Skill')+'\n'+r.obsidian_plugin+'\n'+r.zotero_plugin+'\n'+r.skills;
    }
    q('#memo-agent-config-details').addEventListener('toggle',()=>loadAgentConfig().catch(e=>fail(e,'#memo-aa-status')));
    q('#memo-agent').addEventListener('change',()=>{
      chat.renderAgentChoices();
      q('#memo-agent-model').dispatchEvent(new Event('change',{bubbles:true}));
      loadAgentConfig().catch(e=>fail(e,'#memo-aa-status'));
    });
    // These inputs belong to the research save participant, not the model-service draft.
    for(const event of ['input','change'])q('#memo-settings-page').addEventListener(event,e=>e.stopPropagation());
    Memorive.settingsBridge?.registerSaveParticipant('research-workspace',{isDirty:chat.hasSettingsDraft,save:chat.saveSettings,discard:chat.revertSettings,validate:()=>chat.customAgentsValid()&&(!chat.hasSettingsDraft()||(Number(q('#memo-context').value)>=8000&&Number(q('#memo-context').value)<=64000&&Number.isInteger(Number(q('#memo-recent').value))&&Number(q('#memo-recent').value)>=2&&Number(q('#memo-recent').value)<=24))});
    // The agent fields are on Settings › Agent 接入.
    window.addEventListener('desktop:settings-category-changed',e=>{if(['research-workspace','agent-access'].includes(e.detail.category)){
      refresh().catch(fail);
    }});
    let lastRoute='';
    const loadRoute=()=>{
      const r=Memorive.app?.inspect().active_route;
      if(r!==lastRoute){
        lastRoute=r;
        if(r==='chat'||r==='settings')refresh().then(()=>{if(r==='chat')chat.renderThread();}).catch(fail);
      }
    };
    window.addEventListener('desktop-integrated-route',()=>{
      chat.syncVisibleThread();
      loadRoute();
    });
    window.addEventListener('pagehide',()=>{void chat.viewReceipt('closed').catch(()=>{});});
    setInterval(()=>{
      if(chat.chatIsActive()&&chat.thread){void chat.viewReceipt('heartbeat',chat.thread.id).catch(()=>{});}else{
        chat.syncVisibleThread();
        if(chat.chatIsActive())void refresh().catch(fail);
      }
    },20000);
    window.addEventListener('pywebviewready',()=>{
      lastRoute='';
      loadRoute();
    },{once:true});
    queueMicrotask(loadRoute);
    new MutationObserver(()=>{if(chat.loaded)refresh().then(chat.renderThread).catch(fail);}).observe(document.documentElement,{attributes:true,attributeFilter:['lang']});
    initAttachmentUI();
    chat.renderComposer();
    Memorive.chat={openThread:id=>chat.selectThread({id}),notify:message=>status('#memo-chat-status',message),reportImportFailure:message=>{
      chat.showEvidencePanel('materials');
      fail(Error(message),'#memo-evidence-status');
    },importFiles:chat.importFiles,pickFiles:chat.pickFiles,configureThread:chat.configureThread,renderComposer:chat.renderComposer,refreshMaterials:chat.refreshMaterials,refresh,renderThread:chat.renderThread,send:chat.send,saveSettings:chat.saveSettings,revertSettings:chat.revertSettings,hasSettingsDraft:chat.hasSettingsDraft,inspect:()=>({loaded:chat.loaded,project:chat.project,thread_id:chat.thread?.id,active_job:chat.activeJob,evidence_count:chat.lastEvidence.length}),openMaterials:chat.openMaterials,showEvidencePanel:chat.showEvidencePanel,closeEvidence:chat.closeEvidence,hasUnsavedEdits:()=>[...chat.editing.values()].some(d=>d.text!==d.original),openSearch:chat.openSearch,openSettings:()=>route('research-settings')};
  }

  function initAttachmentUI(){
    const area=chatRoot(),
      shell=chatShell(),
      panel=area.querySelector('#desktop-right-panel'),
      evidence=q('#memo-evidence-panel');
    panel.replaceChildren(evidence);
    panel.setAttribute('aria-label',t('研究资料与知识'));
    panel.classList.add('memo-shared-inspector');
    const sync=()=>{
      const open=shell.app.dataset.right==='true';
      q('#memo-layout').dataset.evidence=String(open);
      q('#memo-evidence-toggle').setAttribute('aria-expanded',String(open));
      chat.onePanelWhenNarrow();
    };
    new MutationObserver(sync).observe(shell.app,{attributes:true,attributeFilter:['data-right']});
    matchMedia(`(max-width:${chat.NARROW_WIDTH}px)`).addEventListener('change',chat.onePanelWhenNarrow);
    sync();
    chat.composerPicker=Memorive.modelPicker.bind({button:q('#memo-composer-model'),menu:q('#memo-composer-model-menu'),label:q('#memo-model-label'),
      onSelect:option=>chat.selectConversationModel(option.profileRef||null).catch(fail)});
    action('#memo-add-file',()=>chat.materialMenu(q('#memo-add-file')));
    action('#memo-add-materials',()=>chat.materialMenu(q('#memo-add-materials')));
    action('#memo-composer-scope',()=>{
      chat.showEvidencePanel('materials');
      q('#memo-material-detail').hidden=true;
      q('#memo-material-list').hidden=false;
      chat.renderMaterials();
    });
    new MutationObserver(chat.positionComposerMenu).observe(q('#memo-composer-model-menu'),{attributes:true,attributeFilter:['data-open']});
    window.addEventListener('resize',chat.positionComposerMenu);
    new ResizeObserver(chat.positionComposerMenu).observe(q('#memo-composer'));
    area.addEventListener('dragover',e=>{
      if([...e.dataTransfer?.types||[]].includes('Files')){
        e.preventDefault();
        q('#memo-input-shell').classList.add('is-file-drag');
      }
    });
    area.addEventListener('dragleave',e=>{if(!area.contains(e.relatedTarget))q('#memo-input-shell').classList.remove('is-file-drag');});
    area.addEventListener('drop',e=>{
      e.preventDefault();
      q('#memo-input-shell').classList.remove('is-file-drag');
    });
  }
  Object.assign(chat,{refresh});
  init();
})();
