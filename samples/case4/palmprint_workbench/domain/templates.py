"""Atomic per-model palm template storage and NumPy search."""

from __future__ import annotations

import base64
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import tempfile
import struct
import stat
import threading
import time
from contextlib import contextmanager
from typing import Any, TYPE_CHECKING, Callable
from uuid import uuid4

import numpy as np

from ..config import ROI_PIPELINE_ID, TEMPLATE_DIR, TOP_K
if TYPE_CHECKING:
    from ..runtime.adapters import PalmAdapter


class TemplateStore:
    _PLAIN_MAGIC = b"PWST1\x00"
    _ENCRYPTED_MAGIC = b"PWEN1\x00"
    _AAD = b"palmprint-template-v1"
    _MODEL_ID = re.compile(r"^[a-z0-9][a-z0-9_.-]{0,127}$")
    _POINTER_SUFFIX = ".current.json"
    _JOURNAL_SUFFIX = ".journal.json"
    _GENERATION_ROOT = ".template-generations"

    def __init__(
        self,
        root: Path = TEMPLATE_DIR,
        *,
        key_file: Path | None = None,
        require_encryption: bool | None = None,
        defer_key_error: bool = False,
        fault_injector: Callable[[str], None] | None = None,
    ) -> None:
        self.root = Path(root).expanduser().resolve()
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        self._set_private_mode(self.root)
        self.lock = threading.RLock()
        self._transaction_depth = threading.local()
        self._fault_injector = fault_injector
        # This frozen release is for internal manual testing.  Keep template
        # bytes inspectable and local; encryption is deferred to a future
        # production release and is not activated by environment variables.
        self.key_file = None
        self.require_encryption = False
        self._key = None
        self._persistence_blocked = False
        with self._transaction_lock():
            self._recover_pending_transactions()

    def _checkpoint(self, phase: str) -> None:
        if self._fault_injector is not None:
            self._fault_injector(phase)

    @classmethod
    def _safe_model_id(cls, model_id: Any) -> str:
        normalized = str(model_id or "").strip()
        if not cls._MODEL_ID.fullmatch(normalized):
            raise ValueError(f"invalid template model_id: {model_id!r}")
        return normalized

    def _contained(self, path: Path, *, parent: Path | None = None) -> Path:
        root = (parent or self.root).resolve()
        resolved = path.resolve()
        try:
            resolved.relative_to(root)
        except ValueError as exc:
            raise ValueError(f"template path escapes its approved root: {path}") from exc
        return resolved

    def _pointer_path(self, model_id: str) -> Path:
        safe_id = self._safe_model_id(model_id)
        return self._contained(self.root / f".{safe_id}{self._POINTER_SUFFIX}")

    def _journal_path(self, model_id: str) -> Path:
        safe_id = self._safe_model_id(model_id)
        return self._contained(self.root / f".{safe_id}{self._JOURNAL_SUFFIX}")

    def _generation_root_for(self, model_id: str) -> Path:
        safe_id = self._safe_model_id(model_id)
        return self._contained(self.root / self._GENERATION_ROOT / safe_id)

    def _legacy_paths(self, model_id: str) -> tuple[Path, ...]:
        safe_id = self._safe_model_id(model_id)
        return (
            self._contained(self.root / f"{safe_id}.npz"),
            self._contained(self.root / f"{safe_id}.json"),
            self._contained(self.root / f"{safe_id}.pstore"),
            self._contained(self.root / f"{safe_id}.pstore.bak"),
            self._contained(self.root / f"{safe_id}.pstore.previous"),
            self._contained(self.root / f"{safe_id}.pstore.version.json"),
        )

    @staticmethod
    def _set_private_mode(path: Path) -> None:
        """Keep template files readable only by the service account."""

        try:
            mode = stat.S_IRUSR | stat.S_IWUSR
            if path.is_dir():
                mode |= stat.S_IXUSR
            os.chmod(path, mode)
        except OSError:
            # Windows and some mounted filesystems do not implement POSIX modes.
            pass

    @classmethod
    def _read_key(cls, path: Path | None) -> bytes | None:
        if path is None:
            return None
        try:
            if os.name != "nt" and stat.S_IMODE(path.stat().st_mode) & 0o077:
                raise PermissionError(
                    f"Template key file must not be group/world accessible: {path}"
                )
            raw = path.read_bytes().strip()
        except OSError as exc:
            raise RuntimeError(f"Unable to read template key file: {path}") from exc
        if len(raw) == 32:
            return raw
        try:
            decoded = base64.b64decode(raw, validate=True)
            if len(decoded) == 32:
                return decoded
        except (ValueError, TypeError):
            pass
        try:
            decoded = bytes.fromhex(raw.decode("ascii"))
            if len(decoded) == 32:
                return decoded
        except (UnicodeDecodeError, ValueError):
            pass
        raise ValueError("Template key must be 32 raw bytes, hex, or base64")

    @classmethod
    def _crypto(cls, key: bytes):
        try:
            from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        except ImportError as exc:
            raise RuntimeError(
                "Template encryption requires the cryptography package"
            ) from exc
        return AESGCM(key)

    def _paths(self, model_id: str) -> tuple[Path, Path]:
        legacy = self._legacy_paths(model_id)
        return legacy[0], legacy[1]

    def _store_path(self, model_id: str) -> Path:
        return self._legacy_paths(model_id)[2]

    def _backup_path(self, model_id: str) -> Path:
        """Return the legacy recovery path retained for migration cleanup."""

        return self._legacy_paths(model_id)[3]

    def _previous_path(self, model_id: str) -> Path:
        """Return the legacy second-level recovery path."""

        return self._legacy_paths(model_id)[4]

    def _version_path(self, model_id: str) -> Path:
        return self._legacy_paths(model_id)[5]

    def _person_sequence_path(self) -> Path:
        """Return the monotonic local counter for automatically assigned people."""

        return self.root / "person-sequence.json"

    @staticmethod
    def _person_number(person_id: Any) -> int:
        value = str(person_id or "")
        if not value.startswith("P-"):
            return 0
        suffix = value[2:]
        return int(suffix) if suffix.isdecimal() else 0

    def _assigned_person_high_watermark(self) -> int:
        """Find the largest historic automatic ID across current namespaces."""

        high_watermark = 0
        model_ids: set[str] = set()
        for path in self.root.glob("*.pstore"):
            model_ids.add(path.name[: -len(".pstore")])
        for path in self.root.glob(f".*{self._POINTER_SUFFIX}"):
            model_ids.add(path.name[1 : -len(self._POINTER_SUFFIX)])
        for model_id in sorted(model_ids):
            try:
                _, metadata = self.load(model_id)
            except (OSError, RuntimeError, ValueError):
                continue
            for item in metadata:
                high_watermark = max(
                    high_watermark,
                    self._person_number(item.get("person_id") or item.get("user_name")),
                )
        return high_watermark

    def allocate_person_id(self) -> str:
        """Reserve and persist the next stable automatic person identifier.

        The reservation happens before capture starts.  Cancelled sessions may
        leave a gap, but an identifier is never reused after a service restart
        or a concurrent request.
        """

        with self.lock:
            with self._transaction_lock():
                try:
                    payload = json.loads(
                        self._person_sequence_path().read_text(encoding="utf-8")
                    )
                    persisted_next = int(payload.get("next_number", 1))
                except (OSError, ValueError, TypeError, AttributeError):
                    persisted_next = 1
                next_number = max(
                    1, persisted_next, self._assigned_person_high_watermark() + 1
                )
                self._atomic_write(
                    self._person_sequence_path(),
                    json.dumps(
                        {"schema_version": 1, "next_number": next_number + 1},
                        separators=(",", ":"),
                    ).encode("utf-8"),
                )
                return f"P-{next_number:06d}"

    def readiness(self) -> dict[str, Any]:
        """Return non-sensitive storage readiness information for health APIs."""

        with self.lock:
            files = list(self.root.iterdir()) if self.root.is_dir() else []
            legacy_files = [
                path
                for path in files
                if (
                    path.name.endswith(".npz")
                    or path.name.endswith(".pstore")
                    or path.name.endswith(".pstore.bak")
                    or path.name.endswith(".pstore.previous")
                    or path.name.endswith(".pstore.version.json")
                    or (
                        path.suffix.lower() == ".json"
                        and not path.name.startswith(".")
                        and path.name != "person-sequence.json"
                    )
                )
            ]
            pointer_files = list(self.root.glob(f".*{self._POINTER_SUFFIX}"))
            generator_files = list(
                (self.root / self._GENERATION_ROOT).glob("*/generation-*/store.pstore")
            ) if (self.root / self._GENERATION_ROOT).is_dir() else []
            encrypted_files = []
            for path in generator_files:
                try:
                    if path.read_bytes().startswith(self._ENCRYPTED_MAGIC):
                        encrypted_files.append(path)
                except OSError:
                    encrypted_files.append(path)
            if self.require_encryption and self._key is None:
                reason = "missing_external_key"
                ready = False
            elif self.require_encryption and legacy_files:
                reason = "legacy_plaintext_store_present"
                ready = False
            else:
                reason = "ready"
                ready = True
            return {
                "ready": ready,
                "encryption_required": self.require_encryption,
                "key_configured": self._key is not None,
                "legacy_plaintext_present": bool(legacy_files),
                "store_count": len(pointer_files),
                "encrypted_store_count": len(encrypted_files),
                "reason": reason,
            }

    @classmethod
    def _pack(cls, codes: np.ndarray, metadata: list[dict[str, Any]]) -> bytes:
        encoded_codes = io.BytesIO()
        np.savez_compressed(encoded_codes, codes=np.ascontiguousarray(codes))
        encoded_metadata = json.dumps(
            metadata, ensure_ascii=False, separators=(",", ":")
        ).encode("utf-8")
        encoded_array = encoded_codes.getvalue()
        header = struct.pack(">QQ", len(encoded_array), len(encoded_metadata))
        return cls._PLAIN_MAGIC + header + encoded_array + encoded_metadata

    @classmethod
    def _unpack(cls, payload: bytes) -> tuple[np.ndarray, list[dict[str, Any]], bool]:
        encrypted = payload.startswith(cls._ENCRYPTED_MAGIC)
        if encrypted:
            raise ValueError("encrypted payload requires a key")
        if not payload.startswith(cls._PLAIN_MAGIC):
            raise ValueError("unknown template store format")
        header_size = len(cls._PLAIN_MAGIC) + 16
        if len(payload) < header_size:
            raise ValueError("truncated template store")
        codes_size, metadata_size = struct.unpack(
            ">QQ", payload[len(cls._PLAIN_MAGIC) : header_size]
        )
        codes_start = header_size
        metadata_start = codes_start + codes_size
        metadata_end = metadata_start + metadata_size
        if metadata_end != len(payload):
            raise ValueError("template store length mismatch")
        with np.load(io.BytesIO(payload[codes_start:metadata_start]), allow_pickle=False) as data:
            codes = np.asarray(data["codes"])
        metadata = json.loads(payload[metadata_start:metadata_end].decode("utf-8"))
        if not isinstance(metadata, list):
            raise ValueError("template metadata must be a list")
        return codes, metadata, False

    def _encode_store(self, codes: np.ndarray, metadata: list[dict[str, Any]]) -> bytes:
        plain = self._pack(codes, metadata)
        if self._key is None:
            return plain
        nonce = os.urandom(12)
        encrypted = self._crypto(self._key).encrypt(nonce, plain, self._AAD)
        return self._ENCRYPTED_MAGIC + nonce + encrypted

    def _decode_store(self, payload: bytes) -> tuple[np.ndarray, list[dict[str, Any]]]:
        if payload.startswith(self._ENCRYPTED_MAGIC):
            raise RuntimeError(
                "Encrypted template files are not supported by the internal-test release"
            )
        if self.require_encryption:
            raise RuntimeError("Plaintext template store is not allowed in release mode")
        decoded, metadata, _ = self._unpack(payload)
        return decoded, metadata

    def _read_json_object(self, path: Path) -> dict[str, Any]:
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise RuntimeError(f"template metadata is unreadable: {path}") from exc
        if not isinstance(payload, dict):
            raise RuntimeError(f"template metadata must be an object: {path}")
        return payload

    def _pointer_entry(
        self, value: Any, model_id: str
    ) -> dict[str, Any] | None:
        if value is None:
            return None
        if not isinstance(value, dict):
            raise RuntimeError(f"invalid generation entry for {model_id}")
        relative = value.get("path")
        digest = value.get("sha256")
        generation = value.get("generation")
        if (
            not isinstance(relative, str)
            or not isinstance(digest, str)
            or not re.fullmatch(r"[0-9a-f]{64}", digest)
            or isinstance(generation, bool)
            or not isinstance(generation, int)
            or generation < 1
        ):
            raise RuntimeError(f"invalid generation entry for {model_id}")
        path = self._contained(
            self.root / relative,
            parent=self._generation_root_for(model_id),
        )
        if not path.is_file():
            raise FileNotFoundError(path)
        return {
            "path": path.relative_to(self.root).as_posix(),
            "sha256": digest,
            "generation": generation,
            "size": int(value.get("size", path.stat().st_size)),
        }

    def _read_pointer(self, model_id: str) -> dict[str, Any] | None:
        path = self._pointer_path(model_id)
        if not path.is_file():
            return None
        payload = self._read_json_object(path)
        if payload.get("schema_version") != 2 or payload.get("model_id") != model_id:
            raise RuntimeError(f"invalid current pointer for {model_id}")
        current = self._pointer_entry(payload.get("current"), model_id)
        previous = self._pointer_entry(payload.get("previous"), model_id)
        if current is None:
            raise RuntimeError(f"current pointer has no generation for {model_id}")
        return {
            "schema_version": 2,
            "model_id": model_id,
            "generation": int(current["generation"]),
            "current": current,
            "previous": previous,
            "updated_at": str(payload.get("updated_at", "")),
        }

    def _write_pointer(self, model_id: str, pointer: dict[str, Any] | None) -> None:
        path = self._pointer_path(model_id)
        if pointer is None:
            path.unlink(missing_ok=True)
            return
        self._atomic_write(
            path,
            json.dumps(pointer, ensure_ascii=False, separators=(",", ":")).encode(
                "utf-8"
            ),
        )

    def _read_generation(
        self, model_id: str, entry: dict[str, Any]
    ) -> tuple[np.ndarray, list[dict[str, Any]]]:
        path = self._contained(
            self.root / entry["path"],
            parent=self._generation_root_for(model_id),
        )
        payload = path.read_bytes()
        if hashlib.sha256(payload).hexdigest() != entry["sha256"]:
            raise RuntimeError(f"template generation hash mismatch: {path.name}")
        codes, metadata = self._decode_store(payload)
        self._validate_loaded(codes, metadata, model_id)
        return codes, metadata

    def _load_pointer(
        self, model_id: str
    ) -> tuple[np.ndarray, list[dict[str, Any]], dict[str, Any], bool]:
        pointer = self._read_pointer(model_id)
        if pointer is None:
            raise FileNotFoundError(self._pointer_path(model_id))
        current = pointer["current"]
        try:
            codes, metadata = self._read_generation(model_id, current)
            return codes, metadata, pointer, False
        except Exception as current_error:
            previous = pointer.get("previous")
            if not isinstance(previous, dict):
                raise current_error
            try:
                codes, metadata = self._read_generation(model_id, previous)
            except Exception:
                raise current_error
            repaired = {
                "schema_version": 2,
                "model_id": model_id,
                "generation": int(previous["generation"]),
                "current": previous,
                "previous": None,
                "updated_at": str(pointer.get("updated_at", "")),
            }
            self._write_pointer(model_id, repaired)
            return codes, metadata, repaired, True

    def _prepare_generation(
        self,
        model_id: str,
        generation: int,
        payload: bytes,
    ) -> dict[str, Any]:
        generation_root = self._generation_root_for(model_id)
        generation_root.mkdir(parents=True, exist_ok=True, mode=0o700)
        self._set_private_mode(generation_root)
        directory = self._contained(
            generation_root / f"generation-{generation:020d}-{uuid4().hex}",
            parent=generation_root,
        )
        directory.mkdir(mode=0o700)
        self._set_private_mode(directory)
        store_path = self._contained(directory / "store.pstore", parent=directory)
        try:
            self._atomic_write(store_path, payload)
            self._checkpoint("generation_created")
        except Exception:
            shutil.rmtree(directory, ignore_errors=True)
            raise
        return {
            "path": store_path.relative_to(self.root).as_posix(),
            "sha256": hashlib.sha256(payload).hexdigest(),
            "generation": generation,
            "size": len(payload),
        }

    @staticmethod
    def _pointer_payload(
        model_id: str,
        current: dict[str, Any],
        previous: dict[str, Any] | None,
    ) -> dict[str, Any]:
        return {
            "schema_version": 2,
            "model_id": model_id,
            "generation": int(current["generation"]),
            "current": current,
            "previous": previous,
            "updated_at": time.time(),
        }

    def _prune_generations(
        self,
        model_id: str,
        pointer: dict[str, Any],
    ) -> None:
        keep = {
            Path(pointer["current"]["path"]).parent.name,
        }
        previous = pointer.get("previous")
        if isinstance(previous, dict):
            keep.add(Path(previous["path"]).parent.name)
        generation_root = self._generation_root_for(model_id)
        if not generation_root.is_dir():
            return
        for candidate in generation_root.iterdir():
            if candidate.name in keep:
                continue
            candidate = self._contained(candidate, parent=generation_root)
            if candidate.is_dir():
                shutil.rmtree(candidate)
            else:
                candidate.unlink(missing_ok=True)

    def _purge_legacy(self, model_id: str) -> None:
        for path in self._legacy_paths(model_id):
            path.unlink(missing_ok=True)

    def _finalize_commit(
        self,
        model_id: str,
        pointer: dict[str, Any],
        *,
        delete: bool,
    ) -> None:
        self._purge_legacy(model_id)
        final_pointer = pointer
        if delete:
            final_pointer = dict(pointer)
            final_pointer["previous"] = None
            if final_pointer != pointer:
                self._write_pointer(model_id, final_pointer)
        self._prune_generations(model_id, final_pointer)
        self._journal_path(model_id).unlink(missing_ok=True)

    def _restore_pointer(
        self, model_id: str, pointer: dict[str, Any] | None
    ) -> None:
        if pointer is None:
            self._pointer_path(model_id).unlink(missing_ok=True)
            return
        normalized = {
            "schema_version": 2,
            "model_id": model_id,
            "generation": int(pointer["current"]["generation"]),
            "current": pointer["current"],
            "previous": pointer.get("previous"),
            "updated_at": str(pointer.get("updated_at", time.time())),
        }
        self._write_pointer(model_id, normalized)

    def _recover_pending_transactions(self) -> None:
        pattern = f".*{self._JOURNAL_SUFFIX}"
        for journal_path in sorted(self.root.glob(pattern)):
            payload = self._read_json_object(journal_path)
            model_id = self._safe_model_id(payload.get("model_id"))
            if journal_path != self._journal_path(model_id):
                raise RuntimeError(f"journal path does not match model {model_id}")
            before = payload.get("before")
            after = payload.get("after")
            if after is not None and not isinstance(after, dict):
                raise RuntimeError(f"invalid journal after-state for {model_id}")
            if before is not None and not isinstance(before, dict):
                raise RuntimeError(f"invalid journal before-state for {model_id}")
            try:
                current = self._read_pointer(model_id)
            except Exception:
                current = None
            if (
                after is not None
                and current is not None
                and current.get("current", {}).get("path")
                == after.get("current", {}).get("path")
            ):
                self._finalize_commit(
                    model_id,
                    after,
                    delete=payload.get("action") == "delete",
                )
                continue
            self._restore_pointer(model_id, before)
            created = payload.get("created")
            if isinstance(created, dict) and isinstance(created.get("path"), str):
                try:
                    generation_root = self._generation_root_for(model_id)
                    created_path = self._contained(
                        self.root / created["path"],
                        parent=generation_root,
                    )
                    generation_dir = created_path.parent.resolve()
                    if (
                        generation_dir.parent == generation_root.resolve()
                        and generation_dir.name.startswith("generation-")
                    ):
                        shutil.rmtree(generation_dir)
                except (OSError, ValueError):
                    pass
            journal_path.unlink(missing_ok=True)

    def _commit_generation(
        self,
        model_id: str,
        codes: np.ndarray,
        metadata: list[dict[str, Any]],
        *,
        delete: bool = False,
    ) -> None:
        safe_id = self._safe_model_id(model_id)
        payload = self._encode_store(codes, metadata)
        decoded_codes, decoded_metadata = self._decode_store(payload)
        self._validate_loaded(decoded_codes, decoded_metadata, safe_id)
        before = self._read_pointer(safe_id)
        generation = int(before["generation"]) + 1 if before is not None else 1
        created: dict[str, Any] | None = None
        journal_path = self._journal_path(safe_id)
        try:
            created = self._prepare_generation(safe_id, generation, payload)
            after = self._pointer_payload(
                safe_id,
                created,
                before.get("current") if before is not None else None,
            )
            self._atomic_write(
                journal_path,
                json.dumps(
                    {
                        "schema_version": 1,
                        "model_id": safe_id,
                        "action": "delete" if delete else "replace",
                        "before": before,
                        "after": after,
                        "created": created,
                    },
                    ensure_ascii=False,
                    separators=(",", ":"),
                ).encode("utf-8"),
            )
            self._checkpoint("before_pointer")
            try:
                self._write_pointer(safe_id, after)
            except Exception:
                try:
                    current = self._read_pointer(safe_id)
                except Exception:
                    current = None
                committed = bool(
                    current is not None
                    and current["current"]["path"] == created["path"]
                )
                if not committed:
                    self._restore_pointer(safe_id, before)
                    generation_root = self._generation_root_for(safe_id)
                    candidate = self._contained(
                        self.root / created["path"], parent=generation_root
                    ).parent
                    shutil.rmtree(candidate, ignore_errors=True)
                    journal_path.unlink(missing_ok=True)
                    raise
        except Exception:
            if created is not None:
                try:
                    current = self._read_pointer(safe_id)
                    committed = current is not None and current["current"]["path"] == created["path"]
                except Exception:
                    committed = False
                if not committed:
                    generation_root = self._generation_root_for(safe_id)
                    candidate = self._contained(
                        self.root / created["path"], parent=generation_root
                    ).parent
                    shutil.rmtree(candidate, ignore_errors=True)
                    journal_path.unlink(missing_ok=True)
            raise

        # The pointer replacement is the commit point. A checkpoint/purge
        # failure after this point must not be reported as a failed transaction:
        # the journal remains available for startup recovery instead.
        try:
            self._checkpoint("after_pointer")
        except Exception:
            pass
        try:
            self._finalize_commit(safe_id, after, delete=delete)
        except Exception as exc:
            if delete:
                raise RuntimeError(
                    f"template deletion committed but artifact purge is pending for {safe_id}"
                ) from exc

    def _load_legacy_store(
        self, model_id: str
    ) -> tuple[np.ndarray, list[dict[str, Any]]]:
        version = self._read_version(model_id)
        snapshots = (
            (self._store_path(model_id), version.get("sha256")),
            (self._backup_path(model_id), version.get("backup_sha256")),
            (self._previous_path(model_id), version.get("previous_sha256")),
        )
        failures: list[Exception] = []
        for path, expected_sha in snapshots:
            if not path.is_file():
                continue
            try:
                payload = path.read_bytes()
                if expected_sha and hashlib.sha256(payload).hexdigest() != expected_sha:
                    raise ValueError(f"legacy template hash mismatch: {path.name}")
                codes, metadata = self._decode_store(payload)
                self._validate_loaded(codes, metadata, model_id)
                return codes, metadata
            except Exception as exc:
                failures.append(exc)
        if failures:
            raise failures[0]
        raise FileNotFoundError(self._store_path(model_id))

    def _load_legacy(self, model_id: str) -> tuple[np.ndarray, list[dict[str, Any]]]:
        codes_path, metadata_path = self._paths(model_id)
        if not codes_path.is_file() and not metadata_path.is_file():
            return np.empty((0, 0), dtype=np.float32), []
        if self.require_encryption:
            raise RuntimeError(f"Plaintext template store is not allowed for {model_id}")
        if not codes_path.is_file() or not metadata_path.is_file():
            raise RuntimeError(f"Incomplete template store for {model_id}")
        with np.load(codes_path, allow_pickle=False) as payload:
            codes = np.asarray(payload["codes"])
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        if codes.ndim != 2 or codes.shape[0] != len(metadata):
            raise RuntimeError(f"Template metadata mismatch for {model_id}")
        return codes, metadata

    def load(self, model_id: str) -> tuple[np.ndarray, list[dict[str, Any]]]:
        safe_id = self._safe_model_id(model_id)
        with self.lock:
            with self._transaction_lock():
                if self._journal_path(safe_id).is_file():
                    self._recover_pending_transactions()
                if self._pointer_path(safe_id).is_file():
                    codes, metadata, _, _ = self._load_pointer(safe_id)
                    return codes, metadata
            try:
                return self._load_legacy_store(safe_id)
            except FileNotFoundError:
                codes, metadata = self._load_legacy(safe_id)
                self._validate_loaded(codes, metadata, safe_id)
                return codes, metadata

    @staticmethod
    def _validate_loaded(
        codes: np.ndarray, metadata: list[dict[str, Any]], model_id: str
    ) -> None:
        if codes.ndim != 2 or codes.shape[0] != len(metadata):
            raise RuntimeError(f"Template metadata mismatch for {model_id}")

    def _read_version(self, model_id: str) -> dict[str, Any]:
        try:
            payload = json.loads(
                self._version_path(model_id).read_text(encoding="utf-8")
            )
            return dict(payload) if isinstance(payload, dict) else {}
        except (OSError, ValueError, TypeError):
            return {}

    def _atomic_write(self, destination: Path, payload: bytes) -> None:
        """Write a private file and atomically publish its name."""

        temp_path: Path | None = None
        destination.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        try:
            with tempfile.NamedTemporaryFile(
                dir=destination.parent, suffix=".tmp", delete=False
            ) as handle:
                temp_path = Path(handle.name)
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
            self._set_private_mode(temp_path)
            os.replace(temp_path, destination)
            self._set_private_mode(destination)
            self._fsync_directory(destination.parent)
        finally:
            if temp_path is not None and temp_path.exists():
                temp_path.unlink(missing_ok=True)

    def _fsync_directory(self, directory: Path | None = None) -> None:
        target = directory or self.root
        try:
            directory_fd = os.open(target, os.O_RDONLY)
            try:
                os.fsync(directory_fd)
            finally:
                os.close(directory_fd)
        except OSError:
            # Windows and some filesystem mounts do not expose directory fsync.
            pass

    @contextmanager
    def _transaction_lock(self):
        """Serialize read-modify-write transactions across board processes."""

        depth = int(getattr(self._transaction_depth, "value", 0))
        if depth:
            self._transaction_depth.value = depth + 1
            try:
                yield
            finally:
                self._transaction_depth.value = depth
            return
        lock_path = self.root / ".templates.lock"
        self.root.mkdir(parents=True, exist_ok=True)
        handle = lock_path.open("a+b")
        self._set_private_mode(lock_path)
        locked = False
        try:
            self._transaction_depth.value = 1
            if os.name != "nt":
                import fcntl

                fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
                locked = True
            # Windows deployments use the documented single-process service
            # mode; the owning RLock still protects all in-process writers.
            yield
        finally:
            self._transaction_depth.value = 0
            if locked:
                import fcntl

                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
            handle.close()

    def enroll(
        self,
        model_id: str,
        codes: list[np.ndarray],
        user_name: str,
        palm_side: str,
        user_id: str | None = None,
        *,
        modality: str = "palmprint",
        spectrum: str = "visible",
        camera_physical_id: str | None = None,
        roi_config: dict[str, float] | None = None,
    ) -> str:
        if not codes:
            raise ValueError("At least one code is required")
        if self._persistence_blocked:
            raise RuntimeError(
                "Template persistence is disabled by the current release policy"
            )
        # Kept as a compatibility entry point for offline fixtures.  Runtime
        # enrollment uses replace_palm() below so a palm is never represented
        # by an opaque, randomly generated identity.
        identity_id = user_id or f"{user_name.strip()}:{palm_side.strip().lower()}"
        batch = np.stack([np.asarray(code) for code in codes], axis=0)
        with self.lock:
            with self._transaction_lock():
                existing, metadata = self.load(model_id)
                if existing.size and existing.shape[1:] != batch.shape[1:]:
                    raise ValueError("Template dimension changed; clear the old model store first")
                combined = batch if not existing.size else np.concatenate([existing, batch], axis=0)
                now = time.time()
                metadata.extend(
                    {
                        "user_id": identity_id,
                        "user_name": user_name.strip(),
                        "palm_side": palm_side,
                        "palm_id": identity_id,
                        "person_id": user_name.strip(),
                        "display_name": user_name.strip(),
                        "roi_pipeline_id": ROI_PIPELINE_ID,
                        "roi_config": roi_config,
                        "modality": modality,
                        "spectrum": spectrum,
                        "camera_physical_id": camera_physical_id,
                        "enrolled_at": now,
                    }
                    for _ in codes
                )
                self._save(model_id, combined, metadata)
        return identity_id

    @staticmethod
    def palm_id(person_id: str, palm_side: str) -> str:
        normalized_person_id = person_id.strip()
        normalized_side = palm_side.strip().lower()
        if not normalized_person_id:
            raise ValueError("person_id is required")
        if ":" in normalized_person_id:
            raise ValueError("person_id must not contain ':'")
        if normalized_side not in {"palm", "left", "right"}:
            raise ValueError("palm_side must be 'palm', 'left', or 'right'")
        return f"{normalized_person_id}:{normalized_side}"

    def replace_palm(
        self,
        model_id: str,
        codes: list[np.ndarray],
        *,
        person_id: str,
        display_name: str | None,
        palm_side: str,
        roi_pipeline_id: str = ROI_PIPELINE_ID,
        roi_config: dict[str, float] | None = None,
        modality: str = "palmprint",
        spectrum: str = "visible",
        camera_physical_id: str | None = None,
    ) -> dict[str, Any]:
        """Atomically replace one palm's samples in a model namespace.

        A failed validation/serialization leaves the previous generation
        untouched because _save() validates and atomically publishes only the
        fully constructed replacement generation.
        """

        if not codes:
            raise ValueError("At least one code is required")
        if self._persistence_blocked:
            raise RuntimeError(
                "Template persistence is disabled by the current release policy"
            )
        stable_id = self.palm_id(person_id, palm_side)
        batch = np.stack([np.asarray(code) for code in codes], axis=0)
        normalized_person_id = person_id.strip()
        normalized_side = palm_side.strip().lower()
        normalized_display_name = (display_name or "").strip() or normalized_person_id
        with self.lock:
            with self._transaction_lock():
                existing, metadata = self.load(model_id)
                if existing.size and existing.shape[1:] != batch.shape[1:]:
                    raise ValueError("Template dimension changed; clear the old model store first")
                retained = [
                    index
                    for index, item in enumerate(metadata)
                    if str(item.get("palm_id") or item.get("user_id")) != stable_id
                    or item.get("roi_pipeline_id") != roi_pipeline_id
                ]
                prior_samples = len(metadata) - len(retained)
                kept = existing[retained] if retained else np.empty(
                    (0, batch.shape[1]), dtype=batch.dtype
                )
                combined = np.concatenate([kept, batch], axis=0)
                now = time.time()
                next_metadata = [metadata[index] for index in retained]
                next_metadata.extend(
                    {
                        "palm_id": stable_id,
                        "person_id": normalized_person_id,
                        "display_name": normalized_display_name,
                        "palm_side": normalized_side,
                        # Aliases protect offline readers during this schema
                        # transition; public API responses use the new names.
                        "user_id": stable_id,
                        "user_name": normalized_display_name,
                        "roi_pipeline_id": roi_pipeline_id,
                        "roi_config": roi_config,
                        "modality": modality,
                        "spectrum": spectrum,
                        "camera_physical_id": camera_physical_id,
                        "enrolled_at": now,
                    }
                    for _ in codes
                )
                self._save(model_id, combined, next_metadata)
        return {
            "palm_id": stable_id,
            "person_id": normalized_person_id,
            "display_name": normalized_display_name,
            "palm_side": normalized_side,
            "samples": len(codes),
            "replaced_samples": prior_samples,
            "roi_pipeline_id": roi_pipeline_id,
            "updated_at": now,
        }

    def search(
        self,
        model_id: str,
        adapter: PalmAdapter,
        query: np.ndarray,
        *,
        threshold: float,
        top_k: int = TOP_K,
        roi_pipeline_id: str = ROI_PIPELINE_ID,
        roi_config: dict[str, float] | None = None,
        modality: str = "palmprint",
        spectrum: str = "visible",
        camera_physical_id: str | None = None,
        palm_side: str | None = None,
    ) -> dict[str, Any]:
        if palm_side not in {None, "palm", "left", "right"}:
            raise ValueError("palm_side must be palm, left, right, or None")
        codes, metadata = self.load(model_id)
        compatible = [
            index
            for index, item in enumerate(metadata)
            if item.get("roi_pipeline_id") == roi_pipeline_id
            and item.get("modality", "palmprint") == modality
            and item.get("spectrum", "visible") == spectrum
            and (camera_physical_id is None or item.get("camera_physical_id") == camera_physical_id)
            and (roi_config is None or item.get("roi_config") == roi_config)
            and (palm_side is None or item.get("palm_side") == palm_side)
        ]
        if not compatible:
            return {
                "accepted": False,
                "score": 0.0,
                "matches": [],
                "reason": "no compatible templates",
            }
        codes = codes[compatible]
        metadata = [metadata[index] for index in compatible]
        sample_scores = adapter.compare(query, codes)
        grouped: dict[str, dict[str, Any]] = {}
        for score, item in zip(sample_scores, metadata):
            identity = str(item.get("palm_id") or item["user_id"])
            record = grouped.setdefault(identity, {**item, "sample_scores": []})
            record["sample_scores"].append(float(score))
        ranked = []
        for record in grouped.values():
            sample_scores = record.pop("sample_scores")
            values = sorted(sample_scores, reverse=True)[:3]
            ranked.append({**record, "score": float(np.mean(values)), "samples": len(sample_scores)})
        ranked.sort(key=lambda item: item["score"], reverse=True)
        best = ranked[0]
        accepted = bool(best["score"] >= threshold)
        return {
            "accepted": accepted,
            "score": best["score"],
            "palm_id": best.get("palm_id") or best["user_id"],
            "person_id": best.get("person_id") or best["user_id"],
            "display_name": best.get("display_name") or best["user_name"],
            "user_id": best.get("palm_id") or best["user_id"],
            "user_name": best.get("display_name") or best["user_name"],
            "palm_side": best["palm_side"],
            "matches": ranked[:top_k],
            "reason": "accepted" if accepted else "below threshold",
        }

    def users(
        self, model_id: str, *, roi_pipeline_id: str = ROI_PIPELINE_ID
    ) -> list[dict[str, Any]]:
        _, metadata = self.load(model_id)
        users: dict[str, dict[str, Any]] = {}
        for item in metadata:
            if item.get("roi_pipeline_id") != roi_pipeline_id:
                continue
            identity = str(item.get("palm_id") or item["user_id"])
            record = users.setdefault(identity, {**item, "samples": 0})
            record["samples"] += 1
        return sorted(
            users.values(),
            key=lambda item: (
                str(item.get("person_id") or item.get("user_name")),
                str(item["palm_side"]),
            ),
        )

    def summary(
        self, model_id: str, *, roi_pipeline_id: str = ROI_PIPELINE_ID
    ) -> dict[str, Any]:
        palms = self.users(model_id, roi_pipeline_id=roi_pipeline_id)
        return {
            "palm_count": len(palms),
            "person_count": len(
                {str(item.get("person_id") or item.get("user_name")) for item in palms}
            ),
            "sample_count": sum(int(item["samples"]) for item in palms),
            "roi_pipeline_id": roi_pipeline_id,
        }

    def remove(self, model_id: str, palm_id: str, *, roi_pipeline_id: str | None = None) -> bool:
        with self.lock:
            with self._transaction_lock():
                codes, metadata = self.load(model_id)
                keep = [
                    index
                    for index, item in enumerate(metadata)
                    if str(item.get("palm_id") or item["user_id"]) != palm_id
                    or (roi_pipeline_id is not None and item.get("roi_pipeline_id") != roi_pipeline_id)
                ]
                if len(keep) == len(metadata):
                    return False
                width = codes.shape[1] if codes.ndim == 2 else 0
                next_codes = codes[keep] if keep else np.empty((0, width), dtype=codes.dtype)
                self._save(
                    model_id,
                    next_codes,
                    [metadata[index] for index in keep],
                    delete=True,
                )
                return True

    def _save(
        self,
        model_id: str,
        codes: np.ndarray,
        metadata: list[dict[str, Any]],
        *,
        delete: bool = False,
    ) -> None:
        if self._persistence_blocked:
            raise RuntimeError(
                "Template persistence is disabled by the current release policy"
            )
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        self._commit_generation(model_id, codes, metadata, delete=delete)
