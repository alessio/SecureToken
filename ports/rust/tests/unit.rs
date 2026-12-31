//! Unit tests for the helpers, against published reference values.
use k256::ecdsa::{RecoveryId, Signature, SigningKey, VerifyingKey};
use num_bigint::BigUint;
use twofa_authenticator::{checksum_address, device_address, format_units, parse_address, sign_request, Policy};
use serde_json::{json, Value};

#[test]
fn eip55_reference_addresses_round_trip() {
    // Reference examples from EIP-55.
    for s in [
        "0x5aAeb6053F3E94C9b9A09f33669435E7Ef1BeAed",
        "0xfB6916095ca1df60bB79Ce92cE3Ea74c37c5d359",
        "0xdbF03B407c01E7cD3CBea99509d93f8DDDC8C6FB",
        "0xD1220A0cf47c7B9Be7A2E6BA89F429762e7b9aDb",
    ] {
        let bytes = parse_address(s).unwrap_or_else(|| panic!("{s} should parse"));
        assert_eq!(checksum_address(&bytes), s);
    }
}

#[test]
fn mixed_case_with_a_wrong_checksum_is_rejected() {
    // Same address with one letter's case flipped.
    assert!(parse_address("0x5aAeb6053F3E94C9b9A09f33669435E7Ef1BeAEd").is_none());
}

#[test]
fn all_lowercase_and_all_uppercase_are_accepted_without_checksum() {
    assert!(parse_address("0x5aaeb6053f3e94c9b9a09f33669435e7ef1beaed").is_some());
    assert!(parse_address("0x5AAEB6053F3E94C9B9A09F33669435E7EF1BEAED").is_some());
}

#[test]
fn format_units_matches_ethers() {
    let ether = |n: u64| BigUint::from(n) * BigUint::from(10u8).pow(18);
    assert_eq!(format_units(&ether(40), 18), "40.0");
    assert_eq!(format_units(&BigUint::from(1u8), 18), "0.000000000000000001");
    assert_eq!(format_units(&(ether(1) + BigUint::from(500_000_000_000_000_000u64)), 18), "1.5");
    assert_eq!(format_units(&BigUint::from(0u8), 18), "0.0");
}

#[test]
fn iso_timestamps_match_js_to_iso_string() {
    // Unix time 1_800_000_000 is 2027-01-15T08:00:00Z; the summary must render the same string JS does.
    let policy: Policy = serde_json::from_value(json!({
        "now": 1_799_999_500u64,
        "chains": { "1337": { "contracts": ["0x00000000000000000000000000000000000000c0"],
                              "tokens": { "0x00000000000000000000000000000000000000c0": { "symbol": "T2F", "decimals": 18 } } } }
    })).unwrap();
    let req = json!({
        "domain": { "name": "TwoFactorToken", "version": "1", "chainId": 1337,
                    "verifyingContract": "0x00000000000000000000000000000000000000c0" },
        "primaryType": "SecureTransfer",
        "message": { "from": "0x00000000000000000000000000000000000000a1",
                     "to": "0x00000000000000000000000000000000000000b0",
                     "amount": "1", "nonce": "0", "deadline": "1800000000" }
    });
    let key = "0x1111111111111111111111111111111111111111111111111111111111111111";
    let s = sign_request(&req, &policy, key).unwrap();
    assert_eq!(s.lines[3], "Nonce 0, expires at 2027-01-15T08:00:00.000Z");
}

#[test]
fn signatures_are_low_s_and_use_v_27_or_28() {
    let policy = policy();
    let key = "0x1111111111111111111111111111111111111111111111111111111111111111";
    let device = *SigningKey::from_slice(&hex::decode(&key[2..]).unwrap()).unwrap().verifying_key();
    let mut seen = [0u32; 2];
    for i in 0..20u64 {
        let signed = sign_request(&request(i), &policy, key).unwrap();
        let bytes = hex::decode(&signed.signature[2..]).unwrap();
        assert_eq!(bytes.len(), 65);
        assert!(bytes[64] == 27 || bytes[64] == 28);
        let s = BigUint::from_bytes_be(&bytes[32..64]);
        let half_n = BigUint::parse_bytes(b"7FFFFFFFFFFFFFFFFFFFFFFFFFFFFFFF5D576E7357A4501DDFE92F46681B20A0", 16).unwrap();
        assert!(s <= half_n, "s must be in the lower half of the curve order");
        // v must fit the low s: ecrecover would otherwise return another address.
        let digest = hex::decode(&signed.digest[2..]).unwrap();
        let recovered = VerifyingKey::recover_from_prehash(
            &digest,
            &Signature::from_slice(&bytes[..64]).unwrap(),
            RecoveryId::from_byte(bytes[64] - 27).unwrap(),
        ).unwrap();
        assert_eq!(recovered, device, "the signature must recover to the device key");
        seen[usize::from(bytes[64] - 27)] += 1;
    }
    assert!(seen.iter().all(|&n| n > 0), "both values of v must occur: {seen:?}");
}

fn policy() -> Policy {
    serde_json::from_value(json!({
        "now": 1_000u64,
        "chains": { "1337": { "contracts": ["0x00000000000000000000000000000000000000c0"] } }
    })).unwrap()
}

/// A valid request with the given nonce.
fn request(nonce: u64) -> Value {
    json!({
        "domain": { "name": "TwoFactorToken", "version": "1", "chainId": 1337,
                    "verifyingContract": "0x00000000000000000000000000000000000000c0" },
        "primaryType": "SetGuardian",
        "message": { "account": "0x00000000000000000000000000000000000000a1",
                     "newGuardian": "0x00000000000000000000000000000000000000e0",
                     "nonce": nonce.to_string(), "deadline": "2000" }
    })
}

/// The errors for a key that must be refused, from signing and from deriving the address.
fn key_errors(key: &str) -> [String; 2] {
    let signing = sign_request(&request(0), &policy(), key).expect_err("signing must refuse the key");
    assert_eq!(signing.len(), 1);
    [signing[0].clone(), device_address(key).expect_err("the address must refuse the key")]
}

#[test]
fn a_private_key_must_be_32_bytes() {
    // k256 pads a key of 24 to 31 bytes with zeros, which would sign with a key nobody chose (#190).
    for bytes in [0, 1, 23, 24, 31, 33, 64] {
        for error in key_errors(&format!("0x{}", "11".repeat(bytes))) {
            assert_eq!(error, "private key must be 32 bytes", "{bytes} bytes");
        }
    }
    assert!(device_address(&format!("0x{}", "11".repeat(32))).is_ok());
}

#[test]
fn a_malformed_private_key_is_refused_without_quoting_it() {
    let start = "ab".repeat(31);
    // The last two are 64 bytes long: a character of two bytes, and a sign that some parsers accept.
    for tail in ["1z", " 1", "\u{0661}", "+1"] {
        for error in key_errors(&format!("0x{start}{tail}")) {
            assert_eq!(error, "private key is not hex");
        }
    }
    assert_eq!(key_errors(&format!("{start}ab"))[0], "private key must be 0x-prefixed");
    for out_of_range in ["00".repeat(32), "ff".repeat(32)] {
        for error in key_errors(&format!("0x{out_of_range}")) {
            assert_eq!(error, "invalid private key: signature error");
        }
    }
}

#[test]
fn private_key_hex_may_be_in_either_case() {
    let key = |digits: &str| device_address(&format!("0x{}", digits.repeat(32))).unwrap();
    assert_eq!(key("AB"), key("ab"));
    assert_eq!(key("aB"), key("ab"));
}
