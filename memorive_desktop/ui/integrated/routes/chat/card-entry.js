/* The research page's way back from an Agent's answer to the paper: the ids an Agent gives for an entry of a paper's
   card (project, paper_id, card_version_id, entry_id, anchor_id: the arguments of memo.read_entry_evidence), pasted
   into the field above the evidence panel's references, open the entry (memo.read_card_entry) with the place named
   already open in the paper the project holds (memo.read_entry_evidence): the card's quote in bold in the passage,
   the value of a table cell underlined. The entry takes the place of the references, as an answer's cited evidence
   does (evidence.js showEvidence). Places are counted in code points behind the page; utf16() turns them into the
   offsets of the page's strings where the passage is cut.
   Part of Memorive.chatPage (base.js). */
(() => {
  'use strict';
  const chat=Memorive.chatPage,
    {q,t,create,call,status,fail,button}=chat,{i18n}=Memorive;
  const STATUS='#memo-evidence-status';
  let ticket=0;  // drops the answers of a paste the user has moved on from
  const keyed=(tag,key,values=null,cls=null)=>{
    const e=create(tag,null,cls);
    i18n.set(e,key,values);
    return e;
  };
  // The paper's and the card's own words: the page does not translate them.
  const own=(tag,text,cls=null)=>{
    const e=create(tag,text,cls);
    e.setAttribute('data-desktop-no-translate','');
    return e;
  };
  // A state as its dot alone, its word on hover.
  const dot=(tone,key)=>{
    const e=create('span',null,'status-dot '+tone);
    e.setAttribute('role','img');
    i18n.set(e,key,null,'aria-label');
    i18n.set(e,key,null,'tip');
    return e;
  };
  // A state with a reason the dot cannot say: the dot and the words.
  const said=(tone,key)=>{
    const e=create('span',null,'memo-entry-state');
    e.append(create('span',null,'status-dot '+tone),keyed('span',key));
    return e;
  };

  // Code point ranges [start, end) of text as offsets of its string, cut to the text; empty ones are left out.
  function utf16(text,ranges){
    const at=[0];
    for(const c of text)at.push(at[at.length-1]+c.length);
    const last=at.length-1,offset=n=>at[Math.max(0,Math.min(Math.trunc(Number(n))||0,last))];
    return (ranges||[]).map(r=>({...r,start:offset(r.start),end:offset(r.end)})).filter(r=>r.start<r.end);
  }
  // The passage as written, cut where a range begins or ends: what a range covers is bold and names its roles
  // (data-roles), the value of a table cell underlined as well.
  function marked(text,ranges){
    const passage=own('blockquote',null,'memo-entry-passage'),spans=utf16(text,ranges),
      cuts=[...new Set([0,text.length,...spans.flatMap(r=>[r.start,r.end])])].sort((a,b)=>a-b);
    for(let i=0;i+1<cuts.length;i++){
      const from=cuts[i],to=cuts[i+1],roles=[...new Set(spans.filter(r=>r.start<=from&&to<=r.end).map(r=>r.role))];
      if(!roles.length){
        let plain=text.slice(from,to);
        if(!from)plain=plain.trimStart();  // the blank lines an excerpt starts or ends with are not drawn
        if(to===text.length)plain=plain.trimEnd();
        passage.append(plain);
        continue;
      }
      const bold=create('strong',text.slice(from,to),roles.includes('value_cell')?'memo-entry-value':null);
      bold.dataset.roles=roles.join(' ');
      passage.append(bold);
    }
    return passage;
  }

  // The ids in what was pasted, by name (a call or its arguments as JSON, escaped or not, name: value, name=value, in
  // Markdown bold or not), else by their shape (the forms the service gives them; the last one written, as the guide has
  // an Agent end its answer with them, and a web address is no anchor). Underscores around an id and the stop of a
  // sentence are not part of it. A project named whose value cannot be read is null.
  const NAMES=['project','paper_id','card_version_id','entry_id','anchor_id'];
  const SHAPES={project:/\bproject_[\w-]+/g,paper_id:/\bcore-product-[0-9a-f]{24}\b/gi,card_version_id:/\b[0-9a-f]{64}\b/gi,
    entry_id:/\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b/gi,anchor_id:/(?<=^|[\s`'"(（:：])\/(?=\w)[\w./-]+/g};
  function idsIn(pasted){
    const text=pasted.replace(/[\\*]/g,''),ids={};  // no id holds a backslash or a star: escapes and bold go
    for(const name of NAMES){
      const label='(?<![\\w-])_{0,2}'+name+'_{0,2}["\'`]?\\s*[:=：]\\s*',
        named=text.match(new RegExp(label+'["\'`]?([^\\s"\'`,;，；{}]+)')),
        id=(named?named[1]:[...text.matchAll(SHAPES[name])].pop()?.[0])?.replace(/^_+/,'').replace(/[_.。、)）\]]+$/,'');
      if(id)ids[name]=id;
      else if(name==='project'&&new RegExp(label).test(text))ids.project=null;
    }
    return ids;
  }

  // The names of an entry's kind, in the card view's words where it has them (routes/library/messages.js).
  const KINDS={question:'library.card.question',result:'library.card.findings',key_data:'library.card.numbers',
    comparison:'library.card.comparisons',object:'library.card.object',method:'library.card.method',
    conclusion:'library.card.conclusion',boundary:'library.card.conditions',limitation:'chat.entry.kind.limitation',
    outlook:'library.card.outlook'};
  // The parts of a comparison, in the order the card's directory writes them (research/opportunities/facts.py).
  const PARTS=['object','condition','groups','scale','time','scenario','applicability'];
  const CHECKS=['verified','anchor_uncertain','flagged','unknown'];
  // An entry's check: red when it found a problem, green when checked and not waiting for a review, else yellow.
  const checkTone=s=>s?.credibility==='flagged'?'red':s?.credibility==='verified'&&!s?.needs_review?'green':'yellow';
  const checkKey=s=>s?.needs_review&&s?.credibility!=='flagged'?'chat.entry.review'
    :'library.card.check.'+(CHECKS.includes(s?.credibility)?s.credibility:'unknown');
  const LOCATED={quote_found:'green',table_cell_located:'green',quote_found_condition_pending:'yellow',candidate:'yellow',
    missing:'yellow',source_unavailable:'red'};
  const GONE=['PROJECT_NOT_FOUND','PAPER_NOT_FOUND','CARD_VERSION_NOT_FOUND','ENTRY_NOT_FOUND','ANCHOR_NOT_FOUND'];
  function failed(error){
    if(GONE.includes(error?.message))status(STATUS,i18n.text('chat.entry.gone'),true);
    else if(error?.message==='CARD_VERSION_UNAVAILABLE')status(STATUS,i18n.text('chat.entry.unreadable'),true);
    else fail(error,STATUS);
  }

  // -- the entry named by what was pasted --
  async function open(text){
    const ids=idsIn(String(text||'')),mine=++ticket,from=chat.project;
    // A project the ids name is one of the program's (the page's list of them), or it is said to be unknown: never
    // the open project in its place.
    if(ids.project===null||ids.project&&!chat.state?.projects?.some(p=>p.id===ids.project))
      return status(STATUS,i18n.text('chat.entry.project_unknown'),true);
    if(!ids.paper_id||!ids.card_version_id||!ids.entry_id){
      if(String(text||'').trim())status(STATUS,i18n.text('chat.entry.unknown'),true);
      return;
    }
    const project=ids.project||from;
    let entry;
    try{
      entry=await call('memo.read_card_entry',{project,paper_id:ids.paper_id,card_version_id:ids.card_version_id,entry_id:ids.entry_id});
    }catch(error){
      if(mine===ticket)failed(error);
      return;
    }
    if(mine!==ticket||chat.project!==from)return;  // the user pasted again, went back or opened another project
    status(STATUS,'');
    const anchor=ids.anchor_id||(entry.anchors.length===1?entry.anchors[0].anchor_id:null),
      place=draw(entry,project).find(p=>p.dataset.anchorId===anchor);
    q('#memo-entry-ids').select();  // the next paste takes the place of these ids
    if(anchor&&!place)return status(STATUS,i18n.text('chat.entry.no_such_place'),true);
    if(place)await place.open();
  }
  // The entry in the references' place: the paper's title where the open project holds it, the entry's check, kind and
  // value, and its places folded, each opening its passage under it. Returns the places.
  function draw(entry,project){
    const list=q('#memo-evidence-list'),box=create('div',null,'memo-entry'),s=entry.status||{},
      head=create('div',null,'memo-entry-facts'),
      files=project===chat.project&&chat.state?.artifacts?.filter(a=>String(a.source_content_hash||'').toLowerCase()===String(entry.source_sha256).toLowerCase())||[],
      paper=files.find(a=>a.material_layer==='card')||files[0];  // the card's file names the paper as the card does
    box.append(button('‹ '+t('返回引用'),()=>{
      ticket++;
      q('#memo-entry-ids').value='';
      chat.renderEvidence();
    },'memo-quiet-button'));
    if(paper)box.append(own('h4',Memorive.words.paperTitle(paper.title)));
    head.append(dot(checkTone(s),checkKey(s)),keyed('span',KINDS[entry.kind]||'chat.entry.kind.other'));
    box.append(head,value(entry));
    for(const note of [s.credibility_note,s.danger])if(note)box.append(own('small',note,'memo-entry-note'));
    if(!entry.anchors.length)box.append(keyed('small','chat.entry.no_anchor',null,'memo-entry-note'));
    const places=entry.anchors.map(anchor=>{
      const place=create('div',null,'memo-entry-place'),
        reads=entry.next.find(n=>n.arguments.anchor_id===anchor.anchor_id),
        row=button('',()=>openPlace(place,row,reads),'memo-entry-anchor'),
        chevron=create('span',null,'desktop-menu-chevron');
      chevron.setAttribute('aria-hidden','true');
      row.append(chevron,anchor.quote?own('span',anchor.quote,'memo-entry-quote'):keyed('span','chat.entry.no_quote',null,'memo-entry-quote'));
      if(anchor.section_page)row.append(own('small',anchor.section_page,'memo-entry-note'));
      row.setAttribute('aria-expanded','false');
      place.dataset.anchorId=anchor.anchor_id;
      place.open=()=>openPlace(place,row,reads);
      place.append(row);
      return place;
    });
    box.append(...places);
    list.classList.remove('memo-centered-empty');
    list.replaceChildren(box);
    list.scrollTop=0;
    return places;
  }
  // The entry as the card wrote it: a key number as its value and what was measured, a comparison by its parts, any
  // other as the line of the directory.
  function value(entry){
    const raw=entry.raw_value;
    if(entry.kind==='key_data'&&raw&&typeof raw==='object'){
      const box=create('div'),line=own('p',null,'memo-entry-value-line');
      line.append(create('strong',[raw.value,raw.unit==='unitless'?'':raw.unit].filter(v=>v!=null&&v!=='').join(raw.unit==='%'?'':' ')));
      if(raw.metric)line.append(' · '+raw.metric);
      box.append(line);
      if(raw.sample)box.append(own('small',raw.sample,'memo-entry-note'));
      return box;
    }
    if(entry.kind==='comparison'&&raw&&typeof raw==='object'){
      const list=create('dl',null,'key-value');
      for(const part of PARTS){
        const shown=Array.isArray(raw[part])?raw[part].join(i18n.marks().comma):raw[part];
        if(shown)list.append(keyed('dt','chat.entry.part.'+part),own('dd',String(shown)));
      }
      return list;
    }
    return own('p',typeof raw==='string'?raw:entry.summary||'','memo-entry-value-line');
  }
  // Where the anchor stands in the paper, opened under its row; the same row again folds it.
  async function openPlace(place,row,reads){
    const open=place.querySelector('.memo-entry-evidence');
    if(open){
      open.remove();
      row.setAttribute('aria-expanded','false');
      return;
    }
    let found;
    try{found=await call(reads.method,reads.arguments);}catch(error){return place.isConnected&&failed(error);}
    if(!place.isConnected||place.querySelector('.memo-entry-evidence'))return;
    const shown=create('div',null,'memo-entry-evidence'),gaps=found.gaps||[];
    if(gaps.includes('card_only')||!found.locations.length){
      shown.append(gaps.includes('card_only')?said('neutral','chat.entry.card_only')
        :said('yellow',gaps.includes('no_quote')?'chat.entry.no_quote':'chat.entry.not_located'));
      if(found.card_quote)shown.append(own('blockquote',found.card_quote,'memo-entry-passage'));
    }
    for(const location of found.locations)shown.append(...located(location,found.open));
    place.append(shown);
    row.setAttribute('aria-expanded','true');
    status(STATUS,'');
    shown.querySelector('strong')?.scrollIntoView?.({block:'center'});
  }
  // One place: its state, page and what it still lacks, the passage opened outside on the right, and the passage.
  function located(location,opens){
    const head=create('div',null,'memo-entry-facts'),
      readsOutside=opens.find(n=>n.arguments.evidence_id===location.evidence_id),
      tone=LOCATED[location.status];
    head.append(dot(tone||'yellow','chat.entry.status.'+(tone?location.status:'missing')));
    if(location.page)head.append(keyed('span','library.card.page',{pages:location.page}));
    if(location.missing?.length){
      const lacks=create('span');
      lacks.append(keyed('span','chat.entry.missing'));
      for(const [i,part] of location.missing.entries()){
        if(i)lacks.append(i18n.marks().comma);
        lacks.append(keyed('span','chat.entry.part.'+part));
      }
      head.append(lacks);
    }
    if(readsOutside){
      const outside=button('',()=>window.pywebview.api.memo_open_evidence(readsOutside.arguments),
        'icon-button desktop-toolbar-icon desktop-toolbar-ghost desktop-action-external memo-entry-outside');
      i18n.set(outside,'chat.entry.outside',null,'aria-label');
      i18n.set(outside,'chat.entry.outside',null,'tip');
      head.append(outside);
    }
    return location.text==null?[head]:[head,marked(location.text,location.ranges)];
  }

  // A paste opens what it names; Enter opens what the field holds; focusing the field selects it, so the next paste
  // takes its place.
  const field=q('#memo-entry-ids');
  field?.addEventListener('paste',()=>setTimeout(()=>open(field.value)));
  field?.addEventListener('keydown',e=>{
    if(e.key!=='Enter')return;
    e.preventDefault();
    open(field.value);
  });
  field?.addEventListener('focus',()=>field.select());
  Object.assign(chat,{utf16,markedPassage:marked,idsIn,openEntryIds:open});
})();
