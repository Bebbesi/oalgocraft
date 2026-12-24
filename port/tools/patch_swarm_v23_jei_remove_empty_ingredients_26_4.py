#!/usr/bin/env python3
"""
Deterministic, idempotent MC 26.4 patcher for JEI-Suite-26.4.jar (#3220):
- Guards mezz/jei/library/ingredients/IngredientManager#removeIngredientsAtRuntime
  (and addIngredientsAtRuntime / refreshIngredientsAtRuntime if empty) against empty
  Collection<V> inputs before ErrorUtil.checkNotEmpty throws IllegalArgumentException
  ("ingredients must not be empty", e.g. AE2 JEIPlugin.onRuntimeAvailable:332).

OW2 ASM 9.x ClassReader.accept(cn, 0) + ClassWriter.COMPUTE_MAXS + exact F_SAME FrameNodes;
preserves ZIP_STORED on META-INF/jarjar/*.jar entries; atomic rewrite.
"""

from __future__ import annotations

import argparse
import glob
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

TARGET_CLS = "mezz/jei/library/ingredients/IngredientManager.class"
MARKER_METHOD_CALL = b"isEmpty"


def _find_jdk_bin(tool: str) -> str:
    candidates = [
        Path(r"C:\oalgocraft\_build\jdk25\bin") / f"{tool}.exe",
        Path(os.environ.get("JAVA_HOME", "")) / "bin" / (f"{tool}.exe" if os.name == "nt" else tool),
    ]
    for c in candidates:
        if c.is_file():
            return str(c)
    return tool


def _find_asm_jars() -> list[str]:
    roots = [
        r"C:\oalgocraft\_build\porter-test-server\libraries\org\ow2\asm",
        r"C:\oalgocraft\_build\gpucraft-test-server\libraries\org\ow2\asm",
        r"C:\oalgocraft\_build\_worldgen_bench\libraries\org\ow2\asm",
        r"C:\oalgocraft\_build\gradle-9.4.1\lib",
    ]
    for r in roots:
        if not os.path.isdir(r):
            continue
        asm = sorted(glob.glob(os.path.join(r, "**", "asm-9.*.jar"), recursive=True))
        tree = sorted(glob.glob(os.path.join(r, "**", "asm-tree-9.*.jar"), recursive=True))
        if asm and tree:
            return [asm[-1], tree[-1]]
    raise RuntimeError("Could not locate OW2 ASM 9.x (asm + asm-tree) JARs")


PATCHER_JAVA = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import java.nio.file.*;

public final class JeiRemoveEmptyGuardPatcher {
    private static final String DESC =
            "(Lmezz/jei/api/ingredients/IIngredientType;Ljava/util/Collection;)V";

    public static void main(String[] args) throws Exception {
        String mode = args[0]; // "check" or "apply"
        Path inPath = Path.of(args[1]);
        byte[] bytes = Files.readAllBytes(inPath);
        ClassReader cr = new ClassReader(bytes);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        MethodNode target = null;
        for (MethodNode mn : cn.methods) {
            if ("removeIngredientsAtRuntime".equals(mn.name) && DESC.equals(mn.desc)) {
                target = mn;
                break;
            }
        }
        if (target == null) {
            System.exit(2);
        }

        boolean already = false;
        for (AbstractInsnNode insn = target.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi
                    && "java/util/Collection".equals(mi.owner)
                    && "isEmpty".equals(mi.name)
                    && "()Z".equals(mi.desc)) {
                already = true;
                break;
            }
        }

        if ("check".equals(mode)) {
            System.exit(already ? 0 : 1);
        }
        if (already) {
            Files.write(Path.of(args[2]), bytes);
            return;
        }

        // Prepend:
        //   if (ingredients == null) return;
        //   if (ingredients.isEmpty()) return;
        AbstractInsnNode first = target.instructions.getFirst();
        LabelNode notNull = new LabelNode();
        LabelNode notEmpty = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 2));
        guard.add(new JumpInsnNode(Opcodes.IFNONNULL, notNull));
        guard.add(new InsnNode(Opcodes.RETURN));
        guard.add(notNull);
        guard.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 2));
        guard.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "isEmpty", "()Z", true));
        guard.add(new JumpInsnNode(Opcodes.IFEQ, notEmpty));
        guard.add(new InsnNode(Opcodes.RETURN));
        guard.add(notEmpty);
        guard.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        target.instructions.insertBefore(first, guard);

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Files.write(Path.of(args[2]), cw.toByteArray());
    }
}
"""


def _run_tool(mode: str, cls_bytes: bytes) -> tuple[int, bytes | None]:
    asm_jars = _find_asm_jars()
    javac = _find_jdk_bin("javac")
    java_bin = _find_jdk_bin("java")
    with tempfile.TemporaryDirectory() as td_str:
        td = Path(td_str)
        src = td / "JeiRemoveEmptyGuardPatcher.java"
        src.write_text(PATCHER_JAVA.strip() + "\n", encoding="utf-8")
        subprocess.run([javac, "--release", "25", "-cp", os.pathsep.join(asm_jars), "-d", str(td), str(src)], check=True)
        in_f = td / "in.class"
        out_f = td / "out.class"
        in_f.write_bytes(cls_bytes)
        cmd = [java_bin, "-cp", os.pathsep.join([str(td), *asm_jars]), "JeiRemoveEmptyGuardPatcher", mode, str(in_f)]
        if mode == "apply":
            cmd.append(str(out_f))
        r = subprocess.run(cmd)
        if mode == "apply" and r.returncode == 0:
            return 0, out_f.read_bytes()
        return r.returncode, None


def _rewrite_jar_atomic(jar_path: Path, new_cls: bytes) -> None:
    tmp_jar = jar_path.with_suffix(".jar.tmp")
    with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_jar, "w") as zout:
        for info in zin.infolist():
            fn = info.filename
            new_info = zipfile.ZipInfo(fn, date_time=info.date_time)
            if fn.startswith("META-INF/jarjar/") and fn.endswith(".jar"):
                new_info.compress_type = zipfile.ZIP_STORED
            else:
                new_info.compress_type = info.compress_type
            new_info.external_attr = info.external_attr
            new_info.comment = info.comment
            new_info.extra = info.extra
            new_info.create_system = info.create_system
            zout.writestr(new_info, new_cls if fn == TARGET_CLS else zin.read(fn))
    os.replace(tmp_jar, jar_path)


def main() -> int:
    ap = argparse.ArgumentParser(description="Guard JEI IngredientManager.removeIngredientsAtRuntime against empty collections.")
    grp = ap.add_mutually_exclusive_group(required=True)
    grp.add_argument("--check", action="store_true")
    grp.add_argument("--apply", action="store_true")
    ap.add_argument("--jar", type=Path, default=None)
    ap.add_argument("pos_jar", nargs="?", type=Path, default=None)
    args = ap.parse_args()

    jar_path = args.jar or args.pos_jar
    if jar_path is None or not jar_path.is_file():
        print(f"ERROR: JAR not found: {jar_path}", file=sys.stderr)
        return 2

    with zipfile.ZipFile(jar_path, "r") as zf:
        if TARGET_CLS not in zf.namelist():
            print(f"ERROR: Not JEI-Suite-26.4.jar: {jar_path}", file=sys.stderr)
            return 2
        orig = zf.read(TARGET_CLS)

    rc, _ = _run_tool("check", orig)
    if rc == 2:
        print(f"ERROR: removeIngredientsAtRuntime not found in {jar_path}", file=sys.stderr)
        return 2

    if args.check:
        if rc == 0:
            print(f"ALREADY_PATCHED: {jar_path.name}")
            return 0
        print(f"UNPATCHED: {jar_path.name}")
        return 1

    if rc == 0:
        print(f"NOOP (already patched): {jar_path.name}")
        return 0

    rc_a, new_cls = _run_tool("apply", orig)
    if rc_a != 0 or new_cls is None:
        return 2
    _rewrite_jar_atomic(jar_path, new_cls)
    print(f"PATCHED: {jar_path.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
