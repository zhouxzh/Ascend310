#!/usr/bin/env python3
"""Verify the local left/right palmprint baseline against current templates.

The baseline directory is deliberately outside Git tracking. Run this script on
an Ascend board only after PALMPRINT_ROOT and PALMPRINT_MODEL_ASSET_ROOT point
at the active release and asset package.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys

import cv2

from palmprint_workbench.api import server
from palmprint_workbench.services import workbench as service


BASELINE_ENV = "PALMPRINT_PERMANENT_BASELINE"
DEFAULT_BASELINE = "reports/permanent-palmprint-baseline"


def _options() -> server.RecognitionOptions:
    return server.RecognitionOptions(
        model_id="ccnet",
        detector_id="picodet-letterbox-picodet-m-416",
        palm_gate_id="palm_reject_efficientnet_b0",
        backend="npu",
        precision="mixed_fp16",
        threshold=0.60,
        assume_roi=False,
        top_k=5,
    )


def _image_rgb(path: Path):
    bgr = cv2.imread(str(path), cv2.IMREAD_COLOR)
    if bgr is None:
        raise ValueError(f"cannot read baseline image: {path}")
    return cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--baseline",
        help=(
            "Baseline root. Defaults to $PALMPRINT_PERMANENT_BASELINE or "
            "<PALMPRINT_ROOT>/reports/permanent-palmprint-baseline."
        ),
    )
    parser.add_argument("--output", help="Optional JSON output path below the baseline root.")
    args = parser.parse_args()

    root = Path(os.environ["PALMPRINT_ROOT"])
    baseline = Path(
        args.baseline
        or os.environ.get(BASELINE_ENV)
        or root / DEFAULT_BASELINE
    ).resolve()
    try:
        baseline.relative_to(root.resolve())
    except ValueError as exc:
        raise SystemExit("baseline must be below PALMPRINT_ROOT") from exc
    images = baseline / "test-images"
    required = {
        "left_palm": images / "left-palm.jpg",
        "right_palm": images / "right-palm.jpg",
        "left_back": images / "left-back.jpg",
        "right_back": images / "right-back.jpg",
    }
    missing = [str(path) for path in required.values() if not path.is_file()]
    if missing:
        raise SystemExit(f"baseline is incomplete: {missing}")

    options = _options()
    namespace = service._template_namespace("ccnet", "npu", "mixed_fp16")
    templates = service.WORKBENCH.store.users(
        namespace,
        roi_pipeline_id=server.ROI_PIPELINE_ID,
    )
    registered_sides = sorted({str(item.get("palm_side")) for item in templates})
    rows = []
    palm_queries = {}
    for key, path in required.items():
        image = _image_rgb(path)
        result = server._recognition_payload(
            image,
            options,
            archive=False,
            source="upload",
        )
        hand = (result.get("hands") or [{}])[0]
        row = {
            "baseline_key": key,
            "outcome": hand.get("outcome"),
            "accepted": hand.get("accepted"),
            "palm_probability": (hand.get("palm_gate") or {}).get("palm_probability"),
            "identity_roi_created": bool(hand.get("roi_url")),
            "identity_score": hand.get("score"),
            "identity_threshold": (hand.get("decision") or {}).get("threshold"),
            "matched_palm_id": hand.get("palm_id"),
            "matched_palm_side": hand.get("palm_side"),
        }
        rows.append(row)
        if key.endswith("_palm"):
            # These two files carry an explicit human palm label.  Produce a
            # separate identity-only matrix even if the online palm gate blocks
            # a low-confidence palm; this measures template side separation,
            # not the online end-to-end admission decision.
            boxes = service.detect_palms(image, detector_id=options.detector_id)
            if len(boxes) == 1:
                roi = service.WORKBENCH.preprocessor.extract_box(image, boxes[0].xyxy)
                if roi.ok and roi.roi is not None:
                    palm_queries[key] = roi.roi

    side_matrix = {}
    if {"left", "right"}.issubset(registered_sides):
        adapter = service.WORKBENCH.adapter("ccnet", "npu", "mixed_fp16")
        for key, roi in palm_queries.items():
            code = adapter.encode(roi).code
            scores = {}
            for side in ("left", "right"):
                side_result = service.WORKBENCH.store.search(
                    namespace,
                    adapter,
                    code,
                    threshold=options.threshold,
                    roi_pipeline_id=server.ROI_PIPELINE_ID,
                    palm_side=side,
                )
                scores[side] = {
                    "accepted": side_result.get("accepted"),
                    "score": side_result.get("score"),
                    "palm_id": side_result.get("palm_id"),
                }
            side_matrix[key] = scores

    rows_by_key = {row["baseline_key"]: row for row in rows}
    required_sides_present = {"left", "right"}.issubset(registered_sides)
    palm_queries_ready = {"left_palm", "right_palm"}.issubset(side_matrix)
    backs_rejected = all(
        rows_by_key[key]["identity_roi_created"] is False
        for key in ("left_back", "right_back")
    )
    matrix_passed = (
        palm_queries_ready
        and side_matrix["left_palm"]["left"]["accepted"] is True
        and side_matrix["left_palm"]["right"]["accepted"] is False
        and side_matrix["right_palm"]["left"]["accepted"] is False
        and side_matrix["right_palm"]["right"]["accepted"] is True
        and backs_rejected
    )
    if not required_sides_present:
        cross_validation_status = "blocked_missing_right_template"
    elif not palm_queries_ready:
        cross_validation_status = "blocked_palm_gate_before_full_matrix"
    elif matrix_passed:
        cross_validation_status = "pass_2x2"
    else:
        cross_validation_status = "fail_2x2"

    result = {
        "schema_version": 2,
        "baseline": str(baseline),
        "template_namespace": namespace,
        "registered_sides": registered_sides,
        "required_sides": ["left", "right"],
        "cross_validation_status": cross_validation_status,
        "matrix_passed": matrix_passed,
        "rows": rows,
        "side_matrix": side_matrix,
        "side_matrix_protocol": "manually labelled palm images use the same detector and 128x128 identity ROI, bypassing only the online palm gate to measure side-template separation",
        "required_matrix": {
            "left_palm_left_template": "accept",
            "left_palm_right_template": "reject",
            "right_palm_left_template": "reject",
            "right_palm_right_template": "accept",
            "left_back": "must not enter identity lookup",
            "right_back": "must not enter identity lookup",
        },
    }
    rendered = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        output = (baseline / args.output).resolve()
        try:
            output.relative_to(baseline)
        except ValueError as exc:
            raise SystemExit("output must be below baseline") from exc
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(rendered, encoding="utf-8")
    sys.stdout.write(rendered)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
