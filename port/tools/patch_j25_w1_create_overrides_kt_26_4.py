#!/usr/bin/env python3
"""Wave 1 (w1_create_overrides_kt) Java 25 bytecode optimizer for MC 26.4.

Targets:
  - Create-C1-Overrides-Suite-26.4.jar (tfmg, vintage, cbc_going_ballistic)
  - Create-Kotlin-C1-Suite-26.4.jar (appliedcreate, createtrackmap, createenchantablemachinery, createmetalogistics)

Optimizations (all idempotent, Mixin-safe, Kotlin-safe, class major <= 69):
  1. Cache read-only Enum.values() calls in non-<clinit> methods into private static final arrays
     (or reuse existing $VALUES inside the enum class itself). Only applied when escape analysis
     proves the returned array is never mutated or leaked (read-only AALOAD / ARRAYLENGTH).
  2. Hoist constant-literal Pattern.compile(String[, int]) calls in non-<clinit> methods into
     private static final Pattern fields initialized in <clinit>.
  3. Replace Math.random() with ThreadLocalRandom.current().nextDouble() to eliminate global
     AtomicLong CAS contention.
  4. Replace non-escaping local StringBuffer instances with StringBuilder.

CLI contract:
  --check <jar1> [jar2 ...]  Exit 0 if up-to-date, 1 if pending, 2 on error.
  --apply <jar1> [jar2 ...]  Apply patches atomically and verify; idempotent.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import find_asm_classpath, find_java_tools, rewrite_jar_atomic, verify_zip_integrity

JAVA_TOOL = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class J25W1CreateOverridesKtOptimizer {
    static final Set<String> KNOWN_ENUMS = Set.of(
        "net/minecraft/core/Direction",
        "net/minecraft/core/Direction$Axis",
        "net/minecraft/core/Direction$AxisDirection",
        "net/minecraft/core/Direction$Plane",
        "net/minecraft/world/entity/EquipmentSlot",
        "net/minecraft/world/entity/EquipmentSlot$Type",
        "net/minecraft/world/item/DyeColor",
        "net/minecraft/world/InteractionHand",
        "net/minecraft/world/level/block/Rotation",
        "net/minecraft/world/level/block/Mirror",
        "net/minecraft/world/level/block/state/properties/Half",
        "net/minecraft/world/level/block/state/properties/SlabType",
        "net/minecraft/world/level/block/state/properties/AttachFace",
        "net/minecraft/world/level/block/state/properties/RailShape",
        "net/minecraft/world/level/block/state/properties/RedstoneSide",
        "net/minecraft/world/level/block/state/properties/StairsShape",
        "net/minecraft/world/level/block/state/properties/WallSide",
        "net/minecraft/world/level/LightLayer",
        "net/minecraft/world/Difficulty",
        "net/minecraft/world/level/GameType",
        "net/minecraft/ChatFormatting",
        "com/simibubi/create/content/kinetics/base/IRotate$SpeedLevel",
        "com/simibubi/create/content/kinetics/belt/BeltSlope",
        "com/simibubi/create/content/kinetics/belt/BeltPart",
        "com/simibubi/create/content/processing/burner/BlazeBurnerBlock$HeatLevel",
        "com/simibubi/create/content/processing/recipe/HeatCondition",
        "com/simibubi/create/content/logistics/filter/FilterItemStack$AttributeFilterItemStack$WhitelistMode",
        "com/simibubi/create/content/contraptions/bearing/IBearingBlockEntity$RotationMode",
        "com/simibubi/create/content/trains/signal/SignalBlockEntity$SignalState",
        "com/simibubi/create/content/schematics/cannon/SchematicannonBlockEntity$State",
        "com/simibubi/create/content/logistics/packagerLink/LogisticallyLinkedBehaviour$RequestType",
        "net/createmod/catnip/api/math/Pointing",
        "appeng/api/config/YesNo",
        "net/minecraft/world/level/block/entity/SignTextSlot",
        "net/neoforged/neoforge/fluids/capability/IFluidHandler$FluidAction",
        "java/time/DayOfWeek",
        "java/time/Month"
    );

    static final Set<String> SAFE_SB_METHODS = Set.of(
        "<init>", "append", "toString", "length", "charAt", "setLength",
        "delete", "deleteCharAt", "insert", "replace", "reverse", "substring",
        "indexOf", "lastIndexOf", "capacity", "ensureCapacity", "trimToSize",
        "setCharAt", "appendCodePoint", "isEmpty"
    );

    static class SafeClassWriter extends ClassWriter {
        SafeClassWriter(ClassReader cr, int flags) {
            super(cr, flags);
        }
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

    static boolean isMixinClass(ClassNode cn) {
        if (cn.invisibleAnnotations != null) {
            for (AnnotationNode an : cn.invisibleAnnotations) {
                if ("Lorg/spongepowered/asm/mixin/Mixin;".equals(an.desc)) return true;
            }
        }
        if (cn.visibleAnnotations != null) {
            for (AnnotationNode an : cn.visibleAnnotations) {
                if ("Lorg/spongepowered/asm/mixin/Mixin;".equals(an.desc)) return true;
            }
        }
        return false;
    }

    static boolean isInterfaceOrAnnotation(ClassNode cn) {
        return (cn.access & (Opcodes.ACC_INTERFACE | Opcodes.ACC_ANNOTATION)) != 0;
    }

    static boolean isEnumClass(String owner, Set<String> jarEnums) {
        return jarEnums.contains(owner) || KNOWN_ENUMS.contains(owner);
    }

    /**
     * Check if an INVOKESTATIC <enum>.values() instruction's returned array is strictly read-only
     * and never escapes or gets mutated.
     * Supports:
     *   1) Immediate ARRAYLENGTH (e.g. Enum.values().length)
     *   2) Immediate index push + AALOAD (e.g. Enum.values()[idx])
     *   3) Immediate ASTORE v where v is ONLY ever loaded by ALOAD v followed by ARRAYLENGTH or
     *      (index push + AALOAD), and never overwritten/passed out/stored into.
     */
    static boolean isReadOnlyEnumValuesUse(MethodNode mn, MethodInsnNode call) {
        AbstractInsnNode next = nextReal(call.getNext());
        if (next == null) return false;
        if (next.getOpcode() == Opcodes.ARRAYLENGTH) return true;
        if (isDirectArrayRead(next)) return true;
        if (next.getOpcode() == Opcodes.ASTORE && next instanceof VarInsnNode store) {
            int varIdx = store.var;
            // Verify every store to varIdx is a read-only enum values array and every load is read-only
            int storeCount = 0;
            int loadCount = 0;
            for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn instanceof VarInsnNode vi && vi.var == varIdx) {
                    if (vi.getOpcode() == Opcodes.ASTORE) {
                        storeCount++;
                        AbstractInsnNode src = prevReal(vi.getPrevious());
                        boolean okSrc = (src instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                                && "values".equals(mi.name) && mi.desc.equals("()[L" + mi.owner + ";"))
                            || (src instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC
                                && ("$VALUES".equals(fi.name) || fi.name.startsWith("$j25$ev$")));
                        if (!okSrc) return false;
                    } else if (vi.getOpcode() == Opcodes.ALOAD) {
                        loadCount++;
                        AbstractInsnNode afterLoad = nextReal(vi.getNext());
                        if (afterLoad == null) return false;
                        if (afterLoad.getOpcode() == Opcodes.ARRAYLENGTH) continue;
                        if (isDirectArrayRead(afterLoad)) continue;
                        return false;
                    } else {
                        return false;
                    }
                }
            }
            return storeCount >= 1 && loadCount >= 1;
        }
        return false;
    }

    static boolean isDirectArrayRead(AbstractInsnNode start) {
        // Matches: <single-slot int push> followed by AALOAD (no branches/calls/stores)
        int op = start.getOpcode();
        if (op == Opcodes.ILOAD || (op >= Opcodes.ICONST_M1 && op <= Opcodes.ICONST_5)
                || op == Opcodes.BIPUSH || op == Opcodes.SIPUSH
                || (op == Opcodes.LDC && ((LdcInsnNode) start).cst instanceof Integer)) {
            AbstractInsnNode afterIdx = nextReal(start.getNext());
            return afterIdx != null && afterIdx.getOpcode() == Opcodes.AALOAD;
        }
        return false;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode insn) {
        while (insn != null && (insn instanceof LineNumberNode || insn instanceof FrameNode || insn instanceof LabelNode)) {
            insn = insn.getNext();
        }
        return insn;
    }

    static AbstractInsnNode prevReal(AbstractInsnNode insn) {
        while (insn != null && (insn instanceof LineNumberNode || insn instanceof FrameNode || insn instanceof LabelNode)) {
            insn = insn.getPrevious();
        }
        return insn;
    }

    static Integer extractIntConst(AbstractInsnNode insn) {
        if (insn == null) return null;
        int op = insn.getOpcode();
        if (op >= Opcodes.ICONST_M1 && op <= Opcodes.ICONST_5) return op - Opcodes.ICONST_0;
        if (op == Opcodes.BIPUSH || op == Opcodes.SIPUSH) return ((IntInsnNode) insn).operand;
        if (op == Opcodes.LDC && insn instanceof LdcInsnNode ldc && ldc.cst instanceof Integer iv) return iv;
        return null;
    }

    static MethodNode getOrCreateClinit(ClassNode cn) {
        for (MethodNode mn : cn.methods) {
            if ("<clinit>".equals(mn.name) && "()V".equals(mn.desc)) return mn;
        }
        MethodNode clinit = new MethodNode(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
        clinit.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(clinit);
        return clinit;
    }

    static void appendBeforeReturn(MethodNode clinit, InsnList toInsert) {
        // Insert before every RETURN in <clinit>
        List<AbstractInsnNode> returns = new ArrayList<>();
        for (AbstractInsnNode insn = clinit.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn.getOpcode() == Opcodes.RETURN) returns.add(insn);
        }
        if (returns.isEmpty()) {
            clinit.instructions.add(toInsert);
            clinit.instructions.add(new InsnNode(Opcodes.RETURN));
            return;
        }
        for (int i = 0; i < returns.size(); i++) {
            AbstractInsnNode ret = returns.get(i);
            if (i == returns.size() - 1) {
                clinit.instructions.insertBefore(ret, toInsert);
            } else {
                InsnList copy = new InsnList();
                Map<LabelNode, LabelNode> lm = new HashMap<>();
                for (AbstractInsnNode x = toInsert.getFirst(); x != null; x = x.getNext()) {
                    copy.add(x.clone(lm));
                }
                clinit.instructions.insertBefore(ret, copy);
            }
        }
    }

    static boolean hasField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) {
            if (name.equals(fn.name)) return true;
        }
        return false;
    }

    static String uniqueFieldName(ClassNode cn, String prefix) {
        int i = 0;
        while (hasField(cn, prefix + i)) i++;
        return prefix + i;
    }

    static boolean tryOptimizeStringBuffer(MethodNode mn) {
        // Only optimize if method has NEW java/lang/StringBuffer and NO references to StringBuffer
        // in descriptors/signatures/other methods/fields/returns.
        boolean hasSbNew = false;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn.getOpcode() == Opcodes.NEW && insn instanceof TypeInsnNode ti && "java/lang/StringBuffer".equals(ti.desc)) {
                hasSbNew = true;
                break;
            }
        }
        if (!hasSbNew) return false;
        if (mn.desc.contains("Ljava/lang/StringBuffer;")) return false;
        // Check every instruction in method: StringBuffer may ONLY appear as NEW, or as owner of SAFE_SB_METHODS
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof FieldInsnNode fi) {
                if ("java/lang/StringBuffer".equals(fi.owner) || fi.desc.contains("Ljava/lang/StringBuffer;")) return false;
            } else if (insn instanceof MethodInsnNode mi) {
                if ("java/lang/StringBuffer".equals(mi.owner)) {
                    if (!SAFE_SB_METHODS.contains(mi.name)) return false;
                    // Reject if any parameter is StringBuffer itself (would need desc rewrite too)
                    if (mi.desc.contains("Ljava/lang/StringBuffer;")) {
                        // Return type Ljava/lang/StringBuffer; is fine if we rewrite it to StringBuilder!
                        int rp = mi.desc.indexOf(')');
                        if (mi.desc.substring(0, rp).contains("Ljava/lang/StringBuffer;")) return false;
                    }
                } else {
                    // Reject if passed as argument or returned from another method
                    if (mi.desc.contains("Ljava/lang/StringBuffer;")) return false;
                }
            } else if (insn instanceof InvokeDynamicInsnNode indy) {
                if (indy.desc.contains("Ljava/lang/StringBuffer;")) return false;
            } else if (insn instanceof TypeInsnNode ti) {
                if (ti.getOpcode() != Opcodes.NEW && ti.desc.contains("StringBuffer")) return false;
            } else if (insn.getOpcode() == Opcodes.AASTORE || insn.getOpcode() == Opcodes.MONITORENTER) {
                // Conservative: skip if array store or explicit monitor exists in same method
                return false;
            }
        }
        // Check local variables / try-catch / frames for StringBuffer
        if (mn.tryCatchBlocks != null) {
            for (TryCatchBlockNode tcb : mn.tryCatchBlocks) {
                if ("java/lang/StringBuffer".equals(tcb.type)) return false;
            }
        }
        // Safe to rewrite all java/lang/StringBuffer -> java/lang/StringBuilder in this method!
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof TypeInsnNode ti && "java/lang/StringBuffer".equals(ti.desc)) {
                ti.desc = "java/lang/StringBuilder";
            } else if (insn instanceof MethodInsnNode mi && "java/lang/StringBuffer".equals(mi.owner)) {
                mi.owner = "java/lang/StringBuilder";
                mi.desc = mi.desc.replace("Ljava/lang/StringBuffer;", "Ljava/lang/StringBuilder;");
            }
        }
        if (mn.localVariables != null) {
            for (LocalVariableNode lv : mn.localVariables) {
                if (lv.desc != null) lv.desc = lv.desc.replace("Ljava/lang/StringBuffer;", "Ljava/lang/StringBuilder;");
                if (lv.signature != null) lv.signature = lv.signature.replace("Ljava/lang/StringBuffer;", "Ljava/lang/StringBuilder;");
            }
        }
        return true;
    }

    static void verifyClass(byte[] bytes, String label) throws Exception {
        int major = ((bytes[6] & 0xFF) << 8) | (bytes[7] & 0xFF);
        if (major > 69) throw new IllegalStateException(label + " major=" + major + " > 69");
        ClassReader cr = new ClassReader(bytes);
        ClassNode cn = new ClassNode();
        cr.accept(new CheckClassAdapter(cn, true), 0);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : cn.methods) {
            analyzer.analyze(cn.name, mn);
        }
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0]; // "check" or "apply"
        Path jarPath = Path.of(args[1]);
        Path outDir = args.length > 2 ? Path.of(args[2]) : null;

        // Pass 1: collect all ACC_ENUM classes in this JAR
        Set<String> jarEnums = new HashSet<>();
        Map<String, byte[]> classEntries = new LinkedHashMap<>();
        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            Enumeration<? extends ZipEntry> en = zf.entries();
            while (en.hasMoreElements()) {
                ZipEntry ze = en.nextElement();
                String name = ze.getName();
                if (!name.endsWith(".class") || name.startsWith("META-INF/versions/")) continue;
                byte[] bytes = zf.getInputStream(ze).readAllBytes();
                classEntries.put(name, bytes);
                ClassReader cr = new ClassReader(bytes);
                if ((cr.getAccess() & Opcodes.ACC_ENUM) != 0) {
                    jarEnums.add(cr.getClassName());
                }
            }
        }

        int classesScanned = classEntries.size();
        int classesPatched = 0;
        int enumValuesCached = 0;
        int patternsHoisted = 0;
        int mathRandomReplaced = 0;
        int stringBuffersReplaced = 0;
        List<String> modifiedEntries = new ArrayList<>();

        for (Map.Entry<String, byte[]> e : classEntries.entrySet()) {
            String entryName = e.getKey();
            byte[] origBytes = e.getValue();
            ClassReader cr = new ClassReader(origBytes);
            ClassNode cn = new ClassNode();
            cr.accept(cn, ClassReader.EXPAND_FRAMES);

            boolean isMixin = isMixinClass(cn);
            boolean isIface = isInterfaceOrAnnotation(cn);
            boolean classModified = false;
            boolean needComputeFrames = false;

            // Map enumOwner -> fieldName for this class
            Map<String, String> enumFields = new LinkedHashMap<>();
            // Map "regex\0flags" -> fieldName for this class
            Map<String, String> patFields = new LinkedHashMap<>();
            Map<String, Object[]> patInits = new LinkedHashMap<>();

            // Check if this enum class already has $VALUES
            boolean hasOwnValuesField = false;
            String ownValuesDesc = "[L" + cn.name + ";";
            if ((cn.access & Opcodes.ACC_ENUM) != 0) {
                for (FieldNode fn : cn.fields) {
                    if ("$VALUES".equals(fn.name) && ownValuesDesc.equals(fn.desc)
                            && (fn.access & Opcodes.ACC_STATIC) != 0) {
                        hasOwnValuesField = true;
                        break;
                    }
                }
            }

            for (MethodNode mn : cn.methods) {
                if (mn.instructions == null || mn.instructions.size() == 0) continue;
                boolean isClinit = "<clinit>".equals(mn.name);
                boolean isValuesMethod = "values".equals(mn.name) && mn.desc.equals("()[L" + cn.name + ";");

                // 1. Math.random() -> ThreadLocalRandom.current().nextDouble()
                if (!isMixin) {
                    List<MethodInsnNode> randCalls = new ArrayList<>();
                    for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                        if (insn.getOpcode() == Opcodes.INVOKESTATIC && insn instanceof MethodInsnNode mi
                                && "java/lang/Math".equals(mi.owner) && "random".equals(mi.name) && "()D".equals(mi.desc)) {
                            randCalls.add(mi);
                        }
                    }
                    for (MethodInsnNode mi : randCalls) {
                        InsnList rep = new InsnList();
                        rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/concurrent/ThreadLocalRandom", "current", "()Ljava/util/concurrent/ThreadLocalRandom;", false));
                        rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/ThreadLocalRandom", "nextDouble", "()D", false));
                        mn.instructions.insertBefore(mi, rep);
                        mn.instructions.remove(mi);
                        mathRandomReplaced++;
                        classModified = true;
                        needComputeFrames = true;
                    }
                }

                // 2. Local non-escaping StringBuffer -> StringBuilder
                if (!isMixin && tryOptimizeStringBuffer(mn)) {
                    stringBuffersReplaced++;
                    classModified = true;
                    needComputeFrames = true;
                }

                // 3. Pattern.compile(constant) hoisting (non-<clinit>, non-Mixin, non-interface)
                if (!isClinit && !isMixin && !isIface) {
                    List<MethodInsnNode> patCalls = new ArrayList<>();
                    for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                        if (insn.getOpcode() == Opcodes.INVOKESTATIC && insn instanceof MethodInsnNode mi
                                && "java/util/regex/Pattern".equals(mi.owner) && "compile".equals(mi.name)
                                && ("(Ljava/lang/String;)Ljava/util/regex/Pattern;".equals(mi.desc)
                                    || "(Ljava/lang/String;I)Ljava/util/regex/Pattern;".equals(mi.desc))) {
                            patCalls.add(mi);
                        }
                    }
                    for (MethodInsnNode mi : patCalls) {
                        if ("(Ljava/lang/String;)Ljava/util/regex/Pattern;".equals(mi.desc)) {
                            AbstractInsnNode p1 = prevReal(mi.getPrevious());
                            if (p1 instanceof LdcInsnNode ldc && ldc.cst instanceof String regex) {
                                // Validate regex compiles cleanly
                                try { java.util.regex.Pattern.compile(regex); } catch (Exception ex) { continue; }
                                String key = regex + "\0NONE";
                                String fname = patFields.get(key);
                                if (fname == null) {
                                    fname = uniqueFieldName(cn, "$j25$pat$");
                                    patFields.put(key, fname);
                                    patInits.put(fname, new Object[]{regex, null});
                                    cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
                                        fname, "Ljava/util/regex/Pattern;", null, null));
                                }
                                mn.instructions.remove(ldc);
                                mn.instructions.set(mi, new FieldInsnNode(Opcodes.GETSTATIC, cn.name, fname, "Ljava/util/regex/Pattern;"));
                                patternsHoisted++;
                                classModified = true;
                                needComputeFrames = true;
                            }
                        } else {
                            AbstractInsnNode p2 = prevReal(mi.getPrevious());
                            Integer flags = extractIntConst(p2);
                            AbstractInsnNode p1 = p2 != null ? prevReal(p2.getPrevious()) : null;
                            if (flags != null && p1 instanceof LdcInsnNode ldc && ldc.cst instanceof String regex) {
                                try { java.util.regex.Pattern.compile(regex, flags); } catch (Exception ex) { continue; }
                                String key = regex + "\0" + flags;
                                String fname = patFields.get(key);
                                if (fname == null) {
                                    fname = uniqueFieldName(cn, "$j25$pat$");
                                    patFields.put(key, fname);
                                    patInits.put(fname, new Object[]{regex, flags});
                                    cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
                                        fname, "Ljava/util/regex/Pattern;", null, null));
                                }
                                mn.instructions.remove(ldc);
                                mn.instructions.remove(p2);
                                mn.instructions.set(mi, new FieldInsnNode(Opcodes.GETSTATIC, cn.name, fname, "Ljava/util/regex/Pattern;"));
                                patternsHoisted++;
                                classModified = true;
                                needComputeFrames = true;
                            }
                        }
                    }
                }

                // 4. Read-only Enum.values() caching (non-<clinit>, non-values(), non-Mixin, non-interface)
                if (!isClinit && !isValuesMethod && !isMixin && !isIface) {
                    List<MethodInsnNode> evCalls = new ArrayList<>();
                    for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                        if (insn.getOpcode() == Opcodes.INVOKESTATIC && insn instanceof MethodInsnNode mi
                                && "values".equals(mi.name)
                                && mi.desc.equals("()[L" + mi.owner + ";")
                                && isEnumClass(mi.owner, jarEnums)
                                && isReadOnlyEnumValuesUse(mn, mi)) {
                            // If calling own enum's values(), only optimize if $VALUES exists
                            if (mi.owner.equals(cn.name) && !hasOwnValuesField) continue;
                            evCalls.add(mi);
                        }
                    }
                    for (MethodInsnNode mi : evCalls) {
                        String arrDesc = "[L" + mi.owner + ";";
                        if (mi.owner.equals(cn.name)) {
                            mn.instructions.set(mi, new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "$VALUES", arrDesc));
                        } else {
                            String fname = enumFields.get(mi.owner);
                            if (fname == null) {
                                fname = uniqueFieldName(cn, "$j25$ev$");
                                enumFields.put(mi.owner, fname);
                                cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
                                    fname, arrDesc, null, null));
                            }
                            mn.instructions.set(mi, new FieldInsnNode(Opcodes.GETSTATIC, cn.name, fname, arrDesc));
                        }
                        enumValuesCached++;
                        classModified = true;
                        needComputeFrames = true;
                    }
                }
            }

            if (!classModified) continue;

            // Emit <clinit> initializers for hoisted fields
            if (!enumFields.isEmpty() || !patInits.isEmpty()) {
                MethodNode clinit = getOrCreateClinit(cn);
                InsnList initCode = new InsnList();
                for (Map.Entry<String, String> ef : enumFields.entrySet()) {
                    String enumOwner = ef.getKey();
                    String fname = ef.getValue();
                    String arrDesc = "[L" + enumOwner + ";";
                    initCode.add(new MethodInsnNode(Opcodes.INVOKESTATIC, enumOwner, "values", "()" + arrDesc, false));
                    initCode.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, fname, arrDesc));
                }
                for (Map.Entry<String, Object[]> pf : patInits.entrySet()) {
                    String fname = pf.getKey();
                    String regex = (String) pf.getValue()[0];
                    Integer flags = (Integer) pf.getValue()[1];
                    initCode.add(new LdcInsnNode(regex));
                    if (flags == null) {
                        initCode.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/regex/Pattern", "compile", "(Ljava/lang/String;)Ljava/util/regex/Pattern;", false));
                    } else {
                        initCode.add(new LdcInsnNode(flags));
                        initCode.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/regex/Pattern", "compile", "(Ljava/lang/String;I)Ljava/util/regex/Pattern;", false));
                    }
                    initCode.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, fname, "Ljava/util/regex/Pattern;"));
                }
                appendBeforeReturn(clinit, initCode);
                needComputeFrames = true;
            }

            // Preserve class major <= 69
            if ((cn.version & 0xFFFF) > 69) {
                cn.version = 69;
            }

            int flags = needComputeFrames ? (ClassWriter.COMPUTE_FRAMES | ClassWriter.COMPUTE_MAXS) : ClassWriter.COMPUTE_MAXS;
            ClassWriter cw = new SafeClassWriter(flags);
            cn.accept(cw);
            byte[] outBytes = cw.toByteArray();
            verifyClass(outBytes, entryName);

            classesPatched++;
            modifiedEntries.add(entryName);
            if ("apply".equals(mode) && outDir != null) {
                Path outPath = outDir.resolve(entryName);
                Files.createDirectories(outPath.getParent());
                Files.write(outPath, outBytes);
            }
        }

        // Emit JSON summary on stdout
        System.out.printf(
            "{\"jar\":\"%s\",\"classes_scanned\":%d,\"classes_patched\":%d,\"enum_values_cached\":%d,\"patterns_hoisted\":%d,\"math_random_replaced\":%d,\"string_buffers_replaced\":%d}%n",
            jarPath.getFileName().toString().replace("\"", "\\\""),
            classesScanned, classesPatched, enumValuesCached, patternsHoisted, mathRandomReplaced, stringBuffersReplaced
        );
    }
}
"""


def run_optimizer(jar_path: Path, mode: str, javac: str, java: str, asm_cp: str) -> tuple[dict, dict[str, bytes]]:
    with tempfile.TemporaryDirectory(prefix="j25_w1_co_kt_") as td:
        tmp = Path(td)
        src = tmp / "J25W1CreateOverridesKtOptimizer.java"
        src.write_text(JAVA_TOOL.strip() + "\n", encoding="utf-8", newline="\n")
        subprocess.run(
            [javac, "--release", "25", "-cp", asm_cp, "-d", str(tmp), str(src)],
            check=True,
        )
        out_dir = tmp / "patched_classes"
        out_dir.mkdir(parents=True, exist_ok=True)
        cp = f"{tmp}{os.pathsep}{asm_cp}"
        proc = subprocess.run(
            [java, "-cp", cp, "J25W1CreateOverridesKtOptimizer", mode, str(jar_path), str(out_dir)],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"Optimizer failed on {jar_path.name}:\n{proc.stderr}\n{proc.stdout}")
        summary_line = [ln for ln in proc.stdout.splitlines() if ln.strip().startswith("{")][-1]
        summary = json.loads(summary_line)
        replacements: dict[str, bytes] = {}
        if mode == "apply":
            for p in out_dir.rglob("*.class"):
                rel = p.relative_to(out_dir).as_posix()
                replacements[rel] = p.read_bytes()
        return summary, replacements


def main() -> int:
    ap = argparse.ArgumentParser(description="Wave 1 Java 25 optimizer for Create Overrides & Create Kotlin suites.")
    grp = ap.add_mutually_exclusive_group(required=True)
    grp.add_argument("--check", action="store_true", help="Exit 0 if up-to-date, 1 if pending, 2 on error.")
    grp.add_argument("--apply", action="store_true", help="Apply Java 25 optimizations atomically (idempotent).")
    ap.add_argument("--asm-dir", default=None, help="Optional directory containing OW2 ASM 9 jars.")
    ap.add_argument("jars", nargs="+", help="Target JAR file(s).")
    args = ap.parse_args()

    try:
        javac, java = find_java_tools()
        asm_cp = find_asm_classpath(args.asm_dir)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    any_pending = False
    for raw in args.jars:
        jp = Path(raw)
        if not jp.is_file():
            print(f"ERROR: JAR not found: {jp}", file=sys.stderr)
            return 2
        try:
            mode = "check" if args.check else "apply"
            summary, replacements = run_optimizer(jp, mode, javac, java, asm_cp)
            if args.check:
                if summary["classes_patched"] > 0:
                    any_pending = True
                    print(
                        f"PENDING {jp.name}: scanned={summary['classes_scanned']} "
                        f"patchable={summary['classes_patched']} "
                        f"(enum_values={summary['enum_values_cached']}, "
                        f"patterns={summary['patterns_hoisted']}, "
                        f"math_random={summary['math_random_replaced']}, "
                        f"string_buffer={summary['string_buffers_replaced']})"
                    )
                else:
                    print(f"UP_TO_DATE {jp.name}: scanned={summary['classes_scanned']} patchable=0")
            else:
                if replacements:
                    rewrite_jar_atomic(jp, replacements)
                    verify_zip_integrity(jp)
                    print(
                        f"APPLIED {jp.name}: scanned={summary['classes_scanned']} "
                        f"patched={len(replacements)} "
                        f"(enum_values={summary['enum_values_cached']}, "
                        f"patterns={summary['patterns_hoisted']}, "
                        f"math_random={summary['math_random_replaced']}, "
                        f"string_buffer={summary['string_buffers_replaced']})"
                    )
                else:
                    print(f"UNCHANGED {jp.name}: scanned={summary['classes_scanned']} patched=0")
        except Exception as exc:
            print(f"ERROR on {jp}: {exc}", file=sys.stderr)
            return 2

    if args.check:
        return 1 if any_pending else 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
