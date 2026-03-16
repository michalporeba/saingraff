from __future__ import annotations

from collections import defaultdict
import sys

from rdflib import Graph, Literal, RDF, RDFS, OWL, URIRef
from rdflib.namespace import XSD

from saingraff.common import ONTOLOGY_PATH, PROCESS_ONTOLOGY_PATH, PROMOTIONS_PATH, SEED_PATH, SG, SGP


CANONICAL_SEED_TYPES = {
    SG.Artist,
    SG.PersonArtist,
    SG.GroupArtist,
    SG.Organisation,
    SG.Release,
    SG.Work,
    SG.Venue,
    SG.Event,
    SG.Place,
    SG.Genre,
    SG.Instrument,
}

NON_CANONICAL_SEED_TYPES = {
    SGP.CandidateEntity,
    SGP.DiscoveryActivity,
    SGP.SearchOutcome,
    SG.Source,
    SG.ExternalResource,
}


def parse_graph(path) -> Graph:
    graph = Graph()
    graph.parse(path, format="turtle")
    return graph


def ontology_terms(graph: Graph) -> set[URIRef]:
    terms: set[URIRef] = set()
    allowed_kinds = {OWL.Class, OWL.ObjectProperty, OWL.DatatypeProperty, OWL.Ontology}
    for subject, _, kind in graph.triples((None, RDF.type, None)):
        if (
            isinstance(subject, URIRef)
            and (str(subject).startswith(str(SG)) or str(subject).startswith(str(SGP)))
            and kind in allowed_kinds
        ):
            terms.add(subject)
    return terms


def subclass_closure(graph: Graph) -> dict[URIRef, set[URIRef]]:
    direct: dict[URIRef, set[URIRef]] = defaultdict(set)
    nodes: set[URIRef] = set()
    for child, _, parent in graph.triples((None, RDFS.subClassOf, None)):
        if isinstance(child, URIRef) and isinstance(parent, URIRef):
            direct[child].add(parent)
            nodes.add(child)
            nodes.add(parent)

    closure: dict[URIRef, set[URIRef]] = {node: set() for node in nodes}
    for node in nodes:
        stack = list(direct.get(node, ()))
        while stack:
            parent = stack.pop()
            if parent in closure[node]:
                continue
            closure[node].add(parent)
            stack.extend(direct.get(parent, ()))
    return closure


def entity_types(graph: Graph, entity: URIRef) -> set[URIRef]:
    return {obj for obj in graph.objects(entity, RDF.type) if isinstance(obj, URIRef)}


def type_matches(actual_types: set[URIRef], expected: URIRef, closure: dict[URIRef, set[URIRef]]) -> bool:
    for actual in actual_types:
        if actual == expected or expected in closure.get(actual, set()):
            return True
    return False


def validate_seed_against_ontology(ontology: Graph, seed: Graph) -> list[str]:
    errors: list[str] = []
    terms = ontology_terms(ontology)
    closure = subclass_closure(ontology)

    for _, predicate, obj in seed:
        for term in (predicate, obj):
            if isinstance(term, URIRef) and (
                str(term).startswith(str(SG)) or str(term).startswith(str(SGP))
            ) and term not in terms:
                errors.append(f"Undefined ontology term used in seed: {term}")

    for subject, _, seed_type in seed.triples((None, RDF.type, None)):
        if seed_type in NON_CANONICAL_SEED_TYPES:
            errors.append(f"Seed entity uses non-canonical type {seed_type}: {subject}")
        if (
            (str(seed_type).startswith(str(SG)) or str(seed_type).startswith(str(SGP)))
            and seed_type not in CANONICAL_SEED_TYPES
            and seed_type not in NON_CANONICAL_SEED_TYPES
        ):
            errors.append(f"Seed entity uses unsupported seed type {seed_type}: {subject}")

    domains: dict[URIRef, set[URIRef]] = defaultdict(set)
    ranges: dict[URIRef, set[URIRef]] = defaultdict(set)
    for predicate, _, domain in ontology.triples((None, RDFS.domain, None)):
        if isinstance(predicate, URIRef) and isinstance(domain, URIRef):
            domains[predicate].add(domain)
    for predicate, _, range_ in ontology.triples((None, RDFS.range, None)):
        if isinstance(predicate, URIRef) and isinstance(range_, URIRef):
            ranges[predicate].add(range_)

    for subject, predicate, obj in seed:
        if predicate in domains:
            actual_subject_types = entity_types(seed, subject)
            if not actual_subject_types:
                errors.append(f"Seed subject has no rdf:type for domain check: {subject}")
            elif not any(type_matches(actual_subject_types, expected, closure) for expected in domains[predicate]):
                expected_names = ", ".join(sorted(str(item) for item in domains[predicate]))
                errors.append(
                    f"Domain mismatch for {predicate}: {subject} has types {sorted(str(t) for t in actual_subject_types)} "
                    f"but expected one of [{expected_names}]"
                )

        if predicate in ranges:
            expected_ranges = ranges[predicate]
            if isinstance(obj, URIRef):
                actual_object_types = entity_types(seed, obj)
                if not actual_object_types:
                    errors.append(f"Seed object has no rdf:type for range check: {obj}")
                elif not any(type_matches(actual_object_types, expected, closure) for expected in expected_ranges):
                    expected_names = ", ".join(sorted(str(item) for item in expected_ranges))
                    errors.append(
                        f"Range mismatch for {predicate}: {obj} has types {sorted(str(t) for t in actual_object_types)} "
                        f"but expected one of [{expected_names}]"
                    )
            elif isinstance(obj, Literal):
                if XSD.string in expected_ranges and obj.datatype is None:
                    continue
                if obj.datatype and obj.datatype in expected_ranges:
                    continue
                if expected_ranges == {RDFS.Literal}:
                    continue
                expected_names = ", ".join(sorted(str(item) for item in expected_ranges))
                errors.append(
                    f"Literal range mismatch for {predicate}: {obj.n3()} expected one of [{expected_names}]"
                )

    return sorted(set(errors))


def validate_terms_against_ontology(ontology: Graph, graph: Graph, label: str) -> list[str]:
    errors: list[str] = []
    terms = ontology_terms(ontology)
    for _, predicate, obj in graph:
        for term in (predicate, obj):
            if isinstance(term, URIRef) and (
                str(term).startswith(str(SG)) or str(term).startswith(str(SGP))
            ) and term not in terms:
                errors.append(f"Undefined ontology term used in {label}: {term}")
    return sorted(set(errors))


def run_validation() -> int:
    try:
        ontology = parse_graph(ONTOLOGY_PATH)
        ontology.parse(PROCESS_ONTOLOGY_PATH, format="turtle")
        seed = parse_graph(SEED_PATH)
        promotions = parse_graph(PROMOTIONS_PATH) if PROMOTIONS_PATH.exists() else Graph()
    except Exception as exc:  # noqa: BLE001
        print(f"Validation failed during RDF parsing: {exc}", file=sys.stderr)
        return 1

    errors = validate_seed_against_ontology(ontology, seed)
    errors.extend(validate_terms_against_ontology(ontology, promotions, "promotions"))
    if errors:
        print("Validation failed:", file=sys.stderr)
        for error in errors:
            print(f"- {error}", file=sys.stderr)
        return 1

    print("Validation passed.")
    print(f"- Parsed ontology: {ONTOLOGY_PATH.name}")
    print(f"- Parsed process ontology: {PROCESS_ONTOLOGY_PATH.name}")
    print(f"- Parsed seed: {SEED_PATH.relative_to(SEED_PATH.parents[2])}")
    if PROMOTIONS_PATH.exists():
        print(f"- Parsed promotions: {PROMOTIONS_PATH.relative_to(PROMOTIONS_PATH.parents[2])}")
    print(f"- Ontology triples: {len(ontology)}")
    print(f"- Seed triples: {len(seed)}")
    if PROMOTIONS_PATH.exists():
        print(f"- Promotions triples: {len(promotions)}")
    return 0
