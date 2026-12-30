#!/usr/bin/env bash
# Full Scenario A experiment suite — runs STRICTLY SEQUENTIALLY on one local GPU
# (no concurrent conditions competing for GPU, per OASIS AGENTS.md guidance).
set -euo pipefail

OASIS_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OUTER_DIR="$(cd "$OASIS_DIR/.." && pwd)"
PY=/home/agent1/miniconda3/envs/oasis/bin/python
RESULTS_DIR="$OUTER_DIR/document_prepare/04_experimental_results"
LOCAL_URL="${LOCAL_URL:-http://127.0.0.1:8083/v1}"
MODEL_NAME="${MODEL_NAME:-gemma4-e2b-16k}"

cd "$OASIS_DIR"
export PYTHONPATH=.

echo "=== [1/3] Main M0-M4 (6 conditions x 3 seeds x 50 public agents, local Gemma multi-step) ==="
"$PY" -B crisis/run_M0_M4.py \
  --llm-mode local --local-url "$LOCAL_URL" --model-name "$MODEL_NAME" --max-concurrency 8 \
  --num-public-agents 50 --conditions M0 M1 M2 M3-R M3-B M4 --seeds 42 43 44 \
  --output-dir "$RESULTS_DIR/m0_m4_main_gemma_50a" --resume

echo "=== [2/3] Sensitivity: delayed evidence E4 R4->R5 (IntervenSim C3 style counterfactual) ==="
"$PY" -B crisis/run_M0_M4.py \
  --llm-mode local --local-url "$LOCAL_URL" --model-name "$MODEL_NAME" --max-concurrency 8 \
  --num-public-agents 50 --conditions M2 M3-R M3-B M4 --seeds 42 43 44 --delayed-evidence \
  --output-dir "$RESULTS_DIR/sens_delayed_e4_gemma_50a" --resume

echo "=== [3/3] Sensitivity: same-round redistribution of Blue responses ==="
"$PY" -B crisis/run_M0_M4.py \
  --llm-mode local --local-url "$LOCAL_URL" --model-name "$MODEL_NAME" --max-concurrency 8 \
  --num-public-agents 50 --conditions M2 M4 --seeds 42 43 44 --same-round-redistribution \
  --output-dir "$RESULTS_DIR/sens_same_round_gemma_50a" --resume

echo "=== [4/4] Adaptation branch diagnostic from common snapshot (local LLM) ==="
"$PY" -B crisis/diagnose_adaptation.py \
  --llm-mode local --local-url "$LOCAL_URL" --model-name "$MODEL_NAME" --max-concurrency 8 \
  --branch-at-round 3 --num-public-agents 20 --trials 8 --seed 42 \
  --output-dir "$RESULTS_DIR/adaptation_branch_diag_local_gemma"

echo "=== ALL EXPERIMENT GROUPS COMPLETED ==="
