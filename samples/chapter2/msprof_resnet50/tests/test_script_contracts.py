from __future__ import annotations

import importlib.util
import tempfile
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"


def load_script(name: str):
    path = SCRIPTS / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


RUN_OM = load_script("run_om")
PREPARE_INPUT = load_script("prepare_input")


class ScriptContractTests(unittest.TestCase):
    def test_percentile(self):
        values = [4.0, 1.0, 3.0, 2.0]
        self.assertAlmostEqual(RUN_OM.percentile(values, 0.5), 2.5)
        self.assertAlmostEqual(RUN_OM.percentile(values, 0.95), 3.85)

    def test_sha256_contract(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "value.bin"
            path.write_bytes(b"abc")
            self.assertEqual(
                RUN_OM.file_sha256(path),
                "ba7816bf8f01cfea414140de5dae2223"
                "b00361a396177a9cb410ff61f20015ad",
            )
            self.assertEqual(PREPARE_INPUT.file_sha256(path), RUN_OM.file_sha256(path))

    def test_reference_input_shape_and_size(self):
        rng = np.random.default_rng(20261128)
        tensor = rng.standard_normal((1, 3, 224, 224), dtype=np.float32)
        self.assertEqual(tensor.shape, (1, 3, 224, 224))
        self.assertEqual(tensor.nbytes, 602112)


if __name__ == "__main__":
    unittest.main()
