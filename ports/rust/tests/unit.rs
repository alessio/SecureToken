//! Unit tests for the helpers, against published reference values.
use k256::ecdsa::{RecoveryId, Signature, SigningKey, VerifyingKey};
use num_bigint::BigUint;
use twofa_authenticator::{checksum_address, device_address, format_units, parse_address, sign_request, validate, Policy};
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
    assert_eq!(format_units(&BigUint::from(15u8), 1), "1.5");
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

const KEY: &str = "0x1111111111111111111111111111111111111111111111111111111111111111";

/// A policy for the token on Sepolia, with the given domain name (null for none) and decimals.
/// Its token key is in upper case, because keys are compared without their case.
fn token_policy(name: Value, decimals: u32) -> Policy {
    serde_json::from_value(json!({
        "now": 1_000u64,
        "chains": { "11155111": { "contracts": ["0x2D348C6b6Fbf4c98e18229595761d6c97B97A856"],
            "tokens": { "0x2D348C6B6FBF4C98E18229595761D6C97B97A856": { "name": name, "symbol": "E202FA", "decimals": decimals } } } }
    })).unwrap()
}

fn token_transfer(name: &str) -> Value {
    json!({
        "domain": { "name": name, "version": "1", "chainId": 11155111,
                    "verifyingContract": "0x2D348C6b6Fbf4c98e18229595761d6c97B97A856" },
        "primaryType": "SecureTransfer",
        "message": { "from": "0x00000000000000000000000000000000000000a1",
                     "to": "0x00000000000000000000000000000000000000b0",
                     "amount": "1500000000000000000", "nonce": "3", "deadline": "1600" }
    })
}

#[test]
fn a_token_pinned_with_a_name_is_signed_under_that_name() {
    // The digests and signatures come from the JavaScript core. The second name is not ASCII: EIP-712 hashes UTF-8.
    for (name, digest, signature) in [
        ("E202FA Token", "0xda357a88eea26e2e921b27508b1fd3f74c029d85f0a59ef6d94a9c06d1310424",
         "0x3bc6f5327664097915ce88ab86f2509f3fcc71a96022d92ab18781c0e95cb84e6762b9d3ff0752f0ee06976d54551f9f2fc1ee65da7d433f51575b35ff7a30b31c"),
        ("Jet\u{f3}n 2FA", "0x3d1fd566080962d08e34cd19cf1992c16d34b6373e153c37b4a1fe1937baa92a",
         "0x23017d7c4cb10a7faeceba471429a95d98f56b55aeadaa47e699df52cc06f0f179dd28dfa5f08ccd429e80867e1f474f0a76d50451bc0911a32a291a3b6402871c"),
    ] {
        let signed = sign_request(&token_transfer(name), &token_policy(json!(name), 18), KEY).unwrap();
        assert_eq!(signed.lines[0], "Send 1.5 E202FA");
        assert_eq!(signed.digest, digest);
        assert_eq!(signed.signature, signature);
    }
}

#[test]
fn the_domain_name_comes_from_the_policy_and_never_from_the_request() {
    let errors = |name, policy| validate(&token_transfer(name), &policy).unwrap_err();
    assert_eq!(errors("TwoFactorToken", token_policy(json!("E202FA Token"), 18)), ["domain.name must be E202FA Token"]);
    assert_eq!(errors("E202FA Token", token_policy(Value::Null, 18)), ["domain.name must be TwoFactorToken"]);
    assert!(validate(&token_transfer("TwoFactorToken"), &token_policy(Value::Null, 18)).is_ok());
    // The contract is listed without a token entry, and only another chain pins the name.
    let mut elsewhere = token_policy(json!("E202FA Token"), 18);
    let named = elsewhere.chains["11155111"].clone();
    elsewhere.chains.get_mut("11155111").unwrap().tokens.clear();
    elsewhere.chains.insert("1".to_string(), named);
    assert_eq!(errors("E202FA Token", elsewhere), ["domain.name must be TwoFactorToken"]);
}

#[test]
fn a_policy_that_lists_the_token_twice_is_refused() {
    let mut twice = token_policy(json!("E202FA Token"), 18);
    let tokens = &mut twice.chains.get_mut("11155111").unwrap().tokens;
    let mut plain = tokens.values().next().unwrap().clone();
    plain.name = None;
    tokens.insert("0x2d348c6b6fbf4c98e18229595761d6c97b97a856".to_string(), plain);
    for name in ["TwoFactorToken", "E202FA Token"] {
        assert_eq!(sign_request(&token_transfer(name), &twice, KEY).unwrap_err(), ["the policy lists this token more than once"]);
    }
    // Two equal entries count too, and for every type. One entry on each of two chains does not.
    let mut equal = token_policy(json!("E202FA Token"), 18);
    let chain = equal.chains["11155111"].clone();
    equal.chains.insert("1".to_string(), chain);
    assert!(validate(&token_transfer("E202FA Token"), &equal).is_ok());
    let tokens = &mut equal.chains.get_mut("11155111").unwrap().tokens;
    let same = tokens.values().next().unwrap().clone();
    tokens.insert("0x2d348c6b6fbf4c98e18229595761d6c97b97a856".to_string(), same);
    for primary_type in ["SecureTransfer", "Enroll"] {
        let mut request = token_transfer("E202FA Token");
        request["primaryType"] = json!(primary_type);
        assert_eq!(validate(&request, &equal).err().unwrap()[0], "the policy lists this token more than once");
    }
}

#[test]
fn a_number_has_at_most_the_78_digits_of_the_largest_uint256() {
    let errors = |amount: &str| {
        let mut request = token_transfer("TwoFactorToken");
        request["message"]["amount"] = json!(amount);
        validate(&request, &token_policy(Value::Null, 18)).err().unwrap_or_default()
    };
    let refused = ["amount must be a non-negative integer below 2^256"];
    let limit = BigUint::from(1u8) << 256u32;
    assert!(errors(&(&limit - 1u8).to_string()).is_empty());
    assert_eq!(errors(&limit.to_string()), refused);
    // Converting these digits takes many times as long as the limit here (#207).
    let start = std::time::Instant::now();
    assert_eq!(errors(&"9".repeat(2_000_000)), refused);
    assert!(start.elapsed() < std::time::Duration::from_secs(2), "took {:?}", start.elapsed());
}

#[test]
fn an_error_does_not_quote_an_array_or_an_object() {
    for nested in [json!(["SecureTransfer"]), json!({ "a": 1 })] {
        let mut by_type = token_transfer("TwoFactorToken");
        by_type["primaryType"] = nested.clone();
        assert_eq!(validate(&by_type, &token_policy(Value::Null, 18)).unwrap_err()[0], "unknown primaryType: (not a string or number)");
        let mut by_chain = token_transfer("TwoFactorToken");
        by_chain["domain"]["chainId"] = nested;
        assert_eq!(validate(&by_chain, &token_policy(Value::Null, 18)).unwrap_err()[0], "chainId (not a string or number) is not on the allowlist");
    }
}

#[test]
fn token_decimals_are_limited_to_80_as_in_ethers() {
    let sign = |decimals| sign_request(&token_transfer("TwoFactorToken"), &token_policy(Value::Null, decimals), KEY);
    assert_eq!(sign(0).unwrap().lines[0], "Send 1500000000000000000 E202FA");
    assert_eq!(sign(80).unwrap().lines[0], format!("Send 0.{}15 E202FA", "0".repeat(61)));
    assert_eq!(sign(81).unwrap_err(), ["token decimals must be between 0 and 80"]);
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
