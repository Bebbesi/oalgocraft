#!/usr/bin/env python3
"""
Idempotent OW2 ASM 9.x performance patcher for /boost Wave D2 (#3165):

1. Super Factory Manager (SFM)-MC26.4-4.34.0.jar:
   - Emits `ca/teamdman/sfm/OalgoSfmFast.class` with static `Direction[] DIRECTIONS`
     and `ConcurrentHashMap<String, Pattern>` cached regex helpers
     (`replaceAll`, `replaceFirst`, `split`, `matches`).
   - Rewrites all `Direction.values()` and `String.{replaceAll,replaceFirst,split,matches}`
     callsites across `ca/teamdman/sfm/**/*.class` (zero StackMapTable changes).
2. Re-Avaritia-neoforge-26.4-1.4.4-release.jar:
   - Emits `committee/nova/mods/avaritia/OalgoAvaritiaFast.class` with static
     `Direction[] DIRECTIONS` and `ConcurrentHashMap<String, Pattern>` cached
     regex helpers (`StringUtils#replaceLine` etc.), preserving existing
     `JeiTooltipDeduplication` reflection cache untouched.
3. AlexsMobs-Suite-26.4.jar (preserves #553 `tame_elephant_tusked.json`!):
   - Emits `com/github/alexthe666/alexsmobs/OalgoAlexsMobsFast.class` with static
     `Direction[] DIRECTIONS`, `EquipmentSlot[] EQUIPMENT_SLOTS`,
     `ConcurrentHashMap<String, Pattern>` regex cache, and `threadLocalRandom()`
     returning `ThreadLocalRandom.current()`.
   - Rewrites `Direction.values()`, `EquipmentSlot.values()`, regex calls, and
     unseeded `new Random()` patterns across `com/github/alexthe666/alexsmobs/**/*.class`.

Uses ClassReader.accept(cn, 0) + ClassWriter.COMPUTE_MAXS + exact explicit
FrameNodes on emitted helper classes, preserves META-INF/jarjar/*.jar as
ZIP_STORED, and validates testzip() is None.

Usage:
    python port/tools/patch_swarm_v23_boost_wave_d2_26_4.py --check <jar>
    python port/tools/patch_swarm_v23_boost_wave_d2_26_4.py --apply <jar>
    python port/tools/patch_swarm_v23_boost_wave_d2_26_4.py --self-test <jar>
"""

from __future__ import annotations

import argparse
import glob
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile

JAVA_ASM_TOOL = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;

public final class WaveD2Patch {
    private static final String DIR_INTERNAL = "net/minecraft/core/Direction";
    private static final String DIR_ARR_DESC = "[Lnet/minecraft/core/Direction;";
    private static final String SLOT_INTERNAL = "net/minecraft/world/entity/EquipmentSlot";
    private static final String SLOT_ARR_DESC = "[Lnet/minecraft/world/entity/EquipmentSlot;";

    private record SuiteSpec(
            String id,
            String pkgPrefix,
            String helperInternal,
            boolean cacheSlots,
            boolean replaceUnseededRandom
    ) {
        String helperEntry() { return helperInternal + ".class"; }
    }

    private static final List<SuiteSpec> SPECS = List.of(
            new SuiteSpec("sfm", "ca/teamdman/sfm/", "ca/teamdman/sfm/OalgoSfmFast", false, false),
            new SuiteSpec("avaritia", "committee/nova/mods/avaritia/", "committee/nova/mods/avaritia/OalgoAvaritiaFast", false, false),
            new SuiteSpec("alexsmobs", "com/github/alexthe666/alexsmobs/", "com/github/alexthe666/alexsmobs/OalgoAlexsMobsFast", true, true)
    );

    private static byte[] buildHelperBytes(SuiteSpec spec) {
        String h = spec.helperInternal();
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cw.visit(Opcodes.V21, Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL | Opcodes.ACC_SUPER,
                h, null, "java/lang/Object", null);

        cw.visitField(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
                "DIRECTIONS", DIR_ARR_DESC, null, null).visitEnd();
        if (spec.cacheSlots()) {
            cw.visitField(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
                    "EQUIPMENT_SLOTS", SLOT_ARR_DESC, null, null).visitEnd();
        }
        cw.visitField(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
                "PATTERNS", "Ljava/util/concurrent/ConcurrentHashMap;", null, null).visitEnd();

        // <clinit>
        MethodVisitor cl = cw.visitMethod(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
        cl.visitCode();
        cl.visitMethodInsn(Opcodes.INVOKESTATIC, DIR_INTERNAL, "values", "()" + DIR_ARR_DESC, false);
        cl.visitFieldInsn(Opcodes.PUTSTATIC, h, "DIRECTIONS", DIR_ARR_DESC);
        if (spec.cacheSlots()) {
            cl.visitMethodInsn(Opcodes.INVOKESTATIC, SLOT_INTERNAL, "values", "()" + SLOT_ARR_DESC, false);
            cl.visitFieldInsn(Opcodes.PUTSTATIC, h, "EQUIPMENT_SLOTS", SLOT_ARR_DESC);
        }
        cl.visitTypeInsn(Opcodes.NEW, "java/util/concurrent/ConcurrentHashMap");
        cl.visitInsn(Opcodes.DUP);
        cl.visitMethodInsn(Opcodes.INVOKESPECIAL, "java/util/concurrent/ConcurrentHashMap", "<init>", "()V", false);
        cl.visitFieldInsn(Opcodes.PUTSTATIC, h, "PATTERNS", "Ljava/util/concurrent/ConcurrentHashMap;");
        cl.visitInsn(Opcodes.RETURN);
        cl.visitMaxs(0, 0);
        cl.visitEnd();

        // private static Pattern pattern(String regex)
        MethodVisitor pm = cw.visitMethod(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                "pattern", "(Ljava/lang/String;)Ljava/util/regex/Pattern;", null, null);
        pm.visitCode();
        Label lMiss = new Label();
        pm.visitFieldInsn(Opcodes.GETSTATIC, h, "PATTERNS", "Ljava/util/concurrent/ConcurrentHashMap;");
        pm.visitVarInsn(Opcodes.ALOAD, 0);
        pm.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap",
                "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false);
        pm.visitTypeInsn(Opcodes.CHECKCAST, "java/util/regex/Pattern");
        pm.visitVarInsn(Opcodes.ASTORE, 1);
        pm.visitVarInsn(Opcodes.ALOAD, 1);
        pm.visitJumpInsn(Opcodes.IFNULL, lMiss);
        pm.visitVarInsn(Opcodes.ALOAD, 1);
        pm.visitInsn(Opcodes.ARETURN);
        pm.visitLabel(lMiss);
        pm.visitFrame(Opcodes.F_APPEND, 1, new Object[]{"java/util/regex/Pattern"}, 0, null);
        pm.visitVarInsn(Opcodes.ALOAD, 0);
        pm.visitMethodInsn(Opcodes.INVOKESTATIC, "java/util/regex/Pattern",
                "compile", "(Ljava/lang/String;)Ljava/util/regex/Pattern;", false);
        pm.visitVarInsn(Opcodes.ASTORE, 1);
        pm.visitFieldInsn(Opcodes.GETSTATIC, h, "PATTERNS", "Ljava/util/concurrent/ConcurrentHashMap;");
        pm.visitVarInsn(Opcodes.ALOAD, 0);
        pm.visitVarInsn(Opcodes.ALOAD, 1);
        pm.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap",
                "putIfAbsent", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false);
        pm.visitInsn(Opcodes.POP);
        pm.visitVarInsn(Opcodes.ALOAD, 1);
        pm.visitInsn(Opcodes.ARETURN);
        pm.visitMaxs(0, 0);
        pm.visitEnd();

        // public static String replaceAll(String src, String regex, String replacement)
        MethodVisitor ra = cw.visitMethod(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
                "replaceAll", "(Ljava/lang/String;Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;", null, null);
        ra.visitCode();
        ra.visitVarInsn(Opcodes.ALOAD, 1);
        ra.visitMethodInsn(Opcodes.INVOKESTATIC, h, "pattern", "(Ljava/lang/String;)Ljava/util/regex/Pattern;", false);
        ra.visitVarInsn(Opcodes.ALOAD, 0);
        ra.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/util/regex/Pattern",
                "matcher", "(Ljava/lang/CharSequence;)Ljava/util/regex/Matcher;", false);
        ra.visitVarInsn(Opcodes.ALOAD, 2);
        ra.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/util/regex/Matcher",
                "replaceAll", "(Ljava/lang/String;)Ljava/lang/String;", false);
        ra.visitInsn(Opcodes.ARETURN);
        ra.visitMaxs(0, 0);
        ra.visitEnd();

        // public static String replaceFirst(String src, String regex, String replacement)
        MethodVisitor rf = cw.visitMethod(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
                "replaceFirst", "(Ljava/lang/String;Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;", null, null);
        rf.visitCode();
        rf.visitVarInsn(Opcodes.ALOAD, 1);
        rf.visitMethodInsn(Opcodes.INVOKESTATIC, h, "pattern", "(Ljava/lang/String;)Ljava/util/regex/Pattern;", false);
        rf.visitVarInsn(Opcodes.ALOAD, 0);
        rf.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/util/regex/Pattern",
                "matcher", "(Ljava/lang/CharSequence;)Ljava/util/regex/Matcher;", false);
        rf.visitVarInsn(Opcodes.ALOAD, 2);
        rf.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/util/regex/Matcher",
                "replaceFirst", "(Ljava/lang/String;)Ljava/lang/String;", false);
        rf.visitInsn(Opcodes.ARETURN);
        rf.visitMaxs(0, 0);
        rf.visitEnd();

        // public static String[] split(String src, String regex)
        MethodVisitor sp = cw.visitMethod(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
                "split", "(Ljava/lang/String;Ljava/lang/String;)[Ljava/lang/String;", null, null);
        sp.visitCode();
        sp.visitVarInsn(Opcodes.ALOAD, 1);
        sp.visitMethodInsn(Opcodes.INVOKESTATIC, h, "pattern", "(Ljava/lang/String;)Ljava/util/regex/Pattern;", false);
        sp.visitVarInsn(Opcodes.ALOAD, 0);
        sp.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/util/regex/Pattern",
                "split", "(Ljava/lang/CharSequence;)[Ljava/lang/String;", false);
        sp.visitInsn(Opcodes.ARETURN);
        sp.visitMaxs(0, 0);
        sp.visitEnd();

        // public static String[] split(String src, String regex, int limit)
        MethodVisitor sp2 = cw.visitMethod(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
                "split", "(Ljava/lang/String;Ljava/lang/String;I)[Ljava/lang/String;", null, null);
        sp2.visitCode();
        sp2.visitVarInsn(Opcodes.ALOAD, 1);
        sp2.visitMethodInsn(Opcodes.INVOKESTATIC, h, "pattern", "(Ljava/lang/String;)Ljava/util/regex/Pattern;", false);
        sp2.visitVarInsn(Opcodes.ALOAD, 0);
        sp2.visitVarInsn(Opcodes.ILOAD, 2);
        sp2.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/util/regex/Pattern",
                "split", "(Ljava/lang/CharSequence;I)[Ljava/lang/String;", false);
        sp2.visitInsn(Opcodes.ARETURN);
        sp2.visitMaxs(0, 0);
        sp2.visitEnd();

        // public static boolean matches(String src, String regex)
        MethodVisitor mt = cw.visitMethod(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
                "matches", "(Ljava/lang/String;Ljava/lang/String;)Z", null, null);
        mt.visitCode();
        mt.visitVarInsn(Opcodes.ALOAD, 1);
        mt.visitMethodInsn(Opcodes.INVOKESTATIC, h, "pattern", "(Ljava/lang/String;)Ljava/util/regex/Pattern;", false);
        mt.visitVarInsn(Opcodes.ALOAD, 0);
        mt.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/util/regex/Pattern",
                "matcher", "(Ljava/lang/CharSequence;)Ljava/util/regex/Matcher;", false);
        mt.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/util/regex/Matcher", "matches", "()Z", false);
        mt.visitInsn(Opcodes.IRETURN);
        mt.visitMaxs(0, 0);
        mt.visitEnd();

        if (spec.replaceUnseededRandom()) {
            MethodVisitor rd = cw.visitMethod(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
                    "threadLocalRandom", "()Ljava/util/Random;", null, null);
            rd.visitCode();
            rd.visitMethodInsn(Opcodes.INVOKESTATIC, "java/util/concurrent/ThreadLocalRandom",
                    "current", "()Ljava/util/concurrent/ThreadLocalRandom;", false);
            rd.visitInsn(Opcodes.ARETURN);
            rd.visitMaxs(0, 0);
            rd.visitEnd();
        }

        cw.visitEnd();
        return cw.toByteArray();
    }

    private static int rewriteClass(byte[] orig, SuiteSpec spec, byte[][] outBytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(orig).accept(cn, 0);
        String h = spec.helperInternal();
        int sites = 0;
        for (MethodNode mn : cn.methods) {
            if ("<clinit>".equals(mn.name)) continue;
            AbstractInsnNode insn = mn.instructions.getFirst();
            while (insn != null) {
                AbstractInsnNode next = insn.getNext();
                if (insn instanceof MethodInsnNode mi) {
                    if (mi.getOpcode() == Opcodes.INVOKESTATIC
                            && DIR_INTERNAL.equals(mi.owner)
                            && "values".equals(mi.name)
                            && ("()" + DIR_ARR_DESC).equals(mi.desc)) {
                        mn.instructions.set(mi, new FieldInsnNode(Opcodes.GETSTATIC, h, "DIRECTIONS", DIR_ARR_DESC));
                        sites++;
                    } else if (spec.cacheSlots()
                            && mi.getOpcode() == Opcodes.INVOKESTATIC
                            && SLOT_INTERNAL.equals(mi.owner)
                            && "values".equals(mi.name)
                            && ("()" + SLOT_ARR_DESC).equals(mi.desc)) {
                        mn.instructions.set(mi, new FieldInsnNode(Opcodes.GETSTATIC, h, "EQUIPMENT_SLOTS", SLOT_ARR_DESC));
                        sites++;
                    } else if (mi.getOpcode() == Opcodes.INVOKEVIRTUAL && "java/lang/String".equals(mi.owner)) {
                        if ("replaceAll".equals(mi.name) && "(Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;".equals(mi.desc)) {
                            mn.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, h, "replaceAll",
                                    "(Ljava/lang/String;Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;", false));
                            sites++;
                        } else if ("replaceFirst".equals(mi.name) && "(Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;".equals(mi.desc)) {
                            mn.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, h, "replaceFirst",
                                    "(Ljava/lang/String;Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;", false));
                            sites++;
                        } else if ("split".equals(mi.name) && "(Ljava/lang/String;)[Ljava/lang/String;".equals(mi.desc)) {
                            mn.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, h, "split",
                                    "(Ljava/lang/String;Ljava/lang/String;)[Ljava/lang/String;", false));
                            sites++;
                        } else if ("split".equals(mi.name) && "(Ljava/lang/String;I)[Ljava/lang/String;".equals(mi.desc)) {
                            mn.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, h, "split",
                                    "(Ljava/lang/String;Ljava/lang/String;I)[Ljava/lang/String;", false));
                            sites++;
                        } else if ("matches".equals(mi.name) && "(Ljava/lang/String;)Z".equals(mi.desc)) {
                            mn.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, h, "matches",
                                    "(Ljava/lang/String;Ljava/lang/String;)Z", false));
                            sites++;
                        }
                    }
                } else if (spec.replaceUnseededRandom()
                        && insn instanceof TypeInsnNode ti
                        && ti.getOpcode() == Opcodes.NEW
                        && "java/util/Random".equals(ti.desc)) {
                    AbstractInsnNode n1 = ti.getNext();
                    AbstractInsnNode n2 = n1 != null ? n1.getNext() : null;
                    if (n1 != null && n1.getOpcode() == Opcodes.DUP
                            && n2 instanceof MethodInsnNode initCall
                            && initCall.getOpcode() == Opcodes.INVOKESPECIAL
                            && "java/util/Random".equals(initCall.owner)
                            && "<init>".equals(initCall.name)
                            && "()V".equals(initCall.desc)) {
                        next = n2.getNext();
                        mn.instructions.remove(n1);
                        mn.instructions.remove(n2);
                        mn.instructions.set(ti, new MethodInsnNode(Opcodes.INVOKESTATIC, h,
                                "threadLocalRandom", "()Ljava/util/Random;", false));
                        sites++;
                    }
                }
                insn = next;
            }
        }
        if (sites > 0 && outBytes != null) {
            ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
            cn.accept(cw);
            outBytes[0] = cw.toByteArray();
        }
        return sites;
    }

    private static SuiteSpec detectSpec(ZipFile zf) {
        Enumeration<? extends ZipEntry> en = zf.entries();
        while (en.hasMoreElements()) {
            String n = en.nextElement().getName();
            if (!n.endsWith(".class")) continue;
            for (SuiteSpec s : SPECS) {
                if (n.startsWith(s.pkgPrefix())) return s;
            }
        }
        return null;
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        String jarPath = args[1];
        try (ZipFile zf = new ZipFile(jarPath)) {
            SuiteSpec spec = detectSpec(zf);
            if (spec == null) {
                System.err.println("ASM_ERROR: no Wave D2 suite detected in " + jarPath);
                System.exit(2);
            }
            byte[] expectedHelper = buildHelperBytes(spec);

            if ("check".equals(mode)) {
                ZipEntry he = zf.getEntry(spec.helperEntry());
                if (he == null || !Arrays.equals(zf.getInputStream(he).readAllBytes(), expectedHelper)) {
                    System.out.println("ASM_UNPATCHED: missing/mismatch " + spec.helperEntry());
                    System.exit(1);
                }
                int pending = 0;
                Enumeration<? extends ZipEntry> en = zf.entries();
                while (en.hasMoreElements()) {
                    ZipEntry ze = en.nextElement();
                    String n = ze.getName();
                    if (!n.endsWith(".class") || !n.startsWith(spec.pkgPrefix()) || n.equals(spec.helperEntry())) {
                        continue;
                    }
                    pending += rewriteClass(zf.getInputStream(ze).readAllBytes(), spec, null);
                }
                if (pending > 0) {
                    System.out.println("ASM_UNPATCHED: pending_sites=" + pending);
                    System.exit(1);
                }
                System.out.println("ASM_PATCHED: suite=" + spec.id() + " helper=" + spec.helperEntry());
                System.exit(0);
            } else if ("emit".equals(mode)) {
                Path outDir = Path.of(args[2]);
                Path helperOut = outDir.resolve(spec.helperEntry());
                Files.createDirectories(helperOut.getParent());
                Files.write(helperOut, expectedHelper);

                int patchedClasses = 0;
                int patchedSites = 0;
                Enumeration<? extends ZipEntry> en = zf.entries();
                while (en.hasMoreElements()) {
                    ZipEntry ze = en.nextElement();
                    String n = ze.getName();
                    if (!n.endsWith(".class") || !n.startsWith(spec.pkgPrefix()) || n.equals(spec.helperEntry())) {
                        continue;
                    }
                    byte[] orig = zf.getInputStream(ze).readAllBytes();
                    byte[][] holder = new byte[1][];
                    int s = rewriteClass(orig, spec, holder);
                    if (s > 0) {
                        Path outFile = outDir.resolve(n);
                        Files.createDirectories(outFile.getParent());
                        Files.write(outFile, holder[0]);
                        patchedClasses++;
                        patchedSites += s;
                    }
                }
                System.out.println("ASM_EMITTED: suite=" + spec.id() + " classes=" + patchedClasses + " sites=" + patchedSites);
                System.exit(0);
            } else {
                System.exit(2);
            }
        }
    }
}
"""

_ASM_CP_CACHE: str | None = None


def is_jij_jar(name: str) -> bool:
    return name.startswith("META-INF/jarjar/") and name.endswith(".jar")


def find_java_bin(tool: str) -> str:
    exe = f"{tool}.exe" if os.name == "nt" else tool
    candidates = []
    java_home = os.environ.get("JAVA_HOME")
    if java_home:
        candidates.append(os.path.join(java_home, "bin", exe))
    candidates.append(os.path.join("C:\\oalgocraft\\_build\\jdk25\\bin", exe))
    for c in candidates:
        if os.path.isfile(c):
            return c
    found = shutil.which(tool)
    if found:
        return found
    raise FileNotFoundError(f"Unable to locate {tool}")


def find_asm_classpath() -> str:
    global _ASM_CP_CACHE
    if _ASM_CP_CACHE is not None:
        return _ASM_CP_CACHE
    search_roots = []
    gradle_home = os.environ.get("GRADLE_USER_HOME")
    if gradle_home:
        search_roots.append(os.path.join(gradle_home, "caches", "modules-2", "files-2.1", "org.ow2.asm"))
        search_roots.append(os.path.join(gradle_home, "caches"))
    user_caches = os.path.join(os.path.expanduser("~"), ".gradle", "caches")
    search_roots.append(os.path.join(user_caches, "modules-2", "files-2.1", "org.ow2.asm"))
    search_roots.append(user_caches)
    found: dict[str, str] = {}
    for root in search_roots:
        if not os.path.isdir(root):
            continue
        for prefix in ("asm-9.", "asm-tree-9.", "asm-commons-9.", "asm-util-9."):
            if prefix in found:
                continue
            pattern = os.path.join(root, "**", f"{prefix}*.jar")
            matches = [
                p for p in glob.glob(pattern, recursive=True)
                if not p.endswith("-sources.jar") and not p.endswith("-javadoc.jar")
            ]
            if matches:
                found[prefix] = sorted(matches)[-1]
        if "asm-9." in found and "asm-tree-9." in found:
            break
    if "asm-9." not in found or "asm-tree-9." not in found:
        raise FileNotFoundError("Unable to locate OW2 ASM 9.x JARs")
    _ASM_CP_CACHE = os.pathsep.join(found.values())
    return _ASM_CP_CACHE


def run_asm_tool(mode: str, jar_path: str, out_dir: str | None = None) -> subprocess.CompletedProcess[str]:
    javac = find_java_bin("javac")
    java = find_java_bin("java")
    asm_cp = find_asm_classpath()

    tool_dir = os.path.join(tempfile.gettempdir(), "oalgo_wave_d2_asm_v1")
    os.makedirs(tool_dir, exist_ok=True)
    src_file = os.path.join(tool_dir, "WaveD2Patch.java")
    cls_file = os.path.join(tool_dir, "WaveD2Patch.class")

    need_compile = not os.path.isfile(cls_file)
    if not need_compile and os.path.isfile(src_file):
        with open(src_file, "r", encoding="utf-8") as f:
            if f.read() != JAVA_ASM_TOOL:
                need_compile = True
    if need_compile:
        with open(src_file, "w", encoding="utf-8", newline="\n") as f:
            f.write(JAVA_ASM_TOOL)
        res = subprocess.run([javac, "-cp", asm_cp, src_file], capture_output=True, text=True)
        if res.returncode != 0:
            raise RuntimeError(f"javac failed:\n{res.stdout}\n{res.stderr}")

    cp = f"{tool_dir}{os.pathsep}{asm_cp}"
    cmd = [java, "-cp", cp, "WaveD2Patch", mode, jar_path]
    if out_dir is not None:
        cmd.append(out_dir)
    return subprocess.run(cmd, capture_output=True, text=True)


def check_jar(jar_path: str) -> tuple[bool, str, int]:
    asm_res = run_asm_tool("check", jar_path)
    if asm_res.returncode == 2:
        return False, asm_res.stderr.strip() or asm_res.stdout.strip(), 2
    with zipfile.ZipFile(jar_path, "r") as zf:
        jij_bad = [
            i.filename
            for i in zf.infolist()
            if is_jij_jar(i.filename) and i.compress_type != zipfile.ZIP_STORED
        ]
    if asm_res.returncode == 0 and not jij_bad:
        return True, f"{asm_res.stdout.strip()} (JIJ STORED)", 0
    return False, f"{asm_res.stdout.strip()} jij_bad={len(jij_bad)}", 1


def apply_jar(jar_path: str) -> int:
    ok, detail, rc = check_jar(jar_path)
    if rc == 2:
        print(f"ERROR: {detail}", file=sys.stderr)
        return 2
    if ok:
        print(f"OK (already applied): {jar_path} ({detail})")
        return 0

    with tempfile.TemporaryDirectory(prefix="wave_d2_emit_") as emit_dir:
        emit_res = run_asm_tool("emit", jar_path, emit_dir)
        if emit_res.returncode != 0:
            print(f"ERROR: ASM emit failed: {emit_res.stdout} {emit_res.stderr}", file=sys.stderr)
            return emit_res.returncode
        emit_info = emit_res.stdout.strip()

        overrides: dict[str, bytes] = {}
        for root, _, files in os.walk(emit_dir):
            for fn in files:
                full = os.path.join(root, fn)
                rel = os.path.relpath(full, emit_dir).replace(os.sep, "/")
                with open(full, "rb") as f:
                    overrides[rel] = f.read()

        with zipfile.ZipFile(jar_path, "r") as zf:
            tmp_fd, tmp_path = tempfile.mkstemp(
                prefix=".wave_d2_", suffix=".jar", dir=os.path.dirname(os.path.abspath(jar_path))
            )
            os.close(tmp_fd)
            try:
                written: set[str] = set()
                with zipfile.ZipFile(tmp_path, "w") as out_zf:
                    for info in zf.infolist():
                        written.add(info.filename)
                        data = overrides.get(info.filename)
                        if data is None:
                            data = zf.read(info.filename)
                        new_info = zipfile.ZipInfo(filename=info.filename, date_time=info.date_time)
                        new_info.external_attr = info.external_attr
                        if is_jij_jar(info.filename) or info.filename.endswith("/"):
                            new_info.compress_type = zipfile.ZIP_STORED
                        else:
                            new_info.compress_type = info.compress_type
                        out_zf.writestr(new_info, data)
                    for rel in sorted(overrides):
                        if rel not in written:
                            n_info = zipfile.ZipInfo(filename=rel, date_time=(2026, 1, 1, 0, 0, 0))
                            n_info.compress_type = zipfile.ZIP_DEFLATED
                            out_zf.writestr(n_info, overrides[rel])
                with zipfile.ZipFile(tmp_path, "r") as verify_zf:
                    bad = verify_zf.testzip()
                    if bad is not None:
                        raise RuntimeError(f"testzip failed on {bad}")
            except Exception:
                if os.path.exists(tmp_path):
                    os.remove(tmp_path)
                raise

    try:
        os.replace(tmp_path, jar_path)
    except Exception:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)
        raise

    ok_after, detail_after, _ = check_jar(jar_path)
    if not ok_after:
        print(f"ERROR: post-apply check failed: {detail_after}", file=sys.stderr)
        return 1
    print(f"APPLIED: {jar_path} ({emit_info}; {detail_after})")
    return 0


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def self_test(jar_path: str) -> int:
    with tempfile.TemporaryDirectory(prefix="wave_d2_selftest_") as td:
        w1 = os.path.join(td, "j1.jar")
        w2 = os.path.join(td, "j2.jar")
        shutil.copy2(jar_path, w1)
        shutil.copy2(jar_path, w2)

        _, _, rc_before = check_jar(w1)
        rc_a1 = apply_jar(w1)
        ok_after, _, rc_after = check_jar(w1)
        h1 = sha256_file(w1)

        rc_a2 = apply_jar(w1)
        h1_idem = sha256_file(w1)

        rc_b1 = apply_jar(w2)
        h2 = sha256_file(w2)

        with zipfile.ZipFile(w1, "r") as zf:
            tz = zf.testzip()

        neg_jar = os.path.join(td, "neg.jar")
        with zipfile.ZipFile(neg_jar, "w") as zf:
            zf.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")
        rc_neg = apply_jar(neg_jar)

        idem = (rc_a1 == 0 and rc_a2 == 0 and ok_after and rc_after == 0 and h1 == h1_idem)
        det = (rc_b1 == 0 and h1 == h2)
        neg_ok = (rc_neg == 2)
        print(
            f"SELF_TEST ({os.path.basename(jar_path)}): BEFORE={rc_before} APPLY1={rc_a1} "
            f"AFTER={rc_after} APPLY2={rc_a2} IDEM={idem} DET={det} NEG=rc{rc_neg} "
            f"TESTZIP={tz} SHA256={h1}"
        )
        return 0 if (idem and det and neg_ok and tz is None) else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="/boost Wave D2 patcher (SFM, Re-Avaritia, AlexsMobs-Suite).")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true")
    group.add_argument("--apply", action="store_true")
    group.add_argument("--self-test", action="store_true")
    parser.add_argument("jar", help="Target JAR")
    args = parser.parse_args()

    if args.check:
        ok, detail, rc = check_jar(args.jar)
        print(f"{'PATCHED' if ok else 'UNPATCHED'}: {args.jar} ({detail})")
        return rc
    if args.apply:
        return apply_jar(args.jar)
    return self_test(args.jar)


if __name__ == "__main__":
    raise SystemExit(main())
