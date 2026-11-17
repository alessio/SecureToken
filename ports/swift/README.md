# Swift implementation of the authenticator signing core

**UNVERIFIED. This code has not been compiled or run.** The environment used to build the rest of this package has no Swift toolchain. The Swift files are written to match the Rust crate and the Kotlin core, and they are checked by the same shared vectors, but no test has run.

Before using any of this code, a developer on a Mac must:

1. Pin the three dependencies in `Package.swift` to exact versions, and check their APIs:
   - `BigInt` (attaswift): `BigUInt`, `serialize()`, `power`, `init(_:Data)`, `init(_:radix:)`.
   - `CryptoSwift`: `SHA3(variant: .keccak256).calculate(for:)` and `Data.bytes`.
   - `secp256k1.swift` (GigaBitcoin): every call in `Secp256k1Signer.swift`. The code assumes:
     - `P256K.Recovery.PrivateKey(dataRepresentation:format:)`,
     - `.publicKey.uncompressedRepresentation`,
     - `signature(for:)` taking a `Digest`, which must sign the 32 bytes as given (no second hash),
     - `compactRepresentation` returning the 64-byte compact form and a recovery id.
   A mismatch here is the most likely failure. The `PrehashedDigest` wrapper is the most likely place for an error. If the library hashes its input again, the vector test shows a digest-free signature mismatch.
2. Run `swift test`. `VectorTests` and `HelperTests` must pass with no changes to the vectors.
3. Only then build the Android-equivalent UI on top, following `docs/mobile_authenticator_design.md`.

## Layout

| Path | What it is |
|---|---|
| `Sources/.../Model.swift` | Policy, typed fields, result types |
| `Bytes.swift` | Keccak-256, fixed-width bytes, hex |
| `Address.swift` | Address parsing and EIP-55 checksum |
| `Eip712.swift` | Schemas and the EIP-712 digest |
| `Validate.swift` | Validation, including the `NSNumber` and boolean handling for JSON input |
| `Summary.swift` | Summary lines, decimal formatting, ISO timestamps |
| `Secp256k1Signer.swift` | The only file that touches the secp256k1 library (unverified API calls) |
| `Sign.swift` | Entry point: validate, render, sign |
| `Tests/.../VectorTests.swift` | Shared vectors (positive, negative, device address) |
| `Tests/.../HelperTests.swift` | EIP-55, decimal formatting, ISO timestamps |

## Notes

- JSON input is read with `JSONSerialization`, so numbers arrive as `NSNumber`. The code rejects booleans, which also arrive as `NSNumber`.
- Keys are not zeroised. `Data` and `[UInt8]` copies are not wiped by this code. Use the Secure Enclave or Keychain wrapping described in the design document, and test zeroisation on a device.
