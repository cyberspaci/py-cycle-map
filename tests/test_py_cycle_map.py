import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import py_cycle_map


class AnalyzeTests(unittest.TestCase):
    def make_project(self, root, files):
        for name, content in files.items():
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")

    def test_reports_local_edges_and_cycle(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.make_project(root, {
                "alpha.py": "import beta\n",
                "beta.py": "from alpha import run\ndef run(): pass\n",
                "outside.py": "import os\n",
            })
            report = py_cycle_map.analyze(str(root))
            self.assertEqual(report["cycles"], [["alpha", "beta"]])
            self.assertEqual(report["edges"], [
                {"from": "alpha", "to": "beta"},
                {"from": "beta", "to": "alpha"},
            ])
            self.assertEqual(report["parse_errors"], [])

    def test_resolves_relative_package_imports(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.make_project(root, {
                "pkg/__init__.py": "from . import helper\n",
                "pkg/core.py": "from .helper import greet\n",
                "pkg/helper.py": "def greet(): return 'hi'\n",
            })
            report = py_cycle_map.analyze(str(root))
            self.assertIn({"from": "pkg", "to": "pkg.helper"}, report["edges"])
            self.assertIn({"from": "pkg.core", "to": "pkg.helper"}, report["edges"])
            self.assertEqual(report["cycles"], [])

    def test_syntax_errors_are_reported_and_scan_continues(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.make_project(root, {"broken.py": "def nope(:\n", "fine.py": "import json\n"})
            report = py_cycle_map.analyze(str(root))
            self.assertEqual(report["parse_errors"][0]["path"], "broken.py")
            self.assertEqual(report["parse_errors"][0]["line"], 1)
            self.assertEqual(len(report["modules"]), 2)

    def test_ignores_generated_and_vendor_directories(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.make_project(root, {
                "app.py": "pass\n",
                ".venv/lib/site-packages/noise.py": "this is not Python !!!\n",
                "__pycache__/ghost.py": "bad syntax !!!\n",
            })
            report = py_cycle_map.analyze(str(root))
            self.assertEqual([item["name"] for item in report["modules"]], ["app"])
            self.assertEqual(report["parse_errors"], [])

    def test_json_cli_and_fail_on_cycles(self):
        project = Path(__file__).resolve().parents[1] / "examples" / "demo_app"
        script = Path(__file__).resolve().parents[1] / "py_cycle_map.py"
        result = subprocess.run(
            [sys.executable, str(script), str(project), "--format", "json"],
            check=True, capture_output=True, text=True)
        report = json.loads(result.stdout)
        self.assertEqual(report["cycles"], [])
        self.assertIn({"from": "main", "to": "pkg.helper"}, report["edges"])

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.make_project(root, {"a.py": "import b\n", "b.py": "import a\n"})
            failed = subprocess.run(
                [sys.executable, str(script), str(root), "--fail-on-cycles"],
                capture_output=True, text=True)
            self.assertEqual(failed.returncode, 1)
            self.assertIn("CYCLE", failed.stdout)


if __name__ == "__main__":
    unittest.main()
