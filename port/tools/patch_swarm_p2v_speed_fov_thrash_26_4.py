#!/usr/bin/env python3
"""Swarm Phase 2v ToughAsNails MOVEMENT_SPEED / FOV thrash ASM patcher (MC 26.4).

Deterministic, idempotent --apply / --check patcher fixing the per-tick
`Attributes.MOVEMENT_SPEED` remove-then-readd thrash in
`ToughAsNails-neoforge-26.4-21.11.0.13.jar`:

- `toughasnails/temperature/TemperatureHandler.onPlayerTick(Player)V`:
  Unconditionally called `removeHeatExhaustion(player)` followed immediately by
  `tryAddHeatExhaustion(player)` on every single server tick. When a player is
  hyperthermic (`getTicksHyperthermic > 0`), this removed and immediately
  re-added `SPEED_MODIFIER_ID` (`+0.015f * getPercentHyperthermic`, `ADD_VALUE`)
  every tick, marking `Attributes.MOVEMENT_SPEED` dirty and pulsing the client
  FOV even while standing still.
- Replaces the `removeHeatExhaustion(player); tryAddHeatExhaustion(player);`
  pair with synthetic helper `oalgo$syncHeatExhaustion(Player)V`, which:
  1. Removes `SPEED_MODIFIER_ID` only if present when the player is in air or
     not hyperthermic.
  2. Otherwise computes `target = (double)(0.015f * getPercentHyperthermic)`
     and skips `removeModifier`/`addTransientModifier` when the existing
     modifier already matches `Double.compare(existing.amount(), target) == 0`.

Note: `tacz-neoforge-26.4-1.2.0-hotfix2.jar` (`LivingEntitySpeedModifier`) was
audited in bytecode and already checks `existing.amount() == target` for both
`WEIGHT_SPEED_MODIFIER_ID` and `EXTRA_SPEED_MODIFIER_ID`, so it is left
untouched.

Uses OW2 ASM 9.x (`ClassReader.EXPAND_FRAMES`, `ClassWriter.COMPUTE_MAXS`,
explicit `F_NEW` frames, `CheckClassAdapter` + `BasicVerifier`), `ZIP_DEFLATED`
level 6 preserving `ZipEntry.STORED` entries and directories, verifies 0
duplicate ZIP entries + full CRC before `8x500ms` atomic replace, and checks
`testzip()`.

Usage:
    python port/tools/patch_swarm_p2v_speed_fov_thrash_26_4.py --apply <mods_dir> [--asm-dir <path>]
    python port/tools/patch_swarm_p2v_speed_fov_thrash_26_4.py --check <mods_dir> [--asm-dir <path>]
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

TAN_JAR = "ToughAsNails-neoforge-26.4-21.11.0.13.jar"
TARGET_CLASS = "toughasnails/temperature/TemperatureHandler.class"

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

public final class PatchP2vSpeedFovThrash {
    private static final String CLS = "toughasnails/temperature/TemperatureHandler";
    private static final String HELPER = "oalgo$syncHeatExhaustion";
    private static final String PLAYER = "net/minecraft/world/entity/player/Player";
    private static final String P_DESC = "(L" + PLAYER + ";)V";
    private static final String LEVEL = "net/minecraft/world/level/Level";
    private static final String BLOCK_POS = "net/minecraft/core/BlockPos";
    private static final String BLOCK_STATE = "net/minecraft/world/level/block/state/BlockState";
    private static final String TEMP_HELPER = "toughasnails/api/temperature/TemperatureHelper";
    private static final String ATTRIBUTES = "net/minecraft/world/entity/ai/attributes/Attributes";
    private static final String ATTR_INST = "net/minecraft/world/entity/ai/attributes/AttributeInstance";
    private static final String ATTR_MOD = "net/minecraft/world/entity/ai/attributes/AttributeModifier";
    private static final String ATTR_OP = "net/minecraft/world/entity/ai/attributes/AttributeModifier$Operation";
    private static final String HOLDER = "net/minecraft/core/Holder";
    private static final String IDENTIFIER = "net/minecraft/resources/Identifier";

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

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        while (n != null && (n instanceof LabelNode || n instanceof LineNumberNode || n instanceof FrameNode)) {
            n = n.getNext();
        }
        return n;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && m.desc.equals(desc)) {
                return m;
            }
        }
        return null;
    }

    public static void main(String[] args) throws Exception {
        if (args.length != 3) {
            System.err.println("Usage: PatchP2vSpeedFovThrash <check|apply> <inClass> <outClass>");
            System.exit(1);
        }
        boolean checkOnly = "check".equals(args[0]);
        Path inPath = Path.of(args[1]);
        Path outPath = Path.of(args[2]);

        ClassNode cn = readClass(Files.readAllBytes(inPath));
        MethodNode onTick = findMethod(cn, "onPlayerTick", P_DESC);
        if (onTick == null) {
            throw new IllegalStateException("Missing TemperatureHandler.onPlayerTick" + P_DESC);
        }
        if (findMethod(cn, HELPER, P_DESC) != null) {
            System.out.println("ALREADY_PATCHED");
            return;
        }
        if (checkOnly) {
            System.out.println("NEEDS_PATCH TemperatureHandler.onPlayerTick thrashes MOVEMENT_SPEED every tick");
            System.exit(2);
        }

        // Find the consecutive removeHeatExhaustion(player); tryAddHeatExhaustion(player); calls
        MethodInsnNode remCall = null;
        VarInsnNode addLoad = null;
        MethodInsnNode addCall = null;
        for (AbstractInsnNode insn = onTick.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && mi.owner.equals(CLS) && mi.name.equals("removeHeatExhaustion") && mi.desc.equals(P_DESC)) {
                AbstractInsnNode n1 = nextReal(mi.getNext());
                AbstractInsnNode n2 = (n1 != null) ? nextReal(n1.getNext()) : null;
                if (n1 instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 0
                        && n2 instanceof MethodInsnNode mi2 && mi2.getOpcode() == Opcodes.INVOKESTATIC
                        && mi2.owner.equals(CLS) && mi2.name.equals("tryAddHeatExhaustion") && mi2.desc.equals(P_DESC)) {
                    remCall = mi;
                    addLoad = vi;
                    addCall = mi2;
                    break;
                }
            }
        }
        if (remCall == null || addLoad == null || addCall == null) {
            throw new IllegalStateException("Could not locate removeHeatExhaustion + tryAddHeatExhaustion pair in onPlayerTick");
        }

        // Replace removeHeatExhaustion call with oalgo$syncHeatExhaustion, delete second aload+tryAddHeatExhaustion
        onTick.instructions.set(
            remCall,
            new MethodInsnNode(Opcodes.INVOKESTATIC, CLS, HELPER, P_DESC, false)
        );
        onTick.instructions.remove(addLoad);
        onTick.instructions.remove(addCall);

        // Build synthetic helper oalgo$syncHeatExhaustion(Player player)
        MethodNode helper = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            HELPER,
            P_DESC,
            null,
            null
        );
        InsnList il = new InsnList();
        LabelNode lRemove = new LabelNode();
        LabelNode lCheckTemp = new LabelNode();
        LabelNode lHaveAttr = new LabelNode();
        LabelNode lApply = new LabelNode();

        // if (player.level().getBlockState(player.getOnPos()).isAir()) goto lRemove;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLAYER, "level", "()L" + LEVEL + ";", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLAYER, "getOnPos", "()L" + BLOCK_POS + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "getBlockState", "(L" + BLOCK_POS + ";)L" + BLOCK_STATE + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_STATE, "isAir", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lRemove));

        // if (TemperatureHelper.getTicksHyperthermic(player) > 0) goto lCheckTemp;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, TEMP_HELPER, "getTicksHyperthermic", "(L" + PLAYER + ";)I", false));
        il.add(new JumpInsnNode(Opcodes.IFGT, lCheckTemp));

        // lRemove: removeHeatExhaustion(player); return;
        il.add(lRemove);
        il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[] { PLAYER }, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CLS, "removeHeatExhaustion", P_DESC, false));
        il.add(new InsnNode(Opcodes.RETURN));

        // lCheckTemp: AttributeInstance attr = player.getAttribute(Attributes.MOVEMENT_SPEED); if (attr == null) return;
        il.add(lCheckTemp);
        il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[] { PLAYER }, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, ATTRIBUTES, "MOVEMENT_SPEED", "L" + HOLDER + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLAYER, "getAttribute", "(L" + HOLDER + ";)L" + ATTR_INST + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lHaveAttr));
        il.add(new InsnNode(Opcodes.RETURN));

        // lHaveAttr: double target = (double)(0.015f * TemperatureHelper.getPercentHyperthermic(player));
        il.add(lHaveAttr);
        il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[] { PLAYER, ATTR_INST }, 0, new Object[0]));
        il.add(new LdcInsnNode(Float.valueOf(0.015f)));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, TEMP_HELPER, "getPercentHyperthermic", "(L" + PLAYER + ";)F", false));
        il.add(new InsnNode(Opcodes.FMUL));
        il.add(new InsnNode(Opcodes.F2D));
        il.add(new VarInsnNode(Opcodes.DSTORE, 2));

        // AttributeModifier existing = attr.getModifier(SPEED_MODIFIER_ID);
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, CLS, "SPEED_MODIFIER_ID", "L" + IDENTIFIER + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ATTR_INST, "getModifier", "(L" + IDENTIFIER + ";)L" + ATTR_MOD + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));

        // if (existing != null) { if (Double.compare(existing.amount(), target) == 0) return; attr.removeModifier(SPEED_MODIFIER_ID); }
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lApply));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ATTR_MOD, "amount", "()D", false));
        il.add(new VarInsnNode(Opcodes.DLOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Double", "compare", "(DD)I", false));
        LabelNode lReplace = new LabelNode();
        il.add(new JumpInsnNode(Opcodes.IFNE, lReplace));
        il.add(new InsnNode(Opcodes.RETURN));

        il.add(lReplace);
        il.add(new FrameNode(
            Opcodes.F_NEW,
            4, new Object[] { PLAYER, ATTR_INST, Opcodes.DOUBLE, ATTR_MOD },
            0, new Object[0]
        ));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, CLS, "SPEED_MODIFIER_ID", "L" + IDENTIFIER + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ATTR_INST, "removeModifier", "(L" + IDENTIFIER + ";)Z", false));
        il.add(new InsnNode(Opcodes.POP));

        // lApply: attr.addTransientModifier(new AttributeModifier(SPEED_MODIFIER_ID, target, Operation.ADD_VALUE));
        il.add(lApply);
        il.add(new FrameNode(
            Opcodes.F_NEW,
            4, new Object[] { PLAYER, ATTR_INST, Opcodes.DOUBLE, ATTR_MOD },
            0, new Object[0]
        ));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new TypeInsnNode(Opcodes.NEW, ATTR_MOD));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, CLS, "SPEED_MODIFIER_ID", "L" + IDENTIFIER + ";"));
        il.add(new VarInsnNode(Opcodes.DLOAD, 2));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, ATTR_OP, "ADD_VALUE", "L" + ATTR_OP + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ATTR_MOD, "<init>", "(L" + IDENTIFIER + ";DL" + ATTR_OP + ";)V", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ATTR_INST, "addTransientModifier", "(L" + ATTR_MOD + ";)V", false));
        il.add(new InsnNode(Opcodes.RETURN));

        helper.instructions = il;
        helper.tryCatchBlocks = new ArrayList<>();
        helper.maxStack = 7;
        helper.maxLocals = 5;
        cn.methods.add(helper);

        Files.write(outPath, writeAndCheck(cn));
        System.out.println("PATCHED TemperatureHandler.onPlayerTick -> oalgo$syncHeatExhaustion (skip unchanged MOVEMENT_SPEED)");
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
    src = tmp_dir / "PatchP2vSpeedFovThrash.java"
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
            "Failed to compile PatchP2vSpeedFovThrash.java:\n"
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
    jar_path = mods_dir / TAN_JAR
    if not jar_path.is_file():
        print(f"MISSING {TAN_JAR}")
        return 1
    with zipfile.ZipFile(jar_path, "r") as zf:
        if TARGET_CLASS not in zf.namelist():
            print(f"MISSING_ENTRY {TAN_JAR} :: {TARGET_CLASS}")
            return 1
        raw = zf.read(TARGET_CLASS)
    asm_jars = find_asm_jars(asm_dir)
    with tempfile.TemporaryDirectory(prefix="oalgo_p2v_") as td:
        tmp = Path(td)
        java, cp = compile_helper(tmp, asm_jars)
        in_cls = tmp / "in.class"
        out_cls = tmp / "out.class"
        in_cls.write_bytes(raw)
        res = subprocess.run(
            [java, "-cp", cp, "PatchP2vSpeedFovThrash", mode, str(in_cls), str(out_cls)],
            capture_output=True,
        )
        stdout = res.stdout.decode("utf-8", errors="replace").strip()
        stderr = res.stderr.decode("utf-8", errors="replace").strip()
        dt = time.monotonic() - t0
        if mode == "check":
            if res.returncode == 0 and stdout == "ALREADY_PATCHED":
                print(f"OK {TAN_JAR} :: {TARGET_CLASS} ({dt:.2f}s)")
                return 0
            print(f"FAIL {TAN_JAR} :: {TARGET_CLASS} ({stdout or stderr or f'rc={res.returncode}'})")
            return 1
        if res.returncode != 0:
            print(f"ERROR {TAN_JAR} :: {TARGET_CLASS} ({stderr or stdout})")
            return 1
        if stdout == "ALREADY_PATCHED":
            print(f"ALREADY_PATCHED {TAN_JAR} :: {TARGET_CLASS} ({dt:.2f}s)")
            return 0
        rewrite_jar_atomic(jar_path, {TARGET_CLASS: out_cls.read_bytes()})
        print(f"PATCHED {TAN_JAR} :: {TARGET_CLASS} ({stdout}, {dt:.2f}s)")
        return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Apply or check Phase 2v TAN MOVEMENT_SPEED thrash fix (MC 26.4).")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--apply", metavar="MODS_DIR", help="Apply patch to ToughAsNails jar in MODS_DIR")
    group.add_argument("--check", metavar="MODS_DIR", help="Check whether ToughAsNails jar in MODS_DIR is patched")
    parser.add_argument("--asm-dir", default=None, help="Directory containing OW2 ASM jars")
    args = parser.parse_args(argv)
    if args.apply:
        return run("apply", Path(args.apply), args.asm_dir)
    return run("check", Path(args.check), args.asm_dir)


if __name__ == "__main__":
    raise SystemExit(main())
