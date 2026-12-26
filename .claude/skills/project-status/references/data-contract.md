# Tracking data

| File | Content |
| --- | --- |
| `docs/project-status/status.json` | Compact index: card fields, revision, required checks |
| `docs/project-status/tasks/<id>.json` | Full record of one task |
| `docs/project-status/usage/<id>.json`, `usage.json` | [Token usage](token-usage.md) |
| `docs/project-status/index.html` | Board, copied from `assets/index.html` |

## Index

```json
{
  "schemaVersion": 3,
  "project": "example",
  "revision": 4,
  "updatedAt": "2026-01-01T09:00:00Z",
  "requiredChecks": ["make check"],
  "items": [
    {
      "id": "customer-search",
      "title": "Customer search",
      "kind": "feature",
      "status": "spec",
      "summary": "Spec saved; next: implementation plan.",
      "owner": "",
      "updatedAt": "2026-01-01T09:00:00Z"
    }
  ]
}
```

- `revision` increases with every accepted status change. Token syncs do not touch it.
- `id` is a unique lowercase slug.
- `status`: `spec`, `plan`, `implementing`, `implemented`, `done`, `blocked`, `cancelled`.
- `kind`: `feature`, `bug`, `skill`, `chore`.
- `requiredChecks` is set by `tracker.py init --check`. Each finished task keeps the list it met, so changing it affects later completions only.

## Change

Passed to `tracker.py apply --change-file -` on standard input, or as a file path.

Required: `id`, `source`, `note`. New items also need `title` and `status`.

| Field | Behaviour |
| --- | --- |
| `title`, `kind`, `status`, `summary`, `owner` | Replaces the value |
| `artifacts` | Adds `{kind, path}`; `kind` is `spec`, `plan`, `implementation` or `verification`. The file must exist; the path is repository-relative with `/` |
| `verification` | Appends `{command, result, summary}`; `result` is `passed`, `failed` or `not-run`. The latest result per command counts |
| `blockedReason` | Required for `blocked`, cleared by any other status |
| `completionNote` | Required for `done` |

The tracker sets timestamps and appends to `history`.

Finishing a task:

```json
{
  "id": "customer-search",
  "status": "done",
  "summary": "Search by name and phone is available.",
  "verification": [
    {"command": "make check", "result": "passed", "summary": "Exit 0: 238 backend, 57 unit and 25 browser tests"}
  ],
  "completionNote": "All acceptance criteria in the spec checked.",
  "source": "verification-before-completion",
  "note": "Final verification passed"
}
```

## Recovery and validation

- `tracker.py validate` checks that the index and all details agree, without writing.
- `tracker.py init` finishes an update that was interrupted between the detail and the index. It also upgrades schema 2 data.
- Never replace malformed data with an empty file. Restore it from version control.
- After changing the scripts, run `python3 -B -m unittest discover -s .claude/skills/project-status/scripts`.
