
### Changes

- Introduced `ffun.extractors` as an improvement over `ffun.parsers.feed`. Two modules now work in parallel: `ffun.parsers.feed` (old) is the source of truth, while `ffun.extractors` (new) is being tested for semantic equivalence.
- OPML import now falls back to an outline's `text` attribute when its `title` is absent, so subscriptions exported by readers that omit `title` keep their names.
