import BigInt
import CryptoSwift

/// Keccak-256 (Ethereum's hash, not NIST SHA3-256).
func keccak256(_ parts: [UInt8]...) -> [UInt8] {
    var all: [UInt8] = []
    for p in parts { all.append(contentsOf: p) }
    return SHA3(variant: .keccak256).calculate(for: all)
}

/// Big-endian bytes, left-padded to `size`.
func fixedBytes(_ value: BigUInt, size: Int) -> [UInt8] {
    var raw = value.serialize().bytes
    precondition(raw.count <= size, "value does not fit")
    if raw.count < size { raw = [UInt8](repeating: 0, count: size - raw.count) + raw }
    return raw
}

func hexOf(_ bytes: [UInt8]) -> String {
    bytes.map { String(format: "%02x", $0) }.joined()
}

func bytesOf(hex: String) -> [UInt8]? {
    guard hex.count % 2 == 0 else { return nil }
    var out: [UInt8] = []
    var i = hex.startIndex
    while i < hex.endIndex {
        let j = hex.index(i, offsetBy: 2)
        guard let b = UInt8(hex[i..<j], radix: 16) else { return nil }
        out.append(b)
        i = j
    }
    return out
}
