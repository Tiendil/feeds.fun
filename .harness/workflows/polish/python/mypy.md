Issues you are allowed to fix:

- No type annotation in the code — add type annotations when the code context or a documented contract establishes the intended type.
- Mismatched type annotations that are trivial to fix — fix them when the intended type is established.
- Type conversion issues when the intended behavior requires a conversion — make it explicit only when its validity is established.

Instructions on fixing special cases:

- Follow the assertions, casts, and static typing suppression rules in `./specs/python/language.md` or the project's equivalent.

Changes you are not allowed to make:

- Introducing new domain types solely to satisfy Mypy.
- Introducing new protocols or architectural abstractions solely to satisfy Mypy.
- Adding `type: ignore[import-untyped]` without developer agreement. If dependency type information is missing, ask the developer to agree on a solution, preferring maintained type information or stubs.
- Adding or removing attributes to classes solely to satisfy Mypy.

Ask the developer when the correct type or repair cannot be established.
