# Error architecture

## Goal of the document

This document describes how a Python backend represents fatal errors and warnings and passes those values to API, CLI, and worker boundaries.

## Scope

This specification applies to error and warning policies in the Feeds Fun backend under `ffun/ffun`.
Frontend error handling and presentation details of HTTP responses and terminal output are out of scope.

## Exception data

Boundary-facing project-specific exceptions SHOULD carry the error code used at the API or CLI boundary.
Structured exception details MUST contain values that can be rendered deterministically.
Details serialized for the API or CLI SHOULD use JSON-compatible scalar, list, and dictionary values.

## Warnings

Non-fatal problems SHOULD be represented as structured warning log records, explicit result states, or persisted error states.
A warning MAY represent a meaningful persisted failed state for an affected feed or entry when that outcome satisfies the operation's contract.
Warnings MUST NOT represent invalid API input or invalid command-line arguments.
Warnings MUST NOT represent invalid configuration that prevents startup or storage failures that prevent a valid result.

## Exception boundaries

Filesystem, parser, and validation failures encountered while loading application configuration MAY propagate as their original exceptions when configuration loading fails and the original diagnostic is intended for the operator.
This allowance MUST NOT be used for user-provided, provider-provided, or other runtime domain-operation input.
Invalid external input MUST be reported through the operation's error contract, not by returning partially valid entities.

### PostgreSQL and stored state

For PostgreSQL operations, the caller SHOULD translate specific database exceptions only when its contract specifies translation for the business or consistency condition they represent.
Code MAY convert a `ForeignKeyViolation` to an operation-specific stale-reference, concurrency, or integrity error when the operation is designed to race with deletion or accepts externally supplied entity ids.
Code SHOULD NOT wrap unexpected PostgreSQL infrastructure, SQL syntax, or constraint failures unless the developer explicitly approves that handling.

A failure to validate or reconstruct persisted application state according to its owning domain model MUST be treated as an unexpected stored-state integrity failure.

### Third-party services

For HTTP, feed-source, LLM provider, and other third-party service calls, the caller MUST use a module-specific exception or a persisted error state when it translates a service failure.
Unknown third-party failures SHOULD NOT be broadly normalized unless the Python module boundary intentionally treats all failures of that operation as a recoverable domain outcome.

## Boundary mapping

### API boundary

The API boundary MUST map boundary-facing project-specific exceptions to HTTP responses.
The API boundary MUST decide how to represent warnings in HTTP responses.
Only the API boundary MAY assign HTTP status codes for the backend's outgoing responses.

Global API infrastructure MAY render an unexpected stored-state integrity failure as a generic server-error response.
Endpoint handlers MUST NOT assign it a stable application error code or present it as a condition the caller can correct.

### CLI boundary

The CLI boundary MUST map fatal project-specific exceptions to non-zero exit behavior.
The CLI boundary MUST handle stderr reporting for errors and warnings.
Only the CLI boundary MAY assign exit codes to the project's CLI commands.

### Worker boundary

When the worker's contract defines a response to a processing failure, the worker boundary MUST log the failure, retry processing, or persist a processing state as specified by that contract.
The worker boundary MUST decide how to report errors and warnings through logs or persisted processing states.
