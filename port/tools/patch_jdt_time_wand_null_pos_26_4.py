#!/usr/bin/env python3
"""Stop a Time Wand entity without a block from crashing (JustDireThings-Suite-26.4.jar).

`TimeWandEntity.tick` removes an entity that has no block position, for example one from `/summon` or from damaged world
data, but then goes on and speeds up the block at that position: a NullPointerException on the server thread. The patch
returns after the entity is removed.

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

TARGETS = [
    "com/direwolf20/justdirethings/common/entities/TimeWandEntity.class",
]

JAVA_SOURCE = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;

public class PatchClasses implements Opcodes {
    static boolean patch(ClassNode node) {
        MethodNode tick = method(node, "tick", "()V");
        if (tick == null) throw unexpected(node, "tick");
        for (AbstractInsnNode insn : tick.instructions) {
            if (!(insn instanceof MethodInsnNode call) || !call.name.equals("remove")) continue;
            if (call.getNext().getOpcode() == RETURN) return false;
            tick.instructions.insert(call, new InsnNode(RETURN));
            return true;
        }
        throw unexpected(node, "tick body");
    }

    static MethodNode method(ClassNode node, String name, String desc) {
        for (MethodNode method : node.methods) if (method.name.equals(name) && method.desc.equals(desc)) return method;
        return null;
    }

    static IllegalStateException unexpected(ClassNode node, String what) {
        return new IllegalStateException(node.name + ": unexpected " + what);
    }

    /** Patches the class files in place and prints the ones that changed. */
    public static void main(String[] args) throws Exception {
        for (String name : args) {
            Path file = Path.of(name);
            ClassNode node = new ClassNode();
            new ClassReader(Files.readAllBytes(file)).accept(node, 0);
            if (!patch(node)) continue;
            ClassWriter writer = new ClassWriter(ClassWriter.COMPUTE_MAXS);
            node.accept(writer);
            byte[] out = writer.toByteArray();
            ClassNode again = new ClassNode();
            new ClassReader(out).accept(again, 0);
            for (MethodNode method : again.methods) new Analyzer<>(new BasicVerifier()).analyze(again.name, method);
            Files.write(file, out);
            System.out.println("PENDING=" + file.getFileName());
        }
    }
}
"""


def patched_classes(jar: Path, asm_cp: str) -> dict[str, bytes]:
    """The classes that still need the patch, with it applied. Empty if the jar already has it."""
    javac, java = find_java_tools()
    with tempfile.TemporaryDirectory() as folder:
        tmp = Path(folder)
        files = {f"{number}.class": target for number, target in enumerate(TARGETS)}
        with zipfile.ZipFile(jar) as archive:
            for name, target in files.items():
                (tmp / name).write_bytes(archive.read(target))
        (tmp / "PatchClasses.java").write_text(JAVA_SOURCE, encoding="utf-8")
        for command in ([javac, "-cp", asm_cp, "-d", str(tmp), str(tmp / "PatchClasses.java")],
                        [java, "-cp", f"{tmp}{os.pathsep}{asm_cp}", "PatchClasses", *(str(tmp / n) for n in files)]):
            result = subprocess.run(command, capture_output=True, text=True)
            if result.returncode != 0:
                raise RuntimeError(f"{Path(command[0]).name} failed:\n{result.stdout}\n{result.stderr}")
        changed = [line.removeprefix("PENDING=") for line in result.stdout.split() if line.startswith("PENDING=")]
        return {files[name]: (tmp / name).read_bytes() for name in changed}


def apply(jar: Path, asm_cp: str) -> bool:
    new = patched_classes(jar, asm_cp)
    if new:
        rewrite_jar_atomic(jar, new)
        verify_zip_integrity(jar)
    return bool(new)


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
            other = [n for n in old.namelist() if n not in TARGETS and old.read(n) != new.read(n)]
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
        pending = bool(patched_classes(args.jar, asm_cp))
        print(f"{'PENDING' if pending else 'OK'}: {args.jar.name}")
        return 1 if pending else 0
    print(f"{'PATCHED' if apply(args.jar, asm_cp) else 'UNCHANGED'}: {args.jar.name} sha256={sha256_file(args.jar)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
