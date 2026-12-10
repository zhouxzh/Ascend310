"""Measure the deployed face models on an Ascend board with synthetic input."""

import argparse
import hashlib
import json
import sys
from pathlib import Path
from time import perf_counter_ns

import cv2
import numpy as np

CASE_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CASE_ROOT))
from face_attendance import inference


def measure(call, warmup, samples, repeats):
    for _ in range(warmup):
        call()
    runs = []
    for _ in range(repeats):
        timings = []
        for _ in range(samples):
            start = perf_counter_ns()
            call()
            timings.append((perf_counter_ns() - start) / 1_000_000)
        runs.append(timings)
    return {
        "p50_ms": float(np.percentile(runs, 50)),
        "p95_ms": float(np.percentile(runs, 95)),
        "samples_ms": runs,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-dir", type=Path, default=CASE_ROOT / "models")
    parser.add_argument("--warmup", type=int, default=30)
    parser.add_argument("--samples", type=int, default=100)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if min(args.warmup, args.samples, args.repeats) < 1:
        parser.error("warmup, samples and repeats must be positive")

    cv2.setNumThreads(1)
    inference.MODEL_DIR = args.model_dir.resolve(strict=True)
    report = {
        "warmup": args.warmup,
        "samples_per_repeat": args.samples,
        "repeats": args.repeats,
        "models": {
            name: hashlib.sha256((inference.MODEL_DIR / name).read_bytes()).hexdigest()
            for name in ("face_detection.om", "face_recognition.om")
        },
    }
    frame = np.full((480, 640, 3), 128, dtype=np.uint8)
    crop = np.full((112, 112, 3), 128, dtype=np.uint8)
    system = inference.FaceSystem()
    try:
        det_input, _ = system.preprocess_det(frame)
        rec_input = system.preprocess_rec(crop)
        boxes = system.detect(frame)
        embedding = system.get_embedding(crop)
        if boxes or embedding.shape != (512,) or not np.isfinite(embedding).all():
            raise RuntimeError("Unexpected output for the synthetic smoke input")
        stages = {
            "detection_acl": lambda: system.det_model.execute([det_input]),
            "recognition_acl": lambda: system.rec_model.execute([rec_input]),
            "detection_call": lambda: system.detect(frame),
            "recognition_call": lambda: system.get_embedding(crop),
        }
        report["stages"] = {
            name: measure(call, args.warmup, args.samples, args.repeats)
            for name, call in stages.items()
        }
    finally:
        system.release()
    args.output.write_text(json.dumps(report, indent=2), encoding="utf-8")
    for name, stage in report["stages"].items():
        print(f"{name}: p50={stage['p50_ms']:.3f} ms p95={stage['p95_ms']:.3f} ms")


if __name__ == "__main__":
    main()
