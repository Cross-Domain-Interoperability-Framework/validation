"""A CDIF Access ODRL Offer must survive framing in the form its schemas take.

The Offer is usually described once, under a distribution's odrl:hasPolicy, and
named by @id from schema:conditionsOfAccess. Framing used to break it three ways:
an Offer with one permission (a rule with one constraint) came out as a bare
object instead of an array; a whole second copy was embedded under
schema:conditionsOfAccess, so the rules' generated _:bN labels occurred twice and
were kept, failing the Offer's IRI-only @id; and each rule's odrl:target embedded
the whole distribution.
"""

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
from FrameAndValidate import frame_cdif  # noqa: E402

CONTEXT = {"schema": "http://schema.org/", "dcterms": "http://purl.org/dc/terms/",
           "dcat": "http://www.w3.org/ns/dcat#", "odrl": "http://www.w3.org/ns/odrl/2/",
           "ex": "https://example.org/"}
OFFER_ID = "https://example.org/offer/1"
DIST_ID = "https://example.org/dataset/1/csv"
# How framing writes them: compacted with the record's ex: prefix.
OFFER, DIST = "ex:offer/1", "ex:dataset/1/csv"
# Shaped like the profile frames (cdifCore-frame.jsonld): root embeds always, and so
# do these two slots, which is what puts a second Offer under conditionsOfAccess.
FRAME = {"@context": CONTEXT, "@type": "schema:Dataset", "@embed": "@always",
         "schema:conditionsOfAccess": {"@embed": "@always"},
         "schema:distribution": {"@embed": "@always"}}


def offer():
    return {"@id": OFFER_ID, "@type": ["odrl:Offer"],
            "odrl:profile": {"@id": "https://example.org/profile"},
            "odrl:assigner": {"@id": "https://example.org/repository"},
            "odrl:permission": [{
                "odrl:target": {"@id": DIST_ID},
                "odrl:action": {"@id": "https://example.org/download"},
                "odrl:constraint": [{
                    "@type": ["odrl:Constraint"],
                    "odrl:leftOperand": {"@id": "odrl:spatial"},
                    "odrl:operator": {"@id": "odrl:eq"},
                    "odrl:rightOperand": {"@id": "https://example.org/GBR"}}]}]}


def record(conditions, policy):
    dist = {"@id": DIST_ID, "@type": ["schema:DataDownload"], "schema:name": "CSV",
            "schema:contentUrl": "https://example.org/data.csv"}
    if policy is not None:
        dist["odrl:hasPolicy"] = [policy]
    return {"@context": CONTEXT, "@id": "https://example.org/dataset/1",
            "@type": ["schema:Dataset"], "schema:name": "D",
            "schema:conditionsOfAccess": conditions, "schema:distribution": [dist]}


def blank_ids(o):
    if isinstance(o, dict):
        return ([o["@id"]] if str(o.get("@id", "")).startswith("_:") else []) + \
            [b for v in o.values() for b in blank_ids(v)]
    if isinstance(o, list):
        return [b for x in o for b in blank_ids(x)]
    return []


class OdrlOfferFraming(unittest.TestCase):
    def test_offer_under_has_policy_referenced_from_conditions_of_access(self):
        out = frame_cdif(record(["Prose", {"@id": OFFER_ID}], offer()), FRAME)
        self.assertIn({"@id": OFFER}, out["schema:conditionsOfAccess"])
        policy = out["schema:distribution"][0]["odrl:hasPolicy"]
        self.assertIsInstance(policy, list)
        rules = policy[0]["odrl:permission"]
        self.assertIsInstance(rules, list)
        self.assertIsInstance(rules[0]["odrl:constraint"], list)
        self.assertEqual(rules[0]["odrl:target"], {"@id": DIST})
        self.assertEqual(blank_ids(out), [], json.dumps(out)[:400])

    def test_offer_described_only_in_conditions_of_access_stays_inline(self):
        out = frame_cdif(record([offer()], None), FRAME)
        inline = [c for c in out["schema:conditionsOfAccess"] if isinstance(c, dict)]
        self.assertEqual(len(inline), 1)
        self.assertEqual(inline[0]["@id"], OFFER)
        self.assertIsInstance(inline[0]["odrl:permission"], list)
        self.assertIsInstance(inline[0]["odrl:permission"][0]["odrl:constraint"], list)
        self.assertEqual(blank_ids(out), [])


if __name__ == "__main__":
    unittest.main()
