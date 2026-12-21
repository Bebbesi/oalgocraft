#!/usr/bin/env python3
"""p3g fix: Sound Physics Remastered NPE in `SoundPhysics.evaluateEnvironment` when `getLevelProxy()` is null.

Root cause (client log 2026-12-21, L12981-13012):
  During world load (before `LevelAccessUtils` has cached the cloned `ClientLevel`), the Sound engine thread
  runs `SoundPhysics.evaluateEnvironment`. It checks `player == null || level == null`, but does NOT check
  `getLevelProxy() == null`. At `SoundPhysics.java:295`, `getLevelProxy().getFluidState(soundBlockPos)` throws:
    `NullPointerException: Cannot invoke "ClientLevelProxy.getFluidState(BlockPos)" because the return value
     of "SoundPhysics.getLevelProxy()" is null`
  (while `RaycastUtils.rayCast`, `getBlockReflectivity`, and `runOcclusion` already guard against null).

Fix (idempotent, deterministic, OW2 ASM 9.x + CheckClassAdapter + BasicVerifier):
  In `com/sonicether/soundphysics/SoundPhysics.class`:
  1. Immediately after the `if (player == null || level == null)` guard in `evaluateEnvironment`, also check
     `if (getLevelProxy() == null)` and branch to the existing `setDefaultEnvironment(source, directGainScale);
     return null;` early-exit block (avoiding wasted raycasts and repeated missing-proxy warnings during load).
  2. Replace `invokeinterface ClientLevelProxy.getFluidState(BlockPos)FluidState` in `evaluateEnvironment`
     with a synthetic static null-safe helper `oalgo$safeGetFluidState(ClientLevelProxy, BlockPos)FluidState`
     returning `Fluids.EMPTY.defaultFluidState()` if `proxy == null` (eliminating any cross-thread TOCTOU race
     if `ClientLevel` unloads concurrently between the entry check and line 295).

Usage:
  python -B port/tools/patch_swarm_p3g_soundphysics_levelproxy_null_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]
  python -B port/tools/patch_swarm_p3g_soundphysics_levelproxy_null_26_4.py --check <mods_dir_or_jar>... [--asm-dir <path>]
Exit code: 0 up to date or applied, 1 pending changes (--check), 2 error.
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import tempfile
import time
import zipfile
import zlib
from pathlib import Path

HELPER = "PatchSoundPhysicsNullProxy"
TARGET_CLASS = "com/sonicether/soundphysics/SoundPhysics.class"
DEFLATE_LEVEL = 6
ENTRY_TIME = (2026, 4, 1, 0, 0, 0)
SIG_RE = re.compile(r"^META-INF/[^/]+\.(?:SF|RSA|DSA|EC)$", re.IGNORECASE)
DEFAULT_ASM_DIRS = [
    os.path.join(os.environ.get("LOCALAPPDATA", ""), "OalgoCraft", "_client", "libraries", "org", "ow2", "asm"),
    os.path.join(os.environ.get("USERPROFILE", ""), "Documents", "OalgoCraft Server", "libraries", "org", "ow2", "asm"),
]

JAVA_SRC = r"""
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchSoundPhysicsNullProxy {
    static final String SP = "com/sonicether/soundphysics/SoundPhysics";
    static final String CLP = "com/sonicether/soundphysics/world/ClientLevelProxy";
    static final String BLOCK_POS = "net/minecraft/core/BlockPos";
    static final String FLUID_STATE = "net/minecraft/world/level/material/FluidState";
    static final String FLUID = "net/minecraft/world/level/material/Fluid";
    static final String FLUIDS = "net/minecraft/world/level/material/Fluids";
    static final String EVAL_DESC =
        "(IDDDLnet/minecraft/sounds/SoundSource;Lnet/minecraft/resources/Identifier;F)Lnet/minecraft/world/phys/Vec3;";
    static final String PROXY_GET_DESC = "()L" + CLP + ";";
    static final String FLUID_STATE_DESC = "(L" + BLOCK_POS + ";)L" + FLUID_STATE + ";";
    static final String SAFE_HELPER = "oalgo$safeGetFluidState";
    static final String SAFE_HELPER_DESC = "(L" + CLP + ";L" + BLOCK_POS + ";)L" + FLUID_STATE + ";";

    static AbstractInsnNode nextReal(AbstractInsnNode i) {
        for (i = i.getNext(); i != null && i.getOpcode() < 0; i = i.getNext()) {}
        return i;
    }

    static MethodNode buildSafeFluidStateHelper() {
        // private static synthetic FluidState oalgo$safeGetFluidState(ClientLevelProxy proxy, BlockPos pos) {
        //     if (proxy == null) return Fluids.EMPTY.defaultFluidState();
        //     return proxy.getFluidState(pos);
        // }
        MethodNode mn = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            SAFE_HELPER, SAFE_HELPER_DESC, null, null);
        InsnList il = mn.instructions;
        LabelNode lNonNull = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lNonNull));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, FLUIDS, "EMPTY", "L" + FLUID + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FLUID, "defaultFluidState", "()L" + FLUID_STATE + ";", false));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(lNonNull);
        il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{CLP, BLOCK_POS}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, CLP, "getFluidState", FLUID_STATE_DESC, true));
        il.add(new InsnNode(Opcodes.ARETURN));
        return mn;
    }

    public static void main(String[] args) throws Exception {
        String jarPath = args[0];
        Path outDir = Path.of(args[1]);
        boolean apply = args.length >= 3 && "apply".equals(args[2]);
        try (ZipFile z = new ZipFile(jarPath)) {
            ZipEntry ze = z.getEntry("com/sonicether/soundphysics/SoundPhysics.class");
            if (ze == null) {
                throw new IllegalStateException("Missing SoundPhysics.class");
            }
            byte[] raw = z.getInputStream(ze).readAllBytes();
            ClassReader cr = new ClassReader(raw);
            ClassNode cn = new ClassNode(Opcodes.ASM9);
            cr.accept(cn, ClassReader.EXPAND_FRAMES);

            MethodNode eval = null;
            boolean hasHelper = false;
            for (MethodNode m : cn.methods) {
                if ("evaluateEnvironment".equals(m.name) && EVAL_DESC.equals(m.desc)) {
                    eval = m;
                } else if (SAFE_HELPER.equals(m.name) && SAFE_HELPER_DESC.equals(m.desc)) {
                    hasHelper = true;
                }
            }
            if (eval == null) {
                throw new IllegalStateException("Missing SoundPhysics.evaluateEnvironment");
            }

            // Locate the initial player == null || level == null guard:
            //   aload 10; ifnull L_default; aload 11; ifnonnull L_continue; L_default: ... L_continue:
            JumpInsnNode ifPlayerNull = null;
            JumpInsnNode ifLevelNonNull = null;
            for (AbstractInsnNode n = eval.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof VarInsnNode v1 && v1.getOpcode() == Opcodes.ALOAD && v1.var == 10) {
                    AbstractInsnNode j1 = nextReal(v1);
                    if (j1 instanceof JumpInsnNode jn1 && jn1.getOpcode() == Opcodes.IFNULL) {
                        AbstractInsnNode v2 = nextReal(jn1);
                        if (v2 instanceof VarInsnNode vv2 && vv2.getOpcode() == Opcodes.ALOAD && vv2.var == 11) {
                            AbstractInsnNode j2 = nextReal(vv2);
                            if (j2 instanceof JumpInsnNode jn2 && jn2.getOpcode() == Opcodes.IFNONNULL) {
                                ifPlayerNull = jn1;
                                ifLevelNonNull = jn2;
                                break;
                            }
                        }
                    }
                }
            }
            if (ifPlayerNull == null || ifLevelNonNull == null) {
                throw new IllegalStateException("Missing player/level null guard in evaluateEnvironment");
            }
            LabelNode defaultLabel = ifPlayerNull.label;
            LabelNode continueLabel = ifLevelNonNull.label;
            AbstractInsnNode firstAfterContinue = nextReal(continueLabel);
            boolean hasEntryGuard = firstAfterContinue instanceof MethodInsnNode mi
                && mi.getOpcode() == Opcodes.INVOKESTATIC
                && SP.equals(mi.owner)
                && "getLevelProxy".equals(mi.name)
                && PROXY_GET_DESC.equals(mi.desc)
                && nextReal(mi) instanceof JumpInsnNode jn
                && jn.getOpcode() == Opcodes.IFNULL
                && jn.label == defaultLabel;

            int rawFluidCalls = 0;
            int safeFluidCalls = 0;
            for (AbstractInsnNode n : eval.instructions.toArray()) {
                if (n instanceof MethodInsnNode mi) {
                    if (mi.getOpcode() == Opcodes.INVOKEINTERFACE && CLP.equals(mi.owner)
                        && "getFluidState".equals(mi.name) && FLUID_STATE_DESC.equals(mi.desc)) {
                        rawFluidCalls++;
                    } else if (mi.getOpcode() == Opcodes.INVOKESTATIC && SP.equals(mi.owner)
                        && SAFE_HELPER.equals(mi.name) && SAFE_HELPER_DESC.equals(mi.desc)) {
                        safeFluidCalls++;
                    }
                }
            }

            if (hasEntryGuard && hasHelper && rawFluidCalls == 0 && safeFluidCalls == 1) {
                System.out.println("SITES 0");
                return;
            }
            if (hasEntryGuard || hasHelper || rawFluidCalls != 1 || safeFluidCalls != 0) {
                throw new IllegalStateException(
                    "Unexpected SoundPhysics state: entryGuard=" + hasEntryGuard
                    + " hasHelper=" + hasHelper + " rawFluid=" + rawFluidCalls + " safeFluid=" + safeFluidCalls);
            }

            int sites = 2;
            System.out.println("SITES " + sites);
            if (!apply) {
                return;
            }

            // 1. Insert early getLevelProxy() == null guard immediately before firstAfterContinue.
            InsnList guard = new InsnList();
            guard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SP, "getLevelProxy", PROXY_GET_DESC, false));
            guard.add(new JumpInsnNode(Opcodes.IFNULL, defaultLabel));
            eval.instructions.insertBefore(firstAfterContinue, guard);

            // 2. Replace ClientLevelProxy.getFluidState with oalgo$safeGetFluidState.
            for (AbstractInsnNode n : eval.instructions.toArray()) {
                if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEINTERFACE
                    && CLP.equals(mi.owner) && "getFluidState".equals(mi.name) && FLUID_STATE_DESC.equals(mi.desc)) {
                    eval.instructions.set(n, new MethodInsnNode(Opcodes.INVOKESTATIC, SP, SAFE_HELPER, SAFE_HELPER_DESC, false));
                }
            }
            cn.methods.add(buildSafeFluidStateHelper());

            ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
            cn.accept(new CheckClassAdapter(cw, true));
            byte[] outBytes = cw.toByteArray();
            ClassNode verifyNode = new ClassNode(Opcodes.ASM9);
            new ClassReader(outBytes).accept(verifyNode, 0);
            for (MethodNode mn : verifyNode.methods) {
                new Analyzer<>(new BasicVerifier()).analyze(verifyNode.name, mn);
            }
            Path outPath = outDir.resolve("com/sonicether/soundphysics/SoundPhysics.class");
            Files.createDirectories(outPath.getParent());
            Files.write(outPath, outBytes);
            System.out.println("M com/sonicether/soundphysics/SoundPhysics.class");
        }
    }
}
"""


def find_asm_cp(explicit: str | None) -> str:
    dirs = [explicit] if explicit else DEFAULT_ASM_DIRS
    jars: dict[str, Path] = {}
    for d in dirs:
        if not d or not os.path.isdir(d):
            continue
        for p in sorted(Path(d).rglob("*.jar")):
            name = p.name
            if name.startswith("asm-") and not name.endswith(("-sources.jar", "-javadoc.jar")):
                parts = name.split("-", 2)
                if len(parts) >= 2:
                    key = parts[1] if parts[1] in ("commons", "tree", "util", "analysis") else "core"
                    jars[key] = p
        if all(k in jars for k in ("core", "tree", "util", "analysis")):
            break
    missing = [k for k in ("core", "tree", "util", "analysis") if k not in jars]
    if missing:
        raise FileNotFoundError(f"Missing OW2 ASM jars ({missing}) in {dirs}")
    return os.pathsep.join(str(jars[k]) for k in ("core", "tree", "util", "analysis"))


def compile_helper(tmp: Path, asm_cp: str) -> str:
    src = tmp / f"{HELPER}.java"
    src.write_text(JAVA_SRC, encoding="utf-8")
    subprocess.run(["javac", "-cp", asm_cp, "-d", str(tmp), str(src)], check=True)
    return f"{tmp}{os.pathsep}{asm_cp}"


def is_target_jar(p: Path) -> bool:
    try:
        with zipfile.ZipFile(p) as z:
            return TARGET_CLASS in z.namelist()
    except zipfile.BadZipFile:
        return False


def collect_targets(paths: list[str]) -> list[Path]:
    out: list[Path] = []
    for raw in paths:
        p = Path(raw)
        cands = [p] if p.is_file() else sorted(p.glob("*.jar")) if p.is_dir() else []
        out += [c for c in cands if is_target_jar(c)]
    return out


def atomic_replace(src: Path, dst: Path) -> None:
    for attempt in range(8):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if attempt == 7:
                raise
            time.sleep(0.5)


def rewrite_jar(jar_path: Path, replace: dict[str, bytes]) -> None:
    out_fd, out_name = tempfile.mkstemp(prefix=".p3g_", suffix=".jar", dir=str(jar_path.parent))
    os.close(out_fd)
    out_path = Path(out_name)
    try:
        expected: list[tuple[str, int, int]] = []
        seen: set[str] = set()
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(out_path, "w") as zout:
            for info in zin.infolist():
                if SIG_RE.match(info.filename) or info.filename in seen:
                    continue
                seen.add(info.filename)
                data = b"" if info.is_dir() else replace.get(info.filename, zin.read(info.filename))
                zi = zipfile.ZipInfo(info.filename, date_time=info.date_time or ENTRY_TIME)
                zi.external_attr = info.external_attr
                if info.is_dir() or info.compress_type == zipfile.ZIP_STORED:
                    zi.compress_type = zipfile.ZIP_STORED
                    zout.writestr(zi, data)
                else:
                    zi.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(zi, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL)
                expected.append((info.filename, len(data), zlib.crc32(data) & 0xFFFFFFFF))
        with zipfile.ZipFile(out_path, "r") as zv:
            if zv.testzip() is not None:
                raise RuntimeError("testzip failed")
            if [(i.filename, i.file_size, i.CRC & 0xFFFFFFFF) for i in zv.infolist()] != expected:
                raise RuntimeError("Archive entry verification mismatch")
        atomic_replace(out_path, jar_path)
    finally:
        if out_path.exists():
            try:
                out_path.unlink()
            except OSError:
                pass


def process_jar(jar: Path, cp: str, apply: bool, tmp: Path) -> int:
    outd = Path(tempfile.mkdtemp(dir=tmp))
    res = subprocess.run(
        ["java", "-cp", cp, HELPER, str(jar), str(outd)] + (["apply"] if apply else []),
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        raise RuntimeError(f"{HELPER} failed (rc={res.returncode}):\n{res.stderr or res.stdout}")
    tokens = res.stdout.split()
    sites = int(tokens[tokens.index("SITES") + 1])
    if sites == 0:
        print(f"ALREADY_PATCHED: {jar}")
        return 0
    if not apply:
        print(f"UNPATCHED: {jar} ({sites} site(s))")
        return 1
    replace = {}
    for ln in res.stdout.splitlines():
        kind, _, name = ln.partition(" ")
        if kind == "M":
            replace[name] = (outd / name).read_bytes()
    rewrite_jar(jar, replace)
    print(f"PATCHED: {jar} ({sites} site(s), {len(replace)} class(es))")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--check", action="store_true")
    ap.add_argument("targets", nargs="+", help="mods directory or Sound Physics Remastered jar path(s)")
    ap.add_argument("--asm-dir", default=None)
    args = ap.parse_args()
    jars = collect_targets(args.targets)
    if not jars:
        print(f"ERROR: no Sound Physics Remastered jar found in {args.targets}", file=sys.stderr)
        return 2
    try:
        asm_cp = find_asm_cp(args.asm_dir)
        with tempfile.TemporaryDirectory(prefix="p3g_sp_") as td:
            cp = compile_helper(Path(td), asm_cp)
            rc = 0
            for j in jars:
                rc = max(rc, process_jar(j, cp, args.apply, Path(td)))
            return rc
    except Exception as exc:  # noqa: BLE001
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
