"""What the glyphs of audited old fonts show, found by the SHA-256 of the embedded font program. Data only.

glyphs.py uses these tables, and so does Memorive-PDF, a program of its own (memorive_pdf/ at the top of the
repository): it takes this file and old_type1_tables.py into a package of its own, so the import below is relative. The
largest table, of old Type 1 symbol fonts, is in old_type1_tables.py; TYPE1_NAMES and TYPE1_RULES below include it. An
unknown font program is in no table and is never guessed from its name.

COMPATIBILITY (兼容): for papers whose PDF was made with such fonts (tests/modules/document_processing/test_pdfium_glyphs.py
and the tests of memorive_pdf).
"""
from .old_type1_tables import AUDITED_TYPE1_NAMES, AUDITED_TYPE1_RULES

# Founder EU fonts whose own map shows Latin letters and digits as unrelated Han: glyph id: (Unicode the PDF
# gives, character shown). All glyphs of these programs were looked at one by one.
FOUNDER_EU_GLYPHS = {'367bab1ec672d94b5b7715e08819762c7d44e3fee752669b2610b36605de74c4': {222: (20113, 'F'),
                                                                      656: (20991, 'd'),
                                                                      663: (21017, 'r'),
                                                                      979: (21592, '1'),
                                                                      1300: (22253, '0'),
                                                                      1315: (22278, '2'),
                                                                      2281: (24590, 'u'),
                                                                      2286: (24616, '9'),
                                                                      2295: (24742, 'C'),
                                                                      2301: (24895, '8'),
                                                                      2305: (24974, 'w'),
                                                                      2425: (25588, '.'),
                                                                      2439: (25671, ' '),
                                                                      2646: (26089, 'g'),
                                                                      2855: (26376, 'B'),
                                                                      2898: (26434, 'S'),
                                                                      2959: (26531, 'f'),
                                                                      3060: (26685, 'T'),
                                                                      3815: (27901, 's'),
                                                                      4029: (28304, '4'),
                                                                      4170: (28577, 'h'),
                                                                      4261: (28790, 'n'),
                                                                      4467: (29157, 'o'),
                                                                      4602: (29503, '3'),
                                                                      4674: (30338, 'm'),
                                                                      4724: (30776, 'R'),
                                                                      4827: (31908, 'A'),
                                                                      4830: (31967, 'c'),
                                                                      4871: (32536, '5'),
                                                                      5010: (33489, '7'),
                                                                      5177: (33900, 'a'),
                                                                      5347: (34299, 'e'),
                                                                      5408: (34468, 'i'),
                                                                      6227: (36131, 'p'),
                                                                      6233: (36156, 't'),
                                                                      6245: (36192, 'y'),
                                                                      6301: (36481, 'j'),
                                                                      6353: (36757, '/'),
                                                                      6366: (36816, 'K'),
                                                                      6372: (36828, '6'),
                                                                      6400: (36896, 'l'),
                                                                      6407: (36973, 'b'),
                                                                      6444: (37124, '-'),
                                                                      6457: (37213, 'M'),
                                                                      6581: (38405, 'D'),
                                                                      6599: (38504, 'I'),
                                                                      6627: (38901, 'O')},
 '386314dfdff521aa6be748421ed1f182b6121b53a08182e6e578083c65c6401b': {222: (20113, 'F'),
                                                                      323: (20381, '±'),
                                                                      548: (20801, 'J'),
                                                                      597: (20877, 'Y'),
                                                                      613: (20900, ')'),
                                                                      626: (20918, '”'),
                                                                      657: (20991, 'd'),
                                                                      664: (21017, 'r'),
                                                                      822: (21248, 'H'),
                                                                      838: (21277, 'Q'),
                                                                      871: (21407, '−'),
                                                                      981: (21592, '1'),
                                                                      1029: (21681, '['),
                                                                      1032: (21705, 'U'),
                                                                      1194: (22122, 'k'),
                                                                      1303: (22253, '0'),
                                                                      1318: (22278, '2'),
                                                                      1329: (22312, 'Z'),
                                                                      1389: (22435, '+'),
                                                                      1519: (22686, 'v'),
                                                                      1760: (23381, 'P'),
                                                                      1778: (23472, 'W'),
                                                                      1820: (23591, '、'),
                                                                      1846: (23731, '@'),
                                                                      2290: (24590, 'u'),
                                                                      2295: (24616, '9'),
                                                                      2304: (24742, 'C'),
                                                                      2310: (24895, '8'),
                                                                      2314: (24974, 'w'),
                                                                      2323: (25166, 'z'),
                                                                      2358: (25321, 'q'),
                                                                      2436: (25588, '.'),
                                                                      2450: (25671, ' '),
                                                                      2657: (26089, 'g'),
                                                                      2730: (26197, 'N'),
                                                                      2758: (26242, ']'),
                                                                      2847: (26352, ';'),
                                                                      2856: (26366, 'x'),
                                                                      2866: (26376, 'B'),
                                                                      2909: (26434, 'S'),
                                                                      2970: (26531, 'f'),
                                                                      3071: (26685, 'T'),
                                                                      3829: (27901, 's'),
                                                                      3965: (28170, '('),
                                                                      4043: (28304, '4'),
                                                                      4086: (28363, 'μ'),
                                                                      4184: (28577, 'h'),
                                                                      4275: (28790, 'n'),
                                                                      4282: (28798, 'V'),
                                                                      4481: (29157, 'o'),
                                                                      4617: (29503, '3'),
                                                                      4689: (30338, 'm'),
                                                                      4701: (30410, '℃'),
                                                                      4739: (30776, 'R'),
                                                                      4784: (31377, '·'),
                                                                      4842: (31908, 'A'),
                                                                      4845: (31967, 'c'),
                                                                      4868: (32422, '<'),
                                                                      4886: (32536, '5'),
                                                                      4906: (32792, 'E'),
                                                                      5026: (33489, '7'),
                                                                      5193: (33900, 'a'),
                                                                      5302: (34164, 'L'),
                                                                      5364: (34299, 'e'),
                                                                      5425: (34468, 'i'),
                                                                      5512: (34945, ','),
                                                                      5609: (35201, '—'),
                                                                      6178: (35947, '%'),
                                                                      6245: (36131, 'p'),
                                                                      6251: (36156, 't'),
                                                                      6263: (36192, 'y'),
                                                                      6320: (36481, 'j'),
                                                                      6370: (36733, 'X'),
                                                                      6372: (36757, '/'),
                                                                      6385: (36816, 'K'),
                                                                      6391: (36828, '6'),
                                                                      6419: (36896, 'l'),
                                                                      6426: (36973, 'b'),
                                                                      6460: (37095, 'G'),
                                                                      6463: (37124, '-'),
                                                                      6465: (37154, '*'),
                                                                      6476: (37213, 'M'),
                                                                      6489: (37326, '“'),
                                                                      6601: (38405, 'D'),
                                                                      6617: (38498, ':'),
                                                                      6619: (38504, 'I'),
                                                                      6647: (38901, 'O'),
                                                                      6822: (39533, '&'),
                                                                      6960: (39789, 'Ê')},
 '4479f6177e1eef6405b126bf96a28ad983d9a4571da7b2fdc9024295143b351e': {5495: (34945, ',')},
 'a4077676ff7cdba73fda62d05d018e26326b0aa5b89261a5dc7d83bb883408d4': {596: (20877, 'Y'),
                                                                      821: (21248, 'H'),
                                                                      1030: (21705, 'U'),
                                                                      1326: (22312, 'Z'),
                                                                      1751: (23381, 'P'),
                                                                      2281: (24590, 'u'),
                                                                      2295: (24742, 'C'),
                                                                      2347: (25321, 'q'),
                                                                      2646: (26089, 'g'),
                                                                      2719: (26197, 'N'),
                                                                      2845: (26366, 'x'),
                                                                      2898: (26434, 'S'),
                                                                      4170: (28577, 'h'),
                                                                      4261: (28790, 'n'),
                                                                      4467: (29157, 'o'),
                                                                      4827: (31908, 'A'),
                                                                      4830: (31967, 'c'),
                                                                      4891: (32792, 'E'),
                                                                      5177: (33900, 'a'),
                                                                      5286: (34164, 'L'),
                                                                      5347: (34299, 'e'),
                                                                      5408: (34468, 'i'),
                                                                      6245: (36192, 'y'),
                                                                      6351: (36733, 'X'),
                                                                      6441: (37095, 'G'),
                                                                      6599: (38504, 'I'),
                                                                      6627: (38901, 'O')},
 'f6ae5fbb30beaecbf884d1dc9fc1ee7ad86f52f40f4fda9cd64c9929579a4722': {612: (20900, ')'),
                                                                      3951: (28170, '(')}}


# Old Type 1 symbol fonts: glyph id: (code in the PDF, Unicode the PDF gives (65533: none), character shown).
# The standalone grave accent stays a glyph; no author name is rewritten.
TYPE1_NAMES = {'AdvPS44A44B', 'AdvP4C4E74', 'AdvP4C4E59'}
TYPE1_RULES = {
    '27f0cfeb8b2790e956df94ea3727d214c53bfefd5174d8cd3f8b2c5e5e7b9397': {
        'encoding': '/WinAnsiEncoding',
        'glyphs': {1: (101, 101, '–')},
    },
    'bcb981b144f21b91308e243ced210fd88f751efddb0bbb79b69f1f4d97fcfa82': {
        'encoding': (1, '/C14', 3, '/C2', '/C0', 188, '/onequarter', 254, '/thorn'),
        'glyphs': {1: (188, 188, '='), 2: (254, 254, '+'),
                   3: (1, 65533, '°'), 4: (3, 65533, '×'), 5: (4, 65533, '−')},
    },
    'd48632151a59e1f834410f0235dfcb673bbe84e67a46c5958eff14f020ca7b28': {
        'encoding': (1, '/C18'),
        'glyphs': {1: (1, 65533, '`')},
    },
}
TYPE1_NAMES.update(AUDITED_TYPE1_NAMES)
TYPE1_RULES.update(AUDITED_TYPE1_RULES)

# Symbol fonts of two papers: (program, code, Unicode the PDF gives, glyph id): character shown.
SYMBOL_FONT_SHA256 = {
    "AdvPSSym": (
        "f481dab1d75d93885ef23b2ff52d60482ee201b7a5f99108321bea1fc587ed12"
    ),
    "AdvP4C4E74": (
        "d8b89eb316dbfe23514a728d71679382b6c4d83741b1e9e59d6e33e4e1eac69e"
    ),
    "AdvMacMthSy": (
        "96623c54e51874464b5909b6f527c4007591bf0516f75941b25ddd2d3afa105c"
    ),
}
SYMBOL_GLYPHS = {
    # Bonakdarpour2011: /C211 copyright glyph.
    (SYMBOL_FONT_SHA256["AdvPSSym"], 1, 0xFFFD, 1): "©",
    # Bonakdarpour2011: /C14 degree and /C2 multiplication glyphs.
    (SYMBOL_FONT_SHA256["AdvP4C4E74"], 2, 0xFFFD, 5): "°",
    (SYMBOL_FONT_SHA256["AdvP4C4E74"], 3, 0xFFFD, 6): "×",
    # Laspidou2002: /C0 mathematical minus glyph.
    (SYMBOL_FONT_SHA256["AdvMacMthSy"], 1, 0xFFFD, 1): "−",
}

# Ligatures at private-use characters, seen in the source pages: program: {(character, glyph id): letters}.
PUA_LIGATURES = {
    'da298a88d00c01b5a832ef4cd325a7a55a214d18f35453b8270c02d426038c70': { (0xE104,1):'fl', (0xE103,2):'fi' },
    '439965efb175e5de34f29a1fd7b85657e1c9d6bcce69b9f5439aeae02e5a9190': { (0xE103,1):'fi' },
    'b18f3206ecf66de20b8940475e6a3c7a07660bf3e16328e0a1e5635341a30238': { (0xE09D,1):'ft' },
    'bea4e72412b5a81d11a31f8b89011c8fcbe1e01ac8015022f1bb927a80eee823': { (0xE09D,1):'ft' },
    '29786f448a2ea0ea661c285fbe287877c6500d773cb3620377c33a548823e936': { (0xE104,1):'fl' },
}

# The fonts whose codes are named C<number>, and the YMath fonts. Their characters need the PDF's own encoding
# or the neighbouring accents, which PDFium does not give; pdfium_engine.py hands such papers to Memorive-PDF.
C_FONT_SHA256 = {
    "AdvPSTim": "a0683a3d382c554699af41efa1dc5e01127618df8eb21e49cbd3e5c4d457b6f8",
    "AdvPSTim-I": "fd6afaf6ee5d31da769b690b6f3ad684c0dd4b22380f8104b2b9bce5e26fd59b",
    "AdvPSTim-B": "06e62d731dafea9e91c87467b736d824982649e20131bf9bf1ec3495c3ca10e3",
    "AdvPSSym": "45904106fcf60e1ef6da753757363853dfec8e030647c98cf6d8707bf999cd3a",
    "AdvP4C4E74": "9fe93b93981d3a0cf287dfb705a4637dc2743438d1d0550e8b9420ae62388c88",
    "AdvP4C4E51": "8ec34025c74e4c7155927cb1495c59873c458c374fd8bd1b38d1cd07d06c0771",
    "AdvPSMP1": "1f2a96dd06b9fb29b0cd8cd67bc95d9343f2d9c2f7cb963eaa7bc8565f8d7f9f",
    "AdvPSMP10": "c2da00745993c0c997cd68421f571bde6f8f5ea53a0376cab5bfa0dd1fd6e606",
    "AdvSPSMI": "c69597b4c0b5993836564def6fef5633319fab2782743750d444f0ec8b3fd388",
    "AdvPSMPi6": "9cb4a527f6fc7b2a60b103d43157158de677780e8d17ebe33a3571ad37a1aa67",
    "AdvPSMSAM10": "ee07fdf7eaab6024b3b845ab4d313c09fcb682aa8477ec6251e692bdc8273396",
}
YMATH_FONT_SHA256 = {
    "YMath-Pack-One": (
        "f56bee104cec1e0a42894bd3a2fc76eef756d88a3dc13df50f2002a9da9258ca"
    ),
    "YMath-Pack-Two": (
        "74910b78dfb25632b36b480ba094f3a7982447f06f0b1825976181248071a0f3"
    ),
    "YMath-Pack-THree": (
        "d167edd0e342c43a9076927727aa010654993d350668d1969c5fd71daadf0323"
    ),
    "YMath-Pack-Four": (
        "faa340041e9834079709e9d59f1ea903d9965c03ee0f76afb044c26da116a8a1"
    ),
    "YMath-Pack-FIve": (
        "1d77ff0844259711c4cb50a7975e23575a2ed64203d3ad38566962ce22c976a1"
    ),
    "ZMath-Pack-Six": (
        "063385b9f2292e394907ba420bc67877b98ad40ad5b66358310c839f8e6f0ab8"
    ),
}
