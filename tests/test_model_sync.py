"""Portable model-planning import contract checks."""

import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import sync_model_library as importer  # noqa: E402


class ModelPlanningImportTest(unittest.TestCase):
    def make_source(self, directory: Path) -> Path:
        payload = {
            "schema": "gpu-rig-model-library/2",
            "registry": {"models": {"fixture-model": {"status": "active"}}},
            "resolved_profiles": {"fixture-model": {"default": {
                "runtime": {"ctx_size": 8192}, "good_for": ["coding"]}}},
            "load_recipes": {"recipes": {}},
            "subagent_catalog": {"candidates": {}},
        }
        digest = hashlib.sha256(json.dumps(
            payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True
        ).encode("utf-8")).hexdigest()
        path = directory / "export.json"
        path.write_text(json.dumps({"source_sha256": digest, **payload}), encoding="utf-8")
        return path

    def test_projection_contains_planning_identity_not_loaded_state(self):
        with tempfile.TemporaryDirectory() as work:
            projected = importer.projection(self.make_source(Path(work)))
        self.assertEqual(projected["schema"], "harness-model-library/2")
        self.assertTrue(projected["models"])
        self.assertNotIn("roles", projected)
        for model in projected["models"].values():
            self.assertNotIn("ready", model)
            self.assertNotIn("gpu_ids", model)

    def test_modified_source_is_rejected(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            source = json.loads(self.make_source(root).read_text(encoding="utf-8"))
            source["registry"]["models"].pop(next(iter(source["registry"]["models"])))
            path = root / "tampered.json"
            path.write_text(json.dumps(source), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "hash mismatch"):
                importer.load_source(path)


if __name__ == "__main__":
    unittest.main()


def test_historical_speed_has_no_admission_authority(tmp_path):
    path = ModelPlanningImportTest().make_source(tmp_path)
    doc = json.loads(path.read_text())
    doc.pop("source_sha256")
    row = dict(workload="window-64k-fixed", profile="default", context=65536,
               slots=1, devices=["RTX 3090 Ti"], layer_split=[40], ubatch=128, samples=2,
               decode_tps=80, prefill_tps=2000, end_to_end_tps=30,
               evidence_sha256="a"*64, ready=True, gpu_ids=[0])
    doc["summary"] = dict(models=[dict(model="fixture-model", runtime_metrics=[row])])
    doc["source_sha256"] = hashlib.sha256(json.dumps(
        doc, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    path.write_text(json.dumps(doc))
    model = importer.projection(path)["models"]["fixture-model"]
    speed = model["runtime_metrics"][0]
    assert speed["decode_tps"] == 80 and "gpu_ids" not in speed and "ready" not in speed
    assert model["profiles"]["default"]["context_limit"] == 8192
