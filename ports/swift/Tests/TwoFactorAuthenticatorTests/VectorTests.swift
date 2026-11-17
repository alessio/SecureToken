import XCTest
@testable import TwoFactorAuthenticator

/// Cross-implementation check against the shared vectors file. Requires the repository layout:
/// ports/swift and packages/authenticator-core under the same repository root.
final class VectorTests: XCTestCase {
    private func loadVectors() throws -> [String: Any] {
        let here = URL(fileURLWithPath: #filePath)
        let path = here.deletingLastPathComponent()      // .../Tests/TwoFactorAuthenticatorTests
            .deletingLastPathComponent()                 // .../Tests
            .deletingLastPathComponent()                 // .../swift
            .deletingLastPathComponent()                 // .../ports
            .deletingLastPathComponent()                 // repository root
            .appendingPathComponent("packages/authenticator-core/vectors/vectors.json")
        let data = try Data(contentsOf: path)
        return try JSONSerialization.jsonObject(with: data) as! [String: Any]
    }

    private func policy(from raw: [String: Any]) -> Policy {
        let now = (raw["now"] as! NSNumber).uint64Value
        var chains: [String: ChainPolicy] = [:]
        for (key, value) in raw["chains"] as! [String: Any] {
            let c = value as! [String: Any]
            let contracts = c["contracts"] as! [String]
            var tokens: [String: TokenMeta] = [:]
            if let t = c["tokens"] as? [String: [String: Any]] {
                for (addr, meta) in t {
                    tokens[addr] = TokenMeta(symbol: meta["symbol"] as! String,
                                             decimals: (meta["decimals"] as! NSNumber).intValue)
                }
            }
            chains[key] = ChainPolicy(contracts: contracts, tokens: tokens)
        }
        return Policy(now: now, chains: chains)
    }

    func testPositiveVectors() throws {
        let v = try loadVectors()
        let p = policy(from: v["policy"] as! [String: Any])
        let key = v["deviceKey"] as! String
        for c in v["positive"] as! [[String: Any]] {
            let id = c["id"] as! String
            switch signRequest(c["request"], policy: p, privateKeyHex: key) {
            case .err(let e): XCTFail("\(id) should validate: \(e)")
            case .ok(let lines, let digest, let signature):
                XCTAssertEqual(digest, c["digest"] as? String, "\(id) digest")
                XCTAssertEqual(lines, c["summary"] as? [String], "\(id) summary")
                XCTAssertEqual(signature, c["signature"] as? String, "\(id) signature")
            }
        }
    }

    func testNegativeVectors() throws {
        let v = try loadVectors()
        let p = policy(from: v["policy"] as! [String: Any])
        for c in v["negative"] as! [[String: Any]] {
            let id = c["id"] as! String
            let expect = c["expectedError"] as! String
            switch validate(c["request"], policy: p) {
            case .ok: XCTFail("\(id) should be rejected")
            case .err(let errors):
                XCTAssertTrue(errors.contains { $0.contains(expect) }, "\(id): \(errors)")
            }
        }
    }

    func testDeviceAddress() throws {
        let v = try loadVectors()
        let addr = try deviceAddress(privateKeyHex: v["deviceKey"] as! String)
        XCTAssertEqual(addr, v["deviceAddress"] as? String)
    }
}
