"""The PDF reader on PDFium: fonts without a text map, many pages, threads, blocks, XMP.

test_pdf_reading.py has what each part of the app reads; here are the things the library itself brings with it.
"""
from __future__ import annotations

import hashlib
import zlib
from concurrent.futures import ThreadPoolExecutor

import pytest

from memorive.platform.pdf import PdfUnreadable, open_pdf
from memorive.platform.pdf.native import REOPEN_AFTER
from memorive.platform.pdf.reader import _xmp
from tests.modules.document_processing.made_pdf import MadePdf


def made(*pages):
    pdf = MadePdf()
    for lines in pages:
        pdf.page().lines(72, 700, lines)
    return pdf


def test_a_character_without_a_text_map_is_a_gap_and_no_wrong_sign(tmp_path):
    """Read as it comes it would be the font's own code: a plus-minus sign read as 6."""
    pdf = MadePdf()
    page = pdf.page()
    page.text(72, 700, 'It was 88', 11)
    page.text(120, 700, bytes([54]) + b' ', 11, pdf.font('AdvMadeUp', names={54: 'C54', 32: 'space'}))
    page.text(134, 700, '1.5 of all.', 11)
    with open_pdf(pdf.data()) as reader:
        assert reader.text(1).replace(' ', '') == 'Itwas88�1.5ofall.\n'


def test_a_hyphen_at_the_end_of_a_line_stays_with_its_line():
    pdf = MadePdf()
    page = pdf.page()
    page.text(72, 700, 'The instru-', 11, pdf.font('Helvetica', text_map={**{n: chr(n) for n in range(32, 127)}, 45: '­'}))
    page.text(72, 686, 'mental noise', 11)
    with open_pdf(pdf.data()) as reader:
        assert reader.text(1) == 'The instru-\nmental noise\n'


def test_pages_after_the_document_was_opened_again(tmp_path):
    count = 3 * REOPEN_AFTER + 1
    path = made(*[[f'Page {n} holds {n}.5 only.'] for n in range(1, count + 1)]).save(tmp_path / 'many.pdf')
    for source in (path, path.read_bytes()):
        with open_pdf(source) as reader:
            assert [reader.text(n) for n in range(1, count + 1)] == [f'Page {n} holds {n}.5 only.\n' for n in range(1, count + 1)]
            assert reader.text(1).startswith('Page 1 ')


def test_the_reader_lets_go_of_the_file(tmp_path):
    path = made(['Some words.']).save(tmp_path / 'made.pdf')
    with open_pdf(path) as reader:
        reader.png(1)
    path.unlink()


def test_several_threads_may_read_at_once(tmp_path):
    """PDFium itself may be called by one thread at a time only."""
    files = [made(*[[f'File {k} page {n}.'] for n in (1, 2, 3)]).save(tmp_path / f'{k}.pdf') for k in range(6)]

    def read(k):
        with open_pdf(files[k]) as reader:
            return [reader.text(n) for n in (1, 2, 3)], len(reader.png(2, dpi=72)) > 100, reader.page_count

    with ThreadPoolExecutor(6) as pool:
        found = list(pool.map(read, [k for _ in range(5) for k in range(6)]))
    assert found == [([f'File {k} page {n}.\n' for n in (1, 2, 3)], True, 3) for _ in range(5) for k in range(6)]


def test_lines_of_a_paragraph_are_one_block_and_a_gap_starts_the_next():
    pdf = MadePdf()
    page = pdf.page()
    page.lines(72, 700, ['The first paragraph has', 'two lines of words.'])
    page.lines(72, 600, ['The second has one.'])
    with open_pdf(pdf.data()) as reader:
        assert reader.text_lines(1) == [(0, ['The first paragraph has', 'two lines of words.']), (1, ['The second has one.'])]
        [first, second] = reader.text_blocks(1)
    assert first[2] == 'The first paragraph has\ntwo lines of words.\n' and second[0] == 1
    assert first[1][0] == pytest.approx(72, abs=2) and first[1][1] < first[1][3] < second[1][1]
    assert second[1][3] == pytest.approx(842 - 600 + 2.75, abs=2)


@pytest.mark.parametrize('rotate', [0, 90, 180, 270])
def test_a_sideways_text_keeps_its_place_on_the_page(rotate):
    pdf = MadePdf()
    pdf.page(size=(500, 800), rotate=rotate).text(100, 200, 'Upwards', 20, up=(0, 1))
    with open_pdf(pdf.data()) as reader:
        [(number, box, text)] = reader.text_blocks(1)
        page = reader.box(1)
        shown = reader.shown_box(1, box)
    assert (number, text) == (0, 'Upwards\n') and page.rotation == rotate
    assert box[0] == pytest.approx(80, abs=6) and box[2] == pytest.approx(105, abs=6)
    assert box[3] == pytest.approx(600, abs=3) and box[1] < box[3]
    assert 0 <= shown[0] < shown[2] <= page.width and 0 <= shown[1] < shown[3] <= page.height


def test_damaged_files_say_so():
    for data in (b'', b'not a PDF', b'%PDF-1.7 and nothing more'):
        with pytest.raises(PdfUnreadable):
            open_pdf(data)


# ── XMP ──

META = b'<x:xmpmeta xmlns:x="adobe:ns:meta/"><prism:doi>10.1234/made</prism:doi></x:xmpmeta>'


def stream(number, dictionary, data, packed=False):
    data = zlib.compress(data) if packed else data
    filters = b'/Filter/FlateDecode' if packed else b''
    return b'%d 0 obj\n<<%s%s/Length %d>>\nstream\n' % (number, dictionary, filters, len(data)) + data + b'\nendstream\nendobj\n'


@pytest.mark.parametrize('packed', [False, True])
def test_the_xmp_is_the_one_the_catalog_names(packed):
    of_a_picture = stream(4, b'/Type/Metadata/Subtype/XML', META.replace(b'10.1234/made', b'10.9999/picture'))
    catalog = b'1 0 obj\n<</Type/Catalog/Names<</Dests 3 0 R>>/Metadata 9 0 R/Pages 2 0 R>>\nendobj\n'
    data = b'%PDF-1.7\n' + catalog + stream(9, b'/Type/Metadata/Subtype/XML', META, packed) + of_a_picture
    assert '10.1234/made' in _xmp(data) and 'picture' not in _xmp(data)


def test_the_catalog_may_lie_in_an_object_stream():
    packed = stream(5, b'/Type/ObjStm/N 1/First 4', b'1 0 <</Type/Catalog/Metadata 9 0 R/Pages 2 0 R>>', packed=True)
    data = b'%PDF-1.7\n' + packed + stream(9, b'/Type/Metadata/Subtype/XML', META, packed=True)
    assert '10.1234/made' in _xmp(data)


def rc4(key, data):
    box, j, out = list(range(256)), 0, bytearray()
    for i in range(256):
        j = (j + box[i] + key[i % len(key)]) % 256
        box[i], box[j] = box[j], box[i]
    i = j = 0
    for byte in data:
        i = (i + 1) % 256
        j = (j + box[i]) % 256
        box[i], box[j] = box[j], box[i]
        out.append(byte ^ box[(box[i] + box[j]) % 256])
    return bytes(out)


def encrypted(password):
    """One empty page and META, encrypted with the standard handler (40 bit); the password is the reader's."""
    pad = bytes.fromhex('28BF4E5E4E758A4164004E56FFFA01082E2E00B6D0683E802F0CA9FE6453697A')
    ident, rights, user = b'0123456789abcdef', (-4).to_bytes(4, 'little', signed=True), (password + pad)[:32]
    owner = rc4(hashlib.md5((b'owner' + pad)[:32]).digest()[:5], user)
    key = hashlib.md5(user + owner + rights + ident).digest()[:5]
    meta = rc4(hashlib.md5(key + b'\x04\0\0' + b'\0\0').digest()[:10], META)
    objects = [b'1 0 obj\n<</Type/Catalog/Pages 2 0 R/Metadata 4 0 R>>\nendobj\n',
               b'2 0 obj\n<</Type/Pages/Kids[3 0 R]/Count 1>>\nendobj\n',
               b'3 0 obj\n<</Type/Page/Parent 2 0 R/MediaBox[0 0 200 200]>>\nendobj\n',
               stream(4, b'/Type/Metadata/Subtype/XML', meta),
               b'5 0 obj\n<</Filter/Standard/V 1/R 2/P -4/O<%s>/U<%s>>>\nendobj\n'
               % (owner.hex().encode(), rc4(key, pad).hex().encode())]
    data, places = b'%PDF-1.4\n', []
    for text in objects:
        places.append(len(data))
        data += text
    table = b'xref\n0 6\n0000000000 65535 f \n' + b''.join(b'%010d 00000 n \n' % place for place in places)
    trailer = b'trailer\n<</Size 6/Root 1 0 R/Encrypt 5 0 R/ID[<%s><%s>]>>\n' % ((ident.hex().encode(),) * 2)
    return data + table + trailer + b'startxref\n%d\n%%%%EOF\n' % len(data)


def test_the_xmp_of_a_file_that_is_encrypted_and_needs_no_password():
    with open_pdf(encrypted(b'')) as pdf:
        assert (pdf.locked, pdf.page_count) == (False, 1) and pdf.xmp() == META.decode()
    with open_pdf(encrypted(b'secret')) as pdf:
        assert pdf.locked and pdf.xmp() == ''


def test_no_xmp_and_a_broken_one_are_empty():
    assert _xmp(made(['Some words.']).data()) == ''
    broken = b'9 0 obj\n<</Type/Metadata/Filter/FlateDecode/Length 5>>\nstream\nxxxxx\nendstream\nendobj\n'
    assert _xmp(b'1 0 obj\n<</Type/Catalog/Metadata 9 0 R>>\nendobj\n' + broken) == ''
    assert _xmp(b'1 0 obj\n<</Type/Catalog/Metadata 9 0 R>>\nendobj\n') == ''
