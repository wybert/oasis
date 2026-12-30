#!/usr/bin/env bash
# Scenario A v2 experiment suite (after executor-level global evidence-query dedup fix).
# Keeps v1 results untouched for audit transparency. Strictly sequential on GPU.
set -euo pipefail

OASIS_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OUTER_DIR="$(cd "$OASIS_DIR/.." && pwd)"
PY=/home/agent1/miniconda3/envs/oasis/bin/python
RESULTS_DIR="$OUTER_DIR/document_prepare/04_experimental_results"
LOCAL_URL="${LOCAL_URL:-http://127.0.0.1:8083/v1}"
MODEL_NAME="${MODEL_NAME:-gemma4-e2b-16k}"

cd "$OASIS_DIR"
export PYTHONPATH=.

echo "=== [v2 1/3] Main M0-M4 with global query dedup in executor ==="
"$PY" -B crisis/run_M0_M4.py \
  --llm-mode local --local-url "$LOCAL_URL" --model-name "$MODEL_NAME" --max-concurrency 8 \
  --num-public-agents 50 --conditions M0 M1 M2 M3-R M3-B M4 --seeds 42 43 44 \
  --output-dir "$RESULTS_DIR/m0_m4_main_gemma_50a_v2_dedupfix" --resume

echo "=== [v2 2/3] Sensitivity: delayed evidence E4 R4->R5 (dedupfix baseline) ==="
"$PY" -B crisis/run_M0_M4.py \
  --llm-mode local --local-url "$LOCAL_URL" --model-name "$MODEL_NAME" --max-concurrency 8 \
  --num-public-agents 50 --conditions M2 M3-R M3-B M4 --seeds 42 43 44 --delayed-evidence \
  --output-dir "$RESULTS_DIR/sens_delayed_e4_gemma_50a_v2_dedupfix" --resume

echo "=== [v2 3/3] Sensitivity: same-round redistribution (dedupfix baseline) ==="
"$PY" -B crisis/run_M0_M4.py \
  --llm-mode local --local-url "$LOCAL_URL" --model-name "$MODEL_NAME" --max-concurrency 8 \
  --num-public-agents 50 --conditions M2 M4 --seeds 42 43 44 --same-round-redistribution \
  --output-dir "$RESULTS_DIR/sens_same_round_gemma_50a_v2_dedupfix" --resume

echo "=== ALL V2 EXPERIMENT GROUPS COMPLETED ==="
