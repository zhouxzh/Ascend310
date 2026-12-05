"""ACL-only runners for the heterogeneous candidate experiment channel.

Candidate models are deliberately isolated from the template/recognition
adapter.  They may be classifiers, ROI regressors, a pair comparator, or a
vein model, so this module returns task-specific output summaries rather than
pretending every graph is a 512-D palmprint embedding.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import threading
import time
from typing import Any, Mapping

import cv2
import numpy as np

from ..config import MODEL_ASSET_ROOT, ROOT
from ..domain.registry import detect_board_environment
from .adapters import _AclEnvironment, _acl_check, _acl_result_code


MANIFEST_PATH = ROOT / "candidate_runtime_manifest.json"
_CANDIDATE_HASH_CACHE: dict[tuple[str, int, int], str] = {}
_CANDIDATE_HASH_LOCK = threading.RLock()


def _digest(path: Path) -> str:
    value = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            value.update(block)
    return value.hexdigest()


def _cached_digest(path: Path, *, size: int, mtime_ns: int) -> str:
    """Cache full artifact hashes by path, size, and nanosecond mtime."""

    key = (str(path.resolve()), int(size), int(mtime_ns))
    with _CANDIDATE_HASH_LOCK:
        cached = _CANDIDATE_HASH_CACHE.get(key)
    if cached is not None:
        return cached
    actual = _digest(path)
    with _CANDIDATE_HASH_LOCK:
        for old_key in [
            item for item in _CANDIDATE_HASH_CACHE if item[0] == key[0]
        ]:
            _CANDIDATE_HASH_CACHE.pop(old_key, None)
        _CANDIDATE_HASH_CACHE[key] = actual
    return actual


def _load_manifest() -> dict[str, dict[str, Any]]:
    payload = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    items = payload.get("models", []) if isinstance(payload, dict) else []
    return {str(item["id"]): dict(item) for item in items if isinstance(item, dict) and item.get("id")}


def candidate_specs() -> list[dict[str, Any]]:
    return list(_load_manifest().values())


def candidate_spec(candidate_id: str) -> dict[str, Any]:
    try:
        return _load_manifest()[candidate_id]
    except KeyError as exc:
        raise KeyError(f"Unknown candidate runtime model: {candidate_id}") from exc


def runtime_tier() -> str | None:
    """Return the tier observed from the board, never a mode or manifest guess."""

    observed = detect_board_environment()
    return observed.compute_tier if observed.observed else None


def runtime_cann_version() -> str | None:
    """Return the CANN version observed with the current board identity."""

    observed = detect_board_environment()
    return observed.cann_version if observed.observed else None


def _runtime_tier() -> str | None:
    return runtime_tier()


def _runtime_cann_version() -> str | None:
    return runtime_cann_version()


def _candidate_artifact_options(
    spec: Mapping[str, Any],
    *,
    runtime_tier: str | None = None,
) -> list[Mapping[str, Any]]:
    options = [spec]
    variants = spec.get("artifact_variants", [])
    if isinstance(variants, list):
        options.extend(item for item in variants if isinstance(item, Mapping))
    tier = _runtime_tier() if runtime_tier is None else runtime_tier
    if not tier:
        # A candidate OM is tied to a SoC tier.  Without an observed tier there
        # is no safe default: selecting the first manifest entry can load a
        # 20T artifact on an 8T board (or the reverse).
        return []
    return [
        item
        for item in options
        if str(item.get("tier") or "").upper() == tier
    ]


def _candidate_asset_status_for(
    spec: Mapping[str, Any],
    artifact: Mapping[str, Any],
    *,
    runtime_cann: str | None,
) -> dict[str, Any]:
    value = artifact.get("om_path")
    expected_bytes = artifact.get("bytes")
    expected_sha = artifact.get("sha256")
    row: dict[str, Any] = {
        "path": value if isinstance(value, str) else None,
        "bytes": expected_bytes if isinstance(expected_bytes, int) else None,
        "sha256": expected_sha if isinstance(expected_sha, str) else None,
        "actual_bytes": None,
        "actual_sha256": None,
        "exists": False,
        "file_present": False,
        "size_match": False,
        "hash_match": False,
        "kind": "om",
        "tier": artifact.get("tier"),
        "precision": artifact.get("precision", "mixed_fp16"),
        "status": "invalid_metadata",
        "available": False,
        "runnable": False,
        "reason": None,
    }
    source_revision = str(spec.get("source_revision") or "").strip()
    if not (
        len(source_revision) in {40, 64}
        and all(character in "0123456789abcdef" for character in source_revision)
    ):
        row["status"] = "source_revision_unpinned"
        row["reason"] = (
            "candidate runtime source revision must be an immutable commit SHA: "
            f"{source_revision or 'missing'}"
        )
        return row
    artifact_cann = str(artifact.get("generated_cann") or spec.get("generated_cann") or "").strip()
    if not runtime_cann or not artifact_cann or runtime_cann != artifact_cann:
        row["status"] = "cann_mismatch"
        row["reason"] = (
            "candidate runtime CANN version is unknown or incompatible: "
            f"observed={runtime_cann or 'unknown'}, expected={artifact_cann or 'unknown'}"
        )
        return row
    if not isinstance(value, str) or not value:
        row["reason"] = "candidate runtime entry has no OM path"
        return row
    if (
        isinstance(expected_bytes, bool)
        or not isinstance(expected_bytes, int)
        or expected_bytes <= 0
    ):
        row["reason"] = "candidate runtime OM byte count is invalid"
        return row
    if (
        not isinstance(expected_sha, str)
        or len(expected_sha) != 64
        or any(character not in "0123456789abcdef" for character in expected_sha)
    ):
        row["reason"] = "candidate runtime OM SHA-256 is invalid"
        return row
    path = (MODEL_ASSET_ROOT / value).resolve()
    try:
        path.relative_to(MODEL_ASSET_ROOT.resolve())
    except ValueError:
        row["status"] = "invalid_path"
        row["reason"] = "candidate OM path escapes model asset root"
        return row
    try:
        stat = path.stat()
    except OSError as exc:
        row["reason"] = f"candidate OM is missing: {value}: {exc}"
        return row
    row["file_present"] = path.is_file()
    row["exists"] = row["file_present"]
    row["actual_bytes"] = int(stat.st_size)
    if not row["file_present"]:
        row["status"] = "not_regular_file"
        row["reason"] = f"candidate OM is not a regular file: {value}"
        return row
    row["size_match"] = int(stat.st_size) == expected_bytes
    if not row["size_match"]:
        row["status"] = "size_mismatch"
        row["reason"] = f"candidate OM byte count mismatch: {value}"
        return row
    try:
        actual_sha = _cached_digest(
            path,
            size=stat.st_size,
            mtime_ns=stat.st_mtime_ns,
        )
    except OSError as exc:
        row["status"] = "unreadable"
        row["reason"] = f"candidate OM SHA-256 cannot be read: {value}: {exc}"
        return row
    row["actual_sha256"] = actual_sha
    row["hash_match"] = actual_sha == expected_sha
    if not row["hash_match"]:
        row["status"] = "hash_mismatch"
        row["reason"] = f"candidate OM SHA-256 mismatch: {value}"
        return row
    row.update(
        {
            "status": "ready",
            "available": True,
            "runnable": True,
            "reason": None,
        }
    )
    return row


def candidate_asset_status(spec: Mapping[str, Any]) -> dict[str, Any]:
    """Return cached integrity for the first matching tier artifact variant."""

    runtime_tier = _runtime_tier()
    runtime_cann = _runtime_cann_version()
    artifacts = _candidate_artifact_options(spec, runtime_tier=runtime_tier)
    if not artifacts:
        return {
            "path": None,
            "bytes": None,
            "sha256": None,
            "actual_bytes": None,
            "actual_sha256": None,
            "exists": False,
            "file_present": False,
            "size_match": False,
            "hash_match": False,
            "kind": "om",
            "tier": runtime_tier,
            "precision": "mixed_fp16",
            "status": "tier_mismatch",
            "available": False,
            "runnable": False,
            "reason": (
                "candidate runtime has no OM artifact for the observed "
                f"{runtime_tier or 'unknown'} tier"
            ),
        }
    best: dict[str, Any] | None = None
    best_score = -1
    for artifact in artifacts:
        row = _candidate_asset_status_for(spec, artifact, runtime_cann=runtime_cann)
        if row["available"]:
            return row
        score = (
            3 if row["hash_match"] else
            2 if row["size_match"] else
            1 if row["file_present"] else
            0
        )
        if score > best_score:
            best = row
            best_score = score
    assert best is not None
    return best


def verify_candidate_asset(spec: Mapping[str, Any]) -> Path:
    status = candidate_asset_status(spec)
    value = status.get("path")
    if not status["available"]:
        if status["status"] == "tier_mismatch":
            raise ValueError(str(status["reason"]))
        if not status["file_present"]:
            raise FileNotFoundError(str(status["reason"]))
        raise ValueError(str(status["reason"]))
    if not isinstance(value, str) or not value:
        raise ValueError("candidate OM path is unavailable")
    path = (MODEL_ASSET_ROOT / value).resolve()
    try:
        path.relative_to(MODEL_ASSET_ROOT.resolve())
    except ValueError as exc:
        raise ValueError("candidate OM path escapes model asset root") from exc
    return path


def _dtype(acl: Any, value: Any) -> np.dtype:
    mapping = {
        int(getattr(acl, "ACL_FLOAT", 0)): np.dtype(np.float32),
        int(getattr(acl, "ACL_FLOAT16", 1)): np.dtype(np.float16),
    }
    if int(value) not in mapping:
        raise ValueError(f"unsupported OM dtype: {value}")
    return mapping[int(value)]


def _dims(acl: Any, desc: Any, getter: Any, index: int) -> tuple[int, ...]:
    info = _acl_check(getter(desc, index), "get tensor dimensions")
    return tuple(int(item) for item in info["dims"][: int(info["dimCount"])])


def _preprocess(image: np.ndarray, kind: str, shape: tuple[int, ...]) -> np.ndarray:
    value = np.asarray(image)
    if value.ndim == 2:
        gray = value
        rgb = cv2.cvtColor(gray.astype(np.uint8), cv2.COLOR_GRAY2RGB)
    elif value.ndim == 3 and value.shape[2] >= 3:
        rgb = value[:, :, :3].astype(np.uint8)
        gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    else:
        raise ValueError("image must be grayscale or RGB")
    height, width = shape[-2:]
    if kind == "gray":
        resized = cv2.resize(gray, (width, height), interpolation=cv2.INTER_AREA)
        tensor = resized.astype(np.float32) / 255.0
        return np.ascontiguousarray(tensor[None, None, :, :], dtype=np.float32)
    if kind == "rgb_roi":
        # The palm/reject OM contract is BGR LetterBox, not a resized palmprint
        # ROI. Preserve the full detector crop and pad it before normalization.
        source_height, source_width = rgb.shape[:2]
        scale = min(width / source_width, height / source_height)
        resized_width = max(1, min(width, int(round(source_width * scale))))
        resized_height = max(1, min(height, int(round(source_height * scale))))
        bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
        resized = cv2.resize(bgr, (resized_width, resized_height), interpolation=cv2.INTER_AREA)
        letterboxed = np.zeros((height, width, 3), dtype=np.float32)
        top = (height - resized_height) // 2
        left = (width - resized_width) // 2
        letterboxed[top:top + resized_height, left:left + resized_width] = resized.astype(np.float32)
        tensor = (letterboxed - np.asarray([103.53, 116.28, 123.675], dtype=np.float32)) / np.asarray(
            [57.375, 57.12, 58.395], dtype=np.float32
        )
        return np.ascontiguousarray(np.transpose(tensor, (2, 0, 1))[None, :, :, :], dtype=np.float32)
    resized = cv2.resize(rgb, (width, height), interpolation=cv2.INTER_AREA)
    tensor = resized.astype(np.float32) / 255.0
    tensor = (tensor - np.asarray([0.485, 0.456, 0.406], dtype=np.float32)) / np.asarray(
        [0.229, 0.224, 0.225], dtype=np.float32
    )
    return np.ascontiguousarray(np.transpose(tensor, (2, 0, 1))[None, :, :, :], dtype=np.float32)


class _CandidateRunner:
    def __init__(self, path: Path) -> None:
        self.acl = _AclEnvironment.acquire_runner()
        # The process-wide runner reference must be visible to cleanup
        # immediately after acquisition, including all constructor failures.
        self._runtime_registered = True
        self.context = None
        self.model_id = None
        self.desc = None
        self.input_dataset = None
        self.output_dataset = None
        self.buffers: list[dict[str, Any]] = []
        self.input_shapes: list[tuple[int, ...]] = []
        self.output_shapes: list[tuple[int, ...]] = []
        self.input_dtypes: list[np.dtype] = []
        self.output_dtypes: list[np.dtype] = []
        self.input_count = 0
        self.output_count = 0
        self.last_inference_ms = 0.0
        self.closed = False
        self.closing = False
        try:
            self.context = _acl_check(
                self.acl.rt.create_context(0), "acl.rt.create_context"
            )
            self.model_id = _acl_check(
                self.acl.mdl.load_from_file(str(path)), "acl.mdl.load_from_file"
            )
            self.desc = self.acl.mdl.create_desc()
            if self.desc is None:
                raise RuntimeError("acl.mdl.create_desc failed")
            _acl_check(self.acl.mdl.get_desc(self.desc, self.model_id), "acl.mdl.get_desc")
            self.input_count = int(self.acl.mdl.get_num_inputs(self.desc))
            self.output_count = int(self.acl.mdl.get_num_outputs(self.desc))
            self.input_shapes = [
                _dims(self.acl, self.desc, self.acl.mdl.get_input_dims, index)
                for index in range(self.input_count)
            ]
            self.output_shapes = [
                _dims(self.acl, self.desc, self.acl.mdl.get_output_dims, index)
                for index in range(self.output_count)
            ]
            self.input_dtypes = [
                _dtype(
                    self.acl,
                    self.acl.mdl.get_input_data_type(self.desc, index),
                )
                for index in range(self.input_count)
            ]
            self.output_dtypes = [
                _dtype(
                    self.acl,
                    self.acl.mdl.get_output_data_type(self.desc, index),
                )
                for index in range(self.output_count)
            ]
            self.input_dataset = self.acl.mdl.create_dataset()
            if self.input_dataset is None:
                raise RuntimeError("acl.mdl.create_dataset failed for input")
            self.output_dataset = self.acl.mdl.create_dataset()
            if self.output_dataset is None:
                raise RuntimeError("acl.mdl.create_dataset failed for output")
            for index in range(self.input_count):
                self._allocate(index, True)
            for index in range(self.output_count):
                self._allocate(index, False)
        except BaseException:
            for _ in range(3):
                self.close(suppress_errors=True)
                if self.closed:
                    break
            if not self.closed:
                _retain_candidate_runner(self)
            raise

    def _allocate(self, index: int, is_input: bool) -> None:
        if self.acl is None or self.desc is None:
            raise RuntimeError("candidate runner is not initialized")
        size_getter = (
            self.acl.mdl.get_input_size_by_index
            if is_input
            else self.acl.mdl.get_output_size_by_index
        )
        size = int(size_getter(self.desc, index))
        if size <= 0:
            raise ValueError(f"candidate allocation size is invalid: {size}")
        pointer = _acl_check(self.acl.rt.malloc(size, 0), "acl.rt.malloc")
        # Register immediately.  create_data_buffer/add_dataset_buffer can
        # fail after malloc, and the outer retryable cleanup must still know
        # about the device pointer.
        registration: dict[str, Any] = {
            "kind": "input" if is_input else "output",
            "pointer": pointer,
            "data_buffer": None,
            "size": size,
        }
        self.buffers.append(registration)
        data_buffer = self.acl.create_data_buffer(pointer, size)
        if data_buffer is None:
            raise RuntimeError("acl.create_data_buffer failed")
        registration["data_buffer"] = data_buffer
        dataset = self.input_dataset if is_input else self.output_dataset
        _acl_check(
            self.acl.mdl.add_dataset_buffer(dataset, data_buffer),
            "acl.mdl.add_dataset_buffer",
        )

    def run(self, values: list[np.ndarray]) -> list[np.ndarray]:
        if self.closed or self.closing:
            raise RuntimeError("candidate runner is closed")
        if self.acl is None:
            raise RuntimeError("candidate runner is not initialized")
        if len(values) != self.input_count:
            raise ValueError(
                f"candidate expects {self.input_count} inputs, got {len(values)}"
            )
        input_buffers = [item for item in self.buffers if item["kind"] == "input"]
        output_buffers = [item for item in self.buffers if item["kind"] == "output"]
        _acl_check(
            self.acl.rt.set_context(self.context), "acl.rt.set_context"
        )
        for value, buffer, dtype, shape in zip(
            values,
            input_buffers,
            self.input_dtypes,
            self.input_shapes,
        ):
            array = np.ascontiguousarray(value, dtype=dtype)
            if tuple(array.shape) != shape or array.nbytes != buffer["size"]:
                raise ValueError(
                    f"candidate input contract mismatch: {array.shape} != {shape}"
                )
            pointer = self.acl.util.numpy_to_ptr(array)
            _acl_check(
                self.acl.rt.memcpy(
                    buffer["pointer"],
                    buffer["size"],
                    pointer,
                    array.nbytes,
                    int(getattr(self.acl, "ACL_MEMCPY_HOST_TO_DEVICE", 1)),
                ),
                "host_to_device",
            )
        _acl_check(
            self.acl.rt.set_context(self.context), "acl.rt.set_context"
        )
        started = time.perf_counter_ns()
        _acl_check(
            self.acl.mdl.execute(
                self.model_id,
                self.input_dataset,
                self.output_dataset,
            ),
            "acl.mdl.execute",
        )
        outputs: list[np.ndarray] = []
        for shape, dtype, buffer in zip(
            self.output_shapes,
            self.output_dtypes,
            output_buffers,
        ):
            value = np.empty(shape, dtype=dtype)
            pointer = self.acl.util.numpy_to_ptr(value)
            _acl_check(
                self.acl.rt.memcpy(
                    pointer,
                    value.nbytes,
                    buffer["pointer"],
                    buffer["size"],
                    int(getattr(self.acl, "ACL_MEMCPY_DEVICE_TO_HOST", 2)),
                ),
                "device_to_host",
            )
            outputs.append(value)
        self.last_inference_ms = (time.perf_counter_ns() - started) / 1e6
        return outputs

    def _cleanup_call(
        self,
        diagnostics: list[dict[str, Any]],
        phase: str,
        operation: Any,
        *args: Any,
    ) -> bool:
        event: dict[str, Any] = {"phase": phase}
        try:
            result = operation(*args)
            ret = _acl_result_code(result, none_is_success=True)
            event.update({"ok": ret == 0, "return_code": ret})
        except BaseException as exc:
            event.update(
                {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
            )
        diagnostics.append(event)
        return bool(event["ok"])

    def _destroy_dataset_group(
        self,
        diagnostics: list[dict[str, Any]],
        *,
        kind: str,
    ) -> bool:
        """Destroy all wrappers, then the dataset, then device pointers."""

        entries = [item for item in self.buffers if item["kind"] == kind]
        dataset_attr = "input_dataset" if kind == "input" else "output_dataset"
        dataset = getattr(self, dataset_attr)
        ready = True
        for entry in entries:
            data_buffer = entry.get("data_buffer")
            if data_buffer is None:
                continue
            if self._cleanup_call(
                diagnostics,
                f"destroy_{kind}_data_buffer",
                self.acl.destroy_data_buffer,
                data_buffer,
            ):
                entry["data_buffer"] = None
            else:
                ready = False
        if not ready:
            diagnostics.append(
                {
                    "phase": f"destroy_{kind}_dataset",
                    "ok": False,
                    "status": "blocked_by_live_data_buffer",
                }
            )
            return False
        if dataset is not None:
            if self._cleanup_call(
                diagnostics,
                f"destroy_{kind}_dataset",
                self.acl.mdl.destroy_dataset,
                dataset,
            ):
                setattr(self, dataset_attr, None)
            else:
                return False
        for entry in entries:
            pointer = entry.get("pointer")
            if pointer is None:
                continue
            if self._cleanup_call(
                diagnostics,
                f"free_{kind}_device_pointer",
                self.acl.rt.free,
                pointer,
            ):
                entry["pointer"] = None
            else:
                ready = False
        return ready

    def close(self, *, suppress_errors: bool = False) -> list[dict[str, Any]]:
        """Retryable cleanup with dependency ordering and ownership retention."""

        if self.closed:
            return []
        self.closing = True
        diagnostics: list[dict[str, Any]] = []
        cleanup_ready = True
        if self.context is not None:
            context_ok = self._cleanup_call(
                diagnostics,
                "set_context_before_cleanup",
                self.acl.rt.set_context,
                self.context,
            )
            sync = getattr(self.acl.rt, "synchronize_device", None)
            if context_ok and callable(sync):
                cleanup_ready = self._cleanup_call(
                    diagnostics,
                    "synchronize_device_before_cleanup",
                    sync,
                )
            elif not context_ok:
                cleanup_ready = False

        if cleanup_ready:
            input_ok = self._destroy_dataset_group(
                diagnostics, kind="input"
            )
            output_ok = self._destroy_dataset_group(
                diagnostics, kind="output"
            )
            cleanup_ready = input_ok and output_ok

        if cleanup_ready and self.desc is not None:
            if self._cleanup_call(
                diagnostics,
                "destroy_model_desc",
                self.acl.mdl.destroy_desc,
                self.desc,
            ):
                self.desc = None
            else:
                cleanup_ready = False
        if cleanup_ready and self.model_id is not None:
            if self._cleanup_call(
                diagnostics,
                "unload_model",
                self.acl.mdl.unload,
                self.model_id,
            ):
                self.model_id = None
            else:
                cleanup_ready = False
        if cleanup_ready and self.context is not None:
            if self._cleanup_call(
                diagnostics,
                "destroy_context",
                self.acl.rt.destroy_context,
                self.context,
            ):
                self.context = None
            else:
                cleanup_ready = False

        live = any(
            buffer.get("data_buffer") is not None
            or buffer.get("pointer") is not None
            for buffer in self.buffers
        ) or any(
            value is not None
            for value in (
                self.output_dataset,
                self.input_dataset,
                self.desc,
                self.model_id,
                self.context,
            )
        )
        if not live:
            self.closed = True
            self.closing = False
            if self._runtime_registered:
                _AclEnvironment.release_runner()
                self._runtime_registered = False
        else:
            self.closing = False
        failed = live or any(
            not item.get("ok", False) for item in diagnostics
        )
        if failed and not suppress_errors:
            raise RuntimeError("candidate ACL cleanup retained live resources")
        return diagnostics


_RETAINED_RUNNERS: dict[int, _CandidateRunner] = {}
_RETAINED_RUNNERS_LOCK = threading.RLock()
# Live palm-gate classifiers are loaded once and reused for each analysed
# camera frame.  They are distinct from failed-cleanup retention above: cached
# runners are healthy, serialised by the caller, and released at service stop.
_LIVE_CANDIDATE_RUNNERS: dict[str, _CandidateRunner] = {}
_LIVE_CANDIDATE_RUNNERS_LOCK = threading.RLock()


def _retain_candidate_runner(runner: _CandidateRunner) -> None:
    with _RETAINED_RUNNERS_LOCK:
        _RETAINED_RUNNERS[id(runner)] = runner


def _release_retained_runner(runner: _CandidateRunner) -> None:
    with _RETAINED_RUNNERS_LOCK:
        _RETAINED_RUNNERS.pop(id(runner), None)


def _close_candidate_runner(
    runner: _CandidateRunner,
    *,
    attempts: int = 3,
) -> dict[str, Any]:
    """Retry cleanup and retain failed ownership for process shutdown."""

    diagnostics: list[dict[str, Any]] = []
    for attempt in range(max(1, int(attempts))):
        try:
            diagnostics.extend(runner.close(suppress_errors=True))
        except BaseException as exc:
            diagnostics.append(
                {
                    "phase": "close_candidate_runner",
                    "attempt": attempt + 1,
                    "ok": False,
                    "error": f"{type(exc).__name__}: {exc}",
                }
            )
        if runner.closed:
            _release_retained_runner(runner)
            return {
                "ok": True,
                "attempts": attempt + 1,
                "diagnostics": diagnostics,
            }
    _retain_candidate_runner(runner)
    return {
        "ok": False,
        "attempts": max(1, int(attempts)),
        "diagnostics": diagnostics,
        "status": "retained_for_shutdown",
    }


def cleanup_candidate_runners(*, attempts: int = 3) -> dict[str, Any]:
    """Release cached live and failed candidate runners before ACL shutdown."""

    with _LIVE_CANDIDATE_RUNNERS_LOCK:
        live = list(_LIVE_CANDIDATE_RUNNERS.values())
        _LIVE_CANDIDATE_RUNNERS.clear()
    with _RETAINED_RUNNERS_LOCK:
        retained = list(_RETAINED_RUNNERS.values())
    runners = list({id(runner): runner for runner in [*live, *retained]}.values())
    failures: list[int] = []
    diagnostics: list[dict[str, Any]] = []
    for runner in runners:
        result = _close_candidate_runner(runner, attempts=attempts)
        diagnostics.append(
            {
                "runner": id(runner),
                "ok": result["ok"],
                "attempts": result["attempts"],
                "details": result.get("diagnostics", []),
            }
        )
        if not result["ok"]:
            failures.append(id(runner))
    with _RETAINED_RUNNERS_LOCK:
        remaining = len(_RETAINED_RUNNERS)
    return {
        "ok": not failures and remaining == 0,
        "status": "released" if not failures and remaining == 0 else "retained",
        "attempted": len(runners),
        "live_cached": len(live),
        "failed_runner_ids": failures,
        "remaining": remaining,
        "diagnostics": diagnostics,
    }


def _output_summary(spec: Mapping[str, Any], outputs: list[np.ndarray]) -> dict[str, Any]:
    finite = all(bool(np.all(np.isfinite(item))) for item in outputs)
    summary: dict[str, Any] = {
        "output_shapes": [list(item.shape) for item in outputs],
        "output_dtypes": [str(item.dtype) for item in outputs],
        "output_finite": finite,
    }
    kind = spec.get("output_kind")
    if kind == "logits":
        logits = outputs[0].reshape(-1).astype(np.float32)
        top = np.argsort(logits)[-5:][::-1]
        summary["top_k"] = [{"class_id": int(index), "logit": float(logits[index])} for index in top]
    elif kind == "theta":
        summary["theta"] = outputs[0].reshape(-1).astype(np.float32).tolist()
    elif kind == "embedding":
        vector = outputs[0].reshape(-1).astype(np.float32)
        summary["embedding_dim"] = int(vector.size)
        summary["embedding_l2_norm"] = float(np.linalg.norm(vector))
    elif kind == "binary_logits":
        logits = outputs[0].reshape(-1).astype(np.float32)
        if logits.size != 2:
            raise ValueError(
                f"binary_logits candidate output must contain 2 values, got {logits.size}"
            )
        shifted = logits - np.max(logits)
        probabilities = np.exp(shifted)
        probabilities /= np.sum(probabilities)
        summary["class_probabilities"] = [
            float(value) for value in probabilities
        ]
        summary["palm_probability"] = float(probabilities[0])
        summary["reject_probability"] = float(probabilities[1])
    elif kind == "embedding_pair":
        vectors = [item.reshape(-1).astype(np.float32) for item in outputs]
        summary["embedding_dims"] = [int(item.size) for item in vectors]
        if len(vectors) == 2 and np.linalg.norm(vectors[0]) > 0 and np.linalg.norm(vectors[1]) > 0:
            summary["cosine_similarity"] = float(np.dot(vectors[0], vectors[1]) / (np.linalg.norm(vectors[0]) * np.linalg.norm(vectors[1])))
    return summary


def run_live_candidate(candidate_id: str, image: np.ndarray) -> dict[str, Any]:
    """Run a cached single-image candidate for a serialised live camera frame.

    The live API holds its workbench execution lock while calling this function,
    so one runner never receives concurrent datasets.  Keeping its model and
    device buffers alive removes per-frame ACL load/unload overhead without
    changing the declared preprocessing or output contract.
    """

    with _RETAINED_RUNNERS_LOCK:
        retained_count = len(_RETAINED_RUNNERS)
    if retained_count:
        raise RuntimeError(
            f"{retained_count} candidate runner(s) retained after cleanup failure; "
            "new candidate execution is disabled until process restart"
        )
    spec = candidate_spec(candidate_id)
    if spec.get("input_kind") == "rgb_pair":
        raise ValueError("live candidate runner supports exactly one image input")
    artifact_status = candidate_asset_status(spec)
    path = verify_candidate_asset(spec)
    input_shape = tuple(int(item) for item in spec.get("input_shape") or ())
    if not input_shape:
        raise ValueError("candidate input shape is unavailable")
    values = [_preprocess(image, str(spec["input_kind"]), input_shape)]
    with _LIVE_CANDIDATE_RUNNERS_LOCK:
        runner = _LIVE_CANDIDATE_RUNNERS.get(candidate_id)
        if runner is None or runner.closed:
            runner = _CandidateRunner(path)
            actual_input_shapes = [tuple(shape) for shape in runner.input_shapes]
            if actual_input_shapes != [input_shape]:
                cleanup = _close_candidate_runner(runner, attempts=3)
                raise ValueError(
                    f"candidate input contract mismatch: manifest {[input_shape]}, "
                    f"OM {actual_input_shapes}; cleanup={cleanup['ok']}"
                )
            _LIVE_CANDIDATE_RUNNERS[candidate_id] = runner
        try:
            started = time.perf_counter_ns()
            outputs = runner.run(values)
            result = {
                "candidate_id": candidate_id,
                "display_name": spec["display_name"],
                "task_type": spec["task_type"],
                "modality": spec["modality"],
                "backend": "npu",
                "precision": artifact_status.get("precision") or "mixed_fp16",
                "tier": artifact_status.get("tier"),
                "om_path": artifact_status["path"],
                "om_bytes": artifact_status["bytes"],
                "om_sha256": artifact_status["sha256"],
                "input_shapes": [list(item.shape) for item in values],
                "inference_ms": float(runner.last_inference_ms),
                "total_ms": (time.perf_counter_ns() - started) / 1e6,
                "cached": True,
                **_output_summary(spec, outputs),
            }
            if not result["output_finite"]:
                raise ValueError("candidate output contains NaN or infinity")
            return result
        except BaseException:
            if _LIVE_CANDIDATE_RUNNERS.get(candidate_id) is runner:
                _LIVE_CANDIDATE_RUNNERS.pop(candidate_id, None)
            _close_candidate_runner(runner, attempts=3)
            raise


def run_candidate(candidate_id: str, image: np.ndarray, reference: np.ndarray | None = None) -> dict[str, Any]:
    with _RETAINED_RUNNERS_LOCK:
        retained_count = len(_RETAINED_RUNNERS)
    if retained_count:
        raise RuntimeError(
            f"{retained_count} candidate runner(s) retained after cleanup failure; "
            "new candidate execution is disabled until process restart"
        )
    spec = candidate_spec(candidate_id)
    artifact_status = candidate_asset_status(spec)
    path = verify_candidate_asset(spec)
    declared_shape = spec.get("input_shape")
    input_shapes = [tuple(int(item) for item in shape) for shape in declared_shape] if spec.get("input_kind") == "rgb_pair" else [tuple(int(item) for item in declared_shape)]
    values = [_preprocess(image, str(spec["input_kind"]).replace("_pair", ""), input_shapes[0])]
    if spec.get("input_kind") == "rgb_pair":
        values.append(_preprocess(reference if reference is not None else image, "rgb", input_shapes[1]))
    runner = _CandidateRunner(path)
    primary_error: BaseException | None = None
    result: dict[str, Any] | None = None
    try:
        actual_input_shapes = [tuple(shape) for shape in runner.input_shapes]
        if actual_input_shapes != input_shapes:
            raise ValueError(
                f"candidate input contract mismatch: manifest {input_shapes}, "
                f"OM {actual_input_shapes}"
            )
        started = time.perf_counter_ns()
        outputs = runner.run(values)
        result = {
            "candidate_id": candidate_id,
            "display_name": spec["display_name"],
            "task_type": spec["task_type"],
            "modality": spec["modality"],
            "backend": "npu",
            "precision": artifact_status.get("precision") or "mixed_fp16",
            "tier": artifact_status.get("tier"),
            "om_path": artifact_status["path"],
            "om_bytes": artifact_status["bytes"],
            "om_sha256": artifact_status["sha256"],
            "input_shapes": [list(item.shape) for item in values],
            "inference_ms": float(runner.last_inference_ms),
            "total_ms": (time.perf_counter_ns() - started) / 1e6,
            **_output_summary(spec, outputs),
        }
        if not result["output_finite"]:
            raise ValueError("candidate output contains NaN or infinity")
    except BaseException as exc:
        primary_error = exc
        raise
    finally:
        cleanup = _close_candidate_runner(runner, attempts=3)
        if primary_error is None and not cleanup["ok"]:
            raise RuntimeError(
                "candidate ACL cleanup failed after bounded retries; "
                "runner retained for process shutdown"
            )
    if result is None:
        raise RuntimeError("candidate runner produced no result")
    return result


__all__ = [
    "candidate_asset_status",
    "candidate_spec",
    "candidate_specs",
    "cleanup_candidate_runners",
    "run_candidate",
    "run_live_candidate",
    "verify_candidate_asset",
]
