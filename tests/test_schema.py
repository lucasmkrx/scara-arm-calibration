"""Optional editor schema checks. The CLI itself uses only the standard library."""

import json
import unittest
from pathlib import Path

try:
    from jsonschema import Draft202012Validator
except ModuleNotFoundError as exc:
    if exc.name != "jsonschema":
        raise
    Draft202012Validator = None


@unittest.skipIf(Draft202012Validator is None, "Install jsonschema to test the editor schema")
class InputSchemaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        examples = Path(__file__).resolve().parents[1] / "examples"
        cls.sample = json.loads((examples / "sample.json").read_text(encoding="utf-8"))
        cls.validation = json.loads((examples / "validation.json").read_text(encoding="utf-8"))
        schema = json.loads((examples / cls.sample["$schema"]).read_text(encoding="utf-8"))
        Draft202012Validator.check_schema(schema)
        cls.validator = Draft202012Validator(schema)

    def test_examples_and_minimal_input_are_valid(self):
        self.validator.validate(self.sample)
        self.validator.validate(self.validation)
        self.validator.validate({k: self.sample[k] for k in ("nominal_arm", "observations")})

    def test_invalid_input_is_rejected(self):
        pairs = self.sample["observations"]
        for change in [
            {"parameter_range": {}},
            {"parameter_ranges": {"angle": 0}},
            {"nominal_arm": {**self.sample["nominal_arm"], "distal_length": -1}},
            {"unit": "mm\n"},
            {"observations": pairs[:3]},
            {"observations": [{**pairs[0], "target": [0, 1, 2]}, *pairs[1:]]},
            {"observations": [{**pairs[0], "measured": [True, 1]}, *pairs[1:]]},
            {"validation": []},
            {"validation": [{"target": [1, 2]}]},
        ]:
            with self.subTest(change=change):
                self.assertFalse(self.validator.is_valid({**self.sample, **change}))
