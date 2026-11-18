// swift-tools-version:5.9
// NOT COMPILED in this environment: the dependency versions below must be pinned and the
// API calls in Secp256k1Signer.swift verified against the pinned P256K release before use.
import PackageDescription

let package = Package(
    name: "TwoFactorAuthenticator",
    platforms: [.iOS(.v16), .macOS(.v13)],
    products: [
        .library(name: "TwoFactorAuthenticator", targets: ["TwoFactorAuthenticator"]),
    ],
    dependencies: [
        .package(url: "https://github.com/attaswift/BigInt.git", exact: "5.4.0"),
        .package(url: "https://github.com/krzyzanowskim/CryptoSwift.git", exact: "1.8.0"),
        .package(url: "https://github.com/GigaBitcoin/secp256k1.swift.git", exact: "0.25.1"),
    ],
    targets: [
        .target(
            name: "TwoFactorAuthenticator",
            dependencies: [
                .product(name: "BigInt", package: "BigInt"),
                .product(name: "CryptoSwift", package: "CryptoSwift"),
                .product(name: "P256K", package: "secp256k1.swift"),
            ]
        ),
        .testTarget(
            name: "TwoFactorAuthenticatorTests",
            dependencies: ["TwoFactorAuthenticator"]
        ),
    ]
)
