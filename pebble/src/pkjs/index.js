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
