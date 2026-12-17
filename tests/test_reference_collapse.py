"""collapse_reference_slots must not throw descriptions away.

Framing embeds the whole target under a reference-only key (schema:result,
cdif:qualifies, ...). It used to be collapsed to a bare {@id} unconditionally,
on the premise that the node is described elsewhere. An activity's schema:result
is often the only place its output is described, so those triples never reached
the schema. Now a copy is collapsed only if an equally complete copy survives.
"""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
from FrameAndValidate import collapse_reference_slots  # noqa: E402

OUT = {"@id": "#out", "@type": ["schema:Dataset"], "schema:name": "Output"}


class CollapseReferenceSlots(unittest.TestCase):
    def test_only_description_is_kept_inline(self):
        doc = {"@id": "#root", "prov:wasGeneratedBy": [{"schema:result": dict(OUT)}]}
        out = collapse_reference_slots(doc)
        self.assertEqual(out["prov:wasGeneratedBy"][0]["schema:result"], OUT)

    def test_described_elsewhere_is_collapsed(self):
        doc = {"@id": "#root", "schema:hasPart": [dict(OUT)],
               "prov:wasGeneratedBy": [{"schema:result": [dict(OUT)]}]}
        out = collapse_reference_slots(doc)
        self.assertEqual(out["prov:wasGeneratedBy"][0]["schema:result"], [{"@id": "#out"}])
        self.assertEqual(out["schema:hasPart"], [OUT])

    def test_second_reference_copy_collapses_against_first(self):
        doc = {"@id": "#root", "prov:wasGeneratedBy": [
            {"schema:result": dict(OUT)}, {"schema:result": dict(OUT)}]}
        out = collapse_reference_slots(doc)
        self.assertEqual(out["prov:wasGeneratedBy"][0]["schema:result"], OUT)
        self.assertEqual(out["prov:wasGeneratedBy"][1]["schema:result"], {"@id": "#out"})

    def test_less_complete_copy_elsewhere_does_not_count(self):
        doc = {"@id": "#root", "schema:hasPart": [{"@id": "#out", "@type": ["schema:Dataset"]}],
               "prov:wasGeneratedBy": [{"schema:result": dict(OUT)}]}
        out = collapse_reference_slots(doc)
        self.assertEqual(out["prov:wasGeneratedBy"][0]["schema:result"], OUT)

    def test_foreign_key_target_is_collapsed(self):
        key = {"@id": "#pk", "@type": ["cdif:PrimaryKey"],
               "cdif:isComposedOf": [{"@type": ["cdi:ComponentPosition"], "cdi:value": 1}]}
        doc = {"@id": "#root", "cdif:has_PrimaryKey": dict(key),
               "cdif:has_ForeignKey": [{"cdif:references_PrimaryKey": dict(key)}]}
        out = collapse_reference_slots(doc)
        self.assertEqual(out["cdif:has_ForeignKey"][0]["cdif:references_PrimaryKey"], {"@id": "#pk"})
        self.assertEqual(out["cdif:has_PrimaryKey"], key)

    def test_instance_variable_link_collapses_but_component_definition_stays(self):
        rv = {"@id": "#rv", "@type": ["cdi:RepresentedVariable"], "schema:name": "t"}
        link = definition = "cdif:isDefinedByRepresentedVariable"
        doc = {"@id": "#root",
               "schema:variableMeasured": [{"@type": ["cdi:InstanceVariable"], link: dict(rv)}],
               "cdif:hasDataStructureComponent": [{"@type": ["cdi:MeasureComponent"], definition: dict(rv)}]}
        out = collapse_reference_slots(doc)
        self.assertEqual(out["schema:variableMeasured"][0][link], {"@id": "#rv"})
        self.assertEqual(out["cdif:hasDataStructureComponent"][0][definition], rv)

    def test_references_is_collapsed_on_a_foreign_key_only(self):
        scheme = {"@id": "#cs", "@type": ["skos:ConceptScheme"], "skos:prefLabel": "S"}
        doc = {"@id": "#root", "schema:hasPart": [dict(scheme)],
               "a": {"@type": ["cdif:ForeignKey"], "cdif:references": dict(scheme)},
               "b": {"@type": ["cdif:EnumerationDomain"], "cdif:references": dict(scheme)}}
        out = collapse_reference_slots(doc)
        self.assertEqual(out["a"]["cdif:references"], {"@id": "#cs"})
        self.assertEqual(out["b"]["cdif:references"], scheme)

    def test_descriptor_entry_variable_is_collapsed_when_defined_in_variable_measured(self):
        var = {"@id": "#hr", "@type": ["schema:PropertyValue", "cdi:InstanceVariable"], "schema:name": "heart_rate"}
        entry = {"@type": ["cdif:DescriptorValueEntry"], "cdif:value": "heart_rate"}
        doc = {"@id": "#root", "schema:variableMeasured": [dict(var)],
               "cdif:takesValuesFrom": [dict(entry, **{"cdif:isDefinedBy": dict(var)})]}
        out = collapse_reference_slots(doc)
        self.assertEqual(out["cdif:takesValuesFrom"][0]["cdif:isDefinedBy"], {"@id": "#hr"})
        self.assertEqual(out["schema:variableMeasured"], [var])

    def test_descriptor_entry_variable_defined_nowhere_else_stays_inline(self):
        var = {"@id": "#hr", "@type": ["cdi:RepresentedVariable"], "schema:name": "heart_rate"}
        doc = {"@id": "#root", "cdif:takesValuesFrom": [
            {"@type": ["cdif:DescriptorValueEntry"], "cdif:value": "heart_rate", "cdif:isDefinedBy": dict(var)}]}
        out = collapse_reference_slots(doc)
        self.assertEqual(out["cdif:takesValuesFrom"][0]["cdif:isDefinedBy"], var)

    def test_reference_to_root_is_collapsed(self):
        doc = {"@id": "#root", "schema:name": "Root",
               "schema:subjectOf": {"@id": "#rec", "schema:about": {"@id": "#root", "schema:name": "Root"}}}
        out = collapse_reference_slots(doc)
        self.assertEqual(out["schema:subjectOf"]["schema:about"], {"@id": "#root"})


if __name__ == "__main__":
    unittest.main()
