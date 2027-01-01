package com.twofa.authenticator

import java.math.BigInteger
import java.time.Instant
import java.time.ZoneOffset
import java.time.format.DateTimeFormatter

/** The most decimals that ethers' formatUnits accepts. */
private const val MAX_DECIMALS = 80

/** Equivalent of ethers' formatUnits: "40.0" for exact values, otherwise trailing zeros trimmed. Throws for decimals outside 0 to 80. */
fun formatUnits(value: BigInteger, decimals: Int): String {
    require(decimals in 0..MAX_DECIMALS) { "token decimals must be between 0 and $MAX_DECIMALS" }
    if (decimals == 0) return value.toString()
    val base = BigInteger.TEN.pow(decimals)
    val whole = value.divide(base)
    val frac = value.mod(base)
    if (frac.signum() == 0) return "$whole.0"
    var fracS = frac.toString()
    while (fracS.length < decimals) fracS = "0$fracS"
    return "$whole." + fracS.trimEnd('0')
}

private val ISO = DateTimeFormatter.ofPattern("uuuu-MM-dd'T'HH:mm:ss.SSS'Z'").withZone(ZoneOffset.UTC)

/** Same string as JavaScript's Date.toISOString for whole seconds. */
fun isoUtc(seconds: Long): String = ISO.format(Instant.ofEpochSecond(seconds))

private fun addrOf(f: Field?): String = checksumAddress((f as Field.Address).bytes)

private fun addrOrNone(f: Field?): String {
    val b = (f as Field.Address).bytes
    return if (isZeroAddress(b)) "none" else checksumAddress(b)
}

/** The policy's entries for a token. Keys are compared case-insensitively. `validate` refuses more than one. */
internal fun tokensFor(chain: ChainPolicy, contract: String): List<TokenMeta> {
    val want = contract.toLowerCase()
    return chain.tokens.filterKeys { it.toLowerCase() == want }.values.toList()
}

/** Token metadata lookup. Returns null if the token is not listed. */
fun tokenFor(chain: ChainPolicy, contract: String): TokenMeta? = tokensFor(chain, contract).firstOrNull()

/**
 * Human-readable lines computed from the validated fields, never from text in the request.
 * Throws IllegalArgumentException if the policy gives the token's decimals outside 0 to 80.
 */
fun summarize(v: Validated, policy: Policy): List<String> {
    val chain = policy.chains[v.chainKey] ?: throw IllegalStateException("chain not in policy")
    val f = v.fields
    val lines = ArrayList<String>()
    when (v.primaryType) {
        "SecureTransfer" -> {
            val contract = checksumAddress(v.verifyingContract)
            val amount = (f["amount"] as Field.Uint).value
            val token = tokenFor(chain, contract)
            if (token != null) lines.add("Send ${formatUnits(amount, token.decimals)} ${token.symbol}")
            else lines.add("Send $amount base units of an unlisted token ($contract)")
            lines.add("From ${addrOf(f["from"])}")
            lines.add("To ${addrOf(f["to"])}")
            val deadline = (f["deadline"] as Field.Uint).value
            lines.add("Nonce ${(f["nonce"] as Field.Uint).value}, expires at ${isoUtc(deadline.toLong())}")
        }
        "Enroll" -> {
            lines.add("Enroll account ${addrOf(f["account"])}")
            lines.add("Device ${addrOf(f["authenticator"])}")
            lines.add("Guardian ${addrOrNone(f["guardian"])}")
            lines.add("Backup ${addrOrNone(f["backup"])}")
        }
        "SetAuthenticator" -> {
            lines.add("Change device for ${addrOf(f["account"])}")
            if (isZeroAddress((f["newAuthenticator"] as Field.Address).bytes)) {
                lines.add("New device none (disables 2FA, account becomes Locked)")
            } else {
                lines.add("New device ${addrOf(f["newAuthenticator"])}")
            }
        }
        "SetGuardian" -> {
            lines.add("Change guardian for ${addrOf(f["account"])}")
            lines.add("New guardian ${addrOrNone(f["newGuardian"])}")
        }
        "SetBackup" -> {
            lines.add("Change backup for ${addrOf(f["account"])}")
            lines.add("New backup ${addrOrNone(f["newBackup"])}")
        }
        else -> throw IllegalStateException("unknown primaryType: ${v.primaryType}")
    }
    return lines
}
