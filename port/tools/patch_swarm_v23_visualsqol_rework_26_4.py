#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x rework & perf patcher for VisualsQoL-Shared-Suite-26.4.jar.

Fixes (merged-suites-v5/VisualsQoL-Shared-Suite-26.4.jar):
1. `BasePreviewRenderer` (`shulkerboxtooltip`): replaces the per-frame
   `Screen.getTooltipFromItem(...).stream().map(Component::getVisualOrderText).map(ClientTooltipComponent::create).collect(Util.toMutableList())`
   pipeline inside `drawInnerTooltip` with zero-stream `oalgo$toClientTooltips(List)` using a
   pre-sized `ArrayList` and indexed loop.
2. `MixinOnlineServerEntry` (`nochatreports`): replaces the per-row-per-frame
   `FontHelper.wrap(...).stream().map(Component::literal).collect(Collectors.toCollection(ArrayList::new))`
   pipeline inside `onRender` with zero-stream `oalgo$toLiteralComponents(List)` using a
   pre-sized `ArrayList` and indexed loop.

Usage:
  python -B port/tools/patch_swarm_v23_visualsqol_rework_26_4.py --check [jar_or_dir]
  python -B port/tools/patch_swarm_v23_visualsqol_rework_26_4.py --apply [jar_or_dir]
  python -B port/tools/patch_swarm_v23_visualsqol_rework_26_4.py --self-test [jar_or_dir]
Exit code: 0 ok/patched, 1 pending (--check), 2 error.
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import (
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    rewrite_jar_atomic,
    sha256_file,
    verify_zip_integrity,
)

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v5\VisualsQoL-Shared-Suite-26.4.jar")
JAR_NAME = "VisualsQoL-Shared-Suite-26.4.jar"

TARGET_CLASSES = (
    "com/misterpemodder/shulkerboxtooltip/impl/renderer/BasePreviewRenderer.class",
    "com/aizistral/nochatreports/common/mixins/client/MixinOnlineServerEntry.class",
)

JAVA_PATCHER = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;

public class PatchVisualsQoLRework {
    static final String MARKER_SBT = "oalgo$toClientTooltips";
    static final String MARKER_NCR = "oalgo$toLiteralComponents";

    static boolean hasMethod(ClassNode cn, String name) {
        for (MethodNode mn : cn.methods) if (name.equals(mn.name)) return true;
        return false;
    }

    static void verifyClass(byte[] bytes, String label) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, ClassReader.EXPAND_FRAMES);
        CheckClassAdapter.verify(new ClassReader(bytes), false, new PrintWriter(new StringWriter() {
            @Override public void close() throws IOException {
                String s = toString();
                if (!s.isEmpty()) throw new IllegalStateException("CheckClassAdapter failed on " + label + ":\n" + s);
            }
        }));
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : cn.methods) {
            try {
                analyzer.analyze(cn.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed on " + label + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
    }

    static byte[] writeClass(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    static AbstractInsnNode[] realInsns(MethodNode mn) {
        List<AbstractInsnNode> out = new ArrayList<>();
        for (AbstractInsnNode in = mn.instructions.getFirst(); in != null; in = in.getNext()) {
            if (in.getOpcode() >= 0) out.add(in);
        }
        return out.toArray(new AbstractInsnNode[0]);
    }

    // 1. BasePreviewRenderer.drawInnerTooltip: zero-stream Component -> ClientTooltipComponent conversion
    static int patchBasePreviewRenderer(ClassNode cn) {
        if (hasMethod(cn, MARKER_SBT)) return 0;
        int replaced = 0;
        for (MethodNode mn : cn.methods) {
            if (!"drawInnerTooltip".equals(mn.name)) continue;
            AbstractInsnNode[] arr = realInsns(mn);
            for (int i = 0; i <= arr.length - 8; i++) {
                // Match: List.stream(), Indy apply, Stream.map, Indy apply, Stream.map, Util.toMutableList(), Stream.collect, CHECKCAST List
                if (arr[i] instanceof MethodInsnNode m0 && "java/util/List".equals(m0.owner) && "stream".equals(m0.name)
                    && arr[i+1] instanceof InvokeDynamicInsnNode
                    && arr[i+2] instanceof MethodInsnNode m1 && "java/util/stream/Stream".equals(m1.owner) && "map".equals(m1.name)
                    && arr[i+3] instanceof InvokeDynamicInsnNode
                    && arr[i+4] instanceof MethodInsnNode m2 && "java/util/stream/Stream".equals(m2.owner) && "map".equals(m2.name)
                    && arr[i+5] instanceof MethodInsnNode m3 && "net/minecraft/util/Util".equals(m3.owner) && "toMutableList".equals(m3.name)
                    && arr[i+6] instanceof MethodInsnNode m4 && "java/util/stream/Stream".equals(m4.owner) && "collect".equals(m4.name)
                    && arr[i+7] instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.CHECKCAST && "java/util/List".equals(ti.desc)) {
                    mn.instructions.insertBefore(arr[i], new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, MARKER_SBT, "(Ljava/util/List;)Ljava/util/List;", false));
                    for (int k = 0; k < 8; k++) mn.instructions.remove(arr[i + k]);
                    replaced++;
                    i += 7;
                }
            }
        }
        if (replaced != 1) throw new IllegalStateException("BasePreviewRenderer expected 1 tooltip stream, got " + replaced);

        MethodNode helper = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, MARKER_SBT, "(Ljava/util/List;)Ljava/util/List;", null, null);
        LabelNode lLoop = new LabelNode();
        LabelNode lDone = new LabelNode();
        InsnList il = helper.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        il.add(new VarInsnNode(Opcodes.ISTORE, 1));
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 3));
        il.add(lLoop);
        il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{"java/util/List", Opcodes.INTEGER, "java/util/ArrayList", Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/network/chat/Component"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/network/chat/Component", "getVisualOrderText", "()Lnet/minecraft/util/FormattedCharSequence;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/client/gui/screens/inventory/tooltip/ClientTooltipComponent", "create", "(Lnet/minecraft/util/FormattedCharSequence;)Lnet/minecraft/client/gui/screens/inventory/tooltip/ClientTooltipComponent;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new IincInsnNode(3, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        il.add(lDone);
        il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{"java/util/List", Opcodes.INTEGER, "java/util/ArrayList", Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(helper);
        return 1;
    }

    // 2. MixinOnlineServerEntry.onRender: zero-stream String -> Component.literal conversion
    static int patchOnlineServerEntry(ClassNode cn) {
        if (hasMethod(cn, MARKER_NCR)) return 0;
        int replaced = 0;
        for (MethodNode mn : cn.methods) {
            if (!"onRender".equals(mn.name)) continue;
            AbstractInsnNode[] arr = realInsns(mn);
            for (int i = 0; i <= arr.length - 7; i++) {
                // Match: List.stream(), Indy apply(literal), Stream.map, Indy get(ArrayList::new), Collectors.toCollection, Stream.collect, CHECKCAST List
                if (arr[i] instanceof MethodInsnNode m0 && "java/util/List".equals(m0.owner) && "stream".equals(m0.name)
                    && arr[i+1] instanceof InvokeDynamicInsnNode
                    && arr[i+2] instanceof MethodInsnNode m1 && "java/util/stream/Stream".equals(m1.owner) && "map".equals(m1.name)
                    && arr[i+3] instanceof InvokeDynamicInsnNode
                    && arr[i+4] instanceof MethodInsnNode m2 && "java/util/stream/Collectors".equals(m2.owner) && "toCollection".equals(m2.name)
                    && arr[i+5] instanceof MethodInsnNode m3 && "java/util/stream/Stream".equals(m3.owner) && "collect".equals(m3.name)
                    && arr[i+6] instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.CHECKCAST && "java/util/List".equals(ti.desc)) {
                    mn.instructions.insertBefore(arr[i], new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, MARKER_NCR, "(Ljava/util/List;)Ljava/util/List;", false));
                    for (int k = 0; k < 7; k++) mn.instructions.remove(arr[i + k]);
                    replaced++;
                    i += 6;
                }
            }
        }
        if (replaced != 1) throw new IllegalStateException("MixinOnlineServerEntry expected 1 stream, got " + replaced);

        MethodNode helper = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, MARKER_NCR, "(Ljava/util/List;)Ljava/util/List;", null, null);
        LabelNode lLoop = new LabelNode();
        LabelNode lDone = new LabelNode();
        InsnList il = helper.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        il.add(new VarInsnNode(Opcodes.ISTORE, 1));
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 3));
        il.add(lLoop);
        il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{"java/util/List", Opcodes.INTEGER, "java/util/ArrayList", Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/String"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/network/chat/Component", "literal", "(Ljava/lang/String;)Lnet/minecraft/network/chat/MutableComponent;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new IincInsnNode(3, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        il.add(lDone);
        il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{"java/util/List", Opcodes.INTEGER, "java/util/ArrayList", Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(helper);
        return 1;
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path jarPath = Path.of(args[1]);
        Path outDir = Path.of(args[2]);
        Files.createDirectories(outDir);

        String[] targets = {
            "com/misterpemodder/shulkerboxtooltip/impl/renderer/BasePreviewRenderer.class",
            "com/aizistral/nochatreports/common/mixins/client/MixinOnlineServerEntry.class"
        };

        int pending = 0, already = 0;
        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            for (String entry : targets) {
                ZipEntry ze = zf.getEntry(entry);
                if (ze == null) throw new IllegalStateException("Missing target class: " + entry);
                byte[] orig;
                try (InputStream is = zf.getInputStream(ze)) { orig = is.readAllBytes(); }
                ClassNode cn = new ClassNode();
                new ClassReader(orig).accept(cn, ClassReader.EXPAND_FRAMES);
                int changed = entry.endsWith("BasePreviewRenderer.class")
                    ? patchBasePreviewRenderer(cn)
                    : patchOnlineServerEntry(cn);
                if (changed == 0) {
                    already++;
                } else {
                    pending++;
                    if ("apply".equals(mode)) {
                        byte[] out = writeClass(cn);
                        verifyClass(out, entry);
                        Path dst = outDir.resolve(entry);
                        Files.createDirectories(dst.getParent());
                        Files.write(dst, out);
                    }
                }
            }
        }
        System.out.println("RESULT mode=" + mode + " pending=" + pending + " already=" + already);
        if ("check".equals(mode) && pending > 0) System.exit(1);
    }
}
"""


def resolve_jar(arg: str | None) -> Path:
    if not arg:
        return DEFAULT_JAR
    p = Path(arg)
    if p.is_file():
        return p
    if p.is_dir():
        cand = p / JAR_NAME
        if cand.is_file():
            return cand
    raise FileNotFoundError(f"Cannot locate {JAR_NAME} from {arg}")


def compile_helper(tmp: Path) -> tuple[str, str]:
    javac, java = find_java_tools()
    asm_cp = find_asm_classpath()
    src = tmp / "PatchVisualsQoLRework.java"
    src.write_text(JAVA_PATCHER, encoding="utf-8")
    rc = subprocess.run([javac, "-cp", asm_cp, "-d", str(tmp), str(src)], capture_output=True, text=True)
    if rc.returncode != 0:
        raise RuntimeError(f"javac failed:\n{rc.stderr}\n{rc.stdout}")
    return java, f"{tmp}{os.pathsep}{asm_cp}"


def apply_jar(jar_path: Path, mode: str) -> int:
    with tempfile.TemporaryDirectory(prefix="visqol_rework_") as td:
        tmp = Path(td)
        java, cp = compile_helper(tmp)
        out_dir = tmp / "out"
        rc = subprocess.run([java, "-cp", cp, "PatchVisualsQoLRework", mode, str(jar_path), str(out_dir)], capture_output=True, text=True)
        print(rc.stdout.strip())
        if rc.stderr.strip():
            print(rc.stderr.strip(), file=sys.stderr)
        if mode == "check":
            return rc.returncode
        if rc.returncode != 0:
            return 2
        replacements: dict[str, bytes] = {}
        for rel in TARGET_CLASSES:
            f = out_dir / rel
            if f.is_file():
                replacements[rel] = f.read_bytes()
        if not replacements:
            return 0
        with zipfile.ZipFile(jar_path, "r") as zf:
            has_sig = any(is_signature_entry(n) for n in zf.namelist())
        if has_sig:
            tmp_jar = jar_path.with_name(jar_path.name + ".nosig.tmp")
            with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_jar, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                for info in zin.infolist():
                    if is_signature_entry(info.filename):
                        continue
                    data = replacements.get(info.filename, zin.read(info.filename))
                    out_info = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                    out_info.external_attr = info.external_attr
                    out_info.internal_attr = info.internal_attr
                    out_info.create_system = info.create_system
                    out_info.comment = info.comment
                    out_info.extra = info.extra
                    out_info.compress_type = zipfile.ZIP_STORED if (info.is_dir() or info.compress_type == zipfile.ZIP_STORED) else zipfile.ZIP_DEFLATED
                    zout.writestr(out_info, data)
            os.replace(tmp_jar, jar_path)
        else:
            rewrite_jar_atomic(jar_path, replacements)
        verify_zip_integrity(jar_path)
        return 0


def self_test(jar_path: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="visqol_selftest_") as td:
        tmp = Path(td)
        a = tmp / "a.jar"
        b = tmp / "b.jar"
        shutil.copy2(jar_path, a)
        shutil.copy2(jar_path, b)
        r1 = apply_jar(a, "apply")
        h1 = sha256_file(a)
        chk = apply_jar(a, "check")
        r2 = apply_jar(a, "apply")
        h2 = sha256_file(a)
        r3 = apply_jar(b, "apply")
        h3 = sha256_file(b)
        idem = (r1 == 0 and chk == 0 and r2 == 0 and h1 == h2)
        det = (r3 == 0 and h1 == h3)
        bad = tmp / "bad.jar"
        with zipfile.ZipFile(bad, "w") as z:
            z.writestr("dummy.txt", b"x")
        neg = (apply_jar(bad, "apply") == 2)
        with zipfile.ZipFile(a, "r") as z:
            tz = z.testzip()
            bad_jij = 0
            for info in z.infolist():
                if info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar") and info.compress_type != zipfile.ZIP_STORED:
                    bad_jij += 1
        print(f"SELF_TEST IDEM={idem} DET={det} NEG={neg} testzip={tz} bad_jij={bad_jij} sha256={h1}")
        return 0 if (idem and det and neg and tz is None and bad_jij == 0) else 2


def main() -> int:
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--self-test", action="store_true")
    ap.add_argument("target", nargs="?")
    args = ap.parse_args()
    try:
        jar = resolve_jar(args.target)
        if args.self_test:
            return self_test(jar)
        return apply_jar(jar, "check" if args.check else "apply")
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
