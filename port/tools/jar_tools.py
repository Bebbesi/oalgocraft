"""Functions that many scripts in this folder share. New scripts should import them instead of copying them.

A script in this folder can use `from jar_tools import ...`, because Python looks in the folder of the script first.
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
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


class JavaNotFoundError(FileNotFoundError, RuntimeError):
    """No JDK on this machine. Scripts catch one or the other base class."""


def _jdk_folders() -> list[Path]:
    """Return the bin folders to look in, the most specific ones first."""
    folders = [Path(home) / "bin" for home in (os.environ.get("JAVA_HOME"), os.environ.get("JDK_HOME")) if home]
    on_path = shutil.which("javac")
    if on_path:
        folders += [Path(on_path).parent, Path(on_path).resolve().parent]
    roots = [Path(os.environ[name]) / vendor for name in ("ProgramFiles", "ProgramW6432") if os.environ.get(name)
             for vendor in ("Eclipse Adoptium", "Java", "Microsoft", "Zulu")]
    roots += [Path("/usr/lib/jvm"), Path("/Library/Java/JavaVirtualMachines")]
    for root in roots:
        if root.is_dir():
            homes = sorted(root.iterdir(), reverse=True)
            folders += [folder for home in homes for folder in (home / "bin", home / "Contents" / "Home" / "bin")]
    return [*folders, Path("C:/oalgocraft/_build/jdk25/bin")]


def _java_version(bin_folder: Path) -> int:
    """Return the major version from the file "release" of a JDK, or 0."""
    for home in (bin_folder.parent, bin_folder.resolve().parent):
        try:
            found = re.search(r'JAVA_VERSION="(\d+)', (home / "release").read_text(encoding="utf-8"))
        except OSError:
            continue
        if found:
            return int(found.group(1))
    return 0


def find_jdk_bin() -> Path:
    """Return the bin folder of a JDK: the first one with Java 25 or newer, or else the first one.

    OALGO_JAVAC_EXE or JAVAC (the path of a javac) choose a JDK, whatever its version is.
    """
    for variable in ("OALGO_JAVAC_EXE", "JAVAC"):
        chosen = os.environ.get(variable)
        if chosen and Path(chosen).is_file():
            return Path(chosen).parent
    suffix = ".exe" if os.name == "nt" else ""
    jdks = [folder for folder in _jdk_folders()
            if (folder / f"javac{suffix}").is_file() and (folder / f"java{suffix}").is_file()]
    if not jdks:
        raise JavaNotFoundError("Could not locate a JDK. Install JDK 25 and set JAVA_HOME.")
    return next((folder for folder in jdks if _java_version(folder) >= 25), jdks[0])


def find_java_tool(name: str) -> str:
    """Return the path of a JDK program such as javac."""
    return str(find_jdk_bin() / (f"{name}.exe" if os.name == "nt" else name))


def find_java_tools() -> tuple[str, str]:
    """Return the paths of javac and java."""
    return find_java_tool("javac"), find_java_tool("java")
