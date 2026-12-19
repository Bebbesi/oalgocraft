#!/usr/bin/env python3
"""Swarm Phase 2i-2 (#415 / #414) Supplementaries FallingUrnEntity / UrnBlock patcher.

Target: MC 26.4 / NeoForge 26.4.0.32-beta.
Deterministic, idempotent --apply / --check script using OW2 ASM 9.x.
Every modified class is verified with CheckClassAdapter(..., true); archives are
written with ZIP_DEFLATED level 6 preserving existing ZIP_STORED entries, verified
with testzip() and full entry (file_size, CRC32, compress_type) checks plus
nested-jar testzip() before atomic replacement.

Root cause:
  FallingUrnEntity's default (EntityType, Level) constructor delegates directly to
  ImprovedFallingBlockEntity(EntityType, Level) without overriding vanilla
  FallingBlockEntity's default blockState (Blocks.SAND.defaultBlockState()).
  When bare-spawned (e.g. /summon supplementaries:falling_urn or playtest) and
  shattering on impact/drop, FallingUrnEntity.shatter() passes that sand state to
  UrnBlock.spawnExtraBrokenParticles(state, pos, level), which unconditionally calls
  state.getValue(UrnBlock.TREASURE) and throws IllegalArgumentException.

Fixes applied (1 jar, 2 classes, 2 methods, 2 ASM sites):
  supplementaries-26.1.2-4.0.3-neoforge.jar:
    1. net/mehvahdjukaar/supplementaries/common/entities/FallingUrnEntity.<init>(EntityType, Level)V:
       After super(type, level), call
       this.setBlockState(((Block) ModRegistry.URN.get()).defaultBlockState())
       so bare-spawned falling urns initialize with the urn block state (while
       NBT deserialization in readAdditionalSaveData still overrides it as usual).
       (0 branches, 0 StackMapFrames added.)
    2. net/mehvahdjukaar/supplementaries/common/block/blocks/UrnBlock.spawnExtraBrokenParticles(BlockState, BlockPos, Level)V:
       Replace state.getValue(UrnBlock.TREASURE) with
       state.getValueOrElse(UrnBlock.TREASURE, Boolean.FALSE) so custom/non-urn
       states (e.g. /summon with custom BlockState NBT) return cleanly instead
       of throwing IllegalArgumentException.
       (0 branches, 0 StackMapFrames added.)

Usage:
  python -B port/tools/patch_swarm_p2i_supp_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]
  python -B port/tools/patch_swarm_p2i_supp_26_4.py --check <mods_dir_or_jar>... [--asm-dir <path>]
Exit code: 0 up to date or applied, 1 pending changes (--check), 2 error.
"""

from __future__ import annotations

import argparse
import io
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
import zlib
from pathlib import Path

SUPP_JAR = "supplementaries-26.1.2-4.0.3-neoforge.jar"
TARGET_JARS = (SUPP_JAR,)
DEFLATE_LEVEL = 6
ENTRY_TIME = (2026, 4, 1, 0, 0, 0)
SIG_RE = re.compile(r"^META-INF/[^/]+\.(?:SF|RSA|DSA|EC)$", re.IGNORECASE)

JAR_OPS: dict[str, tuple[tuple[str, str], ...]] = {
    SUPP_JAR: (
        ("falling_urn_ctor", "net/mehvahdjukaar/supplementaries/common/entities/FallingUrnEntity"),
        ("urn_block_particles", "net/mehvahdjukaar/supplementaries/common/block/blocks/UrnBlock"),
    ),
}

JAVA_SOURCE = r"""
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.util.CheckClassAdapter;

/**
 * Args: <op> <classFile> [<op> <classFile> ...]
 * Rewrites changed class files in place, verifies with CheckClassAdapter(..., true),
 * and prints one integer (sites changed: 0 = already patched, >0 = patched) per job.
 */
public final class SwarmP2iSupp {
    private static final String FALLING_URN =
            "net/mehvahdjukaar/supplementaries/common/entities/FallingUrnEntity";
    private static final String IMPROVED_FALLING =
            "net/mehvahdjukaar/moonlight/api/entity/ImprovedFallingBlockEntity";
    private static final String MOD_REGISTRY =
            "net/mehvahdjukaar/supplementaries/reg/ModRegistry";
    private static final String URN_BLOCK =
            "net/mehvahdjukaar/supplementaries/common/block/blocks/UrnBlock";
    private static final String BLOCK = "net/minecraft/world/level/block/Block";
    private static final String BLOCK_STATE = "net/minecraft/world/level/block/state/BlockState";
    private static final String BLOCK_STATE_DESC = "L" + BLOCK_STATE + ";";
    private static final String PROPERTY_DESC =
            "Lnet/minecraft/world/level/block/state/properties/Property;";
    private static final String BOOL_PROP_DESC =
            "Lnet/minecraft/world/level/block/state/properties/BooleanProperty;";
    private static final String CTOR_DESC =
            "(Lnet/minecraft/world/entity/EntityType;Lnet/minecraft/world/level/Level;)V";
    private static final String SET_STATE_DESC = "(" + BLOCK_STATE_DESC + ")V";
    private static final String SPAWN_PARTICLES_DESC =
            "(" + BLOCK_STATE_DESC + "Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/Level;)V";
    private static final String GET_VAL_DESC = "(" + PROPERTY_DESC + ")Ljava/lang/Comparable;";
    private static final String GET_VAL_OR_ELSE_DESC =
            "(" + PROPERTY_DESC + "Ljava/lang/Comparable;)Ljava/lang/Comparable;";

    public static void main(String[] args) throws Exception {
        if (args.length == 0 || (args.length % 2) != 0) {
            throw new IllegalArgumentException("Expected pairs of <op> <classFile>");
        }
        StringBuilder out = new StringBuilder();
        for (int i = 0; i < args.length; i += 2) {
            String op = args[i];
            Path clsPath = Path.of(args[i + 1]);
            byte[] raw = Files.readAllBytes(clsPath);
            ClassReader cr = new ClassReader(raw);
            ClassNode cn = new ClassNode(Opcodes.ASM9);
            cr.accept(cn, ClassReader.EXPAND_FRAMES);

            int changed = switch (op) {
                case "falling_urn_ctor" -> patchFallingUrnCtor(cn);
                case "urn_block_particles" -> patchUrnBlockParticles(cn);
                default -> throw new IllegalArgumentException("Unknown op: " + op);
            };

            if (changed > 0) {
                ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
                cn.accept(new CheckClassAdapter(cw, true));
                Files.write(clsPath, cw.toByteArray());
            }
            if (i > 0) {
                out.append(' ');
            }
            out.append(changed);
        }
        System.out.println(out);
    }

    private static MethodNode requireMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) {
                return mn;
            }
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode insn) {
        AbstractInsnNode cur = insn;
        while (cur != null && cur.getOpcode() < 0) {
            cur = cur.getNext();
        }
        return cur;
    }

    private static int patchFallingUrnCtor(ClassNode cn) {
        if (!IMPROVED_FALLING.equals(cn.superName)) {
            throw new IllegalStateException("Unexpected FallingUrnEntity superclass: " + cn.superName);
        }
        MethodNode mn = requireMethod(cn, "<init>", CTOR_DESC);
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && mi.name.equals("setBlockState")
                    && mi.desc.equals(SET_STATE_DESC)
                    && (mi.owner.equals(FALLING_URN) || mi.owner.equals(IMPROVED_FALLING))) {
                return 0;
            }
        }
        AbstractInsnNode ret = null;
        int retCount = 0;
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn.getOpcode() == Opcodes.RETURN) {
                ret = insn;
                retCount++;
            }
        }
        if (retCount != 1 || ret == null) {
            throw new IllegalStateException(
                    "Expected 1 RETURN in FallingUrnEntity.<init>(EntityType, Level), got " + retCount);
        }
        InsnList init = new InsnList();
        init.add(new VarInsnNode(Opcodes.ALOAD, 0));
        init.add(new FieldInsnNode(Opcodes.GETSTATIC, MOD_REGISTRY, "URN", "Ljava/util/function/Supplier;"));
        init.add(new MethodInsnNode(
                Opcodes.INVOKEINTERFACE, "java/util/function/Supplier", "get", "()Ljava/lang/Object;", true));
        init.add(new TypeInsnNode(Opcodes.CHECKCAST, BLOCK));
        init.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, BLOCK, "defaultBlockState", "()" + BLOCK_STATE_DESC, false));
        init.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, FALLING_URN, "setBlockState", SET_STATE_DESC, false));
        mn.instructions.insertBefore(ret, init);
        return 1;
    }

    private static int patchUrnBlockParticles(ClassNode cn) {
        MethodNode mn = requireMethod(cn, "spawnExtraBrokenParticles", SPAWN_PARTICLES_DESC);
        int oldHits = 0;
        int newHits = 0;
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (!(insn instanceof FieldInsnNode fi)
                    || fi.getOpcode() != Opcodes.GETSTATIC
                    || !fi.owner.equals(URN_BLOCK)
                    || !fi.name.equals("TREASURE")
                    || !fi.desc.equals(BOOL_PROP_DESC)) {
                continue;
            }
            AbstractInsnNode n1 = nextReal(fi.getNext());
            if (n1 instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && mi.owner.equals(BLOCK_STATE)
                    && mi.name.equals("getValue")
                    && mi.desc.equals(GET_VAL_DESC)) {
                mn.instructions.insertBefore(
                        mi, new FieldInsnNode(Opcodes.GETSTATIC, "java/lang/Boolean", "FALSE", "Ljava/lang/Boolean;"));
                mi.name = "getValueOrElse";
                mi.desc = GET_VAL_OR_ELSE_DESC;
                oldHits++;
            } else if (n1 instanceof FieldInsnNode bf
                    && bf.getOpcode() == Opcodes.GETSTATIC
                    && bf.owner.equals("java/lang/Boolean")
                    && bf.name.equals("FALSE")) {
                AbstractInsnNode n2 = nextReal(bf.getNext());
                if (n2 instanceof MethodInsnNode mi
                        && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                        && mi.owner.equals(BLOCK_STATE)
                        && mi.name.equals("getValueOrElse")
                        && mi.desc.equals(GET_VAL_OR_ELSE_DESC)) {
                    newHits++;
                }
            }
        }
        if (oldHits == 1 && newHits == 0) {
            return 1;
        }
        if (oldHits == 0 && newHits == 1) {
            return 0;
        }
        throw new IllegalStateException(
                "Unexpected TREASURE lookup shape in UrnBlock.spawnExtraBrokenParticles: old="
                        + oldHits + " new=" + newHits);
    }
}
"""


class PatchError(Exception):
    pass


def find_asm_jars(explicit_dir: str | None) -> list[Path]:
    if explicit_dir:
        roots = [Path(explicit_dir)]
    else:
        local = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
        roots = [local / "OalgoCraft" / "_client" / "libraries" / "org" / "ow2" / "asm"]
    for root in roots:
        if root.is_dir():
            jars = sorted(
                p for p in root.rglob("*.jar") if "-sources" not in p.name and "-javadoc" not in p.name
            )
            if jars:
                return jars
    raise PatchError("No OW2 ASM jars found; pass --asm-dir pointing to libraries/org/ow2/asm")


def find_jdk_java() -> str:
    exe = "java.exe" if os.name == "nt" else "java"
    javac = "javac.exe" if os.name == "nt" else "javac"
    homes: list[Path] = []
    if os.environ.get("JAVA_HOME"):
        homes.append(Path(os.environ["JAVA_HOME"]))
    for var in ("ProgramFiles", "ProgramW6432"):
        val = os.environ.get(var)
        if val:
            homes.extend(sorted((Path(val) / "Eclipse Adoptium").glob("jdk-2[5-9]*"), reverse=True))
            homes.extend(sorted((Path(val) / "Eclipse Adoptium").glob("jdk-2[1-4]*"), reverse=True))
    for home in homes:
        if (home / "bin" / exe).is_file() and (home / "bin" / javac).is_file():
            return str(home / "bin" / exe)
    found = shutil.which("java")
    if not found:
        raise PatchError("No JDK found; set JAVA_HOME to a JDK 21+ installation")
    return found


def run_asm_jobs(jobs: list[tuple[str, bytes]], asm_jars: list[Path]) -> list[tuple[int, bytes]]:
    with tempfile.TemporaryDirectory(prefix="swarm_p2i_supp_") as td:
        tmp = Path(td)
        (tmp / "SwarmP2iSupp.java").write_text(JAVA_SOURCE, encoding="utf-8", newline="\n")
        cli: list[str] = []
        for idx, (op, data) in enumerate(jobs):
            (tmp / f"{idx}.class").write_bytes(data)
            cli.extend([op, f"{idx}.class"])
        cp = os.pathsep.join(str(p.resolve()) for p in asm_jars)
        res = subprocess.run(
            [find_jdk_java(), "-cp", cp, "SwarmP2iSupp.java", *cli],
            capture_output=True,
            cwd=tmp,
        )
        if res.returncode != 0:
            raise PatchError("ASM helper failed:\n" + res.stderr.decode("utf-8", "replace"))
        counts = [int(tok) for tok in res.stdout.decode("utf-8", "replace").split()]
        if len(counts) != len(jobs):
            raise PatchError(f"ASM helper returned {len(counts)} counts for {len(jobs)} jobs")
        return [(cnt, (tmp / f"{idx}.class").read_bytes()) for idx, cnt in enumerate(counts)]


def atomic_replace(tmp_path: Path, dst_path: Path, retries: int = 10, delay: float = 1.0) -> None:
    last_exc: Exception | None = None
    for attempt in range(retries):
        try:
            os.replace(tmp_path, dst_path)
            return
        except (PermissionError, OSError) as exc:
            last_exc = exc
            if attempt + 1 < retries:
                time.sleep(delay)
    raise PatchError(f"Failed to replace {dst_path.name} after {retries} attempts: {last_exc}") from last_exc


def write_and_verify_jar(jar_path: Path, updates: dict[str, bytes]) -> tuple[int, int]:
    orig_size = jar_path.stat().st_size
    fd, tmp_name = tempfile.mkstemp(prefix=jar_path.name + ".", suffix=".tmp", dir=str(jar_path.parent))
    os.close(fd)
    tmp_path = Path(tmp_name)
    expected: dict[str, tuple[int, int, int]] = {}
    nested_jars: list[str] = []
    try:
        with (
            zipfile.ZipFile(jar_path, "r") as zin,
            zipfile.ZipFile(tmp_path, "w", compresslevel=DEFLATE_LEVEL) as zout,
        ):
            for zi in zin.infolist():
                fn = zi.filename
                if SIG_RE.match(fn):
                    raise PatchError(f"Refusing to modify signed jar {jar_path.name} ({fn})")
                if fn in updates:
                    data = updates[fn]
                    nzi = zipfile.ZipInfo(fn, date_time=ENTRY_TIME)
                    ct = (
                        zi.compress_type
                        if zi.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
                        else zipfile.ZIP_DEFLATED
                    )
                    nzi.compress_type = ct
                    nzi.external_attr = zi.external_attr
                    nzi.comment = zi.comment
                    if ct == zipfile.ZIP_STORED:
                        nzi.file_size = len(data)
                        nzi.CRC = zlib.crc32(data) & 0xFFFFFFFF
                        zout.writestr(nzi, data, compress_type=zipfile.ZIP_STORED)
                    else:
                        zout.writestr(
                            nzi, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL
                        )
                    expected[fn] = (len(data), zlib.crc32(data) & 0xFFFFFFFF, ct)
                else:
                    data = zin.read(zi)
                    nzi = zipfile.ZipInfo(fn, date_time=zi.date_time)
                    nzi.compress_type = zi.compress_type
                    nzi.external_attr = zi.external_attr
                    nzi.comment = zi.comment
                    nzi.extra = zi.extra
                    if zi.compress_type == zipfile.ZIP_STORED:
                        nzi.file_size = len(data)
                        nzi.CRC = zlib.crc32(data) & 0xFFFFFFFF
                        zout.writestr(nzi, data, compress_type=zipfile.ZIP_STORED)
                    else:
                        zout.writestr(
                            nzi, data, compress_type=zi.compress_type, compresslevel=DEFLATE_LEVEL
                        )
                    expected[fn] = (len(data), zlib.crc32(data) & 0xFFFFFFFF, zi.compress_type)
                    if fn.endswith(".jar") and not zi.is_dir():
                        nested_jars.append(fn)

        with zipfile.ZipFile(tmp_path, "r") as vzf:
            bad = vzf.testzip()
            if bad is not None:
                raise PatchError(f"Corrupt ZIP entry after rewrite: {jar_path.name}::{bad}")
            out_names = {vi.filename for vi in vzf.infolist()}
            if out_names != set(expected):
                raise PatchError(f"Entry count mismatch after rewrite in {jar_path.name}")
            for fn, exp_meta in expected.items():
                vi = vzf.getinfo(fn)
                if (vi.file_size, vi.CRC, vi.compress_type) != exp_meta:
                    raise PatchError(
                        f"Metadata mismatch {jar_path.name}::{fn}: "
                        f"{(vi.file_size, vi.CRC, vi.compress_type)} != {exp_meta}"
                    )
            for nfn in nested_jars:
                with zipfile.ZipFile(io.BytesIO(vzf.read(nfn)), "r") as nzf:
                    if nzf.testzip() is not None:
                        raise PatchError(f"Corrupt nested jar {jar_path.name}!{nfn}")

        new_size = tmp_path.stat().st_size
        atomic_replace(tmp_path, jar_path)
        return orig_size, new_size
    finally:
        tmp_path.unlink(missing_ok=True)


def collect_targets(paths: list[str]) -> list[Path]:
    found: dict[str, Path] = {}
    for raw in paths:
        p = Path(raw)
        if p.is_dir():
            for name in TARGET_JARS:
                cand = p / name
                if cand.is_file():
                    found[name] = cand
        elif p.is_file() and p.name in JAR_OPS:
            found[p.name] = p
    missing = [name for name in TARGET_JARS if name not in found]
    if missing and any(Path(r).is_dir() for r in paths):
        raise PatchError(f"Missing target jar(s): {', '.join(missing)}")
    return [found[name] for name in TARGET_JARS if name in found]


def process_jar(jar_path: Path, asm_jars: list[Path], apply: bool) -> int:
    ops = JAR_OPS[jar_path.name]
    with zipfile.ZipFile(jar_path, "r") as zf:
        sigs = [n for n in zf.namelist() if SIG_RE.match(n)]
        if sigs:
            raise PatchError(f"Signed jar not supported: {jar_path.name} ({sigs[0]})")
        names = set(zf.namelist())
        jobs: list[tuple[str, bytes]] = []
        cls_paths: list[str] = []
        for op, cls in ops:
            cp = cls + ".class"
            if cp not in names:
                raise PatchError(f"Missing class {jar_path.name}::{cp}")
            jobs.append((op, zf.read(cp)))
            cls_paths.append(cp)

    results = run_asm_jobs(jobs, asm_jars)
    updates: dict[str, bytes] = {}
    details: list[str] = []
    for (op, _), cp, (cnt, new_bytes) in zip(ops, cls_paths, results):
        if cnt > 0:
            updates[cp] = new_bytes
            details.append(f"{op}={cnt}")

    if not updates:
        print(f"[OK] {jar_path.name}: up to date ({len(ops)} class checks passed)")
        return 0

    tag = "PATCH" if apply else "PENDING"
    if apply:
        before, after = write_and_verify_jar(jar_path, updates)
        print(
            f"[{tag}] {jar_path.name}: {len(updates)} class(es) ({', '.join(details)}), "
            f"{before:,} -> {after:,} B ({after - before:+,d} B)"
        )
    else:
        print(f"[{tag}] {jar_path.name}: {len(updates)} class(es) ({', '.join(details)})")
    return len(updates)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Swarm Phase 2i Supplementaries FallingUrnEntity / UrnBlock patcher."
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--apply", nargs="+", metavar="PATH", help="Mods dir or target jar(s) to patch.")
    group.add_argument("--check", nargs="+", metavar="PATH", help="Mods dir or target jar(s) to check.")
    parser.add_argument("--asm-dir", default=None, help="Directory containing OW2 ASM 9.x jars.")
    args = parser.parse_args(argv)

    try:
        asm_jars = find_asm_jars(args.asm_dir)
        targets = collect_targets(args.apply if args.apply else args.check)
        if not targets:
            raise PatchError("No target jars matched.")
        pending = 0
        for jp in targets:
            pending += bool(process_jar(jp, asm_jars, bool(args.apply)))
    except PatchError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    mode = "apply" if args.apply else "check"
    print(f"P2i-Supp {mode}: {len(targets)} jar(s), {pending} {'patched' if args.apply else 'pending'}, 0 failed.")
    if not args.apply and pending > 0:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
