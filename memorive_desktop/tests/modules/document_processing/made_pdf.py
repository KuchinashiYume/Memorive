"""Writes small PDFs for the tests, byte by byte, so that a test decides what each font says and where each word
stands. No PDF library is needed.

    pdf = MadePdf()
    page = pdf.page()
    page.text(72, 700, 'Some words', size=11)
    pdf.save(path)

    text_pdf(path, 'a page of one line', ['a page', 'of two lines'])
"""
from __future__ import annotations

import zlib

HELVETICA = '<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>'
BOLD = '<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>'
WIDTHS = {' ': 278, '!': 278, '(': 333, ')': 333, ',': 278, '-': 333, '.': 278, '/': 278, ':': 278, '[': 278, ']': 278,
          'f': 278, 'i': 222, 'j': 222, 'l': 222, 'r': 333, 's': 500, 't': 278, 'c': 500, 'k': 500, 'v': 500, 'x': 500,
          'y': 500, 'z': 500, 'm': 833, 'w': 722, 'I': 278, 'M': 833, 'W': 944}


def width(text, size):
    """About how wide Helvetica sets a text."""
    return sum(WIDTHS.get(ch, 667 if ch.isupper() else 556) for ch in text) * size / 1000


class MadePage:
    def __init__(self, pdf, size, rotate):
        self.pdf, self.size, self.rotate = pdf, size, rotate
        self.content, self.fonts, self.images = [], {}, {}

    def text(self, x, y, text, size=11, font=HELVETICA, up=(1, 0), invisible=False):
        """Set a text at (x, y). up: the direction the line runs in, (0, 1) for a line going upwards."""
        raw = text
        if isinstance(text, str):
            try:
                raw = text.encode('cp1252')
            except UnicodeEncodeError:              # Chinese and the like: a font of these characters
                letters = sorted(set(text))
                raw = bytes(33 + letters.index(letter) for letter in text)
                font = self.pdf.font(names={33 + n: f'x{n}' for n in range(len(letters))},
                                     text_map={33 + n: letter for n, letter in enumerate(letters)})
        name = self.fonts.setdefault(font, f'F{len(self.fonts) + 1}')
        a, b = up
        mode = '3 Tr ' if invisible else '0 Tr '
        self.content.append(f'BT /{name} 1 Tf {mode}{size * a} {size * b} {-size * b} {size * a} {x} {y} Tm '
                            f'<{raw.hex()}> Tj ET')
        return x + width(text, size) if isinstance(text, str) else x

    def lines(self, x, y, texts, size=11, step=1.2, font=HELVETICA):
        """Set lines one under the other; returns the y under the last one."""
        for text in texts:
            self.text(x, y, text, size, font)
            y -= step * size
        return y

    def rule(self, x0, x1, y):
        self.content.append(f'{x0} {y} {x1 - x0} 0.6 re f')

    def box(self, x0, y0, x1, y1):
        self.content.append(f'0.8 g {x0} {y0} {x1 - x0} {y1 - y0} re f 0 g')

    def image(self, x0, y0, x1, y1):
        """A grey picture."""
        name = f'Im{len(self.images) + 1}'
        self.images[name] = self.pdf.stream(bytes(range(0, 256, 16)) * 1, '/Type /XObject /Subtype /Image /Width 4 /Height 4 '
                                                                         '/ColorSpace /DeviceGray /BitsPerComponent 8')
        self.content.append(f'q {x1 - x0} 0 0 {y1 - y0} {x0} {y0} cm /{name} Do Q')


class MadePdf:
    def __init__(self):
        self.objects = [None, None]          # the catalog and the page tree, written last
        self.pages = []
        self.title, self.xmp = None, None
        self.locked = False                  # it asks for a password, and no password opens it

    def page(self, size=(595, 842), rotate=0):
        page = MadePage(self, size, rotate)
        self.pages.append(page)
        return page

    def add(self, body):
        """Add an object; returns its reference."""
        self.objects.append(body if isinstance(body, bytes) else body.encode('latin-1'))
        return f'{len(self.objects)} 0 R'

    def stream(self, data, entries=''):
        packed = zlib.compress(data)
        return self.add(f'<< /Length {len(packed)} /Filter /FlateDecode {entries} >>\nstream\n'.encode('latin-1')
                        + packed + b'\nendstream')

    def to_unicode(self, table):
        """A text map {code: text} for a simple font."""
        rows = '\n'.join(f'<{code:02X}> <{text.encode("utf-16-be").hex()}>' for code, text in table.items())
        return self.stream(('/CIDInit /ProcSet findresource begin 12 dict begin begincmap /CMapName /Made def /CMapType 2 def '
                            f'1 begincodespacerange <00> <FF> endcodespacerange {len(table)} beginbfchar\n{rows}\n'
                            'endbfchar endcmap CMapName currentdict /CMap defineresource pop end end').encode())

    def font(self, base='Helvetica', names=None, text_map=None, encoding='/WinAnsiEncoding'):
        """A font: names = {code: glyph name} of its own encoding, text_map = {code: text}."""
        if names:
            parts = ' '.join(f'{code} /{name}' for code, name in sorted(names.items()))
            encoding = f'<< /Type /Encoding /Differences [{parts}] >>'
        mapped = f' /ToUnicode {self.to_unicode(text_map)}' if text_map else ''
        widths = ' '.join(['556'] * 256)        # without widths PDFium leaves out glyphs it has no shape for
        about = self.add(f'<< /Type /FontDescriptor /FontName /{base} /Flags 4 /FontBBox [0 -200 1000 800] /ItalicAngle 0 '
                         '/Ascent 800 /Descent -200 /CapHeight 700 /StemV 80 >>')
        return (f'<< /Type /Font /Subtype /Type1 /BaseFont /{base} /Encoding {encoding}{mapped} /FirstChar 0 /LastChar 255 '
                f'/Widths [{widths}] /FontDescriptor {about} >>')

    def data(self) -> bytes:
        kids = []
        for page in self.pages:
            content = self.stream('\n'.join(page.content).encode('latin-1'))
            fonts = ' '.join(f'/{name} {self.add(font)}' for font, name in page.fonts.items())
            images = ' '.join(f'/{name} {ref}' for name, ref in page.images.items())
            w, h = page.size
            kids.append(self.add(f'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {w} {h}] /Rotate {page.rotate} /Contents {content} '
                                 f'/Resources << /Font << {fonts} >> /XObject << {images} >> >> >>'))
        metadata, trailer = '', ''
        if self.xmp:
            metadata = f' /Metadata {self.stream(self.xmp.encode(), "/Type /Metadata /Subtype /XML")}'
        if self.title:
            trailer += f' /Info {self.add(f"<< /Title ({self.title}) >>")}'
        if self.locked:
            entry = self.add(f'<< /Filter /Standard /V 2 /R 3 /Length 128 /P -4 /O <{"4f" * 32}> /U <{"55" * 32}> >>')
            trailer += f' /Encrypt {entry} /ID [<{"01" * 16}> <{"01" * 16}>]'
        self.objects[0] = f'<< /Type /Catalog /Pages 2 0 R{metadata} >>'.encode()
        self.objects[1] = f'<< /Type /Pages /Count {len(kids)} /Kids [{" ".join(kids)}] >>'.encode()
        out, places = bytearray(b'%PDF-1.7\n%\xe2\xe3\xcf\xd3\n'), []
        for number, body in enumerate(self.objects, 1):
            places.append(len(out))
            out += f'{number} 0 obj\n'.encode() + body + b'\nendobj\n'
        start = len(out)
        out += f'xref\n0 {len(places) + 1}\n0000000000 65535 f \n'.encode()
        out += b''.join(f'{place:010d} 00000 n \n'.encode() for place in places)
        out += f'trailer << /Size {len(places) + 1} /Root 1 0 R{trailer} >>\nstartxref\n{start}\n%%EOF\n'.encode()
        return bytes(out)

    def save(self, path):
        path.write_bytes(self.data())
        return path


def text_pdf(path, *pages):
    """Save a PDF with a page for each text, or for each list of lines."""
    pdf = MadePdf()
    for lines in pages:
        page = pdf.page()
        for number, line in enumerate([lines] if isinstance(lines, str) else lines):
            page.text(72, 770 - 28 * number, line)
    return pdf.save(path)
