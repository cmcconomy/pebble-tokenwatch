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
