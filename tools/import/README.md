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
                    "change": "S<id> or D<id> (#<issue>): <what and why>"}
  },
  "dropped": [
    {"reason": "<why>", "files": {"<path in the ZIP>": "<imported ZIP path it duplicates>" | null}}
  ]
}
```

- An entry without `change` is a byte-for-byte copy. With `--source`, its ZIP source must hash to the same value.
- An entry with `change` records both hashes and the reason. The reason must follow the rule below.
- In `dropped`, a value names the kept copy, and `--source` checks that the two are identical. `null` means the dropped file is a superseded version.

## Changing an imported file

When a spec deliberately changes an imported file, it updates the file's entry in the same PR. CI fails until the entry matches.

1. Set `sha256` to the new file's hash.
2. Keep `source_sha256`. If the file was byte-identical until now, it has no `source_sha256` yet: set it to the old `sha256`.
3. Add the reason to `change`, following the rule below.
4. Run `python3 tools/import/verify_import.py` and the unit tests. With the extracted ZIP, also run `--source`.

### Change reasons

Each reason starts with one of three prefixes and goes on with a description of what changed and why:

| Prefix | Used by | Allowed on |
|---|---|---|
| `Path fix:` | S1.1 (#3) only | `.toml`, `.md` and `.sh` files, as the first reason only |
| `S<id> (#<issue>): `, for example `S1.1b (#19): ` | the later specs of plan 0001 | any file type |
| `D<id> (#<issue>): `, for example `D1.4b (#87): ` | the specs of plan 0002 | any file type |
| `P<plan>.<id> (#<issue>): `, for example `P3.A1 (#122): ` | the specs of plan 0003 and later | any file type |

A spec tag is `S<id>` (plan 0001), `D<id>` (plan 0002) or `P<plan>.<id>` (plan 0003 on). In `S<id>` and `D<id>`, `<id>` is digits with optional `.digits` groups and an optional lower-case letter, for example `1.2` or `1.1b`. In `P<plan>.<id>`, `<id>` is digits with an optional upper-case letter before them and an optional lower-case letter after them, for example `0`, `A1` or `C2b`.

A file changed by more than one spec keeps every reason, oldest first, joined by ` | `. A description must not contain ` | `. Two more rules keep that order (S1.2, #4):

- `Path fix:` may only be the first reason, since S1.1 changed files before any later spec. `tests/test_layout.py` pins the files that have one to S1.1's nine.
- A spec has one reason per file, so a spec id appears in one reason only. A spec that changes the file again updates its own reason.

Example:

```
"change": "Path fix: the Rust port link points at ../../ports/rust (was ../rust). | S1.1b (#19): the chain-test row points at ../../contracts/src (was ../contracts)."
```

`importcheck.reasons.change_reason_problems(target, change)` implements the rule, and `tests/test_layout.py` applies it to every entry.

## Cross-component paths

Some imported sources read files in other components, such as the token, the signing core and the shared vectors. S1.1b (#19) re-pointed them at the repository layout. No JS, Rust, Swift or Kotlin toolchain is needed to check them. `tests/test_cross_paths.py` resolves each path statically from the base its code uses, with `importcheck.refs.resolve_reference`, and requires a file that the manifest records. It also checks that no tracked file under `packages/`, `apps/`, `ports/` or `contracts/` still uses a ZIP-layout path.

S1.2 (#4) moved every JS dependency to the repository-root `node_modules` (npm workspaces; see `tools/deps/README.md`). `tests/test_dependency_paths.py` resolves each re-pointed lookup from its unchanged base with `importcheck.refs.join_reference`, and requires the root `node_modules` (which is not imported, so it is not in the manifest). It also checks that no tracked file under the component directories, nor `docs/secure-erc20-README.md`, still reads a package-local `node_modules`.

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
