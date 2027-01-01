package com.twofa.authenticator

import java.math.BigInteger

/**
 * A listed token. `name` is its EIP-712 domain name, and null means DOMAIN_NAME.
 * It comes only from the policy, never from a request.
 */
data class TokenMeta(val symbol: String, val decimals: Int, val name: String? = null)

/** Chain policy, mirroring the Rust `Policy` and the JS `policy` object. */
data class ChainPolicy(val contracts: List<String>, val tokens: Map<String, TokenMeta>)

data class Policy(val now: Long, val chains: Map<String, ChainPolicy>)

/** A typed field value: an address (20 bytes) or a uint256. */
sealed class Field {
    class Address(val bytes: ByteArray) : Field()
    class Uint(val value: BigInteger) : Field()
}

/** A request that passed validation. */
class Validated(
    val primaryType: String,
    /** Decimal chain id, the allowlist key. */
    val chainKey: String,
    /** The domain name that the policy pins for the token. */
    val domainName: String,
    val verifyingContract: ByteArray,
    val fields: Map<String, Field>
)

/** Result of validation: either the typed request or every error found. */
sealed class ValidationResult {
    class Ok(val validated: Validated) : ValidationResult()
    class Err(val errors: List<String>) : ValidationResult()
}

/** Result of validate, render, and sign. */
sealed class SignResult {
    class Ok(val lines: List<String>, val digest: String, val signature: String) : SignResult()
    class Err(val errors: List<String>) : SignResult()
}
