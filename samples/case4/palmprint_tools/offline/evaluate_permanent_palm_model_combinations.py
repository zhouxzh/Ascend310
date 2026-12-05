#!/usr/bin/env python3
"""Compare palm-gate and identity-model combinations on the local baseline.

The command reads user-authorized local biometric baseline files below
PALMPRINT_ROOT/reports. It never creates, changes, or deletes templates.
Results are exploratory: one person's fixed left/right test images and five
independent registration ROIs per side are not a general accuracy study.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
from typing import Any

import cv2
import numpy as np

from palmprint_workbench.runtime.candidate_runners import candidate_spec, run_candidate
from palmprint_workbench.services import workbench as service


BASELINE_ENV = "PALMPRINT_PERMANENT_BASELINE"
DEFAULT_BASELINE = "reports/permanent-palmprint-baseline"
EMBEDDING_MODELS = (
    "ccnet",
    "compnet_tongji_600",
    "compnet_iitd_460",
    "compnet_rest_358",
    "compnet_xjtu_flash_200",
    "compnet_xjtu_natural_200",
)
GATE_MODELS = (
    "palm_reject_efficientnet_b0",
    "palm_reject_lcnet_100",
    "palm_reject_nanodet_shufflenetv2_x1",
)


def _baseline(root: Path, value: str | None) -> Path:
    path = Path(value or os.environ.get(BASELINE_ENV) or root / DEFAULT_BASELINE).resolve()
    try:
        path.relative_to(root.resolve())
    except ValueError as exc:
        raise ValueError("baseline must be below PALMPRINT_ROOT") from exc
    return path


def _rgb(path: Path) -> np.ndarray:
    bgr = cv2.imread(str(path), cv2.IMREAD_COLOR)
    if bgr is None:
        raise ValueError(f"cannot read image: {path}")
    return cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)


def _registration_rois(root: Path) -> dict[str, list[np.ndarray]]:
    captures = root / "data" / "captures"
    groups: dict[str, list[tuple[str, np.ndarray]]] = {"left": [], "right": []}
    for metadata_path in captures.glob("*/metadata.json"):
        try:
            metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if metadata.get("purpose") != "enrollment" or metadata.get("person_id") != "P-000349":
            continue
        side = str(metadata.get("palm_side") or "")
        roi_relative = metadata.get("roi_path")
        if side not in groups or not isinstance(roi_relative, str):
            continue
        roi_path = root / "data" / roi_relative
        roi = cv2.imread(str(roi_path), cv2.IMREAD_GRAYSCALE)
        if roi is None:
            continue
        groups[side].append((str(metadata.get("created_at") or ""), roi))
    result = {side: [roi for _, roi in sorted(rows)] for side, rows in groups.items()}
    if any(len(result[side]) < 3 for side in ("left", "right")):
        raise ValueError("requires at least three independent left and right enrollment ROIs")
    return result


def _top3_mean(scores: np.ndarray) -> float:
    values = np.sort(np.asarray(scores, dtype=np.float64))[::-1][:3]
    return float(values.mean()) if values.size else 0.0


def _gate_rows(images: dict[str, np.ndarray]) -> tuple[dict[str, Any], dict[str, np.ndarray]]:
    crops: dict[str, np.ndarray] = {}
    rows: dict[str, Any] = {}
    for key, image in images.items():
        boxes = service.detect_palms(image, detector_id="picodet-letterbox-picodet-m-416")
        if len(boxes) != 1:
            rows[key] = {"error": f"expected one detector box, got {len(boxes)}"}
            continue
        crop, geometry, error = service.WORKBENCH.preprocessor.extract_hand_box_rgb(image, boxes[0].xyxy)
        if error or crop is None:
            rows[key] = {"error": error or "crop failed"}
            continue
        crops[key] = crop
        label = "palm" if key.endswith("_palm") else "back"
        predictions = {}
        for model_id in GATE_MODELS:
            result = run_candidate(model_id, crop)
            threshold = float(candidate_spec(model_id)["threshold"])
            probability = float(result["palm_probability"])
            predicted = "palm" if probability >= threshold else "back"
            predictions[model_id] = {
                "probability": probability,
                "threshold": threshold,
                "predicted": predicted,
                "correct": predicted == label,
            }
        rows[key] = {
            "label": label,
            "detector_crop_shape": list(crop.shape),
            "detector_bbox": geometry["bbox_xyxy"],
            "predictions": predictions,
        }
    return rows, crops


def _identity_rows(images: dict[str, np.ndarray], references: dict[str, list[np.ndarray]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    rois: dict[str, np.ndarray] = {}
    for key, image in images.items():
        if not key.endswith("_palm"):
            continue
        boxes = service.detect_palms(image, detector_id="picodet-letterbox-picodet-m-416")
        if len(boxes) != 1:
            result[key] = {"error": f"expected one detector box, got {len(boxes)}"}
            continue
        roi_result = service.WORKBENCH.preprocessor.extract_box(image, boxes[0].xyxy)
        if not roi_result.ok or roi_result.roi is None:
            result[key] = {"error": roi_result.reason or "identity ROI failed"}
            continue
        rois[key] = roi_result.roi

    for model_id in EMBEDDING_MODELS:
        adapter = service.WORKBENCH.adapter(model_id, "npu", "mixed_fp16")
        reference_codes = {
            side: np.asarray([adapter.encode(roi).code for roi in side_rois], dtype=np.float32)
            for side, side_rois in references.items()
        }
        model_rows = {}
        for key, roi in rois.items():
            query = adapter.encode(roi).code
            scores = {side: _top3_mean(adapter.compare(query, codes)) for side, codes in reference_codes.items()}
            expected_side = "left" if key == "left_palm" else "right"
            own = scores[expected_side]
            other_side = "right" if expected_side == "left" else "left"
            other = scores[other_side]
            model_rows[key] = {
                "expected_side": expected_side,
                "side_scores": scores,
                "same_minus_cross": own - other,
                "rank_correct": own > other,
            }
        result[model_id] = model_rows
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline")
    parser.add_argument("--output", default="results/model-combinations-20261130.json")
    args = parser.parse_args()

    root = Path(os.environ["PALMPRINT_ROOT"])
    baseline = _baseline(root, args.baseline)
    image_paths = {
        "left_palm": baseline / "test-images" / "left-palm.jpg",
        "left_back": baseline / "test-images" / "left-back.jpg",
        "right_palm": baseline / "test-images" / "right-palm.jpg",
        "right_back": baseline / "test-images" / "right-back.jpg",
    }
    missing = [str(path) for path in image_paths.values() if not path.is_file()]
    if missing:
        raise SystemExit(f"baseline image missing: {missing}")
    images = {key: _rgb(path) for key, path in image_paths.items()}
    references = _registration_rois(root)
    gates, _ = _gate_rows(images)
    identities = _identity_rows(images, references)

    gate_summary = {}
    for model_id in GATE_MODELS:
        checks = [
            gate.get("predictions", {}).get(model_id, {}).get("correct")
            for gate in gates.values()
        ]
        gate_summary[model_id] = {
            "correct": sum(value is True for value in checks),
            "total": len(checks),
        }
    identity_summary = {}
    for model_id, rows in identities.items():
        complete = [row for row in rows.values() if "rank_correct" in row]
        identity_summary[model_id] = {
            "rank_correct": sum(row["rank_correct"] for row in complete),
            "queries": len(complete),
            "minimum_same_minus_cross": min((row["same_minus_cross"] for row in complete), default=None),
        }

    report = {
        "schema_version": 1,
        "scope": "exploratory one-person fixed baseline; not a generalized accuracy result",
        "baseline": str(baseline),
        "registration_reference_counts": {side: len(rows) for side, rows in references.items()},
        "palm_gate_rows": gates,
        "palm_gate_summary": gate_summary,
        "identity_rows": identities,
        "identity_summary": identity_summary,
        "selection_rule": "Prefer a gate with all four fixed labels correct, then an embedding with both left/right rank-correct and the largest positive minimum same-minus-cross margin. A separate validation set is required before changing deployed thresholds.",
    }
    output = (baseline / args.output).resolve()
    try:
        output.relative_to(baseline)
    except ValueError as exc:
        raise SystemExit("output must be below baseline") from exc
    output.parent.mkdir(parents=True, exist_ok=True)
    rendered = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    output.write_text(rendered, encoding="utf-8")
    sys.stdout.write(rendered)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
