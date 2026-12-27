# Automatic pull request review

When a pull request is raised, a review agent reads it and posts a summary for the team lead plus comments on the lines with problems. It only comments. The team lead decides and merges.

| Part | Where | Changes with the tool |
| --- | --- | --- |
| Review rules, severity and output format | [REVIEW.md](../REVIEW.md) | No |
| Project rules | [AGENTS.md](../AGENTS.md) | No |
| Running the review with Claude | [.github/workflows/pr-review.yml](../.github/workflows/pr-review.yml) | Yes |
| Running the review with Copilot | A ruleset in the GitHub settings | Yes |

To change what the review looks for, edit `REVIEW.md` only.

## Set up Claude

Needs administrator access to the repository.

1. Install the [Claude GitHub App](https://github.com/apps/claude) on the repository.
2. Add one secret under Settings > Secrets and variables > Actions:
   - `CLAUDE_CODE_OAUTH_TOKEN` to use a Claude Pro or Max subscription. Create it with `claude setup-token`.
   - or `ANTHROPIC_API_KEY` to pay per use.
3. Merge the workflow and `REVIEW.md` into `main`. Reviews start with the next pull request, because the review uses the rules on the base branch.

A review runs when a pull request is opened, reopened, marked as ready, or gets a new push. Drafts, forks and pull requests from bots are skipped.

The review is also skipped when every new commit starts with `chore:` or `chore(scope):`. New commits are those of the push; when a pull request is opened, reopened or marked ready, they are all of its commits. This applies to Claude only, not to Copilot.

## Switch to GitHub Copilot

1. Check that the plan includes Copilot code review. Copilot Free does not.
2. Under Settings > Rulesets, create a branch ruleset for the default branch and select "Automatically request Copilot code review". Select "Review new pushes" to match the current behavior.
3. Under Settings > Secrets and variables > Actions > Variables, set `PR_REVIEWER` to `copilot`. This turns the Claude job off.

Copilot reads `REVIEW.md` and `AGENTS.md` by itself, so no rules need to be copied. To switch back, disable the ruleset and set `PR_REVIEWER` to `claude`.

**Differences to expect with Copilot**

- It reads the rules from the pull request's own branch, not from the base branch. Look closely at any pull request that changes `REVIEW.md` or `AGENTS.md`.
- It has its own review layout, so the summary may not follow the template exactly.

Sources, checked on 2026-12-26: [Claude Code Action](https://github.com/anthropics/claude-code-action), [Copilot automatic review](https://docs.github.com/en/copilot/how-tos/use-copilot-agents/request-a-code-review/configure-automatic-review), [Copilot instruction files](https://docs.github.com/en/copilot/reference/custom-instructions-support).

## Checks

[.github/workflows/ci.yml](../.github/workflows/ci.yml) runs `make check` on every pull request and every push to `main`, chore commits included. It needs no secrets. There is no deployment step.

## Update the actions

The actions in both workflows are pinned to a commit. To update one, replace the commit and the version comment next to it, after reading its release notes.
