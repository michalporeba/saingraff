from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import re
from pathlib import Path
import sys

from rdflib import Graph, Literal, RDF, RDFS, URIRef
from rdflib.namespace import PROV, XSD

from saingraff.common import CURATION_DIR, PROMOTIONS_PATH, ROOT, SEED_PATH, SG, SGP


STAGING_WIKIDATA_DIR = ROOT / "data" / "staging" / "wikidata"

VALID_CANONICAL_TYPES = {
    str(SG.PersonArtist): SG.PersonArtist,
    str(SG.GroupArtist): SG.GroupArtist,
    str(SG.Organisation): SG.Organisation,
    str(SG.Release): SG.Release,
    str(SG.Work): SG.Work,
    str(SG.Venue): SG.Venue,
    str(SG.Event): SG.Event,
    str(SG.Place): SG.Place,
    str(SG.Genre): SG.Genre,
    str(SG.Instrument): SG.Instrument,
    "PersonArtist": SG.PersonArtist,
    "GroupArtist": SG.GroupArtist,
    "Organisation": SG.Organisation,
    "Release": SG.Release,
    "Work": SG.Work,
    "Venue": SG.Venue,
    "Event": SG.Event,
    "Place": SG.Place,
    "Genre": SG.Genre,
    "Instrument": SG.Instrument,
}


@dataclass(frozen=True)
class CandidateRecord:
    candidate_uri: URIRef
    source_entity_uri: URIRef | None
    qid: str | None
    label: str | None
    description: str | None
    combined_relevance: str | None
    music_relevance: str | None
    wales_relevance: str | None
    frontier_eligible: bool
    decision_status: str | None
    decision_uri: URIRef | None
    canonical_entity_uri: URIRef | None


ACCEPTABLE_CHOICES = {"a", "r", "d", "q"}


def _bind_graph(graph: Graph) -> None:
    graph.bind("sg", SG)
    graph.bind("sgp", SGP)
    graph.bind("prov", PROV)
    graph.bind("rdfs", RDFS)


def _load_staging_graph() -> Graph:
    graph = Graph()
    for path in sorted(STAGING_WIKIDATA_DIR.glob("*.ttl")):
        graph.parse(path, format="turtle")
    return graph


def _load_seed_graph() -> Graph:
    graph = Graph()
    graph.parse(SEED_PATH, format="turtle")
    return graph


def _load_promotions_graph() -> Graph:
    graph = Graph()
    _bind_graph(graph)
    if PROMOTIONS_PATH.exists():
        graph.parse(PROMOTIONS_PATH, format="turtle")
    return graph


def _decision_status_map(promotions_graph: Graph, staging_graph: Graph) -> tuple[dict[URIRef, tuple[str, URIRef, URIRef | None]], dict[str, tuple[str, URIRef, URIRef | None]]]:
    by_candidate: dict[URIRef, tuple[str, URIRef, URIRef | None]] = {}
    by_qid: dict[str, tuple[str, URIRef, URIRef | None]] = {}
    for decision_uri in promotions_graph.subjects(RDF.type, SGP.CurationDecision):
        status = next((str(obj) for obj in promotions_graph.objects(decision_uri, SGP.decisionStatus) if isinstance(obj, Literal)), None)
        candidate_uri = next((obj for obj in promotions_graph.objects(decision_uri, SGP.reviewedCandidate) if isinstance(obj, URIRef)), None)
        canonical_entity_uri = next((obj for obj in promotions_graph.objects(decision_uri, SGP.canonicalEntity) if isinstance(obj, URIRef)), None)
        if status is None or candidate_uri is None:
            continue
        by_candidate[candidate_uri] = (status, decision_uri, canonical_entity_uri)
        qid = next((str(obj) for obj in staging_graph.objects(candidate_uri, SG.wikidataId) if isinstance(obj, Literal)), None)
        if qid:
            by_qid[qid] = (status, decision_uri, canonical_entity_uri)
    return by_candidate, by_qid


def _seed_wikidata_ids(seed_graph: Graph) -> set[str]:
    return {
        str(obj)
        for _, _, obj in seed_graph.triples((None, SG.wikidataId, None))
        if isinstance(obj, Literal)
    }


def _seed_matched_staging_qids(staging_graph: Graph) -> set[str]:
    qids: set[str] = set()
    for outcome in staging_graph.subjects(RDF.type, SGP.SearchOutcome):
        if not any(isinstance(obj, URIRef) for obj in staging_graph.objects(outcome, SGP.forSeed)):
            continue
        match_outcome = _first_literal(staging_graph, outcome, SGP.matchOutcome)
        candidate_qids: list[str] = []
        for candidate_uri in staging_graph.objects(outcome, SGP.hasCandidate):
            if not isinstance(candidate_uri, URIRef):
                continue
            qid = _first_literal(staging_graph, candidate_uri, SG.wikidataId)
            if qid:
                candidate_qids.append(qid)
        unique_qids = sorted(set(candidate_qids))
        if match_outcome == "single-match" and len(unique_qids) == 1:
            qids.add(unique_qids[0])
    return qids


def _bool_value(graph: Graph, subject: URIRef, predicate: URIRef) -> bool:
    value = next((obj for obj in graph.objects(subject, predicate) if isinstance(obj, Literal)), None)
    if value is None:
        return False
    text = str(value).strip().lower()
    return text in {"true", "1", "yes"}


def _first_literal(graph: Graph, subject: URIRef, predicate: URIRef) -> str | None:
    literal = next((obj for obj in graph.objects(subject, predicate) if isinstance(obj, Literal)), None)
    return str(literal) if literal is not None else None


def _source_entity(graph: Graph, candidate_uri: URIRef) -> URIRef | None:
    return next((obj for obj in graph.objects(candidate_uri, PROV.specializationOf) if isinstance(obj, URIRef)), None)


def _candidate_records(include_decided: bool = False, include_deferred: bool = False) -> list[CandidateRecord]:
    staging_graph = _load_staging_graph()
    seed_graph = _load_seed_graph()
    promotions_graph = _load_promotions_graph()
    by_candidate, by_qid = _decision_status_map(promotions_graph, staging_graph)
    seed_qids = _seed_wikidata_ids(seed_graph)
    seed_qids.update(_seed_matched_staging_qids(staging_graph))

    records: dict[str, CandidateRecord] = {}
    for candidate_uri in sorted(set(staging_graph.subjects(RDF.type, SGP.CandidateEntity)), key=str):
        qid = _first_literal(staging_graph, candidate_uri, SG.wikidataId)
        if not qid:
            continue
        if qid in seed_qids:
            continue
        source_entity_uri = _source_entity(staging_graph, candidate_uri)
        frontier_eligible = _bool_value(staging_graph, candidate_uri, SGP.frontierEligible)
        if not frontier_eligible or source_entity_uri is None:
            continue

        decision_tuple = by_candidate.get(candidate_uri) or by_qid.get(qid)
        decision_status = decision_tuple[0] if decision_tuple else None
        decision_uri = decision_tuple[1] if decision_tuple else None
        canonical_entity_uri = decision_tuple[2] if decision_tuple else None
        if not include_decided and decision_status in {"accepted", "rejected"}:
            continue
        if not include_deferred and decision_status == "deferred":
            continue

        label = _first_literal(staging_graph, candidate_uri, RDFS.label)
        if label is None and source_entity_uri is not None:
            label = _first_literal(staging_graph, source_entity_uri, RDFS.label)
        description = _first_literal(staging_graph, candidate_uri, RDFS.comment)
        if description is None and source_entity_uri is not None:
            description = _first_literal(staging_graph, source_entity_uri, RDFS.comment)

        record = CandidateRecord(
            candidate_uri=candidate_uri,
            source_entity_uri=source_entity_uri,
            qid=qid,
            label=label,
            description=description,
            combined_relevance=_first_literal(staging_graph, candidate_uri, SGP.combinedRelevance),
            music_relevance=_first_literal(staging_graph, candidate_uri, SGP.musicRelevance),
            wales_relevance=_first_literal(staging_graph, candidate_uri, SGP.walesRelevance),
            frontier_eligible=frontier_eligible,
            decision_status=decision_status,
            decision_uri=decision_uri,
            canonical_entity_uri=canonical_entity_uri,
        )
        existing = records.get(qid)
        score = (1 if label else 0) + (1 if description else 0)
        existing_score = 0
        if existing is not None:
            existing_score = (1 if existing.label else 0) + (1 if existing.description else 0)
        if existing is None or score > existing_score or (score == existing_score and str(candidate_uri) > str(existing.candidate_uri)):
            records[qid] = record
    return sorted(records.values(), key=lambda item: ((item.label or ""), item.qid or ""))


def _resolve_candidate(identifier: str) -> CandidateRecord | None:
    identifier = identifier.strip()
    records = _candidate_records(include_decided=True, include_deferred=True)
    if identifier.startswith("http://") or identifier.startswith("https://"):
        for record in records:
            if str(record.candidate_uri) == identifier:
                return record
        return None
    normalized = identifier.upper()
    if re.fullmatch(r"Q[0-9]+", normalized):
        for record in records:
            if record.qid == normalized:
                return record
    return None


def _sanitize_slug(slug: str) -> str:
    slug = slug.strip().lower()
    slug = re.sub(r"[^a-z0-9-]+", "-", slug)
    slug = re.sub(r"-{2,}", "-", slug).strip("-")
    if not slug:
        raise ValueError("Slug must contain at least one ASCII letter or digit.")
    return slug


def _decision_uri(qid: str) -> URIRef:
    return URIRef(f"https://saingraff.org/curation/decision/wikidata-{qid.lower()}")


def _remove_subject_subgraph(graph: Graph, subject: URIRef) -> None:
    related_resources = [
        obj
        for obj in graph.objects(subject, SG.hasExternalResource)
        if isinstance(obj, URIRef)
    ]
    for triple in list(graph.triples((subject, None, None))):
        graph.remove(triple)
    for resource_uri in related_resources:
        for triple in list(graph.triples((resource_uri, None, None))):
            graph.remove(triple)


def _write_promotions_graph(graph: Graph) -> None:
    CURATION_DIR.mkdir(parents=True, exist_ok=True)
    _bind_graph(graph)
    graph.serialize(destination=PROMOTIONS_PATH, format="turtle")


def _remove_existing_decision(graph: Graph, decision_uri: URIRef) -> None:
    old_canonical = next((obj for obj in graph.objects(decision_uri, SGP.canonicalEntity) if isinstance(obj, URIRef)), None)
    if old_canonical is not None:
        _remove_subject_subgraph(graph, old_canonical)
    for triple in list(graph.triples((decision_uri, None, None))):
        graph.remove(triple)


def _copy_resource_subgraph(source_graph: Graph, target_graph: Graph, resource_uri: URIRef) -> None:
    for triple in source_graph.triples((resource_uri, None, None)):
        target_graph.add(triple)


def _canonical_type(type_name: str) -> URIRef:
    type_uri = VALID_CANONICAL_TYPES.get(type_name)
    if type_uri is None:
        raise ValueError(f"Unsupported canonical type: {type_name}")
    return type_uri


def list_candidates(include_deferred: bool = False, include_decided: bool = False) -> int:
    records = _candidate_records(include_decided=include_decided, include_deferred=include_deferred)
    if not records:
        print("No review candidates found.")
        return 0
    for record in records:
        label = record.label or "(no label)"
        status = record.decision_status or "pending"
        print(
            f"{record.qid}\t{label}\t{record.combined_relevance or 'unknown'}\t{status}\t{record.candidate_uri}"
        )
    print(f"\nCandidates listed: {len(records)}")
    return 0


def _candidate_source_types(staging_graph: Graph, record: CandidateRecord) -> list[URIRef]:
    if record.source_entity_uri is None:
        return []
    return [
        obj
        for obj in staging_graph.objects(record.source_entity_uri, RDF.type)
        if isinstance(obj, URIRef) and str(obj).startswith(str(SG))
    ]


def _candidate_lines(staging_graph: Graph, record: CandidateRecord) -> list[str]:
    lines = [
        f"Candidate: {record.candidate_uri}",
        f"QID: {record.qid or '-'}",
        f"Label: {record.label or '-'}",
        f"Description: {record.description or '-'}",
        f"Combined relevance: {record.combined_relevance or '-'}",
        f"Music relevance: {record.music_relevance or '-'}",
        f"Wales relevance: {record.wales_relevance or '-'}",
        f"Frontier eligible: {'yes' if record.frontier_eligible else 'no'}",
        f"Decision status: {record.decision_status or 'pending'}",
    ]
    if record.canonical_entity_uri is not None:
        lines.append(f"Canonical entity: {record.canonical_entity_uri}")
    if record.source_entity_uri is not None:
        lines.append(f"Source entity: {record.source_entity_uri}")
        source_types = _candidate_source_types(staging_graph, record)
        if source_types:
            lines.append("Suggested type(s):")
            for type_uri in source_types:
                lines.append(f"- {type_uri}")
    discoveries = [str(obj) for obj in staging_graph.objects(record.candidate_uri, SGP.discoveredFrom) if isinstance(obj, Literal)]
    if discoveries:
        lines.append("Discovered from:")
        for value in discoveries:
            lines.append(f"- {value}")
    properties = [str(obj) for obj in staging_graph.objects(record.candidate_uri, SGP.sourceProperty) if isinstance(obj, Literal)]
    if properties:
        lines.append("Source properties:")
        for value in properties:
            lines.append(f"- {value}")
    derivations = [str(obj) for obj in staging_graph.objects(record.candidate_uri, PROV.wasDerivedFrom) if isinstance(obj, URIRef)]
    if derivations:
        lines.append("Derived from:")
        for value in derivations:
            lines.append(f"- {value}")
    if record.qid:
        lines.append(f"Wikidata: https://www.wikidata.org/wiki/{record.qid}")
    return lines


def show_candidate(identifier: str) -> int:
    record = _resolve_candidate(identifier)
    if record is None:
        print(f"No staged candidate found for {identifier}.")
        return 1
    staging_graph = _load_staging_graph()
    for line in _candidate_lines(staging_graph, record):
        print(line)
    return 0


def accept_candidate(identifier: str, slug: str, type_name: str, label_override: str | None, note: str | None) -> int:
    record = _resolve_candidate(identifier)
    if record is None or record.qid is None:
        print(f"No staged candidate found for {identifier}.")
        return 1

    canonical_uri = URIRef(f"https://saingraff.org/entity/{_sanitize_slug(slug)}")
    canonical_type = _canonical_type(type_name)
    label = label_override or record.label
    if not label:
        print("Accepted promotions need a label. Use --label to provide one.")
        return 1

    staging_graph = _load_staging_graph()
    promotions_graph = _load_promotions_graph()
    decision_uri = _decision_uri(record.qid)
    _remove_existing_decision(promotions_graph, decision_uri)

    promotions_graph.add((decision_uri, RDF.type, SGP.CurationDecision))
    promotions_graph.add((decision_uri, SGP.decisionStatus, Literal("accepted")))
    promotions_graph.add((decision_uri, SGP.reviewedCandidate, record.candidate_uri))
    promotions_graph.add((decision_uri, SGP.canonicalEntity, canonical_uri))
    promotions_graph.add((decision_uri, SGP.canonicalType, canonical_type))
    promotions_graph.add((decision_uri, SGP.decidedAt, Literal(datetime.now(timezone.utc).isoformat(), datatype=XSD.dateTime)))
    if note:
        promotions_graph.add((decision_uri, SGP.decisionNote, Literal(note)))

    promotions_graph.add((canonical_uri, RDF.type, canonical_type))
    promotions_graph.add((canonical_uri, RDFS.label, Literal(label)))
    promotions_graph.add((canonical_uri, SG.wikidataId, Literal(record.qid)))

    description = record.description
    if description:
        promotions_graph.add((canonical_uri, RDFS.comment, Literal(description)))

    source_entity_uri = record.source_entity_uri
    resource_uris: set[URIRef] = set()
    if source_entity_uri is not None:
        for resource_uri in staging_graph.objects(source_entity_uri, SG.hasExternalResource):
            if isinstance(resource_uri, URIRef):
                promotions_graph.add((canonical_uri, SG.hasExternalResource, resource_uri))
                resource_uris.add(resource_uri)
    for resource_uri in staging_graph.objects(record.candidate_uri, SG.hasExternalResource):
        if isinstance(resource_uri, URIRef):
            promotions_graph.add((canonical_uri, SG.hasExternalResource, resource_uri))
            resource_uris.add(resource_uri)
    for resource_uri in resource_uris:
        _copy_resource_subgraph(staging_graph, promotions_graph, resource_uri)

    _write_promotions_graph(promotions_graph)
    print(f"Accepted {record.qid} as {canonical_uri}")
    return 0


def reject_candidate(identifier: str, note: str | None) -> int:
    return _record_non_accept_decision(identifier=identifier, status="rejected", note=note)


def defer_candidate(identifier: str, note: str | None) -> int:
    return _record_non_accept_decision(identifier=identifier, status="deferred", note=note)


def _record_non_accept_decision(identifier: str, status: str, note: str | None) -> int:
    record = _resolve_candidate(identifier)
    if record is None or record.qid is None:
        print(f"No staged candidate found for {identifier}.")
        return 1
    promotions_graph = _load_promotions_graph()
    decision_uri = _decision_uri(record.qid)
    _remove_existing_decision(promotions_graph, decision_uri)
    promotions_graph.add((decision_uri, RDF.type, SGP.CurationDecision))
    promotions_graph.add((decision_uri, SGP.decisionStatus, Literal(status)))
    promotions_graph.add((decision_uri, SGP.reviewedCandidate, record.candidate_uri))
    promotions_graph.add((decision_uri, SGP.decidedAt, Literal(datetime.now(timezone.utc).isoformat(), datatype=XSD.dateTime)))
    if note:
        promotions_graph.add((decision_uri, SGP.decisionNote, Literal(note)))
    _write_promotions_graph(promotions_graph)
    print(f"{status.capitalize()} {record.qid}")
    return 0


def _clear_screen() -> None:
    if sys.stdout.isatty():
        print("\033[2J\033[H", end="")


def _prompt(text: str) -> str:
    try:
        return input(text)
    except EOFError:
        return ""


def _default_slug(record: CandidateRecord) -> str:
    if record.label:
        return _sanitize_slug(record.label)
    return _sanitize_slug(record.qid or "candidate")


def _default_type(record: CandidateRecord) -> str:
    staging_graph = _load_staging_graph()
    for type_uri in _candidate_source_types(staging_graph, record):
        for key, value in VALID_CANONICAL_TYPES.items():
            if value == type_uri and not key.startswith("https://"):
                return key
    if record.wales_relevance == "yes" and record.music_relevance != "yes":
        return "Place"
    return "Work"


def _summary_lines(records: list[CandidateRecord]) -> list[str]:
    combined_counts: dict[str, int] = {}
    for record in records:
        key = record.combined_relevance or "unknown"
        combined_counts[key] = combined_counts.get(key, 0) + 1
    ordered_keys = ["both", "music-only", "wales-only", "neither", "unknown"]
    summary = [f"Pending candidates: {len(records)}"]
    for key in ordered_keys:
        if key in combined_counts:
            summary.append(f"- {key}: {combined_counts[key]}")
    return summary


def review_candidates_interactive(include_deferred: bool = False) -> int:
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        print("Interactive review requires a TTY.")
        return 1

    records = _candidate_records(include_decided=False, include_deferred=include_deferred)
    _clear_screen()
    print("SainGraff Candidate Review")
    print()
    if not records:
        print("No review candidates found.")
        return 0
    for line in _summary_lines(records):
        print(line)
    print()
    start = _prompt("Review candidates now? [y/N]: ").strip().lower()
    if start not in {"y", "yes"}:
        print("Review aborted before starting.")
        return 0

    index = 0
    while index < len(records):
        records = _candidate_records(include_decided=False, include_deferred=include_deferred)
        if index >= len(records):
            break
        record = records[index]
        staging_graph = _load_staging_graph()
        _clear_screen()
        print("SainGraff Candidate Review")
        print(f"Candidate {index + 1} of {len(records)}")
        print()
        for line in _candidate_lines(staging_graph, record):
            print(line)
        print()
        print("[a] accept  [r] reject  [d] defer  [q] abort")
        choice = _prompt("Choose action: ").strip().lower()
        if choice not in ACCEPTABLE_CHOICES:
            continue
        if choice == "q":
            print("Review aborted.")
            return 0
        if choice == "a":
            suggested_slug = _default_slug(record)
            suggested_type = _default_type(record)
            slug = _prompt(f"Slug [{suggested_slug}]: ").strip() or suggested_slug
            type_name = _prompt(f"Type [{suggested_type}]: ").strip() or suggested_type
            label = _prompt(f"Label [{record.label or ''}]: ").strip() or record.label
            note = _prompt("Note [optional]: ").strip() or None
            status = accept_candidate(
                identifier=record.qid or str(record.candidate_uri),
                slug=slug,
                type_name=type_name,
                label_override=label,
                note=note,
            )
            if status != 0:
                _prompt("Accept failed. Press Enter to continue.")
                continue
        elif choice == "r":
            note = _prompt("Reject note [optional]: ").strip() or None
            status = reject_candidate(identifier=record.qid or str(record.candidate_uri), note=note)
            if status != 0:
                _prompt("Reject failed. Press Enter to continue.")
                continue
        elif choice == "d":
            note = _prompt("Defer note [optional]: ").strip() or None
            status = defer_candidate(identifier=record.qid or str(record.candidate_uri), note=note)
            if status != 0:
                _prompt("Defer failed. Press Enter to continue.")
                continue
        index += 1

    _clear_screen()
    print("Review complete.")
    remaining = _candidate_records(include_decided=False, include_deferred=include_deferred)
    for line in _summary_lines(remaining):
        print(line)
    return 0
