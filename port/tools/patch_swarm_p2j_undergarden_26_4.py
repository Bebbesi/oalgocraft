#!/usr/bin/env python3
"""Swarm Phase 2j-1 The Undergarden particle-provider null-SpriteSet patcher for MC 26.4.

Target: MC 26.4 / NeoForge 26.4.0.32-beta, The_Undergarden-26.4-0.9.9.jar.
Deterministic, idempotent --apply / --check script using OW2 ASM 9.x.
Every modified class is verified with CheckClassAdapter(..., true); archives are
written with ZIP_DEFLATED level 6 preserving existing ZIP_STORED entries, verified
with testzip() and full entry (file_size, CRC32, compress_type) checks plus
nested-jar testzip() before atomic replacement.

Root cause (Run B9a, crash-2026-12-19_01.24.07-client.txt):
  UGClientRegistrationEvents.registerParticle(RegisterHelper, ParticleType,
  Function<SpriteSet, ParticleProvider>) registers every sprite-based Undergarden
  particle provider via   helper.register(key, (ParticleProvider) fn.apply(null)),
  i.e. every provider is constructed with a NULL SpriteSet that is never bound to the
  texture atlas. The first spawn of such a particle dereferences the null SpriteSet:
    NullPointerException: Cannot invoke "SpriteSet.get(RandomSource)" because
    "this.sprites" is null  at SmogParticle$Provider.createParticle(SmogParticle.java:56)
    <- SmogVentBlockEntity.tick -> ClientLevel.addAlwaysVisibleParticle
  (a client crash every time an Undergarden smog vent, and every other sprite-based
  Undergarden particle, spawns a particle).

Fix (1 jar, 1 class, 1 site + 2 synthetic helpers):
  quek/undergarden/client/event/UGClientRegistrationEvents.registerParticle(
      RegisterHelper, ParticleType, Function)V:
    replace   fn.apply(null)
    with      oalgo$spriteProvider(type, fn)  ==
              ParticleResources.instantiateSpriteParticleRegistration(type,
                  (SpriteSet s) -> (ParticleProvider) fn.apply(s))
    (the NeoForge 26.4 API used by AE2, Quark, Mekanism, Farmer's Delight, ... that
    creates the MutableSpriteSet, records it in ParticleResources.SPRITE_SETS so the
    particle atlas reload rebinds its sprites, and instantiates the provider with it.)
    Adds private static synthetic oalgo$spriteProvider and oalgo$spriteReg (invokedynamic
    LambdaMetafactory adapter). 0 branches, 0 StackMapFrames added.

Usage:
  python -B port/tools/patch_swarm_p2j_undergarden_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]
  python -B port/tools/patch_swarm_p2j_undergarden_26_4.py --check <mods_dir_or_jar>... [--asm-dir <path>]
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

UG_JAR = "The_Undergarden-26.4-0.9.9.jar"
TARGET_JARS = (UG_JAR,)
DEFLATE_LEVEL = 6
ENTRY_TIME = (2026, 4, 1, 0, 0, 0)
SIG_RE = re.compile(r"^META-INF/[^/]+\.(?:SF|RSA|DSA|EC)$", re.IGNORECASE)

JAR_OPS: dict[str, tuple[tuple[str, str], ...]] = {
    UG_JAR: (
        ("ug_sprite_provider", "quek/undergarden/client/event/UGClientRegistrationEvents"),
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
public final class SwarmP2jUg {
    private static final String REG_HELPER = "net/neoforged/neoforge/registries/RegisterEvent$RegisterHelper";
    private static final String PTYPE = "net/minecraft/core/particles/ParticleType";
    private static final String FUNCTION = "java/util/function/Function";
    private static final String SPRITE_SET = "net/minecraft/client/particle/SpriteSet";
    private static final String PPROVIDER = "net/minecraft/client/particle/ParticleProvider";
    private static final String PRESOURCES = "net/minecraft/client/particle/ParticleResources";
    private static final String SPRITE_REG = PRESOURCES + "$SpriteParticleRegistration";
    private static final String REGISTER_PARTICLE_DESC =
            "(L" + REG_HELPER + ";L" + PTYPE + ";L" + FUNCTION + ";)V";
    private static final String HELPER_NAME = "oalgo$spriteProvider";
    private static final String HELPER_DESC = "(L" + PTYPE + ";L" + FUNCTION + ";)L" + PPROVIDER + ";";
    private static final String ADAPTER_NAME = "oalgo$spriteReg";
    private static final String ADAPTER_DESC = "(L" + FUNCTION + ";L" + SPRITE_SET + ";)L" + PPROVIDER + ";";
    private static final String SAM_DESC = "(L" + SPRITE_SET + ";)L" + PPROVIDER + ";";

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
                case "ug_sprite_provider" -> patchSpriteProvider(cn);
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

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) {
                return mn;
            }
        }
        return null;
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode insn) {
        AbstractInsnNode cur = insn;
        while (cur != null && cur.getOpcode() < 0) {
            cur = cur.getNext();
        }
        return cur;
    }

    private static int patchSpriteProvider(ClassNode cn) {
        MethodNode target = findMethod(cn, "registerParticle", REGISTER_PARTICLE_DESC);
        if (target == null) {
            throw new IllegalStateException("Missing method " + cn.name + ".registerParticle" + REGISTER_PARTICLE_DESC);
        }
        if (findMethod(cn, HELPER_NAME, HELPER_DESC) != null) {
            // already patched: the call site must no longer pass a null SpriteSet
            for (AbstractInsnNode insn : target.instructions.toArray()) {
                if (insn.getOpcode() == Opcodes.ACONST_NULL) {
                    AbstractInsnNode n = nextReal(insn.getNext());
                    if (n instanceof MethodInsnNode mi && mi.owner.equals(FUNCTION) && mi.name.equals("apply")) {
                        throw new IllegalStateException("Helper present but registerParticle still applies null");
                    }
                }
            }
            return 0;
        }
        int sites = 0;
        for (AbstractInsnNode insn : target.instructions.toArray()) {
            if (insn.getOpcode() != Opcodes.ALOAD || ((VarInsnNode) insn).var != 2) {
                continue;
            }
            AbstractInsnNode n1 = nextReal(insn.getNext());
            if (n1 == null || n1.getOpcode() != Opcodes.ACONST_NULL) {
                continue;
            }
            AbstractInsnNode n2 = nextReal(n1.getNext());
            if (!(n2 instanceof MethodInsnNode mi)
                    || mi.getOpcode() != Opcodes.INVOKEINTERFACE
                    || !mi.owner.equals(FUNCTION)
                    || !mi.name.equals("apply")) {
                continue;
            }
            // [.., key, fn, null] --apply--> [.., key, Object]   ==>   [.., key, ParticleProvider]
            InsnList repl = new InsnList();
            repl.add(new VarInsnNode(Opcodes.ALOAD, 1));
            repl.add(new VarInsnNode(Opcodes.ALOAD, 2));
            repl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, HELPER_NAME, HELPER_DESC, false));
            target.instructions.insertBefore(insn, repl);
            target.instructions.remove(insn);
            target.instructions.remove(n1);
            target.instructions.remove(n2);
            sites++;
        }
        if (sites != 1) {
            throw new IllegalStateException("Expected exactly 1 'fn.apply(null)' site in registerParticle, got " + sites);
        }

        // private static synthetic ParticleProvider oalgo$spriteProvider(ParticleType, Function)
        MethodNode helper = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, HELPER_NAME, HELPER_DESC, null, null);
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        Handle metafactory = new Handle(
                Opcodes.H_INVOKESTATIC,
                "java/lang/invoke/LambdaMetafactory",
                "metafactory",
                "(Ljava/lang/invoke/MethodHandles$Lookup;Ljava/lang/String;Ljava/lang/invoke/MethodType;"
                        + "Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodHandle;Ljava/lang/invoke/MethodType;)"
                        + "Ljava/lang/invoke/CallSite;",
                false);
        Handle impl = new Handle(Opcodes.H_INVOKESTATIC, cn.name, ADAPTER_NAME, ADAPTER_DESC, false);
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        helper.instructions.add(new InvokeDynamicInsnNode(
                "create",
                "(L" + FUNCTION + ";)L" + SPRITE_REG + ";",
                metafactory,
                Type.getMethodType(SAM_DESC),
                impl,
                Type.getMethodType(SAM_DESC)));
        helper.instructions.add(new MethodInsnNode(
                Opcodes.INVOKESTATIC,
                PRESOURCES,
                "instantiateSpriteParticleRegistration",
                "(L" + PTYPE + ";L" + SPRITE_REG + ";)L" + PPROVIDER + ";",
                false));
        helper.instructions.add(new InsnNode(Opcodes.ARETURN));
        helper.maxStack = 2;
        helper.maxLocals = 2;
        cn.methods.add(helper);

        // private static synthetic ParticleProvider oalgo$spriteReg(Function, SpriteSet)
        MethodNode adapter = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, ADAPTER_NAME, ADAPTER_DESC, null, null);
        adapter.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        adapter.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        adapter.instructions.add(new MethodInsnNode(
                Opcodes.INVOKEINTERFACE, FUNCTION, "apply", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        adapter.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, PPROVIDER));
        adapter.instructions.add(new InsnNode(Opcodes.ARETURN));
        adapter.maxStack = 2;
        adapter.maxLocals = 2;
        cn.methods.add(adapter);
        return 1;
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
    with tempfile.TemporaryDirectory(prefix="swarm_p2j_ug_") as td:
        tmp = Path(td)
        (tmp / "SwarmP2jUg.java").write_text(JAVA_SOURCE, encoding="utf-8", newline="\n")
        cli: list[str] = []
        for idx, (op, data) in enumerate(jobs):
            (tmp / f"{idx}.class").write_bytes(data)
            cli.extend([op, f"{idx}.class"])
        cp = os.pathsep.join(str(p.resolve()) for p in asm_jars)
        res = subprocess.run(
            [find_jdk_java(), "-cp", cp, "SwarmP2jUg.java", *cli],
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
        description="Swarm Phase 2j The Undergarden null SpriteSet particle-provider patcher."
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
    print(f"P2j-Undergarden {mode}: {len(targets)} jar(s), {pending} {'patched' if args.apply else 'pending'}, 0 failed.")
    if not args.apply and pending > 0:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
