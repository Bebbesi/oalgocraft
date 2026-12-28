#!/usr/bin/env python3
"""Java 25 bytecode optimizer for Create-Suite-26.4.jar (Wave 1: w1_create_core).

Applies four semantics-preserving, idempotent Java 25 optimizations via OW2 ASM 9.11:
  1. Cache read-only Enum.values() calls in non-<clinit> methods into private static final arrays.
  2. Hoist constant-literal Pattern.compile(String[, int]) calls in non-<clinit> methods into
     private static final Pattern fields.
  3. Replace synchronized Math.random() calls with ThreadLocalRandom.current().nextDouble().
  4. Replace local non-escaping StringBuffer instances with StringBuilder.

CLI contract:
  --check <jar>   Exit 0 if up-to-date, 1 if optimizations are pending, 2 on error.
  --apply <jar>   Apply optimizations atomically and idempotently.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import (
    find_asm_classpath,
    find_java_tools,
    rewrite_jar_atomic,
    verify_zip_integrity,
)

MARKER_PREFIX = "oalgo$j25$"

JAVA_TOOL = r'''
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;
import java.util.regex.Pattern;
import java.util.zip.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.util.CheckClassAdapter;

public class J25CreateCoreOptimizer {
    private static final String EV_PREFIX = "oalgo$j25$ev$";
    private static final String PAT_PREFIX = "oalgo$j25$pat$";

    private static final Set<String> SAFE_EXTERNAL_ENUMS = Set.of(
        "net/minecraft/core/Direction",
        "net/minecraft/core/Direction$Axis",
        "net/minecraft/core/Direction$Plane",
        "net/minecraft/core/Direction$AxisDirection",
        "net/minecraft/world/item/DyeColor",
        "net/minecraft/world/InteractionHand",
        "net/minecraft/world/entity/EquipmentSlot",
        "net/minecraft/world/entity/EquipmentSlot$Type",
        "net/minecraft/world/entity/HumanoidArm",
        "net/minecraft/world/level/block/Rotation",
        "net/minecraft/world/level/block/Mirror",
        "net/minecraft/world/level/block/state/properties/Half",
        "net/minecraft/world/level/block/state/properties/AttachFace",
        "net/minecraft/world/level/block/state/properties/SlabType",
        "net/minecraft/world/level/block/state/properties/StairsShape",
        "net/minecraft/world/level/block/state/properties/RailShape",
        "net/minecraft/world/level/block/state/properties/BellAttachType",
        "net/minecraft/world/level/block/state/properties/ChestType",
        "net/minecraft/world/level/block/state/properties/ComparatorMode",
        "net/minecraft/world/level/block/state/properties/DoorHingeSide",
        "net/minecraft/world/level/block/state/properties/DoubleBlockHalf",
        "net/minecraft/world/level/block/state/properties/PistonType",
        "net/minecraft/world/level/block/state/properties/RedstoneSide",
        "net/minecraft/world/level/block/state/properties/StructureMode",
        "net/minecraft/world/level/LightLayer",
        "net/minecraft/world/Difficulty",
        "net/minecraft/ChatFormatting",
        "net/minecraft/sounds/SoundSource",
        "net/minecraft/world/level/GameType",
        "net/minecraft/world/level/material/PushReaction",
        "net/minecraft/world/level/levelgen/Heightmap$Types",
        "net/minecraft/world/phys/HitResult$Type"
    );

    private static final Set<String> SAFE_SB_METHODS = Set.of(
        "<init>", "append", "toString", "length", "charAt", "setLength",
        "delete", "deleteCharAt", "insert", "reverse", "substring",
        "indexOf", "lastIndexOf", "isEmpty", "capacity", "ensureCapacity",
        "setCharAt", "appendCodePoint", "codePointAt", "codePointBefore",
        "codePointCount", "offsetByCodePoints", "replace", "trimToSize"
    );

    static final class SafeClassWriter extends ClassWriter {
        SafeClassWriter(int flags) {
            super(flags);
        }

        @Override
        protected String getCommonSuperClass(String type1, String type2) {
            try {
                return super.getCommonSuperClass(type1, type2);
            } catch (Throwable t) {
                return "java/lang/Object";
            }
        }
    }

    static boolean isClientName(String internalName) {
        if (internalName == null) return false;
        String lower = internalName.toLowerCase(Locale.ROOT);
        return internalName.startsWith("net/minecraft/client/")
            || internalName.startsWith("com/mojang/blaze3d/")
            || internalName.startsWith("net/neoforged/neoforge/client/")
            || lower.contains("/client/")
            || lower.contains("/render")
            || lower.contains("/gui/")
            || lower.contains("/screen")
            || lower.contains("/ponder/");
    }

    static boolean isMixin(ClassNode cn) {
        if (cn.invisibleAnnotations != null) {
            for (AnnotationNode an : cn.invisibleAnnotations) {
                if (an.desc != null && an.desc.endsWith("/Mixin;")) return true;
            }
        }
        if (cn.visibleAnnotations != null) {
            for (AnnotationNode an : cn.visibleAnnotations) {
                if (an.desc != null && an.desc.endsWith("/Mixin;")) return true;
            }
        }
        return false;
    }

    static boolean canAddStaticFields(ClassNode cn) {
        if ((cn.access & (Opcodes.ACC_INTERFACE | Opcodes.ACC_ANNOTATION)) != 0) return false;
        if (isMixin(cn)) return false;
        return true;
    }

    static boolean isReadOnlyEnumValuesUsage(MethodNode mn, MethodInsnNode call) {
        AbstractInsnNode next = call.getNext();
        while (next instanceof LineNumberNode || next instanceof LabelNode || next instanceof FrameNode) {
            next = next.getNext();
        }
        if (next == null) return false;

        // Direct .length: E.values().length
        if (next.getOpcode() == Opcodes.ARRAYLENGTH) {
            return true;
        }

        // Direct indexed read: E.values()[expr] where expr is simple push (ILOAD/ICONST/BIPUSH/SIPUSH/LDC/GETFIELD/GETSTATIC)
        if (isSimpleIntPush(next)) {
            AbstractInsnNode afterIdx = next.getNext();
            while (afterIdx instanceof LineNumberNode || afterIdx instanceof LabelNode || afterIdx instanceof FrameNode) {
                afterIdx = afterIdx.getNext();
            }
            if (afterIdx != null && afterIdx.getOpcode() == Opcodes.AALOAD) {
                return true;
            }
        }

        // Enhanced for-loop or local array variable: ASTORE slot -> only ever read with ALOAD slot + (ARRAYLENGTH | simpleIndex + AALOAD)
        if (next instanceof VarInsnNode store && store.getOpcode() == Opcodes.ASTORE) {
            int slot = store.var;
            // Scan entire method to ensure slot is NEVER written again or escaped or mutated
            int stores = 0;
            int reads = 0;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof VarInsnNode vi && vi.var == slot) {
                    if (vi.getOpcode() == Opcodes.ASTORE) {
                        stores++;
                        if (stores > 1) return false; // slot reused
                    } else if (vi.getOpcode() == Opcodes.ALOAD) {
                        reads++;
                        AbstractInsnNode u = vi.getNext();
                        while (u instanceof LineNumberNode || u instanceof LabelNode || u instanceof FrameNode) {
                            u = u.getNext();
                        }
                        if (u == null) return false;
                        if (u.getOpcode() == Opcodes.ARRAYLENGTH) {
                            continue;
                        }
                        if (isSimpleIntPush(u)) {
                            AbstractInsnNode u2 = u.getNext();
                            while (u2 instanceof LineNumberNode || u2 instanceof LabelNode || u2 instanceof FrameNode) {
                                u2 = u2.getNext();
                            }
                            if (u2 != null && u2.getOpcode() == Opcodes.AALOAD) {
                                continue;
                            }
                        }
                        return false; // escaped, mutated, or unknown usage
                    } else {
                        return false; // non-ref var opcode on same slot
                    }
                }
            }
            return stores == 1 && reads > 0;
        }
        return false;
    }

    static boolean isSimpleIntPush(AbstractInsnNode n) {
        int op = n.getOpcode();
        if (op == Opcodes.ILOAD || op == Opcodes.BIPUSH || op == Opcodes.SIPUSH) return true;
        if (op >= Opcodes.ICONST_M1 && op <= Opcodes.ICONST_5) return true;
        if (n instanceof LdcInsnNode ldc && ldc.cst instanceof Integer) return true;
        return false;
    }

    static Integer extractIntConstant(AbstractInsnNode n) {
        int op = n.getOpcode();
        if (op >= Opcodes.ICONST_M1 && op <= Opcodes.ICONST_5) return op - Opcodes.ICONST_0;
        if (n instanceof IntInsnNode ii && (op == Opcodes.BIPUSH || op == Opcodes.SIPUSH)) return ii.operand;
        if (n instanceof LdcInsnNode ldc && ldc.cst instanceof Integer iv) return iv;
        return null;
    }

    static MethodNode getOrCreateClinit(ClassNode cn) {
        for (MethodNode m : cn.methods) {
            if ("<clinit>".equals(m.name) && "()V".equals(m.desc)) return m;
        }
        MethodNode clinit = new MethodNode(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
        clinit.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(clinit);
        return clinit;
    }

    static void appendToClinit(MethodNode clinit, InsnList initCode) {
        List<AbstractInsnNode> returns = new ArrayList<>();
        for (AbstractInsnNode n = clinit.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.RETURN) returns.add(n);
        }
        if (returns.isEmpty()) {
            clinit.instructions.add(initCode);
            clinit.instructions.add(new InsnNode(Opcodes.RETURN));
            return;
        }
        for (int i = 0; i < returns.size(); i++) {
            AbstractInsnNode ret = returns.get(i);
            if (i == returns.size() - 1) {
                clinit.instructions.insertBefore(ret, initCode);
            } else {
                InsnList clone = new InsnList();
                Map<LabelNode, LabelNode> lmap = new HashMap<>();
                for (AbstractInsnNode x = initCode.getFirst(); x != null; x = x.getNext()) {
                    if (x instanceof LabelNode ln) lmap.put(ln, new LabelNode());
                }
                for (AbstractInsnNode x = initCode.getFirst(); x != null; x = x.getNext()) {
                    clone.add(x.clone(lmap));
                }
                clinit.instructions.insertBefore(ret, clone);
            }
        }
    }

    static boolean isSafeStringBufferMethod(MethodNode mn) {
        // Quick check: does method allocate StringBuffer?
        boolean hasNewSb = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && "java/lang/StringBuffer".equals(ti.desc)) {
                hasNewSb = true;
                break;
            }
        }
        if (!hasNewSb) return false;
        // Must not take or return StringBuffer in signature
        if (mn.desc.contains("Ljava/lang/StringBuffer;")) return false;
        // Every reference to StringBuffer in the method must be strictly safe (no field store, no passing as arg, no checkcast/instanceof/anewarray)
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi) {
                if ("java/lang/StringBuffer".equals(fi.owner) || fi.desc.contains("Ljava/lang/StringBuffer;")) return false;
            } else if (n instanceof MethodInsnNode mi) {
                if ("java/lang/StringBuffer".equals(mi.owner)) {
                    if (!SAFE_SB_METHODS.contains(mi.name)) return false;
                    // Reject if any argument is StringBuffer
                    Type[] args = Type.getArgumentTypes(mi.desc);
                    for (Type a : args) {
                        if ("Ljava/lang/StringBuffer;".equals(a.getDescriptor())) return false;
                    }
                } else {
                    // Any other method taking or returning StringBuffer (e.g. Matcher.appendReplacement, PrintStream, etc.)
                    if (mi.desc.contains("Ljava/lang/StringBuffer;")) return false;
                }
            } else if (n instanceof TypeInsnNode ti) {
                if ("java/lang/StringBuffer".equals(ti.desc) && ti.getOpcode() != Opcodes.NEW) return false;
                if (ti.desc.contains("Ljava/lang/StringBuffer;")) return false;
            } else if (n instanceof InvokeDynamicInsnNode idi) {
                if (idi.desc.contains("Ljava/lang/StringBuffer;")) return false;
            }
        }
        // Also ensure no StringBuffer is ever returned via ARETURN or passed to an Object/CharSequence/Appendable method
        // Conservative check: if method contains any call to Matcher.appendReplacement/appendTail, bail out
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "java/util/regex/Matcher".equals(mi.owner)) {
                return false;
            }
        }
        return true;
    }

    static int rewriteStringBufferInMethod(MethodNode mn) {
        if (!isSafeStringBufferMethod(mn)) return 0;
        int count = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && "java/lang/StringBuffer".equals(ti.desc)) {
                ti.desc = "java/lang/StringBuilder";
                count++;
            } else if (n instanceof MethodInsnNode mi && "java/lang/StringBuffer".equals(mi.owner)) {
                mi.owner = "java/lang/StringBuilder";
                if (mi.desc.endsWith(")Ljava/lang/StringBuffer;")) {
                    mi.desc = mi.desc.substring(0, mi.desc.length() - "Ljava/lang/StringBuffer;".length()) + "Ljava/lang/StringBuilder;";
                }
            }
        }
        if (count > 0 && mn.localVariables != null) {
            for (LocalVariableNode lv : mn.localVariables) {
                if ("Ljava/lang/StringBuffer;".equals(lv.desc)) {
                    lv.desc = "Ljava/lang/StringBuilder;";
                }
            }
        }
        return count;
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0]; // --check or --apply
        Path jarPath = Path.of(args[1]);
        Path outDir = args.length > 2 ? Path.of(args[2]) : null;
        boolean apply = "--apply".equals(mode);

        // Pass 1: collect all internal enum classes in the JAR
        Set<String> jarEnums = new HashSet<>();
        Map<String, byte[]> classBytes = new LinkedHashMap<>();
        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            Enumeration<? extends ZipEntry> en = zf.entries();
            while (en.hasMoreElements()) {
                ZipEntry ze = en.nextElement();
                String name = ze.getName();
                if (name.endsWith(".class") && !name.startsWith("META-INF/")) {
                    byte[] data;
                    try (InputStream is = zf.getInputStream(ze)) {
                        data = is.readAllBytes();
                    }
                    classBytes.put(name, data);
                    try {
                        ClassReader cr = new ClassReader(data);
                        if ((cr.getAccess() & Opcodes.ACC_ENUM) != 0 && "java/lang/Enum".equals(cr.getSuperName())) {
                            jarEnums.add(cr.getClassName());
                        }
                    } catch (Throwable ignored) {}
                }
            }
        }

        int scanned = 0;
        int patchedClasses = 0;
        int evSites = 0;
        int patSites = 0;
        int randSites = 0;
        int sbSites = 0;
        int verifyErrors = 0;

        List<String> modifiedEntries = new ArrayList<>();

        for (Map.Entry<String, byte[]> entry : classBytes.entrySet()) {
            String entryName = entry.getKey();
            byte[] raw = entry.getValue();
            scanned++;

            ClassNode cn = new ClassNode();
            try {
                new ClassReader(raw).accept(cn, 0);
            } catch (Throwable t) {
                continue;
            }
            int origMajor = cn.version & 0xFFFF;
            if (origMajor > 69) continue;

            boolean allowFields = canAddStaticFields(cn);
            boolean classIsClient = isClientName(cn.name);

            // Track existing fields to avoid collisions and preserve idempotency
            Set<String> existingFields = new HashSet<>();
            if (cn.fields != null) {
                for (FieldNode f : cn.fields) existingFields.add(f.name);
            }

            Map<String, String> enumCacheFields = new LinkedHashMap<>(); // enumOwner -> fieldName
            Map<String, String> patternCacheFields = new LinkedHashMap<>(); // key(flags|regex) -> fieldName
            Map<String, Object[]> patternCacheMeta = new LinkedHashMap<>(); // fieldName -> {regex, flags}

            int classEv = 0;
            int classPat = 0;
            int classRand = 0;
            int classSb = 0;

            if (cn.methods != null) {
                for (MethodNode mn : cn.methods) {
                    if (mn.instructions == null || mn.instructions.size() == 0) continue;
                    boolean isClinit = "<clinit>".equals(mn.name);

                    // 4. Local non-escaping StringBuffer -> StringBuilder
                    if (!isMixin(cn)) {
                        int sb = rewriteStringBufferInMethod(mn);
                        classSb += sb;
                    }

                    // Snapshot instructions for safe mutation
                    AbstractInsnNode[] insns = mn.instructions.toArray();
                    for (int i = 0; i < insns.length; i++) {
                        AbstractInsnNode insn = insns[i];
                        if (!(insn instanceof MethodInsnNode mi)) continue;

                        // 3. Math.random() -> ThreadLocalRandom.current().nextDouble()
                        if (mi.getOpcode() == Opcodes.INVOKESTATIC
                            && "java/lang/Math".equals(mi.owner)
                            && "random".equals(mi.name)
                            && "()D".equals(mi.desc)) {
                            InsnList rep = new InsnList();
                            rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC,
                                "java/util/concurrent/ThreadLocalRandom", "current",
                                "()Ljava/util/concurrent/ThreadLocalRandom;", false));
                            rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                                "java/util/concurrent/ThreadLocalRandom", "nextDouble",
                                "()D", false));
                            mn.instructions.insertBefore(mi, rep);
                            mn.instructions.remove(mi);
                            classRand++;
                            continue;
                        }

                        if (!allowFields || isClinit) continue;

                        // 1. Enum.values() -> cached private static final array
                        if (mi.getOpcode() == Opcodes.INVOKESTATIC
                            && "values".equals(mi.name)
                            && mi.desc.equals("()[L" + mi.owner + ";")
                            && !mi.owner.equals(cn.name)) {
                            boolean isKnownEnum = SAFE_EXTERNAL_ENUMS.contains(mi.owner)
                                || (jarEnums.contains(mi.owner) && (classIsClient || !isClientName(mi.owner)));
                            if (isKnownEnum && isReadOnlyEnumValuesUsage(mn, mi)) {
                                String fieldName = enumCacheFields.get(mi.owner);
                                if (fieldName == null) {
                                    int idx = enumCacheFields.size();
                                    while (existingFields.contains(EV_PREFIX + idx)) idx++;
                                    fieldName = EV_PREFIX + idx;
                                    existingFields.add(fieldName);
                                    enumCacheFields.put(mi.owner, fieldName);
                                }
                                mn.instructions.set(mi, new FieldInsnNode(Opcodes.GETSTATIC, cn.name, fieldName, "[L" + mi.owner + ";"));
                                classEv++;
                                continue;
                            }
                        }

                        // 2. Pattern.compile(constantString[, constantFlags]) -> cached private static final Pattern
                        if (mi.getOpcode() == Opcodes.INVOKESTATIC
                            && "java/util/regex/Pattern".equals(mi.owner)
                            && "compile".equals(mi.name)) {
                            if ("(Ljava/lang/String;)Ljava/util/regex/Pattern;".equals(mi.desc)) {
                                AbstractInsnNode prev = mi.getPrevious();
                                if (prev instanceof LdcInsnNode ldc && ldc.cst instanceof String regex) {
                                    try {
                                        Pattern.compile(regex);
                                    } catch (Throwable badRegex) {
                                        continue;
                                    }
                                    String key = "0|" + regex;
                                    String fieldName = patternCacheFields.get(key);
                                    if (fieldName == null) {
                                        int idx = patternCacheFields.size();
                                        while (existingFields.contains(PAT_PREFIX + idx)) idx++;
                                        fieldName = PAT_PREFIX + idx;
                                        existingFields.add(fieldName);
                                        patternCacheFields.put(key, fieldName);
                                        patternCacheMeta.put(fieldName, new Object[]{regex, null});
                                    }
                                    mn.instructions.remove(prev);
                                    mn.instructions.set(mi, new FieldInsnNode(Opcodes.GETSTATIC, cn.name, fieldName, "Ljava/util/regex/Pattern;"));
                                    classPat++;
                                }
                            } else if ("(Ljava/lang/String;I)Ljava/util/regex/Pattern;".equals(mi.desc)) {
                                AbstractInsnNode prevFlags = mi.getPrevious();
                                AbstractInsnNode prevRegex = prevFlags != null ? prevFlags.getPrevious() : null;
                                Integer flagsVal = prevFlags != null ? extractIntConstant(prevFlags) : null;
                                if (flagsVal != null && prevRegex instanceof LdcInsnNode ldc && ldc.cst instanceof String regex) {
                                    try {
                                        Pattern.compile(regex, flagsVal);
                                    } catch (Throwable badRegex) {
                                        continue;
                                    }
                                    String key = flagsVal + "|" + regex;
                                    String fieldName = patternCacheFields.get(key);
                                    if (fieldName == null) {
                                        int idx = patternCacheFields.size();
                                        while (existingFields.contains(PAT_PREFIX + idx)) idx++;
                                        fieldName = PAT_PREFIX + idx;
                                        existingFields.add(fieldName);
                                        patternCacheFields.put(key, fieldName);
                                        patternCacheMeta.put(fieldName, new Object[]{regex, flagsVal});
                                    }
                                    mn.instructions.remove(prevRegex);
                                    mn.instructions.remove(prevFlags);
                                    mn.instructions.set(mi, new FieldInsnNode(Opcodes.GETSTATIC, cn.name, fieldName, "Ljava/util/regex/Pattern;"));
                                    classPat++;
                                }
                            }
                        }
                    }
                }
            }

            if (classEv == 0 && classPat == 0 && classRand == 0 && classSb == 0) {
                continue;
            }

            // Add cached static fields and <clinit> initializers
            if (!enumCacheFields.isEmpty() || !patternCacheFields.isEmpty()) {
                InsnList initCode = new InsnList();
                for (Map.Entry<String, String> e : enumCacheFields.entrySet()) {
                    String enumOwner = e.getKey();
                    String fname = e.getValue();
                    String desc = "[L" + enumOwner + ";";
                    cn.fields.add(new FieldNode(
                        Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
                        fname, desc, null, null));
                    initCode.add(new MethodInsnNode(Opcodes.INVOKESTATIC, enumOwner, "values", "()" + desc, false));
                    initCode.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, fname, desc));
                }
                for (Map.Entry<String, Object[]> e : patternCacheMeta.entrySet()) {
                    String fname = e.getKey();
                    String regex = (String) e.getValue()[0];
                    Integer flagsVal = (Integer) e.getValue()[1];
                    cn.fields.add(new FieldNode(
                        Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
                        fname, "Ljava/util/regex/Pattern;", null, null));
                    initCode.add(new LdcInsnNode(regex));
                    if (flagsVal == null) {
                        initCode.add(new MethodInsnNode(Opcodes.INVOKESTATIC,
                            "java/util/regex/Pattern", "compile",
                            "(Ljava/lang/String;)Ljava/util/regex/Pattern;", false));
                    } else {
                        initCode.add(new LdcInsnNode(flagsVal));
                        initCode.add(new MethodInsnNode(Opcodes.INVOKESTATIC,
                            "java/util/regex/Pattern", "compile",
                            "(Ljava/lang/String;I)Ljava/util/regex/Pattern;", false));
                    }
                    initCode.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, fname, "Ljava/util/regex/Pattern;"));
                }
                MethodNode clinit = getOrCreateClinit(cn);
                appendToClinit(clinit, initCode);
            }

            if (apply) {
                int writerFlags = classSb > 0
                    ? (ClassWriter.COMPUTE_FRAMES | ClassWriter.COMPUTE_MAXS)
                    : ClassWriter.COMPUTE_MAXS;
                SafeClassWriter cw = new SafeClassWriter(writerFlags);
                cn.accept(cw);
                byte[] out = cw.toByteArray();
                int outMajor = ((out[6] & 0xFF) << 8) | (out[7] & 0xFF);
                if (outMajor > 69) {
                    throw new IllegalStateException("Class major > 69 for " + entryName + ": " + outMajor);
                }

                // Structural + basic bytecode check via CheckClassAdapter
                StringWriter sw = new StringWriter();
                PrintWriter pw = new PrintWriter(sw);
                try {
                    ClassReader cr = new ClassReader(out);
                    cr.accept(new CheckClassAdapter(new ClassWriter(0), true), 0);
                } catch (Throwable t) {
                    verifyErrors++;
                    System.err.println("CHECK_FAIL " + entryName + ": " + t);
                    continue;
                }

                Path dst = outDir.resolve(entryName);
                Files.createDirectories(dst.getParent());
                Files.write(dst, out);
                modifiedEntries.add(entryName);
            }

            patchedClasses++;
            evSites += classEv;
            patSites += classPat;
            randSites += classRand;
            sbSites += classSb;
        }

        if (apply && outDir != null) {
            Files.write(outDir.resolve("modified.list"), modifiedEntries, StandardCharsets.UTF_8);
        }

        System.out.printf("SUMMARY scanned=%d patched_classes=%d enum_values=%d pattern_compile=%d math_random=%d string_buffer=%d verify_errors=%d%n",
            scanned, patchedClasses, evSites, patSites, randSites, sbSites, verifyErrors);
        if (verifyErrors > 0) System.exit(2);
    }
}
'''


def run_java_optimizer(mode: str, jar_path: Path, asm_dir: str | None) -> tuple[dict[str, int], dict[str, bytes]]:
    javac, java = find_java_tools()
    asm_cp = find_asm_classpath(asm_dir)
    with tempfile.TemporaryDirectory(prefix="j25_create_core_") as tmp:
        root = Path(tmp)
        src = root / "J25CreateCoreOptimizer.java"
        src.write_text(JAVA_TOOL, encoding="utf-8")
        subprocess.run(
            [javac, "--release", "25", "-encoding", "UTF-8", "-cp", asm_cp, "-d", str(root), str(src)],
            check=True,
        )
        out_dir = root / "out"
        out_dir.mkdir()
        cmd = [
            java,
            "-Xmx4g",
            "-cp",
            str(root) + os.pathsep + asm_cp,
            "J25CreateCoreOptimizer",
            mode,
            str(jar_path),
            str(out_dir),
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8")
        if res.returncode != 0:
            sys.stderr.write(res.stdout)
            sys.stderr.write(res.stderr)
            raise RuntimeError(f"Java optimizer exited with code {res.returncode}")

        stats: dict[str, int] = {}
        for line in res.stdout.splitlines():
            if line.startswith("SUMMARY "):
                for tok in line.split()[1:]:
                    k, v = tok.split("=", 1)
                    stats[k] = int(v)
        if not stats:
            raise RuntimeError(f"Missing SUMMARY line in optimizer output:\n{res.stdout}\n{res.stderr}")

        replacements: dict[str, bytes] = {}
        if mode == "--apply":
            mod_list = out_dir / "modified.list"
            if mod_list.is_file():
                for entry in mod_list.read_text(encoding="utf-8").splitlines():
                    if entry:
                        replacements[entry] = (out_dir / entry).read_bytes()
        return stats, replacements


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Java 25 bytecode optimizer for Create-Suite-26.4.jar")
    grp = parser.add_mutually_exclusive_group(required=True)
    grp.add_argument("--check", action="store_true", help="Exit 0 if up-to-date, 1 if pending, 2 on error")
    grp.add_argument("--apply", action="store_true", help="Apply optimizations atomically")
    parser.add_argument("--asm-dir", default=None, help="Optional folder containing OW2 ASM 9 jars")
    parser.add_argument("jar", type=Path, help="Path to Create-Suite-26.4.jar")
    args = parser.parse_args(argv)

    jar_path: Path = args.jar
    if not jar_path.is_file():
        print(f"ERROR: JAR not found: {jar_path}", file=sys.stderr)
        return 2

    try:
        if args.check:
            stats, _ = run_java_optimizer("--check", jar_path, args.asm_dir)
            print(
                f"[CHECK] {jar_path.name}: scanned={stats['scanned']} pending_classes={stats['patched_classes']} "
                f"(enum_values={stats['enum_values']}, pattern_compile={stats['pattern_compile']}, "
                f"math_random={stats['math_random']}, string_buffer={stats['string_buffer']})"
            )
            return 0 if stats["patched_classes"] == 0 else 1

        stats, replacements = run_java_optimizer("--apply", jar_path, args.asm_dir)
        if replacements:
            rewrite_jar_atomic(jar_path, replacements)
            verify_zip_integrity(jar_path)
        print(
            f"[APPLY] {jar_path.name}: scanned={stats['scanned']} patched_classes={len(replacements)} "
            f"(enum_values={stats['enum_values']}, pattern_compile={stats['pattern_compile']}, "
            f"math_random={stats['math_random']}, string_buffer={stats['string_buffer']})"
        )
        return 0
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
