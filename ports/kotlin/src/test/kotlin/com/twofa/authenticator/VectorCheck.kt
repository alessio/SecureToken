package com.twofa.authenticator

import java.math.BigInteger
import net.sf.json.JSONArray
import net.sf.json.JSONObject
import net.sf.json.JSONNull
import java.io.File

/** Converts json-lib values to plain Kotlin maps, lists, and scalars, as the core expects. */
fun plain(v: Any?): Any? = when (v) {
    null, is JSONNull -> null
    is JSONObject -> {
        val m = LinkedHashMap<String, Any?>()
        for (k in v.keys()) m[k.toString()] = plain(v.get(k))
        m
    }
    is JSONArray -> v.map { plain(it) }
    else -> v
}

fun policyFrom(raw: Map<*, *>): Policy {
    val now = (raw["now"] as Number).toLong()
    val chains = LinkedHashMap<String, ChainPolicy>()
    for ((k, c) in raw["chains"] as Map<*, *>) {
        val cm = c as Map<*, *>
        val contracts = (cm["contracts"] as List<*>).map { it.toString() }
        val tokens = LinkedHashMap<String, TokenMeta>()
        (cm["tokens"] as? Map<*, *>)?.forEach { (ta, meta) ->
            val mm = meta as Map<*, *>
            tokens[ta.toString()] = TokenMeta(mm["symbol"].toString(), (mm["decimals"] as Number).toInt())
        }
        chains[k.toString()] = ChainPolicy(contracts, tokens)
    }
    return Policy(now, chains)
}

fun main(args: Array<String>) {
    val path = args.firstOrNull() ?: "../../packages/authenticator-core/vectors/vectors.json"
    val root = plain(JSONObject.fromObject(File(path).readText())) as Map<*, *>
    val policy = policyFrom(root["policy"] as Map<*, *>)
    val key = root["deviceKey"] as String
    var passed = 0
    var failed = 0
    fun check(name: String, ok: Boolean, detail: String = "") {
        if (ok) passed++ else { failed++; println("FAIL $name $detail") }
    }

    check("device address", deviceAddress(key) == root["deviceAddress"], "got ${deviceAddress(key)}")

    for (c in root["positive"] as List<*>) {
        val m = c as Map<*, *>
        val id = m["id"].toString()
        when (val r = signRequest(m["request"], policy, key)) {
            is SignResult.Err -> check("$id validates", false, r.errors.joinToString("; "))
            is SignResult.Ok -> {
                check("$id digest", r.digest == m["digest"], "got ${r.digest}")
                check("$id summary", r.lines == (m["summary"] as List<*>).map { it.toString() }, "got ${r.lines}")
                check("$id signature", r.signature == m["signature"], "got ${r.signature}")
            }
        }
    }
    for (c in root["negative"] as List<*>) {
        val m = c as Map<*, *>
        val id = m["id"].toString()
        val expect = m["expectedError"].toString()
        when (val r = validate(m["request"], policy)) {
            is ValidationResult.Ok -> check("$id rejected", false, "accepted")
            is ValidationResult.Err -> check("$id error", r.errors.any { it.contains(expect) }, r.errors.joinToString("; "))
        }
    }
    // Unit checks against published reference values (same cases as the Rust unit tests).
    for (a in listOf("0x5aAeb6053F3E94C9b9A09f33669435E7Ef1BeAed", "0xfB6916095ca1df60bB79Ce92cE3Ea74c37c5d359",
        "0xdbF03B407c01E7cD3CBea99509d93f8DDDC8C6FB", "0xD1220A0cf47c7B9Be7A2E6BA89F429762e7b9aDb")) {
        check("eip55 $a", parseAddress(a)?.let { checksumAddress(it) } == a)
    }
    check("mixed-case bad checksum rejected", parseAddress("0x5aAeb6053F3E94C9b9A09f33669435E7Ef1BeAEd") == null)
    check("lowercase accepted", parseAddress("0x5aaeb6053f3e94c9b9a09f33669435e7ef1beaed") != null)
    // Only 0-9, a-f and A-F are hex digits (#191): Character.digit and BigInteger also read other scripts' digits.
    for ((name, end) in listOf("an Arabic-Indic digit" to "\u0661", "a full-width letter" to "\uff21")) {
        check("address with $name rejected", parseAddress("0x" + "0".repeat(39) + end) == null)
    }
    check("only the 22 hex digits accepted in an address and a key", ('\u0000'..'\uffff').all {
        val hex = it in "0123456789abcdefABCDEF"
        (parseAddress("0x$it" + "0".repeat(39)) != null) == hex && (parsePrivateKey("0x$it" + "1".repeat(63)) != null) == hex
    })
    val ether = BigInteger.TEN.pow(18)
    check("formatUnits 40", formatUnits(ether.multiply(BigInteger.valueOf(40)), 18) == "40.0")
    check("formatUnits 1 wei", formatUnits(BigInteger.ONE, 18) == "0.000000000000000001")
    check("formatUnits 1.5", formatUnits(ether.add(BigInteger.valueOf(500_000_000_000_000_000L)), 18) == "1.5" &&
        formatUnits(BigInteger.valueOf(15), 1) == "1.5")
    check("formatUnits 0", formatUnits(BigInteger.ZERO, 18) == "0.0")
    check("isoUtc", isoUtc(1_800_000_000L) == "2027-01-15T08:00:00.000Z")
    fun signWith(privateKey: String) = signRequest(mapOf("domain" to mapOf("name" to DOMAIN_NAME, "version" to DOMAIN_VERSION,
        "chainId" to 1337, "verifyingContract" to "0x00000000000000000000000000000000000000c0"),
        "primaryType" to "SetGuardian", "message" to mapOf("account" to "0x00000000000000000000000000000000000000a1",
        "newGuardian" to "0x00000000000000000000000000000000000000e0", "nonce" to "0", "deadline" to "2000")),
        Policy(1000L, mapOf("1337" to ChainPolicy(listOf("0x00000000000000000000000000000000000000c0"), emptyMap()))), privateKey)
    val sig = signWith(key)
    check("signature is 65 bytes with v 27/28", sig is SignResult.Ok && sig.signature.length == 132 &&
        (sig.signature.substring(130) == "1b" || sig.signature.substring(130) == "1c"))
    for ((name, end) in listOf("an Arabic-Indic digit" to "\u0661", "a full-width letter" to "\uff21", "a g" to "g", "a plus sign" to "+1",
        "a minus sign" to "-0")) {
        val bad = key.dropLast(end.length) + end
        val result = signWith(bad)
        check("signing with a key with $name refused", result is SignResult.Err && result.errors == listOf("invalid private key"))
        check("device address of a key with $name refused", deviceAddress(bad) == null)
    }
    val lower = "0x" + "a1".repeat(32) // The vectors' key has no letters.
    val expected = signWith(lower)
    for ((name, same) in listOf("upper-case" to "0x" + "A1".repeat(32), "mixed-case" to "0x" + "a1A1".repeat(16))) {
        val result = signWith(same)
        check("$name key accepted", deviceAddress(same) != null && deviceAddress(same) == deviceAddress(lower) &&
            result is SignResult.Ok && expected is SignResult.Ok && result.signature == expected.signature)
    }
    // The token on Sepolia has its own domain name (#202). The digests and signatures come from the JavaScript core.
    val token = "0x2D348C6b6Fbf4c98e18229595761d6c97B97A856"
    fun transfer(name: String, type: Any = "SecureTransfer", chainId: Any = 11155111) = mapOf(
        "domain" to mapOf("name" to name, "version" to DOMAIN_VERSION, "chainId" to chainId, "verifyingContract" to token),
        "primaryType" to type, "message" to mapOf("from" to "0x00000000000000000000000000000000000000a1",
        "to" to "0x00000000000000000000000000000000000000b0", "amount" to "1500000000000000000", "nonce" to "3", "deadline" to "1600"))
    // The token key is in upper case, because keys are compared without their case.
    fun tokenPolicy(name: String?, decimals: Int = 18) = Policy(1000L, mapOf("11155111" to
        ChainPolicy(listOf(token), mapOf("0x" + token.substring(2).toUpperCase() to TokenMeta("E202FA", decimals, name)))))
    fun errors(request: Any, policy: Policy) = (signRequest(request, policy, key) as? SignResult.Err)?.errors
    for ((name, digest, signature) in listOf(
        Triple("E202FA Token", "0xda357a88eea26e2e921b27508b1fd3f74c029d85f0a59ef6d94a9c06d1310424",
            "0x3bc6f5327664097915ce88ab86f2509f3fcc71a96022d92ab18781c0e95cb84e6762b9d3ff0752f0ee06976d54551f9f2fc1ee65da7d433f51575b35ff7a30b31c"),
        // Not ASCII: EIP-712 hashes UTF-8.
        Triple("Jet\u00f3n 2FA", "0x3d1fd566080962d08e34cd19cf1992c16d34b6373e153c37b4a1fe1937baa92a",
            "0x23017d7c4cb10a7faeceba471429a95d98f56b55aeadaa47e699df52cc06f0f179dd28dfa5f08ccd429e80867e1f474f0a76d50451bc0911a32a291a3b6402871c"))) {
        val r = signRequest(transfer(name), tokenPolicy(name), key)
        check("token named $name signed under that name", r is SignResult.Ok && r.lines[0] == "Send 1.5 E202FA" &&
            r.digest == digest && r.signature == signature)
    }
    check("the default name refused for a named token",
        errors(transfer(DOMAIN_NAME), tokenPolicy("E202FA Token")) == listOf("domain.name must be E202FA Token"))
    // In the second policy the contract is listed without a token entry, and only another chain pins the name.
    val elsewhere = Policy(1000L, mapOf("1" to tokenPolicy("E202FA Token").chains.getValue("11155111"),
        "11155111" to ChainPolicy(listOf(token), emptyMap())))
    check("a name that only the request gives refused", listOf(tokenPolicy(null), elsewhere).all {
        errors(transfer("E202FA Token"), it) == listOf("domain.name must be TwoFactorToken") })
    // A token listed twice (#207).
    val twice = Policy(1000L, mapOf("11155111" to ChainPolicy(listOf(token), mapOf(
        token to TokenMeta("E202FA", 18, "E202FA Token"), token.toLowerCase() to TokenMeta("T2F", 6)))))
    check("a token listed twice in the policy refused", listOf(DOMAIN_NAME, "E202FA Token").all {
        errors(transfer(it), twice) == listOf("the policy lists this token more than once") })
    // Two equal entries count too, and for every type. One entry on each of two chains does not.
    val one = tokenPolicy("E202FA Token").chains.getValue("11155111")
    val equal = Policy(1000L, mapOf("11155111" to ChainPolicy(one.contracts, one.tokens + (token to one.tokens.values.first()))))
    check("two equal entries of a token refused for every type", listOf("SecureTransfer", "Enroll").all {
        errors(transfer("E202FA Token", it), equal)?.first() == "the policy lists this token more than once" })
    check("a token listed once on each of two chains accepted",
        signRequest(transfer("E202FA Token"), Policy(1000L, mapOf("1" to one, "11155111" to one)), key) is SignResult.Ok)
    check("the largest uint256 accepted and the next number refused",
        parseUint(UINT256_MAX.toString()) == UINT256_MAX && parseUint(UINT256_MAX.add(BigInteger.ONE).toString()) == null)
    // Converting these digits takes many times as long as the limit here (#207).
    val start = System.nanoTime()
    check("a number of 1,000,000 digits refused quickly",
        parseUint("9".repeat(1_000_000)) == null && System.nanoTime() - start < 4_000_000_000L)
    for ((kind, nested) in listOf("an array" to listOf("SecureTransfer"), "an object" to mapOf("a" to 1))) {
        check("$kind as primaryType not quoted", errors(transfer(DOMAIN_NAME, type = nested), tokenPolicy(null))?.first() ==
            "unknown primaryType: (not a string or number)")
        check("$kind as chainId not quoted", errors(transfer(DOMAIN_NAME, chainId = nested), tokenPolicy(null))?.first() ==
            "chainId (not a string or number) is not on the allowlist")
    }
    for ((decimals, line) in listOf(0 to "Send 1500000000000000000 E202FA", 80 to "Send 0." + "0".repeat(61) + "15 E202FA")) {
        val r = signRequest(transfer(DOMAIN_NAME), tokenPolicy(null, decimals), key)
        check("$decimals decimals rendered as in ethers", r is SignResult.Ok && r.lines[0] == line)
    }
    for (decimals in listOf(-1, 81)) {
        check("$decimals decimals refused",
            errors(transfer(DOMAIN_NAME), tokenPolicy(null, decimals)) == listOf("token decimals must be between 0 and 80"))
    }
    println("passed=$passed failed=$failed")
    if (failed > 0) System.exit(1)
}
