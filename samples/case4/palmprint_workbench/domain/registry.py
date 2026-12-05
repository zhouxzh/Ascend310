"""Validated runtime and candidate model registries.

``models/registry.json`` is intentionally small: the ``models`` collection
contains only adapters that are part of the running service.  Additional
public checkpoints are kept in the optional ``candidate_manifest.json`` and
are exposed through :meth:`ModelRegistry.candidates` without changing the
runtime model list consumed by the API or UI.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
import hashlib
import json
import math
from pathlib import Path
import re
import subprocess
import threading
from typing import Any, Callable, Mapping
from urllib.parse import urlparse

from ..config import DEFAULT_THRESHOLD, MODEL_ASSET_ROOT, MODEL_DIR, REGISTRY_PATH, ROOT
from .candidates import validate_candidate_manifest_payload


_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]*$")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_IMMUTABLE_REVISION_RE = re.compile(r"^[0-9a-f]{40,64}$")
_BACKENDS = {"cpu", "npu"}

# Candidate adapters are intentionally narrower than the general candidate
# inventory.  They are only used by the offline benchmark path after a model
# was exported to the project's fixed Ascend input contract.
_OFFLINE_CANDIDATE_INPUT_SHAPE = (1, 1, 128, 128)
_OFFLINE_CANDIDATE_FEATURE_DIM = 512
_OFFLINE_CANDIDATE_INPUT_RANGES = {"zero_one", "nonzero_standardize"}
_NPU_PRECISION = "mixed_fp16"
_NPU_BACKEND = "npu"
_PRODUCTION_NPU_MODEL = "Ascend 310B4"
_PRODUCTION_COMPUTE_TIER = "8T"
_SUPPORTED_NPU_MODELS = {"Ascend 310B1", "Ascend 310B2", "Ascend 310B3", "Ascend 310B4"}
_SUPPORTED_COMPUTE_TIERS = {"8T", "20T"}
_NUMERIC_MIN_MEAN_COSINE = 0.999
_NUMERIC_MIN_MIN_COSINE = 0.995


@dataclass(frozen=True)
class CandidateReadiness:
    """Technical readiness result for one task-adapted candidate."""

    candidate_id: str
    known: bool
    ready: bool
    reasons: tuple[str, ...]

    @property
    def reason(self) -> str | None:
        return self.reasons[0] if self.reasons else None


@dataclass(frozen=True)
class BoardEnvironment:
    """Observed board identity, never merged from multiple evidence sources."""

    npu_model: str | None
    compute_tier: str | None
    evidence: str
    observed: bool
    cann_version: str | None = None


_BOARD_MODEL_PREFIXES = {
    "310B1": "Ascend 310B1",
    "310B2": "Ascend 310B2",
    "310B3": "Ascend 310B3",
    "310B4": "Ascend 310B4",
}
_DOCUMENTED_TIER_BY_MODEL = {
    "Ascend 310B1": "20T",
    "Ascend 310B4": "8T",
}


def _normalize_board_environment(value: Any) -> BoardEnvironment:
    if isinstance(value, BoardEnvironment):
        model = value.npu_model
        tier = value.compute_tier
        evidence = value.evidence
        observed = value.observed
        cann_version = value.cann_version
    elif isinstance(value, Mapping):
        model = value.get("npu_model") or value.get("soc")
        tier = value.get("compute_tier") or value.get("tier")
        evidence = str(value.get("evidence") or "injected")
        observed = value.get("observed", True)
        cann_version = value.get("cann_version")
    elif value is None:
        return BoardEnvironment(None, None, "unavailable", False)
    else:
        raise ValueError("board environment provider returned unsupported evidence")
    model_text = str(model or "").strip()
    if model_text in _BOARD_MODEL_PREFIXES:
        model_text = _BOARD_MODEL_PREFIXES[model_text]
    if model_text not in _SUPPORTED_NPU_MODELS:
        model_text = ""
    tier_text = str(tier or "").strip().upper()
    if tier_text not in _SUPPORTED_COMPUTE_TIERS:
        tier_text = ""
    return BoardEnvironment(
        npu_model=model_text or None,
        compute_tier=tier_text or None,
        evidence=str(evidence),
        observed=bool(observed),
        cann_version=str(cann_version).strip() if cann_version else None,
    )


def detect_board_environment(
    *,
    command_runner: Callable[..., Any] = subprocess.run,
) -> BoardEnvironment:
    """Read one SoC identity from this board's ``npu-smi info`` output.

    The 310B tier mapping is only applied for documented model/tier pairs.
    Mixed or missing output remains unknown instead of borrowing another
    board's evidence.
    """

    try:
        result = command_runner(
            ["npu-smi", "info"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.SubprocessError, ValueError):
        return BoardEnvironment(None, None, "npu-smi unavailable", False)
    output = "\n".join(
        part for part in (getattr(result, "stdout", ""), getattr(result, "stderr", "")) if part
    )
    models = {
        _BOARD_MODEL_PREFIXES[match]
        for match in re.findall(r"(?<![A-Za-z0-9])(310B[1-4])(?![A-Za-z0-9])", output)
    }
    if len(models) != 1:
        return BoardEnvironment(
            None,
            None,
            "npu-smi output has no unique Ascend 310B model",
            False,
        )
    model = next(iter(models))
    tier = _DOCUMENTED_TIER_BY_MODEL.get(model)
    if tier is None:
        return BoardEnvironment(
            model,
            None,
            "documented compute-tier mapping is unavailable",
            False,
        )
    cann_version = None
    version_file = Path("/usr/local/Ascend/ascend-toolkit/latest/version.cfg")
    try:
        version_text = version_file.read_text(encoding="utf-8")
    except OSError:
        version_text = ""
    version_match = re.search(
        r"^runtime_running_version=\[[^\]]*:([0-9][^\]\s]*)\]",
        version_text,
        flags=re.MULTILINE,
    )
    if version_match:
        cann_version = version_match.group(1).strip()
    return BoardEnvironment(
        model,
        tier,
        "npu-smi info",
        True,
        cann_version=cann_version,
    )


def _non_empty_string(value: Any, field: str) -> str:
    """Return a trimmed string or fail with a useful registry error."""
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be a non-empty string")
    return value.strip()


def _model_id(value: Any, field: str = "id") -> str:
    identifier = _non_empty_string(value, field)
    if not _ID_RE.fullmatch(identifier):
        raise ValueError(
            f"{field} must match ^[a-z0-9][a-z0-9_-]*$: {identifier!r}"
        )
    return identifier


def _input_shape(value: Any, field: str) -> tuple[int, ...]:
    if not isinstance(value, (list, tuple)) or not value:
        raise ValueError(f"{field} must be a non-empty list of positive integers")
    shape: list[int] = []
    for index, dimension in enumerate(value):
        if isinstance(dimension, bool) or not isinstance(dimension, int) or dimension <= 0:
            raise ValueError(f"{field}[{index}] must be a positive integer")
        shape.append(dimension)
    return tuple(shape)


def _feature_dim(value: Any, field: str) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValueError(f"{field} must be null or a positive integer")
    return value


def _sha256(value: Any, field: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or not _SHA256_RE.fullmatch(value):
        raise ValueError(f"{field} must be a lowercase SHA-256 string")
    return value


def _relative_asset_path(value: Any, field: str) -> Path:
    """Resolve a project-relative asset path and reject traversal.

    Asset paths are metadata, but they are later used by preparation and
    verification commands. Rejecting absolute and parent paths at load time
    keeps a malformed registry from making those commands operate outside the
    project directory. Both slash styles are checked because manifests are
    shared between Windows development machines and Linux boards.
    """
    relative = _non_empty_string(value, field)
    normalized = relative.replace("\\", "/")
    if normalized.startswith("/") or re.match(r"^[A-Za-z]:/", normalized):
        raise ValueError(f"{field} must be project-relative")
    if any(part in {"", ".", ".."} for part in normalized.split("/")):
        # Empty components are ambiguous (for example ``foo//bar``), and
        # parent components are unsafe. A single ``.`` is unnecessary too.
        raise ValueError(f"{field} must not contain empty or traversal components")
    candidate = Path(normalized)
    resolved = (MODEL_ASSET_ROOT / candidate).resolve()
    root = MODEL_ASSET_ROOT.resolve()
    try:
        resolved.relative_to(root)
    except ValueError as exc:
        raise ValueError(f"{field} resolves outside the model asset root") from exc
    return resolved


def _asset_display_path(path: Path) -> str:
    """Format an asset path without assuming it lives below the source root."""

    try:
        return str(path.relative_to(MODEL_ASSET_ROOT))
    except ValueError:
        return str(path)


def _validate_optional_paths(item: Mapping[str, Any], label: str) -> None:
    for key in (
        "reference_onnx",
        "checkpoint",
        "library",
        "conversion_only_marker",
    ):
        if item.get(key) is not None:
            _relative_asset_path(item[key], f"{label}.{key}")
    om_models = item.get("om_models", {})
    if om_models is None:
        return
    if not isinstance(om_models, Mapping):
        raise ValueError(f"{label}.om_models must be an object")
    for precision, value in om_models.items():
        _non_empty_string(precision, f"{label}.om_models key")
        _relative_asset_path(value, f"{label}.om_models.{precision}")




@dataclass(frozen=True)
class ModelSpec:
    id: str
    display_name: str
    kind: str
    license: str
    research_only: bool
    source: str
    revision: str
    input_shape: tuple[int, ...]
    input_range: str
    feature_dim: int | None
    metric: str
    raw: dict[str, Any]

    def path(self, key: str) -> Path | None:
        value = self.raw.get(key)
        return _relative_asset_path(value, f"models[{self.id}].{key}") if value else None

    def om_path(self, precision: str) -> Path | None:
        value = self.raw.get("om_models", {}).get(precision)
        return (
            _relative_asset_path(value, f"models[{self.id}].om_models.{precision}")
            if value
            else None
        )


def _candidate_conversion(candidate: "CandidateSpec") -> Mapping[str, Any]:
    value = candidate.raw.get("conversion")
    return value if isinstance(value, Mapping) else {}


def _candidate_artifact_by_tier(
    candidate: "CandidateSpec", precision: str, tier: str | None
) -> Mapping[str, Any]:
    conversion = _candidate_conversion(candidate)
    artifacts = conversion.get("om_artifacts_by_tier")
    if tier and isinstance(artifacts, Mapping):
        tiers = artifacts.get(tier) or artifacts.get(tier.lower())
        if isinstance(tiers, Mapping) and isinstance(tiers.get(precision), Mapping):
            return tiers[precision]
    return {}


def _candidate_om_value(
    candidate: "CandidateSpec", precision: str, tier: str | None
) -> str | None:
    artifact = _candidate_artifact_by_tier(candidate, precision, tier)
    if isinstance(artifact.get("path"), str):
        return artifact["path"]
    conversion = _candidate_conversion(candidate)
    om_paths = conversion.get("om_paths")
    if isinstance(om_paths, Mapping) and isinstance(om_paths.get(precision), str):
        return str(om_paths[precision])
    return None


@dataclass(frozen=True)
class CandidateSpec:
    """Metadata for a public or locally downloaded candidate.

    Candidates are deliberately separate from :class:`ModelSpec`. A
    checkpoint can be audited and queued for ONNX/OM conversion without being
    advertised as a selectable runtime backend before that conversion passes
    its numerical and hardware gates.
    """

    id: str
    display_name: str
    family: str
    kind: str
    modality: str
    task: str
    comparison_scope: str
    license: str
    research_only: bool
    source: str
    revision: str
    input_shape: tuple[int, ...] | None
    input_range: str
    feature_dim: int | None
    metric: str
    weight_status: str
    npu_status: str
    available_backends: tuple[str, ...]
    checkpoint: str | None
    checkpoint_sha256: str | None
    checkpoint_size_bytes: int | None
    raw: dict[str, Any]

    @property
    def reproducible(self) -> bool:
        return bool(_IMMUTABLE_REVISION_RE.fullmatch(self.revision.strip().lower()))

    @property
    def reproducibility_reason(self) -> str | None:
        return None if self.reproducible else "mutable source revision"

    @property
    def weights_status(self) -> str:
        """Compatibility alias matching the manifest terminology."""
        return self.weight_status

    @property
    def checkpoint_verified(self) -> bool:
        return self.weight_status in {"local_verified", "verified_download"}

    @property
    def checkpoint_path(self) -> Path | None:
        """Absolute project path for the declared local checkpoint, if any."""
        return self.path("checkpoint")

    @property
    def sha256(self) -> str | None:
        """Short alias used by asset-audit callers."""
        return self.checkpoint_sha256

    @property
    def size_bytes(self) -> int | None:
        return self.checkpoint_size_bytes

    @property
    def has_local_checkpoint(self) -> bool:
        path = self.path("checkpoint")
        return bool(path and path.is_file())

    def path(self, key: str) -> Path | None:
        value = self.raw.get(key)
        if value is None and key == "checkpoint":
            value = self.checkpoint
        if value is None and key == "onnx_model":
            conversion = self.raw.get("conversion", {})
            if isinstance(conversion, Mapping):
                value = conversion.get("onnx_path")
        if value is None and key == "conversion_marker":
            conversion = self.raw.get("conversion", {})
            if isinstance(conversion, Mapping):
                value = conversion.get("marker_path")
        if value is None:
            # Candidate manifests store local files under weights.artifacts.
            value = _first_artifact_value(self.raw, key)
        return _relative_asset_path(value, f"candidates[{self.id}].{key}") if value else None

    def om_path(self, precision: str) -> Path | None:
        om_models = self.raw.get("om_models", {})
        if not om_models:
            conversion = self.raw.get("conversion", {})
            if isinstance(conversion, Mapping):
                om_models = conversion.get("om_paths", {})
        if not isinstance(om_models, Mapping):
            raise ValueError(f"candidates[{self.id}].om_models must be an object")
        value = om_models.get(precision)
        return (
            _relative_asset_path(
                value, f"candidates[{self.id}].om_models.{precision}"
            )
            if value
            else None
        )


def _first_artifact_value(item: Mapping[str, Any], key: str) -> Any:
    weights = item.get("weights")
    if not isinstance(weights, Mapping):
        return None
    artifacts = weights.get("artifacts", [])
    if not isinstance(artifacts, list):
        return None
    for artifact in artifacts:
        if not isinstance(artifact, Mapping):
            continue
        if key == "checkpoint" and artifact.get("local_path"):
            return artifact["local_path"]
        if key in artifact and artifact.get(key) is not None:
            return artifact[key]
    return None


def _parse_contract_shape(contract: Any, field: str) -> tuple[int, ...] | None:
    if isinstance(contract, str):
        match = re.search(r"\[(\s*\d+(?:\s*,\s*\d+)*)\]", contract)
        if match:
            return _input_shape(
                [int(part.strip()) for part in match.group(1).split(",")], field
            )
        pair = re.search(r"(\d+)\s*[xX]\s*(\d+)", contract)
        if pair:
            return _input_shape([int(pair.group(1)), int(pair.group(2))], field)
    # Some audited candidates (for example a third-party MATLAB checkpoint)
    # intentionally do not publish their tensor contract. Keep those entries
    # visible for audit, but represent the contract as unknown rather than
    # inventing a shape that could make an exporter unsafe.
    return None


def _parse_candidate(item: Mapping[str, Any], index: int) -> CandidateSpec:
    label = f"candidates[{index}]"
    if not isinstance(item, Mapping):
        raise ValueError(f"{label} must be an object")

    identifier = _model_id(item.get("id"), f"{label}.id")
    display_name = _non_empty_string(item.get("display_name"), f"{label}.display_name")
    family = _non_empty_string(item.get("family", item.get("kind", "candidate")), f"{label}.family")
    kind_value = item.get("kind")
    if kind_value is None:
        task_hint = str(item.get("task", "embedding")).lower()
        if "code" in task_hint:
            kind_value = "code"
        elif "classifier" in task_hint:
            kind_value = "classifier"
        elif "embedding" in task_hint or "feature" in task_hint:
            kind_value = "embedding"
        else:
            kind_value = "candidate"
    kind = _non_empty_string(kind_value, f"{label}.kind")
    modality = _non_empty_string(item.get("modality", "palmprint"), f"{label}.modality")
    task = _non_empty_string(item.get("task", kind), f"{label}.task")
    comparison_scope = _non_empty_string(
        item.get("comparison_scope", "audit_only"), f"{label}.comparison_scope"
    )

    source_info = item.get("source")
    if isinstance(source_info, Mapping):
        source = _non_empty_string(source_info.get("url"), f"{label}.source.url")
        revision_value = source_info.get("revision", item.get("revision"))
    else:
        source = _non_empty_string(source_info, f"{label}.source")
        revision_value = item.get("revision")
    revision = _non_empty_string(revision_value, f"{label}.revision")

    license_info = item.get("license")
    if isinstance(license_info, Mapping):
        license_value = license_info.get("spdx")
    else:
        license_value = license_info
    license_name = _non_empty_string(license_value, f"{label}.license")

    contract = item.get("input_contract")
    shape_value = item.get("input_shape")
    shape: tuple[int, ...] | None = (
        _input_shape(shape_value, f"{label}.input_shape")
        if shape_value is not None
        else _parse_contract_shape(contract, f"{label}.input_contract")
    )
    range_value = item.get("input_range")
    if range_value is None:
        contract_text = str(contract or "").lower()
        if "nonzero" in contract_text or "standard" in contract_text:
            range_value = "nonzero_standardize"
        elif "[0,1]" in contract_text or "zero_one" in contract_text:
            range_value = "zero_one"
        elif "uint8" in contract_text:
            range_value = "uint8"
        else:
            range_value = "unspecified"
    input_range = _non_empty_string(range_value, f"{label}.input_range")

    output_contract = str(item.get("output_contract", ""))
    feature_value = item.get("feature_dim")
    if feature_value is None:
        feature_match = re.search(r"(\d+)\s*[- ]?D", output_contract, flags=re.IGNORECASE)
        feature_value = int(feature_match.group(1)) if feature_match else None
    feature_dim = _feature_dim(feature_value, f"{label}.feature_dim")
    metric_value = item.get("metric")
    if metric_value is None:
        metric_value = "edcc" if "edcc" in output_contract.lower() else "cosine"
    metric = _non_empty_string(metric_value, f"{label}.metric")

    weights = item.get("weights", {})
    if weights is None:
        weights = {}
    if not isinstance(weights, Mapping):
        raise ValueError(f"{label}.weights must be an object")
    weight_status = item.get("weight_status", weights.get("availability", "unknown"))
    weight_status = _non_empty_string(weight_status, f"{label}.weight_status")

    npu_status = _non_empty_string(item.get("npu_status", "unknown"), f"{label}.npu_status")
    available_value = item.get("available_backends")
    if available_value is None:
        if npu_status == "om_ready":
            available_value = ["npu"]
        elif npu_status == "not_applicable" and kind.lower() == "code":
            available_value = ["cpu"]
        else:
            available_value = []
    if not isinstance(available_value, (list, tuple)):
        raise ValueError(f"{label}.available_backends must be a list")
    backends: list[str] = []
    for backend in available_value:
        backend_name = _non_empty_string(backend, f"{label}.available_backends item")
        if backend_name not in _BACKENDS:
            raise ValueError(
                f"{label}.available_backends contains unsupported backend: {backend_name}"
            )
        if backend_name not in backends:
            backends.append(backend_name)

    checkpoint = item.get("checkpoint") or _first_artifact_value(item, "checkpoint")
    if checkpoint is not None:
        checkpoint = _non_empty_string(checkpoint, f"{label}.checkpoint")
        _relative_asset_path(checkpoint, f"{label}.checkpoint")
    sha_value = item.get("checkpoint_sha256") or _first_artifact_value(item, "sha256")
    checkpoint_sha = _sha256(sha_value, f"{label}.checkpoint_sha256")
    size_value = item.get("checkpoint_size_bytes")
    if size_value is None:
        size_value = _first_artifact_value(item, "bytes")
    if size_value is not None and (
        isinstance(size_value, bool) or not isinstance(size_value, int) or size_value <= 0
    ):
        raise ValueError(f"{label}.checkpoint_size_bytes must be a positive integer or null")

    if item.get("om_models") is not None:
        _validate_optional_paths(item, label)
    conversion = item.get("conversion")
    if conversion is not None:
        if not isinstance(conversion, Mapping):
            raise ValueError(f"{label}.conversion must be an object")
        onnx_path = conversion.get("onnx_path")
        marker_path = conversion.get("marker_path")
        if onnx_path is not None:
            _relative_asset_path(onnx_path, f"{label}.conversion.onnx_path")
        if marker_path is not None:
            _relative_asset_path(marker_path, f"{label}.conversion.marker_path")
        om_paths = conversion.get("om_paths", {})
        if not isinstance(om_paths, Mapping):
            raise ValueError(f"{label}.conversion.om_paths must be an object")
        for precision, value in om_paths.items():
            _non_empty_string(precision, f"{label}.conversion.om_paths key")
            _relative_asset_path(value, f"{label}.conversion.om_paths.{precision}")
    research_only = bool(item.get("research_only", True))
    return CandidateSpec(
        id=identifier,
        display_name=display_name,
        family=family,
        kind=kind,
        modality=modality,
        task=task,
        comparison_scope=comparison_scope,
        license=license_name,
        research_only=research_only,
        source=source,
        revision=revision,
        input_shape=shape,
        input_range=input_range,
        feature_dim=feature_dim,
        metric=metric,
        weight_status=weight_status,
        npu_status=npu_status,
        available_backends=tuple(backends),
        checkpoint=checkpoint,
        checkpoint_sha256=checkpoint_sha,
        checkpoint_size_bytes=size_value,
        raw=dict(item),
    )


_RUNTIME_CANDIDATE_REQUIRED = {
    "id",
    "display_name",
    "task_type",
    "modality",
    "input_kind",
    "input_shape",
    "output_kind",
    "om_path",
    "bytes",
    "sha256",
    "provenance",
    "license",
    "audit",
    "execution",
}


def _candidate_https_url(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    parsed = urlparse(value)
    return parsed.scheme == "https" and bool(parsed.netloc)


def _candidate_shape(value: Any) -> bool:
    if isinstance(value, list) and value and all(
        isinstance(item, list) for item in value
    ):
        return all(_candidate_shape(item) for item in value)
    return bool(
        isinstance(value, list)
        and value
        and all(
            isinstance(item, int) and not isinstance(item, bool) and item > 0
            for item in value
        )
    )


def validate_runtime_candidate_manifest_payload(
    payload: Mapping[str, Any],
) -> list[str]:
    """Validate entries before the board runtime may load an OM.

    This is deliberately stricter than the inventory manifest: execution
    requires reproducible provenance, explicit licence terms, completed audit
    evidence, and a clean mixed-FP16 NPU run for the declared board tier.
    """

    errors: list[str] = []
    if payload.get("schema_version") != 1:
        errors.append("schema_version must be 1")
    models = payload.get("models")
    if not isinstance(models, list) or not models:
        return errors + ["models must be a non-empty list"]
    seen: set[str] = set()
    for index, raw in enumerate(models):
        label = f"models[{index}]"
        if not isinstance(raw, Mapping):
            errors.append(f"{label} must be an object")
            continue
        missing = sorted(_RUNTIME_CANDIDATE_REQUIRED - raw.keys())
        if missing:
            errors.append(f"{label} missing required keys: {', '.join(missing)}")
            continue
        candidate_id = raw.get("id")
        if not isinstance(candidate_id, str) or not _ID_RE.fullmatch(candidate_id):
            errors.append(f"{label}.id must be a safe model id")
        elif candidate_id in seen:
            errors.append(f"duplicate runtime candidate id: {candidate_id}")
        else:
            seen.add(candidate_id)
        for key in ("display_name", "task_type", "modality", "input_kind", "output_kind"):
            if not isinstance(raw.get(key), str) or not str(raw.get(key)).strip():
                errors.append(f"{label}.{key} must be a non-empty string")
        if not _candidate_shape(raw.get("input_shape")):
            errors.append(f"{label}.input_shape must contain positive integer dimensions")
        path = raw.get("om_path")
        if not isinstance(path, str) or not _is_runtime_om_path(path):
            errors.append(f"{label}.om_path must be a safe models/om project path")
        size = raw.get("bytes")
        if isinstance(size, bool) or not isinstance(size, int) or size <= 0:
            errors.append(f"{label}.bytes must be a positive integer")
        if not isinstance(raw.get("sha256"), str) or not _SHA256_RE.fullmatch(
            raw["sha256"]
        ):
            errors.append(f"{label}.sha256 must be lowercase SHA-256")

        provenance = raw.get("provenance")
        if not isinstance(provenance, Mapping):
            errors.append(f"{label}.provenance must be an object")
        else:
            if not _candidate_https_url(provenance.get("source_url")):
                errors.append(f"{label}.provenance.source_url must be an HTTPS URL")
            revision = str(provenance.get("revision") or "").strip().lower()
            if not _IMMUTABLE_REVISION_RE.fullmatch(revision):
                errors.append(
                    f"{label}.provenance.revision must be an immutable commit hash"
                )
            if provenance.get("artifact_sha256") != raw.get("sha256"):
                errors.append(
                    f"{label}.provenance.artifact_sha256 must match the OM SHA-256"
                )

        license_info = raw.get("license")
        if not isinstance(license_info, Mapping):
            errors.append(f"{label}.license must be an object")
        else:
            for key in ("spdx", "usage", "redistribution"):
                if not isinstance(license_info.get(key), str) or not license_info[
                    key
                ].strip():
                    errors.append(f"{label}.license.{key} must be a non-empty string")

        audit = raw.get("audit")
        if not isinstance(audit, Mapping):
            errors.append(f"{label}.audit must be an object")
        else:
            if audit.get("status") != "passed":
                errors.append(f"{label}.audit.status must be passed")
            if audit.get("artifact_verified") is not True:
                errors.append(f"{label}.audit.artifact_verified must be true")
            if audit.get("contract_verified") is not True:
                errors.append(f"{label}.audit.contract_verified must be true")
            if not isinstance(audit.get("evidence_sha256"), str) or not _SHA256_RE.fullmatch(
                audit["evidence_sha256"]
            ):
                errors.append(f"{label}.audit.evidence_sha256 must be lowercase SHA-256")

        execution = raw.get("execution")
        if not isinstance(execution, Mapping):
            errors.append(f"{label}.execution must be an object")
        else:
            if execution.get("status") != "passed":
                errors.append(f"{label}.execution.status must be passed")
            if execution.get("backend") != "npu":
                errors.append(f"{label}.execution.backend must be npu")
            if execution.get("precision") != "mixed_fp16":
                errors.append(f"{label}.execution.precision must be mixed_fp16")
            if execution.get("return_code") != 0:
                errors.append(f"{label}.execution.return_code must be 0")
            if execution.get("clean_exit") is not True:
                errors.append(f"{label}.execution.clean_exit must be true")
            if execution.get("npu_model") not in _SUPPORTED_NPU_MODELS:
                errors.append(f"{label}.execution.npu_model must be an Ascend 310B model")
            if execution.get("compute_tier") not in _SUPPORTED_COMPUTE_TIERS:
                errors.append(f"{label}.execution.compute_tier must be 8T or 20T")
    return errors


def _is_runtime_om_path(value: str) -> bool:
    normalized = value.replace("\\", "/")
    if normalized.startswith("/") or re.match(r"^[A-Za-z]:/", normalized):
        return False
    if not normalized.startswith("models/om/"):
        return False
    return all(part not in {"", ".", ".."} for part in normalized.split("/"))


def load_runtime_candidate_manifest(
    path: Path = ROOT / "candidate_runtime_manifest.json",
) -> dict[str, Any]:
    """Load a strictly admitted runtime-candidate manifest or fail closed."""

    try:
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"Unable to read runtime candidate manifest {path}: {exc}") from exc
    if not isinstance(payload, Mapping):
        raise ValueError("Runtime candidate manifest must be an object")
    errors = validate_runtime_candidate_manifest_payload(payload)
    if errors:
        raise ValueError(
            "Invalid runtime candidate manifest:\n- " + "\n- ".join(errors)
        )
    return dict(payload)


def runtime_candidate_entry(
    payload: Mapping[str, Any],
    candidate_id: str,
    *,
    board_environment: BoardEnvironment | Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Return one runtime-ready entry after optional exact board comparison."""

    errors = validate_runtime_candidate_manifest_payload(payload)
    if errors:
        raise ValueError(
            "Invalid runtime candidate manifest:\n- " + "\n- ".join(errors)
        )
    selected = next(
        (dict(item) for item in payload["models"] if item.get("id") == candidate_id),
        None,
    )
    if selected is None:
        raise KeyError(f"Unknown runtime candidate: {candidate_id}")
    if board_environment is not None:
        observed = _normalize_board_environment(board_environment)
        execution = selected["execution"]
        if (
            not observed.observed
            or observed.npu_model != execution["npu_model"]
            or observed.compute_tier != execution["compute_tier"]
        ):
            raise PermissionError(
                f"Runtime candidate {candidate_id} board evidence mismatch: "
                f"declared={execution['npu_model']}/{execution['compute_tier']}, "
                f"observed={observed.npu_model}/{observed.compute_tier}"
            )
    return selected


def _runtime_asset_metadata(
    item: Mapping[str, Any],
    name: str,
    label: str,
) -> Mapping[str, Any]:
    assets = item.get("assets")
    if not isinstance(assets, Mapping):
        raise ValueError(f"{label}.assets must be an object")
    asset = assets.get(name)
    if not isinstance(asset, Mapping):
        raise ValueError(f"{label}.assets.{name} must be an object")
    path_value = asset.get("path")
    _relative_asset_path(path_value, f"{label}.assets.{name}.path")
    size = asset.get("bytes")
    if isinstance(size, bool) or not isinstance(size, int) or size <= 0:
        raise ValueError(f"{label}.assets.{name}.bytes must be a positive integer")
    _sha256(asset.get("sha256"), f"{label}.assets.{name}.sha256")
    return asset


def _validate_runtime_model(item: Mapping[str, Any], label: str) -> None:
    """Validate the technical contract required to run a teaching model."""

    if item.get("kind") != "embedding":
        raise ValueError(f"{label}.kind must be embedding for the embedding runner")
    if item.get("backend") != _NPU_BACKEND:
        raise ValueError(f"{label}.backend must be {_NPU_BACKEND}")
    if item.get("precision") != _NPU_PRECISION:
        raise ValueError(f"{label}.precision must be {_NPU_PRECISION}")
    if item.get("metric") != "cosine":
        raise ValueError(f"{label}.metric must be cosine")

    om_models = item.get("om_models")
    if not isinstance(om_models, Mapping) or _NPU_PRECISION not in om_models:
        raise ValueError(f"{label}.om_models must declare {_NPU_PRECISION}")
    mixed = _runtime_asset_metadata(item, "mixed_fp16_om", label)
    if mixed.get("path") != om_models.get(_NPU_PRECISION):
        raise ValueError(
            f"{label}.assets.mixed_fp16_om.path must match om_models.{_NPU_PRECISION}"
        )
    reference_path = item.get("reference_onnx")
    if reference_path is not None:
        reference = _runtime_asset_metadata(item, "reference_onnx", label)
        if reference.get("path") != reference_path:
            raise ValueError(
                f"{label}.assets.reference_onnx.path must match reference_onnx"
            )

    calibration = item.get("calibration")
    if calibration is None:
        return
    if not isinstance(calibration, Mapping):
        raise ValueError(f"{label}.calibration must be an object when present")
    _non_empty_string(calibration.get("dataset"), f"{label}.calibration.dataset")
    _non_empty_string(calibration.get("protocol"), f"{label}.calibration.protocol")
    if calibration.get("metric") != item.get("metric"):
        raise ValueError(f"{label}.calibration.metric must match model metric")
    threshold = calibration.get("threshold")
    if (
        isinstance(threshold, bool)
        or not isinstance(threshold, (int, float))
        or not math.isfinite(float(threshold))
        or not 0.0 <= float(threshold) <= 1.0
    ):
        raise ValueError(f"{label}.calibration.threshold must be between 0 and 1")


def _parse_model(
    item: Mapping[str, Any],
    index: int,
    *,
    collection: str = "models",
    runtime: bool = False,
) -> ModelSpec:
    label = f"{collection}[{index}]"
    if not isinstance(item, Mapping):
        raise ValueError(f"{label} must be an object")
    identifier = _model_id(item.get("id"), f"{label}.id")
    display_name = _non_empty_string(item.get("display_name"), f"{label}.display_name")
    kind = _non_empty_string(item.get("kind"), f"{label}.kind")
    license_name = _non_empty_string(item.get("license"), f"{label}.license")
    source = _non_empty_string(item.get("source"), f"{label}.source")
    revision = _non_empty_string(item.get("revision"), f"{label}.revision")
    shape = _input_shape(item.get("input_shape"), f"{label}.input_shape")
    input_range = _non_empty_string(item.get("input_range"), f"{label}.input_range")
    feature_dim = _feature_dim(item.get("feature_dim"), f"{label}.feature_dim")
    metric = _non_empty_string(item.get("metric"), f"{label}.metric")
    _validate_optional_paths(item, label)
    if runtime:
        _validate_runtime_model(item, label)
    return ModelSpec(
        id=identifier,
        display_name=display_name,
        kind=kind,
        license=license_name,
        research_only=bool(item.get("research_only", False)),
        source=source,
        revision=revision,
        input_shape=shape,
        input_range=input_range,
        feature_dim=feature_dim,
        metric=metric,
        raw=dict(item),
    )


class ModelRegistry:
    """Load runtime models and optional conversion candidates.

    ``candidate_path`` is useful for tests and for tooling that receives a
    detached manifest. In normal operation the path declared by
    ``candidate_registry`` in ``models/registry.json`` is used; if it is not
    declared, the conventional project-root ``candidate_manifest.json`` is
    discovered for backwards compatibility.
    """

    def __init__(
        self,
        path: Path = REGISTRY_PATH,
        candidate_path: Path | None = None,
        *,
        board_environment_provider: Callable[[], BoardEnvironment | Mapping[str, Any] | None]
        | None = None,
    ) -> None:
        path = Path(path)
        self._board_environment_provider = (
            board_environment_provider or detect_board_environment
        )
        self._board_environment_cache: BoardEnvironment | None = None
        self._board_environment_lock = threading.RLock()
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ValueError(f"Unable to read model registry {path}: {exc}") from exc
        if not isinstance(payload, Mapping) or payload.get("schema_version") not in {1, 2}:
            raise ValueError("Unsupported model catalog schema")

        self._models: dict[str, ModelSpec] = {}
        model_items = payload.get("models", [])
        if not isinstance(model_items, list):
            raise ValueError("models must be a list")
        for index, item in enumerate(model_items):
            spec = _parse_model(item, index, runtime=True)
            if spec.id in self._models:
                raise ValueError(f"Duplicate model id: {spec.id}")
            self._models[spec.id] = spec

        self._offline_models: dict[str, ModelSpec] = {}
        offline_items = payload.get("offline_models", [])
        if not isinstance(offline_items, list):
            raise ValueError("offline_models must be a list")
        for index, item in enumerate(offline_items):
            spec = _parse_model(
                item,
                index,
                collection="offline_models",
            )
            if spec.id in self._models or spec.id in self._offline_models:
                raise ValueError(f"Duplicate runtime/offline model id: {spec.id}")
            self._offline_models[spec.id] = spec

        self._asset_cache: dict[tuple[str, int, int], str] = {}
        self._asset_cache_lock = threading.RLock()

        self._candidates: dict[str, CandidateSpec] = {}
        if "candidates" in payload:
            candidate_items = payload.get("candidates")
            if not isinstance(candidate_items, list):
                raise ValueError("candidates must be a list")
            self._validate_candidate_payload(candidate_items)
        else:
            candidate_items = self._load_external_candidates(payload, path, candidate_path)
        for index, item in enumerate(candidate_items):
            spec = _parse_candidate(item, index)
            if spec.id in self._candidates:
                raise ValueError(f"Duplicate candidate id: {spec.id}")
            self._candidates[spec.id] = spec

        configured_runtime_ids = payload.get("runtime_candidate_ids")
        if configured_runtime_ids is None:
            self._runtime_candidate_ids = tuple(self._candidates)
        else:
            if not isinstance(configured_runtime_ids, list):
                raise ValueError("runtime_candidate_ids must be a list")
            runtime_ids: list[str] = []
            for index, candidate_id in enumerate(configured_runtime_ids):
                identifier = _model_id(candidate_id, f"runtime_candidate_ids[{index}]")
                if identifier in runtime_ids:
                    raise ValueError(f"Duplicate runtime candidate id: {identifier}")
                if self._candidates and identifier not in self._candidates:
                    raise ValueError(
                        f"runtime_candidate_ids references unknown candidate: {identifier}"
                    )
                runtime_ids.append(identifier)
            self._runtime_candidate_ids = tuple(
                identifier for identifier in runtime_ids if identifier in self._candidates
            )

        for candidate_id in self._runtime_candidate_ids:
            if candidate_id in self._models:
                raise ValueError(
                    "runtime_candidate_ids collides with a runtime model id: "
                    f"{candidate_id}"
                )

    @staticmethod
    def _validate_candidate_payload(candidates: list[Any]) -> None:
        errors = validate_candidate_manifest_payload(
            {"schema_version": 1, "candidates": candidates}
        )
        if errors:
            raise ValueError(
                "Invalid candidate manifest:\n- " + "\n- ".join(errors)
            )

    @staticmethod
    def _load_external_candidates(
        payload: Mapping[str, Any], registry_path: Path, candidate_path: Path | None
    ) -> list[Mapping[str, Any]]:
        explicit_candidate_path = candidate_path is not None
        if candidate_path is None:
            declared = payload.get("candidate_registry", payload.get("candidate_manifest"))
            if declared:
                # Registry references are always project-relative. External
                # model bundles may put metadata beside the repository
                # candidate manifest instead of at the asset-root top level.
                candidate_path = _relative_asset_path(declared, "candidate_registry")
                if not candidate_path.exists():
                    normalized = str(declared).replace("\\", "/")
                    nested = (MODEL_DIR / normalized).resolve()
                    try:
                        nested.relative_to(MODEL_ASSET_ROOT.resolve())
                    except ValueError as exc:
                        raise ValueError(
                            "candidate_registry must remain inside MODEL_ASSET_ROOT"
                        ) from exc
                    candidate_path = nested
            elif registry_path.resolve() == REGISTRY_PATH.resolve():
                candidate_path = ROOT / "candidate_manifest.json"
        if candidate_path is None or not Path(candidate_path).exists():
            try:
                registry_path.resolve().relative_to(MODEL_ASSET_ROOT.resolve())
                external_asset_registry = (
                    not explicit_candidate_path
                    and MODEL_ASSET_ROOT.resolve() != ROOT.resolve()
                )
            except ValueError:
                external_asset_registry = False
            release_candidates = ROOT / "candidate_manifest.json"
            if external_asset_registry and release_candidates.is_file():
                candidate_path = release_candidates
            else:
                return []
        candidate_file = Path(candidate_path)
        try:
            candidate_payload = json.loads(candidate_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ValueError(f"Unable to read candidate registry {candidate_file}: {exc}") from exc
        if not isinstance(candidate_payload, Mapping):
            raise ValueError("Candidate registry must be an object")
        candidates = candidate_payload.get("candidates", [])
        if not isinstance(candidates, list):
            raise ValueError("Candidate registry candidates must be a list")
        errors = validate_candidate_manifest_payload(candidate_payload)
        if errors:
            raise ValueError(
                f"Invalid candidate manifest {candidate_file}:\n- "
                + "\n- ".join(errors)
            )
        return candidates

    def get_runtime(self, model_id: str) -> ModelSpec:
        """Resolve a teaching model by task adapter, not by test results."""

        if model_id in self._models:
            return self._models[model_id]
        if model_id in self._runtime_candidate_ids:
            return self._candidate_embedding_spec(model_id, runtime=True)
        raise KeyError(f"Unknown teaching model: {model_id}")

    def get_offline_model(self, model_id: str) -> ModelSpec:
        """Resolve a legacy CPU/conversion model for explicit offline tooling."""

        try:
            return self._offline_models[model_id]
        except KeyError as exc:
            raise KeyError(f"Unknown offline model: {model_id}") from exc

    def get(self, model_id: str) -> ModelSpec:
        """Compatibility resolver; serving code calls ``get_runtime``.

        Existing export and benchmark commands predate the runtime/offline
        split. Keeping this method avoids breaking those explicit CLIs, while
        FastAPI and Workbench serving paths use the strict resolver.
        """

        try:
            return self.get_runtime(model_id)
        except KeyError:
            return self.get_offline_model(model_id)

    def all(self) -> list[ModelSpec]:
        """Return every task-adapted model available to the teaching catalog.

        Quality observations are deliberately not consulted here. A model with
        failed numerical or dataset results remains visible; runtime readiness
        is determined separately from its adapter, files, board, and CANN.
        """

        models = list(self._models.values())
        seen = {item.id for item in models}
        for candidate_id in self._runtime_candidate_ids:
            if candidate_id in seen:
                continue
            try:
                spec = self._candidate_embedding_spec(candidate_id, runtime=True)
            except (KeyError, TypeError, ValueError):
                continue
            models.append(spec)
            seen.add(spec.id)
        return models

    def offline_models(self) -> list[ModelSpec]:
        """Return offline-only legacy entries; never use this in serving UI."""

        return list(self._offline_models.values())

    def get_candidate(self, candidate_id: str) -> CandidateSpec:
        try:
            return self._candidates[candidate_id]
        except KeyError as exc:
            raise KeyError(f"Unknown candidate: {candidate_id}") from exc

    def candidates(self) -> list[CandidateSpec]:
        """Return audited candidates, without adding them to ``all()``."""
        return list(self._candidates.values())

    def runtime_candidates(self) -> list[CandidateSpec]:
        """Return candidates intentionally exposed by the current release."""

        return [self._candidates[item] for item in self._runtime_candidate_ids]

    def runtime_candidate_ids(self) -> list[str]:
        """Return the release's active candidate IDs."""

        return list(self._runtime_candidate_ids)

    def board_environment(self) -> BoardEnvironment:
        """Return one immutable observation from the injected/default provider."""

        with self._board_environment_lock:
            if self._board_environment_cache is not None:
                return self._board_environment_cache
            try:
                observed = self._board_environment_provider()
                normalized = _normalize_board_environment(observed)
            except Exception as exc:
                normalized = BoardEnvironment(
                    None,
                    None,
                    f"board environment provider failed: {type(exc).__name__}: {exc}",
                    False,
                )
            self._board_environment_cache = normalized
            return normalized

    @staticmethod
    def _expected_board_targets(spec: ModelSpec) -> list[dict[str, Any]]:
        entries = spec.raw.get("board_compatibility")
        result: list[dict[str, Any]] = []
        if isinstance(entries, list):
            for entry in entries:
                if not isinstance(entry, Mapping):
                    continue
                model = str(entry.get("npu_model") or "").strip()
                tier = str(entry.get("compute_tier") or "").strip().upper()
                if model and tier:
                    result.append(
                        {
                            "npu_model": model,
                            "compute_tier": tier,
                            "cann_version": str(entry.get("cann_version") or "").strip()
                            or None,
                        }
                    )
        if result:
            return result
        generated_tier = str(spec.raw.get("generated_tier") or "").strip().upper()
        tier_to_model = {"8T": "Ascend 310B4", "20T": "Ascend 310B1"}
        if generated_tier in tier_to_model:
            return [
                {
                    "npu_model": tier_to_model[generated_tier],
                    "compute_tier": generated_tier,
                    "cann_version": str(spec.raw.get("generated_cann") or "").strip()
                    or None,
                }
            ]
        return []

    def runtime_spec_for_board(
        self,
        spec: ModelSpec,
        *,
        precision: str = _NPU_PRECISION,
    ) -> ModelSpec:
        """Select one tier-specific runtime artifact before adapter creation."""

        artifacts = spec.raw.get("artifacts_by_tier")
        if artifacts is None:
            return spec
        if not isinstance(artifacts, Mapping):
            raise ValueError(f"models[{spec.id}].artifacts_by_tier must be an object")
        board = self.board_environment()
        tier = board.compute_tier if board.observed else None
        if not tier:
            raise ValueError(f"models[{spec.id}] cannot select an OM without an observed tier")
        tier_artifacts = artifacts.get(tier) or artifacts.get(tier.lower())
        if not isinstance(tier_artifacts, Mapping):
            raise ValueError(f"models[{spec.id}] has no artifacts for tier {tier}")
        artifact = tier_artifacts.get(precision)
        if not isinstance(artifact, Mapping):
            raise ValueError(
                f"models[{spec.id}] has no {precision} artifact for tier {tier}"
            )
        path = artifact.get("path")
        expected_bytes = artifact.get("bytes")
        expected_sha256 = artifact.get("sha256")
        if not isinstance(path, str) or not path.strip():
            raise ValueError(f"models[{spec.id}] tier artifact path is missing")
        if (
            isinstance(expected_bytes, bool)
            or not isinstance(expected_bytes, int)
            or expected_bytes <= 0
        ):
            raise ValueError(f"models[{spec.id}] tier artifact byte count is invalid")
        if not isinstance(expected_sha256, str) or not _SHA256_RE.fullmatch(expected_sha256):
            raise ValueError(f"models[{spec.id}] tier artifact SHA-256 is invalid")
        generated_cann = str(artifact.get("generated_cann") or "").strip()
        if not generated_cann:
            raise ValueError(f"models[{spec.id}] tier artifact CANN version is missing")

        raw = dict(spec.raw)
        raw["om_models"] = dict(spec.raw.get("om_models") or {})
        raw["om_models"][precision] = path
        assets = spec.raw.get("assets")
        raw["assets"] = dict(assets) if isinstance(assets, Mapping) else {}
        raw["assets"]["mixed_fp16_om"] = {
            "path": path,
            "bytes": expected_bytes,
            "sha256": expected_sha256,
        }
        raw["generated_tier"] = tier
        raw["generated_cann"] = generated_cann
        return replace(spec, raw=raw)

    def board_compatibility_status(self, spec: ModelSpec) -> dict[str, Any]:
        """Check technical OM/board/CANN compatibility without quality gates."""

        expected = self._expected_board_targets(spec)
        observed = self.board_environment()
        reasons: list[str] = []
        matching: list[dict[str, Any]] = []
        if not observed.observed or not observed.npu_model or not observed.compute_tier:
            reasons.append(
                "无法读取当前板卡的SoC/算力档: "
                f"{observed.evidence or 'unknown'}"
            )
        if not expected:
            reasons.append("模型未声明适用的SoC、算力档和CANN版本")
        elif observed.npu_model and observed.compute_tier:
            matching = [
                entry
                for entry in expected
                if entry["npu_model"] == observed.npu_model
                and entry["compute_tier"] == observed.compute_tier
                and entry.get("cann_version")
                and observed.cann_version
                and entry["cann_version"] == observed.cann_version
            ]
            if not matching:
                declared = ", ".join(
                    f"{entry['npu_model']}/{entry['compute_tier']}"
                    for entry in expected
                )
                reasons.append(
                    "模型与当前板卡不匹配: "
                    f"declared=[{declared}], "
                    f"observed={observed.npu_model}/{observed.compute_tier}"
                )
        return {
            "ok": not reasons,
            "status": "ready" if not reasons else "blocked",
            "model_id": spec.id,
            "expected": expected,
            "matched_target": matching[0] if len(matching) == 1 else None,
            "observed": {
                "npu_model": observed.npu_model,
                "compute_tier": observed.compute_tier,
                "cann_version": observed.cann_version,
                "evidence": observed.evidence,
            },
            "reasons": reasons,
        }

    def candidates_for(self, family: str) -> list[CandidateSpec]:
        family_name = _non_empty_string(family, "family")
        return [item for item in self._candidates.values() if item.family == family_name]

    @staticmethod
    def _asset_digest(path: Path) -> str:
        digest = hashlib.sha256()
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
        return digest.hexdigest()

    def _cached_asset_digest(self, path: Path, *, size: int, mtime_ns: int) -> str:
        key = (str(path.resolve()), int(size), int(mtime_ns))
        with self._asset_cache_lock:
            cached = self._asset_cache.get(key)
        if cached is not None:
            return cached
        digest = self._asset_digest(path)
        with self._asset_cache_lock:
            # Each path needs at most one current stat tuple. Removing stale
            # tuples prevents long-running services from accumulating cache
            # entries when an operator replaces an asset during staging.
            for old_key in [item for item in self._asset_cache if item[0] == key[0]]:
                self._asset_cache.pop(old_key, None)
            self._asset_cache[key] = digest
        return digest

    def runtime_asset_status(
        self,
        model: str | ModelSpec,
        *,
        verify_hash: bool = True,
    ) -> dict[str, Any]:
        """Verify model files and technical board compatibility without PyACL."""

        spec = self.get_runtime(model) if isinstance(model, str) else model
        try:
            spec = self.runtime_spec_for_board(spec, precision=_NPU_PRECISION)
        except ValueError as exc:
            board_status = self.board_compatibility_status(spec)
            return {
                "ok": False,
                "status": "blocked",
                "model_id": spec.id,
                "backend": _NPU_BACKEND,
                "precision": _NPU_PRECISION,
                "board": board_status,
                "assets": {},
                "reasons": [str(exc), *board_status["reasons"]],
            }
        board_status = self.board_compatibility_status(spec)
        assets = spec.raw.get("assets")
        if not isinstance(assets, Mapping):
            assets = {
                "reference_onnx": {
                    "bytes": spec.raw.get("onnx_bytes"),
                    "sha256": spec.raw.get("onnx_sha256"),
                },
                "mixed_fp16_om": {
                    "bytes": spec.raw.get("mixed_fp16_bytes"),
                    "sha256": spec.raw.get("mixed_fp16_sha256"),
                },
            }
        if not isinstance(assets, Mapping):
            return {
                "ok": False,
                "status": "invalid_metadata",
                "model_id": spec.id,
                "precision": _NPU_PRECISION,
                "assets": {},
                "reasons": ["模型缺少文件字节数和 SHA-256"],
            }

        # The board only executes the mixed-FP16 OM.  A reference ONNX file is
        # useful for export/contract audits but is deliberately optional in a
        # runtime asset package downloaded by readers.
        declarations: tuple[
            tuple[str, Path | None, Mapping[str, Any] | None, bool], ...
        ] = (
            (
                "reference_onnx",
                spec.path("reference_onnx"),
                assets.get("reference_onnx")
                if isinstance(assets.get("reference_onnx"), Mapping)
                else assets.get("onnx") if isinstance(assets.get("onnx"), Mapping) else None,
                False,
            ),
            (
                "mixed_fp16_om",
                spec.om_path(_NPU_PRECISION),
                assets.get("mixed_fp16_om")
                if isinstance(assets.get("mixed_fp16_om"), Mapping)
                else None,
                True,
            ),
        )
        rows: dict[str, Any] = {}
        reasons: list[str] = list(board_status["reasons"])
        for name, path, metadata, required in declarations:
            expected_bytes = metadata.get("bytes") if metadata else None
            expected_sha = metadata.get("sha256") if metadata else None
            row: dict[str, Any] = {
                "path": _asset_display_path(path) if path is not None else None,
                "expected_bytes": expected_bytes,
                "expected_sha256": expected_sha,
                "exists": False,
                "bytes_match": False,
                "sha256_match": False,
                "status": "missing",
            }
            if path is None or metadata is None:
                if required:
                    reasons.append(f"{name} 缺少路径或校验元数据")
                else:
                    row["status"] = "optional_missing"
                    row["optional"] = True
                rows[name] = row
                continue
            try:
                stat = path.stat()
            except OSError as exc:
                if not required:
                    row["status"] = "optional_missing"
                    row["optional"] = True
                    rows[name] = row
                    continue
                reasons.append(f"{name} 文件不可用: {exc}")
                rows[name] = row
                continue
            row["exists"] = path.is_file()
            row["actual_bytes"] = stat.st_size
            row["bytes_match"] = stat.st_size == expected_bytes
            if not row["exists"]:
                if required:
                    reasons.append(f"{name} 不是普通文件")
                else:
                    row["status"] = "optional_missing"
                    row["optional"] = True
                    rows[name] = row
                    continue
            elif not row["bytes_match"]:
                reasons.append(
                    f"{name} bytes 不匹配: expected {expected_bytes}, got {stat.st_size}"
                )
            elif verify_hash:
                actual_sha = self._cached_asset_digest(
                    path,
                    size=stat.st_size,
                    mtime_ns=stat.st_mtime_ns,
                )
                row["actual_sha256"] = actual_sha
                row["sha256_match"] = actual_sha == expected_sha
                if not row["sha256_match"]:
                    reasons.append(f"{name} SHA-256 不匹配")
            else:
                row["sha256_match"] = None
            row["status"] = (
                "ready"
                if row["exists"]
                and row["bytes_match"]
                and (row["sha256_match"] is True or not verify_hash)
                else "mismatch"
            )
            rows[name] = row

        return {
            "ok": not reasons,
            "status": "ready" if not reasons else "blocked",
            "model_id": spec.id,
            "backend": _NPU_BACKEND,
            "precision": _NPU_PRECISION,
            "board": board_status,
            "assets": rows,
            "reasons": reasons,
        }

    def model_threshold_info(self, model_id: str) -> dict[str, Any]:
        """Return the default identity threshold and its provenance."""

        spec = self.get_runtime(model_id)
        calibration = spec.raw.get("calibration")
        if isinstance(calibration, Mapping):
            threshold = calibration.get("threshold")
            if isinstance(threshold, (int, float)) and not isinstance(threshold, bool):
                return {
                    "value": float(threshold),
                    "source": "model_manifest",
                    "calibrated": bool(calibration.get("calibrated", False)),
                    "detail": calibration.get("qualification")
                    or calibration.get("protocol"),
                }
        return {
            "value": float(DEFAULT_THRESHOLD),
            "source": "teaching_default_uncalibrated",
            "calibrated": False,
            "detail": "代码中的教学初始值，尚未由当前板、摄像头和数据集校准。",
        }

    def model_threshold(self, model_id: str) -> float:
        """Return the default cosine threshold for compatibility callers."""

        return float(self.model_threshold_info(model_id)["value"])

    @staticmethod
    def _mapping(value: Any) -> Mapping[str, Any] | None:
        return value if isinstance(value, Mapping) else None

    @staticmethod
    def _append_unique(reasons: list[str], reason: str) -> None:
        if reason not in reasons:
            reasons.append(reason)

    def _check_asset(
        self,
        *,
        label: str,
        path: Path | None,
        expected_bytes: Any,
        expected_sha256: Any,
        reasons: list[str],
        verify_assets: bool,
    ) -> None:
        if not isinstance(expected_bytes, int) or isinstance(expected_bytes, bool) or expected_bytes <= 0:
            self._append_unique(reasons, f"{label} 缺少有效 bytes")
        if not _SHA256_RE.fullmatch(str(expected_sha256 or "")):
            self._append_unique(reasons, f"{label} 缺少有效 SHA-256")
        if path is None:
            self._append_unique(reasons, f"{label} 缺少项目内路径")
            return
        if not verify_assets or not isinstance(expected_bytes, int) or not _SHA256_RE.fullmatch(str(expected_sha256 or "")):
            return
        try:
            if not path.is_file():
                self._append_unique(reasons, f"{label} 文件不存在: {_asset_display_path(path)}")
                return
            actual_bytes = path.stat().st_size
            if actual_bytes != expected_bytes:
                self._append_unique(
                    reasons,
                    f"{label} bytes 不匹配: expected {expected_bytes}, got {actual_bytes}",
                )
                return
            actual_sha256 = self._asset_digest(path)
            if actual_sha256 != expected_sha256:
                self._append_unique(reasons, f"{label} SHA-256 不匹配")
        except OSError as exc:
            self._append_unique(reasons, f"无法校验 {label}: {exc}")

    def _candidate_embedding_contract_errors(
        self, candidate: CandidateSpec
    ) -> list[str]:
        errors: list[str] = []
        task_type = str(candidate.raw.get("task_type", "")).strip().lower()
        if candidate.kind != "embedding" or task_type != "embedding":
            errors.append("候选不是单输入 embedding 模型")
        task_text = candidate.task.strip().lower()
        if "single-input" not in task_text and "single input" not in task_text:
            errors.append("候选未声明 single-input 推理契约")
        if candidate.input_shape != _OFFLINE_CANDIDATE_INPUT_SHAPE:
            errors.append(
                "输入形状必须为 "
                f"{_OFFLINE_CANDIDATE_INPUT_SHAPE}，当前为 {candidate.input_shape}"
            )
        if candidate.feature_dim != _OFFLINE_CANDIDATE_FEATURE_DIM:
            errors.append(
                f"特征维度必须为 {_OFFLINE_CANDIDATE_FEATURE_DIM}，当前为 {candidate.feature_dim}"
            )
        if candidate.metric != "cosine":
            errors.append(f"相似度度量必须为 cosine，当前为 {candidate.metric}")
        if candidate.input_range not in _OFFLINE_CANDIDATE_INPUT_RANGES:
            errors.append(f"不支持的输入预处理: {candidate.input_range}")
        return errors

    def _candidate_embedding_spec(
        self, candidate_id: str, *, runtime: bool = True
    ) -> ModelSpec:
        candidate = self.get_candidate(candidate_id)
        errors = self._candidate_embedding_contract_errors(candidate)
        if errors:
            raise ValueError(f"Candidate {candidate.id} cannot use embedding adapter: {'; '.join(errors)}")

        conversion = self._mapping(candidate.raw.get("conversion")) or {}
        tier = self.board_environment().compute_tier
        onnx_path = candidate.path("onnx_model")
        mixed_value = _candidate_om_value(candidate, _NPU_PRECISION, tier)
        mixed_path = (
            _relative_asset_path(mixed_value, f"candidates[{candidate.id}].{_NPU_PRECISION}")
            if mixed_value
            else None
        )
        if mixed_path is None:
            raise ValueError(
                f"Candidate {candidate.id} has no {_NPU_PRECISION} OM for tier {tier or 'unknown'}"
            )
        origin_value = _candidate_om_value(candidate, "origin", tier)
        origin_path = (
            _relative_asset_path(origin_value, f"candidates[{candidate.id}].origin")
            if origin_value
            else None
        )
        marker_path = candidate.path("conversion_marker")
        raw: dict[str, Any] = {
            "reference_onnx": _asset_display_path(onnx_path) if onnx_path else None,
            "om_models": {_NPU_PRECISION: _asset_display_path(mixed_path)},
            "runtime_adapter": "embedding",
            "candidate_id": candidate.id,
            "candidate_weight_status": candidate.weight_status,
            "candidate_npu_status": candidate.npu_status,
            "checkpoint_bytes": candidate.checkpoint_size_bytes,
            "checkpoint_sha256": candidate.checkpoint_sha256,
            "onnx_bytes": conversion.get("onnx_bytes"),
            "onnx_sha256": conversion.get("onnx_sha256"),
            "mixed_fp16_bytes": (
                _candidate_artifact_by_tier(candidate, _NPU_PRECISION, tier).get("bytes")
                or conversion.get("mixed_fp16_bytes")
            ),
            "mixed_fp16_sha256": (
                _candidate_artifact_by_tier(candidate, _NPU_PRECISION, tier).get("sha256")
                or conversion.get("mixed_fp16_sha256")
            ),
            "generated_tier": tier or conversion.get("generated_tier"),
            "generated_cann": (
                _candidate_artifact_by_tier(candidate, _NPU_PRECISION, tier).get("cann_version")
                or conversion.get("generated_cann")
            ),
            "formal_validation": candidate.raw.get("formal_validation"),
            "known_issues": candidate.raw.get("known_issues") or [],
        }
        calibration = candidate.raw.get("calibration")
        if isinstance(calibration, Mapping):
            raw["calibration"] = dict(calibration)
        if not runtime and origin_path is not None:
            raw["om_models"]["origin"] = _asset_display_path(origin_path)
        if marker_path is not None:
            raw["conversion_only_marker"] = _asset_display_path(marker_path)
        _validate_optional_paths(raw, f"candidates[{candidate.id}].adapter")
        return ModelSpec(
            id=candidate.id,
            display_name=candidate.display_name,
            kind="embedding",
            license=candidate.license,
            research_only=candidate.research_only,
            source=candidate.source,
            revision=candidate.revision,
            input_shape=_OFFLINE_CANDIDATE_INPUT_SHAPE,
            input_range=candidate.input_range,
            feature_dim=_OFFLINE_CANDIDATE_FEATURE_DIM,
            metric="cosine",
            raw=raw,
        )

    def candidate_runtime_readiness(
        self, candidate_id: str, *, verify_assets: bool = True
    ) -> CandidateReadiness:
        """Check whether a candidate has a usable task adapter and OM file."""

        try:
            candidate = self.get_candidate(candidate_id)
        except KeyError:
            return CandidateReadiness(candidate_id, False, False, ("未知候选",))
        reasons = list(self._candidate_embedding_contract_errors(candidate))
        conversion = self._mapping(candidate.raw.get("conversion")) or {}
        tier = self.board_environment().compute_tier
        mixed_value = _candidate_om_value(candidate, _NPU_PRECISION, tier)
        artifact = _candidate_artifact_by_tier(candidate, _NPU_PRECISION, tier)
        self._check_asset(
            label="mixed-FP16 OM",
            path=_relative_asset_path(mixed_value, f"candidates[{candidate.id}].{_NPU_PRECISION}")
            if mixed_value
            else None,
            expected_bytes=artifact.get("bytes") or conversion.get("mixed_fp16_bytes"),
            expected_sha256=artifact.get("sha256") or conversion.get("mixed_fp16_sha256"),
            reasons=reasons,
            verify_assets=verify_assets,
        )
        return CandidateReadiness(
            candidate.id,
            True,
            not reasons,
            tuple(reasons),
        )

    def candidate_readiness(
        self, candidate_id: str, *, verify_assets: bool = False
    ) -> CandidateReadiness:
        """Backward-compatible call alias for technical readiness checks."""

        return self.candidate_runtime_readiness(
            candidate_id, verify_assets=verify_assets
        )

    def offline_candidate_embedding_spec(self, candidate_id: str) -> ModelSpec:
        """Adapt one audited candidate for offline embedding evaluation only.

        This does not add the candidate to :meth:`all` or make it selectable
        by the teaching service.  The deliberately strict contract avoids
        sending detector, ROI, classifier, vein, multi-input, or differently
        shaped models through the palm embedding adapters by accident.
        """
        return self._candidate_embedding_spec(candidate_id, runtime=False)

    def offline_candidate_embedding_ids(self) -> list[str]:
        """Return candidates whose declared contract can use the offline adapter."""

        result: list[str] = []
        for candidate in self.candidates():
            try:
                self.offline_candidate_embedding_spec(candidate.id)
            except ValueError:
                continue
            result.append(candidate.id)
        return result
