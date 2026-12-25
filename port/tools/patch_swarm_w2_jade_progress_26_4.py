#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for Jade-mc26.4-NeoForge-26.4.1.jar.

Root cause (MC 26.4 live log):
- `FluidStorageProvider$Client.lambda$appendTooltip$0` passes raw `FluidView.ratio`
  directly to `ProgressView$Part.of(float, Element)` (unlike
  `EnergyStorageProvider$Client`, which clamps `EnergyView.ratio` to `[0, 1]`).
- When a tank reports `amount > capacity` (e.g. overfilled tank ratio `2.55`),
  negative amounts, or non-finite values (`capacity <= 0` -> `NaN` / `Infinity`),
  `ProgressView$Part.<init>` throws:
  `IllegalArgumentException: Progress must be between 0 and 1, got: 2.55`

Fix:
- Adds `private static synthetic float oalgo$clampProgress(float)` to
  `snownee/jade/api/view/ProgressView$Part`:
  - `NaN`, `+Infinity`, `-Infinity`, and `<= 0.0f` (incl. `-0.0f`) -> `+0.0f`
  - `> 1.0f` -> `1.0f`
  - finite `(0.0f, 1.0f]` -> unchanged
- Calls `oalgo$clampProgress(progress)` on parameter 2 inside the canonical
  `ProgressView$Part.<init>(IFFFLsnownee/jade/api/ui/Element;Lsnownee/jade/api/ui/MessageType;I)V`
  constructor right after `Record.<init>()`, before `this.progress = progress`
  and `Preconditions.checkArgument(...)`. No existing stack-map frames are altered.
- Covers `FluidStorageProvider$Client`, `EnergyStorageProvider$Client`,
  `ProgressView.read`, `ProgressView$PartBuilder.build`, and all `Part.of(...)`
  overloads without modifying `FluidView.current` / `FluidView.max` display text.
- Disjoint class footprint from `patch_swarm_p3r_jade_hide_mts_26_4.py`
  (`TargetOperationRepositoryImpl`) and `patch_libs_26_4.py` (`WailaCommonRegistration`).

Usage:
  python -B port/tools/patch_swarm_w2_jade_progress_26_4.py --check <jar_or_dir>
  python -B port/tools/patch_swarm_w2_jade_progress_26_4.py --apply <jar_or_dir>
  python -B port/tools/patch_swarm_w2_jade_progress_26_4.py --self-test <jar_or_dir>
  Optional: --asm-dir <dir>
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
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
)

JAR_NAME = "Jade-mc26.4-NeoForge-26.4.1.jar"
TARGET_CLASS = "snownee/jade/api/view/ProgressView$Part.class"

JAVA_PATCHER_SOURCE = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

import java.io.PrintWriter;
import java.io.StringWriter;
import java.nio.file.Files;
import java.nio.file.Path;

public final class PatchW2JadeProgress {
    static final String OWNER = "snownee/jade/api/view/ProgressView$Part";
    static final String INIT_DESC =
        "(IFFFLsnownee/jade/api/ui/Element;Lsnownee/jade/api/ui/MessageType;I)V";
    static final String HELPER_NAME = "oalgo$clampProgress";
    static final String HELPER_DESC = "(F)F";
    static final int HELPER_ACCESS =
        Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC;

    public static void main(String[] args) throws Exception {
        if (args.length != 2) {
            throw new IllegalArgumentException(
                "Usage: PatchW2JadeProgress <check|apply> <classFile>");
        }
        String mode = args[0];
        Path classPath = Path.of(args[1]);
        byte[] input = Files.readAllBytes(classPath);

        boolean patched = isPatched(input);
        if ("check".equals(mode)) {
            System.out.println("CHECK jade_progress_clamp=" + patched);
            System.exit(patched ? 0 : 1);
            return;
        }
        if (!"apply".equals(mode)) {
            throw new IllegalArgumentException("Unknown mode: " + mode);
        }

        byte[] output = patched ? input : patchClass(input);
        verifyClass(output);
        if (!isPatched(output)) {
            throw new IllegalStateException("Post-patch verification check returned false");
        }
        Files.write(classPath, output);
        System.out.println("APPLIED changed=" + (!patched) + " fail=0");
    }

    private static boolean hasHelper(ClassNode cn) {
        for (MethodNode mn : cn.methods) {
            if (HELPER_NAME.equals(mn.name) && HELPER_DESC.equals(mn.desc)) {
                return (mn.access & Opcodes.ACC_STATIC) != 0;
            }
        }
        return false;
    }

    private static MethodNode findCanonicalInit(ClassNode cn) {
        for (MethodNode mn : cn.methods) {
            if ("<init>".equals(mn.name) && INIT_DESC.equals(mn.desc)) {
                return mn;
            }
        }
        throw new IllegalStateException(OWNER + ".<init>" + INIT_DESC + " not found");
    }

    private static boolean isHelperCall(AbstractInsnNode insn) {
        return insn instanceof MethodInsnNode min
            && min.getOpcode() == Opcodes.INVOKESTATIC
            && OWNER.equals(min.owner)
            && HELPER_NAME.equals(min.name)
            && HELPER_DESC.equals(min.desc)
            && !min.itf;
    }

    private static boolean isPatched(byte[] bytecode) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytecode).accept(cn, 0);
        if (!hasHelper(cn)) {
            return false;
        }
        MethodNode init = findCanonicalInit(cn);
        for (AbstractInsnNode insn = init.instructions.getFirst();
             insn != null;
             insn = insn.getNext()) {
            if (isHelperCall(insn)) {
                return true;
            }
        }
        return false;
    }

    private static MethodNode buildHelper() {
        // private static synthetic float oalgo$clampProgress(float v) {
        //     if (!Float.isFinite(v) || v <= 0.0f) return 0.0f;
        //     return v > 1.0f ? 1.0f : v;
        // }
        MethodNode mn = new MethodNode(HELPER_ACCESS, HELPER_NAME, HELPER_DESC, null, null);
        InsnList il = mn.instructions;
        LabelNode lZero = new LabelNode();
        LabelNode lOne = new LabelNode();
        Object[] locals = new Object[] { Opcodes.FLOAT };
        Object[] empty = new Object[0];

        il.add(new VarInsnNode(Opcodes.FLOAD, 0));
        il.add(new MethodInsnNode(
            Opcodes.INVOKESTATIC, "java/lang/Float", "isFinite", "(F)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lZero));

        il.add(new VarInsnNode(Opcodes.FLOAD, 0));
        il.add(new InsnNode(Opcodes.FCONST_0));
        il.add(new InsnNode(Opcodes.FCMPG));
        il.add(new JumpInsnNode(Opcodes.IFLE, lZero));

        il.add(new VarInsnNode(Opcodes.FLOAD, 0));
        il.add(new InsnNode(Opcodes.FCONST_1));
        il.add(new InsnNode(Opcodes.FCMPL));
        il.add(new JumpInsnNode(Opcodes.IFGT, lOne));

        il.add(new VarInsnNode(Opcodes.FLOAD, 0));
        il.add(new InsnNode(Opcodes.FRETURN));

        il.add(lZero);
        il.add(new FrameNode(Opcodes.F_FULL, locals.length, locals, 0, empty));
        il.add(new InsnNode(Opcodes.FCONST_0));
        il.add(new InsnNode(Opcodes.FRETURN));

        il.add(lOne);
        il.add(new FrameNode(Opcodes.F_FULL, locals.length, locals, 0, empty));
        il.add(new InsnNode(Opcodes.FCONST_1));
        il.add(new InsnNode(Opcodes.FRETURN));

        mn.maxStack = 2;
        mn.maxLocals = 1;
        return mn;
    }

    private static byte[] patchClass(byte[] bytecode) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytecode).accept(cn, 0);

        if (!hasHelper(cn)) {
            cn.methods.add(buildHelper());
        }

        MethodNode init = findCanonicalInit(cn);
        AbstractInsnNode superCall = null;
        for (AbstractInsnNode insn = init.instructions.getFirst();
             insn != null;
             insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode min
                && min.getOpcode() == Opcodes.INVOKESPECIAL
                && "java/lang/Record".equals(min.owner)
                && "<init>".equals(min.name)
                && "()V".equals(min.desc)) {
                superCall = insn;
                break;
            }
        }
        if (superCall == null) {
            throw new IllegalStateException("Record.<init>()V call not found in " + OWNER + ".<init>");
        }

        // Insert branch-free clamp right after super() so existing frames stay untouched.
        InsnList clamp = new InsnList();
        clamp.add(new VarInsnNode(Opcodes.FLOAD, 2));
        clamp.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OWNER, HELPER_NAME, HELPER_DESC, false));
        clamp.add(new VarInsnNode(Opcodes.FSTORE, 2));
        init.instructions.insert(superCall, clamp);

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static void verifyClass(byte[] bytecode) {
        ClassReader cr = new ClassReader(bytecode);
        StringWriter sw = new StringWriter();
        CheckClassAdapter.verify(cr, false, new PrintWriter(sw));
        String report = sw.toString().trim();
        if (!report.isEmpty() && (report.contains("Error") || report.contains("Exception"))) {
            throw new IllegalStateException("CheckClassAdapter reported errors:\n" + report);
        }
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : cn.methods) {
            try {
                analyzer.analyze(cn.name, mn);
            } catch (Exception e) {
                throw new IllegalStateException(
                    "BasicVerifier failed for " + cn.name + "." + mn.name + mn.desc + ": " + e.getMessage(),
                    e);
            }
        }
    }
}
"""

JAVA_SELFTEST_SOURCE = r"""
import java.lang.reflect.Constructor;
import java.lang.reflect.Method;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Map;

public final class SelfTestJadeProgress {
    static final class ByteLoader extends ClassLoader {
        private final Map<String, byte[]> defs;

        ByteLoader(ClassLoader parent, Map<String, byte[]> defs) {
            super(parent);
            this.defs = defs;
        }

        @Override
        protected Class<?> findClass(String name) throws ClassNotFoundException {
            byte[] data = defs.get(name);
            if (data != null) {
                return defineClass(name, data, 0, data.length);
            }
            return super.findClass(name);
        }
    }

    private static void assertBits(String label, float got, float expected) {
        int gb = Float.floatToRawIntBits(got);
        int eb = Float.floatToRawIntBits(expected);
        if (gb != eb) {
            throw new AssertionError(
                label + ": expected=" + expected + " (0x" + Integer.toHexString(eb)
                + "), got=" + got + " (0x" + Integer.toHexString(gb) + ")");
        }
    }

    public static void main(String[] args) throws Exception {
        Path partClass = Path.of(args[0]);
        Path precondStub = Path.of(args[1]);
        Path elemStub = Path.of(args[2]);
        Path msgStub = Path.of(args[3]);

        ByteLoader cl = new ByteLoader(
            SelfTestJadeProgress.class.getClassLoader(),
            Map.of(
                "snownee.jade.api.view.ProgressView$Part", Files.readAllBytes(partClass),
                "com.google.common.base.Preconditions", Files.readAllBytes(precondStub),
                "snownee.jade.api.ui.Element", Files.readAllBytes(elemStub),
                "snownee.jade.api.ui.MessageType", Files.readAllBytes(msgStub)
            ));

        Class<?> partCls = cl.loadClass("snownee.jade.api.view.ProgressView$Part");
        Class<?> elemCls = cl.loadClass("snownee.jade.api.ui.Element");
        Class<?> msgCls = cl.loadClass("snownee.jade.api.ui.MessageType");

        Method helper = partCls.getDeclaredMethod("oalgo$clampProgress", float.class);
        helper.setAccessible(true);

        float[][] cases = new float[][] {
            { Float.NaN, 0.0f },
            { Float.POSITIVE_INFINITY, 0.0f },
            { Float.NEGATIVE_INFINITY, 0.0f },
            { -0.0f, 0.0f },
            { 0.0f, 0.0f },
            { -0.5f, 0.0f },
            { -Float.MAX_VALUE, 0.0f },
            { Float.MIN_VALUE, Float.MIN_VALUE },
            { 0.25f, 0.25f },
            { 0.9999f, 0.9999f },
            { 1.0f, 1.0f },
            { 1.0001f, 1.0f },
            { 2.55f, 1.0f },
            { Float.MAX_VALUE, 1.0f },
        };
        for (float[] c : cases) {
            float got = (Float) helper.invoke(null, c[0]);
            assertBits("helper(" + c[0] + ")", got, c[1]);
        }

        Constructor<?> ctor = partCls.getDeclaredConstructor(
            int.class, float.class, float.class, float.class, elemCls, msgCls, int.class);
        Method progressGetter = partCls.getDeclaredMethod("progress");
        Method ofElem = partCls.getDeclaredMethod("of", float.class, elemCls);
        for (float[] c : cases) {
            Object p1 = ctor.newInstance(0, c[0], Float.NaN, Float.NaN, null, null, -1);
            assertBits("ctor(" + c[0] + ")", (Float) progressGetter.invoke(p1), c[1]);
            Object p2 = ofElem.invoke(null, c[0], null);
            assertBits("Part.of(" + c[0] + ")", (Float) progressGetter.invoke(p2), c[1]);
        }
        System.out.println("SELFTEST_OK cases=" + cases.length + " checks=" + (cases.length * 3));
    }
}
"""

PRECONDITIONS_STUB = r"""
package com.google.common.base;
public final class Preconditions {
    public static void checkArgument(boolean expression, String template, Object arg) {
        if (!expression) {
            throw new IllegalArgumentException(String.format(template.replace("%s", "%s"), arg));
        }
    }
}
"""

ELEMENT_STUB = "package snownee.jade.api.ui;\npublic class Element {}\n"
MESSAGE_TYPE_STUB = "package snownee.jade.api.ui;\npublic class MessageType {}\n"


def strip_manifest_digests(raw: bytes) -> bytes:
    text = raw.decode("utf-8", errors="replace").replace("\r\n", "\n")
    kept: list[str] = []
    for idx, sec in enumerate(text.split("\n\n")):
        if not sec.strip():
            continue
        lines = [
            ln
            for ln in sec.split("\n")
            if not any(
                ln.upper().startswith(prefix)
                for prefix in (
                    "SHA-256-DIGEST",
                    "SHA256-DIGEST",
                    "SHA-1-DIGEST",
                    "SHA1-DIGEST",
                    "MD5-DIGEST",
                )
            )
        ]
        if idx == 0:
            kept.append("\n".join(lines))
        elif any(ln.strip() and not ln.startswith("Name:") for ln in lines):
            kept.append("\n".join(lines))
    return ("\r\n\r\n".join(kept) + "\r\n\r\n").encode("utf-8")


def rewrite_jar(jar_path: Path, updates: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            has_sigs = any(is_signature_entry(info.filename) for info in zin.infolist())
            seen: set[str] = set()
            with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                for info in zin.infolist():
                    name = info.filename
                    if is_signature_entry(name):
                        continue
                    if name in seen:
                        raise ValueError(f"Duplicate entry in {jar_path.name}: {name}")
                    seen.add(name)
                    if name in updates:
                        data = updates[name]
                    else:
                        data = zin.read(name)
                        if has_sigs and name == "META-INF/MANIFEST.MF":
                            data = strip_manifest_digests(data)
                    out_zi = zipfile.ZipInfo(name, date_time=info.date_time)
                    out_zi.external_attr = info.external_attr
                    out_zi.internal_attr = info.internal_attr
                    out_zi.create_system = info.create_system
                    out_zi.comment = info.comment
                    out_zi.extra = info.extra
                    if info.is_dir() or name.endswith(".jar") or info.compress_type == zipfile.ZIP_STORED:
                        out_zi.compress_type = zipfile.ZIP_STORED
                    else:
                        out_zi.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(out_zi, data)
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    except BaseException:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def _run_checked(cmd: list[str], label: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")


def _write_cp_argfile(path: Path, cp: str) -> Path:
    escaped = cp.replace("\\", "\\\\")
    path.write_text(f'-cp "{escaped}"\n', encoding="utf-8", newline="\n")
    return path


def run_asm_tool(
    jar_path: Path, mode: str, asm_dir: str | None = None
) -> tuple[int, dict[str, bytes], str]:
    javac, java = find_java_tools()
    asm_cp = find_asm_classpath(asm_dir)

    with tempfile.TemporaryDirectory(prefix="oalgo_w2_jade_progress_") as td:
        tdir = Path(td)
        src_dir = tdir / "src"
        tool_dir = tdir / "tool"
        src_dir.mkdir()
        tool_dir.mkdir()

        java_src = src_dir / "PatchW2JadeProgress.java"
        java_src.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8", newline="\n")
        compile_af = _write_cp_argfile(tdir / "compile_cp.txt", asm_cp)
        rc_c = _run_checked([javac, f"@{compile_af}", "-d", str(tool_dir), str(java_src)], "javac")
        if rc_c.returncode != 0:
            raise RuntimeError(f"javac failed:\n{rc_c.stdout}\n{rc_c.stderr}")

        with zipfile.ZipFile(jar_path, "r") as zf:
            if TARGET_CLASS not in zf.namelist():
                raise RuntimeError(f"Missing {TARGET_CLASS} in {jar_path.name}")
            class_file = tdir / "ProgressView$Part.class"
            class_file.write_bytes(zf.read(TARGET_CLASS))

        run_af = _write_cp_argfile(tdir / "run_cp.txt", str(tool_dir) + os.pathsep + asm_cp)
        rc_r = _run_checked([java, f"@{run_af}", "PatchW2JadeProgress", mode, str(class_file)], "java")
        out = (rc_r.stdout + rc_r.stderr).strip()
        if mode == "check":
            return rc_r.returncode, {}, out
        if rc_r.returncode != 0:
            raise RuntimeError(f"ASM patcher failed:\n{out}")
        return 0, {TARGET_CLASS: class_file.read_bytes()}, out


def run_runtime_selftest(class_bytes: bytes) -> str:
    javac, java = find_java_tools()
    with tempfile.TemporaryDirectory(prefix="oalgo_w2_jade_selftest_") as td:
        tdir = Path(td)
        src = tdir / "src"
        out = tdir / "out"
        src.mkdir()
        out.mkdir()

        p_pre = src / "com" / "google" / "common" / "base"
        p_ui = src / "snownee" / "jade" / "api" / "ui"
        p_pre.mkdir(parents=True)
        p_ui.mkdir(parents=True)

        f_test = src / "SelfTestJadeProgress.java"
        f_pre = p_pre / "Preconditions.java"
        f_elem = p_ui / "Element.java"
        f_msg = p_ui / "MessageType.java"
        f_test.write_text(JAVA_SELFTEST_SOURCE, encoding="utf-8", newline="\n")
        f_pre.write_text(PRECONDITIONS_STUB, encoding="utf-8", newline="\n")
        f_elem.write_text(ELEMENT_STUB, encoding="utf-8", newline="\n")
        f_msg.write_text(MESSAGE_TYPE_STUB, encoding="utf-8", newline="\n")

        rc_c = _run_checked(
            [javac, "-d", str(out), str(f_test), str(f_pre), str(f_elem), str(f_msg)],
            "javac-selftest",
        )
        if rc_c.returncode != 0:
            raise RuntimeError(f"selftest javac failed:\n{rc_c.stdout}\n{rc_c.stderr}")

        part_file = tdir / "ProgressView$Part.class"
        part_file.write_bytes(class_bytes)
        rc_r = _run_checked(
            [
                java,
                "-cp",
                str(out),
                "SelfTestJadeProgress",
                str(part_file),
                str(out / "com" / "google" / "common" / "base" / "Preconditions.class"),
                str(out / "snownee" / "jade" / "api" / "ui" / "Element.class"),
                str(out / "snownee" / "jade" / "api" / "ui" / "MessageType.class"),
            ],
            "java-selftest",
        )
        msg = (rc_r.stdout + rc_r.stderr).strip()
        if rc_r.returncode != 0:
            raise RuntimeError(f"selftest failed:\n{msg}")
        return msg


def collect_target_jars(paths: list[str]) -> list[Path]:
    found: list[Path] = []
    seen: set[Path] = set()
    for raw in paths:
        p = Path(raw)
        if p.is_dir():
            cand = p / JAR_NAME
            if cand.is_file():
                r = cand.resolve()
                if r not in seen:
                    seen.add(r)
                    found.append(cand)
        elif p.is_file() and p.name == JAR_NAME:
            r = p.resolve()
            if r not in seen:
                seen.add(r)
                found.append(p)
    return found


def do_self_test(jar: Path, asm_dir: str | None) -> int:
    with tempfile.TemporaryDirectory(prefix="oalgo_w2_jade_copy_") as td:
        work = Path(td) / JAR_NAME
        shutil.copy2(jar, work)

        rc0, _, msg0 = run_asm_tool(work, "check", asm_dir)
        print(f"[w2-jade-progress] SELF-TEST initial check rc={rc0} ({msg0})")

        _, updates1, msg1 = run_asm_tool(work, "apply", asm_dir)
        rewrite_jar(work, updates1)
        sha1 = sha256_file(work)

        rc1, _, msg_post = run_asm_tool(work, "check", asm_dir)
        if rc1 != 0:
            raise RuntimeError(f"post-apply check failed rc={rc1}: {msg_post}")

        # Idempotency: second apply must report changed=false and preserve archive bytes.
        _, updates2, msg2 = run_asm_tool(work, "apply", asm_dir)
        if "changed=false" not in msg2:
            raise RuntimeError(f"second apply was not a no-op: {msg2}")
        rewrite_jar(work, updates2)
        sha2 = sha256_file(work)
        if sha1 != sha2:
            raise RuntimeError(f"idempotency SHA mismatch: {sha1} != {sha2}")

        verify_zip_integrity(work)
        with zipfile.ZipFile(work, "r") as zf:
            rt_msg = run_runtime_selftest(zf.read(TARGET_CLASS))
        print(
            f"[w2-jade-progress] SELF-TEST PASS: apply1=({msg1}) apply2=({msg2}) "
            f"post_check=({msg_post}) {rt_msg} sha256={sha2}"
        )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Clamp Jade ProgressView$Part progress to [0.0f, 1.0f] (NaN/Inf -> 0.0f)."
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Exit 0 if patched, 1 if unpatched")
    mode.add_argument("--apply", action="store_true", help="Apply patch idempotently in place")
    mode.add_argument("--self-test", action="store_true", help="Run copy-only apply/idempotency/runtime tests")
    parser.add_argument("--asm-dir", default=None, help="Directory containing OW2 ASM 9.x jars")
    parser.add_argument("paths", nargs="+", help=f"Mods directory or {JAR_NAME} path(s)")
    args = parser.parse_args(argv)

    jars = collect_target_jars(args.paths)
    if not jars:
        print(f"[w2-jade-progress] ERROR: no {JAR_NAME} found in {args.paths}", file=sys.stderr)
        return 2

    pending = 0
    try:
        for jar in jars:
            if args.self_test:
                do_self_test(jar, args.asm_dir)
                continue
            rc, _, detail = run_asm_tool(jar, "check", args.asm_dir)
            if args.check:
                status = "OK" if rc == 0 else "PENDING"
                print(f"[w2-jade-progress] CHECK {status}: {jar.name} ({detail})")
                if rc != 0:
                    pending += 1
                continue
            if rc == 0:
                print(f"[w2-jade-progress] UP-TO-DATE: {jar.name} ({detail})")
                continue
            _, updates, msg = run_asm_tool(jar, "apply", args.asm_dir)
            rewrite_jar(jar, updates)
            rc_after, _, detail_after = run_asm_tool(jar, "check", args.asm_dir)
            if rc_after != 0:
                print(
                    f"[w2-jade-progress] ERROR: post-apply check failed for {jar.name}: {detail_after}",
                    file=sys.stderr,
                )
                return 2
            print(f"[w2-jade-progress] APPLIED: {jar.name} ({msg}; {detail_after})")
    except Exception as exc:
        print(f"[w2-jade-progress] ERROR: {exc}", file=sys.stderr)
        return 2

    return 1 if (args.check and pending > 0) else 0


if __name__ == "__main__":
    raise SystemExit(main())
