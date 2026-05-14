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
