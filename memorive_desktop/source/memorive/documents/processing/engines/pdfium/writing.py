"""Writes a page's lines as Markdown (headings, paragraphs, tables, figure labels in one block), for
what cleaning and chunking make of it: a heading line is a section and no text of its own, so only
clear ones are headings; every blank line starts a chunk, so paragraphs and figure labels must not
fall apart; a raised number is <sup>3</sup>, which chunking turns into 10^3.
"""
from __future__ import annotations

import collections
import re
import statistics

from memorive.platform.pdf.characters import SOFT_HYPHEN
from memorive.documents.processing.engines.pdfium.tables import CAPTION, find_tables, table_markdown

_NUMBERED = re.compile(r'^(\d{1,2}(?:\.\d{1,2}){0,3})\.?\s+(?=[^\W\d_])')
_ROMAN = re.compile(r'^(?=[IVX]+\.\s)([IVX]+)\.\s+(?=[A-Z])')
_NAMED = re.compile(
    r'^(abstract|summary|keywords?|references|bibliography|acknowledge?ments?|introduction|background|'
    r'materials and methods|methods?|results?(?: and discussion)?|discussion|conclusions?|appendix|'
    r'supplementary(?: \w+)?|author contributions?|data availability|zusammenfassung|einleitung|'
    r'literatur(?:verzeichnis)?|danksagung|schlussfolgerung(?:en)?)\.?$', re.I)
_ENDED = re.compile(r'[.!?:;)\]」。！？；：）†‡*]\W*$')
_LABEL = re.compile(r'^(?:\[\d{1,3}\]|\(\d{1,3}\)|\d{1,3}\.(?=\s)|[•●▪◦])')
_NUMBER_LIKE = re.compile(r'^[\d.,×%+\-−–±()/]+$')
_PICTURE_TEXT = '<!-- Start of picture text -->\n{}\n<!-- End of picture text -->'


class Writer:
    """What has to be known of the whole document to write one of its pages."""

    def __init__(self, pages):
        lines = [line for page in pages for line in page.lines]
        sizes = collections.Counter()
        for line in lines:
            sizes[round(line.size, 1)] += sum(len(w.chars) for w in line.words)
        self.body = sizes.most_common(1)[0][0] if sizes else 10
        full = [line for line in lines if _is_long(line) and abs(line.size - self.body) < .12 * self.body]
        self.text_width = statistics.median(line.x1 - line.x0 for line in full) if full else 300
        self.bold_text = sum(line.bold for line in full) * 2 > len(full)      # then bold says nothing
        self.spacing = self._usual_spacing(pages)
        self.chapters = self._numbered_headings(pages)

    def _usual_spacing(self, pages):
        steps = collections.Counter()
        for page in pages:
            for a, b in zip(page.lines, page.lines[1:]):
                if abs(a.size - b.size) < .2 and abs(a.size - self.body) < .12 * self.body and 0 < a.base - b.base < 3 * a.size:
                    steps[round((a.base - b.base) / a.size, 1)] += 1
        return steps.most_common(1)[0][0] if steps else 1.2

    # ---- headings

    def _numbered_headings(self, pages):
        """{id(line): level} of the numbered headings. Where a document sets its headings larger or bold, a plain
        line with a number is none of them."""
        typed = collections.Counter(self._numbered(pages, plain=set()).values())
        found = self._numbered(pages, plain={level for level in range(2, 7) if typed[level] < 2})
        sections = sum(level == 2 for level in found.values())
        return found if typed[2] or sections > 1 else {}        # one plain "1 ..." alone is an address or a list

    def _numbered(self, pages, plain):
        """Lines that look like numbered headings and whose numbers follow each other: {id(line): level}. plain:
        the levels at which a line in the type of the text may be one."""
        found, last = {}, []
        for page in pages:
            for k, line in enumerate(page.lines):
                text = line.text
                match = _NUMBERED.match(text)
                if not match or len(text) > 90 or len(line.words) > 13 or re.search(r'[,;]$|\.\.\.', text):
                    continue
                title = text[match.end():].split()
                if sum(bool(_NUMBER_LIKE.match(w)) for w in title) * 2 > len(title):      # a row of values
                    continue
                number = [int(x) for x in match.group(1).split('.')]
                level = min(6, 1 + len(number))
                follows = (number == [*last, 1] or any(number == [*last[:d], last[d] + 1] for d in range(len(last)))
                           or (not last and number == [1]) or (last and number == [last[0] + 1, 1]))   # its section was missed
                before = page.lines[k - 1] if k else None
                after = page.lines[k + 1] if k + 1 < len(page.lines) else None
                # A symbol in a bold heading is rarely bold, so its first and last word are enough.
                typed = (line.size > self.body * 1.08 or self._is_bold(line)
                         or (not self.bold_text and line.words[0].bold and line.words[-1].bold))
                if follows and not text[match.end():][:1].islower() and (typed or (level in plain and self._stands_alone(line, before, after, text[match.end():], level))):
                    found[id(line)] = level
                    last = number
        return found

    def _stands_alone(self, line, before, after, title, level):
        """Set apart from the text above, and from the text below too when the number is a single one, as those
        of list items are."""
        gap = (self.spacing + .12) * line.size
        above = before is None or before.base <= line.base or before.base - line.base > gap
        below = after is None or after.base >= line.base or line.base - after.base > gap or _NUMBERED.match(after.text)
        return above and bool(level > 2 or below) and not title.endswith('.') and title[:1].isupper()

    def heading_level(self, line):
        numbered = self.chapters.get(id(line))
        if numbered:
            return numbered
        text = line.text
        if len(text) > 110 or len(line.words) > 14 or text.endswith((',', ';')) or not re.search(r'[^\W\d_]{3}', text):
            return 0
        strong = self._is_bold(line) or line.size > self.body * 1.12 or text.upper() == text
        if _ROMAN.match(text) and strong:
            return 2
        # In plain type only a title on its own: "background." can be the last word of a paragraph.
        plain = len(line.words) <= 2 and text[:1].isupper() and not text.endswith('.')
        return 2 if _NAMED.match(text) and (strong or plain) else 0

    def _is_bold(self, line):
        return line.bold and not self.bold_text

    def _goes_on(self, heading, line):
        """Whether line is the rest of a heading that did not fit on one line."""
        return ((self._is_bold(heading) or heading.size > self.body * 1.08) and line.bold == heading.bold
                and abs(line.size - heading.size) < .04 * heading.size and not heading.text.endswith('.')
                and 0 < heading.base - line.base < 1.7 * heading.size and line.x0 < heading.x1 and line.x1 > heading.x0
                and len(line.words) <= 12 and not self.heading_level(line) and not CAPTION.match(line.text))

    # ---- a page

    def page(self, page, scripts) -> str:
        """scripts: whether sizes tell a superscript (not in a hidden OCR layer)."""
        tables = find_tables(page)
        taken = {id(w): k for k, table in enumerate(tables) for w in table.words}
        line_of = {id(w): line for line in page.lines for w in line.words}
        columns = _columns(page.lines, self.body)
        labels = self._figure_labels(page, taken)
        blocks, paragraph = [], []          # blocks: [(kind, text)] (_rejoined); paragraph: [(line, column)]

        def end_paragraph():
            if paragraph:
                last, column = paragraph[-1]
                if CAPTION.match(paragraph[0][0].text):
                    kind = 'float'
                elif column and _runs_on(last, column):
                    kind = 'open'
                else:
                    kind = 'text'
                blocks.append((kind, '\n'.join(_marked(line, scripts) for line, _ in paragraph)))
                paragraph.clear()

        done, k = set(), 0
        while k < len(page.lines):
            line = page.lines[k]
            k += 1
            table = taken.get(id(line.words[0]))
            if table is not None and all(taken.get(id(w)) == table for w in line.words):
                if table not in done:
                    markdown = table_markdown(tables[table], line_of, lambda w, l: _word(w, l, scripts))
                    if markdown:
                        end_paragraph()
                        blocks.append(('float', markdown))
                        done.add(table)
                if table in done:
                    continue
            if id(line) in labels:
                group = labels[id(line)]
                if line is group.lines[0]:
                    end_paragraph()
                    text = '\n'.join(_marked(l, scripts) for l in group.lines)
                    blocks.append(('labels', _PICTURE_TEXT.format(text) if group.in_picture else text))
                continue
            level = self.heading_level(line)
            if level:
                end_paragraph()
                title, last = line.text, line
                while k < len(page.lines) and self._goes_on(last, page.lines[k]) and id(page.lines[k]) not in labels:
                    last = page.lines[k]
                    title += ('\n' if title.endswith(SOFT_HYPHEN) else ' ') + last.text
                    k += 1
                blocks.append(('heading', '#' * level + ' ' + _joined(title).replace('\n', ' ')))
                continue
            column = _column_of(line, columns)
            if paragraph and self._new_paragraph(paragraph, line, column, page.lines[k] if k < len(page.lines) else None):
                end_paragraph()
            paragraph.append((line, column))
        end_paragraph()
        if page.asides:
            text = '\n'.join(line.text for line in page.asides)
            blocks.append(('float', _PICTURE_TEXT.format(text) if page.pictures else text))
        return _joined('\n\n'.join(_rejoined(blocks))).strip()

    # ---- paragraphs

    def _new_paragraph(self, paragraph, line, column, following):
        last, last_column = paragraph[-1]
        before, text = last.text, line.text
        ended = bool(_ENDED.search(before))
        if not ended and (before.endswith(SOFT_HYPHEN) or text[:1].islower()):
            return False                    # inside a sentence
        step = last.base - line.base
        if step <= 0 or line.x0 > last.x1 + self.body or line.x1 < last.x0 - self.body:   # the next column, or a jump
            return ended
        if abs(last.size - line.size) > .12 * self.body:
            return True
        spacing = step / max(last.size, line.size)
        if spacing > self.spacing + .9 or (spacing > self.spacing + .3 and ended):
            return True
        if CAPTION.match(text) and (ended or spacing > self.spacing + .3):
            return True
        first = paragraph[0][0]
        if _LABEL.match(text) and (ended or _LABEL.match(first.text)) and line.x0 <= first.x0 + .5 * self.body:
            return True
        if column is None or last_column != column:
            return False
        left, right = column
        indent = line.x0 - left
        hanging = len(paragraph) > 1 and first.x0 - left < .5 * self.body and paragraph[1][0].x0 - first.x0 > .6 * self.body
        if hanging:                         # an entry of a list whose further lines are indented
            return line.x0 - first.x0 < .4 * self.body and last.x0 - first.x0 > .4 * self.body
        if indent > .6 * self.body and last.x0 - left < .4 * self.body:
            # Indented after a line at the margin: a first line, unless the next one is indented too.
            return following is None or following.x0 - left < .4 * self.body or not 0 < line.base - following.base < 3 * line.size
        return ended and last.x1 < right - .15 * (right - left) and (text[:1].isupper() or text[:1].isdigit())

    # ---- the labels of figures

    def _figure_labels(self, page, taken):
        """{id(line): group} of runs of short lines: the labels of a figure, the pieces of a formula. Each run is
        one block; in_picture says that it stands among images or drawings."""
        found, run = {}, []

        def end_run():
            if len(run) >= 4:
                group = _Group(list(run), page)
                found.update((id(line), group) for line in run)
            run.clear()

        for line in page.lines:
            in_table = any(id(w) in taken for w in line.words)
            if in_table or self.heading_level(line) or CAPTION.match(line.text) or not self._is_fragment(line):
                end_run()
            else:
                run.append(line)
        end_run()
        return found

    def _is_fragment(self, line):
        text = line.text
        if _LABEL.match(text) or re.search(r'[^\W\d_]{2}[.;,]$', text):
            return False
        numbers = sum(bool(_NUMBER_LIKE.match(w.text)) for w in line.words)
        if numbers * 10 >= 6 * len(line.words) and len(line.words) >= 3 and line.size < .97 * self.body:
            return True
        return len(line.words) <= 6 and line.x1 - line.x0 < .55 * self.text_width


def _runs_on(line, column):
    """A line of running text that fills its column and stops inside a sentence. Not a row of a table or the
    numbers of an axis that happen to be as wide: those have wide gaps between their words or are mostly numbers."""
    left, right = column
    gaps = [b.x0 - a.x1 for a, b in zip(line.words, line.words[1:])]
    return (not _ENDED.search(line.text) and right - .15 * (right - left) <= line.x1 <= right + line.size
            and len(line.words) >= 4 and max(gaps) < line.size
            and sum(bool(_NUMBER_LIKE.match(w.text)) for w in line.words) * 2 < len(line.words))


def _rejoined(blocks):
    """The page's blocks in order, a sentence broken by a table or caption in one piece: where a paragraph's last
    line fills its column and ends inside a sentence (kind open), then come only floats (tables and captions), and
    then text in lower case, that text is the rest of the paragraph and the floats follow it. So a sentence running
    from the foot of a column past a table at the top of the next stays one chunk (every blank line starts one).
    Kinds: text, open (_runs_on), float, labels, heading. Labels (a figure's, or a formula's pieces) keep their
    place and stop a join."""
    out = []
    for kind, text in blocks:
        k = len(out)
        while k and out[k - 1][0] == 'float':
            k -= 1
        if kind in ('text', 'open') and text[:1].islower() and 0 < k < len(out) and out[k - 1][0] == 'open':
            out[k - 1:] = [(kind, out[k - 1][1] + '\n' + text), *out[k:]]
        else:
            out.append((kind, text))
    return [text for _, text in out]


class _Group:
    def __init__(self, lines, page):
        self.lines = lines
        x0, x1 = min(l.x0 for l in lines) - 20, max(l.x1 for l in lines) + 20
        y0, y1 = min(l.base for l in lines) - 20, max(l.base for l in lines) + 20
        near = [p for p in page.pictures if p[0] < x1 and p[2] > x0 and p[1] < y1 and p[3] > y0]
        self.in_picture = len(near) >= 3 or any((p[2] - p[0]) * (p[3] - p[1]) > 2500 for p in near)


def _is_long(line):
    """A line of running text, in any script: Chinese has no spaces between words."""
    return sum(len(w.chars) for w in line.words) >= 20


def _columns(lines, body):
    """[(left, right)] of the page's columns of text."""
    full = sorted((line for line in lines if _is_long(line) and abs(line.size - body) < .3 * body), key=lambda line: line.x0)
    groups = []
    for line in full:
        for group in groups:
            if line.x0 - group[0].x0 < 2.4 * body and line.x0 < statistics.median(l.x1 for l in group):
                group.append(line)
                break
        else:
            groups.append([line])
    columns = []
    for group in groups:
        if len(group) >= 3:
            lefts = collections.Counter(round(line.x0) for line in group)
            required = max(2, .08 * len(group))
            left = min((x for x, count in lefts.items() if count >= required), default=group[0].x0)
            ends = sorted(line.x1 for line in group)
            columns.append((left, ends[int(.85 * (len(ends) - 1))]))
    return columns


def _column_of(line, columns):
    return next((column for column in columns if column[0] - 6 <= line.x0 < column[1]), None)


# ---- text -------------------------------------------------------------------

def _marked(line, scripts):
    text = ' '.join(_word(w, line, scripts) for w in line.words)
    # A footnote sign at the start; as a heading the line would be no text.
    return '\\' + text if text.startswith('#') else text


def _word(word, line, scripts):
    """The word's text with superscripts as <sup>; subscripts stay plain letters and digits."""
    if not scripts:
        return word.text
    out, piece, up = [], [], False

    def end_piece():
        text = ''.join(piece)
        out.append(f'<sup>{text}</sup>' if up and re.search(r'[^\W_]|[*†‡§¶]', text) else text)
        piece.clear()

    base = line.base
    for ch in word.chars:
        small = ch.size < .86 * line.size
        if not small:
            base = ch.base          # the letter it stands at: in the upper part of a fraction, that is not the line's
        raised = small and ch.base > base + .16 * line.size
        if raised != up:
            end_piece()
            up = raised
        piece.append(ch.text)
    end_piece()
    return ''.join(out)


def _joined(text):
    """Words broken at the end of a line in one piece again."""
    text = re.sub(r'(?<=\w)' + SOFT_HYPHEN + r'[\n ]?(?=[^\W\d_]*[a-zäöüß])', '', text)
    return text.replace(SOFT_HYPHEN, '-')
