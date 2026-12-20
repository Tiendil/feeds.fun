# Python code conventions

## Goal of the document

This document describes language-level implementation conventions for Python source code.

## Scope

This specification applies to Python source code and covers conventions specific to Python.
Project-specific architectural requirements are out of scope.

## Dictionary

- `project-controlled class` — a class whose instance layout is defined by project code rather than generated or prescribed by a framework, library, standard-library protocol, metaclass, or inherited implementation contract.
- `test class` — a class defined only to organize or support automated tests.

## Imports

Python code MUST use absolute imports.

When importing a named Python definition, code MUST use its defining Python module or an import path explicitly documented as a public facade in a specification or code comment.
A caller SHOULD import a definition from its defining Python module when that Python module exposes the definition to the caller as part of a public interface.

When moving a definition makes an import path obsolete, the same change MUST update affected imports to a supported path and remove the obsolete path.

## Enumeration types

String-valued enums SHOULD use `enum.StrEnum`.
Integer-valued enums SHOULD use `enum.IntEnum`.
These classes provide standard string and integer behavior for enum members used as primitive values.

## Exhaustiveness checking

A `match` statement intended to handle all supported inputs MUST cover every value allowed by the operation's contract.
When a `match` selects a required action, code MUST raise an exception under the project's error rules if no supported case matches, unless the operation's contract allows the value to be ignored.
Code MAY omit the fallback when the matched value's type or an earlier check in the same function guarantees that a supported case matches.

Code that exhaustively branches over an enum or another statically closed union SHOULD pass the remaining value to `typing.assert_never()` when the type checker can prove that value is unreachable.

## Assertions

Production code MAY use `assert` solely for static type narrowing when prior validation or a documented caller precondition already guarantees the asserted type.
Input validation and correct behavior for conforming calls MUST work with assertions disabled.
Production code MUST NOT explicitly raise `AssertionError`.

## Static typing suppressions

A static typing suppression MAY be used only for an understood checker limitation when validation, construction, or a documented caller or library contract already establishes the guarantee that the checker cannot recognize.
Suppressions MUST use the narrowest practical scope and the relevant checker error codes when supported by the checker.
When the reason for a suppression is not evident from the surrounding code or a documented contract, an adjacent comment MUST explain the guarantee.

When values already have their intended semantic types but the checker cannot recognize a guaranteed relationship between them at the point of use, code SHOULD prefer a local suppression to a cast or redundant runtime conversion introduced solely to silence the finding.
Code MAY use `typing.cast(...)` to express a type established by validation, construction, or a documented contract when the resulting static type is useful to code that consumes the value.

Suppressions and casts MUST NOT replace required runtime validation or semantic-type construction.
Suppressions and casts MUST NOT conceal actual type mismatches or unsafe conversions of untrusted data.

As an exception to the established-type and type-mismatch rules, tests MAY use a local suppression or cast to pass deliberately mismatched input when verifying runtime input handling required by the tested contract.
The test MUST make the intentional mismatch evident.

## Semantic primitive types

Mappings keyed by semantic ids SHOULD use the semantic id type when possible.

Semantic primitive types SHOULD use `typing.NewType` when runtime behavior is identical to the underlying primitive.
This lets a type checker distinguish values with different meanings that share the same runtime type.
For example, a type checker can reject a `CustomerId` argument to a function expecting an `OrderId` when both types are defined over `int`.

Semantic primitive types SHOULD be owned by the module that owns the corresponding concept.

## Optional and sentinel values

Optional values in internal Python code MUST use `None` when it unambiguously represents absence.
Code SHOULD use a dedicated sentinel when it needs to distinguish an additional state from ordinary values and `None`.
Sentinels crossing typed interfaces MUST have distinct types.
Sentinels MUST NOT use magic strings or numbers.

Projects whose minimum supported Python version is 3.15 or later SHOULD use the standard `sentinel()` mechanism when the required framework contracts support it.
Projects that cannot use the standard mechanism across their supported Python versions or with a required framework contract SHOULD represent sentinels as zero-field `typing.NamedTuple` value types.
Projects SHOULD use the same sentinel representation across all supported Python versions.

Standard sentinels MUST be compared by identity.
Named tuple sentinels MUST be compared by value.
Sentinels MUST preserve their semantics through copying, validation, and serialization when those operations form part of their interface contract.

## Class instance layout

Explicit instance layouts prevent unintended instance `__dict__` storage and dynamically named state, and they keep attribute ownership predictable across inheritance.
`__slots__` is required for covered classes because it enforces this layout constraint at the Python class boundary.

New or substantially changed project-controlled classes other than test classes MUST define `__slots__` explicitly.
Test classes are excluded from this convention and MAY omit `__slots__` without an explanatory comment.

A class that introduces instance attributes MUST list every attribute it introduces in `__slots__`.
A class that introduces no instance attributes MUST use `__slots__ = ()`.

Every project-controlled subclass covered by this convention MUST define its own `__slots__`, including an empty declaration when it introduces no attributes.
A subclass MUST NOT repeat slot names owned by a base class.

Classes MUST NOT include `__dict__` in `__slots__` unless dynamically named instance attributes are an intentional part of the class contract.
Classes MUST include `__weakref__` only when instances need weak-reference support and no base class already provides it.

Existing classes MUST adopt this convention when their instance layout or implementation is substantially changed, unless an exception below applies.

### Exceptions

A class MAY omit an explicit `__slots__` declaration when one or more of the following conditions apply:

- a base class already provides `__dict__` for instances and preserving that inherited layout is required, so a subclass declaration would not provide the intended restriction.
- a framework, library, standard-library protocol, metaclass, or generated implementation owns the instance layout or requires dynamic attributes.
- dynamically named instance attributes are intentional behavior of the class.
- a concrete serialization, proxying, instrumentation, pickling, or interoperability requirement is incompatible with a slotted instance layout.

Common examples include Pydantic models, enum classes, exception classes, protocols, and framework-defined subclasses whose parent implementation controls instance storage.

When the reason for omitting `__slots__` is not evident from the base class or implemented protocol, the class MUST have an adjacent comment that states the concrete reason.
