#!/usr/bin/env python3
"""Give WilderNature's bounty board screen its real size back (LetsDo-Suite-26.4.jar).

The screen is 276x166. Up to 1.21 it set `imageWidth` and `imageHeight` itself. The fields are final in MC 26.4 and
have to go through the constructor of `AbstractContainerScreen`, but the port calls the constructor without a size, so
the game took 176x166: the right 100 pixels of the panel were not drawn, and the slots, rewards and texts there hung
outside it. The patch passes the size to the constructor.

--check JAR      exit code 0 only if the patch is in the jar; never writes
--apply JAR      patch the jar in place; a second run changes nothing
--self-test JAR  apply to copies and check that the patch is idempotent and deterministic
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

from jar_tools import find_asm_jars, find_java_tools, rewrite_jar_atomic, sha256_file, verify_zip_integrity

TARGET = "net/satisfy/wildernature/client/gui/screen/BountyBoardScreen.class"

JAVA_SOURCE = r"""
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;

public class PatchBountyBoard {
    static final String SCREEN = "net/minecraft/client/gui/screens/inventory/AbstractContainerScreen";
    static final String ARGS = "(Lnet/minecraft/world/inventory/AbstractContainerMenu;"
        + "Lnet/minecraft/world/entity/player/Inventory;Lnet/minecraft/network/chat/Component;";
    static final int WIDTH = 276, HEIGHT = 166;

    static boolean pushes(AbstractInsnNode insn, int value) {
        return insn instanceof IntInsnNode push && push.getOpcode() == Opcodes.SIPUSH && push.operand == value;
    }

    public static void main(String[] args) throws Exception {
        Path file = Path.of(args[0]);
        ClassReader reader = new ClassReader(Files.readAllBytes(file));
        ClassNode node = new ClassNode();
        reader.accept(node, 0);
        int patched = 0, pending = 0;
        for (MethodNode method : node.methods) {
            if (!method.name.equals("<init>")) continue;
            for (AbstractInsnNode insn : method.instructions.toArray()) {
                if (!(insn instanceof MethodInsnNode call) || !call.owner.equals(SCREEN) || !call.name.equals("<init>"))
                    continue;
                if (call.desc.equals(ARGS + "II)V") && pushes(call.getPrevious(), HEIGHT)
                        && pushes(call.getPrevious().getPrevious(), WIDTH)) {
                    patched++;
                } else if (call.desc.equals(ARGS + ")V")) {
                    method.instructions.insertBefore(call, new IntInsnNode(Opcodes.SIPUSH, WIDTH));
                    method.instructions.insertBefore(call, new IntInsnNode(Opcodes.SIPUSH, HEIGHT));
                    call.desc = ARGS + "II)V";
                    pending++;
                } else {
                    throw new IllegalStateException("unexpected super constructor " + call.desc);
                }
            }
        }
        if (patched + pending != 1) throw new IllegalStateException("super constructor calls: " + (patched + pending));
        if (pending == 1) {
            ClassWriter writer = new ClassWriter(ClassWriter.COMPUTE_MAXS);
            node.accept(writer);
            byte[] out = writer.toByteArray();
            ClassNode again = new ClassNode();
            new ClassReader(out).accept(again, 0);
            for (MethodNode method : again.methods) new Analyzer<>(new BasicVerifier()).analyze(again.name, method);
            Files.write(file, out);
        }
        System.out.println("PENDING=" + pending);
    }
}
"""


def patched_class(jar: Path, asm_cp: str) -> bytes | None:
    """The patched class, or None if the jar already has the patch."""
    javac, java = find_java_tools()
    with tempfile.TemporaryDirectory() as folder:
        tmp = Path(folder)
        with zipfile.ZipFile(jar) as archive:
            (tmp / "Screen.class").write_bytes(archive.read(TARGET))
        (tmp / "PatchBountyBoard.java").write_text(JAVA_SOURCE, encoding="utf-8")
        for command in ([javac, "-cp", asm_cp, "-d", str(tmp), str(tmp / "PatchBountyBoard.java")],
                        [java, "-cp", f"{tmp}{os.pathsep}{asm_cp}", "PatchBountyBoard", str(tmp / "Screen.class")]):
            result = subprocess.run(command, capture_output=True, text=True)
            if result.returncode != 0:
                raise RuntimeError(f"{Path(command[0]).name} failed:\n{result.stdout}\n{result.stderr}")
        return (tmp / "Screen.class").read_bytes() if "PENDING=1" in result.stdout else None


def apply(jar: Path, asm_cp: str) -> bool:
    new = patched_class(jar, asm_cp)
    if new is not None:
        rewrite_jar_atomic(jar, {TARGET: new})
        verify_zip_integrity(jar)
    return new is not None


def self_test(jar: Path, asm_cp: str) -> int:
    with tempfile.TemporaryDirectory() as folder:
        first, second = Path(folder) / "first.jar", Path(folder) / "second.jar"
        shutil.copy2(jar, first)
        shutil.copy2(jar, second)
        changed = apply(first, asm_cp)
        digest = sha256_file(first)
        idempotent = not apply(first, asm_cp) and sha256_file(first) == digest
        apply(second, asm_cp)
        deterministic = sha256_file(second) == digest
        with zipfile.ZipFile(jar) as old, zipfile.ZipFile(first) as new:
            other = [n for n in old.namelist() if n != TARGET and old.read(n) != new.read(n)]
            same_names = old.namelist() == new.namelist()
        print(f"SELF_TEST: changed={changed} IDEM={idempotent} DET={deterministic} names={same_names} other={other}")
        return 0 if idempotent and deterministic and same_names and not other else 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = parser.add_mutually_exclusive_group(required=True)
    for name in ("--check", "--apply", "--self-test"):
        mode.add_argument(name, action="store_true")
    parser.add_argument("--asm-dir", default=None)
    parser.add_argument("jar", type=Path)
    args = parser.parse_args()
    if not args.jar.is_file():
        print(f"{args.jar}: no such jar", file=sys.stderr)
        return 2
    asm_cp = os.pathsep.join(str(path) for path in find_asm_jars(args.asm_dir))
    if args.self_test:
        return self_test(args.jar, asm_cp)
    if args.check:
        pending = patched_class(args.jar, asm_cp) is not None
        print(f"{'PENDING' if pending else 'OK'}: {args.jar.name}")
        return 1 if pending else 0
    print(f"{'PATCHED' if apply(args.jar, asm_cp) else 'UNCHANGED'}: {args.jar.name} sha256={sha256_file(args.jar)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
