Follow the dependency and public interface rules in the project's `modules_and_roles.md` specification that governs the affected source files.
Fix imports using permitted dependencies and existing public interfaces.

Test packages belong to a separate `meta-tests` layer above all production layers.
When resolving test import violations, check the test layer configuration before changing production dependencies.
Do not introduce production dependencies solely to accommodate test imports.

Do not loosen Tach rules to allow an import.
Moving a module or creating a new boundary requires explicit authorization.
Ask the developer if the intended dependency direction is unclear.
