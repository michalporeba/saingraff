# Reconciliation and Canonical Graph Assembly

## Summary

Merge staged source facts into `data/graph/saingraff.ttl` and define the first canonical graph assembly process. The goal is to produce one curated graph while preserving traceability back to seed, staging, and raw layers.

## Key Changes

- Define how canonical entities are selected or confirmed from staged records.
- Merge identifiers, labels, and location/origin links conservatively.
- Keep provenance links from canonical entities or canonical assertions back to staged/source records.
- Avoid promoting unresolved candidates into the canonical graph.
- Define how reruns update the canonical graph without deleting historical raw captures.
- Produce the first repeatable graph-assembly command or workflow.

## Public Interfaces / Types

- Canonical output:
  - `data/graph/saingraff.ttl`
- Inputs:
  - `data/seed/seed.ttl`
  - `data/staging/<source>/`
- Reconciliation targets:
  - canonical artist, organisation, venue, event, place, and external resource entities

## Test Cases And Scenarios

- A staged Wikidata record can be reconciled onto an existing seeded canonical entity.
- A staged record with conflicting labels remains traceable without overwriting history blindly.
- Unresolved candidates remain out of the canonical graph.
- The canonical graph can be rebuilt from seed plus retained staging/raw layers.

## Assumptions And Defaults

- The canonical graph remains a single Turtle file at this stage.
- Reconciliation is conservative and traceability-first.
- This feature prioritizes entity assembly over advanced deconfliction policies.

