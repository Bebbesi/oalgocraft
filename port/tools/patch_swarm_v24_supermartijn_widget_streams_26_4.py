#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for SuperMartijn642-Suite-26.4.jar.

Fixes:
  - `com/supermartijn642/core/gui/widget/BaseWidget`:
    Replaces all 4 per-frame `.stream().filter(w -> w != focusedWidget).forEach(...)` pipelines
    in `renderBackground`, `render`, `renderForeground`, and `renderOverlay` (plus 8 lambda
    captures per widget per frame) with zero-stream indexed loops over `this.widgets`.

Uses `ClassReader.EXPAND_FRAMES`, `ClassWriter.COMPUTE_MAXS`, explicit `F_NEW` frames
(never `COMPUTE_FRAMES`), `CheckClassAdapter`, and `BasicVerifier`.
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

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v4\SuperMartijn642-Suite-26.4.jar")
TARGET_CLASS = "com/supermartijn642/core/gui/widget/BaseWidget.class"

JAVA_SOURCE = r"""
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchSuperMartijnWidgets {
    static final String CLS = "com/supermartijn642/core/gui/widget/BaseWidget";
    static final String W_CLS = "com/supermartijn642/core/gui/widget/Widget";
    static final String DESC = "(Lcom/supermartijn642/core/gui/widget/WidgetRenderContext;Lcom/supermartijn642/core/gui/GuiGraphicsHelper;II)V";
    static final String[] METHODS = {"renderBackground", "render", "renderForeground", "renderOverlay"};
    static final String MARKER = "oalgo$renderUnfocused";

    static FrameNode fNew(Object[] locals, Object[] stack) {
        return new FrameNode(Opcodes.F_NEW, locals.length, locals, stack.length, stack);
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) if (m.name.equals(name) && m.desc.equals(desc)) return m;
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    public static void main(String[] args) throws Exception {
        boolean checkOnly = args[0].equals("check");
        Path work = Path.of(args[1]);
        byte[] data = Files.readAllBytes(work.resolve("in_0.class"));
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);

        for (MethodNode m : cn.methods) {
            if (m.name.equals(MARKER)) {
                System.out.println("RESULT pending=0 already=1");
                return;
            }
        }
        if (checkOnly) {
            System.out.println("RESULT pending=1 already=0");
            return;
        }

        // Replace each `this.widgets.stream().filter(...).forEach(...)` inside the 4 render* methods
        // with `oalgo$renderUnfocused(this.widgets, this.focusedWidget, ctx, g, mx, my, phase)`.
        for (int phase = 0; phase < METHODS.length; phase++) {
            MethodNode mn = findMethod(cn, METHODS[phase], DESC);
            AbstractInsnNode streamStart = null;
            AbstractInsnNode forEachEnd = null;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD
                    && fi.owner.equals(CLS) && fi.name.equals("widgets")) {
                    AbstractInsnNode prev = n.getPrevious();
                    AbstractInsnNode next = n.getNext();
                    while (next instanceof LineNumberNode || next instanceof LabelNode) next = next.getNext();
                    if (prev instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 0
                        && next instanceof MethodInsnNode mi && mi.owner.equals("java/util/List") && mi.name.equals("stream")) {
                        streamStart = prev;
                    }
                }
                if (streamStart != null && n instanceof MethodInsnNode mi && mi.owner.equals("java/util/stream/Stream") && mi.name.equals("forEach")) {
                    forEachEnd = n;
                    break;
                }
            }
            if (streamStart == null || forEachEnd == null) {
                throw new IllegalStateException("Could not find stream().filter().forEach() in " + METHODS[phase]);
            }
            InsnList rep = new InsnList();
            rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
            rep.add(new FieldInsnNode(Opcodes.GETFIELD, CLS, "widgets", "Ljava/util/List;"));
            rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
            rep.add(new FieldInsnNode(Opcodes.GETFIELD, CLS, "focusedWidget", "L" + W_CLS + ";"));
            rep.add(new VarInsnNode(Opcodes.ALOAD, 1));
            rep.add(new VarInsnNode(Opcodes.ALOAD, 2));
            rep.add(new VarInsnNode(Opcodes.ILOAD, 3));
            rep.add(new VarInsnNode(Opcodes.ILOAD, 4));
            rep.add(new IntInsnNode(Opcodes.BIPUSH, phase));
            rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CLS, MARKER,
                "(Ljava/util/List;L" + W_CLS + ";Lcom/supermartijn642/core/gui/widget/WidgetRenderContext;Lcom/supermartijn642/core/gui/GuiGraphicsHelper;III)V",
                false));
            mn.instructions.insertBefore(streamStart, rep);
            AbstractInsnNode cur = streamStart;
            while (cur != null) {
                AbstractInsnNode nx = cur.getNext();
                mn.instructions.remove(cur);
                if (cur == forEachEnd) break;
                cur = nx;
            }
            mn.localVariables = null;
        }

        MethodNode h = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            MARKER,
            "(Ljava/util/List;L" + W_CLS + ";Lcom/supermartijn642/core/gui/widget/WidgetRenderContext;Lcom/supermartijn642/core/gui/GuiGraphicsHelper;III)V",
            null, null);
        InsnList hl = h.instructions;
        LabelNode lLoop = new LabelNode(), lNext = new LabelNode(), lDone = new LabelNode();
        LabelNode lP1 = new LabelNode(), lP2 = new LabelNode(), lP3 = new LabelNode();
        Object[] fLoc = new Object[]{
            "java/util/List", W_CLS,
            "com/supermartijn642/core/gui/widget/WidgetRenderContext",
            "com/supermartijn642/core/gui/GuiGraphicsHelper",
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER
        };
        Object[] fLocW = new Object[]{
            "java/util/List", W_CLS,
            "com/supermartijn642/core/gui/widget/WidgetRenderContext",
            "com/supermartijn642/core/gui/GuiGraphicsHelper",
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER, W_CLS
        };

        hl.add(new InsnNode(Opcodes.ICONST_0));
        hl.add(new VarInsnNode(Opcodes.ISTORE, 7)); // i = 0
        hl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        hl.add(new VarInsnNode(Opcodes.ISTORE, 8)); // n = list.size()

        hl.add(lLoop);
        hl.add(fNew(fLoc, new Object[]{}));
        hl.add(new VarInsnNode(Opcodes.ILOAD, 7));
        hl.add(new VarInsnNode(Opcodes.ILOAD, 8));
        hl.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));

        hl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hl.add(new VarInsnNode(Opcodes.ILOAD, 7));
        hl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        hl.add(new TypeInsnNode(Opcodes.CHECKCAST, W_CLS));
        hl.add(new VarInsnNode(Opcodes.ASTORE, 9)); // w
        hl.add(new VarInsnNode(Opcodes.ALOAD, 9));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hl.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lNext));

        hl.add(new VarInsnNode(Opcodes.ILOAD, 6));
        hl.add(new JumpInsnNode(Opcodes.IFNE, lP1));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 9));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 3));
        hl.add(new VarInsnNode(Opcodes.ILOAD, 4));
        hl.add(new VarInsnNode(Opcodes.ILOAD, 5));
        hl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, W_CLS, "renderBackground", DESC, true));
        hl.add(new JumpInsnNode(Opcodes.GOTO, lNext));

        hl.add(lP1);
        hl.add(fNew(fLocW, new Object[]{}));
        hl.add(new VarInsnNode(Opcodes.ILOAD, 6));
        hl.add(new InsnNode(Opcodes.ICONST_1));
        hl.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lP2));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 9));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 3));
        hl.add(new VarInsnNode(Opcodes.ILOAD, 4));
        hl.add(new VarInsnNode(Opcodes.ILOAD, 5));
        hl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, W_CLS, "render", DESC, true));
        hl.add(new JumpInsnNode(Opcodes.GOTO, lNext));

        hl.add(lP2);
        hl.add(fNew(fLocW, new Object[]{}));
        hl.add(new VarInsnNode(Opcodes.ILOAD, 6));
        hl.add(new InsnNode(Opcodes.ICONST_2));
        hl.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lP3));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 9));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 3));
        hl.add(new VarInsnNode(Opcodes.ILOAD, 4));
        hl.add(new VarInsnNode(Opcodes.ILOAD, 5));
        hl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, W_CLS, "renderForeground", DESC, true));
        hl.add(new JumpInsnNode(Opcodes.GOTO, lNext));

        hl.add(lP3);
        hl.add(fNew(fLocW, new Object[]{}));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 9));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 3));
        hl.add(new VarInsnNode(Opcodes.ILOAD, 4));
        hl.add(new VarInsnNode(Opcodes.ILOAD, 5));
        hl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, W_CLS, "renderOverlay", DESC, true));

        hl.add(lNext);
        hl.add(fNew(fLocW, new Object[]{}));
        hl.add(new IincInsnNode(7, 1));
        hl.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        hl.add(lDone);
        hl.add(fNew(fLoc, new Object[]{}));
        hl.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(h);

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        ClassNode vcn = new ClassNode();
        new ClassReader(out).accept(new CheckClassAdapter(vcn, false), ClassReader.EXPAND_FRAMES);
        for (MethodNode m : vcn.methods) {
            if ((m.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            new Analyzer<>(new BasicVerifier()).analyze(vcn.name, m);
        }
        Files.write(work.resolve("out_0.class"), out);
        System.out.println("RESULT pending=1 already=0");
    }
}
"""


def run_asm(jar_path: Path, check_only: bool) -> tuple[int, dict[str, bytes]]:
    asm_jars = find_asm_jars()
    asm_cp = ";".join(str(p) for p in asm_jars)
    javac = find_java_tool("javac")
    java = find_java_tool("java")
    with tempfile.TemporaryDirectory(prefix="sm642_w_") as td:
        work = Path(td)
        src = work / "PatchSuperMartijnWidgets.java"
        src.write_text(JAVA_SOURCE, encoding="utf-8")
        r = subprocess.run([str(javac), "-cp", asm_cp, "-d", str(work), str(src)],
                           capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(f"javac failed:\n{r.stderr}\n{r.stdout}")
        with zipfile.ZipFile(jar_path, "r") as zf:
            if TARGET_CLASS not in zf.namelist():
                raise RuntimeError(f"PRECONDITION_MISMATCH: missing {TARGET_CLASS} in {jar_path}")
            (work / "in_0.class").write_bytes(zf.read(TARGET_CLASS))
        mode = "check" if check_only else "apply"
        r = subprocess.run([str(java), "-cp", f"{work};{asm_cp}", "PatchSuperMartijnWidgets", mode, str(work)],
                           capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(f"PatchSuperMartijnWidgets failed:\n{r.stderr}\n{r.stdout}")
        line = [ln for ln in r.stdout.splitlines() if ln.startswith("RESULT ")][-1]
        pending = int(dict(tok.split("=") for tok in line.split()[1:])["pending"])
        replacements = {TARGET_CLASS: (work / "out_0.class").read_bytes()} if (not check_only and (work / "out_0.class").exists()) else {}
        return pending, replacements


def check_jar(jar_path: Path) -> int:
    pending, _ = run_asm(jar_path, check_only=True)
    print(f"{'PATCHED' if pending == 0 else 'UNPATCHED'} {jar_path.name} (pending={pending})")
    return 0 if pending == 0 else 1


def apply_jar(jar_path: Path) -> int:
    _, replacements = run_asm(jar_path, check_only=False)
    if not replacements:
        print(f"ALREADY_PATCHED {jar_path.name}")
        return 0
    rewrite_jar_atomic(jar_path, replacements)
    verify_zip_integrity(jar_path)
    print(f"APPLIED {jar_path.name} (patched={len(replacements)}, sha256={sha256_file(jar_path)})")
    return 0


def self_test(jar_path: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="sm642_st_") as td:
        tdir = Path(td)
        a, b, c = tdir / "a.jar", tdir / "b.jar", tdir / "neg.jar"
        shutil.copy2(jar_path, a)
        shutil.copy2(jar_path, b)
        rc1, chk, h1 = apply_jar(a), check_jar(a), sha256_file(a)
        rc2, h2 = apply_jar(a), sha256_file(a)
        apply_jar(b)
        hb = sha256_file(b)
        idem = (rc1 == 0 and rc2 == 0 and chk == 0 and h1 == h2)
        det = (h1 == hb)
        neg = False
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(c, "w") as zout:
            for info in zin.infolist():
                if info.filename != TARGET_CLASS:
                    zout.writestr(info, zin.read(info.filename))
        try:
            check_jar(c)
        except RuntimeError as e:
            neg = "PRECONDITION_MISMATCH" in str(e)
        with zipfile.ZipFile(a, "r") as zf:
            tz = zf.testzip()
        print(f"SELF_TEST IDEM={idem} DET={det} NEG={neg} testzip={tz} sha256={h1}")
        return 0 if (idem and det and neg and tz is None) else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--self-test", action="store_true")
    ap.add_argument("jar", nargs="?", type=Path, default=DEFAULT_JAR)
    args = ap.parse_args()
    if args.check:
        return check_jar(args.jar)
    if args.apply:
        return apply_jar(args.jar)
    return self_test(args.jar)


if __name__ == "__main__":
    sys.exit(main())
