"""A record that carries schema:hasPart is tested against the Manifest profile.

cdifCore does not read schema:hasPart (metadataBuildingBlocks, 2026-12-16): the
property belongs to cdifManifest alone. A record that lists parts and declares
core only would then have its parts tested by nothing, so ConformanceValidate
tests the Manifest profile whenever the content uses it, declared or not.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import ConformanceValidate as cv  # noqa: E402

CORE_2 = "https://w3id.org/cdif/core/2.0"
MANIFEST_2, MANIFEST_11 = "https://w3id.org/cdif/manifest/2.0", "https://w3id.org/cdif/manifest/1.1"

MEMBER = {
    "@id": "https://example.org/member",
    "@type": ["schema:Dataset"],
    "schema:name": "A member",
    "schema:identifier": "member-1",
    "schema:license": {"@id": "https://creativecommons.org/licenses/by/4.0/"},
    "schema:url": {"@id": "https://example.org/member.html"},
}
BUNDLE = {
    "@type": ["schema:DataDownload", "schema:Collection"],
    "schema:name": "Bundle",
    "schema:contentUrl": "https://example.org/bundle.zip",
    "schema:hasPart": [{"@id": "#f1", "@type": ["schema:MediaObject"], "schema:name": "data.csv"}],
}


def record(declared, **extra):
    rec = {
        "@context": {"schema": "http://schema.org/", "dcterms": "http://purl.org/dc/terms/",
                     "dcat": "http://www.w3.org/ns/dcat#"},
        "@id": "https://example.org/rec",
        "@type": ["schema:Dataset"],
        "schema:name": "A record",
        "schema:identifier": "rec-1",
        "schema:dateModified": "2026-12-16",
        "schema:license": {"@id": "https://creativecommons.org/licenses/by/4.0/"},
        "schema:url": {"@id": "https://example.org/rec.html"},
        "schema:subjectOf": {
            "@id": "https://example.org/rec#meta",
            "@type": ["schema:Dataset"],
            "schema:additionalType": [{"@id": "dcat:CatalogRecord"}],
            "schema:about": {"@id": "https://example.org/rec"},
            "dcterms:conformsTo": [{"@id": u} for u in declared],
        },
    }
    rec.update(extra)
    return rec


class NoArtifacts:
    """A resolver with nothing mapped: these tests are about WHICH profiles are tested."""

    def schema(self, uri):
        return None

    def shacl(self, uri):
        return None


def profiles_tested(doc):
    result = cv.run_conformance(doc, NoArtifacts())
    return [(p["uri"], p["declared"]) for p in result["profiles"]]


class WhichProfilesAreTested(unittest.TestCase):

    def test_parts_on_the_dataset_bring_in_manifest(self):
        doc = record([CORE_2], **{"@type": ["schema:Dataset", "schema:Collection"],
                                  "schema:hasPart": [MEMBER]})
        self.assertEqual(profiles_tested(doc), [(CORE_2, True), (MANIFEST_2, False)])

    def test_parts_on_a_distribution_bring_in_manifest(self):
        doc = record([CORE_2], **{"schema:distribution": [BUNDLE]})
        self.assertEqual(profiles_tested(doc), [(CORE_2, True), (MANIFEST_2, False)])

    def test_a_declared_manifest_is_tested_once(self):
        doc = record([CORE_2, MANIFEST_2], **{"schema:distribution": [BUNDLE]})
        self.assertEqual(profiles_tested(doc), [(CORE_2, True), (MANIFEST_2, True)])

    def test_an_older_manifest_claim_counts_as_declared(self):
        doc = record([CORE_2, MANIFEST_11], **{"schema:distribution": [BUNDLE]})
        self.assertEqual(profiles_tested(doc), [(CORE_2, True), (MANIFEST_11, True)])

    def test_no_parts_no_manifest(self):
        self.assertEqual(profiles_tested(record([CORE_2])), [(CORE_2, True)])

    def test_no_declaration_at_all_still_tests_manifest(self):
        doc = record([], **{"schema:distribution": [BUNDLE]})
        self.assertEqual(profiles_tested(doc), [(MANIFEST_2, False)])


@unittest.skipUnless(cv.HAS_PYSHACL, "pyshacl not installed")
class TheManifestRulesRun(unittest.TestCase):
    """With the local artifacts, the undeclared profile is really validated."""

    def test_undeclared_use_is_reported_under_manifest(self):
        doc = record([CORE_2], **{"schema:distribution": [BUNDLE]})
        result = cv.run_conformance(doc, cv.build_resolver("local"), do_schema=False)
        manifest = [p for p in result["profiles"] if p["uri"] == MANIFEST_2][0]
        self.assertFalse(manifest["declared"])
        self.assertEqual(manifest["shacl"]["status"], "failed")
        messages = " ".join(str(e.get("Message") or e.get("message")) for e in manifest["shacl"]["errors"])
        self.assertIn("manifest", messages.lower())


if __name__ == "__main__":
    unittest.main()
