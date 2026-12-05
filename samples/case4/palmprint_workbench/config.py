"""Runtime configuration for the palmprint recognition workbench."""

from __future__ import annotations

import os
from pathlib import Path


# ``config.py`` now lives inside the installable package.  Resolve assets from
# the explicit release root (when supplied) or the package's parent directory;
# never use the package directory itself as the project root.
_PACKAGE_DIR = Path(__file__).resolve().parent
_CONFIGURED_ROOT = os.environ.get("PALMPRINT_ROOT")
ROOT = (
    Path(_CONFIGURED_ROOT).expanduser().resolve()
    if _CONFIGURED_ROOT
    else _PACKAGE_DIR.parent.resolve()
)
# Model assets may be supplied by a tier-specific, hash-verified package outside
# the source release.  Other runtime state intentionally remains in ROOT.
_CONFIGURED_MODEL_ASSET_ROOT = os.environ.get("PALMPRINT_MODEL_ASSET_ROOT")
MODEL_ASSET_ROOT = (
    Path(_CONFIGURED_MODEL_ASSET_ROOT).expanduser().resolve()
    if _CONFIGURED_MODEL_ASSET_ROOT
    else ROOT
)
MODEL_DIR = MODEL_ASSET_ROOT / "models"
DATA_DIR = ROOT / "data"
REPORT_DIR = ROOT / "reports"
TEMPLATE_DIR = DATA_DIR / "templates"
CAPTURE_DIR = DATA_DIR / "captures"
DATASET_DIR = DATA_DIR / "datasets"
REGISTRY_PATH = MODEL_DIR / "registry.json"

ROI_SIZE = 128
# Full-frame recognition uses the detector crop. This identifier isolates its
# templates and calibration from the former fixed-guide release.
ROI_PIPELINE_ID = "nanodet_palm_bbox_v1"
FIXED_ROI_SIDE_RATIO = 0.90
FIXED_ROI_CENTER_X = 0.50
FIXED_ROI_CENTER_Y = 0.50
MIN_SHARPNESS = 30.0
MIN_ROI_BRIGHTNESS = 12.0
MAX_ROI_BRIGHTNESS = 245.0
MAX_CLIPPED_RATIO = 0.35
MIN_ENROLL_SAMPLES = 5
MAX_ENROLL_SAMPLES = 5
TOP_K = 5
# This is an initial value, not a model-quality claim. The API returns its
# source with every decision so callers can distinguish it from measured
# calibration.
DEFAULT_THRESHOLD = 0.60
DEFAULT_THRESHOLD_SOURCE = "teaching_default_uncalibrated"
SUPPORTED_BACKEND = "npu"
SUPPORTED_PRECISION = "mixed_fp16"
PALM_REJECT_GATE_ID = "palm_reject_efficientnet_b0"
PALM_REJECT_GATE_IDS = (
    "palm_reject_efficientnet_b0",
    "palm_reject_lcnet_100",
    "palm_reject_nanodet_shufflenetv2_x1",
)
# The automatic registration worker owns the V4L2 session.  These are
# deliberately conservative defaults for a USB visible-light camera and can
# be tuned through a future calibration release without changing templates.
AUTO_ENROLL_COUNTDOWN_SECONDS = 3.0
# Retained as a zero-valued compatibility symbol for older board-side tests;
# production enrollment no longer has a background-reference phase.
AUTO_ENROLL_BACKGROUND_SECONDS = 0.0
AUTO_ENROLL_FRAME_INTERVAL_SECONDS = 0.125
AUTO_ENROLL_STABLE_SECONDS = 0.4
AUTO_ENROLL_SAMPLE_INTERVAL_SECONDS = 0.8
AUTO_ENROLL_WAITING_HAND_TIMEOUT_SECONDS = 20.0
AUTO_ENROLL_STABILITY_TIMEOUT_SECONDS = 30.0


def _environment(name: str, default: str) -> str:
    """Read a runtime setting using the public palmprint prefix."""

    return os.environ.get(name, default)


def _boolean_environment(name: str, default: str = "0") -> bool:
    value = _environment(name, default).strip().lower()
    if value in {"1", "true", "yes", "on"}:
        return True
    if value in {"0", "false", "no", "off"}:
        return False
    raise ValueError(f"{name} must be one of 0/1/false/true, got {value!r}")


def _integer_environment(name: str, default: str, *, minimum: int | None = None) -> int:
    value = _environment(name, default)
    try:
        parsed = int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} must be an integer, got {value!r}") from exc
    if minimum is not None and parsed < minimum:
        raise ValueError(f"{name} must be >= {minimum}, got {parsed}")
    return parsed


def _float_environment(name: str, default: str, *, minimum: float | None = None) -> float:
    value = _environment(name, default)
    try:
        parsed = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} must be a number, got {value!r}") from exc
    if minimum is not None and parsed < minimum:
        raise ValueError(f"{name} must be >= {minimum}, got {parsed}")
    return parsed


# HTTP evaluation is deliberately bounded. Full-dataset campaigns belong to
# ``palmprint_tools.offline`` and must not occupy the interactive NPU worker indefinitely
# or grow ``reports/runs`` without limit.
JOB_TIMEOUT_SECONDS = _integer_environment(
    "PALMPRINT_JOB_TIMEOUT_SECONDS", "900", minimum=10
)
MAX_JOB_TIMEOUT_SECONDS = _integer_environment(
    "PALMPRINT_MAX_JOB_TIMEOUT_SECONDS", "3600", minimum=JOB_TIMEOUT_SECONDS
)
MAX_API_REPORT_FILES = _integer_environment(
    "PALMPRINT_MAX_API_REPORT_FILES", "120", minimum=1
)
MAX_API_REPORT_BYTES = _integer_environment(
    "PALMPRINT_MAX_API_REPORT_BYTES", str(512 * 1024 * 1024), minimum=1
)


# ``test`` is a display label for this teaching workbench. It must never be
# used to enable or disable algorithms, models, or decision semantics.
WORKBENCH_MODE = "test"
_requested_profile = _environment("PALMPRINT_PROFILE", WORKBENCH_MODE).strip().lower()
if _requested_profile != WORKBENCH_MODE:
    raise RuntimeError(
        "PALMPRINT_PROFILE no longer selects production/manual behaviour. "
        f"Set PALMPRINT_PROFILE={WORKBENCH_MODE!r}."
    )
PALM_GATE_DEFAULT_ENABLED = _boolean_environment(
    "PALMPRINT_PALM_GATE_DEFAULT", "1"
)

NPU_DEVICE_ID = _integer_environment("PALMPRINT_NPU_DEVICE", "0", minimum=0)
SERVER_HOST = _environment("PALMPRINT_HOST", "0.0.0.0")
SERVER_PORT = _integer_environment("PALMPRINT_PORT", "7860", minimum=1)
# CPU_THREADS is retained as an offline compatibility setting only.  It is not
# read by the production API, which always resolves an NPU adapter.
OFFLINE_CPU_THREADS = _integer_environment("PALMPRINT_CPU_THREADS", "4", minimum=1)
CPU_THREADS = OFFLINE_CPU_THREADS
BENCHMARK_SEED = 20260814

# Board-side V4L2 camera defaults. The UI can select another detected node.
CAMERA_DEFAULT_DEVICE = _environment(
    "PALMPRINT_CAMERA_DEVICE", "/dev/video0"
)
CAMERA_DEFAULT_WIDTH = _integer_environment("PALMPRINT_CAMERA_WIDTH", "1280", minimum=1)
CAMERA_DEFAULT_HEIGHT = _integer_environment("PALMPRINT_CAMERA_HEIGHT", "720", minimum=1)
CAMERA_DEFAULT_FPS = _float_environment("PALMPRINT_CAMERA_FPS", "30", minimum=0.1)
# Every live-analysis frame must be processed before the next source frame is
# captured.  The C922 supports 5 FPS as its lowest 1920x1080 interval; the API
# returns the negotiated V4L2 value as evidence.
LIVE_ANALYSIS_CAPTURE_FPS = _float_environment(
    "PALMPRINT_LIVE_ANALYSIS_FPS", "5", minimum=0.1
)
LIVE_ANALYSIS_QUEUE_MAX_FRAMES = _integer_environment(
    "PALMPRINT_LIVE_ANALYSIS_QUEUE_MAX_FRAMES", "24", minimum=1
)
LIVE_ANALYSIS_FRAME_WAIT_SECONDS = _float_environment(
    "PALMPRINT_LIVE_ANALYSIS_FRAME_WAIT_SECONDS", "10", minimum=0.1
)

# Camera detection frames contain biometric information. Continuous capture is
# disabled by default and can only be enabled explicitly for a bounded board-side
# debugging session. Debug files are intentionally kept in reports/, not in
# template/capture storage or source control.
DETECTOR_DEBUG_CAPTURE_ENABLED = _boolean_environment(
    "PALMPRINT_DETECTOR_DEBUG_CAPTURE", "0"
)
DETECTOR_DEBUG_CAPTURE_MAX_FRAMES = _integer_environment(
    "PALMPRINT_DETECTOR_DEBUG_CAPTURE_MAX_FRAMES", "120", minimum=1
)
DETECTOR_DEBUG_CAPTURE_MIN_INTERVAL_SECONDS = _float_environment(
    "PALMPRINT_DETECTOR_DEBUG_CAPTURE_MIN_INTERVAL_SECONDS", "1.0", minimum=0.0
)
DETECTOR_DEBUG_CAPTURE_DIR = REPORT_DIR / "debug" / "detector"

# V4L2 drivers do not expose a portable, read-only mode query without opening
# the device.  Advertise the common USB-camera modes here and let the driver
# negotiate the requested mode when a frame is captured.  The list can be
# narrowed/extended per board without changing the UI or API contract.
_CAMERA_RESOLUTION_DEFAULTS = ("1280x720", "1920x1080", "640x480", "320x240")
_CAMERA_RESOLUTION_ENV = "PALMPRINT_CAMERA_RESOLUTIONS"


def camera_resolution_options() -> tuple[str, ...]:
    """Return validated resolution choices advertised by the camera API."""

    raw = _environment(_CAMERA_RESOLUTION_ENV, "")
    values = tuple(item.strip() for item in raw.split(",") if item.strip())
    candidates = values or _CAMERA_RESOLUTION_DEFAULTS
    valid: list[str] = []
    for value in candidates:
        try:
            width_text, height_text = value.lower().split("x", 1)
            width, height = int(width_text), int(height_text)
        except (TypeError, ValueError):
            continue
        if width <= 0 or height <= 0 or width > 4096 or height > 2160:
            continue
        normalized = f"{width}x{height}"
        if normalized not in valid:
            valid.append(normalized)
    return tuple(valid or _CAMERA_RESOLUTION_DEFAULTS)


def ensure_runtime_dirs() -> None:
    for path in (MODEL_DIR, DATA_DIR, REPORT_DIR, TEMPLATE_DIR, CAPTURE_DIR, DATASET_DIR):
        path.mkdir(parents=True, exist_ok=True)
