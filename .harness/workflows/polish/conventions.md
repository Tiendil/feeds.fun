Polish repairs MUST be limited to fixing findings from the configured checks.
Repairs MUST preserve intended behavior and comply with applicable specifications.
Ask the developer before making a repair that requires new behavior, architectural restructuring, unrelated refactoring, or an unresolved domain decision unless already authorized.

Fix the reported findings within the authorized repair scope and save your changes.
If you cannot resolve a finding within that scope, ask the developer and wait for resolution before completing the action request.
Once all findings are resolved, complete the action request using the provided transition to rerun the checks.

Fixes SHOULD address the cause of a finding before adding a suppression.
Suppressions MUST represent understood and justified exceptions and use the smallest practical scope.
Checker configuration and tests MUST NOT be weakened merely to hide findings.

Before removing apparently unused code or accepting automated removal, identify and preserve required dynamic behavior, intentional public re-exports, and initialization side effects.
Imports retained for side effects SHOULD make their purpose explicit.
