# Backend Polish Workflow

```toml donna
kind = "donna.lib.workflow"
start = "run_backend_format_autoflake()"
hints = ["repair_guidelines"]
```

Format backend code, run semantic and spelling checks, check the development CLI, and run backend tests.

## Repair guidelines

```toml donna
id = "repair_guidelines"
kind = "donna.lib.hint"
```

{{ donna.lib.include("@/.harness/workflows/polish/conventions.md") }}

## Run backend formatting: autoflake

```toml donna
id = "run_backend_format_autoflake"
kind = "donna.lib.run_script"
on_success = "run_backend_format_isort()"
on_failure = "fix_backend_format_autoflake(backend_format_autoflake_output=stdout)"
```

```bash donna script
#!/usr/bin/env bash

set -e

mise run format:backend:autoflake 2>&1
```

## Fix backend formatting: autoflake

```toml donna
id = "fix_backend_format_autoflake"
kind = "donna.lib.request_action"
vars.backend_format_autoflake_output.type = "string"
contract.inputs = ["backend_format_autoflake_output"]
```

```
{{ donna.lib.task_variable("backend_format_autoflake_output") }}
```

{{ donna.lib.goto("run_backend_format_autoflake") }}

## Run backend formatting: isort

```toml donna
id = "run_backend_format_isort"
kind = "donna.lib.run_script"
on_success = "run_backend_format_black()"
on_failure = "fix_backend_format_isort(backend_format_isort_output=stdout)"
```

```bash donna script
#!/usr/bin/env bash

set -e

mise run format:backend:isort 2>&1
```

## Fix backend formatting: isort

```toml donna
id = "fix_backend_format_isort"
kind = "donna.lib.request_action"
vars.backend_format_isort_output.type = "string"
contract.inputs = ["backend_format_isort_output"]
```

```
{{ donna.lib.task_variable("backend_format_isort_output") }}
```

{{ donna.lib.goto("run_backend_format_autoflake") }}

## Run backend formatting: black

```toml donna
id = "run_backend_format_black"
kind = "donna.lib.run_script"
on_success = "check_backend_format()"
on_failure = "fix_backend_format_black(backend_format_black_output=stdout)"
```

```bash donna script
#!/usr/bin/env bash

set -e

mise run format:backend:black 2>&1
```

## Fix backend formatting: black

```toml donna
id = "fix_backend_format_black"
kind = "donna.lib.request_action"
vars.backend_format_black_output.type = "string"
contract.inputs = ["backend_format_black_output"]
```

```
{{ donna.lib.task_variable("backend_format_black_output") }}
```

{{ donna.lib.goto("run_backend_format_autoflake") }}

## Check backend formatting

```toml donna
id = "check_backend_format"
kind = "donna.lib.run_script"
on_success = "run_backend_semantics_tach()"
on_failure = "fix_backend_format_check(backend_format_check_output=stdout)"
```

```bash donna script
#!/usr/bin/env bash

set -e

mise run check:backend:isort 2>&1
mise run check:backend:black 2>&1
```

## Fix backend formatting checks

```toml donna
id = "fix_backend_format_check"
kind = "donna.lib.request_action"
vars.backend_format_check_output.type = "string"
contract.inputs = ["backend_format_check_output"]
```

```
{{ donna.lib.task_variable("backend_format_check_output") }}
```

{{ donna.lib.goto("run_backend_format_autoflake") }}

## Run backend semantic checks: tach

```toml donna
id = "run_backend_semantics_tach"
kind = "donna.lib.run_script"
on_success = "run_backend_semantics_autoflake_check()"
on_failure = "fix_backend_semantics_tach(backend_semantics_tach_output=stdout)"
```

```bash donna script
#!/usr/bin/env bash

set -e

mise run check:backend:tach 2>&1
```

## Fix backend semantic checks: tach

```toml donna
id = "fix_backend_semantics_tach"
kind = "donna.lib.request_action"
vars.backend_semantics_tach_output.type = "string"
contract.inputs = ["backend_semantics_tach_output"]
```

```
{{ donna.lib.task_variable("backend_semantics_tach_output") }}
```

{{ donna.lib.include("@/.harness/workflows/polish/python/tach.md") }}

{{ donna.lib.goto("run_backend_format_autoflake") }}

## Run backend semantic checks: autoflake check

```toml donna
id = "run_backend_semantics_autoflake_check"
kind = "donna.lib.run_script"
on_success = "run_backend_semantics_flake8()"
on_failure = "fix_backend_semantics_autoflake_check(backend_semantics_autoflake_output=stdout)"
```

```bash donna script
#!/usr/bin/env bash

set -e

mise run check:backend:autoflake 2>&1
```

## Fix backend semantic checks: autoflake check

```toml donna
id = "fix_backend_semantics_autoflake_check"
kind = "donna.lib.request_action"
vars.backend_semantics_autoflake_output.type = "string"
contract.inputs = ["backend_semantics_autoflake_output"]
```

```
{{ donna.lib.task_variable("backend_semantics_autoflake_output") }}
```

{{ donna.lib.goto("run_backend_format_autoflake") }}

## Run backend semantic checks: flake8

```toml donna
id = "run_backend_semantics_flake8"
kind = "donna.lib.run_script"
on_success = "run_backend_semantics_mypy()"
on_failure = "fix_backend_semantics_flake8(backend_semantics_flake8_output=stdout)"
```

```bash donna script
#!/usr/bin/env bash

set -e

mise run check:backend:flake8 2>&1
```

## Fix backend semantic checks: flake8

```toml donna
id = "fix_backend_semantics_flake8"
kind = "donna.lib.request_action"
vars.backend_semantics_flake8_output.type = "string"
contract.inputs = ["backend_semantics_flake8_output"]
```

```
{{ donna.lib.task_variable("backend_semantics_flake8_output") }}
```

{{ donna.lib.include("@/.harness/workflows/polish/python/flake8.md") }}

{{ donna.lib.goto("run_backend_format_autoflake") }}

## Run backend semantic checks: mypy

```toml donna
id = "run_backend_semantics_mypy"
kind = "donna.lib.run_script"
on_success = "run_backend_semantics_poetry_check()"
on_failure = "fix_backend_semantics_mypy(backend_semantics_mypy_output=stdout)"
```

```bash donna script
#!/usr/bin/env bash

set -e

mise run check:backend:mypy 2>&1
```

## Fix backend semantic checks: mypy

```toml donna
id = "fix_backend_semantics_mypy"
kind = "donna.lib.request_action"
vars.backend_semantics_mypy_output.type = "string"
contract.inputs = ["backend_semantics_mypy_output"]
```

```
{{ donna.lib.task_variable("backend_semantics_mypy_output") }}
```

{{ donna.lib.include("@/.harness/workflows/polish/python/mypy.md") }}

{{ donna.lib.goto("run_backend_format_autoflake") }}

## Run backend semantic checks: poetry check

```toml donna
id = "run_backend_semantics_poetry_check"
kind = "donna.lib.run_script"
on_success = "run_backend_spellcheck()"
on_failure = "fix_backend_semantics_poetry_check(backend_semantics_poetry_check_output=stdout)"
```

```bash donna script
#!/usr/bin/env bash

set -e

mise run check:backend:poetry 2>&1
```

## Fix backend semantic checks: poetry check

```toml donna
id = "fix_backend_semantics_poetry_check"
kind = "donna.lib.request_action"
vars.backend_semantics_poetry_check_output.type = "string"
contract.inputs = ["backend_semantics_poetry_check_output"]
```

```
{{ donna.lib.task_variable("backend_semantics_poetry_check_output") }}
```

{{ donna.lib.goto("run_backend_format_autoflake") }}

## Run backend spellcheck

```toml donna
id = "run_backend_spellcheck"
kind = "donna.lib.run_script"
on_success = "run_runtime_checks_help()"
on_failure = "fix_backend_spellcheck(backend_spellcheck_output=stdout)"
```

```bash donna script
#!/usr/bin/env bash

set -e

mise run check:backend:spelling 2>&1
```

## Fix backend spellcheck

```toml donna
id = "fix_backend_spellcheck"
kind = "donna.lib.request_action"
vars.backend_spellcheck_output.type = "string"
contract.inputs = ["backend_spellcheck_output"]
```

```
{{ donna.lib.task_variable("backend_spellcheck_output") }}
```

{{ donna.lib.include("@/.harness/workflows/polish/codespell.md") }}

{{ donna.lib.goto("run_backend_format_autoflake") }}

## Run runtime checks: help

```toml donna
id = "run_runtime_checks_help"
kind = "donna.lib.run_script"
on_success = "run_runtime_checks_print_configs()"
on_failure = "fix_runtime_checks_help(runtime_checks_help_output=stdout)"
```

```bash donna script
#!/usr/bin/env bash

set -e

mise run check:backend:cli:help 2>&1
```

## Fix runtime checks: help

```toml donna
id = "fix_runtime_checks_help"
kind = "donna.lib.request_action"
vars.runtime_checks_help_output.type = "string"
contract.inputs = ["runtime_checks_help_output"]
```

```
{{ donna.lib.task_variable("runtime_checks_help_output") }}
```

{{ donna.lib.goto("run_backend_format_autoflake") }}

## Run runtime checks: print configs

```toml donna
id = "run_runtime_checks_print_configs"
kind = "donna.lib.run_script"
on_success = "run_backend_tests()"
on_failure = "fix_runtime_checks_print_configs(runtime_checks_print_configs_output=stdout)"
```

```bash donna script
#!/usr/bin/env bash

set -e

mise run check:backend:cli:configs 2>&1
```

## Fix runtime checks: print configs

```toml donna
id = "fix_runtime_checks_print_configs"
kind = "donna.lib.request_action"
vars.runtime_checks_print_configs_output.type = "string"
contract.inputs = ["runtime_checks_print_configs_output"]
```

```
{{ donna.lib.task_variable("runtime_checks_print_configs_output") }}
```

{{ donna.lib.goto("run_backend_format_autoflake") }}

## Run backend tests

```toml donna
id = "run_backend_tests"
kind = "donna.lib.run_script"
on_success = "finish()"
on_failure = "fix_broken_test(backend_tests_output=stdout)"
timeout = 300
```

```bash donna script
#!/usr/bin/env bash

set -e

mise run backend:test -- --maxfail=1 2>&1
```

## Fix broken test

```toml donna
id = "fix_broken_test"
kind = "donna.lib.request_action"
vars.backend_tests_output.type = "string"
contract.inputs = ["backend_tests_output"]
```

```
{{ donna.lib.task_variable("backend_tests_output") }}
```

If `FFUN_LIBRARIAN_TAG_PROCESSORS_CONFIG` or `FFUN_FEEDS_COLLECTIONS_COLLECTION_CONFIGS` caused the failure, tell the developer and wait for the problem to be fixed before completing this action request.

{{ donna.lib.goto("run_backend_format_autoflake") }}

## Finish

```toml donna
id = "finish"
kind = "donna.lib.finish"
```

Backend Polish workflow completed.
