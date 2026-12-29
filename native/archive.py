"""Portable, bounded SQLite backup. No archive member paths or executable SQL imports."""

import hashlib
import hmac
import json
import os
import shutil
import sqlite3
import struct
import tempfile
import time
import uuid
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

from storage import MIGRATIONS

MAGIC = b"HSMV2B01"
MAX = 63 * 1024**3
CHUNK = 1024**2
VERSION = "V2-phase05"
SCHEMA = len(MIGRATIONS)


def require(condition):
    if not condition:
        raise ValueError("Invalid backup or database")


def ensure_space(folder, size):
    if shutil.disk_usage(folder).free < size + 16 * CHUNK:
        raise OSError("space")


def stamp():
    return datetime.now(timezone.utc).isoformat()


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def sync_folder(folder):
    if os.name != "nt":
        fd = os.open(folder, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def schema(db):
    require(db.execute("SELECT count(*) FROM sqlite_master").fetchone()[0] < 128)
    return db.execute(
        "SELECT type,name,tbl_name,sql FROM sqlite_master WHERE name NOT GLOB 'sqlite_*' ORDER BY name"
    ).fetchall()


def validate(file, *, recovering=False):
    require(file.is_file() and 0 < file.stat().st_size <= MAX)
    with closing(sqlite3.connect(":memory:")) as ref:
        for step in MIGRATIONS:
            for stmt in step:
                ref.execute(stmt)
        expected = schema(ref)
    with closing(
        sqlite3.connect(file.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)
    ) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 8 * CHUNK)
        db.setlimit(sqlite3.SQLITE_LIMIT_ATTACHED, 0)
        deadline = time.monotonic() + 1800
        db.set_progress_handler(lambda: int(time.monotonic() > deadline), 10000)
        require(db.execute("PRAGMA user_version").fetchone()[0] == SCHEMA)
        require(schema(db) == expected)
        require(db.execute("PRAGMA integrity_check(1)").fetchone() == ("ok",))
        require(not db.execute("PRAGMA foreign_key_check").fetchone())
        from zoneinfo import ZoneInfo

        require(
            ZoneInfo(
                db.execute(
                    "SELECT value FROM settings WHERE key='accounting_zone'"
                ).fetchone()[0]
            )
        )
        require(
            not db.execute(
                "SELECT 1 FROM settings WHERE key NOT IN ('language','calendar','accounting_zone')"
                + (
                    " AND key NOT IN (SELECT 'live:' || id FROM accounts)"
                    if recovering
                    else ""
                )
            ).fetchone()
        )
        require(
            not db.execute(
                "SELECT 1 FROM routers WHERE method NOT IN ('https','api-ssl','api') OR port NOT BETWEEN 1 AND 65535"
            ).fetchone()
        )


def rekey(db):
    db.execute("PRAGMA defer_foreign_keys=ON")
    require(db.execute("SELECT count(*) FROM routers").fetchone()[0] <= 100000)
    for (old,) in db.execute("SELECT id FROM routers").fetchall():
        new = uuid.uuid4().hex
        db.execute("UPDATE routers SET id=? WHERE id=?", (new, old))
        db.execute("UPDATE user_metadata SET router_id=? WHERE router_id=?", (new, old))


def snapshot(src, dst):
    with (
        closing(
            sqlite3.connect(src.resolve().as_uri() + "?mode=ro", uri=True)
        ) as source,
        closing(sqlite3.connect(dst)) as db,
    ):
        size = (
            source.execute("PRAGMA page_size").fetchone()[0]
            * source.execute("PRAGMA page_count").fetchone()[0]
        )
        require(size <= MAX)
        ensure_space(dst.parent, size * 2)
        started = time.monotonic()

        def progress(status, remaining, total):
            if time.monotonic() - started > 1800:
                raise TimeoutError

        source.backup(db, pages=512, progress=progress)
        db.execute("PRAGMA journal_mode=DELETE")
        db.execute("PRAGMA secure_delete=ON")
        with db:
            db.execute(
                "DELETE FROM settings WHERE key NOT IN ('language','calendar','accounting_zone')"
            )
            db.execute("UPDATE devices SET stream=NULL")
            rekey(db)
        db.execute("VACUUM")
    validate(dst)


def key(password, salt):
    require(isinstance(password, str) and 0 < len(password.encode()) <= 1024)
    return Scrypt(salt=salt, length=32, n=2**15, r=8, p=1).derive(password.encode())


def header(meta):
    data = json.dumps(meta, separators=(",", ":"), sort_keys=True).encode()
    return MAGIC + struct.pack(">I", len(data)) + data


def unpack(file, dst, password=""):
    require(
        file.is_file() and not file.is_symlink() and file.stat().st_size <= MAX + 8192
    )
    with file.open("rb") as source:
        require(source.read(8) == MAGIC)
        length = int.from_bytes(source.read(4), "big")
        require(1 <= length <= 4096)
        raw = source.read(length)
        meta = json.loads(raw)
        require(
            isinstance(meta, dict)
            and set(meta)
            == {
                "version",
                "schema",
                "created",
                "kind",
                "bytes",
                "sha256",
                "cipher",
                "kdf",
                "salt",
                "nonce",
                "id",
            }
        )
        require(
            type(meta["schema"]) is int
            and meta["schema"] == SCHEMA
            and meta["version"] == VERSION
            and meta["kind"] in ("manual", "auto", "safety")
        )
        require(header(meta) == MAGIC + struct.pack(">I", length) + raw)
        require(
            datetime.fromisoformat(meta["created"]).tzinfo
            and uuid.UUID(meta["id"]).hex == meta["id"]
        )
        encrypted = meta["cipher"] == "AES-256-GCM"
        require(
            meta["cipher"] in ("AES-256-GCM", "none")
            and meta["kdf"] == ("scrypt-32768-8-1" if encrypted else "none")
        )
        size = meta["bytes"]
        require(
            type(size) is int
            and 0 < size <= MAX
            and file.stat().st_size == 12 + length + size + (16 if encrypted else 32)
        )
        ensure_space(dst.parent, size)
        aad = MAGIC + struct.pack(">I", length) + raw
        hash_all = hashlib.sha256(aad)
        if encrypted:
            salt, nonce = bytes.fromhex(meta["salt"]), bytes.fromhex(meta["nonce"])
            require(len(salt) == 16 and len(nonce) == 12)
            dec = Cipher(
                algorithms.AES(key(password, salt)), modes.GCM(nonce)
            ).decryptor()
            dec.authenticate_additional_data(aad)
        else:
            require(meta["nonce"] == meta["salt"] == "")
        with dst.open("xb") as out:
            while size:
                block = source.read(min(CHUNK, size))
                require(block)
                size -= len(block)
                if encrypted:
                    block = dec.update(block)
                else:
                    hash_all.update(block)
                out.write(block)
            if encrypted:
                try:
                    out.write(dec.finalize_with_tag(source.read(16)))
                except InvalidTag:
                    raise ValueError("Authentication failed") from None
            else:
                require(hmac.compare_digest(source.read(32), hash_all.digest()))
            require(not source.read(1))
        require(digest(dst) == meta["sha256"])
        validate(dst)
        return meta


def scratch(folder):
    return tempfile.TemporaryDirectory(dir=folder, prefix=".hsm-private-")


def cleanup(folder):
    # Only after obtaining the process lock. Never recurse into an unknown directory.
    import re

    for work in folder.glob(".hsm-private-*"):
        if (
            not re.fullmatch(r"\.hsm-private-[a-z0-9_]{8}", work.name)
            or work.is_symlink()
            or not work.is_dir()
            or work.resolve().parent != folder.resolve()
        ):
            continue
        for f in work.iterdir():
            if (
                re.fullmatch(
                    r"(snapshot|inspect|stage)\.db(-journal|-wal|-shm)?", f.name
                )
                and not f.is_symlink()
                and f.is_file()
            ):
                f.unlink()
        if not any(work.iterdir()):
            work.rmdir()


def inspect(file, password="", folder=None):
    with scratch(folder) as temp:
        return unpack(file, Path(temp) / "inspect.db", password)


def backup(src, out, password="", kind="manual"):
    require(
        kind in ("manual", "auto", "safety")
        and not out.exists()
        and not out.is_symlink()
    )
    out.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with scratch(src.parent) as temp:
        data = Path(temp) / "snapshot.db"
        snapshot(src, data)
        size = data.stat().st_size
        ensure_space(out.parent, size)
        salt, nonce = (os.urandom(16), os.urandom(12)) if password else (b"", b"")
        meta = dict(
            version=VERSION,
            schema=SCHEMA,
            created=stamp(),
            kind=kind,
            bytes=size,
            sha256=digest(data),
            cipher="AES-256-GCM" if password else "none",
            kdf="scrypt-32768-8-1" if password else "none",
            salt=salt.hex(),
            nonce=nonce.hex(),
            id=uuid.uuid4().hex,
        )
        aad = header(meta)
        checksum = hashlib.sha256(aad)
        if password:
            enc = Cipher(
                algorithms.AES(key(password, salt)), modes.GCM(nonce)
            ).encryptor()
            enc.authenticate_additional_data(aad)
        with tempfile.TemporaryDirectory(dir=out.parent) as work:
            part = Path(work) / "part"
            with part.open("xb") as stream, data.open("rb") as f:
                stream.write(aad)
                while block := f.read(CHUNK):
                    if password:
                        block = enc.update(block)
                    else:
                        checksum.update(block)
                    stream.write(block)
                stream.write(
                    enc.finalize() + enc.tag if password else checksum.digest()
                )
                stream.flush()
                os.fsync(stream.fileno())
            data.unlink()
            require(inspect(part, password, src.parent) == meta)
            require(not out.exists())
            os.replace(part, out)
            sync_folder(out.parent)
        return meta


def safety(path):
    return backup(
        path,
        path.parent / "safety" / ("before-" + uuid.uuid4().hex + ".hsm"),
        kind="safety",
    )


def check(path):
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        require(db.execute("PRAGMA integrity_check(1)").fetchone() == ("ok",))
        require(not db.execute("PRAGMA foreign_key_check").fetchone())
        return db.execute("PRAGMA user_version").fetchone()[0]


def maintenance(path, vacuum=False):
    check(path)
    if vacuum:
        ensure_space(path.parent, path.stat().st_size * 4)
        safety(path)
    with closing(sqlite3.connect(path, timeout=3)) as db:
        require(not db.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0])
        db.execute("PRAGMA optimize")
        if vacuum:
            db.execute("VACUUM")
            require(not db.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0])
    check(path)


def rollback_file(path):
    return path.with_suffix(".rollback")


def recover(path):
    old = rollback_file(path)
    if old.exists():
        require(not old.is_symlink())
        validate(old, recovering=True)
        for suffix in ("-wal", "-shm", "-journal"):
            Path(str(path) + suffix).unlink(missing_ok=True)
        os.replace(old, path)
        sync_folder(path.parent)


def finish(path):
    rollback_file(path).unlink(missing_ok=True)
    sync_folder(path.parent)


def restore(path, file, password, expected):
    """Requires exclusive app ownership and closed connections. Caller commits with finish after reopening."""
    require(not rollback_file(path).exists())
    with scratch(path.parent) as work:
        stage = Path(work) / "stage.db"
        meta = unpack(file, stage, password)
        require(meta == expected)
        ensure_space(path.parent, 3 * max(path.stat().st_size, meta["bytes"]))
        with closing(sqlite3.connect(stage)) as staged:
            staged.execute("PRAGMA trusted_schema=OFF")
            staged.execute("PRAGMA foreign_keys=ON")
            with staged:
                rekey(staged)
                staged.execute("UPDATE devices SET stream='restore'")
                staged.execute(
                    "UPDATE operations SET outcome='uncertain',error='restored_pending' WHERE outcome='pending'"
                )
        validate(stage)
        with closing(sqlite3.connect(path, timeout=2)) as db:
            require(
                not db.execute(
                    "SELECT 1 FROM operations WHERE outcome='pending'"
                ).fetchone()
            )
            require(not db.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0])
            require(db.execute("PRAGMA journal_mode=DELETE").fetchone()[0] == "delete")
        safety(path)
        require(
            not any(
                Path(str(path) + suffix).exists()
                for suffix in ("-wal", "-shm", "-journal")
            )
        )
        os.replace(path, rollback_file(path))
        try:
            sync_folder(path.parent)
            os.replace(stage, path)
            sync_folder(path.parent)
            validate(path)
        except Exception:
            recover(path)
            raise
        return meta


def config(path):
    file = path.parent / "schedule.json"
    if not file.exists():
        return dict(
            folder=str(path.parent / "backups"),
            days=0,
            keep=30,
            last="",
            auto=0,
            files=[],
        )
    require(file.stat().st_size < 4 * CHUNK)
    c = json.loads(file.read_text("utf8"))
    require(
        Path(c["folder"]).is_absolute()
        and c["days"] in (0, 1, 7, 30)
        and 1 <= c["keep"] <= 365
    )
    return c


def save(path, c):
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        f = Path(tmp) / "new"
        f.write_text(json.dumps(c), "utf8")
        os.replace(f, path.parent / "schedule.json")


def recognized(c):
    import re

    for name, checksum in c["files"]:
        if re.fullmatch(r"auto-[0-9a-f]{32}\.hsm", name):
            file = Path(c["folder"]) / name
            if not file.is_symlink() and file.is_file():
                yield file, checksum


def scheduled(path, now=None):
    now = time.time() if now is None else now
    c = config(path)
    if not c["days"] or (c["auto"] and now < c["auto"] + 86400 * c["days"]):
        return False
    file = Path(c["folder"]) / ("auto-" + uuid.uuid4().hex + ".hsm")
    m = backup(path, file, kind="auto")
    files = [*recognized(c), (file, digest(file))]
    c.update(auto=now, last=m["created"], files=[[f.name, h] for f, h in files])
    save(path, c)
    for f, h in files[: -c["keep"]]:
        if not f.is_symlink() and digest(f) == h:
            f.unlink()
    c["files"] = c["files"][-c["keep"] :]
    save(path, c)
    return True


def manual(path, file, password):
    m = backup(path, file, password)
    c = config(path)
    c["last"] = m["created"]
    save(path, c)
