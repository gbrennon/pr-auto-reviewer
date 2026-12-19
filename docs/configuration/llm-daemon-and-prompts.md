# LLM Configuration

| Variable | Default | Description |
|----------|---------|-------------|
| `LLM_HOST` | — | LLM API endpoint; must be explicitly configured |
| `LLM_MODEL` | — | Model name |
| `LLM_TIMEOUT` | `120` | Seconds before a generation request times out |
| `LLM_MAX_TURNS` | `10` | Maximum conversation turns per phase; use `20` as the bounded live-review setting |
| `MAX_CONTEXT_TOKENS` | `24000` | Maximum chat history tokens sent to the LLM |
| `LLM_ENABLE_THINKING` | unset | Optional llama.cpp `chat_template_kwargs.enable_thinking` override |
| `LLM_MAX_RETRIES` | `5` | Max retries on transient LLM errors |
| `REVIEW_MAX_RETRIES` | `1` | Max complete review attempts after a failed review |
| `REVIEW_MAX_DURATION_SECONDS` | `600` | Active seconds allowed per review segment before pausing |


## Guardrail scaling

Reviewer conversations scale their exploration budget from the readable changed
files. The shared `GuardrailScalingConfig` owns the file-count parameters:

| Parameter | Default | Effect |
|-----------|---------|--------|
| `min_turns_base` | `6` | Minimum turn budget floor |
| `min_turns_per_file` | `1` | Additional minimum turns per readable file |
| `max_turns_base` | `12` | Maximum turn budget floor |
| `max_turns_per_file` | `2` | Additional maximum turns per readable file |
| `max_tool_calls_base` | `24` | Maximum tool-call budget floor, reserving room for setup, validation, and finalization |
| `max_tool_calls_per_file` | `1` | Additional tool calls per readable file |

Existing `max_turns`, `max_empty_responses`, and
`max_unparseable_responses` dependency parameters remain supported. Supply a
`GuardrailScalingConfig` through the conversation dependencies when a
conversation needs a different scaling policy; do not duplicate the arithmetic
in a conversation implementation.

`MAX_CONTEXT_TOKENS` limits the conversation history sent with each LLM request.
The default is `24000`, which is a conservative value for local model servers.
`LLM_ENABLE_THINKING=false` asks compatible llama.cpp chat templates to return
the final answer in the content channel instead of emitting only reasoning text.
Leave it unset for models that require reasoning-only responses.
It is separate from the model server's advertised context window: a larger
server window does not guarantee that the host has enough memory to process a
large request safely.

Set the value in `~/.config/pr-auto-reviewer/config`, the project `.env`, or the
shell environment:

```bash
MAX_CONTEXT_TOKENS=131072
```

The shell environment has the highest precedence. Restart the daemon after
changing the setting so it reloads configuration:

```bash
pr-auto-reviewer restart
```

Use a lower value if the model server becomes slow or unavailable during long
reviews. Use a higher value only when the server has sufficient memory and the
review needs more conversation history.

## Daemon Settings

| Variable | Default | Description |
|----------|---------|-------------|
| `POLL_INTERVAL` | `60` | Seconds between PR checks in watch mode |
| `RUN_ONCE` | `false` | Run one check cycle and exit |
| `REPOS_FILTER` | — | Single `owner/repo` to watch (empty = all repos, same as `-r` flag) |
| `REPOS_ALLOW_LIST` | — | Exact polling repositories; prefer canonical TOML arrays |
| `FORCE_PR` | — | PR number to re-review regardless of state |
| `DEBUG` | `false` | Enable debug logging (`1`, `true`, or `yes`) |
| `ENV` | `development` | Set to `production` to load from user config |

Persist the canonical allow list in `settings.toml`:

```toml
REPOS_ALLOW_LIST = ["github:owner/repo", "forgejo:owner/other"]
```

Legacy dotenv input remains compatible with comma- or newline-separated
`owner/repo` entries. Entries may include a platform prefix such as
`github:owner/repo` or `forgejo:owner/repo`; matching is case-insensitive and
exact. Internally, `Config.repos_allow_list` remains an immutable tuple. The
allow list applies to polling mode and does not restrict the one-off `review`
command.

## Prompt Tuning

| Variable | Default | Description |
|----------|---------|-------------|
| `MAX_PROMPT_TOKENS` | `9999` | Prompt token budget ceiling |
| `MAX_FILE_CHARS` | `3000` | Max characters per source file in prompt |
| `MAX_FILES` | `10` | Max files included in the review prompt |
| `MAX_STRUCTURE_LINES` | `100` | Max lines of repo structure in prompt |
| `USE_COMPACT_TEMPLATE` | `false` | Use the shorter prompt template |
| `USE_STRICT_FRAGMENT_SELECTION` | `false` | Only include fragments for changed files |
