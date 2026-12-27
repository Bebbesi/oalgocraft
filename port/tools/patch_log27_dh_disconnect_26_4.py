#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for DistantHorizons-3.4.1-26.4-fabric-neoforge.jar.

Fixes KAY-8 (P2):
  In LodBufferContainer.lambda$uploadBuffersAsync$0, when a buffer upload is cancelled or
  interrupted during manualCleanupTick / server disconnect, the catch (Exception e) block
  unconditionally logs:
      LOGGER.error("Failed to upload buffer. Error: [" + e.getMessage() + "].", e)
  (producing a burst of "Failed to upload buffer. Error: [null]." for InterruptedException),
  even though the sibling lambdas (lambda$tryMakeAndUploadBuffersAsync$1/$2/$4) already
  suppress logging when ExceptionUtil.isShutdownException(e) is true.

  This patch guards the LOGGER.error(...) call in lambda$uploadBuffersAsync$0 with
  `if (!ExceptionUtil.isShutdownException(e))` while keeping
  `vertexUploadFuture.completeExceptionally(e)` intact so cleanup/closing still runs cleanly.

Uses ClassReader.EXPAND_FRAMES, ClassWriter.COMPUTE_MAXS, Opcodes.F_NEW,
CheckClassAdapter, and BasicVerifier.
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

from jar_tools import find_asm_jars, find_java_tool, is_signature_entry, sha256_file, verify_zip_integrity

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\log27-staged\DistantHorizons-3.4.1-26.4-fabric-neoforge.jar")
FIXED_ZIP_TIME = (2025, 1, 1, 0, 0, 0)

TARGETS = [
    "com/seibel/distanthorizons/core/dataObjects/render/bufferBuilding/LodBufferContainer.class",
]

JAVA_SOURCE = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchLog27DhDisconnect {
    static int pending = 0;
    static int already = 0;

    static final String TARGET_METHOD = "lambda$uploadBuffersAsync$0";
    static final String TARGET_DESC =
            "(Ljava/util/concurrent/CompletableFuture;"
            + "Lcom/seibel/distanthorizons/api/interfaces/render/renderDef/objects/IDhApiVertexBufferWrapper;"
            + "Ljava/nio/ByteBuffer;"
            + "I"
            + "Ljava/util/concurrent/CompletableFuture;)V";
    static final String EXCEPTION_UTIL = "com/seibel/distanthorizons/core/util/ExceptionUtil";
    static final String DH_LOGGER = "com/seibel/distanthorizons/core/logging/DhLogger";

    static boolean isMeta(AbstractInsnNode n) {
        return n instanceof LabelNode || n instanceof LineNumberNode || n instanceof FrameNode;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        if (n == null) return null;
        n = n.getNext();
        while (n != null && isMeta(n)) n = n.getNext();
        return n;
    }

    static MethodNode reqMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && m.desc.equals(desc)) return m;
        }
        throw new IllegalStateException("PRECONDITION_MISMATCH: missing method " + cn.name + "." + name + desc);
    }

    static ClassNode readClass(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    static byte[] writeAndVerify(ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        ClassNode vcn = new ClassNode();
        new ClassReader(out).accept(new CheckClassAdapter(vcn, false), ClassReader.EXPAND_FRAMES);
        for (MethodNode m : vcn.methods) {
            if ((m.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            Analyzer<BasicValue> a = new Analyzer<>(new BasicVerifier());
            try {
                a.analyze(vcn.name, m);
            } catch (AnalyzerException e) {
                throw new IllegalStateException(
                        "BasicVerifier failed on " + vcn.name + "." + m.name + m.desc + ": " + e.getMessage(), e);
            }
        }
        return out;
    }

    static boolean patchLodBufferContainer(ClassNode cn, boolean checkOnly) {
        MethodNode m = reqMethod(cn, TARGET_METHOD, TARGET_DESC);

        TryCatchBlockNode excTcb = null;
        for (TryCatchBlockNode tcb : m.tryCatchBlocks) {
            if ("java/lang/Exception".equals(tcb.type)) {
                excTcb = tcb;
                break;
            }
        }
        if (excTcb == null) {
            throw new IllegalStateException("PRECONDITION_MISMATCH: missing catch(Exception) in " + TARGET_METHOD);
        }

        AbstractInsnNode firstHandlerInsn = nextReal(excTcb.handler);
        if (!(firstHandlerInsn instanceof VarInsnNode astore && astore.getOpcode() == Opcodes.ASTORE)) {
            throw new IllegalStateException("PRECONDITION_MISMATCH: expected ASTORE at catch handler in " + TARGET_METHOD);
        }
        int excVar = astore.var;

        // Find LOGGER.error(String, Object[]) inside the catch handler and check idempotency
        MethodInsnNode errorCall = null;
        boolean alreadyGuarded = false;
        for (AbstractInsnNode n = astore.getNext(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi) {
                if (EXCEPTION_UTIL.equals(mi.owner)
                        && "isShutdownException".equals(mi.name)
                        && "(Ljava/lang/Throwable;)Z".equals(mi.desc)) {
                    alreadyGuarded = true;
                } else if (DH_LOGGER.equals(mi.owner)
                        && "error".equals(mi.name)
                        && "(Ljava/lang/String;[Ljava/lang/Object;)V".equals(mi.desc)) {
                    errorCall = mi;
                    break;
                }
            }
        }
        if (errorCall == null) {
            throw new IllegalStateException("PRECONDITION_MISMATCH: missing DhLogger.error in " + TARGET_METHOD);
        }

        if (alreadyGuarded) {
            already++;
            return false;
        }

        pending++;
        if (checkOnly) {
            return false;
        }

        LabelNode skipLog = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, excVar));
        guard.add(new MethodInsnNode(
                Opcodes.INVOKESTATIC,
                EXCEPTION_UTIL,
                "isShutdownException",
                "(Ljava/lang/Throwable;)Z",
                false));
        guard.add(new JumpInsnNode(Opcodes.IFNE, skipLog));
        m.instructions.insert(astore, guard);

        InsnList afterLog = new InsnList();
        afterLog.add(skipLog);
        Object[] locals = new Object[] {
            "java/util/concurrent/CompletableFuture",
            "com/seibel/distanthorizons/api/interfaces/render/renderDef/objects/IDhApiVertexBufferWrapper",
            "java/nio/ByteBuffer",
            Opcodes.INTEGER,
            "java/util/concurrent/CompletableFuture",
            "java/lang/Exception",
        };
        afterLog.add(new FrameNode(Opcodes.F_NEW, locals.length, locals, 0, new Object[0]));
        m.instructions.insert(errorCall, afterLog);

        return true;
    }

    public static void main(String[] args) throws Exception {
        boolean checkOnly = args[0].equals("check");
        Path work = Path.of(args[1]);
        int count = Integer.parseInt(args[2]);

        for (int i = 0; i < count; i++) {
            byte[] data = Files.readAllBytes(work.resolve("in_" + i + ".class"));
            ClassNode cn = readClass(data);
            boolean modified;
            switch (cn.name) {
                case "com/seibel/distanthorizons/core/dataObjects/render/bufferBuilding/LodBufferContainer" ->
                        modified = patchLodBufferContainer(cn, checkOnly);
                default -> throw new IllegalStateException("Unexpected target class: " + cn.name);
            }
            if (!checkOnly && modified) {
                Files.write(work.resolve("out_" + i + ".class"), writeAndVerify(cn));
            }
        }
        System.out.println("RESULT pending=" + pending + " already=" + already);
    }
}
"""


def rewrite_jar_deterministic(jar_path: Path, replacements: dict[str, bytes]) -> None:
    """Atomically rewrite jar with fixed timestamps on replaced entries and ZIP_STORED preserved for JiJ."""
    tmp_path = jar_path.with_name(jar_path.name + ".tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            seen: set[str] = set()
            with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                for info in zin.infolist():
                    if is_signature_entry(info.filename):
                        continue
                    if info.filename in seen:
                        raise ValueError(f"Duplicate entry in source jar {jar_path.name}: {info.filename}")
                    seen.add(info.filename)
                    replaced = info.filename in replacements
                    data = replacements[info.filename] if replaced else zin.read(info.filename)
                    out_info = zipfile.ZipInfo(
                        info.filename,
                        date_time=FIXED_ZIP_TIME if replaced else info.date_time,
                    )
                    out_info.external_attr = info.external_attr
                    out_info.internal_attr = info.internal_attr
                    out_info.create_system = info.create_system
                    out_info.comment = info.comment
                    out_info.extra = b"" if replaced else info.extra
                    is_jij = info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar")
                    if info.is_dir() or info.compress_type == zipfile.ZIP_STORED or is_jij:
                        out_info.compress_type = zipfile.ZIP_STORED
                    else:
                        out_info.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(out_info, data)
        verify_zip_integrity(tmp_path)
        for attempt in range(8):
            try:
                os.replace(tmp_path, jar_path)
                return
            except PermissionError:
                if attempt == 7:
                    raise
                time.sleep(0.5)
    except BaseException:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def run_asm(jar_path: Path, check_only: bool) -> tuple[int, dict[str, bytes]]:
    asm_jars = find_asm_jars()
    asm_cp = os.pathsep.join(str(p) for p in asm_jars)
    javac = find_java_tool("javac")
    java = find_java_tool("java")
    with tempfile.TemporaryDirectory(prefix="dh_disc_") as td:
        work = Path(td)
        src = work / "PatchLog27DhDisconnect.java"
        src.write_text(JAVA_SOURCE, encoding="utf-8")
        r = subprocess.run([str(javac), "-cp", asm_cp, "-d", str(work), str(src)],
                           capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(f"javac failed:\n{r.stderr}\n{r.stdout}")
        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            missing = [t for t in TARGETS if t not in names]
            if missing:
                raise RuntimeError(f"PRECONDITION_MISMATCH: missing {missing} in {jar_path}")
            for i, target in enumerate(TARGETS):
                (work / f"in_{i}.class").write_bytes(zf.read(target))
        mode = "check" if check_only else "apply"
        r = subprocess.run(
            [str(java), "-cp", f"{work}{os.pathsep}{asm_cp}", "PatchLog27DhDisconnect", mode, str(work), str(len(TARGETS))],
            capture_output=True, text=True,
        )
        if r.returncode != 0:
            raise RuntimeError(f"PatchLog27DhDisconnect failed:\n{r.stderr}\n{r.stdout}")
        line = [ln for ln in r.stdout.splitlines() if ln.startswith("RESULT ")][-1]
        pending = int(dict(tok.split("=") for tok in line.split()[1:])["pending"])
        replacements: dict[str, bytes] = {}
        if not check_only:
            for i, target in enumerate(TARGETS):
                out_f = work / f"out_{i}.class"
                if out_f.exists():
                    replacements[target] = out_f.read_bytes()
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
    rewrite_jar_deterministic(jar_path, replacements)
    verify_zip_integrity(jar_path)
    print(f"APPLIED {jar_path.name} (patched={len(replacements)}, sha256={sha256_file(jar_path)})")
    return 0


def self_test(jar_path: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="dh_disc_st_") as td:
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
        with zipfile.ZipFile(c, "w") as zout:
            zout.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")
        try:
            check_jar(c)
        except RuntimeError as e:
            neg = "PRECONDITION_MISMATCH" in str(e)
        with zipfile.ZipFile(a, "r") as zf:
            tz = zf.testzip()
            bad_jij = [
                i.filename for i in zf.infolist()
                if i.filename.startswith("META-INF/jarjar/") and i.filename.endswith(".jar")
                and i.compress_type != zipfile.ZIP_STORED
            ]
        print(f"SELF_TEST IDEM={idem} DET={det} NEG={neg} testzip={tz} bad_jij={bad_jij} sha256={h1}")
        return 0 if (idem and det and neg and tz is None and not bad_jij) else 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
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
