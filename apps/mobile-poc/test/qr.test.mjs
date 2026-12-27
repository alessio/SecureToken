// SPDX-License-Identifier: CC0-1.0
// node --test test/qr.test.mjs # 10 tests
// QR scanning, paste and drawing for the PoC app (P3.B2, #126), with a fake camera, detector and renderer.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import {
  encodeRequest, decodeRequest, encodeResponse, decodeResponse, REQUEST_PREFIX, RESPONSE_PREFIX, MAX_TEXT,
} from 'two-factor-authenticator-core/transport.mjs';
import { scanSupport, scanQr, readPasted, showQr } from '../qr.mjs';

const vectors = JSON.parse(fs.readFileSync(
  new URL('../../../packages/authenticator-core/vectors/vectors.json', import.meta.url), 'utf8'));

const REQUEST = `${REQUEST_PREFIX}abc`;
const LIMIT = { timeout: 5000 };
// A test's timeout does not end a scan. This does, so a broken scan fails and does not hang the run.
const deadline = () => AbortSignal.timeout(4000);

/** A camera whose stream has two tracks; `requests` records every getUserMedia call. */
function fakeCamera({ open } = {}) {
  const tracks = [0, 1].map(() => ({ stopped: false, stop() { this.stopped = true; } }));
  const stream = { getTracks: () => tracks };
  const requests = [];
  return {
    requests,
    stream,
    opened: () => requests.length,
    allStopped: () => tracks.every((t) => t.stopped),
    noneStopped: () => tracks.every((t) => !t.stopped),
    mediaDevices: {
      getUserMedia(constraints) {
        requests.push(constraints);
        return open ? open(stream) : Promise.resolve(stream);
      },
    },
  };
}

const fakeVideo = ({ play = async () => {} } = {}) => ({ srcObject: null, play });

/** A detector that answers each frame with the next step; the last step repeats. */
function fakeDetector(steps, log = {}) {
  log.frames = 0;
  return class {
    constructor(options) { log.options = options; }
    static async getSupportedFormats() { return ['qr_code']; }
    async detect(source) {
      log.source = source;
      const step = steps[Math.min(log.frames, steps.length - 1)];
      log.frames += 1;
      return (typeof step === 'function' ? step() : step).map((rawValue) => ({ rawValue }));
    }
  };
}

function scan(camera, steps, extra = {}) {
  return scanQr({
    video: fakeVideo(), prefix: REQUEST_PREFIX, mediaDevices: camera.mediaDevices,
    Detector: fakeDetector(steps), intervalMs: 1, signal: deadline(), ...extra,
  });
}

/** A plain Error (not a TypeError or a DOMException) whose message matches. */
const plain = (pattern) => (e) => e.constructor === Error && pattern.test(e.message);
const isAbort = (e) => e.name === 'AbortError';
const tick = () => new Promise((resolve) => setImmediate(resolve));

test('readPasted trims spaces and line breaks', () => {
  assert.equal(readPasted(`  \r\n\t${REQUEST}\n \r\n`, REQUEST_PREFIX), REQUEST);
  assert.equal(readPasted(REQUEST, REQUEST_PREFIX), REQUEST);
});

test('readPasted refuses a wrong prefix, a response, an empty string, a non-string and too long a text', () => {
  const request = plain(/expected a 2FA request/);
  assert.throws(() => readPasted('https://example.com', REQUEST_PREFIX), request);
  assert.throws(() => readPasted(`${RESPONSE_PREFIX}abc`, REQUEST_PREFIX), request);
  assert.throws(() => readPasted(REQUEST, RESPONSE_PREFIX), plain(/expected a 2FA signature response/));
  assert.throws(() => readPasted('', REQUEST_PREFIX), request);
  for (const value of [undefined, null, 7, {}, [REQUEST], new String(REQUEST)]) {
    assert.throws(() => readPasted(value, REQUEST_PREFIX), request);
  }
  const longest = REQUEST_PREFIX + 'a'.repeat(MAX_TEXT - REQUEST_PREFIX.length);
  assert.equal(longest.length, 4096);
  assert.equal(readPasted(`\n${longest}\n`, REQUEST_PREFIX), longest);
  assert.throws(() => readPasted(`${longest}a`, REQUEST_PREFIX), plain(/4096/));
});

test('scanSupport returns ok, insecure, no-camera or no-detector', LIMIT, async (t) => {
  const { mediaDevices } = fakeCamera();
  const Detector = fakeDetector([[]]);
  const all = { isSecureContext: true, mediaDevices, Detector };
  assert.equal(await scanSupport(all), 'ok');
  assert.equal(await scanSupport({ ...all, isSecureContext: false }), 'insecure');
  assert.equal(await scanSupport({ ...all, mediaDevices: {} }), 'no-camera');
  const noFormat = class { static async getSupportedFormats() { return ['ean_13']; } };
  const broken = class { static async getSupportedFormats() { throw new Error('boom'); } };
  for (const bad of [noFormat, broken, class {}]) {
    assert.equal(await scanSupport({ ...all, Detector: bad }), 'no-detector');
  }

  // The defaults are the browser's globals, read at the call and never when the module loads.
  const names = ['isSecureContext', 'navigator', 'BarcodeDetector'];
  const saved = names.map((name) => [name, Object.getOwnPropertyDescriptor(globalThis, name)]);
  t.after(() => {
    for (const [name, descriptor] of saved) {
      if (descriptor) Object.defineProperty(globalThis, name, descriptor);
      else delete globalThis[name];
    }
  });
  const define = (name, descriptor) => Object.defineProperty(globalThis, name, { configurable: true, ...descriptor });
  for (const name of names) define(name, { get() { throw new Error(`${name} read at load`); } });
  await import('../qr.mjs?load');
  define('isSecureContext', { value: true });
  define('navigator', { value: {} });
  define('BarcodeDetector', { value: undefined });
  assert.equal(await scanSupport(), 'no-camera');
  define('navigator', { value: { mediaDevices } });
  assert.equal(await scanSupport(), 'no-detector');
  define('BarcodeDetector', { value: Detector });
  assert.equal(await scanSupport(), 'ok');
  define('isSecureContext', { value: false });
  assert.equal(await scanSupport(), 'insecure');
});

test('scanQr skips an unrelated code, then returns the request and stops the tracks', LIMIT, async (t) => {
  const camera = fakeCamera();
  const video = fakeVideo();
  const log = {};
  const Detector = fakeDetector([['https://example.com', `${RESPONSE_PREFIX}abc`], [], [`  ${REQUEST}\n`]], log);
  const delays = [];
  const real = globalThis.setTimeout;
  t.mock.method(globalThis, 'setTimeout', (fn, ms) => { delays.push(ms); return real(fn, 0); });
  const text = await scanQr({
    video, prefix: REQUEST_PREFIX, mediaDevices: camera.mediaDevices, Detector, signal: deadline(),
  });
  assert.equal(text, REQUEST);
  assert.deepEqual(delays, [200, 200]);
  assert.deepEqual(camera.requests, [{ video: { facingMode: 'environment' }, audio: false }]);
  assert.deepEqual(log.options, { formats: ['qr_code'] });
  assert.equal(log.source, video);
  assert.equal(log.frames, 3);
  assert.equal(camera.allStopped(), true);
  assert.equal(video.srcObject, null);
});

test('an abort, before the start or during scanning, rejects and stops the tracks', LIMIT, async () => {
  // Before the start: the camera is never opened.
  const unopened = fakeCamera();
  await assert.rejects(scan(unopened, [[REQUEST]], { signal: AbortSignal.abort() }), isAbort);
  assert.equal(unopened.opened(), 0);

  // While the permission prompt is open: the stream that arrives late is stopped.
  let grant;
  const waiting = fakeCamera({ open: (stream) => new Promise((resolve) => { grant = () => resolve(stream); }) });
  const early = new AbortController();
  const pending = scan(waiting, [[REQUEST]], { signal: early.signal });
  early.abort();
  await assert.rejects(pending, isAbort);
  assert.equal(waiting.noneStopped(), true);
  grant();
  await tick();
  assert.equal(waiting.allStopped(), true);

  // While the video starts, while a frame is read, and between two frames.
  const never = () => new Promise(() => {});
  const hanging = [
    { video: fakeVideo({ play: never }) },
    { Detector: class { detect() { return never(); } } },
    { Detector: fakeDetector([[]]), intervalMs: 60_000 },
  ];
  for (const extra of hanging) {
    const camera = fakeCamera();
    const controller = new AbortController();
    const running = scan(camera, [[]], { signal: controller.signal, ...extra });
    await tick();
    assert.equal(camera.noneStopped(), true);
    controller.abort();
    await assert.rejects(running, isAbort);
    assert.equal(camera.allStopped(), true);
  }

  // A frame that holds the request, read just as the scan is aborted, is not returned.
  const camera = fakeCamera();
  const controller = new AbortController();
  await assert.rejects(scan(camera, [() => { controller.abort(); return [REQUEST]; }], { signal: controller.signal }), isAbort);
  assert.equal(camera.allStopped(), true);
});

test('a refused camera rejects with a readable message', LIMIT, async () => {
  const cases = [
    ['NotAllowedError', /camera access was refused/],
    ['NotFoundError', /no camera was found/],
    ['NotReadableError', /cannot open the camera/],
  ];
  for (const [name, pattern] of cases) {
    const cause = new DOMException('x', name);
    const camera = fakeCamera({ open: () => Promise.reject(cause) });
    await assert.rejects(scan(camera, [[REQUEST]]), (e) => plain(pattern)(e) && /paste/.test(e.message) && e.cause === cause);
  }
  await assert.rejects(scan({ mediaDevices: undefined }, [[REQUEST]]), plain(/cannot open the camera/));
  // With no detector the camera is not opened at all.
  const unopened = fakeCamera();
  await assert.rejects(scan(unopened, [[REQUEST]], { Detector: undefined }), plain(/cannot read QR codes/));
  assert.equal(unopened.opened(), 0);
});

test('a detector that throws on one frame does not end the scan', LIMIT, async () => {
  const camera = fakeCamera();
  const failed = () => { throw new DOMException('no frame yet', 'InvalidStateError'); };
  assert.equal(await scan(camera, [failed, [REQUEST]]), REQUEST);
  assert.equal(camera.allStopped(), true);

  // A detector that cannot be built is not a frame: it ends the scan and frees the camera.
  const other = fakeCamera();
  const Unbuildable = class { constructor() { throw new TypeError('unsupported'); } };
  await assert.rejects(scan(other, [[REQUEST]], { Detector: Unbuildable }), plain(/cannot read QR codes/));
  assert.equal(other.allStopped(), true);
});

test('a video.play() failure stops the tracks', LIMIT, async () => {
  const camera = fakeCamera();
  const cause = new DOMException('blocked', 'NotAllowedError');
  const video = fakeVideo({ play: () => Promise.reject(cause) });
  await assert.rejects(scan(camera, [[REQUEST]], { video }), (e) => plain(/cannot show the camera/)(e) && e.cause === cause);
  assert.equal(camera.allStopped(), true);
  assert.equal(video.srcObject, null);
});

test('showQr passes exactly the stated options to the renderer', () => {
  const canvas = {};
  const calls = [];
  const render = (...args) => { calls.push(args); };
  showQr(canvas, REQUEST, { render });
  showQr(canvas, REQUEST, { render, size: 200 });
  const options = { text: REQUEST, radius: 0, ecLevel: 'L', fill: '#000', background: '#fff', quiet: 4 };
  assert.deepEqual(calls, [[{ ...options, size: 420 }, canvas], [{ ...options, size: 200 }, canvas]]);
  assert.equal(calls[0][1], canvas);
});

test('every positive vector goes through scanQr and decodes to the same request and response', LIMIT, async () => {
  assert.ok(vectors.positive.length > 0);
  for (const v of vectors.positive) {
    const request = { request: v.request, expectedDevice: vectors.deviceAddress };
    const response = { digest: v.digest, signature: v.signature };
    const trips = [
      [encodeRequest(request), REQUEST_PREFIX, decodeRequest, request],
      [encodeResponse(response), RESPONSE_PREFIX, decodeResponse, response],
    ];
    for (const [encoded, prefix, decode, payload] of trips) {
      assert.ok(encoded.length <= 1000, `${v.id}: ${encoded.length} characters`);
      const camera = fakeCamera();
      const text = await scan(camera, [[encoded]], { prefix });
      assert.deepEqual(decode(text), payload, v.id);
      assert.equal(camera.allStopped(), true);
    }
  }
});
