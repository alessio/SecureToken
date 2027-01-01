// Reads a QR code with the camera, using the browser's own BarcodeDetector.

const PAUSE_MS = 100;
const FORMAT = 'qr_code';

const stop = (stream) => {
  for (const track of stream.getTracks()) track.stop();
};

/** True when this browser can scan: a secure context, a camera, and a BarcodeDetector that reads QR codes. */
export async function canScan({ isSecureContext, mediaDevices, Detector }) {
  if (!isSecureContext || !mediaDevices || !Detector) return false;
  try {
    const [devices, formats] = await Promise.all([mediaDevices.enumerateDevices(), Detector.getSupportedFormats()]);
    return devices.some((d) => d.kind === 'videoinput') && formats.includes(FORMAT);
  } catch {
    return false;
  }
}

/**
 * Shows the camera in `video` and returns the first QR text that starts with `prefix`. Other codes are ignored.
 * Rejects when `signal` aborts. The camera is stopped however it ends.
 */
export async function scanQr({ video, prefix, signal, mediaDevices, Detector }) {
  signal.throwIfAborted();
  let onAbort;
  const aborted = new Promise((_, reject) => {
    onAbort = () => reject(signal.reason);
    signal.addEventListener('abort', onAbort, { once: true });
  });
  aborted.catch(() => {});   // an abort between two waits is seen by the next one
  const orAbort = (promise) => Promise.race([aborted, promise]);

  let stream = null;
  try {
    const detector = new Detector({ formats: [FORMAT] });
    const opening = mediaDevices.getUserMedia({ video: { facingMode: 'environment' } });
    // The user may allow the camera after the abort: stop it then.
    opening.then((late) => { if (signal.aborted) stop(late); }, () => {});
    stream = await orAbort(opening);
    video.srcObject = stream;
    await orAbort(video.play());
    for (;;) {
      const codes = await orAbort(detector.detect(video));
      const hit = codes.find((code) => code.rawValue.startsWith(prefix));
      if (hit) return hit.rawValue;
      await orAbort(new Promise((resolve) => setTimeout(resolve, PAUSE_MS)));
    }
  } finally {
    signal.removeEventListener('abort', onAbort);
    if (stream) stop(stream);
    video.srcObject = null;
  }
}
