Instructions on fixing reported Flake8 findings within the authorized repair scope:

- `E800` — Remove genuinely dead commented-out code. Preserve useful documentation, examples, and fixture data.
- `CCR001` (cognitive complexity) and `CFQ002` (argument count) — Prefer a local fix. A narrow suppression for the reported code MAY be used only for an understood finding justified by the current design.
- `F821` — If the finding is explained by a missing import and the intended definition is known, add the correct import. Otherwise ask the developer. Prefer module-level imports. Preserve required conditional or deferred import behavior.
- Security findings — Use a narrow suppression only for an intentional, justified exception whose security implications are understood. Ask the developer when unclear.
- Print-output findings — Remove unintended output or use the project's existing output or diagnostic mechanism as appropriate. Preserve intended CLI output and test behavior.
