package com.twofa.authenticator

import java.math.BigInteger

/** The EIP-712 domain name of a token that the policy gives no name. */
const val DOMAIN_NAME = "TwoFactorToken"
const val DOMAIN_VERSION = "1"

/** Field order and types. Must match the contract's typehash strings exactly. */
fun fieldTypes(primaryType: String): List<Pair<String, String>>? = when (primaryType) {
    "Enroll" -> listOf("account" to "address", "authenticator" to "address", "guardian" to "address",
        "backup" to "address", "nonce" to "uint256", "deadline" to "uint256")
    "SecureTransfer" -> listOf("from" to "address", "to" to "address", "amount" to "uint256",
        "nonce" to "uint256", "deadline" to "uint256")
    "SetAuthenticator" -> listOf("account" to "address", "newAuthenticator" to "address",
        "nonce" to "uint256", "deadline" to "uint256")
    "SetGuardian" -> listOf("account" to "address", "newGuardian" to "address",
        "nonce" to "uint256", "deadline" to "uint256")
    "SetBackup" -> listOf("account" to "address", "newBackup" to "address",
        "nonce" to "uint256", "deadline" to "uint256")
    else -> null
}

/** Longest validity window in seconds for each type. */
fun maxValidity(primaryType: String): Long? = when (primaryType) {
    "SecureTransfer" -> 900L
    "Enroll", "SetAuthenticator", "SetGuardian", "SetBackup" -> 3600L
    else -> null
}

private fun typeString(primaryType: String): String {
    val args = fieldTypes(primaryType)!!.joinToString(",") { "${it.second} ${it.first}" }
    return "$primaryType($args)"
}

/** EIP-712 digest. Equal to the contract's _hashTypedDataV4(structHash) for the same fields. */
fun digest(v: Validated): ByteArray {
    val domainType = keccak256(
        "EIP712Domain(string name,string version,uint256 chainId,address verifyingContract)"
            .toByteArray(Charsets.US_ASCII))
    val chainId = BigInteger(v.chainKey)
    val domainSeparator = keccak256(
        domainType,
        keccak256(v.domainName.toByteArray(Charsets.UTF_8)),
        keccak256(DOMAIN_VERSION.toByteArray(Charsets.US_ASCII)),
        toFixedBytes(chainId, 32),
        toFixedBytes(BigInteger(1, v.verifyingContract), 32))

    val typeHash = keccak256(typeString(v.primaryType).toByteArray(Charsets.US_ASCII))
    val parts = ArrayList<ByteArray>()
    parts.add(typeHash)
    for ((name, _) in fieldTypes(v.primaryType)!!) {
        when (val f = v.fields.getValue(name)) {
            is Field.Address -> parts.add(toFixedBytes(BigInteger(1, f.bytes), 32))
            is Field.Uint -> parts.add(toFixedBytes(f.value, 32))
        }
    }
    val structHash = keccak256(*parts.toTypedArray())
    return keccak256(byteArrayOf(0x19, 0x01), domainSeparator, structHash)
}
