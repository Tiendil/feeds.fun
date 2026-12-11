
### Changes

- Introduced `ffun.extractors` as an improvement over `ffun.parsers.feed`. Two modules now work in parallel: `ffun.parsers.feed` (old) is the source of truth, while `ffun.extractors` (new) is being tested for semantic equivalence.
- OPML import now reports a regular `malformed_opml` error when an RSS outline has no `xmlUrl`, instead of failing with a server error.
