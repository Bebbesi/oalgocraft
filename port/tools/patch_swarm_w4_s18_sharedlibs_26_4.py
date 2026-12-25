#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for SharedLibs-Suite-26.4.jar (Wave 4 Slice 18).

Fixes 3 proven bugs in `C:\\oalgocraft\\_build\\merged-suites-v5\\SharedLibs-Suite-26.4.jar`:
  1. `com/fej1fun/potentials/components/FluidAmountMapDataComponent.setFluidStack(int, FluidStack)`:
     Wave 3 regression: `setFluid` and `setAmount` were changed to return fresh immutable
     copies, so `setFluidStack` discarded both return values and returned an unmodified copy.
     Fix: `return this.setFluid(i, stack.getFluid()).setAmount(i, stack.getAmount());`.
  2. `com/fej1fun/potentials/fluid/ItemFluidStorage.setFluidInTank(int, FluidStack)`:
     Wave 3 regression: discarded the returned immutable `FluidAmountMapDataComponent` from
     `setFluidStack(tank, fluidStack)` via `POP` and stored the unchanged copy.
     Fix: store the returned value back into the local variable before saving to `this.stack`.
  3. `com/endertech/minecraft/forge/network/IConnection.getServerPlayers()`:
     Called `ForgeEndertech.getCurrentServer().get().getPlayerList().getPlayers()` without
     checking `Optional.isEmpty()`, throwing `NoSuchElementException` when no server is active.
     Fix: return `List.of()` when `getCurrentServer()` is empty.

Uses `ClassReader.EXPAND_FRAMES`, `ClassWriter.COMPUTE_MAXS` with explicit `F_NEW` frames,
`CheckClassAdapter`, and `BasicVerifier`.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import (
    find_asm_jars,
    find_java_tool,
    rewrite_jar_atomic,
    sha256_file,
    verify_zip_integrity,
)

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v5\SharedLibs-Suite-26.4.jar")

TARGET_CLASSES = (
    "com/fej1fun/potentials/components/FluidAmountMapDataComponent.class",
    "com/fej1fun/potentials/fluid/ItemFluidStorage.class",
    "com/endertech/minecraft/forge/network/IConnection.class",
)

JAVA_SOURCE = r"""
import java.io.PrintWriter;
import java.io.StringWriter;
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public class PatchSharedLibsW4 {
    static final String COMP = "com/fej1fun/potentials/components/FluidAmountMapDataComponent";
    static final String FLUID_STACK = "dev/architectury/fluid/FluidStack";
    static final String ITEM_FLUID = "com/fej1fun/potentials/fluid/ItemFluidStorage";
    static final String ICON = "com/endertech/minecraft/forge/network/IConnection";
    static final String SET_FS_DESC = "(IL" + FLUID_STACK + ";)L" + COMP + ";";

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && m.desc.equals(desc)) return m;
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    static byte[] writeAndVerify(ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();

        StringWriter sw = new StringWriter();
        CheckClassAdapter.verify(new ClassReader(out), false, new PrintWriter(sw));
        ClassNode vn = new ClassNode();
        new ClassReader(out).accept(vn, ClassReader.EXPAND_FRAMES);
        for (MethodNode m : vn.methods) {
            if ((m.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            new Analyzer<>(new BasicVerifier()).analyze(vn.name, m);
        }
        return out;
    }

    static boolean isSetFluidStackPatched(MethodNode m) {
        int pops = 0;
        boolean callsSetFluid = false, callsSetAmount = false;
        for (AbstractInsnNode n : m.instructions) {
            if (n.getOpcode() == Opcodes.POP) pops++;
            if (n instanceof MethodInsnNode mi && mi.owner.equals(COMP)) {
                if (mi.name.equals("setFluid")) callsSetFluid = true;
                if (mi.name.equals("setAmount")) callsSetAmount = true;
            }
        }
        return pops == 0 && callsSetFluid && callsSetAmount;
    }

    static byte[] patchComponent(byte[] in, boolean checkOnly) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(in).accept(cn, ClassReader.EXPAND_FRAMES);
        MethodNode m = findMethod(cn, "setFluidStack", SET_FS_DESC);
        if (isSetFluidStackPatched(m)) {
            System.out.println("ALREADY_PATCHED " + cn.name + ".setFluidStack");
            return null;
        }
        if (checkOnly) {
            System.out.println("PENDING " + cn.name + ".setFluidStack");
            return new byte[0];
        }
        m.instructions.clear();
        m.localVariables = null;
        m.tryCatchBlocks.clear();
        InsnList il = m.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FLUID_STACK, "getFluid",
            "()Lnet/minecraft/world/level/material/Fluid;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, COMP, "setFluid",
            "(ILnet/minecraft/world/level/material/Fluid;)L" + COMP + ";", false));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FLUID_STACK, "getAmount", "()J", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Long", "valueOf",
            "(J)Ljava/lang/Long;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, COMP, "setAmount",
            "(ILjava/lang/Long;)L" + COMP + ";", false));
        il.add(new InsnNode(Opcodes.ARETURN));
        System.out.println("PATCHED " + cn.name + ".setFluidStack");
        return writeAndVerify(cn);
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        for (AbstractInsnNode c = n.getNext(); c != null; c = c.getNext()) {
            if (!(c instanceof LabelNode) && !(c instanceof LineNumberNode) && !(c instanceof FrameNode)) return c;
        }
        return null;
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        for (AbstractInsnNode c = n.getPrevious(); c != null; c = c.getPrevious()) {
            if (!(c instanceof LabelNode) && !(c instanceof LineNumberNode) && !(c instanceof FrameNode)) return c;
        }
        return null;
    }

    static byte[] patchItemFluidStorage(byte[] in, boolean checkOnly) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(in).accept(cn, ClassReader.EXPAND_FRAMES);
        MethodNode m = findMethod(cn, "setFluidInTank", "(IL" + FLUID_STACK + ";)V");
        MethodInsnNode call = null;
        for (AbstractInsnNode n : m.instructions) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(COMP)
                    && mi.name.equals("setFluidStack") && mi.desc.equals(SET_FS_DESC)) {
                call = mi;
                break;
            }
        }
        if (call == null) {
            throw new IllegalStateException("Missing setFluidStack call in " + cn.name + ".setFluidInTank");
        }
        AbstractInsnNode after = nextReal(call);
        if (after instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE) {
            System.out.println("ALREADY_PATCHED " + cn.name + ".setFluidInTank");
            return null;
        }
        if (after == null || after.getOpcode() != Opcodes.POP) {
            throw new IllegalStateException("Unexpected insn after setFluidStack: " + after);
        }
        // Trace back 3 real insns: ALOAD <var>, ILOAD 1, ALOAD 2, INVOKEVIRTUAL setFluidStack
        AbstractInsnNode a2 = prevReal(call);
        AbstractInsnNode i1 = a2 != null ? prevReal(a2) : null;
        AbstractInsnNode recv = i1 != null ? prevReal(i1) : null;
        if (!(recv instanceof VarInsnNode rv) || rv.getOpcode() != Opcodes.ALOAD) {
            throw new IllegalStateException("Unexpected receiver insn before setFluidStack: " + recv);
        }
        if (checkOnly) {
            System.out.println("PENDING " + cn.name + ".setFluidInTank (var=" + rv.var + ")");
            return new byte[0];
        }
        m.instructions.set(after, new VarInsnNode(Opcodes.ASTORE, rv.var));
        System.out.println("PATCHED " + cn.name + ".setFluidInTank (POP -> ASTORE " + rv.var + ")");
        return writeAndVerify(cn);
    }

    static boolean isGetServerPlayersPatched(MethodNode m) {
        boolean hasIsEmpty = false, hasListOf = false;
        for (AbstractInsnNode n : m.instructions) {
            if (n instanceof MethodInsnNode mi) {
                if (mi.owner.equals("java/util/Optional") && mi.name.equals("isEmpty")) hasIsEmpty = true;
                if (mi.owner.equals("java/util/List") && mi.name.equals("of")) hasListOf = true;
            }
        }
        return hasIsEmpty && hasListOf;
    }

    static byte[] patchIConnection(byte[] in, boolean checkOnly) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(in).accept(cn, ClassReader.EXPAND_FRAMES);
        MethodNode m = findMethod(cn, "getServerPlayers", "()Ljava/util/List;");
        if (isGetServerPlayersPatched(m)) {
            System.out.println("ALREADY_PATCHED " + cn.name + ".getServerPlayers");
            return null;
        }
        if (checkOnly) {
            System.out.println("PENDING " + cn.name + ".getServerPlayers");
            return new byte[0];
        }
        m.instructions.clear();
        m.localVariables = null;
        m.tryCatchBlocks.clear();
        InsnList il = m.instructions;
        LabelNode lPresent = new LabelNode();
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/endertech/minecraft/forge/ForgeEndertech",
            "getCurrentServer", "()Ljava/util/Optional;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lPresent));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/List", "of", "()Ljava/util/List;", true));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(lPresent);
        il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{ICON, "java/util/Optional"}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/server/MinecraftServer"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/MinecraftServer",
            "getPlayerList", "()Lnet/minecraft/server/players/PlayerList;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/players/PlayerList",
            "getPlayers", "()Ljava/util/List;", false));
        il.add(new InsnNode(Opcodes.ARETURN));
        System.out.println("PATCHED " + cn.name + ".getServerPlayers");
        return writeAndVerify(cn);
    }

    public static void main(String[] args) throws Exception {
        Path work = Path.of(args[0]);
        boolean checkOnly = Boolean.parseBoolean(args[1]);
        int pending = 0;
        for (String name : new String[]{COMP + ".class", ITEM_FLUID + ".class", ICON + ".class"}) {
            Path p = work.resolve(name);
            byte[] in = Files.readAllBytes(p);
            byte[] out = switch (name) {
                case COMP + ".class" -> patchComponent(in, checkOnly);
                case ITEM_FLUID + ".class" -> patchItemFluidStorage(in, checkOnly);
                case ICON + ".class" -> patchIConnection(in, checkOnly);
                default -> null;
            };
            if (out != null) {
                pending++;
                if (!checkOnly) Files.write(p, out);
            }
        }
        if (checkOnly && pending > 0) System.exit(1);
    }
}
"""


def run_asm(jar_path: Path, check_only: bool) -> tuple[int, dict[str, bytes]]:
    asm_jars = find_asm_jars()
    cp_sep = ";" if sys.platform == "win32" else ":"
    cp = cp_sep.join(str(p) for p in asm_jars)
    javac = find_java_tool("javac")
    java = find_java_tool("java")
    with tempfile.TemporaryDirectory(prefix="w4_s18_sl_") as tmp:
        tdir = Path(tmp)
        src = tdir / "PatchSharedLibsW4.java"
        src.write_text(JAVA_SOURCE, encoding="utf-8")
        subprocess.run([javac, "-cp", cp, str(src)], check=True)
        work = tdir / "work"
        with zipfile.ZipFile(jar_path, "r") as zin:
            for rel in TARGET_CLASSES:
                dst = work / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(zin.read(rel))
        res = subprocess.run(
            [java, "-cp", cp + cp_sep + str(tdir), "PatchSharedLibsW4", str(work), str(check_only).lower()],
            capture_output=True,
            text=True,
        )
        if res.stdout:
            print(res.stdout, end="")
        if res.stderr:
            print(res.stderr, end="", file=sys.stderr)
        if check_only:
            return res.returncode, {}
        if res.returncode != 0:
            raise RuntimeError(f"PatchSharedLibsW4 failed rc={res.returncode}")
        replacements = {rel: (work / rel).read_bytes() for rel in TARGET_CLASSES}
        return 0, replacements


def apply_jar(jar_path: Path) -> None:
    rc, _ = run_asm(jar_path, True)
    if rc == 0:
        print(f"UP_TO_DATE {jar_path}")
        return
    _, replacements = run_asm(jar_path, False)
    rewrite_jar_atomic(jar_path, replacements)
    verify_zip_integrity(jar_path)
    rc2, _ = run_asm(jar_path, True)
    if rc2 != 0:
        raise RuntimeError(f"Post-apply check failed rc={rc2}")
    print(f"APPLIED_OK {jar_path} size={jar_path.stat().st_size} sha256={sha256_file(jar_path)}")


def self_test(jar_path: Path) -> None:
    with tempfile.TemporaryDirectory(prefix="w4_s18_sl_st_") as tmp:
        c1 = Path(tmp) / "a.jar"
        c2 = Path(tmp) / "b.jar"
        shutil.copy2(jar_path, c1)
        rc_pre, _ = run_asm(c1, True)
        apply_jar(c1)
        s1 = sha256_file(c1)
        rc_post, _ = run_asm(c1, True)
        apply_jar(c1)
        s1b = sha256_file(c1)
        idem = (rc_post == 0 and s1 == s1b)

        shutil.copy2(jar_path, c2)
        apply_jar(c2)
        s2 = sha256_file(c2)
        det = (s1 == s2)

        # Negative test: corrupting FluidAmountMapDataComponent should cause failure
        neg_jar = Path(tmp) / "neg.jar"
        shutil.copy2(c1, neg_jar)
        with zipfile.ZipFile(neg_jar, "r") as z:
            bad = b"\x00\x01\x02\x03"
        rewrite_jar_atomic(neg_jar, {TARGET_CLASSES[0]: bad})
        neg = False
        try:
            rc_neg, _ = run_asm(neg_jar, True)
            neg = rc_neg != 0
        except Exception:
            neg = True
        print(f"SELF_TEST pre_rc={rc_pre} post_rc={rc_post} IDEM={idem} DET={det} NEG={neg} sha={s1[:16]}")
        if not (idem and det and neg):
            sys.exit(1)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("jar", nargs="?", type=Path, default=DEFAULT_JAR)
    grp = ap.add_mutually_exclusive_group(required=True)
    grp.add_argument("--check", action="store_true")
    grp.add_argument("--apply", action="store_true")
    grp.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.check:
        rc, _ = run_asm(args.jar, True)
        sys.exit(rc)
    if args.apply:
        apply_jar(args.jar)
    if args.self_test:
        self_test(args.jar)


if __name__ == "__main__":
    main()
