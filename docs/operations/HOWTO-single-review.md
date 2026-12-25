# How to Run a Single PR Review

One-off review against a pull request on **GitHub** or **Codeberg**.

## Quick Start

```bash
cp .env.example .env   # edit .env with your tokens
uv run python -m pr_auto_reviewer review run --repo owner/repo --pr <number>
```

## Environment

The application loads settings from `.env`. See [Configuration](../configuration/configuration.md).

### GitHub

```ini
PLATFORM_MODE=github
GITHUB_MANAGER_TOKEN=<REDACTED_GITHUB_TOKEN>         # manager token
GITHUB_REVIEWER_TOKEN=<REDACTED_GITHUB_TOKEN>      # reviewer token
GITHUB_REVIEWER_USERNAME=my-bot           # reviewer username
LLM_MODEL=code-review:latest
```

### Codeberg

```ini
PLATFORM_MODE=codeberg
FORGEJO_MANAGER_TOKEN=xxx                   # manager token
FORGEJO_REVIEWER_TOKEN=xxx                # reviewer token
FORGEJO_REVIEWER_USERNAME=my-bot          # reviewer username
LLM_MODEL=code-review:latest
```

### Both Platforms

```ini
PLATFORM_MODE=both
GITHUB_MANAGER_TOKEN=xxx
GITHUB_REVIEWER_TOKEN=xxx
GITHUB_REVIEWER_USERNAME=my-bot
FORGEJO_MANAGER_TOKEN=xxx
FORGEJO_REVIEWER_TOKEN=xxx
FORGEJO_REVIEWER_USERNAME=my-bot
LLM_MODEL=code-review:latest
```

## Options

### `review run` command

| Flag | Description |
|------|-------------|
| `--repo`, `-r` | `owner/repo` (required) |
| `--pr`, `-p` | PR number (required) |
| `--force` | Re-review even if already reviewed at this SHA |
| `--verbose`, `-v` | Show debug logs |

### Other Commands

| Command | Description |
|---------|-------------|
| `review commands --repo owner/repo --pr N [-v]` | Process issue creation commands from PR comments (see [command-guide.md](../reference/command-guide.md)) |
| `review items --repo owner/repo --pr N [-v]` | List parsed review items from latest review |
| `app clean` | Reset all reviewed-PR tracking state |
| `app bootstrap` | Initialize config and verify tokens |
| `review watch [-i INTERVAL] [-r REPO] [--once] [-p PR] [-v]` | Run polling daemon (foreground) |

## Review Modes

Set `GITHUB_REVIEW_MODE` in `.env`:

| Value | Behaviour |
|-------|-----------|
| `formal` (default) | Formal PR review with verdict + inline comments |
| `comment` | General comment on the PR |

> Codeberg formal reviews use `event: "APPROVED"` and `official: true`. Handled automatically.

## Output Modes

Set `REVIEW_OUTPUT` in `.env`:

| Value | Behaviour |
|-------|-----------|
| `forgejo` (default) | Post review to PR on Codeberg/Forgejo |
| `github` | Post review to PR on GitHub |
| `terminal` | Print review to stdout only (no API calls) |
| `file:<path>` | Write review to `<path>` and print to stdout |

Use `terminal` or `file:` for testing without touching the PR.

## Resumable Reviews

Reviews use `REVIEW_MAX_DURATION_SECONDS` (default `600`) as the per-segment
active execution boundary. The boundary is checked after completed model turns,
so a review pauses only between turns. Cumulative active time remains in the
checkpoint for telemetry and audit. The checkpoint keeps the phase, conversation
messages, guardrail counters, and inspected-file evidence for the same PR head
SHA.

A paused review prints its phase, completed turn, elapsed active time,
checkpoint ID, and next daemon cycle. The daemon resumes the checkpoint on the
next eligible cycle. Running the same `review` command again explicitly
reclaims the matching checkpoint for that SHA. A changed head SHA discards the
old checkpoint and starts a fresh review.

Checkpoint data is stored in
`~/.local/state/prar/review-checkpoints.json`. A completed review
clears its checkpoint; a failed review releases the claim while retaining the
checkpoint for a later retry.

Use `terminal` or `file:` for testing without touching the PR.

## Token Setup

See [docs/tokens/](../tokens/README.md) for full instructions on creating tokens and setting required permissions.

## Troubleshooting

| Symptom | Cause |
|---------|-------|
| `403 Forbidden` | Token missing write permissions, or reviewer is PR author |
| `401 Unauthorized` | Invalid/expired token or wrong auth header format |
| `OpenAI-compatible call failed` | OpenAI-compatible not running or model not pulled |
| `Empty diff` | PR has no changes or clone failed |

### Debug Tips

```bash
# Verbose output
uv run python -m pr_auto_reviewer review run -r owner/repo -p N -v

# Test without posting (terminal mode)
REVIEW_OUTPUT=terminal uv run python -m pr_auto_reviewer review run -r owner/repo -p N

# Check OpenAI-compatible
curl http://localhost:11434/api/tags

# View state file
cat ~/.local/state/prar/state.json | python3 -m json.tool

# Check logs (if running as service)
journalctl --user -u prar.service -f
```