# Rust implementation of the authenticator signing core

A Rust port of `../../packages/authenticator-core/src/core.mjs`. It implements the same validation, summary rendering, EIP-712 digest, and signing, and it is tested against the same `../../packages/authenticator-core/vectors/vectors.json` file. Both implementations must agree byte for byte.

## Layout

| Path | What it is |
|---|---|
| `src/lib.rs` | Policy, validation, summary, EIP-712 digest, device address, signing |
| `src/bin/twofa.rs` | Command-line front end: JSON in on stdin, JSON out on stdout |
| `tests/vectors.rs` | Checks all positive and negative vectors, and the device address |
| `tests/unit.rs` | EIP-55 checksums, decimal formatting, ISO timestamps, low-S signatures, private key parsing |
| `tests/cli.rs` | What `twofa` prints for input it cannot read |

## Build and test

Requires Rust 1.89 or later (`keccak` 0.2.4, which `sha3` uses, needs it). The crate lives at `ports/rust` in this repository, next to `packages/authenticator-core`, because the tests read the vectors from there.

```bash
cargo test                       # 14 tests: 9 unit, 3 vector, 2 command-line
cargo run --bin twofa < input.json
```

`input.json` is `{"request": ..., "policy": ..., "deviceKey": "0x..."}`. Exit code 0 means signed; exit code 1 means the validation errors are in the output; exit code 2 means that the input could not be read. Then stderr gives only the kind of error and its place, never the input, which can hold the key. A `Data` error is valid JSON with a missing field or a value of the wrong type.

## Results

- All 7 positive vectors reproduce the digest, summary, and signature exactly.
- All 7 negative vectors are rejected with the expected error.
- The device address matches the vector file.
- Signatures are low-S with v = 27 or 28.

## What this crate does not do

- It does not store keys. The `deviceKey` is passed in by the caller. The platform layer must hold it in the Keystore or Keychain, gate it with biometrics, and call this crate only inside the signing step.
- It does not zeroise key material. `k256` does not guarantee that intermediate values are wiped, and this crate makes no claim to that. The native apps must treat zeroisation as a platform requirement and test it.
- The `deviceKey` in the vectors is a public test key. Never use it for real value.
