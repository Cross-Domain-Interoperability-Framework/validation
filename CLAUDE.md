# CLAUDE.md - Project Guide for Claude Code

## Project overview

This repository contains validation tools for **CDIF (Cross-Domain Interoperability Framework)** JSON-LD metadata documents describing scientific datasets. Validation uses JSON Schema, SHACL rules, and RO-Crate structural checks.

> **The format converters moved out.** DCAT, DDI, DDI-CDI, Croissant, SOSO and RO-Crate conversion now live in [`Cross-Domain-Interoperability-Framework/converters`](https://github.com/Cross-Domain-Interoperability-Framework/converters) — see that repo for the tools, mappings, and usage. It bundles this repo as a git submodule and imports `detect_conformance.py` from it to derive `conformsTo`.

## Key concepts

- **CDIF** metadata is JSON-LD built on schema.org, DDI-CDI, CSVW, PROV, and DQV vocabularies.
- JSON-LD is a **graph format**; JSON Schema validates **trees**. The **framing** step (via `CDIF-frame-2026.jsonld`) reshapes graphs into trees for schema validation.
- The framed (tree) schemas are split by profile: `CDIFDiscoverySchema.json` (discovery only), `CDIFDataDescriptionSchema.json` (discovery + data description), and `CDIFCompleteSchema.json` (discovery + data description + archive + provenance). The original all-in-one `CDIF-JSONLD-schema-2026.json` is in `archive/`.
- The graph schema (`CDIF-graph-schema-2026.json`) validates **flattened** JSON-LD with `@graph` arrays directly, without framing. Generated from building block source schemas by `generate_graph_schema.py`.
  **It is INDICATIVE, not normative, and that is by design.** The generator does not
  resolve `.yaml` `$ref`s -- it substitutes a permissive `{"type": "object"}`, which as
  of 2026-10-05 leaves **25 permissive subschemas** from four targets
  (`cdifValueDomain`'s two value domains, `cdifStatistics#/$defs/StatisticsCollection`,
  `skosConcept#/$defs/Concept`). Consequence worth remembering: `cdifConceptOrTermOrString`
  routes through that `Concept` ref, so `cdif:physicalDataType` accepts `{"junk": 1}` and
  `{}` here while the block rejects both. **A pass against the graph schema is not
  conformance** -- it is a shape check. Nothing generates it in CI and nothing validates
  against it, so do not treat it as a gate. The generator now prints every substitution at
  the end of a run; if you are tempted to "fix" one, read the plan discussion first -- naive
  resolution grows the artifact 334 KB -> 1.07 MB while INCREASING the stub count.
- **`@type` flexibility**: All framed schema `@type` definitions use `anyOf` to accept either a string or an array. JSON-LD framing compacts single-element arrays to strings; `FrameAndValidate.py` recursively normalizes all `@type` values back to arrays throughout the entire document tree (in `remove_nulls_and_normalize()`).
- **`spdx:Checksum` typing**: All `spdx:checksum` objects must include `"@type": "spdx:Checksum"` (required by both JSON Schema and SHACL `sh:class spdx:Checksum`). The `@type` uses the same `anyOf` pattern (string or array) as other typed nodes.

## Important files

| File | Role |
|------|------|
| `tools/FrameAndValidate.py` | Main validation script: frames JSON-LD then validates against schema. **Normative source** for the per-profile copies shipped in the release repos (profile-core, profile-manifest, …); profile-agnostic (auto-detects the single `*Schema*.json`/`*-frame.jsonld` beside it). When framing produces several candidate roots, `pick_main_entity` selects the **record root** — excluding `schema:hasPart` members and preferring the node whose `schema:subjectOf` carries a `dcat:CatalogRecord` (string or `{"@id"}` IRI form) — so a dataset that packages sub-datasets isn't represented by one of its parts (issue #20; `tests/test_main_entity_selection.py`). Propagate edits with `tools/sync_frameandvalidate.py` — see `tools/README.md` |
| `tools/sync_frameandvalidate.py` | Copies the normative `FrameAndValidate.py` into every sibling release repo with a `DO NOT EDIT` banner + `src-sha256` + read-only flag; verifies each repo's `examples/` don't regress before overwriting (`--apply` to write, `--force`/`--no-verify` to override) |
| `tools/check_w3id_redirects.py` | Guards two version pins that fail silently rather than loudly. (1) Each `w3id.org/cdif/<profile>/<version>/schema` is fetched and the artifact that comes back must declare the version the URI names — a rule left pointing at Pages after a newer minor ships serves the wrong spec and nothing errors. (2) The CDIF book pins its artifact links to release tags, so a patch release leaves them a version behind; the book's source tarball is scanned and each linked repo's pin compared with its newest tag (`STALE`, or `MIXED` when a sweep was only partly applied). `--strict` exits 1. Run weekly by `.github/workflows/check-w3id-redirects.yml` |
| **Format converters** (DCAT, DDI, DDI-CDI, Croissant, SOSO, RO-Crate) | **Moved** to [`Cross-Domain-Interoperability-Framework/converters`](https://github.com/Cross-Domain-Interoperability-Framework/converters). `detect_conformance.py` (this repo) is bundled there as a submodule; the converters import it to derive `conformsTo`. |
| `validate-cdif.bat` | Windows batch wrapper for oXygen XML Editor integration |
| `batch_validate.py` | Batch validation of CDIF metadata files across multiple file groups |
| `ConformanceValidate.py` | Profile-agnostic validator: discovers profiles from the document's `schema:subjectOf/dcterms:conformsTo` (CatalogRecord-tagged) and validates against each profile's schema + SHACL. `--source w3id` (fetch from redirector) or `--source local` (via `conformance-schema-map.json`); single file or directory (batch); engine importable as `run_conformance(...)` |
| `conformance-schema-map.json` | Local URI→schema/SHACL map for `ConformanceValidate.py --source local` |
| `detect_conformance.py` | Content-derived conformance detection: for each CDIF class, a presence SPARQL ASK (what the class introduces beyond its base) gated by a content-SHACL validity check (only `sh:Violation` blocks; warnings/info are advisory). `apply_conformance()` writes detected `cdif:` URIs into `schema:subjectOf/dcterms:conformsTo`, preserving any non-`cdif:` (domain) claims. `--apply`/`--from-source` CLI; importable. `CDIF_CONFORMANCE_FROM_SOURCE=1` (or `--from-source`) reads rules from BB `conformance.json` sidecars via `load_bb_conformance()` instead of the in-code `CONFORMANCE_CLASSES` registry |
| `docs/CDIF-Conformance-Declaration-Convention.md` | Spec for the per-building-block `conformance.json` sidecar (conformsTo URI + presence ASK + content `validityShapes`) consumed by `detect_conformance.py` |
| `docs/conformance-declaration.schema.json` | JSON Schema (`.../conformance-declaration/0.1`) validating the sidecar files |
| `geocodes_harvester.py` | *Moved* to the [`converters`](https://github.com/Cross-Domain-Interoperability-Framework/converters) repo, `harvesters/geocodes_harvester.py` |
| `CDIFDiscoverySchema.json` | JSON Schema for framed (tree) CDIF discovery profile metadata |
| `CDIFCompleteSchema.json` | JSON Schema for framed (tree) CDIF complete profile metadata |
| `CDIFDataDescriptionSchema.json` | JSON Schema for framed (tree) CDIF data description profile metadata |
| `generate_validation_schema.py` | Generates the framed-tree validation schemas from building block profile resolved schemas |
| `CDIF-graph-schema-2026.json` | JSON Schema for flattened JSON-LD graphs (generated) |
| `generate_graph_schema.py` | Generates graph schema from building block source schemas |
| `CDIF-frame-2026.jsonld` | JSON-LD frame for 2026 schema |
| `CDIF-context-2026.jsonld` | JSON-LD context for prefix-free authoring |
| `ddi-cdi/ddi-cdi.schema_normative.json` | Full DDI-CDI normative JSON Schema (395 definitions) |
| `ddi-cdi/cls-InstanceVariable-resolved.json` | Resolved standalone schema for DDI-CDI InstanceVariable |
| `ddi-cdi/cls-InstanceVariable-resolved-README.md` | Documentation for the resolved schema generation |
| `ShaclValidation/generate_shacl_shapes.py` | Generates composite SHACL shapes from building block rules.shacl files |
| `ShaclValidation/generate_shacl_report.py` | Generates markdown SHACL validation reports with severity grouping |
| `ShaclValidation/CDIF-Discovery-Shapes.ttl` | Composite SHACL shapes for CDIFDiscovery profile (generated) |
| `ShaclValidation/CDIF-Complete-Shapes.ttl` | Composite SHACL shapes for CDIFcomplete profile (generated) |
| `ShaclValidation/ShaclJSONLDContext.py` | SHACL validation script |
| `docs/CDIF-Provenance-Building-Blocks-Comparison.md` | Comparison of three provenance activity building blocks (cdifProv, provActivity, ddicdiProv) |

## Common commands

```bash
# Validate a CDIF document
python tools/FrameAndValidate.py path/to/metadata.jsonld -v --schema CDIFDiscoverySchema.json --frame CDIF-frame-2026.jsonld

# Frame and save output for debugging
python tools/FrameAndValidate.py path/to/metadata.jsonld -o framed.json --frame CDIF-frame-2026.jsonld

# Frame, then detect CDIF profiles from the SOURCE content and write them into subjectOf/conformsTo
# (detection reads the source, not the framed result -- framing drops evidence below
#  schema:distribution, and detecting from it narrowed what --conformance wrote)
python tools/FrameAndValidate.py path/to/metadata.jsonld --frame CDIF-frame-2026.jsonld --conformance -o framed.json

# Flatten a nested CDIF document into the @graph form (inverse of framing)
python tools/FlattenCDIF.py path/to/metadata.jsonld -o flattened.json

# Propagate the normative FrameAndValidate.py to the release repos (dry-run, then apply)
python tools/sync_frameandvalidate.py
python tools/sync_frameandvalidate.py --apply

# Convert CDIF to/from other formats (RO-Crate, Croissant, DCAT, DDI, SOSO):
# see the converters repo -- https://github.com/Cross-Domain-Interoperability-Framework/converters

# SHACL validation (discovery profile)
python ShaclValidation/ShaclJSONLDContext.py metadata.jsonld ShaclValidation/CDIF-Discovery-Shapes.ttl

# SHACL validation (complete profile)
python ShaclValidation/ShaclJSONLDContext.py metadata.jsonld ShaclValidation/CDIF-Complete-Shapes.ttl

# Generate a markdown SHACL validation report
python ShaclValidation/generate_shacl_report.py metadata.jsonld ShaclValidation/CDIF-Complete-Shapes.ttl -o report.md

# Batch validate all file groups (testJSONMetadata=77, cdifbook=10, cdifProfiles=5; 92 total)
python batch_validate.py
# Fetch cdifbook/cdifProfiles artifacts from GitHub instead of local clones (cached in _remote_cache/)
CDIF_BATCH_SOURCE=github python batch_validate.py

# Detect a document's actual conformance from its content (vs. its declared conformsTo)
python detect_conformance.py path/to/metadata.jsonld          # report
python detect_conformance.py path/to/metadata.jsonld --apply  # rewrite conformsTo in place
python detect_conformance.py path/to/metadata.jsonld --from-source  # use BB conformance.json sidecars

# Windows batch (for oXygen)
validate-cdif.bat path/to/metadata.jsonld

# Regenerate the flattened graph schema from building block sources
python generate_graph_schema.py
# Or with explicit paths:
python generate_graph_schema.py --bb-dir /path/to/_sources --output CDIF-graph-schema-2026.json

# Regenerate composite SHACL shapes (discovery profile, default)
python ShaclValidation/generate_shacl_shapes.py --profile discovery
# Regenerate composite SHACL shapes (complete profile)
python ShaclValidation/generate_shacl_shapes.py --profile complete
# Or with explicit paths:
python ShaclValidation/generate_shacl_shapes.py --bb-dir /path/to/_sources --output ShaclValidation/CDIF-Discovery-Shapes.ttl
```

## Dependencies

```bash
pip install PyLD jsonschema rdflib pyshacl
```

(The format converters and their extra dependencies live in the
[`converters`](https://github.com/Cross-Domain-Interoperability-Framework/converters)
repo.)

## Flattened graph schema (generate_graph_schema.py)

`generate_graph_schema.py` reads CDIF building block source schemas and generates a single self-contained JSON Schema (`CDIF-graph-schema-2026.json`) that validates flattened JSON-LD graphs. This is the graph-based counterpart to the framed tree schema.

**Building block source location**: Auto-detected from `USGIN/metadataBuildingBlocks/_sources/` or `smrgeoinfo/OCGbuildingBlockTest/_sources/`. Override with `--bb-dir` or `CDIF_BB_DIR` env var.

**Schema structure**:
- Root: dispatches objects, arrays, or `{@context, @graph}` documents
- `root-object`: nested if/then/else chain dispatching by `@type` (24 type branches, most specific first)
- `root-graph`: validates `@context` prefixes + `@graph` array of nodes
- `id-reference`: shared `{@id: string}` definition for cross-node references
- 24 type definitions: `type-Dataset`, `type-Person`, `type-Organization`, `type-HowTo`, `type-Claim`, etc.

**Key transformations from source schemas**:
1. External `$ref`s between building blocks resolved to `#/$defs/type-X` references
2. Properties referencing other building block types get `anyOf [type-ref, id-reference]` alternatives
3. `@type` modified for dispatch disambiguation (e.g., cdifCatalogRecord becomes `dcat:CatalogRecord`, identifier adds `cdi:Identifier`)
4. `@context` stripped from non-root types (goes on root-graph wrapper only)
5. Composite types assembled: type-Dataset merges mandatory + optional, type-StructuredDataSet/TabularTextDataSet compose dataDownload + CDI extensions
6. type-Activity built from cdifProv building block (extended provenance with schema.org Action properties), requiring multi-typed `@type: ["schema:Action", "prov:Activity"]`, merging base generatedBy properties (`prov:used`) with extended properties (`schema:agent`, `schema:actionProcess`, etc.). Instruments are nested within `prov:used` items via `schema:instrument` sub-key (instruments are `prov:Entity` subclasses).

**Type dispatch order** (most specific first): `cdi:StructuredDataSet`, `cdi:TabularTextDataSet`, `cdi:InstanceVariable`, `cdi:Identifier`, `dcat:CatalogRecord`, `schema:Dataset`, `schema:Person`, `schema:Organization`, `schema:PropertyValue`, `schema:DefinedTerm`, `schema:CreativeWork`, `schema:DataDownload`, `schema:MediaObject`, `schema:WebAPI`, `schema:Action`, `schema:HowTo`, `schema:Place`, `time:ProperInterval`, `schema:MonetaryGrant`, `schema:Role`, `prov:Activity`, `dqv:QualityMeasurement`, `schema:Claim`.

## Composite SHACL shapes (ShaclValidation/generate_shacl_shapes.py)

`ShaclValidation/generate_shacl_shapes.py` reads CDIF building block `rules.shacl` files and merges them into a single composite Turtle file. Supports two profiles via `--profile`:

- **discovery** (default) → `ShaclValidation/CDIF-Discovery-Shapes.ttl` — 64 shapes for the CDIFDiscovery profile
- **complete** → `ShaclValidation/CDIF-Complete-Shapes.ttl` — 76 shapes for the CDIFcomplete profile (discovery + data description + provenance)

**Building block source location**: Same auto-detection as `generate_graph_schema.py` — tries `BuildingBlockSubmodule/_sources/`, `../metadataBuildingBlocks/_sources/`, OneDrive paths. Override with `--bb-dir` or `CDIF_BB_DIR` env var.

**Discovery building blocks included** (22 rule sets, 21 unique after deduplication):
- Sub-building blocks: identifier, person, organization, definedTerm, dataDownload, webAPI, spatialExtent, temporalExtent, variableMeasured, funder, agentInRole, additionalProperty, labeledLink, action, generatedBy, derivedFrom, qualityMeasure
- CDIF composites: cdifCatalogRecord
- CDIF aggregates: cdifMandatory, cdifOptional
- Profile level: CDIFDiscovery

**Complete profile additions**: cdifProv, provActivity, cdifVariableMeasured, cdifPhysicalMapping, cdifDataCube, cdifTabularData, CDIFDataDescription, CDIFcomplete.

**SOSO namespace-check shapes**: The cdifMandatory rules include 3 shapes from SOSO (Science on Schema.org) that detect incorrect schema.org namespace variants (`https://` instead of `http://`, missing trailing slash). These use the `soso:` prefix (`http://science-on-schema.org/1.2.3/validation/shacl#`).

**Conflict resolution**: When the same named shape URI (e.g., `cdifd:CDIFDefinedTermShape`) appears in multiple files, the script uses priority ordering — sub-building blocks (most specific) win over composites, which win over aggregates, which win over profile-level copies. Conflicts are logged with `--verbose`.

**Key conflicts resolved**:
- `cdifd:CDIFDefinedTermShape` — definedTerm (SPARQLTarget) wins over spatialExtent and agentInRole (targetClass copies)
- `cdifd:nameProperty` — person version wins over organization and cdifMandatory copies
- `cdifd:CDIFCatalogRecordShape` — cdifCatalogRecord wins over cdifMandatory and CDIFDiscovery copies
- `cdifd:CDIFDatasetMandatoryShape` — cdifMandatory wins over CDIFDiscovery profile copy

**Adding new building blocks**: Add the building block path to `CDIF_DISCOVERY_BLOCKS` (or `CDIF_COMPLETE_BLOCKS` for complete profile) in `ShaclValidation/generate_shacl_shapes.py`, then rerun the script.

## SHACL validation report (ShaclValidation/generate_shacl_report.py)

`ShaclValidation/generate_shacl_report.py` runs pyshacl validation and produces a structured markdown report. Issues are grouped by severity (Violation → Warning → Info), then by message. Each issue shows the focus node with its `@type` and `schema:name` for context.

```bash
# Generate report to file
python ShaclValidation/generate_shacl_report.py metadata.jsonld ShaclValidation/CDIF-Complete-Shapes.ttl -o report.md

# Print report to stdout
python ShaclValidation/generate_shacl_report.py metadata.jsonld ShaclValidation/CDIF-Discovery-Shapes.ttl

# Named arguments
python ShaclValidation/generate_shacl_report.py -d metadata.jsonld -s ShaclValidation/CDIF-Complete-Shapes.ttl -o report.md -v
```

**Report structure**:
- Header with date, file paths, triple counts, conformance status, total issues
- Summary table by severity
- Detail sections for each severity level, with issues grouped by message and each showing the focus node description and constraint path

## DDI-CDI resolved schema

The `ddi-cdi/cls-InstanceVariable-resolved.json` was generated from `ddi-cdi/ddi-cdi.schema_normative.json` with these transformations:

1. Remove `_OF_` reverse relationship properties (767 removed; use JSON-LD `@reverse` instead)
2. Remove `catalogDetails` property and `dt-CatalogDetails` type from all classes
3. Omit `cls-DataPoint`, `cls-Datum`, `cls-RepresentedVariable` (simplified to IRI references)
4. Inline XSD primitive types (`xsd:string`, `xsd:integer`, `xsd:boolean`, `xsd:date`, `xsd:anyURI`, `xsd:language`)
5. Normalize `if/then/else` array patterns to `anyOf`
6. Definitions used >3 times go in `$defs`; others inlined; circular refs marked with `"$comment": "circular-ref"`

The DDI-CDI schema has pervasive circular dependencies (293 of 395 definitions). Removing reverse properties eliminates ~60%; the remaining ~123 are forward compositional cycles inherent to the data model.

## Extending the CDIF schema

When adding new properties:

1. Add to `CDIFCompleteSchema.json` (and `CDIFDiscoverySchema.json` if applicable) in appropriate `$defs` section
2. Add framing instructions to `CDIF-frame-2026.jsonld`
3. Add term mapping to `CDIF-context-2026.jsonld` (for prefix-free authoring)
4. If property should be array, add to `ARRAY_PROPERTIES` in `tools/FrameAndValidate.py` (the normative source — then run `tools/sync_frameandvalidate.py --apply` to propagate)
5. Update SHACL shapes if semantic constraints needed

## JSON-LD frame structure (CDIF-frame-2026.jsonld)

The frame reshapes flattened JSON-LD graphs into nested trees rooted at `schema:Dataset`. Most top-level properties use simple `"@embed": "@always"` directives. The `prov:wasGeneratedBy` section is the most complex, embedding the full activity structure:

- **`prov:used`** -- embeds items, including the `schema:instrument` sub-key pattern (with `schema:identifier`, `schema:additionalProperty`, and `schema:hasPart` for hierarchical instruments)
- **`schema:agent`** -- embeds with `schema:identifier`, `schema:contactPoint`, `schema:affiliation`
- **`schema:participant`** -- embeds with `schema:contributor`
- **`schema:instrument`** -- top-level embed for backward compatibility with older examples
- **`schema:actionProcess`** -- embeds with `schema:step` for HowTo methodology
- **`schema:location`**, **`schema:object`**, **`schema:result`**, **`schema:identifier`**, **`schema:additionalProperty`** -- simple embeds
- **`prov:generated`**, **`prov:wasAssociatedWith`** (with identifier/contactPoint/affiliation), **`prov:atLocation`**, **`prov:wasInformedBy`** -- PROV-O property embeds for provActivity building block

Other notable frame sections: `schema:distribution` embeds `schema:hasPart` for archive sub-files with physical mappings, `schema:creator`/`schema:contributor` embed affiliations and identifiers, and `schema:subjectOf` filters on `@type: schema:Dataset` for metadata-about-metadata records.

## Format converters (moved)

CDIF↔RO-Crate, Croissant, DCAT, DDI/DDI-CDI and SOSO conversion now lives in the
[`converters`](https://github.com/Cross-Domain-Interoperability-Framework/converters)
repo (RO-Crate 1.2 conversion + structural/SHACL validation, Croissant 1.1, DCAT,
the DDI family, and SOSO). That repo bundles this one as a git submodule and imports
`detect_conformance.py` (below) from it to derive `conformsTo`. See its README and
per-format docs for pipelines, mappings and usage.

## Test documents

- `MetadataExamples/` - Sample CDIF metadata files
  - `cdifComplete-example.json` -- Copy of the `cdifComplete` building-block composite example; declares a `cdif:` prefix in its `@context` and full conformance set (core/discovery/data_description/manifest/provenance/data_structure). Regression fixture for the `FrameAndValidate` fix that re-expands compacted `cdif:` `@id` values (e.g. `cdif:data_description/1.1` → `https://w3id.org/cdif/data_description/1.1`) so framed conformsTo matches the schema's expanded-URI `const`. Frames + validates against `CDIFCompleteSchema.json`.
  - `nwis-water-quality-longdata.json` -- NWIS water quality long data example using `cdi:LongDataSet` with 20 CSV column variables (`cdif:role`: `Descriptor`, `ReferenceVariable`, `Dimension`, `Attribute`) and 5 `Measure` domain variables. Declares conformance to `core/1.1`, `discovery/1.1`, `data_description/1.1`, `data_structure/1.1`. Validates against the (regenerated) graph schema `CDIF-graph-schema-2026.json`. The detailed LongDataStructure component cardinality (exactly one Identifier/VariableDescriptor/VariableValue component) is defined in the `cdifDataStructure` profile (`data_structure/1.1`), enforced there in both JSON Schema (`minContains`/`maxContains`) and SHACL.
  - `prov-ocean-temp-example.json` -- Extended provenance example demonstrating `cdifProv` building block features: action chaining (QC activity → compilation activity via `schema:object`/`schema:result`), multi-typed activities (`["schema:Action", "prov:Activity"]`), agents with Role wrappers, inline `schema:HowTo` methodology via `schema:actionProcess` with 3 steps, diverse instruments (DefinedTerm, CreativeWork, strings), facility location (WHOI -- `schema:location` is where the activity was performed, not spatial coverage of the data), and backward-compatible `prov:used`.
- `BuildingBlockSubmodule/_sources/cdifProperties/cdifProv/exampleCdifProv.json` -- Single-node building block example: soil chemistry analysis activity (`["schema:Action", "prov:Activity"]`) with agent (Person with ORCID), `prov:used` array containing instrument wrapper (`schema:instrument` sub-key with DefinedTerm ICP-MS, `schema:alternateName` for specific model, `schema:additionalProperty` detection limit), vocab URI, sample description string, and CreativeWork EPA Method 6200. Action chaining (`schema:object`/`schema:result`), `schema:actionProcess` HowTo with 2 steps, facility location (Nevada Bureau of Mines), and temporal bounds. Companion `rules.shacl` provides SHACL validation shapes.
- `BuildingBlockSubmodule/_sources/ddiProperties/ddicdiProv/exampleDdicdiProv.json` -- Multi-node `@graph` document: same soil chemistry analysis scenario expressed in DDI-CDI vocabulary. Contains 8 graph nodes: `cdi:Activity` with `entityUsed`/`entityProduced` References and `has_Step` refs, 2 `cdi:Step` nodes with `script` (CommandCode/CommandFile) and `receives`/`produces` Parameter refs, 3 `cdi:Parameter` nodes with `entityBound` References, `cdi:ProcessingAgent` with ORCID identifier and `performs`/`operatesOn` links, `cdi:ProductionEnvironment` for the lab facility. Companion `rules.shacl` provides SHACL validation shapes.
- `BuildingBlockSubmodule/_sources/provProperties/provActivity/exampleProvActivity.json` -- Single-node building block example: same soil chemistry analysis scenario expressed in PROV-O vocabulary. `@type: ["prov:Activity"]` (single-typed, no `schema:Action`), `prov:used` array containing instrument wrapper (`schema:instrument` sub-key with DefinedTerm ICP-MS), vocab URI, sample description string, and CreativeWork EPA Method 6200. `prov:generated` output reference, `prov:wasAssociatedWith` agent (Person with ORCID), `prov:wasInformedBy` activity chain, `prov:startedAtTime`/`prov:endedAtTime` temporal bounds, `prov:atLocation` facility (Nevada Bureau of Mines), `schema:actionStatus`, `schema:actionProcess` HowTo with 2 steps. Companion `rules.shacl` provides SHACL validation shapes.
- `testJSONMetadata/` - 77 ADA metadata test files. The `schema:subjectOf` catalog record uses `@type: ["schema:Dataset"]` with `schema:additionalType: ["dcat:CatalogRecord"]` (updated from the previous `@type: "dcat:CatalogRecord"` pattern). Context includes `dcat`, `xas`, and `nxs` prefixes.
- `../integrationPublic/exampleMetadata/CDIF2026/` - 2026 schema examples
- `../integrationPublic/LongData/` - Long data CSV and older (pre-2026) long data metadata examples

## Current validation status

`batch_validate.py` runs both JSON Schema and SHACL validation across 92 files (77 testJSONMetadata + 10 cdifbook + 5 cdifProfiles; the `adaProfiles` group was dropped in the building-block restructure). The `cdifbook`/`cdifProfiles` groups resolve from sibling GitHub repos — local clones by default, or HTTPS-fetched artifacts (cached in `_remote_cache/`) with `CDIF_BATCH_SOURCE=github`. Output distinguishes SHACL severity levels: violations (structural failures), warnings (recommended properties), and info (suggestions).

- **JSON Schema**: 92/92 pass (77/77 testJSONMetadata against the Discovery schema — the only framed-tree schema among their declared profiles; 10/10 cdifbook; 5/5 composite-profile examples)
- **SHACL**: **89/92 clean** — `testJSONMetadata` 77/77 and `cdifbook` 10/10 are clean; only 3 `cdifProfiles` building-block examples (`exampleCDIFDiscovery`, `exampleCDIFDataDescription`, `exampleCDIFDataStructureComplete`) carry non-lint violations (sibling-repo examples, out of the OHDSI scope). Getting there took three coordinated fixes for the **IRI-lint** shapes (`AdditionalTypeUriShouldBeIRIShape` / `PropertyIDUriShouldBeIRIShape` — a `schema:additionalType`/`schema:propertyID` value shaped like a URI/CURIE, `^[A-Za-z][A-Za-z0-9+.\-]*:[^\s"]+$`, must be an `{"@id":…}` IRI, not a string; free labels like `MaterialSample` stay valid):
  - **corpus:** `testJSONMetadata` `schema:additionalType` (NeXus `nxs:` CURIEs) and `schema:propertyID` (identifier scheme URIs) normalized to `{"@id":…}`.
  - **building-block shapes:** the `propertyID` IRI form conflicted with `resourceIdentifierProperty`, which required the identifier's `schema:propertyID` to be `xsd:string`. Fixed in `metadataBuildingBlocks` (cdifCore + xasDocument `rules.shacl`) to accept `xsd:string` **or** an IRI.
  - **shape regeneration:** the four intermediate profile shapes (`CDIF-DataDescription`/`DataStructure`/`Provenance`/`Manifest-Shapes.ttl`) had drifted stale (2026-06) because the `update-validation-schemas` CI workflow regenerated only `CDIF-Discovery`/`CDIF-Complete-Shapes.ttl`; they were regenerated by hand to propagate the lint + fix, and **the CI workflow (metadataBuildingBlocks `.github/workflows/update-validation-schemas.yml`) was updated to regenerate all six profile shapes**, so they no longer drift.

**SHACL severity rationale**: Properties that are optional in JSON Schema (`schema:name` on activities, `cdif:physicalDataType` on InstanceVariable) are set to `sh:Warning` in SHACL for consistency. Only structurally required properties (e.g., `prov:used` on activities) use `sh:Violation`.

**SHACL shape authority**: `cdifOptional/rules.shacl` is the authoritative source for `keywordsNoCommaTest` (accepts string, DefinedTerm, or IRI) and `relatedResourceProperty` (accepts string, DefinedTerm, or IRI for `schema:linkRelationship`). These shapes propagate via conflict resolution in `ShaclValidation/generate_shacl_shapes.py` (cdifOptional wins over CDIFDiscovery profile copies). `additionalProperty/rules.shacl` allows any datatype for `schema:value` (not just `xsd:string`).

## Content-derived conformance detection (detect_conformance.py)

`detect_conformance.py` answers "which profiles does this document *actually* conform to?" from the document's **content**, independent of whatever it declares, in **two stages**. **Stage 1** — `detect_cdif_conformance()` (renamed from `detect_conformance()`, which is kept as a deprecated alias) — handles the six CDIF modules. **Stage 2** — `detect_domain_conformance(doc, prior_uris, bb_dir, manage_prefix=…)` — handles domain profiles (geochemProduct → adaProduct → technique) that layer on stage 1: it resolves a `requires` dependency chain to a fixpoint, picks the most specific member of an `exclusiveGroup` by `priority` (equal priority = a reported tie, never guessed), manages the `https://w3id.org/geochem/metadata/profiles/` namespace, and **reports withheld classes** (presence held but `requires` unmet or validity failed) rather than silently declaring less. The sidecar format carries these as the 0.2 fields `requires`/`exclusiveGroup`/`priority`. Each managed class has two base rules:

1. **presence** — a SPARQL `ASK` for the elements the class *introduces beyond its base*. E.g. data_description is marked by `schema:variableMeasured` whose values are `cdi:InstanceVariable` (a plain `PropertyValue` is discovery-level); provenance is marked by a dual-typed `prov:Activity`+`schema:Action` carrying properties beyond `prov:used` (a bare `prov:Activity` with only `prov:used` is already core-level). Core, the base, is marked by every property `cdifCore/schema.yaml` requires that RDF can show: an IRI `schema:Dataset` (not the catalog record) with `name`, `identifier`, `dateModified`, `license` or `conditionsOfAccess`, `url` or `distribution` (a landing page when a bundle distribution has no `contentUrl`), and a `subjectOf` catalog record with its `@id`, `@type`, `additionalType dcat:CatalogRecord` and `about`; not the record's `dcterms:conformsTo`, the claim detection is compared with, and not `@context`, which is JSON syntax.
2. **validity gate** — the class's *content* SHACL (`cdifDataType/<block>/rules.shacl`), where only `sh:Violation` blocks the declaration; `sh:Warning`/`sh:Info` are advisory. A class is declared **iff** presence holds **and** (no validity shapes, or the shapes conform). Some classes (core, discovery, manifest) are presence-only (`validityShapes: null`).

Profile-level `rules.shacl` is **not** the gate: it is circular (it presupposes the profile is already declared). The `cdifDataType` content shapes are the correct, non-circular validity check.

`apply_conformance(doc, uris)` rewrites `schema:subjectOf/dcterms:conformsTo` to the detected `cdif:` URIs **while preserving any claim outside the `https://w3id.org/cdif/` namespace** (e.g. `ada:profile/...` domain profiles). It is imported by every `format → CDIF` converter in the [`converters`](https://github.com/Cross-Domain-Interoperability-Framework/converters) repo — `ConvertFromSOSO.py`, `ConvertFromCroissant.py`, `dcat_to_cdif.py`, the DDI converters (each with a `--static-conformance` opt-out) — via the submodule, and by `amds-ldeo`'s `ada_json_loader.py` (post-build hook, preserving each record's domain profile).

**Versions — 2.0 declared, 1.1 still valid.** CDIF moved its profiles from 1.1 to 2.0 (metadataBuildingBlocks d27f362, 2026-11-15). The registry's `uri` is the 2.0 URI and each class lists the URIs it `replaces` (1.1, 1.0); `current_uri()` maps any of them to the class. Detection and `apply_conformance()` write 2.0. A record still declaring 1.1 is **not** an over-claim: `conformance_consistency()` (ConformanceValidate.py) and FrameAndValidate's check compare by class and list the old URI under `outdated`. Validation of a 1.1 claim uses the 1.1 release schemas: with `--source w3id` (default) `core/1.1` resolves to the published release and `core/2.0` to the `updates` branch. `--source local` maps every version to this repo's artifacts, which track the building blocks (2.0). `testJSONMetadata/` stays at 1.1 on purpose, as the 1.1 regression corpus. `tests/test_conformance_versions.py`.

**Rule source — two modes.** By default the rules live in the in-code `CONFORMANCE_CLASSES` registry. With `CDIF_CONFORMANCE_FROM_SOURCE=1` (or `--from-source`), `load_bb_conformance()` globs `**/conformance.json` sidecars from the building blocks tree and uses those instead. The sidecars (in `metadataBuildingBlocks/_sources/profiles/cdifProfile/<name>/conformance.json`) declare `conformsTo` + `presence` + `validityShapes`, and mirror the registry exactly. This is the migration path toward each building block owning its own conformance declaration rather than the validation repo hardcoding it. See `docs/CDIF-Conformance-Declaration-Convention.md` and `docs/conformance-declaration.schema.json`.

## Known issues

### `schema:actionProcess` -- in schema.org but not in the RDF export

The property `schema:actionProcess` (domain: `schema:Action`, range: `schema:HowTo`) was added to schema.org via [PR #3692](https://github.com/schemaorg/schemaorg/issues/3692), merged 2024-10-22. It is listed on the [schema.org website](https://schema.org/actionProcess) as of V29.4, but has **not yet appeared** in the downloadable RDF vocabulary files ([schemaorg-current-https.jsonld](https://schema.org/version/latest/schemaorg-current-https.jsonld) and the `-all-` variant). This is a lag in the RDF export, not a missing property.

The [ODIS provenance recommendations](https://github.com/iodepo/odis-arch/blob/414-update-provenance-recommendations/book/thematics/provenance/common-provenance-cases.md) use `actionProcess` to link Actions to HowTo methodologies with ordered HowToStep arrays.

### `prov:wasGeneratedBy` has no schema.org equivalent

There is no schema.org property that maps to `prov:wasGeneratedBy` (linking an Entity to the Activity that produced it). Schema.org has `schema:result` (Action→Entity, forward direction) but nothing in the reverse direction. CDIF retains `prov:wasGeneratedBy` from PROV-O for this purpose.

**CDIF provenance chain pattern**: `Dataset --prov:wasGeneratedBy--> {"@type": ["schema:Action", "prov:Activity"]} --schema:actionProcess--> schema:HowTo`. Activity nodes are multi-typed to get both PROV linkage and schema.org Action properties (`agent`, `object`, `result`, `startTime`, `endTime`, `actionStatus`, `location`, `participant`). Instruments are nested within `prov:used` items via a `schema:instrument` sub-key, since instruments are `prov:Entity` subclasses that are "used" by an activity.

## Provenance building blocks comparison

`docs/CDIF-Provenance-Building-Blocks-Comparison.md` documents and compares the three building blocks for describing activities (the value of `prov:wasGeneratedBy`):

- **cdifProv** (schema.org-first) -- dual-typed `["schema:Action", "prov:Activity"]`, uses schema.org properties (`agent`, `object`, `result`, `startTime`, `location`, `actionProcess`). Primary CDIF recommendation, aligned with [ODIS provenance recommendations](https://github.com/iodepo/odis-arch/blob/414-update-provenance-recommendations/book/thematics/provenance/common-provenance-cases.md).
- **provActivity** (PROV-O-first) -- single-typed `["prov:Activity"]`, uses PROV-O properties (`wasAssociatedWith`, `generated`, `startedAtTime`, `atLocation`, `wasInformedBy`) with schema.org fallbacks for gaps.
- **ddicdiProv** (DDI-CDI native) -- `cdi:Activity` with separate graph nodes for Steps, Parameters, ProcessingAgent, ProductionEnvironment. Multi-node `@graph` serialization.

The comparison includes property mappings, benefits/challenges, usage recommendations, and links to resolved schemas and examples on GitHub. All three share a common soil chemistry analysis scenario for direct comparison.

## ddicdiProv building block (DDI-CDI native provenance)

Located at `BuildingBlockSubmodule/_sources/ddiProperties/ddicdiProv/`. Implements the same provenance concepts as `cdifProv` (activities, agents, inputs/outputs, steps, instruments) but using **DDI-CDI vocabulary** natively, for communities already using that standard. Based on the BBeuster EU-SoGreen-Prov example pattern.

**Files:**

| File | Role |
|------|------|
| `bblock.json` | Building block metadata |
| `schema.yaml` | YAML schema source (human-editable) |
| `ddicdiProvSchema.json` | JSON Schema (Draft 2020-12) |
| `resolvedSchema.json` | Fully resolved schema (all `$ref` inlined, circular refs marked with `$comment`) |
| `rules.shacl` | SHACL validation shapes (Activity, Step, ProcessingAgent) |
| `exampleDdicdiProv.json` | Example `@graph` document (soil chemistry scenario) |
| `examples.yaml` | Example reference metadata |

**Key differences from cdifProv:**

| Aspect | cdifProv | ddicdiProv |
|--------|----------|------------|
| Activity type | `["schema:Action", "prov:Activity"]` | `cdi:Activity` |
| Inputs/outputs | `prov:used`, `schema:result` | `cdi:entityUsed`, `cdi:entityProduced` (References) |
| Agent | `schema:agent` (inline Person/Org) | Separate `cdi:ProcessingAgent` node with `cdi:performs` |
| Methodology | `schema:actionProcess` → HowTo/Steps | `cdi:has_Step` → separate Step nodes with `cdi:script` (CommandCode) |
| Data flow | Not explicit | `cdi:receives`/`cdi:produces` → Parameter nodes |
| Temporal bounds | `schema:startTime`/`endTime` | Not expressible (DDI-CDI gap) |
| Location | `schema:location` | Not expressible (DDI-CDI gap) |
| Status | `schema:actionStatus` | Not expressible (DDI-CDI gap) |
| Serialization | Single-node tree | Multi-node `@graph` document |

**Schema `$defs`** (15 definitions): `id-reference`, `ObjectName`, `LabelForDisplay`, `LanguageString`, `Identifier`, `InternationalRegistrationDataIdentifier`, `NonDdiIdentifier`, `Reference`, `Step`, `CommandCode`, `Command`, `CommandFile`, `ControlledVocabularyEntry`, `Parameter`, `ProcessingAgent`, `ProductionEnvironment`.

**Schema pattern for graph links**: Properties referencing other graph nodes use `anyOf [inline-typed-object, id-reference]` -- e.g., `cdi:has_Step` accepts either an inline Step object or an `{"@id": "..."}` reference. Self-referencing properties (`cdi:hasSubActivity`, `cdi:performs`) use `$ref: "#"` to point back to the root Activity schema.

**DDI-CDI provenance chain pattern**: `Dataset --prov:wasGeneratedBy--> cdi:Activity --cdi:has_Step--> cdi:Step --cdi:receives/cdi:produces--> cdi:Parameter`. Agent linkage is inverted: `cdi:ProcessingAgent --cdi:performs--> cdi:Activity`.

## provActivity building block (PROV-O native provenance)

Located at `BuildingBlockSubmodule/_sources/provProperties/provActivity/`. Implements the same provenance concepts as `cdifProv` and `ddicdiProv` (activities, agents, inputs/outputs, methodology, temporal bounds) but using **W3C PROV-O vocabulary** as the primary vocabulary, with schema.org fallbacks only where PROV-O has no equivalent property.

**Files:**

| File | Role |
|------|------|
| `bblock.json` | Building block metadata |
| `schema.yaml` | YAML schema source (human-editable) |
| `provActivitySchema.json` | JSON Schema (Draft 2020-12) |
| `rules.shacl` | SHACL validation shapes (Activity, HowTo, HowToStep) |
| `exampleProvActivity.json` | Example single-node document (soil chemistry scenario) |
| `examples.yaml` | Example reference metadata |

**Schema composition**: Extends `generatedBy` via `allOf` (same pattern as cdifProv). The base provides `@type` containing `prov:Activity` and `prov:used`. provActivity adds all remaining PROV-O and schema.org fallback properties on top.

**Property vocabulary mapping** (PROV-O first, schema.org fallback):

| Concept | provActivity property | cdifProv equivalent | Notes |
|---------|----------------------|---------------------|-------|
| Activity type | `prov:Activity` (single) | `["schema:Action", "prov:Activity"]` (dual) | No schema:Action needed |
| Name | `schema:name` | `schema:name` | schema.org fallback (no PROV equivalent) |
| Description | `schema:description` | `schema:description` | schema.org fallback |
| Inputs | `prov:used` | `prov:used` | Same (from generatedBy base) |
| Outputs | `prov:generated` | `schema:result` | PROV-O native (inverse of wasGeneratedBy) |
| Agent | `prov:wasAssociatedWith` | `schema:agent` | PROV-O native |
| Start time | `prov:startedAtTime` | `schema:startTime` | PROV-O native (xsd:dateTime) |
| End time | `prov:endedAtTime` | `schema:endTime` | PROV-O native (xsd:dateTime) |
| Location | `prov:atLocation` | `schema:location` | PROV-O expanded term |
| Activity chain | `prov:wasInformedBy` | `schema:object`/`schema:result` | PROV-O native (Activity->Activity) |
| Start trigger | `prov:wasStartedBy` | -- | PROV-O expanded term (Entity triggers Activity) |
| End trigger | `prov:wasEndedBy` | -- | PROV-O expanded term |
| Instrument | nested in `prov:used` via `schema:instrument` sub-key | nested in `prov:used` via `schema:instrument` sub-key | Instruments are `prov:Entity` subclasses within `prov:used` |
| Status | `schema:actionStatus` | `schema:actionStatus` | schema.org fallback |
| Methodology | `schema:actionProcess` | `schema:actionProcess` | schema.org fallback (PROV `hadPlan` is qualified-only) |
| Error | `schema:error` | `schema:error` | schema.org fallback |

**Schema `$defs`**: External refs to `Person`, `Organization`, `AgentInRole`, `Instrument`, `DefinedTerm`, `LabeledLink`, `SpatialExtent` (via `../../schemaorgProperties/*/schema.yaml`). Local definitions for `HowTo` and `HowToStep` (same as cdifProv).

**SHACL shapes** (3 shapes — provActivity is the **sole authoritative source** for `schema:name` checks on Activity nodes; duplicate checks were removed from `cdifProv/rules.shacl` and `action/rules.shacl`):
- `provActivityShape` -- SPARQL-targeted on `prov:Activity` nodes (standalone or via `prov:wasGeneratedBy`). Required: `prov:used` (minCount 1). Warning: `schema:name` (minCount 1, minLength 5), `schema:description`, `prov:wasAssociatedWith`, `prov:startedAtTime`, `prov:endedAtTime`. Info: `prov:generated`, `prov:wasInformedBy`, `prov:atLocation`, `schema:instrument`, `schema:actionStatus`, `schema:actionProcess`.
- `provActivityHowToShape` -- targetClass `schema:HowTo`. Required: `schema:name`. Warning: `schema:step`.
- `provActivityHowToStepShape` -- targetClass `schema:HowToStep`. Required: `schema:name`. Warning: `schema:position`.

**Qualified pattern deferred**: PROV-O qualified influences (`prov:qualifiedAssociation`, `prov:qualifiedUsage`, `prov:qualifiedGeneration`, etc.) are not included to keep complexity parallel with cdifProv and ddicdiProv.

**PROV-O provenance chain pattern**: `Dataset --prov:wasGeneratedBy--> prov:Activity --schema:actionProcess--> schema:HowTo`. Activity chain: `prov:Activity --prov:wasInformedBy--> prov:Activity`.

## Instrument building block (generic instrument)

Located at `BuildingBlockSubmodule/_sources/schemaorgProperties/instrument/`. Defines a generic instrument or instrument system using `schema:Thing` as the base type, with optional `schema:Product` or domain-specific typing. Supports hierarchical instrument systems via `schema:hasPart` for sub-components.

**Files:**

| File | Role |
|------|------|
| `bblock.json` | Building block metadata |
| `schema.yaml` | YAML schema source |
| `instrumentSchema.json` | JSON Schema (Draft 2020-12) |
| `exampleInstrument.json` | Example ICP-MS system with sub-components |
| `examples.yaml` | Example reference metadata |

**Key properties**: `@type` (must include `schema:Thing`), `schema:name` (required), `schema:identifier`, `schema:description`, `schema:alternateName` (specific make/model), `schema:additionalType` (domain-specific type URIs), `schema:additionalProperty` (detection limits, calibration info, etc.), `schema:hasPart` (recursive sub-components or `@id` references).

**Schema `$defs`**: `Identifier` (via `../identifier/schema.yaml`), `AdditionalProperty` (via `../additionalProperty/schema.yaml`).

**Instrument nesting pattern**: Instruments are not top-level Activity properties. Instead, they are nested within `prov:used` items via a `schema:instrument` sub-key, reflecting that instruments are `prov:Entity` subclasses that are "used" by an activity. Both `cdifProv` and `provActivity` building blocks include an `Instrument` $def referencing this building block. Example:

```json
"prov:used": [
    {
        "schema:instrument": {
            "@type": ["schema:Thing", "schema:Product"],
            "schema:name": "ICP-MS Analytical System",
            "schema:hasPart": [
                {"@type": ["schema:Thing"], "schema:name": "autosampler"},
                {"@type": ["schema:Thing"], "schema:name": "spray chamber"}
            ]
        }
    },
    "https://vocab.example.org/method/LAB02",
    "Sample description string"
]
```

**XAS instrument extensions**: The `xasInstrument` building block (`xasProperties/xasInstrument/`) extends the generic instrument with required `wd:Q3099911` (scientific instrument) `schema:additionalType` and adds `schema:hasPart` referencing the generic instrument for sub-components. XAS profile schemas (`xasRequired`, `xasOptional`) validate that `prov:used` contains an instrument wrapper with specific NXsource and NXmonochromator sub-components in `schema:hasPart`.

**`schema:object` replaces `schema:mainEntity`**: In xasGeneratedBy (and xasRequired/xasOptional profiles), `schema:mainEntity` has been renamed to `schema:object` for the sample being analyzed, per Ocean Info Hub recommendation. `schema:object` is the standard schema.org Action property for the input entity.
