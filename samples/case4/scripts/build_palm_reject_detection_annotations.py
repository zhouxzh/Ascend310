#!/usr/bin/env python3
"""Build palm/reject detection annotations without modifying the source snapshot."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq

CATEGORY_IDS = {"palm": 1, "reject": 2}
LABEL_STATUS = "人工校验"
SOURCE_SPLIT = {"train": "train", "valid": "valid", "test": "test"}
ROI_SPLIT = {"train": "train", "dev": "valid", "test": "test"}


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def normalize_source_name(name: str) -> str:
    return "valid/" + name[4:] if name.startswith("val/") else name


def load_source_index(source_dir: Path) -> dict[tuple[str, str], dict[str, Any]]:
    result: dict[tuple[str, str], dict[str, Any]] = {}
    for path in sorted(source_dir.glob("*.parquet")):
        table = pq.read_table(path, columns=["image_id", "file_name", "split", "width", "height"])
        for row_index, row in enumerate(table.to_pylist()):
            key = (str(row["split"]), str(row["file_name"]))
            if key in result:
                raise ValueError(f"duplicate source image: {key}")
            result[key] = {
                "source_parquet": path.name,
                "source_row": row_index,
                "source_image_id": str(row["image_id"]),
                "width": int(row["width"]),
                "height": int(row["height"]),
            }
    return result


def load_roi_rows(roi_dir: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for path in sorted(roi_dir.glob("*.parquet")):
        rows.extend(pq.read_table(path).to_pylist())
    return rows


def write_json(path: Path, value: Any) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source-dir", type=Path, required=True)
    parser.add_argument("--roi-dir", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    if args.output_dir.exists():
        raise FileExistsError(f"output already exists: {args.output_dir}")
    staging = args.output_dir.with_name(f".{args.output_dir.name}.building")
    if staging.exists():
        shutil.rmtree(staging)
    staging.mkdir(parents=True)
    try:
        source_index = load_source_index(args.source_dir)
        roi_rows = load_roi_rows(args.roi_dir)
        grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for row in roi_rows:
            row_split = str(row["split"])
            if row_split not in ROI_SPLIT:
                raise ValueError(f"unsupported ROI split: {row_split}")
            grouped[ROI_SPLIT[row_split]].append(row)
        outputs: dict[str, Any] = {}
        all_detection_rows: list[dict[str, Any]] = []
        all_counts: Counter[str] = Counter()
        for split in ("train", "valid", "test"):
            split_rows = grouped.get(split, [])
            if not split_rows:
                raise ValueError(f"no rows for split {split}")
            by_source: dict[str, list[dict[str, Any]]] = defaultdict(list)
            for row in split_rows:
                by_source[str(row["source_snapshot_path"])].append(row)
            images: list[dict[str, Any]] = []
            annotations: list[dict[str, Any]] = []
            split_counts: Counter[str] = Counter()
            for image_id, source_name in enumerate(sorted(by_source), start=1):
                records = by_source[source_name]
                source_key = (SOURCE_SPLIT[split], normalize_source_name(source_name))
                if source_key not in source_index:
                    raise KeyError(f"source image missing: {source_key}")
                source = source_index[source_key]
                image = {
                    "id": image_id,
                    "file_name": source_name,
                    "width": source["width"],
                    "height": source["height"],
                    "source_parquet": source["source_parquet"],
                    "source_row": source["source_row"],
                    "source_image_id": source["source_image_id"],
                }
                images.append(image)
                for record in records:
                    label = str(record["label"])
                    if label not in CATEGORY_IDS:
                        raise ValueError(f"unsupported label: {label}")
                    x, y, w, h = (float(value) for value in record["source_bbox_xywh"])
                    if w <= 0 or h <= 0 or x < 0 or y < 0 or x + w > image["width"] + 1e-4 or y + h > image["height"] + 1e-4:
                        raise ValueError(f"invalid bbox: {record['sample_id']}")
                    annotation = {
                        "id": len(annotations) + 1,
                        "image_id": image_id,
                        "category_id": CATEGORY_IDS[label],
                        "bbox": [x, y, w, h],
                        "area": w * h,
                        "iscrowd": 0,
                        "sample_id": str(record["sample_id"]),
                        "source_gesture": record.get("source_gesture"),
                        "subject_id": record.get("subject_id"),
                        "session_id": record.get("session_id"),
                        "embedded_image_sha256": str(record["embedded_image_sha256"]),
                    }
                    annotations.append(annotation)
                    split_counts[label] += 1
                    all_detection_rows.append({
                        "image_id": image_id,
                        "source_image_id": source["source_image_id"],
                        "file_name": source_name,
                        "source_parquet": source["source_parquet"],
                        "source_row": source["source_row"],
                        "width": image["width"],
                        "height": image["height"],
                        "sample_id": str(record["sample_id"]),
                        "category_id": CATEGORY_IDS[label],
                        "label_id": int(record["label_id"]),
                        "label_name": label,
                        "bbox_xywh": [x, y, w, h],
                        "bbox_xyxy": [x, y, x + w, y + h],
                        "source_gesture": record.get("source_gesture"),
                        "subject_id": record.get("subject_id"),
                        "session_id": record.get("session_id"),
                        "embedded_image_sha256": str(record["embedded_image_sha256"]),
                        "label_status": LABEL_STATUS,
                    })
            payload = {
                "info": {
                    "description": "palm/reject two-class detection annotations",
                    "source": "portable-hagridv2-mediapipe-hand",
                    "label_status": LABEL_STATUS,
                },
                "licenses": [],
                "images": images,
                "annotations": annotations,
                "categories": [
                    {"id": 1, "name": "palm"},
                    {"id": 2, "name": "reject"},
                ],
            }
            output_name = f"instances_{split}.json"
            write_json(staging / output_name, payload)
            outputs[split] = {
                "images": len(images),
                "annotations": len(annotations),
                "class_counts": dict(split_counts),
                "file": output_name,
                "sha256": sha256_file(staging / output_name),
            }
            all_counts.update(split_counts)
        detection_schema = pa.schema([
            ("image_id", pa.int64()),
            ("source_image_id", pa.string()),
            ("file_name", pa.string()),
            ("source_parquet", pa.string()),
            ("source_row", pa.int64()),
            ("width", pa.int32()),
            ("height", pa.int32()),
            ("sample_id", pa.string()),
            ("category_id", pa.int8()),
            ("label_id", pa.int8()),
            ("label_name", pa.string()),
            ("bbox_xywh", pa.list_(pa.float32(), 4)),
            ("bbox_xyxy", pa.list_(pa.float32(), 4)),
            ("source_gesture", pa.string()),
            ("subject_id", pa.string()),
            ("session_id", pa.string()),
            ("embedded_image_sha256", pa.string()),
            ("label_status", pa.string()),
        ])
        detection_path = staging / "annotations-00000.parquet"
        pq.write_table(pa.Table.from_pylist(all_detection_rows, schema=detection_schema), detection_path, compression="zstd")
        manifest = {
            "schema_version": 1,
            "annotation_name": "palm-reject-detection",
            "created_at_utc": datetime.now(timezone.utc).isoformat(),
            "task": "two-class hand-box detection",
            "categories": [{"id": 1, "name": "palm"}, {"id": 2, "name": "reject"}],
            "source_dataset": "zhouxzh/portable-hagridv2-mediapipe-hand",
            "source_revision": "e343025bd4fd37719dbc269201d6b24124f0c432",
            "roi_manifest": os.path.relpath(args.roi_dir / "manifest.json", staging).replace("\\", "/"),
            "roi_manifest_sha256": sha256_file(args.roi_dir / "manifest.json"),
            "join_contract": "Each image identifies source_parquet and source_row. Each annotation references one image_id; source bbox is xywh in original image pixels.",
            "outputs": outputs,
            "flat_parquet": {
                "file": detection_path.name,
                "rows": len(all_detection_rows),
                "bytes": detection_path.stat().st_size,
                "sha256": sha256_file(detection_path),
            },
            "totals": {"images": sum(item["images"] for item in outputs.values()), "annotations": sum(item["annotations"] for item in outputs.values()), "class_counts": dict(all_counts)},
            "source_mutation": "none; this sidecar does not modify or replace source Parquet files",
            "label_status": LABEL_STATUS,
            "label_statement": "所有palm/reject标签均由数据集所有者人工校验。",
            "license": "Upstream HaGRIDv2 licence with attribution and conditions reserved.",
        }
        write_json(staging / "manifest.json", manifest)
        (staging / "README.md").write_text(
            "# Palm/reject detection annotations\n\n"
            "本目录是`portable-hagridv2-mediapipe-hand/source/`的检测标注sidecar，不修改原始Parquet。\n\n"
            "类别ID为`1=palm`、`2=reject`。每个标注对应原图中的一只手框；`reject`是前景类别，不是背景。\n\n"
            "`instances_train.json`、`instances_valid.json`和`instances_test.json`是COCO检测标注。"
            "每张图带`source_parquet`和`source_row`，可直接定位冻结快照中的原图。"
            "`annotations-00000.parquet`提供扁平的逐框索引。\n\n"
            "所有`palm`和`reject`标签均由数据集所有者人工校验。文件哈希、样本数量和类别统计见`manifest.json`。\n",
            encoding="utf-8",
        )
        os.replace(staging, args.output_dir)
        print(json.dumps(manifest, ensure_ascii=False, indent=2))
    finally:
        if staging.exists():
            shutil.rmtree(staging)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
