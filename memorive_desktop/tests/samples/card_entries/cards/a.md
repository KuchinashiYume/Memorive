---
title: '[Sample] Deep Stacked Residual Nets'
research_question: Is learning better networks as easy as stacking more layers?
research_object:
- ImageNet 2012 classification (1000 classes)
- CIFAR-10
- COCO object detection
method:
- Residual learning with identity shortcuts
- Batch normalization after each convolution; 10-crop testing on the validation set
key_results: On COCO validation, ResNet-101 reaches 27.2% mAP@[.5, .95] against 21.2% for VGG-16; on ImageNet validation the 152-layer net has 21.43% top-1 error (10-crop).
author_conclusion: Residual nets are easy to optimize and gain accuracy from considerably increased depth.
boundary_conditions:
- Error rates are measured with 10-crop testing on the ImageNet validation set.
- The COCO gain uses the same Faster R-CNN implementation for both networks.
source_anchor:
  paper_id: DOC_5A3E5A3E5A3E5A3E
  section_page: null
  chunk_id: null
  by_field:
    research_question:
    - chunk_id: DOC_5A3E5A3E5A3E5A3E#c0001
      quote: Is learning better networks as easy as stacking more layers?
      section_page: 1. Introduction p.1
    research_object:
    - chunk_id: DOC_5A3E5A3E5A3E5A3E#c0004
      quote: null
      section_page: 4.1 ImageNet classification p.5
    - chunk_id: DOC_5A3E5A3E5A3E5A3E#c0009
      quote: null
      section_page: 4.2 CIFAR-10 p.7
    - chunk_id: DOC_5A3E5A3E5A3E5A3E#c0010
      quote: null
      section_page: 4.3 Object detection on COCO p.8
    method:
    - chunk_id: DOC_5A3E5A3E5A3E5A3E#c0002
      quote: null
      section_page: 1. Introduction p.1
    - chunk_id: DOC_5A3E5A3E5A3E5A3E#c0003
      quote: We adopt batch normalization right after each convolution and before activation.
      section_page: 3. Method p.3
    key_results:
    - chunk_id: DOC_5A3E5A3E5A3E5A3E#c0004
      quote: null
      section_page: 4.1 ImageNet classification p.5
    - chunk_id: DOC_5A3E5A3E5A3E5A3E#c0011
      quote: '| ResNet-101 | 48.4 | 27.2 |'
      section_page: 4.3 Object detection on COCO p.8
    - chunk_id: DOC_5A3E5A3E5A3E5A3E#c0006
      quote: '| ResNet-152 | 21.43 | 5.71 |'
      section_page: 4.1 ImageNet classification p.6
    - chunk_id: DOC_5A3E5A3E5A3E5A3E#c0006
      quote: '| ResNet-50 | 22.85 | 6.71 |'
      section_page: 4.1 ImageNet classification p.6
    author_conclusion:
    - chunk_id: DOC_5A3E5A3E5A3E5A3E#c0014
      quote: Residual nets are easy to optimize and gain accuracy from considerably increased depth.
      section_page: 5. Discussion p.9
    boundary_conditions:
    - chunk_id: DOC_5A3E5A3E5A3E5A3E#c0006
      quote: null
      section_page: 4.1 ImageNet classification p.6
    - chunk_id: DOC_5A3E5A3E5A3E5A3E#c0005
      quote: Table 3. Error rates (%, 10-crop testing) on ImageNet validation.
      section_page: 4.1 ImageNet classification p.6
    - chunk_id: DOC_5A3E5A3E5A3E5A3E#c0003
      quote: All error rates are measured with 10-crop testing on the validation set unless stated otherwise.
      section_page: 3. Method p.3
    - chunk_id: DOC_5A3E5A3E5A3E5A3E#c0012
      quote: The detection implementation is the same for both networks
      section_page: 4.3 Object detection on COCO p.8
key_data:
- value: '21.43'
  unit: '%'
  metric: top-1 error
  sample: 'sample/control: ResNet-152 | phase/time: ImageNet validation, 10-crop testing | subprocess: Not given | comparator: Not given'
  stat: 'stat_type: single value | n: Not given | significance: Not given'
  quote: '| ResNet-152 | 21.43 | 5.71 |'
  chunk_id: DOC_5A3E5A3E5A3E5A3E#c0006
  needs_review: true
  credibility: verified
  credibility_note: null
  danger: null
- value: '19.38'
  unit: '%'
  metric: top-1 error (single model)
  sample: 'sample/control: ResNet-152 single model | phase/time: ImageNet validation | subprocess: Not given | comparator: PReLU-net'
  stat: 'stat_type: single value | n: Not given | significance: Not given'
  quote: '| ResNet-152 | 19.38 | 4.49 |'
  chunk_id: DOC_5A3E5A3E5A3E5A3E#c0008
  needs_review: true
  credibility: verified
  credibility_note: null
  danger: null
- value: '5.71'
  unit: '%'
  metric: top-5 error (single model)
  sample: 'sample/control: ResNet-34 B | phase/time: ImageNet validation | subprocess: projection shortcuts for increasing dimensions | comparator: PReLU-net'
  stat: 'stat_type: single value | n: Not given | significance: Not given'
  quote: '| ResNet-34 B | 21.84 | 5.71 |'
  chunk_id: DOC_5A3E5A3E5A3E5A3E#c0008
  needs_review: false
  credibility: verified
  credibility_note: null
  danger: null
- value: '5.71'
  unit: '%'
  metric: top-5 error
  sample: 'sample/control: Not given | phase/time: ImageNet validation | subprocess: Not given | comparator: Not given'
  stat: 'stat_type: single value | n: Not given | significance: Not given'
  quote: '5.71'
  chunk_id: DOC_5A3E5A3E5A3E5A3E#c0008
  needs_review: true
  credibility: unknown
  credibility_note: null
  danger: Unverified value; check the source before citing.
- value: '48.4'
  unit: '%'
  metric: mAP@.5 on COCO validation
  sample: 'sample/control: ResNet-101 | phase/time: COCO validation | subprocess: Faster R-CNN | comparator: VGG-16'
  stat: 'stat_type: single value | n: Not given | significance: Not given'
  quote: '| ResNet-101 | 48.4 | 27.2 |'
  chunk_id: DOC_5A3E5A3E5A3E5A3E#c0011
  needs_review: false
  credibility: verified
  credibility_note: null
  danger: null
- value: '27.2'
  unit: '%'
  metric: mAP@[.5, .95] on COCO validation
  sample: 'sample/control: ResNet-101 | phase/time: COCO validation | subprocess: Faster R-CNN | comparator: VGG-16'
  stat: 'stat_type: single value | n: Not given | significance: Not given'
  quote: '| ResNet-101 | 48.4 | 27.2 |'
  chunk_id: DOC_5A3E5A3E5A3E5A3E#c0011
  needs_review: true
  credibility: verified
  credibility_note: null
  danger: null
- value: '6.43'
  unit: '%'
  metric: test error on CIFAR-10
  sample: 'sample/control: 110-layer ResNet | phase/time: CIFAR-10 test set | subprocess: Not given | comparator: plain-56'
  stat: 'stat_type: mean | n: 5 | significance: Not given'
  quote: the 110-layer ResNet reaches 6.43% test error (mean of 5 runs)
  chunk_id: DOC_5A3E5A3E5A3E5A3E#c0009
  needs_review: true
  credibility: anchor_uncertain
  credibility_note: the number of runs is in the text, not in a table
  danger: null
comparison_context:
- object: plain nets vs residual nets on CIFAR-10
  condition: CIFAR-10, identity shortcuts
  groups:
  - plain-20
  - plain-56
  - ResNet-20
  - ResNet-56
  - ResNet-110
  scale: classification error (%)
  time: Not given
  scenario: CIFAR-10 image classification
  applicability: Deeper plain nets have higher training error; residual nets gain accuracy with depth
- object: 18-layer vs 34-layer nets on ImageNet
  condition: ImageNet validation, 10-crop testing, zero-padding shortcuts
  groups:
  - plain-18
  - plain-34
  - ResNet-18
  - ResNet-34 A
  scale: top-1 error (%)
  time: Not given
  scenario: ImageNet classification
  applicability: The 34-layer plain net is worse than the 18-layer one; the residual net reverses this
- object: shortcut options A, B and C
  condition: ResNet-34 variants, ImageNet validation, 10-crop testing
  groups:
  - plain-34
  - ResNet-34 A
  - ResNet-34 B
  - ResNet-34 C
  scale: top-1 and top-5 error (%)
  time: Not given
  scenario: ImageNet classification
  applicability: Projection shortcuts are not essential
- object: single-model results against earlier methods
  condition: ImageNet validation, single model
  groups:
  - VGG-16
  - PReLU-net
  - ResNet-34 B
  - ResNet-152
  scale: top-1 and top-5 error (%)
  time: Not given
  scenario: ImageNet classification
  applicability: ResNet-152 has the lowest single-model error
- object: VGG-16 vs ResNet-101 for object detection
  condition: Faster R-CNN, the same detection implementation, COCO validation
  groups:
  - VGG-16
  - ResNet-101
  scale: mAP (%)
  time: Not given
  scenario: COCO object detection
  applicability: The gain comes from the better network
author_limitations_outlook:
  limitations:
  - quote: The 1202-layer network may overfit on this small dataset.
    chunk_id: DOC_5A3E5A3E5A3E5A3E#c0013
  outlook:
  - quote: Combining it with stronger regularization will be studied in the future.
    chunk_id: DOC_5A3E5A3E5A3E5A3E#c0013
terms:
- term: residual learning
  definition: layers fit a residual mapping instead of the mapping
citations: []
field_credibility:
  research_question:
    credibility: verified
    note: null
    danger: null
  research_object:
    credibility: verified
    note: null
    danger: null
  method:
    credibility: verified
    note: null
    danger: null
  key_results:
    credibility: verified
    note: null
    danger: null
  author_conclusion:
    credibility: verified
    note: null
    danger: null
  boundary_conditions:
    credibility: anchor_uncertain
    note: the table and the method passage both say it
    danger: null
completion_status: complete
omissions: []
review_status: active
is_derived: false
data_ownership: self
schema_version: 6
distill_model: sample-model
distilled_at: 2026-12-01T21:57+09:00
---

<!-- Body: human-readable faithful summary (structured fields + key_data + 3 auxiliaries [comparison / limitations-outlook / terms-citations] all in frontmatter; auxiliaries stored-only in Core). Personal analysis goes to KNOWLEDGE_FEEDBACK, not the card. -->
