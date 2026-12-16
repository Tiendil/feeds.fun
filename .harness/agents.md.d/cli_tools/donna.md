### `donna`

Use Donna to run project-local deterministic workflows.

Run Donna workflows only when explicitly instructed to do so by the developer or by the project instructions.
Do not run workflows on your own initiative.

When you run Donna workflows: Donna controls workflow state and execution flow, you follow the instructions provided by Donna.

Run `donna -p llm skill usage` when:

- You run a workflow first time in the session.
- You need to create a new workflow or modify an existing workflow.
- You need to perform an operation that is not covered by instructions.

Run `donna -p llm new-session` when the developer explicitly instructs you to start a new **Donna** session.

Here is a list of available workflows.

<!-- [[[cog
from pathlib import Path

import cog

from harness_tools.agents_md import donna_index_lines
from harness_tools.project import discover_checkout

for line in donna_index_lines(discover_checkout(Path.cwd())):
    cog.outl(line)
]]] -->
<!-- [[[end]]] -->
