from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import json
from pathlib import Path
from typing import Any

from rdflib import Graph, Literal, Namespace, RDF, RDFS, URIRef
from rdflib.namespace import PROV, XSD

from saingraff.common import RAW_DIR, ROOT, SG, SGP


RAW_WIKIDATA_DIR = RAW_DIR / "wikidata"
STAGING_WIKIDATA_DIR = ROOT / "data" / "staging" / "wikidata"
WD = Namespace("http://www.wikidata.org/entity/")


@dataclass(frozen=True)
class StageOptions:
    run_id: str | None
    latest: bool
    all_runs: bool


def _run_dirs() -> list[Path]:
    if not RAW_WIKIDATA_DIR.exists():
        return []
    return sorted(path for path in RAW_WIKIDATA_DIR.iterdir() if path.is_dir() and (path / "manifest.json").exists())


def _selected_run_dirs(options: StageOptions) -> list[Path]:
    run_dirs = _run_dirs()
    if options.all_runs:
        return run_dirs
    if options.run_id:
        run_dir = RAW_WIKIDATA_DIR / options.run_id
        return [run_dir] if (run_dir / "manifest.json").exists() else []
    if options.latest:
        return run_dirs[-1:] if run_dirs else []
    return run_dirs[-1:] if run_dirs else []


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


def _candidate_uri(run_id: str, seed_slug: str, qid: str) -> URIRef:
    return URIRef(_run_base_uri(run_id) + f"candidate/{_safe_fragment(seed_slug)}/{qid}")


def _external_resource_uri(run_id: str, qid: str) -> URIRef:
    return URIRef(_run_base_uri(run_id) + f"resource/{qid}")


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


def _add_raw_entities(graph: Graph, run_id: str, run_dir: Path, manifest: dict[str, Any]) -> tuple[URIRef, dict[str, URIRef]]:
    manifest_uri = URIRef(_run_base_uri(run_id) + "raw/manifest")
    manifest_path = run_dir / "manifest.json"
    graph.add((manifest_uri, RDF.type, PROV.Entity))
    graph.add((manifest_uri, RDFS.label, Literal(f"Wikidata raw manifest {run_id}")))
    graph.add((manifest_uri, PROV.atLocation, Literal(str(manifest_path.relative_to(ROOT)))))

    response_uris: dict[str, URIRef] = {}
    for entry in manifest.get("entries", []):
        filename = entry.get("filename")
        if not isinstance(filename, str):
            continue
        response_uri = _response_entity_uri(run_id, filename)
        response_uris[filename] = response_uri
        response_path = run_dir / filename
        graph.add((response_uri, RDF.type, PROV.Entity))
        graph.add((response_uri, RDFS.label, Literal(f"Wikidata raw response {filename}")))
        graph.add((response_uri, PROV.atLocation, Literal(str(response_path.relative_to(ROOT)))))
        graph.add((response_uri, PROV.wasDerivedFrom, manifest_uri))
    return manifest_uri, response_uris


def _add_candidate_entities(
    graph: Graph,
    run_id: str,
    outcome_uri: URIRef,
    response_uri: URIRef,
    seed_slug: str,
    payload: dict[str, Any],
    activity_uri: URIRef,
) -> None:
    for hit in payload.get("search", []):
        if not isinstance(hit, dict):
            continue
        qid = hit.get("id") or hit.get("title")
        if not isinstance(qid, str) or not qid:
            continue
        candidate_uri = _candidate_uri(run_id, seed_slug, qid)
        graph.add((candidate_uri, RDF.type, SGP.CandidateEntity))
        graph.add((candidate_uri, SG.wikidataId, Literal(qid)))
        graph.add((candidate_uri, PROV.wasDerivedFrom, response_uri))
        graph.add((candidate_uri, PROV.wasGeneratedBy, activity_uri))
        graph.add((outcome_uri, SGP.hasCandidate, candidate_uri))

        label = hit.get("label")
        if isinstance(label, str) and label:
            graph.add((candidate_uri, RDFS.label, Literal(label)))

        description = hit.get("description")
        if isinstance(description, str) and description:
            graph.add((candidate_uri, RDFS.comment, Literal(description)))

        url = _normalize_url(hit)
        if url:
            resource_uri = _external_resource_uri(run_id, qid)
            graph.add((resource_uri, RDF.type, SG.ExternalResource))
            graph.add((resource_uri, SG.targetUrl, Literal(url, datatype=XSD.anyURI)))
            graph.add((candidate_uri, SG.hasExternalResource, resource_uri))


def _stage_run(run_dir: Path) -> Path:
    manifest_path = run_dir / "manifest.json"
    manifest = _load_json(manifest_path)
    run_id = manifest["run_id"]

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
    graph.add((activity_uri, SGP.searchContext, Literal("Wikidata raw discovery run reconstructed from local raw artifacts.")))
    _add_datetime_literal(graph, activity_uri, PROV.startedAtTime, manifest.get("created_at"))
    _add_datetime_literal(graph, activity_uri, PROV.endedAtTime, manifest.get("completed_at"))

    manifest_uri, response_uris = _add_raw_entities(graph, run_id, run_dir, manifest)
    graph.add((activity_uri, PROV.used, manifest_uri))

    for key, value in manifest.get("controls", {}).items():
        if value is None:
            continue
        graph.add((activity_uri, SGP.searchContext, Literal(f"{key}={value}")))

    entries = manifest.get("entries", [])
    for index, entry in enumerate(entries, start=1):
        outcome_uri = _search_outcome_uri(run_id, index)
        graph.add((outcome_uri, RDF.type, SGP.SearchOutcome))
        graph.add((outcome_uri, PROV.wasGeneratedBy, activity_uri))

        seed_uri = entry.get("seed_uri")
        if isinstance(seed_uri, str):
            graph.add((outcome_uri, SGP.forSeed, URIRef(seed_uri)))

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

        if status == "processed" and response_uri is not None and isinstance(seed_uri, str):
            response_path = run_dir / filename
            if response_path.exists():
                payload = _load_json(response_path)
                seed_slug = seed_uri.rstrip("/").rsplit("/", 1)[-1]
                _add_candidate_entities(graph, run_id, outcome_uri, response_uri, seed_slug, payload, activity_uri)

    STAGING_WIKIDATA_DIR.mkdir(parents=True, exist_ok=True)
    output_path = STAGING_WIKIDATA_DIR / f"{run_id}.ttl"
    graph.serialize(destination=output_path, format="turtle")
    return output_path


def run_stage(options: StageOptions) -> int:
    run_dirs = _selected_run_dirs(options)
    if not run_dirs:
        print("No matching raw Wikidata runs found.")
        return 1

    outputs = []
    for run_dir in run_dirs:
        outputs.append(_stage_run(run_dir))

    print("Wrote Wikidata staging artifacts:")
    for output in outputs:
        print(f"- {output.relative_to(ROOT)}")
    return 0
