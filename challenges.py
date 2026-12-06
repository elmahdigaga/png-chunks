#!/usr/bin/env python3
"""List the chunks of a PNG file as CSV: type, size, CRC, CRC_ref, entropy."""

import argparse
import sys
from typing import BinaryIO

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


class PngError(Exception):
    """The file is not a valid PNG."""


def list_chunks(f: BinaryIO) -> None:
    if f.read(8) != PNG_SIGNATURE:
        raise PngError("not a PNG file (invalid signature)")
    print("type, size, CRC, CRC_ref, entropy")


def main() -> int:
    parser = argparse.ArgumentParser(description="List the chunks of a PNG file as CSV.")
    parser.add_argument("png_file", help="path to the PNG file")
    args = parser.parse_args()

    try:
        with open(args.png_file, "rb") as f:
            list_chunks(f)
    except (OSError, PngError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
