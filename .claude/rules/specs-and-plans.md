---
paths:
  - "docs/specs/**/*.md"
  - "docs/plans/**/*.md"
---
# Specs and plans

- A spec says what to build and why. A plan says how, split into tasks.
- Use the same `<name>` for a spec and its plan, and link the plan to its spec.
- Put `**Tracking ID:** <name>` under the title of both, and record the saved file with the `project-status` skill.
- A spec is ready for approval only when it contains no TBD or TODO.
- Every plan task lists its files, dependencies, tests and verification command.
- Track plan progress with `- [ ]` checkboxes, and tick a task only after its tests pass.
- When a decision changes during implementation, update the spec or plan in the same branch.
