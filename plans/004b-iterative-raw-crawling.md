# Iterative Raw Crawling

## Summary

Extend raw acquisition from a one-pass seed lookup into an iterative, source-specific crawler. The first pass starts from curated seed entities, later passes use source-native identifiers discovered in raw output, and crawling stops when the configured depth is reached or no new eligible frontier nodes remain.

This feature is raw-only. It does not depend on staging RDF and it does not reconcile discovered nodes into the canonical graph.

## Scope

- Add a raw crawl command for Wikidata under the shared CLI.
- Keep the frontier in raw storage, not in staging RDF.
- Derive next-pass frontier nodes from raw payloads only.
- Deduplicate frontier nodes by source-specific stable identifier.
- Persist crawl state so later sessions can continue from previously discovered but unprocessed nodes.

## Inputs

- `data/seed/seed.ttl`
- prior raw Wikidata manifests and crawl manifests under `data/raw/wikidata/`

## Outputs

- one crawl directory per crawl run under `data/raw/wikidata/crawls/<crawl-id>/`
- one manifest per pass under `pass-XX/manifest.json`
- one crawl summary manifest at `data/raw/wikidata/crawls/<crawl-id>/crawl.json`
- raw source-native response payloads under each pass directory

## Expected behavior

- Pass 0 uses only seed entities.
- Later passes use frontier nodes discovered in earlier raw payloads.
- Search hits with stable Wikidata QIDs become eligible frontier nodes.
- Entity payloads can expand the frontier through linked Wikidata item claims.
- Already processed frontier nodes are skipped unless reprocessing is requested.
- A crawl can stop on depth, runtime, or empty frontier without losing progress.

## Constraints

- Keep raw payloads source-native and append-only.
- Do not depend on staging output to decide the next frontier.
- Do not write unresolved candidates into the canonical graph.
