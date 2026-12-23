#!/usr/bin/env python3
"""Deterministic ASM bytecode patcher: deduplicate KubeJS plugin discovery on multi-mod JARs.

Root cause (v5 fused 130-JAR client & 120-JAR server boot):
  `KubeJS.<init>` maps every `IModInfo` from `ModList.get().getMods()` to its owning
  `IModFile` and passes the resulting `List<IModFile>` (containing N duplicate copies
  of every N-mod suite JAR) to `KubeJSPlugins.load(List<IModFile>, boolean)`.
  `KubeJSPlugins.load` iterates that list without deduplicating, reading
  `kubejs.plugins.txt`, `kubejs.classfilter.txt`, and `ModResourceBindings` N times
  per suite JAR (e.g. 46x for Create-Suite, 24x for FarmersDelight-Suite, 3x for
  KubeJS-Suite), causing `BuiltinKubeJSPlugin.registerTypeWrappers` to crash with:
    `java.lang.IllegalArgumentException: Wrapper for class
     dev.latvian.mods.kubejs.util.registrypredicate.RegistryPredicate already exists!`

Fix (idempotent, deterministic, COMPUTE_MAXS + explicit FrameNodes only):
  Patches `dev/latvian/mods/kubejs/plugin/KubeJSPlugins.class`:
  1. Adds `private static List oalgo$dedupModFiles(List)` using `LinkedHashSet` to
     preserve exact order while deduplicating repeated `IModFile` references, and
     invokes it at entry to `KubeJSPlugins.load(List, boolean)` before `.iterator()`.
  2. Adds `private static boolean oalgo$isAlreadyLoaded(Class)` scanning `LIST` and
     guards `lambda$loadFromFile$3(String, Class)` against duplicate plugin class
     instantiation across distinct JARs.

Usage:
  python -B port/tools/patch_swarm_v21_kubejs_plugins_dedup_26_4.py --check <jar_or_dir>
  python -B port/tools/patch_swarm_v21_kubejs_plugins_dedup_26_4.py --apply <jar_or_dir>

Exit codes: 0 up-to-date/applied, 1 pending (--check), 2 error / invalid target.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import re
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

TARGET_CLASS = "dev/latvian/mods/kubejs/plugin/KubeJSPlugins.class"
ENTRY_TIME = (2026, 4, 1, 0, 0, 0)
DEFLATE_LEVEL = 6
SIG_RE = re.compile(r"^META-INF/[^/]+\.(?:SF|RSA|DSA|EC)$", re.IGNORECASE)

JAVA_SRC = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchKubeJSPluginsDedup {
    static final String OWNER = "dev/latvian/mods/kubejs/plugin/KubeJSPlugins";
    static final String DEDUP_METHOD = "oalgo$dedupModFiles";
    static final String DEDUP_DESC = "(Ljava/util/List;)Ljava/util/List;";
    static final String LOADED_METHOD = "oalgo$isAlreadyLoaded";
    static final String LOADED_DESC = "(Ljava/lang/Class;)Z";

    static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return true;
        }
        return false;
    }

    static MethodNode requireMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        }
        throw new IllegalStateException("Missing expected method " + name + desc + " in " + cn.name);
    }

    static boolean hasStaticCall(MethodNode mn, String owner, String name, String desc) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m
                    && m.getOpcode() == Opcodes.INVOKESTATIC
                    && m.owner.equals(owner)
                    && m.name.equals(name)
                    && m.desc.equals(desc)) {
                return true;
            }
        }
        return false;
    }

    static boolean isPatched(ClassNode cn) {
        MethodNode load = requireMethod(cn, "load", "(Ljava/util/List;Z)V");
        MethodNode lam3 = requireMethod(cn, "lambda$loadFromFile$3", "(Ljava/lang/String;Ljava/lang/Class;)V");
        return hasMethod(cn, DEDUP_METHOD, DEDUP_DESC)
                && hasMethod(cn, LOADED_METHOD, LOADED_DESC)
                && hasStaticCall(load, OWNER, DEDUP_METHOD, DEDUP_DESC)
                && hasStaticCall(lam3, OWNER, LOADED_METHOD, LOADED_DESC);
    }

    static MethodNode buildDedupMethod() {
        MethodNode m = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                DEDUP_METHOD,
                DEDUP_DESC,
                null,
                null);
        InsnList il = m.instructions;
        LabelNode lRet = new LabelNode();

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPLE, lRet));

        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/LinkedHashSet"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/LinkedHashSet", "<init>", "(Ljava/util/Collection;)V", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(Ljava/util/Collection;)V", false));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lRet);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.ARETURN));
        return m;
    }

    static MethodNode buildIsAlreadyLoadedMethod() {
        MethodNode m = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                LOADED_METHOD,
                LOADED_DESC,
                null,
                null);
        InsnList il = m.instructions;
        LabelNode lNotNull = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lNext = new LabelNode();
        LabelNode lFalse = new LabelNode();

        // if (cls == null) return true;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lNotNull));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));

        // int i = 0; int n = LIST.size();
        il.add(lNotNull);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 1));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, OWNER, "LIST", "Ljava/util/List;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        il.add(new VarInsnNode(Opcodes.ISTORE, 2));

        // while (i < n)
        il.add(lLoop);
        il.add(new FrameNode(Opcodes.F_APPEND, 2, new Object[]{Opcodes.INTEGER, Opcodes.INTEGER}, 0, null));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lFalse));

        // Object p = LIST.get(i);
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, OWNER, "LIST", "Ljava/util/List;"));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lNext));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Object", "getClass", "()Ljava/lang/Class;", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lNext));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));

        // i++;
        il.add(lNext);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new IincInsnNode(1, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        // return false;
        il.add(lFalse);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));
        return m;
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inPath = Paths.get(args[1]);
        byte[] raw = Files.readAllBytes(inPath);

        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);
        if (!OWNER.equals(cn.name)) {
            throw new IllegalStateException("Unexpected class: " + cn.name);
        }

        boolean patched = isPatched(cn);
        if ("check".equals(mode)) {
            System.out.println(patched ? "PATCHED" : "PENDING");
            System.exit(patched ? 0 : 1);
        }
        if (!"apply".equals(mode)) {
            throw new IllegalArgumentException("Unknown mode: " + mode);
        }
        if (patched) {
            Files.write(Paths.get(args[2]), raw);
            System.out.println("UNCHANGED");
            return;
        }

        // Verify strict unpatched preconditions
        if (hasMethod(cn, DEDUP_METHOD, DEDUP_DESC) || hasMethod(cn, LOADED_METHOD, LOADED_DESC)) {
            throw new IllegalStateException("Partial patch state detected in " + cn.name);
        }

        // 1. Patch load(List, boolean): insert invokestatic oalgo$dedupModFiles right before List.iterator()
        MethodNode load = requireMethod(cn, "load", "(Ljava/util/List;Z)V");
        AbstractInsnNode iterCall = null;
        for (AbstractInsnNode n = load.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m
                    && m.getOpcode() == Opcodes.INVOKEINTERFACE
                    && "java/util/List".equals(m.owner)
                    && "iterator".equals(m.name)
                    && "()Ljava/util/Iterator;".equals(m.desc)) {
                iterCall = n;
                break;
            }
        }
        if (iterCall == null) {
            throw new IllegalStateException("Missing List.iterator() call in KubeJSPlugins.load");
        }
        load.instructions.insertBefore(
                iterCall,
                new MethodInsnNode(Opcodes.INVOKESTATIC, OWNER, DEDUP_METHOD, DEDUP_DESC, false));

        // 2. Patch lambda$loadFromFile$3(String, Class): guard at entry before try block
        MethodNode lam3 = requireMethod(cn, "lambda$loadFromFile$3", "(Ljava/lang/String;Ljava/lang/Class;)V");
        AbstractInsnNode firstInsn = lam3.instructions.getFirst();
        if (firstInsn == null) {
            throw new IllegalStateException("Empty lambda$loadFromFile$3");
        }
        LabelNode lCont = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 1));
        guard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OWNER, LOADED_METHOD, LOADED_DESC, false));
        guard.add(new JumpInsnNode(Opcodes.IFEQ, lCont));
        guard.add(new InsnNode(Opcodes.RETURN));
        guard.add(lCont);
        guard.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        lam3.instructions.insertBefore(firstInsn, guard);

        // 3. Add helper methods
        cn.methods.add(buildDedupMethod());
        cn.methods.add(buildIsAlreadyLoadedMethod());

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();

        // Strict CheckClassAdapter structural + bytecode verification
        ClassNode verifyCn = new ClassNode();
        new ClassReader(out).accept(new CheckClassAdapter(verifyCn, true), 0);
        if (!isPatched(verifyCn)) {
            throw new IllegalStateException("Post-patch verification failed");
        }

        Files.write(Paths.get(args[2]), out);
        System.out.println("APPLIED");
    }
}
"""


def find_jdk_tool(name: str) -> str:
    candidates = [
        Path(r"C:\oalgocraft\_build\jdk25\bin") / f"{name}.exe",
        Path(os.environ.get("JAVA_HOME", "")) / "bin" / f"{name}.exe",
    ]
    for p in candidates:
        if p.is_file():
            return str(p)
    return name


def find_asm_classpath() -> str:
    roots = [
        Path(r"C:\oalgocraft\_build\gradle-9.4.1\lib"),
        Path(os.environ.get("GRADLE_USER_HOME", "")) / "caches" if os.environ.get("GRADLE_USER_HOME") else Path(),
        Path.home() / ".gradle" / "caches",
    ]
    needed = ("asm-9.", "asm-tree-9.", "asm-commons-9.", "asm-util-9.", "asm-analysis-9.")
    found: dict[str, str] = {}
    for root in roots:
        if not root or not root.is_dir():
            continue
        for p in root.rglob("asm-*.jar"):
            nm = p.name
            for pref in needed:
                if nm.startswith(pref) and pref not in found:
                    found[pref] = str(p)
        if len(found) == len(needed):
            break
    if "asm-9." not in found or "asm-tree-9." not in found or "asm-util-9." not in found:
        raise RuntimeError(f"Missing OW2 ASM 9.x jars (found: {sorted(found.keys())})")
    return os.pathsep.join(found[k] for k in sorted(found))


def resolve_jar(target: Path) -> Path:
    if target.is_file():
        return target
    if target.is_dir():
        for name in ("KubeJS-Suite-26.4.jar", "kubejs-neoforge-26.4-8.0.6.jar"):
            p = target / name
            if p.is_file():
                return p
        raise FileNotFoundError(f"No KubeJS-Suite or kubejs jar found in {target}")
    raise FileNotFoundError(f"Target not found: {target}")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            chunk = f.read(1 << 20)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def rewrite_jar_deterministically(jar_path: Path, patched_class_bytes: bytes) -> None:
    entries: dict[str, bytes] = {}
    with zipfile.ZipFile(jar_path, "r") as zf:
        for info in zf.infolist():
            name = info.filename
            if name.endswith("/") or SIG_RE.match(name):
                continue
            entries[name] = patched_class_bytes if name == TARGET_CLASS else zf.read(name)

    tmp_path = jar_path.with_suffix(jar_path.suffix + ".tmp")
    with zipfile.ZipFile(tmp_path, "w") as out_zf:
        for name in sorted(entries):
            data = entries[name]
            zi = zipfile.ZipInfo(name, date_time=ENTRY_TIME)
            if name.endswith(".jar"):
                zi.compress_type = zipfile.ZIP_STORED
                out_zf.writestr(zi, data)
            else:
                zi.compress_type = zipfile.ZIP_DEFLATED
                out_zf.writestr(zi, data, compresslevel=DEFLATE_LEVEL)
    os.replace(tmp_path, jar_path)


def main() -> int:
    parser = argparse.ArgumentParser(description="Deduplicate KubeJSPlugins.load on multi-mod JARs (MC 26.4).")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Check whether patch is applied (0=applied, 1=pending)")
    mode.add_argument("--apply", action="store_true", help="Apply patch deterministically in-place")
    parser.add_argument("target", type=Path, help="Path to KubeJS-Suite-26.4.jar (or directory containing it)")
    args = parser.parse_args()

    try:
        jar_path = resolve_jar(args.target)
        with zipfile.ZipFile(jar_path, "r") as zf:
            if TARGET_CLASS not in zf.namelist():
                print(f"ERROR: {TARGET_CLASS} not found in {jar_path}", file=sys.stderr)
                return 2
            orig_bytes = zf.read(TARGET_CLASS)

        javac = find_jdk_tool("javac")
        java = find_jdk_tool("java")
        asm_cp = find_asm_classpath()

        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            src = tdp / "PatchKubeJSPluginsDedup.java"
            src.write_text(JAVA_SRC, encoding="utf-8", newline="\n")
            c = subprocess.run([javac, "-cp", asm_cp, "-d", str(tdp), str(src)], capture_output=True, text=True)
            if c.returncode != 0:
                print(f"ERROR: javac failed:\n{c.stderr}", file=sys.stderr)
                return 2

            in_cls = tdp / "in.class"
            out_cls = tdp / "out.class"
            in_cls.write_bytes(orig_bytes)

            run_cp = f"{tdp}{os.pathsep}{asm_cp}"
            sub_mode = "check" if args.check else "apply"
            cmd = [java, "-Xverify:all", "-cp", run_cp, "PatchKubeJSPluginsDedup", sub_mode, str(in_cls)]
            if args.apply:
                cmd.append(str(out_cls))
            r = subprocess.run(cmd, capture_output=True, text=True)
            if args.check:
                if r.returncode in (0, 1):
                    print(f"{jar_path.name}: {r.stdout.strip()}")
                    return r.returncode
                print(f"ERROR: check failed:\n{r.stderr}", file=sys.stderr)
                return 2

            if r.returncode != 0:
                print(f"ERROR: apply failed:\n{r.stderr}", file=sys.stderr)
                return 2

            status = r.stdout.strip()
            if status == "APPLIED":
                rewrite_jar_deterministically(jar_path, out_cls.read_bytes())
            print(
                f"{jar_path.name}: {status} "
                f"(size={jar_path.stat().st_size} sha256={sha256_file(jar_path)})"
            )
            return 0
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
