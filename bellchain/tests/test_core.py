"""Unit tests for the parts the demo depends on."""

import sys
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ml"))
sys.path.insert(0, str(ROOT / "orchestrator"))

from keccak import keccak256
from merkle import merkle_proof, merkle_root, verify


class Keccak(unittest.TestCase):
    def test_vectors(self):
        self.assertEqual(keccak256(b""),
                         "0xc5d2460186f7233c927e7db2dcc703c0e500b653ca82273b7bfad8045d85a470")
        self.assertEqual(keccak256(b"abc"),
                         "0x4e03657aea45a94fc7d47ba826c8d667c0d1e6e33a64a036ec44f58fa12d6c45")


class Merkle(unittest.TestCase):
    def setUp(self):
        self.leaves = [keccak256(f"session-{i}".encode()) for i in range(5)]
        self.root = merkle_root(self.leaves)

    def test_every_leaf_proves(self):
        for i, leaf in enumerate(self.leaves):
            self.assertTrue(verify(leaf, merkle_proof(self.leaves, i), self.root))

    def test_forgery_fails(self):
        forged = keccak256(b"session-0-edit")
        self.assertFalse(verify(forged, merkle_proof(self.leaves, 0), self.root))

    def test_single_leaf(self):
        root = merkle_root([self.leaves[0]])
        self.assertTrue(verify(self.leaves[0], [], root))


class Smoothing(unittest.TestCase):
    def setUp(self):
        from demo import smooth
        self.smooth = smooth

    def test_flicker_is_removed(self):
        raw = [0, 1, 0, 1, 0, 1, 0, 1, 0, 1] * 3
        out = self.smooth(raw, 3)
        changes = sum(1 for a, b in zip(out, out[1:]) if a != b)
        self.assertLess(changes, 3)

    def test_quarantine_escalates_immediately(self):
        out = self.smooth([0, 0, 3, 0, 0, 0], 3)
        self.assertEqual(out[2], 3)

    def test_deescalation_needs_agreement(self):
        out = self.smooth([3, 0, 0, 0, 0], 3)
        self.assertEqual(out[1], 3)
        self.assertEqual(out[3], 0)


class PolicyArtifact(unittest.TestCase):
    def test_onnx_matches_meta(self):
        import json
        import onnxruntime as ort
        meta = json.loads((ROOT / "ml" / "policy_meta.json").read_text())
        sess = ort.InferenceSession(str(ROOT / "ml" / "policy.onnx"),
                                    providers=["CPUExecutionProvider"])
        types = np.array([0] + [1] * 8 + [2] * 4, np.int64)
        logits = sess.run(None, {"tokens": np.zeros((1, 13, 7), np.float32), "types": types})[0]
        self.assertEqual(logits.shape, (1, 4))
        self.assertTrue(np.isfinite(logits).all())
        self.assertEqual(len(meta["mu"]), 7)
        self.assertTrue(meta["keccak"].startswith("0x") and len(meta["keccak"]) == 66)


if __name__ == "__main__":
    unittest.main(verbosity=1)