# tools/import: import verifier

Checks that the files imported from the "Secure ERC20" ZIP (S1.1, #3) are exactly what the
manifest says, and that no operating-system junk was committed. Python standard library only.

## Usage

```bash
# What CI runs: each target must match the SHA-256 recorded in the manifest, and there must be no junk
python3 tools/import/verify_import.py

# With the extracted ZIP available, also check each source byte for byte, and check that every
# ZIP file is either imported or dropped
python3 tools/import/verify_import.py --source "<path to the extracted 'Secure ERC20' folder>"

# Unit tests
PYTHONPATH=tools/import python3 -m unittest discover -s tools/import/tests
```

Exit codes: `0` verified, `1` problems found (each one is printed), `2` unusable manifest or arguments.

Junk means `.DS_Store`, `__MACOSX` and AppleDouble `._*` entries anywhere in the tree except `.git/`.

## Manifest (`manifest.json`)

```json
{
  "version": 1,
  "files": {
    "<repo path>": {"source": "<path in the ZIP>", "sha256": "<hex>"},
    "<repo path>": {"source": "...", "sha256": "<repo file hex>", "source_sha256": "<ZIP file hex>",
                    "change": "Path fix: <what and why>"}
  },
  "dropped": [
    {"reason": "<why>", "files": {"<path in the ZIP>": "<imported ZIP path it duplicates>" | null}}
  ]
}
```

- An entry without `change` is a byte-for-byte copy. With `--source`, its ZIP source must hash to the same value.
- An entry with `change` records both hashes and the reason. In S1.1 these are path fixes in configs, READMEs and one run script only. `tests/test_layout.py` enforces this.
- In `dropped`, a value names the kept copy, and `--source` checks that the two are identical. `null` means the dropped file is a superseded version.
- When a later spec deliberately changes an imported file, update its entry: set the new `sha256`, keep `source_sha256`, and give the reason in `change`. CI fails until the entry matches.

## Layout map (ZIP to repository)

| ZIP | Repository |
|---|---|
| `foundry/src/TwoFactorToken.sol` (v5 + ERC-1271) | `contracts/src/TwoFactorToken.sol` |
| `foundry/test/**`, `foundry/{run_mutants.py,echidna.yaml,foundry.toml}` | `contracts/test/**`, `contracts/…` |
| `authenticator/` | `packages/authenticator-core/` |
| `js/` | `packages/e2e-js/` |
| `console/` | `apps/console/` |
| `apps/` | `apps/mobile/` |
| `rust/`, `kotlin/`, `swift/` | `ports/rust/`, `ports/kotlin/`, `ports/swift/` |
| `enterprise/`, `migration/` | `enterprise/`, `migration/` |
| `Experimental code/` | `research/pending-enroll/` |
| `docs/` (root copies) | `docs/` |
| `TwoFactorToken_flow_guide.pdf` | `docs/guide/TwoFactorToken_flow_guide.pdf` |
| `README.md` | `docs/secure-erc20-README.md` |
| `diagrams/`, `assets/` | `diagrams/`, `assets/` |
| `contracts/`, `foundry/contracts/`, `foundry/foundry/`, other `foundry/` copies, `foundry/README.md` | dropped (see `dropped` in the manifest) |

The design notes and status reports in `docs/` are kept byte-identical as records. They still use
the ZIP paths in the left column.
