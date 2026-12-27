// The phone's own allowlist: one chain and one token, pinned by the build. A request never adds to it.

/** The core's policy for the build's CONFIG. `now` is in seconds. */
export function policyFromConfig(config, now) {
  const { chainId, token, tokenMeta } = config;
  return {
    now,
    chains: { [String(chainId)]: { contracts: [token], tokens: { [token]: { ...tokenMeta } } } },
  };
}
