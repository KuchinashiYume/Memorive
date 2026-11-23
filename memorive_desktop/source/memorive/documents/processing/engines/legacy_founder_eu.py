"""Recover audited embedded glyphs before the existing PDF converter.

COMPATIBILITY (兼容): for papers whose PDF was made with such fonts; pymupdf_engine.py opens every PDF
through open_text_pdf.

Some legacy PDFs render correct Latin glyphs but map them to unrelated Han in
ToUnicode. Bind recovery to the embedded font SHA, Identity CID/GID mapping and
the observed old Unicode. Never replace Han strings in extracted paragraphs or
write back to the source PDF. The glyph audit covers 166 visible glyphs.
The recovery also binds legacy Type1 symbol programs, including a range dash whose
incorrect Unicode was a valid Latin e. Unknown mappings remain unmodified.
"""
from __future__ import annotations

from contextlib import contextmanager
from collections import Counter
import hashlib
import re

from memorive.documents.processing.engines.legacy_font_tables import (
    FOUNDER_EU_GLYPHS as FONT_GLYPHS, TYPE1_NAMES as _TYPE1_NAMES, TYPE1_RULES as _TYPE1_RULES)


def _type1_encoding(document, xref):
    kind, value = document.xref_get_key(xref, 'Encoding')
    if kind == 'name':
        return value
    if kind != 'xref':
        return None
    encoding = int(value.split()[0])
    if document.xref_get_key(encoding, 'BaseEncoding')[0] != 'null':
        return None
    kind, value = document.xref_get_key(encoding, 'Differences')
    if kind != 'array':
        return None
    tokens = re.findall(r'/[^\s\[\]/]+|\d+', value)
    return tuple(token if token.startswith('/') else int(token) for token in tokens)


def _font_plan(document, xref, observed):
    digest = hashlib.sha256(document.extract_font(xref)[3]).hexdigest()
    rules = FONT_GLYPHS.get(digest)
    simple = _TYPE1_RULES.get(digest)
    codes = None
    if simple:
        if (document.xref_get_key(xref, 'Subtype') != ('name', '/Type1')
                or _type1_encoding(document, xref) != simple['encoding']):
            return None
        rules = {gid: (old, text) for gid, (_, old, text) in simple['glyphs'].items()}
        codes = {gid: code for gid, (code, _, _) in simple['glyphs'].items()}
    if not rules or not observed:
        return None
    if not simple:
        if document.xref_get_key(xref, 'Encoding') != ('name', '/Identity-H'):
            return None
        descendants = document.xref_get_key(xref, 'DescendantFonts')
        match = re.fullmatch(r'\[\s*(\d+) 0 R\s*\]', descendants[1])
        if not match or document.xref_get_key(int(match[1]), 'CIDToGIDMap') != ('name', '/Identity'):
            return None
    for cp, gid in observed:
        if gid not in rules or cp not in (rules[gid][0], ord(rules[gid][1])):
            return None
    if all(cp == ord(rules[gid][1]) for cp, gid in observed):
        return None
    # All used codes are covered. Keep mappings for every audited glyph in this
    # program so the plan is not tied to a paper title or its page coordinates.
    width = 2 if simple else 4
    pairs = [f'<{(codes[gid] if simple else gid):0{width}X}> <{text.encode("utf-16-be").hex().upper()}>'
             for gid, (_, text) in sorted(rules.items())]
    cmap = ('/CIDInit /ProcSet findresource begin\n12 dict begin\nbegincmap\n'
            '/CIDSystemInfo << /Registry (Adobe) /Ordering (UCS) /Supplement 0 >> def\n'
            '/CMapName /MemoAuditedEU def\n/CMapType 2 def\n'
            + ('1 begincodespacerange\n<00> <FF>\nendcodespacerange\n' if simple else
               '1 begincodespacerange\n<0000> <FFFF>\nendcodespacerange\n')
            + f'{len(pairs)} beginbfchar\n' + '\n'.join(pairs)
            + '\nendbfchar\nendcmap\nCMapName currentdict /CMap defineresource pop\nend\nend\n')
    return digest, cmap.encode('ascii'), rules


def orient_recovered_pages(document, recovered_pages):
    """Orient sideways horizontal text for the existing Layout parser.

    Only an unambiguous majority of horizontal-writing glyphs establishes a
    cardinal direction. True vertical writing is excluded. Preserve physical
    page numbers and record the transform; the caller owns this in-memory copy.
    """
    receipts = []
    directions = {(1, 0): 0, (0, -1): 90, (-1, 0): 180, (0, 1): 270}
    for number in sorted(recovered_pages):
        page = document[number - 1]
        counts = Counter()
        for span in page.get_texttrace():
            if span.get('wmode', 0) != 0:
                continue
            direction = tuple(round(v, 3) for v in span['dir'])
            if direction in directions:
                counts[directions[direction]] += sum(not chr(cp).isspace() for cp, *_ in span['chars'])
        if not counts:
            continue
        angle, count = counts.most_common(1)[0]
        if angle == 0 or count <= sum(counts.values()) - count:
            continue
        page.set_rotation(angle)
        matrix = list(page.rotation_matrix)
        page.remove_rotation()
        receipts.append({'page_number': number, 'method': 'PDF_NATIVE_TEXT_ORIENTATION',
            'clockwise_degrees': angle, 'source_to_text_matrix': matrix,
            'direction_glyph_counts': dict(counts)})
    return receipts


@contextmanager
def open_text_pdf(path):
    """Yield a private text document and recovery receipts; source stays read-only."""
    import pymupdf

    document = pymupdf.open(path)
    try:
        observed, by_page, names = {}, {}, {}
        for number, page in enumerate(document, 1):
            fonts = {}
            for row in page.get_fonts(full=True):
                name = row[3].split('+', 1)[-1]
                if re.fullmatch(r'EU-[A-Z0-9]+', name) or name in _TYPE1_NAMES:
                    fonts.setdefault(name, set()).add(row[0])
            # Native text tracing runs the entire page, including scan images.
            # With no audited font resource there is nothing this recovery can
            # change; avoid that work before OCR and during task restart.
            if not fonts:
                continue
            for span in page.get_texttrace():
                name = span['font'].split('+', 1)[-1]
                refs = fonts.get(name, set())
                if len(refs) != 1:
                    continue  # Ambiguous resources cannot identify the font.
                xref = next(iter(refs))
                chars = [(cp, gid) for cp, gid, *_ in span['chars']]
                observed.setdefault(xref, set()).update(chars)
                by_page.setdefault((number, xref), []).extend(chars)
                names[xref] = name
        plans = {xref: plan for xref, chars in observed.items()
                 if (plan := _font_plan(document, xref, chars)) is not None}
        receipts = []
        if plans:
            for xref, (digest, cmap, rules) in plans.items():
                stream = document.get_new_xref()
                document.update_object(stream, '<< >>')
                document.update_stream(stream, cmap)
                document.xref_set_key(xref, 'ToUnicode', f'{stream} 0 R')
                for (number, font), chars in by_page.items():
                    if font == xref:
                        receipts.append({'page_number': number,
                            'method': 'PDF_AUDITED_FONT_UNICODE_RECOVERY',
                            'font_name': names[xref], 'font_sha256': digest,
                            'requires_layout': digest in FONT_GLYPHS,
                            'recovered_characters': sum(cp != ord(rules[gid][1]) for cp, gid in chars),
                            'glyph_pairs_sha256': hashlib.sha256(repr(sorted(set(chars))).encode()).hexdigest()})
            # Reopen only in memory to invalidate the library's cached font maps.
            data = document.tobytes()
            document.close()
            document = pymupdf.open(stream=data, filetype='pdf')
            for page in document:
                resources = {row[3].split('+', 1)[-1]: row[0] for row in page.get_fonts(full=True)}
                for span in page.get_texttrace():
                    xref = resources.get(span['font'].split('+', 1)[-1])
                    if xref in plans:
                        rules = plans[xref][2]
                        for cp, gid, *_ in span['chars']:
                            if gid not in rules or cp != ord(rules[gid][1]):
                                raise RuntimeError('AUDITED_FONT_UNICODE_ROUNDTRIP_MISMATCH')
        yield document, receipts
    finally:
        document.close()
