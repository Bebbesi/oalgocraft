#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x Wave 4 patcher for spark-1.10.201-neoforge.jar.

Fixes (preserves patch_swarm_v25_slice23_26_4 --target spark):
  - me/lucko/spark/common/platform/world/AsyncWorldInfoProvider.get(CompletableFuture):
      * Raise world-statistics wait timeout from 5s to 15s (tolerates transient 4-core
        integrated server load/GC pauses; WorldMetricsCollector schedules at 10s fixed
        rate on MonitoringExecutor so per-task executions never overlap).
      * Call future.cancel(false) on TimeoutException.
      * Rate-limit the "Timed out waiting for world statistics" WARNING via static
        AtomicBoolean oalgo$inTimeout so a sustained stall logs once instead of
        repeating every 10s (resetting automatically on the next successful call).

Uses ClassReader.EXPAND_FRAMES + ClassWriter.COMPUTE_MAXS + explicit F_NEW FrameNodes only
(no automatic frame recomputation), verified with CheckClassAdapter + BasicVerifier.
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

from jar_tools import find_asm_jars, find_java_tool, rewrite_jar_atomic, sha256_file, verify_zip_integrity

DEFAULT_JAR = Path(r"C:\oalgocraft\_release_staging\v1.0.15\mods\spark-1.10.201-neoforge.jar")
TARGET_CLASS = "me/lucko/spark/common/platform/world/AsyncWorldInfoProvider.class"

JAVA_SOURCE = r"""
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public final class PatchW4SparkTimeout {
    private static final String FLAG = "oalgo$inTimeout";
    private static final String AB = "java/util/concurrent/atomic/AtomicBoolean";
    private static final String AB_DESC = "Ljava/util/concurrent/atomic/AtomicBoolean;";
    private static final String WARN_MSG = "Timed out waiting for world statistics";

    private static byte[] writeAndVerify(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] bytes = cw.toByteArray();
        ClassNode check = new ClassNode();
        new ClassReader(bytes).accept(new CheckClassAdapter(check, false), ClassReader.EXPAND_FRAMES);
        for (MethodNode mn : check.methods) {
            if ((mn.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            try {
                new Analyzer<>(new BasicVerifier()).analyze(check.name, mn);
            } catch (AnalyzerException e) {
                throw new RuntimeException("BasicVerifier failed on " + check.name + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
        return bytes;
    }

    private static boolean hasField(ClassNode cn, String name, String desc) {
        for (FieldNode fn : cn.fields) {
            if (fn.name.equals(name) && fn.desc.equals(desc)) return true;
        }
        return false;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        }
        return null;
    }

    public static void main(String[] args) throws Exception {
        boolean apply = args[0].equals("apply");
        Path inFile = Path.of(args[1]);
        Path outFile = Path.of(args[2]);

        ClassNode cn = new ClassNode();
        new ClassReader(Files.readAllBytes(inFile)).accept(cn, ClassReader.EXPAND_FRAMES);

        MethodNode mn = findMethod(cn, "get", "(Ljava/util/concurrent/CompletableFuture;)Ljava/lang/Object;");
        if (mn == null) {
            throw new RuntimeException("PRECONDITION_MISMATCH: missing AsyncWorldInfoProvider.get");
        }

        boolean hasFlag = hasField(cn, FLAG, AB_DESC);
        LdcInsnNode timeout5 = null;
        boolean hasTimeout15 = false;
        boolean hasCancel = false;
        MethodInsnNode cfGet = null;
        MethodInsnNode logCall = null;
        TryCatchBlockNode timeoutTc = null;
        for (TryCatchBlockNode tc : mn.tryCatchBlocks) {
            if ("java/util/concurrent/TimeoutException".equals(tc.type)) {
                timeoutTc = tc;
                break;
            }
        }
        if (timeoutTc == null) {
            throw new RuntimeException("PRECONDITION_MISMATCH: missing TimeoutException handler");
        }

        boolean sawWarn = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode ldc) {
                if (Long.valueOf(5L).equals(ldc.cst)) timeout5 = ldc;
                if (Long.valueOf(15L).equals(ldc.cst)) hasTimeout15 = true;
                if (WARN_MSG.equals(ldc.cst)) sawWarn = true;
            } else if (n instanceof MethodInsnNode mi) {
                if (mi.owner.equals("java/util/concurrent/CompletableFuture") && mi.name.equals("get")
                        && mi.desc.equals("(JLjava/util/concurrent/TimeUnit;)Ljava/lang/Object;")) {
                    cfGet = mi;
                } else if (mi.owner.equals("java/util/concurrent/CompletableFuture") && mi.name.equals("cancel")
                        && mi.desc.equals("(Z)Z")) {
                    hasCancel = true;
                } else if (sawWarn && logCall == null && mi.owner.equals("me/lucko/spark/common/SparkPlugin")
                        && mi.name.equals("log") && mi.desc.equals("(Ljava/util/logging/Level;Ljava/lang/String;)V")) {
                    logCall = mi;
                }
            }
        }

        if (hasFlag && hasTimeout15 && hasCancel && timeout5 == null) {
            System.out.println("RESULT pending=0 already=1");
            return;
        }
        if (timeout5 == null || cfGet == null || logCall == null) {
            throw new RuntimeException("PRECONDITION_MISMATCH: unexpected AsyncWorldInfoProvider.get bytecode");
        }

        if (!apply) {
            System.out.println("RESULT pending=1 already=0");
            return;
        }

        // 1. Add static final AtomicBoolean oalgo$inTimeout initialized in <clinit>
        if (!hasFlag) {
            cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL, FLAG, AB_DESC, null, null));
            MethodNode clinit = findMethod(cn, "<clinit>", "()V");
            InsnList init = new InsnList();
            init.add(new TypeInsnNode(Opcodes.NEW, AB));
            init.add(new InsnNode(Opcodes.DUP));
            init.add(new InsnNode(Opcodes.ICONST_0));
            init.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, AB, "<init>", "(Z)V", false));
            init.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, FLAG, AB_DESC));
            if (clinit == null) {
                clinit = new MethodNode(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
                init.add(new InsnNode(Opcodes.RETURN));
                clinit.instructions.add(init);
                cn.methods.add(clinit);
            } else {
                clinit.instructions.insert(init);
            }
        }

        // 2. Raise timeout 5L -> 15L
        timeout5.cst = Long.valueOf(15L);

        // 3. Reset oalgo$inTimeout to false right after CompletableFuture.get succeeds
        //    (stack at cfGet+1 is [Object]; leaving [Object] intact for ARETURN)
        InsnList onOk = new InsnList();
        onOk.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, FLAG, AB_DESC));
        onOk.add(new InsnNode(Opcodes.ICONST_0));
        onOk.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, AB, "set", "(Z)V", false));
        mn.instructions.insert(cfGet, onOk);

        // 4. Inside TimeoutException handler:
        //    First call future.cancel(false) after the handler's ASTORE 2,
        //    then guard the plugin.log(...) block with oalgo$inTimeout.compareAndSet(false, true).
        AbstractInsnNode handlerStore = timeoutTc.handler.getNext();
        while (handlerStore != null && (handlerStore instanceof LabelNode || handlerStore instanceof LineNumberNode || handlerStore instanceof FrameNode)) {
            handlerStore = handlerStore.getNext();
        }
        if (!(handlerStore instanceof VarInsnNode vi) || vi.getOpcode() != Opcodes.ASTORE) {
            throw new RuntimeException("PRECONDITION_MISMATCH: expected ASTORE at TimeoutException handler");
        }
        int exSlot = vi.var;
        InsnList guardStart = new InsnList();
        guardStart.add(new VarInsnNode(Opcodes.ALOAD, 1));
        guardStart.add(new InsnNode(Opcodes.ICONST_0));
        guardStart.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/CompletableFuture", "cancel", "(Z)Z", false));
        guardStart.add(new InsnNode(Opcodes.POP));
        guardStart.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, FLAG, AB_DESC));
        guardStart.add(new InsnNode(Opcodes.ICONST_0));
        guardStart.add(new InsnNode(Opcodes.ICONST_1));
        guardStart.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, AB, "compareAndSet", "(ZZ)Z", false));
        LabelNode lSkipLog = new LabelNode();
        guardStart.add(new JumpInsnNode(Opcodes.IFEQ, lSkipLog));
        mn.instructions.insert(handlerStore, guardStart);

        InsnList afterLog = new InsnList();
        afterLog.add(lSkipLog);
        Object[] locals = new Object[Math.max(3, exSlot + 1)];
        locals[0] = cn.name;
        locals[1] = "java/util/concurrent/CompletableFuture";
        for (int i = 2; i < exSlot; i++) locals[i] = Opcodes.TOP;
        locals[exSlot] = "java/util/concurrent/TimeoutException";
        afterLog.add(new FrameNode(Opcodes.F_NEW, locals.length, locals, 0, new Object[0]));
        mn.instructions.insert(logCall, afterLog);

        Files.createDirectories(outFile.getParent());
        Files.write(outFile, writeAndVerify(cn));
        System.out.println("RESULT pending=1 already=0");
    }
}
"""


def compile_patcher(work: Path) -> tuple[str, str]:
    javac = find_java_tool("javac")
    java = find_java_tool("java")
    cp = os.pathsep.join(str(p) for p in find_asm_jars())
    src = work / "PatchW4SparkTimeout.java"
    classes = work / "classes"
    classes.mkdir(parents=True, exist_ok=True)
    src.write_text(JAVA_SOURCE, encoding="utf-8")
    r = subprocess.run([javac, "-cp", cp, "-d", str(classes), str(src)], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"javac failed:\n{r.stderr}\n{r.stdout}")
    return java, os.pathsep.join([str(classes), cp])


def process_jar(jar_path: Path, check_only: bool) -> int:
    if not jar_path.is_file():
        print(f"ERROR: missing jar {jar_path}", file=sys.stderr)
        return 2
    with tempfile.TemporaryDirectory(prefix="w4_spark_") as td:
        work = Path(td)
        with zipfile.ZipFile(jar_path, "r") as zf:
            if TARGET_CLASS not in zf.namelist():
                raise RuntimeError(f"PRECONDITION_MISMATCH: missing {TARGET_CLASS}")
            raw = zf.read(TARGET_CLASS)
        in_f = work / "in.class"
        out_f = work / "out.class"
        in_f.write_bytes(raw)
        java, cp = compile_patcher(work)
        mode = "check" if check_only else "apply"
        r = subprocess.run([java, "-cp", cp, "PatchW4SparkTimeout", mode, str(in_f), str(out_f)],
                           capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(f"PatchW4SparkTimeout failed:\n{r.stderr}\n{r.stdout}")
        res_line = [ln for ln in r.stdout.splitlines() if ln.startswith("RESULT ")][-1]
        kv = dict(tok.split("=") for tok in res_line.split()[1:])
        pending, already = int(kv["pending"]), int(kv["already"])
        if check_only:
            print(f"{'PATCHED' if pending == 0 else 'UNPATCHED'} {jar_path.name} (pending={pending} already={already})")
            return 0 if pending == 0 else 1
        if pending == 0:
            print(f"ALREADY_PATCHED {jar_path.name} (already={already})")
            return 0
        rewrite_jar_atomic(jar_path, {TARGET_CLASS: out_f.read_bytes()})
        verify_zip_integrity(jar_path)
        print(f"APPLIED {jar_path.name} (pending={pending} already={already} size={jar_path.stat().st_size} sha256={sha256_file(jar_path)})")
        return 0


def self_test(jar_path: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="w4_spark_st_") as td:
        tdir = Path(td)
        a, b, neg_jar = tdir / "a.jar", tdir / "b.jar", tdir / "neg.jar"
        shutil.copy2(jar_path, a)
        shutil.copy2(jar_path, b)
        rc1 = process_jar(a, check_only=False)
        chk = process_jar(a, check_only=True)
        h1 = sha256_file(a)
        rc2 = process_jar(a, check_only=False)
        h2 = sha256_file(a)
        rcb = process_jar(b, check_only=False)
        hb = sha256_file(b)
        idem = (rc1 == 0 and rc2 == 0 and chk == 0 and h1 == h2)
        det = (rcb == 0 and h1 == hb)
        with zipfile.ZipFile(neg_jar, "w") as zout:
            zout.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")
        neg = False
        try:
            process_jar(neg_jar, check_only=True)
        except RuntimeError as e:
            neg = "PRECONDITION_MISMATCH" in str(e)
        with zipfile.ZipFile(a, "r") as zf:
            tz = zf.testzip()
            names = zf.namelist()
            dups = len(names) - len(set(names))
        ok = idem and det and neg and tz is None and dups == 0
        print(f"SELF_TEST IDEM={idem} DET={det} NEG={neg} testzip={tz} dups={dups} sha256={h1}")
        return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--self-test", action="store_true")
    ap.add_argument("jar", nargs="?", type=Path, default=DEFAULT_JAR)
    args = ap.parse_args()
    if args.self_test:
        return self_test(args.jar)
    return process_jar(args.jar, check_only=args.check)


if __name__ == "__main__":
    raise SystemExit(main())
