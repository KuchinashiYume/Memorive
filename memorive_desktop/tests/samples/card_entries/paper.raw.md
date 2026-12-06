# Deep Stacked Residual Nets (synthetic sample)

<!-- memorive:page:1 -->

## 1. Introduction

Is learning better networks as easy as stacking more layers? Deeper plain networks show a degradation problem: their training error rises with depth.

We present a residual learning framework to ease the training of networks that are substantially deeper than those used before.

<!-- memorive:page:3 -->

## 3. Method

We adopt batch normalization right after each convolution and before activation. All error rates are measured with 10-crop testing on the validation set unless stated otherwise.

<!-- memorive:page:5 -->

## 4.1 ImageNet classification

On the ImageNet 2012 validation set (1000 classes), the 152-layer residual net has 21.43% top-1 error with 10-crop testing.

<!-- memorive:page:6 -->

Table 3. Error rates (%, 10-crop testing) on ImageNet validation.

| model | top-1 err. | top-5 err. |
|---|---|---|
| plain-34 | 28.54 | 10.02 |
| ResNet-34 A | 25.03 | 7.76 |
| ResNet-34 B | 24.52 | 7.46 |
| ResNet-50 | 22.85 | 6.71 |
| ResNet-152 | 21.43 | 5.71 |

Table 4. Error rates (%) of single-model results on the ImageNet validation set.

| method | top-1 err. | top-5 err. |
|---|---|---|
| VGG-16 | 28.07 | 9.33 |
| PReLU-net | 24.27 | 5.71 |
| ResNet-34 B | 21.84 | 5.71 |
| ResNet-152 | 19.38 | 4.49 |

<!-- memorive:page:7 -->

## 4.2 CIFAR-10

On CIFAR-10, the 110-layer ResNet reaches 6.43% test error (mean of 5 runs), while plain-56 has higher training error than plain-20.

<!-- memorive:page:8 -->

## 4.3 Object detection on COCO

Table 8. Object detection mAP (%) on COCO validation, Faster R-CNN.

| network | mAP@.5 | mAP@[.5, .95] |
|---|---|---|
| VGG-16 | 41.5 | 21.2 |
| ResNet-101 | 48.4 | 27.2 |

The detection implementation is the same for both networks, so the 6.0 point gain in mAP@[.5, .95], a 28% relative improvement, comes from the better network.

<!-- memorive:page:9 -->

## 5. Discussion

The 1202-layer network may overfit on this small dataset. Combining it with stronger regularization will be studied in the future.

Residual nets are easy to optimize and gain accuracy from considerably increased depth.

<!-- memorive:page:10 -->

Table 9. Training time per epoch (hours) on 8 GPUs.

| model | hours |
|---|---|
| ResNet-152 | 33.33 |
