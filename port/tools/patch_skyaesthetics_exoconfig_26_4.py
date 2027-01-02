#!/usr/bin/env python3
"""Fix ExoConfig PostValidationUtils NPE and ConfigLoader corrupt-JSON recovery in SkyAesthetics-Suite-26.4.jar.

Root cause:
  1. `fr.tathan.exoconfig.common.loader.ConfigLoader.loadOrGenerateDefaults(Object)`
     opens a `BufferedReader` without closing it, calls `ExoConfig.getGson().fromJson(reader, configClass)`,
     and immediately overwrites the file non-atomically with `new FileWriter(...)` without
     checking whether `fromJson` returned `null` (which Gson does on 0-byte, whitespace-only,
     comment-only, or `"null"` JSON files). That both silently writes `"null"` back to disk
     and returns `null` to `ConfigsRegistry.registerConfig`, crashing FML mod construction.
     On truncated/corrupt JSON, it leaks the reader, dumps a raw stacktrace to `STDERR` via
     `printStackTrace()`, and rewrites defaults non-atomically (causing races on concurrent boots).
  2. `fr.tathan.exoconfig.common.post_validation.PostValidationUtils.postValidate(Object)`
     immediately invokes `configInstance.getClass()` at bytecode offset 0 with no null guard,
     throwing `NullPointerException` whenever `configInstance` is `null`.

Fix:
  1. `PostValidationUtils.postValidate(Object)`:
     Inject a HEAD null guard (`if (configInstance == null) return;`) with an explicit
     `F_SAME` stack map frame, plus synthetic marker `oalgo$exoconfigNullGuardPatched()Z`.
  2. `ConfigLoader.loadOrGenerateDefaults(Object)`:
     Replace the method body with a thread-safe, leak-free, atomic implementation:
     - Guards `config == null`.
     - Reads UTF-8 text via `Files.readString(...)` (closes handle immediately), strips optional
       UTF-8 BOM, rejects blank / NUL-byte / `null` / mismatched-type deserialization results,
       and catches parse/IO errors cleanly.
     - Serializes JSON in memory first, skips redundant disk writes when normalized JSON already
       matches disk, and writes via sibling temp file + atomic `Files.move(..., REPLACE_EXISTING,
       ATOMIC_MOVE)` with fallback and guaranteed temp-file cleanup (zero truncation window, zero
       silent `"null"` corruption).
     - Logs a concise `ExoConfig.LOG.warn(...)` instead of `STDERR` `printStackTrace()` on
       truncated/corrupt files (while staying silent on normal first-run `NoSuchFileException`),
       regenerates valid defaults atomically, and always returns a valid non-null config.
     - Adds synthetic marker `oalgo$exoconfigSafeLoadPatched()Z`.

Uses OW2 ASM 9.x (`ClassReader` flags `0` — never `EXPAND_FRAMES` — and `ClassWriter(cr, COMPUTE_MAXS)`
— never `COMPUTE_FRAMES` — verified by `CheckClassAdapter`, `BasicVerifier`, and duplicate-member scan).

Usage:
  python port/tools/patch_skyaesthetics_exoconfig_26_4.py --check <jar_or_mods_dir> [--asm-dir DIR]
  python port/tools/patch_skyaesthetics_exoconfig_26_4.py --apply <jar_or_mods_dir> [--asm-dir DIR]
  python port/tools/patch_skyaesthetics_exoconfig_26_4.py --self-test [jar_or_mods_dir] [--asm-dir DIR]

Exit codes:
  --check:     0 already patched, 1 unpatched, 2 invalid jar or unexpected bytecode
  --apply:     0 patched or already patched, 2 error
  --self-test: 0 all checks and JVM unit tests passed, 1 failure
"""
from __future__ import annotations

import argparse
import io
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jar_tools import (
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
    write_zip_entry,
)

JAR_NAME = "SkyAesthetics-Suite-26.4.jar"
POST_VAL_CLASS = "fr/tathan/exoconfig/common/post_validation/PostValidationUtils.class"
CONFIG_LOADER_CLASS = "fr/tathan/exoconfig/common/loader/ConfigLoader.class"

# Compile-only stubs used solely to compile the replacement ConfigLoader donor methods
# with `javac --release 21 -XDstringConcat=inline` (zero runtime dependency on MC/Gson/SLF4J
# when running `--check` or `--apply`).
DONOR_COMPILE_STUBS: dict[str, str] = {
    "com/google/gson/Gson.java": r"""
package com.google.gson;
public class Gson {
    public <T> T fromJson(String json, Class<T> classOfT) { return null; }
    public String toJson(Object src) { return "{}"; }
}
""",
    "org/slf4j/Logger.java": r"""
package org.slf4j;
public interface Logger {
    void warn(String format, Object arg1, Object arg2);
}
""",
    "fr/tathan/exoconfig/ExoConfig.java": r"""
package fr.tathan.exoconfig;
import com.google.gson.Gson;
import org.slf4j.Logger;
public final class ExoConfig {
    public static final Logger LOG = null;
    public static Gson getGson() { return null; }
}
""",
    "fr/tathan/exoconfig/common/infos/ConfigInfos.java": r"""
package fr.tathan.exoconfig.common.infos;
import java.lang.annotation.Retention;
import java.lang.annotation.RetentionPolicy;
@Retention(RetentionPolicy.RUNTIME)
public @interface ConfigInfos {
    String name();
}
""",
    "fr/tathan/exoconfig/common/utils/Utils.java": r"""
package fr.tathan.exoconfig.common.utils;
import fr.tathan.exoconfig.common.infos.ConfigInfos;
public class Utils {
    public static ConfigInfos getConfigInfos(Class<?> clazz) { return null; }
}
""",
    "fr/tathan/exoconfig/platform/PlatformHelper.java": r"""
package fr.tathan.exoconfig.platform;
import java.nio.file.Path;
public class PlatformHelper {
    public static Path getConfigPath() { return null; }
}
""",
}

# Donor Java source for fr.tathan.exoconfig.common.loader.ConfigLoader methods.
# Compiled with `--release 21 -XDstringConcat=inline` so javac produces exact compressed
# StackMapTable frames with classfile major <= 65 and zero BootstrapMethods.
CONFIG_LOADER_DONOR_JAVA = r"""
package fr.tathan.exoconfig.common.loader;

import com.google.gson.Gson;
import fr.tathan.exoconfig.ExoConfig;
import fr.tathan.exoconfig.common.infos.ConfigInfos;
import fr.tathan.exoconfig.common.utils.Utils;
import fr.tathan.exoconfig.platform.PlatformHelper;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.NoSuchFileException;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;

public class ConfigLoader {
    public ConfigLoader() {
    }

    @SuppressWarnings("unchecked")
    public static <T> T loadOrGenerateDefaults(Object config) {
        if (config == null) {
            return null;
        }
        synchronized (ConfigLoader.class) {
            Path configDir = PlatformHelper.getConfigPath();
            Class<T> configClass = (Class<T>) config.getClass();
            ConfigInfos configInfos = Utils.getConfigInfos(configClass);
            Path systemsFile;
            if (configInfos != null) {
                systemsFile = configDir.resolve(configInfos.name().concat(".json"));
            } else {
                systemsFile = PlatformHelper.getConfigPath().resolve(configClass.getName().concat(".json"));
            }

            Gson gson = oalgo$getGson();
            String failureReason = null;
            boolean missingFile = false;

            try {
                String raw = Files.readString(systemsFile, StandardCharsets.UTF_8);
                if (!raw.isEmpty() && raw.charAt(0) == '\uFEFF') {
                    raw = raw.substring(1);
                }
                if (raw.isBlank()) {
                    failureReason = "file is empty or blank";
                } else if (raw.indexOf('\0') >= 0) {
                    failureReason = "file contains NUL bytes";
                } else {
                    T newConfig = gson.fromJson(raw, configClass);
                    if (newConfig == null) {
                        failureReason = "JSON deserialized to null";
                    } else if (!configClass.isInstance(newConfig)) {
                        failureReason = "JSON deserialized to incompatible type";
                    } else {
                        String normalized = gson.toJson(newConfig);
                        if (normalized != null && !normalized.isBlank() && !"null".equals(normalized.trim())) {
                            if (!normalized.equals(raw)) {
                                try {
                                    oalgo$writeJsonAtomically(systemsFile, normalized);
                                } catch (Exception writeEx) {
                                    oalgo$warn(
                                        "Failed to rewrite normalized ExoConfig file '{}': {}",
                                        systemsFile,
                                        writeEx.toString()
                                    );
                                }
                            }
                        }
                        return newConfig;
                    }
                }
            } catch (NoSuchFileException missing) {
                missingFile = true;
            } catch (Exception ex) {
                failureReason = ex.toString();
            }

            if (!missingFile) {
                oalgo$warn(
                    "ExoConfig file '{}' is truncated or corrupt ({}); regenerating defaults.",
                    systemsFile,
                    failureReason != null ? failureReason : "unknown error"
                );
            }

            try {
                String defaultsJson = gson.toJson(config);
                oalgo$writeJsonAtomically(systemsFile, defaultsJson);
            } catch (Exception writeEx) {
                oalgo$warn("Failed to regenerate default ExoConfig file '{}': {}", systemsFile, writeEx.toString());
            }
            return (T) config;
        }
    }

    private static Gson oalgo$getGson() {
        for (int attempt = 0; attempt < 4; attempt++) {
            try {
                return ExoConfig.getGson();
            } catch (RuntimeException ex) {
                if (attempt == 3) {
                    throw ex;
                }
                Thread.yield();
            }
        }
        return ExoConfig.getGson();
    }

    private static void oalgo$writeJsonAtomically(Path target, String json) throws IOException {
        if (json == null || json.isBlank() || "null".equals(json.trim())) {
            throw new IOException("Refusing to write null or blank JSON");
        }
        Path abs = target.toAbsolutePath();
        Path parent = abs.getParent();
        if (parent != null) {
            Files.createDirectories(parent);
        }
        Path tmpDir = parent != null ? parent : Path.of(".");
        Path fn = abs.getFileName();
        String baseName = fn != null ? fn.toString() : "exoconfig";
        Path tmp = Files.createTempFile(tmpDir, ".exoconfig-".concat(baseName).concat("."), ".tmp");
        try {
            Files.writeString(tmp, json, StandardCharsets.UTF_8);
            try {
                Files.move(tmp, abs, StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE);
            } catch (IOException atomicEx) {
                Files.move(tmp, abs, StandardCopyOption.REPLACE_EXISTING);
            }
        } finally {
            try {
                Files.deleteIfExists(tmp);
            } catch (IOException ignored) {
            }
        }
    }

    private static void oalgo$warn(String fmt, Object arg1, Object arg2) {
        if (ExoConfig.LOG != null) {
            ExoConfig.LOG.warn(fmt, arg1, arg2);
        }
    }

    private static boolean oalgo$exoconfigSafeLoadPatched() {
        return true;
    }
}
"""

JAVA_PATCHER = r"""
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Set;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchSkyAestheticsExoConfig {
    static final String POST_VAL_NAME = "fr/tathan/exoconfig/common/post_validation/PostValidationUtils";
    static final String POST_VAL_METHOD = "postValidate";
    static final String POST_VAL_DESC = "(Ljava/lang/Object;)V";
    static final String POST_VAL_MARKER = "oalgo$exoconfigNullGuardPatched";
    static final String MARKER_DESC = "()Z";

    static final String LOADER_NAME = "fr/tathan/exoconfig/common/loader/ConfigLoader";
    static final String LOADER_METHOD = "loadOrGenerateDefaults";
    static final String LOADER_DESC = "(Ljava/lang/Object;)Ljava/lang/Object;";
    static final String LOADER_MARKER = "oalgo$exoconfigSafeLoadPatched";
    static final String ATOMIC_HELPER = "oalgo$writeJsonAtomically";
    static final String ATOMIC_HELPER_DESC = "(Ljava/nio/file/Path;Ljava/lang/String;)V";
    static final String[] DONOR_HELPERS = {
        "oalgo$getGson",
        "oalgo$writeJsonAtomically",
        "oalgo$warn",
        "oalgo$exoconfigSafeLoadPatched"
    };

    static boolean isRealInsn(AbstractInsnNode n) {
        int t = n.getType();
        return t != AbstractInsnNode.LABEL
            && t != AbstractInsnNode.LINE
            && t != AbstractInsnNode.FRAME;
    }

    static List<AbstractInsnNode> realInsns(InsnList list) {
        List<AbstractInsnNode> out = new ArrayList<>();
        for (AbstractInsnNode n = list.getFirst(); n != null; n = n.getNext()) {
            if (isRealInsn(n)) {
                out.add(n);
            }
        }
        return out;
    }

    static MethodNode findUniqueMethod(ClassNode cn, String name, String desc) {
        MethodNode found = null;
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && m.desc.equals(desc)) {
                if (found != null) {
                    throw new IllegalStateException("Duplicate method: " + cn.name + "." + name + desc);
                }
                found = m;
            }
        }
        return found;
    }

    static void assertUniqueMembers(ClassNode cn) {
        Set<String> fields = new HashSet<>();
        for (FieldNode f : cn.fields) {
            String key = f.name + ":" + f.desc;
            if (!fields.add(key)) {
                throw new IllegalStateException("Duplicate field in " + cn.name + ": " + key);
            }
        }
        Set<String> methods = new HashSet<>();
        for (MethodNode m : cn.methods) {
            String key = m.name + m.desc;
            if (!methods.add(key)) {
                throw new IllegalStateException("Duplicate method in " + cn.name + ": " + key);
            }
        }
    }

    static byte[] writeAndVerify(ClassReader cr, ClassNode cn) throws Exception {
        assertUniqueMembers(cn);
        // HARD INVARIANT: COMPUTE_MAXS ONLY — never COMPUTE_FRAMES or EXPAND_FRAMES!
        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(new CheckClassAdapter(cw, true));
        byte[] out = cw.toByteArray();

        ClassReader outCr = new ClassReader(out);
        outCr.accept(new CheckClassAdapter(new ClassWriter(0), true), 0);
        ClassNode outCn = new ClassNode(Opcodes.ASM9);
        outCr.accept(outCn, 0);
        assertUniqueMembers(outCn);
        if ((outCn.version & 0xFFFF) > Opcodes.V25) {
            throw new IllegalStateException("Class major version > 69: " + (outCn.version & 0xFFFF));
        }
        for (MethodNode m : outCn.methods) {
            if (m.instructions != null && m.instructions.size() > 0) {
                new Analyzer<>(new BasicVerifier()).analyze(outCn.name, m);
            }
        }
        return out;
    }

    static boolean hasCall(MethodNode m, int opcode, String owner, String name, String desc) {
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                && mi.getOpcode() == opcode
                && mi.owner.equals(owner)
                && mi.name.equals(name)
                && (desc == null || mi.desc.equals(desc))) {
                return true;
            }
        }
        return false;
    }

    static boolean isPostValPatched(ClassNode cn) {
        if (findUniqueMethod(cn, POST_VAL_MARKER, MARKER_DESC) == null) {
            return false;
        }
        MethodNode m = findUniqueMethod(cn, POST_VAL_METHOD, POST_VAL_DESC);
        if (m == null) {
            return false;
        }
        List<AbstractInsnNode> seq = realInsns(m.instructions);
        if (seq.size() < 5) {
            return false;
        }
        if (!(seq.get(0) instanceof VarInsnNode v0) || v0.getOpcode() != Opcodes.ALOAD || v0.var != 0) {
            return false;
        }
        if (!(seq.get(1) instanceof JumpInsnNode j) || j.getOpcode() != Opcodes.IFNONNULL) {
            return false;
        }
        if (seq.get(2).getOpcode() != Opcodes.RETURN) {
            return false;
        }
        if (!(seq.get(3) instanceof VarInsnNode v3) || v3.getOpcode() != Opcodes.ALOAD || v3.var != 0) {
            return false;
        }
        return seq.get(4) instanceof MethodInsnNode mi
            && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
            && mi.owner.equals("java/lang/Object")
            && mi.name.equals("getClass")
            && mi.desc.equals("()Ljava/lang/Class;");
    }

    static void verifyPostValUnpatched(ClassNode cn) {
        MethodNode m = findUniqueMethod(cn, POST_VAL_METHOD, POST_VAL_DESC);
        if (m == null) {
            throw new IllegalStateException("Missing method " + POST_VAL_NAME + "." + POST_VAL_METHOD + POST_VAL_DESC);
        }
        List<AbstractInsnNode> seq = realInsns(m.instructions);
        if (seq.size() < 3) {
            throw new IllegalStateException("postValidate too short: " + seq.size());
        }
        if (!(seq.get(0) instanceof VarInsnNode v0) || v0.getOpcode() != Opcodes.ALOAD || v0.var != 0) {
            throw new IllegalStateException("postValidate does not start with ALOAD 0");
        }
        if (!(seq.get(1) instanceof MethodInsnNode mi)
            || mi.getOpcode() != Opcodes.INVOKEVIRTUAL
            || !mi.owner.equals("java/lang/Object")
            || !mi.name.equals("getClass")
            || !mi.desc.equals("()Ljava/lang/Class;")) {
            throw new IllegalStateException("postValidate instruction 1 is not Object.getClass()");
        }
    }

    static byte[] patchPostVal(byte[] input) throws Exception {
        ClassReader cr = new ClassReader(input);
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        cr.accept(cn, 0);
        if (!POST_VAL_NAME.equals(cn.name)) {
            throw new IllegalStateException("Unexpected class name: " + cn.name);
        }
        if (isPostValPatched(cn)) {
            return null;
        }
        verifyPostValUnpatched(cn);

        MethodNode m = findUniqueMethod(cn, POST_VAL_METHOD, POST_VAL_DESC);
        LabelNode nonNull = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new JumpInsnNode(Opcodes.IFNONNULL, nonNull));
        guard.add(new InsnNode(Opcodes.RETURN));
        guard.add(nonNull);
        guard.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        m.instructions.insert(guard);

        if (findUniqueMethod(cn, POST_VAL_MARKER, MARKER_DESC) == null) {
            MethodNode marker = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                POST_VAL_MARKER,
                MARKER_DESC,
                null,
                null
            );
            marker.instructions.add(new InsnNode(Opcodes.ICONST_1));
            marker.instructions.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(marker);
        }

        byte[] out = writeAndVerify(cr, cn);
        ClassNode checkCn = new ClassNode(Opcodes.ASM9);
        new ClassReader(out).accept(checkCn, 0);
        if (!isPostValPatched(checkCn)) {
            throw new IllegalStateException("Post-patch verification failed for PostValidationUtils");
        }
        return out;
    }

    static boolean isConfigLoaderPatched(ClassNode cn) {
        if (findUniqueMethod(cn, LOADER_MARKER, MARKER_DESC) == null) {
            return false;
        }
        if (findUniqueMethod(cn, ATOMIC_HELPER, ATOMIC_HELPER_DESC) == null) {
            return false;
        }
        MethodNode m = findUniqueMethod(cn, LOADER_METHOD, LOADER_DESC);
        if (m == null) {
            return false;
        }
        boolean usesReadString = hasCall(
            m, Opcodes.INVOKESTATIC, "java/nio/file/Files", "readString",
            "(Ljava/nio/file/Path;Ljava/nio/charset/Charset;)Ljava/lang/String;"
        );
        boolean usesAtomicWrite = hasCall(m, Opcodes.INVOKESTATIC, LOADER_NAME, ATOMIC_HELPER, ATOMIC_HELPER_DESC);
        boolean usesFileWriter = hasCall(m, Opcodes.INVOKESPECIAL, "java/io/FileWriter", "<init>", null);
        boolean usesPrintStackTrace = hasCall(m, Opcodes.INVOKEVIRTUAL, "java/lang/Exception", "printStackTrace", "()V");
        return usesReadString && usesAtomicWrite && !usesFileWriter && !usesPrintStackTrace;
    }

    static void verifyConfigLoaderUnpatched(ClassNode cn) {
        MethodNode m = findUniqueMethod(cn, LOADER_METHOD, LOADER_DESC);
        if (m == null) {
            throw new IllegalStateException("Missing method " + LOADER_NAME + "." + LOADER_METHOD + LOADER_DESC);
        }
        boolean usesFromJson = hasCall(
            m, Opcodes.INVOKEVIRTUAL, "com/google/gson/Gson", "fromJson",
            "(Ljava/io/Reader;Ljava/lang/Class;)Ljava/lang/Object;"
        );
        boolean usesFileWriter = hasCall(m, Opcodes.INVOKESPECIAL, "java/io/FileWriter", "<init>", "(Ljava/io/File;)V");
        if (!usesFromJson || !usesFileWriter) {
            throw new IllegalStateException(
                "Unexpected ConfigLoader.loadOrGenerateDefaults shape: fromJson="
                + usesFromJson + " fileWriter=" + usesFileWriter
            );
        }
    }

    static byte[] patchConfigLoader(byte[] input, byte[] donorBytes) throws Exception {
        ClassReader cr = new ClassReader(input);
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        cr.accept(cn, 0);
        if (!LOADER_NAME.equals(cn.name)) {
            throw new IllegalStateException("Unexpected class name: " + cn.name);
        }
        if (isConfigLoaderPatched(cn)) {
            return null;
        }
        verifyConfigLoaderUnpatched(cn);

        ClassReader donorCr = new ClassReader(donorBytes);
        ClassNode donorCn = new ClassNode(Opcodes.ASM9);
        donorCr.accept(donorCn, 0);
        if (!LOADER_NAME.equals(donorCn.name)) {
            throw new IllegalStateException("Unexpected donor class name: " + donorCn.name);
        }

        MethodNode donorMain = findUniqueMethod(donorCn, LOADER_METHOD, LOADER_DESC);
        if (donorMain == null) {
            throw new IllegalStateException("Donor missing " + LOADER_METHOD + LOADER_DESC);
        }

        // Replace loadOrGenerateDefaults in-place, preserving original signature/flags.
        int targetIdx = -1;
        for (int i = 0; i < cn.methods.size(); i++) {
            MethodNode m = cn.methods.get(i);
            if (m.name.equals(LOADER_METHOD) && m.desc.equals(LOADER_DESC)) {
                targetIdx = i;
                break;
            }
        }
        if (targetIdx < 0) {
            throw new IllegalStateException("Missing target method in ConfigLoader");
        }
        MethodNode origMain = cn.methods.get(targetIdx);
        donorMain.access = origMain.access;
        donorMain.signature = origMain.signature;
        donorMain.exceptions = origMain.exceptions;
        cn.methods.set(targetIdx, donorMain);

        // Add private static helper methods (guarding against duplicates).
        for (String helperName : DONOR_HELPERS) {
            MethodNode helper = null;
            for (MethodNode dm : donorCn.methods) {
                if (dm.name.equals(helperName)) {
                    helper = dm;
                    break;
                }
            }
            if (helper == null) {
                throw new IllegalStateException("Donor missing helper method: " + helperName);
            }
            if (findUniqueMethod(cn, helper.name, helper.desc) == null) {
                helper.access |= Opcodes.ACC_SYNTHETIC;
                cn.methods.add(helper);
            }
        }

        byte[] out = writeAndVerify(cr, cn);
        ClassNode checkCn = new ClassNode(Opcodes.ASM9);
        new ClassReader(out).accept(checkCn, 0);
        if (!isConfigLoaderPatched(checkCn)) {
            throw new IllegalStateException("Post-patch verification failed for ConfigLoader");
        }
        return out;
    }

    public static void main(String[] args) throws Exception {
        if (args.length < 1) {
            throw new IllegalArgumentException("Expected mode --check or --apply");
        }
        String mode = args[0];
        if ("--check".equals(mode)) {
            if (args.length != 3) {
                throw new IllegalArgumentException("Expected --check <postVal.class> <loader.class>");
            }
            ClassNode pvCn = new ClassNode(Opcodes.ASM9);
            new ClassReader(Files.readAllBytes(Path.of(args[1]))).accept(pvCn, 0);
            ClassNode clCn = new ClassNode(Opcodes.ASM9);
            new ClassReader(Files.readAllBytes(Path.of(args[2]))).accept(clCn, 0);
            if (!POST_VAL_NAME.equals(pvCn.name) || !LOADER_NAME.equals(clCn.name)) {
                throw new IllegalStateException("Unexpected class names: " + pvCn.name + ", " + clCn.name);
            }
            boolean pvOk = isPostValPatched(pvCn);
            boolean clOk = isConfigLoaderPatched(clCn);
            if (!pvOk) {
                verifyPostValUnpatched(pvCn);
            }
            if (!clOk) {
                verifyConfigLoaderUnpatched(clCn);
            }
            System.out.println(
                "PostValidationUtils=" + (pvOk ? "PATCHED" : "UNPATCHED")
                + " ConfigLoader=" + (clOk ? "PATCHED" : "UNPATCHED")
            );
            System.exit((pvOk && clOk) ? 0 : 1);
        }
        if ("--apply".equals(mode)) {
            if (args.length != 6) {
                throw new IllegalArgumentException(
                    "Expected --apply <pvIn> <pvOut> <clIn> <clOut> <donorClass>"
                );
            }
            byte[] pvOut = patchPostVal(Files.readAllBytes(Path.of(args[1])));
            if (pvOut != null) {
                Files.write(Path.of(args[2]), pvOut);
            }
            byte[] clOut = patchConfigLoader(
                Files.readAllBytes(Path.of(args[3])),
                Files.readAllBytes(Path.of(args[5]))
            );
            if (clOut != null) {
                Files.write(Path.of(args[4]), clOut);
            }
            System.out.println(
                "PATCHED_PV=" + (pvOut != null) + " PATCHED_CL=" + (clOut != null)
            );
            return;
        }
        throw new IllegalArgumentException("Unknown mode: " + mode);
    }
}
"""

# Minimal Gson stub used only if real Gson is not discovered during JAR-less --self-test.
FALLBACK_GSON_STUB = r"""
package com.google.gson;
public class Gson {
    public <T> T fromJson(String json, Class<T> classOfT) {
        if (json == null) return null;
        String t = json.trim();
        if (t.isEmpty() || "null".equals(t) || t.startsWith("//")) return null;
        if (!t.startsWith("{") || !t.endsWith("}")) {
            throw new RuntimeException("JsonSyntaxException: Expected BEGIN_OBJECT");
        }
        try {
            T inst = classOfT.getDeclaredConstructor().newInstance();
            if (t.contains("\"disableCustomCloud\": true") || t.contains("\"disableCustomCloud\":true")) {
                classOfT.getField("disableCustomCloud").setBoolean(inst, true);
            }
            if (t.contains("\"name\": \"Custom\"")) {
                classOfT.getField("name").set(inst, "Custom");
            }
            return inst;
        } catch (Exception e) {
            throw new RuntimeException(e);
        }
    }

    public String toJson(Object src) {
        if (src == null) return "null";
        try {
            boolean cloud = src.getClass().getField("disableCustomCloud").getBoolean(src);
            return "{\n  \"disableCustomCloud\": " + cloud + "\n}";
        } catch (Exception e) {
            return "{}";
        }
    }
}
"""

JAVA_UNIT_TEST_HARNESS = r"""
import java.io.IOException;
import java.lang.reflect.Method;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;

public final class ExoConfigRuntimeUnitTest {
    static final String PV_DOT = "fr.tathan.exoconfig.common.post_validation.PostValidationUtils";
    static final String CL_DOT = "fr.tathan.exoconfig.common.loader.ConfigLoader";

    static final class ByteMapClassLoader extends ClassLoader {
        private final Map<String, byte[]> defs;

        ByteMapClassLoader(ClassLoader parent, Map<String, byte[]> defs) {
            super(parent);
            this.defs = defs;
        }

        @Override
        protected Class<?> findClass(String name) throws ClassNotFoundException {
            byte[] b = defs.get(name);
            if (b != null) {
                return defineClass(name, b, 0, b.length);
            }
            return super.findClass(name);
        }

        @Override
        protected Class<?> loadClass(String name, boolean resolve) throws ClassNotFoundException {
            if (defs.containsKey(name)) {
                Class<?> c = findLoadedClass(name);
                if (c == null) {
                    c = findClass(name);
                }
                if (resolve) {
                    resolveClass(c);
                }
                return c;
            }
            return super.loadClass(name, resolve);
        }
    }

    static void check(boolean cond, String msg) {
        if (!cond) {
            throw new AssertionError("ASSERTION_FAILED: " + msg);
        }
    }

    static List<String> listTmpFiles(Path dir) throws IOException {
        List<String> out = new ArrayList<>();
        try (var s = Files.list(dir)) {
            s.forEach(p -> {
                String n = p.getFileName().toString();
                if (n.endsWith(".tmp")) {
                    out.add(n);
                }
            });
        }
        return out;
    }

    public static void main(String[] args) throws Exception {
        byte[] pvBytes = Files.readAllBytes(Path.of(args[0]));
        byte[] clBytes = Files.readAllBytes(Path.of(args[1]));
        Path cfgDir = Path.of(args[2]);
        Files.createDirectories(cfgDir);

        fr.tathan.exoconfig.platform.PlatformHelper.TEST_DIR = cfgDir;
        fr.tathan.exoconfig.ExoConfig.WARNS.clear();

        ByteMapClassLoader cl = new ByteMapClassLoader(
            ExoConfigRuntimeUnitTest.class.getClassLoader(),
            Map.of(PV_DOT, pvBytes, CL_DOT, clBytes)
        );
        Class<?> pvCls = Class.forName(PV_DOT, true, cl);
        Class<?> clCls = Class.forName(CL_DOT, true, cl);
        Method postValidate = pvCls.getMethod("postValidate", Object.class);
        Method loadOrGen = clCls.getMethod("loadOrGenerateDefaults", Object.class);

        // 1. PostValidationUtils.postValidate(null) must not throw NPE.
        postValidate.invoke(null, new Object[] { null });

        // 2. PostValidationUtils.postValidate(validObj) still runs PostValidation hook.
        TestSkyConfig validObj = new TestSkyConfig();
        postValidate.invoke(null, validObj);
        check(validObj.validatedCount == 1, "expected postValidation() called once, got " + validObj.validatedCount);

        // 3. ConfigLoader.loadOrGenerateDefaults(null) returns null without NPE.
        check(loadOrGen.invoke(null, new Object[] { null }) == null, "null config must return null");

        Path cfgFile = cfgDir.resolve("sky_aesthetics.json");

        // 4. First run (missing file): creates valid JSON atomically, zero warnings logged.
        Files.deleteIfExists(cfgFile);
        fr.tathan.exoconfig.ExoConfig.WARNS.clear();
        TestSkyConfig def1 = new TestSkyConfig();
        Object res1 = loadOrGen.invoke(null, def1);
        check(res1 == def1, "missing file should return defaults instance");
        check(Files.isRegularFile(cfgFile), "missing file should be created");
        check(fr.tathan.exoconfig.ExoConfig.WARNS.isEmpty(),
            "missing file must not log corrupt warning: " + fr.tathan.exoconfig.ExoConfig.WARNS);
        postValidate.invoke(null, res1);

        // 5. Valid customized JSON preserves user settings.
        Files.writeString(cfgFile, "{\n  \"disableCustomCloud\": true\n}", StandardCharsets.UTF_8);
        fr.tathan.exoconfig.ExoConfig.WARNS.clear();
        TestSkyConfig resCustom = (TestSkyConfig) loadOrGen.invoke(null, new TestSkyConfig());
        check(resCustom != null && resCustom.disableCustomCloud, "customized JSON value must be preserved");
        check(fr.tathan.exoconfig.ExoConfig.WARNS.isEmpty(),
            "valid JSON must not warn: " + fr.tathan.exoconfig.ExoConfig.WARNS);

        // 6. UTF-8 BOM-prefixed valid JSON parses cleanly.
        Files.writeString(cfgFile, "\uFEFF{\n  \"disableCustomCloud\": true\n}", StandardCharsets.UTF_8);
        fr.tathan.exoconfig.ExoConfig.WARNS.clear();
        TestSkyConfig resBom = (TestSkyConfig) loadOrGen.invoke(null, new TestSkyConfig());
        check(resBom != null && resBom.disableCustomCloud, "BOM-prefixed valid JSON must be preserved");

        // 7. Corrupt / truncated / empty / null cases must ALL recover defaults with warning and zero crash.
        String[][] corruptCases = new String[][] {
            {"empty_0bytes", ""},
            {"whitespace_only", "   \r\n\t  "},
            {"literal_null", "null"},
            {"comment_only", "// only comment\n"},
            {"truncated_open", "{"},
            {"truncated_mid", "{\n  \"disabledSkies\": [\"bad_sky"},
            {"bare_string", "corrupt"},
            {"quoted_string", "\"not an object\""},
            {"number_root", "123"},
            {"array_root", "[]"},
            {"concat_json", "{}{}"},
            {"trailing_garbage", "{} trailing"},
            {"nul_bytes", "\0\0\0\0"},
            {"embedded_nul", "{\"disableCustomCloud\":true}\0"},
        };
        for (String[] tc : corruptCases) {
            String label = tc[0];
            String payload = tc[1];
            Files.writeString(cfgFile, payload, StandardCharsets.UTF_8);
            fr.tathan.exoconfig.ExoConfig.WARNS.clear();

            TestSkyConfig defObj = new TestSkyConfig();
            TestSkyConfig loaded = (TestSkyConfig) loadOrGen.invoke(null, defObj);
            check(loaded != null, label + ": loaded must never be null");
            check(loaded == defObj, label + ": must return default config on recovery");
            check(!fr.tathan.exoconfig.ExoConfig.WARNS.isEmpty(), label + ": must log recovery warning");

            postValidate.invoke(null, loaded);
            check(loaded.validatedCount == 1, label + ": postValidate must run on recovered defaults");

            String disk = Files.readString(cfgFile, StandardCharsets.UTF_8);
            check(!disk.isBlank() && !"null".equals(disk.trim()) && disk.contains("disableCustomCloud"),
                label + ": disk file must contain regenerated defaults, got: " + disk);

            // Re-loading the regenerated file must succeed cleanly with zero warnings!
            fr.tathan.exoconfig.ExoConfig.WARNS.clear();
            TestSkyConfig reloaded = (TestSkyConfig) loadOrGen.invoke(null, new TestSkyConfig());
            check(reloaded != null && !reloaded.disableCustomCloud, label + ": reload after recovery failed");
            check(fr.tathan.exoconfig.ExoConfig.WARNS.isEmpty(),
                label + ": reload after recovery must not warn: " + fr.tathan.exoconfig.ExoConfig.WARNS);
        }

        // 8. Invalid raw UTF-8 bytes must also recover cleanly.
        Files.write(cfgFile, new byte[] { (byte) 0xFF, (byte) 0xFE, 0x00, 0x01 });
        fr.tathan.exoconfig.ExoConfig.WARNS.clear();
        TestSkyConfig defUtf = new TestSkyConfig();
        TestSkyConfig loadedUtf = (TestSkyConfig) loadOrGen.invoke(null, defUtf);
        check(loadedUtf == defUtf, "invalid UTF-8 must recover defaults");
        check(!fr.tathan.exoconfig.ExoConfig.WARNS.isEmpty(), "invalid UTF-8 must log warning");
        postValidate.invoke(null, loadedUtf);

        // 9. Zero leftover .tmp files in config directory.
        List<String> tmps = listTmpFiles(cfgDir);
        check(tmps.isEmpty(), "leftover temp files found: " + tmps);

        System.out.println("UNIT_TESTS=PASS cases=" + (corruptCases.length + 7));
    }
}
"""

JAVA_RUNTIME_TEST_STUBS: dict[str, str] = {
    "org/slf4j/Logger.java": r"""
package org.slf4j;
public interface Logger {
    void warn(String format, Object arg1, Object arg2);
}
""",
    "fr/tathan/exoconfig/ExoConfig.java": r"""
package fr.tathan.exoconfig;
import com.google.gson.Gson;
import java.util.ArrayList;
import java.util.List;
import org.slf4j.Logger;
public final class ExoConfig {
    public static final List<String> WARNS = new ArrayList<>();
    public static final Logger LOG = (fmt, a1, a2) -> WARNS.add(fmt + " | " + a1 + " | " + a2);
    public static Gson TEST_GSON = new Gson();
    public static Gson getGson() { return TEST_GSON; }
}
""",
    "fr/tathan/exoconfig/platform/PlatformHelper.java": r"""
package fr.tathan.exoconfig.platform;
import java.nio.file.Path;
public class PlatformHelper {
    public static Path TEST_DIR;
    public static Path getConfigPath() { return TEST_DIR; }
}
""",
    "fr/tathan/exoconfig/common/post_validation/PostValidation.java": r"""
package fr.tathan.exoconfig.common.post_validation;
public interface PostValidation {
    void postValidation();
}
""",
    "fr/tathan/exoconfig/common/types/ConfigType.java": r"""
package fr.tathan.exoconfig.common.types;
public interface ConfigType<T> {
    void postValidation();
}
""",
    "fr/tathan/exoconfig/common/post_validation/ValidationErrorHandler.java": r"""
package fr.tathan.exoconfig.common.post_validation;
public enum ValidationErrorHandler {
    THROW,
    DEFAULT
}
""",
    "fr/tathan/exoconfig/common/infos/ConfigInfos.java": r"""
package fr.tathan.exoconfig.common.infos;
import fr.tathan.exoconfig.common.post_validation.ValidationErrorHandler;
import java.lang.annotation.Retention;
import java.lang.annotation.RetentionPolicy;
@Retention(RetentionPolicy.RUNTIME)
public @interface ConfigInfos {
    String name();
    ValidationErrorHandler errorHandling() default ValidationErrorHandler.THROW;
    @Retention(RetentionPolicy.RUNTIME)
    @interface PossibleStringValues { String[] value(); }
    @Retention(RetentionPolicy.RUNTIME)
    @interface PossibleIntValues { int[] value(); }
}
""",
    "fr/tathan/exoconfig/common/utils/Utils.java": r"""
package fr.tathan.exoconfig.common.utils;
import fr.tathan.exoconfig.common.infos.ConfigInfos;
public class Utils {
    public static ConfigInfos getConfigInfos(Class<?> clazz) {
        return clazz.getAnnotation(ConfigInfos.class);
    }
}
""",
    "TestSkyConfig.java": r"""
import fr.tathan.exoconfig.common.infos.ConfigInfos;
import fr.tathan.exoconfig.common.post_validation.PostValidation;
@ConfigInfos(name = "sky_aesthetics")
public class TestSkyConfig implements PostValidation {
    public boolean disableCustomCloud = false;
    public transient int validatedCount = 0;
    @Override
    public void postValidation() {
        validatedCount++;
    }
}
""",
}

JAVA_SYNTHETIC_UNPATCHED: dict[str, str] = {
    "fr/tathan/exoconfig/common/post_validation/PostValidationUtils.java": r"""
package fr.tathan.exoconfig.common.post_validation;
import java.lang.reflect.Field;
public class PostValidationUtils {
    public static <T> void postValidate(T configInstance) {
        Class<?> clazz = configInstance.getClass();
        Field[] fields = clazz.getFields();
        if (configInstance instanceof PostValidation pv) {
            pv.postValidation();
        }
        for (Field f : fields) {
            try {
                f.get(configInstance);
            } catch (IllegalAccessException e) {
                throw new RuntimeException(e);
            }
        }
    }
}
""",
    "fr/tathan/exoconfig/common/loader/ConfigLoader.java": r"""
package fr.tathan.exoconfig.common.loader;
import fr.tathan.exoconfig.ExoConfig;
import fr.tathan.exoconfig.common.infos.ConfigInfos;
import fr.tathan.exoconfig.common.utils.Utils;
import fr.tathan.exoconfig.platform.PlatformHelper;
import java.io.BufferedReader;
import java.io.File;
import java.io.FileWriter;
import java.nio.file.Files;
import java.nio.file.NoSuchFileException;
import java.nio.file.Path;
public class ConfigLoader {
    @SuppressWarnings("unchecked")
    public static <T> T loadOrGenerateDefaults(Object config) {
        Path systemsFile = PlatformHelper.getConfigPath();
        Class<T> configClass = (Class<T>) config.getClass();
        ConfigInfos configInfos = Utils.getConfigInfos(configClass);
        if (configInfos != null) {
            systemsFile = systemsFile.resolve(configInfos.name() + ".json");
        } else {
            systemsFile = PlatformHelper.getConfigPath().resolve(configClass.getName() + ".json");
        }
        try {
            BufferedReader reader = Files.newBufferedReader(systemsFile);
            T newConfig = ExoConfig.getGson().fromJson(reader, configClass);
            FileWriter writer = new FileWriter(systemsFile.toFile());
            ExoConfig.getGson().toJson(newConfig, writer);
            writer.close();
            return newConfig;
        } catch (Exception e) {
            if (!(e instanceof NoSuchFileException)) {
                e.printStackTrace();
            }
            try {
                File folder = systemsFile.toFile().getParentFile();
                if (!folder.exists()) {
                    folder.mkdirs();
                }
                FileWriter writer = new FileWriter(systemsFile.toFile());
                ExoConfig.getGson().toJson(config, writer);
                writer.close();
            } catch (Exception e1) {
                e1.printStackTrace();
            }
            return (T) config;
        }
    }
}
""",
}


def resolve_jar(path: Path) -> Path:
    return path / JAR_NAME if path.is_dir() else path


def validate_jar_has_targets(jar_path: Path) -> None:
    if not jar_path.is_file():
        raise FileNotFoundError(f"JAR not found: {jar_path}")
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        missing = [c for c in (POST_VAL_CLASS, CONFIG_LOADER_CLASS) if c not in names]
        if missing:
            raise KeyError(f"Missing target class(es) in {jar_path.name}: {', '.join(missing)}")


def compile_patcher_and_donor(tmp: Path, asm_cp: str) -> tuple[str, Path]:
    """Compile ASM patcher tool and donor ConfigLoader class into tmp."""
    javac, _ = find_java_tools()

    patcher_dir = tmp / "patcher_classes"
    patcher_dir.mkdir(parents=True, exist_ok=True)
    patcher_src = tmp / "PatchSkyAestheticsExoConfig.java"
    patcher_src.write_text(JAVA_PATCHER, encoding="utf-8")
    res_p = subprocess.run(
        [javac, "-cp", asm_cp, "-d", str(patcher_dir), str(patcher_src)],
        capture_output=True,
        text=True,
    )
    if res_p.returncode != 0:
        raise RuntimeError(f"javac patcher failed:\n{res_p.stdout}\n{res_p.stderr}")

    donor_src_root = tmp / "donor_src"
    donor_classes = tmp / "donor_classes"
    donor_classes.mkdir(parents=True, exist_ok=True)
    java_files: list[str] = []
    for rel, content in DONOR_COMPILE_STUBS.items():
        f = donor_src_root / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(content, encoding="utf-8")
        java_files.append(str(f))
    donor_file = donor_src_root / "fr/tathan/exoconfig/common/loader/ConfigLoader.java"
    donor_file.parent.mkdir(parents=True, exist_ok=True)
    donor_file.write_text(CONFIG_LOADER_DONOR_JAVA, encoding="utf-8")
    java_files.append(str(donor_file))

    res_d = subprocess.run(
        [javac, "--release", "21", "-XDstringConcat=inline", "-d", str(donor_classes), *java_files],
        capture_output=True,
        text=True,
    )
    if res_d.returncode != 0:
        raise RuntimeError(f"javac donor failed:\n{res_d.stdout}\n{res_d.stderr}")

    donor_class = donor_classes / CONFIG_LOADER_CLASS
    if not donor_class.is_file():
        raise RuntimeError(f"Compiled donor class missing: {donor_class}")

    return f"{patcher_dir}{os.pathsep}{asm_cp}", donor_class


def rewrite_jar_safe(jar_path: Path, replacements: dict[str, bytes]) -> int:
    tmp_path = jar_path.with_name(jar_path.name + ".oalgo_tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    stripped_sigs = 0
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            seen: set[str] = set()
            with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                for info in zin.infolist():
                    if is_signature_entry(info.filename):
                        stripped_sigs += 1
                        continue
                    if info.filename in seen:
                        raise ValueError(f"Duplicate entry in source jar {jar_path.name}: {info.filename}")
                    seen.add(info.filename)
                    data = replacements.get(info.filename)
                    if data is None:
                        data = zin.read(info.filename)
                    out_info = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                    out_info.external_attr = info.external_attr
                    out_info.create_system = info.create_system
                    out_info.comment = info.comment
                    is_nested_jar = info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar")
                    if info.is_dir() or is_nested_jar or info.compress_type == zipfile.ZIP_STORED:
                        out_info.compress_type = zipfile.ZIP_STORED
                    else:
                        out_info.compress_type = zipfile.ZIP_DEFLATED
                    write_zip_entry(zout, out_info, data)
        with zipfile.ZipFile(tmp_path, "r") as zchk:
            names = zchk.namelist()
            if len(names) != len(set(names)):
                raise ValueError(f"Duplicate entries in output jar {jar_path.name}")
            for info in zchk.infolist():
                if info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar"):
                    if info.compress_type != zipfile.ZIP_STORED:
                        raise ValueError(f"Nested jar not ZIP_STORED: {info.filename}")
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
        return stripped_sigs
    except BaseException:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def verify_nested_jars(jar_path: Path) -> list[str]:
    bad: list[str] = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        for info in zf.infolist():
            if info.filename.endswith(".jar"):
                if info.compress_type != zipfile.ZIP_STORED:
                    bad.append(f"{info.filename}:not_stored")
                    continue
                try:
                    with zipfile.ZipFile(io.BytesIO(zf.read(info.filename)), "r") as nzf:
                        if nzf.testzip() is not None:
                            bad.append(f"{info.filename}:corrupt")
                except zipfile.BadZipFile:
                    bad.append(f"{info.filename}:bad_zip")
    return bad


def check_jar(jar_path: Path, asm_cp: str) -> int:
    validate_jar_has_targets(jar_path)
    _, java = find_java_tools()
    with tempfile.TemporaryDirectory(prefix="skyaes_exoconfig_chk_") as td:
        tmp = Path(td)
        cp, _ = compile_patcher_and_donor(tmp, asm_cp)
        pv_in = tmp / "PostValidationUtils.class"
        cl_in = tmp / "ConfigLoader.class"
        with zipfile.ZipFile(jar_path, "r") as zf:
            pv_in.write_bytes(zf.read(POST_VAL_CLASS))
            cl_in.write_bytes(zf.read(CONFIG_LOADER_CLASS))
        res = subprocess.run(
            [java, "-cp", cp, "PatchSkyAestheticsExoConfig", "--check", str(pv_in), str(cl_in)],
            capture_output=True,
            text=True,
        )
        if res.stdout.strip():
            print(res.stdout.strip())
        if res.stderr.strip():
            print(res.stderr.strip(), file=sys.stderr)
        return res.returncode if res.returncode in (0, 1) else 2


def apply_jar(jar_path: Path, asm_cp: str) -> tuple[bool, str]:
    validate_jar_has_targets(jar_path)
    _, java = find_java_tools()
    with tempfile.TemporaryDirectory(prefix="skyaes_exoconfig_app_") as td:
        tmp = Path(td)
        cp, donor_class = compile_patcher_and_donor(tmp, asm_cp)
        pv_in = tmp / "PostValidationUtils.in.class"
        pv_out = tmp / "PostValidationUtils.out.class"
        cl_in = tmp / "ConfigLoader.in.class"
        cl_out = tmp / "ConfigLoader.out.class"
        with zipfile.ZipFile(jar_path, "r") as zf:
            pv_in.write_bytes(zf.read(POST_VAL_CLASS))
            cl_in.write_bytes(zf.read(CONFIG_LOADER_CLASS))
        res = subprocess.run(
            [
                java,
                "-cp",
                cp,
                "PatchSkyAestheticsExoConfig",
                "--apply",
                str(pv_in),
                str(pv_out),
                str(cl_in),
                str(cl_out),
                str(donor_class),
            ],
            capture_output=True,
            text=True,
        )
        if res.returncode != 0:
            raise RuntimeError(f"PatchSkyAestheticsExoConfig failed:\n{res.stdout}\n{res.stderr}")
        replacements: dict[str, bytes] = {}
        if pv_out.is_file():
            replacements[POST_VAL_CLASS] = pv_out.read_bytes()
        if cl_out.is_file():
            replacements[CONFIG_LOADER_CLASS] = cl_out.read_bytes()
        log = res.stdout.strip()
        if not replacements:
            return False, log
        stripped = rewrite_jar_safe(jar_path, replacements)
        if stripped:
            log += f" stripped_sigs={stripped}"
        return True, log


def _find_real_gson_jar() -> Path | None:
    """Locate a real Gson jar in standard local library caches for deeper --self-test coverage."""
    candidates: list[Path] = []
    if os.environ.get("LOCALAPPDATA"):
        candidates.append(Path(os.environ["LOCALAPPDATA"]) / "OalgoCraft" / "_client" / "libraries" / "com" / "google" / "code" / "gson")
    candidates.append(Path.home() / "Documents" / "OalgoCraft Server" / "libraries" / "com" / "google" / "code" / "gson")
    gradle = Path(os.environ.get("GRADLE_USER_HOME") or Path.home() / ".gradle")
    candidates.append(gradle / "caches" / "modules-2" / "files-2.1" / "com.google.code.gson" / "gson")
    for base in candidates:
        if base.is_dir():
            jars = sorted(base.rglob("gson-*.jar"), reverse=True)
            for j in jars:
                if not j.name.endswith(("-sources.jar", "-javadoc.jar")):
                    return j
    return None


def run_runtime_unit_tests(pv_bytes: bytes, cl_bytes: bytes) -> str:
    """Run JVM runtime unit tests with -Xverify:all against the actual patched classes."""
    javac, java = find_java_tools()
    real_gson = _find_real_gson_jar()
    with tempfile.TemporaryDirectory(prefix="skyaes_exoconfig_ut_") as td:
        tmp = Path(td)
        src_root = tmp / "src"
        classes_dir = tmp / "classes"
        cfg_dir = tmp / "cfg"
        classes_dir.mkdir(parents=True, exist_ok=True)
        java_files: list[str] = []
        for rel, content in JAVA_RUNTIME_TEST_STUBS.items():
            f = src_root / rel
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(content, encoding="utf-8")
            java_files.append(str(f))
        if real_gson is None:
            gf = src_root / "com/google/gson/Gson.java"
            gf.parent.mkdir(parents=True, exist_ok=True)
            gf.write_text(FALLBACK_GSON_STUB, encoding="utf-8")
            java_files.append(str(gf))
        harness = src_root / "ExoConfigRuntimeUnitTest.java"
        harness.write_text(JAVA_UNIT_TEST_HARNESS, encoding="utf-8")
        java_files.append(str(harness))

        cp_compile = str(real_gson) if real_gson else ""
        cmd_c = [javac, "-d", str(classes_dir)]
        if cp_compile:
            cmd_c.extend(["-cp", cp_compile])
        cmd_c.extend(java_files)
        res_c = subprocess.run(cmd_c, capture_output=True, text=True)
        if res_c.returncode != 0:
            raise RuntimeError(f"unit-test javac failed:\n{res_c.stdout}\n{res_c.stderr}")

        pv_path = tmp / "PostValidationUtils.patched.class"
        cl_path = tmp / "ConfigLoader.patched.class"
        pv_path.write_bytes(pv_bytes)
        cl_path.write_bytes(cl_bytes)

        run_cp = f"{classes_dir}{os.pathsep}{real_gson}" if real_gson else str(classes_dir)
        res_r = subprocess.run(
            [java, "-Xverify:all", "-cp", run_cp, "ExoConfigRuntimeUnitTest", str(pv_path), str(cl_path), str(cfg_dir)],
            capture_output=True,
            text=True,
        )
        if res_r.returncode != 0:
            raise RuntimeError(f"unit-test java failed:\n{res_r.stdout}\n{res_r.stderr}")
        gson_tag = real_gson.name if real_gson else "fallback-stub"
        return f"{res_r.stdout.strip()} gson={gson_tag}"


def build_synthetic_jar(out_jar: Path) -> None:
    """Build a synthetic JAR with unpatched PostValidationUtils and ConfigLoader for JAR-less --self-test."""
    javac, _ = find_java_tools()
    with tempfile.TemporaryDirectory(prefix="skyaes_exoconfig_syn_") as td:
        tmp = Path(td)
        src_root = tmp / "src"
        classes_dir = tmp / "classes"
        classes_dir.mkdir(parents=True, exist_ok=True)
        java_files: list[str] = []
        syn_gson = r"""
package com.google.gson;
import java.io.Reader;
public class Gson {
    public <T> T fromJson(Reader r, Class<T> c) { return null; }
    public void toJson(Object src, Appendable writer) {}
}
"""
        gf = src_root / "com/google/gson/Gson.java"
        gf.parent.mkdir(parents=True, exist_ok=True)
        gf.write_text(syn_gson, encoding="utf-8")
        java_files.append(str(gf))
        for rel, content in JAVA_RUNTIME_TEST_STUBS.items():
            if rel == "TestSkyConfig.java":
                continue
            f = src_root / rel
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(content, encoding="utf-8")
            java_files.append(str(f))
        for rel, content in JAVA_SYNTHETIC_UNPATCHED.items():
            f = src_root / rel
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(content, encoding="utf-8")
            java_files.append(str(f))
        res_c = subprocess.run([javac, "-d", str(classes_dir), *java_files], capture_output=True, text=True)
        if res_c.returncode != 0:
            raise RuntimeError(f"synthetic javac failed:\n{res_c.stdout}\n{res_c.stderr}")
        with zipfile.ZipFile(out_jar, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr(POST_VAL_CLASS, (classes_dir / POST_VAL_CLASS).read_bytes())
            zf.writestr(CONFIG_LOADER_CLASS, (classes_dir / CONFIG_LOADER_CLASS).read_bytes())


def self_test(jar: Path | None, asm_cp: str) -> int:
    with tempfile.TemporaryDirectory(prefix="skyaes_exoconfig_st_") as td:
        tmp = Path(td)
        if jar is None:
            source_jar = tmp / JAR_NAME
            build_synthetic_jar(source_jar)
        else:
            source_jar = jar

        first = tmp / "first.jar"
        second = tmp / "second.jar"
        neg = tmp / "neg.jar"
        shutil.copy2(source_jar, first)
        shutil.copy2(source_jar, second)
        with zipfile.ZipFile(neg, "w") as zf:
            zf.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")

        rc_pre = check_jar(first, asm_cp)
        changed1, log1 = apply_jar(first, asm_cp)
        digest1 = sha256_file(first)
        rc_post = check_jar(first, asm_cp)
        changed2, log2 = apply_jar(first, asm_cp)
        idempotent = (not changed2) and (sha256_file(first) == digest1)

        apply_jar(second, asm_cp)
        deterministic = sha256_file(second) == digest1

        neg_rc = subprocess.run(
            [sys.executable, str(Path(__file__).resolve()), "--check", str(neg)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        ).returncode

        with zipfile.ZipFile(source_jar, "r") as old, zipfile.ZipFile(first, "r") as new:
            expected_names = [n for n in old.namelist() if not is_signature_entry(n)]
            same_names = expected_names == new.namelist()
            other_diff = [
                n for n in expected_names
                if n not in (POST_VAL_CLASS, CONFIG_LOADER_CLASS) and old.read(n) != new.read(n)
            ]
            no_sigs = not any(is_signature_entry(n) for n in new.namelist())
            bad_jij = verify_nested_jars(first)
            bad_zip = new.testzip()
            pv_patched = new.read(POST_VAL_CLASS)
            cl_patched = new.read(CONFIG_LOADER_CLASS)

        ut_out = run_runtime_unit_tests(pv_patched, cl_patched)
        ut_ok = "UNIT_TESTS=PASS" in ut_out

        print(f"APPLY_1: {log1} | APPLY_2: {log2} | {ut_out}")
        print(
            f"SELF_TEST: pre={rc_pre} post={rc_post} changed={changed1} IDEM={idempotent} "
            f"DET={deterministic} NEG_RC={neg_rc} UNIT_OK={ut_ok} names={same_names} "
            f"other_diff={len(other_diff)} no_sigs={no_sigs} bad_jij={bad_jij} testzip={bad_zip}"
        )
        ok = (
            rc_pre in (0, 1)
            and rc_post == 0
            and idempotent
            and deterministic
            and neg_rc == 2
            and ut_ok
            and same_names
            and not other_diff
            and no_sigs
            and not bad_jij
            and bad_zip is None
        )
        return 0 if ok else 1


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Exit 0 iff already patched; never modifies jar")
    mode.add_argument("--apply", action="store_true", help="Apply patch atomically in place (idempotent)")
    mode.add_argument("--self-test", action="store_true", help="Run idempotency, determinism, and JVM unit tests")
    parser.add_argument("--asm-dir", default=None, help="Optional folder containing OW2 ASM 9 jars")
    parser.add_argument("jar", nargs="?", type=Path, help=f"Path to {JAR_NAME} or mods directory")
    args = parser.parse_args()

    try:
        asm_cp = find_asm_classpath(args.asm_dir)
        if args.self_test:
            target = resolve_jar(args.jar) if args.jar is not None else None
            return self_test(target, asm_cp)

        if args.jar is None:
            parser.error("jar argument is required for --check and --apply")
        jar_path = resolve_jar(args.jar)

        if args.check:
            return check_jar(jar_path, asm_cp)

        changed, log = apply_jar(jar_path, asm_cp)
        print(f"APPLY {jar_path.name}: {'PATCHED' if changed else 'ALREADY_APPLIED'} ({log})")
        return 0
    except (FileNotFoundError, KeyError, zipfile.BadZipFile, RuntimeError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
