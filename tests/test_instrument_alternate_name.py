"""Tests for schema:alternateName (FrameAndValidate).

Framing collapses a one-element array to a scalar. CDIF 2.0 types
schema:alternateName as an array of strings at every site since 2026-12-14, so
remove_nulls_and_normalize() wraps it wherever it appears. CDIF 1.1 typed it as
an array on a variable, a place, an instrument and an instrument's
schema:hasPart components, and as a string on a Person or Organization;
restore_cdif_1_scalars() puts the string back for a 1.1 record.
"""

import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tools"))

from FrameAndValidate import remove_nulls_and_normalize, restore_cdif_1_scalars


class InstrumentAlternateName(unittest.TestCase):
    def test_instrument_and_components_are_wrapped(self):
        out = remove_nulls_and_normalize({"schema:instrument": {
            "@type": ["schema:Product", "schema:Thing"],
            "schema:name": "ICP-MS",
            "schema:alternateName": "iCAP RQ",
            "schema:hasPart": [{
                "@type": ["schema:Thing"],
                "schema:name": "Autosampler",
                "schema:alternateName": "ASX-560",
            }],
        }})
        instrument = out["schema:instrument"]
        if isinstance(instrument, list):
            instrument = instrument[0]
        self.assertEqual(instrument["schema:alternateName"], ["iCAP RQ"])
        self.assertEqual(instrument["schema:hasPart"][0]["schema:alternateName"], ["ASX-560"])

    AGENT_AND_PART = {
        "schema:publisher": {"@type": ["schema:Organization"], "schema:alternateName": "EX"},
        "schema:creator": {"@type": ["schema:Person"], "schema:alternateName": "J. Doe"},
        "schema:hasPart": [{"@type": ["schema:MediaObject"], "schema:alternateName": "part.csv"}],
    }

    def test_agent_and_manifest_part_are_wrapped(self):
        out = remove_nulls_and_normalize(self.AGENT_AND_PART)
        self.assertEqual(out["schema:publisher"]["schema:alternateName"], ["EX"])
        self.assertEqual(out["schema:creator"]["schema:alternateName"], ["J. Doe"])
        self.assertEqual(out["schema:hasPart"][0]["schema:alternateName"], ["part.csv"])

    def test_cdif_1_agent_and_manifest_part_keep_the_string(self):
        out = restore_cdif_1_scalars(remove_nulls_and_normalize(self.AGENT_AND_PART))
        self.assertEqual(out["schema:publisher"]["schema:alternateName"], "EX")
        self.assertEqual(out["schema:creator"]["schema:alternateName"], "J. Doe")
        self.assertEqual(out["schema:hasPart"][0]["schema:alternateName"], "part.csv")

    def test_cdif_1_instrument_variable_and_place_stay_arrays(self):
        out = restore_cdif_1_scalars(remove_nulls_and_normalize({
            "schema:instrument": {"@type": ["schema:Product", "schema:Thing"],
                                  "schema:alternateName": "iCAP RQ",
                                  "schema:hasPart": [{"@type": ["schema:Thing"],
                                                      "schema:alternateName": "ASX-560"}]},
            "schema:variableMeasured": [{"@type": ["schema:PropertyValue"],
                                         "schema:alternateName": "temp"}],
            "schema:spatialCoverage": [{"@type": ["schema:Place"],
                                        "schema:alternateName": "Socorro Peak"}],
        }))
        instrument = out["schema:instrument"]
        if isinstance(instrument, list):
            instrument = instrument[0]
        self.assertEqual(instrument["schema:alternateName"], ["iCAP RQ"])
        self.assertEqual(instrument["schema:hasPart"][0]["schema:alternateName"], ["ASX-560"])
        self.assertEqual(out["schema:variableMeasured"][0]["schema:alternateName"], ["temp"])
        self.assertEqual(out["schema:spatialCoverage"][0]["schema:alternateName"], ["Socorro Peak"])


class VocabularyValuesAreArrays(unittest.TestCase):
    """Array-only in CDIF 2.0 since mBB #202; one value in CDIF 1.1."""

    TERM = {"@type": ["schema:DefinedTerm"], "schema:name": "OGC:WMS"}
    NAMES = ("schema:serviceType", "oa:motivatedBy", "schema:statType")

    def test_lone_value_is_wrapped(self):
        for name in self.NAMES + ("schema:measurementMethod", "schema:programmingLanguage",
                                  "nde:species", "schema:healthCondition",
                                  "schema:infectiousAgent", "nde:cellType",
                                  "cdifniaid:assayformat"):
            for value in ("text", dict(self.TERM), {"@id": "https://example.org/term"}):
                out = remove_nulls_and_normalize({"@type": ["schema:Thing"], name: value})
                self.assertEqual(out[name], [value], name)

    def test_several_values_are_kept(self):
        out = remove_nulls_and_normalize({"schema:serviceType": ["OGC:WMS", "OGC:WFS"]})
        self.assertEqual(out["schema:serviceType"], ["OGC:WMS", "OGC:WFS"])

    def test_cdif_1_gets_the_single_value_back(self):
        for name in self.NAMES:
            out = restore_cdif_1_scalars(remove_nulls_and_normalize({name: "text"}))
            self.assertEqual(out[name], "text", name)
            both = restore_cdif_1_scalars({name: ["a", "b"]})
            self.assertEqual(both[name], ["a", "b"], name)


class QualityMeasureIsOneValue(unittest.TestCase):
    """dqv:isMeasurementOf names ONE measure, in CDIF 1.1 and 2.0 alike."""

    def test_lone_value_is_not_wrapped(self):
        for value in ("Completeness", {"@type": ["schema:DefinedTerm"], "schema:name": "Completeness"},
                      {"@id": "https://www.w3.org/ns/dqv#Completeness"}):
            out = remove_nulls_and_normalize({"@type": ["dqv:QualityMeasurement"],
                                              "dqv:isMeasurementOf": value})
            self.assertEqual(out["dqv:isMeasurementOf"], value)
            self.assertEqual(restore_cdif_1_scalars(out)["dqv:isMeasurementOf"], value)


if __name__ == "__main__":
    unittest.main()
