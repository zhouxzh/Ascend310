#!/usr/bin/env python3
"""Run one-input OM inference through PyACL for msprof collection."""

from __future__ import annotations

import argparse
import ctypes
import hashlib
import json
import time
from pathlib import Path
from typing import Any

import numpy as np


ACL_MEM_MALLOC_HUGE_FIRST = 2
ACL_MEMCPY_HOST_TO_DEVICE = 1
ACL_MEMCPY_DEVICE_TO_HOST = 2


class AclError(RuntimeError):
    """Raised when an AscendCL call returns a non-zero result."""


def check_ret(result: Any, operation: str) -> Any:
    """Return the payload of an ACL tuple result or raise AclError."""
    if isinstance(result, tuple):
        payload, ret = result
        if ret != 0:
            raise AclError(f"{operation} failed with ACL return code {ret}")
        return payload
    if result != 0:
        raise AclError(f"{operation} failed with ACL return code {result}")
    return result


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def percentile(samples_ms: list[float], value: float) -> float:
    ordered = sorted(samples_ms)
    if not ordered:
        raise ValueError("percentile requires at least one sample")
    if len(ordered) == 1:
        return ordered[0]
    position = (len(ordered) - 1) * value
    lower = int(position)
    upper = min(lower + 1, len(ordered) - 1)
    weight = position - lower
    return ordered[lower] * (1.0 - weight) + ordered[upper] * weight


class OmRunner:
    """Own the ACL model, device buffers, and datasets for one input."""

    def __init__(self, model_path: Path, input_path: Path, device_id: int):
        self.model_path = model_path
        self.input_path = input_path
        self.device_id = device_id
        self.acl = None
        self.model_id = None
        self.model_desc = None
        self.context = None
        self.dev_input = None
        self.dev_output = None
        self.host_output = None
        self.input_dataset = None
        self.output_dataset = None
        self.input_data_buffer = None
        self.output_data_buffer = None
        self.input_size = 0
        self.output_size = 0

    def __enter__(self) -> "OmRunner":
        try:
            self.open()
        except Exception:
            self.close()
            raise
        return self

    def __exit__(self, exc_type, exc, traceback) -> None:
        self.close()

    def open(self) -> None:
        import acl

        self.acl = acl
        check_ret(acl.init(), "acl.init")
        check_ret(acl.rt.set_device(self.device_id), "acl.rt.set_device")
        self.context = check_ret(
            acl.rt.create_context(self.device_id), "acl.rt.create_context"
        )
        self.model_id = check_ret(
            acl.mdl.load_from_file(str(self.model_path)), "acl.mdl.load_from_file"
        )

        self.model_desc = acl.mdl.create_desc()
        check_ret(
            acl.mdl.get_desc(self.model_desc, self.model_id), "acl.mdl.get_desc"
        )
        input_count = acl.mdl.get_num_inputs(self.model_desc)
        output_count = acl.mdl.get_num_outputs(self.model_desc)
        if input_count != 1:
            raise AclError(f"sample requires one model input, got {input_count}")

        self.input_size = acl.mdl.get_input_size_by_index(self.model_desc, 0)
        self.output_size = acl.mdl.get_output_size_by_index(self.model_desc, 0)
        actual_input_size = self.input_path.stat().st_size
        if actual_input_size != self.input_size:
            raise AclError(
                f"input size mismatch: model={self.input_size}, "
                f"file={actual_input_size}"
            )

        self.dev_input = check_ret(
            acl.rt.malloc(self.input_size, ACL_MEM_MALLOC_HUGE_FIRST),
            "acl.rt.malloc(input)",
        )
        self.dev_output = check_ret(
            acl.rt.malloc(self.output_size, ACL_MEM_MALLOC_HUGE_FIRST),
            "acl.rt.malloc(output)",
        )
        self.host_output = check_ret(
            acl.rt.malloc_host(self.output_size), "acl.rt.malloc_host(output)"
        )

        input_bytes = self.input_path.read_bytes()
        input_ptr = acl.util.bytes_to_ptr(input_bytes)
        check_ret(
            acl.rt.memcpy(
                self.dev_input,
                self.input_size,
                input_ptr,
                self.input_size,
                ACL_MEMCPY_HOST_TO_DEVICE,
            ),
            "acl.rt.memcpy(H2D)",
        )

        self.input_dataset = acl.mdl.create_dataset()
        self.input_data_buffer = acl.create_data_buffer(
            self.dev_input, self.input_size
        )
        check_ret(
            acl.mdl.add_dataset_buffer(self.input_dataset, self.input_data_buffer),
            "acl.mdl.add_dataset_buffer(input)",
        )

        self.output_dataset = acl.mdl.create_dataset()
        self.output_data_buffer = acl.create_data_buffer(
            self.dev_output, self.output_size
        )
        check_ret(
            acl.mdl.add_dataset_buffer(self.output_dataset, self.output_data_buffer),
            "acl.mdl.add_dataset_buffer(output)",
        )

        print(
            json.dumps(
                {
                    "event": "model_loaded",
                    "input_count": input_count,
                    "output_count": output_count,
                    "input_bytes": self.input_size,
                    "output_bytes": self.output_size,
                },
                ensure_ascii=False,
            ),
            flush=True,
        )

    def run(self, warmup: int, loops: int) -> list[float]:
        if loops <= 0:
            raise ValueError("loops must be greater than zero")
        for _ in range(warmup):
            check_ret(
                self.acl.mdl.execute(
                    self.model_id, self.input_dataset, self.output_dataset
                ),
                "acl.mdl.execute(warmup)",
            )

        execute_ms: list[float] = []
        for _ in range(loops):
            started = time.perf_counter_ns()
            check_ret(
                self.acl.mdl.execute(
                    self.model_id, self.input_dataset, self.output_dataset
                ),
                "acl.mdl.execute",
            )
            finished = time.perf_counter_ns()
            execute_ms.append((finished - started) / 1_000_000.0)
        return execute_ms

    def read_output(self) -> bytes:
        check_ret(
            self.acl.rt.memcpy(
                self.host_output,
                self.output_size,
                self.dev_output,
                self.output_size,
                ACL_MEMCPY_DEVICE_TO_HOST,
            ),
            "acl.rt.memcpy(D2H)",
        )
        return ctypes.string_at(self.host_output, self.output_size)

    def close(self) -> None:
        if self.acl is None:
            return
        acl = self.acl
        if self.input_data_buffer is not None:
            acl.destroy_data_buffer(self.input_data_buffer)
        if self.output_data_buffer is not None:
            acl.destroy_data_buffer(self.output_data_buffer)
        if self.input_dataset is not None:
            acl.mdl.destroy_dataset(self.input_dataset)
        if self.output_dataset is not None:
            acl.mdl.destroy_dataset(self.output_dataset)
        if self.dev_input is not None:
            acl.rt.free(self.dev_input)
        if self.dev_output is not None:
            acl.rt.free(self.dev_output)
        if self.host_output is not None:
            acl.rt.free_host(self.host_output)
        if self.model_desc is not None:
            acl.mdl.destroy_desc(self.model_desc)
        if self.model_id is not None:
            acl.mdl.unload(self.model_id)
        if self.context is not None:
            acl.rt.destroy_context(self.context)
        acl.rt.reset_device(self.device_id)
        acl.finalize()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run one ResNet50 OM with PyACL and record execute-only timing."
    )
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--summary", type=Path, required=True)
    parser.add_argument("--device", type=int, default=0)
    parser.add_argument("--warmup", type=int, default=10)
    parser.add_argument("--loops", type=int, default=100)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.summary.parent.mkdir(parents=True, exist_ok=True)

    with OmRunner(args.model, args.input, args.device) as runner:
        execute_ms = runner.run(args.warmup, args.loops)
        output_bytes = runner.read_output()
        args.output.write_bytes(output_bytes)

    values = np.frombuffer(output_bytes, dtype="<f4")
    result = {
        "model": str(args.model.resolve()),
        "model_sha256": file_sha256(args.model),
        "input": str(args.input.resolve()),
        "input_sha256": file_sha256(args.input),
        "output": str(args.output.resolve()),
        "output_bytes": len(output_bytes),
        "output_sha256": hashlib.sha256(output_bytes).hexdigest(),
        "output_float32_count": int(values.size),
        "output_float32_finite": bool(np.isfinite(values).all()),
        "device_id": args.device,
        "warmup": args.warmup,
        "loops": args.loops,
        "timing_boundary": "synchronous_acl_mdl_execute_only",
        "execute_ms": {
            "min": min(execute_ms),
            "mean": float(np.mean(execute_ms)),
            "median": float(np.median(execute_ms)),
            "p95": percentile(execute_ms, 0.95),
            "max": max(execute_ms),
        },
    }
    args.summary.write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(result, ensure_ascii=False, indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
