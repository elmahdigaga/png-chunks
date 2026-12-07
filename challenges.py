#!/usr/bin/env python3
"""List the chunks of a PNG file as CSV: type, size, CRC, CRC_ref, entropy."""

import argparse
import csv
import math
import os
import struct
import sys
import zlib
from collections import Counter
from collections.abc import Iterator
from typing import BinaryIO

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


class PngError(Exception):
    """The file is not a valid PNG."""


def type_name(chunk_type: bytes) -> str:
    """The chunk type as text. Bytes outside ASCII are escaped instead of failing."""
    return chunk_type.decode("ascii", errors="backslashreplace")


def warn(message: str) -> None:
    """Report an anomaly on stderr. The listing goes on, with exit status 0."""
    sys.stdout.flush()  # so that the warning comes after the rows already written
    print(f"warning: {message}", file=sys.stderr)


def entropy(data: bytes) -> float:
    """Shannon entropy of the data, in bits per byte (0 to 8)."""
    if not data:
        return 0.0
    n = len(data)
    return sum(c / n * math.log2(n / c) for c in Counter(data).values())


def read_chunks(f: BinaryIO, file_size: int) -> Iterator[tuple[int, bytes, bytes, int]]:
    """Yield (offset, type, data, CRC) for each chunk, up to and including IEND."""
    while True:
        offset = f.tell()
        header = f.read(8)
        if not header:
            return  # end of file, between two chunks
        if len(header) < 8:
            raise PngError(f"truncated chunk header at offset {offset:#x}")
        size, chunk_type = struct.unpack(">I4s", header)
        # Check the length before reading: a forged one could make read() allocate gigabytes.
        if size + 4 > file_size - f.tell():  # data + 4-byte CRC
            raise PngError(
                f"chunk {type_name(chunk_type)} at offset {offset:#x}: "
                f"length {size} goes past the end of the file"
            )
        data = f.read(size)
        (crc,) = struct.unpack(">I", f.read(4))
        yield offset, chunk_type, data, crc
        if chunk_type == b"IEND":
            return


def list_chunks(f: BinaryIO) -> None:
    if f.read(8) != PNG_SIGNATURE:
        raise PngError("not a PNG file (invalid signature)")
    print("type, size, CRC, CRC_ref, entropy")
    writer = csv.writer(sys.stdout, lineterminator="\n")
    file_size = os.fstat(f.fileno()).st_size
    last_type = None
    for offset, chunk_type, data, crc in read_chunks(f, file_size):
        crc_ref = zlib.crc32(chunk_type + data)  # the CRC covers type + data, not the length
        writer.writerow(
            [
                type_name(chunk_type),
                len(data),
                f"0x{crc:08x}",
                f"0x{crc_ref:08x}",
                f"{entropy(data):.2f}",
            ]
        )
        if not chunk_type.isalpha():  # the specification allows ASCII letters only
            warn(f"chunk at offset {offset:#x}: invalid type {type_name(chunk_type)}")
        if crc != crc_ref:
            warn(f"chunk {type_name(chunk_type)} at offset {offset:#x}: CRC mismatch")
        last_type = chunk_type

    if last_type != b"IEND":
        warn("no IEND chunk, the file ends without its end marker")
    elif f.tell() < file_size:
        warn(f"{file_size - f.tell()} bytes after IEND, from offset {f.tell():#x}")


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
