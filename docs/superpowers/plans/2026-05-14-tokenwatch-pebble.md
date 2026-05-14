# tokenwatch Pebble App Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the PebbleKit JS phone companion and the C watch app that polls the tokenwatch daemon, renders current Claude Code usage on the wrist, and vibrates on threshold/reset/burn-rate-spike alerts.

**Architecture:** PebbleKit JS runs inside the Pebble phone app, polls `GET /usage` from the daemon every ~30 s, transforms the `UsageSnapshot` into a compact AppMessage dict, computes phone-side alert transitions (deduped via `localStorage`), and sends the dict to the watch. The watch C code is a dumb renderer with no business logic: it owns five `TextLayer`s, a color-coded gauge, an "idle" sentinel state, and a "disconnected" frame. No background mode in v1 — when the watch app is closed, PebbleKit JS stops; this is the explicit foreground-only design from §9 of the spec.

**Tech Stack:** Pebble SDK (community fork via Rebble), C99 (watch app), ES5-flavoured JavaScript (PebbleKit JS — its runtime is a stripped-down JSCore that does **not** support arrow functions, `const`, `let`, template literals, or `for...of`. Use `var`, function expressions, and traditional `for` loops). Node + Jest for JS unit tests (pkjs modules are designed dependency-injection style so they work in both runtimes). No build system on the JS side beyond Pebble's own packager — Jest runs directly against the source.

---

## Prerequisites (one-time, run by the user)

Before starting Task 1, the user installs the Pebble SDK. We don't script this — the install path drifts and is platform-specific.

- macOS: follow the Rebble-maintained instructions at `https://help.rebble.io/sdk/` (which currently boil down to: `brew install --cask pebble-tool` or the Homebrew-tap variant). Verify with `pebble --version`.
- The plan also requires `node` ≥ 18 for running Jest. macOS users typically already have it via Homebrew.

If `pebble build` fails for any reason during Task 11, stop and surface to the user — toolchain issues are out of scope for this plan.

---

## File Structure

```
pebble/
├─ package.json                # Pebble app manifest, AppMessage keys, npm dev deps (jest)
├─ jest.config.js              # Test config (Node env, testMatch tests/**.test.js)
├─ README.md                   # Install + flash instructions
├─ src/
│  ├─ c/
│  │  ├─ appmsg_keys.h         # numeric AppMessage key constants (mirrors package.json)
│  │  ├─ model.h               # UsageModel struct + setters
│  │  ├─ model.c
│  │  ├─ ui.h                  # render API
│  │  ├─ ui.c                  # TextLayers, color logic, idle / disconnected states
│  │  └─ tokenwatch.c          # main: window init, AppMessage inbox, lifecycle
│  └─ pkjs/
│     ├─ index.js              # entrypoint: wires settings, daemon, alerts, sender
│     ├─ daemon.js             # fetch wrapper (XMLHttpRequest), bearer auth, backoff
│     ├─ transform.js          # UsageSnapshot → AppMessage dict (pure)
│     ├─ alerts.js             # alert state machine + dedupe (pure)
│     └─ config.js             # config-webview HTML as a data URL (pure)
└─ tests/                      # Node-side Jest tests for pkjs modules
   ├─ transform.test.js
   ├─ alerts.test.js
   ├─ daemon.test.js
   └─ config.test.js
```

**Responsibility boundaries:**
- `transform.js`, `alerts.js`, `config.js`: pure JS functions, zero dependencies, fully Node-testable.
- `daemon.js`: thin HTTP wrapper, takes an injected XHR-like factory so Jest can mock.
- `index.js`: only place that touches `Pebble`, `navigator`, real `XMLHttpRequest`, or `localStorage`. Not unit-tested — wired to live globals.
- `model.h/c`: holds the most recent snapshot fields, no rendering.
- `ui.h/c`: knows nothing about messages; takes a `UsageModel*` and paints.
- `tokenwatch.c`: glue — owns the window, the inbox handler, and the lifecycle.

---

## AppMessage wire format

These keys are declared once in `package.json` under `pebble.messageKeys`. The values come from the snapshot transform. **Numeric stable IDs are auto-assigned by Pebble's packager** based on the array order, so once the order is set in package.json, do not reorder it without bumping the watch app version.

| JS key | C macro (`appmsg_keys.h`) | Type | Meaning |
|---|---|---|---|
| `PROVIDER_ID` | `MSG_KEY_PROVIDER_ID` | string | e.g. `"claude-code"` |
| `DISPLAY_NAME` | `MSG_KEY_DISPLAY_NAME` | string | e.g. `"Claude Code"` |
| `PCT` | `MSG_KEY_PCT` | uint8 | 0–100 used%, **255 = unknown** |
| `TOKENS_USED` | `MSG_KEY_TOKENS_USED` | uint32 | raw int |
| `TOKENS_LIMIT` | `MSG_KEY_TOKENS_LIMIT` | uint32 | 0 = unknown |
| `RESET_IN_SEC` | `MSG_KEY_RESET_IN_SEC` | int32 | seconds until `window_end`; **negative or 0 = idle** |
| `BURN_RATE` | `MSG_KEY_BURN_RATE` | uint32 | tokens/min (rounded) |
| `TREND` | `MSG_KEY_TREND` | int8 | −1, 0, or +1 |
| `ALERT_LEVEL` | `MSG_KEY_ALERT_LEVEL` | uint8 | 0=ok, 1=info, 2=warn, 3=critical, 4=disconnected |
| `LIMIT_SOURCE` | `MSG_KEY_LIMIT_SOURCE` | uint8 | 0=unknown, 1=local_state, 2=cli_probe, 3=inferred, 4=user |
| `BANNER` | `MSG_KEY_BANNER` | string | empty unless a transition alert fires |

---

## Task 1: Project skeleton

**Files:**
- Create: `pebble/package.json`
- Create: `pebble/jest.config.js`
- Create: `pebble/.gitignore`
- Create: `pebble/README.md`
- Create: `pebble/src/c/tokenwatch.c` (empty `int main` stub)
- Create: `pebble/src/pkjs/index.js` (empty stub)
- Create: `pebble/tests/.gitkeep`

- [ ] **Step 1: Make the project layout**

Run:
```bash
mkdir -p pebble/src/c pebble/src/pkjs pebble/tests
touch pebble/tests/.gitkeep
```

- [ ] **Step 2: Write `package.json`**

Create `pebble/package.json`:

```json
{
  "name": "tokenwatch",
  "version": "0.1.0",
  "private": true,
  "description": "Pebble watch app for live Claude Code usage.",
  "author": "Craig McConomy",
  "license": "Unlicense",
  "scripts": {
    "test": "jest"
  },
  "devDependencies": {
    "jest": "^29.7.0"
  },
  "keywords": ["pebble-app"],
  "pebble": {
    "displayName": "tokenwatch",
    "uuid": "8c7a8d3a-1f9b-4e22-92f0-aab90d3b0011",
    "sdkVersion": "3",
    "enableMultiJS": true,
    "targetPlatforms": ["aplite", "basalt", "chalk", "diorite", "emery"],
    "watchapp": { "watchface": false },
    "messageKeys": [
      "PROVIDER_ID",
      "DISPLAY_NAME",
      "PCT",
      "TOKENS_USED",
      "TOKENS_LIMIT",
      "RESET_IN_SEC",
      "BURN_RATE",
      "TREND",
      "ALERT_LEVEL",
      "LIMIT_SOURCE",
      "BANNER"
    ],
    "resources": { "media": [] },
    "capabilities": ["configurable"]
  }
}
```

- [ ] **Step 3: Write `jest.config.js`**

Create `pebble/jest.config.js`:

```javascript
module.exports = {
  testEnvironment: 'node',
  testMatch: ['<rootDir>/tests/**/*.test.js'],
  collectCoverageFrom: ['src/pkjs/**/*.js'],
};
```

- [ ] **Step 4: Stub the C entry**

Create `pebble/src/c/tokenwatch.c`:

```c
#include <pebble.h>

static Window *s_window;

static void init(void) {
  s_window = window_create();
  window_stack_push(s_window, true);
}

static void deinit(void) {
  window_destroy(s_window);
}

int main(void) {
  init();
  app_event_loop();
  deinit();
}
```

- [ ] **Step 5: Stub PebbleKit JS entry**

Create `pebble/src/pkjs/index.js`:

```javascript
// Wired in Task 9.
Pebble.addEventListener('ready', function () {
  console.log('tokenwatch pkjs ready');
});
```

- [ ] **Step 6: Add a `.gitignore`**

Create `pebble/.gitignore`:

```
node_modules/
build/
.DS_Store
```

- [ ] **Step 7: Install Jest**

Run:
```bash
cd pebble && npm install
```

Expected: creates `node_modules/`, prints "added N packages" with no errors.

- [ ] **Step 8: Verify Jest runs (no tests yet)**

Run:
```bash
cd pebble && npx jest --passWithNoTests
```

Expected: `No tests found, exiting with code 0` (because `--passWithNoTests`).

- [ ] **Step 9: Write README**

Create `pebble/README.md`:

````markdown
# tokenwatch Pebble app

Phone companion (PebbleKit JS) + C watch app for the [tokenwatch design](../docs/superpowers/specs/2026-05-14-tokenwatch-design.md).

## Dev

```bash
# Install Pebble SDK once via Rebble: https://help.rebble.io/sdk/
pebble build                       # compile both C and JS
pebble install --emulator basalt   # flash to emulator
pebble install --phone <IP>        # flash to physical watch via phone IP
npm test                           # run pkjs unit tests
```

The phone companion expects the [daemon](../daemon/README.md) to be reachable. Configure the daemon URL, bearer token, and polling interval via the Pebble phone app's app-settings screen (rendered from `src/pkjs/config.js`).
````

- [ ] **Step 10: Commit**

```bash
cd .
git add pebble/
git commit -m "feat(pebble): initial project skeleton + Jest harness"
```

---

## Task 2: Snapshot transform (pure JS)

**Files:**
- Create: `pebble/src/pkjs/transform.js`
- Create: `pebble/tests/transform.test.js`

The transform turns a daemon `UsageSnapshot` into the compact AppMessage dict. It is pure, takes the snapshot plus a `nowMs` argument so tests are deterministic, and handles the idle sentinel (`window_start === window_end`).

- [ ] **Step 1: Write failing tests**

Create `pebble/tests/transform.test.js`:

```javascript
var transform = require('../src/pkjs/transform');

function isoMs(s) {
  return new Date(s).getTime();
}

describe('snapshotToMessage', function () {
  test('active window with inferred limit', function () {
    var snap = {
      provider_id: 'claude-code',
      display_name: 'Claude Code',
      window_kind: 'rolling_session',
      window_start: '2026-05-14T12:00:00Z',
      window_end: '2026-05-14T17:00:00Z',
      tokens_used: 50000,
      tokens_limit: 100000,
      limit_source: 'inferred',
      cost_used_usd: null,
      cost_limit_usd: null,
      burn_rate_tokens_per_min: 480,
      captured_at: '2026-05-14T13:00:00Z',
    };
    var nowMs = isoMs('2026-05-14T13:00:00Z');
    var msg = transform.snapshotToMessage(snap, nowMs, null);
    expect(msg.PROVIDER_ID).toBe('claude-code');
    expect(msg.DISPLAY_NAME).toBe('Claude Code');
    expect(msg.PCT).toBe(50);
    expect(msg.TOKENS_USED).toBe(50000);
    expect(msg.TOKENS_LIMIT).toBe(100000);
    expect(msg.RESET_IN_SEC).toBe(4 * 3600);
    expect(msg.BURN_RATE).toBe(480);
    expect(msg.LIMIT_SOURCE).toBe(3); // inferred
    expect(msg.ALERT_LEVEL).toBe(0);  // overridden by caller; baseline ok
    expect(msg.BANNER).toBe('');
  });

  test('unknown limit produces PCT=255 and TOKENS_LIMIT=0', function () {
    var snap = {
      provider_id: 'claude-code',
      display_name: 'Claude Code',
      window_kind: 'rolling_session',
      window_start: '2026-05-14T12:00:00Z',
      window_end: '2026-05-14T17:00:00Z',
      tokens_used: 1234,
      tokens_limit: null,
      limit_source: 'unknown',
      burn_rate_tokens_per_min: 0,
      captured_at: '2026-05-14T12:30:00Z',
    };
    var msg = transform.snapshotToMessage(snap, isoMs('2026-05-14T12:30:00Z'), null);
    expect(msg.PCT).toBe(255);
    expect(msg.TOKENS_LIMIT).toBe(0);
    expect(msg.LIMIT_SOURCE).toBe(0);
  });

  test('idle window (window_start === window_end) marks RESET_IN_SEC=0 and PCT=0', function () {
    var snap = {
      provider_id: 'claude-code',
      display_name: 'Claude Code',
      window_kind: 'rolling_session',
      window_start: '2026-05-14T13:00:00Z',
      window_end: '2026-05-14T13:00:00Z',
      tokens_used: 0,
      tokens_limit: 100000,
      limit_source: 'inferred',
      burn_rate_tokens_per_min: 0,
      captured_at: '2026-05-14T13:00:00Z',
    };
    var msg = transform.snapshotToMessage(snap, isoMs('2026-05-14T13:00:00Z'), null);
    expect(msg.RESET_IN_SEC).toBe(0);
    expect(msg.PCT).toBe(0);
  });

  test('trend computed against previous snapshot burn rate', function () {
    var current = {
      provider_id: 'claude-code', display_name: 'Claude Code',
      window_kind: 'rolling_session',
      window_start: '2026-05-14T12:00:00Z',
      window_end: '2026-05-14T17:00:00Z',
      tokens_used: 0, tokens_limit: 100000, limit_source: 'inferred',
      burn_rate_tokens_per_min: 600, captured_at: '2026-05-14T13:00:00Z',
    };
    var prev = { burn_rate_tokens_per_min: 400 };
    var msg = transform.snapshotToMessage(current, isoMs('2026-05-14T13:00:00Z'), prev);
    expect(msg.TREND).toBe(1);

    var prev2 = { burn_rate_tokens_per_min: 800 };
    expect(transform.snapshotToMessage(current, isoMs('2026-05-14T13:00:00Z'), prev2).TREND).toBe(-1);

    var prev3 = { burn_rate_tokens_per_min: 595 };  // within 5% dead zone of 600
    expect(transform.snapshotToMessage(current, isoMs('2026-05-14T13:00:00Z'), prev3).TREND).toBe(0);
  });

  test('limit_source values map to codes', function () {
    expect(transform.limitSourceCode('local_state')).toBe(1);
    expect(transform.limitSourceCode('cli_probe')).toBe(2);
    expect(transform.limitSourceCode('inferred')).toBe(3);
    expect(transform.limitSourceCode('user')).toBe(4);
    expect(transform.limitSourceCode('unknown')).toBe(0);
    expect(transform.limitSourceCode('garbage')).toBe(0);
  });
});
```

- [ ] **Step 2: Run tests, confirm RED**

Run: `cd pebble && npx jest tests/transform.test.js`
Expected: `Cannot find module '../src/pkjs/transform'`

- [ ] **Step 3: Implement transform**

Create `pebble/src/pkjs/transform.js`:

```javascript
var TREND_DEAD_ZONE_PCT = 0.05;

var LIMIT_SOURCE_CODES = {
  unknown: 0,
  local_state: 1,
  cli_probe: 2,
  inferred: 3,
  user: 4,
};

function limitSourceCode(s) {
  if (s && Object.prototype.hasOwnProperty.call(LIMIT_SOURCE_CODES, s)) {
    return LIMIT_SOURCE_CODES[s];
  }
  return 0;
}

function snapshotToMessage(snap, nowMs, prevSnap) {
  var startMs = new Date(snap.window_start).getTime();
  var endMs = new Date(snap.window_end).getTime();
  var idle = startMs === endMs;
  var resetSec = idle ? 0 : Math.max(0, Math.floor((endMs - nowMs) / 1000));

  var pct;
  if (idle) {
    pct = 0;
  } else if (snap.tokens_limit == null || snap.tokens_limit <= 0) {
    pct = 255;
  } else {
    pct = Math.min(100, Math.max(0, Math.floor((snap.tokens_used / snap.tokens_limit) * 100)));
  }

  var trend = 0;
  if (prevSnap && typeof prevSnap.burn_rate_tokens_per_min === 'number') {
    var prev = prevSnap.burn_rate_tokens_per_min;
    var curr = snap.burn_rate_tokens_per_min || 0;
    var threshold = Math.max(1, prev * TREND_DEAD_ZONE_PCT);
    if (curr - prev > threshold) trend = 1;
    else if (prev - curr > threshold) trend = -1;
  }

  return {
    PROVIDER_ID: String(snap.provider_id),
    DISPLAY_NAME: String(snap.display_name),
    PCT: pct,
    TOKENS_USED: Math.max(0, Math.floor(snap.tokens_used || 0)),
    TOKENS_LIMIT: snap.tokens_limit == null ? 0 : Math.max(0, Math.floor(snap.tokens_limit)),
    RESET_IN_SEC: resetSec,
    BURN_RATE: Math.max(0, Math.floor(snap.burn_rate_tokens_per_min || 0)),
    TREND: trend,
    ALERT_LEVEL: 0,
    LIMIT_SOURCE: limitSourceCode(snap.limit_source),
    BANNER: '',
  };
}

module.exports = {
  snapshotToMessage: snapshotToMessage,
  limitSourceCode: limitSourceCode,
};
```

- [ ] **Step 4: Run tests, confirm GREEN**

Run: `cd pebble && npx jest tests/transform.test.js`
Expected: `5 passed`.

- [ ] **Step 5: Commit**

```bash
cd .
git add pebble/src/pkjs/transform.js pebble/tests/transform.test.js
git commit -m "feat(pebble): pkjs snapshot→message transform"
```

---

## Task 3: Alert state machine

**Files:**
- Create: `pebble/src/pkjs/alerts.js`
- Create: `pebble/tests/alerts.test.js`

The alerts module is a pure function that, given the current snapshot, the previous snapshot, the alert config (thresholds, toggles), and a "seen" set keyed by `(provider_id, alert_kind, window_start)`, returns:
- `level`: a uint8 0–3 for the watch
- `banner`: a string (empty if no transition)
- `seenKey`: the dedupe key to add to the seen set after firing (or null)

- [ ] **Step 1: Write failing tests**

Create `pebble/tests/alerts.test.js`:

```javascript
var alerts = require('../src/pkjs/alerts');

function snap(opts) {
  return {
    provider_id: opts.provider_id || 'claude-code',
    display_name: opts.display_name || 'Claude Code',
    window_start: opts.window_start || '2026-05-14T12:00:00Z',
    window_end: opts.window_end || '2026-05-14T17:00:00Z',
    tokens_used: opts.tokens_used,
    tokens_limit: opts.tokens_limit == null ? 100 : opts.tokens_limit,
    burn_rate_tokens_per_min: opts.burn_rate_tokens_per_min || 0,
  };
}

var defaultConfig = {
  thresholds_pct: [50, 80, 95],
  burn_rate_spike_multiplier: 2.0,
  alerts: { threshold: true, reset: true, burn_spike: true },
};

describe('evaluate', function () {
  test('no previous snapshot returns ok with no banner', function () {
    var s = snap({ tokens_used: 10 });
    var r = alerts.evaluate(s, null, defaultConfig, []);
    expect(r.level).toBe(0);
    expect(r.banner).toBe('');
    expect(r.seenKey).toBe(null);
  });

  test('crossing 50% upward fires info', function () {
    var prev = snap({ tokens_used: 40 });
    var curr = snap({ tokens_used: 55 });
    var r = alerts.evaluate(curr, prev, defaultConfig, []);
    expect(r.level).toBe(1);
    expect(r.banner).toMatch(/50%/);
    expect(r.seenKey).toBe('claude-code|threshold|50|2026-05-14T12:00:00Z');
  });

  test('crossing 80% upward fires warn', function () {
    var prev = snap({ tokens_used: 70 });
    var curr = snap({ tokens_used: 81 });
    var r = alerts.evaluate(curr, prev, defaultConfig, []);
    expect(r.level).toBe(2);
    expect(r.banner).toMatch(/80%/);
  });

  test('crossing 95% upward fires critical', function () {
    var prev = snap({ tokens_used: 90 });
    var curr = snap({ tokens_used: 96 });
    var r = alerts.evaluate(curr, prev, defaultConfig, []);
    expect(r.level).toBe(3);
    expect(r.banner).toMatch(/95%/);
  });

  test('already-seen threshold does not re-fire', function () {
    var prev = snap({ tokens_used: 40 });
    var curr = snap({ tokens_used: 55 });
    var seen = ['claude-code|threshold|50|2026-05-14T12:00:00Z'];
    var r = alerts.evaluate(curr, prev, defaultConfig, seen);
    expect(r.level).toBe(0);
    expect(r.banner).toBe('');
    expect(r.seenKey).toBe(null);
  });

  test('threshold disabled does not fire', function () {
    var cfg = JSON.parse(JSON.stringify(defaultConfig));
    cfg.alerts.threshold = false;
    var prev = snap({ tokens_used: 40 });
    var curr = snap({ tokens_used: 55 });
    var r = alerts.evaluate(curr, prev, cfg, []);
    expect(r.level).toBe(0);
  });

  test('window reset fires double-buzz info', function () {
    var prev = snap({ window_start: '2026-05-14T07:00:00Z', tokens_used: 60 });
    var curr = snap({ window_start: '2026-05-14T13:00:00Z', tokens_used: 5 });
    var r = alerts.evaluate(curr, prev, defaultConfig, []);
    expect(r.level).toBe(1);
    expect(r.banner).toMatch(/reset/i);
    expect(r.seenKey).toBe('claude-code|reset|new|2026-05-14T13:00:00Z');
  });

  test('burn rate spike fires when current > 2× previous-30min average', function () {
    var prev = snap({ tokens_used: 50, burn_rate_tokens_per_min: 200 });
    var curr = snap({ tokens_used: 50, burn_rate_tokens_per_min: 500 });
    var r = alerts.evaluate(curr, prev, defaultConfig, []);
    expect(r.level).toBe(2);
    expect(r.banner).toMatch(/spike/i);
  });

  test('burn rate spike disabled does not fire', function () {
    var cfg = JSON.parse(JSON.stringify(defaultConfig));
    cfg.alerts.burn_spike = false;
    var prev = snap({ tokens_used: 50, burn_rate_tokens_per_min: 200 });
    var curr = snap({ tokens_used: 50, burn_rate_tokens_per_min: 500 });
    var r = alerts.evaluate(curr, prev, cfg, []);
    expect(r.level).toBe(0);
  });

  test('disconnected snapshot reports level=4', function () {
    var r = alerts.disconnected();
    expect(r.level).toBe(4);
    expect(r.banner).toBe('');
    expect(r.seenKey).toBe(null);
  });
});
```

- [ ] **Step 2: Run tests, confirm RED**

Run: `cd pebble && npx jest tests/alerts.test.js`
Expected: `Cannot find module '../src/pkjs/alerts'`

- [ ] **Step 3: Implement alerts**

Create `pebble/src/pkjs/alerts.js`:

```javascript
function pct(snap) {
  if (!snap.tokens_limit || snap.tokens_limit <= 0) return 0;
  return Math.floor((snap.tokens_used / snap.tokens_limit) * 100);
}

function thresholdLevel(threshold) {
  if (threshold >= 95) return 3;
  if (threshold >= 80) return 2;
  return 1;
}

function checkThresholds(curr, prev, cfg, seen) {
  if (!cfg.alerts || !cfg.alerts.threshold) return null;
  var prevPct = pct(prev);
  var currPct = pct(curr);
  // Find the highest unseen threshold that was crossed upward.
  var crossed = null;
  for (var i = 0; i < cfg.thresholds_pct.length; i++) {
    var t = cfg.thresholds_pct[i];
    if (prevPct < t && currPct >= t) {
      var key = curr.provider_id + '|threshold|' + t + '|' + curr.window_start;
      if (seen.indexOf(key) === -1) {
        if (crossed === null || t > crossed.t) {
          crossed = { t: t, key: key };
        }
      }
    }
  }
  if (!crossed) return null;
  var hoursLeft = Math.max(0, Math.floor((new Date(curr.window_end).getTime() - new Date(curr.window_start).getTime()) / 3600000));
  return {
    level: thresholdLevel(crossed.t),
    banner: curr.display_name + ': ' + crossed.t + '% used, ~' + hoursLeft + 'h left.',
    seenKey: crossed.key,
  };
}

function checkReset(curr, prev, cfg, seen) {
  if (!cfg.alerts || !cfg.alerts.reset) return null;
  if (curr.window_start === prev.window_start) return null;
  // Don't fire on the very first ever snapshot, only when we've actually seen one window close.
  var key = curr.provider_id + '|reset|new|' + curr.window_start;
  if (seen.indexOf(key) !== -1) return null;
  return {
    level: 1,
    banner: 'Window reset. 0% used.',
    seenKey: key,
  };
}

function checkBurnSpike(curr, prev, cfg, seen) {
  if (!cfg.alerts || !cfg.alerts.burn_spike) return null;
  var prevRate = prev.burn_rate_tokens_per_min || 0;
  var currRate = curr.burn_rate_tokens_per_min || 0;
  if (prevRate <= 0) return null;
  if (currRate < prevRate * cfg.burn_rate_spike_multiplier) return null;
  var key = curr.provider_id + '|burn_spike|' + curr.window_start + '|' + Math.floor(currRate / 100);
  if (seen.indexOf(key) !== -1) return null;
  return {
    level: 2,
    banner: 'Burn rate just spiked.',
    seenKey: key,
  };
}

function evaluate(curr, prev, cfg, seen) {
  if (!prev) return { level: 0, banner: '', seenKey: null };
  // Highest-severity wins.
  var results = [
    checkBurnSpike(curr, prev, cfg, seen),
    checkThresholds(curr, prev, cfg, seen),
    checkReset(curr, prev, cfg, seen),
  ];
  var best = null;
  for (var i = 0; i < results.length; i++) {
    var r = results[i];
    if (r && (best === null || r.level > best.level)) best = r;
  }
  if (!best) return { level: 0, banner: '', seenKey: null };
  return best;
}

function disconnected() {
  return { level: 4, banner: '', seenKey: null };
}

module.exports = {
  evaluate: evaluate,
  disconnected: disconnected,
};
```

- [ ] **Step 4: Run tests, confirm GREEN**

Run: `cd pebble && npx jest tests/alerts.test.js`
Expected: `10 passed`.

- [ ] **Step 5: Commit**

```bash
cd .
git add pebble/src/pkjs/alerts.js pebble/tests/alerts.test.js
git commit -m "feat(pebble): alert state machine with threshold/reset/burn-spike dedupe"
```

---

## Task 4: Daemon client

**Files:**
- Create: `pebble/src/pkjs/daemon.js`
- Create: `pebble/tests/daemon.test.js`

`daemon.js` exports a `Client` constructor that wraps `XMLHttpRequest` (Pebble's pkjs has no `fetch`). It takes the base URL, bearer token, and an injectable XHR factory so Jest can mock. It exposes `getUsage(callback)` which calls back with `(err, snapshots)` and `putOverride(providerId, body, callback)`. It also implements exponential backoff state.

- [ ] **Step 1: Write failing tests**

Create `pebble/tests/daemon.test.js`:

```javascript
var DaemonClient = require('../src/pkjs/daemon').Client;

function makeFakeXhrFactory(responses) {
  // responses is an array of {status, body} consumed in order.
  var calls = [];
  function FakeXhr() {
    this.calls = calls;
    this._method = null;
    this._url = null;
    this._headers = {};
    this._body = null;
    this.status = 0;
    this.responseText = '';
    this.onload = null;
    this.onerror = null;
    this.ontimeout = null;
    this.timeout = 0;
  }
  FakeXhr.prototype.open = function (m, u) { this._method = m; this._url = u; };
  FakeXhr.prototype.setRequestHeader = function (k, v) { this._headers[k] = v; };
  FakeXhr.prototype.send = function (b) {
    this._body = b;
    calls.push({ method: this._method, url: this._url, headers: this._headers, body: b });
    var r = responses.shift();
    var self = this;
    if (r && r.networkError) {
      setTimeout(function () { if (self.onerror) self.onerror(); }, 0);
      return;
    }
    if (r && r.timeout) {
      setTimeout(function () { if (self.ontimeout) self.ontimeout(); }, 0);
      return;
    }
    setTimeout(function () {
      self.status = r.status;
      self.responseText = typeof r.body === 'string' ? r.body : JSON.stringify(r.body);
      if (self.onload) self.onload();
    }, 0);
  };
  FakeXhr.calls = calls;
  return FakeXhr;
}

describe('Client.getUsage', function () {
  test('200 returns parsed JSON', function (done) {
    var fake = makeFakeXhrFactory([{ status: 200, body: [{ provider_id: 'claude-code' }] }]);
    var c = new DaemonClient({ baseUrl: 'http://h:1', bearerToken: 't', xhrFactory: fake });
    c.getUsage(function (err, snaps) {
      expect(err).toBe(null);
      expect(Array.isArray(snaps)).toBe(true);
      expect(snaps[0].provider_id).toBe('claude-code');
      expect(fake.calls[0].headers.Authorization).toBe('Bearer t');
      expect(fake.calls[0].url).toBe('http://h:1/usage');
      done();
    });
  });

  test('non-200 status returns error', function (done) {
    var fake = makeFakeXhrFactory([{ status: 401, body: { detail: 'bad' } }]);
    var c = new DaemonClient({ baseUrl: 'http://h:1', bearerToken: 't', xhrFactory: fake });
    c.getUsage(function (err) {
      expect(err).not.toBe(null);
      expect(err.message).toMatch(/401/);
      done();
    });
  });

  test('network error returns error', function (done) {
    var fake = makeFakeXhrFactory([{ networkError: true }]);
    var c = new DaemonClient({ baseUrl: 'http://h:1', bearerToken: 't', xhrFactory: fake });
    c.getUsage(function (err) {
      expect(err).not.toBe(null);
      done();
    });
  });

  test('trailing slash in baseUrl is normalized', function (done) {
    var fake = makeFakeXhrFactory([{ status: 200, body: [] }]);
    var c = new DaemonClient({ baseUrl: 'http://h:1/', bearerToken: 't', xhrFactory: fake });
    c.getUsage(function () {
      expect(fake.calls[0].url).toBe('http://h:1/usage');
      done();
    });
  });
});

describe('Client.putOverride', function () {
  test('sends PUT with JSON body', function (done) {
    var fake = makeFakeXhrFactory([{ status: 200, body: { status: 'ok' } }]);
    var c = new DaemonClient({ baseUrl: 'http://h:1', bearerToken: 't', xhrFactory: fake });
    c.putOverride('claude-code', { tokens_limit: 500000 }, function (err) {
      expect(err).toBe(null);
      var call = fake.calls[0];
      expect(call.method).toBe('PUT');
      expect(call.url).toBe('http://h:1/config/providers/claude-code');
      expect(call.headers['Content-Type']).toBe('application/json');
      expect(JSON.parse(call.body)).toEqual({ tokens_limit: 500000 });
      done();
    });
  });
});

describe('Client.nextBackoffMs', function () {
  test('doubles on failure, caps at 120s, resets on success', function () {
    var c = new DaemonClient({ baseUrl: 'http://h:1', bearerToken: 't', xhrFactory: makeFakeXhrFactory([]) });
    expect(c.nextBackoffMs()).toBe(0);          // initial
    c.recordFailure();
    expect(c.nextBackoffMs()).toBe(2000);
    c.recordFailure();
    expect(c.nextBackoffMs()).toBe(4000);
    c.recordFailure();
    expect(c.nextBackoffMs()).toBe(8000);
    for (var i = 0; i < 10; i++) c.recordFailure();
    expect(c.nextBackoffMs()).toBe(120000);
    c.recordSuccess();
    expect(c.nextBackoffMs()).toBe(0);
  });
});
```

- [ ] **Step 2: Run, confirm RED**

Run: `cd pebble && npx jest tests/daemon.test.js`
Expected: `Cannot find module '../src/pkjs/daemon'`

- [ ] **Step 3: Implement daemon client**

Create `pebble/src/pkjs/daemon.js`:

```javascript
var BACKOFF_BASE_MS = 2000;
var BACKOFF_CAP_MS = 120000;
var REQUEST_TIMEOUT_MS = 10000;

function trimTrailingSlash(s) {
  if (!s) return s;
  return s.charAt(s.length - 1) === '/' ? s.substring(0, s.length - 1) : s;
}

function Client(opts) {
  this._base = trimTrailingSlash(opts.baseUrl);
  this._token = opts.bearerToken;
  this._XhrCtor = opts.xhrFactory;
  this._failures = 0;
}

Client.prototype._request = function (method, path, body, cb) {
  var xhr = new this._XhrCtor();
  xhr.open(method, this._base + path);
  xhr.setRequestHeader('Authorization', 'Bearer ' + this._token);
  if (body !== null && body !== undefined) {
    xhr.setRequestHeader('Content-Type', 'application/json');
  }
  xhr.timeout = REQUEST_TIMEOUT_MS;
  var done = false;
  function finish(err, data) {
    if (done) return;
    done = true;
    cb(err, data);
  }
  xhr.onload = function () {
    if (xhr.status >= 200 && xhr.status < 300) {
      try {
        finish(null, JSON.parse(xhr.responseText));
      } catch (e) {
        finish(new Error('parse error: ' + e.message), null);
      }
    } else {
      finish(new Error('HTTP ' + xhr.status), null);
    }
  };
  xhr.onerror = function () { finish(new Error('network error'), null); };
  xhr.ontimeout = function () { finish(new Error('timeout'), null); };
  xhr.send(body == null ? null : JSON.stringify(body));
};

Client.prototype.getUsage = function (cb) {
  this._request('GET', '/usage', null, cb);
};

Client.prototype.putOverride = function (providerId, body, cb) {
  this._request('PUT', '/config/providers/' + encodeURIComponent(providerId), body, cb);
};

Client.prototype.nextBackoffMs = function () {
  if (this._failures === 0) return 0;
  var ms = BACKOFF_BASE_MS * Math.pow(2, this._failures - 1);
  return Math.min(BACKOFF_CAP_MS, ms);
};

Client.prototype.recordFailure = function () { this._failures += 1; };
Client.prototype.recordSuccess = function () { this._failures = 0; };

module.exports = { Client: Client };
```

- [ ] **Step 4: Run, confirm GREEN**

Run: `cd pebble && npx jest tests/daemon.test.js`
Expected: `6 passed`.

- [ ] **Step 5: Commit**

```bash
cd .
git add pebble/src/pkjs/daemon.js pebble/tests/daemon.test.js
git commit -m "feat(pebble): daemon HTTP client with bearer auth + backoff"
```

---

## Task 5: Config webview

**Files:**
- Create: `pebble/src/pkjs/config.js`
- Create: `pebble/tests/config.test.js`

`config.js` returns a `data:text/html` URL containing a self-contained settings page. On submit the page invokes `document.location = "pebblejs://close#" + encodeURIComponent(JSON.stringify(settings))` per Pebble's standard config-page contract.

- [ ] **Step 1: Write failing tests**

Create `pebble/tests/config.test.js`:

```javascript
var config = require('../src/pkjs/config');

describe('buildConfigUrl', function () {
  test('returns a data URL with the current settings inlined', function () {
    var url = config.buildConfigUrl({
      daemon_url: 'http://192.168.1.20:8787',
      bearer_token: 'abc',
      poll_interval_sec: 30,
      thresholds_pct: [50, 80, 95],
      alerts: { threshold: true, reset: true, burn_spike: false },
    });
    expect(url.indexOf('data:text/html')).toBe(0);
    var html = decodeURIComponent(url.substring(url.indexOf(',') + 1));
    expect(html).toMatch(/<title>tokenwatch settings<\/title>/);
    expect(html).toMatch(/192\.168\.1\.20:8787/);
    expect(html).toMatch(/value="abc"/);
    expect(html).toMatch(/value="30"/);
    expect(html).toMatch(/value="50,80,95"/);
    expect(html).toMatch(/id="alert_burn_spike"[^>]*(?!checked)/);
    expect(html).toMatch(/id="alert_threshold"[^>]*checked/);
  });
});

describe('parseConfigResponse', function () {
  test('parses a JSON-in-URL response into a settings object', function () {
    var settings = config.parseConfigResponse(JSON.stringify({
      daemon_url: 'http://1.2.3.4:8787',
      bearer_token: 'tok',
      poll_interval_sec: '45',
      thresholds_pct: '60,75,90',
      alert_threshold: 'on',
      alert_reset: null,
      alert_burn_spike: 'on',
    }));
    expect(settings.daemon_url).toBe('http://1.2.3.4:8787');
    expect(settings.bearer_token).toBe('tok');
    expect(settings.poll_interval_sec).toBe(45);
    expect(settings.thresholds_pct).toEqual([60, 75, 90]);
    expect(settings.alerts.threshold).toBe(true);
    expect(settings.alerts.reset).toBe(false);
    expect(settings.alerts.burn_spike).toBe(true);
  });

  test('clamps poll interval into [15, 120]', function () {
    expect(config.parseConfigResponse(JSON.stringify({ poll_interval_sec: '5' })).poll_interval_sec).toBe(15);
    expect(config.parseConfigResponse(JSON.stringify({ poll_interval_sec: '999' })).poll_interval_sec).toBe(120);
  });

  test('rejects bad daemon_url with an Error', function () {
    expect(function () {
      config.parseConfigResponse(JSON.stringify({ daemon_url: 'not a url' }));
    }).toThrow(/url/i);
  });
});
```

- [ ] **Step 2: Run, confirm RED**

Run: `cd pebble && npx jest tests/config.test.js`
Expected: `Cannot find module '../src/pkjs/config'`

- [ ] **Step 3: Implement config**

Create `pebble/src/pkjs/config.js`:

```javascript
function htmlEscape(s) {
  return String(s == null ? '' : s)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

function buildHtml(s) {
  var thresholds = (s.thresholds_pct || [50, 80, 95]).join(',');
  var alerts = s.alerts || { threshold: true, reset: true, burn_spike: true };
  function checked(b) { return b ? 'checked' : ''; }
  return [
    '<!doctype html><html><head><meta charset="utf-8">',
    '<meta name="viewport" content="width=device-width, initial-scale=1">',
    '<title>tokenwatch settings</title>',
    '<style>body{font-family:-apple-system,Helvetica,sans-serif;padding:1em;max-width:480px;margin:auto}label{display:block;margin-top:1em}input[type=text],input[type=number]{width:100%;padding:.5em;box-sizing:border-box}button{margin-top:1.5em;padding:.7em 1.4em;font-size:1em}</style>',
    '</head><body>',
    '<h1>tokenwatch</h1>',
    '<form id="f">',
    '<label>Daemon URL<br><input type="text" name="daemon_url" value="' + htmlEscape(s.daemon_url) + '" placeholder="http://192.168.1.20:8787"></label>',
    '<label>Bearer token<br><input type="text" name="bearer_token" value="' + htmlEscape(s.bearer_token) + '"></label>',
    '<label>Poll interval (sec, 15–120)<br><input type="number" name="poll_interval_sec" value="' + htmlEscape(s.poll_interval_sec || 30) + '" min="15" max="120"></label>',
    '<label>Color thresholds (CSV, e.g. 50,80,95)<br><input type="text" name="thresholds_pct" value="' + htmlEscape(thresholds) + '"></label>',
    '<label><input type="checkbox" id="alert_threshold" name="alert_threshold" ' + checked(alerts.threshold) + '> Threshold alerts</label>',
    '<label><input type="checkbox" id="alert_reset" name="alert_reset" ' + checked(alerts.reset) + '> Window-reset alert</label>',
    '<label><input type="checkbox" id="alert_burn_spike" name="alert_burn_spike" ' + checked(alerts.burn_spike) + '> Burn-rate spike</label>',
    '<button type="submit">Save</button>',
    '</form>',
    '<script>document.getElementById("f").addEventListener("submit",function(e){e.preventDefault();var fd=new FormData(e.target);var o={};fd.forEach(function(v,k){o[k]=v;});document.location="pebblejs://close#"+encodeURIComponent(JSON.stringify(o));});</script>',
    '</body></html>',
  ].join('');
}

function buildConfigUrl(settings) {
  return 'data:text/html,' + encodeURIComponent(buildHtml(settings || {}));
}

function clamp(n, lo, hi) { return Math.max(lo, Math.min(hi, n)); }

function parseConfigResponse(jsonStr) {
  var raw = JSON.parse(jsonStr);
  var url = raw.daemon_url || '';
  if (url && !/^https?:\/\/[^\s/]+/.test(url)) {
    throw new Error('Invalid daemon URL: ' + url);
  }
  var poll = parseInt(raw.poll_interval_sec, 10);
  if (isNaN(poll)) poll = 30;
  poll = clamp(poll, 15, 120);
  var thresholds = (raw.thresholds_pct || '50,80,95').split(',').map(function (x) {
    return parseInt(x, 10);
  }).filter(function (n) { return !isNaN(n) && n >= 1 && n <= 100; });
  if (thresholds.length === 0) thresholds = [50, 80, 95];
  return {
    daemon_url: url,
    bearer_token: raw.bearer_token || '',
    poll_interval_sec: poll,
    thresholds_pct: thresholds,
    alerts: {
      threshold: raw.alert_threshold === 'on',
      reset: raw.alert_reset === 'on',
      burn_spike: raw.alert_burn_spike === 'on',
    },
  };
}

module.exports = {
  buildConfigUrl: buildConfigUrl,
  parseConfigResponse: parseConfigResponse,
};
```

- [ ] **Step 4: Run, confirm GREEN**

Run: `cd pebble && npx jest tests/config.test.js`
Expected: `4 passed`.

- [ ] **Step 5: Commit**

```bash
cd .
git add pebble/src/pkjs/config.js pebble/tests/config.test.js
git commit -m "feat(pebble): config webview (data: URL) and response parser"
```

---

## Task 6: pkjs entry — wire everything to Pebble globals

**Files:**
- Modify: `pebble/src/pkjs/index.js`

No unit tests (touches `Pebble`, `localStorage`, real `XMLHttpRequest`). Manually verified in Task 11.

- [ ] **Step 1: Replace the stub with the full wiring**

Replace `pebble/src/pkjs/index.js` with:

```javascript
var DaemonClient = require('./daemon').Client;
var transform = require('./transform');
var alerts = require('./alerts');
var configMod = require('./config');

var SETTINGS_KEY = 'tokenwatch.settings';
var SEEN_KEY = 'tokenwatch.seen';
var LAST_SNAP_KEY = 'tokenwatch.lastSnap';

function loadJson(key, fallback) {
  try {
    var raw = localStorage.getItem(key);
    if (raw == null) return fallback;
    return JSON.parse(raw);
  } catch (e) {
    return fallback;
  }
}

function saveJson(key, val) {
  try { localStorage.setItem(key, JSON.stringify(val)); } catch (e) { /* quota */ }
}

function defaultSettings() {
  return {
    daemon_url: '',
    bearer_token: '',
    poll_interval_sec: 30,
    thresholds_pct: [50, 80, 95],
    alerts: { threshold: true, reset: true, burn_spike: true },
  };
}

var state = {
  settings: null,
  client: null,
  timer: null,
  prevSnap: null,
};

function rebuildClient() {
  if (!state.settings || !state.settings.daemon_url || !state.settings.bearer_token) {
    state.client = null;
    return;
  }
  state.client = new DaemonClient({
    baseUrl: state.settings.daemon_url,
    bearerToken: state.settings.bearer_token,
    xhrFactory: XMLHttpRequest,
  });
}

function sendToWatch(msg) {
  Pebble.sendAppMessage(msg, function () {}, function (e) {
    console.log('pebble send error: ' + JSON.stringify(e));
  });
}

function poll() {
  if (!state.client) {
    sendToWatch(disconnectedFrame('Not configured'));
    return;
  }
  state.client.getUsage(function (err, snaps) {
    if (err) {
      state.client.recordFailure();
      console.log('poll error: ' + err.message);
      sendToWatch(disconnectedFrame(err.message));
      return;
    }
    state.client.recordSuccess();
    if (!Array.isArray(snaps) || snaps.length === 0) {
      sendToWatch(disconnectedFrame('No providers'));
      return;
    }
    // v1: pick the highest-usage provider.
    var active = snaps[0];
    for (var i = 1; i < snaps.length; i++) {
      if (computeUsedPct(snaps[i]) > computeUsedPct(active)) active = snaps[i];
    }
    var prev = state.prevSnap;
    var msg = transform.snapshotToMessage(active, Date.now(), prev);
    var seen = loadJson(SEEN_KEY, []);
    var alertResult = alerts.evaluate(active, prev, state.settings, seen);
    msg.ALERT_LEVEL = alertResult.level;
    msg.BANNER = alertResult.banner;
    if (alertResult.seenKey) {
      seen.push(alertResult.seenKey);
      // Cap retained dedupe keys; old ones are unreachable anyway when window_start changes.
      if (seen.length > 200) seen = seen.slice(seen.length - 200);
      saveJson(SEEN_KEY, seen);
    }
    state.prevSnap = active;
    saveJson(LAST_SNAP_KEY, active);
    sendToWatch(msg);
  });
}

function computeUsedPct(snap) {
  if (!snap.tokens_limit || snap.tokens_limit <= 0) return 0;
  return snap.tokens_used / snap.tokens_limit;
}

function disconnectedFrame(banner) {
  var d = alerts.disconnected();
  return {
    PROVIDER_ID: '',
    DISPLAY_NAME: '',
    PCT: 255,
    TOKENS_USED: 0,
    TOKENS_LIMIT: 0,
    RESET_IN_SEC: 0,
    BURN_RATE: 0,
    TREND: 0,
    ALERT_LEVEL: d.level,
    LIMIT_SOURCE: 0,
    BANNER: banner || '',
  };
}

function restartTimer() {
  if (state.timer) clearInterval(state.timer);
  var ms = (state.settings.poll_interval_sec || 30) * 1000;
  state.timer = setInterval(poll, ms);
  poll();  // fire immediately
}

Pebble.addEventListener('ready', function () {
  state.settings = loadJson(SETTINGS_KEY, defaultSettings());
  state.prevSnap = loadJson(LAST_SNAP_KEY, null);
  rebuildClient();
  restartTimer();
});

Pebble.addEventListener('showConfiguration', function () {
  Pebble.openURL(configMod.buildConfigUrl(state.settings || defaultSettings()));
});

Pebble.addEventListener('webviewclosed', function (e) {
  if (!e || !e.response) return;
  try {
    var updated = configMod.parseConfigResponse(decodeURIComponent(e.response));
    state.settings = updated;
    saveJson(SETTINGS_KEY, updated);
    // New window/settings → clear stale dedupe state.
    saveJson(SEEN_KEY, []);
    rebuildClient();
    restartTimer();
  } catch (err) {
    console.log('config save failed: ' + err.message);
  }
});
```

- [ ] **Step 2: Sanity check Jest still passes**

Run: `cd pebble && npx jest`
Expected: all previous tests still pass (index.js is excluded from collectCoverageFrom by default and has no own test).

- [ ] **Step 3: Commit**

```bash
cd .
git add pebble/src/pkjs/index.js
git commit -m "feat(pebble): pkjs entrypoint wires daemon, alerts, settings, watch"
```

---

## Task 7: Watch C — AppMessage keys + model

**Files:**
- Create: `pebble/src/c/appmsg_keys.h`
- Create: `pebble/src/c/model.h`
- Create: `pebble/src/c/model.c`

Pebble's packager auto-generates `<message_keys.auto.h>` from the `messageKeys` array in `package.json`. We forward those into our own symbolic header so the rest of the code is clean.

- [ ] **Step 1: Write the keys header**

Create `pebble/src/c/appmsg_keys.h`:

```c
#pragma once

#include <pebble.h>

// Pebble auto-generates MESSAGE_KEY_<NAME> from package.json's messageKeys array.
// Forward those macros under shorter names for use in the rest of the C code.

#define MSG_KEY_PROVIDER_ID   MESSAGE_KEY_PROVIDER_ID
#define MSG_KEY_DISPLAY_NAME  MESSAGE_KEY_DISPLAY_NAME
#define MSG_KEY_PCT           MESSAGE_KEY_PCT
#define MSG_KEY_TOKENS_USED   MESSAGE_KEY_TOKENS_USED
#define MSG_KEY_TOKENS_LIMIT  MESSAGE_KEY_TOKENS_LIMIT
#define MSG_KEY_RESET_IN_SEC  MESSAGE_KEY_RESET_IN_SEC
#define MSG_KEY_BURN_RATE     MESSAGE_KEY_BURN_RATE
#define MSG_KEY_TREND         MESSAGE_KEY_TREND
#define MSG_KEY_ALERT_LEVEL   MESSAGE_KEY_ALERT_LEVEL
#define MSG_KEY_LIMIT_SOURCE  MESSAGE_KEY_LIMIT_SOURCE
#define MSG_KEY_BANNER        MESSAGE_KEY_BANNER

#define ALERT_LEVEL_OK            0
#define ALERT_LEVEL_INFO          1
#define ALERT_LEVEL_WARN          2
#define ALERT_LEVEL_CRITICAL      3
#define ALERT_LEVEL_DISCONNECTED  4

#define LIMIT_SOURCE_UNKNOWN      0
#define LIMIT_SOURCE_LOCAL_STATE  1
#define LIMIT_SOURCE_CLI_PROBE    2
#define LIMIT_SOURCE_INFERRED     3
#define LIMIT_SOURCE_USER         4
```

- [ ] **Step 2: Write the model header**

Create `pebble/src/c/model.h`:

```c
#pragma once

#include <pebble.h>

#define TW_STRING_MAX 32
#define TW_BANNER_MAX 64

typedef struct {
  char  provider_id[TW_STRING_MAX];
  char  display_name[TW_STRING_MAX];
  uint8_t pct;             // 0..100, 255 = unknown
  uint32_t tokens_used;
  uint32_t tokens_limit;   // 0 = unknown
  int32_t  reset_in_sec;
  uint32_t burn_rate;
  int8_t   trend;          // -1, 0, +1
  uint8_t  alert_level;    // 0..4
  uint8_t  limit_source;   // 0..4
  char     banner[TW_BANNER_MAX];
  bool     has_data;       // false until first frame received
} UsageModel;

void model_init(UsageModel *m);
void model_apply_dict(UsageModel *m, DictionaryIterator *iter);
```

- [ ] **Step 3: Write the model impl**

Create `pebble/src/c/model.c`:

```c
#include "model.h"
#include "appmsg_keys.h"
#include <string.h>

static void copy_string(char *dst, size_t cap, const char *src) {
  if (!src) { dst[0] = '\0'; return; }
  size_t n = strlen(src);
  if (n >= cap) n = cap - 1;
  memcpy(dst, src, n);
  dst[n] = '\0';
}

void model_init(UsageModel *m) {
  memset(m, 0, sizeof(*m));
  m->pct = 255;
  m->alert_level = ALERT_LEVEL_DISCONNECTED;
  m->trend = 0;
  m->has_data = false;
}

void model_apply_dict(UsageModel *m, DictionaryIterator *iter) {
  Tuple *t;
  if ((t = dict_find(iter, MSG_KEY_PROVIDER_ID)))   copy_string(m->provider_id, TW_STRING_MAX, t->value->cstring);
  if ((t = dict_find(iter, MSG_KEY_DISPLAY_NAME)))  copy_string(m->display_name, TW_STRING_MAX, t->value->cstring);
  if ((t = dict_find(iter, MSG_KEY_PCT)))           m->pct = t->value->uint8;
  if ((t = dict_find(iter, MSG_KEY_TOKENS_USED)))   m->tokens_used = t->value->uint32;
  if ((t = dict_find(iter, MSG_KEY_TOKENS_LIMIT)))  m->tokens_limit = t->value->uint32;
  if ((t = dict_find(iter, MSG_KEY_RESET_IN_SEC)))  m->reset_in_sec = t->value->int32;
  if ((t = dict_find(iter, MSG_KEY_BURN_RATE)))     m->burn_rate = t->value->uint32;
  if ((t = dict_find(iter, MSG_KEY_TREND)))         m->trend = t->value->int8;
  if ((t = dict_find(iter, MSG_KEY_ALERT_LEVEL)))   m->alert_level = t->value->uint8;
  if ((t = dict_find(iter, MSG_KEY_LIMIT_SOURCE)))  m->limit_source = t->value->uint8;
  if ((t = dict_find(iter, MSG_KEY_BANNER)))        copy_string(m->banner, TW_BANNER_MAX, t->value->cstring);
  m->has_data = (m->alert_level != ALERT_LEVEL_DISCONNECTED);
}
```

- [ ] **Step 4: Commit (no test — verified at build/install time)**

```bash
cd .
git add pebble/src/c/appmsg_keys.h pebble/src/c/model.h pebble/src/c/model.c
git commit -m "feat(pebble-c): AppMessage keys + UsageModel struct"
```

---

## Task 8: Watch C — UI

**Files:**
- Create: `pebble/src/c/ui.h`
- Create: `pebble/src/c/ui.c`

Renders five `TextLayer`s plus a status icon. Color thresholds (50/80/95) are hard-coded — that's intentional; the phone could later send these as additional AppMessage keys if needed.

- [ ] **Step 1: Write `ui.h`**

Create `pebble/src/c/ui.h`:

```c
#pragma once

#include <pebble.h>
#include "model.h"

typedef struct UiHandle UiHandle;

UiHandle *ui_create(Window *window);
void      ui_destroy(UiHandle *h);
void      ui_render(UiHandle *h, const UsageModel *m);
```

- [ ] **Step 2: Write `ui.c`**

Create `pebble/src/c/ui.c`:

```c
#include "ui.h"
#include "appmsg_keys.h"
#include <stdio.h>

struct UiHandle {
  TextLayer *l_name;
  TextLayer *l_pct;
  TextLayer *l_used;
  TextLayer *l_reset;
  TextLayer *l_burn;
  TextLayer *l_banner;
};

static void format_tokens(char *out, size_t cap, uint32_t v) {
  if (v >= 1000000) {
    snprintf(out, cap, "%lu.%01luM", (unsigned long)(v / 1000000),
             (unsigned long)((v / 100000) % 10));
  } else if (v >= 1000) {
    snprintf(out, cap, "%luk", (unsigned long)(v / 1000));
  } else {
    snprintf(out, cap, "%lu", (unsigned long)v);
  }
}

static GColor pct_color(uint8_t pct) {
#ifdef PBL_COLOR
  if (pct == 255) return GColorWhite;
  if (pct >= 95) return GColorRed;
  if (pct >= 80) return GColorOrange;
  if (pct >= 50) return GColorYellow;
  return GColorGreen;
#else
  return GColorWhite;
#endif
}

UiHandle *ui_create(Window *window) {
  UiHandle *h = malloc(sizeof(*h));
  Layer *root = window_get_root_layer(window);
  GRect b = layer_get_bounds(root);

  h->l_name = text_layer_create(GRect(0, 4, b.size.w, 18));
  text_layer_set_font(h->l_name, fonts_get_system_font(FONT_KEY_GOTHIC_14));
  text_layer_set_text_alignment(h->l_name, GTextAlignmentCenter);
  text_layer_set_background_color(h->l_name, GColorClear);
  layer_add_child(root, text_layer_get_layer(h->l_name));

  h->l_pct = text_layer_create(GRect(0, 28, b.size.w, 56));
  text_layer_set_font(h->l_pct, fonts_get_system_font(FONT_KEY_BITHAM_42_BOLD));
  text_layer_set_text_alignment(h->l_pct, GTextAlignmentCenter);
  text_layer_set_background_color(h->l_pct, GColorClear);
  layer_add_child(root, text_layer_get_layer(h->l_pct));

  h->l_used = text_layer_create(GRect(0, 84, b.size.w, 18));
  text_layer_set_font(h->l_used, fonts_get_system_font(FONT_KEY_GOTHIC_14));
  text_layer_set_text_alignment(h->l_used, GTextAlignmentCenter);
  text_layer_set_background_color(h->l_used, GColorClear);
  layer_add_child(root, text_layer_get_layer(h->l_used));

  h->l_reset = text_layer_create(GRect(0, 104, b.size.w, 18));
  text_layer_set_font(h->l_reset, fonts_get_system_font(FONT_KEY_GOTHIC_14));
  text_layer_set_text_alignment(h->l_reset, GTextAlignmentCenter);
  text_layer_set_background_color(h->l_reset, GColorClear);
  layer_add_child(root, text_layer_get_layer(h->l_reset));

  h->l_burn = text_layer_create(GRect(0, 124, b.size.w, 18));
  text_layer_set_font(h->l_burn, fonts_get_system_font(FONT_KEY_GOTHIC_14));
  text_layer_set_text_alignment(h->l_burn, GTextAlignmentCenter);
  text_layer_set_background_color(h->l_burn, GColorClear);
  layer_add_child(root, text_layer_get_layer(h->l_burn));

  h->l_banner = text_layer_create(GRect(0, 148, b.size.w, 18));
  text_layer_set_font(h->l_banner, fonts_get_system_font(FONT_KEY_GOTHIC_14));
  text_layer_set_text_alignment(h->l_banner, GTextAlignmentCenter);
  text_layer_set_background_color(h->l_banner, GColorClear);
  layer_add_child(root, text_layer_get_layer(h->l_banner));

  return h;
}

void ui_destroy(UiHandle *h) {
  text_layer_destroy(h->l_name);
  text_layer_destroy(h->l_pct);
  text_layer_destroy(h->l_used);
  text_layer_destroy(h->l_reset);
  text_layer_destroy(h->l_burn);
  text_layer_destroy(h->l_banner);
  free(h);
}

static char buf_pct[8];
static char buf_used[24];
static char buf_reset[16];
static char buf_burn[24];

void ui_render(UiHandle *h, const UsageModel *m) {
  text_layer_set_text(h->l_name, m->display_name[0] ? m->display_name : "tokenwatch");

  if (m->alert_level == ALERT_LEVEL_DISCONNECTED) {
    text_layer_set_text(h->l_pct, "—");
    text_layer_set_text(h->l_used, "no signal");
    text_layer_set_text(h->l_reset, "");
    text_layer_set_text(h->l_burn, "");
  } else if (m->reset_in_sec == 0 && m->tokens_used == 0) {
    // Idle sentinel (window_start == window_end).
    text_layer_set_text(h->l_pct, "—");
    text_layer_set_text(h->l_used, "idle");
    text_layer_set_text(h->l_reset, "ready");
    text_layer_set_text(h->l_burn, "");
  } else {
    if (m->pct == 255) {
      snprintf(buf_pct, sizeof(buf_pct), "—");
    } else {
      snprintf(buf_pct, sizeof(buf_pct), "%u%%", (unsigned)m->pct);
    }
    text_layer_set_text(h->l_pct, buf_pct);

    char used_s[8], limit_s[8];
    format_tokens(used_s, sizeof(used_s), m->tokens_used);
    if (m->tokens_limit == 0) {
      snprintf(buf_used, sizeof(buf_used), "%s / ?", used_s);
    } else {
      format_tokens(limit_s, sizeof(limit_s), m->tokens_limit);
      const char *prefix = (m->limit_source == LIMIT_SOURCE_INFERRED) ? "~" : "";
      snprintf(buf_used, sizeof(buf_used), "%s / %s%s", used_s, prefix, limit_s);
    }
    text_layer_set_text(h->l_used, buf_used);

    int32_t s = m->reset_in_sec < 0 ? 0 : m->reset_in_sec;
    snprintf(buf_reset, sizeof(buf_reset), "resets %ld:%02ld", (long)(s / 3600), (long)((s / 60) % 60));
    text_layer_set_text(h->l_reset, buf_reset);

    const char *arrow = (m->trend > 0) ? "^" : (m->trend < 0) ? "v" : "-";
    snprintf(buf_burn, sizeof(buf_burn), "%lu t/min %s", (unsigned long)m->burn_rate, arrow);
    text_layer_set_text(h->l_burn, buf_burn);
  }

#ifdef PBL_COLOR
  text_layer_set_text_color(h->l_pct, pct_color(m->pct));
#else
  (void)pct_color(0);
#endif

  text_layer_set_text(h->l_banner, m->banner);
}
```

- [ ] **Step 3: Commit**

```bash
cd .
git add pebble/src/c/ui.h pebble/src/c/ui.c
git commit -m "feat(pebble-c): five-line layout with color thresholds + idle/disconnected states"
```

---

## Task 9: Watch C — main wiring

**Files:**
- Modify: `pebble/src/c/tokenwatch.c`

- [ ] **Step 1: Replace the stub with the full app**

Replace `pebble/src/c/tokenwatch.c` with:

```c
#include <pebble.h>
#include "appmsg_keys.h"
#include "model.h"
#include "ui.h"

static Window     *s_window;
static UiHandle   *s_ui;
static UsageModel  s_model;
static uint8_t     s_last_alert = ALERT_LEVEL_OK;

static void vibe_for_level(uint8_t level) {
  if (level <= ALERT_LEVEL_OK || level == ALERT_LEVEL_DISCONNECTED) return;
  if (level == ALERT_LEVEL_INFO) {
    static const uint32_t segments[] = { 80 };
    VibePattern p = { .durations = segments, .num_segments = 1 };
    vibes_enqueue_custom_pattern(p);
  } else if (level == ALERT_LEVEL_WARN) {
    static const uint32_t segments[] = { 80, 80, 80 };
    VibePattern p = { .durations = segments, .num_segments = 3 };
    vibes_enqueue_custom_pattern(p);
  } else { // CRITICAL
    static const uint32_t segments[] = { 150, 80, 150, 80, 150 };
    VibePattern p = { .durations = segments, .num_segments = 5 };
    vibes_enqueue_custom_pattern(p);
  }
}

static void inbox_received(DictionaryIterator *iter, void *ctx) {
  model_apply_dict(&s_model, iter);
  ui_render(s_ui, &s_model);
  // Vibrate only on alert-level *transition* upward.
  if (s_model.alert_level > s_last_alert &&
      s_model.alert_level != ALERT_LEVEL_DISCONNECTED &&
      s_model.alert_level != ALERT_LEVEL_OK) {
    vibe_for_level(s_model.alert_level);
  }
  s_last_alert = s_model.alert_level;
}

static void inbox_dropped(AppMessageResult reason, void *ctx) {
  APP_LOG(APP_LOG_LEVEL_WARNING, "inbox dropped: %d", reason);
}

static void window_load(Window *w) {
  window_set_background_color(w, GColorBlack);
  s_ui = ui_create(w);
  model_init(&s_model);
  ui_render(s_ui, &s_model);
}

static void window_unload(Window *w) {
  ui_destroy(s_ui);
}

static void init(void) {
  s_window = window_create();
  window_set_window_handlers(s_window, (WindowHandlers){
    .load = window_load,
    .unload = window_unload,
  });
  app_message_register_inbox_received(inbox_received);
  app_message_register_inbox_dropped(inbox_dropped);
  app_message_open(1024, 256);
  window_stack_push(s_window, true);
}

static void deinit(void) {
  window_destroy(s_window);
}

int main(void) {
  init();
  app_event_loop();
  deinit();
}
```

- [ ] **Step 2: Commit**

```bash
cd .
git add pebble/src/c/tokenwatch.c
git commit -m "feat(pebble-c): main app — inbox, vibrate on alert transitions, lifecycle"
```

---

## Task 10: Build verification

**Files:** none (build only).

- [ ] **Step 1: Build all targets**

Run:
```bash
cd pebble && pebble build 2>&1 | tee /tmp/pebble-build.log
```

Expected: ends in `'build' finished successfully (Xs)`. The build emits `build/<platform>/tokenwatch.pbw` for each target.

If the build fails, common causes:
- `pebble` CLI not installed (see Prerequisites).
- `MESSAGE_KEY_*` macros undefined → confirm `package.json`'s `messageKeys` array matches `appmsg_keys.h`.
- Multi-JS pkjs requires `"enableMultiJS": true` in `package.json` for `require('./daemon')` to work — already set in Task 1.

Surface the failure to the user before continuing.

- [ ] **Step 2: Run the full Jest suite once more**

Run:
```bash
cd pebble && npx jest
```

Expected: `Tests: N passed` where N is the total across transform/alerts/daemon/config (≈25).

- [ ] **Step 3: Commit any incidental build-file fixes (if any)**

```bash
cd .
git status
# If nothing to add, skip the commit. Otherwise:
git add pebble/
git commit -m "chore(pebble): build fixes"
```

---

## Task 11: Emulator smoke test

**Files:** none.

- [ ] **Step 1: Start the daemon**

In one terminal:

```bash
cd daemon && \
  TOKENWATCH_BEARER_TOKEN=devtoken \
  TOKENWATCH_SERVER__BIND=0.0.0.0 \
  TOKENWATCH_SERVER__PORT=8788 \
  uv run python -m tokenwatch
```

Confirm `curl -s http://127.0.0.1:8788/health` returns `{"status":"ok"}`.

- [ ] **Step 2: Launch the basalt emulator with the app installed**

In another terminal:

```bash
cd pebble && pebble install --emulator basalt
```

Expected: emulator window appears, app launches, watch face shows `tokenwatch / — / no signal` initially (not configured yet).

- [ ] **Step 3: Configure via emulator**

The emulator opens a "Configure" link in the local UI. Click it (or run `pebble emu-app-config --emulator basalt`) and fill:
- Daemon URL: `http://127.0.0.1:8788` (the emulator runs in the same machine network namespace; this works without LAN setup)
- Bearer token: `devtoken`
- Poll interval: 30
- Thresholds: 50,80,95
- All alerts: checked

Save. Within 30 s the watch face must transition from `no signal` to showing the live `Claude Code` provider snapshot — `%`, `used / limit`, `resets H:MM`, and a burn rate line.

- [ ] **Step 4: Provoke an alert (manual)**

Use the daemon's PUT override to drop the limit far below current usage, which forces a threshold crossing on the next poll:

```bash
curl -s -X PUT -H "Authorization: Bearer devtoken" -H "Content-Type: application/json" \
  -d '{"tokens_limit": 1}' \
  http://127.0.0.1:8788/config/providers/claude-code
```

Within 30 s the watch shows 100% (red) and the banner `Claude Code: 95% used, ~Xh left.` The emulator's vibration indicator (small "Z" icon in the emulator chrome) blinks for the critical pattern.

Reset the override:

```bash
curl -s -X PUT -H "Authorization: Bearer devtoken" -H "Content-Type: application/json" \
  -d '{"tokens_limit": null}' \
  http://127.0.0.1:8788/config/providers/claude-code
```

- [ ] **Step 5: Document smoke result**

Append a `## Smoke test (basalt emulator, YYYY-MM-DD)` section to `pebble/README.md` recording: emulator boot OK, configuration saves, live snapshot rendered, threshold alert observed, override clears.

- [ ] **Step 6: Commit**

```bash
cd .
git add pebble/README.md
git commit -m "docs(pebble): record emulator smoke test result"
```

---

## Spec coverage map

| Spec section | Task |
|---|---|
| §3 architecture: BT/AppMessage compact dict | T1 (keys), T2 (transform), T6 (sender), T7 (model) |
| §7 PebbleKit JS poll, settings, dedupe | T4, T6 |
| §7 Config webview | T5 |
| §7 Disconnected frame + backoff | T4, T6 |
| §8 Watch app layout, color, idle, disconnected | T7, T8 |
| §8 Provider switching wiring | not in v1 (single provider; AppMessage carries `PROVIDER_ID` so multi-provider can be added without protocol change) |
| §9 Alerts: threshold, reset, burn-spike + dedupe | T3 |
| §9 Foreground-only acknowledged | T6 (timer stops when pkjs exits) |
| §10 Future work | out of scope |
| §12 Testing strategy (JS unit tests, manual C) | T2, T3, T4, T5 (Jest); T11 (manual) |

**Open follow-ups (acceptable for v1, noted for v1.x):**

- Provider cycling via up/down buttons (single provider in v1).
- Color thresholds are hard-coded in `ui.c`; users currently set them in config but only the alert path uses them.
- AppMessage outbox responses aren't checked — pkjs silently logs send errors.
