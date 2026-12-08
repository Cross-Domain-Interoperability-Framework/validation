"""generate_validation_schema.py must not lose constraints.

The composite profiles keep their properties at the root and their conditionals
in allOf members. The generator once collected only what was inside allOf, so the
framed-tree schemas lost almost every property and every if/then, and accepted
documents the composites reject.

Skipped if jsonschema is unavailable.
"""

import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from generate_validation_schema import generate_validation_schema

try:
    from jsonschema import Draft202012Validator
    HAVE_JSONSCHEMA = True
except ImportError:
    HAVE_JSONSCHEMA = False

SCHEMAS = ["CDIFDiscoverySchema.json", "CDIFDataDescriptionSchema.json",
           "CDIFCompleteSchema.json"]

SOURCE = {
    "type": "object",
    "required": ["a"],
    "properties": {"a": {"type": "string"}, "b": {"type": "string"},
                   "c": {"type": "array"}},
    "allOf": [
        {"required": ["b"]},
        {"if": {"required": ["c"]}, "then": {"required": ["d"]}},
        {"properties": {"a": {"minLength": 2}}},
    ],
}


def generate(source):
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "resolvedSchema.json"
        path.write_text(json.dumps(source), encoding="utf-8")
        return generate_validation_schema(path)


class GenerateValidationSchema(unittest.TestCase):
    def test_root_properties_and_required_are_kept(self):
        result = generate(SOURCE)
        self.assertEqual(result["properties"], SOURCE["properties"])
        self.assertEqual(result["required"], ["a"])

    @unittest.skipUnless(HAVE_JSONSCHEMA, "jsonschema not installed")
    def test_every_constraint_is_enforced(self):
        validator = Draft202012Validator(generate(SOURCE))
        self.assertTrue(validator.is_valid({"a": "ok", "b": "x"}))
        for bad in ({"b": "x"},                           # root required
                    {"a": "ok"},                          # allOf required
                    {"a": "ok", "b": 1},                  # root property
                    {"a": "o", "b": "x"},                 # allOf property
                    {"a": "ok", "b": "x", "c": []}):      # if/then
            self.assertFalse(validator.is_valid(bad), bad)

    @unittest.skipUnless(HAVE_JSONSCHEMA, "jsonschema not installed")
    def test_published_schemas_check_spatial_coverage(self):
        for name in SCHEMAS:
            schema = json.loads((REPO / name).read_text(encoding="utf-8"))
            errors = Draft202012Validator(schema).iter_errors(
                {"schema:spatialCoverage": "somewhere"})
            paths = [list(e.absolute_path) for e in errors]
            self.assertIn(["schema:spatialCoverage"], paths, name)


if __name__ == "__main__":
    unittest.main()
