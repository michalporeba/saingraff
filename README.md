# SainGraff

SainGraff, "Sound Graph", is an open linked-data project for music in Wales. It aims to build a curated RDF knowledge graph that makes Welsh musical life easier to explore, connect, and study.

## Purpose

Information about Welsh music exists across many public sources, but it is fragmented, inconsistent, and rarely available as a single open dataset ready for analysis. SainGraff exists to bring that material together into a source-aware graph that can support research, curation, and future enrichment.

The project covers music in Wales broadly, while giving explicit attention to the distinct role of Welsh-language music and its cultural networks.

The intended users are researchers, curators, and technically minded readers who want to trace how people, works, places, events, and traditions relate to one another across Welsh musical life.

## Initial scope

The first implementation phase is metadata-graph first. It focuses on building a reliable, provenance-rich graph around:

- artists and groups
- works and releases
- venues, events, and places
- genres and instruments
- sources and external identifiers
- relationships such as origin, performance, influence, and location

The initial goal is not exhaustive coverage. It is to establish a usable foundation that can be expanded carefully over time.

Representative source types include linked open data such as Wikidata, library and archive catalogues, cultural collections, and other public reference sources that can be used responsibly.

## Out of scope for v1

The first phase does not aim to deliver:

- full lyrics or song-text capture
- broad archival digitisation
- exhaustive melody or tune-level coverage
- complete representation of every Welsh music source

These may become later features once the core graph, provenance model, and ingestion workflow are in place.

## Outcomes

SainGraff is intended to produce:

- an open RDF knowledge graph in Turtle format
- a project-specific ontology that can evolve with the dataset
- source-aware ingestion and reconciliation workflows
- append-oriented data processing that preserves how the graph develops
- a solid base for analysis, linking, and future public data publication

## Project shape

This repository is intended to hold both the graph itself and the tooling used to build and maintain it. The dataset and the process around it are part of the same project.

Work on new features is organized through AICA. `PLANS.md` will contain the ordered feature roadmap, and individual implementation-ready feature definitions will live in `plans/*.md`.

The data flow is layered. Curated starting-point facts belong in `data/seed/seed.ttl`, source-specific captures and normalized source outputs are retained separately, and the curated project graph is split into `data/graph/saingraff.ttl` for domain entities and `data/graph/saingraff-process.ttl` for process and provenance material.

Human review decisions about discovered candidates live in `data/curation/promotions.ttl`. This file is the curated bridge between staged discoveries and newly promoted canonical entities.

`data/raw/` is a local replay/cache layer for fetched search results and source responses. It is kept outside version control so data processing can be repeated without unnecessary network access or pressure on remote sources.

## CLI

The local tooling is run through the shared `saingraff` CLI using `uv`.

Validate the ontology and seed data:

```bash
uv run python -m saingraff.cli validate
```

Run raw Wikidata acquisition:

```bash
uv run python -m saingraff.cli ingest wikidata raw
```

Run iterative raw Wikidata crawling:

```bash
uv run python -m saingraff.cli ingest wikidata crawl --max-depth 2
```

Normalize raw Wikidata runs into staging RDF:

```bash
uv run python -m saingraff.cli stage wikidata
```

Build the canonical graph from seed plus staging data:

```bash
uv run python -m saingraff.cli graph build --all-staging
```

Start the interactive staged-candidate review UI:

```bash
uv run python -m saingraff.cli review candidates
```

List staged candidates that still need review non-interactively:

```bash
uv run python -m saingraff.cli review candidates list
```

Inspect one candidate in detail:

```bash
uv run python -m saingraff.cli review candidates show --candidate Q145
```

Accept a candidate into the canonical graph:

```bash
uv run python -m saingraff.cli review candidates accept --candidate Q145 --slug united-kingdom --type Place --label "United Kingdom"
```

Build the static review site from the graph files:

```bash
uv run python -m saingraff.cli site build
```

Useful controls for source acquisition include:

- `--max-runtime-seconds`
- `--max-seeds`
- `--sleep-min-seconds`
- `--sleep-max-seconds`
- `--request-timeout-seconds`
- `--only-seed`
- `--reprocess`
- `--max-depth` for iterative crawling

Example:

```bash
uv run python -m saingraff.cli ingest wikidata raw --max-runtime-seconds 60 --max-seeds 5
```

The crawl command uses pass 0 for seed entities and later passes for newly discovered Wikidata QIDs. It writes per-pass raw manifests and `candidate-state.json` files under `data/raw/wikidata/crawls/`, enriches newly discovered candidate QIDs with their own Wikidata entity payloads so labels and descriptions are retained in raw data, and only promotes candidates into the next frontier when they carry music or Wales relevance signals.

The staging command now stages both one-pass raw runs and crawl passes. For crawl passes it preserves candidate relevance and emits normalized source-specific Wikidata entities alongside process records.

The review commands expose frontier-eligible staged candidates that are not already covered by seeded matches. The default `review candidates` command starts an interactive terminal review loop that shows queue statistics, asks whether to begin reviewing, and then walks candidates one by one with `accept`, `reject`, `defer`, or `abort` actions. Review is intended to work from local staged data only, without live source queries. Review decisions are stored in `data/curation/promotions.ttl` as accepted, rejected, or deferred curation records.

The graph build command enriches seeded canonical entities conservatively from staged records and also materializes accepted reviewed candidates as new canonical entities. It writes `data/graph/saingraff.ttl` for the analysis-friendly `sg:` graph and `data/graph/saingraff-process.ttl` for `sgp:` and provenance data.

The site build command generates a static review site under `site/` with a landing page, type index pages, entity detail pages, and a whole-graph browser over the current domain graph.

## Principles

- prefer open, linkable data where licensing allows
- keep provenance and source lineage visible
- ingest external sources carefully and respectfully
- avoid destructive rewriting of accumulated data
- make long-running processing understandable to humans

## Current state

The repository currently contains background project notes in [SAINGRAFF.md](/media/michal/data/code/saingraff/SAINGRAFF.md) and an early ontology draft in [saingraff.ttl](/media/michal/data/code/saingraff/saingraff.ttl). Those files are starting points rather than a complete implementation.
The ontology is now split between [saingraff.ttl](/media/michal/data/code/saingraff/saingraff.ttl) for domain concepts and [saingraff-process.ttl](/media/michal/data/code/saingraff/saingraff-process.ttl) for discovery and processing concepts.
