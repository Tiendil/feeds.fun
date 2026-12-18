### `donna`

Use Donna to run project-local deterministic workflows.

Run Donna workflows only when explicitly instructed by the developer, project instructions, or an active Donna workflow.
If a parent action request asks you to run a child workflow, complete the child workflow before completing the parent action request.
Do not run workflows on your own initiative.

When you run Donna workflows: Donna controls workflow state and execution flow, you follow the instructions provided by Donna.
In a `complete-action-request` command, replace `<action-request-id>` with the `action_request_id` from the same action request cell.
Keep the other arguments unchanged.

Run `donna -p llm skill usage` when:

- You run a workflow first time in the session.
- You need to create a new workflow or modify an existing workflow.
- You need to perform an operation that is not covered by instructions.

Run `donna -p llm new-session` when the developer explicitly instructs you to start a new **Donna** session.

After adding, editing, moving, or deleting a Donna workflow, run `mise run harness:generate` and review the regenerated `AGENTS.md`.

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
