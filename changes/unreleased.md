
### Migration

- For agent tooling, use Depmesh 0.3.0 with the version 2 configuration. If you already have a shared harness checkout, update it with `mise run harness:load`.

### Changes

- Introduced `ffun.extractors` as an improvement over `ffun.parsers.feed`. Two modules now work in parallel: `ffun.parsers.feed` (old) is the source of truth, while `ffun.extractors` (new) is being tested for semantic equivalence.
- Switched agent configuration generation to local copies of shared instructions and worker roles. Replaced the separate catalog installation tasks with `mise run harness:install`.
- Migrated Depmesh to bidirectional rules for specifications and tests.
- [#551](https://github.com/Tiendil/feeds.fun/pull/551) — Fixed a server error when importing OPML files containing RSS outlines with a missing or blank `xmlUrl` attribute.
