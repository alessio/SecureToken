"""packages/e2e-js/fuzz.js `run <seed> <steps>`.

Reads the JSON object that `fuzz.js run` prints, indented over several lines and possibly followed
by `last actions:` lines. `compared` holds `ok` and `seed`; `info` holds `error` and `stats`.

Unparsed unless exactly one JSON object that starts a line has a boolean `ok` and an int `seed`.
"""
import json

from ._common import EXIT, FLAG, INT, Result, unparsed

SCHEMA = {"exit": EXIT, "ok": FLAG, "seed": INT}


def parse(lines, exit_code):
    text = "\n".join(lines)
    found = []
    offset = 0
    decoder = json.JSONDecoder()
    for line in lines:
        if line.startswith("{"):
            try:
                obj, _end = decoder.raw_decode(text, offset)
            except (ValueError, RecursionError):  # not JSON, or nested too deeply to decode
                obj = None
            if isinstance(obj, dict) and "ok" in obj and "seed" in obj:
                found.append(obj)
        offset += len(line) + 1
    if len(found) != 1:
        return unparsed(exit_code)
    obj = found[0]
    if not SCHEMA["ok"].accepts(obj["ok"]) or not SCHEMA["seed"].accepts(obj["seed"]):
        return unparsed(exit_code)
    info = {key: obj[key] for key in ("error", "stats") if key in obj}
    return Result({"exit": exit_code, "ok": obj["ok"], "seed": obj["seed"]}, info)
