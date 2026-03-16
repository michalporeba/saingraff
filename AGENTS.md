# AGENTS

This file tells agents how to work in the SainGraff repository. Follow these instructions unless a later project document explicitly supersedes them.

## Non-negotiables

- Read `README.md` and `ADR.md` before making substantive changes.
- Do not modify `SAINGRAFF.md`.
- Do not start implementation of a new feature without a corresponding `plans/*.md` file.
- Once implementation starts on a feature, do not edit its `plans/*.md` file.
- Do not delete provenance, overwrite accumulated graph history, or silently drop external identifiers.
- Respect source licensing, `robots.txt`, and rate limits in any ingestion work.

## Source of truth

Use project documents in this order:

1. `README.md` for project purpose, scope, and outcomes
2. `ADR.md` for accepted technical direction
3. `PLANS.md` for feature order and current roadmap
4. `plans/*.md` for implementation-ready feature definitions
5. `WIP.md` for restart context during active work

`SAINGRAFF.md` is background material only. Do not treat it as a maintained project document and do not modify it.

## Planning workflow

- New features must be defined in `plans/*.md`.
- Each feature plan should be specific enough to implement without further design work.
- `PLANS.md` should contain the ordered list of planned features and link to the relevant `plans/*.md` files.
- Once implementation starts on a feature, its `plans/*.md` file becomes immutable.
- If the planned approach becomes invalid, create a new plan file and update `PLANS.md` rather than rewriting the old plan.

## Working state

- Use `WIP.md` as temporary working memory for an in-progress agent session.
- `WIP.md` should make it possible to resume interrupted work without relying on chat history alone.
- Keep `WIP.md` concise and factual: current task, latest decisions, remaining steps, blockers, and verification status.
- `WIP.md` is not a source of long-term project truth and should not replace `README.md`, `ADR.md`, `PLANS.md`, or feature plans.
- `WIP.md` must be ignored by git.

## Project constraints

- Treat the graph as RDF, with Turtle as the primary repository format.
- Preserve provenance, source references, and external identifiers as first-class data.
- Prefer append-oriented processing and avoid destructive rewriting of accumulated data.
- Structure ingestion so source-specific workflows can run independently and be restarted safely.
- Respect source licensing, `robots.txt`, and rate limits.
- Keep the first implementation phase focused on metadata and relationships, not full lyrics or broad digitisation.

## Data layers

- Put curated starting-point facts in `data/seed/seed.ttl`.
- Store human review decisions for staged candidates in `data/curation/promotions.ttl`.
- Treat `data/raw/<source>/` as append-only local source capture storage.
- Store direct fetched/search output in `data/raw/<source>/`, such as query results or fetched page content.
- Store raw-derived crawl state such as frontier and candidate classification alongside source run artifacts, for example per-pass `candidate-state.json`.
- Keep `data/raw/` out of git; it is for local replay and offline processing, not for versioned curated data.
- Partition raw artifacts by source run, using a timestamp or stable run ID.
- Use `data/staging/<source>/` for normalized source-specific RDF that is ready for reconciliation.
- Partition staging artifacts by source run so they remain traceable to one raw run.
- Treat `data/graph/saingraff.ttl` as the canonical curated domain graph for the project.
- Treat `data/graph/saingraff-process.ttl` as the paired process/provenance graph for the project.
- Do not mix raw harvested observations into `data/seed/seed.ttl`.
- Do not treat raw or staging outputs as the final project graph.

## Expectations for agents

- Do not start implementation work for a new feature until a corresponding `plans/*.md` file exists.
- Keep changes aligned with the current ADRs; if a task conflicts with them, propose a new ADR instead of silently diverging.
- When updating project documents, keep them succinct and useful to both human readers and future agents.
- Prefer explicit status over implied status. If work is partial, record what is done and what remains.
- Treat examples, commands, and file paths in project docs as factual commitments. Do not add speculative setup steps or nonexistent scripts just to make documents look complete.
- Validate ontology and seed changes with `uv run python -m saingraff.cli validate`.
- Use `uv run python -m saingraff.cli ingest wikidata raw` for raw-only Wikidata acquisition.
- Use `uv run python -m saingraff.cli ingest wikidata crawl` for iterative raw crawling from seeds and previously discovered frontier nodes.
- In the Wikidata crawl, only promote discovered candidates into frontier when they show music or Wales relevance; do not treat every linked QID as eligible.
- During Wikidata crawl, enrich newly discovered candidate QIDs with their own entity payloads so labels and descriptions are available later without live review-time queries.
- Use `uv run python -m saingraff.cli stage wikidata` to normalize raw Wikidata runs into staging RDF.
- Use `uv run python -m saingraff.cli review candidates` for the interactive terminal review flow over staged promotion candidates.
- Use `uv run python -m saingraff.cli review candidates list` to see staged promotion candidates non-interactively.
- Use `uv run python -m saingraff.cli review candidates show --candidate <qid-or-uri>` to inspect one staged candidate before deciding.
- Record accept/reject/defer decisions through the `review candidates` CLI commands so `data/curation/promotions.ttl` stays as the source of truth for promotions.
- Use `uv run python -m saingraff.cli graph build --all-staging` to assemble the current split graph outputs from seed and staged source data.
- Do not auto-promote undecided candidates into the canonical graph; only accepted reviewed candidates should create new canonical entities.
- Use `uv run python -m saingraff.cli site build` to generate the static review site from the split graph outputs.
