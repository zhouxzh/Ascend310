from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import tempfile
import unittest
import importlib.util

import numpy as np

if importlib.util.find_spec("cv2") is not None:
    from palmprint_workbench.domain.captures import (
        CaptureStore,
        DetectorDebugCaptureStore,
        RetentionPolicy,
    )
else:  # pragma: no cover - local controller without OpenCV
    CaptureStore = None  # type: ignore[assignment,misc]
    DetectorDebugCaptureStore = None  # type: ignore[assignment,misc]
    RetentionPolicy = None  # type: ignore[assignment,misc]


@unittest.skipUnless(CaptureStore is not None, "OpenCV is required for image archive tests")
class CaptureStoreTests(unittest.TestCase):
    @staticmethod
    def _image(value: int = 80) -> np.ndarray:
        return np.full((32, 32, 3), value, dtype=np.uint8)

    def test_save_writes_original_roi_metadata_and_index(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            store = CaptureStore(Path(directory) / "data" / "captures")
            record = store.save(
                original=self._image(),
                roi=self._image(120),
                metadata={"purpose": "enrollment", "source": "upload", "model_id": "ccnet"},
            )
            capture_dir = Path(directory) / "data" / "captures" / record["capture_id"]
            self.assertTrue((capture_dir / "original.jpg").is_file())
            self.assertTrue((capture_dir / "roi.png").is_file())
            self.assertTrue((capture_dir / "metadata.json").is_file())
            self.assertEqual(store.get(record["capture_id"])["model_id"], "ccnet")
            self.assertTrue((Path(directory) / "data" / "captures" / "index.json").is_file())

    def test_template_purge_tombstone_survives_store_reopen(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "captures"
            store = CaptureStore(root)
            record = {
                "model_id": "ccnet",
                "palm_id": "P-000001",
                "roi_pipeline_id": "fixed_guide_v1",
                "template_deleted": True,
                "keep_capture_ids": ["keep-1"],
                "attempts": 2,
            }
            store.record_template_purge_pending(record)
            reopened = CaptureStore(root)
            pending = reopened.pending_template_purges()
            self.assertEqual(len(pending), 1)
            self.assertEqual(pending[0]["palm_id"], "P-000001")
            self.assertTrue((root / CaptureStore.PENDING_TEMPLATE_PURGES).is_file())
            reopened.clear_template_purge_pending(
                "ccnet", "P-000001", "fixed_guide_v1"
            )
            self.assertEqual(reopened.pending_template_purges(), [])
            self.assertFalse((root / CaptureStore.PENDING_TEMPLATE_PURGES).exists())

    def test_roi_failure_keeps_original_and_has_no_roi_path(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            store = CaptureStore(Path(directory))
            record = store.save(
                original=self._image(),
                roi=None,
                metadata={"roi_ok": False, "status": "recognition_failed"},
            )
            self.assertTrue(store.path_for(record["capture_id"], "original").is_file())
            with self.assertRaises(FileNotFoundError):
                store.path_for(record["capture_id"], "roi")

    def test_multi_hand_capture_writes_one_original_and_indexed_rois(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            store = CaptureStore(Path(directory))
            record = store.save_multi(original=self._image(), rois={1: self._image(80), 3: self._image(120)}, metadata={"purpose": "recognition"})
            folder = Path(directory) / record["capture_id"]
            self.assertTrue((folder / "original.jpg").is_file())
            self.assertTrue((folder / "roi_001.png").is_file())
            self.assertTrue((folder / "roi_003.png").is_file())
            self.assertEqual(len(list(folder.glob("original*.jpg"))), 1)
            self.assertEqual(set(store.get(record["capture_id"])["roi_paths"]), {"1", "3"})

    def test_detector_debug_archive_is_disabled_without_writes(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "reports" / "debug" / "detector"
            archive = DetectorDebugCaptureStore(
                root, enabled=False, max_frames=2, min_interval_seconds=0.0
            )
            result = archive.maybe_save(
                image_rgb=self._image(),
                device="/dev/video2",
                requested_resolution="640x480",
                detections=[],
                detection_ms=20.0,
            )
            self.assertFalse(result["saved"])
            self.assertEqual(result["reason"], "disabled")
            self.assertFalse(root.exists())

    def test_detector_debug_archive_writes_bounded_raw_overlay_and_metadata(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "reports" / "debug" / "detector"
            archive = DetectorDebugCaptureStore(
                root, enabled=True, max_frames=1, min_interval_seconds=0.0
            )
            result = archive.maybe_save(
                image_rgb=self._image(),
                device="/dev/video2",
                requested_resolution="640x480",
                detections=[{
                    "index": 1,
                    "bbox_xyxy": [2.0, 3.0, 20.0, 24.0],
                    "detection_score": 0.87,
                }],
                detection_ms=20.0,
                detector_debug={"classes": [{"class_name": "palm", "max_score": 0.87}]},
            )
            self.assertTrue(result["saved"])
            self.assertEqual(result["stored_frames"], 1)
            run_dir = root / result["run_id"]
            self.assertTrue((run_dir / "frame-0001.jpg").is_file())
            self.assertTrue((run_dir / "frame-0001-overlay.jpg").is_file())
            metadata = json.loads((run_dir / "frame-0001.json").read_text(encoding="utf-8"))
            self.assertEqual(metadata["device"], "/dev/video2")
            self.assertEqual(metadata["detections"][0]["detection_score"], 0.87)
            self.assertEqual(metadata["detector_debug"]["classes"][0]["max_score"], 0.87)
            limited = archive.maybe_save(
                image_rgb=self._image(90),
                device="/dev/video2",
                requested_resolution="640x480",
                detections=[],
                detection_ms=21.0,
            )
            self.assertFalse(limited["saved"])
            self.assertEqual(limited["reason"], "frame_limit_reached")

    def test_duplicate_capture_id_never_deletes_existing_evidence(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            store = CaptureStore(Path(directory))
            original = store.save(
                original=self._image(30),
                roi=self._image(90),
                metadata={"status": "original"},
                capture_id="duplicate-id",
            )
            original_bytes = (
                (Path(directory) / "duplicate-id" / "original.jpg").read_bytes()
            )
            with self.assertRaises(FileExistsError):
                store.save(
                    original=self._image(200),
                    roi=self._image(210),
                    metadata={"status": "replacement"},
                    capture_id="duplicate-id",
                )
            self.assertEqual(store.get(original["capture_id"])["status"], "original")
            self.assertEqual(
                (Path(directory) / "duplicate-id" / "original.jpg").read_bytes(),
                original_bytes,
            )

    def test_save_index_post_write_failure_is_not_treated_as_rollback(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            store = CaptureStore(Path(directory))
            original_write = store._write_index

            def write_then_fail(records):
                original_write(records)
                raise RuntimeError("injected after capture index publish")

            store._write_index = write_then_fail
            record = store.save(
                original=self._image(),
                roi=self._image(120),
                metadata={},
                capture_id="committed-capture",
            )
            self.assertEqual(record["capture_id"], "committed-capture")
            self.assertTrue((Path(directory) / "committed-capture" / "original.jpg").is_file())
            self.assertEqual(store.get("committed-capture")["capture_id"], "committed-capture")

    def test_cleanup_failure_before_index_commit_restores_trash(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            store = CaptureStore(Path(directory))
            record = store.save(
                original=self._image(),
                roi=self._image(120),
                metadata={},
            )

            def fail_before_commit(phase: str) -> None:
                if phase == "capture_dirs_trashed":
                    raise RuntimeError("injected before index commit")

            store._fault_injector = fail_before_commit
            with self.assertRaisesRegex(RuntimeError, "injected before index"):
                store.cleanup(record["capture_id"])
            self.assertTrue((Path(directory) / record["capture_id"]).is_dir())
            self.assertEqual(store.get(record["capture_id"])["capture_id"], record["capture_id"])
            self.assertFalse((Path(directory) / store.CLEANUP_JOURNAL).exists())

    def test_cleanup_failure_after_index_commit_is_reported_as_success(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            store = CaptureStore(Path(directory))
            record = store.save(
                original=self._image(),
                roi=self._image(120),
                metadata={},
            )

            def fail_after_commit(phase: str) -> None:
                if phase == "capture_index_committed":
                    raise RuntimeError("injected after index commit")

            store._fault_injector = fail_after_commit
            self.assertTrue(store.cleanup(record["capture_id"]))
            self.assertEqual(store.list(limit=10), [])
            self.assertFalse((Path(directory) / record["capture_id"]).exists())
            self.assertFalse((Path(directory) / store.CLEANUP_JOURNAL).exists())

    def test_normal_capture_count_and_byte_retention_reports_cleanup(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            count_store = CaptureStore(
                Path(directory) / "count",
                retention=RetentionPolicy(None, 2, 10**9),
            )
            ids = [
                count_store.save(
                    original=self._image(index),
                    roi=self._image(index + 10),
                    metadata={},
                )["capture_id"]
                for index in range(3)
            ]
            remaining = {item["capture_id"] for item in count_store.list(limit=10)}
            self.assertEqual(remaining, set(ids[1:]))
            self.assertEqual(count_store.last_cleanup_report["removed_count"], 1)

            byte_store = CaptureStore(
                Path(directory) / "bytes",
                retention=RetentionPolicy(None, 10, 1),
            )
            first = byte_store.save(
                original=self._image(20), roi=self._image(30), metadata={}
            )["capture_id"]
            second = byte_store.save(
                original=self._image(40), roi=self._image(50), metadata={}
            )["capture_id"]
            self.assertNotIn(first, {item["capture_id"] for item in byte_store.list(limit=10)})
            self.assertIn(second, {item["capture_id"] for item in byte_store.list(limit=10)})
            self.assertEqual(byte_store.last_cleanup_report["policy"]["max_bytes"], 1)

    def test_capture_age_retention_runs_at_startup(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            store = CaptureStore(root)
            record = store.save(
                original=self._image(),
                roi=self._image(120),
                metadata={},
            )
            records = store._read_index()
            records[0]["created_at"] = "2000-01-01T00:00:00+00:00"
            store._write_index(records)

            restarted = CaptureStore(
                root,
                retention=RetentionPolicy(60, 10, 10**9),
            )
            self.assertEqual(restarted.list(limit=10), [])
            self.assertEqual(restarted.last_cleanup_report["removed_count"], 1)
            self.assertFalse((root / record["capture_id"]).exists())

    def test_debug_run_count_retention_applies_across_restarts(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            stale = root / "detector-debug-20000101T000000Z-stale"
            stale.mkdir(parents=True)
            (stale / "frame-0001.jpg").write_bytes(b"old biometric bytes")
            archive = DetectorDebugCaptureStore(
                root,
                enabled=True,
                max_frames=1,
                min_interval_seconds=0.0,
                retention=RetentionPolicy(None, 1, 10**9),
            )
            result = archive.maybe_save(
                image_rgb=self._image(),
                device="/dev/video2",
                requested_resolution="640x480",
                detections=[],
                detection_ms=20.0,
            )
            self.assertTrue(result["saved"])
            self.assertFalse(stale.exists())
            self.assertEqual(result["retention"]["removed_count"], 1)

    def test_concurrent_saves_do_not_overwrite_records(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            store = CaptureStore(Path(directory))

            def save(index: int) -> str:
                return store.save(
                    original=self._image(index),
                    roi=self._image(index + 1),
                    metadata={"status": str(index)},
                )["capture_id"]

            with ThreadPoolExecutor(max_workers=8) as pool:
                ids = list(pool.map(save, range(24)))
            self.assertEqual(len(set(ids)), 24)
            self.assertEqual(len(store.list(limit=100)), 24)

    def test_paths_are_confined_and_cleanup_is_explicit(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            store = CaptureStore(Path(directory))
            record = store.save(original=self._image(), roi=self._image(), metadata={})
            with self.assertRaises(ValueError):
                store.path_for("../escape", "original")
            self.assertFalse(store.cleanup("missing"))
            self.assertTrue(store.cleanup(record["capture_id"]))
            self.assertEqual(store.list(limit=10), [])

    def test_template_deletion_removes_metadata_and_images(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            store = CaptureStore(Path(directory))
            record = store.save(
                original=self._image(),
                roi=self._image(),
                metadata={"model_id": "ccnet", "palm_id": "P-001:left"},
            )
            self.assertEqual(store.purge_template(model_id="ccnet", palm_id="P-001:left"), 1)
            with self.assertRaises(KeyError):
                store.get(record["capture_id"])
            self.assertFalse((Path(directory) / record["capture_id"]).exists())


if __name__ == "__main__":
    unittest.main()
