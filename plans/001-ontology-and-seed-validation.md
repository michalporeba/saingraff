# Ontology and Seed Validation

## Summary

Validate the current ontology and curated seed dataset before any ingestion work starts. The goal is to confirm that the ontology parses as RDF, the seed parses against it cleanly, and the current modeling choices are internally consistent enough to support source ingestion.

## Key Changes

- Add the minimum project scaffolding needed to validate RDF locally with Python, `uv`, and `rdflib`.
- Parse `saingraff.ttl` and `data/seed/seed.ttl` as Turtle during validation runs.
- Verify that the seed only contains canonical curated entities and does not use raw/staging-only concepts such as candidate entities.
- Check that current ontology terms used by the seed exist and have coherent ranges/domains where declared.
- Resolve immediate inconsistencies discovered during validation, including label style, type usage, and broken/missing predicates.
- Record any ontology limitations that are acceptable for now versus those that must be fixed before ingestion.

## Public Interfaces / Types

- Validation target files:
  - `saingraff.ttl`
  - `data/seed/seed.ttl`
- Expected output:
  - a repeatable validation command
  - failure messages that identify invalid RDF or missing ontology terms

## Test Cases And Scenarios

- The ontology parses successfully as Turtle.
- The seed parses successfully as Turtle.
- Every `sg:` term used in the seed exists in the ontology.
- Seed entities use canonical classes only and do not rely on raw/staging-only concepts.
- Bilingual labels such as Cardiff/Caerdydd remain one entity with multiple labels.

## Assumptions And Defaults

- Validation should fail fast on RDF syntax errors.
- This feature may tighten the ontology and seed, but it should not broaden project scope.
- No ingestion code should be started before this feature is complete.

