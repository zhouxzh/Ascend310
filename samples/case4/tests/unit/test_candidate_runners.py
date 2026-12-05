from __future__ import annotations

import hashlib
import importlib.util
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch


_HAS_RUNTIME = all(
    importlib.util.find_spec(name) is not None for name in ("cv2", "numpy")
)


@unittest.skipUnless(_HAS_RUNTIME, "candidate ACL tests require OpenCV and NumPy")
class CandidateRunnerCleanupTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from palmprint_workbench.runtime import candidate_runners

        cls.module = candidate_runners
        cls.runner_class = candidate_runners._CandidateRunner

    def test_rgb_roi_preprocess_uses_bgr_letterbox_contract(self):
        import numpy as np

        rgb = np.full((20, 40, 3), [10, 20, 30], dtype=np.uint8)
        tensor = self.module._preprocess(rgb, "rgb_roi", (1, 3, 416, 416))

        self.assertEqual(tensor.shape, (1, 3, 416, 416))
        self.assertEqual(tensor.dtype, np.float32)
        # 40x20 scales to 416x208 and is zero-padded vertically.
        self.assertAlmostEqual(float(tensor[0, 0, 0, 0]), -103.53 / 57.375, places=5)
        self.assertAlmostEqual(float(tensor[0, 0, 208, 208]), (30 - 103.53) / 57.375, places=5)
        self.assertAlmostEqual(float(tensor[0, 2, 208, 208]), (10 - 123.675) / 58.395, places=5)

    def test_binary_logits_expose_palm_and_reject_probabilities(self):
        import numpy as np

        summary = self.module._output_summary(
            {"output_kind": "binary_logits"},
            [np.asarray([[2.0, 0.0]], dtype=np.float32)],
        )
        self.assertAlmostEqual(
            summary["palm_probability"],
            0.880797,
            places=6,
        )
        self.assertAlmostEqual(
            summary["reject_probability"],
            0.119203,
            places=6,
        )

    def test_known_tier_rejects_foreign_candidate_artifact_without_fallback(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            artifact = root / "models" / "om" / "candidate-20t.om"
            artifact.parent.mkdir(parents=True)
            artifact.write_bytes(b"20T-OM")
            spec = {
                "id": "candidate-test",
                "om_path": "models/om/candidate-20t.om",
                "bytes": 6,
                "sha256": hashlib.sha256(b"20T-OM").hexdigest(),
                "tier": "20T",
                "generated_cann": "8.0.0",
                "source_revision": "a" * 40,
            }

            with patch.object(self.module, "MODEL_ASSET_ROOT", root), patch.object(
                self.module, "_runtime_tier", return_value="8T"
            ), patch.object(
                self.module, "_runtime_cann_version", return_value="8.0.0"
            ):
                status = self.module.candidate_asset_status(spec)
                self.assertEqual(status["status"], "tier_mismatch")
                self.assertFalse(status["available"])
                self.assertIn("8T", status["reason"])
                with self.assertRaisesRegex(ValueError, "no OM artifact"):
                    self.module.verify_candidate_asset(spec)

    def setUp(self):
        with self.module._RETAINED_RUNNERS_LOCK:
            self.module._RETAINED_RUNNERS.clear()
        with self.module._LIVE_CANDIDATE_RUNNERS_LOCK:
            self.module._LIVE_CANDIDATE_RUNNERS.clear()

    def tearDown(self):
        with self.module._RETAINED_RUNNERS_LOCK:
            self.module._RETAINED_RUNNERS.clear()
        with self.module._LIVE_CANDIDATE_RUNNERS_LOCK:
            self.module._LIVE_CANDIDATE_RUNNERS.clear()

    class _Runtime:
        def __init__(self, calls):
            self.calls = calls

        def set_context(self, _context):
            self.calls.append("set_context")
            return 0

        def synchronize_device(self):
            self.calls.append("synchronize_device")
            return 0

        def free(self, pointer):
            self.calls.append(f"free:{pointer}")
            return 0

        def destroy_context(self, context):
            self.calls.append(f"destroy_context:{context}")
            return 0

    class _Model:
        def __init__(self, calls):
            self.calls = calls

        def destroy_dataset(self, dataset):
            self.calls.append(f"destroy_dataset:{dataset}")
            return 0

        def destroy_desc(self, desc):
            self.calls.append(f"destroy_desc:{desc}")
            return 0

        def unload(self, model_id):
            self.calls.append(f"unload:{model_id}")
            return 0

    class _Acl:
        def __init__(self, calls):
            self.calls = calls
            self.rt = CandidateRunnerCleanupTests._Runtime(calls)
            self.mdl = CandidateRunnerCleanupTests._Model(calls)

        def destroy_data_buffer(self, data_buffer):
            self.calls.append(f"destroy_data_buffer:{data_buffer}")
            return 0

    @classmethod
    def _bare_runner(cls, calls):
        runner = object.__new__(cls.runner_class)
        runner.acl = cls._Acl(calls)
        runner.context = "context"
        runner.model_id = "model"
        runner.desc = "desc"
        runner.input_dataset = "input_dataset"
        runner.output_dataset = "output_dataset"
        runner.buffers = [
            {
                "kind": "input",
                "data_buffer": "input_buffer",
                "pointer": "input_pointer",
                "size": 16,
            },
            {
                "kind": "output",
                "data_buffer": "output_buffer",
                "pointer": "output_pointer",
                "size": 16,
            },
        ]
        runner.closed = False
        runner.closing = False
        runner._runtime_registered = False
        return runner

    def test_cleanup_orders_data_buffer_dataset_then_pointer(self):
        calls = []
        runner = self._bare_runner(calls)

        diagnostics = runner.close()

        self.assertTrue(all(item["ok"] for item in diagnostics))
        for kind in ("input", "output"):
            self.assertLess(
                calls.index(f"destroy_data_buffer:{kind}_buffer"),
                calls.index(f"destroy_dataset:{kind}_dataset"),
            )
            self.assertLess(
                calls.index(f"destroy_dataset:{kind}_dataset"),
                calls.index(f"free:{kind}_pointer"),
            )
        self.assertLess(
            calls.index("free:output_pointer"),
            calls.index("destroy_desc:desc"),
        )

    def test_failed_data_buffer_blocks_its_dataset_and_pointer_until_retry(self):
        calls = []
        runner = self._bare_runner(calls)
        failed_once = {"value": False}
        original_destroy = runner.acl.destroy_data_buffer

        def destroy_once(data_buffer):
            if data_buffer == "input_buffer" and not failed_once["value"]:
                failed_once["value"] = True
                calls.append("destroy_data_buffer_failed:input_buffer")
                return 7
            return original_destroy(data_buffer)

        runner.acl.destroy_data_buffer = destroy_once

        first = runner.close(suppress_errors=True)
        self.assertFalse(runner.closed)
        self.assertIn("destroy_data_buffer_failed:input_buffer", calls)
        self.assertNotIn("destroy_dataset:input_dataset", calls)
        self.assertNotIn("free:input_pointer", calls)
        self.assertTrue(
            any(item.get("status") == "blocked_by_live_data_buffer" for item in first)
        )

        runner.close()
        self.assertTrue(runner.closed)
        self.assertIn("destroy_dataset:input_dataset", calls)
        self.assertIn("free:input_pointer", calls)

    def test_malloc_is_registered_before_data_buffer_creation_failure(self):
        calls = []
        runner = self._bare_runner(calls)
        runner.input_dataset = "partial_input_dataset"
        runner.output_dataset = None
        runner.buffers = []
        runner.acl.mdl.create_dataset = lambda: "unused"
        runner.acl.mdl.get_input_size_by_index = lambda _desc, _index: 16
        runner.acl.rt.malloc = lambda _size, _policy: ("partial_pointer", 0)

        def fail_data_buffer(_pointer, _size):
            raise RuntimeError("create_data_buffer failed")

        runner.acl.create_data_buffer = fail_data_buffer

        with self.assertRaisesRegex(RuntimeError, "create_data_buffer"):
            runner._allocate(0, True)

        self.assertEqual(len(runner.buffers), 1)
        self.assertEqual(runner.buffers[0]["pointer"], "partial_pointer")
        runner.close()
        self.assertIsNone(runner.buffers[0]["pointer"])
        self.assertIsNone(runner.input_dataset)
        self.assertLess(
            calls.index("destroy_dataset:partial_input_dataset"),
            calls.index("free:partial_pointer"),
        )

    def test_shutdown_releases_cached_live_candidate_runners(self):
        calls = []
        runner = self._bare_runner(calls)
        with self.module._LIVE_CANDIDATE_RUNNERS_LOCK:
            self.module._LIVE_CANDIDATE_RUNNERS["palm_reject_efficientnet_b0"] = runner

        released = self.module.cleanup_candidate_runners(attempts=1)

        self.assertTrue(released["ok"])
        self.assertEqual(released["live_cached"], 1)
        self.assertTrue(runner.closed)
        with self.module._LIVE_CANDIDATE_RUNNERS_LOCK:
            self.assertFalse(self.module._LIVE_CANDIDATE_RUNNERS)

    def test_failed_cleanup_is_retained_for_shutdown_retry(self):
        class EventuallyClosesRunner:
            def __init__(self):
                self.closed = False
                self.calls = 0

            def close(self, *, suppress_errors=False):
                self.calls += 1
                if self.calls >= 3:
                    self.closed = True
                return []

        runner = EventuallyClosesRunner()
        first = self.module._close_candidate_runner(runner, attempts=2)
        self.assertFalse(first["ok"])
        self.assertIn(id(runner), self.module._RETAINED_RUNNERS)

        released = self.module.cleanup_candidate_runners(attempts=1)
        self.assertTrue(released["ok"])
        self.assertEqual(released["remaining"], 0)
        self.assertTrue(runner.closed)


if __name__ == "__main__":
    unittest.main()
