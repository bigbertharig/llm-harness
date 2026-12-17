"""Run with pytest, or directly on the desktop with python test_desktop_tools.py."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

HERE = Path(__file__).resolve().parents[1] / "tools" / "desktop"
sys.path.insert(0, str(HERE))
import desktop_tools as d


class DesktopLibrary(unittest.TestCase):
    def test_host_selection(self):
        ctx = d.configure([])
        self.assertEqual(d.advertised(ctx), [])
        for name in d.OPERATIONS:
            with self.assertRaises(ValueError):
                d.dispatch(ctx, name, {})
        ctx = d.configure(["--solidworks"])
        self.assertEqual([x["name"] for x in d.advertised(ctx)], ["inspect_solidworks"])
        for args in (None, [], {"path": "other"}, {"save": True}):
            with self.assertRaises(ValueError):
                d.dispatch(ctx, "inspect_solidworks", args)

    def test_stdio(self):
        packets = [{"id": 1, "method": "initialize"}, {"method": "notifications/initialized"},
                   {"id": 2, "method": "tools/list"},
                   {"id": 3, "method": "tools/call", "params": {"name": "unknown"}}]
        result = subprocess.run([sys.executable, str(HERE/"desktop_tools.py"), "--layer", "test"],
                                input="".join(json.dumps(p)+"\n" for p in packets),
                                capture_output=True, text=True, timeout=10, check=True)
        replies = list(map(json.loads, result.stdout.splitlines()))
        self.assertEqual([r["id"] for r in replies], [1, 2, 3])
        self.assertEqual(replies[1]["result"]["tools"][0]["name"], "check_vector_layer")
        self.assertTrue(replies[2]["result"]["isError"])

    def test_launch_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp)/"sample.exe"
            exe.touch()
            ctx = d.configure(["--launch", str(exe)])
            with patch.object(sys, "platform", "win32"), patch.object(subprocess, "Popen") as proc:
                proc.return_value.poll.return_value = None
                self.assertFalse(d.launch(ctx)["already_requested"])
                self.assertTrue(d.launch(ctx)["already_requested"])
                self.assertEqual(proc.call_count, 1)
                self.assertEqual(proc.call_args.args[0], [str(exe)])

    def test_archive(self):
        try:
            import defusedxml
        except ImportError:
            self.skipTest("optional archive dependency")
        with tempfile.TemporaryDirectory() as tmp:
            model = Path(tmp)/"case.3mf"
            with ZipFile(model, "w") as pkg:
                pkg.writestr("3D/3dmodel.model", """<model xmlns="urn:test" unit="inch"><resources>
                <object id="1"><mesh><triangles><triangle/></triangles></mesh></object>
                <object id="2"><components><component objectid="1"/></components></object>
                </resources><build><item objectid="2"/><item objectid="9"/></build></model>""")
                pkg.writestr("../outside.txt", "must never extract")
            result = d.dispatch(d.configure(["--model", str(model)]), "inspect_3mf", {})
            self.assertEqual([result[k] for k in ("objects", "build_items", "unresolved_local_references",
                                                   "unit", "triangles")], [2, 2, 1, "inch", 1])
            self.assertEqual(list(Path(tmp).iterdir()), [model])

    def test_registry_matches_implementation(self):
        registry = HERE.parent/"tool_registry.json"
        if not registry.is_file():
            self.skipTest("repository-only inventory check")
        surfaces = json.loads(registry.read_text())["surfaces"]
        names = set()
        for k in ("desktop_checks", "application_checks"):
            self.assertEqual(surfaces[k]["status"], "candidate")
            names.update(t["name"] for t in surfaces[k]["tools"])
        self.assertEqual(names, set(d.OPERATIONS))


if __name__ == "__main__":
    unittest.main()
