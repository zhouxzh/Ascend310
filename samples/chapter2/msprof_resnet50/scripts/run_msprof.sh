#!/usr/bin/env bash
set -eo pipefail

if [[ $# -lt 3 || $# -gt 5 ]]; then
  echo "usage: $0 <resnet50.om> <input.bin> <run-dir> [warmup] [loops]" >&2
  exit 2
fi

MODEL_PATH=$1
INPUT_PATH=$2
RUN_DIR=$3
WARMUP=${4:-10}
LOOPS=${5:-100}
SCRIPT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)

source /usr/local/miniconda3/etc/profile.d/conda.sh
conda activate ascend
export PYTHONNOUSERSITE=1
source /usr/local/Ascend/ascend-toolkit/set_env.sh

command -v msprof >/dev/null
command -v python >/dev/null
test -f "${MODEL_PATH}"
test -f "${INPUT_PATH}"
mkdir -p "${RUN_DIR}/profile" "${RUN_DIR}/output" "${RUN_DIR}/artifact"

msprof \
  --output="${RUN_DIR}/profile" \
  python -B "${SCRIPT_DIR}/run_om.py" \
  --model "${MODEL_PATH}" \
  --input "${INPUT_PATH}" \
  --output "${RUN_DIR}/output/resnet50_output_0.bin" \
  --summary "${RUN_DIR}/artifact/run_summary.json" \
  --warmup "${WARMUP}" \
  --loops "${LOOPS}"

echo "summary: ${RUN_DIR}/artifact/run_summary.json"
echo "profile: ${RUN_DIR}/profile"
