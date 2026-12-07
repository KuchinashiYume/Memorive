"""Writes the sample files of this folder (README.md says what each is for). The files are kept in the repository;
run this only to make them again after changing what they hold, then check expected.json by hand.

    python memorive_desktop/tests/samples/card_entries/make_samples.py

Cards are written by the card writer (card.py), so their bytes have the form of delivered cards. The version records
under card_versions/ hold the entries of cards a.md and b.md as entries.py reads them; which entry of b.md keeps
an id of a.md, and which only may correspond to one, is decided by hand in LINEAGE below, following the rule of
the data contract (same source, the same quoted range or table cell, the same object, metric and qualifiers, one
on each side). Registering the two cards (card_versions.py) gives the same files; tests/test_card_entry_versions.py
checks it. c.md (S5) has no version file here: what it keeps of b.md is in expected.json (remade), by hand.
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2] / 'source'))

from memorive.documents.card_distillation import card as card_writer  # noqa: E402
from memorive.documents.card_distillation.entries import ENTRY_PROJECTION_VERSION, card_entries  # noqa: E402
from memorive.documents.library.card_versions import RECORD_SCHEMA_VERSION, card_version_id, new_entry_id  # noqa: E402
from memorive.documents.library.product_controller import paper_row_id  # noqa: E402

P1 = 'DOC_5A3E5A3E5A3E5A3E'
P2 = 'DOC_B2B2B2B2B2B2B2B2'
TABLE_3 = '''| model | top-1 err. | top-5 err. |
|---|---|---|
| plain-34 | 28.54 | 10.02 |
| ResNet-34 A | 25.03 | 7.76 |
| ResNet-34 B | 24.52 | 7.46 |
| ResNet-50 | 22.85 | 6.71 |
| ResNet-152 | 21.43 | 5.71 |'''
TABLE_4 = '''| method | top-1 err. | top-5 err. |
|---|---|---|
| VGG-16 | 28.07 | 9.33 |
| PReLU-net | 24.27 | 5.71 |
| ResNet-34 B | 21.84 | 5.71 |
| ResNet-152 | 19.38 | 4.49 |'''
TABLE_8 = '''| network | mAP@.5 | mAP@[.5, .95] |
|---|---|---|
| VGG-16 | 41.5 | 21.2 |
| ResNet-101 | 48.4 | 27.2 |'''
# The paper, passage by passage: (number, page, section, kind, text).
PASSAGES_1 = [
    (1, 1, '1. Introduction', 'paragraph', 'Is learning better networks as easy as stacking more layers? Deeper plain '
     'networks show a degradation problem: their training error rises with depth.'),
    (2, 1, '1. Introduction', 'paragraph', 'We present a residual learning framework to ease the training of networks '
     'that are substantially deeper than those used before.'),
    (3, 3, '3. Method', 'paragraph', 'We adopt batch normalization right after each convolution and before '
     'activation. All error rates are measured with 10-crop testing on the validation set unless stated otherwise.'),
    (4, 5, '4.1 ImageNet classification', 'paragraph', 'On the ImageNet 2012 validation set (1000 classes), the '
     '152-layer residual net has 21.43% top-1 error with 10-crop testing.'),
    (5, 6, '4.1 ImageNet classification', 'figure_caption',
     'Table 3. Error rates (%, 10-crop testing) on ImageNet validation.'),
    (6, 6, '4.1 ImageNet classification', 'table', TABLE_3),
    (7, 6, '4.1 ImageNet classification', 'figure_caption',
     'Table 4. Error rates (%) of single-model results on the ImageNet validation set.'),
    (8, 6, '4.1 ImageNet classification', 'table', TABLE_4),
    (9, 7, '4.2 CIFAR-10', 'paragraph', 'On CIFAR-10, the 110-layer ResNet reaches 6.43% test error (mean of 5 runs), '
     'while plain-56 has higher training error than plain-20.'),
    (10, 8, '4.3 Object detection on COCO', 'figure_caption',
     'Table 8. Object detection mAP (%) on COCO validation, Faster R-CNN.'),
    (11, 8, '4.3 Object detection on COCO', 'table', TABLE_8),
    (12, 8, '4.3 Object detection on COCO', 'paragraph', 'The detection implementation is the same for both networks, '
     'so the 6.0 point gain in mAP@[.5, .95], a 28% relative improvement, comes from the better network.'),
    (13, 9, '5. Discussion', 'paragraph', 'The 1202-layer network may overfit on this small dataset. Combining it '
     'with stronger regularization will be studied in the future.'),
    (14, 9, '5. Discussion', 'paragraph',
     'Residual nets are easy to optimize and gain accuracy from considerably increased depth.'),
]
# What cleaning dropped and only the raw conversion keeps (page 10).
RAW_ONLY = '''Table 9. Training time per epoch (hours) on 8 GPUs.

| model | hours |
|---|---|
| ResNet-152 | 33.33 |'''
PASSAGES_2 = [
    (1, 1, '1. Introduction', 'paragraph', 'Wide residual networks trade depth for width.'),
    (2, 4, '3. Results', 'table', '| network | top-1 err. |\n|---|---|\n| WRN-50-2 | 20.10 |'),
]


def chunk_id(paper, number):
    return f'{paper}#c{number:04d}'


def chunk_rows(paper, passages):
    return [{'paper_id': paper, 'chunk_id': chunk_id(paper, n), 'page_start': page, 'page_end': page,
             'section_path': section, 'block_type': kind, 'text': text} for n, page, section, kind, text in passages]


def paper_text(title, passages, extra_pages=()):
    lines, page, section = [f'# {title}', ''], None, None
    for _n, at, heading, _kind, text in passages:
        if at != page:
            lines += [f'<!-- memorive:page:{at} -->', '']
            page = at
        if heading != section:
            lines += [f'## {heading}', '']
            section = heading
        lines += [text, '']
    for at, text in extra_pages:
        lines += [f'<!-- memorive:page:{at} -->', '', text, '']
    return '\n'.join(lines)


def anchor(n, quote=None, page_label=None, paper=P1):
    return {'chunk_id': chunk_id(paper, n), 'quote': quote, 'section_page': page_label}


EN_SAMPLE = 'sample/control: {} | phase/time: {} | subprocess: {} | comparator: {}'
SINGLE = 'stat_type: single value | n: Not given | significance: Not given'
UNVERIFIED = 'Unverified value; check the source before citing.'


def number(value, metric, sample, quote, n, *, needs_review, credibility, note=None, stat=SINGLE, unit='%'):
    return {'value': value, 'unit': unit, 'metric': metric, 'sample': sample, 'stat': stat, 'quote': quote,
            'chunk_id': chunk_id(P1, n), 'needs_review': needs_review, 'credibility': credibility,
            'credibility_note': note, 'danger': UNVERIFIED if credibility == 'unknown' else None}


ROW_152_T3 = '| ResNet-152 | 21.43 | 5.71 |'
ROW_152_T4 = '| ResNet-152 | 19.38 | 4.49 |'
ROW_34B_T4 = '| ResNet-34 B | 21.84 | 5.71 |'
ROW_PRELU_T4 = '| PReLU-net | 24.27 | 5.71 |'
ROW_101_T8 = '| ResNet-101 | 48.4 | 27.2 |'
NUMBERS = {
    '21.43': number('21.43', 'top-1 error', EN_SAMPLE.format('ResNet-152', 'ImageNet validation, 10-crop testing',
                    'Not given', 'Not given'), ROW_152_T3, 6, needs_review=True, credibility='verified'),
    '19.38': number('19.38', 'top-1 error (single model)', EN_SAMPLE.format(
                    'ResNet-152 single model', 'ImageNet validation', 'Not given', 'PReLU-net'), ROW_152_T4, 8,
                    needs_review=True, credibility='verified'),
    '5.71 34B': number('5.71', 'top-5 error (single model)', EN_SAMPLE.format(
                       'ResNet-34 B', 'ImageNet validation', 'projection shortcuts for increasing dimensions',
                       'PReLU-net'), ROW_34B_T4, 8, needs_review=False, credibility='verified'),
    '5.71 no row': number('5.71', 'top-5 error', EN_SAMPLE.format('Not given', 'ImageNet validation', 'Not given',
                          'Not given'), '5.71', 8, needs_review=True, credibility='unknown'),
    '48.4': number('48.4', 'mAP@.5 on COCO validation', EN_SAMPLE.format('ResNet-101', 'COCO validation',
                   'Faster R-CNN', 'VGG-16'), ROW_101_T8, 11, needs_review=False, credibility='verified'),
    '27.2': number('27.2', 'mAP@[.5, .95] on COCO validation', EN_SAMPLE.format('ResNet-101', 'COCO validation',
                   'Faster R-CNN', 'VGG-16'), ROW_101_T8, 11, needs_review=True, credibility='verified'),
    '6.43': number('6.43', 'test error on CIFAR-10', EN_SAMPLE.format('110-layer ResNet', 'CIFAR-10 test set',
                   'Not given', 'plain-56'), 'the 110-layer ResNet reaches 6.43% test error (mean of 5 runs)', 9,
                   needs_review=True, credibility='anchor_uncertain',
                   note='the number of runs is in the text, not in a table',
                   stat='stat_type: mean | n: 5 | significance: Not given'),
    # b.md only
    '6.0': number('6.0', 'gain in mAP@[.5, .95] on COCO', EN_SAMPLE.format('ResNet-101', 'COCO validation',
                  'Faster R-CNN', 'VGG-16'), 'the 6.0 point gain in mAP@[.5, .95]', 12, needs_review=True,
                  credibility='verified', unit='points'),
    '5.71 PReLU': number('5.71', 'top-5 error (single model)', EN_SAMPLE.format(
                         'PReLU-net', 'ImageNet validation', 'Not given', 'ResNet-34 B'), ROW_PRELU_T4, 8,
                         needs_review=True, credibility='unknown'),
    # b.md only: the number of the first Agent task (first_agent_task.json): Table 3, the same value as two rows of
    # Table 4 in the same excerpt, under another condition.
    '5.71 T3': number('5.71', 'top-5 error', EN_SAMPLE.format('ResNet-152', 'ImageNet validation, 10-crop testing',
                      'Not given', 'Not given'), ROW_152_T3, 6, needs_review=True, credibility='verified'),
    # b.md and c.md: the top-5 error of Table 4's ResNet-152, next to its 19.38.
    '4.49': number('4.49', 'top-5 error (single model)', EN_SAMPLE.format(
                   'ResNet-152 single model', 'ImageNet validation', 'Not given', 'PReLU-net'), ROW_152_T4, 8,
                   needs_review=True, credibility='verified'),
}
# Where each number of the cards stands, read off the tables by hand: (quote, value) -> table, row and column.
CELLS = {
    (ROW_152_T3, '21.43'): ('Table 3', 'ResNet-152', 'top-1 err.'),
    (ROW_152_T3, '5.71'): ('Table 3', 'ResNet-152', 'top-5 err.'),
    (ROW_152_T4, '19.38'): ('Table 4', 'ResNet-152', 'top-1 err.'),
    (ROW_152_T4, '4.49'): ('Table 4', 'ResNet-152', 'top-5 err.'),
    (ROW_34B_T4, '5.71'): ('Table 4', 'ResNet-34 B', 'top-5 err.'),
    (ROW_PRELU_T4, '5.71'): ('Table 4', 'PReLU-net', 'top-5 err.'),
    (ROW_101_T8, '48.4'): ('Table 8', 'ResNet-101', 'mAP@.5'),
    (ROW_101_T8, '27.2'): ('Table 8', 'ResNet-101', 'mAP@[.5, .95]'),
}
# Passage number of each table -> the table and the condition its caption (the passage before it) gives: the
# caption without its label.
TABLES = {6: ('Table 3', 'Error rates (%, 10-crop testing) on ImageNet validation.'),
          8: ('Table 4', 'Error rates (%) of single-model results on the ImageNet validation set.'),
          11: ('Table 8', 'Object detection mAP (%) on COCO validation, Faster R-CNN.')}


def comparison(obj, condition, groups, scale, scenario, applicability):
    return {'object': obj, 'condition': condition, 'groups': groups, 'scale': scale, 'time': 'Not given',
            'scenario': scenario, 'applicability': applicability}


COMPARISONS = {
    'cifar': comparison('plain nets vs residual nets on CIFAR-10', 'CIFAR-10, identity shortcuts',
                        ['plain-20', 'plain-56', 'ResNet-20', 'ResNet-56', 'ResNet-110'], 'classification error (%)',
                        'CIFAR-10 image classification',
                        'Deeper plain nets have higher training error; residual nets gain accuracy with depth'),
    'depth': comparison('18-layer vs 34-layer nets on ImageNet',
                        'ImageNet validation, 10-crop testing, zero-padding shortcuts',
                        ['plain-18', 'plain-34', 'ResNet-18', 'ResNet-34 A'], 'top-1 error (%)',
                        'ImageNet classification',
                        'The 34-layer plain net is worse than the 18-layer one; the residual net reverses this'),
    'shortcuts': comparison('shortcut options A, B and C', 'ResNet-34 variants, ImageNet validation, 10-crop testing',
                            ['plain-34', 'ResNet-34 A', 'ResNet-34 B', 'ResNet-34 C'], 'top-1 and top-5 error (%)',
                            'ImageNet classification', 'Projection shortcuts are not essential'),
    'single': comparison('single-model results against earlier methods', 'ImageNet validation, single model',
                         ['VGG-16', 'PReLU-net', 'ResNet-34 B', 'ResNet-152'], 'top-1 and top-5 error (%)',
                         'ImageNet classification', 'ResNet-152 has the lowest single-model error'),
    'detection': comparison('VGG-16 vs ResNet-101 for object detection',
                            'Faster R-CNN, the same detection implementation, COCO validation',
                            ['VGG-16', 'ResNet-101'], 'mAP (%)', 'COCO object detection',
                            'The gain comes from the better network'),
    # b.md: the same comparison as 'single' against a different baseline. 10-crop testing is the paper's default
    # (section 3: unless stated otherwise), which Table 4 does not set aside.
    'single b': comparison('single-model results against earlier methods',
                           'ImageNet validation, single model, 10-crop testing',
                           ['VGG-16', 'PReLU-net', 'ResNet-152'], 'top-1 error (%)', 'ImageNet classification',
                           'ResNet-152 is better than VGG-16 and PReLU-net'),
}
# b.md is a card of schema v7: each comparison names its own places. The depth comparison stands on the introduction's
# sentence on training deeper networks (not on the degradation sentence, which only the paper's text says); the
# shortcut comparison names none; Table 4's comparison stands on its caption and on the
# default of section 3 its condition takes; the detection comparison on Table 8's caption and the sentence that the
# detection implementation is the same.
OWN_PLACES = {
    'depth': [(2, 'We present a residual learning framework to ease the training of networks that are substantially '
                  'deeper than those used before.', '1. Introduction p.1')],
    'shortcuts': [],
    'single b': [(7, 'Table 4. Error rates (%) of single-model results on the ImageNet validation set.',
                  '4.1 ImageNet classification p.6'),
                 (3, 'All error rates are measured with 10-crop testing on the validation set unless stated otherwise.',
                  '3. Method p.3')],
    'detection': [(10, 'Table 8. Object detection mAP (%) on COCO validation, Faster R-CNN.',
                   '4.3 Object detection on COCO p.8'),
                  (12, 'The detection implementation is the same for both networks', '4.3 Object detection on COCO p.8')],
}
LIMITS = {'limitations': [{'quote': 'The 1202-layer network may overfit on this small dataset.',
                           'chunk_id': chunk_id(P1, 13)}],
          'outlook': [{'quote': 'Combining it with stronger regularization will be studied in the future.',
                       'chunk_id': chunk_id(P1, 13)}]}
CONCLUSION = 'Residual nets are easy to optimize and gain accuracy from considerably increased depth.'
QUESTION = 'Is learning better networks as easy as stacking more layers?'


def checked(note_on=None):
    checks = {f: {'credibility': 'verified', 'note': None, 'danger': None} for f in card_writer.CONTENT_FIELDS}
    if note_on:
        checks[note_on] = {'credibility': 'anchor_uncertain', 'note': 'the table and the method passage both say it',
                           'danger': None}
    return checks


def finished(fm, *, key_data, comparisons, checks, completion='complete', omissions=(), review='active', limits=LIMITS):
    fm['key_data'] = key_data
    fm['comparison_context'] = comparisons
    fm['author_limitations_outlook'] = json.loads(json.dumps(limits))
    fm['terms'] = [{'term': 'residual learning', 'definition': 'layers fit a residual mapping instead of the mapping'}]
    fm['citations'] = []
    fm['field_credibility'] = checks
    fm['completion_status'] = completion
    fm['omissions'] = list(omissions)
    fm['review_status'] = review
    return ordered(fm, set(fm))


def card_a():
    fields = {
        'research_question': QUESTION,
        'research_object': ['ImageNet 2012 classification (1000 classes)', 'CIFAR-10', 'COCO object detection'],
        'method': ['Residual learning with identity shortcuts',
                   'Batch normalization after each convolution; 10-crop testing on the validation set'],
        'key_results': 'On COCO validation, ResNet-101 reaches 27.2% mAP@[.5, .95] against 21.2% for VGG-16; on '
                       'ImageNet validation the 152-layer net has 21.43% top-1 error (10-crop).',
        'author_conclusion': CONCLUSION,
        'boundary_conditions': ['Error rates are measured with 10-crop testing on the ImageNet validation set.',
                                'The COCO gain uses the same Faster R-CNN implementation for both networks.'],
    }
    by_field = {
        'research_question': [anchor(1, QUESTION, '1. Introduction p.1')],
        'research_object': [anchor(4, None, '4.1 ImageNet classification p.5'), anchor(9, None, '4.2 CIFAR-10 p.7'),
                            anchor(10, None, '4.3 Object detection on COCO p.8')],
        'method': [anchor(2, None, '1. Introduction p.1'),
                   anchor(3, 'We adopt batch normalization right after each convolution and before activation.',
                          '3. Method p.3')],
        # The first place is page 5 (ImageNet); the COCO number is on page 8. Two quotes come from one passage.
        'key_results': [anchor(4, None, '4.1 ImageNet classification p.5'),
                        anchor(11, ROW_101_T8, '4.3 Object detection on COCO p.8'),
                        anchor(6, ROW_152_T3, '4.1 ImageNet classification p.6'),
                        anchor(6, '| ResNet-50 | 22.85 | 6.71 |', '4.1 ImageNet classification p.6')],
        'author_conclusion': [anchor(14, CONCLUSION, '5. Discussion p.9')],
        # Table body, its caption and the method passage all bear on the first condition.
        'boundary_conditions': [anchor(6, None, '4.1 ImageNet classification p.6'),
                                anchor(5, 'Table 3. Error rates (%, 10-crop testing) on ImageNet validation.',
                                       '4.1 ImageNet classification p.6'),
                                anchor(3, 'All error rates are measured with 10-crop testing on the validation set '
                                          'unless stated otherwise.', '3. Method p.3'),
                                anchor(12, 'The detection implementation is the same for both networks',
                                       '4.3 Object detection on COCO p.8')],
    }
    fm = build(fields, by_field)
    return finished(fm, key_data=[NUMBERS[k] for k in ('21.43', '19.38', '5.71 34B', '5.71 no row', '48.4', '27.2',
                                                       '6.43')],
                    comparisons=[COMPARISONS[k] for k in ('cifar', 'depth', 'shortcuts', 'single', 'detection')],
                    checks=checked('boundary_conditions'))


DEFAULT_TESTING = 'All error rates are measured with 10-crop testing on the validation set unless stated otherwise.'


def b_fields(own=False):
    """b.md's fields and anchors. With own, as a v7 card writes them: each anchor of a list field names the items it
    supports, and the COCO sentence stands for the detection condition only; without, as c.md (v6) keeps them, the
    items of a list share their field's anchors."""
    fields = {
        'research_question': QUESTION,
        'research_object': ['COCO object detection', 'ImageNet 2012 classification (1000 classes)'],
        'method': ['Residual learning with identity shortcuts',
                   'Batch normalization after each convolution; 10-crop testing on the validation set'],
        'key_results': 'ResNet-101 improves COCO mAP@[.5, .95] from 21.2% to 27.2%, and the 152-layer net reaches '
                       '21.43% top-1 error on ImageNet validation.',
        'author_conclusion': CONCLUSION,
        # The paper's default, as section 3 gives it: Table 4's caption says nothing else.
        'boundary_conditions': [DEFAULT_TESTING,
                                'The COCO gain uses the same Faster R-CNN implementation for both networks.'],
    }
    by_field = {
        'research_question': [anchor(1, QUESTION, '1. Introduction p.1')],
        'research_object': [anchor(10, None, '4.3 Object detection on COCO p.8'),
                            anchor(4, None, '4.1 ImageNet classification p.5')],
        'method': [anchor(2, None, '1. Introduction p.1'),
                   anchor(3, 'We adopt batch normalization right after each convolution and before activation.',
                          '3. Method p.3')],
        'key_results': [anchor(11, ROW_101_T8, '4.3 Object detection on COCO p.8'),
                        anchor(6, ROW_152_T3, '4.1 ImageNet classification p.6')],
        'author_conclusion': [anchor(14, CONCLUSION, '5. Discussion p.9')],
        # The COCO sentence is the second condition's.
        'boundary_conditions': [anchor(3, DEFAULT_TESTING, '3. Method p.3'),
                                anchor(5, 'Table 3. Error rates (%, 10-crop testing) on ImageNet validation.',
                                       '4.1 ImageNet classification p.6'),
                                anchor(12, 'The detection implementation is the same for both networks',
                                       '4.3 Object detection on COCO p.8')],
    }
    if own:
        items = {'research_object': [[0], [1]], 'method': [[0], [1]], 'boundary_conditions': [[0], [0], [1]]}
        by_field.update({name: [dict(a, items=i) for a, i in zip(by_field[name], named)] for name, named in items.items()})
    return fields, by_field


def card_b():
    """The same paper carded again, as a v7 card: fields reordered or reworded, CIFAR-10 not taken, four new numbers
    (Table 4's 4.49 among them), each list item and comparison with its own places."""
    fields, by_field = b_fields(own=True)
    fm = build(fields, by_field, schema=7)
    comparisons = [dict(COMPARISONS[k], anchors=[anchor(n, quote, label) for n, quote, label in OWN_PLACES[k]])
                   for k in ('depth', 'shortcuts', 'single b', 'detection')]
    return finished(fm, key_data=[NUMBERS['27.2'], REWORDED, NUMBERS['5.71 34B'], NUMBERS['48.4'], NUMBERS['6.0'],
                                  NUMBERS['5.71 PReLU'], NUMBERS['5.71 T3'], NUMBERS['19.38'], NUMBERS['4.49']],
                    comparisons=comparisons, checks=checked())


REWORDED = dict(NUMBERS['21.43'], metric='top-1 error rate')


def card_c():
    """S5: the paper carded a third time, from b.md: the question reworded on the same sentence, the key numbers in
    another order, 48.4 under another unit and 21.43 under another sample, PReLU-net's 5.71 left out, the first
    boundary condition split in two. It is a v6 card: its list items share their field's anchors and its comparisons
    name no place."""
    fields, by_field = b_fields()
    fields['research_question'] = 'Can better networks be learned simply by stacking more layers?'
    fields['boundary_conditions'] = ['All error rates are measured with 10-crop testing unless stated otherwise.',
                                     'All error rates are measured on the validation set unless stated otherwise.',
                                     'The COCO gain uses the same Faster R-CNN implementation for both networks.']
    single_crop = dict(REWORDED, sample=EN_SAMPLE.format('ResNet-152', 'ImageNet validation, single-crop testing',
                                                         'Not given', 'Not given'))
    fm = build(fields, by_field)
    return finished(fm, key_data=[NUMBERS['5.71 T3'], dict(NUMBERS['48.4'], unit='percent'), single_crop,
                                  NUMBERS['27.2'], NUMBERS['6.0'], NUMBERS['5.71 34B'], NUMBERS['4.49'],
                                  NUMBERS['19.38']],
                    comparisons=[COMPARISONS[k] for k in ('depth', 'shortcuts', 'single b', 'detection')],
                    checks=checked())


def build(fields, by_field, *, paper=P1, title='[Sample] Deep Stacked Residual Nets', schema=6):
    fm = card_writer.build_card(paper_id=paper, title=title, data_ownership='self', fields=fields,
                                by_field=by_field, distill_model='sample-model', distilled_at='2026-12-01T21:57+09:00',
                                schema_version=schema, key_data=[], aux=None)
    for name in ('key_data', 'field_credibility', 'completion_status', 'omissions', 'review_status'):
        fm.pop(name, None)
    return fm


def ordered(fm, names):
    """The card's fields in the order the card writer puts them, for cards of older shapes."""
    order = ['title', *card_writer.CONTENT_FIELDS, 'source_anchor', 'key_data', 'comparison_context',
             'author_limitations_outlook', 'terms', 'citations', 'field_credibility', 'completion_status', 'omissions',
             'review_status', 'is_derived', 'data_ownership', 'schema_version', 'distill_model', 'distilled_at']
    return {k: fm[k] for k in order if k in fm and k in names}


def legacy_cards():
    """S6: one card of each older shape, and two files that are no cards."""
    base = {'title': '[Sample] Deep Stacked Residual Nets', 'research_question': QUESTION,
            'key_results': 'The 152-layer net has 21.43% top-1 error on ImageNet validation.',
            'author_conclusion': CONCLUSION, 'is_derived': False, 'data_ownership': 'self',
            'distill_model': 'sample-model', 'distilled_at': '2026-01-15T10:00+09:00'}
    cards = {}
    # v1: lists written as one text, one place for the whole card, numbers without quotes.
    cards['v1.md'] = dict(base, research_object='ImageNet 2012 classification', method='Residual learning',
                          boundary_conditions='10-crop testing', schema_version=1, review_status='active',
                          source_anchor={'paper_id': P1, 'section_page': '4.1 ImageNet classification p.6',
                                         'chunk_id': chunk_id(P1, 6)},
                          key_data=[{'value': '21.43', 'unit': '%', 'metric': 'top-1 error'}])
    # v3: by_field as {section_page, chunk_ids}; the method field has a page but no passage; no conditions anchor.
    cards['v3.md'] = dict(base, research_object=['ImageNet 2012 classification', 'CIFAR-10'],
                          method=['Residual learning'], boundary_conditions=['10-crop testing'], schema_version=3,
                          review_status='active',
                          source_anchor={'paper_id': P1, 'section_page': None, 'chunk_id': None, 'by_field': {
                              'research_question': {'section_page': '1. Introduction p.1',
                                                    'chunk_ids': [chunk_id(P1, 1)]},
                              'research_object': {'section_page': '4.1 p.5', 'chunk_ids': [chunk_id(P1, 4),
                                                                                         chunk_id(P1, 9)]},
                              'method': {'section_page': '3. Method p.3', 'chunk_ids': []},
                              'key_results': {'section_page': '4.1 p.6', 'chunk_ids': [chunk_id(P1, 6),
                                                                                     chunk_id(P1, 8)]},
                              'author_conclusion': {'section_page': '5. Discussion p.9',
                                                    'chunk_ids': [chunk_id(P1, 14)]}}},
                          key_data=[{'value': '21.43', 'unit': '%', 'metric': 'top-1 error', 'quote': ROW_152_T3,
                                     'chunk_id': chunk_id(P1, 6), 'needs_review': True}])
    # v4: a list of anchors, no credibility yet, the comparison as one object.
    cards['v4.md'] = dict(base, research_object=['ImageNet 2012 classification'], method=['Residual learning'],
                          boundary_conditions=['10-crop testing'], schema_version=4, review_status='active',
                          source_anchor={'paper_id': P1, 'section_page': None, 'chunk_id': None, 'by_field': {
                              name: [anchor(1, None, '1. Introduction p.1')] for name in card_writer.CONTENT_FIELDS}},
                          key_data=[{'value': '19.38', 'unit': '%', 'metric': 'top-1 error (single model)',
                                     'quote': ROW_152_T4, 'chunk_id': chunk_id(P1, 8), 'needs_review': True}],
                          comparison_context=COMPARISONS['single'])
    # v5: credibility, no completion yet; waiting for review.
    v5_checks = checked()
    v5_checks['method'] = {'credibility': 'flagged', 'note': 'the method passage says batch normalization',
                           'danger': 'check the source'}
    cards['v5.md'] = dict(base, research_object=['ImageNet 2012 classification'], method=['Dropout after each layer'],
                          boundary_conditions=['10-crop testing'], schema_version=5, review_status='pending',
                          source_anchor={'paper_id': P1, 'section_page': None, 'chunk_id': None, 'by_field': {
                              name: [anchor(3, None, '3. Method p.3')] for name in card_writer.CONTENT_FIELDS}},
                          key_data=[dict(NUMBERS['48.4'], needs_review=False, credibility='anchor_uncertain',
                                         credibility_note='the row is right, the column is not quoted')],
                          field_credibility=v5_checks)
    # v6: a qualitative card: no numbers, no comparison, the conclusion taken out with its tombstone, quarantined.
    cards['v6_empty.md'] = dict(base, research_object=['ImageNet 2012 classification'], method=['Residual learning'],
                                author_conclusion=None, boundary_conditions=['10-crop testing'], schema_version=6,
                                source_anchor={'paper_id': P1, 'section_page': None, 'chunk_id': None, 'by_field': {
                                    name: ([] if name == 'author_conclusion' else [anchor(1, None, '1. p.1')])
                                    for name in card_writer.CONTENT_FIELDS}},
                                key_data=[], comparison_context=[],
                                author_limitations_outlook={'limitations': [], 'outlook': []},
                                field_credibility=checked(), completion_status='passed_with_omissions',
                                omissions=[{'paper_id': P1, 'location': 'by_field.author_conclusion', 'item_index': 0,
                                            'disposition': 'removed', 'removed_value': 'Depth always helps.',
                                            'related_anchors': [], 'attempts': {'initial_review_calls': 1,
                                                                                'repair_calls': 1,
                                                                                'targeted_review_calls': 1},
                                            'initial_report_id': 'report-1', 'final_report_id': 'report-2'}],
                                review_status='quarantined')
    names = set(base) | {'research_object', 'method', 'boundary_conditions', 'source_anchor', 'key_data',
                         'comparison_context', 'author_limitations_outlook', 'field_credibility', 'completion_status',
                         'omissions', 'review_status', 'schema_version'}
    return {name: ordered(fm, names) for name, fm in cards.items()}


def write_card(path, fm):
    path.parent.mkdir(parents=True, exist_ok=True)
    card_writer.write_card(path, fm, overwrite=True)
    return path.read_bytes()


def sha(data):
    return hashlib.sha256(data).hexdigest().upper()


# Which entry of b.md keeps an id of a.md (inherited) and which may correspond to one (candidates), by field_path.
# a.md is a v6 card: its text items are anchored only to their whole field and its comparisons have no place of their
# own, so b.md's items and comparisons, with places of their own, match none of them; a reworded paragraph is not the
# same text. They get new ids with candidates.
LINEAGE = {
    '/research_question': ('/research_question', 'same_quote_range'),
    '/author_conclusion': ('/author_conclusion', 'same_quote_range'),
    '/key_data/0': ('/key_data/5', 'same_table_cell'),
    '/key_data/1': ('/key_data/0', 'same_table_cell'),
    '/key_data/2': ('/key_data/2', 'same_table_cell'),
    '/key_data/3': ('/key_data/4', 'same_table_cell'),
    '/key_data/7': ('/key_data/1', 'same_table_cell'),
    '/author_limitations_outlook/limitations/0': ('/author_limitations_outlook/limitations/0', 'same_quote_range'),
    '/author_limitations_outlook/outlook/0': ('/author_limitations_outlook/outlook/0', 'same_quote_range'),
}
CANDIDATES = {
    '/research_object/0': [('/research_object/2', 'text_similar')],
    '/research_object/1': [('/research_object/0', 'text_similar')],
    '/method/0': [('/method/0', 'text_similar')],
    '/method/1': [('/method/1', 'text_similar')],
    '/key_results': [('/key_results', 'text_similar')],
    '/boundary_conditions/0': [('/boundary_conditions/0', 'text_similar')],
    '/boundary_conditions/1': [('/boundary_conditions/1', 'text_similar')],
    '/key_data/5': [('/key_data/3', 'ambiguous'), ('/key_data/2', 'same_value_other_row')],
    '/key_data/6': [('/key_data/2', 'same_value_other_row'), ('/key_data/3', 'same_value_other_row')],
    '/comparison_context/0': [('/comparison_context/1', 'text_similar')],
    '/comparison_context/1': [('/comparison_context/2', 'text_similar')],
    '/comparison_context/2': [('/comparison_context/3', 'text_similar')],
    '/comparison_context/3': [('/comparison_context/4', 'text_similar')],
}


def evidence(entry, passages):
    """The entry's places in the passages, one per anchor: page, section, and the table and condition of a table
    passage (TABLES); code-point ranges in the passage text of a quote that stands there once, and the row, column
    and ranges of the value cell and the row name where the tables say so (CELLS)."""
    found = []
    for anchor in entry['anchors']:
        passage = passages.get(anchor['chunk_id'] or '')
        number = int(anchor['chunk_id'].rsplit('#c', 1)[1]) if passage else None
        table, condition = TABLES.get(number, (None, None))
        item = {'anchor_id': anchor['anchor_id'], 'chunk_id': anchor['chunk_id'],
                'page': passage['page_start'] if passage else None,
                'section': passage['section_path'] if passage else None, 'table': table,
                'row_name': None, 'col_name': None, 'condition': condition, 'ranges': []}
        quote = anchor['quote']
        if passage and quote and passage['text'].count(quote) == 1:
            start = passage['text'].index(quote)
            item['ranges'].append({'start': start, 'end': start + len(quote), 'role': 'quote'})
            cell = CELLS.get((quote, entry['raw_value'].get('value'))) if entry['kind'] == 'key_data' else None
            if cell:
                assert cell[0] == table
                item.update(row_name=cell[1], col_name=cell[2])
                value = start + quote.index(f"| {entry['raw_value']['value']} |") + 2
                row = start + quote.index(cell[1])
                item['ranges'] += [{'start': value, 'end': value + len(entry['raw_value']['value']),
                                    'role': 'value_cell'},
                                   {'start': row, 'end': row + len(cell[1]), 'role': 'row_header'}]
        found.append(item)
    return found


def version_record(card_ref, card, chunks_sha, parent=None):
    vid = card_version_id(card_ref)
    projected = card_entries(card)
    passages = {row['chunk_id']: row for row in chunk_rows(P1, PASSAGES_1)}
    parent_ids = {e['field_path']: e['entry_id'] for e in parent['entries']} if parent else {}
    parent_entries = {e['field_path']: e for e in parent['entries']} if parent else {}
    entries = []
    for entry in projected['entries']:
        path = entry['field_path']
        kept = LINEAGE.get(path) if parent else None
        places = evidence(entry, passages)
        lineage = {'inherited_from': None, 'match_basis': None, 'matched': [], 'candidates': []}
        if kept:
            old = parent_entries[kept[0]]
            lineage.update(inherited_from={'card_version_id': parent['card_version_id'],
                                           'entry_id': parent_ids[kept[0]]}, match_basis=kept[1],
                           matched=[{'old_evidence': i, 'new_evidence': j}
                                    for j, new in enumerate(entry['anchors']) for i, before in enumerate(old['anchors'])
                                    if (new['chunk_id'], new['quote']) == (before['chunk_id'], before['quote'])])
            entry_id = parent_ids[kept[0]]
        else:
            entry_id = new_entry_id(vid, path)
            if parent:
                lineage['candidates'] = [{'card_version_id': parent['card_version_id'],
                                          'entry_id': parent_ids[at], 'reason': reason}
                                         for at, reason in CANDIDATES.get(path, [])]
        entries.append({'entry_id': entry_id, **entry, 'lineage': lineage, 'evidence': places})
    kept_ids = {e['lineage']['inherited_from']['entry_id'] for e in entries if e['lineage']['inherited_from']}
    return {'record_schema_version': RECORD_SCHEMA_VERSION, 'source_sha256': card_ref['source_sha256'],
            'paper_id': paper_row_id(card_ref['source_sha256']), 'card_version_id': vid, 'card_ref': card_ref,
            'parent_card_version_id': parent['card_version_id'] if parent else None,
            'chunks_ref': {'job_id': card_ref['job_id'], 'artifact_id': 'core-chunks', 'sha256': chunks_sha},
            'projection_version': ENTRY_PROJECTION_VERSION, 'card_schema_version': projected['card_schema_version'],
            'card_language': projected['card_language'], 'title': projected['title'], 'card': projected['card'],
            'entries': entries,
            'not_extracted': [{'entry_id': e['entry_id'], 'from_card_version_id': parent['card_version_id']}
                              for e in parent['entries'] if e['entry_id'] not in kept_ids] if parent else [],
            'analysis_versions': [], 'registered_by': 'delivery'}


def dump(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes((json.dumps(value, ensure_ascii=False, indent=2) + '\n').encode('utf-8'))


def main():
    rows_1 = chunk_rows(P1, PASSAGES_1)
    source = paper_text('Deep Stacked Residual Nets (synthetic sample)', PASSAGES_1).encode('utf-8')
    (HERE / 'paper.md').write_bytes(source)
    (HERE / 'paper.raw.md').write_bytes(paper_text('Deep Stacked Residual Nets (synthetic sample)', PASSAGES_1,
                                                   [(10, RAW_ONLY)]).encode('utf-8'))
    chunks = ''.join(json.dumps(r, ensure_ascii=False) + '\n' for r in rows_1).encode('utf-8')
    (HERE / 'chunks.jsonl').write_bytes(chunks)
    a = write_card(HERE / 'cards' / 'a.md', card_a())
    dump(HERE / 'cards' / 'a.json', card_a())
    b = write_card(HERE / 'cards' / 'b.md', card_b())
    write_card(HERE / 'cards' / 'c.md', card_c())
    for name, fm in legacy_cards().items():
        write_card(HERE / 'cards' / 'legacy' / name, fm)
    (HERE / 'cards' / 'legacy' / 'bad_header.md').write_bytes(
        b'---\ntitle: [broken\nresearch_question: Is deeper better?\n---\n\nThe header above is not YAML.\n')
    (HERE / 'cards' / 'legacy' / 'note.md').write_bytes(
        b'# Reading note\n\nResNet-152 has 19.38% top-1 error in table 4; check the 5.71 rows.\n')
    second = HERE / 'paper2'
    second.mkdir(exist_ok=True)
    (second / 'paper.md').write_bytes(paper_text('Wide Residual Nets (synthetic sample)', PASSAGES_2).encode('utf-8'))
    (second / 'chunks.jsonl').write_bytes(''.join(json.dumps(r, ensure_ascii=False) + '\n'
                                                  for r in chunk_rows(P2, PASSAGES_2)).encode('utf-8'))
    fields = {'research_question': 'Is a wider residual net better than a deeper one?',
              'research_object': ['ImageNet 2012 classification'], 'method': ['Widening residual blocks'],
              'key_results': 'WRN-50-2 has 20.10% top-1 error on ImageNet validation.',
              'author_conclusion': 'Width can replace depth.', 'boundary_conditions': ['single-crop testing']}
    fm = build(fields, {name: [anchor(2, None, '3. Results p.4', paper=P2)] for name in card_writer.CONTENT_FIELDS},
               paper=P2, title='[Sample] Wide Residual Nets')
    write_card(second / 'card.md', finished(fm, key_data=[], comparisons=[], checks=checked(),
                                            limits={'limitations': [], 'outlook': []}))

    source_sha = sha(source)
    refs = {name: {'source_sha256': source_sha, 'job_id': job, 'artifact_id': 'core-card', 'sha256': sha(data)}
            for name, job, data in (('a', 'sample-job-a', a), ('b', 'sample-job-b', b))}
    first = version_record(refs['a'], a, sha(chunks))
    second_version = version_record(refs['b'], b, sha(chunks), parent=first)
    # Kept under short names: tests/card_entries_samples.py lays them out as the library does.
    folder = HERE / 'card_versions'
    for revision, record in ((1, first), (2, second_version)):
        dump(folder / f'version-{revision}.json', record)
    dump(folder / 'paper.json', {
        'record_schema_version': RECORD_SCHEMA_VERSION, 'source_sha256': source_sha,
        'paper_id': paper_row_id(source_sha),
        'versions': [{'card_version_id': record['card_version_id'], 'revision': revision,
                      'job_id': record['card_ref']['job_id'], 'card_sha256': record['card_ref']['sha256'],
                      'parent_card_version_id': record['parent_card_version_id'], 'published_at': published}
                     for revision, record, published in ((1, first, '2026-12-01T22:10+09:00'),
                                                         (2, second_version, '2026-12-03T10:05+09:00'))],
        'current': {'card_version_id': second_version['card_version_id'], 'card_ref': refs['b']}})


if __name__ == '__main__':
    main()
