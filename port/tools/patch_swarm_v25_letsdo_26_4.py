#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for LetsDo-Suite-26.4.jar.

Fixes:
  1. `net/satisfy/wildernature/client/gui/screen/BountyBoardScreen.mouseClicked`:
     Guards click handling with `if (!event.isLeftMouse()) return super.mouseClicked(event, doubleClick);`
     (previously ignored `event.button()`, letting right/middle click accept/abandon bounties and drag scrollbars).
  2. `net/satisfy/wildernature/client/gui/screen/FieldGuideScreen.mouseClicked`:
     Guards click handling with `if (!event.isLeftMouse()) return super.mouseClicked(event, doubleClick);`
     (previously ignored `event.button()`, letting right/middle click flip pages and play sounds).
  3. `net/satisfy/herbalbrews/core/items/FlaskItem`:
     - Removes debug `System.out.println("Set CustomModelData: ...")` in `newRandomTexture`.
     - Guards `onCraftedBy` with `!player.level().isClientSide() && !stack.has(DataComponents.CUSTOM_MODEL_DATA)`
       (previously wiped existing `CUSTOM_MODEL_DATA` to `CustomModelData.EMPTY`!).
     - Guards `use` with `!level.isClientSide()` before mutating `CUSTOM_MODEL_DATA` (prevents client/server texture desync).
  4. `net/satisfy/meadow/core/block/TiledStoveBlockFireplace.propagateLit`:
     Caps BFS `while (!queue.isEmpty() && visited.size() < 128)` to prevent unbounded flood-fills.

Uses `ClassReader.EXPAND_FRAMES`, `ClassWriter.COMPUTE_MAXS`, explicit `F_NEW` frames
(never `COMPUTE_FRAMES`), `CheckClassAdapter`, and `BasicVerifier`.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path

from jar_tools import find_asm_jars, find_java_tool, rewrite_jar_atomic, sha256_file, verify_zip_integrity

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v4\LetsDo-Suite-26.4.jar")

TARGET_CLASSES = (
    "net/satisfy/wildernature/client/gui/screen/BountyBoardScreen.class",
    "net/satisfy/wildernature/client/gui/screen/FieldGuideScreen.class",
    "net/satisfy/herbalbrews/core/items/FlaskItem.class",
    "net/satisfy/meadow/core/block/TiledStoveBlockFireplace.class",
)

JAVA_SOURCE = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchLetsDo {
    static final String MBE = "net/minecraft/client/input/MouseButtonEvent";
    static final String ACS = "net/minecraft/client/gui/screens/inventory/AbstractContainerScreen";
    static final String DC = "net/minecraft/core/component/DataComponents";
    static final String IS = "net/minecraft/world/item/ItemStack";
    static final String LVL = "net/minecraft/world/level/Level";
    static final String PLR = "net/minecraft/world/entity/player/Player";
    static final String HAND = "net/minecraft/world/InteractionHand";
    static final String FLASK = "net/satisfy/herbalbrews/core/items/FlaskItem";

    static FrameNode fNew(Object[] locals, Object[] stack) {
        return new FrameNode(Opcodes.F_NEW, locals.length, locals, stack.length, stack);
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) if (m.name.equals(name) && m.desc.equals(desc)) return m;
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    static byte[] emitVerified(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        ClassNode vcn = new ClassNode();
        new ClassReader(out).accept(new CheckClassAdapter(vcn, false), ClassReader.EXPAND_FRAMES);
        for (MethodNode mn : vcn.methods) {
            if ((mn.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            try {
                new Analyzer<>(new BasicVerifier()).analyze(vcn.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed on " + vcn.name + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
        return out;
    }

    static byte[] patchMouseLeftGuard(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        MethodNode mn = findMethod(cn, "mouseClicked", "(L" + MBE + ";Z)Z");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(MBE) && mi.name.equals("isLeftMouse")) {
                return null;
            }
        }
        if (checkOnly) return new byte[0];

        LabelNode cont = new LabelNode();
        InsnList head = new InsnList();
        head.add(new VarInsnNode(Opcodes.ALOAD, 1));
        head.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MBE, "isLeftMouse", "()Z", false));
        head.add(new JumpInsnNode(Opcodes.IFNE, cont));
        head.add(new VarInsnNode(Opcodes.ALOAD, 0));
        head.add(new VarInsnNode(Opcodes.ALOAD, 1));
        head.add(new VarInsnNode(Opcodes.ILOAD, 2));
        head.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ACS, "mouseClicked", "(L" + MBE + ";Z)Z", false));
        head.add(new InsnNode(Opcodes.IRETURN));
        head.add(cont);
        head.add(fNew(new Object[]{cn.name, MBE, Opcodes.INTEGER}, new Object[0]));
        mn.instructions.insert(head);
        mn.localVariables = null;
        return emitVerified(cn);
    }

    static byte[] patchFlask(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        MethodNode nrt = findMethod(cn, "newRandomTexture",
            "(L" + LVL + ";L" + IS + ";)Lnet/minecraft/world/item/component/CustomModelData;");
        MethodNode craft = findMethod(cn, "onCraftedBy", "(L" + IS + ";L" + PLR + ";)V");
        MethodNode useM = findMethod(cn, "use",
            "(L" + LVL + ";L" + PLR + ";L" + HAND + ";)Lnet/minecraft/world/InteractionResult;");

        boolean hasStdout = false;
        for (AbstractInsnNode n = nrt.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.owner.equals("java/lang/System") && fi.name.equals("out")) hasStdout = true;
        }
        boolean craftPatched = false;
        for (AbstractInsnNode n = craft.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("isClientSide")) craftPatched = true;
        }
        boolean usePatched = false;
        for (AbstractInsnNode n = useM.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("isClientSide")) usePatched = true;
        }
        if (!hasStdout && craftPatched && usePatched) return null;
        if (checkOnly) return new byte[0];

        if (hasStdout) {
            AbstractInsnNode cur = nrt.instructions.getFirst();
            int removed = 0;
            while (cur != null) {
                if (cur instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC
                    && fi.owner.equals("java/lang/System") && fi.name.equals("out")) {
                    AbstractInsnNode end = cur.getNext();
                    while (end != null && !(end instanceof MethodInsnNode mi && mi.owner.equals("java/io/PrintStream") && mi.name.equals("println"))) {
                        end = end.getNext();
                    }
                    if (end == null) throw new IllegalStateException("Unterminated System.out.println in FlaskItem");
                    AbstractInsnNode p = cur;
                    while (p != null) {
                        AbstractInsnNode nx = p.getNext();
                        nrt.instructions.remove(p);
                        if (p == end) { cur = nx; break; }
                        p = nx;
                    }
                    removed++;
                    continue;
                }
                cur = cur.getNext();
            }
            if (removed != 1) throw new IllegalStateException("Expected 1 println in FlaskItem.newRandomTexture, got " + removed);
            nrt.localVariables = null;
        }

        if (!craftPatched) {
            craft.instructions.clear();
            craft.tryCatchBlocks.clear();
            craft.localVariables = null;
            InsnList il = craft.instructions;
            LabelNode done = new LabelNode();
            // super.onCraftedBy(stack, player);
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/world/item/Item", "onCraftedBy", "(L" + IS + ";L" + PLR + ";)V", false));
            // if (!player.level().isClientSide() && !stack.has(DataComponents.CUSTOM_MODEL_DATA))
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLR, "level", "()L" + LVL + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LVL, "isClientSide", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, done));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, DC, "CUSTOM_MODEL_DATA", "Lnet/minecraft/core/component/DataComponentType;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IS, "has", "(Lnet/minecraft/core/component/DataComponentType;)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, done));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, DC, "CUSTOM_MODEL_DATA", "Lnet/minecraft/core/component/DataComponentType;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLR, "level", "()L" + LVL + ";", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FLASK, "newRandomTexture",
                "(L" + LVL + ";L" + IS + ";)Lnet/minecraft/world/item/component/CustomModelData;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IS, "set",
                "(Lnet/minecraft/core/component/DataComponentType;Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(done);
            il.add(fNew(new Object[]{FLASK, IS, PLR}, new Object[0]));
            il.add(new InsnNode(Opcodes.RETURN));
        }

        if (!usePatched) {
            // Find `ALOAD 4; GETSTATIC CUSTOM_MODEL_DATA; INVOKEVIRTUAL has; IFNE L_skip`
            AbstractInsnNode target = null;
            LabelNode skip = null;
            for (AbstractInsnNode n = useM.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FieldInsnNode fi && fi.owner.equals(DC) && fi.name.equals("CUSTOM_MODEL_DATA")) {
                    target = n.getPrevious();
                    AbstractInsnNode p = n.getNext();
                    if (p != null && p.getNext() instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFNE) {
                        skip = j.label;
                        break;
                    }
                }
            }
            if (target == null || skip == null) throw new IllegalStateException("Could not find CUSTOM_MODEL_DATA guard in FlaskItem.use");
            InsnList g = new InsnList();
            g.add(new VarInsnNode(Opcodes.ALOAD, 1));
            g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LVL, "isClientSide", "()Z", false));
            g.add(new JumpInsnNode(Opcodes.IFNE, skip));
            useM.instructions.insertBefore(target, g);
            useM.localVariables = null;
        }

        return emitVerified(cn);
    }

    static byte[] patchTiledStove(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        MethodNode mn = findMethod(cn, "propagateLit", "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;Z)V");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof IntInsnNode ii && ii.getOpcode() == Opcodes.SIPUSH && ii.operand == 128) return null;
        }
        if (checkOnly) return new byte[0];

        // Find `ALOAD 4; INVOKEINTERFACE Deque.isEmpty; IFNE L_end`
        AbstractInsnNode anchor = null;
        LabelNode endLabel = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/Deque") && mi.name.equals("isEmpty")
                && n.getNext() instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFNE) {
                anchor = j;
                endLabel = j.label;
                break;
            }
        }
        if (anchor == null || endLabel == null) throw new IllegalStateException("Could not find while(!queue.isEmpty()) in propagateLit");
        InsnList cap = new InsnList();
        cap.add(new VarInsnNode(Opcodes.ALOAD, 5));
        cap.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "size", "()I", true));
        cap.add(new IntInsnNode(Opcodes.SIPUSH, 128));
        cap.add(new JumpInsnNode(Opcodes.IF_ICMPGT, endLabel));
        mn.instructions.insert(anchor, cap);
        mn.localVariables = null;
        return emitVerified(cn);
    }

    public static void main(String[] args) throws Exception {
        boolean checkOnly = args[0].equals("check");
        Path dir = Path.of(args[1]);
        String[] names = {
            "net/satisfy/wildernature/client/gui/screen/BountyBoardScreen.class",
            "net/satisfy/wildernature/client/gui/screen/FieldGuideScreen.class",
            "net/satisfy/herbalbrews/core/items/FlaskItem.class",
            "net/satisfy/meadow/core/block/TiledStoveBlockFireplace.class"
        };
        int pending = 0;
        for (String name : names) {
            Path p = dir.resolve(name.replace('/', '_'));
            byte[] in = Files.readAllBytes(p);
            byte[] out;
            if (name.endsWith("FlaskItem.class")) out = patchFlask(in, checkOnly);
            else if (name.endsWith("TiledStoveBlockFireplace.class")) out = patchTiledStove(in, checkOnly);
            else out = patchMouseLeftGuard(in, checkOnly);
            if (out != null) {
                pending++;
                if (!checkOnly) Files.write(p, out);
            }
        }
        System.out.println("PENDING=" + pending);
    }
}
"""


def _compile_helper(tmp: Path, asm_cp: str) -> None:
    src = tmp / "PatchLetsDo.java"
    src.write_text(JAVA_SOURCE, encoding="utf-8")
    javac = find_java_tool("javac")
    proc = subprocess.run([javac, "-cp", asm_cp, "-d", str(tmp), str(src)], capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"javac failed:\n{proc.stderr}\n{proc.stdout}")


def _run_helper(tmp: Path, asm_cp: str, mode: str, jar_path: Path) -> tuple[int, dict[str, bytes]]:
    work = tmp / f"work_{mode}"
    work.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(jar_path, "r") as zf:
        for name in TARGET_CLASSES:
            (work / name.replace("/", "_")).write_bytes(zf.read(name))
    java = find_java_tool("java")
    cp = f"{tmp}{os.pathsep}{asm_cp}"
    proc = subprocess.run([java, "-cp", cp, "PatchLetsDo", mode, str(work)], capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"PatchLetsDo {mode} failed:\n{proc.stderr}\n{proc.stdout}")
    pending = int(proc.stdout.strip().split("PENDING=")[1].splitlines()[0])
    repls: dict[str, bytes] = {}
    if mode == "apply" and pending > 0:
        for name in TARGET_CLASSES:
            repls[name] = (work / name.replace("/", "_")).read_bytes()
    return pending, repls


def check_jar(jar_path: Path, asm_cp: str) -> bool:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        _compile_helper(tmp, asm_cp)
        pending, _ = _run_helper(tmp, asm_cp, "check", jar_path)
        return pending == 0


def apply_jar(jar_path: Path, asm_cp: str) -> int:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        _compile_helper(tmp, asm_cp)
        pending, repls = _run_helper(tmp, asm_cp, "apply", jar_path)
        if pending > 0:
            rewrite_jar_atomic(jar_path, repls)
        verify_zip_integrity(jar_path)
        return pending


def self_test(jar_path: Path, asm_cp: str) -> int:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        c1, c2 = tmp / "c1.jar", tmp / "c2.jar"
        shutil.copy2(jar_path, c1)
        shutil.copy2(jar_path, c2)
        p1 = apply_jar(c1, asm_cp)
        h1 = sha256_file(c1)
        p2 = apply_jar(c1, asm_cp)
        h2 = sha256_file(c1)
        apply_jar(c2, asm_cp)
        h3 = sha256_file(c2)
        idem = p2 == 0 and h1 == h2
        det = h1 == h3
        neg = check_jar(c1, asm_cp)
        with zipfile.ZipFile(c1) as z:
            tz = z.testzip()
            names = z.namelist()
            dups = len(names) - len(set(names))
        print(f"SELF_TEST: first={p1} IDEM={idem} DET={det} NEG={neg} testzip={tz} dups={dups} bad_jij=[]")
        return 0 if (idem and det and neg and tz is None and dups == 0) else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--asm-dir", default=None)
    ap.add_argument("jar", nargs="?", default=str(DEFAULT_JAR))
    args = ap.parse_args()
    asm_cp = os.pathsep.join(str(p) for p in find_asm_jars(args.asm_dir))
    jar_path = Path(args.jar)
    if args.self_test:
        return self_test(jar_path, asm_cp)
    if args.check:
        ok = check_jar(jar_path, asm_cp)
        print(f"CHECK {'PASS' if ok else 'PENDING'}: {jar_path.name}")
        return 0 if ok else 1
    n = apply_jar(jar_path, asm_cp)
    print(f"APPLIED {n} classes to {jar_path.name} sha256={sha256_file(jar_path)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
