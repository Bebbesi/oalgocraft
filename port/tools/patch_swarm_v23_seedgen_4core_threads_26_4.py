#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher for DistantHorizonsSeedGen SeedRetrievalQueue.

Fixes 4-core CPU oversubscription on hosts such as flyinguwu (i7-7700HQ, 4C/8T):
- Original `SeedRetrievalQueue.<init>` hardcodes
  `Executors.newFixedThreadPool(Math.max(1, availableProcessors() / 2), ...)`
  (4 NORM_PRIORITY worker threads on 4C/8T, ignoring DH `numberOfThreads` and
  `-Dmax.bg.threads`).
- Original `SeedRetrievalQueue.lambda$new$0` marks workers daemon but leaves thread
  priority at `Thread.NORM_PRIORITY` (5), competing with the Render thread.

Fix (OW2 ASM 9.x, EXPAND_FRAMES + COMPUTE_MAXS + explicit F_NEW frames, no
COMPUTE_FRAMES):
1. Adds `private static int oalgo$workerCount()` which caps pool size at:
   - `1` on `<= 4` logical CPUs
   - `2` on `5..8` logical CPUs (4C/8T)
   - `Math.max(1, cpus / 2)` on `> 8` logical CPUs
   - Further bounded by `-Dmax.bg.threads` (if valid >= 1) and
     `ThroughputLimits.distantHorizonsThreadCount()` (when DH configs are loaded).
2. Replaces the `Math.max(1, availableProcessors() / 2)` expression in
   `SeedRetrievalQueue.<init>` with `oalgo$workerCount()`.
3. Sets worker priority to `Thread.NORM_PRIORITY - 2` (3, matching Sodium
   `ChunkBuilder`) in `SeedRetrievalQueue.lambda$new$0`.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import find_asm_paths as find_asm_jars, find_java_tool as find_jdk_tool

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\missing-mods-staged\DistantHorizonsSeedGen-0.9.1-neoforge-26.4.jar")
TARGET_CLASS = "mobius/seedrenderer/dh/SeedRetrievalQueue.class"
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

JAVA_HELPER = r"""
import java.io.*;
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchSeedGen4CoreThreads {
    private static final String OWNER = "mobius/seedrenderer/dh/SeedRetrievalQueue";
    private static final String HELPER_NAME = "oalgo$workerCount";
    private static final String HELPER_DESC = "()I";
    private static final String INIT_DESC = "(Lmobius/seedrenderer/dh/SeedWorldGenerator;Ljava/lang/String;)V";
    private static final String FACTORY_NAME = "lambda$new$0";
    private static final String FACTORY_DESC = "(Ljava/lang/Runnable;)Ljava/lang/Thread;";
    private static final int WORKER_PRIORITY = 3; // Thread.NORM_PRIORITY - 2 (matches Sodium ChunkBuilder)

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        while (n != null && n.getOpcode() < 0) n = n.getNext();
        return n;
    }

    private static boolean isInsnOp(AbstractInsnNode n, int op) {
        return n != null && n.getOpcode() == op;
    }

    private static boolean isMethodInsn(AbstractInsnNode n, int op, String owner, String name, String desc) {
        if (!(n instanceof MethodInsnNode m)) return false;
        return m.getOpcode() == op && owner.equals(m.owner) && name.equals(m.name) && desc.equals(m.desc);
    }

    private static boolean isFieldInsn(AbstractInsnNode n, int op, String owner, String name, String desc) {
        if (!(n instanceof FieldInsnNode f)) return false;
        return f.getOpcode() == op && owner.equals(f.owner) && name.equals(f.name) && desc.equals(f.desc);
    }

    private static MethodNode buildWorkerCountHelper() {
        MethodNode mn = new MethodNode(
            Opcodes.ACC_STATIC,
            HELPER_NAME,
            HELPER_DESC,
            null,
            null
        );
        InsnList insns = mn.instructions;

        LabelNode lCheck8 = new LabelNode();
        LabelNode lUseHalf = new LabelNode();
        LabelNode lAfterCap = new LabelNode();
        LabelNode lPropStart = new LabelNode();
        LabelNode lPropEnd = new LabelNode();
        LabelNode lPropCatch = new LabelNode();
        LabelNode lAfterProp = new LabelNode();
        LabelNode lDhStart = new LabelNode();
        LabelNode lDhEnd = new LabelNode();
        LabelNode lDhCatch = new LabelNode();
        LabelNode lAfterDh = new LabelNode();

        // int cpus = Runtime.getRuntime().availableProcessors();       // local 0: int
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Runtime", "getRuntime", "()Ljava/lang/Runtime;", false));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Runtime", "availableProcessors", "()I", false));
        insns.add(new VarInsnNode(Opcodes.ISTORE, 0));

        // int half = Math.max(1, cpus / 2);                            // local 1: int
        insns.add(new InsnNode(Opcodes.ICONST_1));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 0));
        insns.add(new InsnNode(Opcodes.ICONST_2));
        insns.add(new InsnNode(Opcodes.IDIV));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
        insns.add(new VarInsnNode(Opcodes.ISTORE, 1));

        // int cap = (cpus <= 4) ? 1 : (cpus <= 8) ? 2 : half;          // local 2: int
        insns.add(new VarInsnNode(Opcodes.ILOAD, 0));
        insns.add(new InsnNode(Opcodes.ICONST_4));
        insns.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lCheck8));
        insns.add(new InsnNode(Opcodes.ICONST_1));
        insns.add(new VarInsnNode(Opcodes.ISTORE, 2));
        insns.add(new JumpInsnNode(Opcodes.GOTO, lAfterCap));

        insns.add(lCheck8);
        insns.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[0]));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 0));
        insns.add(new IntInsnNode(Opcodes.BIPUSH, 8));
        insns.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lUseHalf));
        insns.add(new InsnNode(Opcodes.ICONST_2));
        insns.add(new VarInsnNode(Opcodes.ISTORE, 2));
        insns.add(new JumpInsnNode(Opcodes.GOTO, lAfterCap));

        insns.add(lUseHalf);
        insns.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[0]));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 1));
        insns.add(new VarInsnNode(Opcodes.ISTORE, 2));

        insns.add(lAfterCap);
        insns.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[0]));

        // String prop = System.getProperty("max.bg.threads");          // local 3: String
        insns.add(new LdcInsnNode("max.bg.threads"));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/System", "getProperty", "(Ljava/lang/String;)Ljava/lang/String;", false));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 3));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 3));
        insns.add(new JumpInsnNode(Opcodes.IFNULL, lAfterProp));

        insns.add(lPropStart);
        // int parsed = Integer.parseInt(prop.trim());                  // local 4: int
        insns.add(new VarInsnNode(Opcodes.ALOAD, 3));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "trim", "()Ljava/lang/String;", false));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Integer", "parseInt", "(Ljava/lang/String;)I", false));
        insns.add(new VarInsnNode(Opcodes.ISTORE, 4));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 4));
        insns.add(new InsnNode(Opcodes.ICONST_1));
        insns.add(new JumpInsnNode(Opcodes.IF_ICMPLT, lPropEnd));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 4));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 2));
        insns.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lPropEnd));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 4));
        insns.add(new VarInsnNode(Opcodes.ISTORE, 2));
        insns.add(lPropEnd);
        insns.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, "java/lang/String"}, 0, new Object[0]));
        insns.add(new JumpInsnNode(Opcodes.GOTO, lAfterProp));

        insns.add(lPropCatch);
        insns.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, "java/lang/String"}, 1, new Object[]{"java/lang/NumberFormatException"}));
        insns.add(new InsnNode(Opcodes.POP));

        insns.add(lAfterProp);
        insns.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, "java/lang/String"}, 0, new Object[0]));

        // Respect DH configured numberOfThreads when DH configs are already initialized
        insns.add(lDhStart);
        insns.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/seibel/distanthorizons/api/DhApi$Delayed", "configs", "Lcom/seibel/distanthorizons/api/interfaces/config/IDhApiConfig;"));
        insns.add(new JumpInsnNode(Opcodes.IFNULL, lDhEnd));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "mobius/seedrenderer/dh/ThroughputLimits", "distantHorizonsThreadCount", "()I", false));
        insns.add(new VarInsnNode(Opcodes.ISTORE, 4));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 4));
        insns.add(new InsnNode(Opcodes.ICONST_1));
        insns.add(new JumpInsnNode(Opcodes.IF_ICMPLT, lDhEnd));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 4));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 2));
        insns.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDhEnd));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 4));
        insns.add(new VarInsnNode(Opcodes.ISTORE, 2));
        insns.add(lDhEnd);
        insns.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, "java/lang/String"}, 0, new Object[0]));
        insns.add(new JumpInsnNode(Opcodes.GOTO, lAfterDh));

        insns.add(lDhCatch);
        insns.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, "java/lang/String"}, 1, new Object[]{"java/lang/Throwable"}));
        insns.add(new InsnNode(Opcodes.POP));

        insns.add(lAfterDh);
        insns.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, "java/lang/String"}, 0, new Object[0]));

        // return Math.max(1, Math.min(half, cap));
        insns.add(new InsnNode(Opcodes.ICONST_1));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 1));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 2));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
        insns.add(new InsnNode(Opcodes.IRETURN));

        mn.tryCatchBlocks.add(new TryCatchBlockNode(lPropStart, lPropEnd, lPropCatch, "java/lang/NumberFormatException"));
        mn.tryCatchBlocks.add(new TryCatchBlockNode(lDhStart, lDhEnd, lDhCatch, "java/lang/Throwable"));
        return mn;
    }

    private static AbstractInsnNode[] findUnpatchedInitSeq(MethodNode init) {
        for (AbstractInsnNode n = init.instructions.getFirst(); n != null; n = n.getNext()) {
            if (!isInsnOp(n, Opcodes.ICONST_1)) continue;
            AbstractInsnNode n1 = nextReal(n.getNext());
            AbstractInsnNode n2 = n1 == null ? null : nextReal(n1.getNext());
            AbstractInsnNode n3 = n2 == null ? null : nextReal(n2.getNext());
            AbstractInsnNode n4 = n3 == null ? null : nextReal(n3.getNext());
            AbstractInsnNode n5 = n4 == null ? null : nextReal(n4.getNext());
            if (isMethodInsn(n1, Opcodes.INVOKESTATIC, "java/lang/Runtime", "getRuntime", "()Ljava/lang/Runtime;")
                && isMethodInsn(n2, Opcodes.INVOKEVIRTUAL, "java/lang/Runtime", "availableProcessors", "()I")
                && isInsnOp(n3, Opcodes.ICONST_2)
                && isInsnOp(n4, Opcodes.IDIV)
                && isMethodInsn(n5, Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I")) {
                return new AbstractInsnNode[]{n, n1, n2, n3, n4, n5};
            }
        }
        return null;
    }

    private static boolean isInitPatched(MethodNode init) {
        for (AbstractInsnNode n = init.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isMethodInsn(n, Opcodes.INVOKESTATIC, OWNER, HELPER_NAME, HELPER_DESC)) {
                return true;
            }
        }
        return false;
    }

    private static boolean isFactoryPatched(MethodNode factory) {
        for (AbstractInsnNode n = factory.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isMethodInsn(n, Opcodes.INVOKEVIRTUAL, "java/lang/Thread", "setPriority", "(I)V")) {
                return true;
            }
        }
        return false;
    }

    private static AbstractInsnNode findFactoryAnchor(MethodNode factory) {
        for (AbstractInsnNode n = factory.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isMethodInsn(n, Opcodes.INVOKEVIRTUAL, "java/lang/Thread", "setDaemon", "(Z)V")) {
                return n;
            }
        }
        return null;
    }

    private static void verifyBytecode(byte[] classBytes) throws Exception {
        ClassReader cr = new ClassReader(classBytes);
        StringWriter sw = new StringWriter();
        CheckClassAdapter cca = new CheckClassAdapter(new ClassWriter(0), false);
        cr.accept(cca, ClassReader.EXPAND_FRAMES);
        ClassNode vn = new ClassNode();
        cr.accept(vn, ClassReader.EXPAND_FRAMES);
        for (MethodNode mn : vn.methods) {
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            analyzer.analyze(vn.name, mn);
        }
        String checkOut = sw.toString();
        if (!checkOut.isEmpty()) {
            throw new IllegalStateException("CheckClassAdapter errors:\n" + checkOut);
        }
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inPath = Paths.get(args[1]);
        Path outPath = args.length > 2 ? Paths.get(args[2]) : null;

        byte[] raw = Files.readAllBytes(inPath);
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, ClassReader.EXPAND_FRAMES);

        MethodNode init = null;
        MethodNode factory = null;
        boolean hasHelper = false;
        for (MethodNode mn : cn.methods) {
            if ("<init>".equals(mn.name) && INIT_DESC.equals(mn.desc)) init = mn;
            else if (FACTORY_NAME.equals(mn.name) && FACTORY_DESC.equals(mn.desc)) factory = mn;
            else if (HELPER_NAME.equals(mn.name) && HELPER_DESC.equals(mn.desc)) hasHelper = true;
        }
        if (init == null || factory == null) {
            throw new IllegalStateException("Missing expected SeedRetrievalQueue methods");
        }

        boolean initPatched = isInitPatched(init);
        boolean factoryPatched = isFactoryPatched(factory);
        AbstractInsnNode[] initSeq = initPatched ? null : findUnpatchedInitSeq(init);
        AbstractInsnNode factoryAnchor = factoryPatched ? null : findFactoryAnchor(factory);

        if ("check".equals(mode)) {
            if (hasHelper && initPatched && factoryPatched) {
                System.out.println("PATCHED");
                System.exit(0);
            }
            if ((!initPatched && initSeq == null) || (!factoryPatched && factoryAnchor == null)) {
                System.out.println("UNKNOWN_SHAPE");
                System.exit(2);
            }
            System.out.println("UNPATCHED");
            System.exit(1);
        }

        if ("apply".equals(mode)) {
            if (hasHelper && initPatched && factoryPatched) {
                Files.write(outPath, raw);
                System.out.println("ALREADY_PATCHED");
                System.exit(0);
            }
            if ((!initPatched && initSeq == null) || (!factoryPatched && factoryAnchor == null)) {
                throw new IllegalStateException("Unexpected bytecode shape in SeedRetrievalQueue");
            }
            if (!hasHelper) {
                cn.methods.add(buildWorkerCountHelper());
            }
            if (!initPatched) {
                init.instructions.insertBefore(
                    initSeq[0],
                    new MethodInsnNode(Opcodes.INVOKESTATIC, OWNER, HELPER_NAME, HELPER_DESC, false)
                );
                for (AbstractInsnNode node : initSeq) {
                    init.instructions.remove(node);
                }
            }
            if (!factoryPatched) {
                InsnList prio = new InsnList();
                prio.add(new VarInsnNode(Opcodes.ALOAD, 1));
                prio.add(new InsnNode(Opcodes.ICONST_3));
                prio.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Thread", "setPriority", "(I)V", false));
                factory.instructions.insert(factoryAnchor, prio);
            }
            ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
            cn.accept(cw);
            byte[] out = cw.toByteArray();
            verifyBytecode(out);
            Files.write(outPath, out);
            System.out.println("PATCHED");
            System.exit(0);
        }
        System.exit(2);
    }
}
"""


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def rewrite_jar(jar_path: Path, entry_name: str, new_bytes: bytes) -> None:
    tmp_path = jar_path.with_suffix(jar_path.suffix + ".tmp")
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            for info in zin.infolist():
                if info.filename == entry_name:
                    ni = zipfile.ZipInfo(info.filename, date_time=FIXED_ZIP_TIME)
                    ni.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(ni, new_bytes)
                else:
                    zout.writestr(info, zin.read(info.filename))
        os.replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()


def compile_helper(td: Path, javac: str, cp: str) -> None:
    src = td / "PatchSeedGen4CoreThreads.java"
    src.write_text(JAVA_HELPER, encoding="utf-8")
    r = subprocess.run([javac, "-cp", cp, str(src)], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        raise RuntimeError(f"javac failed:\n{r.stdout}\n{r.stderr}")


def run_helper(td: Path, java: str, cp: str, mode: str, inp: Path, out: Path | None = None, extra_cp: str = "") -> subprocess.CompletedProcess[str]:
    full_cp = f"{td}{os.pathsep}{cp}" + (f"{os.pathsep}{extra_cp}" if extra_cp else "")
    cmd = [java, "-cp", full_cp, "PatchSeedGen4CoreThreads", mode, str(inp)]
    if out is not None:
        cmd.append(str(out))
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")


def check_zip_integrity(jar_path: Path) -> None:
    with zipfile.ZipFile(jar_path, "r") as z:
        bad = z.testzip()
        if bad is not None:
            raise RuntimeError(f"Corrupt zip entry: {bad}")


def jvm_verify_class(td: Path, java: str, jar_path: Path, patched_bytes: bytes, dh_search_dir: Path | None = None) -> None:
    # Write patched class to temp override dir ahead of jar & invoke HotSpot -Xverify:all
    ov = td / "verify_cp"
    cls_file = ov / TARGET_CLASS
    cls_file.parent.mkdir(parents=True, exist_ok=True)
    cls_file.write_bytes(patched_bytes)

    harness = td / "VerifySeedGenThreads.java"
    harness.write_text(
        """
import java.lang.reflect.Method;
import java.lang.reflect.Modifier;
public class VerifySeedGenThreads {
    public static void main(String[] args) throws Exception {
        Class<?> c = Class.forName("mobius.seedrenderer.dh.SeedRetrievalQueue", false, VerifySeedGenThreads.class.getClassLoader());
        Method m = c.getDeclaredMethod("oalgo$workerCount");
        if (!Modifier.isStatic(m.getModifiers()) || m.getReturnType() != int.class) {
            throw new AssertionError("Bad helper signature: " + m);
        }
        m.setAccessible(true);
        // Verify helper executes cleanly without DH configs initialized and respects max.bg.threads=1
        System.setProperty("max.bg.threads", "1");
        int w1 = (Integer) m.invoke(null);
        if (w1 != 1) throw new AssertionError("Expected 1 with max.bg.threads=1, got " + w1);
        System.setProperty("max.bg.threads", "notanumber");
        int w2 = (Integer) m.invoke(null);
        if (w2 < 1) throw new AssertionError("Expected >=1 with bad prop, got " + w2);
        // Verify ThreadFactory lambda sets daemon=true and priority=3
        Method f = c.getDeclaredMethod("lambda$new$0", Runnable.class);
        f.setAccessible(true);
        Thread t = (Thread) f.invoke(null, (Runnable) () -> {});
        if (!t.isDaemon() || t.getPriority() != 3) {
            throw new AssertionError("Bad worker thread daemon=" + t.isDaemon() + " prio=" + t.getPriority());
        }
        System.out.println("JVM_VERIFY_OK w1=" + w1 + " w2=" + w2 + " daemon=" + t.isDaemon() + " prio=" + t.getPriority());
    }
}
""",
        encoding="utf-8",
    )
    # Also run CheckClassAdapter.verify(SimpleVerifier) with DH + SeedGen on classpath when available
    check_tool = td / "CheckVerify.java"
    check_tool.write_text(
        """
import java.io.*; import java.nio.file.*; import org.objectweb.asm.*; import org.objectweb.asm.util.*;
public class CheckVerify {
    public static void main(String[] args) throws Exception {
        byte[] b = Files.readAllBytes(Paths.get(args[0]));
        StringWriter sw = new StringWriter();
        CheckClassAdapter.verify(new ClassReader(b), CheckVerify.class.getClassLoader(), false, new PrintWriter(sw));
        if (!sw.toString().isEmpty()) throw new IllegalStateException(sw.toString());
        System.out.println("CCA_SIMPLE_VERIFY_OK");
    }
}
""",
        encoding="utf-8",
    )
    asm_cp = os.pathsep.join(find_asm_jars())
    dh_dir = dh_search_dir if dh_search_dir is not None else jar_path.parent
    dh_jar = dh_dir / "DistantHorizons-3.4.1-26.4-fabric-neoforge.jar"
    extra_cp = f"{ov}{os.pathsep}{jar_path}"
    if dh_jar.is_file():
        extra_cp += f"{os.pathsep}{dh_jar}"
    javac = find_jdk_tool("javac")
    if dh_jar.is_file():
        rc0 = subprocess.run([javac, "-cp", asm_cp, "-d", str(td), str(check_tool)], capture_output=True, text=True, encoding="utf-8", errors="replace")
        if rc0.returncode != 0:
            raise RuntimeError(f"CheckVerify javac failed:\n{rc0.stdout}\n{rc0.stderr}")
        rv0 = subprocess.run([java, "-cp", f"{td}{os.pathsep}{asm_cp}{os.pathsep}{extra_cp}", "CheckVerify", str(cls_file)], capture_output=True, text=True, encoding="utf-8", errors="replace")
        if rv0.returncode != 0 or "CCA_SIMPLE_VERIFY_OK" not in rv0.stdout:
            raise RuntimeError(f"CheckVerify failed:\n{rv0.stdout}\n{rv0.stderr}")
        print(rv0.stdout.strip())
    rc = subprocess.run([javac, "-d", str(td), str(harness)], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if rc.returncode != 0:
        raise RuntimeError(f"harness javac failed:\n{rc.stdout}\n{rc.stderr}")
    rv = subprocess.run(
        [java, "-Xverify:all", "-cp", f"{td}{os.pathsep}{extra_cp}", "VerifySeedGenThreads"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if rv.returncode != 0 or "JVM_VERIFY_OK" not in rv.stdout:
        raise RuntimeError(f"JVM verify failed (rc={rv.returncode}):\n{rv.stdout}\n{rv.stderr}")
    print(rv.stdout.strip())


def run_self_test(jar_path: Path) -> int:
    javac = find_jdk_tool("javac")
    java = find_jdk_tool("java")
    cp = os.pathsep.join(find_asm_jars())
    with tempfile.TemporaryDirectory() as tmp:
        td = Path(tmp)
        compile_helper(td, javac, cp)
        c1 = td / "pass1.jar"
        c2 = td / "pass2.jar"
        shutil.copy2(jar_path, c1)
        shutil.copy2(jar_path, c2)

        with zipfile.ZipFile(c1, "r") as z:
            raw = z.read(TARGET_CLASS)
        inp = td / "in.class"
        out1 = td / "out1.class"
        out2 = td / "out2.class"
        inp.write_bytes(raw)

        r0 = run_helper(td, java, cp, "check", inp)
        r1 = run_helper(td, java, cp, "apply", inp, out1)
        if r1.returncode != 0:
            raise RuntimeError(f"apply pass1 failed: {r1.stdout} {r1.stderr}")
        rewrite_jar(c1, TARGET_CLASS, out1.read_bytes())
        check_zip_integrity(c1)

        rc = run_helper(td, java, cp, "check", out1)
        r2 = run_helper(td, java, cp, "apply", out1, out2)
        if r2.returncode != 0:
            raise RuntimeError(f"apply pass2 failed: {r2.stdout} {r2.stderr}")
        idem = out1.read_bytes() == out2.read_bytes()

        # Determinism check on fresh copy
        out_det = td / "out_det.class"
        rd = run_helper(td, java, cp, "apply", inp, out_det)
        if rd.returncode != 0:
            raise RuntimeError(f"det apply failed: {rd.stdout} {rd.stderr}")
        det = out1.read_bytes() == out_det.read_bytes()

        # Negative test: corrupt class fails check cleanly
        bad = td / "bad.class"
        bad.write_bytes(b"\xca\xfe\xba\xbe\x00\x00\x00\x41\x00\x01\x00")
        rn = run_helper(td, java, cp, "check", bad)
        neg = rn.returncode != 0

        jvm_verify_class(td, java, c1, out1.read_bytes(), dh_search_dir=jar_path.parent)
        print(
            f"SELF_TEST r0=({r0.returncode},{r0.stdout.strip()}) "
            f"r1=({r1.returncode},{r1.stdout.strip()}) "
            f"check=({rc.returncode},{rc.stdout.strip()}) "
            f"r2=({r2.returncode},{r2.stdout.strip()}) "
            f"IDEM={idem} DET={det} NEG={neg} testzip=None"
        )
        return 0 if (rc.returncode == 0 and idem and det and neg) else 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    mx = ap.add_mutually_exclusive_group(required=True)
    mx.add_argument("--check", action="store_true")
    mx.add_argument("--apply", action="store_true")
    mx.add_argument("--self-test", action="store_true")
    ap.add_argument("--jar", type=Path, default=DEFAULT_JAR)
    args = ap.parse_args()

    if not args.jar.is_file():
        print(f"ERROR: missing jar {args.jar}", file=sys.stderr)
        return 2

    if args.self_test:
        return run_self_test(args.jar)

    javac = find_jdk_tool("javac")
    java = find_jdk_tool("java")
    cp = os.pathsep.join(find_asm_jars())
    with zipfile.ZipFile(args.jar, "r") as z:
        if TARGET_CLASS not in z.namelist():
            print(f"ERROR: missing {TARGET_CLASS}", file=sys.stderr)
            return 2
        raw = z.read(TARGET_CLASS)

    with tempfile.TemporaryDirectory() as tmp:
        td = Path(tmp)
        compile_helper(td, javac, cp)
        inp = td / "in.class"
        out = td / "out.class"
        inp.write_bytes(raw)
        if args.check:
            r = run_helper(td, java, cp, "check", inp)
            print(r.stdout.strip())
            if r.stderr.strip():
                print(r.stderr.strip(), file=sys.stderr)
            return r.returncode
        r = run_helper(td, java, cp, "apply", inp, out)
        print(r.stdout.strip())
        if r.returncode != 0:
            print(r.stderr.strip(), file=sys.stderr)
            return r.returncode
        new_bytes = out.read_bytes()
        if new_bytes != raw:
            rewrite_jar(args.jar, TARGET_CLASS, new_bytes)
            check_zip_integrity(args.jar)
        jvm_verify_class(td, java, args.jar, new_bytes)
        print(f"SHA256={sha256_file(args.jar)} SIZE={args.jar.stat().st_size}")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
