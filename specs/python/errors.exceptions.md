# Python exception-based error architecture

## Goal of the document

This document describes the representation and propagation of failures through typed Python exceptions.

## Scope

This specification applies to defining, raising, and handling exceptions in Python code in explicitly governed scopes.
It also applies to exceptions in code that uses result-based failure handling.
Representation and propagation of returned failure values and protocol-specific reporting are out of scope.

## Failure interfaces

Projects adopting this architecture MUST follow the [error handling conventions](../programming/errors.md) in the same scope.

Production code MUST use a project-specific exception whenever it creates an exception to signal a failure.
Code MAY use another exception type when a documented Python or dependency protocol requires that type at its boundary.
A handled failure communicated to another project module MUST use a project-specific exception or an explicitly defined outcome state, except for documented protocol exceptions or permitted propagation of dependency failures.

Unexpected exceptions originating in the Python runtime or dependencies MAY propagate unchanged, including through re-raises, unless a boundary's contract defines handling for them.
Code SHOULD NOT catch broad dependency exception classes solely to normalize failures at a module boundary.
When a boundary translates a failure into an exception for another project module, it MUST use a project-specific exception with useful context for the receiving module, subject to the documented protocol exception above.

## Exception hierarchy

Project-specific exceptions MUST share a project-owned root exception class derived from `Exception`.
A project SHOULD provide a module root exception class under the project root for each error-owning module or group of modules identified by its architecture.
The project root MAY also be the module root for the module that owns it.
Concrete project-specific exceptions MUST inherit from the root of their owning hierarchy.
Module root classes SHOULD serve as classification types and SHOULD NOT be raised directly when a more specific class expresses the failure.
Intermediate classes MAY classify narrower families of failures within a hierarchy.

## Exception data

Project-specific exceptions SHOULD carry a human-readable message or structured attributes from which to construct one.
When translating a caught exception into another exception, code SHOULD use Python exception chaining to retain the original exception when it provides useful diagnostic context.

## External boundary mapping

When an external boundary maps project-specific exceptions to failure categories, it MUST define a default failure category for project-specific exceptions not explicitly mapped.
The boundary SHOULD select the most specific applicable category.
