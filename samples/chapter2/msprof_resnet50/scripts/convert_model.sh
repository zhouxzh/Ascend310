#!/usr/bin/env bash
set -eo pipefail

if [[ $# -ne 2 ]]; then
  echo "usage: $0 <resnet50.onnx> <output-prefix>" >&2
  echo "example: $0 /path/resnet50.onnx /path/build/resnet50_bs1" >&2
  exit 2
fi

ONNX_PATH=$1
OUTPUT_PREFIX=$2
SOC_VERSION=${SOC_VERSION:-Ascend310B4}
OUTPUT_DIR=$(dirname "${OUTPUT_PREFIX}")
ATC_LOG="${OUTPUT_PREFIX}.atc.log"

source /usr/local/miniconda3/etc/profile.d/conda.sh
conda activate ascend
export PYTHONNOUSERSITE=1
source /usr/local/Ascend/ascend-toolkit/set_env.sh
export TE_PARALLEL_COMPILER=${TE_PARALLEL_COMPILER:-1}
export MAX_COMPILE_CORE_NUMBER=${MAX_COMPILE_CORE_NUMBER:-1}

command -v atc >/dev/null
test -f "${ONNX_PATH}"
mkdir -p "${OUTPUT_DIR}"

atc \
  --model="${ONNX_PATH}" \
  --framework=5 \
  --output="${OUTPUT_PREFIX}" \
  --input_format=NCHW \
  --input_shape="actual_input_1:1,3,224,224" \
  --precision_mode=force_fp16 \
  --soc_version="${SOC_VERSION}" \
  2>&1 | tee "${ATC_LOG}"

test -f "${OUTPUT_PREFIX}.om"
sha256sum "${OUTPUT_PREFIX}.om" | tee "${OUTPUT_PREFIX}.om.sha256"
