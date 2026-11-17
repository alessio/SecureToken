"""CLI: ``python -m memo stats`` / ``python -m memo clear --yes``."""
import argparse
import sys

from .admin import clear_cache
from .backends import DiskBackend


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="memo")
    parser.add_argument("--dir", help="cache dir (default: $MEMO_CACHE_DIR or ~/.cache/securetoken/memo)")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("stats")
    clear = sub.add_parser("clear", help="delete all shared cache entries")
    clear.add_argument("--yes", action="store_true", help="confirm the clear")
    args = parser.parse_args(argv)

    backend = DiskBackend(args.dir)
    if args.cmd == "stats":
        for k, v in backend.stats().items():
            print(f"{k}: {v}")
        return 0
    if not args.yes:
        parser.error("refusing to clear the shared cache without --yes")
    print(f"cleared {clear_cache(backend.root)} entries from {backend.root}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
