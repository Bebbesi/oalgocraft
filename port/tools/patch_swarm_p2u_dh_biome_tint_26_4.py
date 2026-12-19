#!/usr/bin/env python3
"""Swarm Phase 2u Distant Horizons biome-tint ASM patcher (MC 26.4).

Deterministic, idempotent --apply / --check patcher fixing the Quark
`GreenerGrass` biome-tint mismatch on Distant Horizons LODs in
`DistantHorizons-3.4.1-26.4-fabric-neoforge.jar`:

- `com/seibel/distanthorizons/common/wrappers/block/AbstractDhTintGetter.setStaticColor`:
  During the first color lookup for a `(blockState, biome)` pair, Quark's
  `GreenerGrass` wrapper invokes the inner vanilla `BlockTintSource`, which
  calls `tryGetClientBiomeColor` and immediately writes the un-convolved
  PRE-Quark color into `COLOR_BY_BLOCK_BIOME_PAIR`. When `GreenerGrass`
  returns the POST-Quark color, `ClientBlockStateColorCache` passes it to
  `setStaticColor(...)`, which called `ConcurrentHashMap.putIfAbsent(...)`
  and silently discarded the post-Quark tint.
- Replaces `ConcurrentHashMap.putIfAbsent(Object, Object)Object` with
  `ConcurrentHashMap.put(Object, Object)Object` inside `setStaticColor` so the
  final post-`BlockTintSource` biome tint overwrites the intermediate entry.

Uses OW2 ASM 9.x (`ClassReader.EXPAND_FRAMES`, `ClassWriter.COMPUTE_MAXS`,
`CheckClassAdapter` + `BasicVerifier`), `ZIP_DEFLATED` level 6 preserving
`ZipEntry.STORED` entries and directories, verifies 0 duplicate ZIP entries +
full CRC before `8x500ms` atomic replace, and checks `testzip()`.

Usage:
    python port/tools/patch_swarm_p2u_dh_biome_tint_26_4.py --apply <mods_dir> [--asm-dir <path>]
    python port/tools/patch_swarm_p2u_dh_biome_tint_26_4.py --check <mods_dir> [--asm-dir <path>]
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

DH_JAR = "DistantHorizons-3.4.1-26.4-fabric-neoforge.jar"
TARGET_CLASS = "com/seibel/distanthorizons/common/wrappers/block/AbstractDhTintGetter.class"

DEFAULT_JAVA_CANDIDATES: tuple[str, ...] = (
    str(
        Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
        / "OalgoCraft"
        / "_client"
        / "runtime"
        / "java-25"
        / "bin"
        / "java.exe"
    ),
    r"C:\Program Files\Eclipse Adoptium\jdk-21.0.12.8-hotspot\bin\java.exe",
)
DEFAULT_JAVAC_CANDIDATES: tuple[str, ...] = (
    r"C:\Program Files\Eclipse Adoptium\jdk-21.0.12.8-hotspot\bin\javac.exe",
)
DEFAULT_ASM_ROOTS: tuple[str, ...] = (
    str(
        Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
        / "OalgoCraft"
        / "_client"
        / "libraries"
        / "org"
        / "ow2"
        / "asm"
    ),
)

JAVA_PATCHER_SOURCE = r"""
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public final class PatchP2uDhBiomeTint {
    private static final String CHM = "java/util/concurrent/ConcurrentHashMap";
    private static final String PUT_DESC = "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;";
    private static final String METHOD_DESC =
        "(Lcom/seibel/distanthorizons/common/wrappers/block/BlockStateWrapper;"
        + "Lcom/seibel/distanthorizons/common/wrappers/block/BiomeWrapper;"
        + "Ljava/lang/Integer;)V";

    private static ClassNode readClass(byte[] data) {
        ClassReader cr = new ClassReader(data);
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        cr.accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    private static byte[] writeAndCheck(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(new CheckClassAdapter(cw, true));
        byte[] out = cw.toByteArray();
        ClassNode vn = readClass(out);
        for (MethodNode mn : vn.methods) {
            try {
                new Analyzer<>(new BasicVerifier()).analyze(vn.name, mn);
            } catch (Exception ex) {
                throw new IllegalStateException(
                    "ASM BasicVerifier failed for " + vn.name + "." + mn.name + mn.desc + ": " + ex.getMessage(),
                    ex
                );
            }
        }
        return out;
    }

    public static void main(String[] args) throws Exception {
        if (args.length != 3) {
            System.err.println("Usage: PatchP2uDhBiomeTint <check|apply> <inClass> <outClass>");
            System.exit(1);
        }
        boolean checkOnly = "check".equals(args[0]);
        Path inPath = Path.of(args[1]);
        Path outPath = Path.of(args[2]);

        ClassNode cn = readClass(Files.readAllBytes(inPath));
        MethodNode m = null;
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals("setStaticColor") && mn.desc.equals(METHOD_DESC)) {
                m = mn;
                break;
            }
        }
        if (m == null) {
            throw new IllegalStateException("Missing AbstractDhTintGetter.setStaticColor" + METHOD_DESC);
        }

        MethodInsnNode target = null;
        boolean alreadyPatched = false;
        for (AbstractInsnNode insn = m.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && mi.owner.equals(CHM) && mi.desc.equals(PUT_DESC)) {
                if (mi.name.equals("putIfAbsent")) {
                    target = mi;
                } else if (mi.name.equals("put")) {
                    alreadyPatched = true;
                }
            }
        }
        if (alreadyPatched && target == null) {
            System.out.println("ALREADY_PATCHED");
            return;
        }
        if (checkOnly) {
            System.out.println("NEEDS_PATCH AbstractDhTintGetter.setStaticColor uses ConcurrentHashMap.putIfAbsent");
            System.exit(2);
        }
        if (target == null) {
            throw new IllegalStateException("Could not find ConcurrentHashMap.putIfAbsent in setStaticColor");
        }

        m.instructions.set(
            target,
            new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CHM, "put", PUT_DESC, false)
        );
        Files.write(outPath, writeAndCheck(cn));
        System.out.println("PATCHED AbstractDhTintGetter.setStaticColor: putIfAbsent -> put");
    }
}
"""


def find_executable(env_var: str, candidates: tuple[str, ...], fallback_name: str) -> str:
    val = os.environ.get(env_var)
    if val and Path(val).is_file():
        return val
    for c in candidates:
        if Path(c).is_file():
            return c
    which = shutil.which(fallback_name)
    if which:
        return which
    raise FileNotFoundError(f"Could not find {fallback_name} (set {env_var})")


def find_asm_jars(asm_dir_arg: str | None) -> list[str]:
    roots: list[str] = []
    if asm_dir_arg:
        roots.append(asm_dir_arg)
    if os.environ.get("ASM_DIR"):
        roots.append(os.environ["ASM_DIR"])
    roots.extend(DEFAULT_ASM_ROOTS)

    wanted = ("asm", "asm-tree", "asm-util", "asm-analysis")
    for root_s in roots:
        root = Path(root_s)
        if not root.is_dir():
            continue
        found: list[str] = []
        for name in wanted:
            matches = sorted(root.glob(f"{name}/*/{name}-*.jar"))
            if not matches:
                matches = sorted(root.glob(f"{name}-*.jar"))
            if matches:
                found.append(str(matches[-1]))
        if len(found) == len(wanted):
            return found
    raise FileNotFoundError(
        "Could not locate OW2 ASM jars (asm, asm-tree, asm-util, asm-analysis). "
        "Pass --asm-dir <path>."
    )


def compile_helper(tmp_dir: Path, asm_jars: list[str]) -> tuple[str, str]:
    javac = find_executable("JAVAC", DEFAULT_JAVAC_CANDIDATES, "javac")
    java = find_executable("JAVA", DEFAULT_JAVA_CANDIDATES, "java")
    src = tmp_dir / "PatchP2uDhBiomeTint.java"
    src.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8", newline="\n")
    cls_dir = tmp_dir / "classes"
    cls_dir.mkdir(parents=True, exist_ok=True)
    cp = os.pathsep.join(asm_jars)
    res = subprocess.run(
        [javac, "--release", "21", "-proc:none", "-cp", cp, "-d", str(cls_dir), str(src)],
        capture_output=True,
    )
    if res.returncode != 0:
        raise RuntimeError(
            "Failed to compile PatchP2uDhBiomeTint.java:\n"
            + res.stderr.decode("utf-8", errors="replace")
        )
    return java, os.pathsep.join([str(cls_dir), *asm_jars])


def rewrite_jar_atomic(jar_path: Path, replacements: dict[str, bytes]) -> None:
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


def run(mode: str, mods_dir: Path, asm_dir: str | None) -> int:
    t0 = time.monotonic()
    jar_path = mods_dir / DH_JAR
    if not jar_path.is_file():
        print(f"MISSING {DH_JAR}")
        return 1
    with zipfile.ZipFile(jar_path, "r") as zf:
        if TARGET_CLASS not in zf.namelist():
            print(f"MISSING_ENTRY {DH_JAR} :: {TARGET_CLASS}")
            return 1
        raw = zf.read(TARGET_CLASS)
    asm_jars = find_asm_jars(asm_dir)
    with tempfile.TemporaryDirectory(prefix="oalgo_p2u_") as td:
        tmp = Path(td)
        java, cp = compile_helper(tmp, asm_jars)
        in_cls = tmp / "in.class"
        out_cls = tmp / "out.class"
        in_cls.write_bytes(raw)
        res = subprocess.run(
            [java, "-cp", cp, "PatchP2uDhBiomeTint", mode, str(in_cls), str(out_cls)],
            capture_output=True,
        )
        stdout = res.stdout.decode("utf-8", errors="replace").strip()
        stderr = res.stderr.decode("utf-8", errors="replace").strip()
        dt = time.monotonic() - t0
        if mode == "check":
            if res.returncode == 0 and stdout == "ALREADY_PATCHED":
                print(f"OK {DH_JAR} :: {TARGET_CLASS} ({dt:.2f}s)")
                return 0
            print(f"FAIL {DH_JAR} :: {TARGET_CLASS} ({stdout or stderr or f'rc={res.returncode}'})")
            return 1
        if res.returncode != 0:
            print(f"ERROR {DH_JAR} :: {TARGET_CLASS} ({stderr or stdout})")
            return 1
        if stdout == "ALREADY_PATCHED":
            print(f"ALREADY_PATCHED {DH_JAR} :: {TARGET_CLASS} ({dt:.2f}s)")
            return 0
        rewrite_jar_atomic(jar_path, {TARGET_CLASS: out_cls.read_bytes()})
        print(f"PATCHED {DH_JAR} :: {TARGET_CLASS} ({stdout}, {dt:.2f}s)")
        return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Apply or check Phase 2u DH biome-tint fix (MC 26.4).")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--apply", metavar="MODS_DIR", help="Apply patch to Distant Horizons jar in MODS_DIR")
    group.add_argument("--check", metavar="MODS_DIR", help="Check whether Distant Horizons jar in MODS_DIR is patched")
    parser.add_argument("--asm-dir", default=None, help="Directory containing OW2 ASM jars")
    args = parser.parse_args(argv)
    if args.apply:
        return run("apply", Path(args.apply), args.asm_dir)
    return run("check", Path(args.check), args.asm_dir)


if __name__ == "__main__":
    raise SystemExit(main())
