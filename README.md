# DegraCon-DR

**Quality-Calibrated Consistency Learning for Robust Diabetic Retinopathy Grading**

Code and manuscript (EAI Endorsed Transactions format) for our study on the DeepDRiD regular-fundus dataset.

## Idea

Screening with low-cost cameras produces blurred, hazy, badly lit images. DeepDRiD gives a human
quality rating (clarity, artefact) for every image. We use these ratings to calibrate a degradation simulator,
then train the grader to stay consistent between a clean image and its realistically degraded copy.

1. **Quality-calibrated degradation.** We use five photometric degradations: defocus blur, cataract haze,
   uneven illumination, lashes/dust/glare, and low light with noise. Their severity is set so that the degraded
   image's band-pass sharpness matches real training images at a human clarity or artefact level.
   This sharpness measure correlates with human clarity (Spearman ρ = 0.69 on train, 0.72 on test).
2. **Ordinal EMD consistency.** A squared Earth Mover's Distance links the clean and degraded predictions, so a 0↔4 error costs more than a 0↔1 error.
3. **CAM stability.** The exact class activation map should not move when the image is degraded.

Backbone: ConvNeXt-T, 384 px input, 20 epochs, one run per setting (seed 0).

## Dataset

[DeepDRiD](https://github.com/deepdrdoc/DeepDRiD) regular fundus images: 2,000 images from 500 patients,
using the official train/val/test split (1,200 / 400 / 400). Place the data in `deepdrid/` (layout as distributed).

## Project layout

```
run.sh            full pipeline (safe to re-run; finished runs are skipped)
src/
  config.py       paths, backbones, methods, settings
  data.py         label loading, fundus crop + 512 px cache, dataset
  degrade.py      degradation simulator, sharpness statistic, calibration
  model.py        backbone + exact-CAM head, ordinal / consistency / CAM losses
  train.py        one training run (checkpoint, test predictions, params / GFLOPs / latency)
  robustness.py   corruption benchmark (5 types x 5 levels x 2 schemes) + CAM stability
  stats.py        all tables and statistical tests
  diagrams.py     Fig. 1 methodology and Fig. 2 architecture diagrams
  figures.py      figures from predictions and tables
  xai.py          Grad-CAM++, deletion/insertion faithfulness, t-SNE
paper/            EAI Endorsed Transactions manuscript (main.tex, main.pdf, tables/, figures/)
results/
  figures/        fig*.pdf / fig*.png
  tables/         T*.csv (+ .tex for the main tables)
```

## Run

```bash
./run.sh
```

Requirements: PyTorch, timm, OpenCV, scikit-learn, SciPy, statsmodels, pandas, matplotlib, grad-cam.

## Experiments

| Run | Purpose |
|---|---|
| ResNet-50, DenseNet-121, EfficientNet-B3, ViT-S/16, Swin-T, ConvNeXt-T (baseline) | backbone comparison |
| ConvNeXt-T: base → ord → rand / cal → cal_kl → cal_emd → degracon | ablation |
| EfficientNet-B3: rand, degracon | does the method generalise to another backbone? |

**Metrics:** quadratic weighted kappa (QWK, the official DeepDRiD metric), accuracy, macro-F1, macro-AUC, and
referable-DR (grade ≥ 2) AUC, sensitivity and specificity. Model cost: parameters, GFLOPs, ms per image.

**Robustness:** every test image is degraded with 5 types × 5 levels. Under the *calibrated* scheme, levels
L1–L4 match real images of clarity 8 / 6 / 4 / 1 and L5 goes beyond the worst. Under the *fixed* scheme,
severity runs 0.2 … 1.0. We report mean QWK, the drop from clean, CAM cosine / IoU stability and the prediction flip rate.
We also evaluate separately on the real poor-quality test images (overall quality = 0, n = 220).

**Statistics:** bootstrap 95% CIs for QWK, paired bootstrap of ΔQWK, McNemar, DeLong (referable AUC), Wilcoxon
over the 50 corruption conditions, Friedman + Nemenyi critical difference, and KS / Wasserstein distance for the simulator fit.

**XAI:** Grad-CAM++ on clean and degraded images, deletion/insertion faithfulness with a Wilcoxon test,
agreement between the exact CAM and Grad-CAM++, and t-SNE with feature cosine similarity between clean and degraded images.

## Outputs

| Table | Content |
|---|---|
| T1 | dataset statistics |
| T2 | backbone comparison + cost |
| T3 | ablation (clean test set) |
| T4 / T4b | robustness summary / per-degradation type |
| T5 | real good- vs poor-quality images |
| T6 | significance tests, DegraCon-DR vs every model |
| T7 | calibration fit (KS, Wasserstein) |
| T8 / T9 | XAI faithfulness / feature invariance |

| Figure | Content |
|---|---|
| 1 | methodology overview |
| 2 | DegraCon-DR architecture |
| 3 | calibration: sharpness vs human clarity; simulated vs real distribution |
| 4 | degradation types and calibrated levels |
| 5 | robustness curves (calibrated and fixed schemes) |
| 6 | critical-difference diagram |
| 7 | QWK gain heatmap (type × level) |
| 8 | confusion matrices + referable-DR ROC |
| 9 | QWK by real human clarity |
| 10 | Grad-CAM++ grid (clean / degraded) |
| 11 | deletion / insertion curves |
| 12 | t-SNE of clean vs degraded features |

## Related work this builds on

Quality-guided DR grading (Zhou et al., OMIA 2018), corruption-aware training with random degradations (Ahmad et al.,
Research Square preprint, 2026) and joint enhancement, segmentation and grading for low-quality images (IELS-DR, ACM CF 2025).
Our differences are that degradation severity is calibrated to human quality labels, consistency between clean and degraded
views is ordinal (EMD), and CAM stability is an explicit objective. All references are verified in `paper/references_report.md`.

## Licence

The DeepDRiD data keeps its own licence (`deepdrid/LICENSE`).
