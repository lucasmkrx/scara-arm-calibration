import io
import json
import math
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from functools import partial
from pathlib import Path
from unittest.mock import patch

from scara_arm_calibration import __main__ as cli

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "examples" / "sample.json"


class CliTests(unittest.TestCase):
    def run_cli(self, path, *options):
        return subprocess.run(
            [sys.executable, "-m", "scara_arm_calibration", "--input", str(path), *options],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )

    def run_text(self, contents, *, json_output=True):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "input.json"
            path.write_text(contents, encoding="utf-8")
            return self.run_cli(path, "--json") if json_output else self.run_cli(path)

    def assert_input_error(self, process, detail):
        self.assertEqual(process.returncode, 2, process.stderr)
        self.assertEqual(process.stdout, "")
        self.assertIn("error:", process.stderr)
        self.assertIn(detail, process.stderr)
        self.assertNotIn("Traceback", process.stderr)

    def test_example_outputs_valid_json_and_improves_fit(self):
        process = self.run_cli(SAMPLE, "--json")
        self.assertEqual(process.returncode, 0, process.stderr)
        self.assertEqual(process.stderr, "")
        result = json.loads(process.stdout, parse_constant=self.fail)
        self.assertEqual(result["unit"], "mm")
        self.assertTrue(result["converged"])
        self.assertLess(result["final_rmse"], result["initial_rmse"])
        self.assertEqual(len(result["residuals"]), 4)
        self.assertAlmostEqual(result["rmse_history"][0], result["initial_rmse"])
        self.assertAlmostEqual(result["rmse_history"][-1], result["final_rmse"])

    def test_text_report_includes_units_and_residual_convention(self):
        process = self.run_cli(SAMPLE)
        self.assertEqual(process.returncode, 0, process.stderr)
        self.assertIn("Calibration from 4 XY pairs (mm)", process.stdout)
        self.assertRegex(process.stdout, r"proximal_angle +[-0-9.]+ deg")
        self.assertIn("Final XY residuals (predicted - target)", process.stdout)
        self.assertNotIn("Held-out validation", process.stdout)

    def test_text_report_keeps_small_errors_visible_in_meters(self):
        data = json.loads(SAMPLE.read_text(encoding="utf-8"))
        data["unit"] = "m"
        for key in ("proximal_length", "distal_length", "base_x", "base_y"):
            data["nominal_arm"][key] /= 1000
        for key in ("length", "base"):
            data["parameter_ranges"][key] /= 1000
        for pair in data["observations"]:
            for key in ("target", "measured"):
                pair[key] = [value / 1000 for value in pair[key]]
        process = self.run_text(json.dumps(data), json_output=False)
        self.assertEqual(process.returncode, 0, process.stderr)
        self.assertIn("-> 1.368e-05 m", process.stdout)
        self.assertNotRegex(process.stdout, r"[+-]0\.0000[ ,]")

    def test_validation_is_scored_without_changing_the_fit(self):
        before = json.loads(self.run_cli(SAMPLE, "--json").stdout)
        self.assertNotIn("validation", before)
        data = json.loads(SAMPLE.read_text(encoding="utf-8"))
        data["validation"] = [{"measured": [120, 200], "target": [123, 204]}]
        process = self.run_text(json.dumps(data))
        self.assertEqual(process.returncode, 0, process.stderr)
        report = json.loads(process.stdout)
        scores = report.pop("validation")
        self.assertEqual(report, before)
        self.assertEqual(scores["initial_rmse"], 5.0)
        self.assertEqual(scores["initial_max_error"], 5.0)
        self.assertEqual(len(scores["residuals"]), 1)
        self.assertAlmostEqual(scores["final_rmse"], math.hypot(*scores["residuals"][0]))
        self.assertAlmostEqual(scores["final_max_error"], scores["final_rmse"])
        text = self.run_text(json.dumps(data), json_output=False)
        self.assertEqual(text.returncode, 0, text.stderr)
        self.assertIn("Held-out validation (1 XY pair)\nRMS position error: 5.0000 ->", text.stdout)

    def test_rejects_invalid_or_reused_validation_points(self):
        data = json.loads(SAMPLE.read_text(encoding="utf-8"))
        pair = {"measured": [120, 200], "target": [123, 204]}
        for validation, detail in [
            ([], "validation"),
            ([{"target": [0, 1]}], "validation[0]"),
            ([{**pair, "measured": [800, 900]}], "validation:"),
            ([{**pair, "measured": data["observations"][1]["measured"]}], "duplicates observations[1]"),
            ([pair, {**pair, "target": [120, 205]}], "duplicates validation[0]"),
        ]:
            with self.subTest(validation=validation):
                data["validation"] = validation
                self.assert_input_error(self.run_text(json.dumps(data)), detail)

    def test_optional_schema_and_defaults(self):
        data = json.loads(SAMPLE.read_text(encoding="utf-8"))
        del data["unit"]
        del data["parameter_ranges"]
        del data["$schema"]
        process = self.run_text(json.dumps(data))
        self.assertEqual(process.returncode, 0, process.stderr)
        result = json.loads(process.stdout)
        self.assertEqual(result["unit"], "units")
        self.assertEqual(result["arm"], json.loads(self.run_cli(SAMPLE, "--json").stdout)["arm"])

    def test_partial_ranges_constrain_only_the_requested_parameters(self):
        data = json.loads(SAMPLE.read_text(encoding="utf-8"))
        data["parameter_ranges"] = {"base": 0.1}
        process = self.run_text(json.dumps(data))
        self.assertEqual(process.returncode, 0, process.stderr)
        arm = json.loads(process.stdout)["arm"]
        nominal = data["nominal_arm"]
        for key in ("base_x", "base_y"):
            self.assertLessEqual(abs(arm[key] - nominal[key]), 0.1 + 1e-12)
        self.assertGreater(abs(arm["distal_length"] - nominal["distal_length"]), 0.1)

    def test_unconverged_fit_returns_one_and_still_emits_json(self):
        output = io.StringIO()
        limited = partial(cli.solve_calibration, max_iterations=1)
        with patch.object(cli, "solve_calibration", limited), redirect_stdout(output):
            status = cli.main(["--input", str(SAMPLE), "--json"])
        self.assertEqual(status, 1)
        self.assertFalse(json.loads(output.getvalue())["converged"])

    def test_invalid_file_reports_clean_error(self):
        with tempfile.TemporaryDirectory() as directory:
            self.assert_input_error(self.run_cli(Path(directory) / "missing.json"), "missing.json")
        self.assert_input_error(self.run_text("{"), "line 1")
        self.assert_input_error(self.run_text('{"length":1,"length":2}'), "Duplicate JSON key")

    def test_invalid_fields_identify_the_problem(self):
        sample = json.loads(SAMPLE.read_text(encoding="utf-8"))
        for change, detail in [
            ({"nominal_arm": {}}, "proximal_length"),
            ({"nominal_arm": {**sample["nominal_arm"], "base_x": "150"}}, "nominal_arm.base_x"),
            ({"parameter_range": {}}, "parameter_range"),
            ({"parameter_ranges": {"lenght": 5}}, "lenght"),
            ({"parameter_ranges": {"angle": True}}, "parameter_ranges.angle"),
            ({"observations": {}}, "observations"),
            ({"observations": [{"target": [1], "measured": [2, 3]}]}, "observations[0].target"),
            ({"unit": "mm\nmm"}, "unit"),
            ({"$schema": None}, "$schema"),
        ]:
            with self.subTest(change=change):
                self.assert_input_error(self.run_text(json.dumps({**sample, **change})), detail)

    def test_invalid_coordinate_cannot_be_coerced_or_overflow(self):
        data = json.loads(SAMPLE.read_text(encoding="utf-8"))
        for value in (True, "4.5", None, float("nan"), float("inf"), 10**400):
            with self.subTest(value=value):
                data["observations"][2]["measured"][1] = value
                self.assert_input_error(self.run_text(json.dumps(data)), "observations[2].measured[1]")


if __name__ == "__main__":
    unittest.main()
