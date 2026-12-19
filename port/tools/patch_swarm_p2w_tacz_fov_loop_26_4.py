#!/usr/bin/env python3
"""Swarm Phase 2w TaCZ standing-still FOV pulse-loop ASM patcher (MC 26.4).

Deterministic, idempotent --apply / --check patcher fixing the continuous
standing-still FOV zoom-in/zoom-out pulse loop in
`tacz-neoforge-26.4-1.2.0-hotfix2.jar`:

- `com/tacz/guns/client/event/CameraSetupEvent.applyScopeMagnification` and
  `applyGunModelFovModifying` (both `@SubscribeEvent` on
  `ViewportEvent$ComputeFov`):
  In MC 26.4, both `Camera.calculateFov()` (user FOV, e.g. 90-110) and
  `Camera.calculateHudFov()` (hardcoded `70.0f`) fire `ViewportEvent$ComputeFov`
  every frame. Both TaCZ handlers unconditionally called
  `WORLD_FOV_DYNAMICS.update(event.getFOV())` /
  `ITEM_MODEL_FOV_DYNAMICS.update(event.getFOV())` and `event.setFOV(...)` even
  when the player was empty-handed, holding a non-gun item, or holding an
  un-aimed gun — ping-ponging the 166.7 Hz background `SecondOrderDynamics`
  spring-damper between `userFov` and `70.0f` every frame.
- Fixes BOTH methods:
  1. Replaces the non-`IGun` else branch (calling `SecondOrderDynamics.update`
     + `event.setFOV`) with an immediate `RETURN`.
  2. Immediately after `getFovProgress(...)` stores `progress`, inserts
     `if (progress <= 0.0f) return;` so un-aimed hip-fire frames also never
     call `SecondOrderDynamics.update` or `event.setFOV`.
  ADS zoom while holding and aiming a TaCZ gun (`progress > 0.0f`) continues to
  work normally.

Uses OW2 ASM 9.x (`ClassReader.EXPAND_FRAMES`, `ClassWriter.COMPUTE_MAXS`,
`ClassWriter.COMPUTE_FRAMES` or explicit `F_NEW` frames, `CheckClassAdapter` +
`BasicVerifier`), `ZIP_DEFLATED` level 6 preserving `ZipEntry.STORED` entries
and directories, verifies 0 duplicate ZIP entries + full CRC before `8x500ms`
atomic replace, and checks `testzip()`.

Usage:
    python port/tools/patch_swarm_p2w_tacz_fov_loop_26_4.py --apply <mods_dir> [--asm-dir <path>]
    python port/tools/patch_swarm_p2w_tacz_fov_loop_26_4.py --check <mods_dir> [--asm-dir <path>]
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

TACZ_JAR = "tacz-neoforge-26.4-1.2.0-hotfix2.jar"
TARGET_CLASS = "com/tacz/guns/client/event/CameraSetupEvent.class"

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
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public final class PatchP2wTaczFovLoop {
    private static final String CLS = "com/tacz/guns/client/event/CameraSetupEvent";
    private static final String EVENT_DESC =
        "(Lnet/neoforged/neoforge/client/event/ViewportEvent$ComputeFov;)V";
    private static final String DYNAMICS = "com/tacz/guns/util/math/SecondOrderDynamics";
    private static final String COMPUTE_FOV = "net/neoforged/neoforge/client/event/ViewportEvent$ComputeFov";
    private static final String PROGRESS_DESC =
        "(Lnet/minecraft/world/entity/LivingEntity;FLcom/tacz/guns/client/resource/pojo/display/gun/AdsCurve;)F";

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

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && m.desc.equals(desc)) {
                return m;
            }
        }
        return null;
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        while (n != null && (n instanceof LabelNode || n instanceof LineNumberNode || n instanceof FrameNode)) {
            n = n.getNext();
        }
        return n;
    }

    private static int countDynamicsUpdates(MethodNode m, String fieldName) {
        int c = 0;
        for (AbstractInsnNode insn = m.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC
                    && fi.owner.equals(CLS) && fi.name.equals(fieldName)) {
                c++;
            }
        }
        return c;
    }

    private static boolean hasProgressZeroGuard(MethodNode m) {
        for (AbstractInsnNode insn = m.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && mi.owner.equals(CLS) && mi.name.equals("getFovProgress")
                    && mi.desc.equals(PROGRESS_DESC)) {
                AbstractInsnNode n1 = nextReal(mi.getNext()); // fstore
                AbstractInsnNode n2 = (n1 != null) ? nextReal(n1.getNext()) : null; // fload
                AbstractInsnNode n3 = (n2 != null) ? nextReal(n2.getNext()) : null; // fconst_0
                AbstractInsnNode n4 = (n3 != null) ? nextReal(n3.getNext()) : null; // fcmpg
                if (n1 instanceof VarInsnNode v1 && v1.getOpcode() == Opcodes.FSTORE
                        && n2 instanceof VarInsnNode v2 && v2.getOpcode() == Opcodes.FLOAD
                        && v2.var == v1.var
                        && n3 != null && n3.getOpcode() == Opcodes.FCONST_0
                        && n4 != null && n4.getOpcode() == Opcodes.FCMPG) {
                    return true;
                }
            }
        }
        return false;
    }

    private static boolean patchMethod(MethodNode m, String fieldName) {
        int dynamicsCount = countDynamicsUpdates(m, fieldName);
        boolean hasGuard = hasProgressZeroGuard(m);
        if (dynamicsCount == 1 && hasGuard) {
            return false; // already patched
        }
        if (dynamicsCount != 2) {
            throw new IllegalStateException(
                "Expected 2 references to " + fieldName + " in " + m.name + ", found " + dynamicsCount
            );
        }

        // 1. Replace the FIRST non-IGun else branch (GETSTATIC fieldName ... setFOV; RETURN) with RETURN
        FieldInsnNode nonGunStart = null;
        AbstractInsnNode nonGunEnd = null;
        for (AbstractInsnNode insn = m.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC
                    && fi.owner.equals(CLS) && fi.name.equals(fieldName)) {
                // Walk forward to the RETURN right after setFOV
                AbstractInsnNode cur = fi.getNext();
                boolean sawUpdate = false;
                boolean sawSetFov = false;
                while (cur != null) {
                    if (cur instanceof MethodInsnNode mi) {
                        if (mi.owner.equals(DYNAMICS) && mi.name.equals("update")) {
                            sawUpdate = true;
                        } else if (mi.owner.equals(COMPUTE_FOV) && mi.name.equals("setFOV")) {
                            sawSetFov = true;
                        }
                    } else if (cur.getOpcode() == Opcodes.RETURN && sawUpdate && sawSetFov) {
                        nonGunStart = fi;
                        nonGunEnd = cur;
                        break;
                    }
                    cur = cur.getNext();
                }
                break;
            }
        }
        if (nonGunStart == null || nonGunEnd == null) {
            throw new IllegalStateException("Could not find non-IGun dynamics block in " + m.name);
        }

        // Remove instructions from nonGunStart up to (but not including) nonGunEnd (RETURN)
        AbstractInsnNode cur = nonGunStart;
        while (cur != null && cur != nonGunEnd) {
            AbstractInsnNode nxt = cur.getNext();
            if (!(cur instanceof LabelNode || cur instanceof LineNumberNode || cur instanceof FrameNode)) {
                m.instructions.remove(cur);
            }
            cur = nxt;
        }

        // 2. Insert `if (progress <= 0.0f) return;` immediately after `getFovProgress(...)` FSTORE
        MethodInsnNode progCall = null;
        for (AbstractInsnNode insn = m.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && mi.owner.equals(CLS) && mi.name.equals("getFovProgress")
                    && mi.desc.equals(PROGRESS_DESC)) {
                progCall = mi;
                break;
            }
        }
        if (progCall == null) {
            throw new IllegalStateException("Could not find getFovProgress call in " + m.name);
        }
        AbstractInsnNode storeNode = nextReal(progCall.getNext());
        if (!(storeNode instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.FSTORE)) {
            throw new IllegalStateException("Expected FSTORE after getFovProgress in " + m.name);
        }

        // Build exact F_NEW frame matching locals right after `fstore vi.var`
        // For applyScopeMagnification (vi.var == 7):
        //   0: ComputeFov, 1: Entity, 2: LivingEntity, 3: ItemStack, 4: IGun, 5: float, 6: AdsFov$Channel, 7: float
        // For applyGunModelFovModifying (vi.var == 14):
        //   0: ComputeFov, 1: Entity, 2: LivingEntity, 3: ItemStack, 4: IGun, 5: Identifier, 6: Optional,
        //   7: float, 8: CompoundTag, 9: int, 10: Optional, 11: Identifier, 12: float, 13: AdsFov$Channel, 14: float
        Object[] locals;
        if (vi.var == 7) {
            locals = new Object[] {
                COMPUTE_FOV,
                "net/minecraft/world/entity/Entity",
                "net/minecraft/world/entity/LivingEntity",
                "net/minecraft/world/item/ItemStack",
                "com/tacz/guns/api/item/IGun",
                Opcodes.FLOAT,
                "com/tacz/guns/client/resource/pojo/display/gun/AdsFov$Channel",
                Opcodes.FLOAT
            };
        } else if (vi.var == 14) {
            locals = new Object[] {
                COMPUTE_FOV,
                "net/minecraft/world/entity/Entity",
                "net/minecraft/world/entity/LivingEntity",
                "net/minecraft/world/item/ItemStack",
                "com/tacz/guns/api/item/IGun",
                "net/minecraft/resources/Identifier",
                "java/util/Optional",
                Opcodes.FLOAT,
                "net/minecraft/nbt/CompoundTag",
                Opcodes.INTEGER,
                "java/util/Optional",
                "net/minecraft/resources/Identifier",
                Opcodes.FLOAT,
                "com/tacz/guns/client/resource/pojo/display/gun/AdsFov$Channel",
                Opcodes.FLOAT
            };
        } else {
            throw new IllegalStateException("Unexpected progress local slot " + vi.var + " in " + m.name);
        }

        LabelNode lKeep = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.FLOAD, vi.var));
        guard.add(new InsnNode(Opcodes.FCONST_0));
        guard.add(new InsnNode(Opcodes.FCMPG));
        guard.add(new JumpInsnNode(Opcodes.IFGT, lKeep));
        guard.add(new InsnNode(Opcodes.RETURN));
        guard.add(lKeep);
        guard.add(new FrameNode(Opcodes.F_NEW, locals.length, locals, 0, new Object[0]));

        m.instructions.insert(storeNode, guard);
        return true;
    }

    public static void main(String[] args) throws Exception {
        if (args.length != 3) {
            System.err.println("Usage: PatchP2wTaczFovLoop <check|apply> <inClass> <outClass>");
            System.exit(1);
        }
        boolean checkOnly = "check".equals(args[0]);
        Path inPath = Path.of(args[1]);
        Path outPath = Path.of(args[2]);

        ClassNode cn = readClass(Files.readAllBytes(inPath));
        MethodNode scopeM = findMethod(cn, "applyScopeMagnification", EVENT_DESC);
        MethodNode modelM = findMethod(cn, "applyGunModelFovModifying", EVENT_DESC);
        if (scopeM == null || modelM == null) {
            throw new IllegalStateException("Missing ComputeFov handlers in CameraSetupEvent");
        }

        boolean scopeDone = countDynamicsUpdates(scopeM, "WORLD_FOV_DYNAMICS") == 1 && hasProgressZeroGuard(scopeM);
        boolean modelDone = countDynamicsUpdates(modelM, "ITEM_MODEL_FOV_DYNAMICS") == 1 && hasProgressZeroGuard(modelM);
        if (scopeDone && modelDone) {
            System.out.println("ALREADY_PATCHED");
            return;
        }
        if (checkOnly) {
            System.out.println("NEEDS_PATCH CameraSetupEvent (scopeDone=" + scopeDone + ", modelDone=" + modelDone + ")");
            System.exit(2);
        }

        boolean changed = false;
        if (!scopeDone) changed |= patchMethod(scopeM, "WORLD_FOV_DYNAMICS");
        if (!modelDone) changed |= patchMethod(modelM, "ITEM_MODEL_FOV_DYNAMICS");
        if (!changed) {
            System.out.println("ALREADY_PATCHED");
            return;
        }
        Files.write(outPath, writeAndCheck(cn));
        System.out.println("PATCHED CameraSetupEvent.applyScopeMagnification & applyGunModelFovModifying -> skip non-IGun & progress<=0");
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
    src = tmp_dir / "PatchP2wTaczFovLoop.java"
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
            "Failed to compile PatchP2wTaczFovLoop.java:\n"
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
    jar_path = mods_dir / TACZ_JAR
    if not jar_path.is_file():
        print(f"MISSING {TACZ_JAR}")
        return 1
    with zipfile.ZipFile(jar_path, "r") as zf:
        if TARGET_CLASS not in zf.namelist():
            print(f"MISSING_ENTRY {TACZ_JAR} :: {TARGET_CLASS}")
            return 1
        raw = zf.read(TARGET_CLASS)
    asm_jars = find_asm_jars(asm_dir)
    with tempfile.TemporaryDirectory(prefix="oalgo_p2w_") as td:
        tmp = Path(td)
        java, cp = compile_helper(tmp, asm_jars)
        in_cls = tmp / "in.class"
        out_cls = tmp / "out.class"
        in_cls.write_bytes(raw)
        res = subprocess.run(
            [java, "-cp", cp, "PatchP2wTaczFovLoop", mode, str(in_cls), str(out_cls)],
            capture_output=True,
        )
        stdout = res.stdout.decode("utf-8", errors="replace").strip()
        stderr = res.stderr.decode("utf-8", errors="replace").strip()
        dt = time.monotonic() - t0
        if mode == "check":
            if res.returncode == 0 and stdout == "ALREADY_PATCHED":
                print(f"OK {TACZ_JAR} :: {TARGET_CLASS} ({dt:.2f}s)")
                return 0
            print(f"FAIL {TACZ_JAR} :: {TARGET_CLASS} ({stdout or stderr or f'rc={res.returncode}'})")
            return 1
        if res.returncode != 0:
            print(f"ERROR {TACZ_JAR} :: {TARGET_CLASS} ({stderr or stdout})")
            return 1
        if stdout == "ALREADY_PATCHED":
            print(f"ALREADY_PATCHED {TACZ_JAR} :: {TARGET_CLASS} ({dt:.2f}s)")
            return 0
        rewrite_jar_atomic(jar_path, {TARGET_CLASS: out_cls.read_bytes()})
        print(f"PATCHED {TACZ_JAR} :: {TARGET_CLASS} ({stdout}, {dt:.2f}s)")
        return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Apply or check Phase 2w TaCZ FOV loop fix (MC 26.4).")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--apply", metavar="MODS_DIR", help="Apply patch to TaCZ jar in MODS_DIR")
    group.add_argument("--check", metavar="MODS_DIR", help="Check whether TaCZ jar in MODS_DIR is patched")
    parser.add_argument("--asm-dir", default=None, help="Directory containing OW2 ASM jars")
    args = parser.parse_args(argv)
    if args.apply:
        return run("apply", Path(args.apply), args.asm_dir)
    return run("check", Path(args.check), args.asm_dir)


if __name__ == "__main__":
    raise SystemExit(main())
