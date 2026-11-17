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
    val ether = BigInteger.TEN.pow(18)
    check("formatUnits 40", formatUnits(ether.multiply(BigInteger.valueOf(40)), 18) == "40.0")
    check("formatUnits 1 wei", formatUnits(BigInteger.ONE, 18) == "0.000000000000000001")
    check("formatUnits 1.5", formatUnits(ether.add(BigInteger.valueOf(500_000_000_000_000_000L)), 18) == "1.5")
    check("formatUnits 0", formatUnits(BigInteger.ZERO, 18) == "0.0")
    check("isoUtc", isoUtc(1_800_000_000L) == "2027-01-15T08:00:00.000Z")
    val sig = signRequest(mapOf("domain" to mapOf("name" to DOMAIN_NAME, "version" to DOMAIN_VERSION,
        "chainId" to 1337, "verifyingContract" to "0x00000000000000000000000000000000000000c0"),
        "primaryType" to "SetGuardian", "message" to mapOf("account" to "0x00000000000000000000000000000000000000a1",
        "newGuardian" to "0x00000000000000000000000000000000000000e0", "nonce" to "0", "deadline" to "2000")),
        Policy(1000L, mapOf("1337" to ChainPolicy(listOf("0x00000000000000000000000000000000000000c0"), emptyMap()))), key)
    check("signature is 65 bytes with v 27/28", sig is SignResult.Ok && sig.signature.length == 132 &&
        (sig.signature.substring(130) == "1b" || sig.signature.substring(130) == "1c"))
    println("passed=$passed failed=$failed")
    if (failed > 0) System.exit(1)
}
