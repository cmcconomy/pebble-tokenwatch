# Claude Code State Spike

**Date:** 2026-05-14
**Status:** Complete
**Mandated by:** [tokenwatch design spec §11](2026-05-14-tokenwatch-design.md)
**Machine probed:** macOS, `claude` 2.1.119 (Homebrew), Claude Code Max plan in active use.

## Question

Does Claude Code, on disk or via CLI, expose a usable `(used, limit, reset_at)` blob for the current 5-hour window? If yes, lock it into the §6 limit-resolution chain. If no, drop `local_state` and `cli_probe` from the chain — `inferred` becomes the only automatic source.

## Method

1. `ls -la ~/.claude/` and inspect every file/dir for usage-shaped content.
2. `claude --help` and review every subcommand for non-interactive usage output.
3. Sample a recent `~/.claude/projects/*/*.jsonl` to confirm transcript shape.

## Findings

### `~/.claude/` inventory (relevant entries)

| Path | Content | Usable for limits? |
|------|---------|--------------------|
| `policy-limits.json` | `{restrictions: {allow_remote_control, allow_quick_web_setup, enforce_web_search_mcp_isolation}, compliance_taints: []}` — MCP/web feature policy, **not** token limits. Misleading filename. | No |
| `stats-cache.json` | `{version:3, lastComputedDate, dailyActivity:[{date, messageCount, sessionCount, toolCallCount}]}` — daily aggregates. No tokens. No windows. No limit. | No |
| `usage-data/` | `report.html` (67 KB static HTML), `facets/`, `session-meta/<uuid>.json` with per-session aggregates (`input_tokens`, `output_tokens`, `duration_minutes`, tool counts, etc.). Historical reporting only — no current-window state, no limit. | No (but `session-meta/` confirms token fields exist in transcripts) |
| `sessions/<pid>.json` | `{pid, sessionId, cwd, startedAt, version, status, updatedAt}` — running-process registry. | No |
| `cache/` | `changelog.md`, `my-closed-issues.json`. Unrelated. | No |
| `settings.json` | User settings (theme, etc.). | No |
| `projects/<slug>/*.jsonl` | **The transcript log.** Each assistant turn carries `message.usage.{input_tokens, output_tokens, cache_creation_input_tokens, cache_read_input_tokens}`, plus `model`, `timestamp`, `sessionId`, `cwd`, `gitBranch`, `version`. | **Yes — primary data source for `tokens_used`. No limit field, no reset_at.** |

Sample assistant `message.usage` payload:

```json
{
  "input_tokens": 6,
  "cache_creation_input_tokens": 10995,
  "cache_read_input_tokens": 15177,
  "output_tokens": 71,
  "service_tier": "standard",
  "cache_creation": {"ephemeral_1h_input_tokens": 10995, "ephemeral_5m_input_tokens": 0}
}
```

### CLI surface (`claude --help`, `claude 2.1.119`)

Top-level subcommands: `agents`, `auth`, `auto-mode`, `doctor`, `install`, `mcp`, `plugin`, `setup-token`, `update`. **None expose usage / limits / window state.**

`/usage` is documented as an **interactive slash command** — only available inside a running session. Invoking it via `claude -p "/usage"` would spawn a new session (consuming tokens and 5-hour-window budget just to read a number), so it is rejected as a probe.

## Conclusions

1. **`local_state` is not viable.** Nothing in `~/.claude/` carries current-window `(used, limit, reset_at)`. The transcripts have `used` (via summation) but neither `limit` nor `reset_at` is persisted.
2. **`cli_probe` is not viable.** No non-interactive subcommand returns usage. The only interactive surface (`/usage`) is too expensive to use as a poll.
3. **`inferred` becomes the sole automatic limit source.**
4. **Transcript-based window math is solid.** Tokens, timestamps, and session IDs are all reliably present.

## Impact on §6 (Limit Resolution chain)

Replace the chain in `config.toml` and in `ClaudeCodeProvider`:

```toml
# BEFORE
limit_strategy = ["local_state", "cli_probe", "inferred", "user_override"]
# AFTER (v1)
limit_strategy = ["inferred", "user_override"]
```

`LimitSource` enum keeps `LOCAL_STATE` and `CLI_PROBE` values for forward-compat (future Claude Code versions may expose them), but neither is implemented in v1.

`window_end` is computed deterministically as `window_start + 5h` from the transcript, so `reset_in_sec` is exact — no estimation needed for the reset countdown.

## Open questions (not blocking)

- **Plan-tier baseline for `inferred`.** The rolling-max heuristic needs a `configured_minimum` floor so the first session of a fresh install doesn't display an absurdly small limit. Plan inference from transcripts isn't reliable (cache tokens vary wildly by workload). v1 will expose `plan_tier_override_tokens` in config; default 0 (no floor) means the bar reads as a generous unknown until usage data accumulates.
- **`/usage` parsing.** If a future Claude Code release adds `claude usage --json`, we can re-add `cli_probe` to the chain with one file change. The `LimitSource` enum already accommodates this.
