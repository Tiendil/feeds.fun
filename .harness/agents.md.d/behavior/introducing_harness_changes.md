### Introducing changes to the harness

When changing shared harness content, agents MUST edit the copies installed in the current project.
Create new shared files locally under the installation root configured in `.harness/config.toml` and add them to the corresponding selection.
For changes to `AGENTS.md`, edit its source fragments.
List each new shared instruction fragment in both `agents_md.shared` and `agents_md.fragments`.

Agents MUST regenerate affected outputs with `mise run harness:generate` and review them locally before returning changes.
Local edits may differ from the shared catalog and the recorded source lock.
Report these differences separately from any unexpected validation failures.

Agents MUST leave the vendored harness and other harness checkouts unchanged unless the developer explicitly requests changes there.
When the developer requests a return, pass only the requested paths to `mise run harness:return`, relative to the vendored harness's `catalog/` directory.
For example, to return this fragment alone, run `mise run harness:return -- agents.md.d/behavior/introducing_harness_changes.md`.
Returning changes does not authorize updating the source lock.
