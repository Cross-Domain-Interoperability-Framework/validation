"""Names and labels after the CDIF 2.0 rename (metadataBuildingBlocks #201).

cdif:name (a string or an array) was replaced by a single-string schema:name, and a
cdif:displayLabel item may be a plain string or a language-tagged value
({"@value", "@language"}). Framing collapses a one-element array to its member, so
remove_nulls_and_normalize() has to wrap a lone label back, whichever kind it is.
cdif:name is still wrapped, for CDIF 1.1 records, whose schemas type it as an array.

The framing test is skipped if pyld is unavailable.
"""

import json
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tools"))

try:
    import FrameAndValidate as FV
    HAVE_PYLD = True
except ImportError:
    HAVE_PYLD = False

EN = {"@value": "Heart rate", "@language": "en"}
FR = {"@value": "Fréquence cardiaque", "@language": "fr"}


@unittest.skipUnless(HAVE_PYLD, "pyld not installed")
class NameAndDisplayLabel(unittest.TestCase):
    def variable(self, **extra):
        return {"@type": ["cdi:RepresentedVariable"], "schema:name": "heart_rate", **extra}

    def test_lone_language_tagged_label_is_wrapped(self):
        out = FV.remove_nulls_and_normalize(self.variable(**{"cdif:displayLabel": dict(EN)}))
        self.assertEqual(out["cdif:displayLabel"], [EN])

    def test_lone_string_label_is_wrapped(self):
        out = FV.remove_nulls_and_normalize(self.variable(**{"cdif:displayLabel": "Heart rate"}))
        self.assertEqual(out["cdif:displayLabel"], ["Heart rate"])

    def test_mixed_labels_are_kept_as_written(self):
        labels = ["Heart rate", dict(FR), dict(EN)]
        out = FV.remove_nulls_and_normalize(self.variable(**{"cdif:displayLabel": list(labels)}))
        self.assertEqual(out["cdif:displayLabel"], labels)

    def test_schema_name_stays_a_string(self):
        out = FV.remove_nulls_and_normalize(self.variable())
        self.assertEqual(out["schema:name"], "heart_rate")

    def test_cdif_name_of_a_1_1_record_is_still_wrapped(self):
        out = FV.remove_nulls_and_normalize(
            {"@type": ["cdi:RepresentedVariable"], "cdif:name": "heart_rate"})
        self.assertEqual(out["cdif:name"], ["heart_rate"])

    def test_labels_survive_framing(self):
        """A lone language-tagged label, a mixed list and two tagged labels on the
        variables of a dataset come out of the frame as arrays with their tags."""
        cases = {"#lone": [dict(EN)], "#mixed": ["Heart rate", dict(FR)], "#two": [dict(EN), dict(FR)]}
        doc = {
            "@context": {"schema": "http://schema.org/", "cdif": "https://w3id.org/cdif/",
                         "cdi": "http://ddialliance.org/Specification/DDI-CDI/1.1/RDF/"},
            "@id": "https://example.org/dataset",
            "@type": ["schema:Dataset"],
            "schema:name": "Example",
            "schema:variableMeasured": [
                {"@id": "https://example.org/dataset" + key,
                 "@type": ["schema:PropertyValue", "cdi:InstanceVariable"],
                 "schema:name": "v" + key[1:], "cdif:displayLabel": labels}
                for key, labels in cases.items()],
        }
        frame = json.loads((REPO / "CDIF-frame-2026.jsonld").read_text(encoding="utf-8"))
        framed = FV.frame_cdif(doc, frame)
        got = {v["@id"].rsplit("#", 1)[-1]: v["cdif:displayLabel"]
               for v in framed["schema:variableMeasured"]}
        key = lambda x: json.dumps(x, sort_keys=True)
        for name, labels in cases.items():
            self.assertEqual(sorted(got[name[1:]], key=key), sorted(labels, key=key), name)


if __name__ == "__main__":
    unittest.main()
