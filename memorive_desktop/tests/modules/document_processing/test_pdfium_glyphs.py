"""What the characters of fonts without a usable text map become (engines/pdfium/glyphs.py).

A wrong character with nothing to show for it is the worst that can happen to a value: a plus-minus sign read
as 6, a minus read as j. So a glyph is either known or U+FFFD.
"""
from __future__ import annotations

import pytest

from memorive.platform.pdf import old_font_tables as tables
from memorive.platform.pdf import glyphs as glyphs_module
from memorive.documents.processing.engines.pdfium import read_markdown
from tests.modules.document_processing.made_pdf import MadePdf

ENGLISH = ('the contact angle of every sample was measured three times at room temperature and the mean of the three runs is '
           'given here the spread between the runs stayed below two degrees in all of the samples that were prepared for this '
           'study so it is left out below and the values that remain are those of the second series of measurements ')


def unmapped(pdf, base, codes):
    """A font whose PDF says nothing about its codes: its glyphs have names of their own."""
    return pdf.font(base, names={**{code: f'C{code}' for code in codes}, 32: 'space'})


def glyphs(*codes):
    """The codes and a space after them: PDFium leaves out a text of one glyph that draws nothing, as these do."""
    return bytes(codes) + b' '


def convert(pdf, tmp_path):
    return read_markdown(pdf.save(tmp_path / 'made.pdf'))


def program_digest(pdf, tmp_path, name):
    """The SHA-256 of the program PDFium uses for a font of a made-up PDF."""
    import pypdfium2
    import pypdfium2.raw as c
    document = pypdfium2.PdfDocument(pdf.save(tmp_path / 'digest.pdf'))
    textpage = document[0].get_textpage()
    texts = [c.FPDFText_GetTextObject(textpage.raw, i) for i in range(textpage.count_chars())]
    reader = glyphs_module.Glyphs()
    digest = next(h.digest for h in (reader.handle(text) for text in texts if text) if h.name == name)
    document.close()
    return digest


# ---- fonts nothing is known about

def test_a_symbol_font_without_a_map_gives_gaps_and_no_wrong_signs(tmp_path):
    pdf = MadePdf()
    page = pdf.page()
    page.text(72, 700, 'The value was 88', 11)
    page.text(160, 700, glyphs(54), 11, unmapped(pdf, 'AdvMadeUp', [54]))
    page.text(174, 700, '1.5 percent of all.', 11)
    document = convert(pdf, tmp_path)
    assert document.markdown[0].replace(' ', '') == 'Thevaluewas88�1.5percentofall.'
    assert document.glyphs.unknown == {'AdvMadeUp'} and document.pages[0].unknown_glyphs == 1


def test_a_private_use_character_of_an_unknown_font_is_a_gap(tmp_path):
    pdf = MadePdf()
    page = pdf.page()
    page.text(72, 700, b'a', 11, pdf.font('MadeUp', text_map={97: ''}))
    page.text(80, 700, 'ows of words', 11)
    assert convert(pdf, tmp_path).markdown[0].startswith('�')


def test_a_character_beyond_the_basic_plane_is_whole(tmp_path):
    """Letters of mathematics come as two halves; half a character cannot be written to a file."""
    pdf = MadePdf()
    page = pdf.page()
    page.text(72, 700, b'a', 11, pdf.font('MadeUp', text_map={97: '\U0001d465'}))
    page.text(84, 700, 'is the angle.', 11)
    text = convert(pdf, tmp_path).markdown[0]
    assert text.startswith('\U0001d465') and text.encode('utf-8')


def test_ligatures_are_written_as_their_letters(tmp_path):
    pdf = MadePdf()
    page = pdf.page()
    page.text(72, 700, b'a', 11, pdf.font('MadeUp', text_map={97: 'ﬁ'}))
    page.text(78, 700, 'ndings', 11)
    assert 'findings' in convert(pdf, tmp_path).markdown[0]


# ---- text fonts of before text maps

def set_paragraph(page, font, codes):
    for k in range(0, len(codes), 60):
        page.text(72, 760 - 14 * (k // 60), bytes(codes[k:k + 60]), 11, font)


def test_a_font_that_reads_as_language_follows_standard_encoding(tmp_path):
    pdf = MadePdf()
    font = unmapped(pdf, 'AdvText', [*range(97, 123), 0xAE, 0xB1, 32])
    codes = [ord(ch) for ch in ENGLISH] + [99, 111, 110, 0xAE, 110, 101, 100, 32, 0xB1]        # "con\xaened", an en dash
    set_paragraph(pdf.page(), font, codes)
    document = convert(pdf, tmp_path)
    assert 'the contact angle of every sample' in document.markdown[0] and 'confined' in document.markdown[0]
    assert document.glyphs.assumed == {'AdvText'}


def test_codes_standard_encoding_does_not_define_are_gaps(tmp_path):
    pdf = MadePdf()
    font = unmapped(pdf, 'AdvText', [*range(97, 123), 0x80, 0xB0, 0xD5, 0xE4])
    set_paragraph(pdf.page(), font, [ord(ch) for ch in ENGLISH] + [0x80, 0xB0, 0xD5, 0xE4, 32])
    document = convert(pdf, tmp_path)
    assert 'the contact angle' in document.markdown[0] and document.pages[0].unknown_glyphs == 4


def test_a_mapped_character_of_such_a_font_stays_what_the_map_says(tmp_path):
    """Its number is a Unicode one already: read as a code of StandardEncoding, an A with an acute is an accent."""
    pdf = MadePdf()
    name = sorted(tables.TYPE1_NAMES)[0]                # all characters of these fonts wait for the decision
    font = pdf.font(name, names={**{code: f'C{code}' for code in (*range(97, 123), 0xC1)}, 32: 'space'}, text_map={0xC1: 'Á'})
    set_paragraph(pdf.page(), font, [ord(ch) for ch in ENGLISH] + [0xC1, 32])
    document = convert(pdf, tmp_path)
    assert document.glyphs.assumed == {name} and document.markdown[0].endswith('Á')


SCRAMBLED = str.maketrans('abcdefghijklmnopqrstuvwxyz', 'qwxzjkvbpygufmcdlhrsnoitae')


@pytest.mark.parametrize('beside_an_ordinary_one', [False, True])
def test_a_font_whose_codes_were_dealt_out_anew_is_not_read_as_words(tmp_path, beside_an_ordinary_one):
    pdf = MadePdf()
    if beside_an_ordinary_one:
        set_paragraph(pdf.page(), unmapped(pdf, 'AdvText', range(97, 123)), ENGLISH.encode())
    set_paragraph(pdf.page(), unmapped(pdf, 'AdvOther', range(97, 123)), (ENGLISH * 2).translate(SCRAMBLED).encode())
    document = convert(pdf, tmp_path)
    assert document.glyphs.unknown == {'AdvOther'} and document.glyphs.assumed == ({'AdvText'} if beside_an_ordinary_one else set())
    assert not any(ch.isalpha() for ch in document.markdown[-1])


def test_few_letters_are_read_beside_text_and_a_symbol_font_of_as_many_codes_is_not(tmp_path):
    """Headings and captions have too few letters to be judged alone."""
    pdf = MadePdf()
    caption = 'the number of species in the hotspots of the globe'
    page = pdf.page()
    page.text(72, 780, caption.encode(), 11, unmapped(pdf, 'AdvCaption', range(97, 123)))
    page.text(72, 760, b'abcdefghijklmnop', 11, unmapped(pdf, 'AdvPi', range(97, 123)))
    alone = convert(pdf, tmp_path)
    assert alone.glyphs.unknown == {'AdvCaption', 'AdvPi'}
    set_paragraph(pdf.page(), unmapped(pdf, 'AdvText', range(97, 123)), ENGLISH.encode())
    document = convert(pdf, tmp_path)
    assert document.glyphs.assumed == {'AdvText', 'AdvCaption'} and document.glyphs.unknown == {'AdvPi'}
    assert caption in document.markdown[0]


@pytest.mark.parametrize('name', ['CMSY7', 'CMEX10', 'CMMI10'])
def test_the_name_of_a_tex_font_says_nothing_about_its_codes(tmp_path, name):
    """Programs that make PDFs deal out the codes anew, from 2 on, and keep the name: code 2 of CMSY7 was the
    ring of a copyright sign, where TeX has the multiplication sign."""
    pdf = MadePdf()
    page = pdf.page()
    page.text(72, 700, 'It was 88', 11)
    page.text(130, 700, glyphs(2, 3, 14), 11, unmapped(pdf, name, [2, 3, 14]))
    document = convert(pdf, tmp_path)
    assert document.pages[0].unknown_glyphs == 3 and document.glyphs.unknown == {name}


# ---- fonts of the audited tables

@pytest.fixture
def audited(monkeypatch, tmp_path):
    """Make the program PDFium uses for a font of this PDF one of the tables'."""
    def add(pdf, name, table, entry):
        monkeypatch.setitem(getattr(glyphs_module, table), program_digest(pdf, tmp_path, name), entry)
        monkeypatch.setattr(glyphs_module, '_AUDITED_NAMES', glyphs_module._AUDITED_NAMES | {name})
    return add


def test_a_font_of_the_table_shows_what_the_table_says(tmp_path, audited):
    pdf = MadePdf()
    page = pdf.page()
    page.text(72, 700, 'It was 88', 11)
    page.text(120, 700, glyphs(54), 11, unmapped(pdf, 'AdvMadeUp', [54]))
    page.text(134, 700, '1.5 of all.', 11)
    audited(pdf, 'AdvMadeUp', 'TYPE1_RULES', {'encoding': None, 'glyphs': {1: (54, 65533, '±')}})
    document = convert(pdf, tmp_path)
    assert '±' in document.markdown[0] and document.glyphs.exact == {'AdvMadeUp'} and document.glyphs.recovered == 1


def test_the_table_also_corrects_a_wrong_map(tmp_path, audited):
    pdf = MadePdf()
    page = pdf.page()
    page.text(72, 700, 'From 1', 11)
    page.text(105, 700, b'e', 11, pdf.font('AdvMadeUp', text_map={101: 'e'}))
    page.text(112, 700, '3 degrees.', 11)
    audited(pdf, 'AdvMadeUp', 'TYPE1_RULES', {'encoding': '/WinAnsiEncoding', 'glyphs': {1: (101, 101, '–')}})
    assert '1–3' in convert(pdf, tmp_path).markdown[0].replace(' ', '')


def test_a_code_outside_the_table_says_the_table_does_not_fit(tmp_path, audited):
    """The same program can be embedded with another encoding; then its codes mean something else."""
    pdf = MadePdf()
    page = pdf.page()
    page.text(72, 700, 'It was 88', 11)
    page.text(120, 700, glyphs(54, 55), 11, unmapped(pdf, 'AdvMadeUp', [54, 55]))
    audited(pdf, 'AdvMadeUp', 'TYPE1_RULES', {'encoding': None, 'glyphs': {1: (54, 65533, '±')}})
    document = convert(pdf, tmp_path)
    assert '±' not in document.markdown[0] and document.pages[0].unknown_glyphs == 2


def test_a_known_private_use_ligature_is_its_letters(tmp_path, audited):
    pdf = MadePdf()
    page = pdf.page()
    page.text(72, 700, b'a', 11, pdf.font('MadeLigatures', text_map={97: ''}))
    page.text(79, 700, 'ow', 11)
    audited(pdf, 'MadeLigatures', 'PUA_LIGATURES', {(0xE104, 1): 'fl'})
    assert 'flow' in convert(pdf, tmp_path).markdown[0]


def test_han_of_a_founder_eu_font_is_corrected_by_the_table(tmp_path, audited):
    pdf = MadePdf()
    page = pdf.page()
    page.text(72, 700, b'ab', 11, pdf.font('EU-BZ', names={97: 'x1', 98: 'x2'}, text_map={97: '云', 98: '围'}))
    audited(pdf, 'EU-BZ', 'FOUNDER_EU_GLYPHS', {1: (0x4E91, 'F'), 2: (0x56F4, '0')})
    document = convert(pdf, tmp_path)
    assert document.markdown[0] == 'F0' and not document.glyphs.conflicts


def test_han_of_an_unknown_founder_eu_font_marks_the_page(tmp_path):
    pdf = MadePdf()
    pdf.page().text(72, 700, 'An ordinary page.', 11)
    pdf.page().text(72, 700, b'ab', 11, pdf.font('EU-BZ', names={97: 'x1', 98: 'x2'}, text_map={97: '云', 98: '围'}))
    assert dict(convert(pdf, tmp_path).glyphs.conflicts) == {2: {'EU-BZ': 2}}


@pytest.mark.parametrize('name', ['TYPE1_RULES', 'FOUNDER_EU_GLYPHS', 'PUA_LIGATURES'])
def test_no_table_gives_one_code_two_meanings(name):
    """PDFium tells a code, not a glyph, so a code must show one thing."""
    for program in getattr(tables, name):
        if name == 'TYPE1_RULES':
            used = {code for code, _, _ in tables.TYPE1_RULES[program]['glyphs'].values()}
        elif name == 'FOUNDER_EU_GLYPHS':
            used = {given for given, _ in tables.FOUNDER_EU_GLYPHS[program].values()}
        else:
            used = {given for given, _ in tables.PUA_LIGATURES[program]}
        assert glyphs_module._audited(program, used), program


def test_every_symbol_program_has_its_signs():
    for program in {key[0] for key in tables.SYMBOL_GLYPHS}:
        codes = {code: text for (p, code, _, _), text in tables.SYMBOL_GLYPHS.items() if p == program}
        assert glyphs_module._audited(program, set(codes)) == codes


# ---- what a page says about itself

def test_letters_mapped_to_blanks_are_seen(tmp_path):
    pdf = MadePdf()
    page = pdf.page()
    font = pdf.font('MadeBlank', text_map={n: ' ' if chr(n) in 'iWaMl' else chr(n) for n in range(32, 127)})
    page.text(72, 700, b'xixWxaxMxlx', 11, font)
    assert len(convert(pdf, tmp_path).pages[0].inked_blanks['MadeBlank']) >= 3


def test_ordinary_spaces_are_no_inked_blanks(tmp_path):
    pdf = MadePdf()
    pdf.page().text(72, 700, 'Some words with spaces between them', 11)
    assert not convert(pdf, tmp_path).pages[0].inked_blanks


def test_an_invisible_layer_under_a_scan_is_seen(tmp_path):
    pdf = MadePdf()
    page = pdf.page()
    page.image(0, 0, 595, 842)
    page.text(72, 700, 'Words that an OCR program left under the picture', 11, invisible=True)
    page = convert(pdf, tmp_path).pages[0]
    assert page.hidden == page.chars > 0 and page.image_share > .95
