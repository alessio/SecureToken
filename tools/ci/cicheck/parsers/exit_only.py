"""A command whose exit code is its whole result: it reads nothing, and is never unparsed."""
from ._common import EXIT, Result

SCHEMA = {"exit": EXIT}


def parse(lines, exit_code):
    return Result({"exit": exit_code})
