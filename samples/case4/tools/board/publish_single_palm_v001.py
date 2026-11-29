#!/usr/bin/env python3
"""Publish the verified Case4 single-palm-v001 PicoDet package to Hugging Face."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from huggingface_hub import CommitOperationAdd, HfApi


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--package", type=Path, required=True)
    parser.add_argument("--repo-id", default="zhouxzh/ascend310-palmprint")
    parser.add_argument("--repo-prefix", default="models/single-palm-v001")
    parser.add_argument("--endpoint", default="https://hf-mirror.com")
    parser.add_argument("--revision", default="main")
    parser.add_argument("--dry-run", action="store_true")
    return parser.parse_args()


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(4 * 1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def selected_files(package: Path) -> list[Path]:
    manifest = json.loads((package / "package_manifest.json").read_text(encoding="utf-8"))
    selected = [
        package / "README.md",
        package / "package_manifest.json",
        package / "aggregate" / "summary.json",
        package / "aggregate" / "summary.csv",
        package / "source" / "manifest.json",
        package / "source" / "data" / "single-palm-manifest.json",
    ]
    for model in manifest["models"]:
        for relative in (
            model["onnx"]["path"],
            model["om_20t"]["path"],
            model["report"]["path"],
        ):
            selected.append(package / relative)
        metadata = package / model["metadata_path"]
        if metadata.is_dir():
            selected.extend(path for path in metadata.rglob("*") if path.is_file())
    unique = sorted({path.resolve() for path in selected})
    missing = [path for path in unique if not path.is_file()]
    if missing:
        raise FileNotFoundError(f"package files missing: {missing}")
    return unique


def validate_package(package: Path) -> dict[str, object]:
    manifest = json.loads((package / "package_manifest.json").read_text(encoding="utf-8"))
    checked = 0
    for model in manifest["models"]:
        for kind in ("onnx", "om_20t", "report"):
            item = model[kind]
            path = package / item["path"]
            if path.stat().st_size != item["bytes"]:
                raise ValueError(f"byte count mismatch: {path}")
            if sha256(path) != item["sha256"]:
                raise ValueError(f"SHA-256 mismatch: {path}")
            checked += 1
    return {
        "models": len(manifest["models"]),
        "checked_files": checked,
        "letterbox_selected": manifest["counts"]["letterbox_selected"],
    }


def main() -> None:
    args = parse_args()
    package = args.package.resolve()
    validation = validate_package(package)
    files = selected_files(package)
    total_bytes = sum(path.stat().st_size for path in files)
    plan = {
        "repo_id": args.repo_id,
        "repo_prefix": args.repo_prefix,
        "endpoint": args.endpoint,
        "files": len(files),
        "bytes": total_bytes,
        **validation,
    }
    if args.dry_run:
        print(json.dumps({**plan, "dry_run": True}, ensure_ascii=False, indent=2))
        return
    operations = [
        CommitOperationAdd(
            path_in_repo=f"{args.repo_prefix}/{path.relative_to(package).as_posix()}",
            path_or_fileobj=str(path),
        )
        for path in files
    ]
    api = HfApi(endpoint=args.endpoint)
    commit = api.create_commit(
        repo_id=args.repo_id,
        repo_type="model",
        revision=args.revision,
        operations=operations,
        commit_message="Add Case4 single-palm-v001 PicoDet models and 20T evidence",
    )
    print(json.dumps({**plan, "commit_oid": commit.oid, "commit_url": commit.commit_url}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
