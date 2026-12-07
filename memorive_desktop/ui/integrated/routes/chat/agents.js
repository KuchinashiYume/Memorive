/* Handing a question over to an Agent on the research Q&A page (#memo-handoff): to one of the Agents connected on
   Settings › Agent 接入 (routes/settings/developer-clients.js). One connected: the button hands to it; several: the button
   opens a menu of them, as the project menu does; none: the button is off and its tip says to connect one first.
   Part of Memorive.chatPage (base.js). */
(() => {
  'use strict';
  const chat=Memorive.chatPage,
    {q,t,create,call,status,button,field,copyText,busy}=chat,i18n=Memorive.i18n;

  // The Agents connected, in the table's order (memo.agent_connected: id, name, agent, client_id), read when the page
  // is opened.
  let connected=[];
  const showHandoff = () => {
    q('#memo-handoff').hidden = document.querySelector('.desktop-settings-shell').dataset.settingsMode === 'normal';
  };
  window.addEventListener('desktop:settings-mode-changed', showHandoff);
  showHandoff();
  async function readConnected(){
    connected=(await call('memo.agent_connected')).agents;
    const b=q('#memo-handoff'),one=connected.length===1?connected[0]:null;
    b.disabled=!connected.length;
    b.setAttribute('aria-haspopup',connected.length>1?'menu':'false');
    i18n.set(b,!connected.length?'chat.handoff.none':one?'chat.handoff.to':'chat.handoff',one&&{name:one.name},'tip');
  }
  function agentIcon(label,fn,kind){
    const b=button('',fn,`icon-button desktop-toolbar-icon desktop-toolbar-${kind==='desktop-action-close'?'ghost':'soft'} ${kind}`);  // closing is ghost everywhere (ui/LAYOUT.md)
    b.setAttribute('aria-label',t(label));
    b.dataset.desktopTip=t(label);
    return b;
  }
  // An Agent that does not run here is handed the conversation in a folder (research/workspace/agents.py
  // desktop_handoff): the prompt is copied for the person to paste into it.
  function folderHandoff(question,agent,owner){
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
    const task=field('继续研究的问题',question);
    body.append(create('strong',agent.name),task.wrap);
    const report=create('p',null,'memo-status');
    report.setAttribute('role','status');
    body.append(report);
    let prepared=null;
    const copy=agentIcon('复制提示词',async()=>{
      if(!prepared){
        if(chat.activeJob||chat.waitingForFiles)throw Error('THREAD_BUSY');
        report.textContent=t('正在准备交接资料…');
        prepared=await window.pywebview.api.memo_prepare_desktop_handoff({thread_id:owner,question:task.input.value,agent:agent.client_id});
        task.input.readOnly=true;
        const details=create('details'),summary=create('summary',t('交接内容'));
        details.append(summary,create('pre',prepared.prompt));
        if(prepared.warnings.length)details.append(create('p',t('部分资料不可用，请查看交接清单')));
        body.append(details);
        folder.hidden=false;
        status('#memo-chat-status','交接资料已准备');
      }
      await window.pywebview.api.memo_desktop_handoff_action({id:prepared.id,action:'validate'});
      await copyText(prepared.prompt);
      report.textContent=t('提示词已复制');
    },'desktop-action-copy'),
      folder=agentIcon('打开交接文件夹',()=>window.pywebview.api.memo_desktop_handoff_action({id:prepared.id,action:'folder'}),'desktop-action-folder-open');
    folder.hidden=true;
    footer.append(folder,copy);
  }
  // The hand-off, in one place: Codex and Claude Code run here on their command line (memo.agent_dispatch); the
  // service answers AGENT_HANDOFF_REQUIRED for any other Agent, or one whose command line is not here.
  async function handTo(agent){
    const question=q('#memo-question').value.trim()||chat.thread?.messages.filter(m=>m.role==='user').at(-1)?.text;
    if(!question){
      status('#memo-chat-status','先写问题',true);
      q('#memo-question').focus();
      return;
    }
    if(chat.activeJob||chat.waitingForFiles)throw Error('THREAD_BUSY');
    const owner=(await chat.ensureThread()).thread.id;
    if(!await chat.waitForFiles(owner))return;
    let job;
    try{job=await call('memo.agent_dispatch',{thread_id:owner,question,request_id:crypto.randomUUID(),agent:agent.client_id});}
    catch(e){
      if(e.message!=='AGENT_HANDOFF_REQUIRED')throw e;
      return folderHandoff(question,agent,owner);
    }
    chat.activeJob=job.id;
    q('#memo-question').value='';
    busy(true);
    status('#memo-chat-status','Agent 正在研究…');
    await chat.refresh();
    await chat.poll();
  }
  async function handoff(){
    if(connected.length===1)return handTo(connected[0]);
    if(connected.length)chat.openMenu(q('#memo-handoff'),connected.map(a=>[a.name,()=>handTo(a)]));
  }
  Object.assign(chat,{agentIcon,handoff,readConnected});
})();
