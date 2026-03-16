# Implementation Plans

This file is the ordered roadmap for SainGraff. New features must be defined in `plans/*.md`, and those plan files become immutable once implementation of that feature starts.

Statuses:

- `planned`
- `in progress`
- `done`
- `blocked`

| Order | Feature | Status | Plan | Purpose |
| --- | --- | --- | --- | --- |
| 1 | Ontology and seed validation | done | [plans/001-ontology-and-seed-validation.md](/media/michal/data/code/saingraff/plans/001-ontology-and-seed-validation.md) | Validate the current ontology and seed so ingestion starts from a coherent RDF model. |
| 2 | Discovery and storage conventions | done | [plans/002-discovery-and-storage-conventions.md](/media/michal/data/code/saingraff/plans/002-discovery-and-storage-conventions.md) | Define how raw, staging, and graph layers store discovery activities, candidate entities, and provenance. |
| 3 | Wikidata and Wikipedia ingestion | done | [plans/003-wikidata-ingestion.md](/media/michal/data/code/saingraff/plans/003-wikidata-ingestion.md) | Build the first structured ingestion flow from seed entities into raw and staging RDF. |
| 4 | Source normalization and provenance | done | [plans/004-source-normalization-and-provenance.md](/media/michal/data/code/saingraff/plans/004-source-normalization-and-provenance.md) | Standardize how source records, external resources, and PROV-O activity metadata are represented. |
| 5 | Iterative raw crawling | done | [plans/004b-iterative-raw-crawling.md](/media/michal/data/code/saingraff/plans/004b-iterative-raw-crawling.md) | Extend raw acquisition into a seed-led crawler that reuses discovered source-native identifiers across passes. |
| 6 | Reconciliation and canonical graph assembly | done | [plans/005-reconciliation-and-canonical-graph.md](/media/michal/data/code/saingraff/plans/005-reconciliation-and-canonical-graph.md) | Merge staged source facts into the canonical curated graph with traceability back to source layers. |
| 7 | Secondary source ingestion | planned | [plans/006-secondary-source-ingestion.md](/media/michal/data/code/saingraff/plans/006-secondary-source-ingestion.md) | Add a second source adapter after the first ingestion path is proven. |
| 8 | Quality checks and export | planned | [plans/007-quality-checks-and-export.md](/media/michal/data/code/saingraff/plans/007-quality-checks-and-export.md) | Add repeatable validation and basic export checks so the dataset can be curated safely. |
| 9 | Static review site | done | [plans/008-static-review-site.md](/media/michal/data/code/saingraff/plans/008-static-review-site.md) | Generate a static browseable review site from the split domain and process graphs. |
| 10 | Candidate review and promotion | done | [plans/009-candidate-review-and-promotion.md](/media/michal/data/code/saingraff/plans/009-candidate-review-and-promotion.md) | Add a CLI-first workflow for reviewing staged candidates and promoting accepted ones into the canonical graph. |
