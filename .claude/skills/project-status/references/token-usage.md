# Token usage

## Files

| File | Content | Commit |
| --- | --- | --- |
| `docs/project-status/usage/<id>.json` | One record per run of one task | Yes |
| `docs/project-status/usage.json` | Totals per task, for the board | Yes |
| `docs/project-status/.local/` | Focus and assignment log, lock | No; it ignores itself |

A run is one subagent in one session, or the part of a main session spent on the task:

```json
{
  "session": "0f3c…",
  "agent": "a1b2c3",
  "step": "task-2",
  "source": "marker",
  "agentType": "sonnet-high",
  "label": "Implement search form",
  "startedAt": "2026-01-01T10:02:00.000Z",
  "endedAt": "2026-01-01T10:09:00.000Z",
  "models": {
    "claude-sonnet-5-6": {"requests": 12, "input": 40, "cacheWrite": 61200, "cacheRead": 402000, "output": 8100}
  }
}
```

`agent` is `main` for the main session. `source` says how the run was attributed: `assigned`, `marker`, `parent`, `focus`, or `previous` when the local log was lost and the ledger's earlier answer was kept. No prompt or reply text is stored.

## What the numbers mean

- **New input**: `input` + `cacheWrite`. Tokens the model processed for the first time.
- **Cache read**: context resent on every request and read from cache. It grows with the number of requests.
- **Output**: generated tokens, thinking included.
- **Total**: the sum of all of these.

The totals are not a cost. Each class has its own price, and prices differ by model.

## How it is counted

Each sync recomputes whole sessions, so repeating it changes nothing and a resumed agent simply grows.

- One API response is stored as several transcript lines that repeat the same usage. Responses are counted once by message ID; adding up lines gives a result several times too high.
- A response that a forked agent inherited from its parent is counted for the parent only.
- `totalTokens` in an Agent tool result is the size of the last request, not the run's consumption. Do not use it as a total.

## Known limits

- **Internal format.** Claude Code documents its transcript format as internal and subject to change. If usage stops appearing after an upgrade, compare a small session with `claude -p --output-format json`, then adjust `read_transcript()` or `agent_files()` in `scripts/usage.py`.
- **Internal calls are missing.** Compaction, titles and the summarizing inside `WebFetch` are not in the transcripts' usage. Figures are therefore below Claude Code's own session total.
- **Transcripts expire.** Claude Code deletes them after `cleanupPeriodDays`, 30 days by default. Recorded runs stay; work never synced in that time is lost.
- **One machine at a time.** Each machine can only read its own sessions. Commit the ledgers to combine them.
- **The last message may lag.** A hook can fire before the final reply is on disk. The next sync corrects it.
- **Claude Code only.** Status tracking works with any agent, token usage does not.

For organization-wide reporting or cost, use Claude Code's OpenTelemetry export. It does not know tracking IDs.

## Fixing the record

- Run on the wrong task: `usage.py assign <agent-id> <id>#<step>`, inside that session or with `--session <id>`.
- Merge conflict in `usage/<id>.json`: keep the runs from both sides. In `usage.json`: take either side, then run `usage.py rollup`.
