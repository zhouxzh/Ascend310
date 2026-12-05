from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import unittest
from unittest.mock import patch

HAS_IMAGE_RUNTIME = all(
    importlib.util.find_spec(name) is not None
    for name in ("cv2", "numpy", "fastapi")
)

if HAS_IMAGE_RUNTIME:
    import numpy as np

    from palmprint_workbench.api import server
    from palmprint_workbench.runtime import detector as detector_module
    from palmprint_workbench.runtime.detector import (
        MAX_PALM_DETECTIONS,
        PalmBox,
        _decoded_detections,
        _detector_item_for_tier,
        _nms,
        _parse_spec,
        decode,
        decode_with_debug,
        default_detector_id,
        detector_spec,
        load_detector_catalog,
        prepare_input,
    )


@unittest.skipUnless(HAS_IMAGE_RUNTIME, "image and API runtime dependencies are unavailable")
class SinglePalmDetectorTests(unittest.TestCase):
    def setUp(self) -> None:
        if not HAS_IMAGE_RUNTIME:
            return
        from palmprint_workbench.domain.registry import BoardEnvironment

        environment = BoardEnvironment(
            "Ascend 310B4",
            "8T",
            "unit-test injection",
            True,
            cann_version="8.0.0",
        )
        server.WORKBENCH.registry._board_environment_provider = lambda: environment
        server.WORKBENCH.registry._board_environment_cache = None
        detector_patch = patch.object(
            detector_module,
            "_observed_detector_environment",
            return_value=environment,
        )
        detector_patch.start()
        self.addCleanup(detector_patch.stop)

    def test_catalog_exposes_only_single_class_palm_detectors(self) -> None:
        default_id, specs = load_detector_catalog()
        self.assertGreaterEqual(len(specs), 1)
        self.assertIn(default_id, specs)
        self.assertTrue(all(spec.class_names == ("palm",) for spec in specs.values()))
        self.assertTrue(all(spec.geometry == "palm_letterbox" for spec in specs.values()))
        for model_id, spec in specs.items():
            self.assertIn(spec.family, {"picodet", "nanodet"}, model_id)
            if spec.family == "picodet":
                self.assertEqual(spec.score_threshold, 0.55)
                self.assertEqual(spec.nms_iou_threshold, 0.50)
            else:
                self.assertEqual(spec.input_shape, (1, 3, 320, 320))
                self.assertEqual(spec.output_shapes, ((1, 2125, 33),))
                self.assertEqual(spec.score_threshold, 0.35)
                self.assertEqual(spec.nms_iou_threshold, 0.60)
            self.assertEqual(spec.nms_containment_threshold, 0.90)
        self.assertEqual(default_detector_id(), default_id)

    def test_detector_tier_variant_overrides_artifact_only(self) -> None:
        payload = json.loads(
            (
                Path(__file__).resolve().parents[2] / "detector_manifest.json"
            ).read_text(encoding="utf-8")
        )
        item = dict(payload["models"][0])
        item["artifact_variants"] = [
            {
                "tier": "8T",
                "path": "models/om/variant__8t.om",
                "bytes": 123,
                "sha256": "a" * 64,
                "generated_tier": "8T",
            }
        ]
        selected_8t = _detector_item_for_tier(item, "8T")
        selected_20t = _detector_item_for_tier(item, "20T")
        self.assertEqual(selected_8t["path"], "models/om/variant__8t.om")
        self.assertEqual(selected_8t["bytes"], 123)
        self.assertEqual(selected_8t["input_shape"], item["input_shape"])
        self.assertEqual(selected_20t["path"], item["path"])

    def test_decode_keeps_only_high_scoring_palm_boxes(self) -> None:
        spec = detector_spec()
        boxes = np.array(
            [[10, 10, 100, 100], [200, 20, 300, 140]], dtype=np.float32
        )
        scores = np.array([[0.91], [0.20]], dtype=np.float32)
        result = _decoded_detections(boxes, scores, spec)
        self.assertEqual(len(result), 1)
        self.assertAlmostEqual(result[0].score, 0.91)

    def test_runtime_returns_only_highest_scoring_palm_box(self) -> None:
        spec = detector_spec()
        boxes = np.array(
            [[10, 10, 100, 100], [200, 20, 300, 140]], dtype=np.float32
        )
        scores = np.array([[0.81], [0.94]], dtype=np.float32)
        result = _decoded_detections(boxes, scores, spec)
        self.assertEqual(MAX_PALM_DETECTIONS, 1)
        self.assertEqual(len(result), 1)
        self.assertAlmostEqual(result[0].score, 0.94)

    def test_nms_identical_duplicates_keep_best_score(self) -> None:
        boxes = np.array(
            [[0, 0, 100, 100], [0, 0, 100, 100], [5, 5, 105, 105]],
            dtype=np.float32,
        )
        self.assertEqual(_nms(boxes, np.array([0.8, 0.95, 0.9]), 0.6), [1])

    def test_nested_duplicate_is_suppressed_by_containment(self) -> None:
        boxes = np.array(
            [[0, 0, 100, 100], [20, 20, 80, 80]],
            dtype=np.float32,
        )
        self.assertEqual(
            _nms(
                boxes,
                np.array([0.9, 0.8]),
                0.6,
                containment_threshold=0.9,
            ),
            [0],
        )

    def test_detection_log_contains_boxes_without_image_data(self) -> None:
        boxes = [PalmBox((10, 20, 110, 140), 0.91)]
        server._DETECTION_LOG_LAST.clear()
        with patch.object(server.logger, "info") as write:
            logged = server._log_palm_detections(
                source="test",
                boxes=boxes,
                detector_id="picodet-letterbox-picodet-m-416",
                detection_ms=12.5,
                image_shape=(480, 640, 3),
            )
        self.assertTrue(logged)
        write.assert_called_once()
        formatted = write.call_args.args[1]
        self.assertIn('"box_count":1', formatted)
        self.assertIn('"score":0.91', formatted)
        self.assertNotIn("image", formatted.lower())
        self.assertNotIn("base64", formatted.lower())

    def test_manifest_rejects_direct_stretch_geometry(self) -> None:
        payload = json.loads(
            (
                Path(__file__).resolve().parents[2] / "detector_manifest.json"
            ).read_text(encoding="utf-8")
        )
        item = dict(payload["models"][0])
        item["geometry"] = "direct_stretch"
        with self.assertRaisesRegex(ValueError, "unsupported detector geometry"):
            _parse_spec(item)

    def test_manifest_rejects_family_preprocess_contract_mismatch(self) -> None:
        payload = json.loads(
            (
                Path(__file__).resolve().parents[2] / "detector_manifest.json"
            ).read_text(encoding="utf-8")
        )
        picodet = next(
            (item for item in payload["models"] if item["family"] == "picodet"),
            None,
        )
        if picodet is None:
            self.skipTest("active detector package has no PicoDet model")
        picodet["resize_interpolation"] = "linear"
        with self.assertRaisesRegex(ValueError, "preprocessing contract mismatch"):
            _parse_spec(picodet)

    def test_offline_decode_reconstructs_letterbox_geometry(self) -> None:
        try:
            spec = detector_spec("picodet-letterbox-picodet-m-416")
        except KeyError:
            self.skipTest("active detector package has no LetterBox PicoDet")
        outputs = [
            np.zeros(shape, dtype=np.float32) for shape in spec.output_shapes
        ]
        # Feature-map cell (6, 6) at stride 32, with 64-pixel DFL distances on
        # all sides. In the 416x416 tensor this is box (144,144,272,272).
        outputs[2][0, 84, 0] = 0.95
        outputs[6][0, 84, [2, 10, 18, 26]] = 100.0
        detection = decode(outputs, (480, 640), model_id=spec.id)[0]
        # min target scale is 416/640=0.65; resized height is 312 and top pad 52.
        self.assertAlmostEqual(detection.xyxy[0], 144 / 0.65, places=4)
        self.assertAlmostEqual(detection.xyxy[1], (144 - 52) / 0.65, places=4)
        self.assertAlmostEqual(detection.xyxy[2], 272 / 0.65, places=4)
        self.assertAlmostEqual(detection.xyxy[3], (272 - 52) / 0.65, places=4)
        _, debug = decode_with_debug(outputs, (480, 640), model_id=spec.id)
        self.assertEqual(debug["preprocess_mode"], "palm_letterbox")
        self.assertAlmostEqual(debug["scale_x"], 0.65)
        self.assertAlmostEqual(debug["pad_y"], 52.0)

    def test_recognition_payload_has_no_surface_gate(self) -> None:
        from palmprint_workbench.services import workbench as service_layer

        image = np.zeros((64, 64, 3), dtype=np.uint8)
        box = PalmBox((8, 8, 56, 56), 0.9)
        options = server.RecognitionOptions(
            model_id="ccnet",
            detector_id="picodet-letterbox-picodet-m-416",
            backend="npu",
            precision="mixed_fp16",
        )
        with patch.object(service_layer, "detect_palms", return_value=[box]):
            payload = server._recognition_payload(image, options)
        self.assertEqual(payload["detection_count"], 1)
        self.assertEqual(payload["palm_count"], 1)
        self.assertNotIn("surface", payload["hands"][0])
        self.assertNotIn("surface_accepted", payload["hands"][0])

    def test_enrollment_identity_uses_generic_palm_slot(self) -> None:
        options = server.EnrollmentOptions(
            model_id="ccnet",
            backend="npu",
            precision="mixed_fp16",
            person_id="P-001",
            mode="self_service",
        )
        person_id, display_name, palm_slot = server._validate_enrollment_identity(options)
        self.assertEqual(person_id, "P-001")
        self.assertEqual(display_name, "P-001")
        self.assertEqual(palm_slot, "palm")
