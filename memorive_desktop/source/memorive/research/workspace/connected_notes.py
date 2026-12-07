"""The note texts Memorive gives a connected app. A Zotero note it keeps up to date has a line where the
reader's own text begins (note_html, split_note), because Zotero's note editor drops the HTML
comments that mark managed blocks in markdown notes.
"""
import html
import json
import re

from memorive.documents.card_distillation import reading
from memorive.platform.language.text import choose
from memorive.research.workspace.store import digest

OWN_TEXT = ('以上由 Memorive 更新，以下由你自己写', 'Memorive keeps the text above up to date; below is yours', '上は Memorive が更新します。下は自由に書けます')
# The parts of a card, in the order the card text has them (documents/card_distillation/reading.py makes the view).
CARD_PARTS = {'research_question': ('研究问题', 'Research question', '研究課題'), 'key_results': ('主要发现', 'Main findings', '主な発見'),
              'key_data': ('关键数据', 'Key data', '主要データ'), 'limitations': ('局限与适用条件', 'Limitations and conditions', '限界と適用条件'),
              'research_object': ('研究对象', 'Object of study', '研究対象'), 'method': ('方法', 'Method', '方法'),
              'author_conclusion': ('作者结论', "Authors' conclusion", '著者の結論'),
              'comparisons': ('比较组', 'Comparison groups', '比較グループ'), 'outlook': ('展望', 'Outlook', '展望')}
CHECKED = {'verified': ('已核对', 'checked', '確認済み'), 'anchor_uncertain': ('位置待核', 'place to be checked', '位置を要確認'),
           'flagged': ('核对发现问题', 'the check found a problem', '確認で問題あり'),
           'unknown': ('未核对，引用前请看原文', 'not checked; read the source before citing', '未確認。引用前に原文を確認してください')}
LINK = re.compile(r'\[([^\[\]]+)\]\(((?:https?|zotero|obsidian|file)://[^()\s]+)\)')
QUOTE_CHARS = 200


def readable(text, language, places=None, card_sha256=None):
    """A result of processing as markdown a reader can read; one that has no form known here stays as it is.
    A card is written from the same view as the library's card view on the desktop, so its version and the places
    of its findings read the same; places are the ones job_results kept for it, card_sha256 the hash of its file."""
    view = reading.card_view(text.encode('utf-8'), places)
    if view:
        if card_sha256:
            view['version']['sha256'] = card_sha256.upper()
        return card_text(view, language)
    block = re.fullmatch(r'```json\n(.*)\n```', text.strip(), re.S)
    if block:
        try:
            return '\n'.join(listed(json.loads(block[1]))) + '\n'
        except ValueError:
            return text
    return text


def where(place, language, marked=True):
    """Where a part of a card comes from, in the words the desktop's card view uses too."""
    if place['state'] == 'unlocated' and not place.get('label'):
        return choose(language, '尚未定位', 'not located yet', '位置未特定')
    parts = []
    start, end = place.get('page_start'), place.get('page_end')
    if start is not None:
        pages = str(start) if end in (None, start) else str(start) + '–' + str(end)
        parts.append(choose(language, '第 ' + pages + ' 页', 'p. ' + pages, pages + ' ページ'))
    parts += [x for x in (place.get('section'), place.get('label'), place.get('chunk')) if x]
    if place.get('kind') == 'table':
        parts.append(choose(language, '表格', 'table', '表'))
    said = ' · '.join(parts)
    if marked and place['state'] == 'candidate':
        said += choose(language, '（候选）', ' (candidate)', '（候補）')
    return said


def _source(place, language):
    said = where(place, language)
    captions = [c['text'].split('\n', 1)[0] for c in place.get('captions') or []]
    if captions:
        said += choose(language, '；相邻表题：', '; captions next to it: ', '；隣接する表題：') + ' / '.join(captions)
    if place.get('quote'):
        said += ' — “' + ' '.join(place['quote'].split())[:QUOTE_CHARS] + '”'
    return said


def _sources(sources, language):
    if not sources:
        return []
    exact = [s for s in sources if s['state'] == 'exact']
    rest = [s for s in sources if s['state'] != 'exact']
    lines = [choose(language, '出处：', 'Sources:', '出典：')]
    lines += ['- ' + _source(s, language) for s in exact]
    if rest:
        lines.append('- ' + choose(language, '候选：', 'Candidates: ', '候補：')
                     + choose(language, '；', '; ', '；').join(where(s, language, marked=False) for s in rest))
    return lines + ['']


def _checked(part, language):
    """How a part of a card was checked and, where the check found something, what it found (the review's words)."""
    said = choose(language, *CHECKED.get(part['checked'], CHECKED['unknown']))
    note = ' '.join(str(part.get('check_note') or '').split())
    return said + choose(language, '：', ': ', '：') + note if note else said


def _field(part, language, name=None):
    if not part['items']:
        return []
    lines = ['### ' + choose(language, *CARD_PARTS[name or part['field']]), '']
    lines += ['- ' + v for v in part['items']] if part['list'] else part['items']
    lines += ['', '*' + _checked(part, language) + '*', '']
    return lines + _sources(part['sources'], language)


def card_text(view, language):
    version = view['version']
    made = ' · '.join(x for x in (version['made_at'], version['model']) if x)
    lines = ['*' + choose(language, '卡片版本 ', 'Card version ', 'カード版 ') + version['sha256'][:12] + (' · ' + made if made else '') + '*', '']
    lines += _field(view['question'], language) + _field(view['findings'], language)
    if view['numbers']:
        lines += ['### ' + choose(language, *CARD_PARTS['key_data']), '']
        for n in view['numbers']:
            said = '**' + ' '.join(x for x in (n['value'], n['unit']) if x) + '**' + (' ' + n['metric'] if n['metric'] else '')
            context = [n['sample'].get(k) for k in ('group', 'phase_time', 'subprocess', 'text')]
            if n['sample'].get('comparator'):
                context.append(choose(language, '对照：', 'compared with ', '比較対象：') + n['sample']['comparator'])
            context += [n['stat'].get(k) for k in ('stat_type', 'n', 'significance', 'text')]
            if any(context):
                said += ' — ' + '; '.join(x for x in context if x)
            lines.append('- ' + said)
            lines.append('  ' + _source(n['source'], language) + ' · ' + _checked(n, language))
        lines.append('')
    # Shown also when the authors wrote none, as on the desktop: a reader then knows the card was not cut short.
    lines += ['### ' + choose(language, *CARD_PARTS['limitations']), '']
    lines += ['- ' + item['text'] + ' — ' + where(item['source'], language) for item in view['limitations']] or [
        choose(language, '作者没有写明局限。', 'The authors state no limitations.', '著者は限界を明記していません。')]
    lines.append('')
    if view['conditions']['items']:
        lines += [choose(language, '适用条件：', 'Conditions:', '適用条件：')] + ['- ' + v for v in view['conditions']['items']] + ['']
        lines += _sources(view['conditions']['sources'], language)
    for part in view['more']:
        lines += _field(part, language)
    if view['comparisons']:
        lines += ['### ' + choose(language, *CARD_PARTS['comparisons']), '']
        for c in view['comparisons']:
            groups = ', '.join(c.get('groups') or [])
            lines.append('- ' + ' — '.join(x for x in (c.get('object'), c.get('condition'), groups, c.get('scale')) if x))
            lines.append('  *' + _checked(c, language) + '*')
            lines += ['  ' + line for line in _sources(c.get('sources') or [], language) if line]
        lines.append('')
    if view['outlook']:
        lines += ['### ' + choose(language, *CARD_PARTS['outlook']), '']
        lines += ['- ' + item['text'] + ' — ' + where(item['source'], language) for item in view['outlook']] + ['']
    return '\n'.join(lines)


def listed(value, depth=0):
    pad = '  ' * depth
    if isinstance(value, dict):
        for key, inner in value.items():
            name = str(key).replace('_', ' ')
            if isinstance(inner, (dict, list)) and inner:
                yield pad + '- **' + name + '**'
                yield from listed(inner, depth + 1)
            elif inner not in (None, '', [], {}):
                yield pad + '- **' + name + '**: ' + str(inner)
    elif isinstance(value, list):
        for inner in value:
            if isinstance(inner, (dict, list)):
                yield from listed(inner, depth)
            else:
                yield pad + '- ' + str(inner)
    else:
        yield pad + '- ' + str(value)


def inert(text):
    """A text of a model, or a title or a question, as markdown an app may show: a picture or an HTML element in it would be fetched, from wherever it says
    and with whatever it says, as soon as it is shown. A space makes a link of a picture, and words of an element."""
    return re.sub(r'<(?!/?(?:sub|sup|br|b|i|em|strong)\s*/?>)(?=[a-zA-Z/])', '< ', re.sub(r'!(?=\[)', '! ', text))


def answer_note(question, answer, sources, language):
    """One answer as markdown: what was asked, what was answered, and its sources, [{title, place, link}]."""
    lines = ['# ' + inert(' '.join(question.split())[:200]), '', inert(answer.strip()), '']
    if sources:
        lines += ['**' + choose(language, '来源', 'Sources', '出典') + '**', '']
        for n, source in enumerate(sources, 1):
            name = inert(source['title']).replace('[', '(').replace(']', ')') + (', ' + source['place'] if source['place'] else '')
            link = source['link']
            lines.append(str(n) + '. ' + ('[[' + link[2:] + '|' + name.replace('|', '/') + ']]' if link and link.startswith('[[') else
                                          '[' + name + '](' + link + ')' if link else name))
        lines.append('')
    return '\n'.join(lines)


# Properties of Obsidian notes: Memorive writes only its own memo_… keys and keeps the reader's; Bases
# can list them.

def answer_properties(thread_id, answer, sources, version):
    """The properties of an answer note: which answer of which conversation, whether its claims were checked, which
    saved version, what it rests on and whether that changed. sources: [{title, link, changed}]."""
    reviews = [r for r in answer.get('claim_reviews') or [] if r.get('status') not in (None, 'NOT_REVIEWED')]
    status = 'unchecked' if not reviews else 'checked' if all(r['status'] == 'SUPPORTED' for r in reviews) else 'needs_review'
    found = {'memo_id': thread_id + '#' + answer['id'], 'memo_kind': 'answer', 'memo_status': status,
             'memo_version': version, 'memo_basis': [_basis(s) for s in sources],
             'memo_basis_changed': any(s.get('changed') for s in sources), 'memo_written': (answer.get('created_at') or '')[:10]}
    # A revision, an edit or a restored version clears the claim checks and leaves reviewed_at: no date then.
    if reviews and answer.get('reviewed_at'):
        found['memo_reviewed'] = answer['reviewed_at'][:10]
    return found


def paper_properties(document, link, written):
    return {'memo_id': document['id'], 'memo_kind': 'paper', 'memo_status': document['state'],
            'memo_version': document['fingerprint'][:12],
            'memo_basis': [_basis({'title': document['title'], 'link': link})], 'memo_basis_changed': False,
            'memo_written': written[:10]}


def _basis(source):
    link = source.get('link')
    if link and link.startswith('[['):
        return link.split('#', 1)[0] + ']]'  # a property links to the note or file; the page stays in the text
    return link or source.get('title') or ''


# ── HTML for Zotero ──

def inline(text):
    kept, text = [], text.replace('\x00', '')

    def keep(piece):
        kept.append(piece)
        return '\x00' + str(len(kept) - 1) + '\x00'

    text = re.sub(r'`([^`]+)`', lambda m: keep('<code>' + html.escape(m[1]) + '</code>'), text)
    text = re.sub(r'(?<![\\$])\$([^$\n]+)\$', lambda m: keep('<span class="math">$' + html.escape(m[1]) + '$</span>'), text)
    text = LINK.sub(lambda m: keep('<a href="' + html.escape(m[2], quote=True) + '">' + html.escape(m[1]) + '</a>'), text)
    text = html.escape(text, quote=False)
    text = re.sub(r'\*\*(.+?)\*\*', r'<strong>\1</strong>', text)
    text = re.sub(r'(?<![\w*])\*(?=\S)([^*\n]+?)(?<=\S)\*(?![\w*])', r'<em>\1</em>', text)
    back = lambda m: re.sub(r'\x00(\d+)\x00', back, kept[int(m[1])])  # code in the words of a link
    return re.sub(r'\x00(\d+)\x00', back, text)


def to_html(markdown):
    out, lines, at = [], markdown.replace('\r\n', '\n').split('\n'), 0
    point = re.compile(r'(\s*)([-*+]|\d+[.)])\s+(.*)')
    while at < len(lines):
        line = lines[at]
        heading = re.match(r'\s*(#{1,6})\s+(.*)', line)
        fence = re.match(r'\s*(```|\$\$)(.*)', line)
        if not line.strip():
            at += 1
        elif heading:
            level = str(len(heading[1]))
            out.append('<h' + level + '>' + inline(heading[2].strip()) + '</h' + level + '>')
            at += 1
        elif fence:
            mark, taken, rest = fence[1], [], fence[2]
            if mark == '$$' and rest.rstrip().endswith('$$') and len(rest.strip()) > 2:
                taken, at = [rest.strip()[:-2]], at + 1
            else:
                taken, at = [rest] if mark == '$$' and rest.strip() else [], at + 1
                while at < len(lines) and mark not in lines[at]:
                    taken.append(lines[at])
                    at += 1
                at += 1
            body = html.escape('\n'.join(taken), quote=False)
            out.append('<pre class="math">$$' + body + '$$</pre>' if mark == '$$' else '<pre>' + body + '</pre>')
        elif re.fullmatch(r'\s*([-*_])(\s*\1){2,}\s*', line):
            out.append('<hr>')
            at += 1
        elif point.match(line):
            stack, items = [], []
            while at < len(lines) and (point.match(lines[at]) or lines[at].startswith('  ') and lines[at].strip()):
                found = point.match(lines[at])
                if found:
                    items.append([len(found[1].expandtabs(2)) // 2, found[2][0].isdigit(), found[3]])
                else:
                    items[-1][2] += ' ' + lines[at].strip()
                at += 1
            for depth, numbered, text in items:
                depth = min(depth, len(stack))
                while len(stack) > depth + 1:
                    out.append('</li></' + stack.pop() + '>')
                if len(stack) == depth + 1:
                    out.append('</li>')
                else:
                    stack.append('ol' if numbered else 'ul')
                    out.append('<' + stack[-1] + '>')
                out.append('<li>' + inline(text))
            while stack:
                out.append('</li></' + stack.pop() + '>')
        elif line.lstrip().startswith('>'):
            taken = []
            while at < len(lines) and lines[at].lstrip().startswith('>'):
                taken.append(lines[at].lstrip()[1:].strip())
                at += 1
            out.append('<blockquote><p>' + '<br>'.join(inline(t) for t in taken) + '</p></blockquote>')
        elif '|' in line and at + 1 < len(lines) and re.fullmatch(r'\s*\|?[\s:|-]+\|?\s*', lines[at + 1]) and '-' in lines[at + 1]:
            rows, at = [line], at + 2
            while at < len(lines) and '|' in lines[at] and lines[at].strip():
                rows.append(lines[at])
                at += 1
            cells = [[inline(c.strip()) for c in r.strip().strip('|').split('|')] for r in rows]
            out.append('<table><tbody>' + ''.join('<tr>' + ''.join('<' + t + '>' + c + '</' + t + '>' for c in r) + '</tr>'
                                                  for r, t in zip(cells, ['th'] + ['td'] * len(cells))) + '</tbody></table>')
        else:
            taken = [inline(line.strip())]
            at += 1
            while (at < len(lines) and lines[at].strip() and not re.match(r'\s*(#{1,6}\s|```|\$\$|>)', lines[at])
                   and not point.match(lines[at])):
                taken.append(inline(lines[at].strip()))
                at += 1
            out.append('<p>' + '<br>'.join(taken) + '</p>')
    return '\n'.join(out)


def plain(markup):
    """What HTML shows, without its form: its text, and its pictures by the key Zotero keeps them under."""
    markup = re.sub(r'<img\b[^>]*?(?:data-attachment-key="([^"]*)"[^>]*)?>', lambda m: ' [image ' + (m[1] or '') + '] ', markup)
    return ' '.join(html.unescape(re.sub(r'<[^>]*>', ' ', markup)).split())


def note_html(body, language, own=''):
    """A Zotero note Memorive keeps up to date, with the reader's own text below the line."""
    return ('<div data-schema-version="9">' + body + '\n<hr>\n<p><em>' + choose(language, *OWN_TEXT) + '</em></p>\n' + (own or '<p></p>') + '</div>')


def split_note(text):
    """(what Memorive keeps, the reader's own text) of such a note, or None."""
    line = '|'.join(re.escape(html.escape(t, quote=False)) + '|' + re.escape(t) for t in OWN_TEXT)
    found = list(re.finditer(r'(?:<hr\s*/?>\s*)?<p[^>]*>(?:\s|<em>|<i>|<span[^>]*>)*(?:' + line + r')(?:\s|</em>|</i>|</span>)*</p>', text))
    if not found:
        return None
    above, below = text[:found[0].start()], text[found[0].end():]
    above = re.sub(r'^\s*<div[^>]*data-schema-version[^>]*>', '', above)
    return above, re.sub(r'</div>\s*$', '', below).strip()


def text_hash(markup):
    return digest(plain(markup))
