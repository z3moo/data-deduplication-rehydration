import argparse
import sys

from .core.scanner import scan_raw
from .core.rehydrator import restore_from_raw


def main(argv=None):
    parser = argparse.ArgumentParser(prog="data_dedup_rehydrate")
    parser.add_argument("--scan", metavar="RAW_IMAGE")
    parser.add_argument("--restore", nargs=2, metavar=("RAW_IMAGE", "FILE"))
    parser.add_argument("--dedup", metavar="DEDUP_FOLDER")
    parser.add_argument("--out", default=".")
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args(argv)

    if args.scan:
        try:
            for entry in scan_raw(args.scan, args.dedup, verify=args.verify):
                print(f"{entry.size}\t{entry.stream_key_hex}\t{entry.status}\t{entry.path}")
            return 0
        except Exception as exc:
            print(str(exc), file=sys.stderr)
            return 1

    if args.restore:
        raw_image, target = args.restore
        try:
            out = restore_from_raw(raw_image, target, args.out, args.dedup)
            print(out)
            return 0
        except Exception as exc:
            print(str(exc), file=sys.stderr)
            return 1

    from .gui.app import main as gui_main
    gui_main()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
