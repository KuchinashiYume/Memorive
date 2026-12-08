/* Knowledge proposals on the research Q&A page: drafting one from evidence, revising it, the knowledge panel's
   health notes, and accepting a proposal, each with an optional reason; why each version says what it says.
   Part of Memorive.chatPage (base.js). */
(() => {
  'use strict';
  const chat=Memorive.chatPage,
    {q,t,create,call,button,route,dialog,field,option}=chat;
  // A knowledge proposal's fields: the draft dialog and the revision editor ask for them, the answer and the knowledge
  // panel show them (proposalBody) with the proposal's state once it is reviewed (proposalState).
  const KNOWLEDGE_FIELDS=[['title','标题'],['claim','可复用结论'],['scope','适用范围'],['limitations','限制与待核实事项']];
  function knowledgeFields(host,values={}){
    const fields={};
    for(const [key,label] of KNOWLEDGE_FIELDS){
      fields[key]=field(label,values[key],key!=='title');
      host.append(fields[key].wrap);
    }
    return fields;
  }
  const fieldValues=fields=>Object.fromEntries(Object.entries(fields).map(([key,f])=>[key,f.input.value]));
  const said=(tag,key,values)=>{const e=create(tag);Memorive.i18n.set(e,key,values);return e;};
  // Why this version: a reason saved with it or with a decision on it (empty: none), research_ingest.py.
  function reasonField(host,multiline=true){
    const f=field('','',multiline);
    Memorive.i18n.set(f.wrap.firstChild,'chat.knowledge.reason');
    host.append(f.wrap);
    return f.input;
  }
  // The conclusion as the heading, then its scope and limits and, quieter still, why it says so and who decided (small
  // text, the sizes of typography.css). The title is a short name of the same conclusion (the editor and the knowledge
  // file keep it); shown above the conclusion it said the same thing twice.
  function proposalBody(p){
    const notes=KNOWLEDGE_FIELDS.slice(2).map(([key,label])=>{
      const line=create('p',null,'memo-knowledge-note');
      line.append(create('span',t(label),'memo-knowledge-label'),' · '+p[key]);
      return line;
    });
    return [create('h4',p.claim,'memo-knowledge-claim'),...notes,...whyBody(p)];
  }
  // The reason given for a version, or that none was; the Agent that proposed it; the person's decisions on it, each
  // with its time and reason.
  function whyBody(p){
    const reason=create('p',null,'memo-knowledge-caption');
    reason.append(said('span','chat.knowledge.reason'),' · ',p.reason?p.reason:said('span','chat.knowledge.reason.none'));
    const lines=[reason];
    if(p.proposer?.as==='agent'){
      const by=said('p','chat.knowledge.proposed_by',{name:p.proposer.name||'Agent'});
      by.className='memo-knowledge-caption';
      lines.push(by);
    }
    for(const d of p.judgments||[]){
      const line=create('p',null,'memo-knowledge-caption');
      line.append(said('span','chat.knowledge.'+d.decision),' · '+Memorive.i18n.dateTime(d.at)+(d.reason?' · '+d.reason:''));
      lines.push(line);
    }
    return lines;
  }
  const proposalState=p=>t(({active:'已进入检索',retracted:'已撤回',rejected:'已拒绝'})[p.state]||p.state);
  async function editFeedback(proposal){
    const target=q('#memo-feedback-list');
    target.replaceChildren();
    target.append(button('‹ '+t('返回知识'),()=>chat.refresh(),'memo-quiet-button'));
    const editor=create('div',null,'memo-knowledge-editor');
    target.append(editor);
    const fields=knowledgeFields(editor,proposal);
    const sources=create('fieldset'),choices=[],previous=new Set(proposal.parents.map(r=>r.id));
    sources.append(create('legend',t('核对本次修订的来源')));
    editor.append(sources);
    const candidates=new Map([...proposal.parents,...chat.lastEvidence].map(r=>[r.id,r]));
    for(const ref of candidates.values()){
      let current;
      try{
        current=await call('memo.read_evidence',{evidence_id:ref.id,project:chat.project,expected_hash:ref.content_hash});
      }catch(e){
        if(!['EVIDENCE_STALE','EVIDENCE_NOT_FOUND','EVIDENCE_INACTIVE','EVIDENCE_PROJECT_MISMATCH','EVIDENCE_VERSION_CONFLICT'].includes(e.message))throw e;
        continue;
      }
      if(current.artifact_id&&current.artifact_id===proposal.artifact_id)continue;
      const label=create('label',null,'memo-check'),check=create('input');
      check.type='checkbox';
      check.checked=previous.has(current.id);
      label.append(check,create('span',[current.title,chat.excerptPlace(current),current.text.slice(0,170)].filter(Boolean).join(' · ')));
      sources.append(label);
      choices.push([check,current.id]);
    }
    sources.append(create('p',t(choices.length?'保存后再确认加入知识':'暂无有效来源，更新索引并重新提问后再修订')));
    const reason=reasonField(editor);
    const type=create('select',null,'select');
    type.setAttribute('aria-label',t('知识类型'));
    for(const [key,title] of [['synthesis','综合结论'],['concept','概念与方法'],['annotation','批注与补充']])option(type,key,title);
    type.value=proposal.derived_type||'synthesis';
    editor.append(type,button('保存待审版本',async()=>{
      const evidence_ids=choices.filter(([check])=>check.checked).map(([,id])=>id);
      if(!evidence_ids.length)throw Error('FEEDBACK_EVIDENCE_REQUIRED');
      const changes=fieldValues(fields);
      changes.derived_type=type.value;
      await call('memo.feedback_revise',{identity:proposal.id,expected_revision:proposal.revision,changes,evidence_ids,reason:reason.value});
      await chat.refresh();
    },'primary-button'));
  }
  async function renderHealth(){
    const epoch=chat.refreshEpoch,owner=chat.project;
    const health=await call('memo.knowledge_health',{project:owner});
    if(epoch!==chat.refreshEpoch||chat.project!==owner)return;
    const list=q('#memo-feedback-list');
    list.querySelectorAll('.memo-health-observation').forEach(e=>e.remove());
    if(health.retrievals_observed){
      const summary=create('details',null,'memo-saved-memory memo-health-observation');
      summary.append(create('summary',t('检索观察'),'desktop-settings-disclosure'),create('p',t('替代原始资料的检索比例')+' · '+Math.round(health.parent_displacement_frequency*100)+'%'),create('p',t('已观察检索次数')+' · '+health.retrievals_observed));
      list.append(summary);
    }
    for(const item of health.items){
      const row=list.querySelector('[data-feedback-id="'+item.id+'"]');
      if(!row)continue;
      for(const issue of item.issues)row.prepend(create('small',t(issue==='source_changed'?'来源已变化，请重新核对':'已到复核时间'),'memo-inline-error'));
    }
  }
  async function propose(){
    const ids=chat.chosenEvidence();
    if(!ids.length)throw Error('FEEDBACK_EVIDENCE_REQUIRED');
    const d=dialog('提交知识回流草稿');
    const fields=knowledgeFields(d.body),reason=reasonField(d.body);
    d.body.append(create('p',t('所选证据数量')+' · '+ids.length));
    d.footer.append(button('保存草稿，稍后审核',async()=>{
      await call('memo.propose_feedback',{project:chat.project,...fieldValues(fields),evidence_ids:ids,reason:reason.value});
      d.d.close();
      await chat.refresh();
      route('chat');
      chat.showEvidencePanel('feedback');
    },'primary-button'));
  }
  async function review(p,reason=''){
    await call('memo.feedback_review',{identity:p.id,expected_revision:p.revision,proposal_hash:p.proposal_hash,decision:'accept',confirmed:true,reason});
    await chat.refresh();
    chat.renderThread();
  }
  Object.assign(chat,{proposalBody,proposalState,editFeedback,renderHealth,propose,review,reasonField});
})();
