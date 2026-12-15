import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from inventory import command_records, sheet_safe

ROOT = Path(__file__).resolve().parent


def run(*args):
    return subprocess.run([sys.executable, str(ROOT / "inventory.py"), *map(str, args)],
                          capture_output=True, text=True, timeout=6)


class InventoryTests(unittest.TestCase):
    def test_example_real_cli_compare(self):
        result = run("compare", "--before", ROOT / "before.json", "--after", ROOT / "after.json")
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report["added"][0]["name"], "new-helper")
        self.assertEqual(report["removed"][0]["name"], "retired-demo")
        self.assertEqual(report["version_changes"][0]["after"], ["1.1"])

    def test_python_export_never_overwrites(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "data.json"
            first = run("export", "--source", "python", "--output", out)
            self.assertEqual(first.returncode, 0, first.stderr)
            snapshot = json.loads(out.read_text())
            self.assertEqual(snapshot["source"], "python")
            self.assertIsInstance(snapshot["packages"], list)
            before = out.read_bytes()
            self.assertEqual(run("export", "--source", "python", "--output", out).returncode, 2)
            self.assertEqual(out.read_bytes(), before)

    def test_csv_export_has_header(self):
        result = run("export", "--source", "python", "--format", "csv")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(result.stdout.startswith("source,name,version,architecture"))
        self.assertEqual(sheet_safe("=1+1"), "'=1+1")

    def test_rejects_mismatched_sources(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "other.json"
            out.write_text('{"schema_version":1,"source":"rpm","packages":[]}')
            r = run("compare", "--before", ROOT / "before.json", "--after", out)
            self.assertEqual(r.returncode, 2)
            self.assertIn("same backend", r.stderr)

    @patch("inventory.subprocess.run")
    def test_dpkg_only_installed_and_rpm_epoch(self, mock):
        mock.return_value = subprocess.CompletedProcess([], 0, b"ii \tlibx:amd64\t1.2\tamd64\nrc \told\t0.1\tall\n")
        self.assertEqual(list(command_records("dpkg")), [
            {"name": "libx:amd64", "version": "1.2", "architecture": "amd64"}])
        mock.return_value = subprocess.CompletedProcess([], 0, b"demo\t1:2.0-4\tx86_64\n")
        self.assertEqual(list(command_records("rpm"))[0]["version"], "1:2.0-4")
