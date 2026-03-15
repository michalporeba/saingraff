# Wikidata and Wikipedia Ingestion

## Summary

Build the first structured ingestion path using the curated seed entities as discovery input and Wikidata/Wikipedia as the first external source. This feature should prove the end-to-end path from seed to raw discovery records to normalized staged RDF.

## Key Changes

- Define a seed-driven ingestion command that reads `data/seed/seed.ttl`.
- Use seed labels and external identifiers to discover corresponding Wikidata and, where applicable, Wikipedia records.
- Write append-only raw RDF outputs under `data/raw/wikidata/`.
- Write normalized source-specific RDF under `data/staging/wikidata/`.
- Capture discovery provenance with `sg:DiscoveryActivity` and PROV-O relations.
- Preserve discovered external identifiers and external resources rather than flattening them into ad hoc literals.
- Handle no-match and multi-match cases without silently promoting uncertain results into the canonical graph.

## Public Interfaces / Types

- Input:
  - `data/seed/seed.ttl`
- Output:
  - `data/raw/wikidata/`
  - `data/staging/wikidata/`
- Expected records:
  - source records for Wikidata/Wikipedia findings
  - external resource entities for discovered pages or endpoints
  - candidate or normalized entities linked back to discovery activities

## Test Cases And Scenarios

- A seed entity with only a label can trigger a discovery attempt.
- A seed entity with a known external identifier can be resolved directly when possible.
- A clear single match produces raw and staging records with provenance.
- A no-match result is recorded without inventing a canonical entity.
- A multi-match result remains traceable and unresolved until reconciliation.

## Assumptions And Defaults

- Structured external identifiers are preferred over free-text matching when available.
- Raw collection must remain append-only.
- This feature stops at raw and staging outputs; it does not assemble the canonical graph.

