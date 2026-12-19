#!/usr/bin/env python3
"""Swarm Phase 2k-1 NTGL DeathFxRenderer.createDeathEffectClient null-guard patcher for MC 26.4.

Target: MC 26.4 / NeoForge 26.4.0.32-beta, ntgl-26.4-3.1.8.jar.
Deterministic, idempotent --apply / --check script using OW2 ASM 9.x.
Every modified class is verified with CheckClassAdapter(..., true); archives are
written with ZIP_DEFLATED level 6 preserving existing ZIP_STORED entries, verified
with testzip() and full entry (file_size, CRC32, compress_type) checks plus
nested-jar testzip() before atomic replacement.

Root cause (Run B9c & B9d latest.log, NetworkRegistry ERROR):
  Failed to process a synchronized task of the payload: ntgl:s2c_message_entity_death_fx
  java.lang.NullPointerException: Cannot invoke "LivingEntity.getX()" because "entity" is null
    at DeathFxRenderer.createDeathEffectClient(DeathFxRenderer.java:68)
    at ClientPlayHandler.handleEntityDeathFx(ClientPlayHandler.java:171)
  ClientPlayHandler.handleEntityDeathFx looks up `level.getEntity(msg.getEntityId())`
  which returns null when the entity was already removed on the client, and passes it
  straight to DeathFxRenderer.createDeathEffectClient without a null check.

Fix (1 jar, 1 class, 1 method):
  com/nukateam/ntgl/client/render/renderers/misc/DeathFxRenderer.createDeathEffectClient(
      LivingEntity, GoreData)V:
    prepend   if (entity == null || data == null) return;
    using two IFNONNULL branches and one explicit F_NEW frame (no new helper method).

Usage:
  python -B port/tools/patch_swarm_p2k_ntgl_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]
  python -B port/tools/patch_swarm_p2k_ntgl_26_4.py --check <mods_dir_or_jar>... [--asm-dir <path>]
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

NTGL_JAR = "ntgl-26.4-3.1.8.jar"
TARGET_JARS = (NTGL_JAR,)
DEFLATE_LEVEL = 6
ENTRY_TIME = (2026, 4, 1, 0, 0, 0)
SIG_RE = re.compile(r"^META-INF/[^/]+\.(?:SF|RSA|DSA|EC)$", re.IGNORECASE)

JAR_OPS: dict[str, tuple[tuple[str, str], ...]] = {
    NTGL_JAR: (
        ("death_fx_null_guard", "com/nukateam/ntgl/client/render/renderers/misc/DeathFxRenderer"),
        ("approach_signed_zero", "com/nukateam/ntgl/client/util/handler/WeaponRenderingHandler"),
    ),
}

JAVA_SOURCE = r"""
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.util.CheckClassAdapter;

public final class SwarmP2kNtgl {
    private static final String LIVING = "net/minecraft/world/entity/LivingEntity";
    private static final String GORE = "com/nukateam/ntgl/common/foundation/entity/projectile/GoreData";
    private static final String DESC = "(L" + LIVING + ";L" + GORE + ";)V";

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
                case "death_fx_null_guard" -> patchDeathFx(cn);
                case "approach_signed_zero" -> patchApproach(cn);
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

    private static AbstractInsnNode firstReal(InsnList list) {
        AbstractInsnNode cur = list.getFirst();
        while (cur != null && cur.getOpcode() < 0) {
            cur = cur.getNext();
        }
        return cur;
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode insn) {
        AbstractInsnNode cur = insn == null ? null : insn.getNext();
        while (cur != null && cur.getOpcode() < 0) {
            cur = cur.getNext();
        }
        return cur;
    }

    private static int patchDeathFx(ClassNode cn) {
        MethodNode mn = null;
        for (MethodNode m : cn.methods) {
            if (m.name.equals("createDeathEffectClient") && m.desc.equals(DESC)) {
                mn = m;
                break;
            }
        }
        if (mn == null) {
            throw new IllegalStateException("Missing createDeathEffectClient" + DESC);
        }
        AbstractInsnNode i0 = firstReal(mn.instructions);
        AbstractInsnNode i1 = nextReal(i0);
        AbstractInsnNode i2 = nextReal(i1);
        AbstractInsnNode i3 = nextReal(i2);
        AbstractInsnNode i4 = nextReal(i3);
        if (i0 instanceof VarInsnNode v0 && v0.getOpcode() == Opcodes.ALOAD && v0.var == 0
                && i1 instanceof JumpInsnNode j1 && j1.getOpcode() == Opcodes.IFNULL
                && i2 instanceof VarInsnNode v2 && v2.getOpcode() == Opcodes.ALOAD && v2.var == 1
                && i3 instanceof JumpInsnNode j3 && j3.getOpcode() == Opcodes.IFNONNULL
                && i4 != null && i4.getOpcode() == Opcodes.RETURN) {
            return 0;
        }
        // Prepend: if (entity == null || data == null) return;
        LabelNode retLabel = new LabelNode();
        LabelNode okLabel = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new JumpInsnNode(Opcodes.IFNULL, retLabel));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 1));
        guard.add(new JumpInsnNode(Opcodes.IFNONNULL, okLabel));
        guard.add(retLabel);
        guard.add(new FrameNode(Opcodes.F_NEW, 2, new Object[] {LIVING, GORE}, 0, new Object[0]));
        guard.add(new InsnNode(Opcodes.RETURN));
        guard.add(okLabel);
        guard.add(new FrameNode(Opcodes.F_NEW, 2, new Object[] {LIVING, GORE}, 0, new Object[0]));
        mn.instructions.insert(guard);
        return 1;
    }

    private static final String MTH = "net/minecraft/util/Mth";
    private static final String APPROACH_NAME = "approach";
    private static final String APPROACH_DESC = "(FFF)F";
    private static final String SAFE_APPROACH = "oalgo$safeApproach";

    private static int patchApproach(ClassNode cn) {
        boolean hasHelper = false;
        for (MethodNode m : cn.methods) {
            if (m.name.equals(SAFE_APPROACH) && m.desc.equals(APPROACH_DESC)) {
                hasHelper = true;
                break;
            }
        }
        int sites = 0;
        int already = 0;
        for (MethodNode m : cn.methods) {
            if (m.name.equals(SAFE_APPROACH) || m.instructions == null) {
                continue;
            }
            for (AbstractInsnNode insn : m.instructions.toArray()) {
                if (!(insn instanceof MethodInsnNode mi) || mi.getOpcode() != Opcodes.INVOKESTATIC) {
                    continue;
                }
                if (mi.owner.equals(MTH) && mi.name.equals(APPROACH_NAME) && mi.desc.equals(APPROACH_DESC)) {
                    mi.owner = cn.name;
                    mi.name = SAFE_APPROACH;
                    sites++;
                } else if (mi.owner.equals(cn.name) && mi.name.equals(SAFE_APPROACH) && mi.desc.equals(APPROACH_DESC)) {
                    already++;
                }
            }
        }
        if (sites == 0) {
            if (already > 0 && hasHelper) {
                return 0;
            }
            throw new IllegalStateException("No Mth.approach(FFF)F call sites found in " + cn.name);
        }
        if (hasHelper) {
            throw new IllegalStateException("Helper already present with unpatched Mth.approach call sites");
        }
        // Canonicalize -0.0f -> +0.0f via IEEE-754 addition with +0.0f (JLS 15.18.2)
        MethodNode helper = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                SAFE_APPROACH, APPROACH_DESC, null, null);
        helper.instructions.add(new VarInsnNode(Opcodes.FLOAD, 0));
        helper.instructions.add(new InsnNode(Opcodes.FCONST_0));
        helper.instructions.add(new InsnNode(Opcodes.FADD));
        helper.instructions.add(new VarInsnNode(Opcodes.FLOAD, 1));
        helper.instructions.add(new InsnNode(Opcodes.FCONST_0));
        helper.instructions.add(new InsnNode(Opcodes.FADD));
        helper.instructions.add(new VarInsnNode(Opcodes.FLOAD, 2));
        helper.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MTH, APPROACH_NAME, APPROACH_DESC, false));
        helper.instructions.add(new InsnNode(Opcodes.FRETURN));
        helper.maxStack = 3;
        helper.maxLocals = 3;
        cn.methods.add(helper);
        return sites;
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
    with tempfile.TemporaryDirectory(prefix="swarm_p2k_ntgl_") as td:
        tmp = Path(td)
        (tmp / "SwarmP2kNtgl.java").write_text(JAVA_SOURCE, encoding="utf-8", newline="\n")
        cli: list[str] = []
        for idx, (op, data) in enumerate(jobs):
            (tmp / f"{idx}.class").write_bytes(data)
            cli.extend([op, f"{idx}.class"])
        cp = os.pathsep.join(str(p.resolve()) for p in asm_jars)
        res = subprocess.run(
            [find_jdk_java(), "-cp", cp, "SwarmP2kNtgl.java", *cli],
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
        description="Swarm Phase 2k NTGL DeathFxRenderer null-entity/data guard patcher."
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
    print(f"P2k-Ntgl {mode}: {len(targets)} jar(s), {pending} {'patched' if args.apply else 'pending'}, 0 failed.")
    if not args.apply and pending > 0:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
