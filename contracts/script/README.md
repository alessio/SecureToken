# Foundry scripts (Stage 1)

Deploy and walkthrough scripts for the testnet stage. See `skills/testnet-deployment`.

- Each script runs against a local anvil chain first (`tools/test-chain`), in CI, before any public broadcast.
- Keys, RPC URLs and explorer keys come from the environment, never from files in the repo.
- Broadcasting to a public network is the owner's action.

Scripts are added by the Stage 1 specs on plan 0002.
