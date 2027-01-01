package com.twofa.authenticator

import org.bouncycastle.asn1.sec.SECNamedCurves
import org.bouncycastle.crypto.digests.KeccakDigest
import org.bouncycastle.crypto.digests.SHA256Digest
import org.bouncycastle.crypto.params.ECDomainParameters
import org.bouncycastle.crypto.params.ECPrivateKeyParameters
import org.bouncycastle.crypto.signers.ECDSASigner
import org.bouncycastle.crypto.signers.HMacDSAKCalculator
import org.bouncycastle.math.ec.ECPoint
import java.math.BigInteger

/** secp256k1 domain parameters and the ECDSA primitives the device key needs. */
object Secp256k1 {
    private val params = SECNamedCurves.getByName("secp256k1")
    val curve = params.curve
    val g: ECPoint = params.g
    val n: BigInteger = params.n
    val halfN: BigInteger = n.shiftRight(1)
    val domain = ECDomainParameters(curve, g, n, params.h)
    /** Field prime p. */
    val p: BigInteger = curve.field.characteristic
}

/** Keccak-256 (the Ethereum hash, not NIST SHA3-256). */
fun keccak256(vararg parts: ByteArray): ByteArray {
    val d = KeccakDigest(256)
    for (part in parts) d.update(part, 0, part.size)
    val out = ByteArray(32)
    d.doFinal(out, 0)
    return out
}

/** Big-endian bytes of a non-negative integer, left-padded to `size`. */
fun toFixedBytes(value: BigInteger, size: Int): ByteArray {
    val raw = value.toByteArray()
    val stripped = if (raw.size > 1 && raw[0].toInt() == 0) raw.copyOfRange(1, raw.size) else raw
    require(stripped.size <= size) { "value does not fit in $size bytes" }
    val out = ByteArray(size)
    System.arraycopy(stripped, 0, out, size - stripped.size, stripped.size)
    return out
}

fun hexOf(bytes: ByteArray): String {
    val sb = StringBuilder(bytes.size * 2)
    for (b in bytes) {
        val v = b.toInt() and 0xff
        sb.append("0123456789abcdef"[v shr 4])
        sb.append("0123456789abcdef"[v and 0x0f])
    }
    return sb.toString()
}

/** True if every character is 0-9, a-f or A-F. Character.digit also accepts the digits of other scripts. */
fun isHex(s: String): Boolean = s.all { it in '0'..'9' || it in 'a'..'f' || it in 'A'..'F' }

/** Bytes of hex that the caller has checked with isHex. */
internal fun bytesOf(hex: String): ByteArray {
    require(hex.length % 2 == 0) { "odd-length hex" }
    val out = ByteArray(hex.length / 2)
    for (i in out.indices) {
        out[i] = ((Character.digit(hex[2 * i], 16) shl 4) or Character.digit(hex[2 * i + 1], 16)).toByte()
    }
    return out
}

/** Parse a 0x-prefixed 32-byte private key. Returns null if malformed or out of range. */
fun parsePrivateKey(hex: String): BigInteger? {
    if (!hex.startsWith("0x") || hex.length != 66) return null
    val h = hex.substring(2)
    if (!isHex(h)) return null
    val d = BigInteger(h, 16)
    return if (d.signum() > 0 && d < Secp256k1.n) d else null
}

/** Public point for a private scalar. */
fun publicPoint(d: BigInteger): ECPoint = Secp256k1.g.multiply(d).normalize()

/** Ethereum address of a point: keccak of the 64-byte uncompressed key, last 20 bytes. */
fun addressOfPoint(point: ECPoint): ByteArray {
    val encoded = point.getEncoded(false)
    val hash = keccak256(encoded.copyOfRange(1, encoded.size))
    return hash.copyOfRange(12, 32)
}

/** Device address of a private key, EIP-55 checksummed. */
fun deviceAddress(hexKey: String): String? {
    val d = parsePrivateKey(hexKey) ?: return null
    return checksumAddress(addressOfPoint(publicPoint(d)))
}

/**
 * Deterministic ECDSA over a 32-byte prehash (RFC 6979, HMAC-SHA256), low-S, with recovery id.
 * Returns r || s || v with v = 27 or 28, as lowercase hex with 0x prefix.
 */
fun signPrehash(d: BigInteger, digest: ByteArray): String {
    val signer = ECDSASigner(HMacDSAKCalculator(SHA256Digest()))
    signer.init(true, ECPrivateKeyParameters(d, Secp256k1.domain))
    val rs = signer.generateSignature(digest)
    var r = rs[0]
    var s = rs[1]
    var recid = recoveryId(r, s, digest, publicPoint(d))
    if (s > Secp256k1.halfN) {
        s = Secp256k1.n.subtract(s)
        recid = recid xor 1
    }
    val sig = toFixedBytes(r, 32) + toFixedBytes(s, 32) + byteArrayOf((27 + recid).toByte())
    return "0x" + hexOf(sig)
}

/** Find the recovery id (0 or 1) whose recovered key equals `expected`. */
private fun recoveryId(r: BigInteger, s: BigInteger, digest: ByteArray, expected: ECPoint): Int {
    val e = BigInteger(1, digest).mod(Secp256k1.n)
    val rInv = r.modInverse(Secp256k1.n)
    for (recid in 0..1) {
        val x = r
        val prefix = if (recid == 0) 0x02 else 0x03
        val compressed = byteArrayOf(prefix.toByte()) + toFixedBytes(x, 32)
        val rPoint = Secp256k1.curve.decodePoint(compressed)
        val q = rPoint.multiply(s).subtract(Secp256k1.g.multiply(e)).multiply(rInv).normalize()
        if (q.equals(expected.normalize())) return recid
    }
    throw IllegalStateException("no recovery id matches the device key")
}
