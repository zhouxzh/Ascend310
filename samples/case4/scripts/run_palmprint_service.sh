#!/usr/bin/env bash
set -eo pipefail

release_root=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)
case "$release_root" in
  /home/HwHiAiUser/Documents/Ascend310/deployments/case4/8t/*) tier=8t ;;
  /home/HwHiAiUser/Documents/Ascend310/deployments/case4/20t/*) tier=20t ;;
  *) echo "Invalid Ascend 310B case4 release root: $release_root" >&2; exit 1 ;;
esac

release_id=$(basename "$release_root")
asset_root="${PALMPRINT_MODEL_ASSET_ROOT:-/home/HwHiAiUser/Documents/Ascend310/assets/case4/models/$tier/$release_id}"
test -d "$asset_root/models/om"
: "${PALMPRINT_CAMERA_SPECTRUM:?set PALMPRINT_CAMERA_SPECTRUM to visible or infrared}"
case "$PALMPRINT_CAMERA_SPECTRUM" in
  visible|infrared) ;;
  *) echo "PALMPRINT_CAMERA_SPECTRUM must be visible or infrared" >&2; exit 1 ;;
esac

source /usr/local/miniconda3/etc/profile.d/conda.sh
conda activate ascend
export PYTHONNOUSERSITE=1
source /usr/local/Ascend/ascend-toolkit/set_env.sh
set -u
export PALMPRINT_ROOT="$release_root"
export PALMPRINT_MODEL_ASSET_ROOT="$asset_root"
export PALMPRINT_PROFILE=test
export PALMPRINT_CAMERA_MODALITY=palmprint
# Debug capture is opt-in because every saved camera frame is biometric data.
# The caller may set these before launching this script for a bounded session.
export PALMPRINT_DETECTOR_DEBUG_CAPTURE="${PALMPRINT_DETECTOR_DEBUG_CAPTURE:-0}"
export PALMPRINT_DETECTOR_DEBUG_CAPTURE_MAX_FRAMES="${PALMPRINT_DETECTOR_DEBUG_CAPTURE_MAX_FRAMES:-120}"
export PALMPRINT_DETECTOR_DEBUG_CAPTURE_MIN_INTERVAL_SECONDS="${PALMPRINT_DETECTOR_DEBUG_CAPTURE_MIN_INTERVAL_SECONDS:-1.0}"

cd "$release_root"
exec python -m palmprint_workbench.api --host 0.0.0.0 --port "${1:-7860}"
