import BigInt

/// Parse a 0x-prefixed 32-byte private key. Returns nil if malformed or out of range.
func parsePrivateKey(_ hex: String) -> [UInt8]? {
    guard hex.hasPrefix("0x"), hex.count == 66, let bytes = bytesOf(hex: String(hex.dropFirst(2))) else { return nil }
    let d = BigUInt(Data(bytes))
    return d > 0 && d < secp256k1Order ? bytes : nil
}

/// secp256k1 group order.
let secp256k1Order = BigUInt("FFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141", radix: 16)!

/// Device address (EIP-55) of a private key.
public func deviceAddress(privateKeyHex: String) throws -> String? {
    guard let key = parsePrivateKey(privateKeyHex) else { return nil }
    let pub = try Secp256k1Signer.uncompressedPublicKey(privateKey: key)
    return checksumAddress(Array(keccak256(Array(pub.dropFirst())).suffix(20)))
}

/// Validate, render, and sign. Call only after the user has seen the lines and approved on the device.
/// Key storage, the biometric gate, and zeroisation belong to the app's platform layer.
public func signRequest(_ request: Any?, policy: Policy, privateKeyHex: String) -> SignResult {
    let validated: Validated
    switch validate(request, policy: policy) {
    case .err(let errors): return .err(errors)
    case .ok(let v): validated = v
    }
    guard let key = parsePrivateKey(privateKeyHex) else { return .err(["invalid private key"]) }
    guard let lines = summarize(validated, policy: policy) else { return .err(["summary failed"]) }
    let dig = digest(validated)
    do {
        let (r, s, recid) = try Secp256k1Signer.signRecoverable(digest: dig, privateKey: key)
        let sig = r + s + [27 + recid]
        return .ok(lines: lines, digest: "0x" + hexOf(dig), signature: "0x" + hexOf(sig))
    } catch {
        return .err(["signing failed: \(error)"])
    }
}
