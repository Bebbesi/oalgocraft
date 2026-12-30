#!/usr/bin/env python3
"""Give Create Package's pattern provider menus their own AE2 sync ids (AE2-Suite-26.4.jar).

`KineticPatternProviderMenu` uses `@GuiSync(40)` and `ExtendedKineticPatternProviderMenu` 41 and 42. JDT Time
Accelerators (JustDireThings-Suite-26.4.jar) adds fields with the ids 40 to 45 to AE2's `PatternProviderMenu`, their
parent class. AE2 then refuses the menu with "declares the same sync id twice: 40", and the player was kicked with a
network protocol error on opening either block. The patch moves the three ids of Create Package to 2640, 2641 and 2642.
The server and the clients need the same jar.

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
    "com/lhy/createpackage/content/kinetic/KineticPatternProviderMenu.class",
    "com/lhy/createpackage/content/kinetic/ExtendedKineticPatternProviderMenu.class",
]

JAVA_SOURCE = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;

public class PatchClasses implements Opcodes {
    static final Map<String, Integer> IDS = Map.of("smartDoubling", 40, "patternPage", 41, "patternPageCount", 42);
    static final int OFFSET = 2600;

    static boolean patch(ClassNode node) {
        int found = 0, changed = 0;
        for (FieldNode field : node.fields) {
            if (field.visibleAnnotations == null) continue;
            for (AnnotationNode sync : field.visibleAnnotations) {
                if (!sync.desc.equals("Lappeng/menu/guisync/GuiSync;")) continue;
                Integer old = IDS.get(field.name);
                if (old == null) throw unexpected(node, "synced field " + field.name);
                int id = ((Short) sync.values.get(1)).intValue();
                if (id == old) {
                    sync.values.set(1, (short) (old + OFFSET));
                    changed++;
                } else if (id != old + OFFSET) {
                    throw unexpected(node, "sync id " + id);
                }
                found++;
            }
        }
        if (found != (node.name.contains("Extended") ? 2 : 1)) throw unexpected(node, "number of synced fields " + found);
        return changed > 0;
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
