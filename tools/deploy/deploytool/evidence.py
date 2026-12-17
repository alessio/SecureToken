"""Walkthrough and revert-check evidence for a deployment record (D1.3c, #72).

Pure functions over parsed data: no file, no process, no network. `cli.py` reads the files.

The inputs are D1.3a's broadcast files (`run-latest.json`, `run-<ms>.json`) and D1.3b's `CHECK` log lines;
the outputs are the record's `walkthrough` and `revertChecks` entries (`record.WALK_KEYS`, `REVERT_KEYS`).
Every function raises ValueError, naming the cause, for anything it refuses.
"""
import re

from deploytool.keccak import keccak256

_ENROLL = "enroll(address,address,address,uint256,uint256,bytes)"
_TRANSFER = "secureTransfer(address,address,uint256,uint256,uint256,bytes)"
_PROPOSE = "proposeRecovery(address,address)"
_CANCEL = "cancelRecovery(address)"
_EXECUTE = "executeRecovery(address)"

# (step id, function signature, state the step shows), in the order of D1.3a (contracts/script/README.md).
# State: of the account the step is about; None where the step shows no state change of the three.
WALKTHROUGH_STEPS = (
    ("holder-enroll", _ENROLL, "Enrolled"),
    ("holder-to-alice", _TRANSFER, "Locked"),
    ("alice-enroll", _ENROLL, "Enrolled"),
    ("alice-to-clare", _TRANSFER, "Locked"),
    ("clare-enroll", _ENROLL, "Enrolled"),
    ("clare-spends-all", _TRANSFER, None),
    ("recovery-propose", _PROPOSE, "Recovering"),
    ("recovery-veto", _CANCEL, None),
    ("recovery-repropose", _PROPOSE, "Recovering"),
    ("recovery-execute", _EXECUTE, None),
    ("alice-spends-new-device", _TRANSFER, None),
)
REQUIRED_CHECKS = {
    "replay": "BadNonce",
    "expired": "Expired",
    "collision-enroll": "InvalidAuthenticator",
    "collision-recovery": "InvalidAuthenticator",
    "locked-transfer": "Locked",
    "two-factor-required": "TwoFactorRequired",
    "early-execute": "RecoveryNotReady",
    "revoked-device": "BadSignature",
}
FUND_STEPS = ("fund-alice", "fund-clare", "fund-guardian")
PROPOSAL_STEPS = ("recovery-propose", "recovery-repropose")
RPC_URL_VARIABLE = '"$SEPOLIA_RPC_URL"'  # text for the owner's shell; this module never reads it

_ADDRESS = re.compile(r"0x[0-9a-fA-F]{40}")
_TX_HASH = re.compile(r"0x[0-9a-f]{64}")
_HEX_NUMBER = re.compile(r"0x[0-9a-fA-F]+")
_CHECK_LINE = re.compile(r"CHECK ([a-z0-9-]+) ([A-Z][A-Za-z0-9]*) block=([0-9]{1,20}) from=(0x[0-9a-fA-F]{40}) "
                         r"to=(0x[0-9a-fA-F]{40}) data=(0x[0-9a-f]*)")
_PROPOSED = "0x" + keccak256(b"RecoveryProposed(address,address,uint64)").hex()
_STEP_TABLE = {row[0]: row for row in WALKTHROUGH_STEPS}
_STEP_IDS = [row[0] for row in WALKTHROUGH_STEPS]


def _is_int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _token(token) -> str:
    if not isinstance(token, str) or not _ADDRESS.fullmatch(token):
        raise ValueError(f"token {token!r} is not a 0x address of 40 hex digits")
    return token.lower()


def _same(a, b) -> bool:
    return isinstance(a, str) and isinstance(b, str) and a.lower() == b.lower()


def _hex_int(value, what: str) -> int:
    if not isinstance(value, str) or not _HEX_NUMBER.fullmatch(value):
        raise ValueError(f"{what} is not a 0x hex number: {value!r}")
    return int(value, 16)


def _short(text: str, n: int = 80) -> str:
    return text if len(text) <= n else text[:n] + "..."


# ---------- the walkthrough ----------

def _run_steps(index: int, run, token: str, chain_id: int) -> list:
    """The checked steps of one run: dicts of `id`, `tx`, `receipt`, `run`, `timestamp`."""
    where = f"run {index}"
    if not isinstance(run, dict):
        raise ValueError(f"{where}: not a JSON object")
    if run.get("chain") != chain_id or not _is_int(run.get("chain")):
        raise ValueError(f"{where}: chain {run.get('chain')!r} is not the wanted chain {chain_id}")
    stamp = run.get("timestamp")
    if not _is_int(stamp):
        raise ValueError(f"{where}: timestamp is missing or not an integer")
    try:
        value = run["returns"]["steps"]["value"]
    except (KeyError, TypeError):
        raise ValueError(f"{where}: returns.steps.value is missing (is this a Walkthrough run file?)") from None
    if not isinstance(value, str) or not value:
        raise ValueError(f"{where}: returns.steps.value is empty: the run sent nothing")
    ids = value.split(" ")
    txs, receipts = run.get("transactions"), run.get("receipts")
    if not isinstance(txs, list) or not isinstance(receipts, list):
        raise ValueError(f"{where}: transactions and receipts must be lists")
    if len(ids) != len(txs):
        raise ValueError(f"{where}: {len(ids)} step ids but {len(txs)} transactions")
    out = []
    for sid, tx in zip(ids, txs):
        if sid not in _STEP_TABLE and sid not in FUND_STEPS:
            raise ValueError(f"{where}: unknown step id {sid!r}")
        if not isinstance(tx, dict) or not isinstance(tx.get("transaction"), dict):
            raise ValueError(f"{where}: {sid}: the transaction is not an object")
        h = tx.get("hash")
        if not isinstance(h, str) or not _TX_HASH.fullmatch(h):
            raise ValueError(f"{where}: {sid}: transaction hash must be 0x plus 64 lower-case hex digits")
        found = [r for r in receipts if isinstance(r, dict) and r.get("transactionHash") == h]
        if len(found) != 1:
            raise ValueError(f"{where}: {sid}: want exactly one receipt for {h}, found {len(found)}")
        receipt = found[0]
        if receipt.get("status") != "0x1":
            raise ValueError(f"{where}: {sid}: receipt status is {receipt.get('status')!r}, not 0x1")
        if _hex_int(receipt.get("blockNumber"), f"{where}: {sid}: receipt blockNumber") >= 2 ** 64:
            raise ValueError(f"{where}: {sid}: receipt blockNumber is out of range")
        if not isinstance(receipt.get("logs"), list):
            raise ValueError(f"{where}: {sid}: receipt logs must be a list")
        _check_call(where, sid, tx, receipt, token)
        out.append({"id": sid, "tx": tx, "receipt": receipt, "run": index, "timestamp": stamp})
    return out


def _check_call(where: str, sid: str, tx: dict, receipt: dict, token: str) -> None:
    to, data = tx["transaction"].get("to"), tx["transaction"].get("input")
    if not isinstance(to, str) or not _ADDRESS.fullmatch(to):
        raise ValueError(f"{where}: {sid}: the transaction has no 0x `to` address")
    if "to" in receipt and receipt["to"] is not None and not _same(receipt["to"], to):
        raise ValueError(f"{where}: {sid}: the receipt and the transaction name different `to` addresses")
    if sid in FUND_STEPS:
        if _same(to, token):
            raise ValueError(f"{where}: {sid}: a top-up is a plain ether send, but its `to` is the token")
        if data != "0x" or tx.get("function") not in (None, ""):
            raise ValueError(f"{where}: {sid}: a top-up is a plain ether send with no calldata and no function")
        return
    want = _STEP_TABLE[sid][1]
    if tx.get("function") != want:
        raise ValueError(f"{where}: {sid}: function is {tx.get('function')!r}, want {want}")
    if not _same(to, token):
        raise ValueError(f"{where}: {sid}: `to` is {to}, not the token {token}")


def _ordered_steps(runs, token: str, chain_id: int) -> list:
    """Every checked step of every run, by run timestamp then broadcast order."""
    if not isinstance(runs, list) or not runs:
        raise ValueError("no runs given: want at least one Walkthrough run file")
    if not _is_int(chain_id):
        raise ValueError(f"chain id {chain_id!r} is not an integer")
    per_run = [_run_steps(i + 1, r, token, chain_id) for i, r in enumerate(runs)]
    stamps = [run[0]["timestamp"] for run in per_run if run]
    if len(set(stamps)) != len(stamps):
        raise ValueError("two runs have the same timestamp: their order is unknown (run-latest.json is a copy of the "
                         "newest run-<ms>.json: pass one of the two, not both)")
    steps = [s for run in sorted(per_run, key=lambda run: run[0]["timestamp"]) for s in run]
    return steps


def _check_hashes(steps: list) -> None:
    seen = set()
    for s in steps:
        h = s["tx"]["hash"]
        if h in seen:
            raise ValueError(f"transaction hash {h} appears twice (step {s['id']})")
        seen.add(h)


def _check_order(steps: list, complete: bool) -> None:
    """The non-top-up ids must be the eleven ids in order, each once (a prefix when not `complete`)."""
    ids = [s["id"] for s in steps if s["id"] not in FUND_STEPS]
    for i, sid in enumerate(ids):
        if i >= len(_STEP_IDS) or sid != _STEP_IDS[i]:
            if sid in ids[:i]:
                raise ValueError(f"step {sid} is repeated (second time at position {i + 1})")
            raise ValueError(f"step {_STEP_IDS[i]} is missing or out of order: position {i + 1} is {sid}")
    if complete and len(ids) < len(_STEP_IDS):
        raise ValueError(f"step {_STEP_IDS[len(ids)]} is missing: the runs end after "
                         f"{ids[-1] if ids else 'nothing'}")


def _execute_after(steps: list, token: str) -> dict:
    """`{step: executeAfter}` of each proposal, read from the one RecoveryProposed event in its receipt (not from a
    run's `resumeAt`, which is the simulation's clock). If a `recovery-execute` follows, its block must not be timed
    before the last `executeAfter`; that is checked only when the receipt's logs carry `blockTimestamp`."""
    after = {}
    for s in steps:
        if s["id"] not in PROPOSAL_STEPS:
            continue
        logs = s["receipt"].get("logs")
        found = [lg for lg in (logs if isinstance(logs, list) else [])
                 if isinstance(lg, dict) and _same(lg.get("address"), token)
                 and isinstance(lg.get("topics"), list) and lg["topics"][:1] and isinstance(lg["topics"][0], str)
                 and lg["topics"][0].lower() == _PROPOSED]
        if len(found) != 1:
            raise ValueError(f"{s['id']}: the receipt holds {len(found)} RecoveryProposed events from the token, "
                             "want exactly 1")
        lg = found[0]
        if len(lg["topics"]) != 3 or not isinstance(lg.get("data"), str) or not re.fullmatch(r"0x[0-9a-fA-F]{64}", lg["data"]):
            raise ValueError(f"{s['id']}: the RecoveryProposed event is malformed")
        after[s["id"]] = int(lg["data"], 16)
    for s in steps:
        if s["id"] != "recovery-execute" or not after:
            continue
        last = after.get("recovery-repropose", after.get("recovery-propose"))
        stamps = [_hex_int(lg["blockTimestamp"], "recovery-execute: log blockTimestamp")
                  for lg in s["receipt"].get("logs") or [] if isinstance(lg, dict) and "blockTimestamp" in lg]
        if stamps and min(stamps) < last:
            raise ValueError(f"recovery-execute: its block time {min(stamps)} is before the proposal's "
                             f"executeAfter {last}")
    return after


def walkthrough_entries(runs: list, token: str, chain_id: int) -> list:
    """The record's `walkthrough`: `[{step, txHash, blockNumber}]` for the eleven steps, in order.

    `runs` are the parsed Walkthrough broadcast files, ordered here by `timestamp`. Top-up (`fund-*`) sends are
    checked and left out. Also checked: every receipt (by hash) has status 0x1, each step is the right function
    on the token, the chain, and that each proposal receipt holds one RecoveryProposed event from the token and
    the execution is not before it (`recovery_execute_after`).
    """
    token = _token(token)
    steps = _ordered_steps(runs, token, chain_id)
    _check_order(steps, complete=True)
    _check_hashes(steps)
    _execute_after(steps, token)
    return [{"step": s["id"], "txHash": s["tx"]["hash"], "blockNumber": int(s["receipt"]["blockNumber"], 16)}
            for s in steps if s["id"] not in FUND_STEPS]


def recovery_execute_after(runs: list, token: str, chain_id: int) -> dict:
    """`{step: executeAfter}` for `recovery-propose` and `recovery-repropose`, read from each receipt's
    RecoveryProposed event (unix seconds). `runs` may stop anywhere in the walkthrough, for example at the wait."""
    token = _token(token)
    steps = _ordered_steps(runs, token, chain_id)
    _check_order(steps, complete=False)
    _check_hashes(steps)
    return _execute_after(steps, token)


# ---------- the revert checks ----------

def _parse_check_lines(lines) -> list:
    """Every CHECK line, parsed, in input order. Forge's two-space log indent is stripped first."""
    if not isinstance(lines, list) or not all(isinstance(x, str) for x in lines):
        raise ValueError("lines must be a list of strings")
    out = []
    for raw in lines:
        line = raw[:-1] if raw.endswith("\r") else raw
        if line.startswith("  "):
            line = line[2:]
        word = line.lstrip(" ")
        if word[:5] != "CHECK" or (len(word) > 5 and (word[5].isalnum() or word[5] == "_")):
            continue
        m = _CHECK_LINE.fullmatch(line)
        if not m:
            raise ValueError(f"malformed CHECK line: {_short(line)!r}")
        if len(m[6]) % 2:
            raise ValueError(f"CHECK line with odd-length data: {_short(line)!r}")
        out.append({"check": m[1], "error": m[2], "block": int(m[3]), "from": m[4], "to": m[5], "data": m[6]})
    return out


def _winners(lines, token: str) -> list:
    """The first line of each required check (lowest block), in the order of REQUIRED_CHECKS."""
    token = _token(token)
    parsed = _parse_check_lines(lines)
    out = []
    for check, error in REQUIRED_CHECKS.items():
        mine = [p for p in parsed if p["check"] == check]
        if not mine:
            raise ValueError(f"check {check} is missing from the logs")
        for p in mine:
            if p["error"] != error:
                raise ValueError(f"check {check}: error is {p['error']}, want {error}")
            if not _same(p["to"], token):
                raise ValueError(f"check {check}: `to` is {p['to']}, not the token {token}")
        out.append(min(mine, key=lambda p: p["block"]))
    return out


def check_entries(lines: list, token: str) -> list:
    """The record's `revertChecks`: `[{check, error, block}]` for the eight required checks, in REQUIRED_CHECKS order."""
    return [{"check": p["check"], "error": p["error"], "block": p["block"]} for p in _winners(lines, token)]


def cast_commands(lines: list, token: str) -> list:
    """One `cast call` per check, for the owner to repeat as a literal eth_call (this module never runs it)."""
    return [f"cast call --from {p['from']} {p['to']} {p['data']} --block {p['block']} --rpc-url {RPC_URL_VARIABLE}"
            for p in _winners(lines, token)]
