import BigInt

public let domainName = "TwoFactorToken"
public let domainVersion = "1"

/// Field order and types. Must match the contract's typehash strings exactly.
public func fieldTypes(_ primaryType: String) -> [(name: String, type: String)]? {
    switch primaryType {
    case "Enroll":
        return [("account", "address"), ("authenticator", "address"), ("guardian", "address"),
                ("backup", "address"), ("nonce", "uint256"), ("deadline", "uint256")]
    case "SecureTransfer":
        return [("from", "address"), ("to", "address"), ("amount", "uint256"),
                ("nonce", "uint256"), ("deadline", "uint256")]
    case "SetAuthenticator":
        return [("account", "address"), ("newAuthenticator", "address"), ("nonce", "uint256"), ("deadline", "uint256")]
    case "SetGuardian":
        return [("account", "address"), ("newGuardian", "address"), ("nonce", "uint256"), ("deadline", "uint256")]
    case "SetBackup":
        return [("account", "address"), ("newBackup", "address"), ("nonce", "uint256"), ("deadline", "uint256")]
    default:
        return nil
    }
}

/// Longest validity window in seconds for each type.
public func maxValidity(_ primaryType: String) -> UInt64? {
    switch primaryType {
    case "SecureTransfer": return 900
    case "Enroll", "SetAuthenticator", "SetGuardian", "SetBackup": return 3600
    default: return nil
    }
}

private func typeString(_ primaryType: String) -> String {
    let args = fieldTypes(primaryType)!.map { "\($0.type) \($0.name)" }.joined(separator: ",")
    return "\(primaryType)(\(args))"
}

/// EIP-712 digest. Equal to the contract's `_hashTypedDataV4(structHash)` for the same fields.
public func digest(_ v: Validated) -> [UInt8] {
    let domainType = keccak256(Array("EIP712Domain(string name,string version,uint256 chainId,address verifyingContract)".utf8))
    let chainId = BigUInt(v.chainKey, radix: 10) ?? BigUInt(0)
    let domainSeparator = keccak256(
        domainType,
        keccak256(Array(domainName.utf8)),
        keccak256(Array(domainVersion.utf8)),
        fixedBytes(chainId, size: 32),
        fixedBytes(BigUInt(Data(v.verifyingContract)), size: 32))

    var parts: [[UInt8]] = [keccak256(Array(typeString(v.primaryType).utf8))]
    for field in fieldTypes(v.primaryType)! {
        switch v.fields[field.name]! {
        case .address(let a): parts.append(fixedBytes(BigUInt(Data(a)), size: 32))
        case .uint(let n): parts.append(fixedBytes(n, size: 32))
        }
    }
    let structHash = keccak256(parts.reduce(into: [UInt8]()) { $0.append(contentsOf: $1) })
    return keccak256([0x19, 0x01], domainSeparator, structHash)
}
