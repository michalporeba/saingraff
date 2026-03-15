# ADR

This document records the current technical decisions for SainGraff. These decisions set the default direction for implementation unless they are explicitly superseded by a later decision.

## ADR-001: Represent the dataset as RDF in Turtle

- Status: accepted
- Decision: Store the core project data as RDF, with Turtle (`.ttl`) as the primary source format in the repository.
- Why: RDF matches the project's linked-data goals, supports graph-style querying and enrichment, and keeps the data interoperable with external knowledge sources.

## ADR-002: Use a project-specific ontology with standard RDF vocabularies where possible

- Status: accepted
- Decision: Maintain a SainGraff ontology for project-specific concepts, while reusing established RDF vocabularies and music-related ontologies where they fit.
- Why: The domain is specific enough to require local modelling, but the project should avoid inventing terms where stable standards already exist.

## ADR-003: Prioritize provenance-rich metadata before deep content capture

- Status: accepted
- Decision: The first implementation phase will focus on metadata entities and relationships, with explicit provenance and source linkage. Full lyrics, broad archival digitisation, and exhaustive melody coverage are deferred.
- Why: The core project risk is fragmentation and reconciliation, not the absence of raw text alone. A reliable metadata graph creates a safer base for later expansion.

## ADR-004: Build the processing stack in Python, managed with uv

- Status: accepted
- Decision: Use Python as the primary implementation language and `uv` for environment and dependency management. Use `rdflib` as the baseline RDF library.
- Why: Python is well suited to data ingestion and transformation work, `uv` keeps environments reproducible with low overhead, and `rdflib` is a practical default for RDF handling.

## ADR-005: Keep ingestion source-specific and restartable

- Status: accepted
- Decision: Structure data collection as separate source-oriented ingestion workflows that can be run independently and resumed without rebuilding the entire graph.
- Why: Sources differ in structure, quality, licensing, and rate limits. Independent pipelines make failures easier to isolate and simplify incremental progress.

## ADR-006: Preserve lineage and avoid destructive rewriting

- Status: accepted
- Decision: Treat data processing as append-oriented wherever practical. Record source references, processing context, and reconciliation steps so changes remain auditable over time.
- Why: The graph will evolve through repeated extraction, review, and deconfliction. Preserving lineage is necessary for trust, debugging, and future curation.

## ADR-007: Respect source constraints during collection

- Status: accepted
- Decision: Ingestion workflows must account for licensing, `robots.txt`, and source stability concerns, including rate limiting and handling responses such as HTTP `425` and `429`.
- Why: The project depends on external public sources and must be sustainable, polite, and legally defensible.

## ADR-008: Keep external identifiers as first-class links

- Status: accepted
- Decision: Preserve stable external identifiers, especially Wikidata IDs, and support additional identifiers such as ISNI, MusicBrainz, and Discogs where available.
- Why: External identifiers improve reconciliation, reduce duplication, and allow SainGraff to connect to wider cultural datasets instead of becoming a closed island.

## ADR-009: Co-locate the dataset and its tooling in one repository

- Status: accepted
- Decision: Use this repository for both the graph artefacts and the tooling/process definitions used to build and maintain them.
- Why: For this project stage, the data model and the ingestion process are tightly coupled, and keeping them together simplifies iteration and review.
