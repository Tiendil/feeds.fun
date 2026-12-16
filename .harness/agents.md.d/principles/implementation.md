### Implementation

These principles are your primary guide for making implementation decisions.

- You MUST follow Simplicity-first principles.
- Simplicity does not mean merging unrelated interfaces at any cost. Do not combine APIs when doing so introduces mutually exclusive optional arguments, invalid states, pervasive runtime branching, etc.
- Agents MAY write tests first, write production code first, or alternate between the two.
  Agents SHOULD choose the approach that best supports effective and convenient implementation of the task.
