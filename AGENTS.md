# AGENTS

This file tells agents how to work in the SainGraff repository. Follow these instructions unless a later project document explicitly supersedes them.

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

## Expectations for agents

- Do not start implementation work for a new feature until a corresponding `plans/*.md` file exists.
- Keep changes aligned with the current ADRs; if a task conflicts with them, propose a new ADR instead of silently diverging.
- When updating project documents, keep them succinct and useful to both human readers and future agents.
- Prefer explicit status over implied status. If work is partial, record what is done and what remains.
