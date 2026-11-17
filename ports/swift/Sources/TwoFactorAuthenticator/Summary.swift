import BigInt
import Foundation

/// Equivalent of ethers' formatUnits: "40.0" for exact values, otherwise trailing zeros trimmed.
func formatUnits(_ value: BigUInt, decimals: Int) -> String {
    let base = BigUInt(10).power(decimals)
    let whole = value / base
    let frac = value % base
    if frac == 0 { return "\(whole).0" }
    var fracS = String(frac)
    while fracS.count < decimals { fracS = "0" + fracS }
    while fracS.hasSuffix("0") { fracS.removeLast() }
    return "\(whole).\(fracS)"
}

private let isoFormatter: DateFormatter = {
    let f = DateFormatter()
    f.locale = Locale(identifier: "en_US_POSIX")
    f.timeZone = TimeZone(secondsFromGMT: 0)
    f.dateFormat = "yyyy-MM-dd'T'HH:mm:ss.SSS'Z'"
    return f
}()

/// Same string as JavaScript's Date.toISOString for whole seconds.
func isoUtc(_ seconds: UInt64) -> String {
    isoFormatter.string(from: Date(timeIntervalSince1970: TimeInterval(seconds)))
}

private func addr(_ f: Field?) -> String {
    if case .address(let a)? = f { return checksumAddress(a) }
    return "undefined"
}

private func addrOrNone(_ f: Field?) -> String {
    if case .address(let a)? = f { return isZeroAddress(a) ? "none" : checksumAddress(a) }
    return "undefined"
}

/// Token lookup. Keys are compared case-insensitively.
func tokenFor(_ chain: ChainPolicy, contract: String) -> TokenMeta? {
    let want = contract.lowercased()
    return chain.tokens.first { $0.key.lowercased() == want }?.value
}

/// Human-readable lines computed from the validated fields, never from text in the request.
public func summarize(_ v: Validated, policy: Policy) -> [String]? {
    guard let chain = policy.chains[v.chainKey] else { return nil }
    let f = v.fields
    var lines: [String] = []
    switch v.primaryType {
    case "SecureTransfer":
        let contract = checksumAddress(v.verifyingContract)
        guard case .uint(let amount)? = f["amount"], case .uint(let nonce)? = f["nonce"],
              case .uint(let deadline)? = f["deadline"] else { return nil }
        if let t = tokenFor(chain, contract: contract) {
            lines.append("Send \(formatUnits(amount, decimals: t.decimals)) \(t.symbol)")
        } else {
            lines.append("Send \(amount) base units of an unlisted token (\(contract))")
        }
        lines.append("From \(addr(f["from"]))")
        lines.append("To \(addr(f["to"]))")
        lines.append("Nonce \(nonce), expires at \(isoUtc(UInt64(deadline)))")
    case "Enroll":
        lines.append("Enroll account \(addr(f["account"]))")
        lines.append("Device \(addr(f["authenticator"]))")
        lines.append("Guardian \(addrOrNone(f["guardian"]))")
        lines.append("Backup \(addrOrNone(f["backup"]))")
    case "SetAuthenticator":
        lines.append("Change device for \(addr(f["account"]))")
        if case .address(let a)? = f["newAuthenticator"], isZeroAddress(a) {
            lines.append("New device none (disables 2FA, account becomes Locked)")
        } else {
            lines.append("New device \(addr(f["newAuthenticator"]))")
        }
    case "SetGuardian":
        lines.append("Change guardian for \(addr(f["account"]))")
        lines.append("New guardian \(addrOrNone(f["newGuardian"]))")
    case "SetBackup":
        lines.append("Change backup for \(addr(f["account"]))")
        lines.append("New backup \(addrOrNone(f["newBackup"]))")
    default:
        return nil
    }
    return lines
}
