# Instructions for AI agents

<TODO: one sentence: what the product is, who uses it, what matters most.>

Values marked `<TODO: ...>` are not decided yet. If a task depends on one, ask; do not guess.

## Branches
- Work on a branch created from `main`. Never commit directly to `main`.
- Commit only when asked. An approved plan counts as that request for its per-task commits on the feature branch.
- Never push, merge or open a PR unless asked.

## Commands
- Install: `<TODO: install command>`
- Run: `<TODO: dev command>`
- Test one file: `<TODO: single-file test command>`
- Final check: `<TODO: typecheck, lint and full test command>`

## Architecture
- `<TODO: source directory>`: <TODO: what it contains, who imports it>
- `<TODO: read-only directory, if any>`: read only, never edit.

## Mandatory rules
- Never commit secrets or real customer data.
- <TODO: project rules, written so that they can be checked>

## Ask first
- Changing an API contract.
- Adding a dependency.
- Touching authentication or customer data.

## Tests
- While coding, run only the related tests. Run the full suite once, at the final check.
- Report a check as passing only after running it and reading its output.

## Workflow
- Question or feasibility check: answer it, and discard any trial code.
- Small change (within an existing flow): describe the design in a few sentences in chat, wait for approval, then code.
- Large change: spec, plan, code and test, review, final check, then merge or PR. Wait for approval after the spec, after the plan, and before integrating.
- Review: fix all serious findings. After two fix rounds, report back instead of starting a third.
- Specs go in `docs/specs/YYYY-MM-DD-<name>.md`, plans in `docs/plans/YYYY-MM-DD-<name>.md`. Do not use `docs/superpowers/`.
- UI prototypes are a single HTML file in `docs/design/<name>/`.
- Briefs, logs and screenshots are temporary: keep them in gitignored directories and delete them when done.

## Skills
- If a skill conflicts with this file, follow this file. This includes where documents are saved, when to commit, and when to run the full suite.
- Skills are installed in the repo without a prefix: read `superpowers:<name>` in a skill as `<name>`.
- Do not edit the skills listed in `skills-lock.json`; put project overrides here.
