# Inconsistency Check Workflow

```toml donna
kind = "donna.lib.workflow"
start = "run_consistency_cycle()"
vars.consistency_check_stdout.type = "string"
vars.consistency_check_stderr.type = "string"
vars.outcome.type = "string"
vars.outcome.default = "blocked"
vars.outcome.description = "Returns success when all checks pass and blocked when the checker cannot finish."
contract.outputs = ["outcome"]
```

Validate project consistency for artifacts affected by the current work, fixing discovered inconsistencies until every
checked artifact is consistent. Continue automatically while no action is required, and pause when an unresolved
consistency issue or checker failure needs agent judgment.

## Run Consistency Cycle

```toml donna
id = "run_consistency_cycle"
kind = "donna.lib.run_script"
fsm_mode = "start"
vars.success.type = "string"
vars.success.default = "success"
capture.consistency_check_stdout = "stdout"
capture.consistency_check_stderr = "stderr"
on_success = "finish_success(outcome=success)"
on_failure = "handle_checker_failure()"
on_exit.10 = "fix_first_inconsistency()"
on_exit.20 = "run_consistency_cycle()"
timeout = 3600
```

```bash donna script
#!/usr/bin/env bash

mise run check:consistency -- run-cycle
```

## Resolve Reported Issue

```toml donna
id = "fix_first_inconsistency"
kind = "donna.lib.request_action"
```

The consistency checker reported an unresolved issue in the current work. Its output identifies the affected
artifacts, their relationship, and the evidence for the report. Treat that report as evidence to verify, not as an
instruction to apply a particular refactoring.

Stdout:

{{ donna.lib.task_variable("consistency_check_stdout") | quote("md_fence", "text") }}

Stderr:

{{ donna.lib.task_variable("consistency_check_stderr") | quote("md_fence", "text") }}

1. Read the checker output, inspect the referenced artifacts, and review the relevant current diff.
2. Verify that the stated contradiction is real and actionable in the current scope. Consider the full design,
   including natural ownership, dependency direction, duplication, and whether the implied change would improve the
   project rather than merely rearrange it.
3. If the issue is valid, fix it with the smallest coherent change.
4. After fixing a valid issue, do not mark the pair consistent; the child checker owns the consistency decision.
   Always reset the exact current pair with the documented `mark-unchecked` command so a child checker reevaluates the
   updated workspace. If the pair no longer exists, do nothing for that pair.
5. Use `depmesh` for supported dependency checks when changing project artifacts.
6. If the report is incorrect or not actionable, do not change source files to satisfy it. Journal the rationale and
   mark the exact reported check as consistent using the documented `mark-consistent` command and the identifiers
   printed in stdout.
7. Verify source changes with the existing Docker-backed mise tasks or the applicable Polish workflows listed in `AGENTS.md`.
8. After resolving or dismissing the report, choose the completion command for `{{ donna.lib.goto("run_consistency_cycle") }}` to rerun the checker.

## Handle Checker Failure

```toml donna
id = "handle_checker_failure"
kind = "donna.lib.request_action"
```

The consistency check could not complete. Treat this as a tooling or environment failure, not as evidence that project
source is inconsistent.

Stdout:

{{ donna.lib.task_variable("consistency_check_stdout") | quote("md_fence", "text") }}

Stderr:

{{ donna.lib.task_variable("consistency_check_stderr") | quote("md_fence", "text") }}

1. Read stdout and stderr and identify the direct cause.
2. Repair only the evidenced tooling, configuration, runtime-state, or environment problem. Do not change unrelated
   project source merely to make the checker proceed.
3. If the failure cannot be repaired within the project constraints, document the blocker.
4. If you repaired the problem, choose the completion command for `{{ donna.lib.goto("run_consistency_cycle") }}`.
5. If the checker remains blocked, choose the completion command for `{{ donna.lib.goto("finish_blocked") }}`.

## Finish Success

```toml donna
id = "finish_success"
kind = "donna.lib.finish"
contract.inputs = ["outcome"]
```

The consistency checker completed without unresolved issues in the current work.

Checker summary:

{{ donna.lib.task_variable("consistency_check_stdout") | quote("md_fence", "text") }}

Report the files changed, verification performed, and any remaining risks.

## Finish Blocked

```toml donna
id = "finish_blocked"
kind = "donna.lib.finish"
```

The consistency checker workflow is blocked. Report the blocker, files changed, verification performed, and remaining risks.
