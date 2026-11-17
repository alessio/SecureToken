// EIP-6963 multi-provider discovery. Avoids window.ethereum, which another extension can overwrite.
export const METAMASK_RDNS = 'io.metamask';
export const ANNOUNCE = 'eip6963:announceProvider';
export const REQUEST = 'eip6963:requestProvider';

/**
 * Collect every announced provider within `timeoutMs`.
 * @param {EventTarget} target  window in the browser; any EventTarget in tests
 */
export function discoverProviders(target, timeoutMs = 300) {
  return new Promise((resolve) => {
    const found = [];
    const onAnnounce = (event) => {
      const d = event.detail;
      if (d && d.info && d.provider && !found.some((f) => f.info.uuid === d.info.uuid)) found.push(d);
    };
    target.addEventListener(ANNOUNCE, onAnnounce);
    target.dispatchEvent(new Event(REQUEST));
    setTimeout(() => {
      target.removeEventListener(ANNOUNCE, onAnnounce);
      resolve(found);
    }, timeoutMs);
  });
}

/** The MetaMask provider, or an error that tells the user what to do. */
export async function selectMetaMask(target, timeoutMs = 300) {
  const providers = await discoverProviders(target, timeoutMs);
  const mm = providers.find((p) => p.info.rdns === METAMASK_RDNS);
  if (!mm) {
    throw new Error(`MetaMask not found (wallets announced: ${providers.map((p) => p.info.rdns).join(', ') || 'none'})`);
  }
  return { provider: mm.provider, info: mm.info };
}
