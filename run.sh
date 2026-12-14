#!/bin/bash
# Full pipeline: preprocess -> calibrate -> train all runs (20 epochs) -> robustness -> tables -> figures -> XAI.
# Finished runs are skipped, so the script is safe to re-run.
set -e
cd "$(dirname "$0")/src"
mkdir -p ../runs ../results/figures ../results/tables

python3 data.py
[ -f ../cache/calib.json ] && [ -f ../cache/real_stats.csv ] || python3 degrade.py

train() {  # backbone method
  name="$1-$2"
  [ -f ../runs/$name/result.json ] && return
  echo "=== $(date +%T) $name"
  python3 -W ignore train.py --backbone $1 --method $2 > ../runs/$name.log 2>&1
  grep RESULT ../runs/$name.log | cut -c1-200
}
# main comparison first, then backbone baselines, ablation, and generality on a second backbone
for m in base rand degracon; do train convnext_t $m; done
for b in resnet50 densenet121 effnet_b3 vit_s swin_t; do train $b base; done
for m in ord cal cal_kl cal_emd; do train convnext_t $m; done
for m in rand degracon; do train effnet_b3 $m; done

python3 -W ignore robustness.py
python3 -W ignore stats.py
python3 -W ignore diagrams.py
python3 -W ignore figures.py
python3 -W ignore xai.py
echo "=== done $(date +%T)"
