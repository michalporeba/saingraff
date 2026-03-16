from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from rdflib import Graph, Literal, RDF, RDFS, URIRef
from rdflib.namespace import PROV

from saingraff.common import PROMOTIONS_PATH, ROOT, SEED_PATH, SG, SGP


STAGING_WIKIDATA_DIR = ROOT / "data" / "staging" / "wikidata"
DOMAIN_GRAPH_PATH = ROOT / "data" / "graph" / "saingraff.ttl"
PROCESS_GRAPH_PATH = ROOT / "data" / "graph" / "saingraff-process.ttl"


@dataclass(frozen=True)
class GraphBuildOptions:
    all_staging: bool


def _staging_files(options: GraphBuildOptions) -> list[Path]:
    if not STAGING_WIKIDATA_DIR.exists():
        return []
    files = sorted(STAGING_WIKIDATA_DIR.glob("*.ttl"))
    if options.all_staging:
        return files
    return files


def _seed_graph() -> Graph:
    graph = Graph()
    graph.parse(SEED_PATH, format="turtle")
    return graph


def _promotions_graph() -> Graph:
    graph = Graph()
    if PROMOTIONS_PATH.exists():
        graph.parse(PROMOTIONS_PATH, format="turtle")
    return graph


def _staging_graph(files: list[Path]) -> Graph:
    graph = Graph()
    for path in files:
        graph.parse(path, format="turtle")
    return graph


def _wikidata_seed_matches(staging_graph: Graph) -> dict[URIRef, list[URIRef]]:
    matches: dict[URIRef, list[URIRef]] = {}
    for outcome in staging_graph.subjects(RDF.type, SGP.SearchOutcome):
        seed_uri = next((obj for obj in staging_graph.objects(outcome, SGP.forSeed) if isinstance(obj, URIRef)), None)
        if seed_uri is None:
            continue
        candidates = [candidate for candidate in staging_graph.objects(outcome, SGP.hasCandidate) if isinstance(candidate, URIRef)]
        if candidates:
            matches.setdefault(seed_uri, []).extend(candidates)
    return matches


def _canonical_source_entity(staging_graph: Graph, candidate_uri: URIRef) -> URIRef | None:
    return next((obj for obj in staging_graph.objects(candidate_uri, PROV.specializationOf) if isinstance(obj, URIRef)), None)


def _copy_first_literal_if_missing(target_graph: Graph, subject: URIRef, predicate: URIRef, values: list[Literal]) -> None:
    if any(True for _ in target_graph.objects(subject, predicate)):
        return
    if values:
        target_graph.add((subject, predicate, values[0]))


def _copy_external_resources(target_graph: Graph, source_graph: Graph, source_subject: URIRef, target_subject: URIRef | None = None) -> None:
    actual_target = target_subject or source_subject
    for resource in source_graph.objects(source_subject, SG.hasExternalResource):
        if not isinstance(resource, URIRef):
            continue
        target_graph.add((actual_target, SG.hasExternalResource, resource))
        for triple in source_graph.triples((resource, None, None)):
            if str(triple[1]).startswith(str(SG)) or triple[1] in {RDF.type, RDFS.label, RDFS.comment}:
                target_graph.add(triple)


def _merge_seed_enrichment(domain_graph: Graph, process_graph: Graph, staging_graph: Graph) -> None:
    matches = _wikidata_seed_matches(staging_graph)
    for seed_uri, candidate_uris in matches.items():
        unique_candidates: dict[str, URIRef] = {}
        for candidate_uri in candidate_uris:
            wikidata_id = next((obj for obj in staging_graph.objects(candidate_uri, SG.wikidataId) if isinstance(obj, Literal)), None)
            if wikidata_id is None:
                continue
            qid = str(wikidata_id)
            chosen = unique_candidates.get(qid)
            if chosen is None:
                unique_candidates[qid] = candidate_uri
                continue
            chosen_has_source = _canonical_source_entity(staging_graph, chosen) is not None
            current_has_source = _canonical_source_entity(staging_graph, candidate_uri) is not None
            if current_has_source and not chosen_has_source:
                unique_candidates[qid] = candidate_uri
        if len(unique_candidates) != 1:
            continue
        candidate_uri = next(iter(unique_candidates.values()))
        source_entity = _canonical_source_entity(staging_graph, candidate_uri)

        wikidata_id = [obj for obj in staging_graph.objects(candidate_uri, SG.wikidataId) if isinstance(obj, Literal)]
        if wikidata_id:
            _copy_first_literal_if_missing(domain_graph, seed_uri, SG.wikidataId, wikidata_id)

        if source_entity is not None:
            labels = [obj for obj in staging_graph.objects(source_entity, RDFS.label) if isinstance(obj, Literal)]
            types = [obj for obj in staging_graph.objects(source_entity, RDF.type) if isinstance(obj, URIRef) and str(obj).startswith(str(SG))]
            comments = [obj for obj in staging_graph.objects(source_entity, RDFS.comment) if isinstance(obj, Literal)]
            _copy_first_literal_if_missing(domain_graph, seed_uri, RDFS.comment, comments)
            _copy_external_resources(domain_graph, staging_graph, source_entity, seed_uri)
            current_types = {obj for obj in domain_graph.objects(seed_uri, RDF.type)}
            if len(current_types) == 1 and next(iter(current_types)) == SG.Artist:
                for type_uri in types:
                    domain_graph.add((seed_uri, RDF.type, type_uri))
            process_graph.add((seed_uri, PROV.wasDerivedFrom, source_entity))
            if not any(True for _ in domain_graph.objects(seed_uri, RDFS.label)):
                for label in labels[:1]:
                    domain_graph.add((seed_uri, RDFS.label, label))


def _merge_accepted_promotions(domain_graph: Graph, process_graph: Graph, staging_graph: Graph, promotions_graph: Graph) -> None:
    for decision_uri in promotions_graph.subjects(RDF.type, SGP.CurationDecision):
        status = next((str(obj) for obj in promotions_graph.objects(decision_uri, SGP.decisionStatus) if isinstance(obj, Literal)), None)
        if status != "accepted":
            continue
        canonical_entity = next((obj for obj in promotions_graph.objects(decision_uri, SGP.canonicalEntity) if isinstance(obj, URIRef)), None)
        candidate_uri = next((obj for obj in promotions_graph.objects(decision_uri, SGP.reviewedCandidate) if isinstance(obj, URIRef)), None)
        if canonical_entity is None:
            continue
        for triple in promotions_graph.triples((canonical_entity, None, None)):
            domain_graph.add(triple)
        _copy_external_resources(domain_graph, promotions_graph, canonical_entity)
        if candidate_uri is not None:
            source_entity = _canonical_source_entity(staging_graph, candidate_uri)
            process_graph.add((canonical_entity, PROV.wasDerivedFrom, candidate_uri))
            if source_entity is not None:
                process_graph.add((canonical_entity, PROV.wasDerivedFrom, source_entity))


def _add_process_context(process_graph: Graph, staging_graph: Graph) -> None:
    for subject, predicate, obj in staging_graph:
        predicate_str = str(predicate)
        obj_str = str(obj) if isinstance(obj, URIRef) else ""
        if (
            predicate_str.startswith(str(SGP))
            or predicate_str.startswith(str(PROV))
            or obj_str.startswith(str(SGP))
            or obj_str.startswith(str(PROV))
        ):
            process_graph.add((subject, predicate, obj))
            continue
        if isinstance(obj, URIRef) and str(obj).startswith("https://saingraff.org/staging/wikidata/run/"):
            if predicate not in {RDF.type, RDFS.label, RDFS.comment, SG.hasExternalResource, SG.targetUrl, SG.wikidataId}:
                process_graph.add((subject, predicate, obj))


def _add_promotion_process_context(process_graph: Graph, promotions_graph: Graph) -> None:
    for subject, predicate, obj in promotions_graph:
        subject_str = str(subject) if isinstance(subject, URIRef) else ""
        predicate_str = str(predicate)
        obj_str = str(obj) if isinstance(obj, URIRef) else ""
        if (
            subject_str.startswith("https://saingraff.org/curation/")
            or predicate_str.startswith(str(SGP))
            or predicate_str.startswith(str(PROV))
            or obj_str.startswith(str(SGP))
            or obj_str.startswith(str(PROV))
        ):
            process_graph.add((subject, predicate, obj))


def _strip_process_triples(domain_graph: Graph, process_graph: Graph) -> None:
    to_move: list[tuple[URIRef, URIRef, object]] = []
    for triple in domain_graph.triples((None, PROV.wasDerivedFrom, None)):
        to_move.append(triple)
    for subject, predicate, obj in to_move:
        domain_graph.remove((subject, predicate, obj))
        process_graph.add((subject, predicate, obj))


def _bind_graph(graph: Graph) -> None:
    graph.bind("sg", SG)
    graph.bind("sgp", SGP)
    graph.bind("prov", PROV)
    graph.bind("rdfs", RDFS)


def run_graph_build(options: GraphBuildOptions) -> int:
    files = _staging_files(options)
    if not files:
        print("No staging files found.")
        return 1

    domain_graph = _seed_graph()
    promotions_graph = _promotions_graph()
    process_graph = Graph()
    _bind_graph(domain_graph)
    _bind_graph(process_graph)
    staging_graph = _staging_graph(files)
    _merge_seed_enrichment(domain_graph, process_graph, staging_graph)
    _merge_accepted_promotions(domain_graph, process_graph, staging_graph, promotions_graph)
    _add_process_context(process_graph, staging_graph)
    _add_promotion_process_context(process_graph, promotions_graph)
    _strip_process_triples(domain_graph, process_graph)

    DOMAIN_GRAPH_PATH.parent.mkdir(parents=True, exist_ok=True)
    domain_graph.serialize(destination=DOMAIN_GRAPH_PATH, format="turtle")
    process_graph.serialize(destination=PROCESS_GRAPH_PATH, format="turtle")

    print(f"Wrote canonical graph to {DOMAIN_GRAPH_PATH.relative_to(ROOT)}")
    print(f"Wrote process graph to {PROCESS_GRAPH_PATH.relative_to(ROOT)}")
    print(f"- Staging files used: {len(files)}")
    print(f"- Domain triples: {len(domain_graph)}")
    print(f"- Process triples: {len(process_graph)}")
    return 0
