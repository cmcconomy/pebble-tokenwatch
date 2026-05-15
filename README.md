# tokenwatch

**Your Claude Code usage on your wrist.**

`tokenwatch` is a Pebble watch app that shows live Claude Code 5-hour-window
token usage from your wrist. The current `%` of the inferred limit, a
color-coded progress bar, two live bargraph charts (cumulative tokens and
moment-to-moment burn rate), and threshold + window-reset alerts that buzz
the watch when you hit 50% / 80% / 95% or when a fresh 5-hour window begins.

The app talks to a small local daemon on your dev machine that watches
`~/.claude/projects/**/*.jsonl` in real time. Nothing leaves your LAN.

![tokenwatch on Pebble 2 Duo](docs/images/screenshot.png)

> Header shows the time, date, and watch battery (`B.31` = 31% battery).
> The big number is the percent of the current 5-hour window used.
> The two graphs (toggle to text view with the **DOWN** button) plot
> live usage: **TOT** is cumulative tokens with a dotted line at the
> inferred limit; **NOW** is at-the-instant burn rate (tokens/min).

## Architecture

```
┌──────────────────────────┐    HTTP (LAN)   ┌─────────────────────┐  Bluetooth   ┌──────────────┐
│ tokenwatch daemon (Py)   │ ──────────────▶ │ Core Devices app    │ ───────────▶ │ Pebble watch │
│  watches ~/.claude/...   │  GET /usage     │ (PebbleKit JS)      │  AppMessage  │  (C app)     │
│  5-hour window math      │  bearer token   │  polls daemon       │  every ~30s  │              │
│  on your dev machine     │                 │  on your phone      │              │              │
└──────────────────────────┘                 └─────────────────────┘              └──────────────┘
```

Three pieces: a Python FastAPI daemon, a PebbleKit JS phone companion, and
a small C watch app. All in this repo.

---

## For end users

### Prerequisites

- A Core Devices Pebble watch (currently the only supported watch is the
  **Pebble 2 Duo**, but the build targets all 7 Pebble platforms — others
  should work, untested). Paired to your phone with the Core Devices app.
- A Mac or Linux dev machine where you run Claude Code, on the same Wi-Fi
  as your phone. (We poll your local `~/.claude/projects/` to compute usage.)
- `uv` installed on the dev machine: `brew install uv` (macOS) or
  [astral.sh/uv](https://astral.sh/uv/).

### 1. Install and run the daemon (on your dev machine)

```bash
git clone https://github.com/cmcconomy/pebble-tokenwatch.git
cd pebble-tokenwatch/daemon
uv sync
```

Pick a bearer token (any string — you'll enter it once on your phone) and
start the daemon. It needs to be reachable from your phone, so bind to your
LAN address, not 127.0.0.1:

```bash
# Write a config file
mkdir -p ~/.config/tokenwatch
cat > ~/.config/tokenwatch/config.toml <<'EOF'
[server]
bind = "0.0.0.0"
port = 8788
bearer_token = "your-chosen-token"

[providers.claude-code]
enabled = true
EOF

# Run the daemon
TOKENWATCH_CONFIG=~/.config/tokenwatch/config.toml uv run python -m tokenwatch
```

Verify from the same machine:

```bash
curl http://127.0.0.1:8788/health
# → {"status":"ok"}
```

Find your dev machine's LAN IP (e.g. `ipconfig getifaddr en0` on macOS) —
your phone will use this to reach the daemon.

To keep the daemon running across reboots on macOS, see
`daemon/ops/com.tokenwatch.daemon.plist.template` and `daemon/README.md`.

### 2. Install the watch app

Build a `.pbw` (see "For developers" below) — or download one if a release
is available — and AirDrop / share it to your phone. Open it in the Core
Devices app and install to your watch.

### 3. Configure the watch app from your phone

In the Core Devices app, find `tokenwatch` and open its **Settings** /
**Configure** screen. Enter:

- **Daemon URL:** `http://<your-dev-machine-LAN-IP>:8788`
- **Bearer token:** the one you chose above
- **Poll interval:** 30 seconds is fine
- **Color thresholds:** `50,80,95` for default green/yellow/orange/red
- **Threshold alerts** + **Window-reset alert** checkboxes: enabled

Save. Within ~30 seconds the watch should switch from `no signal` to live
usage.

### Watch face

- **Default view** is the bargraph dashboard (TOT on top, NOW on bottom).
- **Press DOWN** (bottom-right button) to toggle to a text view with
  `tokens used / limit`, `resets @ HH:MM`, and current `t/min`.
- **AppGlance** publishes `73% • 2h12m left` to the Pebble launcher so you
  can see usage without opening the app.

---

## For deploying to your own watch in dev mode

If you cloned this repo and want to flash your own builds directly from
the dev machine (no AirDrop dance):

1. Install the Pebble SDK and Pebble Tool (see "For developers" below).
2. On your phone, in the **Core Devices app** → Settings → Developer →
   toggle **Developer Connection** on. Note the **Server IP** shown
   (it'll be your phone's Wi-Fi IP, e.g. `192.168.1.42`).
3. Make sure phone and laptop are on the **same Wi-Fi** with no AP
   client isolation. (`pebble install --cloudpebble` is a fallback if
   your router blocks peer-to-peer.)
4. From `pebble/`:
   ```bash
   pebble build
   pebble install --phone <your-phone-IP>
   ```
5. To tail watch logs: `pebble logs --phone <your-phone-IP>`.

**If install hangs with `libpebble2.exceptions.TimeoutError`:** the Dev
Connection toggle on your phone has gone idle (it does this on its own
after periods of inactivity, especially overnight). Toggle it off + on
in the Core Devices app and retry.

See [`CLAUDE.md`](CLAUDE.md) for a complete list of known pitfalls.

---

## For developers

### One-time setup

```bash
# Pebble SDK and tool (canonical Core Devices install path)
brew install python node uv
uv tool install pebble-tool --python 3.13
pebble sdk install latest

# Python daemon environment
cd daemon && uv sync && cd ..

# pkjs Jest deps
cd pebble && npm install && cd ..
```

### Repo layout

```
pebble-tokenwatch/
├─ daemon/                Python FastAPI daemon (uv project)
│  ├─ src/tokenwatch/
│  └─ tests/
├─ pebble/                Pebble app
│  ├─ package.json
│  ├─ wscript             # Waf build script (required by SDK 4.9)
│  ├─ src/c/              # watch app (C)
│  ├─ src/pkjs/           # phone companion (ES5 JS)
│  ├─ tests/              # Jest tests for the pure pkjs modules
│  └─ resources/images/   # icon + label PNGs
├─ docs/
│  └─ superpowers/        # design spec, plans, reviews
└─ CLAUDE.md              # canonical pitfalls + era guardrails
```

### Daemon

```bash
cd daemon
uv run pytest                       # 53 tests, all green
uv run python -m tokenwatch         # run the server
```

The daemon exposes:

| Method | Path                            | Notes                     |
| ------ | ------------------------------- | ------------------------- |
| GET    | `/health`                       | no auth                   |
| GET    | `/usage`                        | bearer auth; all providers |
| GET    | `/usage/{provider_id}`          | bearer auth; one provider |
| PUT    | `/config/providers/{id}`        | bearer auth; override limit |

`UsageSnapshot` is the wire shape — see `daemon/src/tokenwatch/models.py`.

### Historical data / analytics

The daemon persists everything it sees to a SQLite database at
`~/.local/share/tokenwatch/usage.db` (override via `[storage] db_path`
in config). Two tables:

| Table | Row granularity | Columns |
| --- | --- | --- |
| `turns` | One per assistant turn ingested from a transcript | `provider_id`, `session_id`, `timestamp_ms`, `model`, `total_tokens` |
| `snapshots` | One per `/usage` poll the daemon serves | `captured_at_ms`, `provider_id`, `window_start_ms`, `window_end_ms`, `tokens_used`, `tokens_limit`, `limit_source`, `burn_rate_tokens_per_min`, `session_pct`, `weekly_all_pct`, `weekly_sonnet_pct` |

Query directly with DuckDB (most ergonomic for analytics), `sqlite3`, or
any other tool that reads SQLite:

```bash
duckdb ~/.local/share/tokenwatch/usage.db
> -- Hourly token usage by model, last 7 days
> SELECT date_trunc('hour', make_timestamp(timestamp_ms * 1000)) AS hour,
>        model,
>        SUM(total_tokens)                                       AS tokens
> FROM turns
> WHERE timestamp_ms > (epoch_ms(current_timestamp) - 7*24*3600*1000)
> GROUP BY hour, model
> ORDER BY hour DESC;

> -- Live probe pct vs inferred pct over the last day
> SELECT make_timestamp(captured_at_ms * 1000) AS t, session_pct, limit_source
> FROM snapshots
> WHERE captured_at_ms > (epoch_ms(current_timestamp) - 24*3600*1000)
> ORDER BY t;
```

Disable persistence by setting `[storage] enabled = false` in
`~/.config/tokenwatch/config.toml`.

### Pebble app

```bash
cd pebble
npm test                            # 23 Jest tests for pkjs modules
pebble build                        # produces build/pebble.pbw
pebble install --emulator basalt    # flash to QEMU
pebble install --phone <IP>         # flash to real watch (see above)
pebble logs --phone <IP>            # tail watch logs
```

The `pkjs/` files (`daemon.js`, `transform.js`, `alerts.js`, `config.js`)
are pure, dependency-injection-style modules — they unit-test in Node
even though they ship in a stripped JSCore on the phone. Only `index.js`
touches Pebble globals (`Pebble`, `XMLHttpRequest`, `localStorage`).

### Adding a new token provider

The provider model is open-ended. Each provider plugs in on both ends:

1. **Daemon side:** implement a `UsageProvider` (see
   `daemon/src/tokenwatch/providers/base.py`) and register it in
   `daemon/src/tokenwatch/registry.py`. Optionally publish via the
   `tokenwatch.providers` entry-point group.
2. **Watch side:** drop a `pebble/resources/images/icon_<provider>.png`
   (32×32, white-on-transparent), register the bitmap in `package.json`
   under `resources.media`, and add a `strcmp` branch to
   `icon_resource_for()` in `pebble/src/c/ui.c`.

The daemon's `provider_id` (e.g. `"claude-code"`) flows through to the
watch via `AppMessage` and selects the icon.

### Reading the docs

- [`CLAUDE.md`](CLAUDE.md) — distinguishes original Pebble (2013–2016)
  from Core Devices (2024–present); lists every pitfall this project has
  hit so future development doesn't re-hit them.
- [`docs/superpowers/specs/2026-05-14-tokenwatch-design.md`](docs/superpowers/specs/2026-05-14-tokenwatch-design.md) — design spec.
- [`docs/superpowers/specs/2026-05-14-claude-code-state-spike.md`](docs/superpowers/specs/2026-05-14-claude-code-state-spike.md) — pre-implementation spike on `~/.claude/` state.
- [`docs/superpowers/specs/2026-05-15-modern-pebble-review.md`](docs/superpowers/specs/2026-05-15-modern-pebble-review.md) — modern-practices compliance review.
- [`docs/superpowers/plans/2026-05-14-tokenwatch-daemon.md`](docs/superpowers/plans/2026-05-14-tokenwatch-daemon.md) and [`docs/superpowers/plans/2026-05-14-tokenwatch-pebble.md`](docs/superpowers/plans/2026-05-14-tokenwatch-pebble.md) — implementation plans.

## License

Unlicense (public domain). The Claude AI symbol is also in the public
domain (CC0, from Wikimedia Commons, sourced from anthropic.com).
