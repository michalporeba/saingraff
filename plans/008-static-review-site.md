# Static Review Site

## Summary

Generate a static review site from the split graph outputs so the collected domain data and its discovered structures can be browsed without running a server-side application.

## Scope

- Build a static site from `data/graph/saingraff.ttl` and `data/graph/saingraff-process.ttl`.
- Generate:
  - a landing page
  - type-organized index pages
  - entity detail pages
  - a whole-graph explorer page
- Keep the build in Python.
- Keep process/provenance data collapsed on entity pages and out of the main graph explorer by default.

## Outputs

- `site/index.html`
- `site/types/*.html`
- `site/entities/*.html`
- `site/graph/index.html`
- `site/assets/*`

## Constraints

- No Node or separate frontend toolchain.
- The site must be buildable offline from local graph files.
- The whole-graph explorer should use browser-side JSON generated during the site build.
