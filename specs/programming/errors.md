# Error handling conventions

## Goal of the document

This document describes language-independent conventions for classifying, representing, propagating, and reporting failures and non-fatal problems.

## Scope

This specification applies to program code in the explicitly governed scopes that adopt these conventions.
Language-specific failure mechanisms and application-specific recovery and external-interface policies are out of scope.

## Applicability of error-handling strategies

A project MAY use different failure representations in the same governed source scope or in explicitly distinguished scopes.
The project MUST define the failure contract and the responsibility for adapting failures at interfaces that use different failure representations.
Adapting a documented language or dependency protocol does not by itself establish a different project error-handling strategy.

## Failure classification

An operation's contract MUST distinguish expected failures from ordinary outcomes and unexpected failures.
A failure is expected when the operation or dependency contract anticipates that condition and the caller has a defined response to it, including propagation to its own caller.
Code MUST NOT treat programming defects, violated internal invariants, or unexpected infrastructure failures as expected failures merely because they have a known error type.

Non-fatal problems SHOULD be represented by warnings or other explicitly defined outcome states instead of failures of the enclosing operation.
A warning MUST be used only when processing can continue, produce a valid useful result, or resume later as permitted by the operation's contract.
A warning MUST NOT replace a failure that prevents the operation from satisfying its contract.
Warning data SHOULD include enough context to diagnose the problem.

## Error ownership and diagnostic data

Error definitions MUST belong to the code responsible for explaining the failure and providing its context.
An error type that describes a failure specific to one component MAY be defined in that component’s implementation file.
Shared error foundations MUST remain independent of individual capabilities and external reporting.
Production errors MUST be defined in production code.
Tests MAY define test-only errors to verify failure handling.

Error definitions SHOULD own message templates and corrective guidance that apply to every occurrence of the error.
Code that creates an error SHOULD supply the context specific to that occurrence and SHOULD NOT repeat wording already provided by the error definition.

Project-controlled interfaces MUST NOT require callers to parse a human-readable message to identify a failure category.
Expected failures exposed as distinct categories at external interfaces SHOULD have stable machine-readable codes and relevant structured context.
Where an external contract defines codes and diagnostic field meanings, changes MUST follow that contract's compatibility rules.
Project-owned textual error codes MUST use only lowercase ASCII letters, ASCII digits, `_`, and `.`, unless an existing external contract prescribes another representation.
Propagated dependency codes MUST retain their native representation.

User-facing error messages SHOULD explain the problem without implementation stack details.
Diagnostic context intended for serialization MUST have a deterministic representation under the applicable external contract.
Private debugging context SHOULD remain separate from externally exposed diagnostic data.

## Recovery and propagation

A caller MUST intercept a failure only when its contract defines recovery, translation, context enrichment, or reporting for that condition.
If the caller's contract defines recovery or translation, the caller MUST perform it at the appropriate boundary.
Otherwise, the caller SHOULD propagate the failure unchanged where the interface permits it.
Passing a module or package boundary alone MUST NOT require translating a failure.
Translation MUST add useful domain context or serve the receiving interface's failure contract.
Translation SHOULD retain the original cause when it helps diagnosis.

Code MUST NOT disguise an unexpected failure as an expected caller-correctable error or a successful outcome.
An enclosing operation MAY recover from a failed suboperation when its contract explicitly permits that recovery.
The recovery MUST NOT misrepresent the failed suboperation or produce an invalid result.

## Reporting boundaries

The code responsible for an external interface MUST own the mapping from errors to that interface's diagnostic representation and failure behavior.
Lower-level code MAY provide diagnostic data, including warning records submitted to the designated reporting interface.
Lower-level code MUST NOT render boundary-specific responses or terminate the process on behalf of that boundary.

An external boundary MAY report an unexpected failure using its standard failure behavior without making the failure a stable, caller-correctable application error.
The membership of an error in a project-owned hierarchy MUST NOT by itself make it part of an external error contract.
Warnings alone MUST NOT turn an otherwise valid outcome into a failure.
