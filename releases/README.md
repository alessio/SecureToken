# Releases

One folder per release, named by its version tag (`v0.1.0-testnet`, ...). A release is a commit, a tag, and the files here. Nothing in this folder is generated at build time; files are copied in on purpose and checked by their checksums.

```
releases/
  _template/            copy this to start a release
  v0.1.0-testnet/
    RELEASE.md          notes, checklist, deployment links
    artefacts/          ABI, standard-JSON compiler input, SHA256SUMS
```

Rules:

- Every release note starts with the notice: **research code, not audited, testnet only**, until an independent audit is complete (#15).
- The checklist is `skills/best-practice/SKILL.md` "Release checklist". Tick each item with evidence (CI run, PR, issue).
- `artefacts/` holds only files a verifier needs: `TwoFactorToken.abi.json`, `TwoFactorToken.standard-input.json`, `TwoFactorToken.deployed-bytecode.hex` (runtime bytecode read back from the chain), and `SHA256SUMS` over all three. Raw build output stays in the top-level `artefacts/` (gitignored).
- Each deployment of a release has a record in `deployments/<network>/` that names the release.
- A change to a signed type, the EIP-712 domain or a nonce rule is a breaking release (new minor version before 1.0).

See the `testnet-deployment` and `development-flow` skills.
