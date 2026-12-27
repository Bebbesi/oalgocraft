#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for ClientQoL-Suite-26.4.jar (KAY-5).

Fixes `ClassCastException: SynchronizedConfig cannot be cast to CommentedFileConfig` in
`betteradvancements.neoforge.config.Config.onFileChange(ModConfigEvent$Reloading)`:
  - Upstream calls `((CommentedFileConfig) event.getConfig().getLoadedConfig().config()).load()`
    unconditionally on `ModConfigEvent$Reloading`, which throws when NeoForge supplies a
    `SynchronizedConfig` (not a `CommentedFileConfig`).
  - Guards the cast with `instanceof CommentedFileConfig`, skipping `CommentedFileConfig.load()`
    when the config data is not a `CommentedFileConfig` while still invoking
    `ConfigValues.pushChanges()`.

Uses OW2 ASM 9.x `ClassReader.EXPAND_FRAMES` + `ClassWriter(0)` (no COMPUTE_FRAMES,
no COMPUTE_MAXS), explicit `F_FULL` frames, `CheckClassAdapter`, `BasicVerifier`,
fixed ZIP timestamps `(2025, 1, 1, 0, 0, 0)`, `ZIP_STORED` preserved for `META-INF/jarjar/*.jar`,
and atomic JAR replacement.
"""
from __future__ import annotations

import argparse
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

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\log27-staged\ClientQoL-Suite-26.4.jar")
FIXED_ZIP_TIME = (2025, 1, 1, 0, 0, 0)
TARGET_CLASS = "betteradvancements/neoforge/config/Config.class"

JAVA_PATCHER = r"""
import java.nio.file.Files;
import java.nio.file.Path;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TypeInsnNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchBetterAdvConfig {
    private static final String OWNER = "betteradvancements/neoforge/config/Config";
    private static final String TARGET_METHOD = "onFileChange";
    private static final String RELOADING_EVENT = "net/neoforged/fml/event/config/ModConfigEvent$Reloading";
    private static final String TARGET_DESC = "(L" + RELOADING_EVENT + ";)V";
    private static final String COMMENTED_CONFIG = "com/electronwill/nightconfig/core/CommentedConfig";
    private static final String COMMENTED_FILE_CONFIG = "com/electronwill/nightconfig/core/file/CommentedFileConfig";

    public static void main(String[] args) throws Exception {
        if (args.length != 3) {
            System.err.println("Usage: PatchBetterAdvConfig <check|apply> <in.class> <out.class>");
            System.exit(2);
        }
        String mode = args[0];
        Path inPath = Path.of(args[1]);
        Path outPath = Path.of(args[2]);
        byte[] raw = Files.readAllBytes(inPath);

        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);

        MethodNode target = findTargetMethod(cn);
        if (target == null) {
            System.err.println("ERROR: method not found: " + TARGET_METHOD + TARGET_DESC);
            System.exit(2);
        }

        boolean alreadyPatched = isPatched(target);
        if ("check".equals(mode)) {
            System.out.println(alreadyPatched ? "PATCHED" : "UNPATCHED");
            System.exit(alreadyPatched ? 0 : 1);
        }
        if (!"apply".equals(mode)) {
            System.err.println("Unknown mode: " + mode);
            System.exit(2);
        }

        byte[] outBytes;
        if (alreadyPatched) {
            outBytes = raw;
            System.out.println("ALREADY_PATCHED");
        } else {
            outBytes = patchClass(cn, target);
            verifyBytecode(outBytes);
            System.out.println("PATCHED_OK");
        }
        Files.write(outPath, outBytes);
    }

    private static MethodNode findTargetMethod(ClassNode cn) {
        for (MethodNode mn : cn.methods) {
            if (TARGET_METHOD.equals(mn.name) && TARGET_DESC.equals(mn.desc)) {
                return mn;
            }
        }
        return null;
    }

    private static boolean isPatched(MethodNode mn) {
        boolean sawInstanceof = false;
        boolean sawCheckcast = false;
        boolean sawLoad = false;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof TypeInsnNode tin && COMMENTED_FILE_CONFIG.equals(tin.desc)) {
                if (tin.getOpcode() == Opcodes.INSTANCEOF) {
                    sawInstanceof = true;
                } else if (tin.getOpcode() == Opcodes.CHECKCAST && sawInstanceof) {
                    sawCheckcast = true;
                }
            } else if (sawCheckcast && insn instanceof MethodInsnNode min
                    && min.getOpcode() == Opcodes.INVOKEINTERFACE
                    && COMMENTED_FILE_CONFIG.equals(min.owner)
                    && "load".equals(min.name)
                    && "()V".equals(min.desc)) {
                sawLoad = true;
            }
        }
        return sawInstanceof && sawCheckcast && sawLoad;
    }

    private static byte[] patchClass(ClassNode cn, MethodNode target) {
        TypeInsnNode checkcastInsn = null;
        MethodInsnNode loadInsn = null;
        for (AbstractInsnNode insn = target.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof TypeInsnNode tin
                    && tin.getOpcode() == Opcodes.CHECKCAST
                    && COMMENTED_FILE_CONFIG.equals(tin.desc)) {
                AbstractInsnNode next = tin.getNext();
                while (next != null && next.getOpcode() == -1) {
                    next = next.getNext();
                }
                if (next instanceof MethodInsnNode min
                        && min.getOpcode() == Opcodes.INVOKEINTERFACE
                        && COMMENTED_FILE_CONFIG.equals(min.owner)
                        && "load".equals(min.name)
                        && "()V".equals(min.desc)) {
                    checkcastInsn = tin;
                    loadInsn = min;
                    break;
                }
            }
        }
        if (checkcastInsn == null || loadInsn == null) {
            throw new IllegalStateException("Expected CHECKCAST CommentedFileConfig + load()V in onFileChange");
        }

        LabelNode lSkipLoad = new LabelNode();
        LabelNode lAfterLoad = new LabelNode();

        // Guard before CHECKCAST: DUP; INSTANCEOF CommentedFileConfig; IFEQ lSkipLoad
        InsnList pre = new InsnList();
        pre.add(new InsnNode(Opcodes.DUP));
        pre.add(new TypeInsnNode(Opcodes.INSTANCEOF, COMMENTED_FILE_CONFIG));
        pre.add(new JumpInsnNode(Opcodes.IFEQ, lSkipLoad));
        target.instructions.insertBefore(checkcastInsn, pre);

        // After load()V: GOTO lAfterLoad; lSkipLoad: [F_FULL] POP; lAfterLoad: [F_FULL]
        InsnList post = new InsnList();
        post.add(new JumpInsnNode(Opcodes.GOTO, lAfterLoad));
        post.add(lSkipLoad);
        post.add(new FrameNode(
                Opcodes.F_FULL,
                2,
                new Object[] { OWNER, RELOADING_EVENT },
                1,
                new Object[] { COMMENTED_CONFIG }));
        post.add(new InsnNode(Opcodes.POP));
        post.add(lAfterLoad);
        post.add(new FrameNode(
                Opcodes.F_FULL,
                2,
                new Object[] { OWNER, RELOADING_EVENT },
                0,
                new Object[0]));
        target.instructions.insert(loadInsn, post);

        if (target.maxStack < 2) {
            target.maxStack = 2;
        }

        ClassWriter cw = new ClassWriter(0);
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static void verifyBytecode(byte[] bytecode) throws Exception {
        ClassReader cr = new ClassReader(bytecode);
        cr.accept(new CheckClassAdapter(new ClassWriter(0), true), 0);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : cn.methods) {
            analyzer.analyze(cn.name, mn);
            if (TARGET_METHOD.equals(mn.name) && TARGET_DESC.equals(mn.desc) && !isPatched(mn)) {
                throw new IllegalStateException("Post-patch check returned false");
            }
        }
    }
}
"""


def compile_patcher(tmp: Path, javac: Path, asm_cp: str) -> Path:
    src = tmp / "PatchBetterAdvConfig.java"
    src.write_text(JAVA_PATCHER, encoding="utf-8")
    res = subprocess.run(
        [str(javac), "-cp", asm_cp, "-d", str(tmp), str(src)],
        capture_output=True,
        text=True,
        check=False,
    )
    if res.returncode != 0:
        raise RuntimeError(f"javac failed:\n{res.stdout}\n{res.stderr}")
    return tmp


def run_class_op(
    mode: str,
    class_bytes: bytes,
    tmp: Path,
    java: Path,
    asm_cp: str,
) -> tuple[int, bytes, str]:
    in_file = tmp / "in.class"
    out_file = tmp / "out.class"
    in_file.write_bytes(class_bytes)
    cp = f"{tmp};{asm_cp}" if sys.platform == "win32" else f"{tmp}:{asm_cp}"
    res = subprocess.run(
        [str(java), "-cp", cp, "PatchBetterAdvConfig", mode, str(in_file), str(out_file)],
        capture_output=True,
        text=True,
        check=False,
    )
    out_bytes = out_file.read_bytes() if out_file.exists() else b""
    return res.returncode, out_bytes, (res.stdout + res.stderr).strip()


def resolve_jar(path_arg: Path) -> Path:
    if path_arg.is_file():
        return path_arg
    cand = path_arg / "ClientQoL-Suite-26.4.jar"
    if cand.is_file():
        return cand
    return path_arg


def check_jar(jar_path: Path) -> int:
    jar_path = resolve_jar(jar_path)
    if not jar_path.is_file():
        print(f"MISSING: {jar_path}", file=sys.stderr)
        return 2
    javac, java = find_java_tools()
    asm_cp = find_asm_classpath()
    with zipfile.ZipFile(jar_path, "r") as zf:
        if TARGET_CLASS not in zf.namelist():
            print(f"MISSING_CLASS: {TARGET_CLASS} in {jar_path}", file=sys.stderr)
            return 2
        raw = zf.read(TARGET_CLASS)
    with tempfile.TemporaryDirectory(prefix="betteradv_cfg_chk_") as td:
        tmp = Path(td)
        compile_patcher(tmp, javac, asm_cp)
        rc, _, msg = run_class_op("check", raw, tmp, java, asm_cp)
        print(f"{jar_path.name}: {msg}")
        return rc


def apply_jar(jar_path: Path) -> int:
    jar_path = resolve_jar(jar_path)
    if not jar_path.is_file():
        print(f"MISSING: {jar_path}", file=sys.stderr)
        return 2
    javac, java = find_java_tools()
    asm_cp = find_asm_classpath()
    with tempfile.TemporaryDirectory(prefix="betteradv_cfg_apply_") as td:
        tmp = Path(td)
        compile_patcher(tmp, javac, asm_cp)
        with zipfile.ZipFile(jar_path, "r") as zin:
            if TARGET_CLASS not in zin.namelist():
                print(f"MISSING_CLASS: {TARGET_CLASS} in {jar_path}", file=sys.stderr)
                return 2
            raw = zin.read(TARGET_CLASS)
            rc, patched_bytes, msg = run_class_op("apply", raw, tmp, java, asm_cp)
            if rc != 0:
                print(f"ERROR patching {jar_path.name}: {msg}", file=sys.stderr)
                return rc
            if msg == "ALREADY_PATCHED":
                print(f"{jar_path.name}: ALREADY_PATCHED (no rewrite)")
                return 0

            out_jar = tmp / jar_path.name
            with zipfile.ZipFile(out_jar, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                seen: set[str] = set()
                for info in sorted(zin.infolist(), key=lambda i: i.filename):
                    name = info.filename
                    if is_signature_entry(name) or name in seen:
                        continue
                    seen.add(name)
                    new_info = zipfile.ZipInfo(name, date_time=FIXED_ZIP_TIME)
                    store = (
                        name.endswith("/")
                        or name.lower().endswith(".jar")
                        or info.compress_type == zipfile.ZIP_STORED
                    )
                    new_info.compress_type = zipfile.ZIP_STORED if store else zipfile.ZIP_DEFLATED
                    new_info.external_attr = info.external_attr
                    data = patched_bytes if name == TARGET_CLASS else zin.read(name)
                    zout.writestr(new_info, data)

        verify_zip_integrity(out_jar)
        atomic_replace(out_jar, jar_path)
        print(f"{jar_path.name}: PATCHED_OK sha256={sha256_file(jar_path)}")
        return 0


def self_test() -> int:
    javac, java = find_java_tools()
    asm_cp = find_asm_classpath()
    with tempfile.TemporaryDirectory(prefix="betteradv_cfg_selftest_") as td:
        tmp = Path(td)
        compile_patcher(tmp, javac, asm_cp)
        synth_src = tmp / "MakeSynth.java"
        synth_src.write_text(
            r"""
import java.nio.file.Files;
import java.nio.file.Path;
import org.objectweb.asm.*;
public final class MakeSynth {
    public static void main(String[] args) throws Exception {
        ClassWriter cw = new ClassWriter(0);
        cw.visit(Opcodes.V21, Opcodes.ACC_PUBLIC, "betteradvancements/neoforge/config/Config", null, "java/lang/Object", null);
        MethodVisitor mv = cw.visitMethod(
                Opcodes.ACC_PUBLIC,
                "onFileChange",
                "(Lnet/neoforged/fml/event/config/ModConfigEvent$Reloading;)V",
                null, null);
        mv.visitCode();
        Label lRet = new Label();
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/neoforged/fml/event/config/ModConfigEvent$Reloading",
                "getConfig", "()Lnet/neoforged/fml/config/ModConfig;", false);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/neoforged/fml/config/ModConfig",
                "getModId", "()Ljava/lang/String;", false);
        mv.visitLdcInsn("betteradvancements");
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false);
        mv.visitJumpInsn(Opcodes.IFEQ, lRet);
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/neoforged/fml/event/config/ModConfigEvent$Reloading",
                "getConfig", "()Lnet/neoforged/fml/config/ModConfig;", false);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/neoforged/fml/config/ModConfig",
                "getLoadedConfig", "()Lnet/neoforged/fml/config/IConfigSpec$ILoadedConfig;", false);
        mv.visitMethodInsn(Opcodes.INVOKEINTERFACE, "net/neoforged/fml/config/IConfigSpec$ILoadedConfig",
                "config", "()Lcom/electronwill/nightconfig/core/CommentedConfig;", true);
        mv.visitTypeInsn(Opcodes.CHECKCAST, "com/electronwill/nightconfig/core/file/CommentedFileConfig");
        mv.visitMethodInsn(Opcodes.INVOKEINTERFACE, "com/electronwill/nightconfig/core/file/CommentedFileConfig",
                "load", "()V", true);
        mv.visitMethodInsn(Opcodes.INVOKESTATIC, "betteradvancements/neoforge/config/ConfigValues",
                "pushChanges", "()V", false);
        mv.visitLabel(lRet);
        mv.visitFrame(Opcodes.F_FULL, 2,
                new Object[] { "betteradvancements/neoforge/config/Config", "net/neoforged/fml/event/config/ModConfigEvent$Reloading" },
                0, new Object[0]);
        mv.visitInsn(Opcodes.RETURN);
        mv.visitMaxs(2, 2);
        mv.visitEnd();
        cw.visitEnd();
        Files.write(Path.of(args[0]), cw.toByteArray());
    }
}
""",
            encoding="utf-8",
        )
        res = subprocess.run([str(javac), "-cp", asm_cp, "-d", str(tmp), str(synth_src)], capture_output=True, text=True)
        assert res.returncode == 0, res.stderr
        synth_cls = tmp / "synth.class"
        cp = f"{tmp};{asm_cp}" if sys.platform == "win32" else f"{tmp}:{asm_cp}"
        res = subprocess.run([str(java), "-cp", cp, "MakeSynth", str(synth_cls)], capture_output=True, text=True)
        assert res.returncode == 0, res.stderr

        jar1 = tmp / "test1.jar"
        jar2 = tmp / "test2.jar"
        for j in (jar1, jar2):
            with zipfile.ZipFile(j, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                zf.writestr(zipfile.ZipInfo(TARGET_CLASS, date_time=FIXED_ZIP_TIME), synth_cls.read_bytes())
                jij = zipfile.ZipInfo("META-INF/jarjar/dummy.jar", date_time=FIXED_ZIP_TIME)
                jij.compress_type = zipfile.ZIP_STORED
                zf.writestr(jij, b"PK\x05\x06" + b"\x00" * 18)

        assert check_jar(jar1) == 1, "unpatched jar must fail check (rc=1)"
        assert apply_jar(jar1) == 0, "apply1 failed"
        h1 = sha256_file(jar1)
        assert check_jar(jar1) == 0, "patched jar must pass check (rc=0)"
        with zipfile.ZipFile(jar1, "r") as zf:
            info = zf.getinfo("META-INF/jarjar/dummy.jar")
            assert info.compress_type == zipfile.ZIP_STORED, "jarjar must remain ZIP_STORED"
            assert info.date_time == FIXED_ZIP_TIME, "fixed timestamp must be preserved"
        assert apply_jar(jar1) == 0, "idempotent apply failed"
        assert sha256_file(jar1) == h1, "not idempotent"
        assert apply_jar(jar2) == 0, "apply2 failed"
        assert sha256_file(jar2) == h1, "not deterministic"
        print(f"SELF_TEST_PASS IDEM=True DET=True NEG=True JIJ_STORED=True sha256={h1}")
        return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--jar", type=Path, default=None, help="Target ClientQoL-Suite-26.4.jar or mods directory.")
    ap.add_argument("path", nargs="?", type=Path, default=None, help="Optional positional JAR or mods directory.")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    jar_path = args.jar or args.path or DEFAULT_JAR
    if args.check:
        return check_jar(jar_path)
    return apply_jar(jar_path)


if __name__ == "__main__":
    raise SystemExit(main())
