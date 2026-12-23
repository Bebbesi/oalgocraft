#!/usr/bin/env python3
"""Idempotent, deterministic OW2 ASM 9.x patcher for mods that keep the registries of old worlds (MC 26.4).

Bug: since 26.x the recipes are part of the server registries, about 75,000 in this pack, and some recipes hold the loot
tables too. One reference to the registries of a world that was left keeps all of it in memory, about 440 MB.

  --target rhino (KubeJS-Suite-26.4.jar, or rhino-2101.2.8-local.1797283071.jar before the v5 fusion)
     Every ContextFactory keeps its contexts in a ThreadLocal of its own. The context points to the factory and the
     factory points to the ThreadLocal, so the value keeps its own weak key alive and the entry stays until the thread
     ends. KubeJS makes a new factory for every world and every /reload, and the render thread never ends. Keep the
     contexts in a map that belongs to the factory, with the thread as a weak key. enter() still returns one context per
     thread, made on first use.
  --target extremereactors (ExtremeReactors-Suite-26.4.jar)
     ZeroCore's ModRecipeTypeRegistry memoizes the splitter of its recipe packets, with the registries of the first
     world. They stay in memory until the game is closed, and every later world uses them. Make the splitter when it is
     needed: it is a small object without state.

Exit codes:
  0: patched (or already patched)
  1: unpatched (under --check) or runtime error
  2: bytecode precondition mismatch (refuses to mutate unexpected bytecode)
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

TARGETS = {
    "rhino": "dev/latvian/mods/rhino/ContextFactory",
    "extremereactors": "it/zerono/mods/zerocore/internal/recipe/ModRecipeTypeRegistry",
}
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

JAVA_PATCHER_SOURCE = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;

public final class PatchOldWorldRegistries implements Opcodes {
    private static final String FACTORY = "dev/latvian/mods/rhino/ContextFactory";
    private static final String ZEROCORE = "it/zerono/mods/zerocore/internal/recipe/ModRecipeTypeRegistry";

    private static final String CONTEXT = "dev/latvian/mods/rhino/Context";
    private static final String THREAD_LOCAL = "java/lang/ThreadLocal";
    private static final String MAP = "java/util/concurrent/ConcurrentMap";
    private static final String MAP_MAKER = "com/google/common/collect/MapMaker";
    private static final String OLD_FIELD = "currentContext";
    private static final String NEW_FIELD = "oalgo$contexts";

    private static final class Mismatch extends RuntimeException {
        Mismatch(String message) { super(message); }
    }

    private static MethodNode method(ClassNode node, String name, String desc) {
        for (MethodNode m : node.methods) if (m.name.equals(name) && m.desc.equals(desc)) return m;
        throw new Mismatch("no method " + name + desc);
    }

    private static AbstractInsnNode previous(AbstractInsnNode n) {
        do n = n.getPrevious(); while (n != null && n.getOpcode() < 0);
        return n;
    }

    private static void require(boolean ok, String message) {
        if (!ok) throw new Mismatch(message);
    }

    /** Fails if the ThreadLocal is used anywhere but in the constructor and in enter(). */
    private static void requireOnlyKnownUses(ClassNode node, MethodNode init, MethodNode enter) {
        for (MethodNode m : node.methods) {
            long uses = Arrays.stream(m.instructions.toArray())
                    .filter(n -> n instanceof FieldInsnNode f && f.name.equals(OLD_FIELD)).count();
            require(uses == (m == init || m == enter ? 1 : 0), uses + " uses of " + OLD_FIELD + " in " + m.name);
        }
    }

    private static boolean rhino(ClassNode node) {
        if (node.fields.stream().anyMatch(f -> f.name.equals(NEW_FIELD))) return false;
        MethodNode init = method(node, "<init>", "()V");
        MethodNode enter = method(node, "enter", "()L" + CONTEXT + ";");
        requireOnlyKnownUses(node, init, enter);

        // this.currentContext = ThreadLocal.withInitial(this::createContext)
        //   -> this.contexts = new MapMaker().weakKeys().makeMap()
        FieldInsnNode put = null;
        for (AbstractInsnNode n : init.instructions) {
            if (n instanceof FieldInsnNode f && f.name.equals(OLD_FIELD)) put = f;
        }
        AbstractInsnNode withInitial = previous(put);
        AbstractInsnNode supplier = previous(withInitial);
        AbstractInsnNode capturedThis = previous(supplier);
        require(withInitial instanceof MethodInsnNode m && m.owner.equals(THREAD_LOCAL) && m.name.equals("withInitial")
                && supplier instanceof InvokeDynamicInsnNode
                && capturedThis instanceof VarInsnNode v && v.getOpcode() == ALOAD && v.var == 0,
                "unexpected initialisation of " + OLD_FIELD);
        InsnList create = new InsnList();
        create.add(new TypeInsnNode(NEW, MAP_MAKER));
        create.add(new InsnNode(DUP));
        create.add(new MethodInsnNode(INVOKESPECIAL, MAP_MAKER, "<init>", "()V", false));
        create.add(new MethodInsnNode(INVOKEVIRTUAL, MAP_MAKER, "weakKeys", "()L" + MAP_MAKER + ";", false));
        create.add(new MethodInsnNode(INVOKEVIRTUAL, MAP_MAKER, "makeMap", "()L" + MAP + ";", false));
        create.add(new FieldInsnNode(PUTFIELD, node.name, NEW_FIELD, "L" + MAP + ";"));
        init.instructions.insert(put, create);
        for (AbstractInsnNode n : List.of(capturedThis, supplier, withInitial, put)) init.instructions.remove(n);
        init.maxStack = Math.max(init.maxStack, 3);

        // Context context = contexts.get(Thread.currentThread());
        // if (context == null) contexts.put(Thread.currentThread(), context = createContext());
        // return context;
        // No lock is needed: a thread only reads and writes its own entry.
        LabelNode done = new LabelNode();
        InsnList code = new InsnList();
        code.add(new VarInsnNode(ALOAD, 0));
        code.add(new FieldInsnNode(GETFIELD, node.name, NEW_FIELD, "L" + MAP + ";"));
        code.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Thread", "currentThread", "()Ljava/lang/Thread;", false));
        code.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        code.add(new TypeInsnNode(CHECKCAST, CONTEXT));
        code.add(new VarInsnNode(ASTORE, 1));
        code.add(new VarInsnNode(ALOAD, 1));
        code.add(new JumpInsnNode(IFNONNULL, done));
        code.add(new VarInsnNode(ALOAD, 0));
        code.add(new MethodInsnNode(INVOKEVIRTUAL, node.name, "createContext", "()L" + CONTEXT + ";", false));
        code.add(new VarInsnNode(ASTORE, 1));
        code.add(new VarInsnNode(ALOAD, 0));
        code.add(new FieldInsnNode(GETFIELD, node.name, NEW_FIELD, "L" + MAP + ";"));
        code.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Thread", "currentThread", "()Ljava/lang/Thread;", false));
        code.add(new VarInsnNode(ALOAD, 1));
        code.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "put",
                "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        code.add(new InsnNode(POP));
        code.add(done);
        code.add(new FrameNode(F_APPEND, 1, new Object[] {CONTEXT}, 0, null));
        code.add(new VarInsnNode(ALOAD, 1));
        code.add(new InsnNode(ARETURN));
        enter.instructions = code;
        enter.localVariables = null;
        enter.maxStack = 3;
        enter.maxLocals = 2;

        node.fields.removeIf(f -> f.name.equals(OLD_FIELD));
        node.fields.add(new FieldNode(ACC_PRIVATE | ACC_FINAL, NEW_FIELD, "L" + MAP + ";",
                "L" + MAP + "<Ljava/lang/Thread;L" + CONTEXT + ";>;", null));
        return true;
    }

    /** Suppliers.memoize(supplier) -> supplier: a Guava Supplier is a java.util.function.Supplier too. */
    private static boolean zeroCore(ClassNode node) {
        MethodNode splitter = method(node, "splitter", "()Ljava/util/function/Supplier;");
        AbstractInsnNode result = splitter.instructions.getLast();
        if (result.getOpcode() != ARETURN) result = previous(result);
        AbstractInsnNode memoize = previous(result);
        if (memoize instanceof InvokeDynamicInsnNode) return false;
        require(memoize instanceof MethodInsnNode m && m.owner.equals("com/google/common/base/Suppliers")
                && m.name.equals("memoize") && previous(memoize) instanceof InvokeDynamicInsnNode,
                "unexpected code in " + splitter.name);
        splitter.instructions.remove(memoize);
        return true;
    }

    private static boolean patch(ClassNode node) {
        return switch (node.name) {
            case FACTORY -> rhino(node);
            case ZEROCORE -> zeroCore(node);
            default -> throw new Mismatch("unknown class");
        };
    }

    public static void main(String[] args) throws Exception {
        ClassNode node = new ClassNode();
        new ClassReader(Files.readAllBytes(Path.of(args[1]))).accept(node, 0);
        boolean changed;
        try {
            changed = patch(node);
        } catch (Mismatch e) {
            System.err.println("MISMATCH " + node.name + ": " + e.getMessage());
            System.exit(2);
            return;
        }
        if (!changed) {
            System.out.println("ALREADY_PATCHED " + node.name);
            return;
        }
        if (args[0].equals("check")) {
            System.out.println("UNPATCHED " + node.name);
            System.exit(1);
        }
        ClassWriter writer = new ClassWriter(0);
        node.accept(writer);
        Files.write(Path.of(args[2]), writer.toByteArray());
        System.out.println("PATCHED " + node.name);
    }
}
"""


def find_java_bin(tool: str) -> str:
    java_home = os.environ.get("JAVA_HOME")
    if java_home:
        candidate = Path(java_home) / "bin" / (f"{tool}.exe" if os.name == "nt" else tool)
        if candidate.is_file():
            return str(candidate)
    found = shutil.which(tool)
    if not found:
        raise RuntimeError(f"Could not locate {tool} (set JAVA_HOME to a JDK 21 or newer)")
    return found


def find_asm_jars(explicit_dir: str | None) -> list[Path]:
    gradle_home = Path(os.environ.get("GRADLE_USER_HOME", str(Path.home() / ".gradle")))
    roots = [Path(d) for d in (explicit_dir, os.environ.get("ASM_LIB_DIR")) if d]
    roots.append(gradle_home / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm")
    roots.append(Path.home() / ".m2" / "repository" / "org" / "ow2" / "asm")
    for root in roots:
        # Both jars from one root and one version: mixing ASM versions fails at runtime.
        for core in sorted(root.rglob("asm-9.*.jar"), reverse=True):
            tree = next(iter(root.rglob(core.name.replace("asm-", "asm-tree-", 1))), None)
            if tree:
                return [core, tree]
    raise RuntimeError("Could not locate asm-9.*.jar with its asm-tree jar; set --asm-dir or ASM_LIB_DIR")


def rewrite_jar(jar_path: Path, replacements: dict[str, bytes]) -> None:
    """Replace the given entries and keep every other entry's data, order, date and compression."""
    fd, tmp_name = tempfile.mkstemp(prefix=jar_path.name + ".", suffix=".tmp", dir=jar_path.parent)
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        with zipfile.ZipFile(jar_path) as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            for info in zin.infolist():
                data = replacements.get(info.filename)
                out = zipfile.ZipInfo(info.filename, info.date_time if data is None else FIXED_ZIP_TIME)
                out.compress_type = info.compress_type
                out.external_attr = info.external_attr
                out.create_system = info.create_system
                zout.writestr(out, zin.read(info) if data is None else data)
        with zipfile.ZipFile(tmp_path) as check:
            bad = check.testzip()
            if bad is not None:
                raise RuntimeError(f"Corrupt ZIP entry after rewrite: {bad}")
        os.replace(tmp_path, jar_path)
    finally:
        tmp_path.unlink(missing_ok=True)


def run(target: str, jar_path: Path, check_only: bool, asm_dir: str | None) -> int:
    entry = f"{TARGETS[target]}.class"
    try:
        with zipfile.ZipFile(jar_path) as jar:
            original = jar.read(entry)
    except KeyError as error:
        print(f"ERROR: {jar_path}: {error}", file=sys.stderr)
        return 2
    javac, java = find_java_bin("javac"), find_java_bin("java")
    asm = os.pathsep.join(str(p) for p in find_asm_jars(asm_dir))
    with tempfile.TemporaryDirectory(prefix="patch_old_registries_") as tmp_name:
        tmp = Path(tmp_name)
        source = tmp / "PatchOldWorldRegistries.java"
        source.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8", newline="\n")
        if subprocess.run([javac, "-cp", asm, "-d", str(tmp), str(source)]).returncode != 0:
            return 1
        before, after = tmp / "before.class", tmp / "after.class"
        before.write_bytes(original)
        code = subprocess.run([java, "-cp", os.pathsep.join((asm, str(tmp))), "PatchOldWorldRegistries",
                               "check" if check_only else "patch", str(before), str(after)]).returncode
        if code == 0 and after.is_file():
            rewrite_jar(jar_path, {entry: after.read_bytes()})
        return code


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Stop two mods from keeping the registries of old worlds.")
    parser.add_argument("--target", required=True, choices=sorted(TARGETS), help="Which jar --jar is")
    parser.add_argument("--jar", required=True, type=Path, help="Path to the mod jar")
    parser.add_argument("--check", action="store_true", help="Only report: 0=patched, 1=unpatched, 2=mismatch")
    parser.add_argument("--asm-dir", help="Directory with the OW2 ASM 9.x jars (asm and asm-tree)")
    args = parser.parse_args(argv)
    if not args.jar.is_file():
        print(f"ERROR: JAR not found: {args.jar}", file=sys.stderr)
        return 1
    return run(args.target, args.jar, args.check, args.asm_dir)


if __name__ == "__main__":
    raise SystemExit(main())
