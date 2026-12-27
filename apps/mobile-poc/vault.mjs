// The PoC device key. It is made here, kept in browser storage encrypted under a passphrase, and used only here:
// it never appears in a return value, a property, an error, a log or the page. This is not a hardware keystore,
// and JavaScript cannot erase a key from memory.
import { computeAddress, getBytes, hexlify } from 'ethers';
import { decodeRequest } from 'two-factor-authenticator-core/transport.mjs';
import { handleRequest } from 'two-factor-authenticator-core/device-app.mjs';

const STORAGE_KEY = 'two-factor-mobile-poc:vault';
// A constant, never read from the record: a changed record cannot weaken the key derivation.
const PBKDF2_ITERATIONS = 600_000;
const MIN_PASSPHRASE = 10;
// The order of secp256k1. A private key is in [1, order - 1].
const ORDER = 0xfffffffffffffffffffffffffffffffebaaedce6af48a03bbfd25e8cd0364141n;

const utf8 = (text) => new TextEncoder().encode(text);
const isHex = (value, bytes) => typeof value === 'string' && new RegExp(`^0x[0-9a-f]{${2 * bytes}}$`).test(value);

/** @param {{ storage: Storage, crypto?: Crypto }} options */
export function createVault({ storage, crypto = globalThis.crypto }) {
  /** The stored record, or null if there is none or it is damaged. */
  function record() {
    try {
      const value = JSON.parse(storage.getItem(STORAGE_KEY));
      const sound = value.v === 1 && typeof value.address === 'string' && /^0x[0-9a-fA-F]{40}$/.test(value.address)
        && isHex(value.salt, 16) && isHex(value.iv, 12) && isHex(value.ciphertext, 32 + 16);
      return sound ? value : null;
    } catch {
      return null;
    }
  }

  async function aesKey(passphrase, salt, usage) {
    const material = await crypto.subtle.importKey('raw', utf8(passphrase), 'PBKDF2', false, ['deriveKey']);
    return crypto.subtle.deriveKey(
      { name: 'PBKDF2', hash: 'SHA-256', salt, iterations: PBKDF2_ITERATIONS },
      material,
      { name: 'AES-GCM', length: 256 },
      false,
      [usage],
    );
  }

  const gcm = (iv, address) => ({ name: 'AES-GCM', iv, additionalData: utf8(address) });

  function refuseIfStored() {
    if (storage.getItem(STORAGE_KEY) !== null) throw new Error('a device key already exists on this phone');
  }

  /** The stored address, or null. Needs no passphrase. */
  function address() {
    return record()?.address ?? null;
  }

  /** Makes and stores a random key. Resolves to its address. */
  async function create(passphrase) {
    if (typeof passphrase !== 'string' || passphrase.length < MIN_PASSPHRASE) {
      throw new Error(`the passphrase must be at least ${MIN_PASSPHRASE} characters`);
    }
    refuseIfStored();
    const secret = new Uint8Array(32);
    let number;
    do {
      crypto.getRandomValues(secret);
      number = BigInt(hexlify(secret));
    } while (number === 0n || number >= ORDER);
    const device = computeAddress(hexlify(secret));
    const salt = crypto.getRandomValues(new Uint8Array(16));
    const iv = crypto.getRandomValues(new Uint8Array(12));
    const key = await aesKey(passphrase, salt, 'encrypt');
    const ciphertext = new Uint8Array(await crypto.subtle.encrypt(gcm(iv, device), key, secret));
    // Checked again: another create may have stored a key while this one was deriving.
    refuseIfStored();
    storage.setItem(STORAGE_KEY, JSON.stringify({
      v: 1, address: device, salt: hexlify(salt), iv: hexlify(iv), ciphertext: hexlify(ciphertext),
    }));
    return device;
  }

  /** The private key as hex. Every failure is the same error, so it says nothing about the cause. */
  async function open(passphrase) {
    try {
      const { address: device, salt, iv, ciphertext } = record();
      if (typeof passphrase !== 'string') throw new Error();
      const key = await aesKey(passphrase, getBytes(salt), 'decrypt');
      const secret = hexlify(new Uint8Array(await crypto.subtle.decrypt(gcm(getBytes(iv), device), key, getBytes(ciphertext))));
      if (computeAddress(secret) !== device) throw new Error();
      return { device, secret };
    } catch {
      throw new Error('cannot unlock');
    }
  }

  /** Resolves to a session: { address, handle(requestText, { policy, approve }), lock() }. */
  async function unlock(passphrase) {
    let { device, secret } = await open(passphrase);

    function refuseIfLocked() {
      if (secret === null) throw new Error('the vault is locked');
    }

    /** Resolves to the response text, after `approve(lines)` resolves to true. */
    async function handle(requestText, { policy, approve }) {
      refuseIfLocked();
      const { expectedDevice } = decodeRequest(requestText);
      if (expectedDevice.toLowerCase() !== device.toLowerCase()) {
        throw new Error('this request is for another device');
      }
      const response = await handleRequest(requestText, {
        privateKey: secret,
        policy,
        approve: async (lines) => {
          const approved = await approve(lines);
          // A lock while the request was on screen withdraws the response.
          refuseIfLocked();
          return approved;
        },
      });
      return response;
    }

    function lock() {
      secret = null;
    }

    return Object.freeze({ address: device, handle, lock });
  }

  /** Deletes the record. There is no backup. */
  function wipe() {
    storage.removeItem(STORAGE_KEY);
  }

  return Object.freeze({ address, create, unlock, wipe });
}
