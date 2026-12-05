from __future__ import annotations

import json
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[2]
MANIFEST = ROOT / "candidate_runtime_manifest.json"
EXPECTED_IDS = {
    "lin_dxin_resnet18_pair",
    "ppnet",
    "kenan_cnn_palmar_veins",
    "palm_reject_efficientnet_b0",
    "palm_reject_lcnet_100",
    "palm_reject_nanodet_shufflenetv2_x1",
}


class CandidateRuntimeAssetTests(unittest.TestCase):
    def test_manifest_exposes_every_task_adapted_runtime_candidate(self) -> None:
        payload = json.loads(MANIFEST.read_text(encoding="utf-8"))
        entries = payload["models"]
        ids = [entry["id"] for entry in entries]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(set(ids), EXPECTED_IDS)
        self.assertEqual(
            {(entry["task_type"], entry["input_kind"], entry["output_kind"]) for entry in entries},
            {
                ("pair_comparison", "rgb_pair", "embedding_pair"),
                ("embedding", "gray", "embedding"),
                ("vein_classifier", "gray", "logits"),
                ("classifier", "rgb_roi", "binary_logits"),
            },
        )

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
                self.assertIn(
                    entry["audit_status"],
                    {
                        "om_ready_quality_issues",
                        "conversion_pending",
                        "needs_reimplementation",
                    },
                )
                self.assertIsInstance(entry["validation_pending"], bool)

    def test_every_runtime_candidate_declares_verifiable_artifact_metadata(self) -> None:
        payload = json.loads(MANIFEST.read_text(encoding="utf-8"))
        for entry in payload["models"]:
            artifacts = [entry, *entry.get("artifact_variants", [])]
            for artifact in artifacts:
                with self.subTest(candidate=entry["id"], tier=artifact.get("tier")):
                    self.assertIn(artifact.get("tier"), {"8T", "20T"})
                    self.assertRegex(
                        str(artifact.get("om_path") or ""),
                        r"^models/om/[A-Za-z0-9_.-]+\.om$",
                    )
                    self.assertIsInstance(artifact.get("bytes"), int)
                    self.assertGreater(artifact["bytes"], 0)
                    self.assertRegex(str(artifact.get("sha256") or ""), r"^[0-9a-f]{64}$")
                    self.assertEqual(
                        artifact.get("generated_cann") or entry.get("generated_cann"),
                        "8.0.0",
                    )

    def test_palm_reject_entries_declare_onnx_contract_metadata(self) -> None:
        payload = json.loads(MANIFEST.read_text(encoding="utf-8"))
        entries = {entry["id"]: entry for entry in payload["models"]}
        for candidate_id in (
            "palm_reject_efficientnet_b0",
            "palm_reject_lcnet_100",
            "palm_reject_nanodet_shufflenetv2_x1",
        ):
            entry = entries[candidate_id]
            self.assertTrue(entry["onnx_path"].endswith(".onnx"))
            self.assertTrue(entry["contract_path"].endswith(".contract.json"))
            self.assertEqual(entry["input_shape"], [1, 3, 416, 416])


if __name__ == "__main__":
    unittest.main()
