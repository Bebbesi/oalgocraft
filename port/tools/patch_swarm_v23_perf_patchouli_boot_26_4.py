#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher for Patchouli Phase 1 cold-boot sinks in NaturesAura-Suite-26.4.jar (#2927).

Eliminates 67 Phase 1 cold-boot JFR samples from #2924:
1. `vazkii.patchouli.mixin.client.MixinSystemReport.patchouli_addContext` (37 samples):
   - Previously invoked `BookCrashHandler.appendToCrashReport(SystemReport)` unconditionally
     on every `new SystemReport()` during Phase 1 modloading, eagerly classloading/verifying
     `BookCrashHandler` + `GuiBook` even when `Minecraft.getInstance() == null` or no screen
     is open.
   - Fix: prepends `Minecraft mc = Minecraft.getInstance(); if (mc == null || mc.gui == null || mc.gui.screen() == null) return;`
     with explicit `F_APPEND([Minecraft])` FrameNode so `BookCrashHandler` & `GuiBook` are
     never touched during Phase 1 boot while preserving 100% crash-report context when a
     Patchouli book screen is actually open.

2. `vazkii.patchouli.neoforge.xplat.NeoForgeXplatModContainer.visit` (30 samples):
   - `BookRegistry.init()` loops over all 539 ModContainers and calls
     `visit("data/<modid>/patchouli_books", visitor)` on each. In a merged-suite pack (539 mods
     in 130 JARs), `JarContents.visitContent` walked the entire merged JAR once per modId
     (e.g. 40x on Worldgen-Suite, 25x on Create-Suite).
   - Fix: adds helper class `vazkii.patchouli.neoforge.xplat.OalgoPatchouliBookIndex`
     (backed by `Collections.synchronizedMap(new WeakHashMap<>())` keyed by `JarContents`)
     that walks `"data"` at most ONCE per `JarContents` to index `"/patchouli_books/"` entries,
     turning all repeated/non-Patchouli `visit("data/<modid>/patchouli_books", ...)` calls into
     O(1) lookups with zero memory retention after boot. Non-book folders fall through to
     `JarContents.visitContent` untouched.

OW2 ASM 9.x, ClassReader.accept(cn, 0) + ClassWriter.COMPUTE_MAXS + explicit FrameNodes ONLY.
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

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v5\NaturesAura-Suite-26.4.jar")
MIXIN_CLASS = "vazkii/patchouli/mixin/client/MixinSystemReport.class"
MODCON_CLASS = "vazkii/patchouli/neoforge/xplat/NeoForgeXplatModContainer.class"
HELPER_CLASS = "vazkii/patchouli/neoforge/xplat/OalgoPatchouliBookIndex.class"
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

JAVA_HELPER = r"""
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;

public class PatchPatchouliBoot {
    private static final String MIXIN_OWNER = "vazkii/patchouli/mixin/client/MixinSystemReport";
    private static final String MODCON_OWNER = "vazkii/patchouli/neoforge/xplat/NeoForgeXplatModContainer";
    private static final String HELPER_OWNER = "vazkii/patchouli/neoforge/xplat/OalgoPatchouliBookIndex";
    private static final String MC_OWNER = "net/minecraft/client/Minecraft";
    private static final String GUI_OWNER = "net/minecraft/client/gui/Gui";
    private static final String SCREEN_DESC = "Lnet/minecraft/client/gui/screens/Screen;";
    private static final String JAR_CONTENTS = "net/neoforged/fml/jarcontents/JarContents";
    private static final String JAR_VISITOR = "net/neoforged/fml/jarcontents/JarResourceVisitor";
    private static final String JAR_RES = "net/neoforged/fml/jarcontents/JarResource";
    private static final String XPLAT_VISITOR = "vazkii/patchouli/xplat/XplatModContainer$Visitor";
    private static final String VISIT_DESC = "(Ljava/lang/String;L" + XPLAT_VISITOR + ";)V";
    private static final String HELPER_VISIT_DESC =
        "(L" + JAR_CONTENTS + ";Ljava/lang/String;L" + XPLAT_VISITOR + ";)Z";
    private static final String BRIDGE_NAME = "oalgo$dispatch";
    private static final String BRIDGE_DESC =
        "(L" + XPLAT_VISITOR + ";Ljava/lang/String;L" + JAR_RES + ";)V";

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        while (n != null && n.getOpcode() < 0) n = n.getNext();
        return n;
    }

    private static boolean isMixinPatched(MethodNode mn) {
        AbstractInsnNode n1 = nextReal(mn.instructions.getFirst());
        return (n1 instanceof MethodInsnNode mi)
            && mi.getOpcode() == Opcodes.INVOKESTATIC
            && MC_OWNER.equals(mi.owner)
            && "getInstance".equals(mi.name);
    }

    private static boolean isModConPatched(ClassNode cn) {
        boolean hasBridge = false;
        boolean callsHelper = false;
        for (MethodNode mn : cn.methods) {
            if (BRIDGE_NAME.equals(mn.name) && BRIDGE_DESC.equals(mn.desc)) {
                hasBridge = true;
            }
            if ("visit".equals(mn.name) && VISIT_DESC.equals(mn.desc)) {
                for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                    if (insn instanceof MethodInsnNode mi
                            && mi.getOpcode() == Opcodes.INVOKESTATIC
                            && HELPER_OWNER.equals(mi.owner)
                            && "tryVisit".equals(mi.name)
                            && HELPER_VISIT_DESC.equals(mi.desc)) {
                        callsHelper = true;
                    }
                }
            }
        }
        return hasBridge && callsHelper;
    }

    private static byte[] buildHelperClassClean() {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cw.visit(Opcodes.V21, Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL, HELPER_OWNER, null, "java/lang/Object", new String[]{JAR_VISITOR});
        cw.visitField(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL, "CACHE", "Ljava/util/Map;", null, null).visitEnd();
        cw.visitField(Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL, "built", "Ljava/util/HashMap;", null, null).visitEnd();

        // <clinit>
        {
            MethodVisitor mv = cw.visitMethod(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
            mv.visitCode();
            mv.visitTypeInsn(Opcodes.NEW, "java/util/WeakHashMap");
            mv.visitInsn(Opcodes.DUP);
            mv.visitMethodInsn(Opcodes.INVOKESPECIAL, "java/util/WeakHashMap", "<init>", "()V", false);
            mv.visitMethodInsn(Opcodes.INVOKESTATIC, "java/util/Collections", "synchronizedMap", "(Ljava/util/Map;)Ljava/util/Map;", false);
            mv.visitFieldInsn(Opcodes.PUTSTATIC, HELPER_OWNER, "CACHE", "Ljava/util/Map;");
            mv.visitInsn(Opcodes.RETURN);
            mv.visitMaxs(0, 0);
            mv.visitEnd();
        }

        // <init>(HashMap)
        {
            MethodVisitor mv = cw.visitMethod(Opcodes.ACC_PRIVATE, "<init>", "(Ljava/util/HashMap;)V", null, null);
            mv.visitCode();
            mv.visitVarInsn(Opcodes.ALOAD, 0);
            mv.visitMethodInsn(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false);
            mv.visitVarInsn(Opcodes.ALOAD, 0);
            mv.visitVarInsn(Opcodes.ALOAD, 1);
            mv.visitFieldInsn(Opcodes.PUTFIELD, HELPER_OWNER, "built", "Ljava/util/HashMap;");
            mv.visitInsn(Opcodes.RETURN);
            mv.visitMaxs(0, 0);
            mv.visitEnd();
        }

        // visit(String relPath, JarResource res)
        {
            MethodVisitor mv = cw.visitMethod(Opcodes.ACC_PUBLIC, "visit", "(Ljava/lang/String;L" + JAR_RES + ";)V", null, null);
            mv.visitCode();
            Label ret = new Label();
            Label haveList = new Label();
            mv.visitVarInsn(Opcodes.ALOAD, 1);
            mv.visitLdcInsn("/patchouli_books/");
            mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/lang/String", "indexOf", "(Ljava/lang/String;)I", false);
            mv.visitVarInsn(Opcodes.ISTORE, 3);
            mv.visitVarInsn(Opcodes.ILOAD, 3);
            mv.visitJumpInsn(Opcodes.IFLT, ret);
            mv.visitVarInsn(Opcodes.ALOAD, 1);
            mv.visitInsn(Opcodes.ICONST_0);
            mv.visitVarInsn(Opcodes.ILOAD, 3);
            mv.visitIntInsn(Opcodes.BIPUSH, 16);
            mv.visitInsn(Opcodes.IADD);
            mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/lang/String", "substring", "(II)Ljava/lang/String;", false);
            mv.visitVarInsn(Opcodes.ASTORE, 4);
            mv.visitVarInsn(Opcodes.ALOAD, 0);
            mv.visitFieldInsn(Opcodes.GETFIELD, HELPER_OWNER, "built", "Ljava/util/HashMap;");
            mv.visitVarInsn(Opcodes.ALOAD, 4);
            mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/util/HashMap", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false);
            mv.visitTypeInsn(Opcodes.CHECKCAST, "java/util/ArrayList");
            mv.visitVarInsn(Opcodes.ASTORE, 5);
            mv.visitVarInsn(Opcodes.ALOAD, 5);
            mv.visitJumpInsn(Opcodes.IFNONNULL, haveList);
            mv.visitTypeInsn(Opcodes.NEW, "java/util/ArrayList");
            mv.visitInsn(Opcodes.DUP);
            mv.visitInsn(Opcodes.ICONST_4);
            mv.visitMethodInsn(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false);
            mv.visitVarInsn(Opcodes.ASTORE, 5);
            mv.visitVarInsn(Opcodes.ALOAD, 0);
            mv.visitFieldInsn(Opcodes.GETFIELD, HELPER_OWNER, "built", "Ljava/util/HashMap;");
            mv.visitVarInsn(Opcodes.ALOAD, 4);
            mv.visitVarInsn(Opcodes.ALOAD, 5);
            mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/util/HashMap", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false);
            mv.visitInsn(Opcodes.POP);
            mv.visitLabel(haveList);
            mv.visitFrame(Opcodes.F_APPEND, 3, new Object[]{Opcodes.INTEGER, "java/lang/String", "java/util/ArrayList"}, 0, null);
            // Store ONLY relPath (String) — never cache mutable/flyweight JarResource across visitContent!
            mv.visitVarInsn(Opcodes.ALOAD, 5);
            mv.visitVarInsn(Opcodes.ALOAD, 1);
            mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false);
            mv.visitInsn(Opcodes.POP);
            mv.visitLabel(ret);
            mv.visitFrame(Opcodes.F_CHOP, 3, null, 0, null);
            mv.visitInsn(Opcodes.RETURN);
            mv.visitMaxs(0, 0);
            mv.visitEnd();
        }

        // public static boolean tryVisit(JarContents contents, String folder, Visitor visitor)
        // locals: 0=contents, 1=folder, 2=visitor, 3=Map index, 4=ArrayList entries, 5=int i, 6=int n
        {
            MethodVisitor mv = cw.visitMethod(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "tryVisit", HELPER_VISIT_DESC, null, null);
            mv.visitCode();
            Label notBook = new Label();
            Label haveIndex = new Label();
            Label storeMap = new Label();
            Label doneTrue = new Label();
            Label loop = new Label();
            Label loopNext = new Label();

            mv.visitVarInsn(Opcodes.ALOAD, 1);
            mv.visitJumpInsn(Opcodes.IFNULL, notBook);
            mv.visitVarInsn(Opcodes.ALOAD, 1);
            mv.visitLdcInsn("data/");
            mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/lang/String", "startsWith", "(Ljava/lang/String;)Z", false);
            mv.visitJumpInsn(Opcodes.IFEQ, notBook);
            mv.visitVarInsn(Opcodes.ALOAD, 1);
            mv.visitLdcInsn("/patchouli_books");
            mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/lang/String", "endsWith", "(Ljava/lang/String;)Z", false);
            mv.visitJumpInsn(Opcodes.IFEQ, notBook);

            // Map index = (Map) CACHE.get(contents);
            mv.visitFieldInsn(Opcodes.GETSTATIC, HELPER_OWNER, "CACHE", "Ljava/util/Map;");
            mv.visitVarInsn(Opcodes.ALOAD, 0);
            mv.visitMethodInsn(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true);
            mv.visitTypeInsn(Opcodes.CHECKCAST, "java/util/Map");
            mv.visitVarInsn(Opcodes.ASTORE, 3);
            mv.visitVarInsn(Opcodes.ALOAD, 3);
            mv.visitJumpInsn(Opcodes.IFNONNULL, haveIndex);

            // HashMap built = new HashMap(); contents.visitContent("data", new OalgoPatchouliBookIndex(built));
            mv.visitTypeInsn(Opcodes.NEW, "java/util/HashMap");
            mv.visitInsn(Opcodes.DUP);
            mv.visitMethodInsn(Opcodes.INVOKESPECIAL, "java/util/HashMap", "<init>", "()V", false);
            mv.visitVarInsn(Opcodes.ASTORE, 3);
            mv.visitVarInsn(Opcodes.ALOAD, 0);
            mv.visitLdcInsn("data");
            mv.visitTypeInsn(Opcodes.NEW, HELPER_OWNER);
            mv.visitInsn(Opcodes.DUP);
            mv.visitVarInsn(Opcodes.ALOAD, 3);
            mv.visitTypeInsn(Opcodes.CHECKCAST, "java/util/HashMap");
            mv.visitMethodInsn(Opcodes.INVOKESPECIAL, HELPER_OWNER, "<init>", "(Ljava/util/HashMap;)V", false);
            mv.visitMethodInsn(Opcodes.INVOKEINTERFACE, JAR_CONTENTS, "visitContent", "(Ljava/lang/String;L" + JAR_VISITOR + ";)V", true);

            // if (built.isEmpty()) index = Collections.emptyMap();
            mv.visitVarInsn(Opcodes.ALOAD, 3);
            mv.visitMethodInsn(Opcodes.INVOKEINTERFACE, "java/util/Map", "isEmpty", "()Z", true);
            mv.visitJumpInsn(Opcodes.IFEQ, storeMap);
            mv.visitMethodInsn(Opcodes.INVOKESTATIC, "java/util/Collections", "emptyMap", "()Ljava/util/Map;", false);
            mv.visitVarInsn(Opcodes.ASTORE, 3);

            mv.visitLabel(storeMap);
            mv.visitFrame(Opcodes.F_APPEND, 1, new Object[]{"java/util/Map"}, 0, null);
            mv.visitFieldInsn(Opcodes.GETSTATIC, HELPER_OWNER, "CACHE", "Ljava/util/Map;");
            mv.visitVarInsn(Opcodes.ALOAD, 0);
            mv.visitVarInsn(Opcodes.ALOAD, 3);
            mv.visitMethodInsn(Opcodes.INVOKEINTERFACE, "java/util/Map", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true);
            mv.visitInsn(Opcodes.POP);

            mv.visitLabel(haveIndex);
            mv.visitFrame(Opcodes.F_SAME, 0, null, 0, null);
            // ArrayList entries = (ArrayList) index.get(folder);
            mv.visitVarInsn(Opcodes.ALOAD, 3);
            mv.visitVarInsn(Opcodes.ALOAD, 1);
            mv.visitMethodInsn(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true);
            mv.visitTypeInsn(Opcodes.CHECKCAST, "java/util/ArrayList");
            mv.visitVarInsn(Opcodes.ASTORE, 4);
            mv.visitVarInsn(Opcodes.ALOAD, 4);
            mv.visitJumpInsn(Opcodes.IFNULL, doneTrue);

            // for (int i = 0, n = entries.size(); i < n; i++)
            mv.visitInsn(Opcodes.ICONST_0);
            mv.visitVarInsn(Opcodes.ISTORE, 5);
            mv.visitVarInsn(Opcodes.ALOAD, 4);
            mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "size", "()I", false);
            mv.visitVarInsn(Opcodes.ISTORE, 6);

            mv.visitLabel(loop);
            mv.visitFrame(Opcodes.F_APPEND, 3, new Object[]{"java/util/ArrayList", Opcodes.INTEGER, Opcodes.INTEGER}, 0, null);
            mv.visitVarInsn(Opcodes.ILOAD, 5);
            mv.visitVarInsn(Opcodes.ILOAD, 6);
            mv.visitJumpInsn(Opcodes.IF_ICMPGE, doneTrue);
            // String relPath = (String) entries.get(i);
            mv.visitVarInsn(Opcodes.ALOAD, 4);
            mv.visitVarInsn(Opcodes.ILOAD, 5);
            mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "get", "(I)Ljava/lang/Object;", false);
            mv.visitTypeInsn(Opcodes.CHECKCAST, "java/lang/String");
            mv.visitVarInsn(Opcodes.ASTORE, 7);
            // JarResource fresh = contents.get(relPath);
            mv.visitVarInsn(Opcodes.ALOAD, 0);
            mv.visitVarInsn(Opcodes.ALOAD, 7);
            mv.visitMethodInsn(Opcodes.INVOKEINTERFACE, JAR_CONTENTS, "get", "(Ljava/lang/String;)L" + JAR_RES + ";", true);
            mv.visitVarInsn(Opcodes.ASTORE, 8);
            mv.visitVarInsn(Opcodes.ALOAD, 8);
            mv.visitJumpInsn(Opcodes.IFNULL, loopNext);
            mv.visitVarInsn(Opcodes.ALOAD, 2);
            mv.visitVarInsn(Opcodes.ALOAD, 7);
            mv.visitVarInsn(Opcodes.ALOAD, 8);
            mv.visitMethodInsn(Opcodes.INVOKESTATIC, MODCON_OWNER, BRIDGE_NAME, BRIDGE_DESC, false);
            mv.visitLabel(loopNext);
            mv.visitFrame(Opcodes.F_SAME, 0, null, 0, null);
            mv.visitIincInsn(5, 1);
            mv.visitJumpInsn(Opcodes.GOTO, loop);

            mv.visitLabel(doneTrue);
            mv.visitFrame(Opcodes.F_FULL, 3, new Object[]{JAR_CONTENTS, "java/lang/String", XPLAT_VISITOR}, 0, new Object[]{});
            mv.visitInsn(Opcodes.ICONST_1);
            mv.visitInsn(Opcodes.IRETURN);

            mv.visitLabel(notBook);
            mv.visitFrame(Opcodes.F_SAME, 0, null, 0, null);
            mv.visitInsn(Opcodes.ICONST_0);
            mv.visitInsn(Opcodes.IRETURN);

            mv.visitMaxs(0, 0);
            mv.visitEnd();
        }

        cw.visitEnd();
        return cw.toByteArray();
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        String kind = args[1];

        if ("helper".equals(kind)) {
            Files.write(Paths.get(args[2]), buildHelperClassClean());
            System.out.println("GENERATED " + HELPER_OWNER);
            System.exit(0);
        }

        Path inPath = Paths.get(args[2]);
        Path outPath = args.length > 3 ? Paths.get(args[3]) : null;
        byte[] raw = Files.readAllBytes(inPath);
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);

        if ("mixin".equals(kind)) {
            MethodNode target = null;
            for (MethodNode mn : cn.methods) {
                if ("patchouli_addContext".equals(mn.name)) {
                    target = mn;
                    break;
                }
            }
            if (target == null) {
                System.err.println("MISSING_METHOD patchouli_addContext");
                System.exit(2);
            }
            boolean patched = isMixinPatched(target);
            if ("check".equals(mode)) {
                System.out.println((patched ? "ALREADY_PATCHED " : "NEEDS_PATCH ") + MIXIN_OWNER);
                System.exit(patched ? 0 : 1);
            }
            if (patched) {
                Files.write(outPath, raw);
                System.out.println("NOOP_ALREADY_PATCHED " + MIXIN_OWNER);
                System.exit(0);
            }
            // Prepend:
            //   Minecraft mc = Minecraft.getInstance();
            //   if (mc == null || mc.gui == null || mc.gui.screen() == null) return;
            LabelNode retLbl = new LabelNode();
            InsnList guard = new InsnList();
            guard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MC_OWNER, "getInstance", "()L" + MC_OWNER + ";", false));
            guard.add(new VarInsnNode(Opcodes.ASTORE, 2));
            guard.add(new VarInsnNode(Opcodes.ALOAD, 2));
            guard.add(new JumpInsnNode(Opcodes.IFNULL, retLbl));
            guard.add(new VarInsnNode(Opcodes.ALOAD, 2));
            guard.add(new FieldInsnNode(Opcodes.GETFIELD, MC_OWNER, "gui", "L" + GUI_OWNER + ";"));
            guard.add(new JumpInsnNode(Opcodes.IFNULL, retLbl));
            guard.add(new VarInsnNode(Opcodes.ALOAD, 2));
            guard.add(new FieldInsnNode(Opcodes.GETFIELD, MC_OWNER, "gui", "L" + GUI_OWNER + ";"));
            guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, GUI_OWNER, "screen", "()" + SCREEN_DESC, false));
            guard.add(new JumpInsnNode(Opcodes.IFNULL, retLbl));

            AbstractInsnNode lastRet = null;
            for (AbstractInsnNode insn = target.instructions.getLast(); insn != null; insn = insn.getPrevious()) {
                if (insn.getOpcode() == Opcodes.RETURN) {
                    lastRet = insn;
                    break;
                }
            }
            if (lastRet == null) {
                System.err.println("NO_RETURN_FOUND");
                System.exit(2);
            }
            target.instructions.insertBefore(target.instructions.getFirst(), guard);
            InsnList tail = new InsnList();
            tail.add(retLbl);
            tail.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{MC_OWNER}, 0, null));
            target.instructions.insertBefore(lastRet, tail);

            ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
            cn.accept(cw);
            Files.write(outPath, cw.toByteArray());
            System.out.println("PATCHED " + MIXIN_OWNER);
            System.exit(0);
        } else if ("modcon".equals(kind)) {
            MethodNode visitMn = null;
            for (MethodNode mn : cn.methods) {
                if ("visit".equals(mn.name) && VISIT_DESC.equals(mn.desc)) {
                    visitMn = mn;
                    break;
                }
            }
            if (visitMn == null) {
                System.err.println("MISSING_METHOD NeoForgeXplatModContainer.visit");
                System.exit(2);
            }
            boolean patched = isModConPatched(cn);
            if ("check".equals(mode)) {
                System.out.println((patched ? "ALREADY_PATCHED " : "NEEDS_PATCH ") + MODCON_OWNER);
                System.exit(patched ? 0 : 1);
            }
            if (patched) {
                Files.write(outPath, raw);
                System.out.println("NOOP_ALREADY_PATCHED " + MODCON_OWNER);
                System.exit(0);
            }

            // Locate getContents() -> JarContents inside visit(String, Visitor)
            MethodInsnNode getContents = null;
            for (AbstractInsnNode insn = visitMn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn instanceof MethodInsnNode mi
                        && "getContents".equals(mi.name)
                        && ("()L" + JAR_CONTENTS + ";").equals(mi.desc)) {
                    getContents = mi;
                    break;
                }
            }
            if (getContents == null) {
                System.err.println("PATTERN_NOT_FOUND getContents");
                System.exit(2);
            }

            // After getContents() (top of stack is JarContents):
            //   dup
            //   aload 1
            //   aload 2
            //   invokestatic OalgoPatchouliBookIndex.tryVisit(JarContents, String, Visitor)Z
            //   ifeq L_fallback
            //   pop
            //   return
            // L_fallback:
            //   F_SAME1 [JarContents]
            LabelNode fallback = new LabelNode();
            InsnList hook = new InsnList();
            hook.add(new InsnNode(Opcodes.DUP));
            hook.add(new VarInsnNode(Opcodes.ALOAD, 1));
            hook.add(new VarInsnNode(Opcodes.ALOAD, 2));
            hook.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER_OWNER, "tryVisit", HELPER_VISIT_DESC, false));
            hook.add(new JumpInsnNode(Opcodes.IFEQ, fallback));
            hook.add(new InsnNode(Opcodes.POP));
            hook.add(new InsnNode(Opcodes.RETURN));
            hook.add(fallback);
            hook.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[]{JAR_CONTENTS}));
            visitMn.instructions.insert(getContents, hook);

            // Add package-private static bridge oalgo$dispatch(Visitor, String, JarResource) -> lambda$visit$0
            MethodNode bridge = new MethodNode(Opcodes.ACC_STATIC, BRIDGE_NAME, BRIDGE_DESC, null, null);
            bridge.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            bridge.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            bridge.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            bridge.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MODCON_OWNER, "lambda$visit$0", BRIDGE_DESC, false));
            bridge.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(bridge);

            ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
            cn.accept(cw);
            Files.write(outPath, cw.toByteArray());
            System.out.println("PATCHED " + MODCON_OWNER);
            System.exit(0);
        }
        System.exit(2);
    }
}
"""


def find_jdk_tool(name: str) -> str:
    for base in (os.environ.get("JAVA_HOME"), r"C:\oalgocraft\_build\jdk25"):
        if base:
            cand = Path(base) / "bin" / f"{name}.exe"
            if cand.is_file():
                return str(cand)
    found = shutil.which(name)
    if found:
        return found
    raise FileNotFoundError(f"Could not locate {name}")


def find_asm_jars() -> list[str]:
    root = Path.home() / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm"
    jars: list[str] = []
    for artifact in ("asm", "asm-tree"):
        adir = root / artifact
        cands = sorted(
            p for p in adir.rglob(f"{artifact}-9.*.jar")
            if not p.name.endswith(("-sources.jar", "-javadoc.jar"))
        )
        if not cands:
            raise FileNotFoundError(f"Missing OW2 ASM 9.x jar for {artifact}")
        jars.append(str(cands[-1]))
    return jars


def rewrite_jar(jar_path: Path, updates: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_suffix(jar_path.suffix + ".tmp")
    written: set[str] = set()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            for info in zin.infolist():
                if info.filename in updates:
                    ni = zipfile.ZipInfo(info.filename, date_time=FIXED_ZIP_TIME)
                    ni.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(ni, updates[info.filename])
                    written.add(info.filename)
                else:
                    zout.writestr(info, zin.read(info.filename))
            for name, payload in sorted(updates.items()):
                if name not in written:
                    ni = zipfile.ZipInfo(name, date_time=FIXED_ZIP_TIME)
                    ni.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(ni, payload)
        os.replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    mx = ap.add_mutually_exclusive_group(required=True)
    mx.add_argument("--check", action="store_true")
    mx.add_argument("--apply", action="store_true")
    ap.add_argument("--jar", type=Path, default=DEFAULT_JAR)
    args = ap.parse_args()

    if not args.jar.is_file():
        print(f"ERROR: missing jar {args.jar}", file=sys.stderr)
        return 2

    with zipfile.ZipFile(args.jar, "r") as z:
        names = set(z.namelist())
        for req in (MIXIN_CLASS, MODCON_CLASS):
            if req not in names:
                print(f"ERROR: missing {req}", file=sys.stderr)
                return 2
        orig_mixin = z.read(MIXIN_CLASS)
        orig_modcon = z.read(MODCON_CLASS)
        orig_helper = z.read(HELPER_CLASS) if HELPER_CLASS in names else None

    javac = find_jdk_tool("javac")
    java = find_jdk_tool("java")
    cp = os.pathsep.join(find_asm_jars())

    with tempfile.TemporaryDirectory(prefix="patchouli_boot_") as td:
        td_path = Path(td)
        src_file = td_path / "PatchPatchouliBoot.java"
        src_file.write_text(JAVA_HELPER, encoding="utf-8")

        c_res = subprocess.run([javac, "-cp", cp, "-d", str(td_path), str(src_file)], capture_output=True, text=True)
        if c_res.returncode != 0:
            print(c_res.stderr, file=sys.stderr)
            return 2

        mode = "apply" if args.apply else "check"
        in_m = td_path / "mixin.class"
        out_m = td_path / "mixin_out.class"
        in_c = td_path / "modcon.class"
        out_c = td_path / "modcon_out.class"
        out_h = td_path / "helper.class"
        in_m.write_bytes(orig_mixin)
        in_c.write_bytes(orig_modcon)

        r_m = subprocess.run(
            [java, "-cp", f"{td_path}{os.pathsep}{cp}", "PatchPatchouliBoot", mode, "mixin", str(in_m)]
            + ([str(out_m)] if args.apply else []),
            capture_output=True,
            text=True,
        )
        print((r_m.stdout or r_m.stderr).strip())

        r_c = subprocess.run(
            [java, "-cp", f"{td_path}{os.pathsep}{cp}", "PatchPatchouliBoot", mode, "modcon", str(in_c)]
            + ([str(out_c)] if args.apply else []),
            capture_output=True,
            text=True,
        )
        print((r_c.stdout or r_c.stderr).strip())

        r_h = subprocess.run(
            [java, "-cp", f"{td_path}{os.pathsep}{cp}", "PatchPatchouliBoot", "apply", "helper", str(out_h)],
            capture_output=True,
            text=True,
        )
        if r_h.returncode != 0:
            print(r_h.stderr, file=sys.stderr)
            return 2
        expected_h = out_h.read_bytes()
        helper_ok = (orig_helper == expected_h)

        if mode == "check":
            if r_m.returncode == 0 and r_c.returncode == 0 and helper_ok:
                return 0
            if r_m.returncode in (0, 1) and r_c.returncode in (0, 1):
                return 1
            return 2

        if r_m.returncode != 0 or r_c.returncode != 0:
            return 2

        updates: dict[str, bytes] = {}
        new_m = out_m.read_bytes()
        new_c = out_c.read_bytes()
        if new_m != orig_mixin:
            updates[MIXIN_CLASS] = new_m
        if new_c != orig_modcon:
            updates[MODCON_CLASS] = new_c
        if not helper_ok:
            updates[HELPER_CLASS] = expected_h

        if updates:
            rewrite_jar(args.jar, updates)
            print(f"WROTE {len(updates)} class(es) -> {args.jar}")
        return 0


if __name__ == "__main__":
    sys.exit(main())
