#!/usr/bin/env python3
"""FastAPI service for the palmprint React touch-screen workbench.

The recognition and storage implementations live in the package service layer
for reuse by board smoke-test tools. This module owns
the HTTP boundary, request validation, short-lived enrollment sessions and
background evaluation jobs. User-triggered enrollment and recognition images
are archived below ``ROOT/data/captures`` for this internal-test release;
continuous camera preview frames remain in memory.
"""

from __future__ import annotations

import base64
from contextlib import asynccontextmanager, contextmanager
from dataclasses import dataclass, field
from functools import partial
import hashlib
import json
import logging
import mimetypes
from pathlib import Path
import threading
import time
from typing import Any, Mapping, Optional
from uuid import uuid4

import cv2
import numpy as np
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from .. import __version__
from ..services import workbench as service_layer
from ..runtime.camera import CameraError, list_v4l2_devices
from ..config import (
    AUTO_ENROLL_COUNTDOWN_SECONDS,
    AUTO_ENROLL_FRAME_INTERVAL_SECONDS,
    AUTO_ENROLL_SAMPLE_INTERVAL_SECONDS,
    AUTO_ENROLL_STABILITY_TIMEOUT_SECONDS,
    AUTO_ENROLL_STABLE_SECONDS,
    AUTO_ENROLL_WAITING_HAND_TIMEOUT_SECONDS,
    CAMERA_DEFAULT_HEIGHT,
    CAMERA_DEFAULT_WIDTH,
    DEFAULT_THRESHOLD,
    DETECTOR_DEBUG_CAPTURE_DIR,
    DETECTOR_DEBUG_CAPTURE_ENABLED,
    DETECTOR_DEBUG_CAPTURE_MAX_FRAMES,
    DETECTOR_DEBUG_CAPTURE_MIN_INTERVAL_SECONDS,
    JOB_TIMEOUT_SECONDS,
    LIVE_ANALYSIS_CAPTURE_FPS,
    DEFAULT_THRESHOLD,
    DEFAULT_THRESHOLD_SOURCE,
    PALM_GATE_DEFAULT_ENABLED,
    PALM_REJECT_GATE_ID,
    PALM_REJECT_GATE_IDS,
    MAX_API_REPORT_BYTES,
    MAX_API_REPORT_FILES,
    MAX_JOB_TIMEOUT_SECONDS,
    MAX_ENROLL_SAMPLES,
    MIN_ENROLL_SAMPLES,
    MODEL_ASSET_ROOT,
    REPORT_DIR,
    ROOT,
    WORKBENCH_MODE,
    SUPPORTED_BACKEND,
    SUPPORTED_PRECISION,
    FIXED_ROI_CENTER_X,
    FIXED_ROI_CENTER_Y,
    FIXED_ROI_SIDE_RATIO,
    ROI_PIPELINE_ID,
    SERVER_HOST,
    SERVER_PORT,
    camera_resolution_options,
)
from ..domain.captures import DetectorDebugCaptureStore
from ..domain.datasets import audit_extracted, load_dataset_manifest, records
from ..domain.runtime_catalog import resolve_runtime_model
from ..runtime.acl import acl_runtime_status
from ..runtime.candidate_runners import (
    candidate_asset_status,
    candidate_spec,
    candidate_specs,
    cleanup_candidate_runners,
    run_candidate,
    run_live_candidate,
    runtime_tier,
    verify_candidate_asset,
)


APP_VERSION = __version__
STATIC_DIR = ROOT / "frontend" / "dist"
MAX_API_IDENTITIES = 100
MAX_BACKGROUND_JOBS = 2
MAX_COMPARISON_CANDIDATES = 16
MAX_UPLOAD_BYTES = 25 * 1024 * 1024
MAX_UPLOAD_WIDTH = 4096
MAX_UPLOAD_HEIGHT = 4096
MAX_UPLOAD_PIXELS = 16 * 1024 * 1024
JOB_TTL_SECONDS = 60 * 60
CALIBRATION_PATH = ROOT / "data" / "calibration" / "visible_light.json"
ROI_CALIBRATION_PATH = ROOT / "data" / "calibration" / "fixed_roi.json"
_ARTIFACT_HASH_CACHE: dict[tuple[str, int, int], str] = {}
_ARTIFACT_HASH_LOCK = threading.RLock()
_CANDIDATE_TEST_LOCK = threading.Lock()


def _detection_box_pairs(boxes: list[Any]) -> list[dict[str, Any]]:
    pairs: list[dict[str, Any]] = []
    for first_index, first in enumerate(boxes):
        x1, y1, x2, y2 = (float(value) for value in first.xyxy)
        first_area = max(x2 - x1, 0.0) * max(y2 - y1, 0.0)
        for second_index in range(first_index + 1, len(boxes)):
            second = boxes[second_index]
            u1, v1, u2, v2 = (float(value) for value in second.xyxy)
            second_area = max(u2 - u1, 0.0) * max(v2 - v1, 0.0)
            intersection = max(min(x2, u2) - max(x1, u1), 0.0) * max(
                min(y2, v2) - max(y1, v1), 0.0
            )
            if intersection <= 0:
                continue
            union = first_area + second_area - intersection
            smaller = max(min(first_area, second_area), 1e-8)
            first_center = ((x1 + x2) / 2, (y1 + y2) / 2)
            second_center = ((u1 + u2) / 2, (v1 + v2) / 2)
            pairs.append({
                "first": first_index,
                "second": second_index,
                "iou": round(intersection / max(union, 1e-8), 6),
                "containment": round(intersection / smaller, 6),
                "center_dx": round(second_center[0] - first_center[0], 3),
                "center_dy": round(second_center[1] - first_center[1], 3),
            })
    return pairs


def _log_palm_detections(
    *,
    source: str,
    boxes: list[Any],
    detector_id: str | None,
    detection_ms: float,
    image_shape: tuple[int, ...],
    device: str | None = None,
    requested_resolution: str | None = None,
) -> bool:
    if not boxes:
        return False
    now = time.monotonic()
    log_key = device or source
    with _DETECTION_LOG_LOCK:
        previous = _DETECTION_LOG_LAST.get(log_key, 0.0)
        if now - previous < _DETECTION_LOG_INTERVAL_SECONDS:
            return False
        _DETECTION_LOG_LAST[log_key] = now
    height, width = image_shape[:2]
    payload = {
        "event": "palm_detection",
        "source": source,
        "device": device,
        "requested_resolution": requested_resolution,
        "capture_resolution": f"{width}x{height}",
        "detector_id": detector_id,
        "detection_ms": round(float(detection_ms), 3),
        "box_count": len(boxes),
        "boxes": [
            {
                "index": index,
                "bbox_xyxy": [round(float(value), 3) for value in box.xyxy],
                "score": round(float(box.score), 6),
            }
            for index, box in enumerate(boxes, start=1)
        ],
        "pairs": _detection_box_pairs(boxes),
    }
    logger.info("palm_detection %s", json.dumps(payload, ensure_ascii=False, separators=(",", ":")))
    return True


def _log_live_analysis_outcome(
    *,
    device: str,
    frame_id: str,
    analysis: Mapping[str, Any],
    stream: Mapping[str, Any],
    timing: Mapping[str, Any],
) -> None:
    """Log a bounded, image-free summary for diagnosing live recognition."""

    hands = analysis.get("hands") if isinstance(analysis.get("hands"), list) else []
    hand = hands[0] if hands and isinstance(hands[0], Mapping) else {}
    outcome = str(hand.get("outcome") or "no_hand")
    now = time.monotonic()
    with _LIVE_OUTCOME_LOG_LOCK:
        previous_time, previous_outcome = _LIVE_OUTCOME_LOG_LAST.get(device, (0.0, ""))
        if outcome == previous_outcome and now - previous_time < _DETECTION_LOG_INTERVAL_SECONDS:
            return
        _LIVE_OUTCOME_LOG_LAST[device] = (now, outcome)
    palm_gate = hand.get("palm_gate") if isinstance(hand.get("palm_gate"), Mapping) else {}
    confirmation = palm_gate.get("confirmation") if isinstance(palm_gate.get("confirmation"), Mapping) else {}
    decision = hand.get("decision") if isinstance(hand.get("decision"), Mapping) else {}
    logger.info(
        "live_analysis %s",
        json.dumps(
            {
                "event": "live_analysis",
                "device": device,
                "frame_id": frame_id,
                "outcome": outcome,
                "accepted": hand.get("accepted"),
                "palm_probability": palm_gate.get("palm_probability"),
                "palm_threshold": palm_gate.get("threshold"),
                "confirmation_probability": confirmation.get("palm_probability"),
                "confirmation_threshold": confirmation.get("threshold"),
                "identity_score": hand.get("score"),
                "identity_threshold": decision.get("threshold"),
                "matched_palm_id": hand.get("palm_id"),
                "queued_frames": stream.get("queued_frames"),
                "captured_frames": stream.get("captured_frames"),
                "delivered_frames": stream.get("delivered_frames"),
                "analysis_ms": timing.get("analysis ms"),
                "total_ms": timing.get("frame total ms"),
            },
            ensure_ascii=False,
            separators=(",", ":"),
        ),
    )


def _read_release_id() -> str:
    try:
        payload = json.loads((ROOT / "release_manifest.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return APP_VERSION
    value = payload.get("release_id") if isinstance(payload, dict) else None
    return str(value).strip() if value else APP_VERSION


RELEASE_ID = _read_release_id()
logger = logging.getLogger(__name__)
if not logger.handlers:
    _detection_handler = logging.StreamHandler()
    _detection_handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
    logger.addHandler(_detection_handler)
logger.setLevel(logging.INFO)
logger.propagate = False
_DETECTION_LOG_INTERVAL_SECONDS = 1.0
_DETECTION_LOG_LOCK = threading.Lock()
_DETECTION_LOG_LAST: dict[str, float] = {}
_LIVE_OUTCOME_LOG_LOCK = threading.Lock()
_LIVE_OUTCOME_LOG_LAST: dict[str, tuple[float, str]] = {}


class RecognitionOptions(BaseModel):
    model_id: str = "ccnet"
    detector_id: Optional[str] = None
    palm_gate_id: str = PALM_REJECT_GATE_ID
    backend: str = "npu"
    precision: str = "mixed_fp16"
    use_palm_gate: bool = PALM_GATE_DEFAULT_ENABLED
    palm_gate_threshold: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    threshold: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    assume_roi: bool = False
    top_k: int = Field(5, ge=1, le=50)


class CameraRecognitionOptions(RecognitionOptions):
    resolution: str = f"{CAMERA_DEFAULT_WIDTH}x{CAMERA_DEFAULT_HEIGHT}"


class ManualPalmSampleOptions(BaseModel):
    resolution: str = f"{CAMERA_DEFAULT_WIDTH}x{CAMERA_DEFAULT_HEIGHT}"
    label: str = Field(pattern="^(palm|back)$")


class EnrollmentOptions(BaseModel):
    model_id: str = "ccnet"
    detector_id: Optional[str] = None
    backend: str = "npu"
    precision: str = "mixed_fp16"
    assume_roi: bool = False
    person_id: Optional[str] = Field(default=None, min_length=1, max_length=96)
    continue_session_id: Optional[str] = None
    reenroll_palm_id: Optional[str] = None
    display_name: Optional[str] = Field(default=None, max_length=128)
    palm_side: str = Field(default="palm", exclude=True)
    mode: str = "self_service"


class EnrollmentAutoCaptureOptions(BaseModel):
    device: str = Field(..., min_length=1, max_length=256)
    resolution: str = f"{CAMERA_DEFAULT_WIDTH}x{CAMERA_DEFAULT_HEIGHT}"


class FixedRoiCalibration(BaseModel):
    center_x: float = Field(default=FIXED_ROI_CENTER_X, ge=0.0, le=1.0)
    center_y: float = Field(default=FIXED_ROI_CENTER_Y, ge=0.0, le=1.0)
    side_ratio: float = Field(default=FIXED_ROI_SIDE_RATIO, ge=0.4, le=1.0)


class EnrollmentCommit(BaseModel):
    # Identity is created with the session.  These two optional fields retain
    # API compatibility for a session created by an older UI.
    person_id: Optional[str] = Field(default=None, min_length=1, max_length=96)
    display_name: Optional[str] = Field(default=None, max_length=128)
    name: Optional[str] = Field(default=None, max_length=128)
    palm_side: Optional[str] = None
    # Optional[...] keeps the request model importable on the board's
    # Python 3.9 runtime; Pydantic evaluates these annotations at import.
    model_id: Optional[str] = None
    backend: Optional[str] = None
    precision: Optional[str] = None


class EvaluationOptions(BaseModel):
    dataset_id: str = "tongji"
    spectrum: str = "B"
    model_id: str = "ccnet"
    backend: str = "npu"
    precision: str = "mixed_fp16"
    threshold: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    assume_roi: bool = False
    max_identities: int = Field(default=10, ge=1, le=MAX_API_IDENTITIES)
    threads: int = Field(1, ge=1, le=1)
    timeout_seconds: int = Field(
        default=JOB_TIMEOUT_SECONDS,
        ge=10,
        le=MAX_JOB_TIMEOUT_SECONDS,
        description=(
            "Cooperative deadline checked at evaluation phase and progress "
            "boundaries; it cannot interrupt an in-flight NPU call safely."
        ),
    )


class ComparisonOptions(BaseModel):
    candidate_ids: list[str] = Field(
        ...,
        min_items=1,
        max_items=MAX_COMPARISON_CANDIDATES,
    )
    dataset_id: str = "tongji"
    spectrum: str = "cross_session"
    precision: str = "mixed_fp16"
    threshold: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    assume_roi: bool = False
    max_identities: int = Field(default=10, ge=1, le=MAX_API_IDENTITIES)
    timeout_seconds: int = Field(
        default=JOB_TIMEOUT_SECONDS,
        ge=10,
        le=MAX_JOB_TIMEOUT_SECONDS,
        description=(
            "Cooperative deadline for an offline comparison; the HTTP "
            "candidate execution is available whenever its task adapter and files are ready."
        ),
    )


@dataclass
class EnrollmentSample:
    sample_id: str
    roi: np.ndarray
    capture_id: str
    preview_url: str | None
    roi_url: str | None
    quality: dict[str, Any]
    geometry: dict[str, Any]


@dataclass
class EnrollmentState:
    session_id: str
    options: EnrollmentOptions
    samples: list[EnrollmentSample] = field(default_factory=list)
    capture_ids: list[str] = field(default_factory=list)
    created_at: float = field(default_factory=time.time)
    phase: str = "ready"
    guide: str = "开始自动采集后请保持一只掌心朝向摄像头"
    rejection_counts: dict[str, int] = field(default_factory=dict)
    device: str | None = None
    resolution: str | None = None
    worker: threading.Thread | None = None
    stop_event: threading.Event = field(default_factory=threading.Event)
    started_at: float | None = None
    completed_at: float | None = None
    last_preview_url: str | None = None
    last_roi_url: str | None = None
    last_quality: dict[str, Any] = field(default_factory=dict)
    last_geometry: dict[str, Any] = field(default_factory=dict)
    detection_boxes: list[dict[str, Any]] = field(default_factory=list)
    countdown_remaining: int = 0
    last_error: str | None = None
    completed_palm_id: str | None = None
    last_accepted_at: float = 0.0
    roi_config: dict[str, float] = field(default_factory=dict)
    actual_resolution: str | None = None


@dataclass
class EvaluationState:
    evaluation_id: str
    request: EvaluationOptions
    cancel_event: threading.Event = field(default_factory=threading.Event)
    status: str = "queued"
    progress: float = 0.0
    message: str = "等待执行"
    result: dict[str, Any] | None = None
    reports: dict[str, str] = field(default_factory=dict)
    error: str | None = None
    started_at: float | None = None
    finished_at: float | None = None


@dataclass
class ComparisonState:
    comparison_id: str
    request: ComparisonOptions
    cancel_event: threading.Event = field(default_factory=threading.Event)
    status: str = "queued"
    progress: float = 0.0
    message: str = "等待执行"
    rows: list[dict[str, Any]] = field(default_factory=list)
    report_path: str | None = None
    error: str | None = None
    started_at: float | None = None
    finished_at: float | None = None


WORKBENCH = service_layer.WORKBENCH
DETECTOR_DEBUG_ARCHIVE = DetectorDebugCaptureStore(
    DETECTOR_DEBUG_CAPTURE_DIR,
    enabled=DETECTOR_DEBUG_CAPTURE_ENABLED,
    max_frames=DETECTOR_DEBUG_CAPTURE_MAX_FRAMES,
    min_interval_seconds=DETECTOR_DEBUG_CAPTURE_MIN_INTERVAL_SECONDS,
)


def _runtime_specs() -> list[Any]:
    """Resolve task-adapted teaching models without quality admission gates."""

    return WORKBENCH.registry.all()


_SESSION_LOCK = threading.RLock()
_SESSIONS: dict[str, EnrollmentState] = {}
_AUTO_ENROLL_LOCK = threading.RLock()
_AUTO_ENROLL_SESSION_ID: str | None = None
_CANDIDATE_TEST_GATE = threading.BoundedSemaphore(2)
_EVALUATION_LOCK = threading.RLock()
_EVALUATIONS: dict[str, EvaluationState] = {}
_COMPARISONS: dict[str, ComparisonState] = {}
_LIFECYCLE_LOCK = threading.RLock()
_WORKER_GATE = threading.Lock()
_BACKGROUND_WORKERS: set[threading.Thread] = set()
_SERVICE_STOPPING = False
_LAST_SERVICE_SHUTDOWN: dict[str, Any] | None = None
_LAST_STARTUP_CLEANUP: dict[str, Any] | None = None
_LAST_WORKER_START_FAILURE: dict[str, Any] | None = None
_CAPTURE_PURGE_LOCK = threading.RLock()
_PENDING_CAPTURE_PURGES: dict[tuple[str, str, str], dict[str, Any]] = {}
_CAMERA_SESSION_CONTRACT_LOCK = threading.RLock()
_CAMERA_SESSION_CONTRACTS: dict[tuple[str, str], Any] = {}


def _remember_camera_session_contract(device: str, session: str, contract: Any) -> None:
    with _CAMERA_SESSION_CONTRACT_LOCK:
        stale = [key for key in _CAMERA_SESSION_CONTRACTS if key[0] == str(device)]
        for key in stale:
            _CAMERA_SESSION_CONTRACTS.pop(key, None)
        _CAMERA_SESSION_CONTRACTS[(str(device), str(session))] = contract


def _camera_session_contract(device: str, session: str | None) -> Any:
    if not session:
        raise CameraError("实时分析摄像头会话不能为空")
    with _CAMERA_SESSION_CONTRACT_LOCK:
        contract = _CAMERA_SESSION_CONTRACTS.get((str(device), str(session)))
    if contract is None:
        raise CameraError("摄像头会话未完成设备准入，请重新打开摄像头")
    return contract


def _forget_camera_session_contract(device: str, session: str | None = None) -> None:
    with _CAMERA_SESSION_CONTRACT_LOCK:
        if session is None:
            stale = [key for key in _CAMERA_SESSION_CONTRACTS if key[0] == str(device)]
            for key in stale:
                _CAMERA_SESSION_CONTRACTS.pop(key, None)
        else:
            _CAMERA_SESSION_CONTRACTS.pop((str(device), str(session)), None)


def _safe_report_paths(paths: Any) -> list[Path]:
    """Resolve only API-owned report files below ``reports/runs``."""

    if not isinstance(paths, dict):
        return []
    run_root = (REPORT_DIR / "runs").resolve()
    result: list[Path] = []
    for value in paths.values():
        if not value:
            continue
        try:
            path = Path(str(value)).resolve()
            path.relative_to(run_root)
        except (TypeError, ValueError, OSError):
            continue
        if path.name.startswith("api_"):
            result.append(path)
    return result


def _delete_report_paths(paths: Any) -> None:
    for path in _safe_report_paths(paths):
        try:
            path.unlink(missing_ok=True)
        except OSError:
            continue


def _capture_purge_key(
    model_id: str, palm_id: str, roi_pipeline_id: str
) -> tuple[str, str, str]:
    return str(model_id), str(palm_id), str(roi_pipeline_id)


def _record_capture_purge_failure(
    *,
    model_id: str,
    palm_id: str,
    roi_pipeline_id: str,
    error: BaseException,
    template_deleted: bool,
    keep_capture_ids: set[str] | None = None,
) -> dict[str, Any]:
    """Retain purge coordinates so a later request or shutdown can retry."""

    key = _capture_purge_key(model_id, palm_id, roi_pipeline_id)
    now = time.time()
    with _CAPTURE_PURGE_LOCK:
        existing = _PENDING_CAPTURE_PURGES.get(key, {})
        record = {
            **existing,
            "model_id": str(model_id),
            "palm_id": str(palm_id),
            "roi_pipeline_id": str(roi_pipeline_id),
            "keep_capture_ids": sorted(keep_capture_ids or set()),
            "template_deleted": bool(
                template_deleted or existing.get("template_deleted", False)
            ),
            "attempts": int(existing.get("attempts", 0)) + 1,
            "first_failed_at": existing.get("first_failed_at", now),
            "last_failed_at": now,
            "last_error": f"{type(error).__name__}: {error}",
        }
        _PENDING_CAPTURE_PURGES[key] = record
    try:
        WORKBENCH.captures.record_template_purge_pending(record)
    except Exception:
        logger.exception("unable to persist capture purge tombstone for %s", palm_id)
    return dict(record)


def _capture_purge_pending_detail(
    record: Mapping[str, Any], *, retrying: bool = False
) -> dict[str, Any]:
    return {
        "code": "template_capture_purge_pending",
        "message": (
            "模板记录已删除，但关联采集图像尚未全部清除；系统保留了重试信息。"
            if record.get("template_deleted")
            else "模板关联采集图像尚未全部清除；系统保留了重试信息。"
        ),
        "template_id": record.get("palm_id"),
        "model_id": record.get("model_id"),
        "roi_pipeline_id": record.get("roi_pipeline_id"),
        "template_deleted": bool(record.get("template_deleted", False)),
        "capture_purge_pending": True,
        "retry_scope": "process_lifetime_and_orderly_shutdown",
        "attempts": int(record.get("attempts", 0)),
        "retrying": retrying,
        "retry_endpoint": (
            f"/api/templates/{record.get('palm_id')}"
            f"?model_id={record.get('model_id')}"
            "&backend=npu&precision=mixed_fp16"
        ),
        "error": record.get("last_error"),
    }


def _try_capture_purge(
    *,
    model_id: str,
    palm_id: str,
    roi_pipeline_id: str,
    keep_capture_ids: set[str] | None = None,
) -> int:
    return int(
        WORKBENCH.captures.purge_template(
            model_id=model_id,
            palm_id=palm_id,
            keep_capture_ids=keep_capture_ids,
            roi_pipeline_id=roi_pipeline_id,
        )
    )


def _clear_capture_purge_retry(model_id: str, palm_id: str, roi_pipeline_id: str) -> None:
    with _CAPTURE_PURGE_LOCK:
        _PENDING_CAPTURE_PURGES.pop(
            _capture_purge_key(model_id, palm_id, roi_pipeline_id),
            None,
        )
    try:
        WORKBENCH.captures.clear_template_purge_pending(
            model_id, palm_id, roi_pipeline_id
        )
    except Exception:
        logger.exception("unable to clear capture purge tombstone for %s", palm_id)


def _retry_pending_capture_purges() -> dict[str, Any]:
    """Best-effort retry used before shutdown and by repeat delete requests."""

    try:
        durable = WORKBENCH.captures.pending_template_purges()
    except Exception as exc:
        return {
            "ok": False,
            "attempted": 0,
            "purged": 0,
            "pending": 1,
            "failures": [
                {
                    "error": f"{type(exc).__name__}: {exc}",
                    "retry_scope": "durable_capture_store",
                }
            ],
        }
    with _CAPTURE_PURGE_LOCK:
        for record in durable:
            key = _capture_purge_key(
                str(record.get("model_id", "")),
                str(record.get("palm_id", "")),
                str(record.get("roi_pipeline_id", "")),
            )
            _PENDING_CAPTURE_PURGES.setdefault(key, record)
        pending = list(_PENDING_CAPTURE_PURGES.values())
    failures: list[dict[str, Any]] = []
    purged = 0
    for record in pending:
        try:
            purged += _try_capture_purge(
                model_id=str(record["model_id"]),
                palm_id=str(record["palm_id"]),
                roi_pipeline_id=str(record["roi_pipeline_id"]),
                keep_capture_ids=set(record.get("keep_capture_ids", [])),
            )
        except Exception as exc:
            failures.append(
                _record_capture_purge_failure(
                    model_id=str(record["model_id"]),
                    palm_id=str(record["palm_id"]),
                    roi_pipeline_id=str(record["roi_pipeline_id"]),
                    error=exc,
                    template_deleted=bool(record.get("template_deleted", False)),
                    keep_capture_ids=set(record.get("keep_capture_ids", [])),
                )
            )
        else:
            _clear_capture_purge_retry(
                str(record["model_id"]),
                str(record["palm_id"]),
                str(record["roi_pipeline_id"]),
            )
    return {
        "ok": not failures,
        "attempted": len(pending),
        "purged": purged,
        "pending": len(failures),
        "failures": failures,
    }


def _delete_template_and_captures(
    template_id: str,
    model_id: str,
    namespace: str,
) -> dict[str, Any]:
    """Delete the template and fail closed if biometric image purge fails."""

    key = _capture_purge_key(model_id, template_id, ROI_PIPELINE_ID)
    with _CAPTURE_PURGE_LOCK:
        pending = dict(_PENDING_CAPTURE_PURGES.get(key, {}))
    pending_keep_ids = set(pending.get("keep_capture_ids", []))
    if pending and pending.get("template_deleted", False):
        try:
            purged = _try_capture_purge(
                model_id=model_id,
                palm_id=template_id,
                roi_pipeline_id=ROI_PIPELINE_ID,
                keep_capture_ids=pending_keep_ids,
            )
        except Exception as exc:
            record = _record_capture_purge_failure(
                model_id=model_id,
                palm_id=template_id,
                roi_pipeline_id=ROI_PIPELINE_ID,
                error=exc,
                template_deleted=True,
                keep_capture_ids=set(pending.get("keep_capture_ids", [])),
            )
            logger.exception("capture purge retry failed for deleted template %s", template_id)
            raise HTTPException(
                status_code=503,
                detail=_capture_purge_pending_detail(record, retrying=True),
            ) from exc
        _clear_capture_purge_retry(model_id, template_id, ROI_PIPELINE_ID)
        return {
            "ok": True,
            "id": template_id,
            "deleted": True,
            "template_previously_deleted": True,
            "captures_purged": purged,
        }

    try:
        removed = WORKBENCH.store.remove(
            namespace,
            template_id,
            roi_pipeline_id=ROI_PIPELINE_ID,
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=f"模板存储不可用：{exc}") from exc
    if not removed:
        raise HTTPException(status_code=404, detail="模板不存在")
    try:
        purged = _try_capture_purge(
            model_id=model_id,
            palm_id=template_id,
            roi_pipeline_id=ROI_PIPELINE_ID,
        )
    except Exception as exc:
        record = _record_capture_purge_failure(
            model_id=model_id,
            palm_id=template_id,
            roi_pipeline_id=ROI_PIPELINE_ID,
            error=exc,
            template_deleted=True,
        )
        logger.exception("capture purge failed after template deletion: %s", template_id)
        raise HTTPException(
            status_code=503,
            detail=_capture_purge_pending_detail(record),
        ) from exc
    return {
        "ok": True,
        "id": template_id,
        "deleted": True,
        "captures_purged": purged,
    }


def _prune_api_report_files_locked() -> None:
    """Bound API reports without touching offline benchmark evidence."""

    run_root = (REPORT_DIR / "runs").resolve()
    if not run_root.is_dir():
        return
    protected: set[Path] = set()
    for state in _EVALUATIONS.values():
        protected.update(_safe_report_paths(state.reports))
    for state in _COMPARISONS.values():
        protected.update(_safe_report_paths({"report": state.report_path}))
    files: list[Path] = []
    for path in run_root.iterdir():
        if not path.is_file() or not path.name.startswith("api_") or path in protected:
            continue
        files.append(path)
    files.sort(key=lambda path: path.stat().st_mtime if path.exists() else 0)
    total_bytes = sum(path.stat().st_size for path in files if path.exists())
    while files and (
        len(files) > MAX_API_REPORT_FILES or total_bytes > MAX_API_REPORT_BYTES
    ):
        path = files.pop(0)
        try:
            total_bytes -= path.stat().st_size
            path.unlink(missing_ok=True)
        except OSError:
            continue


def _prune_finished_jobs_locked(now: float | None = None) -> None:
    """Bound job state and clean expired API-owned report files."""

    cutoff = (time.time() if now is None else now) - JOB_TTL_SECONDS
    for jobs in (_EVALUATIONS, _COMPARISONS):
        expired = [
            job_id
            for job_id, state in jobs.items()
            if state.finished_at is not None
            and state.finished_at < cutoff
            and state.status not in {"queued", "running"}
        ]
        for job_id in expired:
            state = jobs.pop(job_id, None)
            if isinstance(state, EvaluationState):
                _delete_report_paths(state.reports)
            elif isinstance(state, ComparisonState):
                _delete_report_paths({"report": state.report_path})
    _prune_api_report_files_locked()


def _reserve_background_job(state: EvaluationState | ComparisonState) -> None:
    """Atomically enforce the single-NPU service's bounded task queue."""

    with _EVALUATION_LOCK:
        _prune_finished_jobs_locked()
        active = sum(
            item.status in {"queued", "running"}
            for item in list(_EVALUATIONS.values()) + list(_COMPARISONS.values())
        )
        if active >= MAX_BACKGROUND_JOBS:
            raise HTTPException(
                status_code=429,
                detail=f"后台任务队列已满（最多 {MAX_BACKGROUND_JOBS} 个等待或运行任务）",
            )
        if isinstance(state, EvaluationState):
            _EVALUATIONS[state.evaluation_id] = state
        else:
            _COMPARISONS[state.comparison_id] = state


class _ServiceStopping(RuntimeError):
    """Raised when a background job loses the race with ASGI shutdown."""


class _JobTimeout(RuntimeError):
    """A cooperative evaluation deadline was observed between phases."""


class _JobCancelled(RuntimeError):
    """A caller cancelled a queued or running evaluation."""


@contextmanager
def _camera_reservation(session: str | None = None):
    """Serialize camera use with automatic enrollment reservation.

    The reservation check and the blocking V4L2 operation must share one lock;
    checking first and acquiring it later leaves a TOCTOU window.
    """

    with _AUTO_ENROLL_LOCK:
        owner = _AUTO_ENROLL_SESSION_ID
        if owner and owner != session:
            raise HTTPException(status_code=409, detail="摄像头正在由自动注册会话独占")
        yield


@contextmanager
def _workbench_job_lock():
    """Enter the serialized Workbench lock without a shutdown race.

    The gate is held while acquiring ``execution_lock``.  Shutdown takes the
    same gate before setting ``_SERVICE_STOPPING``, so a queued worker cannot
    start after shutdown has begun.
    """

    with _WORKER_GATE:
        with _EVALUATION_LOCK:
            if _SERVICE_STOPPING:
                raise _ServiceStopping("服务正在关闭，任务未启动")
        WORKBENCH.execution_lock.acquire()
    try:
        yield
    finally:
        WORKBENCH.execution_lock.release()


def _rollback_reserved_job_locked(
    state: EvaluationState | ComparisonState,
    *,
    status: str,
    message: str,
    error: str | None = None,
) -> None:
    """Remove a never-started job from inventory and leave terminal evidence."""

    if isinstance(state, EvaluationState):
        _EVALUATIONS.pop(state.evaluation_id, None)
        job_id = state.evaluation_id
    else:
        _COMPARISONS.pop(state.comparison_id, None)
        job_id = state.comparison_id
    state.status = status
    state.message = message
    state.error = error
    state.finished_at = time.time()
    logger.error("background worker did not start for %s: %s", job_id, error or message)


def _start_background_worker(target: Any, state: Any, name: str) -> threading.Thread:
    """Register a daemon worker before it can observe the shared runtime."""

    global _LAST_WORKER_START_FAILURE
    with _WORKER_GATE:
        with _EVALUATION_LOCK:
            if _SERVICE_STOPPING:
                _rollback_reserved_job_locked(
                    state,
                    status="cancelled",
                    message="服务正在关闭，任务未启动",
                    error="service_stopping",
                )
                raise HTTPException(
                    status_code=503,
                    detail={
                        "code": "service_stopping",
                        "message": "服务正在关闭，暂不接受后台任务",
                        "job_id": getattr(
                            state,
                            "evaluation_id",
                            getattr(state, "comparison_id", None),
                        ),
                        "retryable": True,
                    },
                )
            worker: threading.Thread | None = None
            try:
                worker = threading.Thread(
                    target=_background_worker_wrapper,
                    args=(target, state),
                    daemon=True,
                    name=name,
                )
                _BACKGROUND_WORKERS.add(worker)
                worker.start()
            except BaseException as exc:
                if worker is not None:
                    _BACKGROUND_WORKERS.discard(worker)
                _rollback_reserved_job_locked(
                    state,
                    status="failed",
                    message="后台线程启动失败，任务未执行",
                    error=f"{type(exc).__name__}: {exc}",
                )
                _LAST_WORKER_START_FAILURE = {
                    "timestamp": time.time(),
                    "worker": name,
                    "error": f"{type(exc).__name__}: {exc}",
                }
                raise HTTPException(
                    status_code=503,
                    detail={
                        "code": "background_worker_start_failed",
                        "message": "后台线程启动失败，已回滚排队任务",
                        "worker": name,
                        "retryable": True,
                        "error": f"{type(exc).__name__}: {exc}",
                    },
                ) from exc
    assert worker is not None
    return worker


def _background_worker_wrapper(target: Any, state: Any) -> None:
    try:
        target(state)
    finally:
        with _EVALUATION_LOCK:
            _BACKGROUND_WORKERS.discard(threading.current_thread())


def _jsonable(value: Any) -> Any:
    """Convert NumPy/Pandas values to values accepted by JSON responses."""

    if value is None or isinstance(value, (str, bool, int, float)):
        return value
    if hasattr(value, "item"):
        try:
            return _jsonable(value.item())
        except (TypeError, ValueError):
            pass
    if isinstance(value, dict):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(item) for item in value]
    return str(value)


def _model_dict(value: BaseModel) -> dict[str, Any]:
    """Support both Pydantic 1 (board images) and Pydantic 2 (dev images)."""

    method = getattr(value, "model_dump", None)
    if method is not None:
        return dict(method())
    return dict(value.dict())


def _jpeg_data_url(payload: bytes) -> str:
    return "data:image/jpeg;base64," + base64.b64encode(payload).decode("ascii")


def _frame_data_url(image: Any, *, image_format: str = ".jpg") -> str | None:
    if image is None:
        return None
    array = image
    if getattr(array, "ndim", 0) == 2:
        array = cv2.cvtColor(array, cv2.COLOR_GRAY2BGR)
    elif getattr(array, "ndim", 0) == 3 and array.shape[2] >= 3:
        array = cv2.cvtColor(array[:, :, :3], cv2.COLOR_RGB2BGR)
    else:
        return None
    ok, encoded = cv2.imencode(image_format, array, [cv2.IMWRITE_JPEG_QUALITY, 88])
    if not ok:
        return None
    mime = "image/png" if image_format.lower() == ".png" else "image/jpeg"
    return f"data:{mime};base64,{base64.b64encode(encoded.tobytes()).decode('ascii')}"


def _parse_bool(value: Any, default: bool = False) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return default
    return str(value).strip().lower() in {"1", "true", "yes", "on", "y"}


def _form_float(value: Any, default: float) -> float:
    try:
        return float(default if value in (None, "") else value)
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=422, detail="threshold 必须是数字") from exc


def _form_optional_float(value: Any) -> float | None:
    if value in (None, ""):
        return None
    try:
        return float(value)
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=422, detail="threshold 必须是数字") from exc


def _resolved_threshold(options: RecognitionOptions) -> dict[str, Any]:
    """Resolve the visible identity threshold and report its provenance."""

    if options.threshold is not None:
        return {
            "value": float(options.threshold),
            "source": "request",
            "calibrated": False,
            "detail": "操作者在本次请求中指定的教学测试阈值。",
        }
    try:
        return WORKBENCH.registry.model_threshold_info(options.model_id)
    except (KeyError, TypeError, ValueError):
        return {
            "value": float(DEFAULT_THRESHOLD),
            "source": DEFAULT_THRESHOLD_SOURCE,
            "calibrated": False,
            "detail": "代码中的教学初始值，尚未由当前板和数据校准。",
        }


def _runtime_calibration(
    options: RecognitionOptions, *, camera_resolution: str | None,
    camera_physical_id: str | None = None, roi_config: dict[str, float] | None = None,
    spectrum: str | None = None,
) -> dict[str, Any] | None:
    """Return a calibration only when it exactly matches runtime provenance."""

    try:
        payload = json.loads(CALIBRATION_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(payload, dict) or not payload.get("approved", False):
        return None
    required = {
        "model_id": options.model_id,
        "backend": options.backend,
        "precision": options.precision,
        "roi_pipeline_id": ROI_PIPELINE_ID,
    }
    if any(str(payload.get(key, "")) != value for key, value in required.items()):
        return None
    if not camera_resolution or str(payload.get("camera_resolution", "")) != camera_resolution:
        return None
    if not camera_physical_id or payload.get("camera_physical_id") != camera_physical_id:
        return None
    if spectrum and str(payload.get("spectrum", "")) != spectrum:
        return None
    if payload.get("roi_config") != roi_config:
        return None
    try:
        spec = resolve_runtime_model(
            options.model_id,
            registry=WORKBENCH.registry,
            verify_assets=True,
        )
        asset = WORKBENCH.registry.runtime_asset_status(spec, verify_hash=True).get(
            "assets", {}
        ).get("mixed_fp16_om", {})
        current_om_hash = asset.get("actual_sha256")
    except (KeyError, OSError, RuntimeError, ValueError, AttributeError):
        return None
    report_om = payload.get("om") if isinstance(payload.get("om"), dict) else {}
    if not current_om_hash or report_om.get("sha256") != current_om_hash:
        return None
    threshold = payload.get("recommended_threshold")
    if not isinstance(threshold, (int, float)) or not 0.0 <= float(threshold) <= 1.0:
        return None
    return payload


def _form_int(value: Any, default: int) -> int:
    try:
        return int(default if value in (None, "") else value)
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=422, detail="top_k 必须是整数") from exc


def _parse_resolution(value: str | None) -> tuple[int, int]:
    try:
        width, height = service_layer.parse_camera_resolution(value)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if width > 4096 or height > 2160:
        raise HTTPException(status_code=422, detail="摄像头分辨率超出允许范围")
    return width, height


def _npu_runtime_health() -> dict[str, str]:
    """Check whether the PyACL Python module is importable without touching NPU."""

    try:
        import acl  # type: ignore  # noqa: F401 - presence is the diagnostic
    except Exception as exc:  # ImportError and missing CANN shared libraries
        return {
            "status": "unavailable",
            "detail": f"PyACL 未加载：{exc}",
        }
    return {
        "status": "importable",
        "detail": "PyACL 模块已加载；首次识别时初始化 NPU 设备",
    }


def _npu_error_detail(exc: BaseException) -> str:
    """Turn common PyACL startup errors into an actionable UI message."""

    message = str(exc).strip() or exc.__class__.__name__
    lowered = message.lower()
    if "pyacl is unavailable" in lowered or "no module named 'acl'" in lowered:
        return (
            "NPU 后端未打开：当前服务进程没有加载 PyACL。请在同一终端先执行 "
            "source /usr/local/Ascend/ascend-toolkit/set_env.sh，再重启服务。"
        )
    if "acl.init" in lowered or "set_device" in lowered:
        return f"NPU/PyACL 初始化失败：{message}。请检查 CANN 环境、设备号和 npu-smi 状态。"
    if "acl cleanup" in lowered or "runtime shutdown" in lowered or "blocked_active_runners" in lowered:
        return (
            f"NPU/PyACL 资源释放异常：{message}。请保留 reports/system 生命周期追踪和板端 LPM 日志，"
            "不要切换到 CPU 后端绕过故障。"
        )
    return f"NPU/PyACL 推理失败：{message}"


def _preview_jpeg(frame: Any, *, max_width: int, quality: int) -> tuple[bytes, tuple[int, int]]:
    """Encode a smaller preview while keeping the full-resolution RGB frame for recognition."""

    image = np.asarray(frame.rgb)
    if image.ndim != 3 or image.shape[2] < 3:
        raise CameraError("摄像头返回了无效图像")
    actual_height, actual_width = image.shape[:2]
    preview = image[:, :, :3]
    if actual_width > max_width:
        target_height = max(1, round(actual_height * max_width / actual_width))
        preview = cv2.resize(preview, (max_width, target_height), interpolation=cv2.INTER_AREA)
    bgr = cv2.cvtColor(np.ascontiguousarray(preview), cv2.COLOR_RGB2BGR)
    encoded, payload = cv2.imencode(".jpg", bgr, [cv2.IMWRITE_JPEG_QUALITY, quality])
    if not encoded:
        raise CameraError("OpenCV 无法编码摄像头预览")
    return payload.tobytes(), (int(preview.shape[1]), int(preview.shape[0]))


def _detector_catalog_payload() -> list[dict[str, Any]]:
    rows = service_layer.detector_catalog()
    for row in rows:
        row["runnable"] = bool(row.get("available"))
        if not row["runnable"] and not row.get("reason"):
            row["reason"] = "检测器OM不可用"
    return rows


def _validate_detector_id(detector_id: str | None) -> str:
    try:
        resolved = service_layer.resolve_detector_id(detector_id)
        spec = service_layer.detector_spec(resolved)
        asset = service_layer.detector_asset_status(spec)
        if not asset["available"]:
            raise HTTPException(
                status_code=503,
                detail=f"手掌检测模型制品不可用：{asset.get('reason')}",
            )
        return resolved
    except HTTPException:
        raise
    except KeyError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except (OSError, ValueError) as exc:
        raise HTTPException(status_code=503, detail=f"手掌检测模型配置不可用：{exc}") from exc


def _validate_options(
    options: RecognitionOptions,
    *,
    require_detector: bool = True,
    require_palm_gate: bool | None = None,
) -> None:
    if options.backend != SUPPORTED_BACKEND:
        raise HTTPException(
            status_code=422,
            detail=f"教学服务仅支持 backend={SUPPORTED_BACKEND}",
        )
    if require_detector:
        options.detector_id = _validate_detector_id(options.detector_id)
    try:
        spec = resolve_runtime_model(
            options.model_id,
            registry=WORKBENCH.registry,
            verify_assets=True,
        )
    except KeyError as exc:
        raise HTTPException(status_code=422, detail=f"未知模型: {options.model_id}") from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=f"模型文件不可用：{exc}") from exc
    if spec.kind != "embedding":
        raise HTTPException(
            status_code=422,
            detail=f"模型任务不是单输入掌纹特征: {spec.kind}",
        )
    if options.threshold is not None:
        threshold = float(options.threshold)
        if not 0.0 <= threshold <= 1.0:
            raise HTTPException(status_code=422, detail="threshold 必须在0到1之间")
    validate_gate = options.use_palm_gate if require_palm_gate is None else require_palm_gate
    if validate_gate:
        if options.palm_gate_id not in PALM_REJECT_GATE_IDS:
            raise HTTPException(
                status_code=422,
                detail=f"未知掌心/手背分类器: {options.palm_gate_id}",
            )
        candidate_spec(options.palm_gate_id)
    if options.precision != SUPPORTED_PRECISION:
        raise HTTPException(
            status_code=422,
            detail=f"教学服务仅支持 precision={SUPPORTED_PRECISION}",
        )
    payload = _model_payload(spec)
    if not payload.get("usable_for_recognition", False):
        reason = payload.get("conversion_only") and "模型仍为 conversion-only" or "mixed FP16 OM 尚未完成 NPU 准入"
        raise HTTPException(status_code=503, detail=f"模型暂不可用：{reason}")


def _decode_image_bytes(payload: bytes) -> Any:
    if not payload or len(payload) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="图像为空或超过 25 MB")
    buffer = cv2.imdecode(np.frombuffer(payload, dtype=np.uint8), cv2.IMREAD_COLOR)
    if buffer is None or buffer.size == 0:
        raise HTTPException(status_code=422, detail="无法解码上传图像")
    height, width = buffer.shape[:2]
    pixels = int(width) * int(height)
    if (
        width > MAX_UPLOAD_WIDTH
        or height > MAX_UPLOAD_HEIGHT
        or pixels > MAX_UPLOAD_PIXELS
    ):
        raise HTTPException(
            status_code=413,
            detail=(
                "解码后的图像尺寸或像素数超过限制："
                f"最大 {MAX_UPLOAD_WIDTH}x{MAX_UPLOAD_HEIGHT}、{MAX_UPLOAD_PIXELS} 像素"
            ),
        )
    return cv2.cvtColor(buffer, cv2.COLOR_BGR2RGB)


async def _multipart_form(request: Request) -> Any:
    """Parse multipart consistently and normalize parser faults to HTTP 415."""

    content_type = str(request.headers.get("content-type", "")).lower()
    if not content_type.startswith("multipart/form-data"):
        raise HTTPException(
            status_code=415,
            detail="需要 multipart/form-data 上传（图像字段必须使用文件部件）",
        )
    try:
        content_length = int(request.headers.get("content-length", "0"))
    except ValueError:
        content_length = 0
    max_request_bytes = MAX_UPLOAD_BYTES * 2 + 1024 * 1024
    if content_length > max_request_bytes:
        raise HTTPException(
            status_code=413,
            detail=f"multipart请求体超过 {max_request_bytes} bytes限制",
        )
    try:
        return await request.form()
    except Exception as exc:
        # Starlette may surface malformed boundaries or python-multipart parser
        # errors as generic exceptions or an internal 400.  All three upload
        # routes must produce the same client-actionable media-type response.
        raise HTTPException(
            status_code=415,
            detail=f"multipart/form-data 解析失败: {type(exc).__name__}: {exc}",
        ) from exc


async def _upload_bytes(upload: Any, field_name: str) -> bytes:
    if upload is None:
        raise HTTPException(status_code=422, detail=f"缺少 {field_name} 字段")
    if not hasattr(upload, "read"):
        raise HTTPException(status_code=422, detail=f"{field_name} 字段不是文件")
    try:
        payload = await upload.read(MAX_UPLOAD_BYTES + 1)
    except Exception as exc:
        raise HTTPException(
            status_code=422,
            detail=f"{field_name} 文件读取失败: {type(exc).__name__}: {exc}",
        ) from exc
    if not isinstance(payload, (bytes, bytearray)):
        raise HTTPException(status_code=422, detail=f"{field_name} 文件内容无效")
    return bytes(payload)


async def _image_from_form(form: Any) -> Any:
    payload = await _upload_bytes(form.get("image"), "image")
    return await run_in_threadpool(_decode_image_bytes, payload)


async def _image_from_request(request: Request) -> Any:
    """Read one multipart image through the shared parser/error contract."""

    return await _image_from_form(await _multipart_form(request))


def _candidate_contract_error(spec: Mapping[str, Any]) -> str | None:
    input_kind = str(spec.get("input_kind") or "")
    if input_kind not in {"rgb", "rgb_roi", "gray", "rgb_pair"}:
        return f"unsupported candidate input_kind: {input_kind or 'missing'}"
    shape = spec.get("input_shape")
    if input_kind == "rgb_pair":
        if not isinstance(shape, list) or len(shape) != 2:
            return "rgb_pair candidate must declare exactly two input shapes"
        expected_inputs = 2
        shapes = shape
    else:
        if not isinstance(shape, list) or not shape:
            return "candidate must declare one input shape"
        expected_inputs = 1
        shapes = [shape]
    if any(
        not isinstance(item, list)
        or not item
        or any(
            isinstance(dimension, bool)
            or not isinstance(dimension, int)
            or dimension <= 0
            for dimension in item
        )
        for item in shapes
    ):
        return "candidate input_shape must contain positive integer dimensions"
    if len(shapes) != expected_inputs:
        return "candidate input_shape count does not match input_kind"
    return None


def _execute_candidate_serialized(
    candidate_id: str,
    image: Any,
    reference: Any | None,
) -> dict[str, Any]:
    """Serialize candidate ACL work with every other NPU execution."""

    with _CANDIDATE_TEST_LOCK:
        with _workbench_job_lock():
            return run_candidate(candidate_id, image, reference)


def _archive_candidate_test_capture(
    *,
    image: Any,
    reference: Any | None,
    metadata: dict[str, Any],
) -> dict[str, Any]:
    """Archive a candidate test without turning storage failure into inference loss."""

    try:
        record = WORKBENCH.captures.save(
            original=image,
            roi=reference,
            metadata={
                "purpose": "candidate_test",
                "source": "teaching_candidate_api",
                "archive_secondary_role": (
                    "reference" if reference is not None else None
                ),
                **metadata,
            },
        )
    except Exception as exc:
        logger.exception("candidate test capture archive failed")
        return {
            "archived": False,
            "capture_id": None,
            "error": f"{type(exc).__name__}: {exc}",
        }
    return {
        "archived": True,
        "capture_id": str(record["capture_id"]),
        "error": None,
    }


async def _candidate_test_run_with_form(form: Any) -> dict[str, Any]:
    candidate_id_value = form.get("candidate_id")
    if not isinstance(candidate_id_value, str) or not candidate_id_value.strip():
        raise HTTPException(
            status_code=422,
            detail={
                "code": "missing_candidate_id",
                "message": "缺少 candidate_id 字段",
            },
        )
    candidate_id = candidate_id_value.strip()
    try:
        spec = candidate_spec(candidate_id)
    except KeyError as exc:
        raise HTTPException(
            status_code=404,
            detail={
                "code": "candidate_runtime_not_found",
                "message": f"未知 candidate_runtime 模型: {candidate_id}",
            },
        ) from exc
    contract_error = _candidate_contract_error(spec)
    if contract_error:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "candidate_contract_invalid",
                "message": contract_error,
                "candidate_id": candidate_id,
            },
        )

    artifact = candidate_asset_status(spec)
    if not artifact["available"]:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "candidate_artifact_unavailable",
                "message": str(
                    artifact.get("reason")
                    or "candidate OM failed byte/SHA-256 verification"
                ),
                "candidate_id": candidate_id,
                "artifact_status": artifact,
            },
        )
    try:
        verified_path = await run_in_threadpool(verify_candidate_asset, spec)
    except (FileNotFoundError, OSError, ValueError) as exc:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "candidate_artifact_unavailable",
                "message": str(exc),
                "candidate_id": candidate_id,
                "artifact_status": artifact,
            },
        ) from exc

    image_payload = await _upload_bytes(form.get("image"), "image")
    image = await run_in_threadpool(_decode_image_bytes, image_payload)
    reference_payload: bytes | None = None
    reference = None
    if spec["input_kind"] == "rgb_pair":
        reference_upload = form.get("reference_image") or form.get("reference")
        if reference_upload is None:
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "reference_image_required",
                    "message": (
                        "rgb_pair candidate requires reference_image "
                        "(or reference) multipart file"
                    ),
                    "candidate_id": candidate_id,
                },
            )
        reference_payload = await _upload_bytes(
            reference_upload, "reference_image"
        )
        reference = await run_in_threadpool(
            _decode_image_bytes, reference_payload
        )

    metadata: dict[str, Any] = {
        "candidate_id": candidate_id,
        "model_id": candidate_id,
        "input_kind": spec["input_kind"],
        "input_shape": spec["input_shape"],
        "output_kind": spec["output_kind"],
        "om_path": artifact["path"],
        "verified_om_path": str(verified_path),
        "om_bytes": artifact["bytes"],
        "om_sha256": artifact["sha256"],
        "artifact_tier": artifact.get("tier"),
        "artifact_precision": artifact.get("precision"),
        "actual_resolution": _image_resolution(image),
        "reference_resolution": _image_resolution(reference),
        "image_sha256": hashlib.sha256(image_payload).hexdigest(),
        "reference_image_sha256": (
            hashlib.sha256(reference_payload).hexdigest()
            if reference_payload is not None
            else None
        ),
        "workbench_mode": WORKBENCH_MODE,
    }
    try:
        result = await run_in_threadpool(
            partial(
                _execute_candidate_serialized,
                candidate_id,
                image,
                reference,
            )
        )
    except _ServiceStopping as exc:
        archive = await run_in_threadpool(
            partial(
                _archive_candidate_test_capture,
                image=image,
                reference=reference,
                metadata={**metadata, "status": "service_stopping"},
            )
        )
        raise HTTPException(
            status_code=503,
            detail={
                "code": "service_stopping",
                "message": str(exc),
                "candidate_id": candidate_id,
                "capture": archive,
            },
        ) from exc
    except Exception as exc:
        logger.exception("candidate test run failed: %s", candidate_id)
        archive = await run_in_threadpool(
            partial(
                _archive_candidate_test_capture,
                image=image,
                reference=reference,
                metadata={
                    **metadata,
                    "status": f"failed: {type(exc).__name__}: {exc}",
                },
            )
        )
        raise HTTPException(
            status_code=503,
            detail={
                "code": "candidate_execution_failed",
                "message": f"{type(exc).__name__}: {exc}",
                "candidate_id": candidate_id,
                "capture": archive,
            },
        ) from exc

    archive = await run_in_threadpool(
        partial(
            _archive_candidate_test_capture,
            image=image,
            reference=reference,
            metadata={
                **metadata,
                "status": "completed",
                "inference_ms": result.get("inference_ms"),
                "total_ms": result.get("total_ms"),
            },
        )
    )
    return {
        "status": "completed",
        "workbench_mode": WORKBENCH_MODE,
        "candidate_id": candidate_id,
        "input_kind": spec["input_kind"],
        "reference_required": spec["input_kind"] == "rgb_pair",
        "artifact_status": artifact,
        "capture": archive,
        "cleanup": {
            "candidate_runner": "run_candidate finally cleanup",
            "upload_storage": "memory_only",
            "execution_serialized": True,
        },
        "result": _jsonable(result),
    }


async def _candidate_test_run_payload(request: Request) -> dict[str, Any]:
    """Run any task-adapted candidate without profile-based admission."""

    if not _CANDIDATE_TEST_GATE.acquire(blocking=False):
        raise HTTPException(
            status_code=429,
            detail={
                "code": "candidate_test_busy",
                "message": "候选测试请求已达到并发上限，请稍后重试",
            },
        )
    form = None
    try:
        form = await _multipart_form(request)
        return await _candidate_test_run_with_form(form)
    finally:
        try:
            close = getattr(form, "close", None)
            if callable(close):
                try:
                    result = close()
                    if hasattr(result, "__await__"):
                        await result
                except Exception:
                    logger.warning(
                        "unable to close candidate multipart form",
                        exc_info=True,
                    )
        finally:
            _CANDIDATE_TEST_GATE.release()


def _safe_capture_save(*, original: Any, roi: Any | None, metadata: dict[str, Any]) -> str | None:
    """Archive a user-triggered frame without changing recognition behavior."""

    try:
        record = WORKBENCH.captures.save(original=original, roi=roi, metadata=metadata)
        return str(record["capture_id"])
    except Exception:
        logger.exception("capture archive failed; recognition result is preserved")
        return None


def _image_resolution(image: Any) -> str | None:
    try:
        height, width = np.asarray(image).shape[:2]
        return f"{int(width)}x{int(height)}"
    except (AttributeError, TypeError, ValueError):
        return None


def _palm_gate_decision(
    result: Mapping[str, Any],
    *,
    threshold: float,
    model_id: str = PALM_REJECT_GATE_ID,
) -> tuple[dict[str, Any], bool]:
    palm_probability = float(result.get("palm_probability", 0.0))
    passed = palm_probability >= float(threshold)
    return (
        {
            "model_id": model_id,
            "palm_probability": palm_probability,
            "reject_probability": float(
                result.get("reject_probability", 0.0)
            ),
            "threshold": float(threshold),
            "passed": passed,
        },
        passed,
    )


def _palm_gate_input_contract(hand_rgb: Any) -> dict[str, Any]:
    """Describe the raw detector crop sent to a palm/back classifier."""

    shape = np.asarray(hand_rgb).shape
    return {
        "source": "detected_rgb_bbox",
        "source_shape": [int(value) for value in shape],
        "model_input_shape": [1, 3, 416, 416],
        "preprocess": "BGR LetterBox 416x416 plus NanoDet-Plus-m mean/std",
    }


def _recognition_decision(
    result: Mapping[str, Any],
    *,
    threshold: float,
    threshold_source: str,
    palm_gate: Mapping[str, Any] | None = None,
) -> tuple[str, str, bool]:
    if not result.get("matches"):
        return "no_templates", "当前模型和 ROI 管线没有可用模板", False
    score = float(result.get("score", 0.0))
    gate_passed = bool(palm_gate and palm_gate.get("passed")) if palm_gate else True
    accepted = bool(result.get("accepted")) and gate_passed and score >= threshold
    source_text = f"阈值来源：{threshold_source}"
    if accepted:
        return (
            "matched",
            f"匹配 | 最高分 {score:.4f}，阈值 {threshold:.4f}；{source_text}",
            True,
        )
    return (
        "below_threshold",
        f"未匹配 | 最高分 {score:.4f}，阈值 {threshold:.4f}；{source_text}",
        False,
    )


def _recognition_payload_hand(
    image: Any,
    options: RecognitionOptions,
    *,
    bbox_xyxy: tuple[float, float, float, float] | None = None,
    roi_result_override: Any | None = None,
    archive: bool = True,
    validated: bool = False,
    source: str = "upload",
    device: str | None = None,
    requested_resolution: str | None = None,
    camera_resolution: str | None = None,
    roi_config: dict[str, float] | None = None,
    camera_contract_override: Any | None = None,
) -> dict[str, Any]:
    if not validated:
        _validate_options(options, require_detector=not options.assume_roi)
    threshold_info = _resolved_threshold(options)
    threshold = float(threshold_info["value"])
    camera_contract = (
        camera_contract_override
        if source == "camera" and camera_contract_override is not None
        else _camera_contract(device) if source == "camera" else None
    )
    calibration = _runtime_calibration(
        options, camera_resolution=camera_resolution,
        camera_physical_id=camera_contract.physical_id if camera_contract else None,
        roi_config=roi_config,
        spectrum=camera_contract.spectrum if camera_contract else None,
    )
    if calibration is not None and options.threshold is None:
        threshold = float(calibration["recommended_threshold"])
        threshold_info = {
            "value": threshold,
            "source": "runtime_calibration",
            "calibrated": True,
            "detail": "当前模型、ROI、摄像头和光谱匹配的运行时校准值。",
        }
    started = time.perf_counter_ns()
    # Palm/back classification consumes the original RGB detector box. The
    # 128x128 grayscale palmprint ROI is deliberately not created until the
    # classifier has admitted this hand as a palm.
    hand_rgb: Any | None = None
    hand_geometry: dict[str, Any] = {}
    hand_error = ""
    if roi_result_override is None:
        if options.assume_roi:
            hand_rgb = np.ascontiguousarray(image[:, :, :3], dtype=np.uint8)
            hand_geometry = {
                "roi_mode": "pre_cropped",
                "pipeline_id": ROI_PIPELINE_ID,
            }
        elif bbox_xyxy is not None:
            hand_rgb, hand_geometry, hand_error = WORKBENCH.preprocessor.extract_hand_box_rgb(
                image,
                bbox_xyxy,
            )
        else:
            hand_error = "未提供手掌检测框"
    palm_gate_info: dict[str, Any] | None = (
        None
        if options.use_palm_gate
        else {
            "enabled": False,
            "executed": False,
            "model_id": options.palm_gate_id,
            "reason": "本次请求显式关闭掌心/手背判断。",
        }
    )
    if options.use_palm_gate and not hand_error and hand_rgb is not None:
        with WORKBENCH.execution_lock:
            gate_spec = candidate_spec(options.palm_gate_id)
            gate_runner = run_live_candidate if source == "camera" else run_candidate
            gate_result = gate_runner(options.palm_gate_id, hand_rgb)
            if options.palm_gate_threshold is None:
                gate_threshold = float(gate_spec["threshold"])
                gate_threshold_source = str(
                    gate_spec.get("threshold_source") or "model_manifest"
                )
            else:
                gate_threshold = float(options.palm_gate_threshold)
                gate_threshold_source = "request"
            palm_gate_info, gate_passed = _palm_gate_decision(
                gate_result,
                threshold=gate_threshold,
                model_id=options.palm_gate_id,
            )
            palm_gate_info["enabled"] = True
            palm_gate_info["executed"] = True
            palm_gate_info["input_contract"] = _palm_gate_input_contract(hand_rgb)
            palm_gate_info["threshold_source"] = gate_threshold_source
            palm_gate_info["classification_threshold"] = gate_threshold
            if not gate_passed:
                gate_finished = time.perf_counter_ns()
                outcome = "not_palm"
                status = "未完成：检测到的是手背或非掌心区域"
                return {
                    "accepted": False,
                    "outcome": outcome,
                    "score": 0.0,
                    "threshold": threshold,
                    "threshold_source": threshold_info["source"],
                    "calibration_status": (
                        "calibrated" if threshold_info.get("calibrated", False) else "uncalibrated"
                    ),
                    "status": (
                        f"{status}（掌心概率 {palm_gate_info['palm_probability']:.4f}/"
                        f"{gate_threshold:.4f}）"
                    ),
                    "quality": {},
                    "geometry": _jsonable(hand_geometry),
                    "roi_pipeline_id": ROI_PIPELINE_ID,
                    "matches": [],
                    "timing": {
                        "palm gate ms": (gate_finished - started) / 1e6,
                        "total ms": (gate_finished - started) / 1e6,
                    },
                    "preview_url": _frame_data_url(image),
                    "roi_url": None,
                    "palm_gate": palm_gate_info,
                    "decision": {
                        "threshold": threshold,
                        "threshold_source": threshold_info["source"],
                        "calibrated": bool(threshold_info.get("calibrated", False)),
                    },
                }
    if roi_result_override is None:
        if hand_error:
            roi_result = WORKBENCH.preprocessor.extract_box(
                image,
                bbox_xyxy or (0.0, 0.0, 0.0, 0.0),
            )
        elif options.assume_roi:
            roi_result = WORKBENCH.preprocessor.extract(image, assume_roi=True)
        else:
            assert bbox_xyxy is not None
            roi_result = WORKBENCH.preprocessor.extract_box(image, bbox_xyxy)
    else:
        roi_result = roi_result_override
    error = roi_result.reason if not roi_result.ok or roi_result.roi is None else None
    roi_finished = time.perf_counter_ns()
    if error:
        timing = {
            "ROI / quality ms": (roi_finished - started) / 1e6,
            "total ms": (roi_finished - started) / 1e6,
        }
        payload = {
            "accepted": False,
            "outcome": "roi_rejected",
            "score": 0.0,
            "threshold": threshold,
            "threshold_source": threshold_info["source"],
            "calibration_status": (
                "calibrated" if threshold_info.get("calibrated", False) else "uncalibrated"
            ),
            "status": f"未完成：{error}",
            "quality": _jsonable(roi_result.quality),
            "geometry": _jsonable(roi_result.geometry),
            "roi_pipeline_id": roi_result.pipeline_id,
            "matches": [],
            "timing": timing,
            "preview_url": _frame_data_url(roi_result.preview),
            "roi_url": _frame_data_url(roi_result.roi),
            "palm_gate": palm_gate_info,
            "decision": {
                "threshold": threshold,
                "threshold_source": threshold_info["source"],
                "calibrated": bool(threshold_info.get("calibrated", False)),
            },
        }
        capture_id = _safe_capture_save(
            original=image,
            roi=roi_result.roi,
            metadata={
                "purpose": "recognition",
                "source": source,
                "model_id": options.model_id,
                "backend": options.backend,
                "precision": options.precision,
                "device": device,
                "camera_physical_id": _camera_physical_id(device) if source == "camera" else None,
                "requested_resolution": requested_resolution,
                "actual_resolution": _image_resolution(image),
                "roi_ok": False,
                "quality": _jsonable(roi_result.quality),
                "geometry": _jsonable(roi_result.geometry),
                "roi_pipeline_id": roi_result.pipeline_id,
                "status": f"recognition_failed: {error}",
                "timing": timing,
            },
        ) if archive else None
        if capture_id:
            payload["capture_id"] = capture_id
        return payload
    assert roi_result.roi is not None
    try:
        with WORKBENCH.execution_lock:
            adapter = WORKBENCH.adapter(options.model_id, options.backend, options.precision)
            encoded = adapter.encode(roi_result.roi)
            search_started = time.perf_counter_ns()
            namespace = service_layer._template_namespace(
                options.model_id, options.backend, options.precision
            )
            try:
                result = WORKBENCH.store.search(
                    namespace,
                    adapter,
                    encoded.code,
                    threshold=threshold,
                    top_k=int(options.top_k),
                    roi_pipeline_id=ROI_PIPELINE_ID,
                    roi_config=roi_config,
                    modality=camera_contract.modality if camera_contract else "palmprint",
                    spectrum=camera_contract.spectrum if camera_contract else "visible",
                    camera_physical_id=camera_contract.physical_id if camera_contract else None,
                )
            except RuntimeError as exc:
                raise HTTPException(status_code=503, detail=f"模板存储不可用：{exc}") from exc
    except Exception as exc:
        if archive:
            _safe_capture_save(
            original=image,
            roi=roi_result.roi,
            metadata={
                "purpose": "recognition",
                "source": source,
                "model_id": options.model_id,
                "backend": options.backend,
                "precision": options.precision,
                "device": device,
                "camera_physical_id": _camera_physical_id(device) if source == "camera" else None,
                "requested_resolution": requested_resolution,
                "actual_resolution": _image_resolution(image),
                "roi_ok": True,
                "quality": _jsonable(roi_result.quality),
                "status": f"recognition_error: {type(exc).__name__}: {exc}",
                "timing": {"ROI / quality ms": (roi_finished - started) / 1e6},
            },
            )
        raise
    finished = time.perf_counter_ns()
    outcome, status, accepted = _recognition_decision(
        result,
        threshold=threshold,
        threshold_source=str(threshold_info["source"]),
        palm_gate=palm_gate_info,
    )
    matches = [
        {
            "palm_id": item.get("palm_id") or item.get("user_id"),
            "person_id": item.get("person_id") or item.get("user_id"),
            "display_name": item.get("display_name") or item.get("user_name"),
            "user_id": item.get("palm_id") or item.get("user_id"),
            "user_name": item.get("display_name") or item.get("user_name"),
            "palm_side": item.get("palm_side"),
            "score": float(item.get("score", 0.0)),
            "samples": int(item.get("samples", 0)),
        }
        for item in result.get("matches", [])
    ]
    payload = {
        "accepted": accepted,
        "outcome": outcome,
        "score": float(result.get("score", 0.0)),
        "threshold": threshold,
        "threshold_source": threshold_info["source"],
        "calibration_status": (
            "calibrated" if threshold_info.get("calibrated", False) else "uncalibrated"
        ),
        "palm_id": result.get("palm_id") or result.get("user_id"),
        "person_id": result.get("person_id") or result.get("user_id"),
        "display_name": result.get("display_name") or result.get("user_name"),
        "user_id": result.get("palm_id") or result.get("user_id"),
        "user_name": result.get("display_name") or result.get("user_name"),
        "palm_side": result.get("palm_side"),
        "status": status,
        "quality": _jsonable(roi_result.quality),
        "geometry": _jsonable(roi_result.geometry),
        "roi_pipeline_id": roi_result.pipeline_id,
        "template_summary": WORKBENCH.store.summary(
            service_layer._template_namespace(
                options.model_id, options.backend, options.precision
            ),
            roi_pipeline_id=ROI_PIPELINE_ID,
        ),
        "calibration": {
            "ready": bool(threshold_info.get("calibrated", False)),
            "threshold": threshold,
            "threshold_source": threshold_info["source"],
            "detail": threshold_info.get("detail"),
        },
        "palm_gate": palm_gate_info,
        "decision": {
            "identity_score": float(result.get("score", 0.0)),
            "palm_probability": (
                palm_gate_info.get("palm_probability")
                if palm_gate_info is not None
                else None
            ),
            "threshold": threshold,
            "threshold_source": threshold_info["source"],
            "calibrated": bool(threshold_info.get("calibrated", False)),
        },
        "matches": matches,
        "timing": {
            "ROI / quality ms": (roi_finished - started) / 1e6,
            "preprocess ms": float(encoded.preprocess_ms),
            "model ms": float(encoded.inference_ms),
            "search ms": (finished - search_started) / 1e6,
            "total ms": (finished - started) / 1e6,
        },
        "preview_url": _frame_data_url(roi_result.preview),
        "roi_url": _frame_data_url(roi_result.roi),
    }
    capture_id = _safe_capture_save(
        original=image,
        roi=roi_result.roi,
        metadata={
            "purpose": "recognition",
            "source": source,
            "model_id": options.model_id,
            "backend": options.backend,
            "precision": options.precision,
            "device": device,
            "camera_physical_id": _camera_physical_id(device) if source == "camera" else None,
            "requested_resolution": requested_resolution,
            "actual_resolution": _image_resolution(image),
            "roi_ok": True,
            "quality": _jsonable(roi_result.quality),
            "accepted": payload["accepted"],
            "score": payload["score"],
            "status": status,
            "timing": payload["timing"],
            "palm_id": payload.get("palm_id"),
            "person_id": payload.get("person_id"),
            "display_name": payload.get("display_name"),
            "user_id": payload.get("user_id"),
            "user_name": payload.get("user_name"),
            "roi_pipeline_id": roi_result.pipeline_id,
        },
    ) if archive else None
    if capture_id:
        payload["capture_id"] = capture_id
    return payload


def _recognition_payload(
    image: Any,
    options: RecognitionOptions,
    *,
    archive: bool = True,
    source: str = "upload",
    device: str | None = None,
    requested_resolution: str | None = None,
    camera_resolution: str | None = None,
    roi_config: dict[str, float] | None = None,
    camera_contract_override: Any | None = None,
) -> dict[str, Any]:
    """Detect every palm and return independent identity results."""
    del roi_config
    _validate_options(options, require_detector=not options.assume_roi)
    started = time.perf_counter_ns()
    if options.assume_roi:
        boxes: list[Any] = [None]
    else:
        boxes = service_layer.detect_palms(image, detector_id=options.detector_id)
    detection_ms = (time.perf_counter_ns() - started) / 1e6
    _log_palm_detections(
        source=source,
        boxes=[box for box in boxes if box is not None],
        detector_id=options.detector_id,
        detection_ms=detection_ms,
        image_shape=image.shape,
        device=device,
        requested_resolution=requested_resolution,
    )
    hands: list[dict[str, Any]] = []
    rois: dict[int, Any] = {}
    for index, box in enumerate(boxes, start=1):
        hand_entry: dict[str, Any] = {
            "index": index,
            "bbox_xyxy": list(box.xyxy) if box is not None else None,
            "detection_score": box.score if box is not None else None,
        }
        hand = _recognition_payload_hand(
            image,
            options,
            bbox_xyxy=box.xyxy if box is not None else None,
            archive=False,
            validated=True,
            source=source,
            device=device,
            requested_resolution=requested_resolution,
            camera_resolution=camera_resolution,
            camera_contract_override=camera_contract_override,
        )
        hand.update(hand_entry)
        hands.append(hand)
        # Only a palm that passed the classifier reaches the identity ROI path.
        if hand.get("roi_url") and hand.get("outcome") not in {"not_palm", "palm_uncertain"}:
            roi_result = (
                WORKBENCH.preprocessor.extract(image, assume_roi=True)
                if box is None else WORKBENCH.preprocessor.extract_box(image, box.xyxy)
            )
            if roi_result.roi is not None:
                rois[index] = roi_result.roi
    total_ms = (time.perf_counter_ns() - started) / 1e6
    palm_count = len(hands)
    payload = {
        "status": f"检测到 {palm_count} 只手掌" if hands else "未检测到手掌",
        "detection_count": len(hands),
        "palm_count": palm_count,
        "hands": hands,
        "preview_url": _frame_data_url(image),
        "timing": {"detection ms": detection_ms, "total ms": total_ms},
        "detector_id": options.detector_id,
        "roi_pipeline_id": ROI_PIPELINE_ID,
    }
    if archive:
        try:
            record = WORKBENCH.captures.save_multi(
                original=image,
                rois=rois,
                metadata={"purpose": "recognition", "source": source, "model_id": options.model_id,
                          "detector_id": options.detector_id,
                          "backend": options.backend, "precision": options.precision, "device": device,
                          "requested_resolution": requested_resolution,
                          "actual_resolution": _image_resolution(image),
                          "roi_pipeline_id": ROI_PIPELINE_ID,
                          "hands": [{key: value for key, value in hand.items() if key not in {"preview_url", "roi_url"}}
                                    for hand in hands], "timing": payload["timing"]},
            )
            payload["capture_id"] = record["capture_id"]
        except Exception:
            logger.exception("multi-palm capture archive failed; recognition result is preserved")
    return payload


def _model_payload(spec: Any) -> dict[str, Any]:
    """Describe task support and runtime readiness without quality admission."""

    try:
        asset_status = WORKBENCH.registry.runtime_asset_status(
            spec,
            verify_hash=True,
        )
    except (KeyError, OSError, TypeError, ValueError) as exc:
        asset_status = {
            "ok": False,
            "status": "blocked",
            "reasons": [str(exc)],
            "assets": {},
        }
    adapter_ready = spec.kind == "embedding"
    runtime_ready = bool(asset_status.get("ok", False)) and adapter_ready
    if not adapter_ready:
        runtime_reason = f"尚无单输入掌纹特征执行适配器: {spec.kind}"
    elif not asset_status.get("ok", False):
        reasons = asset_status.get("reasons", [])
        runtime_reason = str(reasons[0]) if reasons else "模型文件或板卡兼容检查未通过"
    else:
        runtime_reason = None
    threshold_info = WORKBENCH.registry.model_threshold_info(spec.id)
    conversion_marker = spec.path("conversion_only_marker")
    conversion_status = {
        "marker_present": bool(conversion_marker and conversion_marker.is_file()),
        "marker_path": str(conversion_marker) if conversion_marker else None,
    }
    return {
        "id": spec.id,
        "model_id": spec.id,
        "display_name": spec.display_name,
        "task_type": "embedding",
        "adapter": spec.raw.get("runtime_adapter", "embedding"),
        "license": spec.license,
        "research_only": spec.research_only,
        "source": spec.source,
        "revision": spec.revision,
        "input_shape": list(spec.input_shape),
        "feature_dim": spec.feature_dim,
        "metric": spec.metric,
        "available_backends": ["npu"] if adapter_ready else [],
        "precision_options": [SUPPORTED_PRECISION] if adapter_ready else [],
        "threshold": threshold_info,
        "runnable": runtime_ready,
        "usable_for_recognition": runtime_ready,
        "runtime_reason": runtime_reason,
        "known_issues": list(spec.raw.get("known_issues") or []),
        "conversion_status": conversion_status,
        "validation": {
            "formal": spec.raw.get("formal_validation") or {},
            "npu_status": spec.raw.get("candidate_npu_status"),
        },
        "status": {
            "file_ready": bool(asset_status.get("ok", False)),
            "runtime_ready": runtime_ready,
            "numerical": (
                (spec.raw.get("formal_validation") or {}).get("numeric_compare_100", {}).get("status")
                if isinstance(spec.raw.get("formal_validation"), dict)
                else None
            ),
            "dataset": (
                (spec.raw.get("formal_validation") or {}).get("tongji_evaluation", {}).get("status")
                if isinstance(spec.raw.get("formal_validation"), dict)
                else None
            ),
        },
        "asset_status": asset_status,
    }


def _candidate_task_type(candidate: Any) -> str:
    """Normalize manifest task text for the heterogeneous comparison table."""

    raw = dict(getattr(candidate, "raw", {}) or {})
    explicit = raw.get("task_type") or raw.get("taskType")
    if isinstance(explicit, str) and explicit.strip():
        return explicit.strip().lower()
    task = str(getattr(candidate, "task", "")).lower()
    modality = str(getattr(candidate, "modality", "")).lower()
    kind = str(getattr(candidate, "kind", "")).lower()
    if "segmentation" in task or "segment" in task:
        return "segmentation"
    if "detector" in task or "detection" in task:
        return "detector"
    if "roi" in task or "alignment" in task or "localization" in task or "keypoint" in task:
        return "roi"
    if "sdk" in task or kind == "sdk":
        return "sdk"
    if "vein" in modality:
        return "vein_embedding"
    if "classifier" in task or "classification" in task or "logit" in task:
        return "classifier"
    if "embedding" in task or "feature" in task or kind == "embedding":
        return "embedding"
    if "code" in task or kind == "code":
        return "code"
    return "audit"


def _dataset_payload(item: dict[str, Any]) -> dict[str, Any]:
    dataset_id = str(item.get("id") or "unknown")
    extract_value = item.get("extract_dir") or item.get("local_dir")
    archive_value = item.get("archive")
    extract_dir = (ROOT / str(extract_value)).resolve() if extract_value else None
    archive = (ROOT / str(archive_value)).resolve() if archive_value else None
    extract_present = bool(extract_dir and extract_dir.is_dir())
    archive_present = bool(archive and archive.is_file())
    ready = False
    if dataset_id in {"tongji", "polyu"} and extract_present:
        try:
            ready = bool(audit_extracted(dataset_id).get("ready"))
        except (OSError, ValueError):
            ready = False
    if ready:
        status = "ready"
        description = "结构校验通过"
    elif extract_present:
        status = "ready"
        description = "本地目录存在"
    elif archive_present:
        status = "downloaded"
        description = "归档已下载，等待解压或校验"
    else:
        status = "unavailable"
        description = "等待下载或登记本地目录"
    return {
        "id": dataset_id,
        "dataset_id": dataset_id,
        "display_name": item.get("display_name", dataset_id),
        "status": status,
        "archive_present": archive_present,
        "extract_present": extract_present,
        "description": description,
        "spectra": item.get("spectra", []),
    }


def _status_items(rows: list[dict[str, Any]], kind: str) -> list[dict[str, Any]]:
    """Normalize legacy Chinese DataFrame columns for the React asset lists."""

    title_keys = {
        "models": ("模型", "名称", "节点"),
        "datasets": ("数据集", "名称"),
        "cameras": ("节点", "名称"),
    }.get(kind, ("名称", "节点"))
    result = []
    for row in rows:
        title = next((row.get(key) for key in title_keys if row.get(key) not in (None, "")), "未命名项目")
        status = row.get("状态") or row.get("转换状态") or row.get("CPU") or row.get("status")
        description = row.get("说明") or row.get("用途") or row.get("许可") or row.get("state")
        fields = {key: value for key, value in row.items() if key not in title_keys and key not in {"状态", "说明", "state"}}
        result.append({"id": str(title), "title": str(title), "status": status, "description": description, "fields": fields, **row})
    return result


def _records(frame: Any) -> list[dict[str, Any]]:
    if frame is None:
        return []
    try:
        values = frame.to_dict(orient="records")
    except AttributeError:
        return []
    return [_jsonable(item) for item in values]


_ROI_CALIBRATION_LOCK = threading.RLock()
_LIVE_ANALYSIS_FRAME_LOCK = threading.Lock()
_LIVE_ANALYSIS_FRAME_SEQUENCE = 0


def _next_live_analysis_frame_id(timestamp_ns: int) -> str:
    """Return a process-unique ID for one captured-and-analysed camera frame."""

    global _LIVE_ANALYSIS_FRAME_SEQUENCE
    with _LIVE_ANALYSIS_FRAME_LOCK:
        _LIVE_ANALYSIS_FRAME_SEQUENCE += 1
        return f"live-{int(timestamp_ns)}-{_LIVE_ANALYSIS_FRAME_SEQUENCE}"


def _camera_contract(device: str | None):
    if not device:
        raise HTTPException(status_code=422, detail="摄像头设备不能为空")
    for item in list_v4l2_devices():
        if item.path == str(device) or str(device) in item.aliases:
            if not item.admitted:
                raise HTTPException(status_code=422, detail="摄像头未配置兼容的模态和光谱")
            return item
    raise HTTPException(status_code=422, detail="摄像头必须来自最近一次V4L2发现清单")


def _capture_camera_reserved(
    device: str,
    width: int,
    height: int,
    session: str | None,
    *,
    encode_jpeg: bool,
) -> Any:
    """Acquire both camera gates and capture in one worker-thread scope."""

    with _camera_reservation(session):
        _camera_contract(device)
        return WORKBENCH.capture_camera_frame(
            device,
            width,
            height,
            encode_jpeg=encode_jpeg,
            session=session,
        )


def _open_camera_reserved(
    device: str,
    width: int,
    height: int,
    session: str,
) -> Any:
    with _camera_reservation(session):
        contract = _camera_contract(device)
        WORKBENCH.open_camera_session(device, width, height, session)
        return contract


def _camera_frame_payload(
    device: str,
    width: int,
    height: int,
    session: str | None,
    *,
    preview: bool,
    max_width: int,
    quality: int,
) -> dict[str, Any]:
    frame = _capture_camera_reserved(
        device,
        width,
        height,
        session,
        encode_jpeg=not preview,
    )
    payload = frame.jpeg
    actual_height, actual_width = frame.rgb.shape[:2]
    actual_resolution = f"{int(actual_width)}x{int(actual_height)}"
    preview_width, preview_height = actual_width, actual_height
    if preview:
        payload, (preview_width, preview_height) = _preview_jpeg(
            frame,
            max_width=max_width,
            quality=quality,
        )
    if not payload:
        raise HTTPException(status_code=503, detail="摄像头未生成 JPEG 帧")
    return {
        "payload": payload,
        "actual_resolution": actual_resolution,
        "preview_resolution": f"{int(preview_width)}x{int(preview_height)}",
        "timestamp_ns": frame.timestamp_ns,
        "frame_format": getattr(frame, "frame_format", "unknown"),
        "physical_id": getattr(frame, "physical_id", ""),
    }


def _save_manual_palm_sample_reserved(
    device: str,
    width: int,
    height: int,
    session: str | None,
    *,
    label: str,
) -> dict[str, Any]:
    """Capture and persist one operator-labelled classifier-test frame."""

    if label not in {"palm", "back"}:
        raise HTTPException(status_code=422, detail="样本标签必须是 palm 或 back")
    with _camera_reservation(session):
        _camera_contract(device)
        frame = WORKBENCH.capture_camera_frame(
            device,
            width,
            height,
            encode_jpeg=False,
            session=session,
        )
        ok, encoded = cv2.imencode(
            ".jpg",
            cv2.cvtColor(frame.rgb, cv2.COLOR_RGB2BGR),
            [cv2.IMWRITE_JPEG_QUALITY, 95],
        )
        if not ok:
            raise HTTPException(status_code=500, detail="无法编码测试帧")
        created_at = time.time()
        day = time.strftime("%Y%m%d", time.localtime(created_at))
        directory = (REPORT_DIR / "manual-palm-samples" / day).resolve()
        if REPORT_DIR.resolve() not in directory.parents:
            raise HTTPException(status_code=500, detail="测试样本目录越界")
        directory.mkdir(parents=True, exist_ok=True)
        stem = (
            f"{label}-{time.strftime('%H%M%S', time.localtime(created_at))}-"
            f"{uuid4().hex[:8]}"
        )
        image_path = directory / f"{stem}.jpg"
        metadata_path = directory / f"{stem}.json"
        image_bytes = encoded.tobytes()
        image_path.write_bytes(image_bytes)
        image_height, image_width = frame.rgb.shape[:2]
        sha256 = hashlib.sha256(image_bytes).hexdigest()
        metadata = {
            "schema_version": 1,
            "label": label,
            "meaning": "掌心" if label == "palm" else "手背",
            "created_at": created_at,
            "device": device,
            "session": session,
            "requested_resolution": f"{width}x{height}",
            "actual_resolution": f"{image_width}x{image_height}",
            "frame_format": getattr(frame, "frame_format", "unknown"),
            "image": image_path.name,
            "bytes": len(image_bytes),
            "sha256": sha256,
        }
        metadata_path.write_text(
            json.dumps(metadata, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        return {
            "ok": True,
            "label": label,
            "meaning": metadata["meaning"],
            "created_at": created_at,
            "path": str(image_path),
            "metadata_path": str(metadata_path),
            "relative_path": str(image_path.relative_to(REPORT_DIR.resolve())),
            "width": image_width,
            "height": image_height,
            "bytes": len(image_bytes),
            "sha256": sha256,
        }


def _recognize_camera_reserved(
    device: str,
    width: int,
    height: int,
    session: str | None,
    options: CameraRecognitionOptions,
) -> dict[str, Any]:
    """Keep camera ownership through capture and the serialized NPU operation."""

    with _camera_reservation(session):
        _camera_contract(device)
        frame = WORKBENCH.capture_camera_frame(
            device,
            width,
            height,
            encode_jpeg=False,
            session=session,
        )
        return _recognition_payload(
            frame.rgb,
            options,
            source="camera",
            device=device,
            requested_resolution=options.resolution,
            camera_resolution=_image_resolution(frame.rgb),
            roi_config=None,
        )


def _live_analysis_camera_reserved(
    device: str,
    width: int,
    height: int,
    session: str | None,
    options: CameraRecognitionOptions,
) -> dict[str, Any]:
    """Capture, detect, classify, and recognise exactly one camera frame.

    This is the live-view transaction boundary: preview pixels, bounding boxes,
    palm-gate verdicts, and identity matches all originate from ``frame.rgb``.
    It intentionally does not archive continuous frames.
    """

    transaction_started = time.perf_counter_ns()
    contract = _camera_session_contract(device, session)
    with _camera_reservation(session):
        frame, stream_state = WORKBENCH.next_live_analysis_frame(
            device,
            width,
            height,
            session=str(session or ""),
            fps=LIVE_ANALYSIS_CAPTURE_FPS,
            camera_contract=contract,
        )
    capture_finished = time.perf_counter_ns()
    timestamp_ns = int(getattr(frame, "timestamp_ns", time.time_ns()))
    frame_id = _next_live_analysis_frame_id(timestamp_ns)
    analysis = _recognition_payload(
        frame.rgb,
        options,
        archive=False,
        source="camera",
        device=device,
        requested_resolution=options.resolution,
        camera_resolution=_image_resolution(frame.rgb),
        roi_config=None,
        camera_contract_override=contract,
    )
    analysis_finished = time.perf_counter_ns()
    preview_payload, (preview_width, preview_height) = _preview_jpeg(
        frame,
        max_width=960,
        quality=72,
    )
    preview_finished = time.perf_counter_ns()
    if not preview_payload:
        raise HTTPException(status_code=503, detail="实时分析未生成预览帧")
    image_height, image_width = frame.rgb.shape[:2]
    timing = dict(analysis.get("timing") or {})
    timing.update(
        {
            "frame wait ms": (capture_finished - transaction_started) / 1e6,
            "analysis ms": (analysis_finished - capture_finished) / 1e6,
            "preview ms": (preview_finished - analysis_finished) / 1e6,
            "frame total ms": (time.perf_counter_ns() - transaction_started) / 1e6,
        }
    )
    analysis.update(
        {
            "frame_id": frame_id,
            "frame_timestamp_ns": timestamp_ns,
            "preview_url": _jpeg_data_url(preview_payload),
            "capture_resolution": f"{int(image_width)}x{int(image_height)}",
            "preview_resolution": f"{int(preview_width)}x{int(preview_height)}",
            "frame_format": getattr(frame, "frame_format", "unknown"),
            "requested_capture_fps": LIVE_ANALYSIS_CAPTURE_FPS,
            "capture_fps": getattr(frame, "capture_fps", None),
            "stream": stream_state,
            "timing": timing,
        }
    )
    _log_live_analysis_outcome(
        device=device,
        frame_id=frame_id,
        analysis=analysis,
        stream=stream_state,
        timing=timing,
    )
    return analysis


def _prepare_enrollment_sample(
    image: Any,
    assume_roi: bool,
    options: EnrollmentOptions,
    metadata: dict[str, Any],
) -> dict[str, Any]:
    """Run ROI detection, archiving, and preview encoding in a worker thread."""

    result, error = service_layer._extract(
        image,
        assume_roi,
        detector_id=options.detector_id,
        roi_config=None,
    )
    if error or result.roi is None:
        raise HTTPException(status_code=422, detail=error or "ROI 提取失败")
    capture_id = _safe_capture_save(
        original=image,
        roi=result.roi,
        metadata={
            **metadata,
            "roi_ok": True,
            "quality": _jsonable(result.quality),
            "geometry": _jsonable(result.geometry),
            "roi_pipeline_id": ROI_PIPELINE_ID,
            "status": "enrollment_selected",
        },
    )
    if not capture_id:
        raise HTTPException(status_code=503, detail="无法保存入选采集样本")
    return {
        "result": result,
        "capture_id": capture_id,
        "preview_url": _frame_data_url(result.preview),
        "roi_url": _frame_data_url(result.roi, image_format=".png"),
        "quality": _jsonable(result.quality),
        "geometry": _jsonable(result.geometry),
        "actual_resolution": _image_resolution(image),
    }


def _camera_physical_id(device: str | None) -> str:
    if not device:
        return "unknown"
    try:
        item = _camera_contract(device)
    except HTTPException:
        return str(device)
    return item.physical_id or item.path


def _fixed_roi_config(device: str | None, resolution: str | None) -> dict[str, float]:
    default = {
        "center_x": FIXED_ROI_CENTER_X,
        "center_y": FIXED_ROI_CENTER_Y,
        "side_ratio": FIXED_ROI_SIDE_RATIO,
    }
    key = f"{_camera_physical_id(device)}|{resolution or 'default'}"
    with _ROI_CALIBRATION_LOCK:
        try:
            payload = json.loads(ROI_CALIBRATION_PATH.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return default
    entry = payload.get(key) if isinstance(payload, dict) else None
    if not isinstance(entry, dict):
        return default
    try:
        return FixedRoiCalibration(**entry).model_dump()
    except AttributeError:
        return FixedRoiCalibration(**entry).dict()
    except Exception:
        return default


def _save_fixed_roi_config(device: str, resolution: str, config: FixedRoiCalibration) -> dict[str, Any]:
    key = f"{_camera_physical_id(device)}|{resolution}"
    try:
        payload = json.loads(ROI_CALIBRATION_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        payload = {}
    if not isinstance(payload, dict):
        payload = {}
    try:
        value = config.model_dump()
    except AttributeError:
        value = config.dict()
    payload[key] = value
    ROI_CALIBRATION_PATH.parent.mkdir(parents=True, exist_ok=True)
    temporary = ROI_CALIBRATION_PATH.with_suffix(".tmp")
    with _ROI_CALIBRATION_LOCK:
        temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        temporary.replace(ROI_CALIBRATION_PATH)
    return {"key": key, **value, "roi_pipeline_id": ROI_PIPELINE_ID}


def _camera_payload() -> list[dict[str, Any]]:
    states = WORKBENCH.camera_states()
    resolutions = list(camera_resolution_options())
    rows = []
    for device in list_v4l2_devices():
        rows.append(
            {
                "device": device.path,
                "path": device.path,
                "name": device.name or "V4L2 视频节点",
                "physical_id": device.physical_id or device.path,
                "aliases": list(device.aliases or (device.path,)),
                "camera_physical_id": device.physical_id or device.path,
                "modality": device.modality,
                "spectrum": device.spectrum,
                "admitted": bool(device.admitted),
                "resolutions": resolutions,
                "state": states.get(device.path, "已检测，未打开"),
                **getattr(WORKBENCH, "camera_details", {}).get(device.path, {}),
            }
        )
    return rows


def _status_payload() -> dict[str, Any]:
    try:
        summary_text, model_frame, dataset_frame, camera_frame = service_layer.system_status()
        plain_summary = str(summary_text).replace("**", "")
        summary = {
            "status": "warning" if "alarm" in plain_summary.lower() else "ok",
            "message": plain_summary,
            "text": plain_summary,
            "cann": service_layer._status_summary(service_layer._cann_status()),
            "npu": service_layer._status_summary(
                service_layer._command_output(["npu-smi", "info"])
            ),
            "camera_count": len(_camera_payload()),
            "template_count": sum(
                len(
                    WORKBENCH.store.users(
                        service_layer._template_namespace(spec.id, "npu", precision)
                    )
                )
                for spec in _runtime_specs()
                if spec.kind == "embedding"
                for precision in (SUPPORTED_PRECISION,)
            ),
        }
        # The production status surface is intentionally NPU-only.  Detailed
        # CPU/EDCC and unadmitted candidates remain available from
        # /api/candidates for research auditing, never from this live asset
        # summary used by the touch UI.
        models = [_model_payload(spec) for spec in _selectable_model_specs()]
        datasets = _status_items(_records(dataset_frame), "datasets")
        cameras = _status_items(_records(camera_frame), "cameras")
    except Exception as exc:  # status must remain usable when optional tools are absent
        summary = {"status": "warning", "text": f"状态读取部分失败: {exc}"}
        summary.update({"message": summary["text"], "camera_count": len(_camera_payload())})
        models = [_model_payload(spec) for spec in _selectable_model_specs()]
        datasets = [_dataset_payload(item) for item in load_dataset_manifest()["datasets"]]
        cameras = _camera_payload()
    return {"summary": _jsonable(summary), "models": models, "datasets": datasets, "cameras": cameras}


def _session_response(state: EnrollmentState, *, status: str | None = None, **extra: Any) -> dict[str, Any]:
    """Serialize a registration session without returning biometric originals."""

    review_actions_enabled = (
        state.options.mode == "assisted"
        and state.phase == "reviewing"
        and len(state.samples) == MAX_ENROLL_SAMPLES
    )
    return {
        "id": state.session_id,
        "session_id": state.session_id,
        "phase": state.phase,
        "status": status or state.guide,
        "guide": state.guide,
        "mode": state.options.mode,
        "review_actions_enabled": review_actions_enabled,
        "person_id": state.options.person_id,
        "display_name": state.options.display_name,
        "palm_side": state.options.palm_side,
        "palm_id": state.completed_palm_id,
        "countdown_remaining": state.countdown_remaining,
        "detection_boxes": list(state.detection_boxes),
        "sample_count": len(state.samples),
        "capture_ids": list(state.capture_ids),
        "samples": [
            {
                "id": sample.sample_id,
                "capture_id": sample.capture_id,
                "preview_url": sample.preview_url,
                "roi_url": sample.roi_url,
                "original_url": f"/api/captures/{sample.capture_id}/original",
                "quality": _jsonable(sample.quality),
                "geometry": _jsonable(sample.geometry),
            }
            for sample in state.samples
        ],
        "preview_url": state.last_preview_url,
        "roi_url": state.last_roi_url,
        "quality": _jsonable(state.last_quality),
        "geometry": _jsonable(state.last_geometry),
        "rejections": dict(state.rejection_counts),
        "last_error": state.last_error,
        "min_samples": MAX_ENROLL_SAMPLES,
        "max_samples": MAX_ENROLL_SAMPLES,
        "model_id": state.options.model_id,
        "detector_id": state.options.detector_id,
        "backend": state.options.backend,
        "precision": state.options.precision,
        "roi_pipeline_id": ROI_PIPELINE_ID,
        "actual_resolution": state.actual_resolution,
        **extra,
    }


def _validate_enrollment_identity(options: EnrollmentOptions) -> tuple[str, str, str]:
    person_id = (options.person_id or "").strip()
    display_name = (options.display_name or "").strip() or person_id
    if not person_id:
        raise HTTPException(status_code=422, detail="人员编号为必填稳定主键")
    if ":" in person_id:
        raise HTTPException(status_code=422, detail="人员编号不能包含 ':'")
    if options.mode not in {"self_service", "assisted"}:
        raise HTTPException(status_code=422, detail="注册模式必须为 self_service 或 assisted")
    palm_side = str(options.palm_side or "palm").strip().lower()
    if palm_side not in {"palm", "left", "right"}:
        raise HTTPException(status_code=422, detail="手掌侧别必须为 left、right 或 palm")
    options.palm_side = palm_side
    return person_id, display_name, palm_side


def _cleanup_enrollment_captures(state: EnrollmentState) -> bool:
    capture_ids = list(state.capture_ids)
    if not capture_ids:
        return True
    try:
        WORKBENCH.captures.cleanup_many(capture_ids)
    except Exception:
        logger.exception("unable to delete enrollment captures for session %s", state.session_id)
        return False
    with _SESSION_LOCK:
        state.capture_ids = [
            capture_id for capture_id in state.capture_ids if capture_id not in capture_ids
        ]
    return True


def _stop_auto_capture(state: EnrollmentState) -> None:
    global _AUTO_ENROLL_SESSION_ID
    state.stop_event.set()
    with _AUTO_ENROLL_LOCK:
        if _AUTO_ENROLL_SESSION_ID == state.session_id:
            _AUTO_ENROLL_SESSION_ID = None
    if state.device and state.resolution:
        try:
            width, height = _parse_resolution(state.resolution)
            WORKBENCH.close_cameras(
                device=state.device,
                width=width,
                height=height,
                session=state.session_id,
            )
        except Exception:
            logger.exception("unable to release enrollment camera for %s", state.session_id)


def _require_camera_not_reserved(session: str | None = None) -> None:
    """Keep browser preview/recognition from invalidating auto enrollment."""

    with _AUTO_ENROLL_LOCK:
        owner = _AUTO_ENROLL_SESSION_ID
    if owner and owner != session:
        raise HTTPException(status_code=409, detail="摄像头正在由自动注册会话独占")


def _wait_for_auto_capture(state: EnrollmentState, timeout: float = 3.0) -> None:
    worker = state.worker
    if worker is not None and worker.is_alive() and worker is not threading.current_thread():
        worker.join(timeout=timeout)


def _set_enrollment_failure(state: EnrollmentState, message: str) -> None:
    global _AUTO_ENROLL_SESSION_ID
    with _SESSION_LOCK:
        if state.phase in {"completed", "cancelled"}:
            return
        state.phase = "failed"
        state.guide = message
        state.last_error = message
        state.completed_at = time.time()
    _cleanup_enrollment_captures(state)
    with _AUTO_ENROLL_LOCK:
        if _AUTO_ENROLL_SESSION_ID == state.session_id:
            _AUTO_ENROLL_SESSION_ID = None


def _geometry_is_stable(previous: dict[str, Any], current: dict[str, Any]) -> bool:
    if not previous or not current:
        return False
    try:
        center_delta = max(
            abs(float(previous["center_x"]) - float(current["center_x"])),
            abs(float(previous["center_y"]) - float(current["center_y"])),
        )
        angle_delta = abs(float(previous["angle_deg"]) - float(current["angle_deg"]))
        old_side = max(float(previous["crop_side"]), 1.0)
        scale_delta = abs(float(current["crop_side"]) - old_side) / old_side
    except (KeyError, TypeError, ValueError):
        return False
    return center_delta <= 0.035 and angle_delta <= 8.0 and scale_delta <= 0.12


def _complete_enrollment(state: EnrollmentState) -> dict[str, Any]:
    """Encode five selected ROIs and atomically replace the stable palm."""

    person_id, display_name, palm_side = _validate_enrollment_identity(state.options)
    if len(state.samples) != MAX_ENROLL_SAMPLES:
        raise ValueError(f"需要恰好 {MAX_ENROLL_SAMPLES} 个合格样本")
    camera_contract = _camera_contract(state.device) if state.device else None
    namespace = service_layer._template_namespace(
        state.options.model_id, state.options.backend, state.options.precision
    )
    stable_palm_id = WORKBENCH.store.palm_id(person_id, palm_side)
    new_capture_ids = {sample.capture_id for sample in state.samples}
    # Bind the new captures before publishing the embedding generation.  If a
    # capture write fails, the caller removes these files and the old template
    # generation remains untouched.
    for capture_id in new_capture_ids:
        WORKBENCH.captures.update_metadata(
            capture_id,
            model_id=state.options.model_id,
            backend=state.options.backend,
            precision=state.options.precision,
            palm_id=stable_palm_id,
            person_id=person_id,
            display_name=display_name,
            user_id=stable_palm_id,
            user_name=display_name,
            palm_side=palm_side,
            roi_pipeline_id=ROI_PIPELINE_ID,
            accepted=False,
            status="enrollment_pending_template",
        )
    with _workbench_job_lock():
        adapter = WORKBENCH.adapter(
            state.options.model_id, state.options.backend, state.options.precision
        )
        codes = [adapter.encode(sample.roi).code for sample in state.samples]
        replacement = WORKBENCH.store.replace_palm(
            namespace,
            codes,
            person_id=person_id,
            display_name=display_name,
            palm_side=palm_side,
            roi_pipeline_id=ROI_PIPELINE_ID,
            roi_config=state.roi_config or None,
            modality=camera_contract.modality if camera_contract else "palmprint",
            spectrum=camera_contract.spectrum if camera_contract else "visible",
            camera_physical_id=camera_contract.physical_id if camera_contract else None,
        )
    for capture_id in new_capture_ids:
        try:
            WORKBENCH.captures.update_metadata(
                capture_id, accepted=True, status="enrolled"
            )
        except Exception:
            # The template generation is already committed.  Preserve the
            # sample rather than reporting a false failed registration.
            logger.exception("unable to finalize enrollment capture %s", capture_id)
    # The replacement has committed successfully.  Only now is it safe to
    # remove earlier images for the same stable palm.
    try:
        WORKBENCH.captures.purge_template(
            model_id=state.options.model_id,
            palm_id=replacement["palm_id"],
            keep_capture_ids=new_capture_ids,
            roi_pipeline_id=ROI_PIPELINE_ID,
        )
    except Exception as exc:
        # Do not report a committed template as failed, but retain exact purge
        # coordinates for the next delete request or orderly shutdown.
        logger.exception("unable to remove replaced enrollment captures")
        _record_capture_purge_failure(
            model_id=state.options.model_id,
            palm_id=replacement["palm_id"],
            roi_pipeline_id=ROI_PIPELINE_ID,
            error=exc,
            template_deleted=False,
            keep_capture_ids=new_capture_ids,
        )
    return replacement


def _auto_capture_worker(state: EnrollmentState) -> None:
    """Own one camera session and archive only the five selected frames."""

    global _AUTO_ENROLL_SESSION_ID
    assert state.device is not None and state.resolution is not None
    width, height = _parse_resolution(state.resolution)
    started = time.monotonic()
    stable_since: float | None = None
    previous_geometry: dict[str, Any] = {}
    previous_roi: np.ndarray | None = None
    first_quality_at: float | None = None
    progress_at = started + AUTO_ENROLL_COUNTDOWN_SECONDS
    try:
        with _SESSION_LOCK:
            state.phase = "camera_opening"
            state.guide = "正在打开摄像头"
        WORKBENCH.open_camera_session(state.device, width, height, state.session_id)
        while not state.stop_event.is_set():
            now = time.monotonic()
            elapsed = now - started
            if elapsed > AUTO_ENROLL_COUNTDOWN_SECONDS and now - progress_at >= AUTO_ENROLL_STABILITY_TIMEOUT_SECONDS:
                _set_enrollment_failure(state, "30 秒内没有新的合格样本，请调整手掌距离和光照后重试")
                return
            with _SESSION_LOCK:
                if state.phase in {"cancelled", "completed", "failed", "reviewing"}:
                    return
                if elapsed < AUTO_ENROLL_COUNTDOWN_SECONDS:
                    countdown_elapsed = elapsed
                    state.phase = "countdown"
                    state.countdown_remaining = max(1, int(AUTO_ENROLL_COUNTDOWN_SECONDS - countdown_elapsed + 0.99))
                    state.guide = f"请在画面中保留一只掌心，{state.countdown_remaining} 秒后开始"
                else:
                    state.countdown_remaining = 0
                    state.phase = "waiting_position"
                    state.guide = "请在画面中保留一只掌心并保持稳定"
            try:
                frame = WORKBENCH.capture_camera_frame(
                    state.device,
                    width,
                    height,
                    encode_jpeg=False,
                    session=state.session_id,
                )
            except (CameraError, ValueError) as exc:
                _set_enrollment_failure(state, f"摄像头异常：{exc}")
                return
            if elapsed < AUTO_ENROLL_COUNTDOWN_SECONDS:
                with _SESSION_LOCK:
                    state.last_preview_url = _frame_data_url(frame.rgb)
                    state.last_roi_url = None
                    state.last_quality = {}
                    state.last_geometry = {}
                time.sleep(AUTO_ENROLL_FRAME_INTERVAL_SECONDS)
                continue
            boxes = service_layer.detect_palms(
                frame.rgb, detector_id=state.options.detector_id
            )
            with _SESSION_LOCK:
                state.detection_boxes = [
                    {"index": index, "bbox_xyxy": list(box.xyxy),
                     "detection_score": box.score}
                    for index, box in enumerate(boxes, start=1)
                ]
            if len(boxes) == 1:
                result = WORKBENCH.preprocessor.extract_box(frame.rgb, boxes[0].xyxy)
                error = result.reason if not result.ok or result.roi is None else None
            else:
                error = "未检测到手掌" if not boxes else "检测到多只手，注册时请只保留一只手"
                result = service_layer.RoiResult(False, reason=error)
            now = time.monotonic()
            state.actual_resolution = _image_resolution(frame.rgb)
            with _SESSION_LOCK:
                preview = result.preview if result.preview is not None else frame.rgb
                state.last_preview_url = _frame_data_url(preview)
                state.last_roi_url = _frame_data_url(result.roi, image_format=".png")
                state.last_quality = _jsonable(result.quality)
                state.last_geometry = _jsonable(result.geometry)
            if error or result.roi is None:
                reason = error or "ROI 提取失败"
                with _SESSION_LOCK:
                    state.rejection_counts[reason] = state.rejection_counts.get(reason, 0) + 1
                    state.last_error = reason
                    state.phase = "waiting_position"
                    state.guide = "请在画面中保留一只掌心，调整距离和光照"
                if first_quality_at is None and now - started >= AUTO_ENROLL_WAITING_HAND_TIMEOUT_SECONDS:
                    _set_enrollment_failure(state, "20 秒内未获得合格画面，请保持一只掌心朝向摄像头后重试")
                    return
                stable_since = None
                previous_geometry = {}
                time.sleep(AUTO_ENROLL_FRAME_INTERVAL_SECONDS)
                continue

            if first_quality_at is None:
                first_quality_at = now
            current_geometry = result.geometry
            frame_delta = float(np.mean(np.abs(result.roi.astype(np.float32) - previous_roi.astype(np.float32)))) if previous_roi is not None else float("inf")
            previous_roi = result.roi.copy()
            with _SESSION_LOCK:
                state.last_error = None
                state.last_quality["frame_delta"] = frame_delta if np.isfinite(frame_delta) else None
            if not _geometry_is_stable(previous_geometry, current_geometry) or frame_delta > 5.0:
                stable_since = now
                previous_geometry = current_geometry
                with _SESSION_LOCK:
                    state.phase = "stabilizing"
                    state.guide = "画面中保留一只掌心，保持画面稳定"
                time.sleep(AUTO_ENROLL_FRAME_INTERVAL_SECONDS)
                continue
            previous_geometry = current_geometry
            assert stable_since is not None
            if now - stable_since < AUTO_ENROLL_STABLE_SECONDS:
                with _SESSION_LOCK:
                    state.phase = "stabilizing"
                    state.guide = "保持不动，正在稳定定位"
                time.sleep(AUTO_ENROLL_FRAME_INTERVAL_SECONDS)
                continue
            if now - state.last_accepted_at < AUTO_ENROLL_SAMPLE_INTERVAL_SECONDS:
                with _SESSION_LOCK:
                    state.phase = "collecting"
                    state.guide = "轻微调整手掌，准备下一张样本"
                time.sleep(AUTO_ENROLL_FRAME_INTERVAL_SECONDS)
                continue
            if any(float(np.mean(np.abs(result.roi.astype(np.float32) - sample.roi.astype(np.float32)))) < 0.8 for sample in state.samples):
                with _SESSION_LOCK:
                    state.rejection_counts["near_duplicate"] = state.rejection_counts.get("near_duplicate", 0) + 1
                    state.phase = "collecting"
                    state.guide = "请轻微调整手掌后重采，避免重复样本"
                time.sleep(AUTO_ENROLL_FRAME_INTERVAL_SECONDS)
                continue
            capture_id = _safe_capture_save(
                original=frame.rgb,
                roi=result.roi,
                metadata={
                    "purpose": "enrollment",
                    "source": "camera_auto",
                    "model_id": state.options.model_id,
                    "detector_id": state.options.detector_id,
                    "backend": state.options.backend,
                    "precision": state.options.precision,
                    "device": state.device,
                    "template_namespace": service_layer._template_namespace(state.options.model_id, state.options.backend, state.options.precision),
                    "person_id": state.options.person_id,
                    "palm_side": state.options.palm_side,
                    "requested_resolution": state.resolution,
                    "actual_resolution": _image_resolution(frame.rgb),
                    "roi_mode": "detected_bbox",
                    "camera_physical_id": _camera_physical_id(state.device),
                    "roi_ok": True,
                    "quality": {**_jsonable(result.quality), "frame_delta": frame_delta},
                    "geometry": _jsonable(result.geometry),
                    "roi_pipeline_id": ROI_PIPELINE_ID,
                    "status": "enrollment_selected",
                    "enrollment_session_id": state.session_id,
                },
            )
            if not capture_id:
                _set_enrollment_failure(state, "无法保存入选采集样本")
                return
            sample = EnrollmentSample(
                sample_id=uuid4().hex,
                roi=result.roi.copy(),
                capture_id=capture_id,
                preview_url=_frame_data_url(result.preview),
                roi_url=_frame_data_url(result.roi, image_format=".png"),
                quality=_jsonable(result.quality),
                geometry=_jsonable(result.geometry),
            )
            discard_capture = False
            with _SESSION_LOCK:
                if state.phase in {"cancelled", "completed", "failed"} or state.stop_event.is_set():
                    discard_capture = True
                else:
                    state.samples.append(sample)
                    state.capture_ids.append(capture_id)
                    state.last_accepted_at = now
                    state.phase = "collecting"
                    state.guide = f"已采集 {len(state.samples)} / {MAX_ENROLL_SAMPLES}，请轻微调整手掌"
            if discard_capture:
                try:
                    WORKBENCH.captures.cleanup(capture_id)
                except Exception:
                    logger.exception("unable to remove cancelled enrollment capture %s", capture_id)
                return
            progress_at = now
            if len(state.samples) == MAX_ENROLL_SAMPLES:
                if state.options.mode == "assisted":
                    with _SESSION_LOCK:
                        state.phase = "reviewing"
                        state.guide = "已采集 5 张，请审阅样本后保存"
                    return
                with _SESSION_LOCK:
                    state.phase = "saving"
                    state.guide = "正在编码并保存掌纹模板"
                try:
                    replacement = _complete_enrollment(state)
                except Exception as exc:
                    logger.exception("self-service enrollment failed")
                    _set_enrollment_failure(state, _npu_error_detail(exc))
                    return
                with _SESSION_LOCK:
                    state.phase = "completed"
                    state.completed_palm_id = str(replacement["palm_id"])
                    state.guide = f"已保存 {replacement['palm_id']} 的 5 个掌纹样本"
                    state.completed_at = time.time()
                return
            time.sleep(AUTO_ENROLL_FRAME_INTERVAL_SECONDS)
    except Exception as exc:
        # A worker failure must become observable to the polling UI rather
        # than leaving the session indefinitely in its previous phase.
        logger.exception("automatic enrollment worker failed for %s", state.session_id)
        _set_enrollment_failure(state, f"自动采集异常：{_npu_error_detail(exc)}")
    finally:
        _stop_auto_capture(state)
        with _EVALUATION_LOCK:
            _BACKGROUND_WORKERS.discard(threading.current_thread())
        with _AUTO_ENROLL_LOCK:
            if _AUTO_ENROLL_SESSION_ID == state.session_id:
                _AUTO_ENROLL_SESSION_ID = None


def _evaluation_response(state: EvaluationState) -> dict[str, Any]:
    result = state.result or {}
    accuracy = result.get("accuracy", result)
    performance = result.get("performance", {})
    metrics = accuracy.get("metrics", {}) if isinstance(accuracy, dict) else {}
    return {
        "id": state.evaluation_id,
        "evaluation_id": state.evaluation_id,
        "status": state.status,
        "progress": float(state.progress),
        "message": state.error or state.message,
        "dataset_id": state.request.dataset_id,
        "model_id": state.request.model_id,
        "backend": state.request.backend,
        "precision": state.request.precision,
        "timeout_seconds": state.request.timeout_seconds,
        "timeout_enforcement": "phase_boundaries",
        "timeout_is_hard_limit": False,
        "timeout_limitation": (
            "当前 NPU 调用不能在进程内安全强制中断；超时只在评测阶段和进度边界检查。"
        ),
        "metrics": _jsonable(metrics),
        "performance": _jsonable(performance),
        "report_url": f"/api/evaluations/{state.evaluation_id}/report" if state.reports else None,
        "reports": state.reports,
        "started_at": state.started_at,
        "finished_at": state.finished_at,
    }


def _candidate_inventory() -> list[dict[str, Any]]:
    """Expose every audited candidate while preserving release selection.

    The full candidate manifest remains visible for audit.  The runtime
    allow-list is reported separately by the endpoint response and by each
    row's ``runtime_selected``/``archived`` fields.
    """

    try:
        candidates = WORKBENCH.registry.candidates()
    except (OSError, ValueError, json.JSONDecodeError, AttributeError):
        candidates = []
    runtime = {spec.id: spec for spec in _runtime_specs()}
    active_ids = set(WORKBENCH.registry.runtime_candidate_ids())
    campaign_status: dict[str, dict[str, Any]] = {}
    campaign_index = REPORT_DIR / "candidates" / "index.json"
    try:
        campaign_payload = json.loads(campaign_index.read_text(encoding="utf-8"))
        campaign_items = campaign_payload.get("items", []) if isinstance(campaign_payload, dict) else []
        if isinstance(campaign_items, list):
            campaign_status = {
                str(item["candidate_id"]): item
                for item in campaign_items
                if isinstance(item, dict) and isinstance(item.get("candidate_id"), str)
            }
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        # The read-only inventory remains available before the first campaign.
        campaign_status = {}

    def diagnostic_status(candidate_id: str) -> dict[str, Any]:
        """Read the latest board trace without conflating it with ACL smoke."""

        system_dir = REPORT_DIR / "system"
        matches = sorted(system_dir.glob(f"{candidate_id}_*.json"), reverse=True)
        for path in matches:
            try:
                value = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError, TypeError, ValueError):
                continue
            if isinstance(value, dict) and value.get("status"):
                delta = value.get("fault_delta", {})
                categories = delta.get("blocking_categories", []) if isinstance(delta, dict) else []
                return {
                    "status": value.get("status"),
                    "blocking_categories": list(categories) if isinstance(categories, list) else [],
                    "report": str(path),
                }
        return {"status": "not_recorded", "blocking_categories": [], "report": None}

    rows: list[dict[str, Any]] = []
    for candidate in candidates:
        raw = dict(candidate.raw)
        raw_weights = raw.get("weights", {})
        weights = dict(raw_weights) if isinstance(raw_weights, dict) else {}
        source_info = raw.get("source", {})
        if not isinstance(source_info, dict):
            source_info = {"url": getattr(candidate, "source", ""), "revision": getattr(candidate, "revision", "")}
        license_info = raw.get("license", {})
        if not isinstance(license_info, dict):
            license_info = {"spdx": getattr(candidate, "license", "NOASSERTION")}
        conversion = raw.get("conversion", {})
        if not isinstance(conversion, dict):
            conversion = {}
        artifacts = weights.get("artifacts", [])
        artifact_hash = next(
            (item.get("sha256") for item in artifacts if isinstance(item, dict) and item.get("sha256")),
            None,
        )
        spec = runtime.get(candidate.id)
        audit_spec = None
        if spec is None:
            try:
                audit_spec = WORKBENCH.registry.offline_candidate_embedding_spec(candidate.id)
            except (KeyError, ValueError):
                audit_spec = None
        # Keep the manifest's declared lifecycle state, but surface a separate
        # board observation when an OM has passed a bounded smoke test.  This
        # must not promote the candidate into the production registry.
        npu_status = conversion.get("board_npu_status", candidate.npu_status)
        export_status = conversion.get("onnx_status", raw.get("export_status", "pending"))
        usable = False
        runtime_reason = raw.get("eligibility_reason")
        if spec is not None and spec.kind == "embedding":
            model_payload = _model_payload(spec)
            npu_status = "ready" if model_payload.get("runnable") else "blocked"
            export_status = "ready" if model_payload.get("status", {}).get("file_ready") else export_status
            usable = bool(model_payload.get("runnable"))
            runtime_reason = model_payload.get("runtime_reason") or runtime_reason
        elif audit_spec is not None:
            om_path = audit_spec.om_path("mixed_fp16")
            if om_path and om_path.is_file():
                conversion.setdefault("om_status", "om_file_present")
            runtime_reason = "任务尚无对应的在线执行适配器，可在专用模型实验中查看"
        else:
            runtime_reason = runtime_reason or "没有对应任务的执行适配器或有效OM"
        campaign = campaign_status.get(candidate.id, {})
        diagnostic = diagnostic_status(candidate.id)
        rows.append({
            "id": candidate.id,
            "candidate_id": candidate.id,
            "display_name": candidate.display_name,
            "family": candidate.family,
            "runtime_selected": candidate.id in active_ids,
            "archived": candidate.id not in active_ids,
            "task_type": _candidate_task_type(candidate),
            "task": candidate.task,
            "modality": candidate.modality,
            "comparison_scope": candidate.comparison_scope,
            "source": source_info.get("url"),
            "revision": source_info.get("revision"),
            "license": license_info.get("spdx", "NOASSERTION"),
            "weight_status": weights.get("availability", "unknown"),
            "weight_sha256": artifact_hash,
            "export_status": export_status,
            "om_status": conversion.get("om_status", npu_status if spec is not None else raw.get("om_status", "not-tested")),
            "board_npu_status": conversion.get("board_npu_status", raw.get("board_npu_status", npu_status)),
            "onnx_sha256": conversion.get("onnx_sha256"),
            "onnx_bytes": conversion.get("onnx_bytes"),
            "conversion": conversion,
            "npu_status": npu_status,
            "metrics_status": raw.get("metrics_status", "pending"),
            "training_domains": raw.get("training_domains", [raw.get("training_domain")] if raw.get("training_domain") else []),
            "runnable": usable,
            "usable_for_recognition": usable,
            "runtime_reason": None if usable else runtime_reason,
            "known_issues": list(raw.get("known_issues") or []),
            "reproducible": bool(candidate.reproducible),
            "reproducibility_reason": candidate.reproducibility_reason,
            "validation_pending": bool(raw.get("validation_pending", False)),
            "evidence": {
                "formal": raw.get("formal_validation") or {},
                "numerical": (raw.get("conversion") or {}).get("numeric_smoke") if isinstance(raw.get("conversion"), dict) else None,
            },
            "metrics": raw.get("metrics", {}),
            "performance": raw.get("performance", {}),
            "na_reasons": raw.get("na_reasons", {}),
            "audit_metadata": raw,
            "campaign_status": campaign.get("status", "not_started"),
            "campaign_reasons": campaign.get("reasons", []),
            "campaign_generated_at": campaign.get("generated_at"),
            "diagnostic_status": diagnostic["status"],
            "diagnostic_blocking_categories": diagnostic["blocking_categories"],
        })
    return rows


def _cached_artifact_sha256(path: Path, *, size: int, mtime_ns: int) -> str:
    key = (str(path.resolve()), int(size), int(mtime_ns))
    with _ARTIFACT_HASH_LOCK:
        cached = _ARTIFACT_HASH_CACHE.get(key)
    if cached is not None:
        return cached
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(4 * 1024 * 1024), b""):
            digest.update(block)
    actual = digest.hexdigest()
    with _ARTIFACT_HASH_LOCK:
        for old_key in [item for item in _ARTIFACT_HASH_CACHE if item[0] == key[0]]:
            _ARTIFACT_HASH_CACHE.pop(old_key, None)
        _ARTIFACT_HASH_CACHE[key] = actual
    return actual


def _inventory_asset_path(value: Any) -> Path | None:
    if not isinstance(value, str) or not value.strip():
        return None
    normalized = value.replace("\\", "/")
    if normalized.startswith("/") or (
        len(normalized) > 2 and normalized[1] == ":"
    ):
        return None
    root = MODEL_ASSET_ROOT.resolve()
    candidates = [root / normalized]
    if not normalized.startswith("models/"):
        candidates.append(root / "models" / normalized)
    safe_candidates: list[Path] = []
    for path in candidates:
        resolved = path.resolve()
        try:
            resolved.relative_to(root)
        except ValueError:
            continue
        safe_candidates.append(resolved)
        if resolved.exists():
            return resolved
    return safe_candidates[0] if safe_candidates else None


def _inventory_artifact_status(
    path_value: Any,
    *,
    expected_bytes: Any,
    expected_sha256: Any,
    kind: str,
    precision: str | None = None,
    tier: str | None = None,
) -> dict[str, Any]:
    expected_size = (
        int(expected_bytes)
        if isinstance(expected_bytes, int)
        and not isinstance(expected_bytes, bool)
        and expected_bytes > 0
        else None
    )
    expected_hash = (
        str(expected_sha256).lower()
        if isinstance(expected_sha256, str)
        and len(expected_sha256) == 64
        and all(character in "0123456789abcdef" for character in expected_sha256.lower())
        else None
    )
    path = _inventory_asset_path(path_value)
    display_path = str(path.relative_to(MODEL_ASSET_ROOT.resolve())) if path is not None else None
    row: dict[str, Any] = {
        "path": display_path,
        "bytes": expected_size,
        "sha256": expected_hash,
        "actual_bytes": None,
        "actual_sha256": None,
        "exists": False,
        "file_present": False,
        "size_match": None if expected_size is None else False,
        "hash_match": None if expected_hash is None else False,
        "kind": kind,
        "precision": precision,
        "tier": tier.upper() if isinstance(tier, str) and tier else None,
        "status": "invalid_path",
        "available": False,
        "reason": "artifact path is missing or unsafe",
    }
    if path is None:
        return row
    try:
        stat = path.stat()
    except OSError as exc:
        row["status"] = "missing"
        row["reason"] = f"artifact is missing: {display_path}: {exc}"
        return row
    row["file_present"] = path.is_file()
    row["exists"] = row["file_present"]
    row["actual_bytes"] = int(stat.st_size)
    if not row["file_present"]:
        row["status"] = "not_regular_file"
        row["reason"] = f"artifact is not a regular file: {display_path}"
        return row
    if expected_size is not None:
        row["size_match"] = int(stat.st_size) == expected_size
        if not row["size_match"]:
            row["status"] = "size_mismatch"
            row["reason"] = (
                f"artifact byte count mismatch: expected {expected_size}, "
                f"got {int(stat.st_size)}"
            )
            return row
    if expected_hash is not None:
        try:
            actual_hash = _cached_artifact_sha256(
                path,
                size=stat.st_size,
                mtime_ns=stat.st_mtime_ns,
            )
        except OSError as exc:
            row["status"] = "unreadable"
            row["reason"] = f"artifact SHA-256 cannot be read: {display_path}: {exc}"
            return row
        row["actual_sha256"] = actual_hash
        row["hash_match"] = actual_hash == expected_hash
        if not row["hash_match"]:
            row["status"] = "hash_mismatch"
            row["reason"] = f"artifact SHA-256 mismatch: {display_path}"
            return row
    row["status"] = "ready" if expected_size is not None and expected_hash else "present_unverified"
    row["available"] = row["status"] == "ready"
    row["reason"] = (
        None
        if row["available"]
        else "byte count or SHA-256 is not declared"
    )
    return row


def _release_runtime_tier() -> str | None:
    """Compatibility label for inventory builders; uses observed board tier."""

    return runtime_tier()


def _inventory_row(
    model_id: str,
    *,
    display_name: str,
    category: str,
) -> dict[str, Any]:
    return {
        "id": model_id,
        "display_name": display_name or model_id,
        "category": category,
        "task_type": "unknown",
        "modality": "unknown",
        "input_contract": None,
        "input_shape": None,
        "output_kind": "unknown",
        "backend": None,
        "precision": None,
        "backend_variants": [],
        "precision_variants": [],
        "available_backends": [],
        "precision_options": [],
        "source": None,
        "revision": None,
        "license": "NOASSERTION",
        "runtime_available": False,
        "validation_pending": False,
        "threshold": None,
        "threshold_source": None,
        "execution_scope": "offline_only",
        "intended_execution_scope": "offline_only",
        "available": False,
        "runnable": False,
        "reasons": [],
        "artifacts": [],
        "input_kind": "unknown",
        "manifest_membership": [],
        "_artifact_available": None,
        "_runtime_runnable": None,
        "_manual_runnable": None,
        "_detector_runnable": None,
        "_candidate_runtime_runnable": None,
        "_tier_scoped": False,
        "_runtime_member": False,
    }


def _append_unique_text(values: list[str], value: Any) -> None:
    if value is None:
        return
    text = str(value).strip()
    if text and text not in values:
        values.append(text)


def _candidate_output_kind(candidate: Any) -> str:
    raw = dict(getattr(candidate, "raw", {}) or {})
    explicit = raw.get("output_kind")
    if isinstance(explicit, str) and explicit.strip():
        return explicit.strip()
    task_type = _candidate_task_type(candidate)
    return {
        "embedding": "embedding",
        "vein_embedding": "embedding",
        "classifier": "logits",
        "vein_classifier": "logits",
        "roi": "transform",
        "detector": "detections",
        "segmentation": "mask",
        "code": "code",
        "sdk": "sdk_result",
    }.get(task_type, "unknown")


def _candidate_input_kind(candidate: Any) -> str:
    raw = dict(getattr(candidate, "raw", {}) or {})
    explicit = raw.get("input_kind")
    if isinstance(explicit, str) and explicit.strip():
        return explicit.strip()
    contract = str(raw.get("input_contract", "")).lower()
    if "two rgb" in contract or "paired" in contract:
        return "rgb_pair"
    if "rgb" in contract:
        return "rgb"
    if "gray" in contract or "uint8 grayscale" in contract:
        return "gray"
    return "unknown"


def _candidate_artifact_rows(
    candidate: Any,
    *,
    release_tier: str | None,
) -> list[dict[str, Any]]:
    raw = dict(getattr(candidate, "raw", {}) or {})
    rows: list[dict[str, Any]] = []
    weights = raw.get("weights", {})
    artifacts = weights.get("artifacts", []) if isinstance(weights, dict) else []
    artifact_items = artifacts if isinstance(artifacts, list) else []
    for artifact in artifact_items:
        if not isinstance(artifact, dict) or not artifact.get("local_path"):
            continue
        filename = str(artifact.get("filename") or artifact["local_path"])
        kind = "checkpoint" if "checkpoint" in filename.lower() or filename.endswith((".pth", ".pt", ".h5", ".mat")) else "weights"
        if filename.lower().endswith(".onnx"):
            kind = "onnx"
        if filename.lower().endswith(".om"):
            kind = "om"
        rows.append(
            _inventory_artifact_status(
                artifact.get("local_path"),
                expected_bytes=artifact.get("bytes"),
                expected_sha256=artifact.get("sha256"),
                kind=kind,
                tier=release_tier if kind == "om" else None,
            )
        )
    conversion = raw.get("conversion", {})
    if isinstance(conversion, dict):
        onnx_path = conversion.get("onnx_path")
        if onnx_path:
            rows.append(
                _inventory_artifact_status(
                    onnx_path,
                    expected_bytes=conversion.get("onnx_bytes"),
                    expected_sha256=conversion.get("onnx_sha256"),
                    kind="onnx",
                )
            )
        om_paths = conversion.get("om_paths", {})
        if isinstance(om_paths, dict):
            for precision, om_path in om_paths.items():
                expected_bytes = conversion.get(f"{precision}_bytes")
                expected_sha = conversion.get(f"{precision}_sha256")
                rows.append(
                    _inventory_artifact_status(
                        om_path,
                        expected_bytes=expected_bytes,
                        expected_sha256=expected_sha,
                        kind="om",
                        precision=str(precision),
                        tier=release_tier,
                    )
                )
    contract_path = raw.get("contract_path")
    if contract_path:
        rows.append(
            _inventory_artifact_status(
                contract_path,
                expected_bytes=None,
                expected_sha256=None,
                kind="contract",
            )
        )
    return rows


def _merge_artifact_rows(
    destination: list[dict[str, Any]],
    additions: list[dict[str, Any]],
) -> None:
    by_key = {
        (row.get("path"), row.get("kind"), row.get("precision")): row
        for row in destination
    }
    for artifact in additions:
        key = (
            artifact.get("path"),
            artifact.get("kind"),
            artifact.get("precision"),
        )
        existing = by_key.get(key)
        if existing is None:
            copied = dict(artifact)
            destination.append(copied)
            by_key[key] = copied
            continue
        if artifact.get("hash_match") is True and existing.get("hash_match") is not True:
            existing.update(artifact)
        else:
            for field, value in artifact.items():
                if existing.get(field) in (None, "", [], {}) and value not in (None, "", [], {}):
                    existing[field] = value


def _inventory_tier_reasons(row: Mapping[str, Any], observed_tier: str | None) -> list[str]:
    if not row.get("_tier_scoped"):
        return []
    tiers = sorted(
        {
            str(artifact.get("tier")).upper()
            for artifact in row.get("artifacts", [])
            if artifact.get("kind") == "om" and artifact.get("tier")
        }
    )
    if not tiers:
        return []
    if not observed_tier:
        return ["无法确认当前板卡算力档，不能把该制品标记为可运行"]
    if observed_tier not in tiers:
        return [
            f"制品算力档 {', '.join(tiers)} 与当前板卡 {observed_tier} 不匹配"
        ]
    return []


def _build_model_inventory() -> dict[str, Any]:
    """Build the deduplicated inventory across every model metadata source."""

    rows_by_id: dict[str, dict[str, Any]] = {}
    memberships: dict[str, list[str]] = {}

    def ensure(model_id: str, display_name: str, category: str) -> dict[str, Any]:
        row = rows_by_id.get(model_id)
        if row is None:
            row = _inventory_row(
                model_id,
                display_name=display_name,
                category=category,
            )
            rows_by_id[model_id] = row
        return row

    def add_membership(row: dict[str, Any], membership: str) -> None:
        if membership not in row["manifest_membership"]:
            row["manifest_membership"].append(membership)
        memberships.setdefault(membership, [])
        if row["id"] not in memberships[membership]:
            memberships[membership].append(row["id"])

    selectable_specs = _runtime_specs()
    runtime_tier = _release_runtime_tier()
    runtime_candidate_ids = set(WORKBENCH.registry.runtime_candidate_ids())

    for spec in selectable_specs:
        payload = _model_payload(spec)
        candidate_model = bool(spec.raw.get("candidate_id"))
        row = ensure(
            spec.id,
            spec.display_name,
            "candidate_runtime" if candidate_model else "runtime",
        )
        add_membership(
            row,
            "candidate_runtime_models" if candidate_model else "runtime_models",
        )
        threshold_payload = (
            payload.get("threshold")
            if isinstance(payload.get("threshold"), Mapping)
            else {}
        )
        row.update(
            {
                "display_name": spec.display_name,
                "task_type": "embedding",
                "modality": "palmprint",
                "threshold": threshold_payload.get("value"),
                "threshold_source": threshold_payload.get("source"),
                "input_contract": (
                    f"{spec.input_range}; shape {list(spec.input_shape)}"
                ),
                "input_shape": list(spec.input_shape),
                "output_kind": "embedding",
                "backend": "npu" if payload.get("available_backends") else None,
                "precision": SUPPORTED_PRECISION,
                "backend_variants": list(payload.get("available_backends", [])),
                "precision_variants": list(payload.get("precision_options", [])),
                "source": spec.source,
                "revision": spec.revision,
                "license": spec.license,
                "runtime_available": bool(payload.get("runnable")),
                "validation_pending": bool(payload.get("validation_pending", False)),
                "input_kind": "gray" if spec.input_shape[1:2] == (1,) else "rgb",
                "intended_execution_scope": "model",
                "_runtime_runnable": bool(payload.get("runnable", False)),
                "_artifact_available": bool(
                    payload.get("asset_status", {}).get("ok", False)
                ),
                "_tier_scoped": True,
                "_runtime_member": True,
            }
        )
        for reason in payload.get("asset_status", {}).get("reasons", []):
            _append_unique_text(row["reasons"], reason)
        for asset_kind, asset in payload.get("asset_status", {}).get("assets", {}).items():
            if not isinstance(asset, dict):
                continue
            row["artifacts"].append(
                {
                    "path": asset.get("path"),
                    "bytes": asset.get("expected_bytes"),
                    "sha256": asset.get("expected_sha256"),
                    "actual_bytes": asset.get("actual_bytes"),
                    "actual_sha256": asset.get("actual_sha256"),
                    "exists": bool(asset.get("exists", False)),
                    "file_present": bool(asset.get("exists", False)),
                    "size_match": bool(asset.get("bytes_match", False)),
                    "hash_match": asset.get("sha256_match"),
                    "kind": "onnx" if asset_kind == "reference_onnx" else "om",
                    "precision": (
                        SUPPORTED_PRECISION
                        if asset_kind == "mixed_fp16_om"
                        else None
                    ),
                    "tier": None,
                    "status": asset.get("status"),
                    "available": asset.get("status") == "ready",
                    "reason": (
                        None
                        if asset.get("status") in {"ready", "optional_missing"}
                        else f"{asset_kind} asset is not ready"
                    ),
                }
            )
        om_assets = [
            artifact
            for artifact in row["artifacts"]
            if artifact.get("kind") == "om"
        ]
        row["_artifact_available"] = bool(om_assets) and all(
            artifact.get("status") == "ready" for artifact in om_assets
        )

    candidate_rows = _candidate_inventory()
    candidates = {candidate.id: candidate for candidate in WORKBENCH.registry.candidates()}
    for candidate_row in candidate_rows:
        candidate = candidates.get(str(candidate_row["id"]))
        if candidate is None:
            continue
        row = ensure(candidate.id, candidate.display_name, "candidate")
        add_membership(row, "candidate_manifest")
        raw = dict(candidate.raw)
        if not row.get("source"):
            row["source"] = candidate_row.get("source") or candidate.source
        if not row.get("revision"):
            row["revision"] = candidate_row.get("revision") or candidate.revision
        if row.get("license") in (None, "", "NOASSERTION"):
            row["license"] = candidate.license
        row.update(
            {
                "display_name": candidate.display_name,
                "task_type": _candidate_task_type(candidate),
                "modality": candidate.modality,
                "input_contract": raw.get("input_contract"),
                "input_shape": (
                    list(candidate.input_shape)
                    if candidate.input_shape is not None
                    else None
                ),
                "output_kind": _candidate_output_kind(candidate),
                "backend_variants": list(candidate.available_backends),
                "precision_variants": (
                    [SUPPORTED_PRECISION]
                    if "npu" in candidate.available_backends
                    else ["origin"] if "cpu" in candidate.available_backends else []
                ),
                "backend": (
                    "npu"
                    if "npu" in candidate.available_backends
                    else "cpu" if "cpu" in candidate.available_backends else None
                ),
                "precision": (
                    SUPPORTED_PRECISION
                    if "npu" in candidate.available_backends
                    else "origin" if "cpu" in candidate.available_backends else None
                ),
                "validation_pending": bool(
                    candidate_row.get("validation_pending", False)
                ),
                "input_kind": _candidate_input_kind(candidate),
            }
        )
        if candidate.id in runtime_candidate_ids:
            row["intended_execution_scope"] = "model"
            row["_runtime_runnable"] = bool(candidate_row.get("runnable", False))
        elif row["intended_execution_scope"] == "offline_only":
            _append_unique_text(
                row["reasons"],
                "仅用于离线审查，未开放 HTTP 执行",
            )
        _merge_artifact_rows(
            row["artifacts"],
            _candidate_artifact_rows(candidate, release_tier=runtime_tier),
        )

    for detector in _detector_catalog_payload():
        row = ensure(
            str(detector["id"]),
            str(detector.get("display_name") or detector["id"]),
            "detector",
        )
        add_membership(row, "detector_manifest")
        artifact = dict(detector.get("artifact_status", {}))
        if artifact and not artifact.get("tier"):
            artifact["tier"] = runtime_tier
        row.update(
            {
                "display_name": str(
                    detector.get("display_name") or detector["id"]
                ),
                "task_type": "detector",
                "modality": "palmprint",
                "input_contract": (
                    f"{detector.get('catalog_status')}; "
                    f"{detector.get('geometry')}; family {detector.get('family')}"
                ),
                "input_shape": detector.get("input_shape"),
                "output_kind": "detections",
                "backend": "npu",
                "precision": SUPPORTED_PRECISION,
                "backend_variants": ["npu"],
                "precision_variants": [SUPPORTED_PRECISION],
                "input_kind": "rgb",
                "validation_pending": (
                    detector.get("catalog_status") == "untested"
                ),
                "intended_execution_scope": "model",
                "_detector_runnable": bool(detector.get("available", False)),
                "_artifact_available": bool(detector.get("available", False)),
                "_tier_scoped": True,
            }
        )
        if artifact:
            _merge_artifact_rows(row["artifacts"], [artifact])
        _append_unique_text(row["reasons"], detector.get("reason"))

    candidate_audit_by_id = candidates
    for spec in candidate_specs():
        candidate_id = str(spec["id"])
        row = ensure(
            candidate_id,
            str(spec.get("display_name") or candidate_id),
            "candidate_runtime",
        )
        add_membership(row, "candidate_runtime_manifest")
        matching = candidate_audit_by_id.get(candidate_id)
        if matching is None:
            prefix = candidate_id.split("_", 1)[0] + "_"
            matching = next(
                (
                    candidate
                    for candidate in candidate_audit_by_id.values()
                    if candidate.id.startswith(prefix)
                ),
                None,
            )
        artifact = candidate_asset_status(spec)
        artifact["tier"] = artifact.get("tier") or runtime_tier
        artifact["precision"] = artifact.get("precision") or str(
            spec.get("precision") or SUPPORTED_PRECISION
        )
        row.update(
            {
                "display_name": str(
                    spec.get("display_name") or row["display_name"]
                ),
                "task_type": str(spec.get("task_type") or "unknown"),
                "modality": str(spec.get("modality") or "unknown"),
                "threshold": spec.get("threshold"),
                "threshold_source": spec.get("threshold_source"),
                "input_contract": (
                    f"{spec.get('input_kind')} {spec.get('input_shape')}"
                ),
                "input_shape": spec.get("input_shape"),
                "output_kind": str(spec.get("output_kind") or "unknown"),
                "backend": "npu",
                "precision": str(
                    spec.get("precision") or SUPPORTED_PRECISION
                ),
                "backend_variants": ["npu"],
                "precision_variants": [
                    str(spec.get("precision") or SUPPORTED_PRECISION)
                ],
                "source": (
                    row.get("source")
                    or (matching.source if matching is not None else None)
                ),
                "revision": (
                    row.get("revision")
                    or (matching.revision if matching is not None else None)
                ),
                "license": (
                    matching.license
                    if matching is not None
                    else row.get("license", "NOASSERTION")
                ),
                "validation_pending": bool(
                    spec.get("validation_pending", True)
                ),
                "input_kind": str(spec.get("input_kind") or "unknown"),
                "intended_execution_scope": "model",
                "_candidate_runtime_runnable": True,
                "_artifact_available": bool(artifact.get("available", False)),
                "_tier_scoped": True,
                "_runtime_member": True,
            }
        )
        _merge_artifact_rows(row["artifacts"], [artifact])
        _append_unique_text(row["reasons"], artifact.get("reason"))

    try:
        board = WORKBENCH.registry.board_environment()
        observed_tier = board.compute_tier
        board_payload = {
            "observed": bool(board.observed),
            "npu_model": board.npu_model,
            "compute_tier": board.compute_tier,
            "evidence": board.evidence,
        }
    except Exception as exc:
        observed_tier = None
        board_payload = {
            "observed": False,
            "npu_model": None,
            "compute_tier": None,
            "evidence": f"{type(exc).__name__}: {exc}",
        }

    priority = {
        "runtime": 4,
        "detector": 3,
        "candidate_runtime": 2,
        "candidate": 1,
    }
    result_rows: list[dict[str, Any]] = []
    for row in rows_by_id.values():
        category = max(
            row["manifest_membership"],
            key=lambda membership: {
                "runtime_models": priority["runtime"],
                "candidate_runtime_models": priority["runtime"],
                "detector_manifest": priority["detector"],
                "candidate_runtime_manifest": priority["candidate_runtime"],
                "candidate_manifest": priority["candidate"],
            }.get(membership, 0),
        )
        row["category"] = {
            "runtime_models": "runtime",
            "candidate_runtime_models": "runtime",
            "detector_manifest": "detector",
            "candidate_runtime_manifest": "candidate_runtime",
            "candidate_manifest": "candidate",
        }[category]
        row["manifest_membership"] = [
            membership
            for membership in (
                "runtime_models",
                "candidate_runtime_models",
                "detector_manifest",
                "candidate_manifest",
                "candidate_runtime_manifest",
            )
            if membership in row["manifest_membership"]
        ]
        row["available"] = bool(row.get("_artifact_available", False))
        tier_reasons = _inventory_tier_reasons(row, observed_tier)
        for reason in tier_reasons:
            _append_unique_text(row["reasons"], reason)
        if row["category"] == "runtime":
            runnable = bool(row.get("_runtime_runnable", False))
        elif row["category"] == "detector":
            runnable = bool(row.get("_detector_runnable", False)) and not tier_reasons
        elif row["category"] == "candidate_runtime":
            runnable = (
                bool(row.get("_candidate_runtime_runnable", False))
                and row["available"]
                and not tier_reasons
            )
        else:
            runnable = False
        row["runnable"] = runnable
        if not row["available"] and row.get("intended_execution_scope") == "model":
            _append_unique_text(row["reasons"], "未发现完整的可执行文件校验记录")
        row["execution_scope"] = (
            "model"
            if row.get("_runtime_member")
            else "offline_only"
            if row["backend_variants"] or row["artifacts"]
            else "unavailable"
        )
        row["test_execution_enabled"] = bool(
            row.get("_runtime_member") and runnable
        )
        row["available_backends"] = list(row["backend_variants"])
        row["precision_options"] = list(row["precision_variants"])
        row["artifact_status"] = row["artifacts"]
        for internal in [key for key in row if key.startswith("_")]:
            row.pop(internal, None)
        result_rows.append(row)
    result_rows.sort(key=lambda row: (row["category"], row["id"]))

    category_counts: dict[str, int] = {
        "runtime": 0,
        "detector": 0,
        "candidate": 0,
        "candidate_runtime": 0,
    }
    membership_counts: dict[str, int] = {
        "runtime_models": 0,
        "candidate_runtime_models": 0,
        "detector_manifest": 0,
        "candidate_manifest": 0,
        "candidate_runtime_manifest": 0,
    }
    scope_counts: dict[str, int] = {
        "model": 0,
        "offline_only": 0,
        "unavailable": 0,
    }
    task_type_counts: dict[str, int] = {}
    for row in result_rows:
        category_counts[row["category"]] = category_counts.get(row["category"], 0) + 1
        scope_counts[row["execution_scope"]] = (
            scope_counts.get(row["execution_scope"], 0) + 1
        )
        task_type_counts[row["task_type"]] = (
            task_type_counts.get(row["task_type"], 0) + 1
        )
    for membership, ids in memberships.items():
        membership_counts[membership] = len(ids)
    return {
        "workbench_mode": WORKBENCH_MODE,
        "test_execution_enabled": True,
        "test_endpoint": "/api/test/candidate-runs",
        "counts": {
            "total": len(result_rows),
            "categories": category_counts,
            "manifest_membership": membership_counts,
            "execution_scope": scope_counts,
            "task_types": task_type_counts,
            "available": sum(row["available"] for row in result_rows),
            "runnable": sum(row["runnable"] for row in result_rows),
        },
        "board_environment": board_payload,
        "items": result_rows,
    }


def _candidate_runtime_inventory() -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    runtime_tier = _release_runtime_tier()
    for spec in candidate_specs():
        artifact = candidate_asset_status(spec)
        row = {
            "id": spec["id"],
            "display_name": spec["display_name"],
            "task_type": spec["task_type"],
            "modality": spec["modality"],
            "input_kind": spec["input_kind"],
            "input_shape": spec["input_shape"],
            "output_kind": spec["output_kind"],
            "om_path": artifact.get("path") or spec["om_path"],
            "bytes": artifact.get("bytes") or spec["bytes"],
            "sha256": artifact.get("sha256") or spec["sha256"],
            "runtime_available": False,
            "validation_pending": bool(
                spec.get("validation_pending", True)
            ),
            "tier": artifact.get("tier") or runtime_tier,
            "runnable": False,
            "available": False,
            "reason": None,
        }
        row["artifact_status"] = artifact
        row["file_present"] = artifact["file_present"]
        row["size_match"] = artifact["size_match"]
        row["hash_match"] = artifact["hash_match"]
        row["available"] = bool(artifact["available"])
        row["reason"] = artifact.get("reason")
        row["runnable"] = bool(row["available"])
        row["runtime_available"] = row["runnable"]
        rows.append(row)
    return rows


def _selectable_model_specs() -> list[Any]:
    """Return task-adapted, technically runnable embedding models."""

    result: list[Any] = []
    for spec in _runtime_specs():
        if spec.kind != "embedding":
            continue
        payload = _model_payload(spec)
        if payload.get("runnable", False):
            result.append(spec)
    return result


def _comparison_response(state: ComparisonState) -> dict[str, Any]:
    return {
        "id": state.comparison_id,
        "comparison_id": state.comparison_id,
        "status": state.status,
        "progress": float(state.progress),
        "message": state.error or state.message,
        "dataset_id": state.request.dataset_id,
        "rows": _jsonable(state.rows),
        "report_url": f"/api/comparisons/{state.comparison_id}/report" if state.report_path else None,
        "started_at": state.started_at,
        "finished_at": state.finished_at,
    }


def _na_row(candidate: dict[str, Any], status: str, reason: str) -> dict[str, Any]:
    return {
        "candidate_id": candidate.get("id"),
        "display_name": candidate.get("display_name", candidate.get("id")),
        "task_type": candidate.get("task_type", "audit"),
        "modality": candidate.get("modality"),
        "status": status,
        "npu_status": candidate.get("npu_status"),
        "license": candidate.get("license"),
        "weight_status": candidate.get("weight_status"),
        "export_status": candidate.get("export_status"),
        "om_status": candidate.get("om_status"),
        "board_npu_status": candidate.get("board_npu_status", candidate.get("npu_status")),
        "source": candidate.get("source"),
        "metrics": {"eer": "N/A", "auc": "N/A", "rank1": "N/A"},
        "performance": {"pipeline_p50_ms": "N/A"},
        "na_reasons": {"identity_metrics": reason},
        "error": reason if status == "failed" else None,
    }


def _run_comparison(state: ComparisonState) -> None:
    """Evaluate selected embedding models with one visible teaching protocol."""

    with _EVALUATION_LOCK:
        state.status = "running"
        state.started_at = time.time()
        state.message = "准备模型比较"
    deadline = time.monotonic() + state.request.timeout_seconds

    def check_deadline() -> None:
        if state.cancel_event.is_set():
            raise _JobCancelled("模型比较已取消")
        if time.monotonic() > deadline:
            raise _JobTimeout(
                f"模型比较在阶段边界超过 timeout_seconds={state.request.timeout_seconds}；"
                "不能安全中断正在执行的NPU调用"
            )

    def progress(value: float, message: str = "") -> None:
        check_deadline()
        with _EVALUATION_LOCK:
            state.progress = max(0.0, min(0.95, float(value) * 0.95))
            if message:
                state.message = message

    try:
        rows: list[dict[str, Any]] = []
        total = len(state.request.candidate_ids)
        for index, model_id in enumerate(state.request.candidate_ids):
            if state.cancel_event.is_set():
                raise _JobCancelled("模型比较已取消")
            spec = WORKBENCH.registry.get_runtime(model_id)
            payload = _model_payload(spec)
            if not payload.get("runnable", False):
                rows.append(
                    {
                        "model_id": model_id,
                        "status": "blocked",
                        "reason": payload.get("runtime_reason"),
                    }
                )
                continue
            with _EVALUATION_LOCK:
                state.message = f"比较 {model_id} ({index + 1}/{total})"
                state.progress = index / max(total, 1)
            check_deadline()
            metrics, _plot, report_markdown = service_layer.run_dataset_evaluation(
                state.request.dataset_id,
                state.request.spectrum,
                model_id,
                "npu",
                state.request.precision,
                state.request.max_identities,
                progress=lambda value, desc="": progress(
                    (index + max(0.0, float(value))) / max(total, 1),
                    desc or f"比较 {model_id}",
                ),
                warmup=5,
                loops=20,
                repeats=1,
            )
            check_deadline()
            values = {
                str(row["指标"]): row["值"]
                for row in metrics.to_dict(orient="records")
            }
            rows.append(
                {
                    "model_id": model_id,
                    "display_name": spec.display_name,
                    "status": "completed",
                    "metrics": values,
                    "report": report_markdown,
                }
            )
        report_dir = REPORT_DIR / "runs"
        report_dir.mkdir(parents=True, exist_ok=True)
        report_path = report_dir / f"model_comparison_{state.comparison_id}.json"
        report_path.write_text(
            json.dumps(
                {
                    "dataset_id": state.request.dataset_id,
                    "spectrum": state.request.spectrum,
                    "precision": state.request.precision,
                    "max_identities": state.request.max_identities,
                    "rows": rows,
                },
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        with _EVALUATION_LOCK:
            state.rows = rows
            state.report_path = str(report_path)
            state.progress = 1.0
            state.status = "completed"
            state.message = "模型比较完成"
            state.finished_at = time.time()
    except _JobCancelled:
        with _EVALUATION_LOCK:
            state.status = "cancelled"
            state.message = "模型比较已取消"
            state.finished_at = time.time()
    except _JobTimeout as exc:
        with _EVALUATION_LOCK:
            state.status = "timed_out"
            state.error = str(exc)
            state.message = "模型比较超时，未生成报告"
            state.finished_at = time.time()
    except Exception as exc:
        with _EVALUATION_LOCK:
            state.status = "failed"
            state.error = str(exc)
            state.message = "模型比较失败"
            state.finished_at = time.time()


def _run_evaluation(state: EvaluationState) -> None:
    with _EVALUATION_LOCK:
        state.status = "running"
        state.started_at = time.time()
        state.message = "准备评测"

    deadline = time.monotonic() + state.request.timeout_seconds

    def check_cancelled() -> None:
        if state.cancel_event.is_set():
            raise _JobCancelled("评测已取消")

    def check_deadline() -> None:
        check_cancelled()
        if time.monotonic() > deadline:
            raise _JobTimeout(
                f"评测在阶段边界检测到超过 timeout_seconds="
                f"{state.request.timeout_seconds}；当前进程不能安全中断正在执行的 "
                "NPU 调用，因此这不是硬性时限，且未生成报告"
            )

    def progress(value: float, message: str) -> None:
        check_deadline()
        with _EVALUATION_LOCK:
            state.progress = max(0.0, min(0.9, float(value) * 0.9))
            state.message = str(message)

    try:
        request = state.request
        # Keep the production import boundary explicit.  The service facade
        # revalidates NPU admission before constructing an OM runner.
        from ..services.evaluation import (
            evaluate_dataset,
            performance_benchmark,
            write_report,
        )
        # Keep the asynchronous worker subject to the same production
        # boundary as the HTTP enqueue route.  This prevents a mutated or
        # programmatically-created state from silently running CPU inference.
        _validate_options(
            RecognitionOptions(**_model_dict(request)),
            require_detector=False,
            require_palm_gate=False,
        )
        spectrum = request.spectrum.upper()
        # The touch UI uses descriptive range labels.  The validated PolyU
        # parser currently has one concrete spectrum per run; map those labels
        # to its default B channel while preserving the original request in
        # the job metadata.
        if spectrum not in {"B", "G", "I", "R"}:
            spectrum = "B"
        with _workbench_job_lock():
            check_deadline()
            accuracy = evaluate_dataset(
                request.model_id,
                request.backend,
                request.precision,
                request.dataset_id,
                spectrum,
                request.threads,
                request.max_identities or None,
                progress=progress,
            )
            check_deadline()
            sample_path = records(request.dataset_id, spectrum)[0].path
            # The HTTP workbench must remain interactive while a user waits
            # for a report.  Full 5x500-loop performance runs belong to the
            # offline benchmark command; the UI records a bounded smoke
            # measurement and labels it as such in the report payload.
            performance = performance_benchmark(
                request.model_id,
                request.backend,
                request.precision,
                sample_path,
                threads=request.threads,
                warmup=5,
                loops=20,
                repeats=1,
            )
            check_deadline()
            performance["measurement_mode"] = "ui_smoke_5_20_1"
        combined = {"accuracy": accuracy, "performance": performance}
        check_deadline()
        paths = write_report(combined, f"api_{state.evaluation_id}")
        with _EVALUATION_LOCK:
            state.result = combined
            state.reports = paths
            state.status = "completed"
            state.progress = 1.0
            state.message = "评测完成"
    except (_ServiceStopping, _JobCancelled) as exc:
        with _EVALUATION_LOCK:
            state.status = "cancelled"
            state.error = str(exc)
            state.message = "评测已取消"
            state.finished_at = time.time()
    except _JobTimeout as exc:
        with _EVALUATION_LOCK:
            state.status = "timed_out"
            state.error = str(exc)
            state.message = "评测超时，未生成报告"
            state.finished_at = time.time()
    except Exception as exc:  # background failures are reported through GET
        with _EVALUATION_LOCK:
            state.status = "failed"
            state.error = str(exc)
            state.message = "评测失败"
            state.finished_at = time.time()
    else:
        with _EVALUATION_LOCK:
            state.finished_at = time.time()


def _begin_shutdown_for_unfinished_enrollments() -> list[EnrollmentState]:
    """Cancel only unfinished sessions; completed captures remain committed."""

    with _SESSION_LOCK:
        sessions = [
            session
            for session in _SESSIONS.values()
            if session.phase != "completed"
        ]
        for session in sessions:
            session.phase = "cancelled"
            session.guide = "服务关闭，注册会话已取消"
    return sessions


def _cleanup_shutdown_enrollment_captures(
    sessions: list[EnrollmentState],
) -> dict[str, Any]:
    failures: list[str] = []
    cleaned = 0
    for session in sessions:
        if _cleanup_enrollment_captures(session):
            cleaned += 1
        else:
            failures.append(session.session_id)
    return {
        "ok": not failures,
        "cleaned_sessions": cleaned,
        "failed_session_ids": failures,
    }


@asynccontextmanager
async def _workbench_lifespan(_: FastAPI):
    """Close cached ACL resources before Uvicorn tears down the process.

    A benchmark or recognition adapter owns an ACL context, model descriptor,
    datasets and device buffers.  Uvicorn shutdown must wait for the shared
    execution lock and release those objects before any process-level runtime
    reset/finalize is attempted by :meth:`Workbench.close`.
    """

    global _LAST_SERVICE_SHUTDOWN, _LAST_STARTUP_CLEANUP, _SERVICE_STOPPING
    with _WORKER_GATE:
        with _EVALUATION_LOCK:
            _SERVICE_STOPPING = False
    try:
        _LAST_STARTUP_CLEANUP = await run_in_threadpool(
            _retry_pending_capture_purges
        )
        if not _LAST_STARTUP_CLEANUP.get("ok"):
            logger.error(
                "startup capture purge retry incomplete: %s",
                _LAST_STARTUP_CLEANUP,
            )
    except Exception as exc:
        _LAST_STARTUP_CLEANUP = {
            "ok": False,
            "error": f"{type(exc).__name__}: {exc}",
        }
        logger.exception("startup capture purge retry failed")
    try:
        yield
    finally:
        started = time.time()
        # A completed enrollment owns its captures as part of the committed
        # template.  Only unfinished sessions are cancelled and purged.
        enrollment_sessions = _begin_shutdown_for_unfinished_enrollments()
        for session in enrollment_sessions:
            await run_in_threadpool(_stop_auto_capture, session)
        with _WORKER_GATE:
            with _EVALUATION_LOCK:
                _SERVICE_STOPPING = True
                for state in list(_EVALUATIONS.values()) + list(_COMPARISONS.values()):
                    if state.status == "queued":
                        state.status = "cancelled"
                        state.message = "服务关闭，任务未启动"
                        state.finished_at = time.time()
                workers = list(_BACKGROUND_WORKERS)
        # Do not close ACL while a worker can still enter Workbench.  A
        # bounded wait avoids hanging an ASGI shutdown forever; on timeout we
        # deliberately leave the runtime untouched and expose the blocker.
        deadline = time.monotonic() + 60.0
        for worker in workers:
            remaining = max(0.0, deadline - time.monotonic())
            worker.join(timeout=remaining)
        alive = [worker.name for worker in workers if worker.is_alive()]
        if alive:
            shutdown_record = {
                "timestamp": started,
                "ok": False,
                "status": "background_workers_still_running",
                "workers": alive,
                "runtime": acl_runtime_status(),
            }
            with _LIFECYCLE_LOCK:
                _LAST_SERVICE_SHUTDOWN = shutdown_record
            return
        enrollment_cleanup = await run_in_threadpool(
            _cleanup_shutdown_enrollment_captures,
            enrollment_sessions,
        )
        capture_purge_retry = await run_in_threadpool(
            _retry_pending_capture_purges
        )
        candidate_cleanup = await run_in_threadpool(
            cleanup_candidate_runners
        )
        try:
            diagnostics = await run_in_threadpool(WORKBENCH.close)
            runtime_ok = bool(diagnostics.get("ok", False))
            shutdown_record = {
                "timestamp": started,
                "ok": (
                    runtime_ok
                    and enrollment_cleanup["ok"]
                    and capture_purge_retry["ok"]
                    and candidate_cleanup["ok"]
                ),
                "diagnostics": diagnostics,
                "enrollment_capture_cleanup": enrollment_cleanup,
                "capture_purge_retry": capture_purge_retry,
                "candidate_runner_cleanup": candidate_cleanup,
            }
        except BaseException as exc:
            # Do not turn a service shutdown into a second uncaught
            # exception. The structured failure remains observable from
            # process logs and the next health response while alive.
            shutdown_record = {
                "timestamp": started,
                "ok": False,
                "error": f"{type(exc).__name__}: {exc}",
                "runtime": acl_runtime_status(),
                "enrollment_capture_cleanup": enrollment_cleanup,
                "capture_purge_retry": capture_purge_retry,
                "candidate_runner_cleanup": candidate_cleanup,
            }
        with _LIFECYCLE_LOCK:
            _LAST_SERVICE_SHUTDOWN = shutdown_record


def create_app(*, static_dir: Path | None = None) -> FastAPI:
    """Create the HTTP application; ``static_dir`` is injectable for tests."""

    static_root = Path(static_dir or STATIC_DIR).resolve()
    service = FastAPI(
        title="Palmprint Recognition Workbench",
        version=APP_VERSION,
        lifespan=_workbench_lifespan,
    )

    @service.get("/api/health")
    async def health() -> dict[str, Any]:
        transport_ready = True
        bundle_ok = (static_root / "index.html").is_file()
        npu_runtime = _npu_runtime_health()
        runtime_importable = npu_runtime["status"] == "importable"
        model_payloads = [_model_payload(spec) for spec in _runtime_specs()]
        runnable_model_ids = [
            item["id"]
            for item in model_payloads
            if item.get("usable_for_recognition") is True
        ]
        model_ready = bool(runnable_model_ids)
        template_store = WORKBENCH.store.readiness()
        runtime_snapshot = acl_runtime_status()
        inference_smoke = {
            "status": "not_run",
            "passed": None,
            "detail": "健康检查不会初始化 NPU；请通过板端合成 ROI 烟雾测试验证推理",
        }
        template_store_ready = bool(template_store.get("ready"))
        with _CAPTURE_PURGE_LOCK:
            pending_capture_purges = len(_PENDING_CAPTURE_PURGES)
        healthy = (
            transport_ready
            and bundle_ok
            and runtime_importable
            and model_ready
            and template_store_ready
        )
        return {
            "status": "ok" if healthy else "warning",
            "message": (
                "Palmprint API ready"
                if healthy
                else npu_runtime["detail"] if npu_runtime["status"] != "importable"
                else "Template storage requires an external key or migration"
                if not template_store_ready
                else "Model registry or frontend bundle unavailable"
            ),
            "app_version": APP_VERSION,
            "release_id": RELEASE_ID,
            "workbench_mode": WORKBENCH_MODE,
            "transport_ready": transport_ready,
            "runtime_importable": runtime_importable,
            "model_ready": model_ready,
            "template_store_ready": bool(template_store.get("ready")),
            "template_store": template_store,
            "inference_smoke": inference_smoke,
            "runnable_model_ids": runnable_model_ids,
            "readiness": {
                "transport": transport_ready,
                "frontend_bundle": bundle_ok,
                "runtime_importable": runtime_importable,
                "model_assets": model_ready,
                "template_store": bool(template_store.get("ready")),
            },
            "frontend_bundle": bundle_ok,
            "detector_debug_capture": DETECTOR_DEBUG_ARCHIVE.status(),
            "npu_runtime": npu_runtime,
            "model_assets": {
                item["id"]: item.get("asset_status", {}) for item in model_payloads
            },
            "acl_lifecycle": {
                "runtime": runtime_snapshot,
                "last_service_shutdown": _LAST_SERVICE_SHUTDOWN,
                "last_startup_cleanup": _LAST_STARTUP_CLEANUP,
                "last_worker_start_failure": _LAST_WORKER_START_FAILURE,
                "pending_capture_purges": pending_capture_purges,
            },
        }

    @service.get("/api/bootstrap")
    async def bootstrap() -> dict[str, Any]:
        models = [_model_payload(spec) for spec in _selectable_model_specs()]
        default_model = models[0] if models else None
        default_threshold_info = (
            default_model.get("threshold")
            if isinstance(default_model, dict)
            and isinstance(default_model.get("threshold"), dict)
            else {
                "value": DEFAULT_THRESHOLD,
                "source": DEFAULT_THRESHOLD_SOURCE,
                "calibrated": False,
            }
        )
        default_threshold = float(default_threshold_info["value"])
        try:
            default_gate_spec = candidate_spec(PALM_REJECT_GATE_ID)
            default_palm_gate_threshold = float(default_gate_spec["threshold"])
            default_palm_gate_threshold_source = str(
                default_gate_spec.get("threshold_source") or "model_manifest"
            )
        except (KeyError, TypeError, ValueError):
            default_palm_gate_threshold = 0.5
            default_palm_gate_threshold_source = "teaching_default_uncalibrated"
        return {
            "app_version": APP_VERSION,
            "release_id": RELEASE_ID,
            "workbench_mode": WORKBENCH_MODE,
            "models": models,
            "detectors": _detector_catalog_payload(),
            "validation_pending_model_ids": [
                item["id"] for item in models if item.get("validation_pending")
            ],
            "datasets": [_dataset_payload(item) for item in load_dataset_manifest()["datasets"]],
            "defaults": {
                "model_id": default_model["id"] if default_model is not None else "",
                "detector_id": service_layer.resolve_detector_id(None),
                "palm_gate_id": PALM_REJECT_GATE_ID,
                "backend": "npu",
                "precision": SUPPORTED_PRECISION,
                "threshold": default_threshold,
                "threshold_source": default_threshold_info.get("source"),
                "threshold_calibrated": bool(default_threshold_info.get("calibrated", False)),
                "use_palm_gate": PALM_GATE_DEFAULT_ENABLED,
                "palm_gate_threshold": default_palm_gate_threshold,
                "palm_gate_threshold_source": default_palm_gate_threshold_source,
                "camera_resolution": f"{CAMERA_DEFAULT_WIDTH}x{CAMERA_DEFAULT_HEIGHT}",
            },
        }

    @service.get("/api/model-inventory")
    async def model_inventory() -> dict[str, Any]:
        return _build_model_inventory()

    @service.get("/api/candidates")
    async def candidates() -> dict[str, Any]:
        items = _candidate_inventory()
        active_ids = set(WORKBENCH.registry.runtime_candidate_ids())
        archived_items = [
            item for item in items if item["id"] not in active_ids
        ]
        archived_ids = sorted(item["id"] for item in archived_items)
        return {
            "items": items,
            "candidate_count": len(items),
            "active_candidate_ids": sorted(active_ids),
            "archived_candidate_ids": archived_ids,
            "archived_count": len(archived_ids),
            "archived": {
                "count": len(archived_items),
                "candidate_ids": archived_ids,
                "items": archived_items,
            },
        }

    @service.get("/api/candidate-runtimes")
    async def candidate_runtimes() -> dict[str, Any]:
        """List candidate runtime assets and their cached integrity status."""

        rows = _candidate_runtime_inventory()
        return {
            "items": rows,
            "candidate_count": len(rows),
            "test_execution_enabled": True,
            "test_endpoint": "/api/test/candidate-runs",
        }

    @service.post("/api/candidate-runs")
    async def candidate_run(request: Request) -> dict[str, Any]:
        """Compatibility alias for the single teaching candidate runner."""

        return await _candidate_test_run_payload(request)

    @service.post("/api/test/candidate-runs")
    async def candidate_test_run(request: Request) -> dict[str, Any]:
        return await _candidate_test_run_payload(request)

    @service.get("/api/cameras")
    async def cameras() -> dict[str, Any]:
        return {"items": _camera_payload()}

    @service.get("/api/cameras/{device:path}/roi-guide")
    async def camera_roi_guide(device: str) -> dict[str, Any]:
        raise HTTPException(status_code=410, detail="固定采集框标定已停用，请使用手掌检测流程")

    @service.put("/api/cameras/{device:path}/roi-guide")
    async def save_camera_roi_guide(device: str) -> dict[str, Any]:
        raise HTTPException(status_code=410, detail="固定采集框标定已停用，请使用手掌检测流程")

    @service.get("/api/cameras/{device:path}/frame")
    async def camera_frame(
        device: str,
        resolution: str = Query(f"{CAMERA_DEFAULT_WIDTH}x{CAMERA_DEFAULT_HEIGHT}"),
        session: Optional[str] = Query(None, min_length=1, max_length=160),
        preview: bool = Query(False),
        max_width: int = Query(960, ge=320, le=1920),
        quality: int = Query(72, ge=40, le=95),
    ) -> Response:
        width, height = _parse_resolution(resolution)
        try:
            # Capture and preview encoding execute in one worker so neither the
            # reservation nor CPU-heavy image work touches the ASGI loop.
            result = await run_in_threadpool(
                partial(
                    _camera_frame_payload,
                    device,
                    width,
                    height,
                    session,
                    preview=preview,
                    max_width=max_width,
                    quality=quality,
                )
            )
        except HTTPException:
            raise
        except CameraError as exc:
            raise HTTPException(status_code=503, detail=f"摄像头预览错误: {exc}") from exc
        except ValueError as exc:
            raise HTTPException(status_code=503, detail=f"摄像头错误: {exc}") from exc
        return Response(
            content=result["payload"],
            media_type="image/jpeg",
            headers={
                "Cache-Control": "no-store, max-age=0",
                "X-Capture-Timestamp": str(result["timestamp_ns"]),
                "X-Capture-Resolution": result["actual_resolution"],
                "X-Requested-Resolution": f"{width}x{height}",
                "X-Preview-Resolution": result["preview_resolution"],
                "X-Capture-Format": result["frame_format"],
                "X-Camera-Physical-Id": result["physical_id"],
            },
        )

    @service.post("/api/cameras/{device:path}/open")
    async def open_camera(
        device: str,
        resolution: str = Query(f"{CAMERA_DEFAULT_WIDTH}x{CAMERA_DEFAULT_HEIGHT}"),
        session: str = Query(..., min_length=1, max_length=160),
    ) -> dict[str, Any]:
        """Start a preview session before any frame request is dispatched.

        Registering first closes the old handle under the camera lock.  Frame
        and close requests carrying an older token are then harmless no-ops,
        which matters when a browser abort races with a V4L2 read.
        """
        width, height = _parse_resolution(resolution)
        try:
            contract = await run_in_threadpool(
                _open_camera_reserved,
                device,
                width,
                height,
                session,
            )
            _remember_camera_session_contract(device, session, contract)
        except HTTPException:
            raise
        except (CameraError, ValueError) as exc:
            raise HTTPException(status_code=503, detail=f"摄像头错误: {exc}") from exc
        return {"ok": True, "status": "摄像头会话已打开", "session": session}

    @service.post("/api/cameras/{device:path}/manual-samples")
    async def save_manual_palm_sample(
        device: str,
        options: ManualPalmSampleOptions,
        session: Optional[str] = Query(None, min_length=1, max_length=160),
    ) -> dict[str, Any]:
        width, height = _parse_resolution(options.resolution)
        try:
            return await run_in_threadpool(
                _save_manual_palm_sample_reserved,
                device,
                width,
                height,
                session,
                label=options.label,
            )
        except HTTPException:
            raise
        except (CameraError, FileNotFoundError, OSError, RuntimeError, ValueError) as exc:
            raise HTTPException(
                status_code=503,
                detail=f"保存测试样本失败：{exc}",
            ) from exc

    @service.post("/api/recognitions")
    async def recognize_upload(request: Request) -> dict[str, Any]:
        form = await _multipart_form(request)
        options = RecognitionOptions(
            model_id=str(form.get("model_id", "ccnet")),
            backend=str(form.get("backend", "npu")),
            precision=str(form.get("precision", "mixed_fp16")),
            detector_id=str(form.get("detector_id") or "") or None,
            palm_gate_id=str(form.get("palm_gate_id") or PALM_REJECT_GATE_ID),
            use_palm_gate=_parse_bool(
                form.get("use_palm_gate"), PALM_GATE_DEFAULT_ENABLED
            ),
            palm_gate_threshold=_form_optional_float(
                form.get("palm_gate_threshold")
            ),
            threshold=_form_optional_float(form.get("threshold")),
            assume_roi=_parse_bool(form.get("assume_roi")),
            top_k=_form_int(form.get("top_k"), 5),
        )
        # Reject unsupported backends before decoding or touching any model or
        # image resource. CPU remains available only to offline tools.
        _validate_options(options, require_detector=not options.assume_roi)
        image = await _image_from_form(form)
        try:
            return await run_in_threadpool(
                partial(_recognition_payload, image, options, source="upload")
            )
        except HTTPException:
            raise
        except (FileNotFoundError, RuntimeError, ValueError) as exc:
            raise HTTPException(status_code=503, detail=_npu_error_detail(exc)) from exc

    @service.post("/api/cameras/{device:path}/detections")
    async def detect_camera(
        device: str,
        options: CameraRecognitionOptions,
        session: Optional[str] = Query(None, min_length=1, max_length=160),
    ) -> dict[str, Any]:
        """Return boxes and their exact source frame.

        Full-frame archival is disabled unless the explicit bounded detector
        debugging mode is enabled at service startup.
        """
        options.detector_id = _validate_detector_id(options.detector_id)
        width, height = _parse_resolution(options.resolution)

        def detect_frame() -> dict[str, Any]:
            frame = _capture_camera_reserved(
                device,
                width,
                height,
                session,
                encode_jpeg=False,
            )
            started = time.perf_counter_ns()
            if DETECTOR_DEBUG_ARCHIVE.enabled:
                boxes, detector_debug = service_layer.detect_palms_with_debug(
                    frame.rgb, detector_id=options.detector_id
                )
            else:
                boxes = service_layer.detect_palms(frame.rgb, detector_id=options.detector_id)
                detector_debug = None
            detection_ms = (time.perf_counter_ns() - started) / 1e6
            _log_palm_detections(
                source="camera_detection",
                boxes=boxes,
                detector_id=options.detector_id,
                detection_ms=detection_ms,
                image_shape=frame.rgb.shape,
                device=device,
                requested_resolution=options.resolution,
            )
            hands = [
                {
                    "index": index,
                    "bbox_xyxy": list(box.xyxy),
                    "detection_score": box.score,
                }
                for index, box in enumerate(boxes, start=1)
            ]
            try:
                debug_capture = DETECTOR_DEBUG_ARCHIVE.maybe_save(
                    image_rgb=frame.rgb,
                    device=device,
                    requested_resolution=options.resolution,
                    detections=hands,
                    detection_ms=detection_ms,
                    detector_debug=detector_debug,
                )
            except (OSError, ValueError) as exc:
                # Image archiving is a debugging aid. A disk/encoder fault must
                # not turn an otherwise valid live NPU detection into a failure.
                logger.exception("detector debug capture failed")
                debug_capture = {
                    **DETECTOR_DEBUG_ARCHIVE.status(),
                    "saved": False,
                    "reason": "archive_error",
                    "error": f"{type(exc).__name__}: {exc}",
                }
            preview_payload, (preview_width, preview_height) = _preview_jpeg(
                frame, max_width=960, quality=72
            )
            capture_height, capture_width = frame.rgb.shape[:2]
            return {
                "status": f"检测到 {len(boxes)} 只手掌",
                "detection_count": len(boxes),
                "palm_count": len(boxes),
                "hands": hands,
                "preview_url": _jpeg_data_url(preview_payload),
                "capture_resolution": f"{capture_width}x{capture_height}",
                "preview_resolution": f"{preview_width}x{preview_height}",
                "timing": {"detection ms": detection_ms},
                "detector_id": options.detector_id,
                "debug_capture": debug_capture,
                "roi_pipeline_id": ROI_PIPELINE_ID,
            }

        try:
            return await run_in_threadpool(detect_frame)
        except HTTPException:
            raise
        except (CameraError, FileNotFoundError, RuntimeError, ValueError) as exc:
            raise HTTPException(status_code=503, detail=f"手掌检测失败：{exc}") from exc

    @service.post("/api/cameras/{device:path}/live-analysis")
    async def analyze_live_camera(
        device: str,
        options: CameraRecognitionOptions,
        session: Optional[str] = Query(None, min_length=1, max_length=160),
    ) -> dict[str, Any]:
        """Analyse every displayed live frame as one atomic camera transaction."""

        options.assume_roi = False
        _validate_options(options)
        width, height = _parse_resolution(options.resolution)
        try:
            return await run_in_threadpool(
                partial(
                    _live_analysis_camera_reserved,
                    device,
                    width,
                    height,
                    session,
                    options,
                )
            )
        except HTTPException:
            raise
        except CameraError as exc:
            raise HTTPException(status_code=503, detail=f"摄像头错误: {exc}") from exc
        except (FileNotFoundError, RuntimeError, ValueError) as exc:
            raise HTTPException(status_code=503, detail=_npu_error_detail(exc)) from exc

    @service.post("/api/cameras/{device:path}/recognitions")
    async def recognize_camera(
        device: str,
        options: CameraRecognitionOptions,
        session: Optional[str] = Query(None, min_length=1, max_length=160),
    ) -> dict[str, Any]:
        # A V4L2 frame is always a full camera frame, never a pre-cropped
        # 128 x 128 palm ROI.  Enforce this at the API boundary so a stale UI
        # or a direct client request cannot shrink the complete frame into the
        # embedding input.
        options.assume_roi = False
        _validate_options(options)
        width, height = _parse_resolution(options.resolution)
        try:
            return await run_in_threadpool(
                partial(
                    _recognize_camera_reserved,
                    device,
                    width,
                    height,
                    session,
                    options,
                )
            )
        except HTTPException:
            raise
        except CameraError as exc:
            raise HTTPException(status_code=503, detail=f"摄像头错误: {exc}") from exc
        except (FileNotFoundError, RuntimeError, ValueError) as exc:
            raise HTTPException(status_code=503, detail=_npu_error_detail(exc)) from exc

    @service.post("/api/cameras/{device:path}/close")
    async def close_camera(
        device: str,
        resolution: Optional[str] = Query(None),
        session: Optional[str] = Query(None, min_length=1, max_length=160),
    ) -> dict[str, Any]:
        parsed = _parse_resolution(resolution) if resolution else None

        def close_reserved() -> None:
            with _camera_reservation(session):
                if parsed:
                    width, height = parsed
                    WORKBENCH.close_cameras(
                        device=device,
                        width=width,
                        height=height,
                        session=session,
                    )
                else:
                    WORKBENCH.close_cameras(device=device, session=session)

        await run_in_threadpool(close_reserved)
        _forget_camera_session_contract(device, session)
        return {"ok": True, "status": "摄像头已关闭"}

    @service.delete("/api/cameras/{device:path}")
    async def close_camera_delete(
        device: str,
        resolution: Optional[str] = Query(None),
        session: Optional[str] = Query(None, min_length=1, max_length=160),
    ) -> dict[str, Any]:
        return await close_camera(device, resolution, session)

    @service.post("/api/enrollment-sessions")
    async def create_enrollment(options: EnrollmentOptions) -> dict[str, Any]:
        # Enrollment sessions capture from a camera.  Uploaded pre-cropped
        # ROI samples remain supported by the assisted sample endpoint, but
        # the automatic camera workflow must always run the ROI locator.
        options.assume_roi = False
        recognition_options = RecognitionOptions(**_model_dict(options))
        _validate_options(recognition_options)
        options.detector_id = recognition_options.detector_id
        if options.person_id:
            raise HTTPException(status_code=422, detail="新注册不能自定义人员编号")
        if options.continue_session_id and options.reenroll_palm_id:
            raise HTTPException(status_code=422, detail="只能选择一种续登记方式")
        if options.continue_session_id:
            with _SESSION_LOCK:
                previous = _SESSIONS.get(options.continue_session_id)
            if previous is None or previous.phase != "completed":
                raise HTTPException(status_code=409, detail="只能续登记已完成会话的人员")
            options.person_id = previous.options.person_id
        elif options.reenroll_palm_id:
            namespace = service_layer._template_namespace(options.model_id, options.backend, options.precision)
            palms = WORKBENCH.store.users(namespace, roi_pipeline_id=ROI_PIPELINE_ID)
            previous_palm = next((item for item in palms if item.get("palm_id") == options.reenroll_palm_id), None)
            if previous_palm is None:
                raise HTTPException(status_code=404, detail="待重注册的掌纹模板不存在")
            options.person_id = previous_palm["person_id"]
        else:
            options.person_id = WORKBENCH.store.allocate_person_id()
        person_id, display_name, palm_side = _validate_enrollment_identity(options)
        options.person_id = person_id
        options.display_name = display_name
        options.palm_side = palm_side
        session = EnrollmentState(uuid4().hex, options)
        if options.mode == "assisted":
            session.guide = "管理员审阅模式：采集 5 张合格样本后审阅、剔除或确认保存"
        with _SESSION_LOCK:
            _SESSIONS[session.session_id] = session
        return _session_response(session, status="注册会话已创建，请开始自动采集")

    def get_session(session_id: str) -> EnrollmentState:
        expired_session: EnrollmentState | None = None
        with _SESSION_LOCK:
            session = _SESSIONS.get(session_id)
            if session is None:
                raise HTTPException(status_code=404, detail="注册会话不存在或已结束")
            if (
                session.phase != "completed"
                and time.time() - session.created_at > 30 * 60
            ):
                session.phase = "cancelled"
                session.guide = "注册会话已过期，已删除本次采集图像"
                _SESSIONS.pop(session_id, None)
                expired_session = session
        if expired_session is not None:
            _stop_auto_capture(expired_session)
            _wait_for_auto_capture(expired_session)
            _cleanup_enrollment_captures(expired_session)
            raise HTTPException(status_code=410, detail="注册会话已过期")
        return session

    @service.get("/api/enrollment-sessions/{session_id}")
    async def enrollment_status(session_id: str) -> dict[str, Any]:
        session = get_session(session_id)
        return _session_response(session)

    @service.post("/api/enrollment-sessions/{session_id}/auto-capture")
    async def start_auto_capture(
        session_id: str, request: EnrollmentAutoCaptureOptions
    ) -> dict[str, Any]:
        global _AUTO_ENROLL_SESSION_ID, _LAST_WORKER_START_FAILURE
        session = get_session(session_id)
        _validate_enrollment_identity(session.options)
        _parse_resolution(request.resolution)

        def begin_auto_capture() -> None:
            nonlocal session
            global _AUTO_ENROLL_SESSION_ID, _LAST_WORKER_START_FAILURE
            _camera_contract(request.device)
            with _AUTO_ENROLL_LOCK:
                if _AUTO_ENROLL_SESSION_ID and _AUTO_ENROLL_SESSION_ID != session_id:
                    raise HTTPException(status_code=409, detail="已有注册会话正在独占摄像头")
                if session.worker is not None and session.worker.is_alive():
                    return
                if session.phase in {"completed", "cancelled"}:
                    raise HTTPException(status_code=409, detail="当前会话已结束，请创建新的注册会话")
                if session.phase == "failed":
                    raise HTTPException(status_code=409, detail="当前会话已失败，请创建新的注册会话")
                session.device = request.device
                session.resolution = request.resolution
                session.roi_config = {}
                session.stop_event.clear()
                session.started_at = time.time()
                session.phase = "camera_opening"
                session.guide = "正在打开摄像头并准备手掌检测"
                session.last_error = None
                _AUTO_ENROLL_SESSION_ID = session_id
                worker: threading.Thread | None = None
                worker_name = f"palmprint-auto-enroll-{session_id[:8]}"
                with _EVALUATION_LOCK:
                    try:
                        worker = threading.Thread(
                            target=_auto_capture_worker,
                            args=(session,),
                            daemon=True,
                            name=worker_name,
                        )
                        session.worker = worker
                        _BACKGROUND_WORKERS.add(worker)
                        worker.start()
                    except BaseException as exc:
                        if worker is not None:
                            _BACKGROUND_WORKERS.discard(worker)
                        session.worker = None
                        session.phase = "failed"
                        session.guide = "后台采集线程启动失败，请重试"
                        session.last_error = f"{type(exc).__name__}: {exc}"
                        session.completed_at = time.time()
                        _AUTO_ENROLL_SESSION_ID = None
                        _LAST_WORKER_START_FAILURE = {
                            "timestamp": time.time(),
                            "worker": worker_name,
                            "error": f"{type(exc).__name__}: {exc}",
                        }
                        raise HTTPException(
                            status_code=503,
                            detail={
                                "code": "enrollment_worker_start_failed",
                                "message": "后台采集线程启动失败，已回滚摄像头占用与排队状态",
                                "session_id": session_id,
                                "retryable": True,
                                "error": f"{type(exc).__name__}: {exc}",
                            },
                        ) from exc

        await run_in_threadpool(begin_auto_capture)
        return _session_response(session)

    @service.post("/api/enrollment-sessions/{session_id}/samples")
    async def enrollment_sample(
        session_id: str,
        request: Request,
        capture_session: Optional[str] = Query(
            None,
            alias="session",
            min_length=1,
            max_length=160,
        ),
    ) -> dict[str, Any]:
        """Compatibility path for assisted upload; only a valid sample is saved."""

        session = get_session(session_id)
        if session.options.mode != "assisted":
            raise HTTPException(status_code=409, detail="自助注册仅支持自动采集")
        form = await _multipart_form(request)
        if len(session.samples) >= MAX_ENROLL_SAMPLES:
            raise HTTPException(status_code=409, detail=f"最多 {MAX_ENROLL_SAMPLES} 个样本")
        upload = form.get("image")
        source = "upload"
        device: str | None = None
        requested_resolution: str | None = None
        session_token: str | None = None
        if upload is not None:
            image = await _image_from_form(form)
            # Only an explicitly uploaded, already-cropped sample may bypass
            # the ROI locator.  A camera frame must never use this shortcut.
            assume_roi = _parse_bool(form.get("assume_roi"), False)
            processed = await run_in_threadpool(
                _prepare_enrollment_sample,
                image,
                assume_roi,
                session.options,
                {
                    "purpose": "enrollment",
                    "source": source,
                    "model_id": session.options.model_id,
                    "detector_id": session.options.detector_id,
                    "backend": session.options.backend,
                    "precision": session.options.precision,
                    "device": None,
                    "camera_physical_id": None,
                    "camera_modality": None,
                    "camera_spectrum": None,
                    "capture_session": None,
                    "requested_resolution": None,
                    "actual_resolution": _image_resolution(image),
                    "roi_mode": "pre_cropped" if assume_roi else "detected_bbox",
                    "enrollment_session_id": session.session_id,
                },
            )
        else:
            source = "camera"
            assume_roi = False
            device = str(form.get("camera_device", ""))
            if not device:
                raise HTTPException(status_code=422, detail="请上传 image 或指定 camera_device")
            width, height = _parse_resolution(
                str(form.get("resolution", f"{CAMERA_DEFAULT_WIDTH}x{CAMERA_DEFAULT_HEIGHT}"))
            )
            requested_resolution = f"{width}x{height}"
            session_token = capture_session or session.session_id

            def capture_assisted_frame() -> tuple[Any, dict[str, Any]]:
                contract = _camera_contract(device)
                with _camera_reservation(session_token):
                    captured = WORKBENCH.capture_camera_frame(
                        device,
                        width,
                        height,
                        encode_jpeg=False,
                        session=session_token,
                    )
                    prepared = _prepare_enrollment_sample(
                        captured.rgb,
                        assume_roi,
                        session.options,
                        {
                            "purpose": "enrollment",
                            "source": source,
                            "model_id": session.options.model_id,
                            "detector_id": session.options.detector_id,
                            "backend": session.options.backend,
                            "precision": session.options.precision,
                            "device": device,
                            "camera_physical_id": contract.physical_id,
                            "camera_modality": contract.modality,
                            "camera_spectrum": contract.spectrum,
                            "capture_session": session_token,
                            "requested_resolution": requested_resolution,
                            "actual_resolution": _image_resolution(captured.rgb),
                            "roi_mode": "detected_bbox",
                            "enrollment_session_id": session.session_id,
                        },
                    )
                return contract, prepared

            try:
                _, processed = await run_in_threadpool(capture_assisted_frame)
            except HTTPException:
                raise
            except (CameraError, ValueError) as exc:
                raise HTTPException(status_code=503, detail=f"摄像头错误: {exc}") from exc
        result = processed["result"]
        capture_id = processed["capture_id"]
        rejection_detail: str | None = None
        with _SESSION_LOCK:
            current_session = _SESSIONS.get(session_id)
            if current_session is not session:
                rejection_detail = "注册会话已结束"
            elif session.phase in {"cancelled", "completed", "failed", "saving"}:
                rejection_detail = "注册会话正在结束"
            elif len(session.samples) >= MAX_ENROLL_SAMPLES:
                rejection_detail = f"最多 {MAX_ENROLL_SAMPLES} 个样本"
            else:
                if source == "camera":
                    session.device = device
                    session.resolution = requested_resolution
                    session.actual_resolution = processed["actual_resolution"]
                session.samples.append(
                    EnrollmentSample(
                        sample_id=uuid4().hex,
                        roi=result.roi.copy(),
                        capture_id=capture_id,
                        preview_url=processed["preview_url"],
                        roi_url=processed["roi_url"],
                        quality=processed["quality"],
                        geometry=processed["geometry"],
                    )
                )
                session.capture_ids.append(capture_id)
                session.phase = (
                    "reviewing"
                    if len(session.samples) == MAX_ENROLL_SAMPLES
                    else "collecting"
                )
                session.guide = (
                    "已采集 5 张，请审阅样本后保存"
                    if session.phase == "reviewing"
                    else f"已采集 {len(session.samples)} / {MAX_ENROLL_SAMPLES}"
                )
        if rejection_detail is not None:
            try:
                WORKBENCH.captures.cleanup(capture_id)
            except Exception:
                logger.exception("unable to remove rejected enrollment capture %s", capture_id)
            raise HTTPException(status_code=409, detail=rejection_detail)
        return _session_response(session)

    @service.delete("/api/enrollment-sessions/{session_id}/samples/{sample_id}")
    async def discard_enrollment_sample(session_id: str, sample_id: str) -> dict[str, Any]:
        session = get_session(session_id)
        if session.options.mode != "assisted":
            raise HTTPException(status_code=403, detail="仅管理员辅助注册可以剔除样本")
        with _SESSION_LOCK:
            selected = next((item for item in session.samples if item.sample_id == sample_id), None)
            if selected is None:
                raise HTTPException(status_code=404, detail="样本不存在")
            session.samples.remove(selected)
            session.capture_ids = [item for item in session.capture_ids if item != selected.capture_id]
            session.phase = "ready"
            session.guide = "已剔除样本，正在自动补采至 5 张"
        try:
            WORKBENCH.captures.cleanup(selected.capture_id)
        except Exception as exc:
            raise HTTPException(status_code=503, detail=f"无法删除样本图像：{exc}") from exc
        if session.device and session.resolution:
            _wait_for_auto_capture(session)
            await start_auto_capture(
                session_id,
                EnrollmentAutoCaptureOptions(device=session.device, resolution=session.resolution),
            )
        return _session_response(session)

    @service.post("/api/enrollment-sessions/{session_id}/commit")
    async def commit_enrollment(session_id: str, request: EnrollmentCommit) -> dict[str, Any]:
        session = get_session(session_id)
        if session.options.mode != "assisted":
            raise HTTPException(status_code=403, detail="自助注册在第 5 张样本后自动保存")
        if len(session.samples) != MAX_ENROLL_SAMPLES:
            raise HTTPException(status_code=422, detail=f"需要恰好 {MAX_ENROLL_SAMPLES} 个合格样本")
        if session.phase != "reviewing":
            raise HTTPException(status_code=409, detail="只能保存处于审阅阶段的会话")
        if request.person_id and request.person_id != session.options.person_id:
            raise HTTPException(status_code=422, detail="不能修改会话人员编号")
        if request.name:
            raise HTTPException(status_code=422, detail="不能修改会话人员编号")
        if request.display_name is not None:
            session.options.display_name = request.display_name.strip()
        _validate_enrollment_identity(session.options)
        if request.model_id or request.backend or request.precision:
            for key in ("model_id", "backend", "precision"):
                value = getattr(request, key)
                if value and value != getattr(session.options, key):
                    raise HTTPException(status_code=422, detail="不能修改已采集会话的模型配置")
        # Transition to saving under the same lock used by cancellation.  Once
        # this state is visible, cancellation must not remove the session or
        # delete captures while the template replacement is committing.
        with _SESSION_LOCK:
            if session.phase != "reviewing":
                raise HTTPException(status_code=409, detail="注册会话正在结束")
            session.phase = "saving"
            session.guide = "正在编码并保存掌纹模板"
        try:
            replacement = await run_in_threadpool(_complete_enrollment, session)
        except (FileNotFoundError, RuntimeError, ValueError, KeyError) as exc:
            _set_enrollment_failure(session, _npu_error_detail(exc))
            raise HTTPException(status_code=503, detail=_npu_error_detail(exc)) from exc
        with _SESSION_LOCK:
            session.phase = "completed"
            session.completed_palm_id = str(replacement["palm_id"])
            session.completed_at = time.time()
            session.guide = f"已保存 {replacement['palm_id']} 的 {MAX_ENROLL_SAMPLES} 个样本"
        return _session_response(session, palm_id=replacement["palm_id"], replaced_samples=replacement["replaced_samples"])

    @service.delete("/api/enrollment-sessions/{session_id}")
    async def cancel_enrollment(session_id: str) -> dict[str, Any]:
        with _SESSION_LOCK:
            session = _SESSIONS.get(session_id)
            if session is None:
                return {"ok": True, "cancelled": False, "id": session_id}
            if session.phase == "completed":
                raise HTTPException(status_code=409, detail="已完成的注册不能取消；删除模板会同步删除关联图像")
            if session.phase == "saving":
                raise HTTPException(status_code=409, detail="注册模板正在保存，暂不能取消")
            session.phase = "cancelled"
            session.guide = "注册已取消，已删除本次采集图像"
            _SESSIONS.pop(session_id, None)
        _stop_auto_capture(session)
        _wait_for_auto_capture(session)
        _cleanup_enrollment_captures(session)
        return {"ok": True, "cancelled": True, "id": session_id}

    @service.post("/api/enrollment-sessions/{session_id}/cancel")
    async def cancel_enrollment_post(session_id: str) -> dict[str, Any]:
        return await cancel_enrollment(session_id)

    @service.get("/api/templates")
    async def templates(
        model_id: str = Query("ccnet"),
        backend: str = Query("npu"),
        precision: str = Query("mixed_fp16"),
    ) -> dict[str, Any]:
        _validate_options(
            RecognitionOptions(model_id=model_id, backend=backend, precision=precision),
            require_detector=False,
            require_palm_gate=False,
        )
        namespace = service_layer._template_namespace(model_id, backend, precision)
        try:
            users = WORKBENCH.store.users(namespace, roi_pipeline_id=ROI_PIPELINE_ID)
            summary = WORKBENCH.store.summary(namespace, roi_pipeline_id=ROI_PIPELINE_ID)
        except RuntimeError as exc:
            raise HTTPException(status_code=503, detail=f"模板存储不可用：{exc}") from exc
        return {
            "items": [
                {
                    "id": item.get("palm_id") or item["user_id"],
                    "palm_id": item.get("palm_id") or item["user_id"],
                    "person_id": item.get("person_id") or item["user_name"],
                    "display_name": item.get("display_name") or item["user_name"],
                    "user_id": item.get("palm_id") or item["user_id"],
                    "user_name": item.get("display_name") or item["user_name"],
                    "palm_side": item.get("palm_side"),
                    "samples": item["samples"],
                    "model_id": model_id,
                    "updated_at": item.get("enrolled_at"),
                }
                for item in users
            ],
            "model_id": model_id,
            "backend": backend,
            "precision": precision,
            "roi_pipeline_id": ROI_PIPELINE_ID,
            "summary": summary,
        }

    @service.delete("/api/templates/{template_id}")
    async def delete_template(
        template_id: str,
        model_id: str = Query("ccnet"),
        backend: str = Query("npu"),
        precision: str = Query("mixed_fp16"),
    ) -> dict[str, Any]:
        _validate_options(
            RecognitionOptions(model_id=model_id, backend=backend, precision=precision),
            require_detector=False,
            require_palm_gate=False,
        )
        namespace = service_layer._template_namespace(model_id, backend, precision)
        return await run_in_threadpool(
            _delete_template_and_captures,
            template_id,
            model_id,
            namespace,
        )

    @service.delete("/api/templates")
    async def delete_template_query(
        user_id: str = Query(...),
        model_id: str = Query("ccnet"),
        backend: str = Query("npu"),
        precision: str = Query("mixed_fp16"),
    ) -> dict[str, Any]:
        return await delete_template(user_id, model_id, backend, precision)

    @service.get("/api/captures")
    async def captures(
        model_id: Optional[str] = Query(None),
        purpose: Optional[str] = Query(None),
        limit: int = Query(200, ge=1, le=1000),
    ) -> dict[str, Any]:
        return {
            "items": WORKBENCH.captures.list(model_id=model_id, purpose=purpose, limit=limit),
            "limit": limit,
        }

    @service.get("/api/captures/{capture_id}")
    async def capture_detail(capture_id: str) -> dict[str, Any]:
        try:
            return WORKBENCH.captures.get(capture_id)
        except (KeyError, ValueError):
            raise HTTPException(status_code=404, detail="采集记录不存在")

    @service.get("/api/captures/{capture_id}/original")
    async def capture_original(capture_id: str) -> Response:
        try:
            path = WORKBENCH.captures.path_for(capture_id, "original")
        except (KeyError, ValueError, FileNotFoundError):
            raise HTTPException(status_code=404, detail="原图不存在")
        return FileResponse(path, media_type="image/jpeg")

    @service.get("/api/captures/{capture_id}/roi")
    async def capture_roi(capture_id: str) -> Response:
        try:
            path = WORKBENCH.captures.path_for(capture_id, "roi")
        except (KeyError, ValueError, FileNotFoundError):
            raise HTTPException(status_code=404, detail="ROI 不存在")
        return FileResponse(path, media_type="image/png")

    @service.post("/api/evaluations")
    async def start_evaluation(options: EvaluationOptions) -> dict[str, Any]:
        # Evaluation is a production route and therefore uses the same strict
        # admitted-model resolver as recognition and enrollment.
        _validate_options(
            RecognitionOptions(**_model_dict(options)),
            require_detector=False,
            require_palm_gate=False,
        )
        state = EvaluationState(uuid4().hex, options)
        _reserve_background_job(state)
        _start_background_worker(
            _run_evaluation,
            state,
            f"palmprint-eval-{state.evaluation_id[:8]}",
        )
        return _evaluation_response(state)

    @service.post("/api/evaluation-jobs")
    async def start_evaluation_alias(options: EvaluationOptions) -> dict[str, Any]:
        return await start_evaluation(options)

    @service.get("/api/evaluations/{evaluation_id}/report")
    async def evaluation_report(evaluation_id: str) -> Response:
        with _EVALUATION_LOCK:
            _prune_finished_jobs_locked()
            state = _EVALUATIONS.get(evaluation_id)
        if state is None:
            raise HTTPException(status_code=404, detail="评测任务不存在")
        path_value = state.reports.get("markdown") or state.reports.get("json")
        if not path_value:
            raise HTTPException(status_code=409, detail="评测报告尚未生成")
        path = Path(path_value).resolve()
        try:
            path.relative_to(REPORT_DIR.resolve())
        except ValueError as exc:
            raise HTTPException(status_code=500, detail="报告路径不在报告目录") from exc
        if not path.is_file():
            raise HTTPException(status_code=404, detail="报告文件不存在")
        return FileResponse(path, media_type=mimetypes.guess_type(path.name)[0] or "application/octet-stream", filename=path.name)

    @service.get("/api/evaluation-jobs/{evaluation_id}/report")
    async def evaluation_report_alias(evaluation_id: str) -> Response:
        return await evaluation_report(evaluation_id)

    @service.get("/api/evaluations/{evaluation_id}")
    async def evaluation(evaluation_id: str) -> dict[str, Any]:
        with _EVALUATION_LOCK:
            _prune_finished_jobs_locked()
            state = _EVALUATIONS.get(evaluation_id)
        if state is None:
            raise HTTPException(status_code=404, detail="评测任务不存在")
        return _evaluation_response(state)

    @service.get("/api/evaluation-jobs/{evaluation_id}")
    async def evaluation_alias(evaluation_id: str) -> dict[str, Any]:
        return await evaluation(evaluation_id)

    async def cancel_evaluation(evaluation_id: str) -> dict[str, Any]:
        with _EVALUATION_LOCK:
            state = _EVALUATIONS.get(evaluation_id)
            if state is None:
                raise HTTPException(status_code=404, detail="评测任务不存在")
            if state.status not in {"queued", "running"}:
                return _evaluation_response(state)
            state.cancel_event.set()
            if state.status == "queued":
                state.status = "cancelled"
                state.message = "评测已取消"
                state.finished_at = time.time()
        return _evaluation_response(state)

    @service.delete("/api/evaluations/{evaluation_id}")
    async def cancel_evaluation_delete(evaluation_id: str) -> dict[str, Any]:
        return await cancel_evaluation(evaluation_id)

    @service.post("/api/evaluations/{evaluation_id}/cancel")
    async def cancel_evaluation_post(evaluation_id: str) -> dict[str, Any]:
        return await cancel_evaluation(evaluation_id)

    @service.get("/api/system-status")
    async def system_status() -> dict[str, Any]:
        return _status_payload()

    @service.post("/api/comparisons")
    async def start_comparison(options: ComparisonOptions) -> dict[str, Any]:
        if options.precision != SUPPORTED_PRECISION:
            raise HTTPException(
                status_code=422,
                detail=f"模型比较仅支持 precision={SUPPORTED_PRECISION}",
            )
        for model_id in options.candidate_ids:
            spec = WORKBENCH.registry.get_runtime(model_id)
            payload = _model_payload(spec)
            if not payload.get("runnable", False):
                raise HTTPException(
                    status_code=422,
                    detail=f"{model_id} 尚不可运行：{payload.get('runtime_reason')}",
                )
        state = ComparisonState(uuid4().hex, options)
        _reserve_background_job(state)
        _start_background_worker(
            _run_comparison,
            state,
            f"palmprint-compare-{state.comparison_id[:8]}",
        )
        return _comparison_response(state)

    @service.get("/api/comparisons/{comparison_id}")
    async def comparison(comparison_id: str) -> dict[str, Any]:
        with _EVALUATION_LOCK:
            _prune_finished_jobs_locked()
            state = _COMPARISONS.get(comparison_id)
        if state is None:
            raise HTTPException(status_code=404, detail="比较任务不存在")
        return _comparison_response(state)

    @service.get("/api/comparisons/{comparison_id}/report")
    async def comparison_report(comparison_id: str) -> Response:
        with _EVALUATION_LOCK:
            _prune_finished_jobs_locked()
            state = _COMPARISONS.get(comparison_id)
        if state is None or not state.report_path:
            raise HTTPException(status_code=404, detail="比较报告不存在")
        path = Path(state.report_path).resolve()
        try:
            path.relative_to(REPORT_DIR.resolve())
        except ValueError as exc:
            raise HTTPException(status_code=500, detail="报告路径不在报告目录") from exc
        if not path.is_file():
            raise HTTPException(status_code=404, detail="比较报告文件不存在")
        return FileResponse(path, media_type="application/json", filename=path.name)

    @service.get("/{full_path:path}", include_in_schema=False)
    async def frontend(full_path: str) -> Response:
        if full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="API route not found")
        requested = (static_root / full_path).resolve()
        try:
            requested.relative_to(static_root)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="非法静态资源路径") from exc
        if requested.is_file():
            # The entry document points at content-hashed JS/CSS assets.  Do
            # not let a kiosk cache an older index after a board-side bundle
            # update; the hashed assets themselves remain safely cacheable.
            headers = (
                {"Cache-Control": "no-store, max-age=0"}
                if requested.name == "index.html"
                else {"Cache-Control": "public, max-age=31536000, immutable"}
            )
            return FileResponse(requested, headers=headers)
        index = static_root / "index.html"
        if index.is_file():
            return FileResponse(index, headers={"Cache-Control": "no-store, max-age=0"})
        return JSONResponse({"detail": "frontend/dist/index.html is not available"}, status_code=503)

    return service


app = create_app()


def serve(host: str = SERVER_HOST, port: int = SERVER_PORT) -> None:
    import uvicorn

    uvicorn.run(app, host=host, port=int(port), log_level="info")


if __name__ == "__main__":
    serve()
