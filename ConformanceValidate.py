#!/usr/bin/env python3
"""
ConformanceValidate.py — discover and apply CDIF conformance validation.

Reads a CDIF JSON-LD instance document, extracts the
schema:subjectOf / dcterms:conformsTo URIs, resolves each profile's
JSON Schema and SHACL rules, validates the document against each, and
produces a consolidated report.

Each conformance URI in the instance document's catalog record drives
one validation pass; the report is sectioned per-profile so failures
are attributable to the specific profile that requires the constraint.

Two schema sources (--source):
  * w3id   (default) — fetch <URI>/schema and <URI>/shacl from the
                       w3id.org/cdif redirector (authoritative; needs network).
  * local            — look each URI up in a JSON map file (--schema-map)
                       that points at local framed-tree schemas + SHACL
                       shapes. Works offline; useful for a web app's dev
                       mode. Defaults to conformance-schema-map.json beside
                       this script.

Input may be a single JSON-LD file or a directory (batch mode).

The validation engine is exposed as run_conformance(doc, resolver, ...)
returning a JSON-serializable results dict, so a web application can call
it directly and pick the resolver per request.

Usage:
    python ConformanceValidate.py instance.json
    python ConformanceValidate.py instance.json --verbose
    python ConformanceValidate.py instance.json --no-shacl
    python ConformanceValidate.py instance.json --source local
    python ConformanceValidate.py instance.json --source local --schema-map map.json
    python ConformanceValidate.py instance.json --cache-dir ./.conformance-cache
    python ConformanceValidate.py ./testJSONMetadata --summary
    python ConformanceValidate.py instance.json --frame frame.jsonld

Dependencies:
    pip install pyld jsonschema pyshacl requests
"""

import argparse
import glob
import json
import os
import sys
import urllib.parse
from collections import Counter
from pathlib import Path

import requests
from jsonschema import Draft202012Validator

# Framing and normalization are shared with FrameAndValidate.py, which sits in
# tools/ here and beside this file in the cdif-umlmodel mirror
# (tools/sync_mirror_tools.sh copies both into one directory).
_HERE = Path(__file__).resolve().parent
for _dir in (_HERE, _HERE / "tools"):
    if (_dir / "FrameAndValidate.py").exists():
        sys.path.insert(0, str(_dir))
        break
import FrameAndValidate as _fav  # noqa: E402

try:
    from pyshacl import validate as shacl_validate
    import rdflib
    HAS_PYSHACL = True
except ImportError:
    HAS_PYSHACL = False

_SH = "http://www.w3.org/ns/shacl#"


# Sub-paths exposed by the w3id.org/cdif/<profile>/<version>/ redirector.
# These match what the deployed .htaccess emits (commit d223ae6c upstream).
SCHEMA_SUBPATH = "/schema"
SHACL_SUBPATH = "/shacl"

# Accept headers used when content-negotiating against the bare conformance
# URI as a fallback path. The subpath form is preferred; these are only used
# if --use-accept is passed.
SCHEMA_ACCEPT = "application/schema+json"
SHACL_ACCEPT = "text/turtle"

# Default frame for JSON Schema validation: CDIF-frame-2026.jsonld, which sits
# beside this file both here and in the mirror. It is the frame the README runs
# FrameAndValidate.py with, and the one FrameAndValidate.py picks up itself in
# the mirror. Its @context declares the prefixes the schemas check for (dcat:,
# dcterms:, prov:, ...); FrameAndValidate's frame-less template does not, so
# validating with it fails core on every record. None (no frame file) falls
# back to that template.
_CDIF_FRAME_PATH = _HERE / "CDIF-frame-2026.jsonld"
DEFAULT_FRAME = (json.loads(_CDIF_FRAME_PATH.read_text(encoding="utf-8"))
                 if _CDIF_FRAME_PATH.exists() else None)


# ---------------------------------------------------------------------------
# Discovery — pull conformance URIs out of a CDIF instance
# ---------------------------------------------------------------------------

# Accepted forms for the CatalogRecord type tag on a subjectOf entry.
# Compaction or hand-authored docs may use the prefixed CURIE or the full IRI.
CATALOG_RECORD_TYPES = {
    "dcat:CatalogRecord",
    "http://www.w3.org/ns/dcat#CatalogRecord",
}

# Variant spellings → canonical conformsTo URI (matched after trailing-slash
# stripping, case-insensitively).
URI_ALIASES = {
    "https://w3id.org/cdif/datadescription/1.0":
        "https://w3id.org/cdif/data_description/1.0",
}

# conformsTo URIs with these CURIE prefixes are domain-specific extension
# claims, not CDIF profiles; skip them during discovery so they don't drive
# profile validation (or trigger spurious w3id fetches).
IGNORE_PREFIXES = ("ada:",)


def normalize_uri(uri):
    """Strip a trailing slash and apply known alias rewrites. Used both for
    ignore-prefix matching and for LocalResolver map lookups so map keys and
    document URIs match regardless of trailing slash or spelling variant."""
    norm = uri.rstrip("/")
    return URI_ALIASES.get(norm.lower(), URI_ALIASES.get(norm, norm))


def is_ignored_uri(uri):
    """True if the conformsTo URI carries an ignored extension prefix."""
    return any(uri.startswith(p) for p in IGNORE_PREFIXES)


def _is_catalog_record(entry):
    """True if a schema:subjectOf entry is tagged as a dcat:CatalogRecord
    via schema:additionalType. Accepts string, list-of-strings, or
    {"@id": ...} object forms, and either the CURIE or full IRI.
    """
    at = entry.get("schema:additionalType") or entry.get("additionalType")
    if at is None:
        return False
    if not isinstance(at, list):
        at = [at]
    for v in at:
        if isinstance(v, dict):
            v = v.get("@id")
        if isinstance(v, str) and v in CATALOG_RECORD_TYPES:
            return True
    return False


def extract_conforms_to(doc):
    """Return the list of dcterms:conformsTo URIs inside schema:subjectOf
    entries that are tagged schema:additionalType=dcat:CatalogRecord.

    schema:subjectOf may be a single object or an array of objects (the
    catalog-record convention). Entries lacking the CatalogRecord type
    tag are skipped — conformsTo on a non-catalog-record subjectOf
    (e.g. a related publication) should not drive profile validation.
    Each surviving entry may carry dcterms:conformsTo as a string, an
    {"@id": ...} object, or an array of those. Returns a deduplicated,
    order-preserving list of URI strings.
    """
    # Index @graph nodes by @id so flattened documents (catalog record as a
    # separate @graph node, referenced by @id) resolve, and gather schema:subjectOf
    # from the top level AND from any @graph nodes (flattened docs put the
    # dataset -- and its subjectOf -- inside @graph rather than at the root).
    graph = doc.get("@graph")
    nodes_by_id = {}
    containers = [doc]
    if isinstance(graph, list):
        containers += [n for n in graph if isinstance(n, dict)]
        for n in graph:
            if isinstance(n, dict) and isinstance(n.get("@id"), str):
                nodes_by_id[n["@id"]] = n

    subj = []
    for c in containers:
        s = c.get("schema:subjectOf") or c.get("subjectOf")
        if s is not None:
            subj.extend(s if isinstance(s, list) else [s])
    if not subj:
        return []

    uris = []
    seen = set()
    for entry in subj:
        if not isinstance(entry, dict):
            continue
        # Resolve an @id-only reference to its node in @graph.
        if set(entry.keys()) <= {"@id"} and entry.get("@id") in nodes_by_id:
            entry = nodes_by_id[entry["@id"]]
        if not _is_catalog_record(entry):
            continue
        ct = entry.get("dcterms:conformsTo") or entry.get("conformsTo")
        if ct is None:
            continue
        if not isinstance(ct, list):
            ct = [ct]
        for item in ct:
            if isinstance(item, dict):
                uri = item.get("@id")
            elif isinstance(item, str):
                uri = item
            else:
                uri = None
            if uri and uri not in seen:
                seen.add(uri)
                uris.append(uri)
    return uris


# ---------------------------------------------------------------------------
# Fetching — pull schema/SHACL from the w3id redirector, with optional cache
# ---------------------------------------------------------------------------

def _fetch_text(url, accept, cache_dir, verbose):
    """GET url with the given Accept header, returning response text.

    If cache_dir is set, look up by URI-quoted key first and write back
    after a successful fetch. Cache is per (url, accept) implicitly,
    since the URLs differ for schema vs SHACL.
    """
    if cache_dir:
        cache_dir = Path(cache_dir)
        cache_dir.mkdir(parents=True, exist_ok=True)
        cache_key = urllib.parse.quote(url, safe="")
        cache_path = cache_dir / cache_key
        if cache_path.exists():
            if verbose:
                print(f"  CACHE HIT: {url}", file=sys.stderr)
            return cache_path.read_text(encoding="utf-8")

    if verbose:
        print(f"  GET {url} (Accept: {accept})", file=sys.stderr)
    r = requests.get(url, headers={"Accept": accept},
                     allow_redirects=True, timeout=30)
    r.raise_for_status()
    text = r.text

    if cache_dir:
        cache_path.write_text(text, encoding="utf-8")
    return text


def fetch_schema(uri, cache_dir=None, verbose=False, use_accept=False):
    """Fetch JSON Schema for a conformance URI.

    Default path: <URI>/schema with Accept: application/schema+json.
    If use_accept=True: hit the bare URI with Accept: application/schema+json
    instead (content negotiation, the w3id.org rules will redirect).
    """
    url = uri.rstrip("/") if use_accept else uri.rstrip("/") + SCHEMA_SUBPATH
    text = _fetch_text(url, SCHEMA_ACCEPT, cache_dir, verbose)
    return json.loads(text)


def fetch_shacl(uri, cache_dir=None, verbose=False, use_accept=False):
    """Fetch SHACL rules text for a conformance URI.

    Default path: <URI>/shacl with Accept: text/turtle.
    Returns the raw Turtle text (which pyshacl parses).
    """
    url = uri.rstrip("/") if use_accept else uri.rstrip("/") + SHACL_SUBPATH
    return _fetch_text(url, SHACL_ACCEPT, cache_dir, verbose)


# ---------------------------------------------------------------------------
# Validation passes
# ---------------------------------------------------------------------------

def frame_doc(doc, frame):
    """Frame the document around schema:Dataset and normalize it into the
    prefixed form the StructuredSchemas validate against.

    Delegates to FrameAndValidate.frame_cdif, so this tool and
    tools/FrameAndValidate.py validate the same normalized form. Each used to
    carry its own compaction context and normalization, and this copy fell
    behind: its context had no cdif: prefix, so every cdif: property reached the
    schemas as a full IRI. Required cdif: properties then failed, and every
    constraint on an optional one went unchecked. Adding the prefix alone was not
    enough, because the rest of the cdif:-aware normalization (re-expanding
    cdif: @id values, collapsing framing-inlined references, cdif: array
    properties) lived only in FrameAndValidate.

    `frame` is a frame object (compacted with its own @context), or None for
    FrameAndValidate's minimal Dataset template.
    """
    return _fav.frame_cdif(doc, frame)


def validate_with_jsonschema(framed, schema):
    """Return a list of {path, message, validator} dicts for each violation."""
    validator = Draft202012Validator(schema)
    errors = []
    for err in validator.iter_errors(framed):
        path = "/" + "/".join(str(p) for p in err.absolute_path) if err.absolute_path else "/"
        errors.append({
            "path": path,
            "message": err.message,
            "validator": err.validator,
        })
    return errors


def validate_with_shacl(doc, shacl_text):
    """Return a list of sh:Violation-severity result dicts; empty list = no
    violations. sh:Warning / sh:Info results are advisory and are NOT returned
    (they must not fail conformance), consistent with CDIF's severity policy.

    Runs pyshacl against the JSON-LD instance directly; pyshacl parses the
    JSON-LD into an RDF graph internally.
    """
    if not HAS_PYSHACL:
        return [{"message": "pyshacl not installed; SHACL pass skipped",
                 "skipped": True}]

    try:
        # No inference: "rdfs" types every node rdfs:Resource, which makes "exactly one type"
        # and "untyped reference" rules report false violations.
        _conforms, results_graph, _txt = shacl_validate(
            json.dumps(doc),
            shacl_graph=shacl_text,
            data_graph_format="json-ld",
            shacl_graph_format="turtle",
            inference="none",
            advanced=True,
        )
    except Exception as e:
        return [{"message": f"SHACL execution error: {e}"}]

    SH = rdflib.Namespace(_SH)
    errors = []
    for result in results_graph.subjects(rdflib.RDF.type, SH.ValidationResult):
        if results_graph.value(result, SH.resultSeverity) != SH.Violation:
            continue  # advisory (Warning/Info) -- does not fail conformance
        msg = results_graph.value(result, SH.resultMessage)
        focus = results_graph.value(result, SH.focusNode)
        path = results_graph.value(result, SH.resultPath)
        errors.append({
            "Message": str(msg) if msg is not None else "(no message)",
            "Focus Node": str(focus) if focus is not None else "",
            "Result Path": str(path) if path is not None else "",
            "Severity": "sh:Violation",
        })
    return errors


# ---------------------------------------------------------------------------
# Schema resolvers — pluggable backends for fetching schema/SHACL artifacts
# ---------------------------------------------------------------------------

# Default local map file, looked up beside this script when --source local is
# used without an explicit --schema-map.
DEFAULT_MAP_NAME = "conformance-schema-map.json"


class W3idResolver:
    """Resolve schema/SHACL by fetching <URI>/schema and <URI>/shacl from the
    w3id.org/cdif redirector. Authoritative; requires network access."""

    def __init__(self, cache_dir=None, use_accept=False, verbose=False):
        self.cache_dir = cache_dir
        self.use_accept = use_accept
        self.verbose = verbose

    def schema(self, uri):
        return fetch_schema(uri, self.cache_dir, self.verbose, self.use_accept)

    def shacl(self, uri):
        return fetch_shacl(uri, self.cache_dir, self.verbose, self.use_accept)


class LocalResolver:
    """Resolve schema/SHACL from local files listed in a JSON map.

    Map format — keys are conformsTo URIs (trailing-slash/alias-insensitive),
    values are objects with a required "schema" path and an optional "shacl"
    path, both relative to the map file's directory:

        {
          "https://w3id.org/cdif/discovery/1.0": {
            "schema": "CDIFDiscoverySchema.json",
            "shacl":  "ShaclValidation/CDIF-Discovery-Shapes.ttl"
          }
        }

    Returns None for a URI with no mapping (the engine reports it as
    no_schema / no_shacl rather than an error), so a partial map is fine.
    """

    def __init__(self, map_path, verbose=False):
        self.map_path = Path(map_path).resolve()
        self.base = self.map_path.parent
        self.verbose = verbose
        raw = json.loads(self.map_path.read_text(encoding="utf-8"))
        # Skip "_"-prefixed metadata keys (e.g. "_comment").
        self.map = {normalize_uri(k): v for k, v in raw.items()
                    if not k.startswith("_")}

    def _entry(self, uri):
        return self.map.get(normalize_uri(uri))

    def schema(self, uri):
        entry = self._entry(uri)
        if not entry or not entry.get("schema"):
            return None
        path = (self.base / entry["schema"]).resolve()
        if self.verbose:
            print(f"  LOCAL schema: {path}", file=sys.stderr)
        return json.loads(path.read_text(encoding="utf-8"))

    def shacl(self, uri):
        entry = self._entry(uri)
        if not entry or not entry.get("shacl"):
            return None
        path = (self.base / entry["shacl"]).resolve()
        if self.verbose:
            print(f"  LOCAL shacl:  {path}", file=sys.stderr)
        return path.read_text(encoding="utf-8")


def build_resolver(source, schema_map=None, cache_dir=None,
                   use_accept=False, verbose=False):
    """Construct the schema resolver selected by `source` ('w3id' or
    'local'). For 'local', falls back to DEFAULT_MAP_NAME beside this script
    when schema_map is not given."""
    if source == "local":
        map_path = schema_map or str(Path(__file__).resolve().parent
                                     / DEFAULT_MAP_NAME)
        if not Path(map_path).exists():
            raise FileNotFoundError(
                f"Local schema map not found: {map_path} "
                f"(pass --schema-map or create {DEFAULT_MAP_NAME})")
        return LocalResolver(map_path, verbose=verbose)
    return W3idResolver(cache_dir=cache_dir, use_accept=use_accept,
                        verbose=verbose)


# ---------------------------------------------------------------------------
# Validation engine — pure function, returns JSON-serializable results
# ---------------------------------------------------------------------------

CDIF_URI_PREFIX = "https://w3id.org/cdif/"

# Profiles tested whenever the record's content uses them, declared or not
# (maintainer decision, 2026-12-16). cdifCore does not read schema:hasPart, so a
# record that lists parts and declares core alone would have its parts tested by
# nothing. The manifest class is detected on presence alone -- schema:hasPart on
# a Dataset or on a distribution -- so "detected but not declared" is exactly
# "the record carries schema:hasPart and does not say so".
TESTED_WHEN_USED = ("https://w3id.org/cdif/manifest/2.0",)


def conformance_consistency(doc, declared):
    """Compare the profiles the record DECLARES against those its content
    actually supports, per detect_conformance.

    Both halves are read from `doc`, the document as authored. Detection must
    NOT run on the framed result: framing is lossy, and a profile whose
    evidence sits below schema:distribution (data_structure, for one) is not
    detected there -- which would manufacture an over-claim for a correct
    record.

    Returns None when detect_conformance (or rdflib) is unavailable, so this
    stays optional the way the SHACL pass does. Only the CDIF-managed URI space
    is compared: a project or domain profile claim is the record's own business
    and apply_conformance preserves it.
    """
    try:
        from detect_conformance import CONFORMANCE_CLASSES, current_uri
        try:  # new name (stage-1 engine); fall back to the deprecated alias
            from detect_conformance import detect_cdif_conformance as detect_conformance
        except ImportError:
            from detect_conformance import detect_conformance
    except Exception:
        return None
    try:
        found = detect_conformance(doc) or []
    except Exception as e:
        return {"status": "error", "message": str(e), "detected": [],
                "overclaimed": [], "undeclared": [], "unchecked": []}
    # Only profiles the registry can actually produce are comparable. Declaring
    # one it has no rule for (codelist, complexCitation, ...) would otherwise
    # look like an over-claim every single time.
    # Compare by conformance class: a record declaring a replaced version
    # (core/1.1) claims the class whose current URI is core/2.0. That claim is
    # consistent -- 1.1 records validate against the 1.1 release schemas w3id
    # serves -- and is listed under "outdated" rather than as an over-claim.
    detectable = {c["uri"] for c in CONFORMANCE_CLASSES}
    detected = {u for u in found if u.startswith(CDIF_URI_PREFIX)}
    claimed_raw = {u for u in declared if u.startswith(CDIF_URI_PREFIX)}
    claimed = {current_uri(u) for u in claimed_raw}
    outdated = sorted(u for u in claimed_raw if current_uri(u) != u.rstrip("/"))
    unchecked = sorted(claimed - detectable)
    over = sorted((claimed & detectable) - detected)
    under = sorted(detected - claimed)
    return {"status": "consistent" if not (over or under) else "inconsistent",
            "declared": sorted(claimed_raw),
            "detected": sorted(detected),
            "overclaimed": over,
            "undeclared": under,
            "unchecked": unchecked,
            "outdated": outdated}


def run_conformance(doc, resolver, do_schema=True, do_shacl=True,
                    frame=None, verbose=False):
    """Validate one CDIF JSON-LD document against every profile it claims,
    and against each TESTED_WHEN_USED profile its content uses without
    claiming (those entries carry "declared": False).

    Discovers conformsTo URIs from the catalog record, frames the document
    once (for JSON Schema), then validates against each profile's schema and
    SHACL via `resolver`. Returns:

        {
          "conformsTo": [uri, ...],          # discovered, ignored-prefix filtered
          "profiles": [
            {"uri": uri,
             "declared": bool,               # False: tested on content alone
             "schema": {"status": <s>, "errors": [...]},
             "shacl":  {"status": <s>, "errors": [...]}},
            ...
          ],
          "total_violations": int,
          "conformance_check": {                # None if unavailable
            "status": "consistent" | "inconsistent" | "error",
            "declared": [...], "detected": [...],
            "overclaimed": [...],   # claimed but content does not support
            "undeclared": [...],    # supported but not claimed
          },
        }

    status values: passed | failed | skipped | no_schema | no_shacl |
    not_installed | error. The function never prints and never exits — it is
    safe to import and call from a web application.
    """
    # Rewrite any non-canonical namespace aliases (e.g. dct: -> dcterms:) so
    # conformsTo discovery, framing and schema checks all see the prefixes the
    # CDIF schemas expect, regardless of which alias the source document used.
    doc = _fav.canonicalize_cdif_prefixes(doc)

    uris = [u for u in extract_conforms_to(doc) if not is_ignored_uri(u)]

    # Do the declared conformsTo URIs match what the content actually
    # supports? The comparison itself is reported, not enforced -- it does not
    # feed total_violations -- but a TESTED_WHEN_USED profile it finds in use
    # and undeclared is validated below like a declared one.
    check = conformance_consistency(doc, uris)
    used = [u for u in TESTED_WHEN_USED
            if u in ((check or {}).get("undeclared") or [])]

    framed = None
    frame_error = None
    if do_schema and (uris or used):
        try:
            framed = frame_doc(doc, frame or DEFAULT_FRAME)
        except Exception as e:
            frame_error = f"Framing error: {e}"

    result = {"conformsTo": uris, "profiles": [], "total_violations": 0}

    result["conformance_check"] = check

    for uri in uris + used:
        if verbose:
            print(f"\nResolving artifacts for {uri}...", file=sys.stderr)

        # --- JSON Schema pass ---
        if not do_schema:
            schema_res = {"status": "skipped", "errors": []}
        elif frame_error:
            schema_res = {"status": "error",
                          "errors": [{"path": "/", "message": frame_error,
                                      "validator": "frame"}]}
        else:
            try:
                schema = resolver.schema(uri)
                if schema is None:
                    schema_res = {"status": "no_schema", "errors": []}
                else:
                    errs = validate_with_jsonschema(framed, schema)
                    schema_res = {"status": "passed" if not errs else "failed",
                                  "errors": errs}
            except Exception as e:
                schema_res = {"status": "error",
                              "errors": [{"path": "/", "message":
                                          f"Schema resolve/validate error: {e}",
                                          "validator": "resolve"}]}

        # --- SHACL pass ---
        if not do_shacl:
            shacl_res = {"status": "skipped", "errors": []}
        elif not HAS_PYSHACL:
            shacl_res = {"status": "not_installed", "errors": []}
        else:
            try:
                shacl_text = resolver.shacl(uri)
                if shacl_text is None:
                    shacl_res = {"status": "no_shacl", "errors": []}
                else:
                    errs = validate_with_shacl(doc, shacl_text)
                    real = [e for e in errs if not e.get("skipped")]
                    shacl_res = {"status": "passed" if not real else "failed",
                                 "errors": real}
            except Exception as e:
                shacl_res = {"status": "error",
                             "errors": [{"message":
                                         f"SHACL resolve/validate error: {e}"}]}

        result["profiles"].append({"uri": uri, "declared": uri not in used,
                                   "schema": schema_res, "shacl": shacl_res})
        result["total_violations"] += (len(schema_res["errors"])
                                       + len(shacl_res["errors"]))

    return result


def nothing_checked(result):
    """True when no declared profile had a schema or shapes to run.

    A partial map is fine, but a record none of whose URIs resolve (a 1.x record
    under --source local) has zero violations only because nothing looked."""
    ran = ("passed", "failed", "error")
    return bool(result["profiles"]) and not any(
        p[k]["status"] in ran
        for p in result["profiles"] for k in ("schema", "shacl"))


NOTHING_CHECKED = ("nothing was checked: no schema or SHACL shapes for any "
                   "declared profile (only 2.0 is mapped locally; use --source w3id for 1.x)")


# ---------------------------------------------------------------------------
# Reporting
# ---------------------------------------------------------------------------

def short_uri(uri):
    """Compact a conformsTo URI for table/line display."""
    return uri.split("/cdif/", 1)[-1] if "/cdif/" in uri else uri


def _profile_violations(prof):
    return len(prof["schema"]["errors"]) + len(prof["shacl"]["errors"])


def print_profile_section(prof):
    """Print one per-profile section for single-file mode."""
    print(f"\n{'='*70}")
    print(f"Profile: {prof['uri']}")
    if not prof.get("declared", True):
        print("  not declared by the record; tested because its content "
              "uses this profile")
    print(f"{'='*70}")

    s = prof["schema"]
    if s["status"] == "skipped":
        print("\n  JSON Schema: skipped (--no-schema)")
    elif s["status"] == "no_schema":
        print("\n  JSON Schema: no schema mapped for this URI")
    elif s["status"] == "passed":
        print("\n  JSON Schema: PASSED")
    elif s["status"] == "error":
        print("\n  JSON Schema: ERROR")
        for e in s["errors"]:
            print(f"    - {e.get('path','/')}: {e['message']}")
    else:
        print(f"\n  JSON Schema: {len(s['errors'])} violation(s)")
        for e in s["errors"]:
            print(f"    - {e['path']}: {e['message']}")

    sh = prof["shacl"]
    if sh["status"] == "skipped":
        print("\n  SHACL: skipped (--no-shacl)")
    elif sh["status"] == "not_installed":
        print("\n  SHACL: skipped (pyshacl not installed)")
    elif sh["status"] == "no_shacl":
        print("\n  SHACL: no shapes mapped for this URI")
    elif sh["status"] == "passed":
        print("\n  SHACL: PASSED")
    elif sh["status"] == "error":
        print("\n  SHACL: ERROR")
        for e in sh["errors"]:
            print(f"    - {e.get('message','(no message)')}")
    else:
        print(f"\n  SHACL: {len(sh['errors'])} violation(s)")
        for e in sh["errors"]:
            msg = e.get("Message") or e.get("message") or "(no message)"
            path = e.get("Result Path") or ""
            focus = e.get("Focus Node") or ""
            line = f"    - {msg}"
            extras = []
            if path:
                extras.append(f"path={path}")
            if focus:
                extras.append(f"focus={focus}")
            if extras:
                line += f"  [{', '.join(extras)}]"
            print(line)


def print_conformance_check(check):
    """Print the declared-vs-detected comparison, if one was made."""
    if not check:
        return
    print(f"\n{'-'*70}")
    print("Declared conformsTo vs detected conformance")
    if check["status"] == "error":
        print(f"  could not detect: {check['message']}")
        return
    for uri in check["overclaimed"]:
        print(f"  DECLARED BUT NOT DETECTED: {short_uri(uri)}")
    for uri in check["undeclared"]:
        print(f"  DETECTED BUT NOT DECLARED: {short_uri(uri)}")
    for uri in check.get("unchecked") or []:
        print(f"  not checked (no detection rule): {short_uri(uri)}")
    if check["status"] == "consistent":
        n = len(check["declared"]) - len(check.get("unchecked") or [])
        print(f"  CONSISTENT: {n} declared profile(s) match the detected "
              "conformance.")
    else:
        print("  INCONSISTENT")


def report_single(result):
    """Print the full per-profile report for one document; return exit code."""
    for prof in result["profiles"]:
        print_profile_section(prof)

    check = result.get("conformance_check")
    print_conformance_check(check)

    overclaimed = (check or {}).get("overclaimed") or []

    print(f"\n{'='*70}")
    print(f"Summary: {len(result['profiles'])} profile(s) checked, "
          f"{result['total_violations']} total violation(s)")
    if overclaimed:
        # Fatal: the record claims a profile its content does not support, and
        # that claim is what selected the schema and SHACL used above -- so the
        # per-profile results for it describe a profile the record was never
        # going to satisfy. Under-claiming is not fatal.
        print(f"FAILED: {len(overclaimed)} over-claimed profile(s) - declared "
              "but not supported by the content")
    unchecked = nothing_checked(result)
    if unchecked:
        print(f"FAILED: {NOTHING_CHECKED}")
    print(f"{'='*70}")
    return 0 if (result["total_violations"] == 0 and not overclaimed
                 and not unchecked) else 1


# ---------------------------------------------------------------------------
# Batch mode
# ---------------------------------------------------------------------------

def run_batch(directory, resolver, do_schema, do_shacl, frame,
              summary=False, verbose=False):
    """Validate every *.json / *.jsonld file in `directory`, printing a
    per-file line plus an aggregate summary. Returns an exit code."""
    files = sorted(glob.glob(os.path.join(directory, "*.json")) +
                   glob.glob(os.path.join(directory, "*.jsonld")))
    if not files:
        print(f"No JSON/JSONLD files found in {directory}")
        return 1

    profile_stats = {}                 # uri -> {pass, fail, sample_errors}
    error_patterns = Counter()         # (profile, path, msg) -> count
    file_count = 0
    all_pass_count = 0

    for filepath in files:
        filename = os.path.basename(filepath)
        try:
            with open(filepath, "r", encoding="utf-8") as f:
                doc = json.load(f)
        except Exception as e:
            print(f"ERROR reading {filename}: {e}")
            continue

        result = run_conformance(doc, resolver, do_schema, do_shacl,
                                 frame, verbose=False)
        if not result["profiles"]:
            if not summary:
                print(f"SKIP  {filename} (no conformsTo)")
            continue

        file_count += 1
        file_pass = (result["total_violations"] == 0
                     and not nothing_checked(result))
        if file_pass:
            all_pass_count += 1

        statuses = []
        for prof in result["profiles"]:
            uri = prof["uri"]
            short = short_uri(uri)
            if not prof.get("declared", True):
                short += " (not declared)"
            viol = _profile_violations(prof)
            stats = profile_stats.setdefault(
                uri, {"pass": 0, "fail": 0, "sample_errors": []})
            if (prof["schema"]["status"] == "no_schema"
                    and prof["shacl"]["status"] in ("no_shacl", "skipped",
                                                    "not_installed")):
                statuses.append(f"{short}:NO_SCHEMA")
                continue
            if viol:
                stats["fail"] += 1
                statuses.append(f"{short}:{viol}err")
                for e in (prof["schema"]["errors"]):
                    error_patterns[(short, e.get("path", "/"),
                                    e.get("message", "")[:80])] += 1
                for e in (prof["shacl"]["errors"]):
                    error_patterns[(short, e.get("Result Path", "") or "(shacl)",
                                    (e.get("Message") or e.get("message")
                                     or "")[:80])] += 1
                if len(stats["sample_errors"]) < 3:
                    stats["sample_errors"].append((filename, prof))
            else:
                stats["pass"] += 1
                statuses.append(f"{short}:PASS")

        if not summary:
            label = "PASS" if file_pass else "FAIL"
            print(f"{label}  {filename}  [{', '.join(statuses)}]")
            if verbose and not file_pass:
                for prof in result["profiles"]:
                    if _profile_violations(prof):
                        print_profile_section(prof)

    print(f"\n{'='*70}")
    print("PROFILE VALIDATION SUMMARY")
    print(f"{'='*70}")
    for uri in sorted(profile_stats.keys()):
        r = profile_stats[uri]
        total = r["pass"] + r["fail"]
        pct = r["pass"] / total * 100 if total else 0
        print(f"  {short_uri(uri):35s}  {r['pass']:3d} pass  {r['fail']:3d} fail"
              f"  ({pct:.0f}% of {total})")

    print(f"\nFiles: {file_count} validated, {all_pass_count} all-pass, "
          f"{file_count - all_pass_count} with failures")

    print(f"\n{'='*70}")
    print("DISTINCT ERROR PATTERNS (across all files and profiles)")
    print(f"{'='*70}")
    for (profile, path, msg), count in error_patterns.most_common(20):
        print(f"  ({count:3d}x) [{profile}] {path}: {msg}...")

    return 0 if all_pass_count == file_count else 1


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(
        description="Validate a CDIF JSON-LD instance (or a directory of them) "
                    "against the conformance URIs declared in its "
                    "schema:subjectOf catalog record.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
For each dcterms:conformsTo URI in the document, this tool:
  1. Resolves the JSON Schema (w3id <URI>/schema, or a local map entry)
  2. Resolves the SHACL rules (w3id <URI>/shacl, or a local map entry)
  3. Validates the document against both
  4. Prints a per-profile (single file) or aggregate (directory) report

Schema sources (--source):
  w3id   fetch from the w3id.org/cdif redirector (default; needs network)
  local  look up local schemas via --schema-map (default:
         conformance-schema-map.json beside this script)

Examples:
  python ConformanceValidate.py myrecord.jsonld
  python ConformanceValidate.py myrecord.jsonld --source local
  python ConformanceValidate.py myrecord.jsonld --verbose --cache-dir .cache
  python ConformanceValidate.py ./testJSONMetadata --source local --summary
""")
    parser.add_argument("input", help="Input JSON-LD file or directory")
    parser.add_argument("-v", "--verbose", action="store_true")
    parser.add_argument("--source", choices=["w3id", "local"], default="w3id",
                        help="Schema source: w3id redirector (default) or "
                             "local map file")
    parser.add_argument("--schema-map",
                        help="Path to the local URI->schema/SHACL JSON map "
                             "(used with --source local; default: "
                             f"{DEFAULT_MAP_NAME} beside this script)")
    parser.add_argument("--no-schema", action="store_true",
                        help="Skip JSON Schema validation pass")
    parser.add_argument("--no-shacl", action="store_true",
                        help="Skip SHACL validation pass")
    parser.add_argument("--summary", "-s", action="store_true",
                        help="Directory mode: print only the aggregate summary")
    parser.add_argument("--frame",
                        help="Custom JSON-LD frame (default: CDIF-frame-2026.jsonld "
                             "beside this script)")
    parser.add_argument("--cache-dir",
                        help="Directory for caching fetched schema/SHACL files "
                             "between runs (w3id source only)")
    parser.add_argument("--use-accept", action="store_true",
                        help="Use Accept-header content negotiation on the "
                             "bare conformance URI instead of /schema and "
                             "/shacl sub-paths (w3id source only)")
    args = parser.parse_args()

    try:
        resolver = build_resolver(args.source, args.schema_map,
                                  args.cache_dir, args.use_accept, args.verbose)
    except FileNotFoundError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        sys.exit(2)

    frame = None
    if args.frame:
        with open(args.frame, "r", encoding="utf-8") as f:
            frame = json.load(f)

    do_schema = not args.no_schema
    do_shacl = not args.no_shacl

    # Directory -> batch mode; file -> single-document report.
    if os.path.isdir(args.input):
        sys.exit(run_batch(args.input, resolver, do_schema, do_shacl, frame,
                           summary=args.summary, verbose=args.verbose))

    with open(args.input, "r", encoding="utf-8") as f:
        doc = json.load(f)
    doc = _fav.canonicalize_cdif_prefixes(doc)

    if args.verbose:
        discovered = [u for u in extract_conforms_to(doc)
                      if not is_ignored_uri(u)]
        print(f"Discovered {len(discovered)} conformance URI(s):",
              file=sys.stderr)
        for u in discovered:
            print(f"  - {u}", file=sys.stderr)

    result = run_conformance(doc, resolver, do_schema, do_shacl, frame,
                             verbose=args.verbose)
    if not result["profiles"]:
        print("ERROR: No dcterms:conformsTo URIs found in schema:subjectOf.",
              file=sys.stderr)
        print("       The instance must include a catalog record with at "
              "least one conformsTo URI.", file=sys.stderr)
        sys.exit(2)

    sys.exit(report_single(result))


if __name__ == "__main__":
    main()
