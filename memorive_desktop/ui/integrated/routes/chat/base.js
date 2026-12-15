/* The research Q&A page's shared part, loaded first of its scripts (routes/chat/*.js; workspace.js loads last).
   Holds what every part uses: small helpers (q, t, create, call, status, fail, action, button, dialog, field, the
   menus, the locks on the input box), the error texts, and what several parts read and change (the open project
   and conversation, the running job, ...). Publishes Memorive.chatPage; every later part adds the functions the
   others call, and reaches all of it as chat.<name>. */
(() => {
  'use strict';
  // What several of the page's scripts read and change. Each script reaches it, and the functions the others
  // publish, as chat.<name>.
  const chat=Memorive.chatPage={
    state:null,
    project:'default',
    thread:null,
    activeJob:null,
    pollTimer:0,
    lastEvidence:[],
    loaded:false,
    settingsProject:null,
    navIndex:null,
    searchText:'',
    showArchived:false,
    refreshEpoch:0,
    restoreSelection:false,
    selectionEpoch:0,
    pendingSelectionEpoch:-1,
    waitingForFiles:false,
    settingsCreating:false,
    saveInFlight:false,
    modelInFlight:false,
    modelDraftTarget:null,
    menu:null,
    searchTimer:0,
    viewReady:false,
    composerPicker:null,
    materialView:'materials'
  };
  const q=s=>document.querySelector(s), t=s=>Memorive.app?.translate?.(s)||s;
  const create=(tag,text,cls)=>{
    const e=document.createElement(tag);
    if(text!=null)e.textContent=text;
    if(cls)e.className=cls;
    return e;
  };
  const call=(method,params={})=>Memorive.service.call(method,params);
  const errors={CLI_WORKSPACE_PATH_TOO_LONG:'当前目录过长，请将 Memo 放入较短的目录后重试',RULE_METRIC_INVALID:'请检查指标数值、年份与来源',RULE_SOURCE_REQUIRED:'请填写指标来源',VAULT_REQUIRED:'请先选择资料文件夹',CHAT_MODEL_UNAVAILABLE:'所选模型不可用，请检查模型设置',THREAD_BUSY:'当前对话正在回答',ANSWER_VERSION_CONFLICT:'这条回答已有更新的版本，列表已刷新',ANSWER_TEXT_INVALID:'回答不能为空，也不能超过 20 万字',REVISION_CONFLICT:'内容已变化，请刷新后重试',EVIDENCE_STALE:'来源已修改，请重新读取后再提问：项目文件夹里的，打开资料栏就会重读；从 Obsidian、Zotero 或文件夹连接来的，到「设置 → 研究问答」的高级配置，在「资料」里点「检查来源更新」',FOLDER_SOURCE_STALE:'来源已修改，请打开资料栏重新读取，再重新提问',CONNECTED_SOURCE_STALE:'来源已修改，请到「设置 → 研究问答」的高级配置，在「资料」里点「检查来源更新」，再重新提问',EVIDENCE_NOT_FOUND:'引用已失效，请重新提问',EVIDENCE_INACTIVE:'引用已失效，请重新提问',CHAT_MODEL_EXECUTION_FAILED:'模型未能完成回答，请查看调用记录',TENSION_NEEDS_TWO_SOURCES:'请选择至少两份文献证据'};
  let selected=new Set();
  Object.assign(errors,{ATTACHMENT_BUSY:'正在读取附件，请稍候再操作',ATTACHMENT_INTERRUPTED:'上次读取已中断，请点击重试',COMPARISON_CONTEXT_TOO_SMALL:'当前上下文容纳不下两篇资料，请在设置中增加上下文长度',MATERIAL_NOT_READY:'有附件尚未读取成功，请在资料栏处理后发送',MATERIAL_SELECTION_EMPTY:'请添加资料，或将提问范围切换为整个项目',ATTACHMENT_FORMAT_UNSUPPORTED:'暂不支持此格式，请使用 PDF、文本、Word 或图片',ATTACHMENT_EMPTY:'文件为空',ATTACHMENT_PASSWORD_REQUIRED:'文件已加密，请先解锁后添加',ATTACHMENT_VISION_MODEL_REQUIRED:'请在输入框选择能读取图片的模型，然后重试',ATTACHMENT_VISION_UNAVAILABLE:'所选模型暂不能读取图片，请更换模型后重试',LOCAL_OCR_HTTP_400:'所选本地模型暂不能读取这张图片，请更换模型后重试',SOURCE_TOO_LARGE:'文件超过 64 MB，请拆分后添加',TENSION_NEEDS_TWO_PAPERS:'比较分析需要至少两篇不同文献，请添加另一篇后发送',THREAD_ARCHIVED:'请先恢复这条对话',MANUAL_REASON_REQUIRED:'请填写调整理由',PENALTY_REASON_REQUIRED:'请填写调整理由',AGENT_MODEL_UNAVAILABLE:'请在设置中选择可用的 Agent 模型',AGENT_RUNNER_UNAVAILABLE:'Agent 暂不可用，请检查连接设置',OPPORTUNITY_CITATION_INVALID:'Agent 返回的引用无法核对，请重试'});
  // Checking, revising and looking further for an answer (memo.answer_*, memo.coverage_probe), also asked for in words.
  Object.assign(errors,{ANSWER_NOT_FOUND:'这个对话里还没有可以核对的回答',
    REVIEW_UNAVAILABLE:'现在选的模型不能核对这条回答，请换一个和回答不同系列的模型',
    REVIEW_CONTEXT_TOO_LARGE:'要核对的内容放不进一次请求，请只核对其中一条，或在设置中增加上下文长度',
    REVIEW_PROFILE_CHANGED:'核对用的模型设置改过了，请再核对一次',
    ANSWER_CHANGED:'这条回答已经改过，请再核对一次',
    CLAIM_NOT_FOUND:'上一条回答里没有这一条，请看它的序号',
    FACET_NOT_FOUND:'没有认出要补查的方面，请写条件、方法、样本、结果或局限',
    EVIDENCE_CHANGED:errors.EVIDENCE_STALE,
    EVIDENCE_VERSION_CONFLICT:'当前资料与引用的版本不一致',
    QUESTION_EXCEEDS_CONTEXT_BUDGET:'问题和资料放不进一次请求，请减少资料，或在设置中增加上下文长度',
    EXPLICIT_MATERIAL_SCOPE_REQUIRED:'这条回答没有用到资料，没有可以补查的范围'});
  for(const code of ['REVIEW_RECEIPT_INCOMPLETE',
    'REVIEW_MODEL_IDENTITY_MISMATCH',
    'REVIEW_COVERAGE_INVALID',
    'REVIEW_RESPONSE_INVALID',
    'REVIEW_EXACT_EVIDENCE_REQUIRED',
    'REVIEW_QUOTE_NOT_IN_SOURCE'])errors[code]='核对没有得到可用的结果，请再试一次或换一个模型';
  // The desktop service is not running (shared/service.js before the window is wired to it, the service process
  // after): one sentence, and the next read that works takes it away again (refresh()).
  const SERVICE_DOWN=['APPLICATION_SERVICE_NOT_LIVE','DESKTOP_SERVICE_NOT_CONNECTED'];
  for(const code of SERVICE_DOWN)errors[code]='本地服务未连接，请重试。';
  // A cited source's kind at the end of its title, in the interface language (keys in messages.js).
  const citedTitle=title=>Memorive.words.materialTitle(String(title||''),t);
  // Text a narrow column may cut: the whole of it on hover (shared/app.js keeps a dynamic title).
  const showWhole=e=>{e.title=e.dataset.desktopDynamicTitle=e.textContent;return e;};
  function status(selector,message,error=false,kind=''){
    const e=q(selector);
    if(e){
      e.textContent=t(errors[message]||message);
      e.dataset.error=String(error);
      e.dataset.statusKind=kind;
    }
  }
  function fail(e,selector='#memo-chat-status'){status(selector,errors[e?.message]||e?.message||'操作未完成',true,SERVICE_DOWN.includes(e?.message)?'service':'');}
  function action(id,fn){
    q(id)?.addEventListener('click',async e=>{
      e.preventDefault();
      try{await fn(e);}catch(err){
        fail(err,id.startsWith('#memo-')&&q(id).closest('#memo-settings-page')?'#memo-settings-status':q(id).closest('#memo-evidence-panel')?'#memo-evidence-status':'#memo-chat-status');
      }
    });
  }
  function button(label,fn,cls='soft-button'){
    const e=create('button',label,cls);
    e.type='button';
    e.onclick=async()=>{
      // A menu item closes its menu, which removes this button, before its action can fail: pick the status line now.
      const errorTarget=e.closest('#memo-evidence-panel')?'#memo-evidence-status':'#memo-chat-status';
      e.disabled=true;
      try{await fn();}catch(err){
        const d=e.closest('dialog');
        if(d){
          let alert=d.querySelector('.memo-dialog-error');
          if(!alert){
            alert=create('p',null,'memo-status memo-dialog-error');
            alert.setAttribute('role','alert');
            d.querySelector('.memo-dialog-body').append(alert);
          }
          alert.textContent=t(errors[err?.message]||err?.message||'操作未完成');
          alert.dataset.error='true';
          alert.scrollIntoView({block:'nearest'});
        }else fail(err,errorTarget);
      }finally{e.disabled=false;}
    };
    return e;
  }
  function route(name){
    const research=name==='research-settings';
    if(research)name='settings';
    Memorive.app?.activate(name);
    if(research)q('#memo-settings-category')?.click();
    void Memorive.productBridge.dispatch('navigation.select',{route:name},'memo-workspace').catch(fail);
  }
  function dialog(title){
    const d=create('dialog',null,'memo-dialog'),
      head=create('header'),
      body=create('div',null,'memo-dialog-body'),
      footer=create('footer');
    const close=button('',()=>d.close(),'icon-button desktop-toolbar-icon desktop-toolbar-ghost desktop-action-close');
    close.setAttribute('aria-label',t('关闭'));
    close.dataset.desktopTip=t('关闭');
    head.append(create('h3',title),close);
    d.append(head,body,footer);
    const host=document.querySelector('.desktop-route-surface:not([hidden]) [id$="-preview"] .desktop-central')||document.querySelector('.desktop-route-surface:not([hidden]) [id$="-preview"]')||document.body;
    host.append(d);
    const focus=document.activeElement;
    d.addEventListener('close',()=>{
      d.remove();
      focus?.focus();
    });
    d.showModal();
    return {d,body,footer};
  }
  function field(label,value='',multiline=true){
    const wrap=create('label',null,'field-label');
    wrap.append(create('span',label));
    const input=create(multiline?'textarea':'input',null,'field');
    input.value=value;
    wrap.append(input);
    return {wrap,input};
  }
  function option(select,value,label,disabled=false){
    const o=create('option',label);
    o.value=value;
    o.disabled=disabled;
    select.append(o);
  }
  Object.assign(errors,{"AGENT_NAME_REQUIRED": "请填写 Agent 名称", "AGENT_SAVE_FIRST": "请先保存 Agent 设置", "AGENT_DESKTOP_MODEL_REQUIRED": "请先填写桌面 Agent 模型", "AGENT_DESKTOP_NOT_FOUND": "未找到桌面应用，请选择应用文件", "AGENT_APP_PATH_INVALID": "应用路径无效，请重新选择 EXE", "AGENT_CONFIG_INVALID": "请检查 Agent 配置", "HANDOFF_CHANGED": "交接文件已变化，请重新准备", "HANDOFF_NOT_FOUND": "交接资料不存在，请重新准备", "HANDOFF_VERSION_CHANGED": "研究内容已变化，请重新准备交接", "HANDOFF_SOURCE_CHANGED": "交接来源已变化，请重新读取后再准备：项目文件夹里的，打开资料栏就会重读；从 Obsidian、Zotero 或文件夹连接来的，到「设置 → 研究问答」的高级配置，在「资料」里点「检查来源更新」", "HANDOFF_THREAD_CHANGED": "原对话已不可用，请从当前对话重新交接", "HANDOFF_LEGACY_RECREATE_REQUIRED": "请重新准备带有版本记录的交接", "HANDOFF_BINDING_MISMATCH": "交接记录不匹配，请重新准备", "FEEDBACK_EVIDENCE_REQUIRED": "请选择当前有效的来源", "FEEDBACK_REVISION_PARENT_CONFLICT": "修订不能依赖将被替换的旧知识，请选择当前原始来源", "EVIDENCE_NO_CURRENT_SOURCE": "所选知识的来源已失效，请选择当前有效的原始资料", "HANDOFF_NO_CURRENT_SOURCE": "暂无可交接的有效资料，请更新来源后重新准备"});
Object.assign(errors,{"ANSWER_PATH_CHANGED": "当前回答路径已变化，请确认后重新提交", "ANSWER_ANCESTOR_CHANGED": "之前的回答已修改，请在当前路径重新提问", "RETRY_CONTEXT_EXCEEDS_CONTEXT_BUDGET": "本次风格调整超出上下文容量，请重新提问", "RETRY_TOPIC_CONTEXT_CHANGED": "课题条件已变化，请在当前资料下重新提问", "RETRY_CONTEXT_UNAVAILABLE": "此历史回答没有完整生成记录，无法重试", "RETRY_MATERIAL_SCOPE_CHANGED": "资料范围已变化，请重新提问", "MEMORY_CHANGED_DURING_REQUEST": "使用的记忆已变化，本次结果未保存", "CHAT_MODEL_CONFIGURATION_CHANGED": "模型配置已变化，请确认后重新提交", "RETRY_SIDE_EFFECT_NOT_ALLOWED": "此操作不能通过回答重试再次执行", "RETRY_MODEL_REQUIRED": "资料摘录模式不支持生成重试"});
  // Saved versions of an answer (memo.answer_*, answer_saves.py): every save keeps a version. An answer is edited
  // in place; its history shows in the right panel's "versions" tab: the versions, one compared with the current
  // version or read in full, copied or restored (as a new version). An Agent's reply can be taken over as a new
  // version of an earlier answer. Nothing here calls a model. The icons are the window's own (toolbar-icons.css).
  const ICONS={edit:'<path d="M4 20h4l10-10-4-4L4 16v4Z"/><path d="m12.5 7.5 4 4"/>',
    history:'<path d="M3 12a9 9 0 1 0 3-6.7L3 8"/><path d="M3 3v5h5"/><path d="M12 7v5l3 2"/>',
    confirm:'<path d="m5 12.5 4.2 4.2L19 7"/>',
    retry:'<path d="M3 10a9 9 0 1 1 2 8M3 4v6h6"/>',
    copy:'<rect x="8" y="8" width="13" height="13" rx="2"/><path d="M16 8V5a2 2 0 0 0-2-2H5a2 2 0 0 0-2 2v9a2 2 0 0 0 2 2h3"/>'};
  function iconButton(label,svg,fn,actionName){
    const b=button('',fn,'memo-quiet-button memo-message-icon');
    b.innerHTML='<svg viewBox="0 0 24 24" aria-hidden="true">'+svg+'</svg>';
    b.setAttribute('aria-label',t(label));
    b.dataset.desktopTip=t(label);
    b.dataset.answerAction=actionName;
    return b;
  }
  // Writes a change to a conversation against its latest revision.
  async function changeThread(method,id,params={}){
    const fresh=await call('memo.thread_get',{thread_id:id});
    return call(method,{thread_id:id,expected_revision:fresh.revision,...params});
  }
  let menuAnchor=null;
  async function copyText(text){
    const focused=document.activeElement,input=document.createElement('textarea');
    input.value=text;
    input.style.position='fixed';
    input.style.opacity='0';
    input.style.pointerEvents='none';
    document.body.append(input);
    let copied=false;
    try{
      input.select();
      copied=document.execCommand('copy');
    }finally{
      input.remove();
      if(focused?.isConnected)focused.focus({preventScroll:true});
    }
    if(!copied)throw Error('复制未完成，请在导出窗口选择文本后按 Ctrl C');
    status('#memo-chat-status','已复制');
  }
  function closeMenu(restoreFocus=false){
    if(chat.menu)Memorive.controls?.cancelAction();
    chat.menu?.remove();
    chat.menu=null;
    if(restoreFocus)menuAnchor?.focus();
    menuAnchor=null;
  }
  function openMenu(anchor,items,point){
    closeMenu();
    const host=anchor.closest('#memo-evidence-panel')||q('#memo-chat-page');
    chat.menu=create('div',null,'memo-context-menu');
    chat.menu.setAttribute('role','menu');
    menuAnchor=anchor;
    host.append(chat.menu);
    for(const [label,fn,cls,confirmationKey,options] of items){
      const b=button(t(label),async()=>{
        closeMenu();
        await fn();
      },'memo-menu-item '+(cls||''));
      if(confirmationKey){
        const execute=b.onclick;
        b.onclick=e=>{if(Memorive.controls?.confirmAction(b,confirmationKey,'再次点击确认删除'))return execute(e);};
      }
      b.setAttribute('role',options?'menuitemcheckbox':'menuitem');
      if(options){
        b.setAttribute('aria-checked',String(options.checked));
        b.disabled=!!options.disabled;
      }
      chat.menu.append(b);
    }
    const rect=anchor.getBoundingClientRect(),bounds=host.getBoundingClientRect();
    const width=chat.menu.offsetWidth,height=chat.menu.offsetHeight,sidebar=host.id==='memo-evidence-panel';
    const left=(point?.x??(sidebar?rect.right-width:rect.left))-bounds.left;
    let top=(point?.y??rect.bottom+6)-bounds.top;
    if(!point&&top+height>bounds.height-8)top=rect.top-bounds.top-height-6;
    chat.menu.style.left=Math.max(8,Math.min(left,bounds.width-width-8))+'px';
    chat.menu.style.top=Math.max(8,Math.min(top,bounds.height-height-8))+'px';
    chat.menu.querySelector('button')?.focus();
    chat.menu.onkeydown=e=>{
      const items=[...chat.menu.querySelectorAll('button')],i=items.indexOf(document.activeElement);
      if(e.key==='Escape'){
        e.preventDefault();
        e.stopPropagation();
        closeMenu(true);
      }
      if(['ArrowDown','ArrowUp','Home','End'].includes(e.key)){
        e.preventDefault();
        items[e.key==='Home'?0:e.key==='End'?items.length-1:(i+(e.key==='ArrowDown'?1:-1)+items.length)%items.length].focus();
      }
    };
  }
  // Whether the open conversation takes no new action: a job is running, a question or retry is still being sent
  // (waitingForFiles), or the conversation is archived. Every control that starts something checks this, plus its own.
  function blocked(){return !!chat.activeJob||chat.waitingForFiles||!!chat.thread?.archived;}
  // The composer's and the research settings' controls, set together after any of those states changes.
  function syncLocks(){
    const send=q('#memo-send'),model=q('#memo-adjust-model');
    send.disabled=blocked()||chat.pendingSelectionEpoch===chat.selectionEpoch;
    q('#memo-question').disabled=send.disabled;
    q('#memo-add-file').disabled=blocked();
    q('#memo-composer-model').disabled=blocked()||chat.modelInFlight||chat.saveInFlight;
    model.disabled=blocked()||chat.modelInFlight;
    q('#memo-model').disabled=model.disabled;
  }
  function busy(on){
    q('#memo-stop').hidden=!on;
    syncLocks();
  }
  const chatShell=()=>Memorive.frames.chat;
  const chatRoot=()=>q('#memo-chat-page')?.closest('.desktop-route-surface');
  Object.assign(chat,{q,t,create,call,errors,selected,citedTitle,showWhole,status,fail,action,button,route,dialog,field,option,ICONS,iconButton,changeThread,copyText,closeMenu,openMenu,blocked,syncLocks,busy,chatShell,chatRoot});
})();
