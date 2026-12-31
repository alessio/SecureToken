---
name: metamask-integration
description: "Track A of Plan 0003 (specs P3.A1, P3.A2) - PoC MetaMask browser integration in apps/console/: EIP-6963 io.metamask discovery, Sepolia/anvil deployment config loading from deployments/, live account/recovery state inspection, Enroll/SecureTransfer/Rotate/Disable/Veto/ExecuteRecovery flows, camera QR response scanning, and wallet error/event resilience. Use when working on apps/console/ for Plan 0003."
---

# MetaMask integration (Plan 0003 Track A)

Read `tasks.md` in this folder first, plus `docs/metamask_integration_design.md` and `apps/console/README.md`. Load `business-logic` for contract rules and `coding-standards-and-testing` for JS/E2E standards.

## Owned scope (disjoint specs)

- **`P3.A1` (Network & contract state):** `apps/console/scripts/site.mjs`, `apps/console/src/contract.mjs`, `apps/console/test/contract.test.mjs`.
- **`P3.A2` (Console UI, flows & QR response scan):** `apps/console/web/index.html`, `apps/console/web/app.mjs`, `apps/console/src/flows.mjs`, `apps/console/test/flows.e2e.test.mjs`.

Do not modify `packages/authenticator-core/`, `apps/mobile-poc/`, or `packages/fuzz-scenarios/` inside Track A PRs.

## Non-negotiable security and UX rules

1. **EIP-6963 only (`io.metamask`).** Never fall back to `window.ethereum` (`apps/console/src/discovery.mjs`). Show the selected wallet name, account, and chain ID clearly.
2. **Pin chain & contract in build config.** `site.mjs` loads `chainId`, `rpcUrl`, `token`, and `tokenMeta` from a `deployments/<network>/*.json` record (Sepolia), from the checked `--fast-token`, `--name` and `--symbol` options (a testnet-only fast token, #162), or from a local anvil deployment. Never accept `token` or `chainId` from URL query parameters.
3. **Verify device responses before sending.** `flows.mjs` must verify both `gotDigest === expectedDigest` and `verifyTypedData(...) === device.address` before calling `eth_sendTransaction`. Any mismatch throws and sends nothing.
4. **Never hold keys in the console.** No private keys, seeds, or signing logic in `apps/console/web/app.mjs` (`test-wallet.mjs` stays strictly gated behind `?testwallet=1` for local anvil E2E only).
5. **Render safely.** HTML-escape every address, symbol, error string, and summary line inserted into the DOM (`textContent` or escaping helper).
6. **Wallet resilience.** Listen for MetaMask `accountsChanged` and `chainChanged`; handle `4902` (`wallet_addEthereumChain` + retry `wallet_switchEthereumChain`) and `4001` (user rejected) cleanly without leaving stale pending state.

## Required PoC flows & state view

- **Live account state (`contract.mjs` + UI):** Show `Locked` / `Enrolled` / `Recovering`, `authenticatorOf`, `guardianOf`, `backupOf`, `nonces`, `vetoCount` (out of 3), and pending recovery (`newAuthenticator`, `executeAfter` timestamp).
- **Device-signed flows (`flows.mjs`):** `enroll`, `secureTransfer`, `disable` (`setAuthenticator(0)`), and `rotate` (`setAuthenticator(newDevice)`).
- **Wallet/anyone recovery flows:** `cancelRecovery` (wallet veto; disabled/warned if `vetoCount >= 3`) and `executeRecovery` (after `now >= executeAfter`).
- **QR response input:** Camera QR scanner for `twofa:sig:1:` with the existing `<textarea>` paste fallback so HTTP/headless E2E stays testable.

## Testing rules

- Follow strict TDD: commit failing unit/integration tests before implementation.
- Unit-test missing/malformed deployment JSON in `contract.test.mjs` and fault cases (`4001`, `4902`, `accountsChanged`, `chainChanged`, digest mismatch, wrong signer) in `flows.e2e.test.mjs`.
- Never break `console` (16 checks) or `console-e2e` (7 `PASS` lines) baselines in `tools/ci/baselines.json` without an explicit spec update in `P3.D1`.

## Keeping tasks.md current

- When the owner gives a new rule, lesson, decision or question for MetaMask integration, add an entry to `tasks.md` in the same turn.
- Never delete an entry. Move it to Closed and set its status.
