#!/usr/bin/env python3
"""Generate a deterministic float32 input for the ResNet50 OM smoke test."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Generate a deterministic NCHW float32 input BIN."
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("data/resnet50_input_1x3x224x224.bin"),
        help="Output BIN path.",
    )
    parser.add_argument("--seed", type=int, default=20261128)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    args.output.parent.mkdir(parents=True, exist_ok=True)

    rng = np.random.default_rng(args.seed)
    tensor = rng.standard_normal((1, 3, 224, 224), dtype=np.float32)
    tensor = np.ascontiguousarray(tensor, dtype="<f4")
    tensor.tofile(args.output)

    result = {
        "path": str(args.output.resolve()),
        "shape": list(tensor.shape),
        "dtype": str(tensor.dtype),
        "bytes": args.output.stat().st_size,
        "sha256": file_sha256(args.output),
        "seed": args.seed,
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
