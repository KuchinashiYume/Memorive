/* The research page's papers read by their cards, the evidence panel's 论文卡片 tab: the papers of the open project
   that fit some words (memo.paper_search), the entries of the card version the project holds (memo.card_entries),
   one entry (memo.read_card_entry) and where one of its places stands in the paper the project holds
   (memo.read_entry_evidence), the card's quote in bold in the passage. The calls and their answers are those of a
   registered Agent (research/workspace/paper_reading.py): each step calls what the step before gave as next, and a
   passage opens outside the window with the call the answer gives for it. Places are counted in code points behind
   the page; utf16() turns them into the offsets of the page's strings where the passage is cut.
   Part of Memorive.chatPage (base.js). */
(() => {
  'use strict';
  const chat=Memorive.chatPage,
    {q,t,create,call,fail,button}=chat,{i18n}=Memorive;
  // What the tab shows: the project and the words searched, the papers found (opened: those whose excerpts are open),
  // the open paper's entries and the open entry. ticket drops the answers of a request the user has moved on from.
  const view={project:null,query:'',found:null,opened:new Set(),paper:null,listing:null,entry:null,ticket:0};
  const STATUS='#memo-evidence-status',SEARCH_DELAY=400;
  let searchTimer=0;
  const body=()=>q('#memo-paper-body');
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
  // A state as its dot and its word.
  const state=(tone,key,values=null)=>{
    const e=create('span',null,'memo-paper-state');
    e.append(create('span',null,'status-dot '+tone),keyed('span',key,values));
    return e;
  };
  // A button that reads as words, as the page's other back and more buttons.
  const quiet=(key,fn)=>{
    const b=button('',fn,'memo-quiet-button');
    i18n.set(b,key);
    return b;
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
    const passage=own('blockquote',null,'memo-paper-passage'),spans=utf16(text,ranges),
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
      const bold=create('strong',text.slice(from,to),roles.includes('value_cell')?'memo-paper-value':null);
      bold.dataset.roles=roles.join(' ');
      passage.append(bold);
    }
    return passage;
  }

  // Text with the words searched in bold, found whatever their case; a longer word is found before a shorter one in it.
  function withWords(text,query){
    const holder=own('span',null),words=[...new Set(String(query||'').split(/\s+/).filter(Boolean))]
      .sort((a,b)=>b.length-a.length).map(w=>w.replace(/[.*+?^${}()|[\]\\]/g,'\\$&'));
    let at=0;
    if(words.length)for(const m of text.matchAll(new RegExp(words.join('|'),'giu'))){
      if(m.index>at)holder.append(text.slice(at,m.index));
      holder.append(create('strong',m[0]));
      at=m.index+m[0].length;
    }
    if(at<text.length)holder.append(text.slice(at));
    return holder;
  }

  // The names of a paper's hits (memo.paper_search reasons) and of an entry's kind, in the card view's words where it
  // has them (routes/library/messages.js).
  const REASONS={research_question:'library.card.question',key_results:'library.card.findings',key_data:'library.card.numbers',
    comparison_context:'library.card.comparisons',research_object:'library.card.object',method:'library.card.method',
    author_conclusion:'library.card.conclusion',boundary_conditions:'library.card.conditions',
    author_limitations_outlook:'chat.papers.reason.limits',card:'chat.papers.reason.card',
    original_text:'chat.papers.reason.original',cleaned:'chat.papers.reason.cleaned',analysis:'chat.papers.reason.analysis'};
  const KINDS={question:'library.card.question',result:'library.card.findings',key_data:'library.card.numbers',
    comparison:'library.card.comparisons',object:'library.card.object',method:'library.card.method',
    conclusion:'library.card.conclusion',boundary:'library.card.conditions',limitation:'chat.papers.kind.limitation',
    outlook:'library.card.outlook'};
  const kindKey=kind=>KINDS[kind]||'chat.papers.kind.other';
  // The parts of a comparison, in the order the card's directory writes them (research/opportunities/facts.py).
  const PARTS=['object','condition','groups','scale','time','scenario','applicability'];
  const CHECKS=['verified','anchor_uncertain','flagged','unknown'];
  // An entry's check: red when it found a problem, green when checked and not waiting for a review, else yellow.
  const checkTone=s=>s?.credibility==='flagged'?'red':s?.credibility==='verified'&&!s?.needs_review?'green':'yellow';
  const checkKey=s=>'library.card.check.'+(CHECKS.includes(s?.credibility)?s.credibility:'unknown');
  const LOCATED={quote_found:'green',table_cell_located:'green',quote_found_condition_pending:'yellow',candidate:'yellow',
    missing:'yellow',source_unavailable:'red'};

  // -- the papers found --
  function search(now=false){
    clearTimeout(searchTimer);
    const query=q('#memo-paper-query').value.trim();
    if(!now){
      searchTimer=setTimeout(()=>search(true),SEARCH_DELAY);
      return;
    }
    const ticket=++view.ticket,project=chat.project;
    Object.assign(view,{project,query,found:null,opened:new Set(),paper:null,listing:null,entry:null});
    if(!query)return draw();
    call('memo.paper_search',{project,query}).then(found=>{
      if(ticket!==view.ticket)return;
      view.found=found;
      q(STATUS).textContent='';
      draw();
    }).catch(error=>{if(ticket===view.ticket)fail(error,STATUS);});
  }
  function drawPapers(target){
    const found=view.found;
    if(!found?.papers.length){
      target.classList.add('memo-centered-empty');
      target.append(keyed('p',view.query&&found?'chat.papers.none':'chat.papers.empty',null,'memo-empty-state'));
      return;
    }
    for(const paper of found.papers){
      const row=create('article',null,'memo-material-row memo-paper-row'),line=create('div',null,'memo-material-line'),
        opens=paper.next.find(n=>n.method==='memo.card_entries'),
        title=opens?button(paper.title,()=>openPaper(paper,opens),'memo-material-title'):create('span',paper.title,'memo-material-title');
      title.setAttribute('data-desktop-no-translate','');
      title.title=paper.title;
      row.dataset.paperId=paper.paper_id;
      line.append(title);
      const shown=facts(paper);
      row.append(line,shown);
      if(paper.excerpts.length)row.append(excerpts(paper,shown));
      target.append(row);
    }
    if(found.truncated)target.append(keyed('small','chat.papers.truncated',{count:found.papers.length},'memo-paper-note'));
  }
  // Where the words were found, folded under their count at the end of the paper's facts (as the library card folds
  // its candidates); open, the words are in bold.
  function excerpts(paper,shown){
    const list=create('div',null,'memo-paper-excerpts'),open=view.opened.has(paper.paper_id),
      count=button('',()=>{
        list.hidden=!list.hidden;
        list.hidden?view.opened.delete(paper.paper_id):view.opened.add(paper.paper_id);
        count.setAttribute('aria-expanded',String(!list.hidden));
      },'text-button desktop-research-muted memo-paper-fold');
    count.append(keyed('span','chat.papers.excerpts'),' ',create('span',String(paper.excerpts.length),'count-badge'));
    count.setAttribute('aria-expanded',String(open));
    list.hidden=!open;
    for(const x of paper.excerpts){
      const excerpt=create('p',null,'memo-paper-excerpt'),place=chat.excerptPlace({page:x.page,line_start:x.lines?.[0],line_end:x.lines?.[1]});
      if(place)excerpt.append(create('small',place+' · '));
      excerpt.append(withWords(x.text.replace(/\s+/g,' '),view.query));
      list.append(excerpt);
    }
    shown.append(count);
    return list;
  }
  // The paper's card, as far as the project holds it, and where the words were found.
  function facts(paper){
    const line=create('div',null,'memo-paper-facts'),gaps=paper.gaps||[];
    line.append(gaps.includes('no_card')?state('neutral','chat.papers.no_card')
      :gaps.includes('card_unavailable')?state('yellow','chat.papers.card_unavailable')
        :gaps.includes('card_only')?state('yellow','chat.papers.card_only'):state('green','chat.papers.card'));
    for(const reason of paper.reasons||[])if(REASONS[reason])line.append(keyed('small',REASONS[reason]));
    return line;
  }

  // -- the entries of a paper's card --
  async function openPaper(paper,opens){
    const ticket=++view.ticket;
    const listing=await call(opens.method,opens.arguments);
    if(ticket!==view.ticket)return;
    Object.assign(view,{paper,listing,entry:null});
    q(STATUS).textContent='';
    draw();
  }
  async function moreEntries(){
    const ticket=++view.ticket,listing=view.listing;
    const next=await call('memo.card_entries',{project:view.project,paper_id:listing.paper_id,
      card_version_id:listing.card_version_id,cursor:listing.next_cursor});
    if(ticket!==view.ticket)return;
    view.listing={...next,entries:[...listing.entries,...next.entries]};
    draw();
  }
  function drawEntries(target){
    const {paper,listing}=view;
    target.append(quiet('chat.papers.back.papers',()=>{
      Object.assign(view,{paper:null,listing:null});
      draw();
    }),own('h4',paper.title));
    if(listing.current_state!=='available')target.append(state('red','chat.papers.version.missing'));
    let kind=null;
    for(const entry of listing.entries){
      if(entry.kind!==kind){
        kind=entry.kind;
        target.append(keyed('strong',kindKey(kind),null,'memo-paper-kind'));
      }
      const row=button('',()=>openEntry(entry),'memo-paper-entry'),dot=create('span',null,'status-dot '+checkTone(entry));
      row.dataset.entryId=entry.entry_id;
      row.append(dot,own('span',entry.summary,'memo-paper-summary'));
      if(entry.evidence_count){
        const count=create('span',String(entry.evidence_count),'count-badge');
        i18n.set(count,'chat.papers.places',{count:entry.evidence_count},'tip');
        row.append(count);
      }
      i18n.set(row,checkKey(entry),null,'tip');
      target.append(row);
    }
    if(listing.next_cursor)target.append(quiet('chat.papers.more',moreEntries));
  }

  // -- one entry and its places --
  async function openEntry(row){
    const ticket=++view.ticket,{listing}=view;
    const entry=await call('memo.read_card_entry',{project:view.project,paper_id:listing.paper_id,
      card_version_id:listing.card_version_id,entry_id:row.entry_id});
    if(ticket!==view.ticket)return;
    view.entry={...entry,summary:row.summary};
    q(STATUS).textContent='';
    draw();
  }
  function drawEntry(target){
    const entry=view.entry,s=entry.status||{},head=create('div',null,'memo-paper-facts');
    target.append(quiet('chat.papers.back.entries',()=>{
      view.entry=null;
      draw();
    }),keyed('h4',kindKey(entry.kind)));
    head.append(state(checkTone(s),checkKey(s)));
    if(s.needs_review)head.append(keyed('small','chat.papers.review'));
    target.append(head,value(entry));
    for(const note of [s.credibility_note,s.danger])if(note)target.append(own('small',note,'memo-paper-note'));
    target.append(keyed('strong','library.card.sources',null,'memo-paper-kind'));
    if(!entry.anchors.length)target.append(keyed('p','chat.papers.no_anchor',null,'memo-paper-note'));
    for(const anchor of entry.anchors){
      const place=create('div',null,'memo-paper-place'),
        reads=entry.next.find(n=>n.arguments.anchor_id===anchor.anchor_id),
        opener=button(anchor.quote||'',()=>openPlace(place,opener,reads),'memo-quiet-button memo-paper-quote');
      if(anchor.quote)opener.setAttribute('data-desktop-no-translate','');
      else i18n.set(opener,'chat.papers.no_quote');
      opener.setAttribute('aria-expanded','false');
      place.dataset.anchorId=anchor.anchor_id;
      place.append(opener);
      if(anchor.section_page)place.append(own('small',anchor.section_page,'memo-paper-note'));
      target.append(place);
    }
  }
  // The entry as the card wrote it: a key number as its value and what was measured, a comparison by its parts, any
  // other as the line of the directory.
  function value(entry){
    const raw=entry.raw_value;
    if(entry.kind==='key_data'&&raw&&typeof raw==='object'){
      const box=create('div'),line=own('p',null,'memo-paper-value-line');
      line.append(create('strong',[raw.value,raw.unit==='unitless'?'':raw.unit].filter(Boolean).join(raw.unit==='%'?'':' ')));
      if(raw.metric)line.append(' · '+raw.metric);
      box.append(line);
      if(raw.sample)box.append(own('small',raw.sample,'memo-paper-note'));
      return box;
    }
    if(entry.kind==='comparison'&&raw&&typeof raw==='object'){
      const list=create('dl',null,'key-value');
      for(const part of PARTS){
        const shown=Array.isArray(raw[part])?raw[part].join(i18n.marks().comma):raw[part];
        if(shown)list.append(keyed('dt','chat.papers.part.'+part),own('dd',String(shown)));
      }
      return list;
    }
    return own('p',typeof raw==='string'?raw:entry.summary,'memo-paper-value-line');
  }
  // Where the anchor stands in the paper, opened under it; the same place again closes it.
  async function openPlace(place,opener,reads){
    const open=place.querySelector('.memo-paper-evidence');
    if(open){
      open.remove();
      opener.setAttribute('aria-expanded','false');
      return;
    }
    const said=await call(reads.method,reads.arguments);
    if(!place.isConnected||place.querySelector('.memo-paper-evidence'))return;
    const shown=create('div',null,'memo-paper-evidence'),gaps=said.gaps||[];
    if(gaps.includes('card_only')){
      shown.append(state('neutral','chat.papers.card_only.read'));
      if(said.card_quote)shown.append(own('blockquote',said.card_quote,'memo-paper-passage'));
    }else if(!said.locations.length){
      shown.append(state('yellow',gaps.includes('no_quote')?'chat.papers.no_quote':'chat.papers.not_located'));
      if(said.card_quote)shown.append(own('blockquote',said.card_quote,'memo-paper-passage'));
    }
    for(const location of said.locations)shown.append(...located(location,said.open));
    place.append(shown);
    opener.setAttribute('aria-expanded','true');
    q(STATUS).textContent='';
    shown.querySelector('strong')?.scrollIntoView?.({block:'nearest'});
  }
  // One place: its state, page and what it still lacks, the passage opened outside on the right, and the passage.
  function located(location,opens){
    const head=create('div',null,'memo-paper-facts'),
      readsOutside=opens.find(n=>n.arguments.evidence_id===location.evidence_id);
    head.append(state(LOCATED[location.status]||'yellow','chat.papers.status.'+(LOCATED[location.status]?location.status:'missing')));
    if(location.page)head.append(keyed('small','library.card.page',{pages:location.page}));
    if(location.missing?.length){
      const lacks=create('small');
      lacks.append(keyed('span','chat.papers.missing'));
      for(const [i,part] of location.missing.entries()){
        if(i)lacks.append(i18n.marks().comma);
        lacks.append(keyed('span','chat.papers.part.'+part));
      }
      head.append(lacks);
    }
    if(readsOutside){
      const outside=button('',()=>window.pywebview.api.memo_open_evidence(readsOutside.arguments),
        'icon-button desktop-toolbar-icon desktop-toolbar-ghost desktop-action-external memo-paper-outside');
      i18n.set(outside,'chat.papers.outside',null,'aria-label');
      i18n.set(outside,'chat.papers.outside',null,'tip');
      head.append(outside);
    }
    return location.text==null?[head]:[head,marked(location.text,location.ranges)];
  }

  // The tab's view: the entry, else the paper's entries, else the papers found.
  function draw(){
    const target=body();
    if(!target)return;
    target.replaceChildren();
    target.classList.remove('memo-centered-empty');
    if(view.entry)drawEntry(target);
    else if(view.listing)drawEntries(target);
    else drawPapers(target);
    target.scrollTop=0;
  }
  // The tab shows the open project's papers: another project clears it, and the same words are searched there once the
  // tab shows.
  function papersFollowProject(){
    if(view.project===null||view.project===chat.project)return;
    if(q('#memo-paper-panel')?.hidden===false)return search(true);
    Object.assign(view,{project:chat.project,found:null,paper:null,listing:null,entry:null,ticket:view.ticket+1});
  }
  function showPapers(){
    if(view.project!==chat.project||view.query&&!view.found)search(true);
    else draw();
  }
  const input=q('#memo-paper-query');
  input?.addEventListener('input',()=>search());
  input?.addEventListener('keydown',e=>{
    if(e.key!=='Enter')return;
    e.preventDefault();
    search(true);
  });
  Object.assign(chat,{utf16,markedPassage:marked,wordsInBold:withWords,showPapers,papersFollowProject});
})();
