/* The research settings form (#memo-settings-page): project name and folder, model, memory and interest
   settings, unsaved changes kept per field, saving and reverting. Part of Memorive.chatPage (base.js). */
(() => {
  'use strict';
  const chat=Memorive.chatPage,
    {q,t,create,call,status,button,dialog,field,option,syncLocks}=chat;
  const dirtyForm=new Map(),memoryChanges=new Map(),memoryExpanded=new Set();
  const formIds=['memo-model','memo-memory-enabled','memo-context','memo-recent','memo-project-name','memo-vault','memo-memory-text','memo-memory-scope'];
  const formKey=id=>['memo-project-name','memo-vault'].includes(id)?(chat.settingsCreating?'::new-project':chat.project)+':'+id:id;
  function markDirty(id){
    const el=q('#'+id);
    if(id==='memo-model')chat.modelDraftTarget=chat.thread?.id||null;
    dirtyForm.set(formKey(id),el.type==='checkbox'?el.checked:el.value);
    Memorive.settingsBridge?.syncSaveState();
  }
  const currentModel=()=>chat.thread&&Object.hasOwn(chat.thread,'profile_ref')?chat.thread.profile_ref:chat.state?.settings.profile_ref;
  function restoreDirty(){
    for(const id of formIds){
      const key=formKey(id),el=q('#'+id);
      if(dirtyForm.has(key)){if(el.type==='checkbox')el.checked=dirtyForm.get(key);else el.value=dirtyForm.get(key);}
    }
    syncModelPicker();
  }
  function renderSettings(){
    const s=chat.state.settings,select=q('#memo-model');
    select.replaceChildren();
    for(const o of modelChoices())option(select,o.profileRef,o.model,o.disabled);
    select.value=currentModel()||'';
    syncLocks();
    q('#memo-memory-enabled').checked=s.memory_enabled;
    q('#memo-context').value=s.context_chars;
    q('#memo-recent').value=s.recent_messages;
    chat.settingsProject=chat.settingsCreating?null:chat.state.projects.find(p=>p.id===chat.project);
    q('#memo-project-name').value=chat.settingsProject?.name||'';
    q('#memo-vault').value=chat.settingsProject?.vault||'';
    chat.indexStatus(chat.state.artifacts.filter(a=>a.state==='active').length);
    const scope=q('#memo-memory-scope'),savedScope=scope.value;
    scope.replaceChildren();
    option(scope,'user','所有项目');
    for(const p of chat.state.projects)option(scope,'project:'+p.id,p.name+' · '+t('项目记忆'));
    scope.value=dirtyForm.get('memo-memory-scope')||savedScope||'project:'+chat.project;
    if(!scope.value)scope.value='project:'+chat.project;
    renderMemories();
    syncModelPicker();
    window.dispatchEvent(new Event('desktop:research-settings-shown'));
    chat.renderHealth().catch(()=>{});
    const feedback=q('#memo-feedback-list');
    feedback.replaceChildren();
    if(chat.thread?.messages?.some(m=>m.knowledge_draft_issue))feedback.append(create('p',t('部分草稿没通过核对'),'memo-inline-error'));
    feedback.classList.toggle('memo-centered-empty',!chat.state.feedback.length);
    if(!chat.state.feedback.length)feedback.append(create('p',t('尚无待审核草稿'),'memo-empty-state'));
    for(const p of chat.state.feedback){
      const box=create('article',null,'memo-review');
      box.dataset.feedbackId=p.id;
      box.append(...chat.proposalBody(p));
      // One row: the evidence chips, then the state as a dot with its word on hover and each action as an icon with
      // its name on hover. Confirming, rejecting or retracting opens the reason field in place, with that decision's
      // own button (knowledge.js); the reason may stay empty. Each decision refreshes the page.
      const actions=create('div',null,'memo-actions memo-knowledge-actions'),refs=create('div',null,'memo-citations');
      p.parents.forEach((r,i)=>refs.append(chat.evidenceButton(r,i)));
      actions.append(refs);
      const decide=(label,send)=>()=>{
        box.querySelector('.memo-knowledge-editor')?.remove();
        const step=create('div',null,'memo-knowledge-editor'),why=chat.reasonField(step,false),bar=create('div',null,'memo-actions');
        bar.append(button(label,()=>send(why.value),'primary-button'),button('取消',()=>step.remove(),'soft-button'));
        step.append(bar);
        box.append(step);
        why.focus();
      };
      if(p.state==='review_pending'){
        actions.append(chat.agentIcon('确认加入知识',decide('确认加入知识',reason=>chat.review(p,reason)),'desktop-action-confirm'),
          chat.agentIcon('拒绝',decide('拒绝',async reason=>{
            await call('memo.feedback_review',{identity:p.id,expected_revision:p.revision,proposal_hash:p.proposal_hash,decision:'reject',confirmed:true,reason});
            await chat.refresh();
          }),'desktop-action-cancel'));
      } else {
        const word=chat.proposalState(p),dot=create('span',null,'status-dot '+(p.state==='active'?'green':'neutral'));
        dot.setAttribute('role','img');
        dot.setAttribute('aria-label',word);
        dot.dataset.desktopTip=word;
        actions.append(dot);
        if(p.state==='active')actions.append(chat.agentIcon('撤回知识',decide('撤回知识',async reason=>{
          await call('memo.feedback_retract',{identity:p.id,expected_revision:p.revision,confirmed:true,reason});
          await chat.refresh();
        }),'desktop-action-undo'));
      }
      if(!p.superseded_by)actions.append(chat.agentIcon(p.state==='review_pending'?'编辑草稿':'修订或复核',()=>chat.editFeedback(p),'desktop-action-edit'));
      if(p.state==='active'){
        const a=chat.state.artifacts.find(a=>a.id===p.artifact_id);
        if(a)actions.append(chat.agentIcon('重要性与记录',()=>chat.previewMaterial(a),'desktop-action-preview'));
      }
      if(p.superseded_by)actions.append(create('small',t('已有更新版本')));
      box.append(actions);
      feedback.append(box);
    }
  }
const preferenceIds=formIds.filter(id=>!['memo-project-name','memo-vault','memo-memory-text','memo-memory-scope'].includes(id));
  function hasSettingsDraft(){
    return preferenceIds.some(id=>dirtyForm.has(id))||!!q('#memo-memory-text').value.trim()||memoryChanges.size>0;
  }
  async function saveProject(){
    const savedKeys=['memo-project-name','memo-vault'].map(formKey);
    const r=await call('memo.project_save',{name:q('#memo-project-name').value,vault:q('#memo-vault').value||null,project:chat.settingsProject?.id||null,expected_revision:chat.settingsProject?.revision||0});
    savedKeys.forEach(key=>dirtyForm.delete(key));
    if(r.id===chat.project)await chat.refresh();else await chat.switchProject(r.id);
    if(r.vault)await chat.index();
    chat.renderThread();
    return r;
  }
  async function saveSettings(){
    if(chat.saveInFlight)return {status:'BUSY'};
    chat.saveInFlight=true;
    try{
    if(preferenceIds.some(id=>dirtyForm.has(id))){
      const config={memory_enabled:q('#memo-memory-enabled').checked,context_chars:Number(q('#memo-context').value),recent_messages:Number(q('#memo-recent').value)},
        params={config,expected_revision:chat.state.settings.revision};
      if(dirtyForm.has('memo-model')){
        config.profile_ref=q('#memo-model').value||null;
        if(chat.modelDraftTarget){
          const owner=await call('memo.thread_get',{thread_id:chat.modelDraftTarget});
          params.thread_id=owner.id;
          params.thread_revision=owner.revision;
        }
      }
      await call('memo.settings_save',params);
      if(params.thread_id&&chat.thread?.id===params.thread_id){
        const updated=await call('memo.thread_get',{thread_id:params.thread_id});
        if(chat.thread?.id===updated.id)chat.thread=updated;
      }
      chat.modelDraftTarget=null;
      preferenceIds.forEach(id=>dirtyForm.delete(id));
    }
    for(const [id,change] of [...memoryChanges]){
      if(change.remove)await call('memo.memory_forget',{memory_id:id,expected_revision:change.original.revision});
      else await call('memo.memory_save',{text:change.text,scope:change.original.scope,project:change.original.project,memory_id:id,expected_revision:change.original.revision});
      memoryChanges.delete(id);
    }
    const memoryText=q('#memo-memory-text').value.trim();
    if(memoryText){
      const target=q('#memo-memory-scope').value;
      await call('memo.memory_save',{text:memoryText,scope:target==='user'?'user':'project',project:target==='user'?chat.project:target.slice(8)});
      q('#memo-memory-text').value='';
      dirtyForm.delete('memo-memory-text');
    }
    await chat.refresh();
    status('#memo-settings-status','');
    return {status:'PASS'};
    }finally{
      chat.saveInFlight=false;
      Memorive.settingsBridge?.syncSaveState();
    }
  }
  async function revertSettings(){
    chat.modelDraftTarget=null;
    preferenceIds.forEach(id=>dirtyForm.delete(id));
    ['memo-project-name','memo-vault'].forEach(id=>dirtyForm.delete(formKey(id)));
    memoryChanges.clear();
    dirtyForm.delete('memo-memory-text');
    dirtyForm.delete('memo-memory-scope');
    q('#memo-memory-text').value='';
    chat.settingsCreating=false;
    await chat.refresh();
    status('#memo-settings-status','');
    return {status:'PASS'};
  }

  // The research models as picker choices, "search only" first: the composer's picker, the settings' picker and #memo-model.
  function modelChoices(){return [Memorive.words.noModelOption(t),...chat.state.model_options.map(m=>Memorive.words.modelOption(m,t))];}
  function syncModelPicker(){
    if(!chat.state)return;
    Memorive.researchNavigation?.renderModelOptions(modelChoices(),q('#memo-model').value);
  }
  function renderMemories(){
    const list=q('#memo-memory-list');
    list.replaceChildren();
    for(const original of chat.state.memories){
      const change=memoryChanges.get(original.id),text=change?.text??original.text;
      const row=create('details',null,'desktop-settings-local-model-advanced memo-saved-memory');
      row.dataset.memoryId=original.id;
      row.open=memoryExpanded.has(original.id);
      row.ontoggle=()=>row.open?memoryExpanded.add(original.id):memoryExpanded.delete(original.id);
      const summary=create('summary',null,'desktop-settings-disclosure'),copy=create('span',null,'switch-copy');
      const label=original.scope==='user'?t('所有项目'):(chat.state.projects.find(p=>p.id===original.project)?.name||original.project);
      const excerpt=create('strong',text.length>70?text.slice(0,70)+'…':text);
      excerpt.setAttribute('data-desktop-no-translate','');
      copy.append(excerpt,create('small',label+(change?' · '+t(change.remove?'待遗忘':'待保存'):'')));
      const arrow=create('span','›','desktop-settings-disclosure-icon');
      arrow.setAttribute('aria-hidden','true');
      summary.append(copy,arrow);
      const body=create('div',null,'memo-memory-detail'),content=create('p',text);
      content.setAttribute('data-desktop-no-translate','');
      body.append(content);
      const actions=create('div',null,'memo-actions');
      actions.append(button('编辑',()=>{
        const d=dialog('编辑记忆'),f=field('记忆内容',text);
        d.body.append(f.wrap);
        d.footer.append(button('取消',()=>d.d.close()),button('应用修改',()=>{
          if(!f.input.value.trim())throw Error('请输入记忆内容');
          memoryChanges.set(original.id,{original,text:f.input.value.trim()});
          d.d.close();
          renderMemories();
          Memorive.settingsBridge?.syncSaveState();
        },'primary-button'));
      },'memo-quiet-button'),button(change?.remove?'取消遗忘':'遗忘',()=>{
        if(change?.remove)memoryChanges.delete(original.id);else memoryChanges.set(original.id,{original,remove:true});
        renderMemories();
        Memorive.settingsBridge?.syncSaveState();
      },'memo-quiet-button'));
      body.append(actions);
      row.append(summary,body);
      list.append(row);
    }
  }
  Object.assign(chat,{dirtyForm,formIds,markDirty,currentModel,restoreDirty,renderSettings,hasSettingsDraft,saveProject,saveSettings,revertSettings,modelChoices});
})();
