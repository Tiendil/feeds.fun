
### Migration

- Run `ffun migrate` before starting the updated backend.
- If you load feeds from internal IPv4 or IPv6 addresses, you should configure `FFUN_IP_WHITELIST` to allow those addresses. Otherwise, the loader will reject them and the feeds will fail to load.
- ff-716 — If you explicitly list `ffun.integrations.plugins.reddit:construct` in `FFUN_INTEGRATIONS_INTEGRATIONS`, remove that entry before upgrading.

### Changes

- Introduced `ffun.extractors` as an improvement over `ffun.parsers.feed`. Two modules now work in parallel: `ffun.parsers.feed` (old) is the source of truth, while `ffun.extractors` (new) is being tested for semantic equivalence.
- Switched agent configuration generation to local copies of shared instructions and worker roles. Replaced the separate catalog installation tasks with `mise run harness:install`.
- Migrated Depmesh to bidirectional rules for specifications and tests.
- [#551](https://github.com/Tiendil/feeds.fun/pull/551) — Fixed a server error during OPML import when an RSS outline lacked `xmlUrl`. Updated the importer to reject files with a blank `xmlUrl` on an RSS outline and to keep nested feeds when an untyped category has a blank `xmlUrl`.
- [#552](https://github.com/Tiendil/feeds.fun/pull/552) — OPML import now falls back to an outline's `text` attribute when its `title` is absent, so subscriptions exported by readers that omit `title` keep their names.
- [#553](https://github.com/Tiendil/feeds.fun/pull/553) — Fixed OPML export to preserve the caller’s feed order while keeping exported feeds sorted by title.
- ff-724 — Fixed an XSS vulnerability in Discovery feed previews. Preserved safe formatting in feed descriptions and rendered feed, entry, and reference titles as plain text. Thanks to Wang ([@arwangpopularr](https://github.com/arwangpopularr)) for reporting it.
- ff-725 — Fixed a URL normalization vulnerability that could cause users to subscribe to an attacker's feed even when they entered a legitimate feed URL. Thanks to Wang ([@arwangpopularr](https://github.com/arwangpopularr)) for reporting it.
- ff-727 — Restricted direct feed discovery and loading to public IP addresses by default to prevent SSRF. Thanks to Bekir Begde ([@BegdeBekir](https://github.com/BegdeBekir)) for reporting it.
- ff-728 — Changed `ffun benefits apply-subscription` to record the end of the current benefit period as the scheduled end of a new subscription when both `--ends-at` and `--expected-renewal-at` are omitted. Fixed parsing of subscription timestamps with UTC offsets.
- ff-728 — Updated Settings to show when a subscription’s benefit period ended or when an upcoming period starts.
- ff-716 — Removed the Reddit integration, because Reddit stopped supporting RSS feeds.
- ff-720 — Updated the news filtering screenshots on the main page and in the GitHub and Docker Hub READMEs.
