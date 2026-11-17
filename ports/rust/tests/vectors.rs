//! Cross-implementation check: the Rust core must reproduce every vector the JavaScript core generated.
use serde_json::Value;
use twofa_authenticator::{device_address, sign_request, validate, Policy};

fn load() -> Value {
    // Resolved at run time: cargo sets CARGO_MANIFEST_DIR for each test process.
    let root = std::env::var("CARGO_MANIFEST_DIR").expect("set by cargo test");
    let path = format!("{root}/../../packages/authenticator-core/vectors/vectors.json");
    let text = std::fs::read_to_string(path).expect("vectors.json present (run from the package layout)");
    serde_json::from_str(&text).expect("valid JSON")
}

#[test]
fn positive_vectors_match_digest_summary_and_signature() {
    let v = load();
    let policy: Policy = serde_json::from_value(v["policy"].clone()).expect("policy");
    let key = v["deviceKey"].as_str().expect("deviceKey");
    let cases = v["positive"].as_array().expect("positive");
    assert!(!cases.is_empty());
    for c in cases {
        let id = c["id"].as_str().unwrap();
        let out = sign_request(&c["request"], &policy, key)
            .unwrap_or_else(|e| panic!("{id}: should validate, got {e:?}"));
        assert_eq!(out.digest, c["digest"].as_str().unwrap(), "{id}: digest");
        let want: Vec<String> = c["summary"].as_array().unwrap().iter().map(|s| s.as_str().unwrap().to_string()).collect();
        assert_eq!(out.lines, want, "{id}: summary");
        assert_eq!(out.signature, c["signature"].as_str().unwrap(), "{id}: signature");
    }
}

#[test]
fn negative_vectors_are_rejected_with_the_expected_error() {
    let v = load();
    let policy: Policy = serde_json::from_value(v["policy"].clone()).expect("policy");
    for c in v["negative"].as_array().unwrap() {
        let id = c["id"].as_str().unwrap();
        let expect = c["expectedError"].as_str().unwrap();
        match validate(&c["request"], &policy) {
            Ok(_) => panic!("{id}: should be rejected"),
            Err(errors) => assert!(
                errors.iter().any(|e| e.contains(expect)),
                "{id}: expected \"{expect}\", got {errors:?}"
            ),
        }
    }
}

#[test]
fn device_address_matches_the_vector_file() {
    let v = load();
    let addr = device_address(v["deviceKey"].as_str().unwrap()).unwrap();
    assert_eq!(addr, v["deviceAddress"].as_str().unwrap());
}
