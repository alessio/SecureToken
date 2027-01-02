package com.twofa.authenticator

import java.math.BigInteger

/** Largest uint256 value. */
val UINT256_MAX: BigInteger = BigInteger.ONE.shiftLeft(256).subtract(BigInteger.ONE)

/** JavaScript's Number.MAX_SAFE_INTEGER. Larger JSON numbers are rejected, as in the JS and Rust cores. */
const val MAX_SAFE_INTEGER: Long = (1L shl 53) - 1

/** At most the 78 digits of UINT256_MAX: converting a long string is slow, so its length is checked first. */
private val CANONICAL_DECIMAL = Regex("^(0|[1-9][0-9]{0,77})$")

/**
 * Accepts a safe integer, or a canonical decimal string, as the JS and Rust cores do.
 * Requests may arrive from JSON, so numbers can be Int, Long, Double, or BigInteger.
 */
fun parseUint(v: Any?): BigInteger? {
    val n: BigInteger = when (v) {
        is Int -> if (v >= 0) BigInteger.valueOf(v.toLong()) else return null
        is Long -> if (v >= 0) BigInteger.valueOf(v) else return null
        is Double -> {
            if (v < 0 || v != Math.floor(v) || v > MAX_SAFE_INTEGER.toDouble()) return null
            BigInteger.valueOf(v.toLong())
        }
        is BigInteger -> v
        is String -> {
            if (!CANONICAL_DECIMAL.matches(v)) return null
            BigInteger(v)
        }
        else -> return null
    }
    if (n.signum() < 0) return null
    if (v !is String && n > BigInteger.valueOf(MAX_SAFE_INTEGER)) return null
    if (n > UINT256_MAX) return null
    return n
}

/** Parse a message for a known primary type. Returns the typed fields and any errors. */
fun parseMessage(primaryType: String, message: Any?): Pair<Map<String, Field>, List<String>> {
    val errors = ArrayList<String>()
    val fields = LinkedHashMap<String, Field>()
    val types = fieldTypes(primaryType) ?: return Pair(fields, listOf("unknown primaryType"))
    val obj = message as? Map<*, *> ?: return Pair(fields, listOf("missing message"))
    val expected = types.map { it.first }.sorted().joinToString(",")
    val got = obj.keys.map { it.toString() }.sorted().joinToString(",")
    if (expected != got) errors.add("message fields must be exactly $expected (got $got)")
    for ((name, type) in types) {
        val v = obj[name]
        if (type == "address") {
            val bytes = (v as? String)?.let { parseAddress(it) }
            if (bytes == null) errors.add("$name is not an address") else fields[name] = Field.Address(bytes)
        } else {
            val n = parseUint(v)
            if (n == null) errors.add("$name must be a non-negative integer below 2^256") else fields[name] = Field.Uint(n)
        }
    }
    return Pair(fields, errors)
}

/** A request value for an error message. An array or an object is not quoted, as in the JS and Rust cores. */
private fun displayValue(v: Any?): String = when (v) {
    null -> "undefined"
    is String, is Number, is Boolean -> v.toString()
    else -> "(not a string or number)"
}

/** Validate a request against the policy, as the JS and Rust cores do. */
fun validate(request: Any?, policy: Policy): ValidationResult {
    val errors = ArrayList<String>()
    val obj = request as? Map<*, *> ?: return ValidationResult.Err(listOf("request is not an object"))

    val primaryType = (obj["primaryType"] as? String) ?: ""
    if (fieldTypes(primaryType) == null) errors.add("unknown primaryType: ${displayValue(obj["primaryType"])}")

    // Domain: exact field set, pinned name and version, chain and contract on the allowlist.
    var chainKey = ""
    var domainName = DOMAIN_NAME
    var verifying: ByteArray? = null
    val domain = obj["domain"] as? Map<*, *>
    if (domain == null) {
        errors.add("missing domain")
    } else {
        val keys = domain.keys.map { it.toString() }.sorted()
        if (keys.joinToString(",") != "chainId,name,verifyingContract,version") {
            errors.add("domain fields must be exactly name, version, chainId, verifyingContract (got ${keys.joinToString(",")})")
        }
        val chain = parseUint(domain["chainId"])?.toString()
        val policyChain = chain?.let { policy.chains[it] }
        verifying = (domain["verifyingContract"] as? String)?.let { parseAddress(it) }
        val listed = if (policyChain != null && verifying != null) tokensFor(policyChain, checksumAddress(verifying)) else emptyList()
        domainName = listed.firstOrNull()?.name ?: DOMAIN_NAME
        if (listed.size > 1) errors.add("the policy lists this token more than once")
        else if (domain["name"] != domainName) errors.add("domain.name must be $domainName")
        if (domain["version"] != DOMAIN_VERSION) errors.add("domain.version must be $DOMAIN_VERSION")
        if (chain != null && policyChain != null) {
            chainKey = chain
        } else {
            errors.add("chainId ${displayValue(domain["chainId"])} is not on the allowlist")
        }
        val allowed = policyChain?.contracts?.mapNotNull { parseAddress(it) }
            ?.any { verifying != null && it.contentEquals(verifying) } ?: false
        if (verifying == null || !allowed) {
            errors.add("verifyingContract is not on the allowlist for this chain")
        }
    }

    // Message: exact fields and types for the declared type.
    val (fields, msgErrors) = if (obj.containsKey("message")) parseMessage(primaryType, obj["message"])
        else Pair(emptyMap<String, Field>(), listOf("missing message"))
    errors.addAll(msgErrors)

    // Time window.
    val deadline = (fields["deadline"] as? Field.Uint)?.value
    val max = maxValidity(primaryType)
    if (deadline != null && max != null) {
        val now = BigInteger.valueOf(policy.now)
        if (deadline <= now) {
            errors.add("deadline has passed")
        } else if (deadline > now.add(BigInteger.valueOf(max))) {
            errors.add("deadline is more than $max seconds away for $primaryType")
        }
    }

    return if (errors.isEmpty() && verifying != null) {
        ValidationResult.Ok(Validated(primaryType, chainKey, domainName, verifying, fields))
    } else {
        ValidationResult.Err(errors)
    }
}
