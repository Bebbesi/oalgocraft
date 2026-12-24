#!/usr/bin/env python3
"""Deterministic MC 26.4 DFU structure-template (.nbt) upgrader & corrupt-NBT cleaner.

Upgrades all active ``data/*/structure/**/*.nbt`` templates with ``DataVersion < 5136``
using Minecraft 26.4's real ``DataFixTypes.STRUCTURE.updateToCurrentVersion(...)`` and
removes the known-corrupt (CRC-failing) test schematic
``data/botanypots/structure/8000_pots.nbt`` from ``Darkhax-Suite-26.4.jar``.

Preserves all ``META-INF/jarjar/*.jar`` entries as ``ZIP_STORED`` and writes
deterministic gzip streams (``mtime=0``) so repeated runs produce byte-identical JARs.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

TARGET_DATA_VERSION = 5136
CORRUPT_ENTRIES = frozenset({
    "data/botanypots/structure/8000_pots.nbt",
})
DETERMINISTIC_ZIP_DATE = (2026, 1, 1, 0, 0, 0)

DEFAULT_LIBRARIES_DIR = Path(r"C:\oalgocraft\_tech_lab_server\libraries")
DEFAULT_JDK_BIN = Path(r"C:\oalgocraft\_build\jdk25\bin")

JAVA_UPGRADER_SOURCE = r"""
import com.mojang.datafixers.DataFixer;
import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.DataOutputStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import net.minecraft.SharedConstants;
import net.minecraft.nbt.CompoundTag;
import net.minecraft.nbt.NbtAccounter;
import net.minecraft.nbt.NbtIo;
import net.minecraft.util.datafix.DataFixTypes;
import net.minecraft.util.datafix.DataFixers;

public final class StructureDfuUpgrader {
    public static void main(String[] args) throws Exception {
        if (args.length != 3) {
            System.err.println("Usage: StructureDfuUpgrader <manifest.txt> <inDir> <outDir>");
            System.exit(2);
        }
        SharedConstants.tryDetectVersion();
        int currentVersion = SharedConstants.getCurrentVersion().dataVersion().version();
        DataFixer fixer = DataFixers.getDataFixer();

        List<String> files = Files.readAllLines(Path.of(args[0]));
        Path inDir = Path.of(args[1]);
        Path outDir = Path.of(args[2]);
        Files.createDirectories(outDir);

        int upgraded = 0;
        for (String rel : files) {
            if (rel.isBlank()) {
                continue;
            }
            Path src = inDir.resolve(rel);
            byte[] raw = Files.readAllBytes(src);
            CompoundTag root;
            if (raw.length >= 2 && (raw[0] & 0xFF) == 0x1F && (raw[1] & 0xFF) == 0x8B) {
                root = NbtIo.readCompressed(new ByteArrayInputStream(raw), NbtAccounter.unlimitedHeap());
            } else {
                root = NbtIo.read(new java.io.DataInputStream(new ByteArrayInputStream(raw)), NbtAccounter.unlimitedHeap());
            }
            int dv = root.getIntOr("DataVersion", 0);
            CompoundTag updated = dv < currentVersion
                    ? DataFixTypes.STRUCTURE.updateToCurrentVersion(fixer, root, dv)
                    : root;
            updated.putInt("DataVersion", currentVersion);

            ByteArrayOutputStream rawNbt = new ByteArrayOutputStream();
            try (DataOutputStream dos = new DataOutputStream(rawNbt)) {
                NbtIo.write(updated, dos);
            }
            Path dst = outDir.resolve(rel);
            Files.createDirectories(dst.getParent());
            Files.write(dst, rawNbt.toByteArray());
            upgraded++;
        }
        System.out.println("DFU_UPGRADED=" + upgraded + " TARGET_DV=" + currentVersion);
    }
}
"""


def read_nbt_dataversion(raw: bytes) -> tuple[int | None, str | None]:
    """Extract top-level ``DataVersion`` int from gzipped or uncompressed NBT."""
    data = raw
    if len(data) >= 2 and data[0] == 0x1F and data[1] == 0x8B:
        try:
            data = gzip.decompress(data)
        except Exception as exc:
            return None, f"gzip_error: {exc}"
    bio = io.BytesIO(data)
    try:
        tag_type = bio.read(1)
        if not tag_type or tag_type[0] != 10:
            return None, f"not_compound: {tag_type!r}"
        name_len = struct.unpack(">H", bio.read(2))[0]
        bio.read(name_len)

        def skip_payload(t: int) -> None:
            if t == 1:
                bio.seek(1, 1)
            elif t == 2:
                bio.seek(2, 1)
            elif t == 3:
                bio.seek(4, 1)
            elif t == 4:
                bio.seek(8, 1)
            elif t == 5:
                bio.seek(4, 1)
            elif t == 6:
                bio.seek(8, 1)
            elif t == 7:
                bio.seek(struct.unpack(">i", bio.read(4))[0], 1)
            elif t == 8:
                bio.seek(struct.unpack(">H", bio.read(2))[0], 1)
            elif t == 9:
                et = bio.read(1)[0]
                n = struct.unpack(">i", bio.read(4))[0]
                for _ in range(n):
                    skip_payload(et)
            elif t == 10:
                while True:
                    ct = bio.read(1)
                    if not ct or ct[0] == 0:
                        break
                    cl = struct.unpack(">H", bio.read(2))[0]
                    bio.seek(cl, 1)
                    skip_payload(ct[0])
            elif t == 11:
                bio.seek(struct.unpack(">i", bio.read(4))[0] * 4, 1)
            elif t == 12:
                bio.seek(struct.unpack(">i", bio.read(4))[0] * 8, 1)
            else:
                raise ValueError(f"unknown_nbt_tag={t}")

        while True:
            t_b = bio.read(1)
            if not t_b or t_b[0] == 0:
                break
            t = t_b[0]
            nl = struct.unpack(">H", bio.read(2))[0]
            name = bio.read(nl).decode("utf-8", "replace")
            if t == 3 and name == "DataVersion":
                return struct.unpack(">i", bio.read(4))[0], None
            skip_payload(t)
        return 0, None
    except Exception as exc:
        return None, f"nbt_error: {exc}"


def is_active_structure_nbt(entry_name: str) -> bool:
    parts = entry_name.split("/")
    return len(parts) >= 4 and parts[0] == "data" and parts[2] == "structure" and entry_name.endswith(".nbt")


def inspect_jar(jar_path: Path) -> tuple[list[str], list[tuple[str, int]], list[tuple[str, str]]]:
    """Return (corrupt_known, old_dv_entries, unexpected_errors)."""
    corrupt_known: list[str] = []
    old_entries: list[tuple[str, int]] = []
    unexpected_errors: list[tuple[str, str]] = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        for info in zf.infolist():
            name = info.filename
            if name in CORRUPT_ENTRIES:
                corrupt_known.append(name)
                continue
            if not is_active_structure_nbt(name):
                continue
            dv, err = read_nbt_dataversion(zf.read(info))
            if err is not None:
                unexpected_errors.append((name, err))
            elif dv is None or dv < TARGET_DATA_VERSION:
                old_entries.append((name, dv if dv is not None else 0))
    return corrupt_known, old_entries, unexpected_errors


def build_classpath(libraries_dir: Path) -> str:
    if not libraries_dir.is_dir():
        raise FileNotFoundError(f"MC 26.4 libraries dir not found: {libraries_dir}")
    jars = sorted(str(p) for p in libraries_dir.rglob("*.jar"))
    if not jars:
        raise FileNotFoundError(f"No JARs found under libraries dir: {libraries_dir}")
    return os.pathsep.join(jars)


def resolve_java_tool(tool_name: str) -> str:
    exe = f"{tool_name}.exe" if os.name == "nt" else tool_name
    cand = DEFAULT_JDK_BIN / exe
    if cand.is_file():
        return str(cand)
    java_home = os.environ.get("JAVA_HOME")
    if java_home:
        cand2 = Path(java_home) / "bin" / exe
        if cand2.is_file():
            return str(cand2)
    found = shutil.which(tool_name)
    if found:
        return found
    raise FileNotFoundError(f"Could not locate {tool_name}")


def run_dfu_upgrade(entries_raw: dict[str, bytes], libraries_dir: Path) -> dict[str, bytes]:
    """Run MC 26.4 DataFixers on a batch of raw NBT entries and return deterministic gzipped bytes."""
    if not entries_raw:
        return {}
    cp = build_classpath(libraries_dir)
    javac_bin = resolve_java_tool("javac")
    java_bin = resolve_java_tool("java")

    with tempfile.TemporaryDirectory(prefix="oalgo_dfu_") as tmp:
        tmp_path = Path(tmp)
        src_file = tmp_path / "StructureDfuUpgrader.java"
        classes_dir = tmp_path / "classes"
        in_dir = tmp_path / "in"
        out_dir = tmp_path / "out"
        classes_dir.mkdir()
        in_dir.mkdir()
        out_dir.mkdir()
        src_file.write_text(JAVA_UPGRADER_SOURCE, encoding="utf-8")

        manifest_lines: list[str] = []
        for idx, (entry_name, raw) in enumerate(sorted(entries_raw.items())):
            rel = f"f_{idx:05d}.nbt"
            (in_dir / rel).write_bytes(raw)
            manifest_lines.append(rel)
        manifest_path = tmp_path / "manifest.txt"
        manifest_path.write_text("\n".join(manifest_lines) + "\n", encoding="utf-8")

        cp_argfile = tmp_path / "cp.argfile"
        cp_escaped = cp.replace("\\", "\\\\")
        cp_argfile.write_text(f'-cp "{cp_escaped}"\n', encoding="utf-8")

        comp = subprocess.run(
            [javac_bin, f"@{cp_argfile}", "-d", str(classes_dir), str(src_file)],
            capture_output=True,
            text=True,
        )
        if comp.returncode != 0:
            raise RuntimeError(f"javac failed ({comp.returncode}):\n{comp.stdout}\n{comp.stderr}")

        run_cp = f"{classes_dir}{os.pathsep}{cp}"
        run_argfile = tmp_path / "run.argfile"
        run_argfile.write_text(f'-cp "{run_cp.replace(chr(92), chr(92) * 2)}"\n', encoding="utf-8")

        proc = subprocess.run(
            [java_bin, "-Xmx2G", f"@{run_argfile}", "StructureDfuUpgrader", str(manifest_path), str(in_dir), str(out_dir)],
            capture_output=True,
            text=True,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"StructureDfuUpgrader failed ({proc.returncode}):\n{proc.stdout}\n{proc.stderr}")

        upgraded: dict[str, bytes] = {}
        for idx, entry_name in enumerate(sorted(entries_raw.keys())):
            rel = f"f_{idx:05d}.nbt"
            raw_uncompressed = (out_dir / rel).read_bytes()
            upgraded[entry_name] = gzip.compress(raw_uncompressed, compresslevel=9, mtime=0)
        return upgraded


def rewrite_jar(jar_path: Path, upgraded_map: dict[str, bytes], remove_set: set[str]) -> None:
    tmp_path = jar_path.with_suffix(jar_path.suffix + ".tmp")
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            for info in zin.infolist():
                name = info.filename
                if name in remove_set:
                    continue
                is_jij = name.startswith("META-INF/jarjar/") and name.endswith(".jar")
                compress_type = zipfile.ZIP_STORED if is_jij else info.compress_type
                if name in upgraded_map:
                    out_info = zipfile.ZipInfo(filename=name, date_time=DETERMINISTIC_ZIP_DATE)
                    out_info.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(out_info, upgraded_map[name])
                else:
                    data = zin.read(info)
                    out_info = zipfile.ZipInfo(filename=name, date_time=info.date_time)
                    out_info.compress_type = compress_type
                    out_info.external_attr = info.external_attr
                    zout.writestr(out_info, data)
        with zipfile.ZipFile(tmp_path, "r") as zchk:
            bad = zchk.testzip()
            if bad is not None:
                raise RuntimeError(f"Corrupt ZIP entry after rewrite: {bad}")
            for info in zchk.infolist():
                if info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar"):
                    if info.compress_type != zipfile.ZIP_STORED:
                        raise RuntimeError(f"JiJ entry not ZIP_STORED: {info.filename}")
        os.replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()


def check_jar(jar_path: Path) -> int:
    if not jar_path.is_file() or not zipfile.is_zipfile(jar_path):
        print(f"[ERROR] Invalid JAR: {jar_path}", file=sys.stderr)
        return 2
    corrupt_known, old_entries, unexpected = inspect_jar(jar_path)
    if unexpected:
        print(f"[FAIL] {jar_path.name}: unexpected NBT errors={len(unexpected)} sample={unexpected[:3]}")
        return 1
    if corrupt_known or old_entries:
        print(f"[NEEDS_PATCH] {jar_path.name}: corrupt={len(corrupt_known)} old_dv={len(old_entries)}")
        return 1
    print(f"[OK] {jar_path.name}: corrupt=0 old_dv=0")
    return 0


def apply_jar(jar_path: Path, libraries_dir: Path) -> int:
    if not jar_path.is_file() or not zipfile.is_zipfile(jar_path):
        print(f"[ERROR] Invalid JAR: {jar_path}", file=sys.stderr)
        return 2
    corrupt_known, old_entries, unexpected = inspect_jar(jar_path)
    if unexpected:
        print(f"[ERROR] {jar_path.name}: unexpected NBT errors={unexpected[:5]}", file=sys.stderr)
        return 2
    if not corrupt_known and not old_entries:
        print(f"[SKIP] {jar_path.name}: already clean (0 corrupt, 0 old_dv)")
        return 0
    raw_map: dict[str, bytes] = {}
    with zipfile.ZipFile(jar_path, "r") as zf:
        for name, _dv in old_entries:
            raw_map[name] = zf.read(name)
    upgraded_map = run_dfu_upgrade(raw_map, libraries_dir)
    rewrite_jar(jar_path, upgraded_map, set(corrupt_known))
    print(f"[APPLIED] {jar_path.name}: upgraded={len(upgraded_map)} removed_corrupt={len(corrupt_known)}")
    return check_jar(jar_path)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def self_test(jar_path: Path, libraries_dir: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="oalgo_dfu_selftest_") as tmp:
        tmp_dir = Path(tmp)
        copy1 = tmp_dir / f"c1_{jar_path.name}"
        copy2 = tmp_dir / f"c2_{jar_path.name}"
        neg = tmp_dir / "not_a_jar.jar"
        shutil.copy2(jar_path, copy1)
        shutil.copy2(jar_path, copy2)
        neg.write_bytes(b"not a zip archive")

        before = check_jar(copy1)
        apply1 = apply_jar(copy1, libraries_dir)
        after = check_jar(copy1)
        sha_after_1 = sha256_file(copy1)
        apply2 = apply_jar(copy1, libraries_dir)
        sha_after_2 = sha256_file(copy1)
        apply_det = apply_jar(copy2, libraries_dir)
        sha_det = sha256_file(copy2)
        neg_rc = check_jar(neg)

        jij_bad = 0
        with zipfile.ZipFile(copy1, "r") as zf:
            testzip_res = zf.testzip()
            for info in zf.infolist():
                if info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar"):
                    if info.compress_type != zipfile.ZIP_STORED:
                        jij_bad += 1

        idem = sha_after_1 == sha_after_2
        det = sha_after_1 == sha_det
        print(
            f"SELF_TEST {jar_path.name}: BEFORE={before} APPLY1={apply1} AFTER={after} "
            f"APPLY2={apply2} APPLY_DET={apply_det} IDEM={idem} DET={det} NEG=rc{neg_rc} "
            f"testzip={testzip_res} JIJ_BAD={jij_bad}"
        )
        ok = (
            before == 1
            and apply1 == 0
            and after == 0
            and apply2 == 0
            and apply_det == 0
            and idem
            and det
            and neg_rc == 2
            and testzip_res is None
            and jij_bad == 0
        )
        return 0 if ok else 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--self-test", action="store_true")
    parser.add_argument("--libraries-dir", type=Path, default=DEFAULT_LIBRARIES_DIR)
    parser.add_argument("jars", nargs="+", type=Path)
    args = parser.parse_args()

    rc = 0
    for jar in args.jars:
        if args.check:
            r = check_jar(jar)
        elif args.apply:
            r = apply_jar(jar, args.libraries_dir)
        else:
            r = self_test(jar, args.libraries_dir)
        if r != 0:
            rc = r
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
