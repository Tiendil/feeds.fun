---
name: harness-maintenance
description: Maintenance procedures and optional best practices for the shared harness. Use when designing, implementing, or evaluating changes to the harness itself, deciding which local improvements to share, or helping a project adopt or return harness changes.
---

# Harness maintenance

The project's instructions determine which operations are authorized.

## Maintenance procedures

When changing shared harness content, agents MUST edit the copies installed in the current project.
Create new shared files locally under the installation root configured in `.harness/config.toml` and ensure the corresponding selection covers them.
For changes to `AGENTS.md`, edit its source fragments.
List each new shared instruction fragment in both `agents_md.shared` and `agents_md.fragments`.

Agents MUST regenerate affected outputs with `mise run harness:generate` and review them locally before returning changes.
Report differences from the shared catalog or the recorded source lock separately from unexpected validation failures.

When the developer requests a return, pass only the requested paths to `mise run harness:return`, relative to the vendored harness's `catalog/` directory.
Returning changes does not authorize updating the source lock.

For example, `mise run harness:return -- agents.md.d/behavior/introducing_harness_changes.md` returns only the fragment about working on the harness.

## Optional best practices

These suggestions apply in the harness repository and in projects that use it.
Skipping a suggestion needs no justification.

### Understanding a problem

A concrete task where an agent made a poor decision can help identify what would have changed that decision.
Session history or project journals can show whether the problem recurs and what information the agent had at the time.

Consider where the agent made the decision.
For example, if reviewers repeatedly receive incomplete assignments, the agent assigning the review may need a clearer role description.
Instructions visible only to the reviewer arrive too late to help with that choice.

Sometimes a clearer tool diagnostic, a better default, or removing a conflicting instruction can solve the problem without adding another rule.

### Trying an improvement

A project where the problem occurred is a useful place to try a change before sharing it.
Varying one behavior at a time makes the result easier to interpret.

Consider measuring both the problem and its consequences before and after the change.
For example, count how often a tool truncates its output and how often the agent repeats work as a result.

For generated instructions, inspecting the rendered text shows what the generator included.
Trying the original task again can show how the agent interprets that text.
An unrelated task can reveal costs such as extra tool calls, unnecessary requests for approval, or more context consumed on every task.

For changes motivated by a particular model or tool version, keeping the original example makes it easier to revisit the decision after an upgrade.

### Deciding what to share

Consider which part of the improvement another project could adopt unchanged.
For example, several projects might benefit from distinguishing implementation from final validation while each project chooses its own checks.
If the benefit depends on local conventions, keeping the change local leaves room to learn from more examples.

The project's `.harness/config.toml` identifies installation roots and shared selections even when the shared checkout is unavailable.

### Adopting and returning changes

Separating an upstream update from a local experiment makes it easier to attribute unexpected differences.
Local edits can differ from both the shared catalog and the recorded source lock.
When `.harness/version.lock` records the same hash for a catalog file and its installed copy, comparing each file with that baseline can show which side changed.
Even when the copies agree, the lock can report changes to other generation inputs.

Before returning a whole skill, reviewing its directory can help catch local notes or experimental files that would otherwise be shared.

For a rename or removal, consider how an existing project would upgrade.
A fresh installation can succeed while an older project still selects the former path.
Even a directory selection can retain a previously synchronized file if its installed copy remains after the catalog file disappears.
Keeping related changes together and identifying affected selections can help maintainers assess the cost of adopting the change.
