/* The research Q&A page's evidence panel, shown in the window frame's right panel: an answer's evidence and
   where it sits in its source, the context sent with a question, and opening and closing the
   panel. Part of Memorive.chatPage (base.js). */
(() => {
  'use strict';
  const chat=Memorive.chatPage,
    {q,t,create,call,selected,citedTitle,fail,button,chatShell}=chat;
  function renderEvidence(){
    const target=q('#memo-evidence-list');
    target.replaceChildren();
    target.classList.toggle('memo-centered-empty',!chat.lastEvidence.length);
    if(!chat.lastEvidence.length)target.append(create('p',t('还没有引用'),'memo-empty-state'));
    for(const ref of chat.lastEvidence){
      const card=create('article',null,'memo-evidence-card'),label=create('label'),check=create('input');
      check.type='checkbox';
      check.checked=selected.has(ref.id);
      check.onchange=()=>check.checked?selected.add(ref.id):selected.delete(ref.id);
      check.hidden=true;
      label.append(check,create('h4',citedTitle(ref.title)));
      card.append(label,create('p',ref.text.slice(0,170)),create('small',evidencePlace(ref)),button('查看原文',()=>showEvidence(ref),'memo-quiet-button'));
      target.append(card);
    }
  }
  /* Where an excerpt stands: its page, else its lines in the converted text, else nothing. The lines of a text Memorive made
     itself (annotations, a bibliography) say nothing. Every excerpt label of the research page says its place this way. */
  function excerptPlace(ref){
    if(ref.page)return t('页 '+ref.page);
    if(['annotation','bibliography'].includes(ref.material)||!ref.line_start)return '';
    return 'L'+ref.line_start+(ref.line_end>ref.line_start?'–'+ref.line_end:'');
  }
  /* Where an excerpt is and what it is. */
  function evidencePlace(ref){
    return [excerptPlace(ref),
      t({note:'我的笔记',annotation:'我的批注',bibliography:'书目'}[ref.material]||(ref.kind==='derived'?'已确认知识':'原始资料'))].filter(Boolean).join(' · ');
  }
  // The button that opens the i-th excerpt an answer item or a knowledge proposal rests on.
  const evidenceButton=(ref,i)=>button(t('证据')+' '+(i+1),()=>showEvidence(ref),'memo-citation');
  async function showEvidence(ref){
    const origin=chat.materialView,owner=chat.project;
    // Where a changed source is read again depends on where it is kept. An answer's citation says it; a link opened
    // from a companion or an agent does not, and is told both.
    const fresh=await call('memo.read_evidence',{evidence_id:ref.id,project:chat.project,expected_hash:ref.content_hash})
      .catch(e=>{throw e.message==='EVIDENCE_STALE'&&ref.source_binding?Error(ref.source_binding.connection_id?'CONNECTED_SOURCE_STALE':'FOLDER_SOURCE_STALE'):e;});
    if(chat.project!==owner)return;
    showEvidencePanel('references');
    const list=q('#memo-evidence-list');
    list.classList.remove('memo-centered-empty');
    list.replaceChildren(button('‹ '+t(origin==='feedback'?'返回知识':'返回引用'),()=>{
      showEvidencePanel(origin==='feedback'?'feedback':'references');
      renderEvidence();
    },'memo-quiet-button'),create('h4',citedTitle(fresh.title)),create('small',evidencePlace(fresh)),create('pre',fresh.text),
      ...fresh.source_uri?[button(fresh.source_uri.startsWith('zotero:')?'在 Zotero 打开':'在 Obsidian 打开',()=>window.pywebview.api.memo_open_source({evidence_id:ref.id,project:chat.project,expected_hash:ref.content_hash}),'memo-quiet-button')]:[],
      button('在外部查看',()=>window.pywebview.api.memo_open_evidence({evidence_id:ref.id,project:chat.project,expected_hash:ref.content_hash}),'memo-quiet-button'));
  }
  async function openCitation({project,evidence_id,expected_hash}){
    chat.route('chat');
    if(project!==chat.project)await chat.switchProject(project);
    if(project!==chat.project)return;
    showEvidencePanel('references');
    q('#memo-evidence-list').replaceChildren();
    chat.status('#memo-evidence-status','');
    try{
      await showEvidence({id:evidence_id,content_hash:expected_hash});
    }catch(error){fail(error,'#memo-evidence-status');}
  }
  // What an answer was built from: one line of counts, the remembered notes it used, the evidence check (filled in
  // when the disclosure opens, evidence-check.js) and, folded away, the answer style's versions and instruction hash.
  function contextDetails(message){
    const details=create('details',null,'memo-saved-memory memo-context-details'),
      ids=new Set(message.context.memory_ids||[]),g=message.generation,
      facts=[t('记忆条数')+' '+ids.size,t('摘要引用消息')+' '+(message.context.summary_message_ids||[]).length,t('上下文字符数')+' '+message.context.chars];
    if(g)facts.push(t('回答风格')+' '+t(g.style.label));
    details.append(create('summary',t('使用的上下文'),'desktop-settings-disclosure'),create('p',facts.join(' · '),'memo-context-summary'));
    if(message.search_words?.length)details.append(create('p',t('检索词')+' · '+message.search_words.join(Memorive.i18n.marks().comma),'memo-context-summary'));
    const engine=message.citations?.find(item=>item.ranking?.similarity_engine)?.ranking.similarity_engine;
    const mode=engine?.startsWith('dense_and_lexical')?'dense':engine?.startsWith('lexical_fallback')?'text':'';
    if(mode)details.append(create('p',Memorive.workflowPath.text(mode),'memo-context-summary'));
    if(message.vector_coverage)details.append(create('p',t('向量')+' · '+message.vector_coverage.with_vector+' / '+message.vector_coverage.pieces,'memo-context-summary'));
    if(message.model_tries>1)details.append(create('p',t('回答请求次数')+' · '+message.model_tries,'memo-context-summary'));
    for(const m of g?.context.confirmed_memory||chat.state.memories.filter(m=>ids.has(m.id))){
      const current=chat.state.memories.find(row=>row.id===m.id);
      details.append(create('pre',current&&current.revision===m.revision?m.text:t('此记忆已变化或已遗忘')));
    }
    details.append(create('div',null,'memo-context-check'));
    if(g){
      const technical=create('details',null,'memo-saved-memory memo-context-technical');
      technical.append(create('summary',t('技术细节'),'desktop-settings-disclosure'),create('p',g.style.common_version+' / '+g.style.mode_version),create('p',t('实际指令')+' · '+g.actual_instruction_sha256));
      details.append(technical);
    }
    Memorive.evidenceCheck?.bind(details,message,{threadId:chat.thread.id,call,create,t});
    const missed={Words:'没写检索词，按问题原词检索',Similarity:'没用上向量，只按词检索'};
    for(const warning of message.ranking_warnings||[])details.append(create('small',missed[warning.component]?t(missed[warning.component]):t('部分排序信息缺失')+' · '+warning.component,'memo-inline-error'));
    return details;
  }
  // The ticked evidence; with none ticked, all evidence of the last answer.
  const chosenEvidence=()=>selected.size?[...selected]:chat.lastEvidence.map(r=>r.id);
  // At NARROW_WIDTH or less the conversation list and the evidence panel do not fit side by side (the frame
  // narrows its panels at the same width, @media(max-width:1180px) in shared/route-base.css): with both open,
  // the list closes. Run when the window gets narrower and when a tab of the open panel is shown; opening the
  // panel folds the list at any width (foldProjects).
  const NARROW_WIDTH=1180;
  function onePanelWhenNarrow(){
    if(innerWidth<=NARROW_WIDTH&&q('#memo-layout').dataset.evidence==='true')foldProjects();
  }
  // Opening the right panel, by any button, folds the projects list at every width so the conversation keeps its
  // room (workspace.js); the list opens again by its handle or button.
  function foldProjects(){
    const layout=q('#memo-layout');
    if(layout.dataset.history!=='true')return;
    layout.dataset.history='false';
    q('#memo-history-toggle').setAttribute('aria-expanded','false');
    Memorive.frames.chat?.fit();
  }
  function closeEvidence(){
    const layout=q('#memo-layout');
    if(layout.dataset.evidence!=='true')return;
    setEvidenceOpen(false);
    layout.dataset.evidence='false';
    q('#memo-evidence-toggle').setAttribute('aria-expanded','false');
  }
  function showEvidencePanel(tab='materials'){
    const layout=q('#memo-layout'),
      opening=tab==='materials'&&(layout.dataset.evidence!=='true'||chat.materialView!=='materials');
    chat.materialView=tab;
    setEvidenceOpen(true);
    layout.dataset.evidence='true';
    onePanelWhenNarrow();
    q('#memo-evidence-toggle').setAttribute('aria-expanded','true');
    q('#memo-history-toggle').setAttribute('aria-expanded',layout.dataset.history);
    for(const b of document.querySelectorAll('[data-memo-evidence-tab]')){
      b.setAttribute('aria-pressed',String(b.dataset.memoEvidenceTab===tab));
      b.setAttribute('aria-selected',String(b.dataset.memoEvidenceTab===tab));
    }
    q('#memo-material-panel').hidden=tab!=='materials';
    q('#memo-reference-panel').hidden=tab!=='references';
    q('#memo-feedback-panel').hidden=tab!=='feedback';
    q('#memo-version-panel').hidden=tab!=='versions';
    if(tab==='versions')void chat.renderVersions().catch(err=>fail(err,'#memo-evidence-status'));
    if(opening)void chat.lookOver();  // the project folder looked over (materials.js)
  }
  // Each time it opens the right panel takes 40% of the content (window-frame.js keptShare); a drag lasts until it closes.
  const setEvidenceOpen=open=>{chatShell()?.setInspector(open,{targetRatio:.4});};
  Object.assign(chat,{renderEvidence,excerptPlace,evidenceButton,showEvidence,openCitation,contextDetails,chosenEvidence,NARROW_WIDTH,onePanelWhenNarrow,foldProjects,closeEvidence,showEvidencePanel,setEvidenceOpen});
})();
