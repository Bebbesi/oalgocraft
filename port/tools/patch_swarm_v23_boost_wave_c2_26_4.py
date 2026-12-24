#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher for /boost Wave C2 (#3152).

1. `Mekanism-Suite-26.4.jar`:
   - Injects `OalgoJson5ReflectCache` (`VarHandle`-cached `Field.get`/`Field.set` +
     `ConcurrentHashMap`-cached `getDeclaredFields`/`getDeclaredField`/`getDeclaredConstructor`)
     and rewrites hot reflection callsites in `shatterlib` `Json5Utils`.
   - Injects `OalgoMekEnumCache` (`Direction.values()` static cache) and replaces non-`<clinit>`
     `Direction.values()` array-cloning calls across Mekanism tick/cable/render classes.
2. `pneumaticcraft-repressurized-8.2.25+mc26.4.jar`:
   - Injects `OalgoPncFast` (`Direction.values()` static cache + `ConcurrentHashMap<String, Pattern>`
     hoisted regex cache for `String.replaceAll` / `String.split`) and rewrites callsites across
     PneumaticCraft classes.
3. `goety-3.2.3.jar` (preserves `#539` `ConfiguredItemAttributeEvents`!):
   - Injects `OalgoGoetyFast` (`Direction.values()` + `EquipmentSlot.values()` static caches +
     `ConcurrentHashMap<String, Pattern>` hoisted regex cache) and rewrites callsites across Goety.

OW2 ASM 9.x (`ClassReader.accept(cn, 0)` + `ClassWriter.COMPUTE_MAXS`, zero StackMapTable changes).
Preserves `ZIP_STORED` on nested `META-INF/jarjar/*.jar` entries.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

TARGETS: dict[str, Path] = {
    "mekanism": Path(r"C:\oalgocraft\_build\merged-suites-v4\Mekanism-Suite-26.4.jar"),
    "pnc": Path(r"C:\oalgocraft\_release_staging\v1.0.15\mods\pneumaticcraft-repressurized-8.2.25+mc26.4.jar"),
    "goety": Path(r"C:\oalgocraft\_build\missing-mods-staged\goety-3.2.3.jar"),
}

STUB_DIRECTION = r"""
package net.minecraft.core;
public enum Direction {
    DOWN, UP, NORTH, SOUTH, WEST, EAST;
}
"""

STUB_EQUIPMENT_SLOT = r"""
package net.minecraft.world.entity;
public enum EquipmentSlot {
    MAINHAND, OFFHAND, FEET, LEGS, CHEST, HEAD, BODY;
}
"""

RT_JSON5_CACHE = r"""
package it.hurts.shatterbyte.shatterlib.module.config.util;

import java.lang.invoke.MethodHandles;
import java.lang.invoke.VarHandle;
import java.lang.reflect.Constructor;
import java.lang.reflect.Field;
import java.util.concurrent.ConcurrentHashMap;

public final class OalgoJson5ReflectCache {
    private static final ConcurrentHashMap<Class<?>, Field[]> DECLARED_FIELDS = new ConcurrentHashMap<>(64);
    private static final ConcurrentHashMap<String, Field> SINGLE_FIELD = new ConcurrentHashMap<>(128);
    private static final ConcurrentHashMap<String, Constructor<?>> CTOR_CACHE = new ConcurrentHashMap<>(64);
    private static final ConcurrentHashMap<Field, VarHandle> VH_CACHE = new ConcurrentHashMap<>(128);
    private static final VarHandle SENTINEL = null;

    private OalgoJson5ReflectCache() {}

    public static Field[] getDeclaredFields(Class<?> cls) {
        Field[] cached = DECLARED_FIELDS.get(cls);
        if (cached != null) return cached;
        Field[] f = cls.getDeclaredFields();
        DECLARED_FIELDS.putIfAbsent(cls, f);
        return f;
    }

    public static Field getDeclaredField(Class<?> cls, String name) throws NoSuchFieldException {
        String key = cls.getName() + "#" + name;
        Field cached = SINGLE_FIELD.get(key);
        if (cached != null) return cached;
        Field f = cls.getDeclaredField(name);
        SINGLE_FIELD.putIfAbsent(key, f);
        return f;
    }

    @SuppressWarnings("unchecked")
    public static <T> Constructor<T> getDeclaredConstructor(Class<T> cls, Class<?>... params)
            throws NoSuchMethodException {
        StringBuilder sb = new StringBuilder(64);
        sb.append(cls.getName());
        if (params != null) {
            for (Class<?> p : params) {
                sb.append(';').append(p != null ? p.getName() : "null");
            }
        }
        String key = sb.toString();
        Constructor<?> cached = CTOR_CACHE.get(key);
        if (cached != null) return (Constructor<T>) cached;
        Constructor<T> c = cls.getDeclaredConstructor(params);
        CTOR_CACHE.putIfAbsent(key, c);
        return c;
    }

    private static VarHandle resolveVarHandle(Field f) {
        VarHandle vh = VH_CACHE.get(f);
        if (vh != null) return vh;
        try {
            f.setAccessible(true);
            vh = MethodHandles.lookup().unreflectVarHandle(f);
            VH_CACHE.putIfAbsent(f, vh);
            return vh;
        } catch (Throwable ignored) {
            return SENTINEL;
        }
    }

    public static Object getField(Field f, Object target) throws IllegalAccessException {
        VarHandle vh = resolveVarHandle(f);
        if (vh != null) {
            try {
                return target == null ? vh.get() : vh.get(target);
            } catch (Throwable ignored) {
            }
        }
        return f.get(target);
    }

    public static void setField(Field f, Object target, Object value) throws IllegalAccessException {
        VarHandle vh = resolveVarHandle(f);
        if (vh != null) {
            try {
                if (target == null) {
                    vh.set(value);
                } else {
                    vh.set(target, value);
                }
                return;
            } catch (Throwable ignored) {
            }
        }
        f.set(target, value);
    }
}
"""

RT_MEK_ENUM = r"""
package mekanism.common.util;

import net.minecraft.core.Direction;

public final class OalgoMekEnumCache {
    public static final Direction[] DIRECTIONS = Direction.values();
    private OalgoMekEnumCache() {}
}
"""

RT_PNC_FAST = r"""
package me.desht.pneumaticcraft.common.util;

import java.util.concurrent.ConcurrentHashMap;
import java.util.regex.Pattern;
import net.minecraft.core.Direction;

public final class OalgoPncFast {
    public static final Direction[] DIRECTIONS = Direction.values();
    private static final ConcurrentHashMap<String, Pattern> PATTERNS = new ConcurrentHashMap<>(32);

    private OalgoPncFast() {}

    private static Pattern pattern(String regex) {
        Pattern p = PATTERNS.get(regex);
        if (p != null) return p;
        p = Pattern.compile(regex);
        if (PATTERNS.size() < 256) {
            PATTERNS.putIfAbsent(regex, p);
        }
        return p;
    }

    public static String replaceAll(String input, String regex, String replacement) {
        return pattern(regex).matcher(input).replaceAll(replacement);
    }

    public static String[] split(String input, String regex) {
        return pattern(regex).split(input, 0);
    }
}
"""

RT_GOETY_FAST = r"""
package com.Polarice3.Goety.utils;

import java.util.concurrent.ConcurrentHashMap;
import java.util.regex.Pattern;
import net.minecraft.core.Direction;
import net.minecraft.world.entity.EquipmentSlot;

public final class OalgoGoetyFast {
    public static final Direction[] DIRECTIONS = Direction.values();
    public static final EquipmentSlot[] EQUIPMENT_SLOTS = EquipmentSlot.values();
    private static final ConcurrentHashMap<String, Pattern> PATTERNS = new ConcurrentHashMap<>(32);

    private OalgoGoetyFast() {}

    private static Pattern pattern(String regex) {
        Pattern p = PATTERNS.get(regex);
        if (p != null) return p;
        p = Pattern.compile(regex);
        if (PATTERNS.size() < 256) {
            PATTERNS.putIfAbsent(regex, p);
        }
        return p;
    }

    public static String replaceAll(String input, String regex, String replacement) {
        return pattern(regex).matcher(input).replaceAll(replacement);
    }

    public static String[] split(String input, String regex) {
        return pattern(regex).split(input, 0);
    }
}
"""

JAVA_DRIVER = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;

public class PatchWaveC2 {
    private static final String DIR_OWNER = "net/minecraft/core/Direction";
    private static final String DIR_ARR = "[Lnet/minecraft/core/Direction;";
    private static final String EQ_OWNER = "net/minecraft/world/entity/EquipmentSlot";
    private static final String EQ_ARR = "[Lnet/minecraft/world/entity/EquipmentSlot;";
    private static final String JSON5_CLASS = "it/hurts/shatterbyte/shatterlib/module/config/util/Json5Utils";
    private static final String JSON5_HELPER = "it/hurts/shatterbyte/shatterlib/module/config/util/OalgoJson5ReflectCache";

    private static boolean methodMutatesArray(MethodNode mn) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode min) {
                if (("java/util/Arrays".equals(min.owner) && ("sort".equals(min.name) || "fill".equals(min.name)))
                        || ("java/util/Collections".equals(min.owner) && "shuffle".equals(min.name))) {
                    return true;
                }
            }
        }
        return false;
    }

    private static boolean isSwitchMapClass(String internalName) {
        int idx = internalName.lastIndexOf('$');
        if (idx < 0 || idx + 1 >= internalName.length()) return false;
        for (int i = idx + 1; i < internalName.length(); i++) {
            if (!Character.isDigit(internalName.charAt(i))) return false;
        }
        return true;
    }

    private static void verifyClass(byte[] bytes) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        Analyzer<BasicValue> an = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : cn.methods) {
            an.analyze(cn.name, mn);
        }
    }

    private static int[] transformClass(
            String target, ClassNode cn, boolean apply,
            String helperOwner, boolean doEqSlot, boolean doRegex, boolean doJson5
    ) {
        // returns [unpatchedHits, patchedHits]
        int unpatched = 0;
        int patched = 0;
        boolean skipEnum = isSwitchMapClass(cn.name) || helperOwner.equals(cn.name) || JSON5_HELPER.equals(cn.name);

        for (MethodNode mn : cn.methods) {
            boolean isClinit = "<clinit>".equals(mn.name);
            boolean canEnum = !skipEnum && !isClinit && !methodMutatesArray(mn);
            boolean isJson5 = doJson5 && JSON5_CLASS.equals(cn.name);

            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
                AbstractInsnNode next = n.getNext();
                if (n instanceof FieldInsnNode fin && fin.getOpcode() == Opcodes.GETSTATIC
                        && helperOwner.equals(fin.owner)) {
                    patched++;
                } else if (n instanceof MethodInsnNode min) {
                    if (helperOwner.equals(min.owner) || (doJson5 && JSON5_HELPER.equals(min.owner))) {
                        patched++;
                    } else if (canEnum && min.getOpcode() == Opcodes.INVOKESTATIC
                            && DIR_OWNER.equals(min.owner) && "values".equals(min.name)
                            && ("()" + DIR_ARR).equals(min.desc)) {
                        unpatched++;
                        if (apply) {
                            mn.instructions.set(min, new FieldInsnNode(Opcodes.GETSTATIC, helperOwner, "DIRECTIONS", DIR_ARR));
                            patched++;
                        }
                    } else if (canEnum && doEqSlot && min.getOpcode() == Opcodes.INVOKESTATIC
                            && EQ_OWNER.equals(min.owner) && "values".equals(min.name)
                            && ("()" + EQ_ARR).equals(min.desc)) {
                        unpatched++;
                        if (apply) {
                            mn.instructions.set(min, new FieldInsnNode(Opcodes.GETSTATIC, helperOwner, "EQUIPMENT_SLOTS", EQ_ARR));
                            patched++;
                        }
                    } else if (doRegex && !skipEnum && !isClinit && min.getOpcode() == Opcodes.INVOKEVIRTUAL
                            && "java/lang/String".equals(min.owner) && "replaceAll".equals(min.name)
                            && "(Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;".equals(min.desc)) {
                        unpatched++;
                        if (apply) {
                            mn.instructions.set(min, new MethodInsnNode(
                                Opcodes.INVOKESTATIC, helperOwner, "replaceAll",
                                "(Ljava/lang/String;Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;", false
                            ));
                            patched++;
                        }
                    } else if (doRegex && !skipEnum && !isClinit && min.getOpcode() == Opcodes.INVOKEVIRTUAL
                            && "java/lang/String".equals(min.owner) && "split".equals(min.name)
                            && "(Ljava/lang/String;)[Ljava/lang/String;".equals(min.desc)) {
                        unpatched++;
                        if (apply) {
                            mn.instructions.set(min, new MethodInsnNode(
                                Opcodes.INVOKESTATIC, helperOwner, "split",
                                "(Ljava/lang/String;Ljava/lang/String;)[Ljava/lang/String;", false
                            ));
                            patched++;
                        }
                    } else if (isJson5 && min.getOpcode() == Opcodes.INVOKEVIRTUAL) {
                        if ("java/lang/reflect/Field".equals(min.owner) && "get".equals(min.name)
                                && "(Ljava/lang/Object;)Ljava/lang/Object;".equals(min.desc)) {
                            unpatched++;
                            if (apply) {
                                mn.instructions.set(min, new MethodInsnNode(
                                    Opcodes.INVOKESTATIC, JSON5_HELPER, "getField",
                                    "(Ljava/lang/reflect/Field;Ljava/lang/Object;)Ljava/lang/Object;", false
                                ));
                                patched++;
                            }
                        } else if ("java/lang/reflect/Field".equals(min.owner) && "set".equals(min.name)
                                && "(Ljava/lang/Object;Ljava/lang/Object;)V".equals(min.desc)) {
                            unpatched++;
                            if (apply) {
                                mn.instructions.set(min, new MethodInsnNode(
                                    Opcodes.INVOKESTATIC, JSON5_HELPER, "setField",
                                    "(Ljava/lang/reflect/Field;Ljava/lang/Object;Ljava/lang/Object;)V", false
                                ));
                                patched++;
                            }
                        } else if ("java/lang/Class".equals(min.owner) && "getDeclaredFields".equals(min.name)
                                && "()[Ljava/lang/reflect/Field;".equals(min.desc)) {
                            unpatched++;
                            if (apply) {
                                mn.instructions.set(min, new MethodInsnNode(
                                    Opcodes.INVOKESTATIC, JSON5_HELPER, "getDeclaredFields",
                                    "(Ljava/lang/Class;)[Ljava/lang/reflect/Field;", false
                                ));
                                patched++;
                            }
                        } else if ("java/lang/Class".equals(min.owner) && "getDeclaredField".equals(min.name)
                                && "(Ljava/lang/String;)Ljava/lang/reflect/Field;".equals(min.desc)) {
                            unpatched++;
                            if (apply) {
                                mn.instructions.set(min, new MethodInsnNode(
                                    Opcodes.INVOKESTATIC, JSON5_HELPER, "getDeclaredField",
                                    "(Ljava/lang/Class;Ljava/lang/String;)Ljava/lang/reflect/Field;", false
                                ));
                                patched++;
                            }
                        } else if ("java/lang/Class".equals(min.owner) && "getDeclaredConstructor".equals(min.name)
                                && "([Ljava/lang/Class;)Ljava/lang/reflect/Constructor;".equals(min.desc)) {
                            unpatched++;
                            if (apply) {
                                mn.instructions.set(min, new MethodInsnNode(
                                    Opcodes.INVOKESTATIC, JSON5_HELPER, "getDeclaredConstructor",
                                    "(Ljava/lang/Class;[Ljava/lang/Class;)Ljava/lang/reflect/Constructor;", false
                                ));
                                patched++;
                            }
                        }
                    }
                }
                n = next;
            }
        }
        return new int[]{unpatched, patched};
    }

    public static void main(String[] args) throws Exception {
        String target = args[0];
        String mode = args[1];
        Path jarPath = Paths.get(args[2]);
        Path rtDir = Paths.get(args[3]);

        String helperOwner;
        String markerClass;
        boolean doEqSlot = false;
        boolean doRegex = false;
        boolean doJson5 = false;
        List<String> helperEntries = new ArrayList<>();

        if ("mekanism".equals(target)) {
            helperOwner = "mekanism/common/util/OalgoMekEnumCache";
            markerClass = JSON5_CLASS + ".class";
            doJson5 = true;
            helperEntries.add(helperOwner + ".class");
            helperEntries.add(JSON5_HELPER + ".class");
        } else if ("pnc".equals(target)) {
            helperOwner = "me/desht/pneumaticcraft/common/util/OalgoPncFast";
            markerClass = "me/desht/pneumaticcraft/common/block/entity/utility/AirCannonBlockEntity.class";
            doRegex = true;
            helperEntries.add(helperOwner + ".class");
        } else if ("goety".equals(target)) {
            helperOwner = "com/Polarice3/Goety/utils/OalgoGoetyFast";
            markerClass = "com/Polarice3/Goety/common/events/ConfiguredItemAttributeEvents.class";
            doEqSlot = true;
            doRegex = true;
            helperEntries.add(helperOwner + ".class");
        } else {
            System.err.println("Unknown target: " + target);
            System.exit(2);
            return;
        }

        boolean apply = "apply".equals(mode);
        boolean hasMarker = false;
        boolean hasAllHelpers = true;
        int totalUnpatched = 0;
        int totalPatched = 0;
        int modifiedClasses = 0;
        Map<String, byte[]> replacements = new LinkedHashMap<>();

        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            for (String h : helperEntries) {
                if (zf.getEntry(h) == null) hasAllHelpers = false;
            }
            if (zf.getEntry(markerClass) != null) hasMarker = true;
            if (!hasMarker) {
                System.err.println("ERROR: missing marker class " + markerClass + " in " + jarPath);
                System.exit(2);
            }

            Enumeration<? extends ZipEntry> entries = zf.entries();
            while (entries.hasMoreElements()) {
                ZipEntry ze = entries.nextElement();
                String name = ze.getName();
                if (!name.endsWith(".class") || name.startsWith("META-INF/")) continue;
                byte[] bytes = zf.getInputStream(ze).readAllBytes();
                ClassNode cn = new ClassNode();
                new ClassReader(bytes).accept(cn, 0);
                int[] counts = transformClass(target, cn, apply, helperOwner, doEqSlot, doRegex, doJson5);
                totalUnpatched += counts[0];
                totalPatched += counts[1];
                if (apply && counts[0] > 0) {
                    ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
                    cn.accept(cw);
                    byte[] outBytes = cw.toByteArray();
                    verifyClass(outBytes);
                    replacements.put(name, outBytes);
                    modifiedClasses++;
                }
            }
        }

        if ("check".equals(mode)) {
            if (totalUnpatched == 0 && hasAllHelpers && totalPatched > 0) {
                System.out.println("ALREADY_PATCHED[" + target + "] patchedSites=" + totalPatched);
                System.exit(0);
            }
            if (totalUnpatched > 0) {
                System.out.println("UNPATCHED[" + target + "] unpatchedSites=" + totalUnpatched);
                System.exit(1);
            }
            System.err.println("Unexpected check state for " + target);
            System.exit(2);
        }

        if (replacements.isEmpty() && hasAllHelpers) {
            System.out.println("ALREADY_PATCHED[" + target + "] patchedSites=" + totalPatched);
            System.exit(0);
        }

        for (String h : helperEntries) {
            byte[] hb = Files.readAllBytes(rtDir.resolve(h));
            verifyClass(hb);
            replacements.put(h, hb);
        }

        // Write updated JAR atomically preserving ZIP_STORED on META-INF/jarjar/*.jar
        Path tmp = jarPath.resolveSibling(jarPath.getFileName().toString() + ".tmp");
        Set<String> written = new HashSet<>();
        long fixedTime = 1767225600000L; // 2026-01-01T00:00:00Z
        try (ZipFile zorig = new ZipFile(jarPath.toFile());
             ZipOutputStream zout = new ZipOutputStream(Files.newOutputStream(tmp))) {
            Enumeration<? extends ZipEntry> entries = zorig.entries();
            while (entries.hasMoreElements()) {
                ZipEntry ze = entries.nextElement();
                String name = ze.getName();
                if (replacements.containsKey(name)) {
                    byte[] data = replacements.get(name);
                    ZipEntry ne = new ZipEntry(name);
                    ne.setTime(fixedTime);
                    ne.setMethod(ZipEntry.DEFLATED);
                    zout.putNextEntry(ne);
                    zout.write(data);
                    zout.closeEntry();
                    written.add(name);
                } else {
                    byte[] data = zorig.getInputStream(ze).readAllBytes();
                    ZipEntry ne = new ZipEntry(name);
                    ne.setTime(ze.getTime());
                    if (name.startsWith("META-INF/jarjar/") && name.endsWith(".jar")) {
                        ne.setMethod(ZipEntry.STORED);
                        ne.setSize(data.length);
                        ne.setCompressedSize(data.length);
                        CRC32 crc = new CRC32();
                        crc.update(data);
                        ne.setCrc(crc.getValue());
                    } else if (ze.isDirectory()) {
                        ne.setMethod(ZipEntry.STORED);
                        ne.setSize(0);
                        ne.setCompressedSize(0);
                        ne.setCrc(0);
                    } else {
                        ne.setMethod(ZipEntry.DEFLATED);
                    }
                    zout.putNextEntry(ne);
                    if (!ze.isDirectory()) zout.write(data);
                    zout.closeEntry();
                }
            }
            for (Map.Entry<String, byte[]> e : replacements.entrySet()) {
                if (!written.contains(e.getKey())) {
                    ZipEntry ne = new ZipEntry(e.getKey());
                    ne.setTime(fixedTime);
                    ne.setMethod(ZipEntry.DEFLATED);
                    zout.putNextEntry(ne);
                    zout.write(e.getValue());
                    zout.closeEntry();
                }
            }
        } catch (Throwable t) {
            Files.deleteIfExists(tmp);
            throw t;
        }
        Files.move(tmp, jarPath, StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE);
        System.out.println("PATCHED[" + target + "] classes=" + modifiedClasses + " sites=" + totalUnpatched);
    }
}
"""


def find_jdk_tool(name: str) -> str:
    ext = ".exe" if os.name == "nt" else ""
    for base in (os.environ.get("JAVA_HOME"), r"C:\oalgocraft\_build\jdk25"):
        if base:
            cand = Path(base) / "bin" / f"{name}{ext}"
            if cand.is_file():
                return str(cand)
    found = shutil.which(name)
    if found:
        return found
    raise FileNotFoundError(f"Could not locate {name}")


def find_asm_jars() -> list[str]:
    root = Path.home() / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm"
    jars: list[str] = []
    for artifact in ("asm", "asm-tree", "asm-analysis"):
        cands = sorted(
            p for p in (root / artifact).rglob(f"{artifact}-9.*.jar")
            if not p.name.endswith(("-sources.jar", "-javadoc.jar"))
        )
        if not cands:
            raise FileNotFoundError(f"Missing OW2 ASM 9.x jar for {artifact}")
        jars.append(str(cands[-1]))
    return jars


def compile_all(td_path: Path, javac: str, cp: str) -> Path:
    rt_src = td_path / "rt_src"
    rt_out = td_path / "rt_out"
    rt_out.mkdir()
    files = {
        "net/minecraft/core/Direction.java": STUB_DIRECTION,
        "net/minecraft/world/entity/EquipmentSlot.java": STUB_EQUIPMENT_SLOT,
        "it/hurts/shatterbyte/shatterlib/module/config/util/OalgoJson5ReflectCache.java": RT_JSON5_CACHE,
        "mekanism/common/util/OalgoMekEnumCache.java": RT_MEK_ENUM,
        "me/desht/pneumaticcraft/common/util/OalgoPncFast.java": RT_PNC_FAST,
        "com/Polarice3/Goety/utils/OalgoGoetyFast.java": RT_GOETY_FAST,
    }
    paths = []
    for rel, content in files.items():
        p = rt_src / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
        paths.append(str(p))
    r1 = subprocess.run([javac, "--release", "21", "-d", str(rt_out), *paths], capture_output=True, text=True)
    if r1.returncode != 0:
        raise RuntimeError(f"javac runtime helpers failed:\n{r1.stderr}")

    drv = td_path / "PatchWaveC2.java"
    drv.write_text(JAVA_DRIVER, encoding="utf-8")
    r2 = subprocess.run([javac, "-cp", cp, "-d", str(td_path), str(drv)], capture_output=True, text=True)
    if r2.returncode != 0:
        raise RuntimeError(f"javac driver failed:\n{r2.stderr}")
    return rt_out


def run_driver(target: str, mode: str, jar_path: Path, td_path: Path, rt_out: Path, java: str, cp: str) -> tuple[int, str]:
    res = subprocess.run(
        [java, "-cp", f"{td_path}{os.pathsep}{cp}", "PatchWaveC2", target, mode, str(jar_path), str(rt_out)],
        capture_output=True, text=True,
    )
    return res.returncode, (res.stdout or res.stderr).strip()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def run_self_test(target: str, jar_path: Path, td_path: Path, rt_out: Path, java: str, cp: str) -> int:
    sub = td_path / f"st_{target}"
    sub.mkdir(exist_ok=True)
    w1, w2, bad = sub / "t1.jar", sub / "t2.jar", sub / "neg.jar"
    shutil.copy2(jar_path, w1)
    shutil.copy2(jar_path, w2)
    with zipfile.ZipFile(bad, "w") as zb:
        zb.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")

    rc_neg, _ = run_driver(target, "check", bad, td_path, rt_out, java, cp)
    assert rc_neg == 2, f"NEG expected 2, got {rc_neg}"
    rc_before, _ = run_driver(target, "check", w1, td_path, rt_out, java, cp)
    assert rc_before in (0, 1), f"BEFORE unexpected rc={rc_before}"
    rc_a1, msg_a1 = run_driver(target, "apply", w1, td_path, rt_out, java, cp)
    assert rc_a1 == 0, f"APPLY1 failed: {rc_a1} {msg_a1}"
    h1 = sha256_file(w1)
    rc_after, msg_after = run_driver(target, "check", w1, td_path, rt_out, java, cp)
    assert rc_after == 0 and "ALREADY_PATCHED" in msg_after, f"AFTER failed: {rc_after} {msg_after}"
    rc_a2, _ = run_driver(target, "apply", w1, td_path, rt_out, java, cp)
    assert rc_a2 == 0 and sha256_file(w1) == h1, "IDEM failed"
    rc_det, _ = run_driver(target, "apply", w2, td_path, rt_out, java, cp)
    assert rc_det == 0 and sha256_file(w2) == h1, "DET failed"
    with zipfile.ZipFile(w1, "r") as zf:
        assert zf.testzip() is None, "testzip failed"
        bad_jij = [
            i.filename for i in zf.infolist()
            if i.filename.startswith("META-INF/jarjar/") and i.filename.endswith(".jar")
            and i.compress_type != zipfile.ZIP_STORED
        ]
        assert not bad_jij, f"JIJ not STORED: {bad_jij}"
    print(
        f"SELF_TEST[{target}] PASS: BEFORE={rc_before} APPLY1={rc_a1} AFTER={rc_after} APPLY2={rc_a2} "
        f"IDEM=True DET=True NEG=rc{rc_neg} testzip=None JIJ_BAD=0 {msg_a1} sha256={h1}"
    )
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    mx = ap.add_mutually_exclusive_group(required=True)
    mx.add_argument("--check", action="store_true")
    mx.add_argument("--apply", action="store_true")
    mx.add_argument("--self-test", action="store_true")
    ap.add_argument("--target", choices=["all", "mekanism", "pnc", "goety"], default="all")
    ap.add_argument("--jar", type=Path, default=None)
    args = ap.parse_args()

    keys = list(TARGETS.keys()) if args.target == "all" else [args.target]
    if args.jar is not None and len(keys) != 1:
        print("ERROR: --jar requires single --target", file=sys.stderr)
        return 2

    javac, java, cp = find_jdk_tool("javac"), find_jdk_tool("java"), os.pathsep.join(find_asm_jars())
    with tempfile.TemporaryDirectory(prefix="wave_c2_") as td:
        td_path = Path(td)
        rt_out = compile_all(td_path, javac, cp)
        worst = 0
        for key in keys:
            jar_path = args.jar if args.jar is not None else TARGETS[key]
            if not jar_path.is_file():
                print(f"ERROR: missing jar {jar_path}", file=sys.stderr)
                return 2
            if args.self_test:
                rc = run_self_test(key, jar_path, td_path, rt_out, java, cp)
            else:
                rc, msg = run_driver(key, "apply" if args.apply else "check", jar_path, td_path, rt_out, java, cp)
                if msg:
                    print(msg)
            if rc == 2:
                return 2
            if rc > worst:
                worst = rc
        return worst


if __name__ == "__main__":
    sys.exit(main())
