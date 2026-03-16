# Candidate Review And Promotion

## Summary

Add a human review step between staging and canonical graph build so discovered candidates can be inspected and explicitly accepted, rejected, or deferred.

## Scope

- Add a repo-tracked curation file at `data/curation/promotions.ttl`.
- Add CLI review commands for listing, showing, and deciding staged candidates.
- Update graph build so accepted decisions create canonical `sg:` entities.
- Keep rejected and deferred candidates out of the canonical graph.

## Outputs

- `data/curation/promotions.ttl`
- `uv run python -m saingraff.cli review candidates list`
- `uv run python -m saingraff.cli review candidates show`
- `uv run python -m saingraff.cli review candidates accept`
- `uv run python -m saingraff.cli review candidates reject`
- `uv run python -m saingraff.cli review candidates defer`

## Constraints

- Do not auto-promote undecided candidates.
- Keep review decisions separate from `data/seed/seed.ttl`.
- Use RDF/Turtle for persisted review decisions.
- Preserve provenance from accepted canonical entities back to staged candidates and source entities.
