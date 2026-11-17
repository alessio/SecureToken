import Foundation
import P256K

/// The only file that touches the secp256k1 library. Its API names are written against the
/// GigaBitcoin/secp256k1.swift library and are NOT COMPILED here. Verify each call against the pinned
/// release, then run the shared vectors: a wrong prehash handling shows up as a digest or signature mismatch.
enum Secp256k1Signer {
    /// 65-byte uncompressed public key for a 32-byte private key.
    static func uncompressedPublicKey(privateKey: [UInt8]) throws -> [UInt8] {
        let key = try P256K.Recovery.PrivateKey(dataRepresentation: Data(privateKey), format: .compressed)
        return Array(key.publicKey.uncompressedRepresentation)
    }

    /// Sign a 32-byte prehashed digest. Returns r (32), s (32), and recovery id (0 or 1).
    /// libsecp256k1 always produces low-S signatures, so no normalisation is applied here.
    static func signRecoverable(digest: [UInt8], privateKey: [UInt8]) throws -> (r: [UInt8], s: [UInt8], recid: UInt8) {
        let key = try P256K.Recovery.PrivateKey(dataRepresentation: Data(privateKey), format: .compressed)
        let sig = try key.signature(for: PrehashedDigest(digest))
        let (compact, recid) = try sig.compactRepresentation
        let bytes = Array(compact)
        return (Array(bytes[0..<32]), Array(bytes[32..<64]), UInt8(recid))
    }
}

/// A 32-byte prehash wrapper. The library must sign these bytes as-is, not hash them again.
struct PrehashedDigest: Digest {
    let bytes: [UInt8]
    init(_ bytes: [UInt8]) { self.bytes = bytes }
    static var byteCount: Int { 32 }
    func withUnsafeBytes<R>(_ body: (UnsafeRawBufferPointer) throws -> R) rethrows -> R {
        try bytes.withUnsafeBytes(body)
    }
}
