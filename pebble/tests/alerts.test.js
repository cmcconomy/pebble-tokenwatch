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
