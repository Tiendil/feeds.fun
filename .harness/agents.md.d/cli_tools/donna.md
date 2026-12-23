### `donna`

Use Donna to run project-local deterministic workflows.

Run Donna workflows only when explicitly instructed by the developer, project instructions, or an active Donna workflow.
If a parent action request asks you to run a child workflow, complete the child workflow before completing the parent action request.
Do not run workflows on your own initiative.

When you run Donna workflows: Donna controls workflow state and execution flow, you follow the instructions provided by Donna.
For an action request, choose one command from the completion block. Keep its request id and destination unchanged.
For both startup and completion, replace typed placeholders with values. Omit unused optional arguments and remove square brackets around the ones you supply.

Whenever you need input from the developer for a workflow, you MUST follow these rules.

- Finish all relevant investigation and checks before asking. Wait for any relevant delegated work to finish and assess its results.
- Provide the context the developer needs to respond and ask your question in one formatted chat response that ends your turn.
- Do not use asynchronous tools to ask the developer for input.
- Leave any current action request pending and stop work until the developer replies.

Run `donna -p llm skill usage` when:

- You list, describe or run workflows for the first time in a session.
- You need to create a new workflow or modify an existing workflow.
- You need to perform an operation that is not covered by instructions.

Before starting the selected workflow, use `donna -p llm describe WORKFLOW` to check its inputs, declared outputs and run command.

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
