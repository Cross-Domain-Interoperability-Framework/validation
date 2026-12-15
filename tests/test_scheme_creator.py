"""Tests for schema:creator on a codelist or concept scheme (FrameAndValidate).

Framing collapses a one-element array to a bare object. Since
metadataBuildingBlocks #207 (2026-12-14) a skos:ConceptScheme takes
schema:creator as an array of agents or a JSON-LD @list, as a Dataset does, so
remove_nulls_and_normalize() wraps a lone agent on a scheme as it does on a
Dataset, and leaves the @list form alone.
"""

import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tools"))

from FrameAndValidate import remove_nulls_and_normalize

AGENT = {"@type": ["schema:Organization"], "schema:name": "Example org"}


def scheme(creator):
    return {"@id": "https://example.org/vocab", "@type": ["skos:ConceptScheme"],
            "skos:prefLabel": "Example", "schema:creator": creator}


class SchemeCreator(unittest.TestCase):
    def test_lone_agent_is_wrapped(self):
        out = remove_nulls_and_normalize(scheme(dict(AGENT)))
        self.assertEqual(out["schema:creator"], [AGENT])

    def test_array_is_kept(self):
        out = remove_nulls_and_normalize(scheme([dict(AGENT)]))
        self.assertEqual(out["schema:creator"], [AGENT])

    def test_list_object_is_kept(self):
        out = remove_nulls_and_normalize(scheme({"@list": [dict(AGENT)]}))
        self.assertEqual(out["schema:creator"], {"@list": [AGENT]})

    def test_other_nodes_are_not_wrapped(self):
        out = remove_nulls_and_normalize({"@type": ["schema:CreativeWork"], "schema:creator": dict(AGENT)})
        self.assertEqual(out["schema:creator"], AGENT)


if __name__ == "__main__":
    unittest.main()
