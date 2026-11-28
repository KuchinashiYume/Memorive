"""The texts Memorive gives a connected app for a note: readable, and with links back to what they rest on.

readable() makes markdown of a card (a file of YAML fields) and of an analysis kept as JSON. answer_note() makes a note of one
answer with its sources. to_html() makes the HTML Zotero notes are kept in. A Zotero note Memorive keeps up to date has a line
in it that says where the reader's own text begins (note_html, split_note): the note editor of Zotero drops HTML comments, by
which a managed block is known in a markdown note.
"""
import html
import json
import re

from memorive.platform.language.text import choose
from memorive.research.workspace.store import digest

OWN_TEXT = ('以上由 Memorive 更新，以下由你自己写', 'Memorive keeps the text above up to date; below is yours', '上は Memorive が更新します。下は自由に書けます')
CARD_FIELDS = {'research_question': ('研究问题', 'Research question', '研究課題'), 'research_object': ('研究对象', 'Object of study', '研究対象'),
               'method': ('方法', 'Method', '方法'), 'key_results': ('主要结果', 'Key results', '主な結果'),
               'author_conclusion': ('作者结论', "Authors' conclusion", '著者の結論'),
               'boundary_conditions': ('适用条件', 'Conditions', '適用条件')}
LINK = re.compile(r'\[([^\[\]]+)\]\(((?:https?|zotero|obsidian|file)://[^()\s]+)\)')


def readable(text, language):
    """A result of processing as markdown a reader can read; one that has no form known here stays as it is."""
    card = re.match(r'---\r?\n(.*?)\r?\n---\r?\n', text, re.S)
    if card:
        import yaml
        try:
            fields = yaml.safe_load(card[1])
        except yaml.YAMLError:
            fields = None
        if isinstance(fields, dict) and CARD_FIELDS.keys() & fields.keys():
            return card_text(fields, language)
    block = re.fullmatch(r'```json\n(.*)\n```', text.strip(), re.S)
    if block:
        try:
            return '\n'.join(listed(json.loads(block[1]))) + '\n'
        except ValueError:
            return text
    return text


def card_text(fields, language):
    checks = fields.get('field_credibility') or {}
    lines = []
    for field, names in CARD_FIELDS.items():
        value = fields.get(field)
        if not value:
            continue
        lines += ['### ' + choose(language, *names), '']
        lines += ['- ' + str(v) for v in value] if isinstance(value, list) else [str(value)]
        danger = (checks.get(field) or {}).get('danger')
        lines += ['', '*' + str(danger) + '*', ''] if danger else ['']
    numbers = [n for n in fields.get('key_data') or [] if isinstance(n, dict)]
    if numbers:
        lines += ['### ' + choose(language, '关键数据', 'Key data', '主要データ'), '']
        for n in numbers:
            said = ' '.join(str(n[k]) for k in ('metric', 'value', 'unit') if n.get(k))
            said += ''.join(' · ' + str(n[k]) for k in ('sample', 'stat') if n.get(k))
            lines.append('- ' + said + (' *' + str(n['danger']) + '*' if n.get('danger') else ''))
        lines.append('')
    return '\n'.join(lines)


def listed(value, depth=0):
    """A JSON value as nested points."""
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


# ── properties of the notes Memorive writes into an Obsidian vault ──
# Memorive writes only keys of its own (memo_…) in the header of a note it wrote; a key the reader added stays. Obsidian
# shows them as properties and Bases can list them ("needs review", "basis changed").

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
    """The properties of the note that holds a paper's outputs: the paper, the version of its files the note was
    made from, and where its source is."""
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
    """The HTML of a markdown text: headings, paragraphs, lists, quotes, code, formulas, tables, links."""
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
            first = point.match(line)
            stack, items = [], []
            while at < len(lines) and (point.match(lines[at]) or lines[at].startswith('  ') and lines[at].strip()):
                found = point.match(lines[at])
                if found:
                    items.append([len(found[1].expandtabs(2)) // 2, found[2][0].isdigit(), found[3]])
                else:
                    items[-1][2] += ' ' + lines[at].strip()
                at += 1
            del first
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
