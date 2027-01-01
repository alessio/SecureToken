# Kotlin implementation of the authenticator signing core

A Kotlin port of the Rust crate (`../rust`) and the JavaScript core (`../../packages/authenticator-core`). It implements validation, summary rendering, the EIP-712 digest, and signing, and it is checked against the same `../../packages/authenticator-core/vectors/vectors.json` file.

## Status

- **Compiled and tested here:** the core and the vector harness. All 71 checks pass: the device address, 7 valid vectors (digest, summary, and signature), 7 invalid vectors, and 42 unit checks.
- **Not yet tested:** Android itself (Gradle build, `BiometricPrompt`, Keystore). Those belong to the Android app, not this core.

## Run the checks

```bash
bash run-tests.sh        # run with bash: the execute bit does not survive the package format
```

It expects `kotlinc` on `PATH` and the Bouncy Castle, json-lib, and Kotlin stdlib jars at the paths in the script. Set `BC_JAR`, `JSON_JAR`, `LANG_JARS`, and `KOTLIN_STDLIB` to override them.

## Layout

| Path | What it is |
|---|---|
| `src/main/kotlin/com/twofa/authenticator/Model.kt` | Policy, typed fields, validation result types |
| `Keys.kt` | secp256k1 on Bouncy Castle: keys, RFC 6979 signing, low-S, recovery id, device address |
| `Address.kt` | Address parsing and EIP-55 checksum |
| `Eip712.kt` | Schemas and the EIP-712 digest |
| `Validate.kt` | Validation: allowlisted domain, exact fields and types, deadline window |
| `Summary.kt` | Summary lines, decimal formatting, ISO timestamps |
| `Sign.kt` | Entry point: validate, render, sign |
| `src/test/.../VectorCheck.kt` | Vector and unit checks (a `main`, not a JUnit suite) |
| `run-tests.sh` | Builds and runs the checks with the libraries on this machine |

## Design notes

- **JSON stays at the edge.** The core takes plain Kotlin maps and lists, not JSON objects. The Android app should convert `org.json.JSONObject` (built into Android) to maps before calling `signRequest`. The test harness uses `net.sf.json`, because that is what the Debian package provides. The core itself has no JSON dependency.
- **Bouncy Castle is used through its lightweight API.** Android ships its own trimmed Bouncy Castle provider, which conflicts with the full library. Use `org.bouncycastle:bcprov-jdk18on` and do not register it as a security provider. The core needs only the digest, signer, and curve classes.
- **Signing is deterministic (RFC 6979)** and low-S, which is what the vectors and the contract expect.
- **Keys are not zeroised by this code.** `ByteArray` buffers are cleared only where the caller clears them. The Android layer must hold the key in the Keystore-wrapped store, unwrap it after the biometric check, sign, and clear the buffers. Test that on a device.
- **The domain name comes from the policy.** `TokenMeta.name` is the token's EIP-712 domain name, which is its ERC-20 name. Without it, only `TwoFactorToken` is accepted. A name in a request alone is never trusted. A policy that lists the token twice, with keys that differ only in case, is refused. A token may have at most 80 decimals, as in ethers.
- **Kotlin 1.3 syntax.** Written to compile with the 1.3 compiler used for testing. Newer Kotlin accepts it, with deprecation warnings for `toLowerCase` and `toUpperCase`.

## Gradle (for the Android app)

Add the core as a module and declare the dependency:

```kotlin
dependencies {
    implementation("org.bouncycastle:bcprov-jdk18on:1.78.1")
}
```

Pin the Bouncy Castle version after checking it against your Android minimum SDK.
