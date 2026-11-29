"""Local image archive for manual palmprint testing."""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import asdict, dataclass
import json
import os
from pathlib import Path
import re
import shutil
import stat
import tempfile
import threading
import time
from datetime import datetime, timezone
from typing import Any, Callable, Iterator, Mapping
from uuid import uuid4

import cv2
import numpy as np


@dataclass(frozen=True)
class RetentionPolicy:
    """Bounded retention for biometric capture artifacts."""

    max_age_seconds: int | None
    max_entries: int | None
    max_bytes: int | None

    def __post_init__(self) -> None:
        for name in ("max_age_seconds", "max_entries", "max_bytes"):
            value = getattr(self, name)
            if value is not None and (
                isinstance(value, bool) or not isinstance(value, int) or value < 0
            ):
                raise ValueError(f"{name} must be a non-negative integer or None")

    def as_dict(self) -> dict[str, int | None]:
        return asdict(self)


CAPTURE_RETENTION = RetentionPolicy(
    max_age_seconds=30 * 24 * 60 * 60,
    max_entries=1000,
    max_bytes=2 * 1024 * 1024 * 1024,
)
DEBUG_RUN_RETENTION = RetentionPolicy(
    max_age_seconds=7 * 24 * 60 * 60,
    max_entries=20,
    max_bytes=512 * 1024 * 1024,
)


class CaptureStore:
    """Persist original/ROI images and a JSON metadata index."""

    INDEX_NAME = "index.json"
    TRASH_NAME = ".trash"
    CLEANUP_JOURNAL = ".cleanup-journal.json"
    PENDING_TEMPLATE_PURGES = ".pending-template-purges.json"

    def __init__(
        self,
        root: Path,
        *,
        retention: RetentionPolicy | None = None,
        fault_injector: Callable[[str], None] | None = None,
    ) -> None:
        self.root = Path(root).expanduser().resolve()
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        self._set_private_mode(self.root)
        self.retention = retention or CAPTURE_RETENTION
        self._fault_injector = fault_injector
        self._lock = threading.RLock()
        self._transaction_depth = threading.local()
        self.last_cleanup_report: dict[str, Any] = {}
        with self._lock:
            with self._transaction_lock():
                self._recover_cleanup()
        self.last_cleanup_report = self.enforce_retention()

    @property
    def index_path(self) -> Path:
        return self.root / self.INDEX_NAME

    @property
    def _cleanup_journal_path(self) -> Path:
        return self.root / self.CLEANUP_JOURNAL

    @property
    def _pending_template_purges_path(self) -> Path:
        return self.root / self.PENDING_TEMPLATE_PURGES

    @staticmethod
    def _template_purge_key(
        model_id: str, palm_id: str, roi_pipeline_id: str
    ) -> str:
        return "\x1f".join((str(model_id), str(palm_id), str(roi_pipeline_id)))

    def pending_template_purges(self) -> list[dict[str, Any]]:
        """Return durable template-image purge tombstones."""

        with self._lock:
            path = self._pending_template_purges_path
            if not path.is_file():
                return []
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError) as exc:
                raise RuntimeError(
                    f"pending template purge journal is unreadable: {path}"
                ) from exc
            records = payload.get("records") if isinstance(payload, Mapping) else None
            if not isinstance(records, list):
                raise RuntimeError("pending template purge journal has invalid schema")
            return [dict(record) for record in records if isinstance(record, Mapping)]

    def _write_pending_template_purges(self, records: list[dict[str, Any]]) -> None:
        self._atomic_write(
            self._pending_template_purges_path,
            json.dumps(
                {"schema_version": 1, "records": records},
                ensure_ascii=False,
                indent=2,
            ).encode("utf-8"),
        )

    def record_template_purge_pending(self, record: Mapping[str, Any]) -> None:
        """Persist a failed template deletion cleanup for restart recovery."""

        key = self._template_purge_key(
            str(record.get("model_id", "")),
            str(record.get("palm_id", "")),
            str(record.get("roi_pipeline_id", "")),
        )
        with self._lock:
            records = self.pending_template_purges()
            by_key = {
                self._template_purge_key(
                    str(item.get("model_id", "")),
                    str(item.get("palm_id", "")),
                    str(item.get("roi_pipeline_id", "")),
                ): item
                for item in records
            }
            by_key[key] = dict(record)
            self._write_pending_template_purges(list(by_key.values()))

    def clear_template_purge_pending(
        self, model_id: str, palm_id: str, roi_pipeline_id: str
    ) -> None:
        key = self._template_purge_key(model_id, palm_id, roi_pipeline_id)
        with self._lock:
            records = self.pending_template_purges()
            remaining = [
                item
                for item in records
                if self._template_purge_key(
                    str(item.get("model_id", "")),
                    str(item.get("palm_id", "")),
                    str(item.get("roi_pipeline_id", "")),
                )
                != key
            ]
            if len(remaining) != len(records):
                if remaining:
                    self._write_pending_template_purges(remaining)
                else:
                    self._pending_template_purges_path.unlink(missing_ok=True)

    def _checkpoint(self, phase: str) -> None:
        if self._fault_injector is not None:
            self._fault_injector(phase)

    @staticmethod
    def _set_private_mode(path: Path) -> None:
        try:
            mode = stat.S_IRUSR | stat.S_IWUSR
            if path.is_dir():
                mode |= stat.S_IXUSR
            os.chmod(path, mode)
        except OSError:
            pass

    @contextmanager
    def _transaction_lock(self) -> Iterator[None]:
        depth = getattr(self._transaction_depth, "value", 0)
        if depth:
            self._transaction_depth.value = depth + 1
            try:
                yield
            finally:
                self._transaction_depth.value = depth
            return
        handle = (self.root / ".captures.lock").open("a+b")
        locked = False
        self._transaction_depth.value = 1
        try:
            if os.name != "nt":
                import fcntl

                fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
                locked = True
            yield
        finally:
            self._transaction_depth.value = 0
            if locked:
                import fcntl

                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
            handle.close()

    @staticmethod
    def _jsonable(value: Any) -> Any:
        if isinstance(value, dict):
            return {str(key): CaptureStore._jsonable(item) for key, item in value.items()}
        if isinstance(value, (list, tuple)):
            return [CaptureStore._jsonable(item) for item in value]
        if isinstance(value, np.generic):
            return value.item()
        if isinstance(value, Path):
            return value.as_posix()
        if isinstance(value, (str, int, float, bool)) or value is None:
            return value
        return str(value)

    @staticmethod
    def _encode_image(image: Any, extension: str, quality: int | None = None) -> bytes:
        if image is None:
            raise ValueError("image is required")
        array = np.asarray(image)
        if array.size == 0:
            raise ValueError("image is empty")
        if array.dtype != np.uint8:
            array = np.clip(array, 0, 255).astype(np.uint8)
        if array.ndim == 2:
            encoded_input = array
        elif array.ndim == 3 and array.shape[2] >= 3:
            encoded_input = cv2.cvtColor(
                np.ascontiguousarray(array[:, :, :3]), cv2.COLOR_RGB2BGR
            )
        else:
            raise ValueError("image must be grayscale or RGB")
        params = []
        if extension.lower() in {".jpg", ".jpeg"} and quality is not None:
            params = [cv2.IMWRITE_JPEG_QUALITY, int(quality)]
        ok, encoded = cv2.imencode(extension, encoded_input, params)
        if not ok:
            raise ValueError(f"unable to encode {extension} image")
        return encoded.tobytes()

    @staticmethod
    def _atomic_write(path: Path, payload: bytes) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, temporary_name = tempfile.mkstemp(
            prefix=f".{path.name}.", suffix=".tmp", dir=path.parent
        )
        temporary = Path(temporary_name)
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
            CaptureStore._set_private_mode(temporary)
            os.replace(temporary, path)
            CaptureStore._set_private_mode(path)
            try:
                directory_fd = os.open(str(path.parent), os.O_RDONLY)
                try:
                    os.fsync(directory_fd)
                finally:
                    os.close(directory_fd)
            except (OSError, ValueError):
                # Windows does not support opening directories for fsync.
                pass
        finally:
            temporary.unlink(missing_ok=True)

    def _recover_cleanup(self) -> None:
        journal = self._cleanup_journal_path
        if not journal.is_file():
            return
        try:
            payload = json.loads(journal.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise RuntimeError(f"capture cleanup journal is unreadable: {journal}") from exc
        if not isinstance(payload, dict) or payload.get("schema_version") != 1:
            raise RuntimeError("capture cleanup journal has an invalid schema")
        transaction_id = str(payload.get("transaction_id") or "")
        capture_ids = payload.get("capture_ids")
        if not re.fullmatch(r"[0-9a-f]{32}", transaction_id) or not isinstance(
            capture_ids, list
        ):
            raise RuntimeError("capture cleanup journal is incomplete")
        trash = (self.root / self.TRASH_NAME / transaction_id).resolve()
        trash.relative_to(self.root)
        indexed = {str(item.get("capture_id")) for item in self._read_index()}
        for capture_id in capture_ids:
            normalized = str(capture_id)
            source = self._record_dir(normalized)
            if normalized not in indexed:
                continue
            trashed = (trash / normalized).resolve()
            trashed.relative_to(trash)
            if trashed.exists() and not source.exists():
                os.replace(trashed, source)
        shutil.rmtree(trash, ignore_errors=True)
        journal.unlink(missing_ok=True)

    @staticmethod
    def _record_timestamp(record: Mapping[str, Any], path: Path) -> float:
        created = record.get("created_at")
        if isinstance(created, str):
            try:
                value = datetime.fromisoformat(created.replace("Z", "+00:00"))
                if value.tzinfo is None:
                    value = value.replace(tzinfo=timezone.utc)
                return value.timestamp()
            except ValueError:
                pass
        try:
            return path.stat().st_mtime
        except OSError:
            return time.time()

    @staticmethod
    def _directory_size(path: Path) -> int:
        total = 0
        try:
            for root, directories, files in os.walk(path):
                directories[:] = [
                    name for name in directories if not Path(root, name).is_symlink()
                ]
                for filename in files:
                    candidate = Path(root, filename)
                    try:
                        if candidate.is_file() and not candidate.is_symlink():
                            total += candidate.stat().st_size
                    except OSError:
                        continue
        except OSError:
            return total
        return total

    @staticmethod
    def _over_quota(
        entries: int,
        total_bytes: int,
        policy: RetentionPolicy,
    ) -> list[str]:
        reasons: list[str] = []
        if policy.max_entries is not None and entries > policy.max_entries:
            reasons.append("count")
        if policy.max_bytes is not None and total_bytes > policy.max_bytes:
            reasons.append("bytes")
        return reasons

    def _enforce_retention_locked(
        self, protected_capture_ids: set[str]
    ) -> dict[str, Any]:
        records = self._read_index()
        now = time.time()
        rows: list[dict[str, Any]] = []
        seen: set[str] = set()
        for record in records:
            capture_id = str(record.get("capture_id"))
            if capture_id in seen:
                continue
            seen.add(capture_id)
            try:
                directory = self._record_dir(capture_id)
            except ValueError:
                continue
            if not directory.is_dir():
                continue
            size = self._directory_size(directory)
            rows.append(
                {
                    "capture_id": capture_id,
                    "created_at": self._record_timestamp(record, directory),
                    "bytes": size,
                }
            )
        rows.sort(key=lambda item: (item["created_at"], item["capture_id"]))
        selected: set[str] = set()
        policy = self.retention
        if policy.max_age_seconds is not None:
            selected.update(
                item["capture_id"]
                for item in rows
                if item["capture_id"] not in protected_capture_ids
                and now - float(item["created_at"]) >= policy.max_age_seconds
            )
        remaining = [item for item in rows if item["capture_id"] not in selected]
        if policy.max_entries is not None:
            excess = max(0, len(remaining) - policy.max_entries)
            needed = excess
            for item in remaining:
                if needed <= 0:
                    break
                if item["capture_id"] in protected_capture_ids:
                    continue
                selected.add(item["capture_id"])
                needed -= 1
        remaining = [item for item in rows if item["capture_id"] not in selected]
        if policy.max_bytes is not None:
            total = sum(int(item["bytes"]) for item in remaining)
            for item in remaining:
                if total <= policy.max_bytes:
                    break
                if item["capture_id"] in protected_capture_ids:
                    continue
                selected.add(item["capture_id"])
                total -= int(item["bytes"])
        before_bytes = sum(int(item["bytes"]) for item in rows)
        removed = self.cleanup_many(sorted(selected)) if selected else 0
        remaining_rows = [
            item for item in rows if item["capture_id"] not in selected
        ]
        after_bytes = sum(int(item["bytes"]) for item in remaining_rows)
        report = {
            "schema_version": 1,
            "checked_at": datetime.now(timezone.utc).isoformat(),
            "policy": policy.as_dict(),
            "before": {"captures": len(rows), "bytes": before_bytes},
            "selected": sorted(selected),
            "removed_count": removed,
            "after": {"captures": len(remaining_rows), "bytes": after_bytes},
            "quota_exceeded_after": self._over_quota(
                len(remaining_rows), after_bytes, policy
            ),
            "protected": sorted(protected_capture_ids),
        }
        return report

    def enforce_retention(
        self, *, protected_capture_ids: set[str] | None = None
    ) -> dict[str, Any]:
        """Apply age/count/byte quotas and return a machine-readable report."""

        protected = {str(item) for item in (protected_capture_ids or set())}
        with self._lock:
            with self._transaction_lock():
                report = self._enforce_retention_locked(protected)
        self.last_cleanup_report = report
        return report

    def _read_index(self) -> list[dict[str, Any]]:
        if not self.index_path.is_file():
            return []
        try:
            payload = json.loads(self.index_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise RuntimeError(f"capture index is unreadable: {self.index_path}") from exc
        if not isinstance(payload, list):
            raise RuntimeError("capture index must contain a list")
        return [item for item in payload if isinstance(item, dict) and item.get("capture_id")]

    def _write_index(self, records: list[dict[str, Any]]) -> None:
        self._atomic_write(
            self.index_path,
            json.dumps(records, ensure_ascii=False, indent=2).encode("utf-8"),
        )

    def _record_dir(self, capture_id: str) -> Path:
        if (
            not capture_id
            or capture_id.startswith(".")
            or Path(capture_id).name != capture_id
        ):
            raise ValueError("invalid capture_id")
        path = (self.root / capture_id).resolve()
        try:
            path.relative_to(self.root)
        except ValueError as exc:
            raise ValueError("capture path escapes capture root") from exc
        return path

    def _record_paths(self, capture_id: str) -> dict[str, Path]:
        directory = self._record_dir(capture_id)
        return {
            "directory": directory,
            "original": directory / "original.jpg",
            "roi": directory / "roi.png",
            "metadata": directory / "metadata.json",
        }

    def save(
        self,
        *,
        original: Any,
        roi: Any | None,
        metadata: dict[str, Any],
        capture_id: str | None = None,
    ) -> dict[str, Any]:
        capture_id = str(capture_id or uuid4().hex)
        paths = self._record_paths(capture_id)
        original_payload = self._encode_image(original, ".jpg", 92)
        roi_payload = self._encode_image(roi, ".png") if roi is not None else None
        record = {
            "capture_id": capture_id,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "purpose": "recognition",
            "source": "upload",
            "model_id": None,
            "backend": "npu",
            "precision": "mixed_fp16",
            "device": None,
            "requested_resolution": None,
            "actual_resolution": None,
            "original_path": f"captures/{capture_id}/original.jpg",
            "roi_path": f"captures/{capture_id}/roi.png" if roi_payload is not None else None,
            "roi_ok": roi is not None,
            "quality": {},
            "accepted": False,
            "score": 0.0,
            "status": "saved",
            "timing": {},
            "user_id": None,
            "user_name": None,
            "palm_id": None,
            "person_id": None,
            "display_name": None,
            "palm_side": None,
            "roi_pipeline_id": None,
            "template_deleted": False,
        }
        record.update(self._jsonable(metadata))
        record["capture_id"] = capture_id
        record["original_path"] = f"captures/{capture_id}/original.jpg"
        record["roi_path"] = f"captures/{capture_id}/roi.png" if roi_payload is not None else None
        created_directory: Path | None = None
        committed = False
        try:
            with self._lock:
                with self._transaction_lock():
                    if paths["directory"].exists():
                        raise FileExistsError(f"capture already exists: {capture_id}")
                    paths["directory"].mkdir(parents=True, exist_ok=False)
                    created_directory = paths["directory"]
                    self._set_private_mode(created_directory)
                    self._checkpoint("capture_directory_created")
                    self._atomic_write(paths["original"], original_payload)
                    if roi_payload is not None:
                        self._atomic_write(paths["roi"], roi_payload)
                    self._atomic_write(
                        paths["metadata"],
                        json.dumps(record, ensure_ascii=False, indent=2).encode("utf-8"),
                    )
                    records = self._read_index()
                    records.append(record)
                    self._write_index(records)
                    committed = True
        except Exception:
            # Only roll back the directory created by this invocation. If the
            # index replacement landed before a later failure was surfaced,
            # retain the record and treat the capture as committed.
            if created_directory is not None and not committed:
                try:
                    committed = any(
                        str(item.get("capture_id")) == capture_id
                        for item in self._read_index()
                    )
                except Exception:
                    committed = False
                if not committed:
                    shutil.rmtree(created_directory, ignore_errors=True)
            if not committed:
                raise
        retention = self.enforce_retention(protected_capture_ids={capture_id})
        result = dict(record)
        result["retention"] = retention
        return result

    def update_metadata(self, capture_id: str, **updates: Any) -> dict[str, Any]:
        with self._lock:
            with self._transaction_lock():
                records = self._read_index()
                for record in records:
                    if record.get("capture_id") == capture_id:
                        record.update(self._jsonable(updates))
                        paths = self._record_paths(capture_id)
                        self._atomic_write(
                            paths["metadata"],
                            json.dumps(record, ensure_ascii=False, indent=2).encode("utf-8"),
                        )
                        self._write_index(records)
                        return record
        raise KeyError(f"capture not found: {capture_id}")

    def save_multi(
        self, *, original: Any, rois: Mapping[int, Any], metadata: dict[str, Any]
    ) -> dict[str, Any]:
        """Archive one frame and its independently indexed palm crops."""
        encoded = {}
        for index, roi in rois.items():
            if not isinstance(index, int) or index < 1:
                raise ValueError("hand index must be a positive integer")
            encoded[index] = self._encode_image(roi, ".png")
        record = self.save(original=original, roi=None, metadata=metadata)
        capture_id = record["capture_id"]
        paths = {}
        try:
            for index, payload in encoded.items():
                filename = f"roi_{index:03d}.png"
                self._atomic_write(self._record_dir(capture_id) / filename, payload)
                paths[str(index)] = f"captures/{capture_id}/{filename}"
            return self.update_metadata(capture_id, roi_paths=paths, roi_ok=bool(paths))
        except Exception:
            self.cleanup(capture_id)
            raise

    def list(
        self,
        *,
        model_id: str | None = None,
        purpose: str | None = None,
        limit: int = 200,
    ) -> list[dict[str, Any]]:
        if limit < 1:
            raise ValueError("limit must be positive")
        with self._lock:
            records = self._read_index()
        filtered = [
            record
            for record in records
            if (model_id is None or record.get("model_id") == model_id)
            and (purpose is None or record.get("purpose") == purpose)
        ]
        return list(reversed(filtered[-limit:]))

    def get(self, capture_id: str) -> dict[str, Any]:
        for record in self.list(limit=1_000_000):
            if record.get("capture_id") == capture_id:
                return record
        raise KeyError(f"capture not found: {capture_id}")

    def path_for(self, capture_id: str, kind: str) -> Path:
        directory = self._record_dir(capture_id)
        if kind not in {"original", "roi"}:
            raise ValueError("invalid capture kind")
        record = self.get(capture_id)
        relative = record.get(f"{kind}_path")
        if not relative:
            raise FileNotFoundError(f"capture has no {kind}: {capture_id}")
        filename = "original.jpg" if kind == "original" else "roi.png"
        if relative != f"captures/{capture_id}/{filename}":
            raise ValueError("capture path does not match its record")
        path = (directory / filename).resolve()
        path.relative_to(self.root)
        if not path.is_file():
            raise FileNotFoundError(str(path))
        return path

    def cleanup_many(self, capture_ids: list[str] | tuple[str, ...] | set[str]) -> int:
        """Remove captures through a journaled trash move and atomic index update."""

        requested = {str(capture_id) for capture_id in capture_ids if capture_id}
        if not requested:
            return 0
        for capture_id in requested:
            self._record_dir(capture_id)
        with self._lock:
            with self._transaction_lock():
                records = self._read_index()
                found = [
                    str(record["capture_id"])
                    for record in records
                    if str(record.get("capture_id")) in requested
                    and self._record_dir(str(record["capture_id"])).is_dir()
                ]
                if not found:
                    return 0
                transaction_id = uuid4().hex
                trash_root = self.root / self.TRASH_NAME
                trash_dir = (trash_root / transaction_id).resolve()
                try:
                    trash_dir.relative_to(self.root)
                except ValueError as exc:
                    raise RuntimeError("capture trash path escaped the capture root") from exc
                trash_root.mkdir(parents=True, exist_ok=True, mode=0o700)
                self._set_private_mode(trash_root)
                trash_dir.mkdir(mode=0o700)
                self._set_private_mode(trash_dir)
                journal = {
                    "schema_version": 1,
                    "transaction_id": transaction_id,
                    "capture_ids": found,
                    "created_at": datetime.now(timezone.utc).isoformat(),
                }
                self._atomic_write(
                    self._cleanup_journal_path,
                    json.dumps(journal, ensure_ascii=False).encode("utf-8"),
                )
                moved: list[str] = []
                committed = False
                try:
                    for capture_id in found:
                        os.replace(self._record_dir(capture_id), trash_dir / capture_id)
                        moved.append(capture_id)
                    self._checkpoint("capture_dirs_trashed")
                    try:
                        self._write_index(
                            [
                                record
                                for record in records
                                if str(record.get("capture_id")) not in requested
                            ]
                        )
                        committed = True
                    except Exception:
                        try:
                            indexed = {
                                str(record.get("capture_id"))
                                for record in self._read_index()
                            }
                        except Exception:
                            indexed = set(found)
                        committed = not any(
                            capture_id in indexed for capture_id in found
                        )
                        if not committed:
                            raise
                    self._checkpoint("capture_index_committed")
                except Exception:
                    if committed:
                        # The index update is the commit point. A failure in
                        # post-commit diagnostics must not turn a committed
                        # cleanup into a reported rollback.
                        pass
                    else:
                        restore_failures: list[str] = []
                        try:
                            indexed = {
                                str(record.get("capture_id"))
                                for record in self._read_index()
                            }
                        except Exception:
                            indexed = set(found)
                        for capture_id in reversed(moved):
                            if capture_id not in indexed:
                                continue
                            source = trash_dir / capture_id
                            destination = self._record_dir(capture_id)
                            if destination.exists():
                                restore_failures.append(capture_id)
                                continue
                            try:
                                os.replace(source, destination)
                            except OSError:
                                restore_failures.append(capture_id)
                        if restore_failures:
                            raise RuntimeError(
                                "capture cleanup failed and rollback is pending: "
                                + ", ".join(restore_failures)
                            )
                        self._cleanup_journal_path.unlink(missing_ok=True)
                        shutil.rmtree(trash_dir, ignore_errors=True)
                        raise
                try:
                    shutil.rmtree(trash_dir)
                except OSError as exc:
                    raise RuntimeError(
                        "capture cleanup committed but trash purge is pending"
                    ) from exc
                self._cleanup_journal_path.unlink(missing_ok=True)
        return len(found)

    def purge_template(
        self,
        *,
        model_id: str,
        palm_id: str,
        keep_capture_ids: set[str] | None = None,
        roi_pipeline_id: str | None = None,
    ) -> int:
        """Actually remove enrollment images belonging to one stable palm."""

        keep = keep_capture_ids or set()
        with self._lock:
            records = self._read_index()
        matching = [
            str(record["capture_id"])
            for record in records
            if record.get("model_id") == model_id
            and str(record.get("palm_id") or record.get("user_id")) == palm_id
            and str(record.get("capture_id")) not in keep
            and (roi_pipeline_id is None or record.get("roi_pipeline_id") == roi_pipeline_id)
        ]
        return self.cleanup_many(matching)

    def mark_template_deleted(self, *, model_id: str, user_id: str) -> int:
        """Compatibility alias: template deletion now removes biometric files."""

        return self.purge_template(model_id=model_id, palm_id=user_id)

    def cleanup(self, capture_id: str) -> bool:
        return bool(self.cleanup_many([capture_id]))


class DetectorDebugCaptureStore:
    """Bounded, opt-in archive of full frames used by the live detector.

    This store is intentionally separate from enrollment/recognition captures.
    It is disabled by default, creates a per-process run directory only after
    its first write, and never writes images when disabled. Each saved frame has
    an original JPEG, a box/label overlay JPEG, and a JSON sidecar so a later
    inspection can relate a palm detection to the raw detector output.
    """

    def __init__(
        self,
        root: Path,
        *,
        enabled: bool,
        max_frames: int,
        min_interval_seconds: float,
        retention: RetentionPolicy | None = None,
    ) -> None:
        if max_frames < 1:
            raise ValueError("max_frames must be positive")
        if min_interval_seconds < 0:
            raise ValueError("min_interval_seconds must be non-negative")
        self.root = Path(root).expanduser().resolve()
        self.enabled = bool(enabled)
        self.max_frames = int(max_frames)
        self.min_interval_seconds = float(min_interval_seconds)
        self.retention = retention or DEBUG_RUN_RETENTION
        self._lock = threading.RLock()
        self._run_dir: Path | None = None
        self._stored_frames = 0
        self._last_saved_monotonic = 0.0
        self.last_cleanup_report: dict[str, Any] = {}
        if self.root.is_dir():
            with self._lock:
                self._recover_run_trash()
                self.last_cleanup_report = self._enforce_run_retention(set())

    def status(self) -> dict[str, Any]:
        with self._lock:
            return {
                "enabled": self.enabled,
                "stored_frames": self._stored_frames,
                "max_frames": self.max_frames,
                "min_interval_seconds": self.min_interval_seconds,
                "run_id": self._run_dir.name if self._run_dir is not None else None,
                "retention": self.retention.as_dict(),
                "last_cleanup_report": self.last_cleanup_report,
            }

    def _recover_run_trash(self) -> None:
        trash = self.root / CaptureStore.TRASH_NAME
        if trash.exists():
            for candidate in trash.iterdir():
                resolved = candidate.resolve()
                try:
                    resolved.relative_to(trash.resolve())
                except ValueError:
                    continue
                if resolved.is_dir():
                    shutil.rmtree(resolved, ignore_errors=True)
                else:
                    resolved.unlink(missing_ok=True)
            trash.rmdir()

    def _enforce_run_retention(self, protected: set[str]) -> dict[str, Any]:
        now = time.time()
        rows: list[dict[str, Any]] = []
        if self.root.is_dir():
            for candidate in self.root.iterdir():
                if (
                    not candidate.is_dir()
                    or not candidate.name.startswith("detector-debug-")
                    or candidate.is_symlink()
                ):
                    continue
                rows.append(
                    {
                        "run_id": candidate.name,
                        "created_at": candidate.stat().st_mtime,
                        "bytes": CaptureStore._directory_size(candidate),
                    }
                )
        rows.sort(key=lambda item: (item["created_at"], item["run_id"]))
        selected: set[str] = set()
        if self.retention.max_age_seconds is not None:
            selected.update(
                item["run_id"]
                for item in rows
                if item["run_id"] not in protected
                and now - float(item["created_at"]) >= self.retention.max_age_seconds
            )
        remaining = [item for item in rows if item["run_id"] not in selected]
        if self.retention.max_entries is not None:
            needed = max(0, len(remaining) - self.retention.max_entries)
            for item in remaining:
                if needed <= 0:
                    break
                if item["run_id"] in protected:
                    continue
                selected.add(item["run_id"])
                needed -= 1
        remaining = [item for item in rows if item["run_id"] not in selected]
        if self.retention.max_bytes is not None:
            total = sum(int(item["bytes"]) for item in remaining)
            for item in remaining:
                if total <= self.retention.max_bytes:
                    break
                if item["run_id"] in protected:
                    continue
                selected.add(item["run_id"])
                total -= int(item["bytes"])
        removed = 0
        if selected and self.root.is_dir():
            trash = self.root / CaptureStore.TRASH_NAME
            transaction = trash / uuid4().hex
            transaction.mkdir(parents=True, exist_ok=False, mode=0o700)
            CaptureStore._set_private_mode(trash)
            CaptureStore._set_private_mode(transaction)
            for run_id in sorted(selected):
                source = self.root / run_id
                if source.is_dir() and not source.is_symlink():
                    os.replace(source, transaction / run_id)
                    removed += 1
            shutil.rmtree(transaction)
            try:
                trash.rmdir()
            except OSError:
                pass
        remaining_rows = [item for item in rows if item["run_id"] not in selected]
        report = {
            "schema_version": 1,
            "checked_at": datetime.now(timezone.utc).isoformat(),
            "policy": self.retention.as_dict(),
            "before": {
                "runs": len(rows),
                "bytes": sum(int(item["bytes"]) for item in rows),
            },
            "selected": sorted(selected),
            "removed_count": removed,
            "after": {
                "runs": len(remaining_rows),
                "bytes": sum(int(item["bytes"]) for item in remaining_rows),
            },
            "quota_exceeded_after": CaptureStore._over_quota(
                len(remaining_rows),
                sum(int(item["bytes"]) for item in remaining_rows),
                self.retention,
            ),
            "protected": sorted(protected),
        }
        return report

    def _ensure_run_dir(self) -> Path:
        if self._run_dir is None:
            self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
            CaptureStore._set_private_mode(self.root)
            name = datetime.now(timezone.utc).strftime("detector-debug-%Y%m%dT%H%M%SZ")
            run_dir = (self.root / f"{name}-{uuid4().hex[:8]}").resolve()
            run_dir.relative_to(self.root)
            run_dir.mkdir(mode=0o700)
            CaptureStore._set_private_mode(run_dir)
            self._run_dir = run_dir
        return self._run_dir

    @staticmethod
    def _annotate(image_rgb: Any, detections: list[dict[str, Any]]) -> np.ndarray:
        image = np.asarray(image_rgb)
        if image.ndim != 3 or image.shape[2] < 3:
            raise ValueError("debug image must be RGB")
        rgb = np.ascontiguousarray(image[:, :, :3], dtype=np.uint8)
        canvas = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
        height, width = canvas.shape[:2]
        for item in detections:
            box = item.get("bbox_xyxy") if isinstance(item, dict) else None
            if not isinstance(box, (list, tuple)) or len(box) != 4:
                continue
            try:
                left, top, right, bottom = (int(round(float(value))) for value in box)
            except (TypeError, ValueError):
                continue
            left, right = sorted((max(0, min(left, width - 1)), max(0, min(right, width - 1))))
            top, bottom = sorted((max(0, min(top, height - 1)), max(0, min(bottom, height - 1))))
            if right <= left or bottom <= top:
                continue
            score = float(item.get("detection_score", 0.0))
            color = (80, 210, 80)
            cv2.rectangle(canvas, (left, top), (right, bottom), color, 2)
            cv2.putText(
                canvas,
                f"palm {score:.3f}",
                (left, max(16, top - 6)),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.55,
                color,
                2,
                cv2.LINE_AA,
            )
        return cv2.cvtColor(canvas, cv2.COLOR_BGR2RGB)

    def maybe_save(
        self,
        *,
        image_rgb: Any,
        device: str,
        requested_resolution: str,
        detections: list[dict[str, Any]],
        detection_ms: float,
        detector_debug: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if not self.enabled:
            return {**self.status(), "saved": False, "reason": "disabled"}
        now_monotonic = time.monotonic()
        with self._lock:
            if self._stored_frames >= self.max_frames:
                return {**self.status(), "saved": False, "reason": "frame_limit_reached"}
            if now_monotonic - self._last_saved_monotonic < self.min_interval_seconds:
                return {**self.status(), "saved": False, "reason": "interval_not_elapsed"}
            image = np.asarray(image_rgb)
            if image.ndim != 3 or image.shape[2] < 3:
                raise ValueError("debug image must be RGB")
            height, width = image.shape[:2]
            run_dir = self._ensure_run_dir()
            sequence = self._stored_frames + 1
            stem = f"frame-{sequence:04d}"
            original_path = run_dir / f"{stem}.jpg"
            overlay_path = run_dir / f"{stem}-overlay.jpg"
            metadata_path = run_dir / f"{stem}.json"
            metadata = {
                "schema_version": 1,
                "captured_at": datetime.now(timezone.utc).isoformat(),
                "device": str(device),
                "requested_resolution": str(requested_resolution),
                "actual_resolution": f"{int(width)}x{int(height)}",
                "detection_ms": float(detection_ms),
                "detections": CaptureStore._jsonable(detections),
                "detector_debug": CaptureStore._jsonable(detector_debug),
                "original_file": original_path.name,
                "overlay_file": overlay_path.name,
            }
            try:
                CaptureStore._atomic_write(original_path, CaptureStore._encode_image(image, ".jpg", 92))
                CaptureStore._atomic_write(
                    overlay_path,
                    CaptureStore._encode_image(self._annotate(image, detections), ".jpg", 92),
                )
                CaptureStore._atomic_write(
                    metadata_path,
                    json.dumps(metadata, ensure_ascii=False, indent=2).encode("utf-8"),
                )
            except Exception:
                original_path.unlink(missing_ok=True)
                overlay_path.unlink(missing_ok=True)
                metadata_path.unlink(missing_ok=True)
                raise
            self._stored_frames = sequence
            self._last_saved_monotonic = now_monotonic
            self.last_cleanup_report = self._enforce_run_retention({run_dir.name})
            return {
                **self.status(),
                "saved": True,
                "reason": "saved",
                "sequence": sequence,
                "retention": self.last_cleanup_report,
            }
