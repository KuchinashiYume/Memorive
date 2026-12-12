"""Field semantics for the cards the user selected in research, through the retrieval field contracts.
research_ranking.py uses it.

A card in JSON (schema v6) is read field by field as field_registry.py expands it. A card in Markdown, as the
library writes it, is read entry by entry (documents/card_distillation/entries.py): each entry is one field row whose
text holds every part of it a search reads (entry_leaves: a key number's metric, value, unit, sample and stat, a
comparison's object, conditions and groups), so a hit on any part gives the entry once, whole. Its field_path is the
field family of the frozen registry the entry belongs to (registry_path); value_locator is the entry's own place.
An entry with nothing given or holding a value the review removed gives no row, nor does any entry of a card not
admitted (review_status other than active) or not complete (citable_entries). A Markdown file with no entry to give,
a card whose front matter cannot be read among them, keeps its text as excerpts like any other file.

This index belongs to the research workspace, never the frozen production retrieval
index. It does not change a card, an evidence review decision, a knowledge admission state or a prior
qualification.
"""
import json,re
from pathlib import Path
from memorive.platform.windows_paths import windows_io_path
from memorive.research.workspace.store import digest,now,packed
from memorive.research.ranking.field_registry import expand_card_fields,get_field_registry
from memorive.research.ranking.query_dimensions import build_query_dimension_profile
from memorive.platform.jcs import typed_payload_hash
from memorive.research.ranking.errors import ContractViolation
from memorive.documents.card_distillation.entries import ENTRY_PROJECTION_VERSION,card_entries
from memorive.research.opportunities.facts import CONTEXT_PARTS,EMPTY
from memorive.documents.card_distillation.card import _KEY_DATA_LABELS

LABELS={'method':'方法','research_question':'研究问题','research_object':'研究对象','key_results':'结果',
        'key_data':'数据','author_conclusion':'作者结论','boundary_conditions':'适用条件',
        'comparison_context':'比较条件','author_limitations_outlook':'局限与展望'}
FOCUS={'method':r'方法|机理|机制|method|mechanism|procedure',
       'key_results':r'结果|结论|result|conclusion|finding','author_conclusion':r'结论|conclusion',
       'key_data':r'数值|数据|多少|\d|data|numeric|value|percent|flux',
       'boundary_conditions':r'条件|范围|condition|boundary|scope',
       'comparison_context':r'比较|对比|compare|comparison|difference',
       'author_limitations_outlook':r'局限|不足|展望|空白|limit|outlook|future|gap'}
# The shape of the rows a Markdown card's entries give (entry_leaves, registry_path): a change makes every such
# card's rows again, as a change of entries.ENTRY_PROJECTION_VERSION does, though the card's bytes are unchanged.
ENTRY_FIELDS_FORMAT=2
ENTRY_FIELDS_KEY={'projection_version':ENTRY_PROJECTION_VERSION,'entry_fields_format':ENTRY_FIELDS_FORMAT}
# What a card writes for a part it does not give, in each card language (card.py), and the words of older cards for
# it (facts.EMPTY); compared without case, and also when said in two of them ("未给/not given").
NOT_GIVEN={word.casefold() for word in EMPTY}|{labels['not_given'].casefold() for labels in _KEY_DATA_LABELS.values()}
# The bars between the parts of a key number's sample or stat line ("label: value | label: value"), full-width too.
BARS=re.compile(r'(\s*[|｜]\s*)')

def ensure_fields(index,artifacts):
    counts={}
    warnings=[]
    rejected=[]
    for aid,a in artifacts.items():
        suffix=Path(a.get('path','')).suffix.lower()
        markdown=suffix=='.md' and a.get('material_layer')=='card'
        if not (suffix=='.json' or markdown) or a.get('kind')=='derived':
            continue
        key=ENTRY_FIELDS_KEY if markdown else {}
        old=index.store.get('research_field_index',aid)
        if old and old.get('content_hash')==a['content_hash'] and all(old.get(k)==v for k,v in key.items()):
            if old.get('status')=='READY':
                counts[aid]=old['field_count']
            continue
        try:
            with index.store.tx() as db:
                first=db.execute('SELECT id FROM chunks WHERE artifact_id=? LIMIT 1',(aid,)).fetchone()
                if not first:
                    continue
                index.read(first['id'],a['project'],db=db)
            raw=windows_io_path(index.files.path(a)).read_bytes()
            raw_hash=digest(raw)
            if raw_hash!=a['content_hash']:
                raise ValueError('EVIDENCE_STALE')
            rows=entry_rows(aid,a,raw) if markdown else json_rows(aid,a,raw)
            if not rows:
                if markdown:  # no entries to give: its text stays an excerpt, and the card is not read again
                    index.store.put('research_field_index',aid,a['project'],dict(key,status='NO_ENTRIES',
                        content_hash=a['content_hash'],field_count=0,field_ids=[],indexed_at=now()))
                continue
            with index.store.tx() as db:
                current=index.store.get('artifact',aid,db=db)
                if not current or current['state']!='active' or current['content_hash']!=raw_hash:
                    raise ValueError('EVIDENCE_STALE')
                for fid,text,field in rows:
                    db.execute('INSERT OR IGNORE INTO chunks VALUES(?,?,?,?,?,?,?,?)',(fid,aid,a['project'],text,1,1,None,digest(text)))
                    index.store.put('research_field',fid,a['project'],dict(field,artifact_id=aid,content_hash=a['content_hash'],
                        field_label=LABELS.get(field['field_path'].split('/')[0],'Card'),text_hash=digest(text),
                        namespace='USER_SELECTED_RESEARCH_MATERIAL',production_index_modified=False),db=db)
                value={'status':'READY','content_hash':a['content_hash'],'field_count':len(rows),'field_ids':[r[0] for r in rows],
                       'registry_hash':get_field_registry()['content_hash'],'indexed_at':now(),**key}
                index.store.put('research_field_index',aid,a['project'],value,db=db)
                index.store.event('RETRIEVAL_WEIGHTING_RESEARCH_CARD_FIELDS_INDEXED',aid,{'field_count':len(rows),'content_hash':a['content_hash'],'namespace':'USER_SELECTED_RESEARCH_MATERIAL'},db)
            counts[aid]=len(rows)
        except (ValueError,OSError,TypeError,KeyError,ContractViolation) as exc:
            rejected.append(aid)
            warnings.append({'component':'CardFields','code':'CARD_FIELDS_UNAVAILABLE','fallback':'excluded_unverified_card','artifact_id':aid})
    return {'counts':counts,'warnings':warnings,'rejected':rejected}

def json_rows(aid,a,raw):
    """(id, text, field) of a JSON card of schema v6, as the registry expands it; none for another JSON file."""
    card=json.loads(raw)
    if not isinstance(card,dict) or card.get('schema_version')!=6:
        return []
    rows=[]
    for field in expand_card_fields(card,card_artifact_ref=aid):
        text=field['canonical_value']
        path=field['field_path']
        # The registry anchors numeric items on their metric. Retain
        # their value/unit with that same source item, without inference.
        if path.startswith('key_data/'):
            item=card['key_data'][int(path.split('/')[1])]
            values={k:v for k,v in item.items() if k in {'value','unit','condition','group','n'} and v is not None}
            if values:
                text+=' '+json.dumps(values,ensure_ascii=False,sort_keys=True)
        rows.append(('evf_'+digest([aid,a['content_hash'],path,text])[:32],text,field))
    return rows

def entry_rows(aid,a,raw):
    """(id, text, field) of each entry of a Markdown card that may be cited (citable_entries); none for a file that is
    no card."""
    read=card_entries(raw)
    rows=[]
    for entry,leaves in citable_entries(read) if read else []:
        place=entry['field_path']
        text='\n'.join(said for _leaf,said in leaves)
        chunks=list(dict.fromkeys(x['chunk_id'] for x in entry['anchors'] if x['chunk_id']))
        scopes={x['scope'] for x in entry['anchors']}
        # As in field_registry.py's rows, value_locator is where the value stands in the card. A chunk is looked up
        # once; each quote stays, as two anchors in one passage are two places.
        field={'field_path':registry_path(place),'value_locator':place,'canonical_value':text,'source_refs':chunks or [aid],
               'source_coverage':'item_anchor' if 'entry' in scopes else 'field_anchor' if 'field' in scopes
               else 'artifact_level_no_dedicated_anchor','entry_kind':entry['kind'],
               'anchors':[{k:x[k] for k in ('anchor_id','chunk_id','quote')} for x in entry['anchors']]}
        rows.append(('evf_'+digest([aid,a['content_hash'],place,text])[:32],text,field))
    return rows

def citable_entries(read):
    """(entry, leaves) of each entry that may be cited, of a card's entries (entries.card_entries) or a card version's
    record, which keeps them as read: none of a card not admitted (review_status other than active) or not complete,
    none with nothing given (entry_leaves), and none that is a value the card's omissions say the review removed from
    its field (a removed value still there, which field_registry.py refuses in a JSON card). An omission's item is
    no longer in the card, so its place says nothing of the entries now there."""
    state=read['card']
    if state.get('review_status') not in (None,'active') or state.get('completion_status') not in (None,'complete','passed_with_omissions'):
        return []
    removed={(_root(o.get('location')),packed(o.get('removed_value'))) for o in state.get('omissions') or [] if isinstance(o,dict)}
    found=[]
    for entry in read['entries']:
        leaves=entry_leaves(entry['kind'],entry['raw_value'])
        if leaves and (entry['field_path'].split('/')[1],packed(entry['raw_value'])) not in removed:
            found.append((entry,leaves))
    return found

def entry_leaves(kind,value):
    """The parts of an entry a search reads, [(leaf, text)] in the card's order, without those the card marks as not
    given; leaf is the part's place in the entry's value as a JSON Pointer ('' for a text). A key number's metric,
    value, unit, sample and stat lines (the value apart from its unit, as a table writes it: word_search.py reads
    5.71% as 5.71% and 5.71); a comparison's parts in the order of facts.CONTEXT_PARTS, each group its own; a
    limitation's or outlook's text and quote; else the text, or each item of a list an older card wrote as one entry."""
    if kind=='key_data' and isinstance(value,dict):
        leaves=[(f'/{key}',value.get(key)) for key in ('metric','value','unit','sample','stat')
                if not (key=='unit' and value.get(key)=='unitless')]
    elif isinstance(value,dict):
        keys=[key for key,_label in CONTEXT_PARTS] if kind=='comparison' else ['text','quote']
        leaves=[(f'/{key}/{i}' if isinstance(value.get(key),list) else f'/{key}',x)
                for key in keys for i,x in enumerate(_items(value.get(key)))]
    else:
        leaves=[(f'/{i}' if isinstance(value,list) else '',x) for i,x in enumerate(_items(value))]
    given=[(leaf,_given(x,labelled=kind=='key_data' and leaf in ('/sample','/stat'))) for leaf,x in leaves]
    return [(leaf,said) for leaf,said in given if said]

def registry_path(place):
    """The field of the frozen registry (field_registry.py) an entry at this place of the card (a JSON Pointer)
    belongs to: a key number by its metric, a comparison by its object, an item of a list by its number (an older
    card's whole text as item 0)."""
    parts=place.strip('/').split('/')
    root=parts[0]
    if root=='key_data':
        return f'key_data/{parts[1]}/metric'
    if root=='comparison_context':
        return 'comparison_context/object'
    if root=='author_limitations_outlook':
        return f'{root}/{parts[1]}/{parts[2]}/quote'
    if root in ('research_object','method','boundary_conditions'):
        return f'{root}/{parts[1] if len(parts)>1 else 0}'
    return root

def _given(value,labelled=False):
    """A card's text, or nothing when it says the part is not given (NOT_GIVEN). A labelled line without the parts it
    marks as not given ("subprocess: Not given", "段階/時点：記載なし"), the others and the bars between them as
    written; the colon and the bar may be full-width, as a model writes them on a Chinese or Japanese card."""
    text=' '.join(str(value).split()) if isinstance(value,(str,int,float)) and not isinstance(value,bool) else ''
    if _not_given(text):
        return ''
    if not labelled:
        return text
    pieces=BARS.split(text)  # parts at even places, the bar before each at the odd place before it
    kept=[(pieces[n-1] if n else '',part) for n,part in enumerate(pieces)
          if n%2==0 and part and not _not_given(re.split('[:：]',part)[-1])]
    return ''.join((bar if i else '')+part for i,(bar,part) in enumerate(kept))

def _not_given(said):
    words=[word.strip().casefold() for word in said.split('/')]
    return said.strip().casefold() in NOT_GIVEN or all(word in NOT_GIVEN for word in words)

def _items(value):
    return value if isinstance(value,list) else [value]

def _root(location):
    """The field an omission's location names: "key_data[2]", "by_field.method" and "method" all name their field."""
    return re.split(r'[\[.]',str(location or '').removeprefix('by_field.'))[0]


def dimension_profile(query,fields):
    paths=sorted({f['field_path'] for f in fields.values()})
    if not paths:
        return None
    raw={p:(4.0 if re.search(FOCUS.get(p.split('/')[0],r'(?!)'),query,re.I) else 1.0) for p in paths}
    # A long list must not outweigh a short one merely by having more items.
    families={}
    for p in paths:
        families[p.split('/')[0]]=families.get(p.split('/')[0],0)+1
    raw={p:v/families[p.split('/')[0]] for p,v in raw.items()}
    total=sum(raw.values())
    evidence='query:'+digest(query)
    allocations=[{'field_id':p,'allocation':raw[p]/total,'reason_code':'SOFT_QUERY_DIMENSION',
                  'evidence_ref':evidence} for p in paths]
    registry=get_field_registry()
    return build_query_dimension_profile(query_hash=typed_payload_hash({'query':query}),
        field_registry_hash=registry['content_hash'],allocations=allocations,allocation_method='RESEARCH_SOFT_LEXICAL_DIMENSION_V1',
        fallback_floor=min(v['allocation'] for v in allocations),missing_fields=[],reason_codes=['SOFT_QUERY_DIMENSION'],
        policy_version='MemoResearchFields-v1',frozen_registry=registry)

def field_semantics(scores,fields,profile):
    if not profile:
        return scores
    weights={r['field_id']:r['allocation'] for r in profile['allocations']}
    groups={}
    for fid,f in fields.items():
        if fid in scores:
            groups.setdefault(f['artifact_id'],[]).append(fid)
    result=dict(scores)
    for ids in groups.values():
        mass=sum(weights[fields[i]['field_path']] for i in ids)
        aggregate=sum(weights[fields[i]['field_path']]*scores[i]['score'] for i in ids)/mass
        for fid in ids:
            # Preserve a relevant individual field when unrelated fields exist.
            result[fid]=dict(scores[fid],score=.75*scores[fid]['score']+.25*aggregate,
                field_aggregate=aggregate,field_dimension_profile=profile['content_hash'])
    return result
