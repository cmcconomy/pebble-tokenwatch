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
