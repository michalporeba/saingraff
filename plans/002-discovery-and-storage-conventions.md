# Discovery and Storage Conventions

## Summary

Define the concrete RDF storage conventions for `data/raw`, `data/staging`, and `data/graph`, including how discovery activities, candidate entities, source records, and external resources are represented across those layers.

## Key Changes

- Define directory and file naming conventions for source-partitioned raw and staging outputs.
- Specify what RDF goes into each persistent layer:
  - `data/raw/<source>/` for append-only source captures
  - `data/staging/<source>/` for normalized source-specific RDF
  - `data/graph/saingraff.ttl` for the canonical curated graph
- Define how `sg:DiscoveryActivity`, `sg:CandidateEntity`, `sg:Source`, and `sg:ExternalResource` are used in raw and staging data.
- Standardize minimal activity metadata:
  - search term
  - search context
  - start/end time
  - source used
  - generating script or agent when known
- Define URI conventions for:
  - discovery activities
  - candidate entities
  - external resources
  - source records
- Define what is preserved across layers versus what is promoted into the canonical graph.

## Public Interfaces / Types

- Persistent layer contracts:
  - `data/raw/<source>/`
  - `data/staging/<source>/`
  - `data/graph/saingraff.ttl`
- Core RDF record types:
  - `sg:DiscoveryActivity`
  - `sg:CandidateEntity`
  - `sg:Source`
  - `sg:ExternalResource`

## Test Cases And Scenarios

- A discovery run can produce a raw RDF file with a discovery activity, source record, and candidate entities.
- A staging file can normalize the same findings without losing provenance back to the raw layer.
- A canonical entity in the graph can be traced to staged and raw records through PROV-O relations.
- A URL discovered during ingestion is stored as an external resource entity, not a direct literal on the domain entity.

## Assumptions And Defaults

- Raw and staging files stay source-partitioned.
- Provenance is activity-centered by default.
- The canonical graph should not contain unresolved candidate entities.

