from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import unittest

from palmprint_workbench.config import MODEL_ASSET_ROOT

_HAS_RUNTIME = all(
    importlib.util.find_spec(name) is not None for name in ("cv2", "numpy")
)
if _HAS_RUNTIME:
    from palmprint_workbench.runtime.candidate_runners import candidate_asset_status
else:
    candidate_asset_status = None


ROOT = Path(__file__).resolve().parents[2]
MANIFEST = ROOT / "candidate_runtime_manifest.json"
EXPECTED_IDS = {
    "holzweber_resnet18_tongji",
    "holzweber_mobilenet_v2_tongji",
    "holzweber_roi_lanet",
    "lin_dxin_resnet18_pair",
    "ppnet",
    "kenan_cnn_palmar_veins",
    "palm_reject_efficientnet_b0",
    "palm_reject_lcnet_100",
    "palm_reject_nanodet_shufflenetv2_x1",
}


@unittest.skipUnless(
    _HAS_RUNTIME,
    "candidate runtime asset tests require OpenCV and NumPy",
)
class CandidateRuntimeAssetTests(unittest.TestCase):
    def test_manifest_exposes_every_manual_review_candidate(self) -> None:
        payload = json.loads(MANIFEST.read_text(encoding="utf-8"))
        entries = payload["models"]
        ids = [entry["id"] for entry in entries]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(set(ids), EXPECTED_IDS)
        self.assertTrue(all(entry["manual_test_pending"] for entry in entries))
        self.assertFalse(any(entry["production_enabled"] for entry in entries))

    def test_runtime_entries_reference_audit_sources_and_license(self) -> None:
        audit = json.loads(
            (ROOT / "candidate_manifest.json").read_text(encoding="utf-8")
        )
        audit_ids = {item["id"] for item in audit["candidates"]}
        runtime = json.loads(MANIFEST.read_text(encoding="utf-8"))
        for entry in runtime["models"]:
            with self.subTest(candidate=entry["id"]):
                self.assertIn(entry["audit_candidate_id"], audit_ids)
                self.assertTrue(entry["source_url"])
                self.assertTrue(entry["source_revision"])
                self.assertTrue(entry["license_spdx"])
                self.assertTrue(entry["license_usage"])
                self.assertTrue(entry["manual_test_enabled"])
                self.assertFalse(entry["production_enabled"])

    def test_every_runtime_candidate_asset_matches_bytes_and_hash(self) -> None:
        payload = json.loads(MANIFEST.read_text(encoding="utf-8"))
        for entry in payload["models"]:
            with self.subTest(candidate=entry["id"]):
                status = candidate_asset_status(entry)
                self.assertTrue(status["available"], status["reason"])
                self.assertTrue(status["size_match"])
                self.assertTrue(status["hash_match"])

    def test_palm_reject_entries_have_onnx_and_contract(self) -> None:
        payload = json.loads(MANIFEST.read_text(encoding="utf-8"))
        entries = {entry["id"]: entry for entry in payload["models"]}
        for candidate_id in (
            "palm_reject_efficientnet_b0",
            "palm_reject_lcnet_100",
            "palm_reject_nanodet_shufflenetv2_x1",
        ):
            entry = entries[candidate_id]
            self.assertTrue((MODEL_ASSET_ROOT / entry["onnx_path"]).is_file())
            self.assertTrue(
                (MODEL_ASSET_ROOT / entry["contract_path"]).is_file()
            )
            self.assertEqual(entry["input_shape"], [1, 3, 416, 416])


if __name__ == "__main__":
    unittest.main()
