// Reference model of the phone app's request handler (what the Android and iOS apps must do).
// It decodes the request, validates it against the app's OWN policy (never the console's), renders the
// summary the user must approve, and signs only after approval. The Kotlin and Swift apps must match.
import { decodeRequest, encodeResponse } from './transport.mjs';
import { signRequest } from './core.mjs';

/**
 * @param {string} requestText  the QR text shown by the console
 * @param {object} deviceApp    { privateKey, policy, approve(lines) -> Promise<boolean> }
 * @returns {Promise<string>}   QR text to show back, or throws if rejected or invalid
 */
export async function handleRequest(requestText, deviceApp) {
  const { request, expectedDevice } = decodeRequest(requestText);
  const signed = signRequest(request, deviceApp.policy, deviceApp.privateKey);
  if (!signed.ok) throw new Error(`app refused the request: ${signed.errors.join('; ')}`);
  const approved = await deviceApp.approve(signed.lines);
  if (!approved) throw new Error('user rejected the request on the device');
  return encodeResponse({ digest: signed.digest, signature: signed.signature });
}
