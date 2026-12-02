# Error architecture

## Goal of the document

This document describes how a Python backend represents fatal errors and warnings and passes those values to API, CLI, and worker boundaries.

## Scope

The scope of this specification is limited to error and warning architecture inside the backend Python implementation.

The following topics are out of scope:

- exact wording of user-facing messages.
- complete lists of future error codes.
- terminal formatting.
- HTTP response schema details.
- frontend error handling.
- test coverage requirements.

## Dictionary

- `fatal error` - a problem that prevents the requested backend operation from completing successfully.
- `project-specific exception` - an exception whose type is the project's root exception class or a subclass of it.
- `non-fatal problem` - a problem discovered while processing a backend operation that does not prevent the operation from producing useful output or continuing later.
- `error code` - a stable machine-readable identifier for a fatal error when the error is rendered across an external boundary.
- `exception boundary` - a Python module boundary that translates exceptions into outcomes defined by the operation's error contract.
- `stored-state integrity failure` - an unexpected failure to validate or reconstruct persisted application state according to its owning domain model.

The [Errors role specification](roles/errors.md) defines module root errors and the exception hierarchy.

## General principles

Production code MUST use a project-specific exception whenever it creates an exception to signal a failure, except as permitted below for documented dependency protocols.
This requirement applies within a backend module and across module boundaries.

When a dependency's documented protocol requires an exception to signal an outcome, code MAY raise an exception of a type that the dependency specifies and handles at that boundary.
The type MAY be outside the project's exception hierarchy.

Unexpected exceptions originating in the standard library, a third-party library, or the Python runtime MAY propagate unchanged until the developer explicitly requests handling for that class of failure.
Re-raising an exception received from one of those sources follows the same rule.

Non-fatal problems SHOULD be represented as warning log records, persisted error states, or explicit result values instead of exceptions when processing can continue and produce useful output.

Boundary-facing errors SHOULD expose stable error codes.

Error codes MUST use lowercase ASCII letters, ASCII digits, and `_`.

User-facing messages SHOULD be clear enough to diagnose the problem without exposing implementation stack details.

## Exception data

Project-specific exceptions SHOULD carry:

- a human-readable message or enough structured attributes to build one.
- optional structured details.
- an optional original cause.
- an error code when the exception crosses an external API or CLI boundary.

Structured details MUST contain values that can be rendered deterministically.

Structured details SHOULD use strings, numbers, booleans, `None`, lists, and dictionaries when they need to be serialized by the API or CLI.

Exceptions MUST NOT require callers to parse their message text to understand the error category.

## Warnings

Warnings represent non-fatal problems discovered while processing a backend operation.

Warnings MUST be used only when processing can continue, retry later, or persist a meaningful failed state for the affected feed or entry.

Warnings MUST NOT be used for invalid API input, invalid command line arguments, invalid configuration that prevents startup, or storage failures that prevent a valid result.

Warnings SHOULD be represented as structured log records, explicit result states, or persisted error states.

Code that adds warnings SHOULD include enough context for API, CLI, worker, and operator output to be useful.

**Example:** A warning can report a transient network problem while loading a feed.
It can report that one tag processor could not process an entry that can still be handled later.
It can also be a source-specific feed error state for a malformed feed source response.

## Exception boundaries

Code MUST catch an exception only when the catching boundary has defined recovery, translation, or context-enrichment behavior for that condition.
Merely recognizing an exception type is not sufficient reason to catch it.

If the caller's contract defines recovery for a dependency failure, the caller MUST attempt that recovery.

If the caller's contract defines translation for a dependency failure, the caller MUST convert the failure at the boundary with the relevant domain context.
The caller MUST use the project-specific exception, API error, warning log record, or persisted error state specified by its contract for that translation.

A backend caller MAY let a project-specific exception propagate unchanged when its contract defines neither recovery nor translation for that failure.

A caller can specify how to recover from or translate failures such as the following.

- failures the module expects when applying its business rules.
- failures the dependency documents as possible during normal use.
- failures known to recur in practice.
- failures a module can report using its own exception or state so its callers can decide how to proceed.

Examples of dependency calls include the following.

- filesystem operations.
- TOML parsing.
- regular expression compilation.
- PostgreSQL operations.
- HTTP and feed-source requests.
- LLM provider requests.
- shell command execution.

Code SHOULD NOT catch broad low-level exception classes only to satisfy a conversion rule at a Python module boundary.

Filesystem, parser, and validation failures encountered while loading application configuration MAY propagate as their original exceptions when configuration loading fails and the original diagnostic is intended for the operator.
This allowance MUST NOT be used for user-provided, provider-provided, or other runtime domain-operation input.

An external boundary MAY catch an exception to report it and translate it into the boundary's standard failure behavior.
Translation MUST leave the operation failed when the operation defines no recovery for the failure.

A backend module MUST use a project-specific exception or a defined result state to report a handled failure to another backend module.

Invalid external input MUST be reported through the error architecture instead of by returning partially valid entities.

For PostgreSQL operations, the caller SHOULD translate specific database exceptions only when its contract specifies translation for the business or consistency condition they represent.
Code MAY convert a `ForeignKeyViolation` to an operation-specific stale-reference, concurrency, or integrity error when the operation is designed to race with deletion or accepts externally supplied entity ids.

Code SHOULD NOT wrap unexpected PostgreSQL infrastructure failures such as connection errors, pool failures, timeouts, SQL syntax errors, or unexpected constraint violations unless the developer explicitly approves that handling.

A failure to validate or reconstruct persisted application state according to its owning domain model MUST be treated as an unexpected stored-state integrity failure.

For HTTP, feed-source, LLM provider, and other third-party service calls, the caller MUST use a module-specific exception or a persisted error state when it translates a service failure.
Examples of service failures include the following.

- unavailable feed sources.
- malformed feed responses.
- known protocol errors.
- provider-declared rate limits.
- authentication failures.
- documented validation failures.

Unknown third-party failures SHOULD NOT be broadly normalized unless the Python module boundary intentionally treats all failures of that operation as a recoverable domain outcome.

When converting an exception, the original exception SHOULD be preserved as the cause when it helps debugging.

## Boundary mapping

Lower-level Python modules MUST NOT convert errors directly into HTTP responses, terminal output, process termination, or frontend-visible records.

The module responsible for the boundary SHOULD own the mapping from exception classes to external behavior.

The mapping MAY map specific module root error classes to specific response or exit categories.

The mapping MAY map specific concrete error classes to specific response or exit categories when a module root is too broad.

The mapping MUST define a default failure category for project-specific exceptions that are not explicitly mapped.

The API and CLI SHOULD choose the most specific category that matches the failure.

The API and CLI MUST NOT treat warning log records alone as fatal errors.

### API boundary

The API boundary MUST map boundary-facing project-specific exceptions to HTTP responses.
The API boundary MUST decide how to represent warnings in HTTP responses.
Only the API boundary MAY assign HTTP status codes for the backend's outgoing responses.

A project-specific exception class alone MUST NOT make an error boundary-facing.
Global API infrastructure MAY render an unexpected stored-state integrity failure as a generic server-error response, but endpoint handlers MUST NOT assign it a stable application error code or present it as a condition the caller can correct.

### CLI boundary

The CLI boundary MUST map fatal project-specific exceptions to non-zero exit behavior.
The CLI boundary MUST handle stderr reporting for errors and warnings.
Only the CLI boundary MAY assign exit codes to the project's CLI commands.

### Worker boundary

When the worker's contract defines a response to a processing failure, the worker boundary MUST log the failure, retry processing, or persist a processing state as specified by that contract.
The worker boundary MUST decide how to report errors and warnings through logs or persisted processing states.
