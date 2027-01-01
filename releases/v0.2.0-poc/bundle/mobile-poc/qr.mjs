// SPDX-License-Identifier: CC0-1.0
// QR transport of the PoC phone app (P3.B2): a request comes in by camera or paste, and the response
// goes out as a QR code. Research code, not audited, testnet only.
// Scanning uses the browser's own BarcodeDetector. Where there is none, the user pastes.
// No browser global is read when this module loads, so Node can import it.
import { REQUEST_PREFIX, RESPONSE_PREFIX, MAX_TEXT } from 'two-factor-authenticator-core/transport.mjs';

const KINDS = { [REQUEST_PREFIX]: 'a 2FA request', [RESPONSE_PREFIX]: 'a 2FA signature response' };

const CAMERA_ERRORS = {
  NotAllowedError: 'camera access was refused: allow the camera, or paste the text instead',
  NotFoundError: 'no camera was found: paste the text instead',
};

/** Resolves to 'ok', or to why this page cannot scan: 'insecure', 'no-camera' or 'no-detector'. */
export async function scanSupport({
  isSecureContext = globalThis.isSecureContext,
  mediaDevices = globalThis.navigator?.mediaDevices,
  Detector = globalThis.BarcodeDetector,
} = {}) {
  if (!isSecureContext) return 'insecure';
  if (typeof mediaDevices?.getUserMedia !== 'function') return 'no-camera';
  try {
    const formats = await Detector.getSupportedFormats();
    return formats.includes('qr_code') ? 'ok' : 'no-detector';
  } catch {
    return 'no-detector';
  }
}

/** The trimmed text, if it is a text of the wanted kind. Anything else throws a plain Error. */
export function readPasted(text, prefix) {
  const expected = `expected ${KINDS[prefix] ?? `text starting with ${prefix}`}`;
  if (typeof text !== 'string') throw new Error(`${expected}: not a text`);
  const trimmed = text.trim();
  if (trimmed.length > MAX_TEXT) throw new Error(`${expected}: longer than ${MAX_TEXT} characters`);
  if (!trimmed.startsWith(prefix)) throw new Error(`${expected}: it must start with ${prefix}`);
  return trimmed;
}

/** `promise`, unless `signal` aborts first. Rejects with the signal's reason. */
function abortable(promise, signal) {
  if (!signal) return promise;
  return new Promise((resolve, reject) => {
    const abort = () => reject(signal.reason);
    if (signal.aborted) abort();
    else signal.addEventListener('abort', abort, { once: true });
    promise.then(resolve, reject).finally(() => signal.removeEventListener('abort', abort));
  });
}

async function pause(ms, signal) {
  let timer;
  try {
    await abortable(new Promise((resolve) => { timer = setTimeout(resolve, ms); }), signal);
  } finally {
    clearTimeout(timer);
  }
}

const stopTracks = (stream) => stream.getTracks().forEach((track) => track.stop());

/** The rear camera's stream. A stream that arrives after an abort is stopped at once. */
async function openCamera(mediaDevices, signal) {
  signal?.throwIfAborted();
  const opening = (async () => mediaDevices.getUserMedia({ video: { facingMode: 'environment' }, audio: false }))();
  try {
    return await abortable(opening, signal);
  } catch (cause) {
    if (signal?.aborted) {
      opening.then(stopTracks, () => {});
      throw signal.reason;
    }
    const message = CAMERA_ERRORS[cause?.name] ?? 'cannot open the camera: paste the text instead';
    throw new Error(message, { cause });
  }
}

/** The first of the frame's codes that `readPasted` accepts, or null. */
function firstAccepted(codes, prefix) {
  for (const { rawValue } of codes) {
    try {
      return readPasted(rawValue, prefix);
    } catch {
      // Some other code in view.
    }
  }
  return null;
}

/**
 * Show the rear camera in `video` and resolve to the first QR text that `readPasted` accepts.
 * Scans until then or until `signal` aborts. The camera is stopped before this settles; a camera
 * that is granted only after an abort is stopped as soon as it arrives.
 */
export async function scanQr({
  video,
  prefix,
  signal,
  mediaDevices = globalThis.navigator?.mediaDevices,
  Detector = globalThis.BarcodeDetector,
  intervalMs = 200,
}) {
  const unreadable = 'this browser cannot read QR codes: paste the text instead';
  if (typeof Detector !== 'function') throw new Error(unreadable);
  const stream = await openCamera(mediaDevices, signal);
  try {
    let detector;
    try {
      detector = new Detector({ formats: ['qr_code'] });
    } catch (cause) {
      throw new Error(unreadable, { cause });
    }
    try {
      video.srcObject = stream;
      await abortable(video.play(), signal);
    } catch (cause) {
      signal?.throwIfAborted();
      throw new Error('cannot show the camera: paste the text instead', { cause });
    }
    for (;;) {
      signal?.throwIfAborted();
      let codes = [];
      try {
        codes = await abortable(detector.detect(video), signal);
      } catch {
        // One failed frame, such as before the first picture. An abort is checked below.
      }
      signal?.throwIfAborted();
      const text = firstAccepted(codes, prefix);
      if (text !== null) return text;
      await pause(intervalMs, signal);
    }
  } finally {
    stopTracks(stream);
    video.srcObject = null;
  }
}

/** Draw `text` as a QR code on `canvas`. `render` is `QrCreator.render`. */
export function showQr(canvas, text, { render, size = 420 }) {
  return render({ text, radius: 0, ecLevel: 'L', fill: '#000', background: '#fff', quiet: 4, size }, canvas);
}
