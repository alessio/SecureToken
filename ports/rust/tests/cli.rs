//! The command-line front end: what it prints, and that the key is never in it.
use std::io::Write;
use std::process::{Command, Stdio};

use serde_json::{json, Value};

/// Runs `twofa` on `input`. Returns its exit code, stdout and stderr.
fn run(input: &str) -> (Option<i32>, String, String) {
    let mut twofa = Command::new(env!("CARGO_BIN_EXE_twofa"))
        .stdin(Stdio::piped()).stdout(Stdio::piped()).stderr(Stdio::piped()).spawn().unwrap();
    twofa.stdin.take().unwrap().write_all(input.as_bytes()).unwrap();
    let output = twofa.wait_with_output().unwrap();
    (output.status.code(), String::from_utf8(output.stdout).unwrap(), String::from_utf8(output.stderr).unwrap())
}

/// Runs `twofa` on `input`, which it must refuse with exit code 2. Returns stderr; stdout must be empty.
fn refused(input: &str) -> String {
    let (code, stdout, stderr) = run(input);
    assert_eq!(code, Some(2), "{input}");
    assert_eq!(stdout, "", "{input}");
    stderr
}

/// Runs `twofa` on the request of a shared vector. Returns its exit code and output; stderr must be empty.
fn run_vector(vectors: &Value, case: &Value) -> (Option<i32>, Value) {
    let input = json!({ "request": case["request"], "policy": vectors["policy"], "deviceKey": vectors["deviceKey"] });
    let (code, stdout, stderr) = run(&input.to_string());
    assert_eq!(stderr, "");
    (code, serde_json::from_str(&stdout).unwrap())
}

#[test]
fn a_signed_and_a_refused_request_print_only_the_result() {
    // Resolved at run time, as in tests/vectors.rs.
    let root = std::env::var("CARGO_MANIFEST_DIR").expect("set by cargo test");
    let text = std::fs::read_to_string(format!("{root}/../../packages/authenticator-core/vectors/vectors.json")).unwrap();
    let vectors: Value = serde_json::from_str(&text).unwrap();
    let signed = &vectors["positive"][0];
    assert_eq!(run_vector(&vectors, signed), (Some(0),
        json!({ "ok": true, "lines": signed["summary"], "digest": signed["digest"], "signature": signed["signature"] })));
    let expired = vectors["negative"].as_array().unwrap().iter().find(|c| c["id"] == "reject-expired").unwrap();
    assert_eq!(run_vector(&vectors, expired), (Some(1), json!({ "ok": false, "errors": ["deadline has passed"] })));
}

#[test]
fn bad_input_is_refused_without_quoting_the_key() {
    // Public test keys: one in hex, and the same one as a plain decimal number.
    let hex = r#""0x6370fd033278c143179d81c5526140625662b8daa446c22ee2d73db3707e620c""#;
    let decimal = "44978605109019419788297459852886869751109716295901564267078544807445753913868";
    for key in [hex, decimal] {
        let policy = r#"{"now":1,"chains":{}}"#;
        for input in [
            key.to_string(),
            format!(r#"{{"request":{{}},"policy":{key},"deviceKey":"0x"}}"#),
            format!(r#"{{"request":{{}},"policy":{{"now":{key},"chains":{{}}}},"deviceKey":"0x"}}"#),
            format!(r#"{{"request":{{}},"policy":{policy},"devicekey":{key}}}"#),
            format!(r#"{{"request":{{}},"policy":{policy},"deviceKey":[{key}]}}"#),
            format!(r#"{{"request":{{}},"policy":{policy},"deviceKey":{key}"#),
        ] {
            let error = refused(&input);
            for part in key.trim_matches('"').as_bytes().windows(4) {
                let part = std::str::from_utf8(part).unwrap();
                assert!(!error.contains(part), "the error quotes the key: {error}");
            }
        }
    }
}

#[test]
fn bad_input_is_named_by_its_kind_and_place() {
    assert_eq!(refused("{\n  nonsense"), "bad input: Syntax error at line 2 column 3\n");
    assert_eq!(refused(r#"{"request":{}"#), "bad input: Eof error at line 1 column 13\n");
    assert_eq!(refused(r#"{"request":{}}"#), "bad input: Data error at line 1 column 14\n");
}
