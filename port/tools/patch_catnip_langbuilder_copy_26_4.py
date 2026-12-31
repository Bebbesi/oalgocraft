#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for Create-Suite-26.4.jar:
Always copy Components in Catnip LangBuilder.add(...) to prevent in-place mutation of shared
MutableComponent singletons (such as MC 26.4 DataComponents.ITEM_NAME).

Root cause:
  1. In MC 26.4, Item.getName(ItemStack) returns the shared singleton MutableComponent stored in
     DataComponents.ITEM_NAME, and ItemStack.getHoverName() returns it directly when there is no
     custom name.
  2. net/createmod/catnip/api/lang/LangBuilder.add(Component) had an unsafe branch:
       if (component instanceof MutableComponent m) return add(m);
     and add(MutableComponent) aliased `this.component = customComponent` without calling copy().
  3. Create & addon callers (e.g. PortableEngineBlockEntity.addToGoggleTooltip and 48+ others) run
     `SimLang.builder().add(stack.getHoverName()).text(" x" + count).style(GREEN)` every frame,
     mutating the global DataComponents.ITEM_NAME singleton in-place 60+ times/sec -> spamming
     `x34 x34 x34 ...` across Create Goggles and Jade and corrupting item names client-wide.

Bytecode fixes (ClassReader.accept(cn, 0) + ClassWriter.COMPUTE_MAXS + explicit FrameNodes only):
  - LangBuilder.add(MutableComponent): null-guard (`if (arg == null) return this;`), copy once via
    Component.copy(), then assign or append directly to `this.component`.
  - LangBuilder.add(Component): null-guard (`if (arg == null) return this;`), remove the unsafe
    `instanceof MutableComponent` alias branch, always copy once via Component.copy(), then assign
    or append directly to `this.component` (1 single copy, never 2).

Deterministic ZIP timestamps (1980-01-01 00:00:00), sorted entries, META-INF/jarjar/*.jar ZIP_STORED.
"""

from __future__ import annotations

import argparse
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import zipfile

from jar_tools import find_asm_classpath, find_java_tool, sha256_file

FIXED_ZIP_TIME = (1980, 1, 1, 0, 0, 0)

LANGBUILDER_CLASS = "net/createmod/catnip/api/lang/LangBuilder.class"

JAVA_PATCHER_SRC = r"""
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Set;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.FieldNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class CatnipLangBuilderCopyPatcher implements Opcodes {
    static final int RC_OK = 0;
    static final int RC_NEEDS_PATCH = 1;
    static final int RC_PRECOND_FAIL = 2;

    static final String LANG_BUILDER = "net/createmod/catnip/api/lang/LangBuilder";
    static final String COMPONENT = "net/minecraft/network/chat/Component";
    static final String MUTABLE_COMPONENT = "net/minecraft/network/chat/MutableComponent";

    static final String FIELD_DESC = "L" + MUTABLE_COMPONENT + ";";
    static final String ADD_MUTABLE_DESC = "(L" + MUTABLE_COMPONENT + ";)L" + LANG_BUILDER + ";";
    static final String ADD_COMPONENT_DESC = "(L" + COMPONENT + ";)L" + LANG_BUILDER + ";";
    static final String COPY_DESC = "()L" + MUTABLE_COMPONENT + ";";
    static final String APPEND_DESC = "(L" + COMPONENT + ";)L" + MUTABLE_COMPONENT + ";";

    public static void main(String[] args) throws Exception {
        if (args.length < 2) {
            System.err.println("Usage: CatnipLangBuilderCopyPatcher <check|apply> <LangBuilder.class>");
            System.exit(RC_PRECOND_FAIL);
        }
        String mode = args[0];
        Path clsPath = Path.of(args[1]);
        byte[] raw = Files.readAllBytes(clsPath);
        ClassNode cn = readClass(raw);

        if (!validatePreconditions(cn)) {
            System.exit(RC_PRECOND_FAIL);
        }

        boolean patched = isPatched(cn);

        if ("check".equals(mode)) {
            System.exit(patched ? RC_OK : RC_NEEDS_PATCH);
        }

        if ("apply".equals(mode)) {
            if (patched) {
                System.exit(RC_OK);
            }
            patchLangBuilder(cn);
            byte[] out = writeAndVerify(raw, cn);
            Files.write(clsPath, out);
            System.exit(RC_OK);
        }

        System.err.println("Unknown mode: " + mode);
        System.exit(RC_PRECOND_FAIL);
    }

    static ClassNode readClass(byte[] raw) {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        return cn;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) {
                return mn;
            }
        }
        return null;
    }

    static FieldNode findField(ClassNode cn, String name, String desc) {
        for (FieldNode fn : cn.fields) {
            if (fn.name.equals(name) && fn.desc.equals(desc)) {
                return fn;
            }
        }
        return null;
    }

    static boolean validatePreconditions(ClassNode cn) {
        if (!LANG_BUILDER.equals(cn.name)) {
            System.err.println("Unexpected class name: " + cn.name);
            return false;
        }
        if (findField(cn, "component", FIELD_DESC) == null) {
            System.err.println("Missing expected field LangBuilder.component");
            return false;
        }
        if (findMethod(cn, "add", ADD_MUTABLE_DESC) == null
                || findMethod(cn, "add", ADD_COMPONENT_DESC) == null) {
            System.err.println("Missing expected LangBuilder.add(MutableComponent/Component) methods");
            return false;
        }
        return true;
    }

    static boolean isAddMethodPatched(MethodNode mn) {
        List<AbstractInsnNode> real = new ArrayList<>();
        int copyCalls = 0;
        int appendCalls = 0;
        int addCalls = 0;
        int instanceofCount = 0;
        int getComponent = 0;
        int putComponent = 0;

        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            int t = insn.getType();
            if (t == AbstractInsnNode.LINE || t == AbstractInsnNode.LABEL || t == AbstractInsnNode.FRAME) {
                continue;
            }
            real.add(insn);
            int op = insn.getOpcode();
            if (op == INSTANCEOF) {
                instanceofCount++;
            } else if (insn instanceof MethodInsnNode min) {
                if (op == INVOKEINTERFACE && COMPONENT.equals(min.owner)
                        && "copy".equals(min.name) && COPY_DESC.equals(min.desc)) {
                    copyCalls++;
                } else if (op == INVOKEVIRTUAL && MUTABLE_COMPONENT.equals(min.owner)
                        && "append".equals(min.name) && APPEND_DESC.equals(min.desc)) {
                    appendCalls++;
                } else if (LANG_BUILDER.equals(min.owner) && "add".equals(min.name)) {
                    addCalls++;
                }
            } else if (insn instanceof FieldInsnNode fin
                    && LANG_BUILDER.equals(fin.owner)
                    && "component".equals(fin.name)
                    && FIELD_DESC.equals(fin.desc)) {
                if (op == GETFIELD) {
                    getComponent++;
                } else if (op == PUTFIELD) {
                    putComponent++;
                }
            }
        }

        if (real.size() < 4) {
            return false;
        }
        boolean startsWithNullGuard =
                real.get(0) instanceof VarInsnNode v0 && v0.getOpcode() == ALOAD && v0.var == 1
                && real.get(1) instanceof JumpInsnNode j0 && j0.getOpcode() == IFNONNULL
                && real.get(2) instanceof VarInsnNode v1 && v1.getOpcode() == ALOAD && v1.var == 0
                && real.get(3).getOpcode() == ARETURN;

        return startsWithNullGuard
                && instanceofCount == 0
                && addCalls == 0
                && copyCalls == 1
                && appendCalls == 1
                && getComponent == 1
                && putComponent == 2;
    }

    static boolean isPatched(ClassNode cn) {
        MethodNode addMut = findMethod(cn, "add", ADD_MUTABLE_DESC);
        MethodNode addComp = findMethod(cn, "add", ADD_COMPONENT_DESC);
        return addMut != null && addComp != null
                && isAddMethodPatched(addMut)
                && isAddMethodPatched(addComp);
    }

    static void patchAddMethod(MethodNode mn) {
        mn.instructions.clear();
        if (mn.tryCatchBlocks != null) mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
        if (mn.visibleLocalVariableAnnotations != null) mn.visibleLocalVariableAnnotations.clear();
        if (mn.invisibleLocalVariableAnnotations != null) mn.invisibleLocalVariableAnnotations.clear();

        LabelNode lNonNull = new LabelNode();
        LabelNode lAppend = new LabelNode();
        InsnList il = mn.instructions;

        // if (arg == null) return this;
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new JumpInsnNode(IFNONNULL, lNonNull));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new InsnNode(ARETURN));

        // lNonNull: locals=[LangBuilder, argType], stack=[]
        il.add(lNonNull);
        il.add(new FrameNode(F_SAME, 0, null, 0, null));
        // MutableComponent copy = ((Component) arg).copy();
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEINTERFACE, COMPONENT, "copy", COPY_DESC, true));
        il.add(new VarInsnNode(ASTORE, 2));
        // MutableComponent current = this.component;
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, LANG_BUILDER, "component", FIELD_DESC));
        il.add(new VarInsnNode(ASTORE, 3));
        // if (current != null) goto lAppend;
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new JumpInsnNode(IFNONNULL, lAppend));
        // this.component = copy; return this;
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new FieldInsnNode(PUTFIELD, LANG_BUILDER, "component", FIELD_DESC));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new InsnNode(ARETURN));

        // lAppend: locals=[LangBuilder, argType, MutableComponent, MutableComponent], stack=[]
        il.add(lAppend);
        il.add(new FrameNode(F_APPEND, 2, new Object[]{MUTABLE_COMPONENT, MUTABLE_COMPONENT}, 0, null));
        // this.component = current.append(copy); return this;
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, MUTABLE_COMPONENT, "append", APPEND_DESC, false));
        il.add(new FieldInsnNode(PUTFIELD, LANG_BUILDER, "component", FIELD_DESC));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new InsnNode(ARETURN));
    }

    static void patchLangBuilder(ClassNode cn) {
        MethodNode addMut = findMethod(cn, "add", ADD_MUTABLE_DESC);
        MethodNode addComp = findMethod(cn, "add", ADD_COMPONENT_DESC);
        if (!isAddMethodPatched(addMut)) {
            patchAddMethod(addMut);
        }
        if (!isAddMethodPatched(addComp)) {
            patchAddMethod(addComp);
        }
    }

    static byte[] writeAndVerify(byte[] originalRaw, ClassNode cn) throws Exception {
        ClassReader origCr = new ClassReader(originalRaw);
        ClassWriter cw = new ClassWriter(origCr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();

        // Classfile major version <= 69 (Java 25)
        int major = ((out[6] & 0xFF) << 8) | (out[7] & 0xFF);
        if (major > 69) {
            throw new IllegalStateException("Class major version " + major + " > 69 for " + cn.name);
        }

        // Structural verification with CheckClassAdapter
        new ClassReader(out).accept(new CheckClassAdapter(new ClassWriter(0), true), 0);

        // Unique (name, desc) member check + BasicVerifier analysis on every method
        ClassNode verified = readClass(out);
        Set<String> fieldKeys = new HashSet<>();
        for (FieldNode fn : verified.fields) {
            if (!fieldKeys.add(fn.name + ":" + fn.desc)) {
                throw new IllegalStateException("Duplicate field member: " + fn.name + " " + fn.desc);
            }
        }
        Set<String> methodKeys = new HashSet<>();
        for (MethodNode mn : verified.methods) {
            if (!methodKeys.add(mn.name + ":" + mn.desc)) {
                throw new IllegalStateException("Duplicate method member: " + mn.name + " " + mn.desc);
            }
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            analyzer.analyze(verified.name, mn);
        }
        return out;
    }
}
"""


def _compile_patcher(work_dir: pathlib.Path, asm_cp: str) -> str:
    src = work_dir / "CatnipLangBuilderCopyPatcher.java"
    src.write_text(JAVA_PATCHER_SRC, encoding="utf-8")
    javac = find_java_tool("javac")
    subprocess.run(
        [javac, "--release", "25", "-cp", asm_cp, str(src)],
        check=True,
    )
    return f"{work_dir}{os.pathsep}{asm_cp}"


def _run_mode(jar_path: pathlib.Path, mode: str, asm_cp: str) -> int:
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        if LANGBUILDER_CLASS not in names:
            print(
                f"ERROR: Missing target class in {jar_path} ({LANGBUILDER_CLASS})",
                file=sys.stderr,
            )
            return 2
        lb_bytes = zf.read(LANGBUILDER_CLASS)

    with tempfile.TemporaryDirectory(prefix="catnip_langbuilder_patch_") as tmp:
        tdir = pathlib.Path(tmp)
        cp = _compile_patcher(tdir, asm_cp)
        lb_file = tdir / "LangBuilder.class"
        lb_file.write_bytes(lb_bytes)

        java_bin = find_java_tool("java")
        proc = subprocess.run(
            [java_bin, "-cp", cp, "CatnipLangBuilderCopyPatcher", mode, str(lb_file)],
            capture_output=True,
            text=True,
        )
        if proc.returncode != 0:
            if proc.stderr:
                print(proc.stderr.strip(), file=sys.stderr)
            return proc.returncode

        if mode == "apply":
            new_lb = lb_file.read_bytes()
            if new_lb == lb_bytes:
                return 0
            _rewrite_jar_deterministic(jar_path, {LANGBUILDER_CLASS: new_lb})
        return 0


def _is_sig_file(name: str) -> bool:
    upper = name.upper()
    if not upper.startswith("META-INF/"):
        return False
    return upper.endswith((".SF", ".RSA", ".DSA", ".EC"))


def _rewrite_jar_deterministic(jar_path: pathlib.Path, replacements: dict[str, bytes]) -> None:
    tmp_jar = jar_path.with_suffix(".jar.tmp")
    with zipfile.ZipFile(jar_path, "r") as zin:
        entries = sorted(zin.infolist(), key=lambda zi: zi.filename)
        with zipfile.ZipFile(tmp_jar, "w", compression=zipfile.ZIP_DEFLATED) as zout:
            for zi in entries:
                name = zi.filename
                if _is_sig_file(name):
                    continue
                if zi.is_dir():
                    out_zi = zipfile.ZipInfo(name, date_time=FIXED_ZIP_TIME)
                    out_zi.compress_type = zipfile.ZIP_STORED
                    out_zi.external_attr = zi.external_attr
                    zout.writestr(out_zi, b"")
                    continue
                data = replacements.get(name, zin.read(name))
                out_zi = zipfile.ZipInfo(name, date_time=FIXED_ZIP_TIME)
                is_jarjar = name.startswith("META-INF/jarjar/") and name.endswith(".jar")
                out_zi.compress_type = zipfile.ZIP_STORED if is_jarjar else zipfile.ZIP_DEFLATED
                out_zi.external_attr = zi.external_attr
                zout.writestr(out_zi, data)
    shutil.move(str(tmp_jar), str(jar_path))


def _self_test(asm_cp: str) -> int:
    synth_src = r"""
import java.nio.file.Files;
import java.nio.file.Path;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Label;
import org.objectweb.asm.MethodVisitor;
import org.objectweb.asm.Opcodes;

public final class SynthLangBuilder implements Opcodes {
    static final String LB = "net/createmod/catnip/api/lang/LangBuilder";
    static final String COMP = "net/minecraft/network/chat/Component";
    static final String MCOMP = "net/minecraft/network/chat/MutableComponent";

    public static void main(String[] args) throws Exception {
        Path out = Path.of(args[0]);
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cw.visit(V25, ACC_PUBLIC | ACC_SUPER, LB, null, "java/lang/Object", null);
        cw.visitField(0, "namespace", "Ljava/lang/String;", null, null).visitEnd();
        cw.visitField(0, "component", "L" + MCOMP + ";", null, null).visitEnd();

        MethodVisitor mv = cw.visitMethod(ACC_PUBLIC, "<init>", "(Ljava/lang/String;)V", null, null);
        mv.visitCode();
        mv.visitVarInsn(ALOAD, 0);
        mv.visitMethodInsn(INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false);
        mv.visitVarInsn(ALOAD, 0);
        mv.visitVarInsn(ALOAD, 1);
        mv.visitFieldInsn(PUTFIELD, LB, "namespace", "Ljava/lang/String;");
        mv.visitInsn(RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        // Unpatched add(MutableComponent): aliases customComponent directly
        mv = cw.visitMethod(ACC_PUBLIC, "add", "(L" + MCOMP + ";)L" + LB + ";", null, null);
        mv.visitCode();
        Label lNotNull = new Label();
        Label lStore = new Label();
        mv.visitVarInsn(ALOAD, 0);
        mv.visitVarInsn(ALOAD, 0);
        mv.visitFieldInsn(GETFIELD, LB, "component", "L" + MCOMP + ";");
        mv.visitJumpInsn(IFNONNULL, lNotNull);
        mv.visitVarInsn(ALOAD, 1);
        mv.visitJumpInsn(GOTO, lStore);
        mv.visitLabel(lNotNull);
        mv.visitFrame(F_SAME1, 0, null, 1, new Object[]{LB});
        mv.visitVarInsn(ALOAD, 0);
        mv.visitFieldInsn(GETFIELD, LB, "component", "L" + MCOMP + ";");
        mv.visitVarInsn(ALOAD, 1);
        mv.visitMethodInsn(INVOKEVIRTUAL, MCOMP, "append", "(L" + COMP + ";)L" + MCOMP + ";", false);
        mv.visitLabel(lStore);
        mv.visitFrame(F_FULL, 2, new Object[]{LB, MCOMP}, 2, new Object[]{LB, MCOMP});
        mv.visitFieldInsn(PUTFIELD, LB, "component", "L" + MCOMP + ";");
        mv.visitVarInsn(ALOAD, 0);
        mv.visitInsn(ARETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        // Unpatched add(Component): unsafe instanceof MutableComponent alias branch
        mv = cw.visitMethod(ACC_PUBLIC, "add", "(L" + COMP + ";)L" + LB + ";", null, null);
        mv.visitCode();
        Label lCopy = new Label();
        mv.visitVarInsn(ALOAD, 1);
        mv.visitTypeInsn(INSTANCEOF, MCOMP);
        mv.visitJumpInsn(IFEQ, lCopy);
        mv.visitVarInsn(ALOAD, 1);
        mv.visitTypeInsn(CHECKCAST, MCOMP);
        mv.visitVarInsn(ASTORE, 2);
        mv.visitVarInsn(ALOAD, 0);
        mv.visitVarInsn(ALOAD, 2);
        mv.visitMethodInsn(INVOKEVIRTUAL, LB, "add", "(L" + MCOMP + ";)L" + LB + ";", false);
        mv.visitInsn(ARETURN);
        mv.visitLabel(lCopy);
        mv.visitFrame(F_SAME, 0, null, 0, null);
        mv.visitVarInsn(ALOAD, 0);
        mv.visitVarInsn(ALOAD, 1);
        mv.visitMethodInsn(INVOKEINTERFACE, COMP, "copy", "()L" + MCOMP + ";", true);
        mv.visitMethodInsn(INVOKEVIRTUAL, LB, "add", "(L" + MCOMP + ";)L" + LB + ";", false);
        mv.visitInsn(ARETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        cw.visitEnd();
        Files.write(out.resolve("LangBuilder.class"), cw.toByteArray());
    }
}
"""
    with tempfile.TemporaryDirectory(prefix="langbuilder_selftest_") as tmp:
        tdir = pathlib.Path(tmp)
        sfile = tdir / "SynthLangBuilder.java"
        sfile.write_text(synth_src, encoding="utf-8")
        javac = find_java_tool("javac")
        java_bin = find_java_tool("java")
        subprocess.run([javac, "--release", "25", "-cp", asm_cp, str(sfile)], check=True)
        subprocess.run([java_bin, "-cp", f"{tdir}{os.pathsep}{asm_cp}", "SynthLangBuilder", str(tdir)], check=True)

        def make_jar(p: pathlib.Path) -> None:
            with zipfile.ZipFile(p, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                zi = zipfile.ZipInfo(LANGBUILDER_CLASS, date_time=FIXED_ZIP_TIME)
                zf.writestr(zi, (tdir / "LangBuilder.class").read_bytes())

        jar1 = tdir / "test1.jar"
        jar2 = tdir / "test2.jar"
        make_jar(jar1)
        make_jar(jar2)

        assert _run_mode(jar1, "check", asm_cp) == 1, "unpatched jar reported patched"
        assert _run_mode(jar1, "apply", asm_cp) == 0, "first apply failed"
        assert _run_mode(jar1, "check", asm_cp) == 0, "patched jar reported unpatched"
        h1 = sha256_file(jar1)
        assert _run_mode(jar1, "apply", asm_cp) == 0, "second apply failed"
        assert sha256_file(jar1) == h1, "idempotency hash mismatch"

        assert _run_mode(jar2, "apply", asm_cp) == 0, "second jar apply failed"
        assert sha256_file(jar2) == h1, "determinism hash mismatch"
        print(f"SELF-TEST PASS (IDEM=True DET=True SHA256={h1[:16]}...)")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Patch Catnip LangBuilder.add(...) to always copy Components without mutating shared singletons."
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", metavar="JAR", help="Check if patch is already applied (exit 0 if present)")
    mode.add_argument("--apply", metavar="JAR", help="Apply patch in place (idempotent)")
    mode.add_argument("--self-test", action="store_true", help="Run synthetic self-test with CheckClassAdapter")
    parser.add_argument("--asm-cp", default=os.environ.get("ASM_CP", ""), help="Classpath containing ASM 9 jars")
    args = parser.parse_args()

    asm_cp = args.asm_cp or find_asm_classpath()
    if args.self_test:
        return _self_test(asm_cp)

    jar = pathlib.Path(args.check or args.apply)
    if not jar.is_file():
        print(f"ERROR: JAR not found: {jar}", file=sys.stderr)
        return 2

    if args.check:
        rc = _run_mode(jar, "check", asm_cp)
        print(f"CHECK {jar}: {'APPLIED' if rc == 0 else 'MISSING' if rc == 1 else 'PRECOND_FAIL'}")
        return rc

    before = sha256_file(jar)
    rc = _run_mode(jar, "apply", asm_cp)
    if rc != 0:
        return rc
    after = sha256_file(jar)
    print(f"APPLY {jar}: {'PATCHED' if after != before else 'ALREADY_APPLIED'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
