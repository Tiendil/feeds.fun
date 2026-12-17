
### `depmesh`

`depmesh` — a tool for discovering dependencies between project artifacts.

Agents MUST use `depmesh` to discover dependency types supported by its configuration.

Agents SHOULD look for opportunities to improve dependency discovery through `depmesh`.

When the project's structure or dependencies change, agents SHOULD review and update the `depmesh` configuration to maintain full coverage of dependencies within existing relations.

Agents MUST obtain the developer's permission before adding a new relation.

Agents SHOULD propose a new relation only when all of the following conditions hold.

- The changes being made introduce a kind of dependency between files that is new to the project.
- No existing relation represents this kind of dependency.
- Discovering dependencies through the relation would help agents perform their work.
- The relation is straightforward to express in `depmesh`.
- Project contracts, conventions, or explicit declarations establish the relation.

When in doubt about whether a new relation is warranted, agents SHOULD refrain from proposing it.

Agents MUST run `depmesh -p llm dependencies @/path/to/artifact` before making decisions about the artifact, reviewing it, or changing it.
`@/path/to/artifact` is a project root-relative path to the artifact being queried.
Agents MUST follow the applicable requirements in returned relations.

At the start of each work session, read the `depmesh` usage instructions for details:

```bash
depmesh skill usage
```
