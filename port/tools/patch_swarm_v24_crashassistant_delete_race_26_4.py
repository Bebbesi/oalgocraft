#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for CrashAssistant-neoforge-26.4-1.11.15.jar.

Fixes (#3850):
  - `dev/kostromdan/mods/crash_assistant/common_config/loading_utils/JarInJarHelper`:
    In `killAndDeleteOldApps()`, the `lambda$killAndDeleteOldApps$*` callback skips destroying a
    live sibling Minecraft instance's CrashAssistantApp process, yet unconditionally falls through
    to `Files.deleteIfExists(appJarPath)` (and also deletes `<pid>_<startTime>_app.jar` before the
    sibling's child JVM writes `.info`). When two instances share the same game directory, deleting
    the sibling's `_app.jar` triggers `ClassNotFoundException: ...app.class_loading.Boot`.
    Adds `private static boolean oalgo$isOwnerAlive(String processInfo)` checking the `<pid>_<start>`
    owner via `ProcessHelper.isProcessAlive` / `getProcessStartTime`, and returns before deleting
    if the owning Minecraft process is still alive.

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

DEFAULT_JAR = Path(r"C:\oalgocraft\_release_staging\v1.0.15\mods\CrashAssistant-neoforge-26.4-1.11.15.jar")
TARGET_CLASS = "dev/kostromdan/mods/crash_assistant/common_config/loading_utils/JarInJarHelper.class"

JAVA_SOURCE = r"""
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchCrashAssistantDeleteRace {
    static final String OWNER = "dev/kostromdan/mods/crash_assistant/common_config/loading_utils/JarInJarHelper";
    static final String PROC_HELPER = "dev/kostromdan/mods/crash_assistant/common_config/utils/ProcessHelper";
    static final String HELPER_NAME = "oalgo$isOwnerAlive";
    static final String HELPER_DESC = "(Ljava/lang/String;)Z";

    static MethodNode buildHelper() {
        MethodNode m = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, HELPER_NAME, HELPER_DESC, null, null);
        LabelNode tryStart = new LabelNode();
        LabelNode tryEnd = new LabelNode();
        LabelNode catchHandler = new LabelNode();
        LabelNode nonNull = new LabelNode();
        LabelNode validIdx = new LabelNode();
        LabelNode retFalse = new LabelNode();
        LabelNode retFalseCaught = new LabelNode();
        LabelNode retTrue = new LabelNode();

        m.tryCatchBlocks.add(new TryCatchBlockNode(tryStart, tryEnd, catchHandler, "java/lang/Throwable"));

        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, nonNull));
        m.instructions.add(new InsnNode(Opcodes.ICONST_0));
        m.instructions.add(new InsnNode(Opcodes.IRETURN));

        m.instructions.add(nonNull);
        m.instructions.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"java/lang/String"}, 0, new Object[]{}));
        m.instructions.add(tryStart);
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new IntInsnNode(Opcodes.BIPUSH, '_'));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "indexOf", "(I)I", false));
        m.instructions.add(new VarInsnNode(Opcodes.ISTORE, 1));
        m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        m.instructions.add(new JumpInsnNode(Opcodes.IFLE, retFalse));
        m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        m.instructions.add(new InsnNode(Opcodes.ICONST_1));
        m.instructions.add(new InsnNode(Opcodes.IADD));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "length", "()I", false));
        m.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPLT, validIdx));

        m.instructions.add(retFalse);
        m.instructions.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{"java/lang/String", Opcodes.INTEGER}, 0, new Object[]{}));
        m.instructions.add(new InsnNode(Opcodes.ICONST_0));
        m.instructions.add(new InsnNode(Opcodes.IRETURN));

        m.instructions.add(validIdx);
        m.instructions.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{"java/lang/String", Opcodes.INTEGER}, 0, new Object[]{}));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new InsnNode(Opcodes.ICONST_0));
        m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "substring", "(II)Ljava/lang/String;", false));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Long", "parseLong", "(Ljava/lang/String;)J", false));
        m.instructions.add(new VarInsnNode(Opcodes.LSTORE, 2));

        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        m.instructions.add(new InsnNode(Opcodes.ICONST_1));
        m.instructions.add(new InsnNode(Opcodes.IADD));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "substring", "(I)Ljava/lang/String;", false));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Long", "parseLong", "(Ljava/lang/String;)J", false));
        m.instructions.add(new VarInsnNode(Opcodes.LSTORE, 4));

        m.instructions.add(new VarInsnNode(Opcodes.LLOAD, 2));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, PROC_HELPER, "isProcessAlive", "(J)Z", false));
        m.instructions.add(new JumpInsnNode(Opcodes.IFEQ, retFalseCaught));
        m.instructions.add(new VarInsnNode(Opcodes.LLOAD, 2));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, PROC_HELPER, "getProcessStartTime", "(J)J", false));
        m.instructions.add(new VarInsnNode(Opcodes.LLOAD, 4));
        m.instructions.add(new InsnNode(Opcodes.LCMP));
        m.instructions.add(new JumpInsnNode(Opcodes.IFEQ, retTrue));

        m.instructions.add(retFalseCaught);
        m.instructions.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{"java/lang/String", Opcodes.INTEGER, Opcodes.LONG, Opcodes.LONG}, 0, new Object[]{}));
        m.instructions.add(new InsnNode(Opcodes.ICONST_0));
        m.instructions.add(new InsnNode(Opcodes.IRETURN));

        m.instructions.add(retTrue);
        m.instructions.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{"java/lang/String", Opcodes.INTEGER, Opcodes.LONG, Opcodes.LONG}, 0, new Object[]{}));
        m.instructions.add(new InsnNode(Opcodes.ICONST_1));
        m.instructions.add(new InsnNode(Opcodes.IRETURN));

        m.instructions.add(tryEnd);
        m.instructions.add(catchHandler);
        m.instructions.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"java/lang/String"}, 1, new Object[]{"java/lang/Throwable"}));
        m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
        m.instructions.add(new InsnNode(Opcodes.ICONST_0));
        m.instructions.add(new InsnNode(Opcodes.IRETURN));

        return m;
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        n = n.getPrevious();
        while (n instanceof LineNumberNode || n instanceof LabelNode || n instanceof FrameNode) n = n.getPrevious();
        return n;
    }

    public static void main(String[] args) throws Exception {
        boolean checkOnly = args[0].equals("check");
        Path work = Path.of(args[1]);
        byte[] data = Files.readAllBytes(work.resolve("in_0.class"));
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);

        boolean hasHelper = false;
        MethodNode lambda = null;
        for (MethodNode m : cn.methods) {
            if (HELPER_NAME.equals(m.name) && HELPER_DESC.equals(m.desc)) hasHelper = true;
            if (m.name.startsWith("lambda$killAndDeleteOldApps$") && "(Ljava/nio/file/Path;Ljava/nio/file/Path;)V".equals(m.desc)) {
                lambda = m;
            }
        }
        if (lambda == null) throw new IllegalStateException("Missing lambda$killAndDeleteOldApps$*");

        boolean hasCall = false;
        for (AbstractInsnNode n = lambda.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && OWNER.equals(mi.owner) && HELPER_NAME.equals(mi.name)) {
                hasCall = true;
                break;
            }
        }
        if (hasHelper && hasCall) {
            System.out.println("RESULT pending=0 already=1");
            return;
        }
        if (hasHelper != hasCall) throw new IllegalStateException("Partial patch state detected");

        VarInsnNode firstDeleteAload1 = null;
        for (AbstractInsnNode n = lambda.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && "java/nio/file/Files".equals(mi.owner)
                    && "deleteIfExists".equals(mi.name)
                    && "(Ljava/nio/file/Path;)Z".equals(mi.desc)) {
                AbstractInsnNode prev = prevReal(mi);
                if (prev instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 1) {
                    firstDeleteAload1 = vi;
                    break;
                }
            }
        }
        if (firstDeleteAload1 == null) throw new IllegalStateException("Missing appJar Files.deleteIfExists(path)");

        if (!checkOnly) {
            LabelNode deleteLabel = new LabelNode();
            InsnList ins = new InsnList();
            ins.add(new VarInsnNode(Opcodes.ALOAD, 3));
            ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OWNER, HELPER_NAME, HELPER_DESC, false));
            ins.add(new JumpInsnNode(Opcodes.IFEQ, deleteLabel));
            ins.add(new InsnNode(Opcodes.RETURN));
            ins.add(deleteLabel);
            ins.add(new FrameNode(
                Opcodes.F_NEW,
                9,
                new Object[]{
                    "java/nio/file/Path",
                    "java/nio/file/Path",
                    "java/lang/String",
                    "java/lang/String",
                    "java/nio/file/Path",
                    "java/nio/file/Path",
                    "java/nio/file/Path",
                    "java/nio/file/Path",
                    "java/nio/file/Path"
                },
                0,
                new Object[]{}
            ));
            lambda.instructions.insertBefore(firstDeleteAload1, ins);
            cn.methods.add(buildHelper());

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
        }
        System.out.println("RESULT pending=1 already=0");
    }
}
"""


def run_asm(jar_path: Path, check_only: bool) -> tuple[int, dict[str, bytes]]:
    asm_jars = find_asm_jars()
    asm_cp = ";".join(str(p) for p in asm_jars)
    javac = find_java_tool("javac")
    java = find_java_tool("java")
    with tempfile.TemporaryDirectory(prefix="ca_del_race_") as td:
        work = Path(td)
        src = work / "PatchCrashAssistantDeleteRace.java"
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
        r = subprocess.run([str(java), "-cp", f"{work};{asm_cp}", "PatchCrashAssistantDeleteRace", mode, str(work)],
                           capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(f"PatchCrashAssistantDeleteRace failed:\n{r.stderr}\n{r.stdout}")
        line = [ln for ln in r.stdout.splitlines() if ln.startswith("RESULT ")][-1]
        pending = int(dict(tok.split("=") for tok in line.split()[1:])["pending"])
        replacements = (
            {TARGET_CLASS: (work / "out_0.class").read_bytes()}
            if (not check_only and (work / "out_0.class").exists())
            else {}
        )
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
    with tempfile.TemporaryDirectory(prefix="ca_del_st_") as td:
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
        print(f"SELF_TEST IDEM={idem} DET={det} NEG={neg} testzip={tz} sha256={h1}")
        return 0 if (idem and det and neg and tz is None) else 1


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
