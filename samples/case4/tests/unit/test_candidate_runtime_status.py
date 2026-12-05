from __future__ import annotations

import hashlib
import importlib.util
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch


_HAS_RUNTIME = all(
    importlib.util.find_spec(name) is not None for name in ("cv2", "numpy")
)


@unittest.skipUnless(_HAS_RUNTIME, "candidate asset tests require OpenCV and NumPy")
class CandidateRuntimeAssetStatusTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        from palmprint_workbench.runtime import candidate_runners

        cls.module = candidate_runners

    def test_cached_full_hash_and_hash_mismatch_fail_closed(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            artifact = root / "models" / "om" / "candidate.om"
            artifact.parent.mkdir(parents=True)
            artifact.write_bytes(b"AAAA")
            spec = {
                "id": "candidate-test",
                "om_path": "models/om/candidate.om",
                "bytes": 4,
                "sha256": hashlib.sha256(b"AAAA").hexdigest(),
                "tier": "8T",
                "generated_cann": "8.0.0",
                "source_revision": "a" * 40,
            }
            with patch.object(self.module, "MODEL_ASSET_ROOT", root), patch.object(
                self.module, "_runtime_tier", return_value="8T"
            ), patch.object(
                self.module, "_runtime_cann_version", return_value="8.0.0"
            ):
                ready = self.module.candidate_asset_status(spec)
                self.assertEqual(ready["status"], "ready")
                self.assertTrue(ready["hash_match"])
                self.assertTrue(ready["available"])
                with patch.object(
                    self.module.hashlib,
                    "sha256",
                    side_effect=AssertionError("cached hash must be reused"),
                ):
                    cached = self.module.candidate_asset_status(spec)
                self.assertEqual(cached, ready)

                old_mtime = artifact.stat().st_mtime_ns
                artifact.write_bytes(b"BBBB")
                os.utime(
                    artifact,
                    ns=(old_mtime + 1_000_000_000, old_mtime + 1_000_000_000),
                )
                mismatch = self.module.candidate_asset_status(spec)
                self.assertEqual(mismatch["status"], "hash_mismatch")
                self.assertFalse(mismatch["hash_match"])
                self.assertFalse(mismatch["available"])
                with self.assertRaisesRegex(ValueError, "SHA-256"):
                    self.module.verify_candidate_asset(spec)

    def test_retained_cleanup_failure_blocks_new_candidate_runs(self) -> None:
        import numpy as np

        with self.module._RETAINED_RUNNERS_LOCK:
            self.module._RETAINED_RUNNERS[999] = object()
        try:
            with self.assertRaisesRegex(RuntimeError, "new candidate execution"):
                self.module.run_candidate(
                    "unused",
                    np.zeros((16, 16, 3), dtype=np.uint8),
                )
        finally:
            with self.module._RETAINED_RUNNERS_LOCK:
                self.module._RETAINED_RUNNERS.pop(999, None)

    def test_unknown_board_or_cann_fails_closed(self) -> None:
        spec = {
            "id": "candidate-test",
            "om_path": "models/om/candidate.om",
            "bytes": 4,
            "sha256": hashlib.sha256(b"AAAA").hexdigest(),
            "tier": "8T",
            "generated_cann": "8.0.0",
            "source_revision": "a" * 40,
        }
        with patch.object(self.module, "_runtime_tier", return_value=None), patch.object(
            self.module, "_runtime_cann_version", return_value="8.0.0"
        ):
            unknown_tier = self.module.candidate_asset_status(spec)
        self.assertEqual(unknown_tier["status"], "tier_mismatch")
        self.assertFalse(unknown_tier["available"])

        with patch.object(self.module, "_runtime_tier", return_value="8T"), patch.object(
            self.module, "_runtime_cann_version", return_value=None
        ):
            unknown_cann = self.module.candidate_asset_status(spec)
        self.assertEqual(unknown_cann["status"], "cann_mismatch")
        self.assertFalse(unknown_cann["available"])

    def test_mutable_source_revision_is_not_runnable(self) -> None:
        spec = {
            "id": "candidate-test",
            "om_path": "models/om/candidate.om",
            "bytes": 4,
            "sha256": hashlib.sha256(b"AAAA").hexdigest(),
            "tier": "8T",
            "generated_cann": "8.0.0",
            "source_revision": "main",
        }
        with patch.object(self.module, "_runtime_tier", return_value="8T"), patch.object(
            self.module, "_runtime_cann_version", return_value="8.0.0"
        ):
            status = self.module.candidate_asset_status(spec)
        self.assertEqual(status["status"], "source_revision_unpinned")
        self.assertFalse(status["available"])

    def test_tier_variant_is_selected_by_full_hash(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            artifact = root / "models" / "om" / "candidate-8t.om"
            artifact.parent.mkdir(parents=True)
            artifact.write_bytes(b"8T-OM")
            spec = {
                "id": "candidate-test",
                "om_path": "models/om/candidate-20t.om",
                "bytes": 4,
                "sha256": hashlib.sha256(b"20T!").hexdigest(),
                "tier": "20T",
                "generated_cann": "8.0.0",
                "source_revision": "a" * 40,
                "artifact_variants": [
                    {
                        "om_path": "models/om/candidate-8t.om",
                        "bytes": 5,
                        "sha256": hashlib.sha256(b"8T-OM").hexdigest(),
                        "tier": "8T",
                        "precision": "allow_mix_precision",
                        "generated_cann": "8.0.0",
                    }
                ],
            }
            with patch.object(self.module, "MODEL_ASSET_ROOT", root), patch.object(
                self.module, "_runtime_tier", return_value="8T"
            ), patch.object(
                self.module, "_runtime_cann_version", return_value="8.0.0"
            ):
                status = self.module.candidate_asset_status(spec)
                self.assertEqual(status["status"], "ready")
                self.assertEqual(status["tier"], "8T")
                self.assertTrue(status["hash_match"])
                self.assertEqual(
                    self.module.verify_candidate_asset(spec), artifact
                )


if __name__ == "__main__":
    unittest.main()
