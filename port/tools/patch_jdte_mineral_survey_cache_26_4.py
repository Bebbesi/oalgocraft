#!/usr/bin/env python3
"""Build JDTE's ore survey without freezing the server (JustDireThings-Suite-26.4.jar).

JDT Expansion lists the ores of every biome when the first player joins, on the server thread. It looked at every ore
feature again for each biome that has it, through reflection and JSON, which took about ten seconds. The features are the
same objects in all biomes, so the patch keeps the result for each feature while one survey is built. The survey itself
does not change.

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
    "com/jdte/common/minerals/MineralFeatureAnalyzer.class",
    "com/jdte/common/minerals/MineralSurveyIndex.class",
]

JAVA_SOURCE = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;

public class PatchClasses implements Opcodes {
    static final String ANALYZER = "com/jdte/common/minerals/MineralFeatureAnalyzer";
    static final String MAP = "java/util/IdentityHashMap", CACHE = "oalgo$cache", KEPT = "oalgo$kept", CLEAR = "oalgo$clear";
    static final String ORE = "(Lnet/minecraft/world/level/levelgen/feature/Feature;"
        + "Lnet/minecraft/core/HolderLookup$Provider;Ljava/util/Set;)L" + ANALYZER + "$ExtractedOreConfig;";
    static final String PLACEMENT = "(Ljava/util/List;Lnet/minecraft/core/HolderLookup$Provider;)L" + ANALYZER
        + "$PlacementEstimate;";

    static boolean patch(ClassNode node) {
        return node.name.equals(ANALYZER) ? analyzer(node) : index(node);
    }

    /** rebuild starts and ends with an empty cache: it must not keep the features of a stopped server. */
    static boolean index(ClassNode node) {
        MethodNode rebuild = method(node, "rebuild", "(Lnet/minecraft/server/MinecraftServer;)V");
        if (rebuild == null) throw unexpected(node, "rebuild");
        for (AbstractInsnNode insn : rebuild.instructions)
            if (insn instanceof MethodInsnNode call && call.name.equals(CLEAR)) return false;
        for (AbstractInsnNode insn : rebuild.instructions.toArray())
            if (insn.getOpcode() == RETURN) rebuild.instructions.insertBefore(insn, clear());
        rebuild.instructions.insert(clear());
        return true;
    }

    static MethodInsnNode clear() {
        return new MethodInsnNode(INVOKESTATIC, ANALYZER, CLEAR, "()V", false);
    }

    static boolean analyzer(ClassNode node) {
        if (method(node, CLEAR, "()V") != null) return false;
        MethodNode placed = null;
        for (MethodNode method : node.methods) if (method.name.equals("analyzePlaced")) placed = method;
        if (placed == null) throw unexpected(node, "analyzePlaced");
        int calls = 0;
        for (AbstractInsnNode insn : placed.instructions) {
            if (!(insn instanceof MethodInsnNode call) || !call.owner.equals(ANALYZER)) continue;
            if (!call.desc.equals(ORE) && !call.desc.equals(PLACEMENT)) continue;
            call.name = KEPT;
            calls++;
        }
        if (calls != 2) throw unexpected(node, "calls in analyzePlaced " + calls);
        node.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL, CACHE, "Ljava/util/Map;", null, null));
        node.methods.add(kept("extractOreConfig", ORE));
        node.methods.add(kept("estimatePlacement", PLACEMENT));
        MethodNode clear = new MethodNode(ACC_STATIC, CLEAR, "()V", null, null);
        clear.visitFieldInsn(GETSTATIC, ANALYZER, CACHE, "Ljava/util/Map;");
        clear.visitMethodInsn(INVOKEINTERFACE, "java/util/Map", "clear", "()V", true);
        clear.visitInsn(RETURN);
        node.methods.add(clear);
        InsnList create = new InsnList();
        create.add(new TypeInsnNode(NEW, MAP));
        create.add(new InsnNode(DUP));
        create.add(new MethodInsnNode(INVOKESPECIAL, MAP, "<init>", "()V", false));
        create.add(new FieldInsnNode(PUTSTATIC, ANALYZER, CACHE, "Ljava/util/Map;"));
        method(node, "<clinit>", "()V").instructions.insert(create);
        return true;
    }

    /** if (cache.containsKey(key)) return cache.get(key); result = original(...); cache.put(key, result); return result; */
    static MethodNode kept(String original, String desc) {
        MethodNode code = new MethodNode(ACC_PRIVATE | ACC_STATIC, KEPT, desc, null, null);
        int parameters = Type.getArgumentTypes(desc).length;
        String result = Type.getReturnType(desc).getInternalName();
        Label compute = new Label();
        code.visitFieldInsn(GETSTATIC, ANALYZER, CACHE, "Ljava/util/Map;");
        code.visitVarInsn(ALOAD, 0);
        code.visitMethodInsn(INVOKEINTERFACE, "java/util/Map", "containsKey", "(Ljava/lang/Object;)Z", true);
        code.visitJumpInsn(IFEQ, compute);
        code.visitFieldInsn(GETSTATIC, ANALYZER, CACHE, "Ljava/util/Map;");
        code.visitVarInsn(ALOAD, 0);
        code.visitMethodInsn(INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true);
        code.visitTypeInsn(CHECKCAST, result);
        code.visitInsn(ARETURN);
        code.visitLabel(compute);
        code.visitFrame(F_SAME, 0, null, 0, null);
        for (int i = 0; i < parameters; i++) code.visitVarInsn(ALOAD, i);
        code.visitMethodInsn(INVOKESTATIC, ANALYZER, original, desc, false);
        code.visitVarInsn(ASTORE, parameters);
        code.visitFieldInsn(GETSTATIC, ANALYZER, CACHE, "Ljava/util/Map;");
        code.visitVarInsn(ALOAD, 0);
        code.visitVarInsn(ALOAD, parameters);
        code.visitMethodInsn(INVOKEINTERFACE, "java/util/Map", "put",
            "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true);
        code.visitInsn(POP);
        code.visitVarInsn(ALOAD, parameters);
        code.visitInsn(ARETURN);
        return code;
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
