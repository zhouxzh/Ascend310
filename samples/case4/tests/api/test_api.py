from __future__ import annotations

"""Contract tests for the FastAPI boundary.

The local authoring environment intentionally does not contain OpenCV/CANN
runtime assets.  The tests are therefore skipped when the board runtime
dependencies are absent; on the board they exercise the real route table and
the model/backend guards without opening a camera or running an OM model.
"""

import hashlib
import importlib.util
from pathlib import Path
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import ANY, patch


_RUNTIME_AVAILABLE = all(
    importlib.util.find_spec(name) is not None for name in ("cv2", "fastapi", "numpy")
)


@unittest.skipUnless(_RUNTIME_AVAILABLE, "board Python runtime dependencies are not installed")
class ApiContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from fastapi.testclient import TestClient

        from palmprint_workbench.api import server as api_server
        from palmprint_workbench.config import WORKBENCH_MODE

        cls.api_server = api_server
        cls.workbench_mode = WORKBENCH_MODE
        cls.client = TestClient(api_server.app)

    def setUp(self):
        with self.api_server._CAPTURE_PURGE_LOCK:
            self.api_server._PENDING_CAPTURE_PURGES.clear()

    def test_health_and_bootstrap(self):
        health = self.client.get("/api/health")
        self.assertEqual(health.status_code, 200)
        self.assertIn(health.json()["status"], {"ok", "warning"})
        self.assertIn("npu_runtime", health.json())
        self.assertIn("acl_lifecycle", health.json())
        for field in (
            "transport_ready",
            "runtime_importable",
            "model_ready",
            "template_store_ready",
            "template_store",
            "inference_smoke",
            "runnable_model_ids",
            "model_assets",
            "readiness",
            "release_id",
            "detector_debug_capture",
        ):
            self.assertIn(field, health.json())

        bootstrap = self.client.get("/api/bootstrap")
        self.assertEqual(bootstrap.status_code, 200)
        payload = bootstrap.json()
        self.assertGreaterEqual(len(payload["models"]), 1)
        detector_ids = {item["id"] for item in payload["detectors"]}
        self.assertGreaterEqual(len(detector_ids), 1)
        self.assertIn(payload["defaults"]["detector_id"], detector_ids)
        self.assertTrue(all(item["geometry"] == "palm_letterbox" for item in payload["detectors"]))
        self.assertEqual(payload["workbench_mode"], "test")
        self.assertEqual(payload["defaults"]["backend"], "npu")
        self.assertEqual(payload["defaults"]["precision"], "mixed_fp16")
        self.assertTrue(all("cpu" not in item.get("available_backends", []) for item in payload["models"]))
        self.assertTrue(all(item.get("id") != "edcc" for item in payload["models"]))
        compnet_ids = {
            item.get("id") for item in payload["models"] if str(item.get("id", "")).startswith("compnet_")
        }
        self.assertEqual(len(compnet_ids), 5)
        self.assertTrue(all(item.get("usable_for_recognition") is True for item in payload["models"]))
        self.assertTrue(all(item.get("status", {}).get("npu_mixed_fp16") == "ready" for item in payload["models"]))
        self.assertIn("defaults", payload)
        self.assertNotIn("candidates", payload)

    def test_dataset_payload_accepts_archive_and_local_directory_schemas(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "local-data").mkdir()
            (root / "downloads").mkdir()
            (root / "downloads" / "archive.tar.gz").write_bytes(b"archive")
            with patch.object(self.api_server, "ROOT", root):
                local = self.api_server._dataset_payload(
                    {
                        "id": "local-dataset",
                        "display_name": "Local",
                        "local_dir": "local-data",
                    }
                )
                archived = self.api_server._dataset_payload(
                    {
                        "id": "archived-dataset",
                        "extract_dir": "extract-data",
                        "archive": "downloads/archive.tar.gz",
                    }
                )
        self.assertTrue(local["extract_present"])
        self.assertFalse(local["archive_present"])
        self.assertEqual(local["status"], "ready")
        self.assertTrue(archived["archive_present"])
        self.assertFalse(archived["extract_present"])
        self.assertEqual(archived["status"], "downloaded")

    def test_unknown_palm_detector_is_rejected_before_camera_open(self):
        response = self.client.post(
            "/api/cameras/%2Fdev%2Fvideo0/detections",
            json={"resolution": "640x480", "detector_id": "not-a-detector"},
        )
        self.assertEqual(response.status_code, 422)

    def test_edcc_npu_is_rejected_before_adapter_creation(self):
        response = self.client.post(
            "/api/enrollment-sessions",
            json={
                "model_id": "edcc",
                "backend": "npu",
                "precision": "origin",
                "palm_side": "left",
            },
        )
        self.assertEqual(response.status_code, 422)
        self.assertIn("未知模型", response.json()["detail"])

    def test_cpu_backend_is_rejected_for_enrollment(self):
        response = self.client.post(
            "/api/enrollment-sessions",
            json={
                "model_id": "ccnet",
                "backend": "cpu",
                "precision": "origin",
                "palm_side": "left",
            },
        )
        self.assertEqual(response.status_code, 422)
        self.assertIn("backend=npu", response.json()["detail"])

    def test_origin_precision_is_rejected_but_task_adapted_candidate_is_selectable(self):
        origin = self.client.post(
            "/api/enrollment-sessions",
            json={
                "model_id": "ccnet",
                "backend": "npu",
                "precision": "origin",
                "palm_side": "left",
            },
        )
        self.assertEqual(origin.status_code, 422)
        self.assertIn("mixed_fp16", origin.json()["detail"])

        candidate = self.client.post(
            "/api/enrollment-sessions",
            json={
                "model_id": "compnet_tongji_600",
                "backend": "npu",
                "precision": "mixed_fp16",
                "palm_side": "left",
                "mode": "self_service",
            },
        )
        self.assertEqual(candidate.status_code, 200)
        self.client.delete(
            f"/api/enrollment-sessions/{candidate.json()['id']}"
        )

    def test_enrollment_accepts_manual_left_and_right_hand(self):
        for side in ("left", "right"):
            with self.subTest(side=side):
                response = self.client.post(
                    "/api/enrollment-sessions",
                    json={
                        "model_id": "ccnet",
                        "backend": "npu",
                        "precision": "mixed_fp16",
                        "palm_side": side,
                    },
                )
                self.assertEqual(response.status_code, 200)
                payload = response.json()
                self.assertTrue(payload["person_id"].startswith("P-"))
                self.assertEqual(payload["palm_side"], side)
                self.client.delete(f"/api/enrollment-sessions/{payload['id']}")

    def test_auto_capture_start_does_not_raise_unbound_global(self):
        created = self.client.post(
            "/api/enrollment-sessions",
            json={
                "model_id": "ccnet",
                "backend": "npu",
                "precision": "mixed_fp16",
                "palm_side": "left",
                "mode": "self_service",
            },
        )
        self.assertEqual(created.status_code, 200)
        session_id = created.json()["id"]

        class FakeWorker:
            name = "palmprint-auto-enroll-test"

            def start(self):
                return None

            def is_alive(self):
                return False

            def join(self, timeout=None):
                return None

        fake_worker = FakeWorker()
        try:
            with patch.object(self.api_server, "_camera_contract"), patch.object(
                self.api_server.threading,
                "Thread",
                return_value=fake_worker,
            ):
                started = self.client.post(
                    f"/api/enrollment-sessions/{session_id}/auto-capture",
                    json={"device": "/dev/video2", "resolution": "640x480"},
                )
            self.assertEqual(started.status_code, 200)
            self.assertEqual(started.json()["palm_side"], "left")
        finally:
            self.client.delete(f"/api/enrollment-sessions/{session_id}")
            with self.api_server._EVALUATION_LOCK:
                self.api_server._BACKGROUND_WORKERS.discard(fake_worker)
            with self.api_server._AUTO_ENROLL_LOCK:
                self.assertIsNone(self.api_server._AUTO_ENROLL_SESSION_ID)

    def test_reenrollment_can_add_other_hand_for_same_person(self):
        previous = {
            "palm_id": "P-000001:left",
            "user_id": "P-000001:left",
            "person_id": "P-000001",
            "display_name": "Alice",
            "user_name": "Alice",
            "palm_side": "left",
            "samples": 5,
        }
        with patch.object(
            self.api_server.WORKBENCH.store,
            "users",
            return_value=[previous],
        ):
            response = self.client.post(
                "/api/enrollment-sessions",
                json={
                    "model_id": "ccnet",
                    "backend": "npu",
                    "precision": "mixed_fp16",
                    "palm_side": "right",
                    "reenroll_palm_id": "P-000001:left",
                    "display_name": "Alice",
                },
            )
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["person_id"], "P-000001")
        self.assertEqual(payload["palm_side"], "right")
        self.client.delete(f"/api/enrollment-sessions/{payload['id']}")

    def test_assisted_enrollment_exposes_review_and_commit_actions(self):
        """Administrator sessions must not silently take the self-service path."""

        import numpy as np

        response = self.client.post(
            "/api/enrollment-sessions",
            json={
                "model_id": "ccnet",
                "backend": "npu",
                "precision": "mixed_fp16",
                "mode": "assisted",
            },
        )
        self.assertEqual(response.status_code, 200)
        session_id = response.json()["id"]
        state = self.api_server._SESSIONS[session_id]

        def populate_review_samples() -> None:
            state.samples = [
                self.api_server.EnrollmentSample(
                    sample_id=f"sample-{index}",
                    roi=np.zeros((8, 8, 3), dtype=np.uint8),
                    capture_id=f"capture-{index}",
                    preview_url=None,
                    roi_url=None,
                    quality={},
                    geometry={},
                )
                for index in range(5)
            ]
            state.capture_ids = [sample.capture_id for sample in state.samples]
            state.phase = "reviewing"

        try:
            populate_review_samples()
            status = self.client.get(f"/api/enrollment-sessions/{session_id}")
            self.assertEqual(status.status_code, 200)
            self.assertEqual(status.json()["mode"], "assisted")
            self.assertTrue(status.json()["review_actions_enabled"])

            with patch.object(self.api_server.WORKBENCH.captures, "cleanup", return_value=True):
                discarded = self.client.delete(
                    f"/api/enrollment-sessions/{session_id}/samples/sample-0"
                )
            self.assertEqual(discarded.status_code, 200)
            self.assertEqual(discarded.json()["phase"], "ready")
            self.assertEqual(discarded.json()["sample_count"], 4)
            self.assertFalse(discarded.json()["review_actions_enabled"])

            populate_review_samples()
            replacement = {
                "palm_id": "API-REVIEW-001:palm",
                "replaced_samples": 0,
            }
            with patch.object(self.api_server, "_complete_enrollment", return_value=replacement):
                committed = self.client.post(
                    f"/api/enrollment-sessions/{session_id}/commit", json={}
                )
            self.assertEqual(committed.status_code, 200)
            self.assertEqual(committed.json()["phase"], "completed")
            self.assertEqual(committed.json()["palm_id"], "API-REVIEW-001:palm")
            completed_status = self.client.get(
                f"/api/enrollment-sessions/{session_id}"
            )
            self.assertEqual(completed_status.status_code, 200)
            self.assertEqual(
                completed_status.json()["palm_id"], "API-REVIEW-001:palm"
            )
        finally:
            with self.api_server._SESSION_LOCK:
                self.api_server._SESSIONS.pop(session_id, None)

    def test_cpu_backend_is_rejected_for_evaluation(self):
        response = self.client.post(
            "/api/evaluations",
            json={"model_id": "ccnet", "backend": "cpu", "precision": "origin"},
        )
        self.assertEqual(response.status_code, 422)
        self.assertIn("backend=npu", response.json()["detail"])

    def test_cancel_does_not_race_assisted_commit(self):
        session_id = self.client.post(
            "/api/enrollment-sessions",
            json={
                "model_id": "ccnet", "backend": "npu", "precision": "mixed_fp16",
                "palm_side": "left", "mode": "assisted",
            },
        ).json()["id"]
        session = self.api_server._SESSIONS[session_id]
        session.phase = "saving"
        try:
            response = self.client.delete(f"/api/enrollment-sessions/{session_id}")
            self.assertEqual(response.status_code, 409)
            self.assertIn("正在保存", response.json()["detail"])
            self.assertIn(session_id, self.api_server._SESSIONS)
        finally:
            with self.api_server._SESSION_LOCK:
                self.api_server._SESSIONS.pop(session_id, None)

    def test_assisted_upload_cleans_capture_when_cancelled_during_processing(self):
        import numpy as np

        created = self.client.post(
            "/api/enrollment-sessions",
            json={
                "model_id": "ccnet", "backend": "npu", "precision": "mixed_fp16",
                "palm_side": "left", "mode": "assisted",
            },
        )
        self.assertEqual(created.status_code, 200)
        session_id = created.json()["id"]
        session = self.api_server._SESSIONS[session_id]
        image = np.zeros((8, 8, 3), dtype=np.uint8)
        result = SimpleNamespace(
            roi=image,
            preview=image,
            quality={},
            geometry={},
        )
        processed = {
            "result": result,
            "capture_id": "cancelled-during-processing",
            "preview_url": None,
            "roi_url": None,
            "quality": {},
            "geometry": {},
            "actual_resolution": "8x8",
        }

        async def uploaded_form(_request):
            return {"image": object()}

        async def uploaded_image(_form):
            return image

        def cancel_after_processing(*_args, **_kwargs):
            with self.api_server._SESSION_LOCK:
                session.phase = "cancelled"
                self.api_server._SESSIONS.pop(session_id, None)
            return processed

        try:
            with patch.object(
                self.api_server, "_multipart_form", new=uploaded_form
            ), patch.object(
                self.api_server, "_image_from_form", new=uploaded_image
            ), patch.object(
                self.api_server,
                "_prepare_enrollment_sample",
                side_effect=cancel_after_processing,
            ), patch.object(
                self.api_server.WORKBENCH.captures, "cleanup", return_value=True
            ) as cleanup:
                response = self.client.post(
                    f"/api/enrollment-sessions/{session_id}/samples"
                )
            self.assertEqual(response.status_code, 409)
            self.assertIn("注册会话已结束", response.json()["detail"])
            self.assertEqual(session.samples, [])
            cleanup.assert_called_once_with("cancelled-during-processing")
        finally:
            with self.api_server._SESSION_LOCK:
                self.api_server._SESSIONS.pop(session_id, None)

    def test_assisted_upload_cleans_capture_when_capacity_fills_during_processing(self):
        import numpy as np

        created = self.client.post(
            "/api/enrollment-sessions",
            json={
                "model_id": "ccnet", "backend": "npu", "precision": "mixed_fp16",
                "palm_side": "left", "mode": "assisted",
            },
        )
        self.assertEqual(created.status_code, 200)
        session_id = created.json()["id"]
        session = self.api_server._SESSIONS[session_id]
        image = np.zeros((8, 8, 3), dtype=np.uint8)
        result = SimpleNamespace(
            roi=image,
            preview=image,
            quality={},
            geometry={},
        )
        processed = {
            "result": result,
            "capture_id": "full-during-processing",
            "preview_url": None,
            "roi_url": None,
            "quality": {},
            "geometry": {},
            "actual_resolution": "8x8",
        }
        session.samples = [
            self.api_server.EnrollmentSample(
                sample_id=f"existing-{index}",
                roi=image,
                capture_id=f"existing-capture-{index}",
                preview_url=None,
                roi_url=None,
                quality={},
                geometry={},
            )
            for index in range(self.api_server.MAX_ENROLL_SAMPLES - 1)
        ]

        async def uploaded_form(_request):
            return {"image": object()}

        async def uploaded_image(_form):
            return image

        def fill_capacity_after_processing(*_args, **_kwargs):
            with self.api_server._SESSION_LOCK:
                session.samples.append(
                    self.api_server.EnrollmentSample(
                        sample_id="concurrent-sample",
                        roi=image,
                        capture_id="concurrent-capture",
                        preview_url=None,
                        roi_url=None,
                        quality={},
                        geometry={},
                    )
                )
            return processed

        try:
            with patch.object(
                self.api_server, "_multipart_form", new=uploaded_form
            ), patch.object(
                self.api_server, "_image_from_form", new=uploaded_image
            ), patch.object(
                self.api_server,
                "_prepare_enrollment_sample",
                side_effect=fill_capacity_after_processing,
            ), patch.object(
                self.api_server.WORKBENCH.captures, "cleanup", return_value=True
            ) as cleanup:
                response = self.client.post(
                    f"/api/enrollment-sessions/{session_id}/samples"
                )
            self.assertEqual(response.status_code, 409)
            self.assertIn("最多", response.json()["detail"])
            self.assertEqual(
                len(session.samples), self.api_server.MAX_ENROLL_SAMPLES
            )
            cleanup.assert_called_once_with("full-during-processing")
        finally:
            with self.api_server._SESSION_LOCK:
                self.api_server._SESSIONS.pop(session_id, None)

    def test_completed_enrollment_session_is_not_expired_or_cleaned(self):
        session = self.api_server.EnrollmentState(
            "completed-expiry-retention",
            self.api_server.EnrollmentOptions(mode="assisted"),
            capture_ids=["keep-completed-capture"],
            phase="completed",
            created_at=self.api_server.time.time() - 31 * 60,
        )
        with self.api_server._SESSION_LOCK:
            self.api_server._SESSIONS[session.session_id] = session
        try:
            with patch.object(
                self.api_server,
                "_cleanup_enrollment_captures",
                return_value=True,
            ) as cleanup:
                response = self.client.get(
                    f"/api/enrollment-sessions/{session.session_id}"
                )
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json()["phase"], "completed")
            self.assertIn(session.session_id, self.api_server._SESSIONS)
            self.assertEqual(session.capture_ids, ["keep-completed-capture"])
            cleanup.assert_not_called()
        finally:
            with self.api_server._SESSION_LOCK:
                self.api_server._SESSIONS.pop(session.session_id, None)

    def test_evaluation_can_be_cancelled_before_worker_starts(self):
        with patch.object(
            self.api_server, "_validate_options"
        ), patch.object(self.api_server, "_start_background_worker"):
            response = self.client.post(
                "/api/evaluations",
                json={"model_id": "ccnet", "backend": "npu", "precision": "mixed_fp16"},
            )
        self.assertEqual(response.status_code, 200)
        evaluation_id = response.json()["evaluation_id"]
        self.assertFalse(response.json()["timeout_is_hard_limit"])
        self.assertEqual(
            response.json()["timeout_enforcement"], "phase_boundaries"
        )
        try:
            cancelled = self.client.post(f"/api/evaluations/{evaluation_id}/cancel")
            self.assertEqual(cancelled.status_code, 200)
            self.assertEqual(cancelled.json()["status"], "cancelled")
        finally:
            with self.api_server._EVALUATION_LOCK:
                self.api_server._EVALUATIONS.pop(evaluation_id, None)

    def test_background_worker_start_failure_rolls_back_queue(self):
        from fastapi import HTTPException

        state = self.api_server.EvaluationState(
            "thread-start-failure",
            self.api_server.EvaluationOptions(),
        )
        with self.api_server._EVALUATION_LOCK:
            self.api_server._EVALUATIONS[state.evaluation_id] = state
        with patch.object(
            self.api_server.threading.Thread,
            "start",
            side_effect=RuntimeError("thread start failed"),
        ):
            with self.assertRaises(HTTPException) as caught:
                self.api_server._start_background_worker(
                    lambda _state: None,
                    state,
                    "palmprint-eval-test",
                )
        self.assertEqual(caught.exception.status_code, 503)
        self.assertEqual(
            caught.exception.detail["code"],
            "background_worker_start_failed",
        )
        with self.api_server._EVALUATION_LOCK:
            self.assertNotIn(state.evaluation_id, self.api_server._EVALUATIONS)
            self.assertEqual(self.api_server._BACKGROUND_WORKERS, set())
        self.assertTrue(
            self.api_server._LAST_WORKER_START_FAILURE["worker"].startswith(
                "palmprint-eval-"
            )
        )

    def test_evaluation_timeout_range_is_validated(self):
        from pydantic import ValidationError

        options = self.api_server.EvaluationOptions(timeout_seconds=120)
        self.assertEqual(options.timeout_seconds, 120)
        with self.assertRaises(ValidationError):
            self.api_server.EvaluationOptions(timeout_seconds=9)
        with self.assertRaises(ValidationError):
            self.api_server.EvaluationOptions(timeout_seconds=3601)

    def test_evaluation_timeout_is_checked_at_phase_boundaries(self):
        from palmprint_workbench.services import evaluation as evaluation_service

        state = self.api_server.EvaluationState(
            "phase-timeout",
            self.api_server.EvaluationOptions(timeout_seconds=10),
        )
        with patch.object(self.api_server, "_validate_options"), patch.object(
            evaluation_service,
            "evaluate_dataset",
            return_value={"metrics": {}},
        ), patch.object(
            self.api_server.time,
            "monotonic",
            side_effect=[100.0, 101.0, 112.0],
        ):
            self.api_server._run_evaluation(state)
        self.assertEqual(state.status, "timed_out")
        self.assertIn("不是硬性时限", state.error)
        self.assertIn("阶段边界", state.error)

    def test_cpu_backend_is_rejected_for_template_reads_and_deletes(self):
        read_response = self.client.get(
            "/api/templates",
            params={"model_id": "ccnet", "backend": "cpu", "precision": "origin"},
        )
        self.assertEqual(read_response.status_code, 422)
        self.assertIn("backend=npu", read_response.json()["detail"])

        delete_response = self.client.delete(
            "/api/templates/template-id",
            params={"model_id": "ccnet", "backend": "cpu", "precision": "origin"},
        )
        self.assertEqual(delete_response.status_code, 422)
        self.assertIn("backend=npu", delete_response.json()["detail"])

    def test_cpu_backend_is_rejected_before_upload_decode(self):
        # An unsupported backend must not be able to reach image/model code;
        # this request intentionally omits the image field.
        response = self.client.post(
            "/api/recognitions",
            files={
                "placeholder": (
                    "placeholder.bin",
                    b"",
                    "application/octet-stream",
                )
            },
            data={"model_id": "ccnet", "backend": "cpu", "precision": "origin"},
        )
        self.assertEqual(response.status_code, 422)
        self.assertIn("backend=npu", response.json()["detail"])

    def test_cpu_backend_is_rejected_before_camera_open(self):
        # Camera recognition validates the model contract before touching a
        # V4L2 node, so this is safe on hosts without a camera.
        response = self.client.post(
            "/api/cameras/%2Fdev%2Fvideo0/recognitions",
            json={"model_id": "ccnet", "backend": "cpu", "precision": "origin"},
        )
        self.assertEqual(response.status_code, 422)
        self.assertIn("backend=npu", response.json()["detail"])

    def test_camera_recognition_forces_automatic_roi(self):
        """A stale client cannot submit a full V4L2 frame as a ready ROI."""

        import numpy as np

        frame = SimpleNamespace(rgb=np.zeros((720, 1280, 3), dtype=np.uint8))
        observed: dict[str, bool] = {}

        def recognize(_image, options, **_kwargs):
            observed["assume_roi"] = options.assume_roi
            return {"outcome": "no_templates", "matches": []}

        with patch.object(self.api_server, "_camera_contract", return_value=SimpleNamespace()), patch.object(
            self.api_server, "_validate_options"
        ), patch.object(
            self.api_server.WORKBENCH, "capture_camera_frame", return_value=frame
        ), patch.object(
            self.api_server, "_recognition_payload", side_effect=recognize
        ):
            response = self.client.post(
                "/api/cameras/%2Fdev%2Fvideo0/recognitions?session=test-session",
                json={
                    "model_id": "ccnet",
                    "backend": "npu",
                    "precision": "mixed_fp16",
                    "assume_roi": True,
                    "resolution": "1280x720",
                },
            )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(observed["assume_roi"])

    def test_live_camera_analysis_uses_one_captured_frame_and_returns_frame_id(self):
        import numpy as np

        frame = SimpleNamespace(
            rgb=np.zeros((48, 64, 3), dtype=np.uint8),
            timestamp_ns=123456789,
            frame_format="MJPG",
        )
        observed: dict[str, object] = {}

        def recognize(image, options, **kwargs):
            observed["image"] = image
            observed["assume_roi"] = options.assume_roi
            observed["archive"] = kwargs.get("archive")
            return {"status": "未检测到手掌", "hands": [], "timing": {"total ms": 1.0}}

        contract = SimpleNamespace(
            physical_id="usb-camera-1",
            modality="palmprint",
            spectrum="visible",
        )
        with patch.object(
            self.api_server, "_camera_session_contract", return_value=contract
        ), patch.object(
            self.api_server, "_validate_options"
        ), patch.object(
            self.api_server.WORKBENCH,
            "next_live_analysis_frame",
            return_value=(
                frame,
                {
                    "queued_frames": 0,
                    "captured_frames": 1,
                    "delivered_frames": 1,
                    "queue_capacity": 24,
                },
            ),
        ) as next_frame, patch.object(
            self.api_server,
            "_recognition_payload",
            side_effect=recognize,
        ), patch.object(
            self.api_server,
            "_preview_jpeg",
            return_value=(b"jpeg", (64, 48)),
        ):
            response = self.client.post(
                "/api/cameras/%2Fdev%2Fvideo0/live-analysis?session=test-session",
                json={
                    "model_id": "ccnet",
                    "backend": "npu",
                    "precision": "mixed_fp16",
                    "assume_roi": True,
                    "resolution": "64x48",
                },
            )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertTrue(payload["frame_id"].startswith("live-123456789-"))
        self.assertEqual(payload["frame_timestamp_ns"], 123456789)
        self.assertEqual(payload["capture_resolution"], "64x48")
        self.assertEqual(payload["preview_resolution"], "64x48")
        self.assertEqual(
            payload["requested_capture_fps"],
            self.api_server.LIVE_ANALYSIS_CAPTURE_FPS,
        )
        self.assertIsNone(payload["capture_fps"])
        self.assertTrue(payload["preview_url"].startswith("data:image/jpeg;base64,"))
        self.assertFalse(observed["assume_roi"])
        self.assertFalse(observed["archive"])
        self.assertIs(observed["image"], frame.rgb)
        self.assertEqual(
            payload["stream"],
            {
                "queued_frames": 0,
                "captured_frames": 1,
                "delivered_frames": 1,
                "queue_capacity": 24,
            },
        )
        next_frame.assert_called_once_with(
            "/dev/video0",
            64,
            48,
            session="test-session",
            fps=self.api_server.LIVE_ANALYSIS_CAPTURE_FPS,
            camera_contract=ANY,
        )

    def test_manual_classifier_sample_is_labelled_and_saved_under_reports(self):
        import numpy as np

        frame = SimpleNamespace(
            rgb=np.zeros((48, 64, 3), dtype=np.uint8),
            frame_format="MJPG",
        )
        with tempfile.TemporaryDirectory() as temporary, patch.object(
            self.api_server,
            "REPORT_DIR",
            Path(temporary),
        ), patch.object(
            self.api_server,
            "_camera_contract",
            return_value=SimpleNamespace(),
        ), patch.object(
            self.api_server.WORKBENCH,
            "capture_camera_frame",
            return_value=frame,
        ):
            response = self.client.post(
                "/api/cameras/%2Fdev%2Fvideo0/manual-samples"
                "?session=manual-sample-session",
                json={"resolution": "64x48", "label": "back"},
            )
            self.assertEqual(response.status_code, 200)
            payload = response.json()
            image_path = Path(payload["path"])
            self.assertEqual(payload["label"], "back")
            self.assertEqual(payload["meaning"], "手背")
            self.assertTrue(image_path.is_file())
            self.assertIn("manual-palm-samples", image_path.parts)
            self.assertEqual(
                payload["sha256"],
                hashlib.sha256(image_path.read_bytes()).hexdigest(),
            )
            self.assertTrue(Path(payload["metadata_path"]).is_file())

    def test_manual_classifier_sample_rejects_unknown_label(self):
        response = self.client.post(
            "/api/cameras/%2Fdev%2Fvideo0/manual-samples"
            "?session=manual-sample-session",
            json={"resolution": "64x48", "label": "side"},
        )
        self.assertEqual(response.status_code, 422)

    def test_camera_frame_and_recognition_reuse_requested_session_token(self):
        import numpy as np

        frame = SimpleNamespace(
            rgb=np.zeros((480, 640, 3), dtype=np.uint8),
            jpeg=b"jpeg",
            timestamp_ns=123,
            frame_format="MJPG",
            physical_id="usb-camera-1",
        )
        contract = SimpleNamespace(
            physical_id="usb-camera-1",
            modality="palmprint",
            spectrum="visible",
        )
        captured_sessions: list[str | None] = []

        def capture(_device, _width, _height, *, encode_jpeg, session=None):
            captured_sessions.append(session)
            self.assertEqual(encode_jpeg, False)
            return frame

        with patch.object(
            self.api_server, "_camera_contract", return_value=contract
        ), patch.object(
            self.api_server, "_validate_options"
        ), patch.object(
            self.api_server.WORKBENCH,
            "open_camera_session",
        ) as open_session, patch.object(
            self.api_server.WORKBENCH,
            "capture_camera_frame",
            side_effect=capture,
        ), patch.object(
            self.api_server,
            "_recognition_payload",
            return_value={"status": "ok"},
        ):
            opened = self.client.post(
                "/api/cameras/%2Fdev%2Fvideo0/open"
                "?resolution=640x480&session=persistent-token"
            )
            frame_response = self.client.get(
                "/api/cameras/%2Fdev%2Fvideo0/frame"
                "?resolution=640x480&session=persistent-token&preview=true"
            )
            recognition = self.client.post(
                "/api/cameras/%2Fdev%2Fvideo0/recognitions"
                "?session=persistent-token",
                json={
                    "model_id": "ccnet",
                    "backend": "npu",
                    "precision": "mixed_fp16",
                    "resolution": "640x480",
                },
            )
        self.assertEqual(opened.status_code, 200)
        self.assertEqual(frame_response.status_code, 200)
        self.assertEqual(recognition.status_code, 200)
        open_session.assert_called_once_with(
            "/dev/video0", 640, 480, "persistent-token"
        )
        self.assertEqual(captured_sessions, ["persistent-token", "persistent-token"])

    def test_assisted_camera_sample_rejects_undiscovered_device(self):
        with patch.object(self.api_server, "_validate_options"):
            created = self.client.post(
                "/api/enrollment-sessions",
                json={
                    "model_id": "ccnet",
                    "backend": "npu",
                    "precision": "mixed_fp16",
                    "mode": "assisted",
                },
            )
        self.assertEqual(created.status_code, 200)
        session_id = created.json()["id"]
        try:
            with patch.object(
                self.api_server,
                "list_v4l2_devices",
                return_value=[],
            ), patch.object(
                self.api_server.WORKBENCH,
                "capture_camera_frame",
            ) as capture:
                response = self.client.post(
                    f"/api/enrollment-sessions/{session_id}/samples"
                    "?session=assisted-camera-token",
                    files={"source": (None, "camera")},
                    data={
                        "camera_device": "/dev/video-not-discovered",
                        "resolution": "640x480",
                    },
                )
            self.assertEqual(response.status_code, 422)
            self.assertIn("V4L2发现清单", response.json()["detail"])
            capture.assert_not_called()
        finally:
            with self.api_server._SESSION_LOCK:
                self.api_server._SESSIONS.pop(session_id, None)

    def test_assisted_camera_sample_passes_session_and_provenance(self):
        import numpy as np

        with patch.object(self.api_server, "_validate_options"):
            created = self.client.post(
                "/api/enrollment-sessions",
                json={
                    "model_id": "ccnet",
                    "backend": "npu",
                    "precision": "mixed_fp16",
                    "mode": "assisted",
                },
            )
        self.assertEqual(created.status_code, 200)
        session_id = created.json()["id"]
        frame = SimpleNamespace(rgb=np.zeros((480, 640, 3), dtype=np.uint8))
        contract = SimpleNamespace(
            physical_id="usb-camera-1",
            modality="palmprint",
            spectrum="visible",
        )
        roi_result = SimpleNamespace(
            ok=True,
            reason=None,
            preview=frame.rgb,
            roi=np.zeros((128, 128), dtype=np.uint8),
            quality={"score": 1.0},
            geometry={"center_x": 0.5},
        )
        try:
            with patch.object(
                self.api_server, "_camera_contract", return_value=contract
            ) as contract_lookup, patch.object(
                self.api_server.WORKBENCH,
                "capture_camera_frame",
                return_value=frame,
            ) as capture, patch.object(
                self.api_server.service_layer,
                "_extract",
                return_value=(roi_result, None),
            ), patch.object(
                self.api_server,
                "_safe_capture_save",
                return_value="capture-assisted",
            ) as save:
                response = self.client.post(
                    f"/api/enrollment-sessions/{session_id}/samples"
                    "?session=assisted-camera-token",
                    files={"source": (None, "camera")},
                    data={
                        "camera_device": "/dev/video0",
                        "resolution": "640x480",
                    },
                )
            self.assertEqual(response.status_code, 200)
            contract_lookup.assert_called_once_with("/dev/video0")
            self.assertEqual(
                capture.call_args.kwargs["session"],
                "assisted-camera-token",
            )
            metadata = save.call_args.kwargs["metadata"]
            self.assertEqual(metadata["device"], "/dev/video0")
            self.assertEqual(metadata["camera_physical_id"], "usb-camera-1")
            self.assertEqual(metadata["requested_resolution"], "640x480")
            self.assertEqual(metadata["actual_resolution"], "640x480")
            self.assertEqual(
                metadata["capture_session"], "assisted-camera-token"
            )
        finally:
            with self.api_server._SESSION_LOCK:
                self.api_server._SESSIONS.pop(session_id, None)

    def test_fixed_roi_guide_routes_are_retired(self):
        path = "/api/cameras/%2Fdev%2Fvideo0/roi-guide"
        self.assertEqual(self.client.get(path).status_code, 410)
        self.assertEqual(
            self.client.put(path, json={"center_x": 0.5, "center_y": 0.5, "side_ratio": 0.9}).status_code,
            410,
        )

    def test_enrollment_session_forces_automatic_roi(self):
        response = self.client.post(
            "/api/enrollment-sessions",
            json={
                "model_id": "ccnet",
                "backend": "npu",
                "precision": "mixed_fp16",
                "palm_side": "left",
                "assume_roi": True,
            },
        )
        self.assertEqual(response.status_code, 200)
        session_id = response.json()["id"]
        try:
            self.assertFalse(self.api_server._SESSIONS[session_id].options.assume_roi)
        finally:
            self.client.delete(f"/api/enrollment-sessions/{session_id}")

    def test_npu_template_namespace_is_canonical(self):
        from palmprint_workbench.services.workbench import _template_namespace

        self.assertEqual(
            _template_namespace("ccnet", "npu", "mixed_fp16"),
            "ccnet__npu__mixed_fp16",
        )
        with self.assertRaises(ValueError):
            _template_namespace("ccnet", "npu", "origin")

    def test_frontend_fallback_is_safe(self):
        response = self.client.get("/api/route-that-does-not-exist")
        self.assertEqual(response.status_code, 404)

    def test_candidate_inventory_is_separate_from_task_adapted_models(self):
        with patch.object(
            self.api_server, "_candidate_inventory", return_value=[]
        ), patch.object(
            self.api_server.WORKBENCH.registry,
            "runtime_candidate_ids",
            return_value=[],
        ), patch.object(
            self.api_server.WORKBENCH.registry,
            "candidates",
            return_value=[],
        ):
            response = self.client.get("/api/candidates")
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["items"], [])
        self.assertEqual(payload["candidate_count"], 0)
        self.assertEqual(payload["archived_count"], 0)
        self.assertEqual(payload["archived_candidate_ids"], [])
        self.assertEqual(payload["archived"]["items"], [])

    def test_candidate_audit_separates_active_task_adapters_from_archive(self):
        response = self.client.get("/api/candidates")
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["candidate_count"], 31)
        self.assertEqual(len(payload["items"]), 31)
        self.assertEqual(
            set(payload["active_candidate_ids"]),
            {
                "compnet_tongji_600",
                "compnet_iitd_460",
                "compnet_rest_358",
                "compnet_xjtu_flash_200",
                "compnet_xjtu_natural_200",
            },
        )
        self.assertEqual(payload["archived_count"], 26)
        self.assertEqual(len(payload["archived"]["items"]), 26)
        self.assertEqual(
            set(payload["archived_candidate_ids"]),
            {
                item["id"]
                for item in payload["archived"]["items"]
            },
        )
        compnet = next(
            item for item in payload["items"] if item["id"] == "compnet_tongji_600"
        )
        self.assertTrue(compnet["runtime_selected"])
        self.assertFalse(compnet["archived"])
        self.assertEqual(
            compnet["task_type"],
            "embedding",
        )
        self.assertEqual(compnet["audit_metadata"]["id"], "compnet_tongji_600")
        self.assertIn("input_contract", compnet["audit_metadata"])

    def test_palm_gate_receives_raw_rgb_box_before_embedding_roi(self):
        import numpy as np

        image = np.full((80, 120, 3), [11, 99, 211], dtype=np.uint8)
        raw_crop = image[10:70, 20:100].copy()
        detector_box = SimpleNamespace(xyxy=(20.0, 10.0, 100.0, 70.0), score=0.9)
        options = self.api_server.RecognitionOptions(
            model_id="ccnet",
            detector_id="picodet-letterbox-picodet-m-416",
            palm_gate_id="palm_reject_efficientnet_b0",
            backend="npu",
            precision="mixed_fp16",
            threshold=0.60,
        )
        geometry = {"bbox_xyxy": [20, 10, 100, 70], "roi_mode": "detected_bbox"}
        with patch.object(
            self.api_server,
            "_validate_options",
        ), patch.object(
            self.api_server.service_layer,
            "detect_palms",
            return_value=[detector_box],
        ), patch.object(
            self.api_server,
            "candidate_spec",
            return_value={"threshold": 0.1},
        ), patch.object(
            self.api_server,
            "run_candidate",
            return_value={"palm_probability": 0.01, "reject_probability": 0.99},
        ) as run_gate, patch.object(
            self.api_server.WORKBENCH.preprocessor,
            "extract_hand_box_rgb",
            return_value=(raw_crop, geometry, ""),
        ), patch.object(
            self.api_server.WORKBENCH.preprocessor,
            "extract_box",
        ) as embedding_roi:
            payload = self.api_server._recognition_payload(
                image,
                options,
                archive=False,
                source="upload",
            )

        hand = payload["hands"][0]
        self.assertEqual(hand["outcome"], "not_palm")
        self.assertEqual(run_gate.call_args.args[1].shape, (60, 80, 3))
        self.assertTrue(np.array_equal(run_gate.call_args.args[1][0, 0], [11, 99, 211]))
        self.assertEqual(hand["palm_gate"]["input_contract"]["source"], "detected_rgb_bbox")
        self.assertEqual(hand["palm_gate"]["input_contract"]["source_shape"], [60, 80, 3])
        embedding_roi.assert_not_called()

    def test_palm_reject_gate_rejects_dorsal_hand_probability(self):
        info, passed = self.api_server._palm_gate_decision(
            {
                "palm_probability": 0.095,
                "reject_probability": 0.905,
            },
            threshold=0.20,
        )
        self.assertFalse(passed)
        self.assertEqual(info["model_id"], "palm_reject_efficientnet_b0")
        self.assertAlmostEqual(info["reject_probability"], 0.905)
        accepted, accepted_flag = self.api_server._palm_gate_decision(
            {
                "palm_probability": 0.7035,
                "reject_probability": 0.2965,
            },
            threshold=0.20,
            model_id="palm_reject_lcnet_100",
        )
        self.assertTrue(accepted_flag)
        self.assertEqual(accepted["model_id"], "palm_reject_lcnet_100")
        self.assertEqual(accepted["threshold"], 0.20)
        options = self.api_server.RecognitionOptions()
        self.assertEqual(options.palm_gate_id, "palm_reject_efficientnet_b0")

    def test_raw_rgb_default_gate_uses_model_threshold_not_old_safety_floor(self):
        info, passed = self.api_server._palm_gate_decision(
            {
                "palm_probability": 0.16052906215190887,
                "reject_probability": 0.8394709378480911,
            },
            threshold=0.1597617268562317,
        )
        self.assertTrue(passed)
        self.assertEqual(info["threshold"], 0.1597617268562317)
        self.assertEqual(info["model_id"], "palm_reject_efficientnet_b0")

    def test_palm_gate_threshold_is_explicit_and_has_no_hidden_floor(self):
        options = self.api_server.RecognitionOptions(palm_gate_threshold=0.02)
        self.assertEqual(options.palm_gate_threshold, 0.02)
        info, passed = self.api_server._palm_gate_decision(
            {"palm_probability": 0.03, "reject_probability": 0.97},
            threshold=options.palm_gate_threshold,
        )
        self.assertTrue(passed)
        self.assertEqual(info["threshold"], 0.02)
        self.assertFalse(
            hasattr(self.api_server, "PALM_REJECT_IDENTITY_THRESHOLD")
        )
        self.assertFalse(
            hasattr(self.api_server, "PALM_REJECT_SAFETY_THRESHOLD")
        )

    def test_identity_threshold_decision_uses_supplied_source(self):
        accepted = {
            "matches": [{"palm_id": "P-1:left"}],
            "score": 0.707,
            "accepted": True,
        }
        rejected = {
            "matches": [{"palm_id": "P-1:left"}],
            "score": 0.571,
            "accepted": False,
        }
        classifier_rejected = {
            "matches": [{"palm_id": "P-1:left"}],
            "score": 0.620,
            "accepted": True,
        }
        low_palm_gate = {
            "palm_probability": 0.20,
            "reject_probability": 0.80,
            "threshold": 0.20,
            "passed": False,
        }
        palm_gate = {
            "palm_probability": 0.455,
            "reject_probability": 0.545,
            "threshold": 0.20,
            "passed": True,
        }
        outcome, status, accepted_flag = self.api_server._recognition_decision(
            accepted,
            threshold=0.60,
            threshold_source="request",
            palm_gate=palm_gate,
        )
        rejected_outcome, _, rejected_flag = self.api_server._recognition_decision(
            rejected,
            threshold=0.60,
            threshold_source="request",
            palm_gate=palm_gate,
        )
        classifier_outcome, _, classifier_flag = (
            self.api_server._recognition_decision(
                classifier_rejected,
                threshold=0.60,
                threshold_source="request",
                palm_gate=low_palm_gate,
            )
        )
        self.assertEqual((outcome, accepted_flag), ("matched", True))
        self.assertIn("阈值来源：request", status)
        self.assertEqual(
            (rejected_outcome, rejected_flag),
            ("below_threshold", False),
        )
        self.assertEqual(
            (classifier_outcome, classifier_flag),
            ("below_threshold", False),
        )

    def test_threshold_resolution_reports_request_and_manifest_provenance(self):
        requested = self.api_server.RecognitionOptions(
            model_id="ccnet",
            backend="npu",
            precision="mixed_fp16",
            threshold=0.63,
        )
        self.assertEqual(
            self.api_server._resolved_threshold(requested),
            {
                "value": 0.63,
                "source": "request",
                "calibrated": False,
                "detail": "操作者在本次请求中指定的教学测试阈值。",
            },
        )

        zero = self.api_server.RecognitionOptions(
            model_id="ccnet",
            backend="npu",
            precision="mixed_fp16",
            threshold=0.0,
        )
        self.assertEqual(self.api_server._resolved_threshold(zero)["value"], 0.0)
        self.assertEqual(
            self.api_server._resolved_threshold(zero)["source"],
            "request",
        )

        manifest = {
            "value": 0.71,
            "source": "model_manifest",
            "calibrated": False,
            "detail": "manifest threshold",
        }
        options = self.api_server.RecognitionOptions(
            model_id="compnet_tongji_600",
            backend="npu",
            precision="mixed_fp16",
        )
        with patch.object(
            self.api_server.WORKBENCH.registry,
            "model_threshold_info",
            return_value=manifest,
        ):
            self.assertEqual(self.api_server._resolved_threshold(options), manifest)

    def test_detector_catalog_uses_artifact_availability_without_profile_gate(self):
        rows = [
            {
                "id": "available-detector",
                "available": True,
                "runnable": False,
                "catalog_status": "untested",
                "reason": None,
            },
            {
                "id": "missing-detector",
                "available": False,
                "runnable": True,
                "catalog_status": "untested",
                "reason": None,
            },
        ]
        with patch.object(
            self.api_server.service_layer,
            "detector_catalog",
            side_effect=lambda: [dict(item) for item in rows],
        ):
            payload = self.api_server._detector_catalog_payload()
        self.assertTrue(payload[0]["runnable"])
        self.assertIsNone(payload[0]["reason"])
        self.assertFalse(payload[1]["runnable"])
        self.assertEqual(payload[1]["reason"], "检测器OM不可用")

    def test_task_adapted_inventory_contains_compnet_without_admission_fields(self):
        response = self.client.get("/api/model-inventory")
        self.assertEqual(response.status_code, 200)
        rows = {item["id"]: item for item in response.json()["items"]}
        candidate = rows["compnet_tongji_600"]
        self.assertEqual(candidate["category"], "runtime")
        self.assertEqual(candidate["execution_scope"], "model")
        self.assertIn("candidate_runtime_models", candidate["manifest_membership"])
        self.assertIn("candidate_manifest", candidate["manifest_membership"])

    def test_runtime_specs_use_task_adapted_registry_without_profile_arguments(self):
        with patch.object(
            self.api_server.WORKBENCH.registry,
            "all",
            return_value=[],
        ) as registry_all:
            self.assertEqual(self.api_server._runtime_specs(), [])
        registry_all.assert_called_once_with()

    def test_model_inventory_unions_manifests_with_runtime_scopes(self):
        from palmprint_workbench.domain.registry import BoardEnvironment

        with patch.object(
            self.api_server.WORKBENCH.registry,
            "board_environment",
            return_value=BoardEnvironment(
                "Ascend 310B1",
                "20T",
                "api inventory unit test",
                True,
                cann_version="8.0.0",
            ),
        ):
            response = self.client.get("/api/model-inventory")
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        rows = payload["items"]
        by_id = {item["id"]: item for item in rows}
        self.assertEqual(payload["counts"]["total"], 39)
        self.assertEqual(len(rows), 39)
        self.assertEqual(
            payload["counts"]["manifest_membership"],
            {
                "runtime_models": 1,
                "candidate_runtime_models": 5,
                "detector_manifest": 8,
                "candidate_manifest": 31,
                "candidate_runtime_manifest": 6,
            },
        )
        self.assertEqual(
            payload["counts"]["categories"],
            {
                "runtime": 6,
                "candidate": 19,
                "candidate_runtime": 6,
                "detector": 8,
            },
        )
        self.assertTrue(payload["test_execution_enabled"])
        self.assertEqual(payload["test_endpoint"], "/api/test/candidate-runs")
        self.assertEqual(
            {
                candidate_id
                for candidate_id, item in by_id.items()
                if "candidate_runtime_manifest"
                in item["manifest_membership"]
            },
            {
                "lin_dxin_resnet18_pair",
                "ppnet",
                "kenan_cnn_palmar_veins",
                "palm_reject_efficientnet_b0",
                "palm_reject_lcnet_100",
                "palm_reject_nanodet_shufflenetv2_x1",
            },
        )
        self.assertEqual(
            by_id["ccnet"]["manifest_membership"],
            ["runtime_models", "candidate_manifest"],
        )
        required_fields = {
            "id",
            "display_name",
            "category",
            "task_type",
            "modality",
            "input_contract",
            "input_shape",
            "output_kind",
            "backend_variants",
            "precision_variants",
            "available_backends",
            "precision_options",
            "source",
            "revision",
            "license",
            "runtime_available",
            "validation_pending",
            "execution_scope",
            "intended_execution_scope",
            "available",
            "runnable",
            "reasons",
            "artifacts",
            "artifact_status",
            "input_kind",
            "manifest_membership",
            "test_execution_enabled",
        }
        self.assertTrue(all(required_fields <= set(item) for item in rows))

    def test_model_inventory_reports_detector_tier_mismatch_as_not_runnable(self):
        from palmprint_workbench.domain.registry import BoardEnvironment

        with patch.object(
            self.api_server.WORKBENCH.registry,
            "board_environment",
            return_value=BoardEnvironment(
                "Ascend 310B1", "20T", "api inventory unit test", True
            ),
        ):
            payload = self.client.get("/api/model-inventory").json()
        detectors = [
            item for item in payload["items"] if item["category"] == "detector"
        ]
        self.assertEqual(len(detectors), 8)
        self.assertTrue(detectors)
        for detector in detectors:
            self.assertFalse(detector["runnable"])
            self.assertTrue(
                any("20T" in reason and "8T" in reason for reason in detector["reasons"])
            )

    def test_inventory_keeps_missing_or_hash_failed_detector_visible_disabled(self):
        from palmprint_workbench.domain.registry import BoardEnvironment

        detectors = [
            {
                "id": "missing-detector",
                "display_name": "Missing Detector",
                "catalog_status": "untested",
                "geometry": "palm_letterbox",
                "family": "picodet",
                "input_shape": [1, 3, 320, 320],
                "available": False,
                "reason": "OM 文件缺失",
                "artifact_status": {
                    "path": "models/om/missing.om",
                    "bytes": 10,
                    "sha256": "a" * 64,
                    "exists": False,
                    "file_present": False,
                    "size_match": False,
                    "hash_match": False,
                    "kind": "om",
                    "tier": "20T",
                    "status": "missing",
                    "available": False,
                    "runnable": False,
                    "reason": "OM 文件缺失",
                },
            },
            {
                "id": "hash-failed-detector",
                "display_name": "Hash Failed Detector",
                "catalog_status": "untested",
                "geometry": "palm_letterbox",
                "family": "picodet",
                "input_shape": [1, 3, 320, 320],
                "available": False,
                "reason": "OM SHA-256 不匹配",
                "artifact_status": {
                    "path": "models/om/hash-failed.om",
                    "bytes": 10,
                    "sha256": "b" * 64,
                    "actual_bytes": 10,
                    "actual_sha256": "c" * 64,
                    "exists": True,
                    "file_present": True,
                    "size_match": True,
                    "hash_match": False,
                    "kind": "om",
                    "tier": "20T",
                    "status": "hash_mismatch",
                    "available": False,
                    "runnable": False,
                    "reason": "OM SHA-256 不匹配",
                },
            },
        ]
        with patch.object(self.api_server, "_runtime_specs", return_value=[]), patch.object(
            self.api_server, "_candidate_inventory", return_value=[]
        ), patch.object(
            self.api_server.WORKBENCH.registry,
            "candidates",
            return_value=[],
        ), patch.object(
            self.api_server.WORKBENCH.registry,
            "runtime_candidate_ids",
            return_value=[],
        ), patch.object(
            self.api_server,
            "candidate_specs",
            return_value=[],
        ), patch.object(
            self.api_server.service_layer,
            "detector_catalog",
            return_value=detectors,
        ), patch.object(
            self.api_server.WORKBENCH.registry,
            "board_environment",
            return_value=BoardEnvironment(
                "Ascend 310B1", "20T", "api inventory unit test", True
            ),
        ):
            payload = self.api_server._build_model_inventory()
        self.assertEqual(payload["counts"]["total"], 2)
        rows = {item["id"]: item for item in payload["items"]}
        for model_id in ("missing-detector", "hash-failed-detector"):
            self.assertFalse(rows[model_id]["available"])
            self.assertFalse(rows[model_id]["runnable"])
            self.assertEqual(
                rows[model_id]["manifest_membership"],
                ["detector_manifest"],
            )
            self.assertTrue(rows[model_id]["reasons"])

    def test_candidate_runtime_inventory_is_task_contractual(self):
        response = self.client.get("/api/candidate-runtimes")
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertTrue(payload["test_execution_enabled"])
        self.assertEqual(payload["test_endpoint"], "/api/test/candidate-runs")
        self.assertEqual(
            {item["id"] for item in payload["items"]},
            {
                "lin_dxin_resnet18_pair",
                "ppnet",
                "kenan_cnn_palmar_veins",
                "palm_reject_efficientnet_b0",
                "palm_reject_lcnet_100",
                "palm_reject_nanodet_shufflenetv2_x1",
            },
        )
        pair = next(item for item in payload["items"] if item["id"] == "lin_dxin_resnet18_pair")
        self.assertEqual(len(pair["input_shape"]), 2)
        self.assertEqual(pair["output_kind"], "embedding_pair")

    def test_candidate_run_alias_and_test_endpoint_use_one_pipeline(self):
        async def shared_payload(request):
            return {
                "status": "completed",
                "path": request.url.path,
                "workbench_mode": self.api_server.WORKBENCH_MODE,
            }

        with patch.object(
            self.api_server,
            "_candidate_test_run_payload",
            new=shared_payload,
        ):
            for path in ("/api/candidate-runs", "/api/test/candidate-runs"):
                with self.subTest(path=path):
                    response = self.client.post(path)
                    self.assertEqual(response.status_code, 200)
                    self.assertEqual(response.json()["status"], "completed")
                    self.assertEqual(response.json()["path"], path)

    def test_candidate_test_route_rejects_non_runtime_candidate(self):
        with patch.object(self.api_server, "run_candidate") as run:
            response = self.client.post(
                "/api/test/candidate-runs",
                files={"image": ("palm.png", b"not-decoded", "image/png")},
                data={"candidate_id": "ccnet"},
            )
        self.assertEqual(response.status_code, 404)
        self.assertEqual(
            response.json()["detail"]["code"], "candidate_runtime_not_found"
        )
        run.assert_not_called()

    def test_candidate_test_route_runs_task_adapted_candidate(self):
        import numpy as np

        result = {
            "candidate_id": "ppnet",
            "output_finite": True,
            "inference_ms": 1.25,
            "total_ms": 2.5,
        }
        artifact = {
            "path": "models/om/ppnet_ppnet_tongji_600__8t__cann8.0.0__mixed_fp16.om",
            "bytes": 45455516,
            "sha256": "b" * 64,
            "exists": True,
            "file_present": True,
            "size_match": True,
            "hash_match": True,
            "status": "ready",
            "available": True,
            "runnable": True,
            "reason": None,
        }
        capture = {
            "capture_id": "candidate-test-capture",
            "retention": {},
        }
        with patch.object(
            self.api_server,
            "candidate_asset_status",
            return_value=artifact,
        ), patch.object(
            self.api_server,
            "verify_candidate_asset",
            return_value=Path("models/om/ppnet_ppnet_tongji_600__8t__cann8.0.0__mixed_fp16.om"),
        ), patch.object(
            self.api_server,
            "_decode_image_bytes",
            return_value=np.zeros((8, 8, 3), dtype=np.uint8),
        ), patch.object(
            self.api_server,
            "run_candidate",
            return_value=result,
        ) as run, patch.object(
            self.api_server.WORKBENCH.captures,
            "save",
            return_value=capture,
        ) as save:
            response = self.client.post(
                "/api/test/candidate-runs",
                files={"image": ("palm.png", b"image", "image/png")},
                data={"candidate_id": "ppnet"},
            )
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["status"], "completed")
        self.assertEqual(payload["candidate_id"], "ppnet")
        self.assertEqual(payload["capture"]["capture_id"], "candidate-test-capture")
        self.assertEqual(payload["result"], result)
        self.assertTrue(payload["cleanup"]["execution_serialized"])
        run.assert_called_once()
        self.assertEqual(run.call_args.args[0], "ppnet")
        self.assertEqual(run.call_args.args[1].shape, (8, 8, 3))
        self.assertIsNone(run.call_args.args[2])
        save.assert_called_once()
        self.assertEqual(
            save.call_args.kwargs["metadata"]["purpose"], "candidate_test"
        )

    def test_candidate_test_pair_requires_reference_image(self):
        import numpy as np

        artifact = {
            "exists": True,
            "file_present": True,
            "size_match": True,
            "hash_match": True,
            "status": "ready",
            "available": True,
            "runnable": True,
            "reason": None,
        }
        with patch.object(
            self.api_server,
            "candidate_asset_status",
            return_value=artifact,
        ), patch.object(
            self.api_server,
            "verify_candidate_asset",
            return_value=Path("pair.om"),
        ), patch.object(
            self.api_server,
            "_decode_image_bytes",
            return_value=np.zeros((8, 8, 3), dtype=np.uint8),
        ), patch.object(self.api_server, "run_candidate") as run:
            response = self.client.post(
                "/api/test/candidate-runs",
                files={"image": ("palm.png", b"image", "image/png")},
                data={"candidate_id": "lin_dxin_resnet18_pair"},
            )
        self.assertEqual(response.status_code, 422)
        self.assertEqual(
            response.json()["detail"]["code"], "reference_image_required"
        )
        run.assert_not_called()

    def test_candidate_test_pair_passes_reference_to_runtime(self):
        import numpy as np

        primary = np.full((8, 8, 3), 11, dtype=np.uint8)
        reference = np.full((8, 8, 3), 22, dtype=np.uint8)

        def decode(payload):
            return primary if payload == b"primary" else reference

        artifact = {
            "path": "models/om/pair.om",
            "bytes": 1024,
            "sha256": "a" * 64,
            "tier": "8T",
            "precision": "allow_mix_precision",
            "exists": True,
            "file_present": True,
            "size_match": True,
            "hash_match": True,
            "status": "ready",
            "available": True,
            "runnable": True,
            "reason": None,
        }
        with patch.object(
            self.api_server,
            "candidate_asset_status",
            return_value=artifact,
        ), patch.object(
            self.api_server,
            "verify_candidate_asset",
            return_value=Path("pair.om"),
        ), patch.object(
            self.api_server,
            "_decode_image_bytes",
            side_effect=decode,
        ), patch.object(
            self.api_server,
            "run_candidate",
            return_value={"candidate_id": "lin_dxin_resnet18_pair"},
        ) as run, patch.object(
            self.api_server.WORKBENCH.captures,
            "save",
            return_value={"capture_id": "pair-capture"},
        ) as save:
            response = self.client.post(
                "/api/test/candidate-runs",
                files={
                    "image": ("palm.png", b"primary", "image/png"),
                    "reference_image": (
                        "reference.png",
                        b"reference",
                        "image/png",
                    ),
                },
                data={"candidate_id": "lin_dxin_resnet18_pair"},
            )
        self.assertEqual(response.status_code, 200)
        run.assert_called_once()
        self.assertIs(run.call_args.args[1], primary)
        self.assertIs(run.call_args.args[2], reference)
        self.assertIs(save.call_args.kwargs["roi"], reference)
        self.assertEqual(
            save.call_args.kwargs["metadata"]["archive_secondary_role"],
            "reference",
        )

    def test_template_delete_fails_closed_and_retries_capture_purge(self):
        template_id = "mocked-template-id"
        with patch.object(self.api_server, "_validate_options"), patch.object(
            self.api_server.WORKBENCH.store,
            "remove",
            return_value=True,
        ), patch.object(
            self.api_server.WORKBENCH.captures,
            "purge_template",
            side_effect=RuntimeError("capture store unavailable"),
        ):
            failed = self.client.delete(f"/api/templates/{template_id}")
        self.assertEqual(failed.status_code, 503)
        detail = failed.json()["detail"]
        self.assertEqual(detail["code"], "template_capture_purge_pending")
        self.assertTrue(detail["template_deleted"])
        self.assertTrue(detail["capture_purge_pending"])

        with patch.object(self.api_server, "_validate_options"), patch.object(
            self.api_server.WORKBENCH.captures,
            "purge_template",
            return_value=5,
        ):
            retried = self.client.delete(f"/api/templates/{template_id}")
        self.assertEqual(retried.status_code, 200)
        self.assertTrue(retried.json()["template_previously_deleted"])
        self.assertEqual(retried.json()["captures_purged"], 5)

    def test_all_multipart_upload_routes_normalize_parser_failures_to_415(self):
        paths = ["/api/recognitions"]
        with patch.object(self.api_server, "_validate_options"):
            created = self.client.post(
                "/api/enrollment-sessions",
                json={
                    "model_id": "ccnet",
                    "backend": "npu",
                    "precision": "mixed_fp16",
                    "mode": "assisted",
                },
            )
        self.assertEqual(created.status_code, 200)
        session_id = created.json()["id"]
        try:
            paths.append(
                f"/api/enrollment-sessions/{session_id}/samples"
            )
            for path in paths:
                response = self.client.post(
                    path,
                    content=b"this is not a multipart body",
                    headers={
                        "content-type": (
                            "multipart/form-data; boundary=missing-boundary"
                        )
                    },
                )
                self.assertEqual(response.status_code, 415, path)
                self.assertIn("multipart/form-data", response.json()["detail"])
        finally:
            with self.api_server._SESSION_LOCK:
                self.api_server._SESSIONS.pop(session_id, None)

    def test_uploaded_recognition_runs_in_threadpool(self):
        import numpy as np

        observed: dict[str, bool] = {}

        async def inline_threadpool(function, *args, **kwargs):
            observed["threadpool"] = True
            return function(*args, **kwargs)

        with patch.object(self.api_server, "_validate_options"), patch.object(
            self.api_server,
            "_decode_image_bytes",
            return_value=np.zeros((8, 8, 3), dtype=np.uint8),
        ), patch.object(
            self.api_server,
            "_recognition_payload",
            return_value={"status": "ok"},
        ), patch.object(
            self.api_server,
            "run_in_threadpool",
            new=inline_threadpool,
        ):
            response = self.client.post(
                "/api/recognitions",
                files={"image": ("palm.png", b"image", "image/png")},
                data={
                    "model_id": "ccnet",
                    "backend": "npu",
                    "precision": "mixed_fp16",
                },
            )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(observed["threadpool"])

    def test_uploaded_recognition_uses_requested_palm_gate_contract(self):
        import numpy as np

        image = np.zeros((8, 8, 3), dtype=np.uint8)
        requested_gate = "palm_reject_lcnet_100"
        with patch.object(self.api_server, "_validate_options") as validate, patch.object(
            self.api_server,
            "_decode_image_bytes",
            return_value=image,
        ), patch.object(
            self.api_server,
            "_recognition_payload",
            return_value={"status": "ok"},
        ) as recognize:
            response = self.client.post(
                "/api/recognitions",
                files={"image": ("palm.png", b"image", "image/png")},
                data={
                    "model_id": "ccnet",
                    "backend": "npu",
                    "precision": "mixed_fp16",
                    "palm_gate_id": requested_gate,
                    "use_palm_gate": "false",
                    "palm_gate_threshold": "0.12",
                },
            )
        self.assertEqual(response.status_code, 200)
        validated_options = validate.call_args.args[0]
        recognized_options = recognize.call_args.args[1]
        self.assertEqual(validated_options.palm_gate_id, requested_gate)
        self.assertEqual(recognized_options.palm_gate_id, requested_gate)
        self.assertEqual(validated_options.palm_gate_threshold, 0.12)
        self.assertEqual(recognized_options.palm_gate_threshold, 0.12)
        self.assertFalse(validated_options.use_palm_gate)
        self.assertFalse(recognized_options.use_palm_gate)

    def test_offline_embedding_model_is_not_selectable_at_runtime(self):
        spec = self.api_server.WORKBENCH.registry.get_offline_model("compnet")
        self.assertTrue(spec.research_only)
        self.assertNotIn(
            spec.id,
            {item.id for item in self.api_server._runtime_specs()},
        )

    def test_comparison_interface_starts_background_job(self):
        spec = SimpleNamespace(id="ccnet")
        with patch.object(
            self.api_server.WORKBENCH.registry,
            "get_runtime",
            return_value=spec,
        ), patch.object(
            self.api_server,
            "_model_payload",
            return_value={"runnable": True},
        ), patch.object(
            self.api_server,
            "_start_background_worker",
        ) as start:
            response = self.client.post(
                "/api/comparisons",
                json={
                    "candidate_ids": ["ccnet"],
                    "dataset_id": "tongji",
                    "precision": "mixed_fp16",
                },
            )
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertIn(payload["status"], {"queued", "running"})
        self.assertEqual(payload["dataset_id"], "tongji")
        start.assert_called_once()
        state = start.call_args.args[1]
        self.assertEqual(state.request.candidate_ids, ["ccnet"])
        with self.api_server._EVALUATION_LOCK:
            self.api_server._COMPARISONS.pop(state.comparison_id, None)

    def test_report_path_is_not_user_controlled(self):
        # The route must not accept an arbitrary filesystem path as a report.
        response = self.client.get("/api/evaluations/../etc/passwd/report")
        self.assertIn(response.status_code, {404, 400})

    def test_camera_payload_advertises_full_hd_mode(self):
        from palmprint_workbench.config import camera_resolution_options
        from palmprint_workbench.services.workbench import CAMERA_RESOLUTION_CHOICES

        self.assertIn("1920x1080", camera_resolution_options())
        self.assertIn(("1920 x 1080", "1920x1080"), CAMERA_RESOLUTION_CHOICES)

    def test_preview_encoding_downscales_without_changing_capture_contract(self):
        import numpy as np
        from palmprint_workbench.api.server import _preview_jpeg

        frame = SimpleNamespace(rgb=np.zeros((1080, 1920, 3), dtype=np.uint8))
        payload, size = _preview_jpeg(frame, max_width=960, quality=72)
        self.assertTrue(payload.startswith(b"\xff\xd8"))
        self.assertEqual(size, (960, 540))

    def test_decoded_upload_rejects_excessive_dimensions(self):
        import numpy as np

        from fastapi import HTTPException

        decoded = np.empty((1, self.api_server.MAX_UPLOAD_WIDTH + 1, 3), dtype=np.uint8)
        with patch.object(self.api_server.cv2, "imdecode", return_value=decoded):
            with self.assertRaisesRegex(HTTPException, "尺寸或像素数") as caught:
                self.api_server._decode_image_bytes(b"encoded")
        self.assertEqual(caught.exception.status_code, 413)

    def test_decoded_upload_rejects_excessive_pixel_count(self):
        import numpy as np

        from fastapi import HTTPException

        side = 4097
        decoded = np.empty((side, side, 3), dtype=np.uint8)
        self.assertGreater(side * side, self.api_server.MAX_UPLOAD_PIXELS)
        with patch.object(self.api_server.cv2, "imdecode", return_value=decoded):
            with self.assertRaisesRegex(HTTPException, "尺寸或像素数") as caught:
                self.api_server._decode_image_bytes(b"encoded")
        self.assertEqual(caught.exception.status_code, 413)

    def test_shutdown_cleanup_only_purges_unfinished_enrollment_sessions(self):
        completed = self.api_server.EnrollmentState(
            "shutdown-completed",
            self.api_server.EnrollmentOptions(mode="assisted"),
            capture_ids=["keep-completed"],
            phase="completed",
        )
        unfinished = self.api_server.EnrollmentState(
            "shutdown-reviewing",
            self.api_server.EnrollmentOptions(mode="assisted"),
            capture_ids=["drop-unfinished"],
            phase="reviewing",
        )
        with self.api_server._SESSION_LOCK:
            self.api_server._SESSIONS[completed.session_id] = completed
            self.api_server._SESSIONS[unfinished.session_id] = unfinished
        try:
            selected = self.api_server._begin_shutdown_for_unfinished_enrollments()
            self.assertEqual(selected, [unfinished])
            self.assertEqual(completed.phase, "completed")
            self.assertEqual(unfinished.phase, "cancelled")
            with patch.object(
                self.api_server,
                "_cleanup_enrollment_captures",
                side_effect=lambda state: state.session_id == unfinished.session_id,
            ) as cleanup:
                result = self.api_server._cleanup_shutdown_enrollment_captures(
                    selected
                )
            self.assertTrue(result["ok"])
            cleanup.assert_called_once_with(unfinished)
            self.assertEqual(completed.capture_ids, ["keep-completed"])
        finally:
            with self.api_server._SESSION_LOCK:
                self.api_server._SESSIONS.pop(completed.session_id, None)
                self.api_server._SESSIONS.pop(unfinished.session_id, None)

    def test_lifespan_cleans_unfinished_sessions_after_workers_stop(self):
        import asyncio

        completed = self.api_server.EnrollmentState(
            "lifespan-completed",
            self.api_server.EnrollmentOptions(mode="assisted"),
            capture_ids=["keep-completed"],
            phase="completed",
        )
        unfinished = self.api_server.EnrollmentState(
            "lifespan-unfinished",
            self.api_server.EnrollmentOptions(mode="assisted"),
            capture_ids=["drop-unfinished"],
            phase="reviewing",
        )
        cleaned = []

        def record_cleanup(state):
            cleaned.append(state.session_id)
            return True

        async def walk_lifespan():
            with patch.object(
                self.api_server, "_BACKGROUND_WORKERS", set()
            ), patch.object(
                self.api_server,
                "_stop_auto_capture",
            ) as stop, patch.object(
                self.api_server,
                "_cleanup_enrollment_captures",
                side_effect=record_cleanup,
            ), patch.object(
                self.api_server.WORKBENCH,
                "close",
                return_value={"ok": True},
            ), patch.object(
                self.api_server,
                "cleanup_candidate_runners",
                return_value={"ok": True},
            ), patch.object(
                self.api_server,
                "_retry_pending_capture_purges",
                return_value={"ok": True},
            ):
                async with self.api_server._workbench_lifespan(
                    SimpleNamespace()
                ):
                    with self.api_server._SESSION_LOCK:
                        self.api_server._SESSIONS[
                            completed.session_id
                        ] = completed
                        self.api_server._SESSIONS[
                            unfinished.session_id
                        ] = unfinished
                stop.assert_called_once_with(unfinished)

        try:
            asyncio.run(walk_lifespan())
            self.assertEqual(cleaned, [unfinished.session_id])
            self.assertEqual(completed.phase, "completed")
            self.assertEqual(completed.capture_ids, ["keep-completed"])
        finally:
            with self.api_server._SESSION_LOCK:
                self.api_server._SESSIONS.pop(completed.session_id, None)
                self.api_server._SESSIONS.pop(unfinished.session_id, None)
            with self.api_server._WORKER_GATE:
                with self.api_server._EVALUATION_LOCK:
                    self.api_server._SERVICE_STOPPING = False

    def test_auto_enrollment_handles_numpy_preview_frames(self):
        """A NumPy preview is not valid in a boolean ``or`` expression."""

        import numpy as np

        state = self.api_server.EnrollmentState(
            "preview-test",
            self.api_server.EnrollmentOptions(),
            device="/dev/video0",
            resolution="1280x720",
        )
        frame = SimpleNamespace(rgb=np.zeros((32, 32, 3), dtype=np.uint8))
        roi_result = SimpleNamespace(
            ok=False,
            reason="ROI 提取失败",
            preview=np.full((32, 32, 3), 24, dtype=np.uint8),
            roi=None,
            quality={},
            geometry={},
        )

        def extract_and_stop(*_args):
            state.stop_event.set()
            return roi_result

        with patch.object(self.api_server.WORKBENCH, "open_camera_session"), patch.object(
            self.api_server.WORKBENCH, "capture_camera_frame", return_value=frame
        ), patch.object(self.api_server.WORKBENCH, "close_cameras"), patch.object(
            self.api_server.service_layer,
            "detect_palms",
            return_value=[SimpleNamespace(xyxy=(1, 1, 10, 10), score=0.9)],
        ), patch.object(
            self.api_server.WORKBENCH.preprocessor,
            "extract_box",
            side_effect=extract_and_stop,
        ), patch.object(self.api_server, "AUTO_ENROLL_COUNTDOWN_SECONDS", 0.0), patch.object(
            self.api_server, "AUTO_ENROLL_FRAME_INTERVAL_SECONDS", 0.0
        ):
            self.api_server._auto_capture_worker(state)

        self.assertEqual(state.phase, "waiting_position")
        self.assertIsNone(state.last_roi_url)
        self.assertTrue(str(state.last_preview_url).startswith("data:image/jpeg;base64,"))

    def test_pyacl_error_has_restart_guidance(self):
        from palmprint_workbench.api.server import _npu_error_detail

        detail = _npu_error_detail(RuntimeError("PyACL is unavailable; source the CANN environment"))
        self.assertIn("source /usr/local/Ascend/ascend-toolkit/set_env.sh", detail)


if __name__ == "__main__":
    unittest.main()
