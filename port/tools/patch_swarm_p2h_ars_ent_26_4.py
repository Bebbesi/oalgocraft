#!/usr/bin/env python3
"""Swarm Phase 2h-6 (#404 / #400) Ars Nouveau spell-entity emitter/sound patcher.

Target: MC 26.4 / NeoForge 26.4.0.32-beta.
Deterministic, idempotent --apply / --check script using OW2 ASM 9.x.
Every modified class is verified with CheckClassAdapter(..., true); archives are
written with ZIP_DEFLATED level 6 preserving existing ZIP_STORED entries (including
the 3 nested Jar-in-Jar archives), verified with testzip() and full entry
(file_size, CRC32, compress_type) checks plus nested-jar testzip() before atomic
replacement.

Root cause:
  EntityProjectileSpell defines a non-null default SpellResolver in synched data,
  but its ParticleEmitter fields (resolveEmitter, tickEmitter, onSpawnEmitter,
  flairEmitter) and ConfiguredSpellSound fields (castSound, resolveSound) are only
  populated inside buildEmitters() (called from setResolver() and client-only
  playParticles()). When a spell projectile entity is spawned via the default
  (EntityType, Level) constructor (e.g. /summon, bare load, or gravity-driven
  ars_nouveau:arcing_spell_proj hitting a block on the server before setResolver),
  resolveEmitter and resolveSound remain null and crash with NullPointerException
  (e.g. EntityProjectileSpell.onHit:412 resolveEmitter.setPosition(Vec3)).

Fixes applied (1 jar, 4 classes, 5 methods, 4 synthetic helpers, 18 call sites):
  ars_nouveau-26.4-5.14.0.jar:
    - EntityProjectileSpell:
        Add 4 public static synthetic null-safe forwarding helpers:
          oalgo$safeSetPosition(ParticleEmitter, Vec3)V
          oalgo$safeSetPositionOffset(ParticleEmitter, Vec3)V
          oalgo$safeTick(ParticleEmitter, Level)V
          oalgo$safePlaySound(ConfiguredSpellSound, Level, double, double, double)V
        Redirect:
          * onHit(HitResult)V: 1x ParticleEmitter.setPosition(Vec3)V
          * sendResolveParticles()V: 1x ParticleEmitter.tick(Level)V
            (resolveSound in sendResolveParticles is already null-guarded.)
    - EntityOrbitProjectile:
        * onHit(HitResult)V: 2x ParticleEmitter.tick, 2x ConfiguredSpellSound.playSound
    - EntityLingeringSpell:
        * castSpells()V: 2x ParticleEmitter.setPositionOffset, 2x ParticleEmitter.tick,
          2x ConfiguredSpellSound.playSound
    - EntityWallSpell:
        * castSpells()V: 2x ParticleEmitter.setPositionOffset, 2x ParticleEmitter.tick,
          2x ConfiguredSpellSound.playSound
  Redirecting INVOKEVIRTUAL -> INVOKESTATIC with matching argument stacks leaves
  every existing caller method's control flow and StackMapTable untouched.

Usage:
  python -B port/tools/patch_swarm_p2h_ars_ent_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]
  python -B port/tools/patch_swarm_p2h_ars_ent_26_4.py --check <mods_dir_or_jar>... [--asm-dir <path>]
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

ARS_JAR = "ars_nouveau-26.4-5.14.0.jar"
TARGET_JARS = (ARS_JAR,)
DEFLATE_LEVEL = 6
ENTRY_TIME = (2026, 4, 1, 0, 0, 0)
SIG_RE = re.compile(r"^META-INF/[^/]+\.(?:SF|RSA|DSA|EC)$", re.IGNORECASE)

JAR_OPS: dict[str, tuple[tuple[str, str], ...]] = {
    ARS_JAR: (
        ("projectile_spell", "com/hollingsworth/arsnouveau/common/entity/EntityProjectileSpell"),
        ("orbit_projectile", "com/hollingsworth/arsnouveau/common/entity/EntityOrbitProjectile"),
        ("lingering_spell", "com/hollingsworth/arsnouveau/common/entity/EntityLingeringSpell"),
        ("wall_spell", "com/hollingsworth/arsnouveau/common/entity/EntityWallSpell"),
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
 * and prints one integer (edits applied: 0 = already patched, >0 = patched) per job.
 */
public final class SwarmP2hArsEnt {
    private static final String PROJ = "com/hollingsworth/arsnouveau/common/entity/EntityProjectileSpell";
    private static final String EMITTER = "com/hollingsworth/arsnouveau/api/particle/ParticleEmitter";
    private static final String SOUND = "com/hollingsworth/arsnouveau/api/sound/ConfiguredSpellSound";
    private static final String VEC3 = "net/minecraft/world/phys/Vec3";
    private static final String LEVEL = "net/minecraft/world/level/Level";
    private static final String HIT_DESC = "(Lnet/minecraft/world/phys/HitResult;)V";

    private static final String D_VEC3_V = "(L" + VEC3 + ";)V";
    private static final String D_LEVEL_V = "(L" + LEVEL + ";)V";
    private static final String D_SOUND_V = "(L" + LEVEL + ";DDD)V";

    private static final String H_SET_POS = "oalgo$safeSetPosition";
    private static final String H_SET_OFF = "oalgo$safeSetPositionOffset";
    private static final String H_TICK = "oalgo$safeTick";
    private static final String H_PLAY_SND = "oalgo$safePlaySound";

    private static final String HD_SET_POS = "(L" + EMITTER + ";L" + VEC3 + ";)V";
    private static final String HD_SET_OFF = "(L" + EMITTER + ";L" + VEC3 + ";)V";
    private static final String HD_TICK = "(L" + EMITTER + ";L" + LEVEL + ";)V";
    private static final String HD_PLAY_SND = "(L" + SOUND + ";L" + LEVEL + ";DDD)V";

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
                case "projectile_spell" -> patchProjectileSpell(cn);
                case "orbit_projectile" -> patchOrbitProjectile(cn);
                case "lingering_spell" -> patchLingeringSpell(cn);
                case "wall_spell" -> patchWallSpell(cn);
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

    private static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) {
                return true;
            }
        }
        return false;
    }

    private static MethodNode requireMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) {
                return mn;
            }
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    private static int ensureUnaryRefHelper(
            ClassNode cn, String helperName, String helperDesc,
            String targetOwner, String targetName, String targetDesc, String argType) {
        if (hasMethod(cn, helperName, helperDesc)) {
            return 0;
        }
        MethodNode mn = new MethodNode(
                Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                helperName, helperDesc, null, null);
        LabelNode end = new LabelNode();
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNULL, end));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, targetOwner, targetName, targetDesc, false));
        mn.instructions.add(end);
        mn.instructions.add(new FrameNode(
                Opcodes.F_NEW, 2, new Object[] { targetOwner, argType }, 0, new Object[0]));
        mn.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(mn);
        return 1;
    }

    private static int ensurePlaySoundHelper(ClassNode cn) {
        if (hasMethod(cn, H_PLAY_SND, HD_PLAY_SND)) {
            return 0;
        }
        MethodNode mn = new MethodNode(
                Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                H_PLAY_SND, HD_PLAY_SND, null, null);
        LabelNode end = new LabelNode();
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNULL, end));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new VarInsnNode(Opcodes.DLOAD, 2));
        mn.instructions.add(new VarInsnNode(Opcodes.DLOAD, 4));
        mn.instructions.add(new VarInsnNode(Opcodes.DLOAD, 6));
        mn.instructions.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, SOUND, "playSound", D_SOUND_V, false));
        mn.instructions.add(end);
        mn.instructions.add(new FrameNode(
                Opcodes.F_NEW,
                5,
                new Object[] { SOUND, LEVEL, Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE },
                0,
                new Object[0]));
        mn.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(mn);
        return 1;
    }

    private static int redirectCalls(
            ClassNode cn, String methodName, String methodDesc,
            String oldOwner, String oldName, String oldDesc,
            String helperName, String helperDesc, int expectedTotal) {
        MethodNode mn = requireMethod(cn, methodName, methodDesc);
        int oldHits = 0;
        int newHits = 0;
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (!(insn instanceof MethodInsnNode mi)) {
                continue;
            }
            if (mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && mi.owner.equals(oldOwner)
                    && mi.name.equals(oldName)
                    && mi.desc.equals(oldDesc)) {
                mi.setOpcode(Opcodes.INVOKESTATIC);
                mi.owner = PROJ;
                mi.name = helperName;
                mi.desc = helperDesc;
                mi.itf = false;
                oldHits++;
            } else if (mi.getOpcode() == Opcodes.INVOKESTATIC
                    && mi.owner.equals(PROJ)
                    && mi.name.equals(helperName)
                    && mi.desc.equals(helperDesc)) {
                newHits++;
            }
        }
        if (oldHits + newHits != expectedTotal) {
            throw new IllegalStateException(
                    "Unexpected call count in " + cn.name + "." + methodName + methodDesc
                            + " for " + oldOwner + "." + oldName + oldDesc
                            + ": old=" + oldHits + " new=" + newHits + " expected=" + expectedTotal);
        }
        return oldHits;
    }

    private static int patchProjectileSpell(ClassNode cn) {
        int c = 0;
        c += ensureUnaryRefHelper(cn, H_SET_POS, HD_SET_POS, EMITTER, "setPosition", D_VEC3_V, VEC3);
        c += ensureUnaryRefHelper(cn, H_SET_OFF, HD_SET_OFF, EMITTER, "setPositionOffset", D_VEC3_V, VEC3);
        c += ensureUnaryRefHelper(cn, H_TICK, HD_TICK, EMITTER, "tick", D_LEVEL_V, LEVEL);
        c += ensurePlaySoundHelper(cn);
        c += redirectCalls(cn, "onHit", HIT_DESC, EMITTER, "setPosition", D_VEC3_V, H_SET_POS, HD_SET_POS, 1);
        c += redirectCalls(cn, "sendResolveParticles", "()V", EMITTER, "tick", D_LEVEL_V, H_TICK, HD_TICK, 1);
        return c;
    }

    private static int patchOrbitProjectile(ClassNode cn) {
        int c = 0;
        c += redirectCalls(cn, "onHit", HIT_DESC, EMITTER, "tick", D_LEVEL_V, H_TICK, HD_TICK, 2);
        c += redirectCalls(cn, "onHit", HIT_DESC, SOUND, "playSound", D_SOUND_V, H_PLAY_SND, HD_PLAY_SND, 2);
        return c;
    }

    private static int patchLingeringSpell(ClassNode cn) {
        int c = 0;
        c += redirectCalls(cn, "castSpells", "()V", EMITTER, "setPositionOffset", D_VEC3_V, H_SET_OFF, HD_SET_OFF, 2);
        c += redirectCalls(cn, "castSpells", "()V", EMITTER, "tick", D_LEVEL_V, H_TICK, HD_TICK, 2);
        c += redirectCalls(cn, "castSpells", "()V", SOUND, "playSound", D_SOUND_V, H_PLAY_SND, HD_PLAY_SND, 2);
        return c;
    }

    private static int patchWallSpell(ClassNode cn) {
        int c = 0;
        c += redirectCalls(cn, "castSpells", "()V", EMITTER, "setPositionOffset", D_VEC3_V, H_SET_OFF, HD_SET_OFF, 2);
        c += redirectCalls(cn, "castSpells", "()V", EMITTER, "tick", D_LEVEL_V, H_TICK, HD_TICK, 2);
        c += redirectCalls(cn, "castSpells", "()V", SOUND, "playSound", D_SOUND_V, H_PLAY_SND, HD_PLAY_SND, 2);
        return c;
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
    with tempfile.TemporaryDirectory(prefix="swarm_p2h_ars_") as td:
        tmp = Path(td)
        (tmp / "SwarmP2hArsEnt.java").write_text(JAVA_SOURCE, encoding="utf-8", newline="\n")
        cli: list[str] = []
        for idx, (op, data) in enumerate(jobs):
            (tmp / f"{idx}.class").write_bytes(data)
            cli.extend([op, f"{idx}.class"])
        cp = os.pathsep.join(str(p.resolve()) for p in asm_jars)
        res = subprocess.run(
            [find_jdk_java(), "-cp", cp, "SwarmP2hArsEnt.java", *cli],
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
        description="Swarm Phase 2h Ars Nouveau spell-entity emitter/sound patcher."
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
    print(f"P2h-ArsEnt {mode}: {len(targets)} jar(s), {pending} {'patched' if args.apply else 'pending'}, 0 failed.")
    if not args.apply and pending > 0:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
