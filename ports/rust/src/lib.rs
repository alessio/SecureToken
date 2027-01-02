//! Rust reference implementation of the TwoFactorToken authenticator signing core.
//!
//! It mirrors the JavaScript core (`packages/authenticator-core/src/core.mjs`) function for function, and it must
//! reproduce `packages/authenticator-core/vectors/vectors.json` byte for byte: the same validation rules, the same
//! summary lines, the same EIP-712 digest, and the same signature.
//!
//! Scope: validation, summary rendering, EIP-712 hashing, signing, and device address derivation.
//! Key storage, biometric gating, and key zeroisation belong to the platform layer (see
//! `docs/mobile_authenticator_design.md`). The `k256` crate does not guarantee zeroisation of
//! intermediate values, and this crate does not claim it.

use std::collections::{BTreeMap, BTreeSet};

use k256::ecdsa::{RecoveryId, Signature, SigningKey};
use num_bigint::BigUint;
use serde::Deserialize;
use serde_json::Value;
use sha3::{Digest, Keccak256};

/// The EIP-712 domain name of a token that the policy gives no name.
pub const DOMAIN_NAME: &str = "TwoFactorToken";
pub const DOMAIN_VERSION: &str = "1";

/// Largest value the contract's uint256 fields accept.
fn uint256_max() -> BigUint {
    (BigUint::from(1u8) << 256u32) - BigUint::from(1u8)
}

/// Decimal digits of the largest uint256.
const MAX_DIGITS: usize = 78;

/// JavaScript's Number.MAX_SAFE_INTEGER. Larger JSON numbers are rejected, as in the JS core.
const MAX_SAFE_INTEGER: u64 = (1u64 << 53) - 1;

// ---------- policy ----------

#[derive(Debug, Clone, Deserialize)]
pub struct Policy {
    /// Current time in seconds since the epoch.
    pub now: u64,
    /// Allowlist keyed by the decimal chain id.
    pub chains: BTreeMap<String, ChainPolicy>,
}

#[derive(Debug, Clone, Deserialize)]
pub struct ChainPolicy {
    pub contracts: Vec<String>,
    #[serde(default)]
    pub tokens: BTreeMap<String, TokenMeta>,
}

#[derive(Debug, Clone, Deserialize)]
pub struct TokenMeta {
    /// The token's EIP-712 domain name; DOMAIN_NAME if absent. It comes only from the policy, never from a request.
    #[serde(default)]
    pub name: Option<String>,
    pub symbol: String,
    pub decimals: u32,
}

// ---------- schema ----------

/// Field order and types: must match the contract's `*_TYPEHASH` strings exactly.
pub fn field_types(primary_type: &str) -> Option<&'static [(&'static str, &'static str)]> {
    match primary_type {
        "Enroll" => Some(&[
            ("account", "address"),
            ("authenticator", "address"),
            ("guardian", "address"),
            ("backup", "address"),
            ("nonce", "uint256"),
            ("deadline", "uint256"),
        ]),
        "SecureTransfer" => Some(&[
            ("from", "address"),
            ("to", "address"),
            ("amount", "uint256"),
            ("nonce", "uint256"),
            ("deadline", "uint256"),
        ]),
        "SetAuthenticator" => Some(&[
            ("account", "address"),
            ("newAuthenticator", "address"),
            ("nonce", "uint256"),
            ("deadline", "uint256"),
        ]),
        "SetGuardian" => Some(&[
            ("account", "address"),
            ("newGuardian", "address"),
            ("nonce", "uint256"),
            ("deadline", "uint256"),
        ]),
        "SetBackup" => Some(&[
            ("account", "address"),
            ("newBackup", "address"),
            ("nonce", "uint256"),
            ("deadline", "uint256"),
        ]),
        _ => None,
    }
}

/// Longest time a request may stay valid, in seconds.
pub fn max_validity(primary_type: &str) -> Option<u64> {
    match primary_type {
        "SecureTransfer" => Some(900),
        "Enroll" | "SetAuthenticator" | "SetGuardian" | "SetBackup" => Some(3600),
        _ => None,
    }
}

/// EIP-712 type string for each primary type.
fn type_string(primary_type: &str) -> String {
    let fields = field_types(primary_type).expect("known type");
    let args: Vec<String> = fields.iter().map(|(n, t)| format!("{t} {n}")).collect();
    format!("{primary_type}({})", args.join(","))
}

// ---------- values ----------

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Field {
    Address([u8; 20]),
    Uint(BigUint),
}

impl Field {
    fn as_uint(&self) -> Option<&BigUint> {
        match self {
            Field::Uint(n) => Some(n),
            _ => None,
        }
    }
    fn as_address(&self) -> Option<&[u8; 20]> {
        match self {
            Field::Address(a) => Some(a),
            _ => None,
        }
    }
}

/// A request that passed validation.
#[derive(Debug, Clone)]
pub struct Validated {
    pub primary_type: String,
    /// Decimal chain id, the allowlist key.
    pub chain_key: String,
    /// The domain name that the policy pins for the token.
    pub domain_name: String,
    pub verifying_contract: [u8; 20],
    pub fields: BTreeMap<String, Field>,
}

// ---------- address helpers ----------

/// Parse a 0x-prefixed address. A mixed-case address must carry a valid EIP-55 checksum.
pub fn parse_address(s: &str) -> Option<[u8; 20]> {
    let h = s.strip_prefix("0x")?;
    if h.len() != 40 || !h.bytes().all(|c| c.is_ascii_hexdigit()) {
        return None;
    }
    let has_upper = h.bytes().any(|c| c.is_ascii_uppercase());
    let has_lower = h.bytes().any(|c| c.is_ascii_lowercase());
    let bytes = hex::decode(h.to_ascii_lowercase()).ok()?;
    let mut out = [0u8; 20];
    out.copy_from_slice(&bytes);
    if has_upper && has_lower && checksum_address(&out)[2..] != *h {
        return None;
    }
    Some(out)
}

/// EIP-55 checksummed rendering.
pub fn checksum_address(addr: &[u8; 20]) -> String {
    let lower = hex::encode(addr);
    let hash = Keccak256::digest(lower.as_bytes());
    let mut out = String::from("0x");
    for (i, ch) in lower.chars().enumerate() {
        let nibble = if i % 2 == 0 { hash[i / 2] >> 4 } else { hash[i / 2] & 0x0f };
        if ch.is_ascii_alphabetic() && nibble >= 8 {
            out.push(ch.to_ascii_uppercase());
        } else {
            out.push(ch);
        }
    }
    out
}

fn is_zero_address(addr: &[u8; 20]) -> bool {
    addr.iter().all(|b| *b == 0)
}

// ---------- uint helpers ----------

/// Accepts a safe JSON integer or a canonical decimal string, as the JS core does.
fn parse_uint(v: &Value) -> Option<BigUint> {
    let n = match v {
        Value::Number(num) => {
            let u = num.as_u64()?;
            if u > MAX_SAFE_INTEGER {
                return None;
            }
            BigUint::from(u)
        }
        Value::String(s) => {
            let canonical = s == "0" || (s.as_bytes().first().map_or(false, |c| (b'1'..=b'9').contains(c))
                && s.bytes().all(|c| c.is_ascii_digit()));
            // Converting a long string is slow, so its length is checked first.
            if !canonical || s.len() > MAX_DIGITS {
                return None;
            }
            BigUint::parse_bytes(s.as_bytes(), 10)?
        }
        _ => return None,
    };
    if n > uint256_max() {
        return None;
    }
    Some(n)
}

fn to_dec(n: &BigUint) -> String {
    n.to_str_radix(10)
}

/// The most decimals that ethers' formatUnits accepts.
const MAX_DECIMALS: u32 = 80;

/// Equivalent of ethers' formatUnits: "40.0" for exact values, otherwise trailing zeros trimmed.
/// Its time grows with `decimals`, so `summarize` refuses more than MAX_DECIMALS first.
pub fn format_units(value: &BigUint, decimals: u32) -> String {
    if decimals == 0 {
        return to_dec(value);
    }
    let base = BigUint::from(10u8).pow(decimals);
    let whole = value / &base;
    let frac = value % &base;
    if frac == BigUint::from(0u8) {
        return format!("{}.0", to_dec(&whole));
    }
    let width = decimals as usize;
    let mut frac_s = to_dec(&frac);
    while frac_s.len() < width {
        frac_s.insert(0, '0');
    }
    let trimmed = frac_s.trim_end_matches('0');
    format!("{}.{}", to_dec(&whole), trimmed)
}

fn uint_to_32(n: &BigUint) -> [u8; 32] {
    let bytes = n.to_bytes_be();
    let mut out = [0u8; 32];
    out[32 - bytes.len()..].copy_from_slice(&bytes);
    out
}

fn addr_to_32(a: &[u8; 20]) -> [u8; 32] {
    let mut out = [0u8; 32];
    out[12..].copy_from_slice(a);
    out
}

// ---------- validation ----------

/// A request value for an error message. An array or an object is not quoted, as in the JS core.
fn display_value(v: Option<&Value>) -> String {
    match v {
        Some(Value::String(s)) => s.clone(),
        Some(Value::Array(_) | Value::Object(_)) => "(not a string or number)".to_string(),
        Some(other) => other.to_string(),
        None => "undefined".to_string(),
    }
}

/// Parse a message for a known primary type. Returns the typed fields and any errors.
pub fn parse_message(primary_type: &str, message: &Value) -> (BTreeMap<String, Field>, Vec<String>) {
    let mut errors = Vec::new();
    let mut fields = BTreeMap::new();
    let Some(types) = field_types(primary_type) else {
        return (fields, vec!["unknown primaryType".to_string()]);
    };
    let Some(obj) = message.as_object() else {
        return (fields, vec!["missing message".to_string()]);
    };
    let expected: BTreeSet<&str> = types.iter().map(|(n, _)| *n).collect();
    let got: BTreeSet<&str> = obj.keys().map(|k| k.as_str()).collect();
    if expected != got {
        errors.push(format!(
            "message fields must be exactly {} (got {})",
            expected.iter().cloned().collect::<Vec<_>>().join(","),
            got.iter().cloned().collect::<Vec<_>>().join(",")
        ));
    }
    for (name, ty) in types {
        let v = obj.get(*name);
        if *ty == "address" {
            match v.and_then(Value::as_str).and_then(parse_address) {
                Some(a) => {
                    fields.insert((*name).to_string(), Field::Address(a));
                }
                None => errors.push(format!("{name} is not an address")),
            }
        } else {
            match v.and_then(parse_uint) {
                Some(n) => {
                    fields.insert((*name).to_string(), Field::Uint(n));
                }
                None => errors.push(format!("{name} must be a non-negative integer below 2^256")),
            }
        }
    }
    (fields, errors)
}

/// Validate a request against the policy, as `validateRequest` in the JS core does.
pub fn validate(request: &Value, policy: &Policy) -> Result<Validated, Vec<String>> {
    let mut errors = Vec::new();
    let Some(obj) = request.as_object() else {
        return Err(vec!["request is not an object".to_string()]);
    };

    let primary_type = obj.get("primaryType").and_then(Value::as_str).unwrap_or("").to_string();
    if field_types(&primary_type).is_none() {
        errors.push(format!("unknown primaryType: {}", display_value(obj.get("primaryType"))));
    }

    // Domain: exact field set, pinned name and version, chain and contract on the allowlist.
    let mut chain_key = String::new();
    let mut domain_name = DOMAIN_NAME.to_string();
    let mut verifying: Option<[u8; 20]> = None;
    match obj.get("domain").and_then(Value::as_object) {
        None => errors.push("missing domain".to_string()),
        Some(d) => {
            let keys: Vec<&str> = {
                let mut k: Vec<&str> = d.keys().map(|s| s.as_str()).collect();
                k.sort();
                k
            };
            if keys.join(",") != "chainId,name,verifyingContract,version" {
                errors.push(format!(
                    "domain fields must be exactly name, version, chainId, verifyingContract (got {})",
                    keys.join(",")
                ));
            }
            let chain = d.get("chainId").and_then(parse_uint).map(|n| to_dec(&n));
            let policy_chain = chain.as_ref().and_then(|k| policy.chains.get(k));
            verifying = d.get("verifyingContract").and_then(Value::as_str).and_then(parse_address);
            let listed = policy_chain.zip(verifying).map_or(Vec::new(), |(c, a)| tokens_for(c, &checksum_address(&a)));
            if let Some(name) = listed.first().and_then(|t| t.name.clone()) {
                domain_name = name;
            }
            if listed.len() > 1 {
                errors.push("the policy lists this token more than once".to_string());
            } else if d.get("name").and_then(Value::as_str) != Some(domain_name.as_str()) {
                errors.push(format!("domain.name must be {domain_name}"));
            }
            if d.get("version") != Some(&Value::String(DOMAIN_VERSION.to_string())) {
                errors.push(format!("domain.version must be {DOMAIN_VERSION}"));
            }
            match (&chain, policy_chain) {
                (Some(key), Some(_)) => chain_key = key.clone(),
                _ => errors.push(format!(
                    "chainId {} is not on the allowlist",
                    display_value(d.get("chainId"))
                )),
            }
            let allowed = policy_chain.map_or(false, |c| {
                c.contracts
                    .iter()
                    .filter_map(|a| parse_address(a))
                    .any(|a| Some(a) == verifying)
            });
            if verifying.is_none() || !allowed {
                errors.push("verifyingContract is not on the allowlist for this chain".to_string());
            }
        }
    }

    // Message: exact fields and types for the declared type.
    let (fields, msg_errors) = match obj.get("message") {
        Some(m) => parse_message(&primary_type, m),
        None => (BTreeMap::new(), vec!["missing message".to_string()]),
    };
    errors.extend(msg_errors);

    // Time window.
    if let (Some(deadline), Some(max)) = (fields.get("deadline").and_then(Field::as_uint), max_validity(&primary_type)) {
        let now = BigUint::from(policy.now);
        if *deadline <= now {
            errors.push("deadline has passed".to_string());
        } else if *deadline > &now + BigUint::from(max) {
            errors.push(format!("deadline is more than {max} seconds away for {primary_type}"));
        }
    }

    if errors.is_empty() {
        Ok(Validated {
            primary_type,
            chain_key,
            domain_name,
            verifying_contract: verifying.expect("checked above"),
            fields,
        })
    } else {
        Err(errors)
    }
}

// ---------- summary ----------

/// Convert seconds since the epoch to an ISO-8601 string with millisecond precision, as JS toISOString.
fn iso_utc(seconds: u64) -> String {
    let days = (seconds / 86_400) as i64;
    let rem = seconds % 86_400;
    // Howard Hinnant's civil-from-days algorithm.
    let z = days + 719_468;
    let era = if z >= 0 { z } else { z - 146_096 } / 146_097;
    let doe = z - era * 146_097;
    let yoe = (doe - doe / 1460 + doe / 36_524 - doe / 146_096) / 365;
    let y = yoe + era * 400;
    let doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    let mp = (5 * doy + 2) / 153;
    let d = doy - (153 * mp + 2) / 5 + 1;
    let m = if mp < 10 { mp + 3 } else { mp - 9 };
    let year = if m <= 2 { y + 1 } else { y };
    format!(
        "{:04}-{:02}-{:02}T{:02}:{:02}:{:02}.000Z",
        year,
        m,
        d,
        rem / 3600,
        (rem % 3600) / 60,
        rem % 60
    )
}

fn addr_str(f: &Field) -> String {
    checksum_address(f.as_address().expect("address field"))
}

fn addr_or_none(f: &Field) -> String {
    let a = f.as_address().expect("address field");
    if is_zero_address(a) {
        "none".to_string()
    } else {
        checksum_address(a)
    }
}

/// Human-readable lines computed from the validated fields, never from text in the request.
pub fn summarize(v: &Validated, policy: &Policy) -> Result<Vec<String>, String> {
    let chain = policy
        .chains
        .get(&v.chain_key)
        .ok_or_else(|| "chain not in policy".to_string())?;
    let f = &v.fields;
    let mut lines = Vec::new();
    match v.primary_type.as_str() {
        "SecureTransfer" => {
            let contract = checksum_address(&v.verifying_contract);
            let amount = f["amount"].as_uint().expect("uint");
            match tokens_for(chain, &contract).first() {
                Some(t) if t.decimals > MAX_DECIMALS => {
                    return Err(format!("token decimals must be between 0 and {MAX_DECIMALS}"));
                }
                Some(t) => lines.push(format!("Send {} {}", format_units(amount, t.decimals), t.symbol)),
                None => lines.push(format!("Send {} base units of an unlisted token ({contract})", to_dec(amount))),
            }
            lines.push(format!("From {}", addr_str(&f["from"])));
            lines.push(format!("To {}", addr_str(&f["to"])));
            let deadline = f["deadline"].as_uint().expect("uint");
            let secs: u64 = deadline.try_into().map_err(|_| "deadline out of range".to_string())?;
            lines.push(format!(
                "Nonce {}, expires at {}",
                to_dec(f["nonce"].as_uint().expect("uint")),
                iso_utc(secs)
            ));
        }
        "Enroll" => {
            lines.push(format!("Enroll account {}", addr_str(&f["account"])));
            lines.push(format!("Device {}", addr_str(&f["authenticator"])));
            lines.push(format!("Guardian {}", addr_or_none(&f["guardian"])));
            lines.push(format!("Backup {}", addr_or_none(&f["backup"])));
        }
        "SetAuthenticator" => {
            lines.push(format!("Change device for {}", addr_str(&f["account"])));
            let new = f["newAuthenticator"].as_address().expect("address");
            if is_zero_address(new) {
                lines.push("New device none (disables 2FA, account becomes Locked)".to_string());
            } else {
                lines.push(format!("New device {}", checksum_address(new)));
            }
        }
        "SetGuardian" => {
            lines.push(format!("Change guardian for {}", addr_str(&f["account"])));
            lines.push(format!("New guardian {}", addr_or_none(&f["newGuardian"])));
        }
        "SetBackup" => {
            lines.push(format!("Change backup for {}", addr_str(&f["account"])));
            lines.push(format!("New backup {}", addr_or_none(&f["newBackup"])));
        }
        other => return Err(format!("unknown primaryType: {other}")),
    }
    Ok(lines)
}

/// The policy's entries for a token. Keys are compared case-insensitively. `validate` refuses more than one.
fn tokens_for<'a>(chain: &'a ChainPolicy, contract: &str) -> Vec<&'a TokenMeta> {
    let want = contract.to_ascii_lowercase();
    chain
        .tokens
        .iter()
        .filter(|(k, _)| k.to_ascii_lowercase() == want)
        .map(|(_, t)| t)
        .collect()
}

// ---------- EIP-712 ----------

fn keccak(data: &[u8]) -> [u8; 32] {
    let mut out = [0u8; 32];
    out.copy_from_slice(&Keccak256::digest(data));
    out
}

/// EIP-712 digest. Equal to the contract's `_hashTypedDataV4(structHash)` for the same fields.
pub fn digest(v: &Validated) -> [u8; 32] {
    let domain_type = keccak(b"EIP712Domain(string name,string version,uint256 chainId,address verifyingContract)");
    let chain_id = BigUint::parse_bytes(v.chain_key.as_bytes(), 10).expect("decimal chain id");
    let mut domain = Vec::with_capacity(32 * 5);
    domain.extend_from_slice(&domain_type);
    domain.extend_from_slice(&keccak(v.domain_name.as_bytes()));
    domain.extend_from_slice(&keccak(DOMAIN_VERSION.as_bytes()));
    domain.extend_from_slice(&uint_to_32(&chain_id));
    domain.extend_from_slice(&addr_to_32(&v.verifying_contract));
    let domain_separator = keccak(&domain);

    let type_hash = keccak(type_string(&v.primary_type).as_bytes());
    let mut data = Vec::with_capacity(32 * 8);
    data.extend_from_slice(&type_hash);
    for (name, ty) in field_types(&v.primary_type).expect("known type") {
        let f = &v.fields[*name];
        let _ = ty;
        match f {
            Field::Address(a) => data.extend_from_slice(&addr_to_32(a)),
            Field::Uint(n) => data.extend_from_slice(&uint_to_32(n)),
        }
    }
    let struct_hash = keccak(&data);

    let mut envelope = Vec::with_capacity(2 + 32 + 32);
    envelope.extend_from_slice(&[0x19, 0x01]);
    envelope.extend_from_slice(&domain_separator);
    envelope.extend_from_slice(&struct_hash);
    keccak(&envelope)
}

// ---------- keys and signing ----------

#[derive(Debug, Clone)]
pub struct Signed {
    pub lines: Vec<String>,
    /// 0x-prefixed lowercase hex.
    pub digest: String,
    /// 0x-prefixed lowercase hex, 65 bytes: r || s || v with v = 27 or 28.
    pub signature: String,
}

/// Parse a 0x-prefixed 32-byte private key. No error quotes any part of the key.
fn parse_private_key(hex_key: &str) -> Result<SigningKey, String> {
    let h = hex_key.strip_prefix("0x").ok_or("private key must be 0x-prefixed")?;
    let mut bytes = [0u8; 32];
    // SigningKey::from_slice pads a key of 24 to 31 bytes with zeros, so the length is checked here.
    if h.len() != 2 * bytes.len() {
        return Err("private key must be 32 bytes".into());
    }
    // Unlike hex::decode, base16ct does not branch on the digits.
    base16ct::mixed::decode(h, &mut bytes).map_err(|_| "private key is not hex")?;
    SigningKey::from_slice(&bytes).map_err(|e| format!("invalid private key: {e}"))
}

/// Address of a device key, EIP-55 checksummed.
pub fn device_address(hex_key: &str) -> Result<String, String> {
    let sk = parse_private_key(hex_key)?;
    let point = sk.verifying_key().to_sec1_point(false);
    let hash = keccak(&point.as_bytes()[1..]);
    let mut addr = [0u8; 20];
    addr.copy_from_slice(&hash[12..]);
    Ok(checksum_address(&addr))
}

/// Validate, render, and sign. Call only after the user has seen `lines` and approved on the device.
pub fn sign_request(request: &Value, policy: &Policy, hex_key: &str) -> Result<Signed, Vec<String>> {
    let validated = validate(request, policy)?;
    let lines = summarize(&validated, policy).map_err(|e| vec![e])?;
    let d = digest(&validated);
    let sk = parse_private_key(hex_key).map_err(|e| vec![e])?;
    // k256 returns a low S, as ethers does, with the recovery id that fits it. tests/unit.rs checks both.
    let (sig, recid): (Signature, RecoveryId) = sk.sign_prehash_recoverable(&d);
    let mut out = sig.to_bytes().to_vec();
    out.push(27 + recid.to_byte());
    Ok(Signed {
        lines,
        digest: format!("0x{}", hex::encode(d)),
        signature: format!("0x{}", hex::encode(out)),
    })
}
