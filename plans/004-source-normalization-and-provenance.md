# Source Normalization and Provenance

## Summary

Standardize how ingested source data is normalized into a consistent RDF shape while preserving enough provenance to trace every normalized record back to the discovery activity and source record that produced it.

## Key Changes

- Define a normalization pattern for person artists, group artists, organisations, places, events, venues, and external resources.
- Define how normalized identifiers are stored without losing their source context.
- Use PROV-O consistently to link normalized entities to the activities and source entities they were derived from.
- Distinguish between:
  - canonical curated entities
  - normalized source-specific entities
  - unresolved candidate entities
- Standardize label handling:
  - canonical labels
  - alternate labels
  - discovered labels where language or type may be uncertain
- Define how source pages, publication pages, and catalogue records become `sg:ExternalResource` entities.

## Public Interfaces / Types

- Source-normalized RDF shape for staging files.
- PROV-O-based lineage from normalized records to discovery activity and source record.
- Reusable normalized handling for labels, identifiers, and external resources.

## Test Cases And Scenarios

- The same person discovered from different Wikidata/Wikipedia records normalizes to a consistent source-specific staging shape.
- A discovered label with uncertain language can remain staged without polluting canonical labels.
- An external page can be represented as an `sg:ExternalResource` linked from the source entity.
- A normalized staged entity remains traceable to the discovery activity that found it.

## Assumptions And Defaults

- Normalization happens in staging, not in the canonical graph.
- The staging shape should be stable enough for multiple sources to converge on later.
- This feature may refine ontology usage but should avoid major ontology redesign.

