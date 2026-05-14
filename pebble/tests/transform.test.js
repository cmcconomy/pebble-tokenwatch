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
