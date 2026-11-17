import BigInt
import Foundation

/// Largest uint256 value.
let uint256Max: BigUInt = (BigUInt(1) << 256) - BigUInt(1)
/// JavaScript's Number.MAX_SAFE_INTEGER. Larger JSON numbers are rejected, as in the other cores.
let maxSafeInteger: BigUInt = (BigUInt(1) << 53) - BigUInt(1)

/// Accepts a safe integer or a canonical decimal string. Booleans are rejected.
func parseUint(_ v: Any?) -> BigUInt? {
    guard let v = v else { return nil }
    if let s = v as? String {
        let leadingOk = s.first.map { ("1"..."9").contains($0) } ?? false
        let canonical = s == "0" || (leadingOk && s.allSatisfy { $0.isNumber && $0.isASCII })
        guard canonical, let n = BigUInt(s, radix: 10), n <= uint256Max else { return nil }
        return n
    }
    if let num = v as? NSNumber {
        if CFGetTypeID(num) == CFBooleanGetTypeID() { return nil }
        let d = num.doubleValue
        guard d >= 0, d == d.rounded(.down), d <= Double(maxSafeInteger) else { return nil }
        return BigUInt(UInt64(d))
    }
    return nil
}

/// Parse a message for a known primary type. Returns the typed fields and any errors.
func parseMessage(_ primaryType: String, _ message: Any?) -> (fields: [String: Field], errors: [String]) {
    var errors: [String] = []
    var fields: [String: Field] = [:]
    guard let types = fieldTypes(primaryType) else { return ([:], ["unknown primaryType"]) }
    guard let obj = message as? [String: Any] else { return ([:], ["missing message"]) }
    let expected = types.map { $0.name }.sorted().joined(separator: ",")
    let got = obj.keys.sorted().joined(separator: ",")
    if expected != got { errors.append("message fields must be exactly \(expected) (got \(got))") }
    for (name, type) in types {
        let v = obj[name]
        if type == "address" {
            if let s = v as? String, let a = parseAddress(s) { fields[name] = .address(a) }
            else { errors.append("\(name) is not an address") }
        } else {
            if let n = parseUint(v) { fields[name] = .uint(n) }
            else { errors.append("\(name) must be a non-negative integer below 2^256") }
        }
    }
    return (fields, errors)
}

/// Validate a request against the policy, as the other cores do.
public func validate(_ request: Any?, policy: Policy) -> ValidationResult {
    var errors: [String] = []
    guard let obj = request as? [String: Any] else { return .err(["request is not an object"]) }

    let primaryType = (obj["primaryType"] as? String) ?? ""
    if fieldTypes(primaryType) == nil {
        errors.append("unknown primaryType: \(String(describing: obj["primaryType"] ?? "undefined"))")
    }

    // Domain: exact field set, pinned name and version, chain and contract on the allowlist.
    var chainKey = ""
    var verifying: [UInt8]? = nil
    if let domain = obj["domain"] as? [String: Any] {
        let keys = domain.keys.sorted().joined(separator: ",")
        if keys != "chainId,name,verifyingContract,version" {
            errors.append("domain fields must be exactly name, version, chainId, verifyingContract (got \(keys))")
        }
        if (domain["name"] as? String) != domainName { errors.append("domain.name must be \(domainName)") }
        if (domain["version"] as? String) != domainVersion { errors.append("domain.version must be \(domainVersion)") }
        let chain = parseUint(domain["chainId"]).map { String($0) }
        let policyChain = chain.flatMap { policy.chains[$0] }
        if let c = chain, policyChain != nil { chainKey = c }
        else { errors.append("chainId \(String(describing: domain["chainId"] ?? "undefined")) is not on the allowlist") }
        if let s = domain["verifyingContract"] as? String { verifying = parseAddress(s) }
        let allowed = policyChain?.contracts.compactMap { parseAddress($0) }.contains { $0 == verifying } ?? false
        if verifying == nil || !allowed {
            errors.append("verifyingContract is not on the allowlist for this chain")
        }
    } else {
        errors.append("missing domain")
    }

    // Message: exact fields and types for the declared type.
    let parsed: (fields: [String: Field], errors: [String])
    if let m = obj["message"] { parsed = parseMessage(primaryType, m) }
    else { parsed = ([:], ["missing message"]) }
    errors.append(contentsOf: parsed.errors)

    // Time window.
    if let max = maxValidity(primaryType), case .uint(let deadline)? = parsed.fields["deadline"] {
        let now = BigUInt(policy.now)
        if deadline <= now {
            errors.append("deadline has passed")
        } else if deadline > now + BigUInt(max) {
            errors.append("deadline is more than \(max) seconds away for \(primaryType)")
        }
    }

    if errors.isEmpty, let v = verifying {
        return .ok(Validated(primaryType: primaryType, chainKey: chainKey, verifyingContract: v, fields: parsed.fields))
    }
    return .err(errors)
}
