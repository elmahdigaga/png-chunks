import io
import struct
import subprocess
import sys
import tracemalloc
import zlib
from collections import Counter
from pathlib import Path

import pytest

import challenges
from challenges import PNG_SIGNATURE, PngError, entropy, read_chunks

DATA = Path(__file__).parent / "data"
SCRIPT = Path(__file__).parent.parent / "challenges.py"

HEADER = "type, size, CRC, CRC_ref, entropy"
ROWS = [  # basn0g01.png, from PngSuite
    "IHDR,13,0x5b014759,0x5b014759,0.99",
    "gAMA,4,0x31e8965f,0x31e8965f,2.00",
    "IDAT,91,0xd02f14c9,0xd02f14c9,6.17",
    "IEND,0,0xae426082,0xae426082,0.00",
]


def run(path):
    """Run the script on a file. Returns (exit status, stdout, stderr)."""
    result = subprocess.run(
        [sys.executable, str(SCRIPT), str(path)], check=False, capture_output=True
    )
    # Decoded by hand: text=True would turn \r\n into \n and hide a line-ending bug.
    return result.returncode, result.stdout.decode(), result.stderr.decode()


def write_png(tmp_path, data):
    path = tmp_path / "test.png"
    path.write_bytes(data)
    return path


def basn0g01():
    return (DATA / "basn0g01.png").read_bytes()


def test_lists_all_chunks():
    code, out, err = run(DATA / "basn0g01.png")
    assert code == 0
    assert out == "".join(line + "\n" for line in [HEADER, *ROWS])  # \n, not \r\n
    assert err == ""


def test_shows_a_crc_mismatch():
    # xcsn0g01.png: a PngSuite file whose IDAT has a wrong CRC
    code, out, err = run(DATA / "xcsn0g01.png")
    assert code == 0  # reported, and the listing goes on
    idat = next(row for row in out.splitlines() if row.startswith("IDAT"))
    _, _, crc, crc_ref, _ = idat.split(",")
    assert crc != crc_ref
    assert err == "warning: chunk IDAT at offset 0x31: CRC mismatch\n"


def test_warns_about_an_invalid_chunk_type(tmp_path):
    # A chunk whose type holds a comma, inserted after IHDR, with a correct CRC
    chunk_type = b"ab,1"
    chunk = struct.pack(">I", 0) + chunk_type + struct.pack(">I", zlib.crc32(chunk_type))
    png = basn0g01()
    code, out, err = run(write_png(tmp_path, png[:33] + chunk + png[33:]))
    assert code == 0
    assert out.splitlines()[2] == '"ab,1",0,0x81623ba0,0x81623ba0,0.00'  # quoted by csv
    assert err == "warning: chunk at offset 0x21: invalid type ab,1\n"


def test_warnings_come_after_their_row():
    # stdout and stderr sent to the same pipe, as with `2>&1`
    result = subprocess.run(
        [sys.executable, str(SCRIPT), str(DATA / "xcsn0g01.png")],
        check=False,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    lines = result.stdout.decode().splitlines()
    assert lines[3].startswith("IDAT,")
    assert lines[4] == "warning: chunk IDAT at offset 0x31: CRC mismatch"
    assert lines[5].startswith("IEND,")


def test_rejects_a_bad_signature():
    # xs1n0g01.png: a PngSuite file whose first byte lost its high bit (7-bit transfer)
    code, out, err = run(DATA / "xs1n0g01.png")
    assert code == 1
    assert out == ""
    assert err == "error: not a PNG file (invalid signature)\n"


def test_truncated_file_lists_complete_chunks_first(tmp_path):
    code, out, err = run(write_png(tmp_path, basn0g01()[:60]))
    assert code == 1
    assert out.splitlines() == [HEADER, *ROWS[:2]]
    assert err == "error: chunk IDAT at offset 0x31: length 91 goes past the end of the file\n"


def test_truncated_chunk_header(tmp_path):
    # Cut 3 bytes into gAMA's 8-byte header, which starts at offset 33 (0x21).
    code, out, err = run(write_png(tmp_path, basn0g01()[:36]))
    assert code == 1
    assert out.splitlines() == [HEADER, ROWS[0]]
    assert err == "error: truncated chunk header at offset 0x21\n"


def test_forged_length_is_rejected(tmp_path):
    png = basn0g01()
    forged = png[:49] + struct.pack(">I", 2**31 - 1) + png[53:]  # IDAT claims 2 GB
    code, _out, err = run(write_png(tmp_path, forged))
    assert code == 1
    assert "length 2147483647 goes past the end of the file" in err


def test_warns_about_data_after_iend(tmp_path):
    code, out, err = run(write_png(tmp_path, basn0g01() + b"PK secret"))
    assert code == 0
    assert out.splitlines() == [HEADER, *ROWS]
    assert err == "warning: 9 bytes after IEND, from offset 0xa4\n"


def test_warns_about_a_missing_iend(tmp_path):
    code, out, err = run(write_png(tmp_path, basn0g01()[:152]))
    assert code == 0
    assert out.splitlines() == [HEADER, *ROWS[:3]]
    assert "no IEND chunk" in err


@pytest.mark.parametrize(
    ("data", "expected"),
    [(b"", 0.0), (b"aaaa", 0.0), (b"abab", 1.0), (bytes(range(256)), 8.0)],
)
def test_entropy(data, expected):
    assert entropy(Counter(data)) == expected


def test_entropy_of_constant_data_is_not_negative():
    assert f"{entropy(Counter(b'x' * 10)):.2f}" == "0.00"


def test_memory_does_not_grow_with_chunk_size(tmp_path, monkeypatch):
    monkeypatch.setattr(challenges, "BLOCK_SIZE", 2**16)  # 64 KiB blocks keep the test fast
    data = bytes(2**20)  # a 1 MiB chunk
    crc = zlib.crc32(b"IDAT" + data)
    chunk = struct.pack(">I4s", len(data), b"IDAT") + data + struct.pack(">I", crc)
    path = write_png(tmp_path, PNG_SIGNATURE + chunk)
    with open(path, "rb") as f:
        f.seek(len(PNG_SIGNATURE))
        tracemalloc.start()
        chunks = list(read_chunks(f, path.stat().st_size))
        peak = tracemalloc.get_traced_memory()[1]
        tracemalloc.stop()
    assert chunks[0].crc == chunks[0].crc_ref == crc
    assert peak < 2**18  # a 64 KiB block at a time, never the whole 1 MiB


def test_file_shrinking_while_read():
    # file_size promises more than the stream holds, as if the file got shorter meanwhile
    stream = io.BytesIO(struct.pack(">I4s", 10, b"IDAT") + b"abc")
    with pytest.raises(PngError, match="truncated"):
        list(read_chunks(stream, file_size=100))
