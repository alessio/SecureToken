package com.twofa.authenticator

/**
 * Validate, render, and sign. Call only after the user has seen the lines and approved on the device.
 * The key handling (Keystore or Keychain, biometric gate, zeroisation) belongs to the platform layer.
 */
fun signRequest(request: Any?, policy: Policy, privateKeyHex: String): SignResult {
    val result = validate(request, policy)
    if (result is ValidationResult.Err) return SignResult.Err(result.errors)
    val v = (result as ValidationResult.Ok).validated
    val d = parsePrivateKey(privateKeyHex) ?: return SignResult.Err(listOf("invalid private key"))
    val lines = try {
        summarize(v, policy)
    } catch (e: IllegalArgumentException) {
        return SignResult.Err(listOf(e.message ?: "cannot render the request"))
    }
    val dig = digest(v)
    return SignResult.Ok(lines, "0x" + hexOf(dig), signPrehash(d, dig))
}
