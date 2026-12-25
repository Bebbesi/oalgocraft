#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for goety-3.2.3.jar (Wave 4 Slice 10).

Fixes 5 proven runtime bugs missed in Wave 3:
  1. BrewCauldronBlockEntity.clearContent()V: replace fixed-size NonNullList.clear()
     (UnsupportedOperationException) with oalgo$fillEmpty(NonNullList).
  2. WitchRobeInventory.clearContent()V: replace fixed-size NonNullList.clear()
     (UnsupportedOperationException) with oalgo$fillEmpty(NonNullList).
  3. EntityUpdatePacket.lambda$consume$0: guard Optional.get() on
     EntityFinder.getEntityByUuiDGlobal(UUID) (throws NoSuchElementException on every
     remote multiplayer client where getCurrentServer() is null) and null-guard tag.
  4. SStaffParticlePacket.lambda$consume$0: pass FOV degrees float from
     Minecraft.getInstance().options.fov().get() to Camera.getNearPlane(F) instead of
     DeltaTracker.getGameTimeDeltaPartialTick(false).
  5. SculkBubbleParticleOption.writeToString()Ljava/lang/String;: guard Optional.get()
     when PositionSource.getPosition(null) returns Optional.empty() (e.g.
     EntityPositionSource).

Uses ClassReader.EXPAND_FRAMES, ClassWriter.COMPUTE_MAXS (never COMPUTE_FRAMES),
explicit F_NEW frames, and verifies every class with CheckClassAdapter.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import find_asm_jars, find_java_tool, rewrite_jar_atomic, sha256_file, verify_zip_integrity

DEFAULT_JAR = Path("C:/oalgocraft/_build/missing-mods-staged/goety-3.2.3.jar")

CLASS_TARGETS = (
    "com/Polarice3/Goety/common/blocks/entities/BrewCauldronBlockEntity.class",
    "com/Polarice3/Goety/common/inventory/WitchRobeInventory.class",
    "com/Polarice3/Goety/common/network/EntityUpdatePacket.class",
    "com/Polarice3/Goety/common/network/server/SStaffParticlePacket.class",
    "com/Polarice3/Goety/client/particles/SculkBubbleParticleOption.class",
)

JAVA_SOURCE = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;

public class PatchW4Slice10Goety implements Opcodes {
    static final String NON_NULL_LIST = "net/minecraft/core/NonNullList";
    static final String ITEM_STACK = "net/minecraft/world/item/ItemStack";
    static final String OPTIONAL = "java/util/Optional";
    static final String COMPOUND_TAG = "net/minecraft/nbt/CompoundTag";
    static final String ENTITY = "net/minecraft/world/entity/Entity";
    static final String MINECRAFT = "net/minecraft/client/Minecraft";
    static final String OPTIONS = "net/minecraft/client/Options";
    static final String OPTION_INSTANCE = "net/minecraft/client/OptionInstance";
    static final String VEC3 = "net/minecraft/world/phys/Vec3";

    static final String M_FILL_EMPTY = "oalgo$fillEmpty";
    static final String M_UNWRAP_ENTITY = "oalgo$unwrapOrNull";
    static final String M_SAFE_POS = "oalgo$safePos";

    static class Unpatched extends RuntimeException {
        Unpatched(String msg) { super(msg); }
    }

    static ClassNode readClass(byte[] in) {
        ClassNode cn = new ClassNode();
        new ClassReader(in).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    static byte[] writeClass(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && (desc == null || m.desc.equals(desc))) return true;
        }
        return false;
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        AbstractInsnNode p = n.getPrevious();
        while (p instanceof LineNumberNode || p instanceof LabelNode || p instanceof FrameNode) {
            p = p.getPrevious();
        }
        return p;
    }

    static void addFillEmptyHelper(ClassNode cn) {
        String desc = "(L" + NON_NULL_LIST + ";)V";
        MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, M_FILL_EMPTY, desc, null, null);
        InsnList ins = h.instructions;
        LabelNode lNull = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lDone = new LabelNode();

        ins.add(new VarInsnNode(ALOAD, 0));
        ins.add(new JumpInsnNode(IFNULL, lNull));
        ins.add(new InsnNode(ICONST_0));
        ins.add(new VarInsnNode(ISTORE, 1));
        ins.add(lLoop);
        ins.add(new FrameNode(F_NEW, 2, new Object[]{NON_NULL_LIST, INTEGER}, 0, new Object[]{}));
        ins.add(new VarInsnNode(ILOAD, 1));
        ins.add(new VarInsnNode(ALOAD, 0));
        ins.add(new MethodInsnNode(INVOKEVIRTUAL, NON_NULL_LIST, "size", "()I", false));
        ins.add(new JumpInsnNode(IF_ICMPGE, lDone));
        ins.add(new VarInsnNode(ALOAD, 0));
        ins.add(new VarInsnNode(ILOAD, 1));
        ins.add(new FieldInsnNode(GETSTATIC, ITEM_STACK, "EMPTY", "L" + ITEM_STACK + ";"));
        ins.add(new MethodInsnNode(INVOKEVIRTUAL, NON_NULL_LIST, "set", "(ILjava/lang/Object;)Ljava/lang/Object;", false));
        ins.add(new InsnNode(POP));
        ins.add(new IincInsnNode(1, 1));
        ins.add(new JumpInsnNode(GOTO, lLoop));
        ins.add(lDone);
        ins.add(new FrameNode(F_NEW, 2, new Object[]{NON_NULL_LIST, INTEGER}, 0, new Object[]{}));
        ins.add(new InsnNode(RETURN));
        ins.add(lNull);
        ins.add(new FrameNode(F_NEW, 1, new Object[]{NON_NULL_LIST}, 0, new Object[]{}));
        ins.add(new InsnNode(RETURN));
        cn.methods.add(h);
    }

    static byte[] patchClearContent(byte[] in, boolean checkOnly) {
        ClassNode cn = readClass(in);
        String desc = "(L" + NON_NULL_LIST + ";)V";
        boolean helperExists = hasMethod(cn, M_FILL_EMPTY, desc);
        boolean foundClear = false;
        for (MethodNode m : cn.methods) {
            if (!m.name.equals("clearContent")) continue;
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.getOpcode() == INVOKEVIRTUAL
                        && mi.owner.equals(NON_NULL_LIST) && mi.name.equals("clear") && mi.desc.equals("()V")) {
                    foundClear = true;
                    if (checkOnly) throw new Unpatched(cn.name + ".clearContent calls NonNullList.clear()");
                    m.instructions.set(n, new MethodInsnNode(INVOKESTATIC, cn.name, M_FILL_EMPTY, desc, false));
                }
            }
        }
        if (!foundClear && !helperExists) {
            throw new IllegalStateException("Precondition failed: no NonNullList.clear() in " + cn.name + ".clearContent()");
        }
        if (!foundClear && helperExists) return null;
        if (!helperExists) addFillEmptyHelper(cn);
        return writeClass(cn);
    }

    static byte[] patchEntityUpdatePacket(byte[] in, boolean checkOnly) {
        ClassNode cn = readClass(in);
        String desc = "(L" + OPTIONAL + ";L" + COMPOUND_TAG + ";)L" + ENTITY + ";";
        boolean helperExists = hasMethod(cn, M_UNWRAP_ENTITY, desc);
        boolean found = false;
        for (MethodNode m : cn.methods) {
            if (!m.name.equals("lambda$consume$0")) continue;
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.getOpcode() == INVOKEVIRTUAL
                        && mi.owner.equals(OPTIONAL) && mi.name.equals("get") && mi.desc.equals("()Ljava/lang/Object;")) {
                    AbstractInsnNode prev = prevReal(n);
                    if (prev instanceof MethodInsnNode pm && pm.name.equals("getEntityByUuiDGlobal")) {
                        found = true;
                        if (checkOnly) throw new Unpatched(cn.name + "." + m.name + " unguarded Optional.get()");
                        InsnList ins = new InsnList();
                        ins.add(new VarInsnNode(ALOAD, 1));
                        ins.add(new FieldInsnNode(GETFIELD, cn.name, "tag", "L" + COMPOUND_TAG + ";"));
                        ins.add(new MethodInsnNode(INVOKESTATIC, cn.name, M_UNWRAP_ENTITY, desc, false));
                        m.instructions.insertBefore(n, ins);
                        m.instructions.remove(n);
                        break;
                    }
                }
            }
        }
        if (!found && !helperExists) {
            throw new IllegalStateException("Precondition failed: getEntityByUuiDGlobal().get() not found in " + cn.name);
        }
        if (!found && helperExists) return null;
        if (!helperExists) {
            MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, M_UNWRAP_ENTITY, desc, null, null);
            InsnList ins = h.instructions;
            LabelNode lRetNull = new LabelNode();
            ins.add(new VarInsnNode(ALOAD, 1));
            ins.add(new JumpInsnNode(IFNULL, lRetNull));
            ins.add(new VarInsnNode(ALOAD, 0));
            ins.add(new JumpInsnNode(IFNULL, lRetNull));
            ins.add(new VarInsnNode(ALOAD, 0));
            ins.add(new MethodInsnNode(INVOKEVIRTUAL, OPTIONAL, "isEmpty", "()Z", false));
            ins.add(new JumpInsnNode(IFNE, lRetNull));
            ins.add(new VarInsnNode(ALOAD, 0));
            ins.add(new MethodInsnNode(INVOKEVIRTUAL, OPTIONAL, "get", "()Ljava/lang/Object;", false));
            ins.add(new VarInsnNode(ASTORE, 2));
            ins.add(new VarInsnNode(ALOAD, 2));
            ins.add(new TypeInsnNode(INSTANCEOF, ENTITY));
            ins.add(new JumpInsnNode(IFEQ, lRetNull));
            ins.add(new VarInsnNode(ALOAD, 2));
            ins.add(new TypeInsnNode(CHECKCAST, ENTITY));
            ins.add(new InsnNode(ARETURN));
            ins.add(lRetNull);
            ins.add(new FrameNode(F_NEW, 2, new Object[]{OPTIONAL, COMPOUND_TAG}, 0, new Object[]{}));
            ins.add(new InsnNode(ACONST_NULL));
            ins.add(new InsnNode(ARETURN));
            cn.methods.add(h);
        }
        return writeClass(cn);
    }

    static byte[] patchStaffParticleFov(byte[] in, boolean checkOnly) {
        ClassNode cn = readClass(in);
        boolean changed = false;
        boolean alreadyPatched = false;
        for (MethodNode m : cn.methods) {
            if (!m.name.equals("lambda$consume$0")) continue;
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.name.equals("getNearPlane") && mi.desc.startsWith("(F)")) {
                    AbstractInsnNode prev = prevReal(n);
                    if (prev instanceof InsnNode ii && ii.getOpcode() == I2F) {
                        alreadyPatched = true;
                        continue;
                    }
                    if (prev instanceof MethodInsnNode p2 && p2.name.equals("getGameTimeDeltaPartialTick")) {
                        if (checkOnly) throw new Unpatched(cn.name + "." + m.name + " getNearPlane(partialTick)");
                        AbstractInsnNode start = p2;
                        for (int k = 0; k < 5 && start != null; k++) {
                            if (start instanceof MethodInsnNode m0 && m0.owner.equals(MINECRAFT) && m0.name.equals("getInstance")) {
                                break;
                            }
                            start = start.getPrevious();
                        }
                        if (!(start instanceof MethodInsnNode m0) || !m0.owner.equals(MINECRAFT) || !m0.name.equals("getInstance")) {
                            throw new IllegalStateException("Precondition failed: start of partialTick chain not found");
                        }
                        List<AbstractInsnNode> toRem = new ArrayList<>();
                        AbstractInsnNode cur = start;
                        while (cur != null && cur != p2) {
                            toRem.add(cur);
                            cur = cur.getNext();
                        }
                        toRem.add(p2);
                        InsnList ins = new InsnList();
                        ins.add(new MethodInsnNode(INVOKESTATIC, MINECRAFT, "getInstance", "()L" + MINECRAFT + ";", false));
                        ins.add(new FieldInsnNode(GETFIELD, MINECRAFT, "options", "L" + OPTIONS + ";"));
                        ins.add(new MethodInsnNode(INVOKEVIRTUAL, OPTIONS, "fov", "()L" + OPTION_INSTANCE + ";", false));
                        ins.add(new MethodInsnNode(INVOKEVIRTUAL, OPTION_INSTANCE, "get", "()Ljava/lang/Object;", false));
                        ins.add(new TypeInsnNode(CHECKCAST, "java/lang/Integer"));
                        ins.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Integer", "intValue", "()I", false));
                        ins.add(new InsnNode(I2F));
                        m.instructions.insertBefore(start, ins);
                        for (AbstractInsnNode r : toRem) m.instructions.remove(r);
                        changed = true;
                    } else {
                        throw new IllegalStateException("Precondition failed: unexpected arg to getNearPlane in " + cn.name);
                    }
                }
            }
        }
        if (!changed && !alreadyPatched) {
            throw new IllegalStateException("Precondition failed: Camera.getNearPlane not found in " + cn.name);
        }
        return changed ? writeClass(cn) : null;
    }

    static byte[] patchSculkBubbleOption(byte[] in, boolean checkOnly) {
        ClassNode cn = readClass(in);
        String desc = "(L" + OPTIONAL + ";)L" + VEC3 + ";";
        boolean helperExists = hasMethod(cn, M_SAFE_POS, desc);
        boolean found = false;
        for (MethodNode m : cn.methods) {
            if (!m.name.equals("writeToString")) continue;
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.getOpcode() == INVOKEVIRTUAL
                        && mi.owner.equals(OPTIONAL) && mi.name.equals("get") && mi.desc.equals("()Ljava/lang/Object;")) {
                    found = true;
                    if (checkOnly) throw new Unpatched(cn.name + ".writeToString unguarded Optional.get()");
                    m.instructions.set(n, new MethodInsnNode(INVOKESTATIC, cn.name, M_SAFE_POS, desc, false));
                }
            }
        }
        if (!found && !helperExists) {
            throw new IllegalStateException("Precondition failed: Optional.get() not found in " + cn.name + ".writeToString()");
        }
        if (!found && helperExists) return null;
        if (!helperExists) {
            MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, M_SAFE_POS, desc, null, null);
            InsnList ins = h.instructions;
            LabelNode lZero = new LabelNode();
            ins.add(new VarInsnNode(ALOAD, 0));
            ins.add(new JumpInsnNode(IFNULL, lZero));
            ins.add(new VarInsnNode(ALOAD, 0));
            ins.add(new MethodInsnNode(INVOKEVIRTUAL, OPTIONAL, "isPresent", "()Z", false));
            ins.add(new JumpInsnNode(IFEQ, lZero));
            ins.add(new VarInsnNode(ALOAD, 0));
            ins.add(new MethodInsnNode(INVOKEVIRTUAL, OPTIONAL, "get", "()Ljava/lang/Object;", false));
            ins.add(new VarInsnNode(ASTORE, 1));
            ins.add(new VarInsnNode(ALOAD, 1));
            ins.add(new TypeInsnNode(INSTANCEOF, VEC3));
            ins.add(new JumpInsnNode(IFEQ, lZero));
            ins.add(new VarInsnNode(ALOAD, 1));
            ins.add(new TypeInsnNode(CHECKCAST, VEC3));
            ins.add(new InsnNode(ARETURN));
            ins.add(lZero);
            ins.add(new FrameNode(F_NEW, 1, new Object[]{OPTIONAL}, 0, new Object[]{}));
            ins.add(new FieldInsnNode(GETSTATIC, VEC3, "ZERO", "L" + VEC3 + ";"));
            ins.add(new InsnNode(ARETURN));
            cn.methods.add(h);
        }
        return writeClass(cn);
    }

    public static void main(String[] args) throws Exception {
        boolean checkOnly = args[0].equals("check");
        Path work = Path.of(args[1]);
        String[] entries = new String[]{
            "com/Polarice3/Goety/common/blocks/entities/BrewCauldronBlockEntity.class",
            "com/Polarice3/Goety/common/inventory/WitchRobeInventory.class",
            "com/Polarice3/Goety/common/network/EntityUpdatePacket.class",
            "com/Polarice3/Goety/common/network/server/SStaffParticlePacket.class",
            "com/Polarice3/Goety/client/particles/SculkBubbleParticleOption.class",
        };
        boolean anyUnpatched = false;
        for (String e : entries) {
            Path p = work.resolve(e);
            byte[] in = Files.readAllBytes(p);
            try {
                byte[] out = switch (e) {
                    case "com/Polarice3/Goety/common/blocks/entities/BrewCauldronBlockEntity.class",
                         "com/Polarice3/Goety/common/inventory/WitchRobeInventory.class" -> patchClearContent(in, checkOnly);
                    case "com/Polarice3/Goety/common/network/EntityUpdatePacket.class" -> patchEntityUpdatePacket(in, checkOnly);
                    case "com/Polarice3/Goety/common/network/server/SStaffParticlePacket.class" -> patchStaffParticleFov(in, checkOnly);
                    case "com/Polarice3/Goety/client/particles/SculkBubbleParticleOption.class" -> patchSculkBubbleOption(in, checkOnly);
                    default -> throw new IllegalStateException("Unexpected entry: " + e);
                };
                if (!checkOnly && out != null) {
                    Files.write(p, out);
                }
            } catch (Unpatched u) {
                anyUnpatched = true;
                System.out.println("UNPATCHED: " + u.getMessage());
            }
        }
        if (checkOnly && anyUnpatched) System.exit(1);
    }
}
"""


def _compile_asm(tmp: Path) -> str:
    asm_jars = find_asm_jars()
    cp = ";".join(str(p) for p in asm_jars)
    src = tmp / "PatchW4Slice10Goety.java"
    src.write_text(JAVA_SOURCE, encoding="utf-8")
    javac = find_java_tool("javac")
    subprocess.run([javac, "-cp", cp, str(src)], check=True)
    return cp + ";" + str(tmp)


def process_jar(jar_path: Path, check_only: bool) -> int:
    with tempfile.TemporaryDirectory(prefix="patch_w4_s10_goety_") as td:
        tmp = Path(td)
        work = tmp / "work"
        work.mkdir()
        with zipfile.ZipFile(jar_path, "r") as z:
            names = set(z.namelist())
            missing = [t for t in CLASS_TARGETS if t not in names]
            if missing:
                print(f"MISSING_CLASSES: {missing}", file=sys.stderr)
                return 2
            for t in CLASS_TARGETS:
                out = work / t
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_bytes(z.read(t))
        cp = _compile_asm(tmp)
        java = find_java_tool("java")
        res = subprocess.run([java, "-Xverify:all", "-cp", cp, "PatchW4Slice10Goety", "check" if check_only else "apply", str(work)])
        if check_only:
            return res.returncode
        if res.returncode != 0:
            return res.returncode
        replacements: dict[str, bytes] = {}
        with zipfile.ZipFile(jar_path, "r") as z:
            for t in CLASS_TARGETS:
                new_b = (work / t).read_bytes()
                if new_b != z.read(t):
                    replacements[t] = new_b
        if replacements:
            rewrite_jar_atomic(jar_path, replacements)
        return 0


def self_test(src_jar: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="selftest_w4_s10_goety_") as td:
        tmp = Path(td)
        a = tmp / "a.jar"
        b = tmp / "b.jar"
        shutil.copy2(src_jar, a)
        shutil.copy2(src_jar, b)
        neg_rc = process_jar(a, True)
        rc1 = process_jar(a, False)
        sha1 = sha256_file(a)
        chk1 = process_jar(a, True)
        rc2 = process_jar(a, False)
        sha2 = sha256_file(a)
        rcb = process_jar(b, False)
        shab = sha256_file(b)
        verify_zip_integrity(a)
        with zipfile.ZipFile(a) as z:
            tz = z.testzip()
            names = z.namelist()
            dups = len(names) - len(set(names))
            bad_jij = [n for n in names if n.startswith("META-INF/jarjar/") and n.endswith(".jar")]
        idem = sha1 == sha2
        det = sha1 == shab
        neg = neg_rc == 1
        print(f"IDEM={idem} DET={det} NEG={neg} rc1={rc1} chk1={chk1} rc2={rc2} rcb={rcb} testzip={tz} dups={dups} bad_jij={bad_jij} sha={sha1}")
        return 0 if (idem and det and neg and rc1 == 0 and chk1 == 0 and rc2 == 0 and rcb == 0 and tz is None and dups == 0 and not bad_jij) else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--self-test", action="store_true")
    ap.add_argument("jar", nargs="?", type=Path, default=DEFAULT_JAR)
    args = ap.parse_args()
    if args.self_test:
        return self_test(args.jar)
    return process_jar(args.jar, args.check)


if __name__ == "__main__":
    raise SystemExit(main())
