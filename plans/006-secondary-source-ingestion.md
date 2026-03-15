# Secondary Source Ingestion

## Summary

Add a second source ingestion path after the first structured workflow is proven. This feature exists to validate that the ontology, storage model, and provenance design work across more than one source type.

## Key Changes

- Implement a second source adapter using the established raw/staging conventions.
- Default target source: Ty Cerdd.
- Reuse the same discovery, source, external resource, and provenance modeling patterns as the first source.
- Document any source-specific normalization rules needed beyond the Wikidata path.
- Surface the first real cross-source reconciliation cases for canonical entities already present in the seed.

## Public Interfaces / Types

- New source-partitioned outputs under:
  - `data/raw/<second-source>/`
  - `data/staging/<second-source>/`
- Same discovery/provenance model as the first source.

## Test Cases And Scenarios

- A seed entity can be looked up in the second source and produce raw/staging records.
- Records from the second source can coexist with Wikidata-derived records without breaking the staging model.
- Cross-source matches can be prepared for reconciliation without collapsing uncertain records too early.

## Assumptions And Defaults

- Ty Cerdd is the default second source unless later blocked by access, licensing, or structure constraints.
- This feature should not redefine the storage model; it should exercise it.

