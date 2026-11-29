from __future__ import annotations

import importlib.util
import hashlib
import json
import os
from pathlib import Path
import stat
import tempfile
import threading
import unittest

import numpy as np

from palmprint_workbench.domain.templates import TemplateStore


class TemplateStoreTests(unittest.TestCase):
    @staticmethod
    def _current_store_path(root: Path, model_id: str) -> Path:
        pointer = json.loads(
            (root / f".{model_id}.current.json").read_text(encoding="utf-8")
        )
        return root / pointer["current"]["path"]

    @staticmethod
    def _pointer(root: Path, model_id: str) -> dict:
        return json.loads(
            (root / f".{model_id}.current.json").read_text(encoding="utf-8")
        )

    def test_automatic_person_ids_are_monotonic_and_persisted(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            store = TemplateStore(root)
            self.assertEqual(store.allocate_person_id(), "P-000001")
            self.assertEqual(store.allocate_person_id(), "P-000002")
            self.assertEqual(TemplateStore(root).allocate_person_id(), "P-000003")

    def test_automatic_person_id_skips_existing_template_number(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            store = TemplateStore(Path(directory))
            store.replace_palm(
                "ccnet__npu__mixed_fp16",
                [np.array([1.0, 0.0], dtype=np.float32)] * 5,
                person_id="P-000017",
                display_name=None,
                palm_side="left",
            )
            self.assertEqual(store.allocate_person_id(), "P-000018")

    def test_stable_palm_id_replaces_only_the_same_palm(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            store = TemplateStore(Path(directory))
            first = store.replace_palm(
                "ccnet__npu__mixed_fp16",
                [np.array([1.0, 0.0], dtype=np.float32)] * 5,
                person_id="P-001",
                display_name="Alice",
                palm_side="left",
            )
            right = store.replace_palm(
                "ccnet__npu__mixed_fp16",
                [np.array([0.0, 1.0], dtype=np.float32)] * 5,
                person_id="P-001",
                display_name="Alice",
                palm_side="right",
            )
            replacement = store.replace_palm(
                "ccnet__npu__mixed_fp16",
                [np.array([0.5, 0.5], dtype=np.float32)] * 5,
                person_id="P-001",
                display_name="Alice Updated",
                palm_side="left",
            )

            self.assertEqual(first["palm_id"], "P-001:left")
            self.assertEqual(right["palm_id"], "P-001:right")
            self.assertEqual(replacement["replaced_samples"], 5)
            users = store.users("ccnet__npu__mixed_fp16")
            self.assertEqual([item["palm_id"] for item in users], ["P-001:left", "P-001:right"])
            self.assertEqual([item["samples"] for item in users], [5, 5])
            self.assertEqual(store.summary("ccnet__npu__mixed_fp16")["person_count"], 1)

    def test_search_filters_detected_palm_side(self) -> None:
        class IdentityAdapter:
            def compare(self, query, codes):
                return np.asarray(codes, dtype=np.float32) @ np.asarray(query, dtype=np.float32)

        with tempfile.TemporaryDirectory() as directory:
            store = TemplateStore(Path(directory))
            namespace = "ccnet__npu__mixed_fp16"
            common = {
                "roi_pipeline_id": "nanodet_palm_bbox_v1",
                "modality": "palmprint",
                "spectrum": "visible",
            }
            store.replace_palm(
                namespace, [np.array([1.0, 0.0], dtype=np.float32)],
                person_id="P-001", display_name="Alice", palm_side="left", **common,
            )
            store.replace_palm(
                namespace, [np.array([0.0, 1.0], dtype=np.float32)],
                person_id="P-001", display_name="Alice", palm_side="right", **common,
            )
            adapter = IdentityAdapter()
            query = np.array([1.0, 0.0], dtype=np.float32)
            left = store.search(namespace, adapter, query, threshold=0.5, palm_side="left")
            right = store.search(namespace, adapter, query, threshold=0.5, palm_side="right")
            self.assertEqual(left["palm_side"], "left")
            self.assertEqual([item["palm_side"] for item in left["matches"]], ["left"])
            self.assertEqual(right["matches"][0]["palm_side"], "right")
            self.assertFalse(right["accepted"])
            with self.assertRaisesRegex(ValueError, "palm_side"):
                store.search(namespace, adapter, query, threshold=0.5, palm_side="unknown")

    def test_invalid_replacement_keeps_old_generation(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            store = TemplateStore(Path(directory))
            store.replace_palm(
                "ccnet__npu__mixed_fp16",
                [np.array([1.0, 0.0], dtype=np.float32)] * 5,
                person_id="P-001",
                display_name="Alice",
                palm_side="left",
            )
            with self.assertRaises(ValueError):
                store.replace_palm(
                    "ccnet__npu__mixed_fp16",
                    [],
                    person_id="P-001",
                    display_name="Alice",
                    palm_side="left",
                )
            self.assertEqual(store.users("ccnet__npu__mixed_fp16")[0]["samples"], 5)

    def test_roi_pipeline_isolation_excludes_old_templates(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            store = TemplateStore(Path(directory))
            store.replace_palm(
                "ccnet__npu__mixed_fp16",
                [np.array([1.0, 0.0], dtype=np.float32)],
                person_id="P-001",
                display_name="Alice",
                palm_side="left",
                roi_pipeline_id="next_pipeline",
            )
            self.assertEqual(store.users("ccnet__npu__mixed_fp16"), [])
            self.assertEqual(store.summary("ccnet__npu__mixed_fp16")["palm_count"], 0)

    def test_combined_store_is_atomic_and_private(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            store = TemplateStore(root)
            store.enroll(
                "ccnet",
                [np.array([1.0, 0.0], dtype=np.float32)] * 3,
                "Alice",
                "left",
            )

            path = self._current_store_path(root, "ccnet")
            self.assertTrue(path.is_file())
            self.assertEqual(self._pointer(root, "ccnet")["generation"], 1)
            codes, metadata = store.load("ccnet")
            self.assertEqual(codes.shape, (3, 2))
            self.assertEqual(metadata[0]["user_name"], "Alice")
            if os.name != "nt":
                self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)

    def test_manual_test_store_ignores_encryption_settings(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            key_path = root / "template.key"
            key_path.write_bytes(b"k" * 32)
            if os.name != "nt":
                os.chmod(key_path, 0o600)
            store = TemplateStore(root / "templates", key_file=key_path, require_encryption=True)
            store.enroll(
                "ccnet",
                [np.array([1.0, 0.0], dtype=np.float32)] * 3,
                "Alice",
                "left",
            )

            payload = self._current_store_path(root / "templates", "ccnet").read_bytes()
            self.assertTrue(payload.startswith(TemplateStore._PLAIN_MAGIC))
            self.assertIn(b"Alice", payload)
            codes, metadata = store.load("ccnet")
            self.assertEqual(codes.shape, (3, 2))
            self.assertEqual(metadata[0]["user_name"], "Alice")

    def test_readiness_reports_plaintext_manual_test_policy(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            store = TemplateStore(root, require_encryption=True, defer_key_error=True)
            status = store.readiness()
            self.assertTrue(status["ready"])
            self.assertFalse(status["encryption_required"])
            self.assertFalse(status["key_configured"])

            (root / "ccnet.npz").write_bytes(b"legacy")
            status = store.readiness()
            self.assertTrue(status["legacy_plaintext_present"])
            self.assertTrue(status["ready"])

    def test_corrupt_active_generation_recovers_pointer_previous(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            store = TemplateStore(root)
            store.enroll(
                "ccnet",
                [np.array([1.0, 0.0], dtype=np.float32)],
                "Alice",
                "left",
                user_id="alice",
            )
            store.enroll(
                "ccnet",
                [np.array([0.0, 1.0], dtype=np.float32)],
                "Bob",
                "right",
                user_id="bob",
            )

            pointer = self._pointer(root, "ccnet")
            self.assertEqual(pointer["generation"], 2)
            self.assertIsNotNone(pointer["previous"])
            active = root / pointer["current"]["path"]
            active.write_bytes(b"truncated generation")

            codes, metadata = store.load("ccnet")
            self.assertEqual(codes.shape, (1, 2))
            self.assertEqual([item["user_id"] for item in metadata], ["alice"])
            repaired = self._pointer(root, "ccnet")
            self.assertEqual(repaired["generation"], 1)
            self.assertEqual(repaired["current"]["sha256"], hashlib.sha256(
                (root / repaired["current"]["path"]).read_bytes()
            ).hexdigest())

    def test_concurrent_enrollment_is_serialized_and_versioned(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            store = TemplateStore(root)
            failures: list[BaseException] = []

            def enroll(index: int) -> None:
                try:
                    store.enroll(
                        "ccnet",
                        [np.array([float(index), 1.0], dtype=np.float32)],
                        f"User {index}",
                        "right",
                        user_id=f"user-{index}",
                    )
                except BaseException as exc:  # pragma: no cover - assertion below
                    failures.append(exc)

            threads = [threading.Thread(target=enroll, args=(index,)) for index in range(12)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()

            self.assertEqual(failures, [])
            codes, metadata = store.load("ccnet")
            self.assertEqual(codes.shape, (12, 2))
            self.assertEqual({item["user_id"] for item in metadata}, {
                f"user-{index}" for index in range(12)
            })
            self.assertEqual(self._pointer(root, "ccnet")["generation"], 12)

    def test_legacy_pstore_is_read_and_migrated_without_data_loss(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            store = TemplateStore(root)
            payload = store._encode_store(
                np.asarray([[1.0, 0.0]], dtype=np.float32),
                [{
                    "user_id": "alice",
                    "user_name": "Alice",
                    "palm_side": "left",
                    "roi_pipeline_id": "nanodet_palm_bbox_v1",
                }],
            )
            (root / "ccnet.pstore").write_bytes(payload)
            codes, metadata = store.load("ccnet")
            self.assertEqual(codes.shape, (1, 2))
            self.assertEqual(metadata[0]["user_name"], "Alice")

            store.enroll(
                "ccnet",
                [np.array([0.0, 1.0], dtype=np.float32)],
                "Bob",
                "right",
                user_id="bob",
            )
            self.assertFalse((root / "ccnet.pstore").exists())
            self.assertEqual(
                {item["user_id"] for item in store.users("ccnet")},
                {"alice", "bob"},
            )

    def test_failure_before_pointer_publish_keeps_previous_generation(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            model_id = "ccnet__npu__mixed_fp16"
            TemplateStore(root).replace_palm(
                model_id,
                [np.array([1.0, 0.0], dtype=np.float32)],
                person_id="P-001",
                display_name="Alice",
                palm_side="left",
            )
            original_generation = self._pointer(root, model_id)["generation"]

            def fail_before(phase: str) -> None:
                if phase == "before_pointer":
                    raise RuntimeError("injected before pointer publish")

            store = TemplateStore(root, fault_injector=fail_before)
            with self.assertRaisesRegex(RuntimeError, "injected before"):
                store.replace_palm(
                    model_id,
                    [np.array([0.0, 1.0], dtype=np.float32)],
                    person_id="P-001",
                    display_name="Alice changed",
                    palm_side="left",
                )
            self.assertEqual(self._pointer(root, model_id)["generation"], original_generation)
            self.assertEqual(store.users(model_id)[0]["display_name"], "Alice")
            self.assertFalse((root / f".{model_id}.journal.json").exists())

    def test_failure_after_pointer_publish_is_not_reported_as_rollback(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            model_id = "ccnet__npu__mixed_fp16"
            TemplateStore(root).replace_palm(
                model_id,
                [np.array([1.0, 0.0], dtype=np.float32)],
                person_id="P-001",
                display_name="Alice",
                palm_side="left",
            )

            def fail_after(phase: str) -> None:
                if phase == "after_pointer":
                    raise RuntimeError("injected after pointer publish")

            store = TemplateStore(root, fault_injector=fail_after)
            store.replace_palm(
                model_id,
                [np.array([0.0, 1.0], dtype=np.float32)],
                person_id="P-001",
                display_name="Bob",
                palm_side="left",
            )
            self.assertEqual(
                [item["display_name"] for item in store.users(model_id)], ["Bob"]
            )
            self.assertEqual(self._pointer(root, model_id)["generation"], 2)
            self.assertFalse((root / f".{model_id}.journal.json").exists())

    def test_deletion_erases_current_previous_legacy_and_version_artifacts(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            model_id = "ccnet__npu__mixed_fp16"
            store = TemplateStore(root)
            store.replace_palm(
                model_id,
                [np.array([1.0, 0.0], dtype=np.float32)],
                person_id="P-001",
                display_name="Alice",
                palm_side="left",
            )
            store.replace_palm(
                model_id,
                [np.array([0.0, 1.0], dtype=np.float32)],
                person_id="P-002",
                display_name="Bob",
                palm_side="right",
            )
            legacy_payload = store._encode_store(
                np.asarray([[9.0, 9.0]], dtype=np.float32),
                [{"user_id": "P-001:left", "display_name": "Alice"}],
            )
            for name in (
                "ccnet__npu__mixed_fp16.npz",
                "ccnet__npu__mixed_fp16.pstore",
                "ccnet__npu__mixed_fp16.pstore.bak",
                "ccnet__npu__mixed_fp16.pstore.previous",
            ):
                (root / name).write_bytes(legacy_payload)
            np.savez(
                root / "ccnet__npu__mixed_fp16.npz",
                codes=np.asarray([[9.0, 9.0]], dtype=np.float32),
            )
            (root / "ccnet__npu__mixed_fp16.json").write_text(
                json.dumps([{"user_id": "P-001:left", "display_name": "Alice"}]),
                encoding="utf-8",
            )
            (root / "ccnet__npu__mixed_fp16.pstore.version.json").write_text(
                json.dumps({"generation": 2, "display_name": "Alice"}),
                encoding="utf-8",
            )

            self.assertTrue(store.remove(model_id, "P-001:left"))
            self.assertEqual(
                [item["palm_id"] for item in store.users(model_id)], ["P-002:right"]
            )
            for path in root.rglob("*"):
                if path.is_file():
                    self.assertNotIn(b"Alice", path.read_bytes(), path)
                    self.assertNotIn(b"P-001", path.read_bytes(), path)
            version = self._pointer(root, model_id)
            self.assertEqual(version["generation"], 3)
            self.assertIsNone(version["previous"])
            generation_root = root / ".template-generations" / model_id
            self.assertEqual(
                len([path for path in generation_root.iterdir() if path.is_dir()]),
                1,
            )

    def test_model_id_path_traversal_is_rejected_before_disk_access(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            store = TemplateStore(root)
            for model_id in ("../escape", "..\\escape", "/tmp/escape", "C:\\escape"):
                with self.subTest(model_id=model_id):
                    with self.assertRaisesRegex(ValueError, "model_id"):
                        store.load(model_id)
            self.assertEqual(list(root.glob("*.pstore")), [])

    @unittest.skipUnless(os.name != "nt", "POSIX file locking is board-specific")
    def test_multiple_store_instances_use_transaction_file_lock(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            failures: list[BaseException] = []

            def enroll(index: int) -> None:
                try:
                    TemplateStore(root).enroll(
                        "ccnet",
                        [np.array([float(index), 1.0], dtype=np.float32)],
                        f"User {index}",
                        "right",
                        user_id=f"instance-{index}",
                    )
                except BaseException as exc:  # pragma: no cover - assertion below
                    failures.append(exc)

            threads = [threading.Thread(target=enroll, args=(index,)) for index in range(8)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()

            self.assertEqual(failures, [])
            self.assertEqual(len(TemplateStore(root).users("ccnet")), 8)


if __name__ == "__main__":
    unittest.main()
