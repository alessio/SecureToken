import CryptoSwift

/// Parse a 0x-prefixed address. Mixed case must carry a valid EIP-55 checksum.
public func parseAddress(_ s: String) -> [UInt8]? {
    guard s.hasPrefix("0x") else { return nil }
    let h = String(s.dropFirst(2))
    guard h.count == 40, h.allSatisfy({ $0.isHexDigit }) else { return nil }
    let hasUpper = h.contains(where: { $0 >= "A" && $0 <= "F" })
    let hasLower = h.contains(where: { $0 >= "a" && $0 <= "f" })
    guard let bytes = bytesOf(hex: h.lowercased()) else { return nil }
    if hasUpper && hasLower && String(checksumAddress(bytes).dropFirst(2)) != h { return nil }
    return bytes
}

/// EIP-55 checksummed rendering of 20 address bytes.
public func checksumAddress(_ addr: [UInt8]) -> String {
    let lower = hexOf(addr)
    let hash = keccak256(Array(lower.utf8))
    var out = "0x"
    for (i, ch) in lower.enumerated() {
        let byte = hash[i / 2]
        let nibble = i % 2 == 0 ? byte >> 4 : byte & 0x0f
        if ch >= "a" && ch <= "f" && nibble >= 8 {
            out.append(Character(ch.uppercased()))
        } else {
            out.append(ch)
        }
    }
    return out
}

func isZeroAddress(_ addr: [UInt8]) -> Bool { addr.allSatisfy { $0 == 0 } }
