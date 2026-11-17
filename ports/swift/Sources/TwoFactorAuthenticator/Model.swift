import BigInt

public struct TokenMeta {
    public let symbol: String
    public let decimals: Int
    public init(symbol: String, decimals: Int) { self.symbol = symbol; self.decimals = decimals }
}

public struct ChainPolicy {
    public let contracts: [String]
    public let tokens: [String: TokenMeta]
    public init(contracts: [String], tokens: [String: TokenMeta] = [:]) { self.contracts = contracts; self.tokens = tokens }
}

/// Chain policy. `now` is seconds since the epoch. `chains` is keyed by decimal chain id.
public struct Policy {
    public let now: UInt64
    public let chains: [String: ChainPolicy]
    public init(now: UInt64, chains: [String: ChainPolicy]) { self.now = now; self.chains = chains }
}

/// A typed field: a 20-byte address or a uint256.
public enum Field {
    case address([UInt8])
    case uint(BigUInt)
}

/// A request that passed validation.
public struct Validated {
    public let primaryType: String
    /// Decimal chain id, the allowlist key.
    public let chainKey: String
    public let verifyingContract: [UInt8]
    public let fields: [String: Field]
}

public enum ValidationResult {
    case ok(Validated)
    case err([String])
}

public enum SignResult {
    case ok(lines: [String], digest: String, signature: String)
    case err([String])
}
