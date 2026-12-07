/* Handing a question over to an Agent on the research Q&A page (#memo-handoff): to one of the Agents connected on
   Settings › Agent 接入 (routes/settings/developer-clients.js). One connected: the button hands to it; several: the button
   opens a menu of them, as the project menu does; none: the button is off and its tip says to connect one first.
   Part of Memorive.chatPage (base.js). */
(() => {
  'use strict';
  const chat=Memorive.chatPage,
    {q,t,create,call,errors,status,button,field,copyText,busy}=chat,i18n=Memorive.i18n;

  // The Agents connected, one each: the clients that are on (memo.developer_state), read when the page is opened.
  let connected=[];
  async function readConnected(){
    const state=await call('memo.developer_state'),seen=new Map();
    for(const c of state.clients)if(c.enabled&&!seen.has(c.agent||c.id))seen.set(c.agent||c.id,{id:c.agent||c.id,name:c.name});
    connected=[...seen.values()];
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
  // The desktop apps the research settings may name (research/workspace/agents.py DESKTOP_AGENTS), and custom ones.
  const desktopAgent=s=>['codex-desktop','claude-desktop'].includes(s.agent)||(s.custom_agents||[]).some(a=>a.id===s.agent&&a.kind==='desktop');
  async function desktopHandoff(question,agent){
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
    d.body.append(create('strong',agent.name),task.wrap);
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
  // The hand-off, in one place. The service still hands to the Agent the research settings name (memo.agent_dispatch,
  // memo_prepare_desktop_handoff); the one chosen here goes with it once the service takes it.
  async function handTo(agent){
    const question=q('#memo-question').value.trim()||chat.thread?.messages.filter(m=>m.role==='user').at(-1)?.text;
    if(!question){
      status('#memo-chat-status','先写问题',true);
      q('#memo-question').focus();
      return;
    }
    if(chat.activeJob||chat.waitingForFiles)throw Error('THREAD_BUSY');
    if(desktopAgent(chat.state.settings))return desktopHandoff(question,agent);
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
  async function handoff(){
    if(connected.length===1)return handTo(connected[0]);
    if(connected.length)chat.openMenu(q('#memo-handoff'),connected.map(a=>[a.name,()=>handTo(a)]));
  }
  Object.assign(chat,{agentIcon,handoff,readConnected});
})();
