import XCTest
@testable import TwoFactorAuthenticator

/// Unit checks with the same published reference values as the Rust and Kotlin tests.
final class HelperTests: XCTestCase {
    func testEIP55ReferenceAddresses() {
        for s in ["0x5aAeb6053F3E94C9b9A09f33669435E7Ef1BeAed", "0xfB6916095ca1df60bB79Ce92cE3Ea74c37c5d359",
                  "0xdbF03B407c01E7cD3CBea99509d93f8DDDC8C6FB", "0xD1220A0cf47c7B9Be7A2E6BA89F429762e7b9aDb"] {
            XCTAssertEqual(parseAddress(s).map(checksumAddress), s)
        }
    }

    func testMixedCaseWithWrongChecksumIsRejected() {
        XCTAssertNil(parseAddress("0x5aAeb6053F3E94C9b9A09f33669435E7Ef1BeAEd"))
    }

    func testFormatUnits() {
        let ether = BigUInt(10).power(18)
        XCTAssertEqual(formatUnits(ether * 40, decimals: 18), "40.0")
        XCTAssertEqual(formatUnits(BigUInt(1), decimals: 18), "0.000000000000000001")
        XCTAssertEqual(formatUnits(ether + BigUInt(500_000_000_000_000_000), decimals: 18), "1.5")
        XCTAssertEqual(formatUnits(BigUInt(0), decimals: 18), "0.0")
    }

    func testIsoTimestamp() {
        XCTAssertEqual(isoUtc(1_800_000_000), "2027-01-15T08:00:00.000Z")
    }
}
