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
