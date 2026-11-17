package com.twofa.authenticator

/** Parse a 0x-prefixed address. A mixed-case address must carry a valid EIP-55 checksum. */
fun parseAddress(s: String): ByteArray? {
    if (!s.startsWith("0x")) return null
    val h = s.substring(2)
    if (h.length != 40 || !h.all { Character.digit(it, 16) >= 0 }) return null
    val hasUpper = h.any { it in 'A'..'F' }
    val hasLower = h.any { it in 'a'..'f' }
    val bytes = bytesOf(h.toLowerCase())
    if (hasUpper && hasLower && checksumAddress(bytes).substring(2) != h) return null
    return bytes
}

/** EIP-55 checksummed rendering of 20 address bytes. */
fun checksumAddress(addr: ByteArray): String {
    val lower = hexOf(addr)
    val hash = keccak256(lower.toByteArray(Charsets.US_ASCII))
    val sb = StringBuilder("0x")
    for (i in lower.indices) {
        val ch = lower[i]
        val nibble = if (i % 2 == 0) (hash[i / 2].toInt() and 0xff) shr 4 else hash[i / 2].toInt() and 0x0f
        if (ch in 'a'..'f' && nibble >= 8) sb.append(ch.toUpperCase()) else sb.append(ch)
    }
    return sb.toString()
}

fun isZeroAddress(addr: ByteArray): Boolean = addr.all { it.toInt() == 0 }
