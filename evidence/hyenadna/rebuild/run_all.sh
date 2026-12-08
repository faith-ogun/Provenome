#!/usr/bin/env bash
# Coding vs Intergenomic, 10 epochs, three seeds; then Human Enhancers Cohn (max_length 500, as in the README example), three seeds.
cd "$(dirname "$0")"
PY="${PYTHON:-.venv/bin/python}"  # a Python with requirements.txt installed
for s in 2222 1 2; do
  "$PY" finetune.py --dataset demo_coding_vs_intergenomic_seqs --epochs 10 --seed $s --out runs/coding_seed$s.jsonl 2>&1 | grep -v -i "warn\|fft\|backward"
done
for s in 2222 1 2; do
  "$PY" finetune.py --dataset human_enhancers_cohn --epochs 10 --max-length 500 --seed $s --out runs/cohn_seed$s.jsonl 2>&1 | grep -v -i "warn\|fft\|backward"
done
echo ALL DONE
