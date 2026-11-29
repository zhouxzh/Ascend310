#!/usr/bin/env python3
"""Build the palm/reject ROI dataset from the frozen MediaPipe source snapshot."""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import shutil
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq
from PIL import Image

LABEL_IDS = {"palm": 0, "reject": 1}
LABEL_STATUS = "人工校验"
SPLIT_SOURCE = {"train": "train", "dev": "valid", "test": "test"}
SPLIT_OUTPUT = {"train": "train", "dev": "valid", "test": "test"}


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def source_key_name(name: str) -> str:
    return "valid/" + name[4:] if name.startswith("val/") else name


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(4 * 1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def load_source_records(source_dir: Path) -> dict[tuple[str, str], dict[str, Any]]:
    records: dict[tuple[str, str], dict[str, Any]] = {}
    for path in sorted(source_dir.glob("*.parquet")):
        table = pq.read_table(path, columns=["image", "file_name", "split", "source_gesture", "width", "height"])
        for row in table.to_pylist():
            key = (str(row["split"]), str(row["file_name"]))
            if key in records:
                raise ValueError(f"duplicate source record: {key}")
            records[key] = row
    return records


def validated_crop(record: dict[str, Any], image: Image.Image) -> tuple[Image.Image, list[int]]:
    width, height = image.size
    x, y, box_width, box_height = (float(value) for value in record["source_bbox_xywh"])
    expand = float(record["crop_expand"])
    center_x, center_y = x + box_width / 2, y + box_height / 2
    crop_width, crop_height = max(box_width * expand, 2), max(box_height * expand, 2)
    expected = [
        max(0, int(round(center_x - crop_width / 2))),
        max(0, int(round(center_y - crop_height / 2))),
        min(width, int(round(center_x + crop_width / 2))),
        min(height, int(round(center_y + crop_height / 2))),
    ]
    stored = [int(value) for value in record["crop_bbox_xyxy"]]
    if expected != stored:
        raise ValueError(f"crop mismatch for {record['sample_id']}: expected={expected} stored={stored}")
    left, top, right, bottom = stored
    if left < 0 or top < 0 or right > width or bottom > height or right <= left or bottom <= top:
        raise ValueError(f"invalid crop for {record['sample_id']}: {stored} in {width}x{height}")
    return image.crop((left, top, right, bottom)), stored


def row_for_parquet(record: dict[str, Any], source: dict[str, Any], image_bytes: bytes, output_path: str, embedded_image_sha256: str) -> dict[str, Any]:
    label = str(record["label"])
    if label not in LABEL_IDS:
        raise ValueError(f"unsupported label {label!r}")
    return {
        "image": {"bytes": image_bytes, "path": output_path},
        "sample_id": str(record["sample_id"]),
        "split": str(record["source_split"]),
        "label": label,
        "label_id": LABEL_IDS[label],
        "source_image": str(record["source_image"]),
        "source_snapshot_path": str(source["file_name"]),
        "source_image_id": int(record["source_image_id"]),
        "source_gesture": record.get("source_gesture"),
        "source_bbox_xywh": [float(value) for value in record["source_bbox_xywh"]],
        "crop_bbox_xyxy": [int(value) for value in record["crop_bbox_xyxy"]],
        "crop_expand": float(record["crop_expand"]),
        "subject_id": record.get("subject_id"),
        "session_id": record.get("session_id"),
        "source_image_sha256": str(record["source_image_sha256"]),
        "embedded_image_sha256": embedded_image_sha256,
        "label_status": LABEL_STATUS,
    }


SCHEMA = pa.schema([
    ("image", pa.struct([("bytes", pa.binary()), ("path", pa.string())])),
    ("sample_id", pa.string()),
    ("split", pa.string()),
    ("label", pa.string()),
    ("label_id", pa.int8()),
    ("source_image", pa.string()),
    ("source_snapshot_path", pa.string()),
    ("source_image_id", pa.int64()),
    ("source_gesture", pa.string()),
    ("source_bbox_xywh", pa.list_(pa.float32(), 4)),
    ("crop_bbox_xyxy", pa.list_(pa.int32(), 4)),
    ("crop_expand", pa.float32()),
    ("subject_id", pa.string()),
    ("session_id", pa.string()),
    ("source_image_sha256", pa.string()),
    ("embedded_image_sha256", pa.string()),
    ("label_status", pa.string()),
])


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source-dir", type=Path, required=True)
    parser.add_argument("--labels-dir", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--shard-rows", type=int, default=5000)
    args = parser.parse_args()
    if args.shard_rows <= 0:
        raise ValueError("shard-rows must be positive")
    staging = args.output_dir.with_name(f".{args.output_dir.name}.building")
    if args.output_dir.exists():
        raise FileExistsError(f"output already exists: {args.output_dir}")
    if staging.exists():
        shutil.rmtree(staging)
    staging.mkdir(parents=True)
    metadata_dir = staging / "metadata"
    metadata_dir.mkdir()
    for source_split in SPLIT_OUTPUT:
        shutil.copy2(args.labels_dir / f"{source_split}.json", metadata_dir / f"{source_split}.json")
    summary_source = args.labels_dir / "dataset-summary.json"
    if summary_source.is_file():
        shutil.copy2(summary_source, metadata_dir / "dataset-summary.json")
    source = load_source_records(args.source_dir)
    outputs: dict[str, Any] = {}
    total_counts: Counter[str] = Counter()
    source_counts: Counter[str] = Counter()
    source_hash_mismatches = 0
    try:
        for source_split, output_split in SPLIT_OUTPUT.items():
            labels_path = args.labels_dir / f"{source_split}.json"
            payload = json.loads(labels_path.read_text(encoding="utf-8"))
            records = payload["records"]
            rows: list[dict[str, Any]] = []
            counts: Counter[str] = Counter()
            for index, record in enumerate(records, start=1):
                key = (SPLIT_SOURCE[source_split], source_key_name(str(record["source_image"])))
                if key not in source:
                    raise KeyError(f"source image missing: {key}")
                source_row = source[key]
                raw_image = source_row["image"]["bytes"]
                digest = sha256_bytes(raw_image)
                if digest != record["source_image_sha256"]:
                    source_hash_mismatches += 1
                try:
                    with Image.open(io.BytesIO(raw_image)) as decoded:
                        frame = decoded.convert("RGB")
                except Exception as exc:
                    raise ValueError(f"cannot decode source image: {record['source_image']}") from exc
                if frame.size != (int(source_row["width"]), int(source_row["height"])):
                    raise ValueError(f"source dimension mismatch: {record['source_image']}")
                crop, _ = validated_crop(record, frame)
                encoded = io.BytesIO()
                crop.save(encoded, format="JPEG", quality=95)
                output_path = f"images/{output_split}/{record['sample_id']}.jpg"
                rows.append(row_for_parquet(record, source_row, encoded.getvalue(), output_path, digest))
                counts[str(record["label"])] += 1
                if index % 1000 == 0:
                    print(f"{source_split}: {index}/{len(records)}", flush=True)
            shard_files = []
            for shard_index, start in enumerate(range(0, len(rows), args.shard_rows)):
                shard = rows[start:start + args.shard_rows]
                path = staging / f"{output_split}-{shard_index:05d}.parquet"
                pq.write_table(pa.Table.from_pylist(shard, schema=SCHEMA), path, compression="zstd")
                shard_files.append({"path": path.name, "rows": len(shard), "bytes": path.stat().st_size, "sha256": sha256_file(path)})
                print(f"wrote {path.name}: {len(shard)} rows", flush=True)
            copied_labels = metadata_dir / f"{source_split}.json"
            outputs[output_split] = {"source_split": source_split, "rows": len(rows), "class_counts": dict(counts), "files": shard_files, "label_manifest": str(copied_labels.relative_to(staging)).replace("\\", "/"), "label_manifest_sha256": sha256_file(copied_labels)}
            total_counts.update(counts)
            source_counts[output_split] = len(records)
        # Read back every shard and require exact row and label counts.
        for split, info in outputs.items():
            read_rows = 0
            read_labels: Counter[str] = Counter()
            for shard in info["files"]:
                table = pq.read_table(staging / shard["path"])
                if table.schema != SCHEMA:
                    raise ValueError(f"schema mismatch in {shard['path']}")
                read_rows += table.num_rows
                read_labels.update(table.column("label").to_pylist())
                first = table.slice(0, 1).to_pylist()[0]
                try:
                    with Image.open(io.BytesIO(first["image"]["bytes"])) as decoded:
                        decoded.verify()
                except Exception as exc:
                    raise ValueError(f"embedded image cannot decode: {shard['path']}") from exc
            if read_rows != info["rows"] or dict(read_labels) != info["class_counts"]:
                raise ValueError(f"readback mismatch for {split}: rows={read_rows}, labels={dict(read_labels)}")
        snapshot = json.loads((args.source_dir / "hf-snapshot.json").read_text(encoding="utf-8-sig"))
        manifest = {
            "schema_version": 1,
            "dataset_name": "palm-reject-roi",
            "created_at_utc": datetime.now(timezone.utc).isoformat(),
            "task": "binary ROI classification",
            "labels": [{"id": 0, "name": "palm"}, {"id": 1, "name": "reject"}],
            "crop_expand": 3.0,
            "source": {
                "repo_id": snapshot["repo_id"],
                "revision": snapshot["revision"],
                "download_source": snapshot["download_source"],
                "snapshot_manifest": "source/hf-snapshot.json",
                "snapshot_manifest_sha256": sha256_file(args.source_dir / "hf-snapshot.json"),
            },
            "label_status": LABEL_STATUS,
            "label_statement": "所有palm/reject标签均由数据集所有者人工校验。",
            "source_image_validation": {
                "file_name_and_dimensions": "全部记录与冻结源快照一致",
                "policy": "以Hugging Face Parquet中的内嵌图片字节为准，并同时记录源图哈希和内嵌图片哈希。",
            },
            "counts": {"rows": sum(source_counts.values()), "class_counts": dict(total_counts), "splits": source_counts},
            "outputs": outputs,
            "privacy": "ROI crops contain human hands derived from HaGRIDv2; no additional personal metadata is introduced.",
            "license": "Upstream HaGRIDv2 licence with attribution and conditions reserved.",
        }
        (staging / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        os.replace(staging, args.output_dir)
        print(json.dumps({"output": str(args.output_dir), "counts": manifest["counts"]}, ensure_ascii=False, indent=2))
    finally:
        if staging.exists():
            shutil.rmtree(staging)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
