### `mise`

Use mise to discover and run project tasks.
All project instructions and task-specific restrictions apply.

The following mise task tags define when agents may run a task.

- `agent` — You MAY run the task within the scope of your assignment.
- `agent-ask` — You MAY propose the task and MUST have explicit developer permission to run it.

You MUST also have explicit developer permission to run any other mise task or directly invoke a project script.
An explicit request from the developer counts as permission.
Do not ask again if the developer has already authorized the operation.
Permission covers only the requested operation.

Approved tasks and authorized workflows may run their configured scripts and child tasks.
This does not authorize invoking those internals directly or bypassing this rule through a generic runner.
Adding either tag to a task requires developer approval.
A task MUST NOT have both tags.

Run `mise tasks ls --json --no-global --hidden --tag agent --tag agent-ask` to inspect task tags and sources.
Pass task arguments after `--`, for example `mise run <task> -- <arguments>`.

Both lists include tasks defined in this repository and its vendored files.

#### Tasks tagged `agent`

<!-- [[[cog
from pathlib import Path

import cog

from harness_tools.agents_md import mise_index_lines
from harness_tools.mise import AgentTaskTag, project_tasks

mise_tasks = project_tasks(Path.cwd())
for line in mise_index_lines(mise_tasks, AgentTaskTag.AGENT):
    cog.outl(line)
]]] -->
<!-- [[[end]]] -->

#### Tasks tagged `agent-ask`

<!-- [[[cog
for line in mise_index_lines(mise_tasks, AgentTaskTag.AGENT_ASK):
    cog.outl(line)
]]] -->
<!-- [[[end]]] -->
