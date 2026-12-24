"""Functions that many scripts in this folder share. New scripts should import them instead of copying them.

A script in this folder can use `from jar_tools import ...`, because Python looks in the folder of the script first.
"""

from __future__ import annotations

import hashlib
import os
import time
import zipfile
import zlib
from pathlib import Path


def sha256_file(path: Path) -> str:
    """Return the SHA-256 of a file as hexadecimal text."""
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def is_signature_entry(name: str) -> bool:
    """Tell whether a jar entry is a signature. A changed jar must not keep it."""
    if not name.startswith("META-INF/"):
        return False
    upper = name.upper()
    return upper.endswith(".SF") or upper.endswith(".RSA") or upper.endswith(".DSA") or upper.endswith(".EC")


def write_zip_entry(zout: zipfile.ZipFile, zi: zipfile.ZipInfo, data: bytes) -> None:
    """Write an entry with the name, date, attributes and compression of zi."""
    out_zi = zipfile.ZipInfo(zi.filename, date_time=zi.date_time)
    out_zi.compress_type = zi.compress_type
    out_zi.external_attr = zi.external_attr
    out_zi.create_system = zi.create_system
    out_zi.comment = zi.comment
    out_zi.extra = b""
    if out_zi.compress_type == zipfile.ZIP_STORED:
        out_zi.file_size = len(data)
        out_zi.compress_size = len(data)
        out_zi.CRC = zlib.crc32(data) & 0xFFFFFFFF
        zout.writestr(out_zi, data, compress_type=zipfile.ZIP_STORED)
    else:
        zout.writestr(out_zi, data, compress_type=out_zi.compress_type)


def verify_zip_integrity(jar_path: Path) -> None:
    """Fail if an entry of the jar is corrupt."""
    with zipfile.ZipFile(jar_path, "r") as zf:
        bad = zf.testzip()
        if bad is not None:
            raise RuntimeError(f"CORRUPT_ZIP: {jar_path.name} -> {bad}")


def atomic_replace(src: Path, dst: Path) -> None:
    """Move src over dst. Windows may still hold dst open, so try for a few seconds."""
    for attempt in range(8):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if attempt == 7:
                raise
            time.sleep(0.5)


def rewrite_jar_atomic(jar_path: Path, replacements: dict[str, bytes]) -> None:
    """Replace entries of a jar. Order, dates and attributes stay the same, and a failure leaves the old jar."""
    tmp_path = jar_path.with_name(jar_path.name + ".tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            seen: set[str] = set()
            with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                for info in zin.infolist():
                    if info.filename in seen:
                        raise ValueError(f"Duplicate entry in source jar {jar_path.name}: {info.filename}")
                    seen.add(info.filename)
                    data = replacements.get(info.filename)
                    if data is None:
                        data = zin.read(info.filename)
                    out_info = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                    out_info.external_attr = info.external_attr
                    out_info.internal_attr = info.internal_attr
                    out_info.create_system = info.create_system
                    out_info.comment = info.comment
                    out_info.extra = info.extra
                    if info.is_dir() or info.compress_type == zipfile.ZIP_STORED:
                        out_info.compress_type = zipfile.ZIP_STORED
                    else:
                        out_info.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(out_info, data)
        with zipfile.ZipFile(tmp_path, "r") as zchk:
            names = zchk.namelist()
            if len(names) != len(set(names)):
                raise ValueError(f"Duplicate entries in output jar {jar_path.name}")
            bad = zchk.testzip()
            if bad is not None:
                raise ValueError(f"Corrupt ZIP entry in {jar_path.name}: {bad}")
        last_err: Exception | None = None
        for _ in range(8):
            try:
                os.replace(tmp_path, jar_path)
                return
            except PermissionError as exc:
                last_err = exc
                time.sleep(0.5)
        assert last_err is not None
        raise last_err
    except BaseException:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise
