"""Tests for schema:encodingFormat (FrameAndValidate).

Framing collapses a one-element array to a scalar. CDIF 2.0 types
schema:encodingFormat as an array of strings at every site since 2026-12-14,
so the array is restored wherever the property appears: on a file, on an
untyped manifest part (as NIAID records give them), on a related link's
EntryPoint target and on an OpenAPI content item. CDIF 1.1 types the last two
as a string, and a record that declares only 1.x profiles gets the string back.
"""

import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tools"))

import json

import FrameAndValidate as FV
from FrameAndValidate import (remove_nulls_and_normalize, declares_only_cdif_1,
                              encoding_format_for_cdif_1)

FRAME = json.loads((REPO / "CDIF-frame-2026.jsonld").read_text(encoding="utf-8"))


def record(*profiles, formats=("application/json",)):
    """A dataset with one related link, declaring the given profile URIs."""
    doc = {
        "@context": {"schema": "http://schema.org/", "dcterms": "http://purl.org/dc/terms/",
                     "dcat": "http://www.w3.org/ns/dcat#"},
        "@id": "https://example.org/dataset",
        "@type": ["schema:Dataset"],
        "schema:name": "Example",
        "schema:relatedLink": [{
            "@type": ["schema:LinkRole"],
            "schema:linkRelationship": "documentation",
            "schema:target": {"@type": ["schema:EntryPoint"],
                              "schema:url": "https://example.org/api",
                              "schema:encodingFormat": list(formats)}}],
        "schema:distribution": [{
            "@type": ["schema:DataDownload"],
            "schema:contentUrl": "https://example.org/data.csv",
            "schema:encodingFormat": ["text/csv"]}],
    }
    if profiles:
        doc["schema:subjectOf"] = {
            "@id": "https://example.org/dataset#record",
            "@type": ["schema:Dataset"],
            "schema:additionalType": [{"@id": "dcat:CatalogRecord"}],
            "schema:about": {"@id": "https://example.org/dataset"},
            "dcterms:conformsTo": [{"@id": u} for u in profiles]}
    return doc


def formats_of(framed):
    link = framed["schema:relatedLink"]
    link = link[0] if isinstance(link, list) else link
    dist = framed["schema:distribution"]
    dist = dist[0] if isinstance(dist, list) else dist
    return link["schema:target"]["schema:encodingFormat"], dist["schema:encodingFormat"]


CORE = "https://w3id.org/cdif/core/"


class EncodingFormatOnParts(unittest.TestCase):
    def test_untyped_part_is_wrapped(self):
        out = remove_nulls_and_normalize({"schema:hasPart": [{
            "schema:name": "Codebook.pdf",
            "schema:url": "https://example.org/codebook.pdf",
            "schema:encodingFormat": "application/pdf",
        }]})
        self.assertEqual(out["schema:hasPart"][0]["schema:encodingFormat"], ["application/pdf"])

    def test_typed_file_still_wrapped(self):
        out = remove_nulls_and_normalize({"schema:distribution": {
            "@type": "schema:DataDownload", "schema:encodingFormat": "text/csv"}})
        dist = out["schema:distribution"]
        dist = dist[0] if isinstance(dist, list) else dist
        self.assertEqual(dist["schema:encodingFormat"], ["text/csv"])

    def test_entry_point_is_wrapped(self):
        """A related link's target: an array in CDIF 2.0, whether framing left a
        string or the array."""
        for value in ("application/json", ["application/json"]):
            out = remove_nulls_and_normalize({"schema:relatedLink": [{
                "schema:target": {"@type": ["schema:EntryPoint"],
                                  "schema:encodingFormat": value}}]})
            self.assertEqual(out["schema:relatedLink"][0]["schema:target"]["schema:encodingFormat"],
                             ["application/json"])

    def test_untyped_content_item_is_wrapped(self):
        """An OpenAPI content item carries no @type and sits under no schema:hasPart."""
        out = remove_nulls_and_normalize({"cdif:content": [
            {"schema:encodingFormat": "application/geo+json"}]})
        self.assertEqual(out["cdif:content"][0]["schema:encodingFormat"], ["application/geo+json"])


class EncodingFormatByVersion(unittest.TestCase):
    def test_which_records_are_cdif_1(self):
        only_1 = declares_only_cdif_1
        self.assertTrue(only_1(record(CORE + "1.1")))
        self.assertTrue(only_1(record(CORE + "1.1", "https://w3id.org/cdif/discovery/1.1")))
        self.assertFalse(only_1(record(CORE + "2.0")))
        # A domain profile keeps its own version number and rides on core/2.0.
        self.assertFalse(only_1(record(CORE + "2.0", "https://w3id.org/cdif/niaid/1.0")))
        # No declaration, or none of CDIF's: treated as current.
        self.assertFalse(only_1(record()))
        self.assertFalse(only_1(record("https://example.org/profile/1.0")))

    def test_declaration_is_read_from_either_document(self):
        """Framing can drop schema:subjectOf, so the source document counts too."""
        self.assertTrue(declares_only_cdif_1(record(CORE + "1.1"), {}))
        self.assertTrue(declares_only_cdif_1({}, record(CORE + "1.1")))

    def test_cdif_1_puts_the_string_back_on_a_link_target_only(self):
        tree = remove_nulls_and_normalize(record(CORE + "1.1"))
        self.assertEqual(formats_of(tree), (["application/json"], ["text/csv"]))
        self.assertEqual(formats_of(encoding_format_for_cdif_1(tree)),
                         ("application/json", ["text/csv"]))

    def test_cdif_1_leaves_manifest_parts_and_several_formats(self):
        tree = {"schema:hasPart": [{"schema:name": "Codebook.pdf",
                                    "schema:encodingFormat": ["application/pdf"]}],
                "schema:target": {"@type": ["schema:EntryPoint"],
                                  "schema:encodingFormat": ["a/b", "c/d"]}}
        out = encoding_format_for_cdif_1(tree)
        self.assertEqual(out["schema:hasPart"][0]["schema:encodingFormat"], ["application/pdf"])
        self.assertEqual(out["schema:target"]["schema:encodingFormat"], ["a/b", "c/d"])

    def test_through_the_frame(self):
        """End to end: the same record, framed, by declared version."""
        cases = {(CORE + "2.0",): ["application/json"],
                 (): ["application/json"],
                 (CORE + "1.1",): "application/json"}
        for profiles, want in cases.items():
            target, download = formats_of(FV.frame_cdif(record(*profiles), FRAME))
            self.assertEqual(target, want, profiles)
            self.assertEqual(download, ["text/csv"], profiles)


if __name__ == "__main__":
    unittest.main()
