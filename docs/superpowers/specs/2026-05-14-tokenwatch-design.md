# tokenwatch — Design Spec

**Date:** 2026-05-14
**Status:** Approved for planning
**Scope:** v1, personal use (single user, single dev machine), foreground-only watch app

## 1. Goal

A Pebble watch app, **tokenwatch**, that shows live Claude Code 5-hour-window usage on the wrist and notifies the user when usage crosses configurable thresholds. Built to extend later to other LLM platforms (Anthropic API, OpenAI, Gemini) via a provider plugin model.

## 2. Non-Goals (v1)

- Distribution to other users (no setup wizard, no install scripts, no cross-platform packaging beyond what the dev machine needs).
- Background alerts when the watch app is closed. (Documented as future work; see §10.)
- Cloud relay / off-LAN access.
- Multiple-machine aggregation.

## 3. Architecture

Three components, two well-defined boundaries:

```
┌──────────────────────────┐      HTTP (LAN)      ┌─────────────────────┐    BT/AppMessage   ┌──────────────┐
│ Collector daemon (Py)    │ ───────────────────▶ │ Phone companion     │ ─────────────────▶ │ Watch app    │
│  ~/.claude/projects/*    │  GET /usage          │  (PebbleKit JS in   │  compact dict      │  (C, Pebble) │
│  watchdog → window math  │  bearer token        │   Pebble phone app) │  every ~30s        │              │
│  Provider plugins        │                      │  polls daemon       │                    │              │
└──────────────────────────┘                      └─────────────────────┘                    └──────────────┘
```

- **Daemon ↔ Phone:** small HTTP API, bearer-token auth, polling only.
- **Phone ↔ Watch:** PebbleKit AppMessage, compact dict (pct, used, limit, reset_in_sec, burn_rate, alert_level, limit_source, provider_id).
- **Daemon ↔ Providers:** `UsageProvider` plugin interface (§5).

Smart logic lives in the daemon. The phone is a thin proxy. The watch is a dumb renderer. This keeps the watch reliable and battery-friendly, and means adding providers later only touches the daemon.

**Target Pebble hardware:** baseline is Pebble Time / Pebble 2 / Core Time 2 (color, 144×168). Monochrome fallback build for original Pebble.

## 4. Daemon

**Tech:** Python 3.12+, managed with `uv`. Dependencies: `fastapi`, `uvicorn`, `httpx`, `watchdog`, `pydantic`, `pydantic-settings`, `pytest` (dev). `pathlib` for file ops, stdlib `logging` for output.

**Process:** long-running local service. Runs as a user-level launchd agent on macOS (a `~/Library/LaunchAgents/com.tokenwatch.daemon.plist` is fine for v1; can be started manually during dev).

**Config:** `~/.config/tokenwatch/config.toml` (PydanticSettings, with env-var override).

```toml
[server]
bind = "127.0.0.1"  # or "0.0.0.0" for LAN
port = 8787
bearer_token = "<generated on first run>"

[providers.claude-code]
enabled = true
claude_dir = "~/.claude"          # override if non-default
plan_tier_override_tokens = 0      # 0 = use inference / discovered value
limit_strategy = ["local_state", "cli_probe", "inferred", "user_override"]

[alerts]
thresholds_pct = [50, 80, 95]
burn_rate_spike_multiplier = 2.0
```

**HTTP API:**

| Method | Path                           | Purpose                                            |
| ------ | ------------------------------ | -------------------------------------------------- |
| GET    | `/health`                      | Liveness probe.                                    |
| GET    | `/usage`                       | List of current `UsageSnapshot` (one per provider).|
| GET    | `/usage/{provider_id}`         | Single provider snapshot.                          |
| PUT    | `/config/providers/{id}`       | Apply user override (e.g. limit) from phone webview.|

All non-`/health` endpoints require `Authorization: Bearer <token>`.

**File watching:** `watchdog` on `~/.claude/projects/**/*.jsonl`. On modify, tail-read new lines, parse JSON, extract `(timestamp, input_tokens, output_tokens, cache_creation_input_tokens, cache_read_input_tokens, model, session_id)` from assistant turns. Append to an in-memory event log (deque, capped at ~24h of events).

## 5. Provider Abstraction

**`UsageSnapshot`** (Pydantic model):

```python
class WindowKind(StrEnum):
    ROLLING_SESSION = "rolling_session"
    CALENDAR_MONTH = "calendar_month"
    RATE_LIMIT_MINUTE = "rate_limit_minute"

class LimitSource(StrEnum):
    LOCAL_STATE = "local_state"
    CLI_PROBE = "cli_probe"
    INFERRED = "inferred"
    USER = "user"
    UNKNOWN = "unknown"

class UsageSnapshot(BaseModel):
    provider_id: str
    display_name: str
    window_kind: WindowKind
    window_start: datetime
    window_end: datetime
    tokens_used: int
    tokens_limit: int | None
    limit_source: LimitSource
    cost_used_usd: float | None
    cost_limit_usd: float | None
    burn_rate_tokens_per_min: float
    captured_at: datetime
```

**`UsageProvider`** (Protocol):

```python
class UsageProvider(Protocol):
    provider_id: str
    display_name: str
    async def start(self) -> None: ...
    async def stop(self) -> None: ...
    async def snapshot(self) -> UsageSnapshot: ...
    async def apply_override(self, override: dict) -> None: ...
```

**Plugin discovery:** providers register via `entry_points` group `tokenwatch.providers`. For v1, only the built-in `ClaudeCodeProvider` is registered. Hook is in place so a future `pip install tokenwatch-openai` is the only step needed to add a provider.

## 6. ClaudeCodeProvider (v1's only provider)

**Window math:** mirrors Claude Code's 5-hour session behavior. A session window starts at the first assistant turn after a gap of ≥5 hours; it ends 5 hours after that start. Current-window usage = sum of `(input + output + cache_creation + cache_read)` tokens across all turns whose timestamp lies in `[window_start, window_end)`. Cross-checked against `ccusage` output during development.

**Limit resolution (the chain):**

1. **`local_state`** — read `~/.claude/` for any cached `{used, limit, reset_at}` blob.
   *Status: TBD — see §11 (Investigation Spike).* If found and parseable, use it.
2. **`cli_probe`** — shell out to a non-interactive `claude` usage subcommand (e.g. `claude usage --json`) if one exists.
   *Status: TBD — see §11.* If found, run it on a 60s cadence, cache the result.
3. **`inferred`** — rolling-max heuristic. Track the largest observed completed-window total over the last 30 days; current-plan limit = `max(observed_max, configured_minimum) × 1.05` rounded up. Bumps upward when a new max is observed.
4. **`user_override`** — value supplied via `PUT /config/providers/claude-code` from the phone config webview. Always wins.

The `limit_source` field on each snapshot reports which step won. The watch and config UI surface this so the user knows when a number is approximate.

**Burn rate:** tokens summed over the last 5 minutes ÷ 5. Trend arrow = sign of (last-5-min rate − previous-5-min rate) with a small dead zone.

## 7. Phone Companion (PebbleKit JS)

**Files:** standard Pebble app layout, JS in `src/pkjs/index.js`, config webview in `src/pkjs/config.html` (hosted statically; URL passed to Pebble via `Pebble.openURL`).

**Behavior:**

- On watch app open: read settings (daemon URL, bearer token, polling interval) from `Settings`.
- Poll daemon `GET /usage` on a 30s timer (configurable 15–120s).
- Pick the active provider (highest % used, or pinned).
- Compute alert state by comparing against previous snapshot; dedupe with a `(provider_id, alert_kind, window_start)` key stored in `localStorage`.
- Forward a compact `AppMessage` dict to the watch on every poll, or sooner if an alert fires.
- On `GET /usage` failure: emit a "disconnected" frame to the watch; back off exponentially up to 2 minutes.

**Config webview (`config.html`):**

- Daemon URL + bearer token (initial setup).
- Polling interval.
- Per-provider: show inferred limit, allow override (writes back via `PUT /config/providers/{id}`).
- Alert toggles (per kind: threshold, reset, burn-rate spike).
- Color thresholds (% values for green/amber/red).

## 8. Watch App (C, Pebble SDK)

**Files:** `src/c/tokenwatch.c`, `package.json` declaring `pebble` block with capabilities (`configurable`, `bluetooth`).

**View:**

```
┌──────────────┐
│ Claude Code  │  provider display_name (small font, top)
│              │
│    73%       │  big % glyph, color-coded green/amber/red
│ 146k / 200k  │  "k" or "M" suffixed; ~ prefix if inferred
│              │
│ resets 2:14  │  HH:MM until window_end
│ 480 t/min ▲  │  burn rate + trend arrow ▲ ▼ ▬
└──────────────┘
```

**Disconnected state:** values rendered as `—`, small disconnected icon in the corner, no buzz.

**Provider switching:** up/down buttons cycle providers (v1 only has one, so this is a no-op; the wiring exists).

**No alert logic on the watch.** Phone-side decides when to vibrate; sends an `alert_level` field with each frame, watch acts on transitions.

## 9. Alerts (v1: foreground-only)

Fires when:

- Crossing **50%, 80%, 95%** upward (configurable). One buzz, banner `"Claude Code: 80% used, ~1h12m left."`
- **Window reset** (transition to a new window). Double buzz, banner `"Window reset. 0% used."`
- **Burn-rate spike** (>2× rolling 30-min average, sustained ≥60s). One buzz, banner `"Burn rate just spiked."`

Each alert kind is independently toggleable. Dedupe key: `(provider_id, alert_kind, window_start)`; state in phone `localStorage`.

**Foreground-only is explicit.** When the watch app is closed, PebbleKit JS stops; no polling, no alerts. Acknowledged tradeoff for v1.

## 10. Future Work (documented, not built)

**Background alerts via push channel.** Add a `NotificationSink` abstraction in the daemon; first implementation is `NtfySink` that POSTs to a user-configured ntfy.sh topic (anonymous UUID, no account). User installs the ntfy app on their phone; Pebble mirrors the resulting OS notification automatically — no tokenwatch app needs to be running. Alert deduping moves daemon-side. Other sinks (MQTT, Telegram, Discord webhook, Pushover) can drop in.

**Additional providers.** `AnthropicAPIProvider` (Admin API `/v1/organizations/usage_report/messages`, billing cost reports). `OpenAIProvider`, `GeminiProvider`, etc. All discovered via the `tokenwatch.providers` entry point.

**Cloud relay.** Daemon optionally pushes snapshots to a hosted relay so the phone works off-LAN.

**Shippable v1B.** Setup wizard, install scripts, signed binaries, multi-OS daemon packaging.

## 11. Investigation Spike (must precede implementation)

Before locking the limit-resolution chain, do a small spike:

1. Inventory `~/.claude/` contents on a machine that has used Claude Code with a Pro/Max plan. Look for files with current usage / limit / reset data.
2. Run `claude --help`, `claude usage --help`, `claude /usage` non-interactively. Identify any subcommand that prints structured usage data.
3. If something usable exists, document its shape and update §6's `local_state` / `cli_probe` steps with concrete details. If nothing exists, drop those strategies from the chain; `inferred` becomes the only automatic source.

Spike output: a one-page note in `docs/superpowers/specs/2026-05-14-claude-code-state-spike.md` recording what was found, before any production code is written.

## 12. Testing Strategy

**Daemon:**
- Unit tests with `pytest` over sample JSONL fixtures (drawn from real `~/.claude/projects/` transcripts, anonymized).
- Window-math tests: gaps, multi-session days, model mix, cache tokens.
- Inference tests: synthetic transcripts, assert rolling-max behavior.
- HTTP API tests with `httpx.AsyncClient` against the FastAPI app.
- Snapshot fixtures: deterministic JSON outputs to lock the API shape.

**Phone JS:**
- Light unit tests for alert-dedupe logic and snapshot-diffing, runnable in Node with a mocked `Settings` / `localStorage`.

**Watch C:**
- Manual testing on the Pebble emulator + a physical watch. No automated tests (cost/benefit not there for v1).

## 13. Repo Layout

```
pebble-claudemeter/
├─ daemon/                # Python uv project
│  ├─ pyproject.toml
│  ├─ src/tokenwatch/
│  │   ├─ __init__.py
│  │   ├─ config.py
│  │   ├─ server.py          # FastAPI app
│  │   ├─ providers/
│  │   │   ├─ base.py        # Protocol, UsageSnapshot
│  │   │   └─ claude_code.py
│  │   └─ alerts.py          # (future: sinks)
│  └─ tests/
├─ pebble/                # Pebble app (npm pebble project)
│  ├─ package.json
│  ├─ src/c/tokenwatch.c
│  └─ src/pkjs/
│      ├─ index.js
│      └─ config.html
└─ docs/superpowers/specs/
   └─ 2026-05-14-tokenwatch-design.md  (this file)
```
