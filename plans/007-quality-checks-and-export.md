# Quality Checks and Export

## Summary

Add repeatable validation and export-oriented checks so the ontology, seed, staged data, and canonical graph can be trusted and reused as the project grows.

## Key Changes

- Add repeatable RDF syntax validation for ontology, seed, staging, and canonical graph files.
- Add lightweight semantic checks for:
  - expected class usage
  - required provenance links in raw/staging data
  - canonical graph exclusion of unresolved candidates
- Define a basic export or packaging step for the canonical graph.
- Ensure validation can run after ingestion and after reconciliation.
- Record failure modes clearly enough that an agent can restart work from `WIP.md` and fix them.

## Public Interfaces / Types

- Validation commands or scripts for:
  - ontology
  - seed
  - staging
  - canonical graph
- Export target:
  - canonical graph package or published Turtle artifact

## Test Cases And Scenarios

- Invalid Turtle fails validation clearly.
- A staged entity missing provenance fails the appropriate quality check.
- The canonical graph passes RDF validation and excludes unresolved candidate entities.
- Export produces a consistent artifact from the current canonical graph.

## Assumptions And Defaults

- Validation should remain lightweight and local at first.
- Export can stay simple in the first version; the main goal is trust and repeatability.
