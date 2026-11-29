from __future__ import annotations

import copy
from dataclasses import replace
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from palmprint_workbench.config import MODEL_ASSET_ROOT, REGISTRY_PATH, ROOT
from palmprint_workbench.domain.admission import resolve_runtime_model
from palmprint_workbench.domain.registry import (
    BoardEnvironment,
    ModelRegistry,
    detect_board_environment,
    load_runtime_candidate_manifest,
    runtime_candidate_entry,
    validate_runtime_candidate_manifest_payload,
)


def registry_for_board(
    npu_model: str,
    compute_tier: str,
    path: Path = REGISTRY_PATH,
    candidate_path: Path | None = None,
) -> ModelRegistry:
    return ModelRegistry(
        path,
        candidate_path,
        board_environment_provider=lambda: BoardEnvironment(
            npu_model, compute_tier, "unit-test injection", True
        ),
    )


def registry_8t(
    path: Path = REGISTRY_PATH,
    candidate_path: Path | None = None,
) -> ModelRegistry:
    return registry_for_board("Ascend 310B4", "8T", path, candidate_path)


def registry_20t(
    path: Path = REGISTRY_PATH,
    candidate_path: Path | None = None,
) -> ModelRegistry:
    return registry_for_board("Ascend 310B1", "20T", path, candidate_path)


class ModelRegistryCandidateTests(unittest.TestCase):
    def test_configured_model_asset_root_resolves_outside_source_release(self):
        """A tier-specific asset package must not resolve through ROOT."""

        payload = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as directory:
            asset_root = Path(directory)
            model_dir = asset_root / "models"
            model_dir.mkdir()
            (model_dir / "registry.json").write_text(
                json.dumps(payload), encoding="utf-8"
            )
            (asset_root / "candidate_manifest.json").write_text(
                (ROOT / "candidate_manifest.json").read_text(encoding="utf-8"),
                encoding="utf-8",
            )
            environment = os.environ.copy()
            environment["PALMPRINT_ROOT"] = str(ROOT)
            environment["PALMPRINT_MODEL_ASSET_ROOT"] = str(asset_root)
            command = (
                "import json; from palmprint_workbench.config import REGISTRY_PATH; "
                "from palmprint_workbench.domain.registry import ModelRegistry; "
                "registry = ModelRegistry(board_environment_provider=lambda: "
                "{'npu_model':'Ascend 310B4','compute_tier':'8T',"
                "'evidence':'unit-test','observed':True}); "
                "spec = registry.get_runtime('ccnet'); "
                "candidate = registry._candidate_embedding_spec("
                "'compnet_tongji_600', production=True); "
                "print(json.dumps({'registry': str(REGISTRY_PATH), "
                "'om': str(spec.om_path('mixed_fp16')), "
                "'candidate_onnx': str(candidate.path('reference_onnx')), "
                "'candidate_om': str(candidate.om_path('mixed_fp16'))}))"
            )
            result = subprocess.run(
                [sys.executable, "-c", command],
                cwd=ROOT,
                env=environment,
                check=True,
                capture_output=True,
                text=True,
            )
            resolved = json.loads(result.stdout)
            self.assertEqual(Path(resolved["registry"]), model_dir / "registry.json")
            self.assertEqual(
                Path(resolved["om"]),
                model_dir / "om" / "palm_ccnet_mixed_fp16.om",
            )
            self.assertEqual(
                Path(resolved["candidate_onnx"]),
                model_dir / "onnx" / "compnet_tongji_600.onnx",
            )
            self.assertEqual(
                Path(resolved["candidate_om"]),
                model_dir / "om" / "compnet_tongji_600_mixed_fp16.om",
            )

    def test_runtime_models_remain_separate_from_candidates(self):
        registry = registry_8t()
        # The production registry is NPU-only.  Legacy CompNet/EDCC entries
        # live in the offline inventory and must not appear in bootstrap data.
        self.assertEqual({spec.id for spec in registry.all()}, {"ccnet"})
        self.assertEqual({spec.id for spec in registry.offline_models()}, {"compnet", "edcc"})
        self.assertGreaterEqual(len(registry.candidates()), 6)
        self.assertNotIn("compnet_tongji_600", {spec.id for spec in registry.all()})

    def test_runtime_candidate_visibility_excludes_archived_research_entries(self):
        registry = registry_8t()
        self.assertEqual(
            registry.runtime_candidate_ids(),
            [
                "ccnet",
                "compnet_tongji_600",
                "compnet_iitd_460",
                "compnet_rest_358",
                "compnet_xjtu_flash_200",
                "compnet_xjtu_natural_200",
            ],
        )
        self.assertEqual(
            {candidate.id for candidate in registry.runtime_candidates()},
            set(registry.runtime_candidate_ids()),
        )
        self.assertNotIn("ppnet", registry.runtime_candidate_ids())

    def test_manual_test_profile_exposes_only_hash_verified_compnet(self):
        registry = registry_8t()
        specs = registry.all(include_manual_test=True)
        ids = {spec.id for spec in specs}
        self.assertEqual(
            ids,
            {
                "ccnet",
                "compnet_tongji_600",
                "compnet_iitd_460",
                "compnet_rest_358",
                "compnet_xjtu_flash_200",
                "compnet_xjtu_natural_200",
            },
        )
        for spec in specs:
            if spec.id.startswith("compnet_"):
                self.assertTrue(spec.raw["manual_test_candidate"])
                self.assertTrue(spec.raw["manual_test_pending"])
                self.assertEqual(spec.raw["om_models"].keys(), {"mixed_fp16"})

    def test_manual_test_runtime_asset_gate_keeps_candidate_spec_context(self):
        registry = registry_8t()
        spec = resolve_runtime_model(
            "compnet_tongji_600",
            registry=registry,
            verify_assets=True,
            include_manual_test=True,
        )
        status = registry.runtime_asset_status(spec)
        self.assertTrue(status["ok"], status)
        self.assertEqual(status["assets"]["mixed_fp16_om"]["status"], "ready")

    def test_ccnet_runtime_assets_are_pinned_and_verified_on_both_admitted_boards(self):
        registry_8t_instance = registry_8t()
        status_8t = registry_8t_instance.runtime_asset_status("ccnet")
        self.assertTrue(status_8t["ok"], status_8t)
        self.assertEqual(status_8t["precision"], "mixed_fp16")
        self.assertEqual(status_8t["assets"]["mixed_fp16_om"]["status"], "ready")
        self.assertEqual(status_8t["board"]["matched_admission"]["npu_model"], "Ascend 310B4")
        self.assertEqual(status_8t["board"]["matched_admission"]["compute_tier"], "8T")
        self.assertEqual(registry_8t_instance.model_threshold("ccnet"), 0.75)

        registry_20t_instance = registry_20t()
        status_20t = registry_20t_instance.runtime_asset_status("ccnet")
        self.assertTrue(status_20t["ok"], status_20t)
        self.assertEqual(status_20t["assets"]["mixed_fp16_om"]["status"], "ready")
        self.assertEqual(status_20t["board"]["matched_admission"]["npu_model"], "Ascend 310B1")
        self.assertEqual(status_20t["board"]["matched_admission"]["compute_tier"], "20T")
        self.assertIn(
            "runtime_asset_hashes_verified",
            status_20t["board"]["matched_admission"]["evidence_status"],
        )
        self.assertEqual(
            len(status_20t["board"]["expected"]["admissions"]),
            2,
        )

    def test_board_detection_uses_one_model_and_does_not_merge_tiers(self):
        class Result:
            def __init__(self, stdout: str) -> None:
                self.stdout = stdout
                self.stderr = ""

        isolated = detect_board_environment(
            command_runner=lambda *args, **kwargs: Result("0 310B4 ...")
        )
        self.assertTrue(isolated.observed)
        self.assertEqual((isolated.npu_model, isolated.compute_tier), ("Ascend 310B4", "8T"))

        mixed = detect_board_environment(
            command_runner=lambda *args, **kwargs: Result("0 310B4 ...\n1 310B1 ...")
        )
        self.assertFalse(mixed.observed)
        self.assertIsNone(mixed.npu_model)
        self.assertIsNone(mixed.compute_tier)

    def test_20t_admission_passes_and_unlisted_or_unknown_board_fails_closed(self):
        board_20t = registry_20t()
        status_20t = board_20t.runtime_asset_status("ccnet")
        self.assertTrue(status_20t["ok"], status_20t)
        self.assertTrue(status_20t["board"]["ok"])
        self.assertEqual(status_20t["board"]["matched_admission"]["npu_model"], "Ascend 310B1")
        self.assertEqual(status_20t["board"]["matched_admission"]["compute_tier"], "20T")
        self.assertEqual(resolve_runtime_model("ccnet", registry=board_20t).id, "ccnet")

        unlisted_board = registry_for_board("Ascend 310B2", "8T")
        status = unlisted_board.runtime_asset_status("ccnet")
        self.assertFalse(status["ok"])
        self.assertIn("生产准入不匹配", " ".join(status["reasons"]))
        self.assertIn("Ascend 310B2/8T", " ".join(status["reasons"]))
        with self.assertRaises(RuntimeError):
            resolve_runtime_model("ccnet", registry=unlisted_board)

        unknown_board = ModelRegistry(board_environment_provider=lambda: None)
        status = unknown_board.runtime_asset_status("ccnet")
        self.assertFalse(status["ok"])
        self.assertIn("无法建立当前板卡", " ".join(status["reasons"]))

    def test_legacy_single_admission_remains_supported(self):
        payload = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
        payload["models"][0].pop("production_admissions")
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "registry.json"
            path.write_text(json.dumps(payload), encoding="utf-8")
            status_8t = registry_8t(path).runtime_asset_status("ccnet")
            status_20t = registry_20t(path).runtime_asset_status("ccnet")
        self.assertTrue(status_8t["ok"], status_8t)
        self.assertFalse(status_20t["ok"])
        self.assertIn("生产准入不匹配", " ".join(status_20t["reasons"]))

    def test_production_admissions_reject_duplicate_and_unsupported_pairs(self):
        payload = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
        original = payload["models"][0]["production_admissions"]
        mutations = {
            "duplicate": original + [copy.deepcopy(original[0])],
            "unsupported_pair": [dict(original[0], compute_tier="20T")],
            "unknown_tier": [dict(original[1], compute_tier="12T")],
            "missing_evidence": [
                {key: value for key, value in original[0].items() if key != "evidence_status"}
            ],
            "empty": [],
        }
        for name, admissions in mutations.items():
            with self.subTest(name=name), tempfile.TemporaryDirectory() as directory:
                mutated = copy.deepcopy(payload)
                mutated["models"][0]["production_admissions"] = admissions
                path = Path(directory) / "registry.json"
                path.write_text(json.dumps(mutated), encoding="utf-8")
                with self.assertRaises(ValueError):
                    ModelRegistry(path, board_environment_provider=lambda: None)

    def test_dataset_manifest_exposes_archive_and_extract_fields_for_every_entry(self):
        payload = json.loads(
            (ROOT / "dataset_manifest.json").read_text(encoding="utf-8")
        )
        self.assertEqual(payload["schema_version"], 1)
        for item in payload["datasets"]:
            self.assertIsInstance(item.get("archive"), str)
            self.assertTrue(item["archive"])
            self.assertIsInstance(item.get("extract_dir"), str)
            self.assertTrue(item["extract_dir"])
            if "local_dir" in item:
                self.assertIsInstance(item["local_dir"], str)

    def test_strict_candidate_manifest_uses_shared_validator(self):
        manifest = json.loads(
            (ROOT / "candidate_manifest.json").read_text(encoding="utf-8")
        )
        manifest["candidates"][0].pop("license")
        with tempfile.TemporaryDirectory() as directory:
            candidate_path = Path(directory) / "candidates.json"
            candidate_path.write_text(json.dumps(manifest), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "missing required keys: license"):
                ModelRegistry(candidate_path=candidate_path)

    def test_runtime_candidate_manifest_requires_provenance_license_audit_and_execution(self):
        payload = {
            "schema_version": 1,
            "models": [
                {
                    "id": "runtime-candidate",
                    "display_name": "Runtime Candidate",
                    "task_type": "embedding",
                    "modality": "palmprint",
                    "input_kind": "gray",
                    "input_shape": [1, 1, 128, 128],
                    "output_kind": "embedding",
                    "om_path": "models/om/runtime_candidate.om",
                    "bytes": 1024,
                    "sha256": "a" * 64,
                    "provenance": {
                        "source_url": "https://example.com/source",
                        "revision": "b" * 40,
                        "artifact_sha256": "a" * 64,
                    },
                    "license": {
                        "spdx": "Apache-2.0",
                        "usage": "runtime evaluation",
                        "redistribution": "not redistributed",
                    },
                    "audit": {
                        "status": "passed",
                        "artifact_verified": True,
                        "contract_verified": True,
                        "evidence_sha256": "c" * 64,
                    },
                    "execution": {
                        "status": "passed",
                        "backend": "npu",
                        "precision": "mixed_fp16",
                        "return_code": 0,
                        "clean_exit": True,
                        "npu_model": "Ascend 310B4",
                        "compute_tier": "8T",
                    },
                }
            ],
        }
        self.assertEqual(validate_runtime_candidate_manifest_payload(payload), [])
        selected = runtime_candidate_entry(
            payload,
            "runtime-candidate",
            board_environment=BoardEnvironment(
                "Ascend 310B4", "8T", "unit-test", True
            ),
        )
        self.assertEqual(selected["execution"]["precision"], "mixed_fp16")
        with self.assertRaises(PermissionError):
            runtime_candidate_entry(
                payload,
                "runtime-candidate",
                board_environment=BoardEnvironment(
                    "Ascend 310B1", "20T", "unit-test", True
                ),
            )
        payload["models"][0].pop("provenance")
        errors = validate_runtime_candidate_manifest_payload(payload)
        self.assertTrue(any("provenance" in error for error in errors))
        with self.assertRaisesRegex(ValueError, "Invalid runtime candidate manifest"):
            load_runtime_candidate_manifest()

    def test_reference_onnx_is_optional_for_om_only_runtime_assets(self):
        registry = registry_8t()
        spec = registry.get_runtime("ccnet")
        raw = copy.deepcopy(dict(spec.raw))
        raw["reference_onnx"] = "models/onnx/not-shipped-with-om-package.onnx"
        raw["assets"]["reference_onnx"]["path"] = raw["reference_onnx"]
        om_only = replace(spec, raw=raw)
        status = registry.runtime_asset_status(om_only)
        self.assertTrue(status["ok"], status)
        self.assertEqual(status["assets"]["reference_onnx"]["status"], "optional_missing")
        self.assertEqual(status["assets"]["mixed_fp16_om"]["status"], "ready")

    def test_all_compnet_checkpoints_have_verified_metadata(self):
        registry = registry_8t()
        expected = {
            "compnet_tongji_600": (
                "net_params_tongji_600.pth",
                21210404,
                "e27c86179dad2a69e9d9c7d4365eae5a31c3ccb4770a891a4ea3c1844d9f8a9a",
            ),
            "compnet_iitd_460": (
                "net_params_iitd_460.pth",
                20923684,
                "2e0744f4d73070d274822aa7c566a020daedd428761e90d78d1aecee6acccd77",
            ),
            "compnet_rest_358": (
                "net_params_rest_358.pth",
                20714788,
                "9d188319ffb3adbcde6543baac5e2487df2b025e49cffe174ef6279990a60e58",
            ),
            "compnet_xjtu_flash_200": (
                "net_params_if_200.pth",
                20391203,
                "af4f50d21843e57bf4039f9508d2c5bc2aa3d7352947d6a3e447292588b4e924",
            ),
            "compnet_xjtu_natural_200": (
                "net_params_in_200.pth",
                20391203,
                "65d99dd95237c645f1ce2a9e6f06e307beb5a5035c264ff10d8e8342e6a267bb",
            ),
        }
        compnet = registry.candidates_for("CompNet Static Gabor")
        self.assertEqual({spec.id for spec in compnet}, set(expected))
        with self.assertRaises(KeyError):
            registry.get_candidate("compnet_if_200")
        with self.assertRaises(KeyError):
            registry.get_candidate("compnet_in_200")
        for spec in compnet:
            filename, size, sha256 = expected[spec.id]
            self.assertEqual(spec.input_shape, (1, 1, 128, 128))
            self.assertEqual(spec.input_range, "nonzero_standardize")
            self.assertEqual(spec.feature_dim, 512)
            self.assertEqual(spec.metric, "cosine")
            self.assertEqual(spec.weight_status, "local_verified")
            self.assertEqual(spec.npu_status, "om_ready_admission_blocked")
            self.assertEqual(spec.checkpoint_size_bytes, size)
            self.assertEqual(spec.checkpoint_sha256, sha256)
            self.assertTrue(spec.checkpoint_verified)
            self.assertEqual(Path(spec.checkpoint).name, filename)
            self.assertTrue(
                spec.path("checkpoint").is_relative_to(MODEL_ASSET_ROOT)
            )
            self.assertEqual(spec.path("onnx_model").name, f"{spec.id}.onnx")
            self.assertEqual(spec.om_path("mixed_fp16").name, f"{spec.id}_mixed_fp16.om")

    def test_ppnet_candidate_preserves_license_and_pending_weight_state(self):
        spec = ModelRegistry().get_candidate("ppnet")
        self.assertEqual(spec.license, "CC-BY-NC-4.0")
        self.assertEqual(spec.source, "https://github.com/xuliangcs/ppnet")
        self.assertEqual(spec.weight_status, "official_link_unverified")
        self.assertEqual(spec.npu_status, "conversion_pending")
        self.assertIsNone(spec.checkpoint_sha256)
        self.assertEqual(spec.available_backends, ())
        artifact = spec.raw["weights"]["artifacts"][0]
        self.assertIn("drive.google.com", artifact["url"])

    def test_legacy_registry_without_candidates_still_loads(self):
        payload = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
        payload.pop("candidate_registry", None)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "registry.json"
            path.write_text(json.dumps(payload), encoding="utf-8")
            registry = registry_8t(path)
        self.assertEqual(registry.candidates(), [])

    def test_candidate_fields_reject_bad_sha_path_shape_backend_and_duplicates(self):
        manifest = json.loads((ROOT / "candidate_manifest.json").read_text(encoding="utf-8"))

        mutations = {
            "sha": lambda data: data["candidates"][1]["weights"]["artifacts"][0].update(
                {"sha256": "not-a-sha"}
            ),
            "path": lambda data: data["candidates"][1]["weights"]["artifacts"][0].update(
                {"local_path": "../escape.pth"}
            ),
            "duplicate": lambda data: data["candidates"][1].update(
                {"id": data["candidates"][0]["id"]}
            ),
            "backend": lambda data: data["candidates"][1].update(
                {"available_backends": ["cuda"]}
            ),
            "shape": lambda data: data["candidates"][1].update(
                {"input_shape": [0, 128]}
            ),
        }
        for name, mutate in mutations.items():
            with self.subTest(name=name), tempfile.TemporaryDirectory() as directory:
                candidate_path = Path(directory) / "candidates.json"
                mutated = copy.deepcopy(manifest)
                mutate(mutated)
                candidate_path.write_text(json.dumps(mutated), encoding="utf-8")
                with self.assertRaises(ValueError):
                    ModelRegistry(candidate_path=candidate_path)

    def test_pending_candidate_cannot_be_resolved_as_a_runtime_model(self):
        payload = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
        payload["admitted_candidates"] = ["compnet_tongji_600"]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "registry.json"
            path.write_text(json.dumps(payload), encoding="utf-8")
            registry = registry_8t(path)
            decision = registry.candidate_admission("compnet_tongji_600", verify_assets=False)
            self.assertFalse(decision.admitted)
            self.assertIn("candidate_manifest 未设置 production_enabled=true", decision.reasons)
            with self.assertRaises(KeyError):
                registry.get("compnet_tongji_600")

    def test_admitted_candidate_cannot_shadow_runtime_model(self):
        payload = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
        payload["admitted_candidates"] = ["ccnet"]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "registry.json"
            path.write_text(json.dumps(payload), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "collides with runtime model id"):
                ModelRegistry(path)

    def test_formal_admission_rejects_missing_two_clean_polyu_runs(self):
        """A clean Tongji report cannot substitute for the PolyU stability gate."""

        registry = registry_8t()
        candidate = registry.get_candidate("compnet_tongji_600")
        checkpoint = candidate.raw["weights"]["artifacts"][0]
        conversion = candidate.raw["conversion"]
        admission = {
            "schema_version": 1,
            "status": "admitted",
            "precision": "mixed_fp16",
            "npu_model": "Ascend 310B4",
            "compute_tier": "8T",
            "artifacts": {
                "checkpoint": {"verified": True, "bytes": checkpoint["bytes"], "sha256": checkpoint["sha256"]},
                "onnx": {"verified": True, "bytes": conversion["onnx_bytes"], "sha256": conversion["onnx_sha256"]},
                "mixed_fp16_om": {
                    "verified": True,
                    "bytes": conversion["mixed_fp16_bytes"],
                    "sha256": conversion["mixed_fp16_sha256"],
                    "precision": "mixed_fp16",
                },
            },
            "contract": {
                "task_type": "embedding",
                "input_shape": [1, 1, 128, 128],
                "input_range": candidate.input_range,
                "feature_dim": 512,
                "metric": "cosine",
            },
            "validation": {
                "numeric_consistency": {"status": "passed", "samples": 100},
                "tongji": {"status": "passed", "return_code": 0, "backend": "npu", "precision": "mixed_fp16"},
                "polyu_b": {"status": "failed", "runs": []},
                "lifecycle": {"status": "passed", "soak_cycles": 10, "clean_exit": True, "resource_release": "passed"},
                "faults": {
                    "status": "clear",
                    "rc_139": False,
                    "aicore": False,
                    "lpm": False,
                    "ras": False,
                    "device_reset": False,
                    "resource_leak": False,
                },
            },
        }
        reasons: list[str] = []
        registry._validate_admission_evidence(candidate, admission, checkpoint, conversion, reasons)
        self.assertIn("PolyU-B 正式评测未通过", reasons)
        self.assertIn("PolyU-B 需要两次独立全量运行", reasons)


if __name__ == "__main__":
    unittest.main()
