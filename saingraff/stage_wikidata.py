from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import json
from pathlib import Path
from typing import Any

from rdflib import Graph, Literal, Namespace, RDF, RDFS, URIRef
from rdflib.namespace import PROV, XSD

from saingraff.common import RAW_DIR, ROOT, SEED_PATH, SG, SGP


RAW_WIKIDATA_DIR = RAW_DIR / "wikidata"
RAW_WIKIDATA_CRAWLS_DIR = RAW_WIKIDATA_DIR / "crawls"
STAGING_WIKIDATA_DIR = ROOT / "data" / "staging" / "wikidata"
WD = Namespace("http://www.wikidata.org/entity/")

PERSON_HINTS = ("musician", "composer", "singer", "songwriter", "harpist", "filmmaker")
GROUP_HINTS = ("band", "group", "ensemble", "duo", "trio", "choir")
ORGANISATION_HINTS = ("organisation", "organization", "record label", "charity", "company", "society")
PLACE_HINTS = ("city", "town", "village", "county", "country", "region", "place")
EVENT_HINTS = ("festival", "concert", "event")
VENUE_HINTS = ("venue", "hall", "theatre", "theater", "center", "centre")


@dataclass(frozen=True)
class StageOptions:
    run_id: str | None
    latest: bool
    all_runs: bool


def _load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _safe_fragment(value: str) -> str:
    return "".join(ch if ch.isalnum() or ch in {"-", "_"} else "-" for ch in value)


def _run_base_uri(run_id: str) -> str:
    return f"https://saingraff.org/staging/wikidata/run/{run_id}/"


def _response_entity_uri(run_id: str, filename: str) -> URIRef:
    return URIRef(_run_base_uri(run_id) + "raw/" + _safe_fragment(filename))


def _search_outcome_uri(run_id: str, index: int) -> URIRef:
    return URIRef(_run_base_uri(run_id) + f"search/{index}")


def _candidate_uri(run_id: str, qid: str) -> URIRef:
    return URIRef(_run_base_uri(run_id) + f"candidate/{qid}")


def _source_entity_uri(run_id: str, qid: str) -> URIRef:
    return URIRef(_run_base_uri(run_id) + f"entity/{qid}")


def _external_resource_uri(run_id: str, qid: str) -> URIRef:
    return URIRef(_run_base_uri(run_id) + f"resource/{qid}")


def _seed_graph() -> Graph:
    graph = Graph()
    graph.parse(SEED_PATH, format="turtle")
    return graph


def _raw_run_dirs() -> list[Path]:
    if not RAW_WIKIDATA_DIR.exists():
        return []
    return sorted(path for path in RAW_WIKIDATA_DIR.iterdir() if path.is_dir() and (path / "manifest.json").exists())


def _crawl_pass_dirs() -> list[Path]:
    if not RAW_WIKIDATA_CRAWLS_DIR.exists():
        return []
    return sorted(path for path in RAW_WIKIDATA_CRAWLS_DIR.glob("*/pass-*") if (path / "manifest.json").exists())


def _all_run_dirs() -> list[Path]:
    return _raw_run_dirs() + _crawl_pass_dirs()


def _manifest_for_run_dir(run_dir: Path) -> dict[str, Any]:
    return _load_json(run_dir / "manifest.json")


def _selected_run_dirs(options: StageOptions) -> list[Path]:
    run_dirs = _all_run_dirs()
    if not run_dirs:
        return []
    if options.all_runs:
        return run_dirs
    if options.run_id:
        matching = [path for path in run_dirs if _manifest_for_run_dir(path).get("run_id") == options.run_id]
        return matching
    if options.latest:
        return run_dirs[-1:]
    return run_dirs[-1:]


def _normalize_url(hit: dict[str, Any]) -> str | None:
    concepturi = hit.get("concepturi")
    if isinstance(concepturi, str) and concepturi:
        return concepturi
    url = hit.get("url")
    if isinstance(url, str) and url:
        if url.startswith("//"):
            return f"https:{url}"
        return url
    title = hit.get("title")
    if isinstance(title, str) and title.startswith("Q"):
        return f"https://www.wikidata.org/wiki/{title}"
    return None


def _add_datetime_literal(graph: Graph, subject: URIRef, predicate: URIRef, value: str | None) -> None:
    if not value:
        return
    try:
        normalized = datetime.fromisoformat(value)
    except ValueError:
        return
    graph.add((subject, predicate, Literal(normalized.isoformat(), datatype=XSD.dateTime)))


def _seed_type_by_uri(seed_graph: Graph, seed_uri: str) -> URIRef | None:
    subject = URIRef(seed_uri)
    for type_uri in seed_graph.objects(subject, RDF.type):
        if isinstance(type_uri, URIRef):
            return type_uri
    return None


def _infer_type_from_text(description: str | None) -> URIRef | None:
    text = (description or "").lower()
    if any(hint in text for hint in PERSON_HINTS):
        return SG.PersonArtist
    if any(hint in text for hint in GROUP_HINTS):
        return SG.GroupArtist
    if any(hint in text for hint in ORGANISATION_HINTS):
        return SG.Organisation
    if any(hint in text for hint in EVENT_HINTS):
        return SG.Event
    if any(hint in text for hint in VENUE_HINTS):
        return SG.Venue
    if any(hint in text for hint in PLACE_HINTS):
        return SG.Place
    return None


def _candidate_type(candidate: dict[str, Any], seed_graph: Graph) -> URIRef | None:
    for discovery in candidate.get("discoveredFrom", []):
        if isinstance(discovery, str) and discovery.startswith("seed:"):
            return _seed_type_by_uri(seed_graph, discovery.removeprefix("seed:"))
    description = candidate.get("description")
    if isinstance(description, str):
        inferred = _infer_type_from_text(description)
        if inferred is not None:
            return inferred
    label = candidate.get("label")
    if isinstance(label, str):
        return _infer_type_from_text(label)
    return None


def _add_raw_entities(graph: Graph, run_id: str, run_dir: Path, manifest: dict[str, Any]) -> tuple[URIRef, dict[str, URIRef], dict[str, list[URIRef]]]:
    manifest_uri = URIRef(_run_base_uri(run_id) + "raw/manifest")
    manifest_path = run_dir / "manifest.json"
    graph.add((manifest_uri, RDF.type, PROV.Entity))
    graph.add((manifest_uri, RDFS.label, Literal(f"Wikidata raw manifest {run_id}")))
    graph.add((manifest_uri, PROV.atLocation, Literal(str(manifest_path.relative_to(ROOT)))))

    response_uris: dict[str, URIRef] = {}
    discovered_from_map: dict[str, list[URIRef]] = {}
    for entry in manifest.get("entries", []):
        filename = entry.get("filename")
        if isinstance(filename, str):
            response_uri = _response_entity_uri(run_id, filename)
            response_uris[filename] = response_uri
            response_path = run_dir / filename
            graph.add((response_uri, RDF.type, PROV.Entity))
            graph.add((response_uri, RDFS.label, Literal(f"Wikidata raw response {filename}")))
            graph.add((response_uri, PROV.atLocation, Literal(str(response_path.relative_to(ROOT)))))
            graph.add((response_uri, PROV.wasDerivedFrom, manifest_uri))
            for key_name in ("frontier_key", "seed_uri"):
                value = entry.get(key_name)
                if isinstance(value, str):
                    discovered_from_map.setdefault(value if key_name == "frontier_key" else f"seed:{value}", []).append(response_uri)
    return manifest_uri, response_uris, discovered_from_map


def _add_search_outcomes(graph: Graph, run_id: str, manifest: dict[str, Any], activity_uri: URIRef, response_uris: dict[str, URIRef]) -> dict[str, URIRef]:
    outcome_by_seed_or_frontier: dict[str, URIRef] = {}
    for index, entry in enumerate(manifest.get("entries", []), start=1):
        outcome_uri = _search_outcome_uri(run_id, index)
        graph.add((outcome_uri, RDF.type, SGP.SearchOutcome))
        graph.add((outcome_uri, PROV.wasGeneratedBy, activity_uri))

        seed_uri = entry.get("seed_uri")
        if isinstance(seed_uri, str):
            graph.add((outcome_uri, SGP.forSeed, URIRef(seed_uri)))
            outcome_by_seed_or_frontier[f"seed:{seed_uri}"] = outcome_uri

        frontier_key = entry.get("frontier_key")
        if isinstance(frontier_key, str):
            outcome_by_seed_or_frontier[frontier_key] = outcome_uri

        status = entry.get("status")
        if isinstance(status, str):
            graph.add((outcome_uri, SGP.processingStatus, Literal(status)))

        match_outcome = entry.get("outcome")
        if isinstance(match_outcome, str):
            graph.add((outcome_uri, SGP.matchOutcome, Literal(match_outcome)))

        query_term = entry.get("search_value")
        if isinstance(query_term, str):
            graph.add((outcome_uri, SGP.queryTerm, Literal(query_term)))

        query_language = entry.get("search_language")
        if isinstance(query_language, str):
            graph.add((outcome_uri, SGP.queryLanguage, Literal(query_language)))

        reason = entry.get("reason")
        if isinstance(reason, str):
            graph.add((outcome_uri, SGP.reason, Literal(reason)))

        filename = entry.get("filename")
        response_uri = response_uris.get(filename) if isinstance(filename, str) else None
        if response_uri is not None:
            graph.add((outcome_uri, PROV.wasDerivedFrom, response_uri))
            graph.add((activity_uri, PROV.used, response_uri))
    return outcome_by_seed_or_frontier


def _stage_candidate_from_json(
    graph: Graph,
    run_id: str,
    candidate: dict[str, Any],
    activity_uri: URIRef,
    outcome_by_key: dict[str, URIRef],
    discovered_from_map: dict[str, list[URIRef]],
    seed_graph: Graph,
) -> None:
    qid = candidate.get("qid")
    if not isinstance(qid, str):
        return
    candidate_uri = _candidate_uri(run_id, qid)
    graph.add((candidate_uri, RDF.type, SGP.CandidateEntity))
    graph.add((candidate_uri, SG.wikidataId, Literal(qid)))
    graph.add((candidate_uri, PROV.wasGeneratedBy, activity_uri))

    label = candidate.get("label")
    if isinstance(label, str) and label:
        graph.add((candidate_uri, RDFS.label, Literal(label)))

    description = candidate.get("description")
    if isinstance(description, str) and description:
        graph.add((candidate_uri, RDFS.comment, Literal(description)))

    for prop, value in (
        (SGP.musicRelevance, candidate.get("musicRelevance")),
        (SGP.walesRelevance, candidate.get("walesRelevance")),
        (SGP.combinedRelevance, candidate.get("combinedRelevance")),
        (SGP.eligibilityReason, candidate.get("eligibilityReason")),
    ):
        if isinstance(value, str):
            graph.add((candidate_uri, prop, Literal(value)))

    frontier_eligible = candidate.get("frontierEligible")
    if isinstance(frontier_eligible, bool):
        graph.add((candidate_uri, SGP.frontierEligible, Literal(frontier_eligible, datatype=XSD.boolean)))

    for list_prop, key in (
        (SGP.discoveredFrom, "discoveredFrom"),
        (SGP.sourceProperty, "sourceProperty"),
        (SGP.queryTerm, "queryTerm"),
        (SGP.queryLanguage, "queryLanguage"),
    ):
        values = candidate.get(key, [])
        if isinstance(values, list):
            for value in values:
                if isinstance(value, str):
                    graph.add((candidate_uri, list_prop, Literal(value)))

    for discovery in candidate.get("discoveredFrom", []):
        if isinstance(discovery, str):
            outcome_uri = outcome_by_key.get(discovery)
            if outcome_uri is not None:
                graph.add((outcome_uri, SGP.hasCandidate, candidate_uri))
            for response_uri in discovered_from_map.get(discovery, []):
                graph.add((candidate_uri, PROV.wasDerivedFrom, response_uri))

    resource_uri = _external_resource_uri(run_id, qid)
    graph.add((resource_uri, RDF.type, SG.ExternalResource))
    graph.add((resource_uri, SG.targetUrl, Literal(f"https://www.wikidata.org/wiki/{qid}", datatype=XSD.anyURI)))
    graph.add((candidate_uri, SG.hasExternalResource, resource_uri))

    if frontier_eligible is not True:
        return

    source_entity_uri = _source_entity_uri(run_id, qid)
    graph.add((source_entity_uri, RDF.type, PROV.Entity))
    source_type = _candidate_type(candidate, seed_graph)
    if source_type is not None:
        graph.add((source_entity_uri, RDF.type, source_type))
    graph.add((source_entity_uri, SG.wikidataId, Literal(qid)))
    graph.add((source_entity_uri, PROV.wasGeneratedBy, activity_uri))
    graph.add((candidate_uri, PROV.specializationOf, source_entity_uri))

    if isinstance(label, str) and label:
        graph.add((source_entity_uri, RDFS.label, Literal(label)))
    if isinstance(description, str) and description:
        graph.add((source_entity_uri, RDFS.comment, Literal(description)))
    graph.add((source_entity_uri, SG.hasExternalResource, resource_uri))
    for discovery in candidate.get("discoveredFrom", []):
        if isinstance(discovery, str):
            for response_uri in discovered_from_map.get(discovery, []):
                graph.add((source_entity_uri, PROV.wasDerivedFrom, response_uri))


def _stage_raw_search_candidates(
    graph: Graph,
    run_id: str,
    manifest: dict[str, Any],
    run_dir: Path,
    activity_uri: URIRef,
    response_uris: dict[str, URIRef],
    seed_graph: Graph,
    outcome_by_key: dict[str, URIRef],
) -> None:
    for entry in manifest.get("entries", []):
        status = entry.get("status")
        seed_uri = entry.get("seed_uri")
        filename = entry.get("filename")
        if status != "processed" or not isinstance(seed_uri, str) or not isinstance(filename, str):
            continue
        response_uri = response_uris.get(filename)
        if response_uri is None:
            continue
        response_path = run_dir / filename
        if not response_path.exists():
            continue
        payload = _load_json(response_path)
        for hit in payload.get("search", []):
            if not isinstance(hit, dict):
                continue
            qid = hit.get("id") or hit.get("title")
            if not isinstance(qid, str):
                continue
            candidate = {
                "qid": qid,
                "label": hit.get("label"),
                "description": hit.get("description"),
                "musicRelevance": "unknown",
                "walesRelevance": "unknown",
                "combinedRelevance": "unknown",
                "frontierEligible": False,
                "eligibilityReason": "raw-search-hit",
                "discoveredFrom": [f"seed:{seed_uri}"],
                "sourceProperty": [],
                "queryTerm": [entry.get("search_value")] if isinstance(entry.get("search_value"), str) else [],
                "queryLanguage": [entry.get("search_language")] if isinstance(entry.get("search_language"), str) else [],
            }
            _stage_candidate_from_json(graph, run_id, candidate, activity_uri, outcome_by_key, {f"seed:{seed_uri}": [response_uri]}, seed_graph)


def _stage_run(run_dir: Path, seed_graph: Graph) -> Path:
    manifest = _load_json(run_dir / "manifest.json")
    run_id = manifest["run_id"]
    candidate_state_path = run_dir / "candidate-state.json"
    candidate_state = _load_json(candidate_state_path) if candidate_state_path.exists() else None

    graph = Graph()
    graph.bind("sg", SG)
    graph.bind("sgp", SGP)
    graph.bind("prov", PROV)
    graph.bind("rdfs", RDFS)
    graph.bind("wd", WD)

    run_base = _run_base_uri(run_id)
    activity_uri = URIRef(run_base + "activity/discovery")
    graph.add((activity_uri, RDF.type, SGP.DiscoveryActivity))
    graph.add((activity_uri, RDFS.label, Literal(f"Wikidata discovery run {run_id}")))
    graph.add((activity_uri, SGP.searchContext, Literal("Wikidata discovery run reconstructed from local raw artifacts.")))
    _add_datetime_literal(graph, activity_uri, PROV.startedAtTime, manifest.get("created_at"))
    _add_datetime_literal(graph, activity_uri, PROV.endedAtTime, manifest.get("completed_at"))

    manifest_uri, response_uris, discovered_from_map = _add_raw_entities(graph, run_id, run_dir, manifest)
    graph.add((activity_uri, PROV.used, manifest_uri))

    for key, value in manifest.get("controls", {}).items():
        if value is None:
            continue
        graph.add((activity_uri, SGP.searchContext, Literal(f"{key}={value}")))

    outcome_by_key = _add_search_outcomes(graph, run_id, manifest, activity_uri, response_uris)

    if candidate_state is not None:
        for candidate in candidate_state.get("candidates", []):
            if isinstance(candidate, dict):
                _stage_candidate_from_json(graph, run_id, candidate, activity_uri, outcome_by_key, discovered_from_map, seed_graph)
    else:
        _stage_raw_search_candidates(graph, run_id, manifest, run_dir, activity_uri, response_uris, seed_graph, outcome_by_key)

    STAGING_WIKIDATA_DIR.mkdir(parents=True, exist_ok=True)
    output_path = STAGING_WIKIDATA_DIR / f"{run_id}.ttl"
    graph.serialize(destination=output_path, format="turtle")
    return output_path


def run_stage(options: StageOptions) -> int:
    run_dirs = _selected_run_dirs(options)
    if not run_dirs:
        print("No matching raw Wikidata runs found.")
        return 1

    seed_graph = _seed_graph()
    outputs = []
    for run_dir in run_dirs:
        outputs.append(_stage_run(run_dir, seed_graph))

    print("Wrote Wikidata staging artifacts:")
    for output in outputs:
        print(f"- {output.relative_to(ROOT)}")
    return 0
