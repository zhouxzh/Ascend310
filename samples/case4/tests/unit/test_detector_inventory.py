from __future__ import annotations

import hashlib
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import types
import unittest
from unittest.mock import patch


_HAS_RUNTIME = all(
    importlib.util.find_spec(name) is not None for name in ("cv2", "numpy")
)


@unittest.skipUnless(_HAS_RUNTIME, "detector inventory tests require OpenCV and NumPy")
class DetectorInventoryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        from palmprint_workbench.runtime import detector

        cls.detector = detector
        cls.manifest_payload = json.loads(
            detector.MANIFEST_PATH.read_text(encoding="utf-8")
        )

    def setUp(self) -> None:
        environment = types.SimpleNamespace(
            observed=True,
            compute_tier="20T",
            cann_version="8.0.0",
        )
        detector_patch = patch.object(
            self.detector,
            "_observed_detector_environment",
            return_value=environment,
        )
        detector_patch.start()
        self.addCleanup(detector_patch.stop)

    def test_catalog_excludes_removed_direct_stretch_models(self) -> None:
        model_ids = [
            str(model["id"]) for model in self.manifest_payload["models"]
        ]
        self.assertTrue(model_ids)
        self.assertFalse(
            any("direct_stretch" in model_id for model_id in model_ids)
        )
        self.assertTrue(
            all(
                "letterbox" in model_id or model_id.startswith("nanodet-plus-")
                for model_id in model_ids
            )
        )
        self.assertIn("nanodet-plus-m-320-palm", model_ids)

    def _catalog_fixture(
        self,
        root: Path,
        content: bytes,
        *,
        declared_bytes: int | None = None,
        declared_sha256: str | None = None,
    ) -> tuple[Path, Path]:
        model = dict(self.manifest_payload["models"][0])
        path = root / "models" / "om" / "hash-test.om"
        path.parent.mkdir(parents=True)
        path.write_bytes(content)
        model.update(
            {
                "id": "hash-test-detector",
                "path": "models/om/hash-test.om",
                "bytes": len(content) if declared_bytes is None else declared_bytes,
                "sha256": (
                    hashlib.sha256(content).hexdigest()
                    if declared_sha256 is None
                    else declared_sha256
                ),
            }
        )
        payload = {
            "schema_version": 3,
            "kind": "palm_detector_catalog",
            "default_model_id": model["id"],
            "models": [model],
        }
        manifest = root / "detector_manifest.json"
        manifest.write_text(
            json.dumps(payload, ensure_ascii=False),
            encoding="utf-8",
        )
        return manifest, path

    def test_catalog_uses_cached_full_hash_and_keeps_missing_rows_visible(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            manifest, artifact = self._catalog_fixture(root, b"ORIGINAL-OM")
            with patch.object(self.detector, "MANIFEST_PATH", manifest), patch.object(
                self.detector, "MODEL_ASSET_ROOT", root
            ):
                first = self.detector.detector_catalog()
                self.assertEqual(len(first), 1)
                self.assertEqual(first[0]["status"], "ready")
                self.assertTrue(first[0]["file_present"])
                self.assertTrue(first[0]["size_match"])
                self.assertTrue(first[0]["hash_match"])
                self.assertTrue(first[0]["available"])
                self.assertTrue(first[0]["runnable"])

                with patch.object(
                    self.detector.hashlib,
                    "sha256",
                    side_effect=AssertionError("cached hash must be reused"),
                ):
                    cached = self.detector.detector_catalog()
                self.assertEqual(cached, first)

                artifact.unlink()
                missing = self.detector.detector_catalog()
            self.assertEqual(len(missing), 1)
            self.assertEqual(missing[0]["id"], "hash-test-detector")
            self.assertFalse(missing[0]["file_present"])
            self.assertFalse(missing[0]["size_match"])
            self.assertFalse(missing[0]["hash_match"])
            self.assertFalse(missing[0]["available"])
            self.assertFalse(missing[0]["runnable"])
            self.assertEqual(missing[0]["status"], "missing")
            self.assertTrue(missing[0]["reason"])

    def test_unknown_board_never_reports_detector_as_ready(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            manifest, _artifact = self._catalog_fixture(root, b"ORIGINAL-OM")
            unknown = types.SimpleNamespace(
                observed=False,
                compute_tier=None,
                cann_version=None,
            )
            with patch.object(self.detector, "MANIFEST_PATH", manifest), patch.object(
                self.detector, "MODEL_ASSET_ROOT", root
            ), patch.object(
                self.detector,
                "_observed_detector_environment",
                return_value=unknown,
            ):
                catalog = self.detector.detector_catalog()
            self.assertEqual(catalog[0]["status"], "board_unknown")
            self.assertFalse(catalog[0]["available"])

    def test_hash_mismatch_is_visible_but_not_executable(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            manifest, artifact = self._catalog_fixture(root, b"AAAA")
            with patch.object(self.detector, "MANIFEST_PATH", manifest), patch.object(
                self.detector, "MODEL_ASSET_ROOT", root
            ):
                self.assertEqual(
                    self.detector.detector_catalog()[0]["status"], "ready"
                )
                old_mtime = artifact.stat().st_mtime_ns
                artifact.write_bytes(b"BBBB")
                os.utime(
                    artifact,
                    ns=(old_mtime + 1_000_000_000, old_mtime + 1_000_000_000),
                )
                catalog = self.detector.detector_catalog()
                self.assertEqual(catalog[0]["status"], "hash_mismatch")
                self.assertTrue(catalog[0]["file_present"])
                self.assertTrue(catalog[0]["size_match"])
                self.assertFalse(catalog[0]["hash_match"])
                self.assertFalse(catalog[0]["available"])
                self.assertFalse(catalog[0]["runnable"])
                with self.assertRaisesRegex(ValueError, "SHA-256"):
                    self.detector.PalmDetector()._model_path()

    def test_contract_mismatch_retains_runner_when_acl_cleanup_fails(self) -> None:
        from palmprint_workbench.runtime import candidate_runners

        class StuckRunner:
            input_shapes: list[tuple[int, ...]] = []
            output_shapes: list[tuple[int, ...]] = []

            def __init__(self) -> None:
                self.closed = False
                self.close_calls: list[bool] = []

            def close(self, *, suppress_errors: bool = False) -> list[object]:
                self.close_calls.append(suppress_errors)
                return []

        runner = StuckRunner()
        with candidate_runners._RETAINED_RUNNERS_LOCK:
            candidate_runners._RETAINED_RUNNERS.clear()
        detector = self.detector.PalmDetector()
        try:
            with patch.object(
                self.detector.PalmDetector,
                "_model_path",
                return_value=Path("ignored.om"),
            ), patch.object(
                candidate_runners,
                "_CandidateRunner",
                return_value=runner,
            ):
                with self.assertRaisesRegex(ValueError, "输入输出形状不匹配"):
                    detector._run(None)

            self.assertIsNone(detector.runner)
            self.assertEqual(runner.close_calls, [True, True, True])
            with candidate_runners._RETAINED_RUNNERS_LOCK:
                self.assertIs(candidate_runners._RETAINED_RUNNERS[id(runner)], runner)
        finally:
            with candidate_runners._RETAINED_RUNNERS_LOCK:
                candidate_runners._RETAINED_RUNNERS.clear()


if __name__ == "__main__":
    unittest.main()
