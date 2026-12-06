/* Agents on the research Q&A page: the agent choices and custom agents in the research settings, desktop agent
   apps, and handing a question over to an agent. Part of Memorive.chatPage (base.js). */
(() => {
  'use strict';
  const chat=Memorive.chatPage,
    {q,t,create,call,errors,status,button,field,option,copyText,busy}=chat;

  const customAgents=()=>JSON.parse(q('#memo-custom-agents').value||'[]');
  const desktopConfigs=()=>JSON.parse(q('#memo-desktop-agents').value||'{}');
  function isDesktopAgent(id,saved=false){
    const a=(saved?chat.state?.settings.custom_agents||[]:customAgents()).find(a=>a.id===id);
    return ['codex-desktop','claude-desktop'].includes(id)||a?.kind==='desktop';
  }
  function agentName(id){
    return {codex:'Codex CLI','claude-code':'Claude Code CLI','codex-desktop':'Codex Desktop','claude-desktop':'Claude Code Desktop',other:t('其他 Agent')}[id]||customAgents().find(a=>a.id===id)?.name||'Agent';
  }
  function setAgentJSON(id,value){
    q('#'+id).value=JSON.stringify(value);
    chat.markDirty(id);
  }
  function effectiveAgent(){
    const id=q('#memo-agent').value;
    return id==='other'&&customAgents().some(a=>a.id===chat.newCustomAgentId)?chat.newCustomAgentId:id;
  }
  function renderAgentList(selected){
    const select=q('#memo-agent');
    select.replaceChildren();
    for(const id of ['codex','claude-code','codex-desktop','claude-desktop','other'])option(select,id,agentName(id));
    for(const a of customAgents())if(a.id!==chat.newCustomAgentId)option(select,a.id,a.name);
    select.value=selected||'codex';
  }
  function renderDesktopFields(){
    const selected=q('#memo-agent').value,isNew=selected==='other',editor=q('#memo-agent-editor');
    if(isNew&&!chat.newCustomAgentId)chat.newCustomAgentId='custom-'+crypto.randomUUID();
    const id=isNew?chat.newCustomAgentId:selected,a=customAgents().find(a=>a.id===id),custom=isNew||!!a;
    const desktop=isNew?(a?.kind||'desktop')==='desktop':isDesktopAgent(id);
    const cli=q('#memo-agent-model').closest('.desktop-settings-model-setting'),
      fields=q('#memo-desktop-fields'),
      host=q(custom?'#memo-custom-models':'#memo-built-in-models');
    if(cli.parentElement!==host)host.append(cli,fields);
    q('#memo-built-in-models').hidden=custom;
    editor.hidden=!custom;
    q('#memo-agent-editor-title').textContent=t(isNew?'添加自定义 Agent':'编辑自定义 Agent');
    if(custom){
      q('#memo-custom-name').value=a?.name||'';
      q('#memo-custom-kind').value=a?.kind||'desktop';
    }
    q('#memo-remove-agent').hidden=!a||isNew;
    cli.hidden=desktop;
    fields.hidden=!desktop;
    const conf=desktopConfigs()[id]||{};
    q('#memo-desktop-model').value=conf.model||'';
    q('#memo-desktop-path').value=conf.path||'';
    q('#memo-custom-error').hidden=true;
  }
  function stageCustomAgent(){
    const selected=q('#memo-agent').value;
    if(selected!=='other'&&!customAgents().some(a=>a.id===selected))return;
    const id=selected==='other'?chat.newCustomAgentId:selected,
      all=customAgents(),
      a={id,name:q('#memo-custom-name').value,kind:q('#memo-custom-kind').value};
    const index=all.findIndex(v=>v.id===id);
    if(index<0)all.push(a);else all[index]=a;
    setAgentJSON('memo-custom-agents',all);
    renderAgentList(selected);
    q('#memo-custom-error').hidden=true;
  }
  function customAgentsValid(){return customAgents().every(a=>a.name.trim()&&['desktop','cli'].includes(a.kind));}
  function recordDesktopFields(){
    stageCustomAgent();
    const configs=desktopConfigs(),id=effectiveAgent();
    configs[id]={model:q('#memo-desktop-model').value,path:q('#memo-desktop-path').value};
    setAgentJSON('memo-desktop-agents',configs);
  }
  function agentIcon(label,fn,kind){
    const b=button('',fn,`icon-button desktop-toolbar-icon desktop-toolbar-${kind==='desktop-action-close'?'ghost':'soft'} ${kind}`);  // closing is ghost everywhere (ui/LAYOUT.md)
    b.setAttribute('aria-label',t(label));
    b.dataset.desktopTip=t(label);
    return b;
  }
  function fieldLabel(title,input){
    const label=create('label',null,'field-label');
    label.append(create('span',t(title)),input);
    return label;
  }
  async function desktopHandoff(question){
    if(chat.hasSettingsDraft())throw Error('AGENT_SAVE_FIRST');
    if(!(chat.state.settings.desktop_agents?.[chat.state.settings.agent]?.model||'').trim())throw Error('AGENT_DESKTOP_MODEL_REQUIRED');
    const owner=(await chat.ensureThread()).thread.id;
    if(!await chat.waitForFiles(owner))return;
    q('#memo-handoff-inline')?.remove();
    const panel=create('section',null,'desktop-settings-api-card memo-inline-editor');
    panel.id='memo-handoff-inline';
    const head=create('header',null,'memo-inline-heading'),
      body=create('div',null,'memo-handoff-preview'),
      footer=create('footer',null,'memo-actions');
    head.append(create('strong',t('在桌面 Agent 中继续')),agentIcon('关闭',()=>panel.remove(),'desktop-action-close'));
    panel.append(head,body,footer);
    q('#memo-chat-status').after(panel);
    panel.scrollIntoView({block:'nearest'});
    const d={body,footer};
    const task=field('继续研究的问题',question);
    d.body.append(create('strong',agentName(chat.state.settings.agent)),task.wrap,create('p',t('交接时带上现在可用的历史和来源。')));
    const report=create('p',null,'memo-status');
    report.setAttribute('role','status');
    d.body.append(report);
    let prepared=null;
    const copyPrepared=async()=>{
      await window.pywebview.api.memo_desktop_handoff_action({id:prepared.id,action:'validate'});
      await copyText(prepared.prompt);
    };
    const launch=async()=>{
      if(chat.activeJob||chat.waitingForFiles)throw Error('THREAD_BUSY');
      if(!prepared){
        report.textContent=t('正在准备交接资料…');
        prepared=await window.pywebview.api.memo_prepare_desktop_handoff({thread_id:owner,question:task.input.value});
        task.input.readOnly=true;
        const details=create('details'),summary=create('summary',t('交接内容'));
        details.append(summary,create('pre',prepared.prompt));
        if(prepared.warnings.length)details.append(create('p',t('部分资料不可用，请查看交接清单')));
        d.body.append(details);
        copy.hidden=false;
        folder.hidden=false;
      }
      await copyPrepared();
      report.textContent=t('提示词已复制');
      try{
        await window.pywebview.api.memo_desktop_handoff_action({id:prepared.id,action:'launch'});
        report.textContent=t('已请求打开应用，请粘贴提示词并发送');
        status('#memo-chat-status','交接资料已准备');
      }catch(e){
        report.textContent=t(errors[e.message]||e.message);
        report.dataset.error='true';
      }
    };
    const copy=agentIcon('复制提示词',copyPrepared,'desktop-action-copy'),
      folder=agentIcon('打开交接文件夹',()=>window.pywebview.api.memo_desktop_handoff_action({id:prepared.id,action:'folder'}),'desktop-action-folder-open');
    copy.hidden=true;
    folder.hidden=true;
    d.footer.append(copy,folder,agentIcon('打开应用并准备交接',launch,'desktop-action-external'));
  }
  async function handoff(){
    const question=q('#memo-question').value.trim()||chat.thread?.messages.filter(m=>m.role==='user').at(-1)?.text;
    if(!question){
      status('#memo-chat-status','请输入要交给 Agent 的问题',true);
      q('#memo-question').focus();
      return;
    }
    if(chat.activeJob||chat.waitingForFiles)throw Error('THREAD_BUSY');
    if(isDesktopAgent(chat.state.settings.agent,true))return desktopHandoff(question);
    const owner=(await chat.ensureThread()).thread.id;
    if(!await chat.waitForFiles(owner))return;
    const job=await call('memo.agent_dispatch',{thread_id:owner,question,request_id:crypto.randomUUID()});
    chat.activeJob=job.id;
    q('#memo-question').value='';
    busy(true);
    status('#memo-chat-status','Agent 正在研究…');
    await chat.refresh();
    await chat.poll();
  }
  function renderAgentChoices(currentRef=''){
    const agent=effectiveAgent(),select=q('#memo-agent-model');
    renderDesktopFields();
    const known={codex:['codex_cli'],'claude-code':['claude_code','claude_code_cli']};
    const options=chat.state.model_options.filter(r=>r.profile_kind==='CLI'&&(known[agent]?known[agent].includes(r.adapter_id):agent.startsWith('custom-')||!Object.values(known).flat().includes(r.adapter_id)));
    select.replaceChildren();
    option(select,'','使用常用 Agent 的可用模型');
    for(const o of options.map(m=>Memorive.words.modelOption(m,t)))option(select,o.profileRef,o.model,o.disabled);
    select.value=currentRef;
    Memorive.researchNavigation?.renderAgentOptions(options,select.value);
  }
  function updateAgentTip(){
    const name=agentName(chat.state?.settings.agent);
    q('#memo-handoff').dataset.desktopTip=t('交给 Agent')+' · '+t(name);
  }
  Object.assign(chat,{customAgents,desktopConfigs,isDesktopAgent,setAgentJSON,effectiveAgent,renderAgentList,stageCustomAgent,customAgentsValid,recordDesktopFields,agentIcon,handoff,renderAgentChoices,updateAgentTip});
})();
