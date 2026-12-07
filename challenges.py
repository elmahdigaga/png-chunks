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
from typing import BinaryIO, NamedTuple

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
BLOCK_SIZE = 1 << 20  # chunk data is read 1 MiB at a time


class PngError(Exception):
    """The file is not a valid PNG."""


class Chunk(NamedTuple):
    offset: int
    chunk_type: bytes
    size: int
    crc: int  # read from the file
    crc_ref: int  # computed over the type and the data
    entropy: float


def type_name(chunk_type: bytes) -> str:
    """The chunk type as text. Bytes outside ASCII are escaped instead of failing."""
    return chunk_type.decode("ascii", errors="backslashreplace")


def warn(message: str) -> None:
    """Report an anomaly on stderr. The listing goes on, with exit status 0."""
    sys.stdout.flush()  # so that the warning comes after the rows already written
    print(f"warning: {message}", file=sys.stderr)


def entropy(counts: Counter[int]) -> float:
    """Shannon entropy in bits per byte (0 to 8), from how many times each byte value occurs."""
    n = sum(counts.values())
    if not n:
        return 0.0
    return sum(c / n * math.log2(n / c) for c in counts.values())


def read_chunks(f: BinaryIO, file_size: int) -> Iterator[Chunk]:
    """Yield each chunk, up to and including IEND.
    
    The data is read in blocks, and the CRC and byte counts are updated as it goes:
    memory use doesn't depend on the size of the chunks.
    """
    while True:
        offset = f.tell()
        header = f.read(8)
        if not header:
            return  # end of file, between two chunks
        if len(header) < 8:
            raise PngError(f"truncated chunk header at offset {offset:#x}")
        size, chunk_type = struct.unpack(">I4s", header)
        # Check the length before reading: a forged one is reported at once, with its offset.
        if size + 4 > file_size - f.tell():  # data + 4-byte CRC
            raise PngError(
                f"chunk {type_name(chunk_type)} at offset {offset:#x}: "
                f"length {size} goes past the end of the file"
            )
        crc_ref = zlib.crc32(chunk_type)  # the CRC covers type + data, not the length
        counts: Counter[int] = Counter()
        remaining = size
        while remaining:
            block = f.read(min(remaining, BLOCK_SIZE))
            if not block:  # the file got shorter while being read
                raise PngError(f"chunk {type_name(chunk_type)} at offset {offset:#x}: truncated")
            crc_ref = zlib.crc32(block, crc_ref)
            counts.update(block)
            remaining -= len(block)
        (crc,) = struct.unpack(">I", f.read(4))
        yield Chunk(offset, chunk_type, size, crc, crc_ref, entropy(counts))
        if chunk_type == b"IEND":
            return


def list_chunks(f: BinaryIO) -> None:
    if f.read(8) != PNG_SIGNATURE:
        raise PngError("not a PNG file (invalid signature)")
    print("type, size, CRC, CRC_ref, entropy")
    writer = csv.writer(sys.stdout, lineterminator="\n")
    file_size = os.fstat(f.fileno()).st_size
    last_type = None
    for chunk in read_chunks(f, file_size):
        name = type_name(chunk.chunk_type)
        writer.writerow(
            [
                name,
                chunk.size,
                f"0x{chunk.crc:08x}",
                f"0x{chunk.crc_ref:08x}",
                f"{chunk.entropy:.2f}",
            ]
        )
        if not chunk.chunk_type.isalpha():  # the specification allows ASCII letters only
            warn(f"chunk at offset {chunk.offset:#x}: invalid type {name}")
        if chunk.crc != chunk.crc_ref:
            warn(f"chunk {name} at offset {chunk.offset:#x}: CRC mismatch")
        last_type = chunk.chunk_type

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
