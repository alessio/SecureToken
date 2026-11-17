//! Command-line front end. Reads one JSON object from stdin: {"request": ..., "policy": ..., "deviceKey": "0x..."}.
//! Prints the summary, digest, and signature as JSON, or the validation errors with exit code 1.
use std::io::Read;

use serde::Deserialize;
use serde_json::{json, Value};
use twofa_authenticator::{sign_request, Policy};

#[derive(Deserialize)]
struct Input {
    request: Value,
    policy: Policy,
    #[serde(rename = "deviceKey")]
    device_key: String,
}

fn main() {
    let mut buf = String::new();
    if std::io::stdin().read_to_string(&mut buf).is_err() {
        eprintln!("could not read stdin");
        std::process::exit(2);
    }
    let input: Input = match serde_json::from_str(&buf) {
        Ok(i) => i,
        Err(e) => {
            eprintln!("bad input: {e}");
            std::process::exit(2);
        }
    };
    match sign_request(&input.request, &input.policy, &input.device_key) {
        Ok(s) => println!(
            "{}",
            json!({ "ok": true, "lines": s.lines, "digest": s.digest, "signature": s.signature })
        ),
        Err(errors) => {
            println!("{}", json!({ "ok": false, "errors": errors }));
            std::process::exit(1);
        }
    }
}
