#!/usr/bin/env python3
"""Hoist per-call regex compilation and cache MethodHandle reflection in ETF-EMF-Suite-26.4.jar.

Targets (Wave C1):
  1. Injects traben/entity_texture_features/OalgoEtfFast (compiled with javac --release 21):
     - Lock-free ConcurrentHashMap<String, Pattern> cache for String.replaceAll, String.replaceFirst,
       String.matches, String.split (preserving JDK 1-char non-meta fast path), and Pattern.compile(String).
     - Lock-free ConcurrentHashMap<Method, MethodHandle> cache for Method.invoke via invokeExact.
  2. Rewrites all 1-for-1 regex callsites (~96 sites across 62 methods incl. ProfessionProperty#testEntityInternal,
     FloatRangeFromStringArrayProperty#getRangeTesterFromString, StringArrayOrRegexProperty,
     SimpleIntegerArrayProperty) and Method.invoke callsites across traben/entity_texture_features/**
     and traben/entity_model_features/**.

Uses OW2 ASM 9.x ClassReader.accept(cn, 0) + ClassWriter.COMPUTE_MAXS (zero StackMapTable changes).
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

HELPER_ENTRY = "traben/entity_texture_features/OalgoEtfFast.class"

HELPER_JAVA = r"""
package traben.entity_texture_features;

import java.lang.invoke.MethodHandle;
import java.lang.invoke.MethodHandles;
import java.lang.invoke.MethodType;
import java.lang.reflect.InvocationTargetException;
import java.lang.reflect.Method;
import java.lang.reflect.Modifier;
import java.util.concurrent.ConcurrentHashMap;
import java.util.regex.Pattern;

public final class OalgoEtfFast {
    private static final String REGEX_META = ".$|()[{^?*+\\";
    private static final ConcurrentHashMap<String, Pattern> PATTERNS = new ConcurrentHashMap<>(128);
    private static final MethodType INVOKER_TYPE =
            MethodType.methodType(Object.class, Object.class, Object[].class);
    private static final ConcurrentHashMap<Method, MethodHandle> METHODS = new ConcurrentHashMap<>(32);

    private OalgoEtfFast() {}

    public static Pattern compile(String regex) {
        Pattern p = PATTERNS.get(regex);
        if (p == null) {
            p = Pattern.compile(regex);
            Pattern prev = PATTERNS.putIfAbsent(regex, p);
            if (prev != null) p = prev;
        }
        return p;
    }

    public static String replaceAll(String input, String regex, String replacement) {
        return compile(regex).matcher(input).replaceAll(replacement);
    }

    public static String replaceFirst(String input, String regex, String replacement) {
        return compile(regex).matcher(input).replaceFirst(replacement);
    }

    public static boolean matches(String input, String regex) {
        return compile(regex).matcher(input).matches();
    }

    public static String[] split(String input, String regex) {
        if (regex.length() == 1 && REGEX_META.indexOf(regex.charAt(0)) == -1) {
            return input.split(regex);
        }
        return compile(regex).split(input, 0);
    }

    public static String[] split(String input, String regex, int limit) {
        if (regex.length() == 1 && REGEX_META.indexOf(regex.charAt(0)) == -1) {
            return input.split(regex, limit);
        }
        return compile(regex).split(input, limit);
    }

    public static Object invokeReflective(Method method, Object target, Object[] args)
            throws IllegalAccessException, InvocationTargetException {
        try {
            MethodHandle mh = METHODS.get(method);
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
        MethodHandle prev = METHODS.putIfAbsent(method, mh);
        return prev != null ? prev : mh;
    }
}
"""

PATCHER_JAVA = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;

public class EtfEmfWaveC1Patcher {
    private static final String HELPER = "traben/entity_texture_features/OalgoEtfFast";
    private static final String HELPER_ENTRY = HELPER + ".class";

    private static boolean rewriteMethod(MethodNode mn) {
        if (mn.instructions == null) return false;
        boolean changed = false;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (!(insn instanceof MethodInsnNode mi)) continue;
            if (mi.getOpcode() == Opcodes.INVOKEVIRTUAL && "java/lang/String".equals(mi.owner)) {
                if ("replaceAll".equals(mi.name) && "(Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;".equals(mi.desc)) {
                    mi.setOpcode(Opcodes.INVOKESTATIC);
                    mi.owner = HELPER;
                    mi.desc = "(Ljava/lang/String;Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;";
                    mi.itf = false;
                    changed = true;
                } else if ("replaceFirst".equals(mi.name) && "(Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;".equals(mi.desc)) {
                    mi.setOpcode(Opcodes.INVOKESTATIC);
                    mi.owner = HELPER;
                    mi.desc = "(Ljava/lang/String;Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;";
                    mi.itf = false;
                    changed = true;
                } else if ("matches".equals(mi.name) && "(Ljava/lang/String;)Z".equals(mi.desc)) {
                    mi.setOpcode(Opcodes.INVOKESTATIC);
                    mi.owner = HELPER;
                    mi.desc = "(Ljava/lang/String;Ljava/lang/String;)Z";
                    mi.itf = false;
                    changed = true;
                } else if ("split".equals(mi.name) && "(Ljava/lang/String;)[Ljava/lang/String;".equals(mi.desc)) {
                    mi.setOpcode(Opcodes.INVOKESTATIC);
                    mi.owner = HELPER;
                    mi.desc = "(Ljava/lang/String;Ljava/lang/String;)[Ljava/lang/String;";
                    mi.itf = false;
                    changed = true;
                } else if ("split".equals(mi.name) && "(Ljava/lang/String;I)[Ljava/lang/String;".equals(mi.desc)) {
                    mi.setOpcode(Opcodes.INVOKESTATIC);
                    mi.owner = HELPER;
                    mi.desc = "(Ljava/lang/String;Ljava/lang/String;I)[Ljava/lang/String;";
                    mi.itf = false;
                    changed = true;
                }
            } else if (mi.getOpcode() == Opcodes.INVOKESTATIC
                    && "java/util/regex/Pattern".equals(mi.owner)
                    && "compile".equals(mi.name)
                    && "(Ljava/lang/String;)Ljava/util/regex/Pattern;".equals(mi.desc)) {
                mi.owner = HELPER;
                changed = true;
            } else if (mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && "java/lang/reflect/Method".equals(mi.owner)
                    && "invoke".equals(mi.name)
                    && "(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;".equals(mi.desc)) {
                mi.setOpcode(Opcodes.INVOKESTATIC);
                mi.owner = HELPER;
                mi.name = "invokeReflective";
                mi.desc = "(Ljava/lang/reflect/Method;Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;";
                mi.itf = false;
                changed = true;
            }
        }
        return changed;
    }

    private static boolean isTargetClass(String entryName) {
        if (!entryName.endsWith(".class") || HELPER_ENTRY.equals(entryName)) return false;
        return entryName.startsWith("traben/entity_texture_features/")
                || entryName.startsWith("traben/entity_model_features/");
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path jarPath = Path.of(args[1]);
        Path helperPath = Path.of(args[2]);
        byte[] helperBytes = Files.readAllBytes(helperPath);

        if ("check".equals(mode)) {
            boolean hasHelper = false;
            int remaining = 0;
            try (ZipFile zf = new ZipFile(jarPath.toFile())) {
                ZipEntry he = zf.getEntry(HELPER_ENTRY);
                if (he != null) {
                    try (InputStream is = zf.getInputStream(he)) {
                        hasHelper = Arrays.equals(is.readAllBytes(), helperBytes);
                    }
                }
                Enumeration<? extends ZipEntry> en = zf.entries();
                while (en.hasMoreElements()) {
                    ZipEntry ze = en.nextElement();
                    if (!isTargetClass(ze.getName())) continue;
                    try (InputStream is = zf.getInputStream(ze)) {
                        ClassReader cr = new ClassReader(is.readAllBytes());
                        ClassNode cn = new ClassNode();
                        cr.accept(cn, 0);
                        for (MethodNode mn : cn.methods) {
                            if (rewriteMethod(mn)) remaining++;
                        }
                    }
                }
            }
            System.out.println((hasHelper && remaining == 0) ? "PATCHED" : ("UNPATCHED helper=" + hasHelper + " remaining=" + remaining));
            System.exit((hasHelper && remaining == 0) ? 0 : 1);
            return;
        }

        Path tmpJar = jarPath.resolveSibling(jarPath.getFileName().toString() + ".tmp");
        int patchedClasses = 0;
        int patchedMethods = 0;
        boolean wroteHelper = false;
        try (ZipFile zin = new ZipFile(jarPath.toFile());
             ZipOutputStream zout = new ZipOutputStream(Files.newOutputStream(tmpJar))) {
            Enumeration<? extends ZipEntry> en = zin.entries();
            while (en.hasMoreElements()) {
                ZipEntry ze = en.nextElement();
                String name = ze.getName();
                byte[] data;
                try (InputStream is = zin.getInputStream(ze)) {
                    data = is.readAllBytes();
                }
                if (HELPER_ENTRY.equals(name)) {
                    data = helperBytes;
                    wroteHelper = true;
                } else if (isTargetClass(name)) {
                    ClassReader cr = new ClassReader(data);
                    ClassNode cn = new ClassNode();
                    cr.accept(cn, 0);
                    boolean clsChanged = false;
                    for (MethodNode mn : cn.methods) {
                        if (rewriteMethod(mn)) {
                            clsChanged = true;
                            patchedMethods++;
                        }
                    }
                    if (clsChanged) {
                        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
                        cn.accept(cw);
                        data = cw.toByteArray();
                        patchedClasses++;
                    }
                }
                ZipEntry outZe = new ZipEntry(name);
                outZe.setTimeLocal(java.time.LocalDateTime.of(2026, 1, 1, 0, 0, 0));
                boolean isJij = name.startsWith("META-INF/jarjar/") && name.endsWith(".jar");
                if (isJij || ze.getMethod() == ZipEntry.STORED) {
                    outZe.setMethod(ZipEntry.STORED);
                    outZe.setSize(data.length);
                    outZe.setCompressedSize(data.length);
                    CRC32 crc = new CRC32();
                    crc.update(data);
                    outZe.setCrc(crc.getValue());
                } else {
                    outZe.setMethod(ZipEntry.DEFLATED);
                }
                zout.putNextEntry(outZe);
                zout.write(data);
                zout.closeEntry();
            }
            if (!wroteHelper) {
                ZipEntry outZe = new ZipEntry(HELPER_ENTRY);
                outZe.setTimeLocal(java.time.LocalDateTime.of(2026, 1, 1, 0, 0, 0));
                outZe.setMethod(ZipEntry.DEFLATED);
                zout.putNextEntry(outZe);
                zout.write(helperBytes);
                zout.closeEntry();
            }
        }
        Files.move(tmpJar, jarPath, StandardCopyOption.REPLACE_EXISTING);
        System.out.println("APPLIED classes=" + patchedClasses + " methods=" + patchedMethods);
    }
}
"""


def find_jdk_tool(name: str) -> str:
    java_home = os.environ.get("JAVA_HOME")
    if java_home:
        for cand in (Path(java_home) / "bin" / name, Path(java_home) / "bin" / f"{name}.exe"):
            if cand.is_file():
                return str(cand)
    found = shutil.which(name)
    if found:
        return found
    raise FileNotFoundError(f"Could not locate JDK tool: {name}")


def find_asm_classpath() -> str:
    root = Path(os.environ.get("GRADLE_USER_HOME", Path.home() / ".gradle")) / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm"
    asm = next((p for p in sorted(root.rglob("asm-9.*.jar"), reverse=True)
                if not any(k in p.name for k in ("sources", "javadoc", "tree", "util", "analysis", "commons"))), None)
    tree = next((p for p in sorted(root.rglob("asm-tree-9.*.jar"), reverse=True)
                 if not any(k in p.name for k in ("sources", "javadoc"))), None)
    if not asm or not tree:
        raise FileNotFoundError("Could not locate OW2 ASM 9.x jars in Gradle cache")
    return f"{asm}{os.pathsep}{tree}"


def check_or_apply(jar_path: Path, apply_mode: bool) -> int:
    if not jar_path.is_file():
        print(f"ERROR: JAR not found: {jar_path}", file=sys.stderr)
        return 2
    with zipfile.ZipFile(jar_path, "r") as zf:
        if "traben/entity_texture_features/features/property_reading/properties/optifine_properties/ProfessionProperty.class" not in zf.namelist():
            print("ERROR: Not an ETF-EMF-Suite JAR (missing ProfessionProperty.class)", file=sys.stderr)
            return 2

    javac = find_jdk_tool("javac")
    java = find_jdk_tool("java")
    asm_cp = find_asm_classpath()

    with tempfile.TemporaryDirectory(prefix="oalgo_etf_c1_") as td:
        work = Path(td)
        h_dir = work / "hsrc" / "traben" / "entity_texture_features"
        h_dir.mkdir(parents=True, exist_ok=True)
        h_java = h_dir / "OalgoEtfFast.java"
        h_java.write_text(HELPER_JAVA.lstrip(), encoding="utf-8")
        h_out = work / "hout"
        h_out.mkdir(parents=True, exist_ok=True)
        subprocess.run([javac, "--release", "21", "-g:lines,source", "-d", str(h_out), str(h_java)], check=True)
        helper_class = h_out / HELPER_ENTRY

        p_java = work / "EtfEmfWaveC1Patcher.java"
        p_java.write_text(PATCHER_JAVA.lstrip(), encoding="utf-8")
        subprocess.run([javac, "-cp", asm_cp, "-d", str(work), str(p_java)], check=True)

        mode = "apply" if apply_mode else "check"
        if apply_mode:
            chk = subprocess.run([java, "-cp", f"{work}{os.pathsep}{asm_cp}", "EtfEmfWaveC1Patcher", "check", str(jar_path), str(helper_class)], capture_output=True, text=True)
            if chk.returncode == 0:
                print("ALREADY_PATCHED")
                return 0
        res = subprocess.run([java, "-cp", f"{work}{os.pathsep}{asm_cp}", "EtfEmfWaveC1Patcher", mode, str(jar_path), str(helper_class)], capture_output=True, text=True)
        if res.stdout:
            print(res.stdout.strip())
        if res.stderr:
            print(res.stderr.strip(), file=sys.stderr)
        return res.returncode


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    p.add_argument("jar", type=Path)
    ns = p.parse_args(argv)
    return check_or_apply(ns.jar, apply_mode=ns.apply)


if __name__ == "__main__":
    sys.exit(main())
