import json
import tempfile
import unittest
from contextlib import redirect_stderr
from io import StringIO
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import integrity_checker as checker


class FileIntegrityTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)
        self.target = self.root / "target"
        self.target.mkdir()
        (self.target / "keep.txt").write_text("unchanged", encoding="utf-8")
        (self.target / "edit.txt").write_text("before", encoding="utf-8")
        self.baseline = self.root / "baseline.json"
        checker.initialize_baseline(self.target, self.baseline)

    def tearDown(self):
        self.temp_dir.cleanup()

    def verify(self):
        report_path = self.root / "report.json"
        report = checker.verify_target(self.target, self.baseline, report_path)
        self.assertEqual(json.loads(report_path.read_text(encoding="utf-8")), report)
        return report["summary"]

    def test_unchanged_files(self):
        summary = self.verify()
        self.assertEqual(summary["UNCHANGED"], 2)
        self.assertEqual(summary["changes_detected"], 0)

    def test_modified_file(self):
        (self.target / "edit.txt").write_text("after", encoding="utf-8")
        summary = self.verify()
        self.assertEqual(summary["MODIFIED"], 1)

    def test_added_file(self):
        (self.target / "new.txt").write_text("new", encoding="utf-8")
        summary = self.verify()
        self.assertEqual(summary["ADDED"], 1)

    def test_deleted_file(self):
        (self.target / "keep.txt").unlink()
        summary = self.verify()
        self.assertEqual(summary["DELETED"], 1)

    def test_report_is_valid_json(self):
        summary = self.verify()
        self.assertIn("total_compared", summary)

    def test_non_object_baseline_returns_a_clean_cli_error(self):
        self.baseline.write_text("[]", encoding="utf-8")
        stderr = StringIO()

        with redirect_stderr(stderr):
            exit_code = checker.main([
                "verify",
                "--target", str(self.target),
                "--baseline", str(self.baseline),
                "--report", str(self.root / "report.json"),
            ])

        self.assertEqual(exit_code, 2)
        self.assertIn("Baseline must be a JSON object.", stderr.getvalue())
        self.assertNotIn("Traceback", stderr.getvalue())

    def test_baseline_requires_an_integer_schema_version(self):
        for schema_version in (True, 1.0, "1"):
            with self.subTest(schema_version=schema_version):
                self.baseline.write_text(
                    json.dumps({
                        "schema_version": schema_version,
                        "algorithm": "sha256",
                        "files": {},
                    }),
                    encoding="utf-8",
                )
                with self.assertRaisesRegex(ValueError, "schema_version"):
                    checker.load_baseline(self.baseline)

    def test_baseline_rejects_malformed_file_records(self):
        invalid_records = (
            {"not-a-digest": {"sha256": "invalid", "size_bytes": 3}},
            {"missing-size": {"sha256": "a" * 64}},
            {"negative-size": {"sha256": "a" * 64, "size_bytes": -1}},
            {"not-an-object": None},
        )
        for files in invalid_records:
            with self.subTest(files=files):
                self.baseline.write_text(
                    json.dumps({"schema_version": 1, "algorithm": "sha256", "files": files}),
                    encoding="utf-8",
                )
                with self.assertRaises(ValueError):
                    checker.load_baseline(self.baseline)


if __name__ == "__main__":
    unittest.main()
