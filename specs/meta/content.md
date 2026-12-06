# Specification content boundaries

## Goal of the document

This document describes general requirements for the content and abstraction level of specification contracts.

## Scope

This specification applies to the content of requirements in specification documents across subject areas.
Requirements for the subjects described by those documents and general document structure and style are out of scope.

## Abstraction level

Specifications MUST describe their subject matter at the highest level that is still precise enough to distinguish conforming from non-conforming cases.
Specifications MUST NOT prescribe incidental details.
A detail is incidental when it does not affect whether the required properties or constraints are satisfied.
A detail does not become part of a contract merely because it appears in the current implementation or its observable results.

When a requirement can be expressed either as a concrete detail or as a general rule without changing which cases conform, the specification MUST prefer the general rule.

**Example:** A JSON response specification may require a field named `publication_date` because clients read that exact field.
The field name is part of the response contract.

**Counterexample:** If the specification governs only the JSON response, requiring the server to use a private class named `PublicationDateResponse` adds a detail unrelated to that response contract.

**Example:** A document-format specification may require a section headed `Scope` so readers can find the document's applicability boundary under the agreed heading.

**Counterexample:** If the document format constrains only the delivered Markdown, requiring the author's draft file to be named `specification-draft.docx` prescribes a working detail that does not affect the delivered document.

## Implementation neutrality

A specification MAY require or prohibit a method only when at least one of the following applies.

- The choice is part of the specification’s subject matter.
- An independently stated requirement depends on the choice.
- The choice establishes or enforces a common approach to a recurring problem within a defined scope.

For a common approach, the default rationale is to reduce the number of conventions developers need to learn and maintain.
The specification MAY add a more specific rationale.

For other requirements or prohibitions about methods, the specification MUST explain why the choice matters or identify the required property it supports.

**Example:** A search specification may require results in descending publication-date order while leaving the sorting algorithm unspecified.

**Counterexample:** Requiring quicksort solely to make a search requirement more concrete excludes other sorting methods that produce the required result order.

**Example:** A publication procedure may require a reviewer other than the author to approve a report before release.
Here the independent review decision is the release gate being defined, so the prescribed review step is part of the procedure's subject matter.

**Counterexample:** A report specification that requires a findings section in a PDF deliverable does not justify mandating Microsoft Word merely because the current author uses it.

A specification MAY recommend a durable project-wide practice when it promotes a project-wide quality, even when alternative methods can satisfy the same requirements.
A recommended practice MUST use `SHOULD` or `SHOULD NOT`.
Specifications MUST NOT present a local, temporary, or purely stylistic preference as a project-wide practice.

**Example:** A publication workflow may state that reviewers `SHOULD` use a checklist to reduce missed corrections, while permitting an equivalent review process that checks the same criteria.

**Counterexample:** Requiring the current editor's checklist template solely because that editor prefers its layout excludes other processes that satisfy the same review criteria.

Specifications MUST NOT resolve a choice of method merely to make a requirement or example more concrete.
When a choice of method does not affect the required properties or constraints, the specification MUST omit that choice unless it qualifies as a common approach or a recommended practice under this section.

## Behavioral contracts

A specification that defines behavior MUST identify the boundary through which that behavior is observable.
Behavioral requirements MUST be assessable through that boundary without relying on the current implementation structure.

Within its scope, a behavioral contract MUST describe the applicable:

- accepted inputs and conditions of use.
- results.
- state changes.
- effects visible outside the boundary, including required ordering.
- failure behavior.

These concerns MAY be described through capabilities, invariants, and state transitions without prescribing concrete operations or their interfaces.

**Example:** A requirement that a rejected change leaves the previous state unchanged describes an observable failure guarantee.
That guarantee does not by itself require a particular rollback mechanism.

## Contract references

When a specification adopts a contract defined by another specification, it MUST identify the owning specification and the contract being adopted.
It MUST state the scope within which that contract applies.

Adopting a behavioral contract MUST NOT by itself require a particular implementation of that contract.
