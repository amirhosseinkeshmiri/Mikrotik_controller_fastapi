"""Install the pinned upstream SQLite runtime in the isolated Windows bundle only."""

import ctypes
import hashlib
from pathlib import Path
import urllib.request
from zipfile import ZipFile

URL = "https://sqlite.org/2026/sqlite-dll-win-x64-3550000.zip"
SHA3 = "5f7a30b2c16df8173222e9f2d32713ee894c0b8bc71e378d5880043ed3820a14"
bundle = Path("dist/HotSpotManager/_internal/sqlite3.dll").resolve()
assert bundle.is_file()
with urllib.request.urlopen(URL, timeout=60) as response:
    payload = response.read(1482780)
if len(payload) != 1482779 or hashlib.sha3_256(payload).hexdigest() != SHA3:
    raise RuntimeError("SQLite archive mismatch")
from io import BytesIO

with ZipFile(BytesIO(payload)) as archive:
    bundle.write_bytes(archive.read("sqlite3.dll"))
dll = ctypes.WinDLL(str(bundle))
dll.sqlite3_libversion.restype = ctypes.c_char_p
if dll.sqlite3_libversion() != b"3.55.0":
    raise RuntimeError("Unexpected SQLite runtime")
