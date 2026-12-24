#!/usr/bin/env python3
"""Eliminate per-call MethodHandles.lookup().unreflect().bindTo().invokeWithArguments() overhead in SharedLibs-Suite.

Targets in SharedLibs-Suite-26.4.jar:
  1. dev/architectury/event/EventFactory#invokeMethod(Object, Method, Object[])
     (84.8 MB alloc in techlab.jfr — called on every Architectury event dispatch)
  2. com/blackgear/platform/core/util/event/Event#invokeFast(Object, Method, Object[])
     (identical uncached lookup/unreflect/bindTo/invokeWithArguments anti-pattern on
      every CommonLoaderPipelines#onServerPreTick / TickEvents dispatch)
  3. com/endertech/minecraft/forge/compat/CuriosAPI (#findCurios, #getCuriosInventory,
     #getEquippedCurios, #getAllSlots)
     (replaces per-call Method.invoke with cached pre-adapted MethodHandle dispatch)

Injects com/oalgocraft/sharedlibs/OalgoFastMethodDispatch (compiled cleanly with javac --release 21)
using a lock-free ConcurrentHashMap<Method, MethodHandle> cache of pre-adapted MethodHandles
invoked via invokeExact(Object, Object[]) with zero per-call Lookup/unreflect/bindTo/varargs allocations.

Uses OW2 ASM 9.x ClassReader.accept(cn, 0) + ClassWriter.COMPUTE_MAXS (never COMPUTE_FRAMES).
Deterministic, idempotent, preserves ZIP_STORED on META-INF/jarjar/*.jar entries.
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

HELPER_ENTRY = "com/oalgocraft/sharedlibs/OalgoFastMethodDispatch.class"
TARGET_ARCHITECTURY = "dev/architectury/event/EventFactory.class"
TARGET_BLACKGEAR = "com/blackgear/platform/core/util/event/Event.class"
TARGET_CURIOS = "com/endertech/minecraft/forge/compat/CuriosAPI.class"

DISPATCH_JAVA = r"""
package com.oalgocraft.sharedlibs;

import java.lang.invoke.MethodHandle;
import java.lang.invoke.MethodHandles;
import java.lang.invoke.MethodType;
import java.lang.reflect.InvocationTargetException;
import java.lang.reflect.Method;
import java.lang.reflect.Modifier;
import java.util.concurrent.ConcurrentHashMap;

public final class OalgoFastMethodDispatch {
    private static final MethodType INVOKER_TYPE =
            MethodType.methodType(Object.class, Object.class, Object[].class);
    private static final ConcurrentHashMap<Method, MethodHandle> CACHE =
            new ConcurrentHashMap<>(64);

    private OalgoFastMethodDispatch() {}

    public static Object invokeInstance(Object target, Method method, Object[] args) throws Throwable {
        MethodHandle mh = CACHE.get(method);
        if (mh == null) {
            mh = resolveAndCache(method);
        }
        return mh.invokeExact(target, args);
    }

    public static Object invokeReflective(Method method, Object target, Object[] args)
            throws IllegalAccessException, InvocationTargetException {
        try {
            MethodHandle mh = CACHE.get(method);
            if (mh == null) {
                mh = resolveAndCache(method);
            }
            return mh.invokeExact(target, args);
        } catch (IllegalAccessException | InvocationTargetException e) {
            throw e;
        } catch (Error e) {
            throw e;
        } catch (Throwable t) {
            throw new InvocationTargetException(t);
        }
    }

    private static MethodHandle resolveAndCache(Method method) throws IllegalAccessException {
        MethodHandles.Lookup lookup = MethodHandles.lookup();
        MethodHandle mh;
        try {
            mh = lookup.unreflect(method);
        } catch (IllegalAccessException e) {
            method.setAccessible(true);
            mh = lookup.unreflect(method);
        }
        int paramCount = method.getParameterCount();
        boolean isStatic = Modifier.isStatic(method.getModifiers());
        if (isStatic) {
            if (paramCount == 0) {
                mh = mh.asType(MethodType.methodType(Object.class));
                mh = MethodHandles.dropArguments(mh, 0, Object.class, Object[].class);
            } else {
                mh = mh.asFixedArity().asSpreader(Object[].class, paramCount);
                mh = mh.asType(MethodType.methodType(Object.class, Object[].class));
                mh = MethodHandles.dropArguments(mh, 0, Object.class);
            }
        } else {
            if (paramCount == 0) {
                mh = mh.asType(MethodType.methodType(Object.class, Object.class));
                mh = MethodHandles.dropArguments(mh, 1, Object[].class);
            } else {
                mh = mh.asFixedArity().asSpreader(Object[].class, paramCount);
                mh = mh.asType(INVOKER_TYPE);
            }
        }
        MethodHandle prev = CACHE.putIfAbsent(method, mh);
        return prev != null ? prev : mh;
    }
}
"""

PATCHER_JAVA = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;

public class SharedLibsDispatchPatcher {
    private static final String DISPATCH_OWNER = "com/oalgocraft/sharedlibs/OalgoFastMethodDispatch";
    private static final String INVOKE_DESC = "(Ljava/lang/Object;Ljava/lang/reflect/Method;[Ljava/lang/Object;)Ljava/lang/Object;";
    private static final String REFL_DESC = "(Ljava/lang/reflect/Method;Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;";
    private static final String MARKER_EVENT = "oalgo$fastEventDispatch";
    private static final String MARKER_CURIOS = "oalgo$fastCuriosDispatch";
    private static final Set<String> CURIOS_METHODS = Set.of(
        "findCurios", "getCuriosInventory", "getEquippedCurios", "getAllSlots"
    );

    private static boolean hasMarker(ClassNode cn, String marker) {
        if (cn.fields == null) return false;
        for (FieldNode fn : cn.fields) {
            if (marker.equals(fn.name)) return true;
        }
        return false;
    }

    private static void addMarker(ClassNode cn, String marker) {
        if (!hasMarker(cn, marker)) {
            cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
                marker, "Z", null, 1));
        }
    }

    private static boolean isPatchedEventMethod(MethodNode mn) {
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && DISPATCH_OWNER.equals(mi.owner)
                    && "invokeInstance".equals(mi.name)
                    && INVOKE_DESC.equals(mi.desc)) {
                return true;
            }
        }
        return false;
    }

    private static boolean patchEventMethod(ClassNode cn, String methodName) {
        MethodNode target = null;
        for (MethodNode mn : cn.methods) {
            if (methodName.equals(mn.name) && INVOKE_DESC.equals(mn.desc)) {
                target = mn;
                break;
            }
        }
        if (target == null) {
            throw new IllegalStateException("Missing method " + cn.name + "#" + methodName + INVOKE_DESC);
        }
        if (isPatchedEventMethod(target) && hasMarker(cn, MARKER_EVENT)) {
            return false;
        }
        target.instructions.clear();
        if (target.tryCatchBlocks != null) target.tryCatchBlocks.clear();
        if (target.localVariables != null) target.localVariables.clear();
        target.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        target.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        target.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        target.instructions.add(new MethodInsnNode(
            Opcodes.INVOKESTATIC, DISPATCH_OWNER, "invokeInstance", INVOKE_DESC, false));
        target.instructions.add(new InsnNode(Opcodes.ARETURN));
        addMarker(cn, MARKER_EVENT);
        return true;
    }

    private static boolean checkCuriosPatched(ClassNode cn) {
        if (!hasMarker(cn, MARKER_CURIOS)) return false;
        int fastCalls = 0;
        for (MethodNode mn : cn.methods) {
            if (!CURIOS_METHODS.contains(mn.name)) continue;
            for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn instanceof MethodInsnNode mi) {
                    if (mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                            && "java/lang/reflect/Method".equals(mi.owner)
                            && "invoke".equals(mi.name)
                            && "(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;".equals(mi.desc)) {
                        return false;
                    }
                    if (mi.getOpcode() == Opcodes.INVOKESTATIC
                            && DISPATCH_OWNER.equals(mi.owner)
                            && "invokeReflective".equals(mi.name)
                            && REFL_DESC.equals(mi.desc)) {
                        fastCalls++;
                    }
                }
            }
        }
        return fastCalls >= 7;
    }

    private static boolean patchCurios(ClassNode cn) {
        if (checkCuriosPatched(cn)) return false;
        int replaced = 0;
        for (MethodNode mn : cn.methods) {
            if (!CURIOS_METHODS.contains(mn.name)) continue;
            for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn instanceof MethodInsnNode mi
                        && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                        && "java/lang/reflect/Method".equals(mi.owner)
                        && "invoke".equals(mi.name)
                        && "(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;".equals(mi.desc)) {
                    mi.setOpcode(Opcodes.INVOKESTATIC);
                    mi.owner = DISPATCH_OWNER;
                    mi.name = "invokeReflective";
                    mi.desc = REFL_DESC;
                    mi.itf = false;
                    replaced++;
                }
            }
        }
        if (replaced == 0) {
            throw new IllegalStateException("No Method.invoke sites found in CuriosAPI");
        }
        addMarker(cn, MARKER_CURIOS);
        return true;
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0]; // "check" or "apply"
        String kind = args[1]; // "architectury", "blackgear", "curios"
        Path inPath = Path.of(args[2]);
        Path outPath = args.length > 3 ? Path.of(args[3]) : inPath;

        byte[] raw = Files.readAllBytes(inPath);
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        if ("check".equals(mode)) {
            boolean ok;
            if ("architectury".equals(kind)) {
                ok = hasMarker(cn, MARKER_EVENT) && cn.methods.stream()
                    .anyMatch(m -> "invokeMethod".equals(m.name) && INVOKE_DESC.equals(m.desc) && isPatchedEventMethod(m));
            } else if ("blackgear".equals(kind)) {
                ok = hasMarker(cn, MARKER_EVENT) && cn.methods.stream()
                    .anyMatch(m -> "invokeFast".equals(m.name) && INVOKE_DESC.equals(m.desc) && isPatchedEventMethod(m));
            } else if ("curios".equals(kind)) {
                ok = checkCuriosPatched(cn);
            } else {
                throw new IllegalArgumentException("Unknown kind: " + kind);
            }
            System.exit(ok ? 0 : 1);
            return;
        }

        boolean changed;
        if ("architectury".equals(kind)) {
            changed = patchEventMethod(cn, "invokeMethod");
        } else if ("blackgear".equals(kind)) {
            changed = patchEventMethod(cn, "invokeFast");
        } else if ("curios".equals(kind)) {
            changed = patchCurios(cn);
        } else {
            throw new IllegalArgumentException("Unknown kind: " + kind);
        }

        if (!changed) {
            if (!inPath.equals(outPath)) Files.write(outPath, raw);
            System.exit(0);
            return;
        }

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Files.write(outPath, cw.toByteArray());
    }
}
"""


def find_jdk_tool(name: str) -> str:
    java_home = os.environ.get("JAVA_HOME")
    candidates: list[Path] = []
    if java_home:
        candidates.append(Path(java_home) / "bin" / name)
        candidates.append(Path(java_home) / "bin" / f"{name}.exe")
    for p in candidates:
        if p.is_file():
            return str(p)
    found = shutil.which(name)
    if found:
        return found
    raise FileNotFoundError(f"Could not locate JDK tool: {name}")


def find_asm_classpath() -> str:
    roots = [
        Path(os.environ.get("GRADLE_USER_HOME", Path.home() / ".gradle")) / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm",
    ]
    asm_jar = None
    tree_jar = None
    for root in roots:
        if not root.is_dir():
            continue
        for p in sorted(root.rglob("asm-9.*.jar"), reverse=True):
            if "-sources" not in p.name and "-javadoc" not in p.name and "tree" not in p.name and "commons" not in p.name and "util" not in p.name and "analysis" not in p.name:
                asm_jar = p
                break
        for p in sorted(root.rglob("asm-tree-9.*.jar"), reverse=True):
            if "-sources" not in p.name and "-javadoc" not in p.name:
                tree_jar = p
                break
    if not asm_jar or not tree_jar:
        raise FileNotFoundError("Could not locate OW2 ASM 9.x jars (asm + asm-tree) in Gradle cache")
    return f"{asm_jar}{os.pathsep}{tree_jar}"


def compile_helpers(work: Path, asm_cp: str) -> tuple[Path, bytes]:
    javac = find_jdk_tool("javac")
    # 1. Compile OalgoFastMethodDispatch.java cleanly with --release 21
    dispatch_dir = work / "dispatch_src" / "com" / "oalgocraft" / "sharedlibs"
    dispatch_dir.mkdir(parents=True, exist_ok=True)
    dispatch_java = dispatch_dir / "OalgoFastMethodDispatch.java"
    dispatch_java.write_text(DISPATCH_JAVA.lstrip(), encoding="utf-8")
    dispatch_out = work / "dispatch_out"
    dispatch_out.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [javac, "--release", "21", "-g:lines,source", "-d", str(dispatch_out), str(dispatch_java)],
        check=True,
    )
    helper_bytes = (dispatch_out / HELPER_ENTRY).read_bytes()

    # 2. Compile SharedLibsDispatchPatcher.java
    patcher_java = work / "SharedLibsDispatchPatcher.java"
    patcher_java.write_text(PATCHER_JAVA.lstrip(), encoding="utf-8")
    subprocess.run(
        [javac, "-cp", asm_cp, "-d", str(work), str(patcher_java)],
        check=True,
    )
    return work, helper_bytes


def run_patcher(java_bin: str, cp: str, mode: str, kind: str, in_path: Path, out_path: Path | None = None) -> int:
    cmd = [java_bin, "-cp", cp, "SharedLibsDispatchPatcher", mode, kind, str(in_path)]
    if out_path is not None:
        cmd.append(str(out_path))
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode not in (0, 1):
        sys.stderr.write(res.stdout + res.stderr)
        raise RuntimeError(f"Patcher failed ({mode}/{kind}) rc={res.returncode}")
    return res.returncode


def check_or_apply(jar_path: Path, apply_mode: bool) -> int:
    if not jar_path.is_file():
        print(f"ERROR: JAR not found: {jar_path}", file=sys.stderr)
        return 2

    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        missing = [t for t in (TARGET_ARCHITECTURY, TARGET_BLACKGEAR, TARGET_CURIOS) if t not in names]
        if missing:
            print(f"ERROR: Not a valid SharedLibs-Suite JAR; missing: {missing}", file=sys.stderr)
            return 2

    java_bin = find_jdk_tool("java")
    asm_cp = find_asm_classpath()

    with tempfile.TemporaryDirectory(prefix="oalgo_sharedlibs_patch_") as tmp:
        work = Path(tmp)
        _, helper_bytes = compile_helpers(work, asm_cp)
        cp = f"{work}{os.pathsep}{asm_cp}"

        targets = [
            ("architectury", TARGET_ARCHITECTURY),
            ("blackgear", TARGET_BLACKGEAR),
            ("curios", TARGET_CURIOS),
        ]

        with zipfile.ZipFile(jar_path, "r") as zf:
            has_helper = HELPER_ENTRY in zf.namelist()
            helper_matches = has_helper and (zf.read(HELPER_ENTRY) == helper_bytes)
            extracted: dict[str, Path] = {}
            for kind, entry in targets:
                p = work / f"{kind}.class"
                p.write_bytes(zf.read(entry))
                extracted[kind] = p

        all_ok = helper_matches
        for kind, _ in targets:
            rc = run_patcher(java_bin, cp, "check", kind, extracted[kind])
            if rc != 0:
                all_ok = False

        if not apply_mode:
            print("PATCHED" if all_ok else "UNPATCHED")
            return 0 if all_ok else 1

        if all_ok:
            print("ALREADY_PATCHED")
            return 0

        patched_bytes: dict[str, bytes] = {HELPER_ENTRY: helper_bytes}
        for kind, entry in targets:
            out_p = work / f"{kind}.patched.class"
            rc = run_patcher(java_bin, cp, "apply", kind, extracted[kind], out_p)
            if rc != 0:
                print(f"ERROR: apply failed for {kind}", file=sys.stderr)
                return 2
            patched_bytes[entry] = out_p.read_bytes()

        tmp_jar = jar_path.with_suffix(".jar.tmp")
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_jar, "w") as zout:
            written_helper = False
            for info in zin.infolist():
                data = zin.read(info.filename)
                if info.filename in patched_bytes:
                    data = patched_bytes[info.filename]
                    if info.filename == HELPER_ENTRY:
                        written_helper = True
                new_info = zipfile.ZipInfo(info.filename, date_time=(2026, 1, 1, 0, 0, 0))
                is_jij = info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar")
                new_info.compress_type = zipfile.ZIP_STORED if (is_jij or info.compress_type == zipfile.ZIP_STORED) else zipfile.ZIP_DEFLATED
                new_info.external_attr = info.external_attr
                zout.writestr(new_info, data)
            if not written_helper:
                h_info = zipfile.ZipInfo(HELPER_ENTRY, date_time=(2026, 1, 1, 0, 0, 0))
                h_info.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(h_info, helper_bytes)

        os.replace(tmp_jar, jar_path)
        print("APPLIED")
        return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true", help="Exit 0 if patched, 1 if unpatched, 2 on error")
    g.add_argument("--apply", action="store_true", help="Apply patch idempotently in place")
    p.add_argument("jar", type=Path, help="Path to SharedLibs-Suite-26.4.jar")
    ns = p.parse_args(argv)
    return check_or_apply(ns.jar, apply_mode=ns.apply)


if __name__ == "__main__":
    sys.exit(main())
