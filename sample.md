# Chapter 1 Introduction

## 1.1 Motivation

Deep neural networks changed how computers read images and text [1]. Training very deep networks used to be difficult, and residual connections made it practical [2].

## 1.2 Objectives

This sample project builds an image classifier and studies how it is trained. It is an invented report that only demonstrates Citation Explorer.

# Chapter 2 Literature Review

## 2.1 Related Work

He et al. showed that residual networks with many layers can still be optimized well [2]. Attention-based models replaced recurrence in machine translation [4].

## 2.2 Limitations of Existing Work

Large models can overfit when little data is available, and dropout is one way to reduce this problem [3].

# Chapter 3 Methodology

## 3.1 Model Design

We use a residual network as the backbone [2] and apply dropout before the final layer [3].

## 3.2 Training and Evaluation

We use the Adam optimizer, following its standard settings [5]. The accuracy is compared with a baseline [8].

# References

[1] Y. LeCun, Y. Bengio, and G. Hinton, "Deep learning," Nature, vol. 521, pp. 436-444, 2015.
[2] K. He, X. Zhang, S. Ren, and J. Sun, "Deep residual learning for image recognition," in Proc. CVPR, 2016.
[3] N. Srivastava, G. Hinton, A. Krizhevsky, I. Sutskever, and R. Salakhutdinov, "Dropout: A simple way to prevent neural networks from overfitting," Journal of Machine Learning Research, 2014.
[4] A. Vaswani et al., "Attention is all you need," in Proc. NeurIPS, 2017.
[5] D. P. Kingma and J. Ba, "Adam: A method for stochastic optimization," in Proc. ICLR, 2015.
[6] S. Ioffe and C. Szegedy, "Batch normalization: Accelerating deep network training by reducing internal covariate shift," in Proc. ICML, 2015.
