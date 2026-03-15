# Architectural Decision Records

This document records the current technical decisions for SainGraff. Unless a later ADR supersedes them, these decisions are the default constraints for implementation.

## ADR-001: Represent the dataset as RDF in Turtle

- Status: Accepted
- Context: SainGraff is intended to be an open linked dataset with strong interoperability and graph-style relationships between people, works, places, events, and sources.
- Decision: Store the core dataset as RDF and use Turtle (`.ttl`) as the primary repository format.
- Consequences: The project remains compatible with linked-data tooling and external graph datasets, but contributors must work with RDF concepts and graph-oriented processing rather than simpler tabular-only models.

## ADR-002: Use a hybrid ontology strategy

- Status: Accepted
- Context: The domain needs project-specific modelling, but many concepts such as provenance, basic descriptive metadata, and parts of music representation already have established RDF vocabularies.
- Decision: Maintain a SainGraff ontology for project-specific concepts while reusing stable standard vocabularies and relevant music ontologies where they fit.
- Consequences: The project avoids unnecessary reinvention and stays interoperable, but the custom ontology must be maintained deliberately and extended with restraint.

## ADR-003: Prioritize provenance-rich metadata before deep content capture

- Status: Accepted
- Context: The main early challenge is collecting, linking, and reconciling fragmented records from multiple sources, not exhaustive capture of every textual or musical artefact.
- Decision: The first implementation phase focuses on metadata entities and relationships with explicit provenance and source linkage. Full lyrics capture, broad archival digitisation, and exhaustive melody coverage are deferred.
- Consequences: Early implementation stays tractable and auditable, but some richer use cases will remain out of scope until the core graph is stable.

## ADR-004: Build the processing stack in Python with uv and rdflib

- Status: Accepted
- Context: The project needs practical tooling for data ingestion, transformation, and RDF manipulation with reproducible local environments.
- Decision: Use Python as the primary implementation language, `uv` for dependency and environment management, and `rdflib` as the baseline RDF library.
- Consequences: The project aligns with a mature data-processing ecosystem and a lightweight environment workflow, but implementation should stay disciplined rather than growing a large bespoke framework too early.

## ADR-005: Keep ingestion source-specific and restartable

- Status: Accepted
- Context: Sources differ in structure, quality, access method, rate limits, and licensing. Failures and interruptions should not require rebuilding everything from scratch.
- Decision: Organize collection and transformation as separate source-oriented workflows that can be run independently and resumed safely.
- Consequences: Pipelines will be easier to debug and operate incrementally, but the project must manage multiple ingestion paths instead of a single monolithic flow.

## ADR-006: Preserve lineage and avoid destructive rewriting

- Status: Accepted
- Context: Data will evolve through repeated extraction, verification, deconfliction, and linking. Trust depends on knowing where assertions came from and how they changed.
- Decision: Treat processing as append-oriented wherever practical and record source references, processing context, and reconciliation steps so changes remain auditable.
- Consequences: The dataset will be easier to inspect and rebuild conceptually, but storage layout and downstream tooling must account for history and lineage rather than assuming one canonical overwrite-in-place state.

## ADR-007: Respect source constraints during collection

- Status: Accepted
- Context: SainGraff depends on external public sources, some of which may have limited technical capacity or licensing restrictions.
- Decision: Ingestion workflows must account for licensing, `robots.txt`, and source stability concerns, including rate limiting and handling responses such as HTTP `425` and `429`.
- Consequences: Collection will be slower and sometimes incomplete, but the project remains sustainable, polite, and easier to defend operationally.

## ADR-008: Keep external identifiers as first-class links

- Status: Accepted
- Context: Entity reconciliation and interoperability depend on preserving links to wider cultural and bibliographic ecosystems.
- Decision: Preserve stable external identifiers, especially Wikidata IDs, and support additional identifiers such as ISNI, MusicBrainz, and Discogs where available.
- Consequences: The graph can connect outward instead of becoming an isolated local dataset, but ingestion and curation need to distinguish between locally asserted facts and externally referenced identifiers.

## ADR-009: Keep the dataset and its tooling in one repository

- Status: Accepted
- Context: At this stage the ontology, ingestion logic, and evolving graph structure are tightly coupled and likely to change together.
- Decision: Use this repository for both graph artefacts and the tooling or process definitions used to build and maintain them.
- Consequences: Iteration stays simple and visible in one place, but contributors must keep project documents and implementation artifacts organized so the repository does not become ambiguous.

## ADR-010: Use a layered storage model with an explicit seed dataset

- Status: Accepted
- Context: The project needs a clear place for manually curated starting-point facts, while also preserving raw source captures, normalized source outputs, and a reconciled graph that can be regenerated over time.
- Decision: Use four persistent data layers:
  `data/seed/seed.ttl` for curated seed facts,
  `data/raw/<source>/` for append-only source captures,
  `data/staging/<source>/` for normalized source-specific RDF,
  and `data/graph/saingraff.ttl` for the current curated graph.
- Consequences: The project gets a stable restart point and a clear distinction between seed assertions, harvested facts, staged normalization, and the curated graph, but implementation must preserve traceability between layers rather than collapsing them into one file.

## ADR-011: Treat the curated graph as canonical and the seed file as the canonical starting point

- Status: Accepted
- Context: Different layers serve different purposes. Without a clear canonical view, contributors may treat raw source data, staging outputs, and curated assertions as equally authoritative.
- Decision: Treat `data/graph/saingraff.ttl` as the canonical project dataset and `data/seed/seed.ttl` as the canonical restart and discovery input. Raw and staging layers are retained for lineage, replay, and debugging, but are not the main consumer-facing graph.
- Consequences: Downstream use can rely on one curated graph, and ingestion can restart from a stable seed file, but the project must maintain provenance links so curated assertions can still be traced back through staging and source captures.

## ADR-012: Treat raw source output as local replay data, not repository data

- Status: Accepted
- Context: Source collection may involve slow network calls, rate limits, throttling, or temporary blocking. The project needs to replay normalization and processing without repeatedly hitting remote services.
- Decision: Use `data/raw/<source>/` to store the direct results of source searches or fetches for each run. For structured sources this may be query results; for websites it may include fetched page content or similar source-native payloads. `data/raw/` is local-only and must be excluded from git.
- Consequences: Processing can be rerun offline from previously fetched data, but raw storage is not treated as a published or curated project artifact and must be managed as local cache/history.

## ADR-013: Partition raw and staging artifacts by source run

- Status: Accepted
- Context: Provenance and replay are clearer when fetched data and normalized outputs can be tied directly to a single execution of a source ingestion process.
- Decision: Each source run produces one raw artifact set and one staging artifact set, identified by source and timestamp or stable run ID. Raw and staging remain source-partitioned rather than being merged into one rolling file or split immediately per seed entity.
- Consequences: Replay and traceability stay straightforward, but downstream processing must handle multiple run artifacts over time rather than assuming one source file per source.

## ADR-014: Separate domain and process ontology namespaces

- Status: Accepted
- Context: The main SainGraff ontology should focus on domain concepts such as artists, places, works, venues, and sources. Search, discovery, staging, and workflow support concepts are different in character and should not obscure the principal graph model.
- Decision: Keep domain concepts in the `sg:` namespace and split process/discovery concepts into a separate `sgp:` namespace and ontology file. Use `PascalCase` for classes and `lowerCamelCase` for properties consistently across both namespaces.
- Consequences: The domain ontology stays cleaner and easier to reason about, while staging and ingestion code must use two namespaces explicitly and validation must cover both ontology files.
