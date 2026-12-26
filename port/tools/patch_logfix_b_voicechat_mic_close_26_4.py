#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for VoiceChat-Suite-26.4.jar.

Fixes NERV-01 (P0): `ClientVoicechat.closeMicThread()` TOCTOU NullPointerException
(crash-2026-12-26_11.42.41-client.txt):
  - `this.micThread` was non-volatile and read twice without synchronization or
    local snapshot in `closeMicThread()` and `startMicThread()`.
  - If another thread nulled `this.micThread` between the null check and
    `this.micThread.close()`, disconnect/shutdown crashed with NPE.
  - Marks `micThread` as `ACC_VOLATILE`, atomically snapshots and clears
    `this.micThread` under `synchronized (this)` before invoking `mt.close()`
    outside the lock (zero deadlock risk), and captures newly constructed
    `MicThread` instances in a local before calling `start()`.

Uses OW2 ASM 9.x `ClassReader.EXPAND_FRAMES` + `ClassWriter(0)` (no COMPUTE_FRAMES,
no COMPUTE_MAXS), `CheckClassAdapter`, `BasicVerifier`, deterministic ZIP entries,
and atomic JAR replacement.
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
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
)

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v5\VoiceChat-Suite-26.4.jar")
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

TARGET_CLASSES = (
    "de/maxhenkel/voicechat/voice/client/ClientVoicechat.class",
)

JAVA_PATCHER = r"""
import java.io.*;
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchVoicechatMicClose {
    static final String MARKER = "oalgo$VoicechatMicCloseGuard";
    static final String CLS = "de/maxhenkel/voicechat/voice/client/ClientVoicechat";
    static final String MIC_THREAD = "de/maxhenkel/voicechat/voice/client/MicThread";
    static final String MIC_DESC = "L" + MIC_THREAD + ";";
    static final String CONN = "de/maxhenkel/voicechat/voice/client/ClientVoicechatConnection";
    static final String LOGGER_OWNER = "de/maxhenkel/voicechat/Voicechat";
    static final String LOGGER_DESC = "Lde/maxhenkel/voicechat/logging/VoicechatLogger;";
    static final String LOGGER_IFACE = "de/maxhenkel/voicechat/logging/VoicechatLogger";
    static final String PLUGIN_MGR = "de/maxhenkel/voicechat/plugins/ClientPluginManager";
    static final String[] TARGETS = { CLS + ".class" };

    static boolean hasMarker(ClassNode cn) {
        for (FieldNode f : cn.fields) {
            if (MARKER.equals(f.name) && "Z".equals(f.desc)) return true;
        }
        return false;
    }

    static void addMarker(ClassNode cn) {
        cn.fields.add(new FieldNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
            MARKER, "Z", null, Boolean.TRUE));
    }

    static FieldNode reqField(ClassNode cn, String name, String desc) {
        for (FieldNode f : cn.fields) {
            if (name.equals(f.name) && desc.equals(f.desc)) return f;
        }
        throw new IllegalStateException("Missing field " + cn.name + "." + name + ":" + desc);
    }

    static MethodNode reqMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && desc.equals(m.desc)) return m;
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    static void verifyClass(byte[] bytes, String name) throws Exception {
        ClassReader cr = new ClassReader(bytes);
        CheckClassAdapter cca = new CheckClassAdapter(new ClassWriter(0), true);
        cr.accept(cca, 0);

        ClassNode check = new ClassNode();
        new ClassReader(bytes).accept(check, 0);
        for (MethodNode mn : check.methods) {
            if (mn.instructions == null || mn.instructions.size() == 0) continue;
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            try {
                analyzer.analyze(check.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException(
                    "BasicVerifier failed in " + name + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
    }

    static boolean isMethodPatched(ClassNode cn) {
        FieldNode f = reqField(cn, "micThread", MIC_DESC);
        if ((f.access & Opcodes.ACC_VOLATILE) == 0) return false;
        return hasMarker(cn);
    }

    static void rewriteCloseMicThread(MethodNode mn) {
        // Verify original still has expected double getfield micThread pattern
        int getCount = 0;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD
                    && CLS.equals(fi.owner) && "micThread".equals(fi.name)) {
                getCount++;
            }
        }
        if (getCount != 2) {
            throw new IllegalStateException("Unexpected micThread getfield count in closeMicThread: " + getCount);
        }

        InsnList il = new InsnList();
        LabelNode lTryStart = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        LabelNode lRethrowEnd = new LabelNode();
        LabelNode lAfterSync = new LabelNode();
        LabelNode lRet = new LabelNode();

        // synchronized (this) { mt = this.micThread; this.micThread = null; }
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new InsnNode(Opcodes.MONITORENTER));
        il.add(lTryStart);
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, CLS, "micThread", MIC_DESC));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, CLS, "micThread", MIC_DESC));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.MONITOREXIT));
        il.add(lTryEnd);
        il.add(new JumpInsnNode(Opcodes.GOTO, lAfterSync));

        il.add(lCatch);
        il.add(new FrameNode(Opcodes.F_NEW, 3,
            new Object[] { CLS, Opcodes.TOP, "java/lang/Object" },
            1, new Object[] { "java/lang/Throwable" }));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.MONITOREXIT));
        il.add(lRethrowEnd);
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new InsnNode(Opcodes.ATHROW));

        il.add(lAfterSync);
        il.add(new FrameNode(Opcodes.F_NEW, 3,
            new Object[] { CLS, MIC_THREAD, "java/lang/Object" },
            0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, LOGGER_OWNER, "LOGGER", LOGGER_DESC));
        il.add(new LdcInsnNode("Stopping microphone thread"));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LOGGER_IFACE, "info",
            "(Ljava/lang/String;[Ljava/lang/Object;)V", true));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MIC_THREAD, "close", "()V", false));

        il.add(lRet);
        il.add(new FrameNode(Opcodes.F_NEW, 3,
            new Object[] { CLS, MIC_THREAD, "java/lang/Object" },
            0, new Object[0]));
        il.add(new InsnNode(Opcodes.RETURN));

        mn.instructions = il;
        mn.tryCatchBlocks.clear();
        mn.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, null));
        mn.tryCatchBlocks.add(new TryCatchBlockNode(lCatch, lRethrowEnd, lCatch, null));
        if (mn.localVariables != null) mn.localVariables.clear();
        mn.maxStack = 3;
        mn.maxLocals = 4;
    }

    static void rewriteStartMicThread(MethodNode mn) {
        InvokeDynamicInsnNode errorLambda = null;
        int getCount = 0;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof InvokeDynamicInsnNode indy && "accept".equals(indy.name)) {
                errorLambda = indy;
            }
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD
                    && CLS.equals(fi.owner) && "micThread".equals(fi.name)) {
                getCount++;
            }
        }
        if (errorLambda == null) {
            throw new IllegalStateException("Missing error lambda invokedynamic in startMicThread");
        }
        if (getCount != 3) {
            throw new IllegalStateException("Unexpected micThread getfield count in startMicThread: " + getCount);
        }

        InsnList il = new InsnList();
        LabelNode lTryStart = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        LabelNode lRethrowEnd = new LabelNode();
        LabelNode lAfterSync = new LabelNode();
        LabelNode lCheckPlugin = new LabelNode();
        LabelNode lCreate = new LabelNode();

        // synchronized (this) { prev = this.micThread; this.micThread = null; }
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new InsnNode(Opcodes.MONITORENTER));
        il.add(lTryStart);
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, CLS, "micThread", MIC_DESC));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, CLS, "micThread", MIC_DESC));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new InsnNode(Opcodes.MONITOREXIT));
        il.add(lTryEnd);
        il.add(new JumpInsnNode(Opcodes.GOTO, lAfterSync));

        il.add(lCatch);
        il.add(new FrameNode(Opcodes.F_NEW, 4,
            new Object[] { CLS, CONN, Opcodes.TOP, "java/lang/Object" },
            1, new Object[] { "java/lang/Throwable" }));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new InsnNode(Opcodes.MONITOREXIT));
        il.add(lRethrowEnd);
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new InsnNode(Opcodes.ATHROW));

        il.add(lAfterSync);
        il.add(new FrameNode(Opcodes.F_NEW, 4,
            new Object[] { CLS, CONN, MIC_THREAD, "java/lang/Object" },
            0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lCheckPlugin));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MIC_THREAD, "close", "()V", false));

        il.add(lCheckPlugin);
        il.add(new FrameNode(Opcodes.F_NEW, 4,
            new Object[] { CLS, CONN, MIC_THREAD, "java/lang/Object" },
            0, new Object[0]));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, PLUGIN_MGR, "instance",
            "()L" + PLUGIN_MGR + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLUGIN_MGR, "onStartMic", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lCreate));
        il.add(new InsnNode(Opcodes.RETURN));

        il.add(lCreate);
        il.add(new FrameNode(Opcodes.F_NEW, 4,
            new Object[] { CLS, CONN, MIC_THREAD, "java/lang/Object" },
            0, new Object[0]));
        il.add(new TypeInsnNode(Opcodes.NEW, MIC_THREAD));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new InvokeDynamicInsnNode(
            errorLambda.name, errorLambda.desc, errorLambda.bsm, errorLambda.bsmArgs));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, MIC_THREAD, "<init>",
            "(L" + CLS + ";L" + CONN + ";Ljava/util/function/Consumer;)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, CLS, "micThread", MIC_DESC));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MIC_THREAD, "start", "()V", false));
        il.add(new InsnNode(Opcodes.RETURN));

        mn.instructions = il;
        mn.tryCatchBlocks.clear();
        mn.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, null));
        mn.tryCatchBlocks.add(new TryCatchBlockNode(lCatch, lRethrowEnd, lCatch, null));
        if (mn.localVariables != null) mn.localVariables.clear();
        mn.maxStack = 5;
        mn.maxLocals = 6;
    }

    static byte[] patchClass(String rel, byte[] raw) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasMarker(cn)) {
            if (!isMethodPatched(cn)) {
                throw new IllegalStateException("Marker present but micThread not volatile in " + rel);
            }
            return null;
        }
        FieldNode f = reqField(cn, "micThread", MIC_DESC);
        f.access |= Opcodes.ACC_VOLATILE;
        rewriteCloseMicThread(reqMethod(cn, "closeMicThread", "()V"));
        rewriteStartMicThread(reqMethod(cn, "startMicThread", "(L" + CONN + ";)V"));
        addMarker(cn);

        ClassWriter cw = new ClassWriter(0);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyClass(out, rel);
        return out;
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inDir = Path.of(args[1]);
        Path outDir = Path.of(args[2]);
        if ("check".equals(mode)) {
            int ok = 0;
            for (String rel : TARGETS) {
                Path p = inDir.resolve(rel);
                if (!Files.exists(p)) throw new IllegalStateException("Missing class entry: " + rel);
                ClassNode cn = new ClassNode();
                new ClassReader(Files.readAllBytes(p)).accept(cn, ClassReader.EXPAND_FRAMES);
                if (isMethodPatched(cn)) ok++;
            }
            if (ok == TARGETS.length) {
                System.out.println("CHECK_OK " + ok + "/" + TARGETS.length);
            } else {
                System.out.println("CHECK_PENDING " + ok + "/" + TARGETS.length);
                System.exit(1);
            }
            return;
        }
        int modified = 0;
        for (String rel : TARGETS) {
            Path p = inDir.resolve(rel);
            if (!Files.exists(p)) throw new IllegalStateException("Missing class entry: " + rel);
            byte[] out = patchClass(rel, Files.readAllBytes(p));
            if (out != null) {
                Path dest = outDir.resolve(rel);
                Files.createDirectories(dest.getParent());
                Files.write(dest, out);
                modified++;
            }
        }
        System.out.println("PATCHED=" + modified);
    }
}
"""


def _run_java_helper(
    mode: str, in_dir: Path, out_dir: Path, wd: Path, asm_dir: str | None = None
) -> subprocess.CompletedProcess[str]:
    javac, java = find_java_tools()
    asm_cp = find_asm_classpath(asm_dir)
    src = wd / "PatchVoicechatMicClose.java"
    src.write_text(JAVA_PATCHER, encoding="utf-8")
    cp = f"{wd};{asm_cp}" if sys.platform == "win32" else f"{wd}:{asm_cp}"
    subprocess.run([javac, "-cp", asm_cp, "-d", str(wd), str(src)], check=True)
    return subprocess.run(
        [java, "-cp", cp, "PatchVoicechatMicClose", mode, str(in_dir), str(out_dir)],
        capture_output=True,
        text=True,
    )


def _extract_targets(jar_path: Path, in_dir: Path) -> None:
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for rel in TARGET_CLASSES:
            if rel not in names:
                raise RuntimeError(f"Missing target class {rel} in {jar_path}")
            dest = in_dir / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(zf.read(rel))


def _rewrite_jar(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_suffix(jar_path.suffix + ".tmp")
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(
            tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
        ) as zout:
            seen: set[str] = set()
            for zi in zin.infolist():
                if zi.filename in seen or is_signature_entry(zi.filename):
                    continue
                seen.add(zi.filename)
                if zi.filename in replacements:
                    data = replacements[zi.filename]
                    dt = FIXED_ZIP_TIME
                    ctype = zipfile.ZIP_DEFLATED
                else:
                    data = zin.read(zi.filename)
                    dt = zi.date_time
                    ctype = zi.compress_type
                out_zi = zipfile.ZipInfo(zi.filename, date_time=dt)
                out_zi.compress_type = zipfile.ZIP_STORED if zi.is_dir() else ctype
                out_zi.external_attr = zi.external_attr
                out_zi.create_system = zi.create_system
                out_zi.comment = zi.comment
                out_zi.extra = b""
                zout.writestr(out_zi, data, compress_type=out_zi.compress_type)
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    finally:
        tmp_path.unlink(missing_ok=True)


def check_jar(jar_path: Path, asm_dir: str | None = None) -> tuple[bool, str]:
    with tempfile.TemporaryDirectory(prefix="vc_mic_close_chk_") as td:
        wd = Path(td)
        in_dir = wd / "in"
        out_dir = wd / "out"
        in_dir.mkdir()
        out_dir.mkdir()
        _extract_targets(jar_path, in_dir)
        res = _run_java_helper("check", in_dir, out_dir, wd, asm_dir)
        msg = (res.stdout + res.stderr).strip()
        return res.returncode == 0, msg


def apply_jar(jar_path: Path, asm_dir: str | None = None) -> tuple[str, str]:
    with tempfile.TemporaryDirectory(prefix="vc_mic_close_app_") as td:
        wd = Path(td)
        in_dir = wd / "in"
        out_dir = wd / "out"
        in_dir.mkdir()
        out_dir.mkdir()
        _extract_targets(jar_path, in_dir)
        res = _run_java_helper("apply", in_dir, out_dir, wd, asm_dir)
        msg = (res.stdout + res.stderr).strip()
        if res.returncode != 0:
            raise RuntimeError(f"ASM patch failed (rc={res.returncode}): {msg}")
        replacements: dict[str, bytes] = {}
        for rel in TARGET_CLASSES:
            p = out_dir / rel
            if p.exists():
                replacements[rel] = p.read_bytes()
        if not replacements:
            return "ALREADY_PATCHED", msg
        _rewrite_jar(jar_path, replacements)
        return "PATCHED", f"classes={len(replacements)} {msg}"


def self_test(jar_path: Path, asm_dir: str | None = None) -> None:
    with tempfile.TemporaryDirectory(prefix="vc_mic_close_st_") as td:
        wd = Path(td)
        a = wd / "a.jar"
        b = wd / "b.jar"
        shutil.copy2(jar_path, a)
        shutil.copy2(jar_path, b)
        r1, m1 = apply_jar(a, asm_dir)
        h1 = sha256_file(a)
        r1_idem, _ = apply_jar(a, asm_dir)
        h1_idem = sha256_file(a)
        idem = (r1_idem == "ALREADY_PATCHED") and (h1 == h1_idem)
        apply_jar(b, asm_dir)
        h2 = sha256_file(b)
        det = h1 == h2
        ok, cm = check_jar(a, asm_dir)
        verify_zip_integrity(a)
        with zipfile.ZipFile(a, "r") as zf:
            dups = len(zf.namelist()) - len(set(zf.namelist()))
            bad_jij = [
                zi.filename for zi in zf.infolist()
                if zi.filename.endswith(".jar") and zi.compress_type != zipfile.ZIP_STORED
            ]
        neg = wd / "neg.jar"
        with zipfile.ZipFile(neg, "w") as zf:
            zf.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")
        neg_ok = False
        try:
            check_jar(neg, asm_dir)
        except RuntimeError:
            neg_ok = True
        print(
            f"SELF_TEST r1={r1} ({m1}) check={ok} ({cm}) "
            f"IDEM={idem} DET={det} NEG={neg_ok} testzip=None dups={dups} bad_jij={bad_jij} sha256={h1[:12]}"
        )
        if not (idem and det and neg_ok and ok and dups == 0 and not bad_jij):
            sys.exit(1)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--jar", type=Path, default=DEFAULT_JAR)
    ap.add_argument("--asm-dir", default=None, help="Optional directory containing OW2 ASM jars")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if not args.jar.exists():
        print(f"ERROR: JAR not found: {args.jar}", file=sys.stderr)
        return 2
    if args.self_test:
        self_test(args.jar, args.asm_dir)
        return 0
    if args.check:
        ok, msg = check_jar(args.jar, args.asm_dir)
        print(f"CHECK {msg}")
        return 0 if ok else 1
    st, msg = apply_jar(args.jar, args.asm_dir)
    print(f"APPLY {args.jar.name}: {st} ({msg}) sha256={sha256_file(args.jar)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
