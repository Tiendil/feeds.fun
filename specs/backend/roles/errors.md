# Errors role

## Goal of the document

This document describes requirements for Python code with the Errors role (`errors.py`) and for error definitions elsewhere in the Feeds Fun backend.

## Scope

This specification applies to backend error definitions in Python source files under `ffun/ffun`, including test-only error classes.

## Error hierarchy

The backend's project root exception MUST be `ffun.core.errors.Error`.
This exception also serves as the `ffun.core` module root error.

Each other top-level module that owns fatal errors directly or through a nested module SHOULD define one module root error in its `errors.py`.
Every module root error MUST be named `Error` and inherit from the project root, except the `ffun.core` root itself.
Concrete project-specific exceptions MUST inherit from the root error class of the top-level module that owns the failure.
