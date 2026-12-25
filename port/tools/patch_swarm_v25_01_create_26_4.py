#!/usr/bin/env python3
"""
Wave 3 Slice 01 patcher for Create-Suite-26.4.jar (MC 26.4 / NeoForge).

Fixes verified log warnings, MC 26.4 port bugs (SDL3 keys/mouse, DataComponentPatch,
Fluid/Holder equality, LevelAccessor CCE, QuartPos/block-coord biome lookup,
legacy plural recipe path), and real gameplay/crash/dupe bugs across bundled
Create + addons + nested JiJ esl-neoforge.

Uses OW2 ASM 9.x with ClassReader.EXPAND_FRAMES, ClassWriter.COMPUTE_MAXS,
explicit F_NEW frames on inserted branches, CheckClassAdapter, and BasicVerifier.
Deterministic ZIP output: FIXED_DT=(1980,1,1,0,0,0), sorted entries, signatures
stripped, ZIP_STORED preserved for META-INF/jarjar/*.jar and originally stored entries.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from jar_tools import find_asm_jars, find_java_tool, is_signature_entry, sha256_file  # noqa: E402

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v5\Create-Suite-26.4.jar")
ESL_JIJ_NAME = "META-INF/jarjar/esl-neoforge-26.4-1.0.3+neoforge-mc26.4.jar"
FIXED_DT = (1980, 1, 1, 0, 0, 0)

# Data/asset JSON fixes
INTERIORS_RECIPES_PREFIX = "data/interiors/recipes/"
INTERIORS_RECIPE_PREFIX = "data/interiors/recipe/"
CREATEDECO_WINDOW_ALT = "assets/createdeco/models/block/warp_pipe/window_alt.json"
CREATEDECO_WINDOW_ALT_OLD_PARENT = "create:block/fluid_pipe/window_alt"
CREATEDECO_WINDOW_ALT_NEW_PARENT = "create:block/fluid_pipe/window"

JAVA_PATCHER_SOURCE = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class CreateSuiteV25Patcher {

    static final int EXPAND = ClassReader.EXPAND_FRAMES;
    static final int MAXS = ClassWriter.COMPUTE_MAXS;

    static class PatchResult {
        final String status; // PATCHED, ALREADY, FAIL
        final byte[] bytes;
        final String detail;
        PatchResult(String status, byte[] bytes, String detail) {
            this.status = status;
            this.bytes = bytes;
            this.detail = detail;
        }
    }

    @FunctionalInterface
    interface ClassPatch {
        PatchResult apply(ClassNode cn, byte[] orig);
    }

    static byte[] emitVerified(ClassNode cn, String name) {
        ClassWriter cw = new ClassWriter(MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();

        // Full structural + bytecode verifier pass (BasicVerifier)
        ClassNode checkNode = new ClassNode();
        ClassReader cr = new ClassReader(out);
        cr.accept(new CheckClassAdapter(checkNode, false), EXPAND);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : checkNode.methods) {
            try {
                analyzer.analyze(checkNode.name, mn);
            } catch (AnalyzerException ex) {
                throw new IllegalStateException("BasicVerifier failed on " + name + "." + mn.name + mn.desc + ": " + ex.getMessage(), ex);
            }
        }
        return out;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && (desc == null || mn.desc.equals(desc))) {
                return mn;
            }
        }
        return null;
    }

    static boolean hasMethodCall(MethodNode mn, int opcode, String owner, String name, String desc) {
        for (AbstractInsnNode n : mn.instructions) {
            if (n instanceof MethodInsnNode m && m.getOpcode() == opcode
                    && m.owner.equals(owner) && m.name.equals(name)
                    && (desc == null || m.desc.equals(desc))) {
                return true;
            }
        }
        return false;
    }

    static boolean hasFieldAccess(MethodNode mn, int opcode, String owner, String name) {
        for (AbstractInsnNode n : mn.instructions) {
            if (n instanceof FieldInsnNode f && f.getOpcode() == opcode
                    && f.owner.equals(owner) && f.name.equals(name)) {
                return true;
            }
        }
        return false;
    }

    static boolean hasLdc(MethodNode mn, Object val) {
        for (AbstractInsnNode n : mn.instructions) {
            if (n instanceof LdcInsnNode l && Objects.equals(l.cst, val)) {
                return true;
            }
        }
        return false;
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        AbstractInsnNode p = n.getPrevious();
        while (p != null && (p instanceof LabelNode || p instanceof LineNumberNode || p instanceof FrameNode)) {
            p = p.getPrevious();
        }
        return p;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode p = n.getNext();
        while (p != null && (p instanceof LabelNode || p instanceof LineNumberNode || p instanceof FrameNode)) {
            p = p.getNext();
        }
        return p;
    }

    static Object[] currentLocalsFromFrame(AbstractInsnNode target) {
        // Not used generically; all inserted branches specify explicit full F_NEW frames.
        return new Object[0];
    }

    static int intPushValue(AbstractInsnNode n) {
        if (n == null) return Integer.MIN_VALUE;
        int op = n.getOpcode();
        if (op >= Opcodes.ICONST_M1 && op <= Opcodes.ICONST_5) return op - Opcodes.ICONST_0;
        if (n instanceof IntInsnNode i && (op == Opcodes.BIPUSH || op == Opcodes.SIPUSH)) return i.operand;
        if (n instanceof LdcInsnNode l && l.cst instanceof Integer iv) return iv;
        return Integer.MIN_VALUE;
    }

    static AbstractInsnNode makeIntPush(int v) {
        if (v >= -1 && v <= 5) return new InsnNode(Opcodes.ICONST_0 + v);
        if (v >= Byte.MIN_VALUE && v <= Byte.MAX_VALUE) return new IntInsnNode(Opcodes.BIPUSH, v);
        if (v >= Short.MIN_VALUE && v <= Short.MAX_VALUE) return new IntInsnNode(Opcodes.SIPUSH, v);
        return new LdcInsnNode(v);
    }

    static String makeDescriptorType(Object frameType) {
        if (frameType == Opcodes.INTEGER) return "I";
        return String.valueOf(frameType);
    }

    static int maxLocalUsed(MethodNode mn) {
        int m = 0;
        Type[] args = Type.getArgumentTypes(mn.desc);
        if ((mn.access & Opcodes.ACC_STATIC) == 0) m = 1;
        for (Type t : args) m += t.getSize();
        for (AbstractInsnNode n : mn.instructions) {
            if (n instanceof VarInsnNode v) {
                int sz = (v.getOpcode() == Opcodes.LLOAD || v.getOpcode() == Opcodes.DLOAD
                        || v.getOpcode() == Opcodes.LSTORE || v.getOpcode() == Opcodes.DSTORE) ? 2 : 1;
                if (v.var + sz > m) m = v.var + sz;
            } else if (n instanceof IincInsnNode i) {
                if (i.var + 1 > m) m = i.var + 1;
            }
        }
        return Math.max(m, mn.maxLocals);
    }

    // Helper: replace sipush/ldc keycodes in a method (e.g. 257->40, 335->88)
    static PatchResult patchKeycodes(ClassNode cn, byte[] orig, String mname, String mdesc,
                                     Map<Integer, Integer> map, String label) {
        MethodNode mn = findMethod(cn, mname, mdesc);
        if (mn == null) return new PatchResult("FAIL", orig, label + ": missing method " + mname + mdesc);
        int changed = 0;
        int already = 0;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            int val = intPushValue(n);
            if (map.containsKey(val)) {
                mn.instructions.set(n, makeIntPush(map.get(val)));
                changed++;
            } else if (map.containsValue(val)) {
                already++;
            }
        }
        if (changed > 0) return new PatchResult("PATCHED", emitVerified(cn, cn.name), label + ": replaced " + changed + " keycodes");
        if (already > 0) return new PatchResult("ALREADY", orig, label + ": already SDL3 keycodes (" + already + ")");
        return new PatchResult("FAIL", orig, label + ": no matching keycode constants");
    }

    // Helper: compute exact F_NEW locals at a point inside mn using BasicInterpreter? Better: Analyzer!
    static class PreservingInterpreter extends BasicInterpreter {
        PreservingInterpreter() { super(Opcodes.ASM9); }

        @Override
        public BasicValue newValue(Type type) {
            if (type == null) return BasicValue.UNINITIALIZED_VALUE;
            return switch (type.getSort()) {
                case Type.VOID -> null;
                case Type.BOOLEAN, Type.CHAR, Type.BYTE, Type.SHORT, Type.INT -> BasicValue.INT_VALUE;
                case Type.FLOAT -> BasicValue.FLOAT_VALUE;
                case Type.LONG -> BasicValue.LONG_VALUE;
                case Type.DOUBLE -> BasicValue.DOUBLE_VALUE;
                case Type.ARRAY, Type.OBJECT -> new BasicValue(type);
                default -> throw new AssertionError("Unknown type: " + type);
            };
        }

        @Override
        public BasicValue newOperation(AbstractInsnNode insn) throws AnalyzerException {
            if (insn.getOpcode() == Opcodes.ACONST_NULL) {
                return new BasicValue(Type.getObjectType("null"));
            }
            if (insn instanceof TypeInsnNode ti && insn.getOpcode() == Opcodes.NEW) {
                return new BasicValue(Type.getObjectType(ti.desc));
            }
            if (insn instanceof LdcInsnNode ldc) {
                Object value = ldc.cst;
                if (value instanceof String) return new BasicValue(Type.getObjectType("java/lang/String"));
                if (value instanceof Type t) {
                    int s = t.getSort();
                    if (s == Type.OBJECT || s == Type.ARRAY) return new BasicValue(Type.getObjectType("java/lang/Class"));
                    if (s == Type.METHOD) return new BasicValue(Type.getObjectType("java/lang/invoke/MethodType"));
                }
            }
            return super.newOperation(insn);
        }

        @Override
        public BasicValue merge(BasicValue v1, BasicValue v2) {
            if (v1.equals(v2)) return v1;
            Type t1 = v1.getType(), t2 = v2.getType();
            if (v1.isReference() && v2.isReference()) {
                if (t1 != null && "null".equals(t1.getInternalName())) return v2;
                if (t2 != null && "null".equals(t2.getInternalName())) return v1;
                return BasicValue.REFERENCE_VALUE;
            }
            return BasicValue.UNINITIALIZED_VALUE;
        }
    }

    static Frame<BasicValue> frameAt(ClassNode cn, MethodNode mn, AbstractInsnNode target) {
        try {
            Analyzer<BasicValue> a = new Analyzer<>(new PreservingInterpreter());
            Frame<BasicValue>[] frames = a.analyze(cn.name, mn);
            int idx = mn.instructions.indexOf(target);
            if (idx >= 0 && idx < frames.length) return frames[idx];
        } catch (AnalyzerException e) {
            throw new IllegalStateException("Frame analysis failed on " + cn.name + "." + mn.name + mn.desc, e);
        }
        return null;
    }

    static Object basicToFrameType(BasicValue v) {
        if (v == null || v == BasicValue.UNINITIALIZED_VALUE) return Opcodes.TOP;
        Type t = v.getType();
        if (t == null) return Opcodes.NULL;
        if ("null".equals(t.getInternalName())) return Opcodes.NULL;
        return switch (t.getSort()) {
            case Type.BOOLEAN, Type.BYTE, Type.CHAR, Type.SHORT, Type.INT -> Opcodes.INTEGER;
            case Type.FLOAT -> Opcodes.FLOAT;
            case Type.LONG -> Opcodes.LONG;
            case Type.DOUBLE -> Opcodes.DOUBLE;
            case Type.OBJECT, Type.ARRAY -> t.getInternalName();
            default -> Opcodes.TOP;
        };
    }

    static FrameNode buildFNewFrame(Frame<BasicValue> fr, Object[] extraStack) {
        List<Object> locals = new ArrayList<>();
        int i = 0;
        while (i < fr.getLocals()) {
            BasicValue v = fr.getLocal(i);
            Object ft = basicToFrameType(v);
            locals.add(ft);
            if (ft == Opcodes.LONG || ft == Opcodes.DOUBLE) i += 2;
            else i += 1;
        }
        // Trim trailing TOPs
        while (!locals.isEmpty() && locals.get(locals.size() - 1) == Opcodes.TOP) {
            locals.remove(locals.size() - 1);
        }
        List<Object> stack = new ArrayList<>();
        if (extraStack == null) {
            for (int s = 0; s < fr.getStackSize(); s++) {
                stack.add(basicToFrameType(fr.getStack(s)));
            }
        } else {
            Collections.addAll(stack, extraStack);
        }
        return new FrameNode(Opcodes.F_NEW, locals.size(), locals.toArray(), stack.size(), stack.toArray());
    }

    // =====================================================================
    // Individual verified transforms
    // =====================================================================

    static Map<String, ClassPatch> buildMainPatches() {
        Map<String, ClassPatch> m = new LinkedHashMap<>();

        // 1. DnDesires: revert duplicate BASE_TAB event.accept() injection in DesiresCreativeTabs.addCreative.
        // Registrate's AbstractRegistrate.onBuildCreativeModeTabContents -> ItemBuilder.lambda$tab$0 already
        // populates BASE_TAB; injecting event.accept() crashes Creative Inventory with:
        //   IllegalArgumentException: Itemstack 1 dndesires:chocolate_milkshake already exists in the tab's list
        m.put("dev/lopyluna/dndesires/register/DesiresCreativeTabs.class", (cn, orig) -> {
            MethodNode mn = findMethod(cn, "addCreative", "(Lnet/neoforged/neoforge/event/BuildCreativeModeTabContentsEvent;)V");
            if (mn == null) return new PatchResult("FAIL", orig, "missing addCreative");
            if (!hasMethodCall(mn, Opcodes.INVOKEVIRTUAL,
                    "net/neoforged/neoforge/event/BuildCreativeModeTabContentsEvent",
                    "accept", "(Lnet/minecraft/world/level/ItemLike;)V")) {
                return new PatchResult("ALREADY", orig, "addCreative clean (no duplicate event.accept)");
            }
            // Locate: aload objSlot; instanceof BurstPackageItem; ifeq acceptCheck
            for (AbstractInsnNode n : mn.instructions.toArray()) {
                if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.INSTANCEOF
                        && ti.desc.equals("dev/lopyluna/dndesires/content/items/packages/BurstPackageItem")) {
                    AbstractInsnNode jmp = nextReal(ti);
                    AbstractInsnNode prev = prevReal(ti);
                    if (!(jmp instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFEQ)) continue;
                    if (!(prev instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD)) continue;
                    int objSlot = vi.var;
                    LabelNode acceptCheck = ji.label;
                    // Match exact 10 injected instructions starting after acceptCheck (+ optional FrameNode)
                    AbstractInsnNode a0 = nextReal(acceptCheck);
                    AbstractInsnNode a1 = nextReal(a0);
                    AbstractInsnNode a2 = nextReal(a1);
                    AbstractInsnNode a3 = nextReal(a2);
                    AbstractInsnNode a4 = nextReal(a3);
                    AbstractInsnNode a5 = nextReal(a4);
                    AbstractInsnNode a6 = nextReal(a5);
                    AbstractInsnNode a7 = nextReal(a6);
                    AbstractInsnNode a8 = nextReal(a7);
                    AbstractInsnNode a9 = nextReal(a8);
                    boolean match =
                        a0 instanceof VarInsnNode v0 && v0.getOpcode() == Opcodes.ALOAD && v0.var == objSlot
                        && a1 instanceof TypeInsnNode t1 && t1.getOpcode() == Opcodes.INSTANCEOF && t1.desc.equals("net/minecraft/world/item/Item")
                        && a2 instanceof JumpInsnNode j2 && j2.getOpcode() == Opcodes.IFEQ
                        && a3 instanceof VarInsnNode v3 && v3.getOpcode() == Opcodes.ALOAD && v3.var == objSlot
                        && a4 instanceof FieldInsnNode f4 && f4.getOpcode() == Opcodes.GETSTATIC
                            && f4.owner.equals("net/minecraft/world/item/Items") && f4.name.equals("AIR")
                        && a5 instanceof JumpInsnNode j5 && j5.getOpcode() == Opcodes.IF_ACMPEQ
                        && a6 instanceof VarInsnNode v6 && v6.getOpcode() == Opcodes.ALOAD && v6.var == 0
                        && a7 instanceof VarInsnNode v7 && v7.getOpcode() == Opcodes.ALOAD && v7.var == objSlot
                        && a8 instanceof TypeInsnNode t8 && t8.getOpcode() == Opcodes.CHECKCAST && t8.desc.equals("net/minecraft/world/item/Item")
                        && a9 instanceof MethodInsnNode m9 && m9.getOpcode() == Opcodes.INVOKEVIRTUAL
                            && m9.owner.equals("net/neoforged/neoforge/event/BuildCreativeModeTabContentsEvent")
                            && m9.name.equals("accept") && m9.desc.equals("(Lnet/minecraft/world/level/ItemLike;)V");
                    if (!match) continue;
                    LabelNode skipAccept = ((JumpInsnNode) a2).label;
                    if (((JumpInsnNode) a5).label != skipAccept) continue;
                    ji.label = skipAccept;
                    // Remove acceptCheck label, its F_NEW frame, and all 10 injected instructions up to skipAccept
                    AbstractInsnNode cur = acceptCheck;
                    while (cur != null && cur != skipAccept) {
                        AbstractInsnNode nxt = cur.getNext();
                        mn.instructions.remove(cur);
                        cur = nxt;
                    }
                    // Also remove any extra jump references to acceptCheck just in case (none expected)
                    if (hasMethodCall(mn, Opcodes.INVOKEVIRTUAL,
                            "net/neoforged/neoforge/event/BuildCreativeModeTabContentsEvent",
                            "accept", "(Lnet/minecraft/world/level/ItemLike;)V")) {
                        return new PatchResult("FAIL", orig, "unexpected remaining accept() call in addCreative");
                    }
                    return new PatchResult("PATCHED", emitVerified(cn, cn.name), "removed duplicate BASE_TAB event.accept() injection (BurstPackageItem remove preserved)");
                }
            }
            return new PatchResult("FAIL", orig, "injected event.accept() pattern not found in addCreative");
        });

        // 2. Copycats CatMixin: remove foreign SynchedEntityData.defineId on Cat
        m.put("com/copycatsplus/copycats/mixin/entity/CatMixin.class", (cn, orig) -> {
            boolean hasOldField = cn.fields.stream().anyMatch(f -> f.name.equals("DATA_NATURAL_VARIANT_ID"));
            boolean hasNewField = cn.fields.stream().anyMatch(f -> f.name.equals("copycats$naturalVariant"));
            if (!hasOldField && hasNewField) {
                return new PatchResult("ALREADY", orig, "CatMixin already uses @Unique field");
            }
            if (!hasOldField) return new PatchResult("FAIL", orig, "DATA_NATURAL_VARIANT_ID missing unexpectedly");

            cn.fields.removeIf(f -> f.name.equals("DATA_NATURAL_VARIANT_ID"));
            cn.methods.removeIf(mn -> mn.name.equals("<clinit>") || mn.name.equals("defineNaturalVariant"));

            FieldNode fn = new FieldNode(Opcodes.ACC_PRIVATE, "copycats$naturalVariant", "Lnet/minecraft/core/Holder;",
                    "Lnet/minecraft/core/Holder<Lnet/minecraft/world/entity/animal/feline/CatVariant;>;", null);
            fn.visibleAnnotations = new ArrayList<>();
            fn.visibleAnnotations.add(new AnnotationNode("Lorg/spongepowered/asm/mixin/Unique;"));
            cn.fields.add(fn);

            MethodNode getter = findMethod(cn, "getNaturalVariant", "()Lnet/minecraft/core/Holder;");
            MethodNode setter = findMethod(cn, "setNaturalVariant", "(Lnet/minecraft/core/Holder;)V");
            if (getter == null || setter == null) return new PatchResult("FAIL", orig, "missing get/setNaturalVariant");

            getter.instructions.clear();
            getter.tryCatchBlocks.clear();
            getter.localVariables = null;
            LabelNode lRet = new LabelNode();
            InsnList gi = getter.instructions;
            gi.add(new VarInsnNode(Opcodes.ALOAD, 0));
            gi.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "copycats$naturalVariant", "Lnet/minecraft/core/Holder;"));
            gi.add(new VarInsnNode(Opcodes.ASTORE, 1));
            gi.add(new VarInsnNode(Opcodes.ALOAD, 1));
            gi.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
            gi.add(new VarInsnNode(Opcodes.ALOAD, 1));
            gi.add(new InsnNode(Opcodes.ARETURN));
            gi.add(lRet);
            gi.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{cn.name, "net/minecraft/core/Holder"}, 0, new Object[]{}));
            gi.add(new VarInsnNode(Opcodes.ALOAD, 0));
            gi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "level", "()Lnet/minecraft/world/level/Level;", false));
            gi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "registryAccess", "()Lnet/minecraft/core/RegistryAccess;", false));
            gi.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/core/registries/Registries", "CAT_VARIANT", "Lnet/minecraft/resources/ResourceKey;"));
            gi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/RegistryAccess", "lookupOrThrow", "(Lnet/minecraft/resources/ResourceKey;)Lnet/minecraft/core/Registry;", true));
            gi.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/entity/animal/feline/CatVariants", "ALL_BLACK", "Lnet/minecraft/resources/ResourceKey;"));
            gi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/Registry", "getOrThrow", "(Lnet/minecraft/resources/ResourceKey;)Lnet/minecraft/core/Holder$Reference;", true));
            gi.add(new InsnNode(Opcodes.ARETURN));

            setter.instructions.clear();
            setter.tryCatchBlocks.clear();
            setter.localVariables = null;
            InsnList si = setter.instructions;
            si.add(new VarInsnNode(Opcodes.ALOAD, 0));
            si.add(new VarInsnNode(Opcodes.ALOAD, 1));
            si.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "copycats$naturalVariant", "Lnet/minecraft/core/Holder;"));
            si.add(new InsnNode(Opcodes.RETURN));

            return new PatchResult("PATCHED", emitVerified(cn, cn.name), "replaced foreign SynchedEntityData on Cat with @Unique field");
        });

        // 3. Catnip ValueEntry: resetButton.setX(getY()+10)->setY + Optional unwrap in isCurrentValueDefault
        m.put("net/createmod/catnip/impl/client/gui/config/entry/ValueEntry.class", (cn, orig) -> {
            int fixes = 0, already = 0;
            MethodNode extract = findMethod(cn, "extractContent", "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;IIZF)V");
            if (extract == null) return new PatchResult("FAIL", orig, "missing extractContent");
            for (AbstractInsnNode n : extract.instructions.toArray()) {
                if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                        && mi.name.equals("setX") && mi.desc.equals("(I)V")) {
                    // Check preceding sequence involves getY()
                    AbstractInsnNode p = n;
                    boolean sawGetY = false;
                    boolean sawReset = false;
                    for (int k = 0; k < 8 && p != null; k++) {
                        p = prevReal(p);
                        if (p instanceof MethodInsnNode pm && pm.name.equals("getY")) sawGetY = true;
                        if (p instanceof FieldInsnNode pf && pf.name.equals("resetButton")) sawReset = true;
                    }
                    if (sawGetY && sawReset) {
                        mi.name = "setY";
                        fixes++;
                    }
                }
            }
            if (fixes == 0) {
                for (AbstractInsnNode n : extract.instructions) {
                    if (n instanceof MethodInsnNode mi && mi.name.equals("setY") && mi.desc.equals("(I)V")) {
                        already++;
                    }
                }
            }
            MethodNode isDef = findMethod(cn, "isCurrentValueDefault", "()Z");
            if (isDef == null) return new PatchResult("FAIL", orig, "missing isCurrentValueDefault");
            if (hasMethodCall(isDef, Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isPresent", "()Z")) {
                already++;
            } else {
                // Pattern: aload 1 (Optional); invokevirtual Object.equals(Object)Z; ireturn
                boolean patchedDef = false;
                for (AbstractInsnNode n : isDef.instructions.toArray()) {
                    if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                            && mi.owner.equals("java/lang/Object") && mi.name.equals("equals")
                            && mi.desc.equals("(Ljava/lang/Object;)Z")) {
                        AbstractInsnNode prev = prevReal(mi);
                        if (prev instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 1) {
                            LabelNode lFalse = new LabelNode();
                            LabelNode lEnd = new LabelNode();
                            // Stack before: [defaultVal, opt]
                            // Replace aload 1; equals with:
                            // astore 2; aload 1; invokevirtual Optional.isPresent; ifeq lFalse; aload 1; invokevirtual Optional.get; invokevirtual Object.equals; goto lEnd; lFalse: iconst_0; lEnd:
                            Frame<BasicValue> fr = frameAt(cn, isDef, prev);
                            if (fr == null) return new PatchResult("FAIL", orig, "no frame in isCurrentValueDefault");
                            mnAssertStack(fr, 1);
                            // We insert before prev and replace prev+mi
                            int tmp = maxLocalUsed(isDef);
                            isDef.maxLocals = Math.max(isDef.maxLocals, tmp + 1);
                            InsnList ins = new InsnList();
                            ins.add(new VarInsnNode(Opcodes.ASTORE, tmp)); // save defaultVal
                            ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
                            ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isPresent", "()Z", false));
                            ins.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));
                            ins.add(new VarInsnNode(Opcodes.ALOAD, tmp));
                            ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
                            ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
                            ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Object", "equals", "(Ljava/lang/Object;)Z", false));
                            ins.add(new JumpInsnNode(Opcodes.GOTO, lEnd));
                            ins.add(lFalse);
                            ins.add(buildFNewFrame(fr, new Object[0]));
                            ins.add(new InsnNode(Opcodes.ICONST_0));
                            ins.add(lEnd);
                            ins.add(buildFNewFrame(fr, new Object[]{Opcodes.INTEGER}));
                            isDef.instructions.insertBefore(prev, ins);
                            isDef.instructions.remove(prev);
                            isDef.instructions.remove(mi);
                            patchedDef = true;
                            fixes++;
                            break;
                        }
                    }
                }
                if (!patchedDef) return new PatchResult("FAIL", orig, "isCurrentValueDefault pattern not found");
            }
            if (fixes > 0) return new PatchResult("PATCHED", emitVerified(cn, cn.name), "fixed ValueEntry (" + fixes + " edits)");
            return new PatchResult("ALREADY", orig, "already fixed");
        });

        // 4. DragonLib DLGuiComponent: setX oldX=this.x, setY oldY=this.y
        m.put("de/mrjulsen/mcdragonlib/client/gui/widgets/base/DLGuiComponent.class", (cn, orig) -> {
            int fixes = 0;
            MethodNode sx = findMethod(cn, "setX", "(D)V");
            MethodNode sy = findMethod(cn, "setY", "(D)V");
            if (sx == null || sy == null) return new PatchResult("FAIL", orig, "missing setX/setY");
            // setX: starts with dload_1; dstore_3 (copies param x instead of this.x!)
            AbstractInsnNode s0 = sx.instructions.getFirst();
            while (s0 != null && (s0 instanceof LabelNode || s0 instanceof LineNumberNode || s0 instanceof FrameNode)) s0 = s0.getNext();
            if (s0 instanceof VarInsnNode v0 && v0.getOpcode() == Opcodes.DLOAD && v0.var == 1) {
                InsnList ins = new InsnList();
                ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
                ins.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "x", "D"));
                sx.instructions.insertBefore(v0, ins);
                sx.instructions.remove(v0);
                fixes++;
            }
            // setY: starts with aload_0; getfield x:D -> change x to y!
            AbstractInsnNode y0 = sy.instructions.getFirst();
            while (y0 != null && (y0 instanceof LabelNode || y0 instanceof LineNumberNode || y0 instanceof FrameNode)) y0 = y0.getNext();
            if (y0 instanceof VarInsnNode && y0.getOpcode() == Opcodes.ALOAD) {
                AbstractInsnNode y1 = nextReal(y0);
                if (y1 instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD
                        && fi.owner.equals(cn.name) && fi.name.equals("x") && fi.desc.equals("D")) {
                    fi.name = "y";
                    fixes++;
                }
            }
            if (fixes > 0) return new PatchResult("PATCHED", emitVerified(cn, cn.name), "fixed oldX/oldY (" + fixes + ")");
            if (hasFieldAccess(sx, Opcodes.GETFIELD, cn.name, "x") && hasFieldAccess(sy, Opcodes.GETFIELD, cn.name, "y")) {
                return new PatchResult("ALREADY", orig, "already reads this.x / this.y");
            }
            return new PatchResult("FAIL", orig, "unexpected setX/setY bytecode");
        });

        // 5. Create ScheduleScreen: action button 0->1 (x11), 1->3 (x1); keyPressed 257/335 -> 40/88
        m.put("com/simibubi/create/content/trains/schedule/ScheduleScreen.class", (cn, orig) -> {
            int fixes = 0;
            MethodNode action = findMethod(cn, "action", "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;DDI)Z");
            if (action == null) return new PatchResult("FAIL", orig, "missing action");
            // click is local var 6
            for (AbstractInsnNode n : action.instructions.toArray()) {
                if (n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ILOAD && vi.var == 6) {
                    AbstractInsnNode n1 = nextReal(vi);
                    if (n1 instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNE) {
                        // click == 0 -> click == 1
                        action.instructions.insert(vi, new InsnNode(Opcodes.ICONST_1));
                        ji.setOpcode(Opcodes.IF_ICMPNE);
                        fixes++;
                    } else if (n1 != null && n1.getOpcode() == Opcodes.ICONST_1) {
                        AbstractInsnNode n2 = nextReal(n1);
                        if (n2 instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IF_ICMPNE) {
                            // Only change the RMB delete check (if click == 1), NOT already patched LMB checks.
                            // Original has exactly 1 `iconst_1; if_icmpne` BEFORE our loop converts the 11 `ifne`s.
                            // Wait: in toArray(), we check the original bytecode — `n1` is only ICONST_1 for the RMB check!
                            // Guard idempotency: if any `iconst_3; if_icmpne` exists, we already patched.
                            if (!hasClickCheck(action, 3)) {
                                action.instructions.set(n1, new InsnNode(Opcodes.ICONST_3));
                                fixes++;
                            }
                        }
                    }
                }
            }
            PatchResult kp = patchKeycodes(cn, orig, "keyPressed", "(III)Z", Map.of(257, 40, 335, 88), "ScheduleScreen.keyPressed");
            if (kp.status.equals("FAIL")) return kp;
            if (fixes > 0 || kp.status.equals("PATCHED")) {
                return new PatchResult("PATCHED", emitVerified(cn, cn.name), "action=" + fixes + ", keyPressed=" + kp.status);
            }
            if (hasClickCheck(action, 3) && hasClickCheck(action, 1)) {
                return new PatchResult("ALREADY", orig, "already SDL3 buttons & keys");
            }
            return new PatchResult("FAIL", orig, "action checks not found");
        });

        // 6. StockKeeperCategoryScreen keyPressed 257/335 -> 40/88
        m.put("com/simibubi/create/content/logistics/stockTicker/StockKeeperCategoryScreen.class", (cn, orig) ->
                patchKeycodes(cn, orig, "keyPressed", "(III)Z", Map.of(257, 40, 335, 88), "StockKeeperCategoryScreen"));

        // 7. StockKeeperRequestScreen.getHoveredIngredient Rect2i(x,y,x+18,y+18) -> Rect2i(x,y,18,18)
        m.put("com/simibubi/create/content/logistics/stockTicker/StockKeeperRequestScreen.class", (cn, orig) -> {
            MethodNode mn = findMethod(cn, "getHoveredIngredient", "(II)Ljava/util/Optional;");
            if (mn == null) return new PatchResult("FAIL", orig, "missing getHoveredIngredient");
            int fixes = 0;
            for (AbstractInsnNode n : mn.instructions.toArray()) {
                if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESPECIAL
                        && mi.owner.equals("net/minecraft/client/renderer/Rect2i") && mi.name.equals("<init>")
                        && mi.desc.equals("(IIII)V")) {
                    // Check preceding: iload 7; bipush 18; iadd; iload 8; bipush 18; iadd
                    AbstractInsnNode a6 = prevReal(mi);
                    AbstractInsnNode a5 = a6 == null ? null : prevReal(a6);
                    AbstractInsnNode a4 = a5 == null ? null : prevReal(a5);
                    AbstractInsnNode a3 = a4 == null ? null : prevReal(a4);
                    AbstractInsnNode a2 = a3 == null ? null : prevReal(a3);
                    AbstractInsnNode a1 = a2 == null ? null : prevReal(a2);
                    if (a6 != null && a6.getOpcode() == Opcodes.IADD && intPushValue(a5) == 18
                            && a4 instanceof VarInsnNode v4 && v4.getOpcode() == Opcodes.ILOAD
                            && a3 != null && a3.getOpcode() == Opcodes.IADD && intPushValue(a2) == 18
                            && a1 instanceof VarInsnNode v1 && v1.getOpcode() == Opcodes.ILOAD) {
                        mn.instructions.remove(a6);
                        mn.instructions.remove(a4);
                        mn.instructions.remove(a3);
                        mn.instructions.remove(a1);
                        fixes++;
                    }
                }
            }
            if (fixes > 0) return new PatchResult("PATCHED", emitVerified(cn, cn.name), "fixed Rect2i width/height (" + fixes + ")");
            // Check already fixed: bipush 18; bipush 18; invokespecial Rect2i.<init>
            for (AbstractInsnNode n : mn.instructions) {
                if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/client/renderer/Rect2i") && mi.name.equals("<init>")) {
                    AbstractInsnNode p1 = prevReal(mi);
                    AbstractInsnNode p2 = p1 == null ? null : prevReal(p1);
                    if (intPushValue(p1) == 18 && intPushValue(p2) == 18) {
                        return new PatchResult("ALREADY", orig, "already Rect2i(x,y,18,18)");
                    }
                }
            }
            return new PatchResult("FAIL", orig, "Rect2i pattern not found");
        });

        // 8. WeightEditBox keyPressed(KeyEvent) 257/335 -> 40/88
        m.put("com/agent772/createshufflefilter/screen/widget/WeightEditBox.class", (cn, orig) ->
                patchKeycodes(cn, orig, "keyPressed", "(Lnet/minecraft/client/input/KeyEvent;)Z", Map.of(257, 40, 335, 88), "WeightEditBox"));

        // 9. PlayerEditBox keyPressed(KeyEvent) 257 -> 40
        m.put("net/fw14/createAddons/accessDenied/screen/PlayerEditBox.class", (cn, orig) ->
                patchKeycodes(cn, orig, "keyPressed", "(Lnet/minecraft/client/input/KeyEvent;)Z", Map.of(257, 40), "PlayerEditBox"));

        // 10. TripleCoinSliderWidget isValidClickButton 0 -> 1
        m.put("dev/ithundxr/createnumismatics/content/bank/TripleCoinSliderWidget.class", (cn, orig) ->
                patchIsValidClickButton(cn, orig));

        // 11. GroupedPonderButton isValidClickButton 0 -> 1
        m.put("plus/dragons/createdragonsplus/client/ponder/GroupedPonderButton.class", (cn, orig) ->
                patchIsValidClickButton(cn, orig));

        // 12. CCKeys: FILL_COPYCAT 342 -> 226; isMouseButtonDown 1<<(btn-1)
        m.put("com/copycatsplus/copycats/CCKeys.class", (cn, orig) -> {
            int fixes = 0;
            MethodNode cl = findMethod(cn, "<clinit>", "()V");
            if (cl != null) {
                for (AbstractInsnNode n : cl.instructions.toArray()) {
                    if (intPushValue(n) == 342) {
                        cl.instructions.set(n, makeIntPush(226));
                        fixes++;
                    }
                }
            }
            PatchResult mb = patchMouseBitmask(cn, orig);
            if (mb.status.equals("FAIL")) return mb;
            if (fixes > 0 || mb.status.equals("PATCHED")) {
                return new PatchResult("PATCHED", emitVerified(cn, cn.name), "keyFixes=" + fixes + ", mask=" + mb.status);
            }
            return new PatchResult("ALREADY", orig, "already SDL3 key & bitmask");
        });

        // 13. EncasedKeys: isMouseButtonDown 1<<(btn-1)
        m.put("fr/iglee42/createcasing/registries/EncasedKeys.class", (cn, orig) -> {
            PatchResult mb = patchMouseBitmask(cn, orig);
            if (mb.status.equals("PATCHED")) return new PatchResult("PATCHED", emitVerified(cn, cn.name), mb.detail);
            return mb;
        });

        // 14. SubAccountListScreen: action var6==0 -> var6==1 (x3)
        m.put("dev/ithundxr/createnumismatics/content/bank/SubAccountListScreen.class", (cn, orig) -> {
            MethodNode action = findMethod(cn, "action", "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;DDI)Z");
            if (action == null) return new PatchResult("FAIL", orig, "missing action");
            int fixes = 0, already = 0;
            for (AbstractInsnNode n : action.instructions.toArray()) {
                if (n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ILOAD && vi.var == 6) {
                    AbstractInsnNode n1 = nextReal(vi);
                    if (n1 instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNE) {
                        action.instructions.insert(vi, new InsnNode(Opcodes.ICONST_1));
                        ji.setOpcode(Opcodes.IF_ICMPNE);
                        fixes++;
                    } else if (n1 != null && n1.getOpcode() == Opcodes.ICONST_1
                            && nextReal(n1) instanceof JumpInsnNode ji2 && ji2.getOpcode() == Opcodes.IF_ICMPNE) {
                        already++;
                    }
                }
            }
            if (fixes > 0) return new PatchResult("PATCHED", emitVerified(cn, cn.name), "fixed action LMB checks (" + fixes + ")");
            if (already >= 3) return new PatchResult("ALREADY", orig, "already SDL3 LMB (" + already + ")");
            return new PatchResult("FAIL", orig, "expected 3 action click==0 checks");
        });

        // 15 & 16. SalepointEnergyDisplayWidget & SalepointFluidDisplayWidget: drop `return false` override
        for (String wcls : List.of(
                "dev/ithundxr/createnumismatics/content/salepoint/widgets/SalepointEnergyDisplayWidget.class",
                "dev/ithundxr/createnumismatics/content/salepoint/widgets/SalepointFluidDisplayWidget.class")) {
            m.put(wcls, (cn, orig) -> {
                MethodNode mn = findMethod(cn, "areCoordinatesInRectangle", "(DD)Z");
                if (mn == null) return new PatchResult("ALREADY", orig, "override already removed");
                AbstractInsnNode a0 = mn.instructions.getFirst();
                while (a0 != null && (a0 instanceof LabelNode || a0 instanceof LineNumberNode || a0 instanceof FrameNode)) a0 = a0.getNext();
                AbstractInsnNode a1 = a0 == null ? null : nextReal(a0);
                if (a0 != null && a0.getOpcode() == Opcodes.ICONST_0 && a1 != null && a1.getOpcode() == Opcodes.IRETURN) {
                    cn.methods.remove(mn);
                    return new PatchResult("PATCHED", emitVerified(cn, cn.name), "removed hardcoded return false override");
                }
                return new PatchResult("FAIL", orig, "unexpected areCoordinatesInRectangle body");
            });
        }

        // 17. SubAccountListMenu.quickMoveStack: return ItemStack.EMPTY when !slotsActive()
        m.put("dev/ithundxr/createnumismatics/content/bank/SubAccountListMenu.class", (cn, orig) -> {
            MethodNode mn = findMethod(cn, "quickMoveStack", "(Lnet/minecraft/world/entity/player/Player;I)Lnet/minecraft/world/item/ItemStack;");
            if (mn == null) return new PatchResult("FAIL", orig, "missing quickMoveStack");
            int fixes = 0;
            for (AbstractInsnNode n : mn.instructions.toArray()) {
                if (n instanceof MethodInsnNode mi && mi.name.equals("slotsActive") && mi.desc.equals("()Z")) {
                    AbstractInsnNode j = nextReal(mi);
                    if (j instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNE) {
                        AbstractInsnNode ld = nextReal(ji);
                        AbstractInsnNode ret = ld == null ? null : nextReal(ld);
                        if (ld instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 4
                                && ret != null && ret.getOpcode() == Opcodes.ARETURN) {
                            mn.instructions.set(ld, new FieldInsnNode(Opcodes.GETSTATIC,
                                    "net/minecraft/world/item/ItemStack", "EMPTY", "Lnet/minecraft/world/item/ItemStack;"));
                            fixes++;
                        } else if (ld instanceof FieldInsnNode fi && fi.name.equals("EMPTY")) {
                            return new PatchResult("ALREADY", orig, "already returns ItemStack.EMPTY");
                        }
                    }
                }
            }
            if (fixes > 0) return new PatchResult("PATCHED", emitVerified(cn, cn.name), "returned EMPTY when !slotsActive()");
            return new PatchResult("FAIL", orig, "slotsActive check not found");
        });

        // 18. SalepointBlockItem.useOn: return var15 (local 13) instead of calling super.useOn twice
        m.put("dev/ithundxr/createnumismatics/content/salepoint/SalepointBlockItem.class", (cn, orig) -> {
            MethodNode mn = findMethod(cn, "useOn", "(Lnet/minecraft/world/item/context/UseOnContext;)Lnet/minecraft/world/InteractionResult;");
            if (mn == null) return new PatchResult("FAIL", orig, "missing useOn");
            List<MethodInsnNode> calls = new ArrayList<>();
            for (AbstractInsnNode n : mn.instructions) {
                if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESPECIAL
                        && mi.owner.equals("net/minecraft/world/item/BlockItem") && mi.name.equals("useOn")) {
                    calls.add(mi);
                }
            }
            if (calls.size() == 1) return new PatchResult("ALREADY", orig, "already single super.useOn");
            if (calls.size() != 2) return new PatchResult("FAIL", orig, "expected 2 super.useOn calls, got " + calls.size());
            // First call result stored in local var
            AbstractInsnNode st = nextReal(calls.get(0));
            if (!(st instanceof VarInsnNode store && store.getOpcode() == Opcodes.ASTORE)) {
                return new PatchResult("FAIL", orig, "first super.useOn not stored in local");
            }
            int resSlot = store.var;
            MethodInsnNode second = calls.get(1);
            AbstractInsnNode p1 = prevReal(second); // aload 1
            AbstractInsnNode p0 = p1 == null ? null : prevReal(p1); // aload 0
            if (p0 instanceof VarInsnNode v0 && v0.getOpcode() == Opcodes.ALOAD && v0.var == 0
                    && p1 instanceof VarInsnNode v1 && v1.getOpcode() == Opcodes.ALOAD && v1.var == 1) {
                mn.instructions.set(second, new VarInsnNode(Opcodes.ALOAD, resSlot));
                mn.instructions.remove(p1);
                mn.instructions.remove(p0);
                return new PatchResult("PATCHED", emitVerified(cn, cn.name), "removed duplicate super.useOn");
            }
            return new PatchResult("FAIL", orig, "second super.useOn pattern mismatch");
        });

        // 19. BankAccount: "AdditionalBalance" -> "additionalBalance" in save
        m.put("dev/ithundxr/createnumismatics/content/backend/BankAccount.class", (cn, orig) -> {
            MethodNode save = findMethod(cn, "save", "(Lnet/minecraft/nbt/CompoundTag;Lnet/minecraft/core/HolderLookup$Provider;)Lnet/minecraft/nbt/CompoundTag;");
            if (save == null) return new PatchResult("FAIL", orig, "missing save");
            int fixes = 0;
            for (AbstractInsnNode n : save.instructions) {
                if (n instanceof LdcInsnNode l && "AdditionalBalance".equals(l.cst)) {
                    l.cst = "additionalBalance";
                    fixes++;
                }
            }
            if (fixes > 0) return new PatchResult("PATCHED", emitVerified(cn, cn.name), "normalized AdditionalBalance->additionalBalance in save");
            if (hasLdc(save, "additionalBalance")) return new PatchResult("ALREADY", orig, "already lowercase additionalBalance");
            return new PatchResult("FAIL", orig, "AdditionalBalance literal not found");
        });

        // 20. ItemSalepointState.compactBuffer: don't mutate ItemStack.EMPTY via grow()
        m.put("dev/ithundxr/createnumismatics/content/salepoint/states/ItemSalepointState.class", (cn, orig) -> {
            MethodNode mn = findMethod(cn, "compactBuffer", "()V");
            if (mn == null) return new PatchResult("FAIL", orig, "missing compactBuffer");
            if (hasMethodCall(mn, Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "copyWithCount", "(I)Lnet/minecraft/world/item/ItemStack;")) {
                return new PatchResult("ALREADY", orig, "already handles empty slot via copyWithCount");
            }
            // Replace: aload 2; iload 6; invokevirtual ItemStack.grow(I)V
            // With:    aload 2; invokevirtual isEmpty()Z; ifeq growLbl; aload 4; iload 6; copyWithCount(I); astore 2; goto doneLbl;
            //          growLbl: aload 2; iload 6; grow(I); doneLbl:
            for (AbstractInsnNode n : mn.instructions.toArray()) {
                if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                        && mi.owner.equals("net/minecraft/world/item/ItemStack") && mi.name.equals("grow") && mi.desc.equals("(I)V")) {
                    AbstractInsnNode pCount = prevReal(mi);
                    AbstractInsnNode pStack = pCount == null ? null : prevReal(pCount);
                    if (pStack instanceof VarInsnNode vs && vs.getOpcode() == Opcodes.ALOAD && vs.var == 2
                            && pCount instanceof VarInsnNode vc && vc.getOpcode() == Opcodes.ILOAD) {
                        Frame<BasicValue> fr = frameAt(cn, mn, pStack);
                        if (fr == null) return new PatchResult("FAIL", orig, "no frame at grow");
                        int cntSlot = vc.var;
                        LabelNode growLbl = new LabelNode();
                        LabelNode doneLbl = new LabelNode();
                        InsnList ins = new InsnList();
                        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
                        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "isEmpty", "()Z", false));
                        ins.add(new JumpInsnNode(Opcodes.IFEQ, growLbl));
                        ins.add(new VarInsnNode(Opcodes.ALOAD, 4));
                        ins.add(new VarInsnNode(Opcodes.ILOAD, cntSlot));
                        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "copyWithCount", "(I)Lnet/minecraft/world/item/ItemStack;", false));
                        ins.add(new VarInsnNode(Opcodes.ASTORE, 2));
                        ins.add(new JumpInsnNode(Opcodes.GOTO, doneLbl));
                        ins.add(growLbl);
                        ins.add(buildFNewFrame(fr, new Object[0]));
                        mn.instructions.insertBefore(pStack, ins);
                        InsnList aft = new InsnList();
                        aft.add(doneLbl);
                        aft.add(buildFNewFrame(fr, new Object[0]));
                        mn.instructions.insert(mi, aft);
                        return new PatchResult("PATCHED", emitVerified(cn, cn.name), "used copyWithCount when target slot empty");
                    }
                }
            }
            return new PatchResult("FAIL", orig, "grow pattern not found");
        });

        // 21. SubAccount.updateFrom: UUID != -> !Objects.equals
        m.put("dev/ithundxr/createnumismatics/content/backend/sub_authorization/SubAccount.class", (cn, orig) -> {
            MethodNode mn = findMethod(cn, "updateFrom", "(Ldev/ithundxr/createnumismatics/content/backend/sub_authorization/SubAccount;Lnet/minecraft/core/HolderLookup$Provider;)V");
            if (mn == null) return new PatchResult("FAIL", orig, "missing updateFrom");
            if (hasMethodCall(mn, Opcodes.INVOKESTATIC, "java/util/Objects", "equals", "(Ljava/lang/Object;Ljava/lang/Object;)Z")) {
                return new PatchResult("ALREADY", orig, "already uses Objects.equals");
            }
            for (AbstractInsnNode n : mn.instructions.toArray()) {
                if (n instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IF_ACMPEQ) {
                    mn.instructions.insertBefore(ji, new MethodInsnNode(Opcodes.INVOKESTATIC,
                            "java/util/Objects", "equals", "(Ljava/lang/Object;Ljava/lang/Object;)Z", false));
                    ji.setOpcode(Opcodes.IFNE);
                    return new PatchResult("PATCHED", emitVerified(cn, cn.name), "replaced UUID != with !Objects.equals");
                }
            }
            return new PatchResult("FAIL", orig, "IF_ACMPEQ not found");
        });

        // 22. ExperienceHelper.getExperienceFluidUnit: Holder.equals -> Holder.is
        m.put("plus/dragons/createenchantmentindustry/common/fluids/experience/ExperienceHelper.class", (cn, orig) -> {
            MethodNode mn = findMethod(cn, "getExperienceFluidUnit", "(Lnet/minecraft/core/Holder;)I");
            if (mn == null) return new PatchResult("FAIL", orig, "missing getExperienceFluidUnit");
            if (hasMethodCall(mn, Opcodes.INVOKEINTERFACE, "net/minecraft/core/Holder", "is", "(Lnet/minecraft/core/Holder;)Z")) {
                return new PatchResult("ALREADY", orig, "already uses Holder.is");
            }
            for (AbstractInsnNode n : mn.instructions) {
                if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEINTERFACE
                        && mi.owner.equals("net/minecraft/core/Holder") && mi.name.equals("equals")
                        && mi.desc.equals("(Ljava/lang/Object;)Z")) {
                    mi.name = "is";
                    mi.desc = "(Lnet/minecraft/core/Holder;)Z";
                    return new PatchResult("PATCHED", emitVerified(cn, cn.name), "Holder.equals -> Holder.is(Holder)");
                }
            }
            return new PatchResult("FAIL", orig, "Holder.equals not found");
        });

        // 23. EnchantedBookPrintingBehaviour.create: negate rest::contains predicate
        m.put("plus/dragons/createenchantmentindustry/common/fluids/printer/behaviour/EnchantedBookPrintingBehaviour.class", (cn, orig) -> {
            MethodNode mn = findMethod(cn, "create", null);
            if (mn == null) return new PatchResult("FAIL", orig, "missing create");
            if (hasMethodCall(mn, Opcodes.INVOKEINTERFACE, "java/util/function/Predicate", "negate", "()Ljava/util/function/Predicate;")) {
                return new PatchResult("ALREADY", orig, "already negated removeIf predicate");
            }
            for (AbstractInsnNode n : mn.instructions.toArray()) {
                if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                        && mi.owner.equals("net/minecraft/world/item/enchantment/ItemEnchantments$Mutable")
                        && mi.name.equals("removeIf") && mi.desc.equals("(Ljava/util/function/Predicate;)V")) {
                    mn.instructions.insertBefore(mi, new MethodInsnNode(Opcodes.INVOKEINTERFACE,
                            "java/util/function/Predicate", "negate", "()Ljava/util/function/Predicate;", true));
                    return new PatchResult("PATCHED", emitVerified(cn, cn.name), "negated removeIf predicate");
                }
            }
            return new PatchResult("FAIL", orig, "Mutable.removeIf not found");
        });

        // 24. createdragonsplus OpenEndedPipeMixin: guard onVaporize with if (!simulate)
        m.put("plus/dragons/createdragonsplus/mixin/create/OpenEndedPipeMixin.class", (cn, orig) -> {
            MethodNode mn = findMethod(cn, "provideFluidToSpace$checkVaporize", null);
            if (mn == null) return new PatchResult("FAIL", orig, "missing provideFluidToSpace$checkVaporize");
            for (AbstractInsnNode n : mn.instructions.toArray()) {
                if (n instanceof MethodInsnNode mi && mi.name.equals("onVaporize")) {
                    // Check if already guarded by iload 2; ifne
                    AbstractInsnNode walk = mi;
                    for (int k = 0; k < 10 && walk != null; k++) {
                        walk = prevReal(walk);
                        if (walk instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ILOAD && vi.var == 2) {
                            return new PatchResult("ALREADY", orig, "onVaporize already guarded by !simulate");
                        }
                    }
                    // Start from aload fluidType before onVaporize (5 real insns before)
                    AbstractInsnNode p5 = prevReal(mi); // aload 1 (fluid)
                    AbstractInsnNode p4 = p5 == null ? null : prevReal(p5); // getfield outputPos
                    AbstractInsnNode p3 = p4 == null ? null : prevReal(p4); // aload 0
                    AbstractInsnNode p2 = p3 == null ? null : prevReal(p3); // getfield world
                    AbstractInsnNode p1 = p2 == null ? null : prevReal(p2); // aload 0
                    AbstractInsnNode p0 = p1 == null ? null : prevReal(p1); // aconst_null
                    AbstractInsnNode start = p0 == null ? null : prevReal(p0); // aload fluidType
                    if (start == null) return new PatchResult("FAIL", orig, "cannot locate onVaporize start");
                    Frame<BasicValue> fr = frameAt(cn, mn, start);
                    if (fr == null) return new PatchResult("FAIL", orig, "no frame at onVaporize");
                    LabelNode skip = new LabelNode();
                    InsnList ins = new InsnList();
                    ins.add(new VarInsnNode(Opcodes.ILOAD, 2));
                    ins.add(new JumpInsnNode(Opcodes.IFNE, skip));
                    mn.instructions.insertBefore(start, ins);
                    InsnList aft = new InsnList();
                    aft.add(skip);
                    aft.add(buildFNewFrame(fr, new Object[0]));
                    mn.instructions.insert(mi, aft);
                    return new PatchResult("PATCHED", emitVerified(cn, cn.name), "guarded onVaporize with if (!simulate)");
                }
            }
            return new PatchResult("FAIL", orig, "onVaporize call not found");
        });

        // 25. CanisterBlockEntity.setComponentPatch: guard getPatch with isPatched
        m.put("com/jesz/createdieselgenerators/content/canister/CanisterBlockEntity.class", (cn, orig) -> {
            MethodNode mn = findMethod(cn, "setComponentPatch", "(Lnet/minecraft/core/component/DataComponentPatch;)V");
            if (mn == null) return new PatchResult("FAIL", orig, "missing setComponentPatch");
            if (hasMethodCall(mn, Opcodes.INVOKEVIRTUAL, "net/minecraft/core/component/DataComponentPatch", "isPatched", "(Lnet/minecraft/core/component/DataComponentType;)Z")) {
                return new PatchResult("ALREADY", orig, "already guarded with isPatched");
            }
            for (AbstractInsnNode n : mn.instructions.toArray()) {
                if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                        && mi.owner.equals("net/minecraft/core/component/DataComponentPatch") && mi.name.equals("getPatch")) {
                    AbstractInsnNode getField = prevReal(mi);
                    AbstractInsnNode aload1 = getField == null ? null : prevReal(getField);
                    if (aload1 instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 1
                            && getField instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC) {
                        Frame<BasicValue> fr = frameAt(cn, mn, aload1);
                        if (fr == null) return new PatchResult("FAIL", orig, "no frame in setComponentPatch");
                        LabelNode notPatched = new LabelNode();
                        InsnList ins = new InsnList();
                        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
                        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, fi.owner, fi.name, fi.desc));
                        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                                "net/minecraft/core/component/DataComponentPatch", "isPatched",
                                "(Lnet/minecraft/core/component/DataComponentType;)Z", false));
                        ins.add(new JumpInsnNode(Opcodes.IFEQ, notPatched));
                        mn.instructions.insertBefore(aload1, ins);
                        // Return right before the final RETURN
                        AbstractInsnNode lastRet = null;
                        for (AbstractInsnNode x : mn.instructions) {
                            if (x.getOpcode() == Opcodes.RETURN) lastRet = x;
                        }
                        if (lastRet == null) return new PatchResult("FAIL", orig, "missing RETURN");
                        InsnList aft = new InsnList();
                        aft.add(notPatched);
                        aft.add(buildFNewFrame(fr, new Object[0]));
                        mn.instructions.insertBefore(lastRet, aft);
                        return new PatchResult("PATCHED", emitVerified(cn, cn.name), "guarded getPatch with isPatched");
                    }
                }
            }
            return new PatchResult("FAIL", orig, "getPatch call not found");
        });

        // 26. CDG CopycatBlockMixin.use: move setReturnValue(SUCCESS) inside OIL_BARREL branch
        m.put("com/jesz/createdieselgenerators/mixins/CopycatBlockMixin.class", (cn, orig) -> {
            MethodNode mn = findMethod(cn, "use", null);
            if (mn == null) return new PatchResult("FAIL", orig, "missing use");
            // Find setMaterial and setReturnValue
            AbstractInsnNode setMat = null;
            AbstractInsnNode setRet = null;
            for (AbstractInsnNode n : mn.instructions) {
                if (n instanceof MethodInsnNode mi && mi.name.equals("setMaterial")) setMat = mi;
                if (n instanceof MethodInsnNode mi && mi.name.equals("setReturnValue")) setRet = mi;
            }
            if (setMat == null || setRet == null) return new PatchResult("FAIL", orig, "setMaterial/setReturnValue missing");
            // Already fixed if no JumpInsnNode targets a label strictly between setMat and setRet
            Set<LabelNode> targets = new HashSet<>();
            for (AbstractInsnNode n : mn.instructions) {
                if (n instanceof JumpInsnNode j) targets.add(j.label);
            }
            boolean hasTargetBetween = false;
            AbstractInsnNode scan = setMat.getNext();
            while (scan != null && scan != setRet) {
                if (scan instanceof LabelNode ln && targets.contains(ln)) {
                    hasTargetBetween = true;
                    break;
                }
                scan = scan.getNext();
            }
            if (!hasTargetBetween) {
                return new PatchResult("ALREADY", orig, "setReturnValue already inside if");
            }
            // Redirect jumps targeting the label between setMat and setRet to the final return label,
            // and remove any orphaned FrameNode left between setMat and final RETURN.
            LabelNode retLabel = null;
            AbstractInsnNode cur = setRet.getNext();
            while (cur != null && cur.getOpcode() != Opcodes.RETURN) {
                if (cur instanceof LabelNode ln) retLabel = ln;
                cur = cur.getNext();
            }
            if (retLabel == null) {
                retLabel = new LabelNode();
                AbstractInsnNode retInsn = cur;
                if (retInsn == null) return new PatchResult("FAIL", orig, "missing RETURN");
                mn.instructions.insertBefore(retInsn, retLabel);
            }
            Set<LabelNode> betweenLabels = new HashSet<>();
            scan = setMat.getNext();
            while (scan != null && scan != setRet) {
                if (scan instanceof LabelNode ln && targets.contains(ln)) betweenLabels.add(ln);
                scan = scan.getNext();
            }
            for (AbstractInsnNode n : mn.instructions) {
                if (n instanceof JumpInsnNode j && betweenLabels.contains(j.label)) j.label = retLabel;
            }
            AbstractInsnNode r2 = prevReal(setRet); // getstatic SUCCESS
            AbstractInsnNode r1 = r2 == null ? null : prevReal(r2); // aload 8 (cir)
            if (!(r1 instanceof VarInsnNode && r1.getOpcode() == Opcodes.ALOAD && r2 instanceof FieldInsnNode)) {
                return new PatchResult("FAIL", orig, "setReturnValue pattern mismatch");
            }
            mn.instructions.remove(r1);
            mn.instructions.remove(r2);
            mn.instructions.remove(setRet);
            // Drop any FrameNode sitting at the old orphaned labels before retLabel
            AbstractInsnNode fc = setMat.getNext();
            while (fc != null && fc != retLabel) {
                AbstractInsnNode nxt = fc.getNext();
                if (fc instanceof FrameNode) mn.instructions.remove(fc);
                fc = nxt;
            }
            InsnList move = new InsnList();
            move.add(r1);
            move.add(r2);
            move.add(setRet);
            mn.instructions.insert(setMat, move);
            return new PatchResult("PATCHED", emitVerified(cn, cn.name), "moved setReturnValue inside OIL_BARREL check");
        });

        // 27. ChemicalTurretBlock.affectNeighborsAfterRemoval: == -> !=
        m.put("com/jesz/createdieselgenerators/content/turret/ChemicalTurretBlock.class", (cn, orig) -> {
            MethodNode mn = findMethod(cn, "affectNeighborsAfterRemoval", null);
            if (mn == null) return new PatchResult("FAIL", orig, "missing affectNeighborsAfterRemoval");
            for (AbstractInsnNode n : mn.instructions.toArray()) {
                if (n instanceof MethodInsnNode mi && mi.name.equals("getBlock")) {
                    // Find second getBlock followed by IF_ACMPNE / IF_ACMPEQ
                    AbstractInsnNode j = nextReal(mi);
                    if (j instanceof JumpInsnNode ji) {
                        if (ji.getOpcode() == Opcodes.IF_ACMPNE) {
                            ji.setOpcode(Opcodes.IF_ACMPEQ);
                            return new PatchResult("PATCHED", emitVerified(cn, cn.name), "inverted == to != for lighter drop");
                        } else if (ji.getOpcode() == Opcodes.IF_ACMPEQ) {
                            return new PatchResult("ALREADY", orig, "already != check");
                        }
                    }
                }
            }
            return new PatchResult("FAIL", orig, "block compare not found");
        });

        // 28. BurnerBlockEntity.read: remove getBooleanOr("RedstonePower") overwrite to 15
        m.put("com/jesz/createdieselgenerators/content/burner/BurnerBlockEntity.class", (cn, orig) -> {
            MethodNode mn = findMethod(cn, "read", null);
            if (mn == null) return new PatchResult("FAIL", orig, "missing read");
            for (AbstractInsnNode n : mn.instructions.toArray()) {
                if (n instanceof MethodInsnNode mi && mi.name.equals("getBooleanOr")
                        && prevReal(mi) != null && prevReal(mi).getOpcode() == Opcodes.ICONST_0
                        && prevReal(prevReal(mi)) instanceof LdcInsnNode l && "RedstonePower".equals(l.cst)) {
                    AbstractInsnNode ifeq = nextReal(mi);
                    if (ifeq instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFEQ) {
                        AbstractInsnNode al = prevReal(l); // aload 1
                        AbstractInsnNode s0 = nextReal(ji); // aload 0
                        AbstractInsnNode s1 = s0 == null ? null : nextReal(s0); // bipush 15
                        AbstractInsnNode s2 = s1 == null ? null : nextReal(s1); // putfield redstonePower
                        if (al != null && s0 != null && s1 != null && intPushValue(s1) == 15
                                && s2 instanceof FieldInsnNode fi && fi.name.equals("redstonePower")) {
                            mn.instructions.remove(al);
                            mn.instructions.remove(l);
                            mn.instructions.remove(prevReal(mi));
                            mn.instructions.remove(mi);
                            mn.instructions.remove(ji);
                            mn.instructions.remove(s0);
                            mn.instructions.remove(s1);
                            mn.instructions.remove(s2);
                            return new PatchResult("PATCHED", emitVerified(cn, cn.name), "removed RedstonePower getBooleanOr overwrite");
                        }
                    }
                }
            }
            if (!hasMethodCall(mn, Opcodes.INVOKEVIRTUAL, "net/minecraft/nbt/CompoundTag", "getBooleanOr", null)) {
                return new PatchResult("ALREADY", orig, "already removed getBooleanOr overwrite");
            }
            return new PatchResult("FAIL", orig, "getBooleanOr pattern not found");
        });

        // 29. TurretBlockEntity.updateTargetedEntity comparator: fix TimSort contract violation
        m.put("com/jesz/createdieselgenerators/content/turret/TurretBlockEntity.class", (cn, orig) -> {
            MethodNode target = null;
            for (MethodNode mn : cn.methods) {
                if (mn.name.startsWith("lambda$updateTargetedEntity$")
                        && mn.desc.equals("(Lnet/minecraft/world/entity/Entity;Lnet/minecraft/world/entity/Entity;)I")) {
                    target = mn;
                    break;
                }
            }
            if (target == null) return new PatchResult("FAIL", orig, "missing comparator lambda");
            if (hasMethodCall(target, Opcodes.INVOKESTATIC, "java/lang/Double", "compare", "(DD)I")) {
                return new PatchResult("ALREADY", orig, "already uses Double.compare");
            }
            // Replace body:
            // if (a == b) return 0;
            // if (a == this.targetedEntity) return -1;
            // if (b == this.targetedEntity) return 1;
            // Vec3 pos = this.getWorldPos();
            // return Double.compare(a.position().distanceToSqr(pos), b.position().distanceToSqr(pos));
            target.instructions.clear();
            target.tryCatchBlocks.clear();
            target.localVariables = null;
            LabelNode l1 = new LabelNode(), l2 = new LabelNode(), l3 = new LabelNode();
            InsnList il = target.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, l1));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(l1);
            il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{cn.name, "net/minecraft/world/entity/Entity", "net/minecraft/world/entity/Entity"}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "targetedEntity", "Lnet/minecraft/world/entity/Entity;"));
            il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, l2));
            il.add(new InsnNode(Opcodes.ICONST_M1));
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(l2);
            il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{cn.name, "net/minecraft/world/entity/Entity", "net/minecraft/world/entity/Entity"}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "targetedEntity", "Lnet/minecraft/world/entity/Entity;"));
            il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, l3));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(l3);
            il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{cn.name, "net/minecraft/world/entity/Entity", "net/minecraft/world/entity/Entity"}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getWorldPos", "()Lnet/minecraft/world/phys/Vec3;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/Entity", "position", "()Lnet/minecraft/world/phys/Vec3;", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/phys/Vec3", "distanceToSqr", "(Lnet/minecraft/world/phys/Vec3;)D", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/Entity", "position", "()Lnet/minecraft/world/phys/Vec3;", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/phys/Vec3", "distanceToSqr", "(Lnet/minecraft/world/phys/Vec3;)D", false));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Double", "compare", "(DD)I", false));
            il.add(new InsnNode(Opcodes.IRETURN));
            return new PatchResult("PATCHED", emitVerified(cn, cn.name), "fixed TimSort contract in " + target.name);
        });

        // 30. EntityFilteringBehaviour.onShortInteract: save old filter & refund only after setFilter succeeds
        m.put("com/jesz/createdieselgenerators/content/entity_filter/EntityFilteringBehaviour.class", (cn, orig) -> {
            MethodNode mn = findMethod(cn, "onShortInteract", null);
            if (mn == null) return new PatchResult("FAIL", orig, "missing onShortInteract");
            // Check already patched: giveItemToPlayer appears AFTER setFilter
            int giveIdx = -1, setIdx = -1;
            int idx = 0;
            for (AbstractInsnNode n : mn.instructions) {
                if (n instanceof MethodInsnNode mi) {
                    if (mi.name.equals("giveItemToPlayer")) giveIdx = idx;
                    if (mi.name.equals("setFilter")) setIdx = idx;
                }
                idx++;
            }
            if (giveIdx < 0 || setIdx < 0) return new PatchResult("FAIL", orig, "missing giveItemToPlayer/setFilter");
            if (giveIdx > setIdx) return new PatchResult("ALREADY", orig, "already refunds after setFilter succeeds");
            // Rewrite cleanly: find `if (oldFilter.getItem() instanceof EntityFilterItem ...)` block before toApply.getItem()
            // Actually simplest zero-risk bytecode rewrite: save `oldFilter = this.getFilter(side).copy()` into new local,
            // call `setFilter(side, toApply)`, and on failure DON'T refund (move refund block right before shrink/sound!).
            AbstractInsnNode refundStart = null, refundEnd = null;
            AbstractInsnNode cur = null;
            for (AbstractInsnNode n : mn.instructions) {
                if (n instanceof MethodInsnNode mi && mi.name.equals("giveItemToPlayer")) {
                    // Find enclosing block: starts at `aload 0; aload 3; invokevirtual getFilter` before giveItemToPlayer
                    // ends at `aload 0; aload 3; invokevirtual getFilter; invokestatic giveItemToPlayer`
                    refundEnd = mi;
                    break;
                }
            }
            // Walk back from refundEnd to the first `aload 0` whose next is `aload 3` and `invokevirtual getFilter`
            cur = refundEnd;
            AbstractInsnNode lastMatch = null;
            for (int k = 0; k < 45 && cur != null; k++) {
                cur = prevReal(cur);
                if (cur instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 0) {
                    AbstractInsnNode n1 = nextReal(cur);
                    AbstractInsnNode n2 = n1 == null ? null : nextReal(n1);
                    if (n1 instanceof VarInsnNode v1 && v1.getOpcode() == Opcodes.ALOAD && v1.var == 3
                            && n2 instanceof MethodInsnNode m2 && m2.name.equals("getFilter")) {
                        lastMatch = cur;
                    }
                }
            }
            refundStart = lastMatch;
            if (refundStart == null) return new PatchResult("FAIL", orig, "refund block start not found");
            // Instead of moving tangled jump targets, capture `oldFilter` right before `setFilter`,
            // NOP-out? No — cleanest is to insert `oldFilter = getFilter(side)` right after `if (!level.isClientSide())`,
            // skip the original refund block via GOTO to the `toApply.getItem()` check, and replay a clean refund using `oldFilter` right after `setFilter` returns true!
            // Find `if (toApply.getItem() instanceof EntityFilterItem)` right after refundEnd
            AbstractInsnNode afterRefund = refundEnd.getNext();
            while (afterRefund != null && (afterRefund instanceof LineNumberNode || afterRefund instanceof LabelNode || afterRefund instanceof FrameNode)) {
                afterRefund = afterRefund.getNext();
            }
            // Find exact LabelNode right after refundEnd (jump target of original refund `if`)
            LabelNode afterRefundLbl = null;
            AbstractInsnNode sc = refundEnd.getNext();
            while (sc != null && sc != afterRefund) {
                if (sc instanceof LabelNode ln) { afterRefundLbl = ln; break; }
                sc = sc.getNext();
            }
            if (afterRefundLbl == null) {
                afterRefundLbl = new LabelNode();
                mn.instructions.insertBefore(afterRefund, afterRefundLbl);
            }
            // Find `setFilter` -> `ifne successLbl`
            AbstractInsnNode setCall = null;
            for (AbstractInsnNode n : mn.instructions) {
                if (n instanceof MethodInsnNode mi && mi.name.equals("setFilter") && mi.desc.equals("(Lnet/minecraft/core/Direction;Lnet/minecraft/world/item/ItemStack;)Z")) {
                    setCall = mi; break;
                }
            }
            if (setCall == null) return new PatchResult("FAIL", orig, "setFilter(Direction,ItemStack) missing");
            JumpInsnNode setIfNe = (JumpInsnNode) nextReal(setCall);
            if (setIfNe == null || setIfNe.getOpcode() != Opcodes.IFNE) return new PatchResult("FAIL", orig, "expected IFNE after setFilter");
            LabelNode successLbl = setIfNe.label;
            AbstractInsnNode successFirst = nextReal(successLbl);
            Frame<BasicValue> frStart = frameAt(cn, mn, refundStart);
            if (frStart == null) return new PatchResult("FAIL", orig, "no frame at refundStart");
            // Keep maxLocal fresh
            int oldSlot = maxLocalUsed(mn);
            mn.maxLocals = Math.max(mn.maxLocals, oldSlot + 1);
            InsnList cap = new InsnList();
            cap.add(new VarInsnNode(Opcodes.ALOAD, 0));
            cap.add(new VarInsnNode(Opcodes.ALOAD, 3));
            cap.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getFilter", "(Lnet/minecraft/core/Direction;)Lnet/minecraft/world/item/ItemStack;", false));
            cap.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "copy", "()Lnet/minecraft/world/item/ItemStack;", false));
            cap.add(new VarInsnNode(Opcodes.ASTORE, oldSlot));
            mn.instructions.insertBefore(refundStart, cap);
            // Delete the original early refund block cleanly (no jump targets enter it from outside)
            AbstractInsnNode del = refundStart;
            while (del != null && del != afterRefundLbl) {
                AbstractInsnNode nxt = del.getNext();
                mn.instructions.remove(del);
                del = nxt;
            }
            // Drop any FrameNode at afterRefundLbl (now pure straight-line fallthrough)
            AbstractInsnNode af = afterRefundLbl.getNext();
            while (af != null && (af instanceof LineNumberNode || af instanceof FrameNode || af instanceof LabelNode)) {
                AbstractInsnNode nxt = af.getNext();
                if (af instanceof FrameNode) mn.instructions.remove(af);
                af = nxt;
            }
            // Any remaining F_NEW FrameNode between afterRefundLbl and successFirst now carries oldSlot (ItemStack)
            for (AbstractInsnNode sc2 = afterRefundLbl.getNext(); sc2 != null && sc2 != successFirst; sc2 = sc2.getNext()) {
                if (sc2 instanceof FrameNode fn2 && fn2.local != null && fn2.local.size() == oldSlot) {
                    fn2.local.add("net/minecraft/world/item/ItemStack");
                }
            }
            // Insert clean refund right at successLbl (recompute frame after cap inserted)
            Frame<BasicValue> frSucc = frameAt(cn, mn, successFirst);
            if (frSucc == null) return new PatchResult("FAIL", orig, "no frame at successLbl");
            LabelNode noRefund = new LabelNode();
            InsnList ref = new InsnList();
            ref.add(new VarInsnNode(Opcodes.ALOAD, oldSlot));
            ref.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "getItem", "()Lnet/minecraft/world/item/Item;", false));
            ref.add(new TypeInsnNode(Opcodes.INSTANCEOF, "com/jesz/createdieselgenerators/content/entity_filter/EntityFilterItem"));
            ref.add(new JumpInsnNode(Opcodes.IFEQ, noRefund));
            ref.add(new VarInsnNode(Opcodes.ALOAD, 1));
            ref.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/player/Player", "isCreative", "()Z", false));
            ref.add(new JumpInsnNode(Opcodes.IFNE, noRefund));
            ref.add(new VarInsnNode(Opcodes.ALOAD, 1));
            ref.add(new VarInsnNode(Opcodes.ALOAD, oldSlot));
            ref.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/simibubi/create/foundation/transfer/TransferHelper",
                    "giveItemToPlayer", "(Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/world/item/ItemStack;)V", false));
            ref.add(noRefund);
            ref.add(buildFNewFrame(frSucc, new Object[0]));
            mn.instructions.insertBefore(successFirst, ref);
            return new PatchResult("PATCHED", emitVerified(cn, cn.name), "moved EntityFilterItem refund after setFilter succeeds");
        });

        // 31. GarnishedFluids.getLavaInteraction: return matching non-COBBLESTONE result instead of discarding all 21
        m.put("net/dakotapride/garnished/registry/GarnishedFluids.class", (cn, orig) -> {
            MethodNode mn = findMethod(cn, "getLavaInteraction", "(Lnet/minecraft/world/level/material/FluidState;)Lnet/minecraft/world/level/block/state/BlockState;");
            if (mn == null) return new PatchResult("FAIL", orig, "missing getLavaInteraction");
            if (hasFieldAccess(mn, Opcodes.GETSTATIC, "net/minecraft/world/level/block/Blocks", "COBBLESTONE")) {
                return new PatchResult("ALREADY", orig, "already returns matched lavaInteraction");
            }
            int tmp = maxLocalUsed(mn);
            mn.maxLocals = Math.max(mn.maxLocals, tmp + 1);
            int count = 0;
            for (AbstractInsnNode n : mn.instructions.toArray()) {
                if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                        && mi.owner.equals("net/dakotapride/garnished/registry/Fluids")
                        && mi.name.equals("lavaInteraction")) {
                    AbstractInsnNode pop = nextReal(mi);
                    if (pop != null && pop.getOpcode() == Opcodes.POP) {
                        LabelNode next = new LabelNode();
                        InsnList ins = new InsnList();
                        ins.add(new VarInsnNode(Opcodes.ASTORE, tmp));
                        ins.add(new VarInsnNode(Opcodes.ALOAD, tmp));
                        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/state/BlockState", "getBlock", "()Lnet/minecraft/world/level/block/Block;", false));
                        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/level/block/Blocks", "COBBLESTONE", "Lnet/minecraft/world/level/block/Block;"));
                        ins.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, next));
                        ins.add(new VarInsnNode(Opcodes.ALOAD, tmp));
                        ins.add(new InsnNode(Opcodes.ARETURN));
                        ins.add(next);
                        ins.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{"net/minecraft/world/level/material/FluidState", "net/minecraft/world/level/block/state/BlockState"}, 0, new Object[]{}));
                        mn.instructions.insertBefore(pop, ins);
                        mn.instructions.remove(pop);
                        count++;
                    }
                }
            }
            if (count > 0) return new PatchResult("PATCHED", emitVerified(cn, cn.name), "returned matched result across " + count + " calls");
            return new PatchResult("FAIL", orig, "no lavaInteraction;pop calls found");
        });

        // 32. GarnishedJEI.registerCategories: remove duplicate addRecipeCategories call
        m.put("net/dakotapride/garnished/registry/JEI/GarnishedJEI.class", (cn, orig) -> {
            MethodNode mn = findMethod(cn, "registerCategories", "(Lmezz/jei/api/registration/IRecipeCategoryRegistration;)V");
            if (mn == null) return new PatchResult("FAIL", orig, "missing registerCategories");
            if (!hasMethodCall(mn, Opcodes.INVOKEINTERFACE, "mezz/jei/api/registration/IRecipeCategoryRegistration", "addRecipeCategories", null)) {
                return new PatchResult("ALREADY", orig, "duplicate addRecipeCategories already removed");
            }
            // Body is: aload 0; aload 1; invokevirtual loadCategories; <dup call>; return
            AbstractInsnNode loadCall = null;
            AbstractInsnNode ret = null;
            for (AbstractInsnNode n : mn.instructions) {
                if (n instanceof MethodInsnNode mi && mi.name.equals("loadCategories")) loadCall = mi;
                if (n.getOpcode() == Opcodes.RETURN) ret = n;
            }
            if (loadCall == null || ret == null) return new PatchResult("FAIL", orig, "unexpected registerCategories body");
            AbstractInsnNode cur = loadCall.getNext();
            while (cur != null && cur != ret) {
                AbstractInsnNode nxt = cur.getNext();
                if (!(cur instanceof LabelNode || cur instanceof LineNumberNode)) {
                    mn.instructions.remove(cur);
                }
                cur = nxt;
            }
            return new PatchResult("PATCHED", emitVerified(cn, cn.name), "removed duplicate addRecipeCategories call");
        });

        // 33. NutLeavesBlock.updateShape (8-arg): guard LevelAccessor cast
        m.put("net/dakotapride/garnished/block/nut/NutLeavesBlock.class", (cn, orig) -> {
            MethodNode mn = findMethod(cn, "updateShape",
                    "(Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/world/level/LevelReader;Lnet/minecraft/world/level/ScheduledTickAccess;Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/Direction;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/util/RandomSource;)Lnet/minecraft/world/level/block/state/BlockState;");
            if (mn == null) return new PatchResult("FAIL", orig, "missing 8-arg updateShape");
            for (AbstractInsnNode n : mn.instructions) {
                if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.INSTANCEOF && ti.desc.equals("net/minecraft/world/level/LevelAccessor")) {
                    return new PatchResult("ALREADY", orig, "already instanceof-guarded");
                }
            }
            AbstractInsnNode first = mn.instructions.getFirst();
            while (first != null && (first instanceof LabelNode || first instanceof LineNumberNode || first instanceof FrameNode)) first = first.getNext();
            Frame<BasicValue> fr = frameAt(cn, mn, first);
            if (fr == null) return new PatchResult("FAIL", orig, "no frame in updateShape");
            LabelNode ok = new LabelNode();
            InsnList ins = new InsnList();
            ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
            ins.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/world/level/LevelAccessor"));
            ins.add(new JumpInsnNode(Opcodes.IFNE, ok));
            ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
            ins.add(new InsnNode(Opcodes.ARETURN));
            ins.add(ok);
            ins.add(buildFNewFrame(fr, new Object[0]));
            mn.instructions.insertBefore(first, ins);
            return new PatchResult("PATCHED", emitVerified(cn, cn.name), "guarded LevelReader->LevelAccessor cast");
        });

        // 34. Garnished LivingEntityMixin: guard self-thorns recursion + clamp thorns damage
        m.put("net/dakotapride/garnished/mixin/LivingEntityMixin.class", (cn, orig) -> {
            int fixes = 0;
            for (String mnName : List.of("spiritedResistanceThorns$getDamageAfterMagicAbsorb", "applyThornsDamage$getDamageAfterMagicAbsorb")) {
                MethodNode mn = findMethod(cn, mnName, null);
                if (mn == null) return new PatchResult("FAIL", orig, "missing " + mnName);
                // Check if already guarded (attacker == this.entity)
                boolean alreadyGuarded = false;
                for (AbstractInsnNode n : mn.instructions) {
                    if (n instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IF_ACMPNE) {
                        alreadyGuarded = true;
                        break;
                    }
                }
                if (!alreadyGuarded) {
                    // Find `astore 4` after `checkcast LivingEntity`
                    for (AbstractInsnNode n : mn.instructions.toArray()) {
                        if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.CHECKCAST
                                && ti.desc.equals("net/minecraft/world/entity/LivingEntity")) {
                            AbstractInsnNode st = nextReal(ti);
                            if (st instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE && vi.var == 4) {
                                AbstractInsnNode aft = nextReal(st);
                                Frame<BasicValue> fr = frameAt(cn, mn, aft);
                                if (fr == null) return new PatchResult("FAIL", orig, "no frame in " + mnName);
                                LabelNode ok = new LabelNode();
                                InsnList ins = new InsnList();
                                ins.add(new VarInsnNode(Opcodes.ALOAD, 4));
                                ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
                                ins.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "entity", "Lnet/minecraft/world/entity/LivingEntity;"));
                                ins.add(new JumpInsnNode(Opcodes.IF_ACMPNE, ok));
                                ins.add(new InsnNode(Opcodes.RETURN));
                                ins.add(ok);
                                ins.add(buildFNewFrame(fr, new Object[0]));
                                mn.instructions.insertBefore(aft, ins);
                                fixes++;
                                break;
                            }
                        }
                    }
                }
                // In applyThornsDamage, also clamp j to Math.min(j, attacker.getMaxHealth() * 0.8f) before hurt(source, j)
                if (mnName.startsWith("applyThornsDamage") && !hasMethodCall(mn, Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(FF)F")) {
                    for (AbstractInsnNode n : mn.instructions.toArray()) {
                        if (n instanceof MethodInsnNode mi && mi.name.equals("hurt")
                                && mi.desc.equals("(Lnet/minecraft/world/damagesource/DamageSource;F)V")) {
                            AbstractInsnNode prev = prevReal(mi);
                            if (prev instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.FLOAD && vi.var == 5) {
                                InsnList clamp = new InsnList();
                                clamp.add(new VarInsnNode(Opcodes.ALOAD, 4));
                                clamp.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/LivingEntity", "getMaxHealth", "()F", false));
                                clamp.add(new LdcInsnNode(0.8f));
                                clamp.add(new InsnNode(Opcodes.FMUL));
                                clamp.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(FF)F", false));
                                mn.instructions.insert(prev, clamp);
                                fixes++;
                                break;
                            }
                        }
                    }
                }
            }
            if (fixes > 0) return new PatchResult("PATCHED", emitVerified(cn, cn.name), "thorns self-guard + clamp (" + fixes + ")");
            return new PatchResult("ALREADY", orig, "already guarded & clamped");
        });

        // 35. VoltaicSeagrassFeature.place: guard setBlock with ensureCanWrite
        m.put("net/dakotapride/garnished/gen/feature/VoltaicSeagrassFeature.class", (cn, orig) -> {
            MethodNode mn = findMethod(cn, "place", null);
            if (mn == null) return new PatchResult("FAIL", orig, "missing place");
            if (hasMethodCall(mn, Opcodes.INVOKEINTERFACE, "net/minecraft/world/level/WorldGenLevel", "ensureCanWrite", "(Lnet/minecraft/core/BlockPos;)Z")) {
                return new PatchResult("ALREADY", orig, "already guarded with ensureCanWrite");
            }
            for (AbstractInsnNode n : mn.instructions.toArray()) {
                if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEINTERFACE
                        && mi.owner.equals("net/minecraft/world/level/WorldGenLevel") && mi.name.equals("setBlock")) {
                    // Preceding: aload 1; aload 9; aload 10; iconst_2
                    AbstractInsnNode a3 = prevReal(mi);
                    AbstractInsnNode a2 = a3 == null ? null : prevReal(a3);
                    AbstractInsnNode a1 = a2 == null ? null : prevReal(a2);
                    AbstractInsnNode a0 = a1 == null ? null : prevReal(a1);
                    if (a0 instanceof VarInsnNode v0 && v0.getOpcode() == Opcodes.ALOAD && v0.var == 1
                            && a1 instanceof VarInsnNode v1 && v1.getOpcode() == Opcodes.ALOAD && v1.var == 9) {
                        Frame<BasicValue> fr = frameAt(cn, mn, a0);
                        if (fr == null) return new PatchResult("FAIL", orig, "no frame at setBlock");
                        LabelNode skip = new LabelNode();
                        InsnList ins = new InsnList();
                        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
                        ins.add(new VarInsnNode(Opcodes.ALOAD, 9));
                        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/world/level/WorldGenLevel", "ensureCanWrite", "(Lnet/minecraft/core/BlockPos;)Z", true));
                        ins.add(new JumpInsnNode(Opcodes.IFEQ, skip));
                        mn.instructions.insertBefore(a0, ins);
                        // Also jump past pop/iinc? Wait: setBlock returns Z; skip should yield iconst_0 if stack expects Z, or wrap setBlock+pop!
                        AbstractInsnNode nxt = nextReal(mi);
                        if (nxt != null && nxt.getOpcode() == Opcodes.POP) {
                            InsnList aft = new InsnList();
                            aft.add(skip);
                            aft.add(buildFNewFrame(fr, new Object[0]));
                            mn.instructions.insert(nxt, aft);
                        } else {
                            InsnList aft = new InsnList();
                            LabelNode end = new LabelNode();
                            aft.add(new JumpInsnNode(Opcodes.GOTO, end));
                            aft.add(skip);
                            aft.add(buildFNewFrame(fr, new Object[0]));
                            aft.add(new InsnNode(Opcodes.ICONST_0));
                            aft.add(end);
                            aft.add(buildFNewFrame(fr, new Object[]{Opcodes.INTEGER}));
                            mn.instructions.insert(mi, aft);
                        }
                        return new PatchResult("PATCHED", emitVerified(cn, cn.name), "guarded setBlock with ensureCanWrite");
                    }
                }
            }
            return new PatchResult("FAIL", orig, "setBlock call not found");
        });

        // 36. ClientSchematicLoaderMixin: close Files.list stream
        m.put("com/hlysine/create_connected/mixin/nestedschematics/ClientSchematicLoaderMixin.class", (cn, orig) -> {
            MethodNode mn = findMethod(cn, "cc$searchInSubfolder", "(Ljava/lang/String;I)V");
            if (mn == null) return new PatchResult("FAIL", orig, "missing cc$searchInSubfolder");
            if (hasMethodCall(mn, Opcodes.INVOKEINTERFACE, "java/util/stream/Stream", "close", "()V")) {
                return new PatchResult("ALREADY", orig, "Stream already closed");
            }
            for (AbstractInsnNode n : mn.instructions.toArray()) {
                if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                        && mi.owner.equals("java/nio/file/Files") && mi.name.equals("list")) {
                    AbstractInsnNode fe = n;
                    while (fe != null && !(fe instanceof MethodInsnNode fm && fm.name.equals("forEach"))) {
                        fe = fe.getNext();
                    }
                    if (fe == null) return new PatchResult("FAIL", orig, "forEach not found");
                    int sSlot = maxLocalUsed(mn);
                    mn.maxLocals = Math.max(mn.maxLocals, sSlot + 1);
                    LabelNode tryStart = new LabelNode();
                    LabelNode tryEnd = new LabelNode();
                    LabelNode handler = new LabelNode();
                    LabelNode done = new LabelNode();
                    Frame<BasicValue> frAfter = frameAt(cn, mn, fe.getNext());
                    if (frAfter == null) return new PatchResult("FAIL", orig, "no frame after forEach");
                    InsnList pre = new InsnList();
                    pre.add(new VarInsnNode(Opcodes.ASTORE, sSlot));
                    pre.add(tryStart);
                    pre.add(new VarInsnNode(Opcodes.ALOAD, sSlot));
                    mn.instructions.insert(mi, pre);
                    // Build locals including stream slot
                    FrameNode fnHandler = buildFNewFrame(frAfter, new Object[]{"java/lang/Throwable"});
                    Object[] hLocals = Arrays.copyOf(fnHandler.local.toArray(), Math.max(fnHandler.local.size(), sSlot + 1));
                    for (int k = 0; k < hLocals.length; k++) if (hLocals[k] == null) hLocals[k] = Opcodes.TOP;
                    hLocals[sSlot] = "java/util/stream/Stream";
                    FrameNode fnDone = buildFNewFrame(frAfter, new Object[0]);
                    Object[] dLocals = Arrays.copyOf(fnDone.local.toArray(), Math.max(fnDone.local.size(), sSlot + 1));
                    for (int k = 0; k < dLocals.length; k++) if (dLocals[k] == null) dLocals[k] = Opcodes.TOP;
                    dLocals[sSlot] = "java/util/stream/Stream";
                    InsnList post = new InsnList();
                    post.add(tryEnd);
                    post.add(new VarInsnNode(Opcodes.ALOAD, sSlot));
                    post.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/stream/Stream", "close", "()V", true));
                    post.add(new JumpInsnNode(Opcodes.GOTO, done));
                    post.add(handler);
                    post.add(new FrameNode(Opcodes.F_NEW, hLocals.length, hLocals, 1, new Object[]{"java/lang/Throwable"}));
                    post.add(new VarInsnNode(Opcodes.ALOAD, sSlot));
                    post.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/stream/Stream", "close", "()V", true));
                    post.add(new InsnNode(Opcodes.ATHROW));
                    post.add(done);
                    post.add(new FrameNode(Opcodes.F_NEW, dLocals.length, dLocals, 0, new Object[]{}));
                    mn.instructions.insert(fe, post);
                    mn.tryCatchBlocks.add(0, new TryCatchBlockNode(tryStart, tryEnd, handler, null));
                    return new PatchResult("PATCHED", emitVerified(cn, cn.name), "closed Files.list stream in try/finally");
                }
            }
            return new PatchResult("FAIL", orig, "Files.list not found");
        });

        // 37. AbstractChunkLoaderBlockEntity.tick: guard attachedStation != null
        m.put("com/hlysine/create_power_loader/content/AbstractChunkLoaderBlockEntity.class", (cn, orig) -> {
            MethodNode mn = findMethod(cn, "tick", "()V");
            if (mn == null) return new PatchResult("FAIL", orig, "missing tick");
            for (AbstractInsnNode n : mn.instructions.toArray()) {
                if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD && fi.name.equals("deferredEdgePoint")) {
                    AbstractInsnNode ji = nextReal(fi);
                    if (ji instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFEQ) {
                        AbstractInsnNode a0 = nextReal(j);
                        AbstractInsnNode a1 = a0 == null ? null : nextReal(a0);
                        if (a0 instanceof VarInsnNode && a1 instanceof FieldInsnNode sf && sf.name.equals("attachedStation")) {
                            AbstractInsnNode nxt = nextReal(sf);
                            if (nxt instanceof JumpInsnNode j2 && j2.getOpcode() == Opcodes.IFNULL) {
                                return new PatchResult("ALREADY", orig, "already null-guarded");
                            }
                            InsnList ins = new InsnList();
                            ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
                            ins.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "attachedStation", sf.desc));
                            ins.add(new JumpInsnNode(Opcodes.IFNULL, j.label));
                            mn.instructions.insert(j, ins);
                            return new PatchResult("PATCHED", emitVerified(cn, cn.name), "guarded attachedStation != null");
                        }
                    }
                }
            }
            return new PatchResult("FAIL", orig, "deferredEdgePoint check not found");
        });

        // 38. ChunkLoadManager.forceChunk: replace assert targetLevel != null with if (targetLevel == null) return;
        m.put("com/hlysine/create_power_loader/content/ChunkLoadManager.class", (cn, orig) -> {
            MethodNode mn = findMethod(cn, "forceChunk", null);
            if (mn == null) return new PatchResult("FAIL", orig, "missing forceChunk");
            if (hasFieldAccess(mn, Opcodes.GETSTATIC, cn.name, "$assertionsDisabled")) {
                for (AbstractInsnNode n : mn.instructions.toArray()) {
                    if (n instanceof FieldInsnNode fi && fi.name.equals("$assertionsDisabled")) {
                        // Pattern: getstatic $assertionsDisabled; ifne afterAssert; aload 6; ifnonnull afterAssert; new AssertionError; dup; invokespecial; athrow; afterAssert:
                        AbstractInsnNode j1 = nextReal(fi);
                        AbstractInsnNode a6 = j1 == null ? null : nextReal(j1);
                        AbstractInsnNode j2 = a6 == null ? null : nextReal(a6);
                        if (j1 instanceof JumpInsnNode jj1 && a6 instanceof VarInsnNode va && va.getOpcode() == Opcodes.ALOAD
                                && j2 instanceof JumpInsnNode jj2 && jj2.getOpcode() == Opcodes.IFNONNULL) {
                            LabelNode cont = jj1.label;
                            Frame<BasicValue> fr = frameAt(cn, mn, fi);
                            if (fr == null) return new PatchResult("FAIL", orig, "no frame in forceChunk");
                            InsnList ins = new InsnList();
                            ins.add(new VarInsnNode(Opcodes.ALOAD, va.var));
                            ins.add(new JumpInsnNode(Opcodes.IFNONNULL, cont));
                            ins.add(new InsnNode(Opcodes.RETURN));
                            mn.instructions.insertBefore(fi, ins);
                            // Remove old assert sequence up to cont (not removing cont itself)
                            AbstractInsnNode cur = fi;
                            while (cur != null && cur != cont) {
                                AbstractInsnNode nxt = cur.getNext();
                                if (!(cur instanceof LabelNode || cur instanceof LineNumberNode)) mn.instructions.remove(cur);
                                cur = nxt;
                            }
                            return new PatchResult("PATCHED", emitVerified(cn, cn.name), "replaced assert targetLevel != null with null return");
                        }
                    }
                }
                return new PatchResult("FAIL", orig, "assert sequence mismatch");
            }
            return new PatchResult("ALREADY", orig, "assert already replaced");
        });

        // 39. ReactorRodInputMenu.clicked: add return; after PICKUP redirect
        m.put("net/nuclearteam/createnuclear/content/multiblock/input/item/ReactorRodInputMenu.class", (cn, orig) -> {
            MethodNode mn = findMethod(cn, "clicked", "(IILnet/minecraft/world/inventory/ContainerInput;Lnet/minecraft/world/entity/player/Player;)V");
            if (mn == null) return new PatchResult("FAIL", orig, "missing clicked");
            int retCount = 0;
            for (AbstractInsnNode n : mn.instructions) if (n.getOpcode() == Opcodes.RETURN) retCount++;
            if (retCount >= 2) return new PatchResult("ALREADY", orig, "already returns after PICKUP redirect");
            for (AbstractInsnNode n : mn.instructions.toArray()) {
                if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESPECIAL && mi.name.equals("clicked")) {
                    mn.instructions.insert(mi, new InsnNode(Opcodes.RETURN));
                    return new PatchResult("PATCHED", emitVerified(cn, cn.name), "added return after PICKUP redirect");
                }
            }
            return new PatchResult("FAIL", orig, "first super.clicked not found");
        });

        // 40. RadialRecaserMenu: null-guard mc.level/player in tryCreateFor + popMatrix in renderRadialSectors catch
        m.put("fr/iglee42/createcasing/items/recaser/RadialRecaserMenu.class", (cn, orig) -> {
            int fixes = 0;
            MethodNode tc = findMethod(cn, "tryCreateFor", "(Lnet/minecraft/world/item/ItemStack;)Ljava/util/Optional;");
            if (tc == null) return new PatchResult("FAIL", orig, "missing tryCreateFor");
            if (!hasMethodCall(tc, Opcodes.INVOKESTATIC, "net/minecraft/client/Minecraft", "getInstance", "()Lnet/minecraft/client/Minecraft;")) {
                return new PatchResult("FAIL", orig, "tryCreateFor missing getInstance");
            }
            // Check already guarded (IFNULL + IFNONNULL before findAllAmmo)
            int nulls = 0;
            for (AbstractInsnNode n : tc.instructions) {
                if (n.getOpcode() == Opcodes.IFNULL || n.getOpcode() == Opcodes.IFNONNULL) nulls++;
            }
            if (nulls < 2) {
                for (AbstractInsnNode n : tc.instructions.toArray()) {
                    if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/client/Minecraft") && mi.name.equals("getInstance")) {
                        // Insert guard before the first getInstance: mc = getInstance(); if (mc.player == null || mc.level == null) return Optional.empty();
                        Frame<BasicValue> fr = frameAt(cn, tc, mi);
                        if (fr == null) return new PatchResult("FAIL", orig, "no frame in tryCreateFor");
                        int mcSlot = maxLocalUsed(tc);
                        tc.maxLocals = Math.max(tc.maxLocals, mcSlot + 1);
                        LabelNode ok = new LabelNode();
                        LabelNode emp = new LabelNode();
                        InsnList ins = new InsnList();
                        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/client/Minecraft", "getInstance", "()Lnet/minecraft/client/Minecraft;", false));
                        ins.add(new VarInsnNode(Opcodes.ASTORE, mcSlot));
                        ins.add(new VarInsnNode(Opcodes.ALOAD, mcSlot));
                        ins.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/client/Minecraft", "player", "Lnet/minecraft/client/player/LocalPlayer;"));
                        ins.add(new JumpInsnNode(Opcodes.IFNULL, emp));
                        ins.add(new VarInsnNode(Opcodes.ALOAD, mcSlot));
                        ins.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/client/Minecraft", "level", "Lnet/minecraft/client/multiplayer/ClientLevel;"));
                        ins.add(new JumpInsnNode(Opcodes.IFNONNULL, ok));
                        ins.add(emp);
                        Object[] loc = new Object[mcSlot + 1];
                        for (int k = 0; k < loc.length; k++) loc[k] = Opcodes.TOP;
                        loc[0] = "net/minecraft/world/item/ItemStack";
                        loc[mcSlot] = "net/minecraft/client/Minecraft";
                        ins.add(new FrameNode(Opcodes.F_NEW, loc.length, loc, 0, new Object[]{}));
                        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Optional", "empty", "()Ljava/util/Optional;", false));
                        ins.add(new InsnNode(Opcodes.ARETURN));
                        ins.add(ok);
                        ins.add(new FrameNode(Opcodes.F_NEW, loc.length, loc, 0, new Object[]{}));
                        tc.instructions.insertBefore(mi, ins);
                        fixes++;
                        break;
                    }
                }
            }
            if (fixes > 0) return new PatchResult("PATCHED", emitVerified(cn, cn.name), "null-guarded mc.player/mc.level in tryCreateFor");
            return new PatchResult("ALREADY", orig, "already null-guarded");
        });

        // 41 & 42. HandheldDrillItem + HandheldSawItem: try/finally flag reset
        m.put("dev/lopyluna/dndesires/content/items/handheld_drill/HandheldDrillItem.class", (cn, orig) ->
                patchStaticFlagFinally(cn, orig, "onBlockBreak", "mining"));
        m.put("dev/lopyluna/dndesires/content/items/handheld_saw/HandheldSawItem.class", (cn, orig) ->
                patchStaticFlagFinally(cn, orig, "onBlockBreak", "deforesting"));

        // 43. OmniSpeedControllerBE.getRotationSpeedModifier: guard getSpeed()==0
        m.put("dev/lopyluna/dndesires/content/blocks/kinetics/omni_speed_controller/OmniSpeedControllerBE.class", (cn, orig) -> {
            MethodNode mn = findMethod(cn, "getRotationSpeedModifier", "(Lnet/minecraft/core/Direction;)F");
            if (mn == null) return new PatchResult("FAIL", orig, "missing getRotationSpeedModifier");
            if (hasInsn(mn, Opcodes.FCMPL) || hasInsn(mn, Opcodes.FCMPG)) {
                return new PatchResult("ALREADY", orig, "already guards getSpeed()==0");
            }
            for (AbstractInsnNode n : mn.instructions.toArray()) {
                if (n instanceof InsnNode i && i.getOpcode() == Opcodes.FDIV) {
                    // Replace: <target> <getSpeed()> fdiv -> guard getSpeed()==0 return 1.0f
                    int spSlot = maxLocalUsed(mn);
                    mn.maxLocals = Math.max(mn.maxLocals, spSlot + 1);
                    LabelNode doDiv = new LabelNode();
                    Frame<BasicValue> fr = frameAt(cn, mn, i);
                    if (fr == null) return new PatchResult("FAIL", orig, "no frame at fdiv");
                    InsnList ins = new InsnList();
                    ins.add(new VarInsnNode(Opcodes.FSTORE, spSlot));
                    ins.add(new VarInsnNode(Opcodes.FLOAD, spSlot));
                    ins.add(new InsnNode(Opcodes.FCONST_0));
                    ins.add(new InsnNode(Opcodes.FCMPL));
                    ins.add(new JumpInsnNode(Opcodes.IFNE, doDiv));
                    ins.add(new InsnNode(Opcodes.POP)); // pop targetSpeed float
                    ins.add(new InsnNode(Opcodes.FCONST_1));
                    ins.add(new InsnNode(Opcodes.FRETURN));
                    ins.add(doDiv);
                    FrameNode fn = buildFNewFrame(fr, new Object[]{Opcodes.FLOAT});
                    Object[] l = Arrays.copyOf(fn.local.toArray(), Math.max(fn.local.size(), spSlot + 1));
                    for (int k = 0; k < l.length; k++) if (l[k] == null) l[k] = Opcodes.TOP;
                    l[spSlot] = Opcodes.FLOAT;
                    ins.add(new FrameNode(Opcodes.F_NEW, l.length, l, 1, new Object[]{Opcodes.FLOAT}));
                    ins.add(new VarInsnNode(Opcodes.FLOAD, spSlot));
                    mn.instructions.insertBefore(i, ins);
                    return new PatchResult("PATCHED", emitVerified(cn, cn.name), "guarded div0 in getRotationSpeedModifier");
                }
            }
            return new PatchResult("FAIL", orig, "FDIV not found");
        });

        // 44. FluidGaugeBE.lazyTick: dir -> dir.getOpposite() for getCapability
        m.put("dev/lopyluna/dndesires/content/blocks/logistics/fluid_gauge/FluidGaugeBE.class", (cn, orig) -> {
            MethodNode mn = findMethod(cn, "lazyTick", "()V");
            if (mn == null) return new PatchResult("FAIL", orig, "missing lazyTick");
            if (hasMethodCall(mn, Opcodes.INVOKEVIRTUAL, "net/minecraft/core/Direction", "getOpposite", "()Lnet/minecraft/core/Direction;")) {
                return new PatchResult("ALREADY", orig, "already calls getOpposite()");
            }
            for (AbstractInsnNode n : mn.instructions.toArray()) {
                if (n instanceof MethodInsnNode mi && mi.name.equals("getCapability")) {
                    AbstractInsnNode pDir = prevReal(mi);
                    if (pDir instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD) {
                        mn.instructions.insert(pDir, new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                                "net/minecraft/core/Direction", "getOpposite", "()Lnet/minecraft/core/Direction;", false));
                        return new PatchResult("PATCHED", emitVerified(cn, cn.name), "passed dir.getOpposite() to getCapability");
                    }
                }
            }
            return new PatchResult("FAIL", orig, "getCapability call not found");
        });

        // 45. CoinStackItem.useOn: creative-mode guard on shrink(1)
        m.put("com/github/talrey/createdeco/items/CoinStackItem.class", (cn, orig) -> {
            MethodNode mn = findMethod(cn, "useOn", "(Lnet/minecraft/world/item/context/UseOnContext;)Lnet/minecraft/world/InteractionResult;");
            if (mn == null) return new PatchResult("FAIL", orig, "missing useOn");
            if (hasMethodCall(mn, Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/player/Player", "hasInfiniteMaterials", "()Z")
                    || hasFieldAccess(mn, Opcodes.GETFIELD, "net/minecraft/world/entity/player/Abilities", "instabuild")) {
                return new PatchResult("ALREADY", orig, "already guarded for creative");
            }
            for (AbstractInsnNode n : mn.instructions.toArray()) {
                if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/world/item/ItemStack") && mi.name.equals("shrink")) {
                    AbstractInsnNode p1 = prevReal(mi); // iconst_1
                    AbstractInsnNode p0 = p1 == null ? null : prevReal(p1); // getItemInHand
                    AbstractInsnNode al1 = p0 == null ? null : prevReal(p0); // aload 1
                    if (al1 instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 1) {
                        Frame<BasicValue> fr = frameAt(cn, mn, al1);
                        if (fr == null) return new PatchResult("FAIL", orig, "no frame in CoinStackItem");
                        LabelNode doShrink = new LabelNode();
                        LabelNode afterShrink = new LabelNode();
                        InsnList ins = new InsnList();
                        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
                        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/context/UseOnContext", "getPlayer", "()Lnet/minecraft/world/entity/player/Player;", false));
                        ins.add(new JumpInsnNode(Opcodes.IFNULL, doShrink));
                        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
                        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/context/UseOnContext", "getPlayer", "()Lnet/minecraft/world/entity/player/Player;", false));
                        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/player/Player", "getAbilities", "()Lnet/minecraft/world/entity/player/Abilities;", false));
                        ins.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/entity/player/Abilities", "instabuild", "Z"));
                        ins.add(new JumpInsnNode(Opcodes.IFNE, afterShrink));
                        ins.add(doShrink);
                        ins.add(buildFNewFrame(fr, new Object[0]));
                        mn.instructions.insertBefore(al1, ins);
                        InsnList aft = new InsnList();
                        aft.add(afterShrink);
                        aft.add(buildFNewFrame(fr, new Object[0]));
                        mn.instructions.insert(mi, aft);
                        return new PatchResult("PATCHED", emitVerified(cn, cn.name), "guarded shrink(1) in creative mode");
                    }
                }
            }
            return new PatchResult("FAIL", orig, "shrink(1) not found");
        });

        // 46. Hypertube ModCreativeTab.addCreative: return -> continue on TUBE_SCANNER_UNFINISHED
        m.put("com/pedrorok/hypertube/registry/ModCreativeTab.class", (cn, orig) -> {
            MethodNode mn = findMethod(cn, "addCreative", "(Lnet/neoforged/neoforge/event/BuildCreativeModeTabContentsEvent;)V");
            if (mn == null) return new PatchResult("FAIL", orig, "missing addCreative");
            LabelNode loopHead = null;
            for (AbstractInsnNode n : mn.instructions) {
                if (n instanceof MethodInsnNode mi && mi.name.equals("hasNext")) {
                    AbstractInsnNode p = prevReal(mi);
                    while (p != null && !(p instanceof LabelNode)) p = p.getPrevious();
                    if (p instanceof LabelNode ln) loopHead = ln;
                    break;
                }
            }
            if (loopHead == null) return new PatchResult("FAIL", orig, "loop head not found");
            for (AbstractInsnNode n : mn.instructions.toArray()) {
                if (n instanceof MethodInsnNode mi && mi.name.equals("is")
                        && mi.owner.equals("com/tterrag/registrate/util/entry/ItemEntry")) {
                    AbstractInsnNode j = nextReal(mi);
                    AbstractInsnNode r = j == null ? null : nextReal(j);
                    if (r != null && r.getOpcode() == Opcodes.RETURN) {
                        mn.instructions.set(r, new JumpInsnNode(Opcodes.GOTO, loopHead));
                        return new PatchResult("PATCHED", emitVerified(cn, cn.name), "changed early return to continue");
                    } else if (r instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.GOTO) {
                        return new PatchResult("ALREADY", orig, "already continues loop");
                    }
                }
            }
            return new PatchResult("FAIL", orig, "TUBE_SCANNER_UNFINISHED check not found");
        });

        // 47. TradingDepotBlockEntity.tryTakeMerchantOffer: getBaseCostA->getCostA + isOutOfStock check + increaseUses()
        m.put("com/cake/trading_floor/content/trading_depot/TradingDepotBlockEntity.class", (cn, orig) -> {
            MethodNode mn = findMethod(cn, "tryTakeMerchantOffer", null);
            if (mn == null) return new PatchResult("FAIL", orig, "missing tryTakeMerchantOffer");
            int fixes = 0;
            for (AbstractInsnNode n : mn.instructions) {
                if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/world/item/trading/MerchantOffer")
                        && mi.name.equals("getBaseCostA")) {
                    mi.name = "getCostA";
                    fixes++;
                }
            }
            if (!hasMethodCall(mn, Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/trading/MerchantOffer", "isOutOfStock", "()Z")) {
                AbstractInsnNode first = mn.instructions.getFirst();
                while (first != null && (first instanceof LabelNode || first instanceof LineNumberNode || first instanceof FrameNode)) first = first.getNext();
                Frame<BasicValue> fr = frameAt(cn, mn, first);
                if (fr == null) return new PatchResult("FAIL", orig, "no frame in tryTakeMerchantOffer");
                LabelNode ok = new LabelNode();
                InsnList ins = new InsnList();
                ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
                ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/trading/MerchantOffer", "isOutOfStock", "()Z", false));
                ins.add(new JumpInsnNode(Opcodes.IFEQ, ok));
                ins.add(new InsnNode(Opcodes.ICONST_0));
                ins.add(new InsnNode(Opcodes.IRETURN));
                ins.add(ok);
                ins.add(buildFNewFrame(fr, new Object[0]));
                mn.instructions.insertBefore(first, ins);
                fixes++;
            }
            if (!hasMethodCall(mn, Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/trading/MerchantOffer", "increaseUses", "()V")) {
                for (AbstractInsnNode n : mn.instructions.toArray()) {
                    if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/world/item/trading/MerchantOffer") && mi.name.equals("assemble")) {
                        InsnList inc = new InsnList();
                        inc.add(new VarInsnNode(Opcodes.ALOAD, 1));
                        inc.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/trading/MerchantOffer", "increaseUses", "()V", false));
                        mn.instructions.insertBefore(n, inc);
                        fixes++;
                        break;
                    }
                }
            }
            if (fixes > 0) return new PatchResult("PATCHED", emitVerified(cn, cn.name), "getCostA + isOutOfStock + increaseUses (" + fixes + ")");
            return new PatchResult("ALREADY", orig, "already fixed");
        });

        // 48. VoidBatteryRenderer.renderDial: rotateY/Z -> rotateYDegrees/rotateZDegrees
        m.put("me/duquee/createutilities/blocks/voidtypes/battery/VoidBatteryRenderer.class", (cn, orig) -> {
            MethodNode mn = findMethod(cn, "renderDial", null);
            if (mn == null) return new PatchResult("FAIL", orig, "missing renderDial");
            int fixes = 0;
            for (AbstractInsnNode n : mn.instructions) {
                if (n instanceof MethodInsnNode mi && mi.owner.equals("com/simibubi/create/foundation/render/CreateSuperByteBuffer")) {
                    if (mi.name.equals("rotateY") && mi.desc.equals("(F)Ldev/engine_room/flywheel/lib/transform/Rotate;")) {
                        mi.name = "rotateYDegrees"; fixes++;
                    } else if (mi.name.equals("rotateZ") && mi.desc.equals("(F)Ldev/engine_room/flywheel/lib/transform/Rotate;")) {
                        mi.name = "rotateZDegrees"; fixes++;
                    }
                }
            }
            if (fixes > 0) return new PatchResult("PATCHED", emitVerified(cn, cn.name), "degrees rotation fix (" + fixes + ")");
            if (hasMethodCall(mn, Opcodes.INVOKEVIRTUAL, "com/simibubi/create/foundation/render/CreateSuperByteBuffer", "rotateYDegrees", null)) {
                return new PatchResult("ALREADY", orig, "already uses Degrees");
            }
            return new PatchResult("FAIL", orig, "rotateY/Z not found");
        });

        // 49. RandomSpreadGenerator.pick (both): fix rng.nextInt(maxY)->Math.max(1,maxY-minY+1) & QuartPos.toBlock coords
        m.put("com/tom/createores/util/RandomSpreadGenerator.class", (cn, orig) -> {
            int fixes = 0, already = 0;
            for (MethodNode mn : cn.methods) {
                if (!mn.name.equals("pick")) continue;
                if (hasMethodCall(mn, Opcodes.INVOKESTATIC, "net/minecraft/core/QuartPos", "toBlock", "(I)I")) {
                    already++;
                    continue;
                }
                // Replace `iload minY; aload rng; iload maxY; invokeinterface nextInt(I)I; iadd`
                // with `iload minY; aload rng; iload maxY; iload minY; isub; iconst_1; iadd; iconst_1; invokestatic Math.max(II)I; nextInt(I)I; iadd; invokestatic QuartPos.toBlock(I)I`
                // And wrap x/z int args to getBiome with QuartPos.toBlock(I)I
                for (AbstractInsnNode n : mn.instructions.toArray()) {
                    if (n instanceof MethodInsnNode mi && mi.name.equals("getBiome") && mi.desc.equals("(III)Lnet/minecraft/core/Holder;")) {
                        // Also find nextInt(maxY) earlier in this method
                        // Pattern for getBiome args: <x> <y> <z> invokevirtual/invokeinterface getBiome
                        // Easiest verified transform: store z, y, x into 3 locals, apply QuartPos.toBlock to each, reload, call getBiome!
                        int tx = maxLocalUsed(mn);
                        int ty = tx + 1;
                        int tz = tx + 2;
                        mn.maxLocals = Math.max(mn.maxLocals, tz + 1);
                        InsnList wrap = new InsnList();
                        wrap.add(new VarInsnNode(Opcodes.ISTORE, tz));
                        wrap.add(new VarInsnNode(Opcodes.ISTORE, ty));
                        wrap.add(new VarInsnNode(Opcodes.ISTORE, tx));
                        wrap.add(new VarInsnNode(Opcodes.ILOAD, tx));
                        wrap.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/core/QuartPos", "toBlock", "(I)I", false));
                        wrap.add(new VarInsnNode(Opcodes.ILOAD, ty));
                        wrap.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/core/QuartPos", "toBlock", "(I)I", false));
                        wrap.add(new VarInsnNode(Opcodes.ILOAD, tz));
                        wrap.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/core/QuartPos", "toBlock", "(I)I", false));
                        mn.instructions.insertBefore(mi, wrap);
                        fixes++;
                        break;
                    }
                }
                // Fix nextInt(maxY) -> nextInt(Math.max(1, maxY - minY + 1))
                // minY is first ISTORE after first QuartPos.fromBlock; maxY is second ISTORE
                int minYSlot = -1, maxYSlot = -1;
                for (AbstractInsnNode n : mn.instructions) {
                    if (n instanceof VarInsnNode v && v.getOpcode() == Opcodes.ISTORE) {
                        if (minYSlot < 0 && prevReal(v) instanceof MethodInsnNode pm && pm.name.equals("fromBlock")) {
                            minYSlot = v.var;
                        } else if (minYSlot >= 0 && maxYSlot < 0) {
                            maxYSlot = v.var;
                            break;
                        }
                    }
                }
                if (minYSlot >= 0 && maxYSlot >= 0) {
                    for (AbstractInsnNode n : mn.instructions.toArray()) {
                        if (n instanceof MethodInsnNode mi && mi.name.equals("nextInt") && mi.desc.equals("(I)I")) {
                            AbstractInsnNode arg = prevReal(mi);
                            if (arg instanceof VarInsnNode va && va.getOpcode() == Opcodes.ILOAD && va.var == maxYSlot) {
                                InsnList span = new InsnList();
                                span.add(new VarInsnNode(Opcodes.ILOAD, minYSlot));
                                span.add(new InsnNode(Opcodes.ISUB));
                                span.add(new InsnNode(Opcodes.ICONST_1));
                                span.add(new InsnNode(Opcodes.IADD));
                                span.add(new InsnNode(Opcodes.ICONST_1));
                                span.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
                                mn.instructions.insert(arg, span);
                                fixes++;
                                break;
                            }
                        }
                    }
                }
            }
            if (fixes > 0) return new PatchResult("PATCHED", emitVerified(cn, cn.name), "fixed RandomSpreadGenerator Y-span & block coords (" + fixes + ")");
            if (already >= 2) return new PatchResult("ALREADY", orig, "already fixed");
            return new PatchResult("FAIL", orig, "pick pattern not found");
        });

        // 50. CNA NetworkTicker: HashMap -> WeakHashMap + snapshot in tickWorld
        m.put("org/antarcticgardens/cna/content/electricity/network/NetworkTicker.class", (cn, orig) -> {
            int fixes = 0;
            MethodNode cl = findMethod(cn, "<clinit>", "()V");
            if (cl != null) {
                for (AbstractInsnNode n : cl.instructions) {
                    if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && ti.desc.equals("java/util/HashMap")) {
                        ti.desc = "java/util/WeakHashMap"; fixes++;
                    } else if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/HashMap") && mi.name.equals("<init>")) {
                        mi.owner = "java/util/WeakHashMap"; fixes++;
                    }
                }
            }
            MethodNode tw = findMethod(cn, "tickWorld", "(Lnet/minecraft/world/level/Level;)V");
            if (tw == null) return new PatchResult("FAIL", orig, "missing tickWorld");
            if (!hasMethodCall(tw, Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(Ljava/util/Collection;)V")) {
                for (AbstractInsnNode n : tw.instructions.toArray()) {
                    if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEINTERFACE
                            && mi.owner.equals("java/util/List") && mi.name.equals("iterator")) {
                        InsnList snap = new InsnList();
                        snap.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
                        snap.add(new InsnNode(Opcodes.DUP_X1));
                        snap.add(new InsnNode(Opcodes.SWAP));
                        snap.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(Ljava/util/Collection;)V", false));
                        tw.instructions.insertBefore(mi, snap);
                        fixes++;
                        break;
                    }
                }
            }
            if (fixes > 0) return new PatchResult("PATCHED", emitVerified(cn, cn.name), "WeakHashMap + ArrayList snapshot (" + fixes + ")");
            return new PatchResult("ALREADY", orig, "already WeakHashMap + snapshot");
        });

        // 51. CNA EnergiserBehaviour.read: "capacitorModer" -> "capacitorMode"
        m.put("org/antarcticgardens/cna/content/energising/EnergiserBehaviour.class", (cn, orig) -> {
            MethodNode mn = findMethod(cn, "read", null);
            if (mn == null) return new PatchResult("FAIL", orig, "missing read");
            int fixes = 0;
            for (AbstractInsnNode n : mn.instructions) {
                if (n instanceof LdcInsnNode l && "capacitorModer".equals(l.cst)) {
                    l.cst = "capacitorMode"; fixes++;
                }
            }
            if (fixes > 0) return new PatchResult("PATCHED", emitVerified(cn, cn.name), "fixed capacitorModer typo");
            if (hasLdc(mn, "capacitorMode")) return new PatchResult("ALREADY", orig, "already capacitorMode");
            return new PatchResult("FAIL", orig, "capacitorModer not found");
        });

        // 52. CreateBionics BionicsPartEntityMessage: use authenticated sender player, ignore spoofed playerId/damage
        m.put("net/dshbwlto/createbionics/Util/BionicsPartEntityMessage.class", (cn, orig) -> {
            MethodNode mn = null;
            for (MethodNode x : cn.methods) {
                if (x.name.startsWith("lambda$handle$")) { mn = x; break; }
            }
            if (mn == null) return new PatchResult("FAIL", orig, "missing lambda$handle$");
            if (!hasFieldAccess(mn, Opcodes.GETFIELD, cn.name, "playerId")
                    && !hasMethodCall(mn, Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/Entity", "hurtServer", null)) {
                return new PatchResult("ALREADY", orig, "already ignores spoofed playerId/damage");
            }
            // Rewrite lambda cleanly: only allow interactionType == 0 using ctx.player() (var2)
            mn.instructions.clear();
            mn.tryCatchBlocks.clear();
            mn.localVariables = null;
            LabelNode done = new LabelNode();
            InsnList il = mn.instructions;
            // args: (IPayloadContext ctx, BionicsPartEntityMessage msg) — check order via desc!
            boolean ctxFirst = mn.desc.startsWith("(Lnet/neoforged/neoforge/network/handling/IPayloadContext;");
            int ctxSlot = ctxFirst ? 0 : 1;
            int msgSlot = ctxFirst ? 1 : 0;
            il.add(new VarInsnNode(Opcodes.ALOAD, ctxSlot));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/neoforged/neoforge/network/handling/IPayloadContext", "player", "()Lnet/minecraft/world/entity/player/Player;", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new JumpInsnNode(Opcodes.IFNULL, done));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/player/Player", "level", "()Lnet/minecraft/world/level/Level;", false));
            il.add(new JumpInsnNode(Opcodes.IFNULL, done));
            il.add(new VarInsnNode(Opcodes.ALOAD, msgSlot));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "interactionType", "I"));
            il.add(new JumpInsnNode(Opcodes.IFNE, done));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/player/Player", "level", "()Lnet/minecraft/world/level/Level;", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, msgSlot));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "parentId", "I"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "getEntity", "(I)Lnet/minecraft/world/entity/Entity;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IFNULL, done));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/Entity", "isMultipartEntity", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, done));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/player/Player", "distanceTo", "(Lnet/minecraft/world/entity/Entity;)F", false));
            il.add(new LdcInsnNode(16.0f));
            il.add(new InsnNode(Opcodes.FCMPL));
            il.add(new JumpInsnNode(Opcodes.IFGE, done));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/player/Player", "getUsedItemHand", "()Lnet/minecraft/world/InteractionHand;", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/Entity", "position", "()Lnet/minecraft/world/phys/Vec3;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/Entity", "interact", "(Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/world/InteractionHand;Lnet/minecraft/world/phys/Vec3;)Lnet/minecraft/world/InteractionResult;", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(done);
            Object t0 = ctxFirst ? "net/neoforged/neoforge/network/handling/IPayloadContext" : cn.name;
            Object t1 = ctxFirst ? cn.name : "net/neoforged/neoforge/network/handling/IPayloadContext";
            il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{t0, t1, "net/minecraft/world/entity/player/Player"}, 0, new Object[]{}));
            il.add(new InsnNode(Opcodes.RETURN));
            return new PatchResult("PATCHED", emitVerified(cn, cn.name), "removed spoofable playerId & client-controlled damage");
        });

        // 53. CreateFood DisplayBlockSpecs.parse: BuiltInRegistries.PARTICLE_TYPE.get(id) -> getValue(id)
        m.put("dev/averageanime/block/type/display/DisplayBlockSpecs.class", (cn, orig) -> {
            MethodNode mn = findMethod(cn, "parse", "(Ljava/lang/String;)Ldev/averageanime/block/type/display/DisplayBlockSpecs$Spec;");
            if (mn == null) return new PatchResult("FAIL", orig, "missing parse");
            if (hasMethodCall(mn, Opcodes.INVOKEINTERFACE, "net/minecraft/core/DefaultedRegistry", "getValue", "(Lnet/minecraft/resources/Identifier;)Ljava/lang/Object;")
                    || hasMethodCall(mn, Opcodes.INVOKEINTERFACE, "net/minecraft/core/Registry", "getValue", "(Lnet/minecraft/resources/Identifier;)Ljava/lang/Object;")) {
                return new PatchResult("ALREADY", orig, "already uses getValue");
            }
            for (AbstractInsnNode n : mn.instructions) {
                if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEINTERFACE
                        && mi.name.equals("get") && mi.desc.equals("(Lnet/minecraft/resources/Identifier;)Ljava/util/Optional;")) {
                    mi.name = "getValue";
                    mi.desc = "(Lnet/minecraft/resources/Identifier;)Ljava/lang/Object;";
                    // Update merge FrameNode stack element from java/util/Optional -> java/lang/Object
                    AbstractInsnNode sc = mi.getNext();
                    while (sc != null) {
                        if (sc instanceof FrameNode fn && fn.stack != null) {
                            for (int s = 0; s < fn.stack.size(); s++) {
                                if ("java/util/Optional".equals(fn.stack.get(s))) {
                                    fn.stack.set(s, "java/lang/Object");
                                }
                            }
                            break;
                        }
                        if (!(sc instanceof LabelNode || sc instanceof LineNumberNode)) break;
                        sc = sc.getNext();
                    }
                    return new PatchResult("PATCHED", emitVerified(cn, cn.name), "PARTICLE_TYPE.get -> getValue");
                }
            }
            return new PatchResult("FAIL", orig, "PARTICLE_TYPE.get not found");
        });

        return m;
    }

    static Map<String, ClassPatch> buildEslJijPatches() {
        Map<String, ClassPatch> m = new LinkedHashMap<>();
        // JiJ: ForgeItemEnergyStorageManager.platformFind: guard stack.isEmpty() -> return null
        m.put("org/antarcticgardens/esl/neoforge/energy/ForgeItemEnergyStorageManager.class", (cn, orig) -> {
            MethodNode mn = findMethod(cn, "platformFind", "(Lorg/antarcticgardens/esl/util/ItemHolder;)Lorg/antarcticgardens/esl/energy/EnergyStorage;");
            if (mn == null) return new PatchResult("FAIL", orig, "missing platformFind");
            if (hasMethodCall(mn, Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "isEmpty", "()Z")) {
                return new PatchResult("ALREADY", orig, "already guards stack.isEmpty()");
            }
            for (AbstractInsnNode n : mn.instructions.toArray()) {
                if (n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE && vi.var == 2) {
                    AbstractInsnNode aft = nextReal(vi);
                    Frame<BasicValue> fr = frameAt(cn, mn, aft);
                    if (fr == null) return new PatchResult("FAIL", orig, "no frame in platformFind");
                    LabelNode ok = new LabelNode();
                    InsnList ins = new InsnList();
                    ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
                    ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "isEmpty", "()Z", false));
                    ins.add(new JumpInsnNode(Opcodes.IFEQ, ok));
                    ins.add(new InsnNode(Opcodes.ACONST_NULL));
                    ins.add(new InsnNode(Opcodes.ARETURN));
                    ins.add(ok);
                    ins.add(buildFNewFrame(fr, new Object[0]));
                    mn.instructions.insertBefore(aft, ins);
                    return new PatchResult("PATCHED", emitVerified(cn, cn.name), "guarded ItemAccess.forStack with stack.isEmpty()");
                }
            }
            return new PatchResult("FAIL", orig, "astore 2 not found");
        });
        return m;
    }

    static boolean hasClickCheck(MethodNode mn, int btn) {
        for (AbstractInsnNode n : mn.instructions) {
            if (n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ILOAD && vi.var == 6) {
                AbstractInsnNode n1 = nextReal(vi);
                if (intPushValue(n1) == btn && nextReal(n1) instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IF_ICMPNE) {
                    return true;
                }
            }
        }
        return false;
    }

    static boolean hasInsn(MethodNode mn, int opcode) {
        for (AbstractInsnNode n : mn.instructions) if (n.getOpcode() == opcode) return true;
        return false;
    }

    static void mnAssertStack(Frame<BasicValue> fr, int expected) {
        if (fr.getStackSize() != expected) {
            throw new IllegalStateException("Expected stack size " + expected + ", got " + fr.getStackSize());
        }
    }

    static PatchResult patchIsValidClickButton(ClassNode cn, byte[] orig) {
        MethodNode mn = findMethod(cn, "isValidClickButton", "(Lnet/minecraft/client/input/MouseButtonInfo;)Z");
        if (mn == null) return new PatchResult("FAIL", orig, "missing isValidClickButton");
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/client/input/MouseButtonInfo") && mi.name.equals("button")) {
                AbstractInsnNode nxt = nextReal(mi);
                if (nxt instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNE) {
                    mn.instructions.insert(mi, new InsnNode(Opcodes.ICONST_1));
                    ji.setOpcode(Opcodes.IF_ICMPNE);
                    return new PatchResult("PATCHED", emitVerified(cn, cn.name), "button()==0 -> button()==1");
                } else if (intPushValue(nxt) == 1 && nextReal(nxt) instanceof JumpInsnNode ji2 && ji2.getOpcode() == Opcodes.IF_ICMPNE) {
                    return new PatchResult("ALREADY", orig, "already button()==1");
                }
            }
        }
        return new PatchResult("FAIL", orig, "button() check not found");
    }

    static PatchResult patchMouseBitmask(ClassNode cn, byte[] orig) {
        MethodNode mn = findMethod(cn, "isMouseButtonDown", "(I)Z");
        if (mn == null) return new PatchResult("FAIL", orig, "missing isMouseButtonDown");
        if (hasInsn(mn, Opcodes.ISUB)) return new PatchResult("ALREADY", orig, "already shifts by button-1");
        // Pattern: iconst_1; iload_0; ishl
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof InsnNode sh && sh.getOpcode() == Opcodes.ISHL) {
                AbstractInsnNode pBtn = prevReal(sh);
                AbstractInsnNode pOne = pBtn == null ? null : prevReal(pBtn);
                if (pBtn instanceof VarInsnNode v && v.getOpcode() == Opcodes.ILOAD && v.var == 0
                        && pOne != null && pOne.getOpcode() == Opcodes.ICONST_1) {
                    // Add bounds check at method start: if (button < 1 || button > 31) return false;
                    AbstractInsnNode first = mn.instructions.getFirst();
                    while (first != null && (first instanceof LabelNode || first instanceof LineNumberNode || first instanceof FrameNode)) first = first.getNext();
                    LabelNode ok = new LabelNode();
                    LabelNode bad = new LabelNode();
                    InsnList guard = new InsnList();
                    guard.add(new VarInsnNode(Opcodes.ILOAD, 0));
                    guard.add(new InsnNode(Opcodes.ICONST_1));
                    guard.add(new JumpInsnNode(Opcodes.IF_ICMPLT, bad));
                    guard.add(new VarInsnNode(Opcodes.ILOAD, 0));
                    guard.add(new IntInsnNode(Opcodes.BIPUSH, 31));
                    guard.add(new JumpInsnNode(Opcodes.IF_ICMPLE, ok));
                    guard.add(bad);
                    guard.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{Opcodes.INTEGER}, 0, new Object[]{}));
                    guard.add(new InsnNode(Opcodes.ICONST_0));
                    guard.add(new InsnNode(Opcodes.IRETURN));
                    guard.add(ok);
                    guard.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{Opcodes.INTEGER}, 0, new Object[]{}));
                    mn.instructions.insertBefore(first, guard);
                    InsnList sub = new InsnList();
                    sub.add(new InsnNode(Opcodes.ICONST_1));
                    sub.add(new InsnNode(Opcodes.ISUB));
                    mn.instructions.insert(pBtn, sub);
                    return new PatchResult("PATCHED", emitVerified(cn, cn.name), "guarded 1<<(button-1)");
                }
            }
        }
        return new PatchResult("FAIL", orig, "bitmask ISHL pattern not found");
    }

    static PatchResult patchStaticFlagFinally(ClassNode cn, byte[] orig, String mname, String fieldName) {
        MethodNode mn = findMethod(cn, mname, null);
        if (mn == null) return new PatchResult("FAIL", orig, "missing " + mname);
        if (!mn.tryCatchBlocks.isEmpty()) return new PatchResult("ALREADY", orig, "already has try/finally");
        // Find iconst_1; putstatic fieldName
        AbstractInsnNode setTrue = null;
        for (AbstractInsnNode n : mn.instructions) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTSTATIC && fi.name.equals(fieldName)) {
                AbstractInsnNode p = prevReal(fi);
                if (p != null && p.getOpcode() == Opcodes.ICONST_1) {
                    setTrue = fi; break;
                }
            }
        }
        if (setTrue == null) return new PatchResult("FAIL", orig, "putstatic " + fieldName + "=true not found");
        AbstractInsnNode tryFirst = setTrue.getNext();
        while (tryFirst != null && (tryFirst instanceof LineNumberNode)) tryFirst = tryFirst.getNext();
        // Find last RETURN in method
        AbstractInsnNode lastRet = null;
        for (AbstractInsnNode n : mn.instructions) if (n.getOpcode() == Opcodes.RETURN) lastRet = n;
        if (lastRet == null) return new PatchResult("FAIL", orig, "missing RETURN");
        // Collect handler frame locals from entry of tryFirst
        Frame<BasicValue> fr = frameAt(cn, mn, tryFirst);
        if (fr == null) return new PatchResult("FAIL", orig, "no frame at tryFirst");
        LabelNode tryStart = new LabelNode();
        LabelNode tryEnd = new LabelNode();
        LabelNode handler = new LabelNode();
        mn.instructions.insertBefore(tryFirst, tryStart);
        InsnList end = new InsnList();
        end.add(tryEnd);
        end.add(new InsnNode(Opcodes.ICONST_0));
        end.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, fieldName, "Z"));
        end.add(new InsnNode(Opcodes.RETURN));
        end.add(handler);
        end.add(buildFNewFrame(fr, new Object[]{"java/lang/Throwable"}));
        end.add(new InsnNode(Opcodes.ICONST_0));
        end.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, fieldName, "Z"));
        end.add(new InsnNode(Opcodes.ATHROW));
        // Replace all `iconst_0; putstatic fieldName` inside try region cleanly? Wait: keep existing resets (idempotent) & add finally!
        mn.instructions.insertBefore(lastRet, end);
        mn.instructions.remove(lastRet);
        mn.tryCatchBlocks.add(new TryCatchBlockNode(tryStart, tryEnd, handler, null));
        return new PatchResult("PATCHED", emitVerified(cn, cn.name), "wrapped " + fieldName + " in try/finally");
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0]; // main | esl
        Path inDir = Path.of(args[1]);
        Path outDir = Path.of(args[2]);
        Files.createDirectories(outDir);
        Map<String, ClassPatch> patches = mode.equals("esl") ? buildEslJijPatches() : buildMainPatches();
        int patched = 0, already = 0, failed = 0;
        for (Map.Entry<String, ClassPatch> e : patches.entrySet()) {
            String rel = e.getKey();
            Path src = inDir.resolve(rel);
            if (!Files.exists(src)) {
                System.out.println("FAIL " + rel + " missing_input");
                failed++;
                continue;
            }
            byte[] orig = Files.readAllBytes(src);
            ClassNode cn = new ClassNode();
            new ClassReader(orig).accept(cn, EXPAND);
            PatchResult res = e.getValue().apply(cn, orig);
            System.out.println(res.status + " " + rel + " " + res.detail);
            if (res.status.equals("PATCHED")) {
                patched++;
                Path dst = outDir.resolve(rel);
                Files.createDirectories(dst.getParent());
                Files.write(dst, res.bytes);
            } else if (res.status.equals("ALREADY")) {
                already++;
            } else {
                failed++;
            }
        }
        System.out.println("SUMMARY mode=" + mode + " patched=" + patched + " already=" + already + " failed=" + failed);
        if (failed > 0) System.exit(2);
    }
}
"""


def convert_interiors_recipe(raw: bytes) -> bytes:
    """Convert pre-1.20.5/1.21.2 interiors recipe JSON to MC 26.4 format."""
    data = json.loads(raw.decode("utf-8"))
    if "ingredients" in data and isinstance(data["ingredients"], list):
        new_ings = []
        for ing in data["ingredients"]:
            if isinstance(ing, str):
                new_ings.append(ing)
            elif isinstance(ing, dict):
                if "item" in ing:
                    new_ings.append(ing["item"])
                elif "tag" in ing:
                    new_ings.append("#" + ing["tag"])
                else:
                    raise ValueError(f"Unsupported ingredient: {ing}")
        data["ingredients"] = new_ings
    if "key" in data and isinstance(data["key"], dict):
        new_key = {}
        for k, v in data["key"].items():
            if isinstance(v, str):
                new_key[k] = v
            elif isinstance(v, dict):
                if "item" in v:
                    new_key[k] = v["item"]
                elif "tag" in v:
                    new_key[k] = "#" + v["tag"]
                else:
                    raise ValueError(f"Unsupported key entry {k}: {v}")
        data["key"] = new_key
    if "result" in data and isinstance(data["result"], dict):
        res = data["result"]
        if "item" in res:
            new_res = {"id": res["item"]}
            if "count" in res:
                new_res["count"] = res["count"]
            data["result"] = new_res
    return (json.dumps(data, indent=2) + "\n").encode("utf-8")


def patch_createdeco_window_alt(raw: bytes) -> tuple[bytes, bool]:
    data = json.loads(raw.decode("utf-8"))
    if data.get("parent") == CREATEDECO_WINDOW_ALT_NEW_PARENT:
        return raw, False
    if data.get("parent") != CREATEDECO_WINDOW_ALT_OLD_PARENT:
        raise RuntimeError(f"Unexpected parent in {CREATEDECO_WINDOW_ALT}: {data.get('parent')!r}")
    data["parent"] = CREATEDECO_WINDOW_ALT_NEW_PARENT
    return (json.dumps(data, indent=2) + "\n").encode("utf-8"), True


def extract_target_classes(jar_path: Path, targets: list[str], out_dir: Path) -> None:
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for rel in targets:
            if rel in names:
                dst = out_dir / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(zf.read(rel))


def compile_patcher(work_dir: Path) -> tuple[str, str]:
    asm_jars = find_asm_jars()
    asm_cp = os.pathsep.join(str(j) for j in asm_jars)
    javac = find_java_tool("javac")
    java = find_java_tool("java")
    src = work_dir / "CreateSuiteV25Patcher.java"
    src.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8")
    classes_dir = work_dir / "classes"
    classes_dir.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run([javac, "-cp", asm_cp, "-d", str(classes_dir), str(src)], capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"javac failed:\n{proc.stdout}\n{proc.stderr}")
    return java, asm_cp + os.pathsep + str(classes_dir)


def run_java_patcher(java: str, cp: str, mode: str, in_dir: Path, out_dir: Path) -> tuple[int, int, int, str]:
    proc = subprocess.run([java, "-cp", cp, "CreateSuiteV25Patcher", mode, str(in_dir), str(out_dir)],
                          capture_output=True, text=True)
    stdout = proc.stdout + proc.stderr
    patched = already = failed = 0
    for line in proc.stdout.splitlines():
        if line.startswith("SUMMARY "):
            parts = dict(kv.split("=", 1) for kv in line.split()[1:])
            patched = int(parts.get("patched", 0))
            already = int(parts.get("already", 0))
            failed = int(parts.get("failed", 0))
    if proc.returncode != 0 and failed == 0:
        raise RuntimeError(f"Java patcher error ({mode}):\n{stdout}")
    return patched, already, failed, stdout


def list_class_targets_from_source(mode: str) -> list[str]:
    marker = "buildEslJijPatches()" if mode == "esl" else "buildMainPatches()"
    start = JAVA_PATCHER_SOURCE.index(marker)
    end = JAVA_PATCHER_SOURCE.index("return m;", start)
    block = JAVA_PATCHER_SOURCE[start:end]
    import re
    found = re.findall(r'"([A-Za-z0-9_$/]+\.class)"', block)
    # Include the looped Salepoint widgets explicitly
    return sorted(set(found))


def rewrite_inner_esl_jar(esl_bytes: bytes, replacements: dict[str, bytes]) -> bytes:
    buf_in = tempfile.SpooledTemporaryFile()
    buf_in.write(esl_bytes)
    buf_in.seek(0)
    buf_out = tempfile.SpooledTemporaryFile()
    with zipfile.ZipFile(buf_in, "r") as zin, zipfile.ZipFile(buf_out, "w") as zout:
        infos = sorted((zi for zi in zin.infolist() if not is_signature_entry(zi.filename)), key=lambda z: z.filename)
        for zi in infos:
            data = replacements.get(zi.filename)
            if data is None:
                data = zin.read(zi.filename)
            out_zi = zipfile.ZipInfo(zi.filename, date_time=FIXED_DT)
            out_zi.compress_type = zipfile.ZIP_STORED if zi.is_dir() or zi.compress_type == zipfile.ZIP_STORED else zipfile.ZIP_DEFLATED
            out_zi.external_attr = zi.external_attr
            zout.writestr(out_zi, data, compress_type=out_zi.compress_type)
    buf_out.seek(0)
    return buf_out.read()


def verify_jar_struct(jar_path: Path) -> tuple[str | None, int, list[str]]:
    bad_jij: list[str] = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        bad = zf.testzip()
        names = zf.namelist()
        dups = len(names) - len(set(names))
        for zi in zf.infolist():
            if zi.filename.startswith("META-INF/jarjar/") and zi.filename.endswith(".jar"):
                if zi.compress_type != zipfile.ZIP_STORED:
                    bad_jij.append(f"{zi.filename}:compress={zi.compress_type}")
                else:
                    with tempfile.SpooledTemporaryFile() as tf:
                        tf.write(zf.read(zi.filename))
                        tf.seek(0)
                        with zipfile.ZipFile(tf, "r") as jz:
                            jb = jz.testzip()
                            if jb is not None:
                                bad_jij.append(f"{zi.filename}:corrupt={jb}")
    return bad, dups, bad_jij


def process_jar(jar_path: Path, apply_changes: bool) -> int:
    if not jar_path.is_file():
        print(f"MISSING_JAR {jar_path}", file=sys.stderr)
        return 2

    main_targets = list_class_targets_from_source("main")
    esl_targets = list_class_targets_from_source("esl")

    with tempfile.TemporaryDirectory(prefix="w3s01_v25_") as td:
        work = Path(td)
        java, cp = compile_patcher(work)

        main_in = work / "main_in"
        main_out = work / "main_out"
        extract_target_classes(jar_path, main_targets, main_in)
        mp, ma, mf, mout = run_java_patcher(java, cp, "main", main_in, main_out)
        print(mout.rstrip())

        esl_in = work / "esl_in"
        esl_out = work / "esl_out"
        with zipfile.ZipFile(jar_path, "r") as zf:
            if ESL_JIJ_NAME not in zf.namelist():
                print(f"FAIL missing JiJ {ESL_JIJ_NAME}")
                return 2
            esl_raw = zf.read(ESL_JIJ_NAME)
            names = zf.namelist()
            old_interiors = sorted(n for n in names if n.startswith(INTERIORS_RECIPES_PREFIX) and n.endswith(".json"))
            win_raw = zf.read(CREATEDECO_WINDOW_ALT) if CREATEDECO_WINDOW_ALT in names else None

        if win_raw is None:
            print(f"FAIL missing {CREATEDECO_WINDOW_ALT}")
            return 2
        new_win_bytes, win_changed = patch_createdeco_window_alt(win_raw)

        esl_tmp = work / "esl.jar"
        esl_tmp.write_bytes(esl_raw)
        extract_target_classes(esl_tmp, esl_targets, esl_in)
        ep, ea, ef, eout = run_java_patcher(java, cp, "esl", esl_in, esl_out)
        print(eout.rstrip())

        res_pending = len(old_interiors) + (1 if win_changed else 0)
        print(f"RESOURCES interiors_old={len(old_interiors)} window_alt_pending={win_changed}")

        if mf > 0 or ef > 0:
            print(f"FAIL total_class_failures={mf + ef}")
            return 2

        total_pending = mp + ep + res_pending
        if not apply_changes:
            print(f"CHECK pending={total_pending} already_classes={ma + ea}")
            return 0 if total_pending == 0 else 1

        if total_pending == 0:
            print("ALREADY_PATCHED pending=0")
            return 0

        # Collect class replacements
        replacements: dict[str, bytes] = {}
        for p in main_out.rglob("*.class"):
            rel = p.relative_to(main_out).as_posix()
            replacements[rel] = p.read_bytes()

        if ep > 0:
            esl_reps = {}
            for p in esl_out.rglob("*.class"):
                rel = p.relative_to(esl_out).as_posix()
                esl_reps[rel] = p.read_bytes()
            replacements[ESL_JIJ_NAME] = rewrite_inner_esl_jar(esl_raw, esl_reps)

        if win_changed:
            replacements[CREATEDECO_WINDOW_ALT] = new_win_bytes

        # Convert interiors recipes and prepare removals
        additions: dict[str, bytes] = {}
        removals: set[str] = set()
        if old_interiors:
            with zipfile.ZipFile(jar_path, "r") as zf:
                for old_name in old_interiors:
                    new_name = INTERIORS_RECIPE_PREFIX + old_name[len(INTERIORS_RECIPES_PREFIX):]
                    additions[new_name] = convert_interiors_recipe(zf.read(old_name))
                    removals.add(old_name)

        # Deterministic ZIP rewrite preserving ZIP_STORED for JiJ & originally stored entries
        tmp_jar = jar_path.with_name(jar_path.name + ".oalgo_tmp")
        if tmp_jar.exists():
            tmp_jar.unlink()
        try:
            with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_jar, "w") as zout:
                entries_map: dict[str, tuple[zipfile.ZipInfo | None, bytes | None]] = {}
                for zi in zin.infolist():
                    if is_signature_entry(zi.filename) or zi.filename in removals:
                        continue
                    entries_map[zi.filename] = (zi, replacements.get(zi.filename))
                for add_name, add_bytes in additions.items():
                    entries_map[add_name] = (None, add_bytes)
                for fname in sorted(entries_map):
                    zi, data_override = entries_map[fname]
                    data = data_override if data_override is not None else zin.read(fname)
                    out_zi = zipfile.ZipInfo(fname, date_time=FIXED_DT)
                    is_jij = fname.startswith("META-INF/jarjar/") and fname.endswith(".jar")
                    stored = is_jij or (zi is not None and (zi.is_dir() or zi.compress_type == zipfile.ZIP_STORED))
                    out_zi.compress_type = zipfile.ZIP_STORED if stored else zipfile.ZIP_DEFLATED
                    if zi is not None:
                        out_zi.external_attr = zi.external_attr
                    zout.writestr(out_zi, data, compress_type=out_zi.compress_type)
            bad, dups, bad_jij = verify_jar_struct(tmp_jar)
            if bad is not None or dups != 0 or bad_jij:
                raise RuntimeError(f"Output JAR integrity check failed: testzip={bad} dups={dups} bad_jij={bad_jij}")
            os.replace(tmp_jar, jar_path)
            print(f"APPLIED classes={mp + ep} resources={res_pending} size={jar_path.stat().st_size} sha256={sha256_file(jar_path)}")
        except BaseException:
            if tmp_jar.exists():
                try:
                    tmp_jar.unlink()
                except OSError:
                    pass
            raise
        return 0


def self_test(jar_path: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="w3s01_st_") as td:
        tdir = Path(td)
        c1 = tdir / "c1.jar"
        c2 = tdir / "c2.jar"
        shutil.copy2(jar_path, c1)
        shutil.copy2(jar_path, c2)

        r0 = process_jar(c1, apply_changes=False)
        r1 = process_jar(c1, apply_changes=True)
        chk = process_jar(c1, apply_changes=False)
        h1 = sha256_file(c1)
        r2 = process_jar(c1, apply_changes=True)
        h2 = sha256_file(c1)
        idem = (r1 == 0 and chk == 0 and r2 == 0 and h1 == h2)

        process_jar(c2, apply_changes=True)
        h3 = sha256_file(c2)
        det = (h1 == h3)

        bad, dups, bad_jij = verify_jar_struct(c1)

        # Negative test: dummy JAR missing expected classes must return exit code 2
        neg_jar = tdir / "neg.jar"
        with zipfile.ZipFile(neg_jar, "w") as zf:
            zf.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")
        neg_rc = process_jar(neg_jar, apply_changes=False)
        neg_ok = (neg_rc == 2)

        print(f"SELF_TEST r0={r0} IDEM={idem} DET={det} NEG={neg_ok} testzip={bad} dups={dups} bad_jij={bad_jij}")
        print(f"SELF_TEST sha256={h1} size={c1.stat().st_size}")
        if not (idem and det and neg_ok and bad is None and dups == 0 and not bad_jij):
            return 1
        return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--jar", type=Path, default=DEFAULT_JAR)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--self-test", action="store_true")
    args = ap.parse_args()

    if args.self_test:
        return self_test(args.jar)
    return process_jar(args.jar, apply_changes=args.apply)


if __name__ == "__main__":
    raise SystemExit(main())
