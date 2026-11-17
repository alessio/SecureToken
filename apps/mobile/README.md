# Authenticator apps: status

**The apps are not built.** This environment cannot build either app:

| Need | Status here |
|---|---|
| Android SDK, Gradle, Maven Central, Google Maven | Not reachable (`dl.google.com`, `maven.google.com`, `repo1.maven.org`, `services.gradle.org` all fail) |
| Xcode and the iOS SDK | Not available (requires macOS) |
| Physical Android or iPhone devices | Not available (required for biometric and memory tests) |

What is here instead: the two platform-layer files that carry the most security risk, written as source and **not compiled**.

- `android/platform/KeyVault.kt`: AES-256-GCM wrapping key in the Android Keystore, per-use strong biometric via `BiometricPrompt` with a `CryptoObject`, invalidation on biometric re-enrolment.
- `ios/Platform/KeyVault.swift`: Keychain item with a `biometryCurrentSet` access control, `ThisDeviceOnly`, read through `LAContext`.

## Build on a machine with the toolchains

Android (Android Studio, JDK 17, Android SDK API 28+):

1. Create a Compose project, minSdk 28. Add the core as a library module, from `../../ports/kotlin/src/main/kotlin/com/twofa/authenticator/`.
2. Dependencies: `androidx.biometric:biometric:1.1.0`, `org.bouncycastle:bcprov-jdk18on:1.78.1`.
3. Copy `android/platform/KeyVault.kt` into the app module.
4. Run `./gradlew assembleDebug`, then `./gradlew test`.
5. Convert `org.json.JSONObject` requests to the core's plain maps at the QR-scan boundary.

iOS (Xcode 16 or later, iOS 16+):

1. Create a SwiftUI app. Add the Swift package in `../../ports/swift` as a local package.
2. Resolve the three package dependencies, pinning versions (see `../../ports/swift/README.md`).
3. Copy `ios/Platform/KeyVault.swift` into the app target.
4. Run `swift test` in the package, then build the app in Xcode.
5. Give the app a Keychain access group only if the design later needs one; the current design does not.

## Gap found while doing this

The design (`docs/mobile_authenticator_design.md`, section 3) says the device key is derived from a 24-word BIP-39 seed. Neither core implements BIP-39 or BIP-32 derivation. The apps as sketched store a raw 32-byte key, which means there is no seed phrase to back up. Before the apps can meet the design, one of these must happen:

- add BIP-39 (PBKDF2-HMAC-SHA512) and BIP-32 derivation to all three cores and add vectors for them, or
- change the design to a raw-key backup, which is weaker for users.

## Device test plan (must pass before any release)

1. Enrolling a new biometric invalidates the Keystore key and the Keychain item; the user is told to restore from backup.
2. Failed matches and lockout block signing; no signature is returned.
3. The signing screen blocks screenshots and screen capture (`FLAG_SECURE` on Android; a capture-detection overlay on iOS).
4. Rejecting on the summary aborts the flow with no signature.
5. The key buffers are cleared after signing; check heap contents on a debug build where the platform allows.
6. Run the same tests on at least one Android device on a StrongBox-capable phone and one without, and on at least one iPhone.
