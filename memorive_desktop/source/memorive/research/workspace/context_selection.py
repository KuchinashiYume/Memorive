"""Fits already-authorized excerpts into the context. compose() takes the first found excerpts whole,
of each other the part the question was found in, then intact excerpts of documents read in full
(select), then whole excerpts for parts. Section, outcome and qualification signals are lexical
hints, never judgments of relevance, contradiction, independence or sufficiency. No model,
translation, source expansion, text rewriting or citation repair.
"""
import collections
import math
import re
import unicodedata
from memorive.research.workspace.answer_coverage import document_key, pack_order
from memorive.research.workspace.evidence import tokens
from memorive.research.workspace.store import CONTEXT_CHARS

REVISION = 'found-parts-then-source-result-constraint-design-budget-v8'
LOCAL_CHARS = 24000
HEADING = re.compile(
    r'^\s*(?:#{1,6}\s*)?(?:\d+(?:\.\d+)*\.?\s*)?'
    r'(results?(?:\s+and\s+discussion)?|discussion|conclusions?|'
    r'materials?\s+and\s+methods?|methods|introduction|abstract|'
    r'references|acknowledg(?:e)?ments?|author contributions|'
    r'结果(?:与讨论)?|讨论|结论|材料与方法|方法|引言|摘要|参考文献)\s*:?\s*$', re.I)
OUTCOMES = re.compile(r'\b(?:observ\w*|yield\w*|increas\w*|decreas\w*|improv\w*|'
    r'reduc\w*|enhanc\w*|produc\w*|recover\w*|higher|lower|difference\w*)\b|'
    r'观察|提高|增加|降低|减少|改善|产量|差异', re.I)
QUANTITY = re.compile(r'\d[\d.,]*\s*(?:%|±)|±\s*\d|\bp\s*[<=>]\s*0?[.]\d|百分之', re.I)
COMPARATORS = re.compile(r'\b(?:compared\s+(?:with|to)|relative\s+to|versus|'
    r'in\s+contrast|controls?|absence\s+of|without)\b|相对|对照|相比', re.I)
QUALIFICATION = re.compile(r'\b(?:no\s+(?:statistically\s+)?significant|'
    r'not\s+(?:statistically\s+)?significant|non[- ]significant|'
    r'did\s+not|cannot|could\s+not|uncertain\w*|limitations?|'
    r'not\s+(?:prove|establish|demonstrate)|limited\s+(?:to|by)|'
    r'no\s+difference)\b|不显著|未达显著|未能|不能证明|不确定|局限|仅限', re.I)
WHOLE_FIRST = 4  # with real papers the answer often stands next to the part found
GENERIC_CONTRAST = re.compile(r'\b(?:however|except|contrary|footnote)\b|然而|但是|脚注', re.I)
TITLE_STOPWORDS = frozenset('a an the of in on at to for from with within and or by as is are study studies'.split())
METHOD_QUESTION = re.compile(r'\b(?:methods?|protocols?|procedures?|sampling|sample size|'
    r'dos(?:e|age)|temperature|experimental design)\b|方法|步骤|实验设计|样本量|重复数|剂量|温度|手順',re.I)
OUTCOME_QUESTION = re.compile(r'\b(?:results?|outcomes?|effects?|yields?|conclusions?|'
    r'increase|decrease|improvement)\b|结果|效果|效应|产量|速率|结论|提高|提升|降低|增加|减少',re.I)
DESIGN_CONTEXT = tuple(re.compile(pattern,re.I) for pattern in (
    r'\b(?:reactors?|membrane|aerobic|anaerobic|batch|continuous)\b|反应器|厌氧|好氧|批次',
    r'\b(?:controls?|treatments?|untreated)\b|对照|处理组|未处理',
    r'\b(?:temperature|dosage|dose|pH|HRT|SRT)\b|温度|剂量|停留时间',
    r'\b(?:independent|replicat\w*|random\w*)\b|独立|重复|随机'))

def request_chars(settings, model):
    """How many characters a request to this model may hold. The number the user set counts; with the default, a local
    model gets less, because how much it reads in one request depends on the computer."""
    chars = settings['context_chars']
    return LOCAL_CHARS if chars == CONTEXT_CHARS and (model or {}).get('profile_kind') == 'LOCAL' else chars


def _scoring_text(text):
    # Only the scoring view is normalized; the supplied text and locators stay as extracted.
    text = unicodedata.normalize('NFKC', text)
    text = re.sub(r'(?<=\w)[-\u00ad]\s*\n\s*(?=\w)', '', text)
    return re.sub(r'\s+', ' ', text.replace('\u00ad', ''))

def signals(refs, question, words=()):
    """Return bounded selection hints with section state confined to one source."""
    groups = collections.defaultdict(list)
    for ref in refs:
        groups[document_key(ref)].append(ref)
    sections = {}
    preamble=set()
    for rows in groups.values():
        section = 'unknown'
        # Without page/line metadata, do not invent order or propagate headings.
        located = all(r.get('page') is not None and r.get('line_start') is not None for r in rows)
        ordered = sorted(rows, key=lambda r:(r['page'],r['line_start'],r['id'])) if located else rows
        def compact(text):return re.sub(r'\W+','',unicodedata.normalize('NFKC',text)).lower()
        title_starts=[i for i,r in enumerate(ordered) if len(compact(r.get('title','')))>24
                      and compact(r['title']) in compact(r['text'])]
        if located and title_starts:
            preamble.update(r['id'] for r in ordered[:title_starts[0]])
        for i,ref in enumerate(ordered):
            if i in title_starts:
                section='unknown'
            headings = []
            title=compact(ref.get('title',''))
            prefix=''
            for line in ref['text'].splitlines():
                prefix=(prefix+compact(line))[-max(len(title)*2,200):]
                if len(title)>24 and title in prefix:
                    # A bound document title after a preceding article's
                    # references resets section state inside a mixed PDF.
                    section='unknown'
                    headings=[]
                    prefix=''
                if (m := HEADING.fullmatch(unicodedata.normalize('NFKC',line))):
                    headings.append(m.group(1).lower())
            if not located:
                section = 'unknown'
            result_here = any(h.startswith(('result','结果')) for h in headings)
            if headings:
                section = headings[-1]
            sections[ref['id']] = 'results' if result_here else section
    terms = set(tokens(' '.join([question, *words])))
    vocab = {r['id']:set(tokens(r['text'])) for r in refs}
    frequency = collections.Counter(t for found in vocab.values() for t in found & terms)
    lexical = {r['id']:sum(math.log(1+len(refs)/(1+frequency[t])) for t in vocab[r['id']] & terms) for r in refs}
    method_focus = bool(METHOD_QUESTION.search(question) and not OUTCOME_QUESTION.search(question))
    out = {}
    for rows in groups.values():
        maximum = max((lexical[r['id']] for r in rows), default=0)
        title_terms = set().union(*(set(tokens(r.get('title','')))-TITLE_STOPWORDS for r in rows))
        affinity = {r['id']:len(vocab[r['id']] & title_terms) for r in rows}
        title_max = max(affinity.values(),default=0)
        for ref in rows:
            text = _scoring_text(ref['text'])
            section = sections[ref['id']]
            results = section.startswith(('result','结果'))
            backmatter = section.startswith(('references','acknowledg','author contributions','参考文献'))
            methods = section.startswith(('material','method','材料','方法'))
            background = section.startswith(('introduction','abstract','引言','摘要'))
            outcome = min(3,len(set(m.lower() for m in OUTCOMES.findall(text))))
            quantified = min(3,len(QUANTITY.findall(text)))
            comparisons = min(2,len(set(m.lower() for m in COMPARATORS.findall(text))))
            qualification = min(3,len(set(m.lower() for m in QUALIFICATION.findall(text))))
            relevance = lexical[ref['id']]/maximum if maximum else 0
            # Quantified comparisons in body results compete with query hits, so repeated background words cannot
            # take every source slot. PDFs can hold adjacent articles; affinity to a document's title is a generic
            # focus hint, not a list of publications.
            focus = affinity[ref['id']]/title_max if title_max else 0
            if method_focus:
                # A methods or conditions question must not lose to outcome paragraphs with more numbers.
                primary = 2*relevance + (4 if methods else 0) - (8 if backmatter else 0)
            else:
                primary = 2*relevance + (3 if results else 0) + outcome + min(1,quantified) + comparisons
                primary -= 8 if backmatter else 3 if methods else 2 if background else 0
            # Title affinity only demotes a complete miss; rewarding repeated title words would favour
            # introductions again.
            if title_max and not affinity[ref['id']]:
                primary-=2
            if ref['id'] in preamble:
                primary-=8
            constraint = 2*qualification + min(1,outcome) + min(1,quantified) + relevance if qualification else 0
            if not constraint and GENERIC_CONTRAST.search(text):
                constraint = .25
            if backmatter:
                constraint = 0
            if methods or background:
                constraint = max(0,constraint-2)
            if ref['id'] in preamble:
                constraint=0
            design = sum(bool(pattern.search(text)) for pattern in DESIGN_CONTEXT)
            if backmatter or ref['id'] in preamble:
                design=0
            out[ref['id']] = dict(primary=primary,focus=focus,constraint=constraint,section=section,design=design)
    return out

WIDEN = 120  # how far a part is widened to the line or sentence it stands in
_ENDS = re.compile(r'\n|(?<=[.!?])\s|(?<=[。！？])')


def _gap(text, at):
    """Whether a part may begin or end here: not inside a number or a word. Chinese and kana have no spaces; between
    two of them, or beside one, nothing is cut in two."""
    return text[at - 1].isspace() or text[at].isspace() or any('\u3040' <= c <= '\u30ff' or '\u3400' <= c <= '\u9fff' for c in text[at - 1:at + 1])


def _begin(text, at):
    """Where a part that starts at this place begins: after the line or sentence before, else at a gap."""
    ends = [m.end() for m in _ENDS.finditer(text, max(0, at - WIDEN), at)]
    if ends or at <= WIDEN:
        return ends[-1] if ends else 0
    while at > 0 and not _gap(text, at):
        at -= 1
    return at


def _finish(text, at):
    """Where a part that stops at this place ends: with its line or sentence, else at a gap."""
    if at >= len(text) or text[at - 1] == '\n':
        return at
    found = _ENDS.search(text, at, min(len(text), at + WIDEN))
    if found or len(text) - at <= WIDEN:
        return found.start() if found else len(text)
    while at < len(text) and not _gap(text, at):
        at += 1
    return at


def part_of(ref):
    """The parts of an excerpt its question was found in (the search's 'matched'), widened to whole lines or
    sentences; the whole text when that is nearly all of it."""
    text, spans = ref['text'], []
    for start, end in ref.get('matched') or [[0, len(ref['text'])]]:
        start, end = _begin(text, start), _finish(text, end)
        if spans and start <= spans[-1][1]:
            spans[-1][1] = max(end, spans[-1][1])
        else:
            spans.append([start, end])
    if sum(b - a for a, b in spans) > .8 * len(text):
        return text
    before, after = text[:spans[0][0]].strip(), text[spans[-1][1]:].strip()
    return ('… ' if before else '') + ' … '.join(text[a:b].strip() for a, b in spans) + (' …' if after else '')


_TABLE_LABEL = r'(?:table|表)\s*([sS]?\d+(?:\.\d+)*(?:[a-z](?![a-z]))?)(?![a-z0-9])'
_TABLE_QUESTION = re.compile(r'(?<![a-z])' + _TABLE_LABEL, re.I)
_EXCLUDE_BEFORE = re.compile(r'(?:\b(?:ignore|skip|exclude|omit|except|without)\s+(?:the\s+)?|忽略|略过|排除|不参考|不引用)\s*$', re.I)
_EXCLUDE_AFTER = re.compile(r'\s*(?:を|は|は対象から)(?:除く|除外|無視)')
_TABLE_CAPTION = re.compile(r'^[ \t#*|_>]*(?:<caption\b[^>\n]*>[ \t*]*)?' + _TABLE_LABEL, re.I | re.M)
_TABLE_ROWS = re.compile(r'<tr[\s>]|^[ \t]*\|[^\n]*\|', re.I | re.M)


_ROW_VALUES = re.compile(r'(?<!\w)\d[\d,.]*(?:\s*%)?')
_PAGE_ORDINALS = 'first second third fourth fifth sixth seventh eighth ninth tenth'.split()
_PAGE_NUMBER = re.compile(r'\b(?:physical\s+)?(?:pdf\s+)?page\s*#?\s*(\d{1,8})\b|第\s*(\d{1,8})\s*[页頁]|(\d{1,8})\s*ページ', re.I)
_ORDINAL_PAGE = re.compile(r'\b(' + '|'.join(_PAGE_ORDINALS) + r'|\d{1,8}(?:st|nd|rd|th))\s+(?:physical\s+)?(?:PDF\s+)?page\b', re.I)


def table_labels(text):
    return {m[1].casefold() for m in _TABLE_QUESTION.finditer(unicodedata.normalize('NFKC', text))}


def requested_table_labels(question):
    text = unicodedata.normalize('NFKC', question)
    return {m[1].casefold() for m in _TABLE_QUESTION.finditer(text)
            if not _EXCLUDE_BEFORE.search(text[:m.start()]) and not _EXCLUDE_AFTER.match(text[m.end():])}


def requested_page_excerpts(refs, question, words):
    """Give the named physical page room even when an unlocated summary ranks higher."""
    question = unicodedata.normalize('NFKC', question)
    numbers = {int(next(n for n in m.groups() if n)) for m in _PAGE_NUMBER.finditer(question)}
    for word in _ORDINAL_PAGE.findall(question.lower()):
        numbers.add(int(word[:-2]) if word[0].isdigit() else 1 + _PAGE_ORDINALS.index(word))
    pages = [ref for ref in refs if ref.get('page') in numbers and ref.get('material_layer') in {'original', 'cleaned'}]
    return pack_order(pages, question, words) if pages else []


def has_table_rows(text):
    """Text-layer tables may continue as plain numeric rows after a formatted header."""
    return bool(_TABLE_ROWS.search(text)) or any(len(_ROW_VALUES.findall(line)) >= 3 for line in text.splitlines())


def confirmed_table_excerpt_ids(evidence, question):
    """Only count distinct parts visibly containing rows of one named table on one source page."""
    labels = requested_table_labels(question)
    if len(labels) != 1:
        return []
    rows = named_tables(evidence, question)
    if len({(r['artifact_id'], r['page']) for r in rows}) != 1:
        return []
    confirmed = []
    for ref in rows:
        text = unicodedata.normalize('NFKC', ref['text'])
        # A chunk may straddle two tables. Only use the part belonging to this caption.
        for caption in _TABLE_CAPTION.finditer(text):
            if caption[1].casefold() not in labels:
                text = text[:caption.start()]
                break
        if _TABLE_ROWS.search(text):
            confirmed.append(ref['id'])
    return list(dict.fromkeys(confirmed))


def named_tables(refs, question, *, labels=None):
    """Keep a table's caption and adjacent row excerpts from the same source page."""
    requested = requested_table_labels(question) if labels is None else labels
    if not requested:
        return []
    pages = collections.defaultdict(list)
    for ref in refs:
        if ref.get('page') is not None and ref.get('material_layer') in {'original', 'cleaned'}:
            pages[(ref['artifact_id'], ref['page'])].append(ref)
    selected, seen = [], set()
    for rows in pages.values():
        rows.sort(key=lambda ref: (ref.get('line_start') or 0, ref['id']))
        for i, ref in enumerate(rows):
            text = unicodedata.normalize('NFKC', ref['text'])
            labels = {m[1].casefold() for m in _TABLE_CAPTION.finditer(text)} & requested
            keys = {(ref['artifact_id'], label) for label in labels}
            if not keys - seen:
                continue
            body = []
            previous = ref
            for following in rows[i+1:]:
                if not previous.get('line_end') or following.get('line_start') != previous['line_end'] + 1:
                    break
                section = unicodedata.normalize('NFKC', following['text'])
                caption = _TABLE_CAPTION.search(section)
                if not has_table_rows(section[:caption.start()] if caption else section):
                    break
                body.append(following)
                if caption:
                    break
                previous = following
            if body or has_table_rows(text):
                selected.extend([ref, *pack_order(body, question)])
                seen.update(keys)
    return selected


_NOTE_LINE = re.compile(r'([*†‡§¶‖]+)[ \t]+(\S[^\n]*)')
_OTHER_TABLES = re.compile(r'\b(?:other|another|across|between|both|all|multiple)\s+(?:the\s+)?tables?\b|'
                           r'\belsewhere\b|其他表|其它表|另[一张張個个]*表|跨表|他の表|別の表|表間', re.I)


def _other_table_notes(candidates, supplied, question):
    """Identify a duplicate note only if its adjacent original table establishes a different owner."""
    requested = requested_table_labels(question)
    if len(requested) != 1 or _OTHER_TABLES.search(question):
        return set()
    marks = collections.defaultdict(set)
    for ref in supplied:
        text = unicodedata.normalize('NFKC', ref['text'])
        first = next((m for m in _TABLE_CAPTION.finditer(text) if m[1].casefold() in requested), None)
        for line in (text[first.start():] if first else text).splitlines():
            caption = _TABLE_CAPTION.match(line)
            if caption and caption[1].casefold() not in requested:
                break
            if match := _NOTE_LINE.fullmatch(line.strip()):
                marks[ref['artifact_id'], _scoring_text(match[2]).strip()].add(match[1])
    if not marks:
        return set()
    ends = {(r.get('artifact_id'), r['page'], r['line_end']): r for r in candidates
            if r.get('material_layer') in {'original', 'cleaned'} and r.get('page') and r.get('line_end')}
    excluded = set()
    for ref in candidates:
        if ref.get('material_layer') not in {'original', 'cleaned'} or not ref.get('page'):
            continue
        note = _NOTE_LINE.fullmatch(ref['text'].strip())
        owners = marks.get((ref['artifact_id'], _scoring_text(note[2]).strip())) if note else None
        if not owners or note[1] in owners:
            continue
        row = ref
        while row.get('line_start'):
            earlier = ends.get((ref['artifact_id'], ref['page'], row['line_start'] - 1))
            if not earlier or (earlier.get('line_start') or 0) >= row['line_start']:
                break
            captions = list(_TABLE_CAPTION.finditer(unicodedata.normalize('NFKC', earlier['text'])))
            if captions:
                if captions[-1][1].casefold() not in requested:
                    excluded.add(ref['id'])
                break
            if not has_table_rows(earlier['text']):
                break
            row = earlier
    return excluded


def compose(found, read, question, words, room, cost):
    """[(excerpt, the text of it that is shown)] within room characters. found: the search's results, best first.
    read: excerpts of documents that are read in full; they get half of the room. cost(ref, text): its characters."""
    shown, used = {}, 0

    def admit(ref, text, limit):
        nonlocal used
        more = cost(ref, text) - (cost(*shown[ref['id']]) if ref['id'] in shown else 0)
        if used + more > limit:
            return False
        shown[ref['id']] = (ref, text)
        used += more
        return True

    candidates = list({ref['id']: ref for ref in found + read}.values())
    requested = requested_table_labels(question)
    tables = named_tables(candidates, question, labels=requested)
    ignored = table_labels(question) - requested
    if ignored:
        # Omit only table-only chunks. A mixed excerpt can hold requested prose or another table.
        positive = {r['id'] for r in tables}
        ignored_ids = {r['id'] for r in named_tables(candidates, question, labels=ignored)
                       if r['id'] not in positive and all(
                           _TABLE_CAPTION.match(line) or _TABLE_ROWS.match(line)
                           for line in r['text'].splitlines() if line.strip())}
        candidates = [r for r in candidates if r['id'] not in ignored_ids]
        found = [r for r in found if r['id'] not in ignored_ids]
        read = [r for r in read if r['id'] not in ignored_ids]
    pages = requested_page_excerpts(candidates, question, words)
    page_ids = {ref['id'] for ref in pages}
    priority = [ref for ref in tables if ref['id'] in page_ids] + pages + tables
    located = [ref for ref in priority if ref['id'] not in shown and admit(ref, ref['text'], room)]
    reserved = set(shown)
    excluded = _other_table_notes(candidates, [r for r in tables if r['id'] in reserved], question)
    excluded.difference_update(r['id'] for r in pages)
    found = [ref for ref in found if ref['id'] not in excluded]
    read = [ref for ref in read if ref['id'] not in reserved and ref['id'] not in excluded]
    limit = room // 2 if read else room
    for n, ref in enumerate(found):
        if ref['id'] in reserved:
            continue
        if n >= WHOLE_FIRST or not admit(ref, ref['text'], limit):
            admit(ref, part_of(ref), limit)
    taken = used
    chosen = select(read, question, lambda refs: taken + sum(cost(r, r['text']) for r in refs) <= room, words) if read else []
    for ref in chosen:
        admit(ref, ref['text'], room)
    for ref in found:
        if ref['id'] not in shown:
            admit(ref, part_of(ref), room)
    for ref in found:
        if ref['id'] in shown:
            admit(ref, ref['text'], room)
    order = dict.fromkeys(r['id'] for r in located + found + chosen)
    return [shown[identity] for identity in order if identity in shown]


def select(refs, question, fits, words=()):
    """Admits whole refs by the caller's exact context cost: one useful member per source before extras (an
    oversized one cannot push out later fitting sources), then source-local limitations, with at most one
    source-keeping exchange when the heads leave no room for a qualification, then the rest by page
    diversity. A bounded heuristic; missing coverage stays visible in the record.
    """
    ordered = pack_order(refs,question,words)
    hints = signals(ordered,question,words)
    groups = _by_source(ordered, hints)
    chosen=[]
    seen=set()
    def admit(ref):
        if ref['id'] in seen:
            return False
        if not fits(chosen+[ref]):
            return False
        chosen.append(ref)
        seen.add(ref['id'])
        return True
    for rows in groups.values():
        for ref in rows:
            if admit(ref):
                break
    _admit_qualifications(groups, seen, hints, admit)
    _exchange_for_qualification(chosen, seen, hints, question, ordered, fits)
    _admit_design_companions(groups, chosen, seen, hints, question, admit)
    _admit_remaining(groups, chosen, seen, admit)
    return chosen


def _by_source(ordered, hints):
    groups = {}
    for ref in ordered:
        groups.setdefault(document_key(ref),[]).append(ref)
    for key, rows in groups.items():
        groups[key] = sorted(rows,key=lambda r:-hints[r['id']]['primary'])
    return groups


def _admit_qualifications(groups, seen, hints, admit):
    """One strongest remaining qualification per source is considered before generic contrasts and
    repeated result pages. A matched word is no verdict."""
    constraints=[]
    for rows in groups.values():
        candidates=[r for r in rows if r['id'] not in seen and hints[r['id']]['constraint']>0]
        if candidates:
            constraints.append(max(candidates,key=lambda r:(hints[r['id']]['constraint'],hints[r['id']]['primary'])))
    for ref in sorted(constraints,key=lambda r:(-hints[r['id']]['constraint'],-hints[r['id']]['primary'])):
        admit(ref)


def _exchange_for_qualification(chosen, seen, hints, question, ordered, fits):
    """When positive findings fill the budget, a complete qualification of the same source may replace one
    head: never losing a source or the only primary, and not for a methods-only question. Generic
    "however" or footnote hints (.25) alone do not justify it.
    """
    method_focus = bool(METHOD_QUESTION.search(question) and not OUTCOME_QUESTION.search(question))
    if len(chosen)>1 and not method_focus and not any(hints[r['id']]['constraint']>.25 for r in chosen):
        exchanges=[]
        for ref in ordered:
            if ref['id'] in seen or hints[ref['id']]['constraint']<=.25:
                continue
            key=document_key(ref)
            if not any(document_key(r)!=key and hints[r['id']]['primary']>0 for r in chosen):
                continue
            for i,old in enumerate(chosen):
                if document_key(old)!=key:
                    continue
                trial=chosen[:i]+[ref]+chosen[i+1:]
                if fits(trial):
                    exchanges.append((ref,i,hints[old['id']]['primary']-hints[ref['id']]['primary']))
        if exchanges:
            ref,i,_=min(exchanges,key=lambda item:(-hints[item[0]['id']]['constraint'],item[2],-hints[item[0]['id']]['primary']))
            seen.remove(chosen[i]['id'])
            chosen[i]=ref
            seen.add(ref['id'])


def _admit_design_companions(groups, chosen, seen, hints, question, admit):
    """A result-only excerpt can keep a striking number and lose the system or control, so one intact
    design companion of the same source comes before repeated result pages. The hint does not show a
    design is complete and never crosses documents.
    """
    if len(groups)>1 or METHOD_QUESTION.search(question):
        for key,rows in groups.items():
            source_chosen=[r for r in chosen if document_key(r)==key]
            if not source_chosen or any(hints[r['id']]['design']>=2 for r in source_chosen):
                continue
            companions=[r for r in rows if r['id'] not in seen and hints[r['id']]['design']>=2]
            for ref in sorted(companions,key=lambda r:(-hints[r['id']]['design'],-hints[r['id']]['primary'])):
                if admit(ref):
                    break


def _admit_remaining(groups, chosen, seen, admit):
    used_pages={(document_key(r),r.get('page')) for r in chosen if r.get('page') is not None}
    remaining=[]
    for key,rows in groups.items():
        fresh=[]
        repeat=[]
        for ref in rows:
            if ref['id'] in seen:
                continue
            page=ref.get('page')
            place=(key,page)
            if page is None or place not in used_pages:
                fresh.append(ref)
                used_pages.add(place)
            else:
                repeat.append(ref)
        remaining.append(fresh+repeat)
    for i in range(max((len(rows) for rows in remaining),default=0)):
        for rows in remaining:
            if i<len(rows):
                admit(rows[i])

