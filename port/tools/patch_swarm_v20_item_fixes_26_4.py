#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for v1.0.20 item crash fixes,
FTB Library SDL3 mouse-button mapping, and laptop/UI polish across 5 MC 26.4 JARs:

1. arphex-26.4.jar (P0 CTD on 3 items):
   - net/arphex/client/renderer/GuiItemLighting.<clinit>:
     Remove redundant .withShaderDefine("ALPHA_CUTOUT", 0.1f) after
     RenderPipelines.entity(EYES).toBuilder() (which already defines
     ALPHA_CUTOUT=0.1 in MC 26.4), eliminating ImmutableMap duplicate-key
     ExceptionInInitializerError / NoClassDefFoundError CTD when viewing
     arphex:ascended_torment, arphex:colossal_web, or arphex:singularity_scythe.
2. ironfurnaces-neoforge-26.4-4.4.2.jar (P0 tooltip NPE on 13 furnaces):
   - ironfurnaces/items/ItemFurnace.getCooktime (13 sites) &
     ironfurnaces/items/ItemMillionFurnace.appendHoverText (2 sites):
     Route ModConfigSpec$IntValue.get() through oalgo$safeGet(...) which falls
     back to getDefault() if the SERVER config spec is not yet built/loaded.
3. JEI-Suite-26.4.jar (16 GB / -Xmx8G laptop Full GC fix):
   - mezz/jei/common/ingredients/itemStacks/TypedItemStack.<clinit>:
     Set CACHE expireAfterAccess to Duration.ofSeconds(5L) (from 30L or 1L),
     preserving low alloc rates without retaining +418 MiB live heap into
     Full GC pauses on 8 GB client heaps.
4. jegn-1.8.5+neoforge26.4.jar (PauseScreen Tips overlap fix):
   - ttv/migami/jeg/client/ServerConfigScreenEvents.onScreenInit:
     Position the "JEGN Configuration" button at bottom-right
     (screen.width - 148, screen.height - 28, 140, 20), clear of both center
     PauseScreen buttons and bottom-left OalgoCraft Tip text at 1280x720.
5. FTB-Suite-26.4.jar (FTB Quests drag & right-click close fix — SDL3 IDs):
   - dev/ftb/mods/ftblibrary/client/gui/input/MouseButton.<clinit>:
     Update stale GLFW 0-based constants (LEFT=0, RIGHT=1, MIDDLE=2, BACK=3, NEXT=4)
     to MC 26.4 SDL3 1-based InputConstants.MOUSE_BUTTON_* IDs
     (LEFT=1, RIGHT=3, MIDDLE=2, BACK=4, NEXT=5), matching Widget.isMouseButtonDown's
     1 << (button.id - 1). Fixes left-click canvas drag in QuestScreen, stops
     right-click (SDL3 button 3) from triggering MouseButton.BACK -> onBack()/closeGui(),
     and restores ScrollBar dragging across all FTB GUIs.

Strict bytecode precondition guards return exit code 2 on mismatch.
Deterministic ZIP timestamps (1980-01-01 00:00:00) and sorted entries.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import zipfile

ZIP_DT = (1980, 1, 1, 0, 0, 0)

ARPHEX_CLASS = "net/arphex/client/renderer/GuiItemLighting.class"
IRONFURNACES_CLASSES = (
    "ironfurnaces/items/ItemFurnace.class",
    "ironfurnaces/items/ItemMillionFurnace.class",
)
JEI_TYPED_STACK_CLASS = "mezz/jei/common/ingredients/itemStacks/TypedItemStack.class"
JEGN_SCREEN_CLASS = "ttv/migami/jeg/client/ServerConfigScreenEvents.class"
FTB_MOUSE_BUTTON_CLASS = "dev/ftb/mods/ftblibrary/client/gui/input/MouseButton.class"

JAVA_PATCHER_SRC = r'''
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import java.nio.file.*;
import java.util.*;

public final class V20ItemFixesPatcher {
    static final int RC_OK = 0;
    static final int RC_NEEDS_PATCH = 1;
    static final int RC_PRECOND_FAIL = 2;

    static final class SafeClassWriter extends ClassWriter {
        SafeClassWriter(ClassReader cr, int flags) {
            super(cr, flags);
        }

        @Override
        protected String getCommonSuperClass(String type1, String type2) {
            if (type1.equals(type2)) {
                return type1;
            }
            try {
                return super.getCommonSuperClass(type1, type2);
            } catch (Throwable t) {
                return "java/lang/Object";
            }
        }
    }

    public static void main(String[] args) throws Exception {
        if (args.length < 4) {
            System.err.println("Usage: V20ItemFixesPatcher <check|apply> <target> <inDir> <outDir>");
            System.exit(RC_PRECOND_FAIL);
        }
        boolean checkOnly = "check".equals(args[0]);
        String target = args[1];
        Path inDir = Path.of(args[2]);
        Path outDir = Path.of(args[3]);
        Files.createDirectories(outDir);

        int pending = switch (target) {
            case "arphex" -> patchArphexGuiItemLighting(inDir, outDir, checkOnly);
            case "ironfurnaces" -> patchIronFurnacesTooltips(inDir, outDir, checkOnly);
            case "jei" -> patchJeiTypedItemStackTtl(inDir, outDir, checkOnly);
            case "jegn" -> patchJegnBottomRight(inDir, outDir, checkOnly);
            case "ftb" -> patchFtbMouseButtonSdl3(inDir, outDir, checkOnly);
            default -> {
                System.err.println("Unknown target: " + target);
                System.exit(RC_PRECOND_FAIL);
                yield 0;
            }
        };
        System.out.println("CLASS_PENDING=" + pending);
        if (checkOnly && pending > 0) {
            System.exit(RC_NEEDS_PATCH);
        }
        System.exit(RC_OK);
    }

    private static ClassNode readClass(Path inDir, String rel, int readFlags) throws Exception {
        Path p = inDir.resolve(rel);
        if (!Files.isRegularFile(p)) {
            System.err.println("PRECOND_FAIL: missing class " + rel);
            System.exit(RC_PRECOND_FAIL);
        }
        ClassReader cr = new ClassReader(Files.readAllBytes(p));
        ClassNode cn = new ClassNode();
        cr.accept(cn, readFlags);
        return cn;
    }

    private static void writeClass(Path inDir, Path outDir, String rel, ClassNode cn, int writerFlags) throws Exception {
        ClassReader orig = new ClassReader(Files.readAllBytes(inDir.resolve(rel)));
        ClassWriter cw = (writerFlags == 0)
                ? new ClassWriter(orig, 0)
                : new SafeClassWriter(orig, writerFlags);
        cn.accept(cw);
        Path dst = outDir.resolve(rel);
        Files.createDirectories(dst.getParent());
        Files.write(dst, cw.toByteArray());
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) {
                return mn;
            }
        }
        return null;
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode insn) {
        AbstractInsnNode cur = insn != null ? insn.getPrevious() : null;
        while (cur != null && cur.getOpcode() < 0) {
            cur = cur.getPrevious();
        }
        return cur;
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode insn) {
        AbstractInsnNode cur = insn != null ? insn.getNext() : null;
        while (cur != null && cur.getOpcode() < 0) {
            cur = cur.getNext();
        }
        return cur;
    }

    // -------------------------------------------------------------------------
    // 1. Arphex: GuiItemLighting.<clinit> remove duplicate ALPHA_CUTOUT define
    // -------------------------------------------------------------------------
    private static int patchArphexGuiItemLighting(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        String rel = "net/arphex/client/renderer/GuiItemLighting.class";
        ClassNode cn = readClass(inDir, rel, 0);
        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        if (clinit == null) {
            System.err.println("PRECOND_FAIL: Arphex GuiItemLighting missing <clinit>");
            System.exit(RC_PRECOND_FAIL);
        }

        // Verify anchor: pipeline/gecko_item_glow_cutout exists in <clinit>
        boolean hasGlowCutoutLoc = false;
        MethodInsnNode dupCall = null;
        LdcInsnNode dupKey = null;
        LdcInsnNode dupVal = null;
        for (AbstractInsnNode insn = clinit.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof LdcInsnNode ldc && "pipeline/gecko_item_glow_cutout".equals(ldc.cst)) {
                hasGlowCutoutLoc = true;
            }
            if (insn instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && mi.owner.equals("com/mojang/blaze3d/pipeline/RenderPipeline$Builder")
                    && mi.name.equals("withShaderDefine")
                    && mi.desc.equals("(Ljava/lang/String;F)Lcom/mojang/blaze3d/pipeline/RenderPipeline$Builder;")) {
                AbstractInsnNode p1 = prevReal(mi);
                AbstractInsnNode p2 = prevReal(p1);
                if (p1 instanceof LdcInsnNode lv && lv.cst instanceof Float fv && Math.abs(fv - 0.1f) < 1e-6f
                        && p2 instanceof LdcInsnNode lk && "ALPHA_CUTOUT".equals(lk.cst)) {
                    dupCall = mi;
                    dupVal = lv;
                    dupKey = lk;
                }
            }
        }
        if (!hasGlowCutoutLoc) {
            System.err.println("PRECOND_FAIL: Arphex GuiItemLighting missing pipeline/gecko_item_glow_cutout");
            System.exit(RC_PRECOND_FAIL);
        }
        if (dupCall == null) {
            return 0;
        }
        if (checkOnly) {
            return 1;
        }

        clinit.instructions.remove(dupKey);
        clinit.instructions.remove(dupVal);
        clinit.instructions.remove(dupCall);
        writeClass(inDir, outDir, rel, cn, 0);
        return 1;
    }

    // -------------------------------------------------------------------------
    // 2. IronFurnaces: safe ConfigValue.get() fallback to getDefault() in tooltips
    // -------------------------------------------------------------------------
    private static int patchIronFurnacesTooltips(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        int pending = 0;
        pending += patchConfigIntGetMethod(
                inDir, outDir,
                "ironfurnaces/items/ItemFurnace.class",
                "getCooktime",
                "(Lnet/minecraft/world/item/ItemStack;)I",
                13,
                checkOnly);
        pending += patchConfigIntGetMethod(
                inDir, outDir,
                "ironfurnaces/items/ItemMillionFurnace.class",
                "appendHoverText",
                "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/item/Item$TooltipContext;Lnet/minecraft/world/item/component/TooltipDisplay;Ljava/util/function/Consumer;Lnet/minecraft/world/item/TooltipFlag;)V",
                2,
                checkOnly);
        return pending;
    }

    private static int patchConfigIntGetMethod(
            Path inDir, Path outDir, String rel,
            String methodName, String methodDesc,
            int expectedSites, boolean checkOnly) throws Exception {
        String intValOwner = "net/neoforged/neoforge/common/ModConfigSpec$IntValue";
        String helperName = "oalgo$safeGet";
        String helperDesc = "(L" + intValOwner + ";)Ljava/lang/Object;";

        ClassNode cn = readClass(inDir, rel, ClassReader.EXPAND_FRAMES);
        MethodNode mn = findMethod(cn, methodName, methodDesc);
        if (mn == null) {
            System.err.println("PRECOND_FAIL: " + rel + " missing " + methodName + methodDesc);
            System.exit(RC_PRECOND_FAIL);
        }

        boolean hasHelper = findMethod(cn, helperName, helperDesc) != null;
        List<MethodInsnNode> rawSites = new ArrayList<>();
        int patchedSites = 0;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi) {
                if (mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                        && mi.owner.equals(intValOwner)
                        && mi.name.equals("get")
                        && mi.desc.equals("()Ljava/lang/Object;")) {
                    rawSites.add(mi);
                } else if (mi.getOpcode() == Opcodes.INVOKESTATIC
                        && mi.owner.equals(cn.name)
                        && mi.name.equals(helperName)
                        && mi.desc.equals(helperDesc)) {
                    patchedSites++;
                }
            }
        }

        if (hasHelper && rawSites.isEmpty() && patchedSites == expectedSites) {
            return 0;
        }
        if (hasHelper || patchedSites > 0 || rawSites.size() != expectedSites) {
            System.err.println("PRECOND_FAIL: " + rel + " unexpected IntValue.get sites (raw="
                    + rawSites.size() + ", patched=" + patchedSites + ", expected=" + expectedSites + ")");
            System.exit(RC_PRECOND_FAIL);
        }
        if (checkOnly) {
            return 1;
        }

        // Add helper:
        // private static Object oalgo$safeGet(ModConfigSpec.IntValue v) {
        //     try { return v.get(); } catch (Throwable ignored) { return v.getDefault(); }
        // }
        MethodNode helper = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, helperName, helperDesc, null, null);
        InsnList hi = helper.instructions;
        LabelNode tryStart = new LabelNode();
        LabelNode tryEnd = new LabelNode();
        LabelNode catchHandler = new LabelNode();
        helper.tryCatchBlocks.add(new TryCatchBlockNode(tryStart, tryEnd, catchHandler, "java/lang/Throwable"));
        hi.add(tryStart);
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, intValOwner, "get", "()Ljava/lang/Object;", false));
        hi.add(tryEnd);
        hi.add(new InsnNode(Opcodes.ARETURN));
        hi.add(catchHandler);
        hi.add(new InsnNode(Opcodes.POP));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, intValOwner, "getDefault", "()Ljava/lang/Object;", false));
        hi.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(helper);

        for (MethodInsnNode mi : rawSites) {
            mn.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, helperName, helperDesc, false));
        }

        writeClass(inDir, outDir, rel, cn, ClassWriter.COMPUTE_FRAMES | ClassWriter.COMPUTE_MAXS);
        return 1;
    }

    // -------------------------------------------------------------------------
    // 3. JEI-Suite: TypedItemStack.<clinit> expireAfterAccess 30L/1L -> 5L
    // -------------------------------------------------------------------------
    private static int patchJeiTypedItemStackTtl(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        String rel = "mezz/jei/common/ingredients/itemStacks/TypedItemStack.class";
        ClassNode cn = readClass(inDir, rel, 0);
        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        if (clinit == null) {
            System.err.println("PRECOND_FAIL: JEI TypedItemStack missing <clinit>");
            System.exit(RC_PRECOND_FAIL);
        }

        AbstractInsnNode targetConst = null;
        boolean alreadyPatched = false;
        for (AbstractInsnNode insn = clinit.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && mi.owner.equals("java/time/Duration")
                    && mi.name.equals("ofSeconds")
                    && mi.desc.equals("(J)Ljava/time/Duration;")) {
                AbstractInsnNode prev = prevReal(mi);
                AbstractInsnNode next = nextReal(mi);
                if (next instanceof MethodInsnNode nmi
                        && nmi.owner.equals("com/google/common/cache/CacheBuilder")
                        && nmi.name.equals("expireAfterAccess")) {
                    if (prev instanceof LdcInsnNode ldc && Long.valueOf(5L).equals(ldc.cst)) {
                        alreadyPatched = true;
                    } else if ((prev != null && prev.getOpcode() == Opcodes.LCONST_1)
                            || (prev instanceof LdcInsnNode ldc && Long.valueOf(30L).equals(ldc.cst))) {
                        targetConst = prev;
                    }
                }
            }
        }
        if (alreadyPatched) {
            return 0;
        }
        if (targetConst == null) {
            System.err.println("PRECOND_FAIL: JEI TypedItemStack Duration.ofSeconds(1L|30L) anchor not found");
            System.exit(RC_PRECOND_FAIL);
        }
        if (checkOnly) {
            return 1;
        }

        clinit.instructions.set(targetConst, new LdcInsnNode(5L));
        writeClass(inDir, outDir, rel, cn, 0);
        return 1;
    }

    // -------------------------------------------------------------------------
    // 4. JEGN: Move PauseScreen button to bottom-right (width - 148, height - 28, 140, 20)
    // -------------------------------------------------------------------------
    private static int patchJegnBottomRight(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        String rel = "ttv/migami/jeg/client/ServerConfigScreenEvents.class";
        ClassNode cn = readClass(inDir, rel, 0);
        MethodNode mInit = findMethod(cn, "onScreenInit", "(Lnet/neoforged/neoforge/client/event/ScreenEvent$Init$Post;)V");
        if (mInit == null) {
            System.err.println("PRECOND_FAIL: JEGN ServerConfigScreenEvents missing onScreenInit");
            System.exit(RC_PRECOND_FAIL);
        }

        MethodInsnNode boundsCall = null;
        for (AbstractInsnNode insn = mInit.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && mi.owner.equals("net/minecraft/client/gui/components/Button$Builder")
                    && mi.name.equals("bounds")
                    && mi.desc.equals("(IIII)Lnet/minecraft/client/gui/components/Button$Builder;")) {
                boundsCall = mi;
                break;
            }
        }
        MethodInsnNode builderCall = null;
        if (boundsCall != null) {
            for (AbstractInsnNode insn = boundsCall.getPrevious(); insn != null; insn = insn.getPrevious()) {
                if (insn instanceof MethodInsnNode mi
                        && mi.getOpcode() == Opcodes.INVOKESTATIC
                        && mi.owner.equals("net/minecraft/client/gui/components/Button")
                        && mi.name.equals("builder")) {
                    builderCall = mi;
                    break;
                }
            }
        }
        if (boundsCall == null || builderCall == null) {
            System.err.println("PRECOND_FAIL: JEGN ServerConfigScreenEvents missing Button.builder/bounds");
            System.exit(RC_PRECOND_FAIL);
        }

        List<AbstractInsnNode> between = new ArrayList<>();
        for (AbstractInsnNode insn = builderCall.getNext(); insn != null && insn != boundsCall; insn = insn.getNext()) {
            if (insn.getOpcode() >= 0) {
                between.add(insn);
            }
        }

        // Already patched bottom-right:
        // [ALOAD 0, INVOKEVIRTUAL getScreen, GETFIELD width, SIPUSH 148, ISUB,
        //  ALOAD 0, INVOKEVIRTUAL getScreen, GETFIELD height, BIPUSH 28, ISUB,
        //  SIPUSH 140, BIPUSH 20] (len=12)
        if (between.size() == 12
                && between.get(2) instanceof FieldInsnNode fw && fw.name.equals("width")
                && between.get(3) instanceof IntInsnNode i148 && i148.operand == 148
                && between.get(7) instanceof FieldInsnNode fh && fh.name.equals("height")
                && between.get(8) instanceof IntInsnNode i28 && i28.operand == 28
                && between.get(10) instanceof IntInsnNode i140 && i140.operand == 140
                && between.get(11) instanceof IntInsnNode i20 && i20.operand == 20) {
            return 0;
        }

        // Accept either v1.0.19 bottom-left (len=8) OR original top-center (len=10)
        boolean isV19BottomLeft = between.size() == 8
                && between.get(0) instanceof IntInsnNode i8 && i8.operand == 8
                && between.get(3) instanceof FieldInsnNode fh && fh.name.equals("height")
                && between.get(4) instanceof IntInsnNode i28 && i28.operand == 28
                && between.get(6) instanceof IntInsnNode i140 && i140.operand == 140
                && between.get(7) instanceof IntInsnNode i20 && i20.operand == 20;
        boolean isOrigTopCenter = between.size() == 10
                && between.get(2) instanceof FieldInsnNode fw && fw.name.equals("width")
                && between.get(5) instanceof IntInsnNode i102 && i102.operand == 102
                && between.get(8) instanceof IntInsnNode i204 && i204.operand == 204
                && between.get(9) instanceof IntInsnNode i20 && i20.operand == 20;

        if (!isV19BottomLeft && !isOrigTopCenter) {
            System.err.println("PRECOND_FAIL: JEGN ServerConfigScreenEvents bounds bytecode mismatch (len=" + between.size() + ")");
            System.exit(RC_PRECOND_FAIL);
        }
        if (checkOnly) {
            return 1;
        }

        for (AbstractInsnNode insn : between) {
            mInit.instructions.remove(insn);
        }
        InsnList repl = new InsnList();
        repl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        repl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                "net/neoforged/neoforge/client/event/ScreenEvent$Init$Post",
                "getScreen",
                "()Lnet/minecraft/client/gui/screens/Screen;",
                false));
        repl.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/client/gui/screens/Screen", "width", "I"));
        repl.add(new IntInsnNode(Opcodes.SIPUSH, 148));
        repl.add(new InsnNode(Opcodes.ISUB));
        repl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        repl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                "net/neoforged/neoforge/client/event/ScreenEvent$Init$Post",
                "getScreen",
                "()Lnet/minecraft/client/gui/screens/Screen;",
                false));
        repl.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/client/gui/screens/Screen", "height", "I"));
        repl.add(new IntInsnNode(Opcodes.BIPUSH, 28));
        repl.add(new InsnNode(Opcodes.ISUB));
        repl.add(new IntInsnNode(Opcodes.SIPUSH, 140));
        repl.add(new IntInsnNode(Opcodes.BIPUSH, 20));
        mInit.instructions.insertBefore(boundsCall, repl);

        writeClass(inDir, outDir, rel, cn, ClassWriter.COMPUTE_MAXS);
        return 1;
    }

    // -------------------------------------------------------------------------
    // 5. FTB-Suite: MouseButton.<clinit> stale GLFW (0,1,2,3,4) -> MC 26.4 SDL3 (1,3,2,4,5)
    // -------------------------------------------------------------------------
    private static int readSmallIntConst(AbstractInsnNode insn) {
        if (insn == null) {
            return -1;
        }
        return switch (insn.getOpcode()) {
            case Opcodes.ICONST_0 -> 0;
            case Opcodes.ICONST_1 -> 1;
            case Opcodes.ICONST_2 -> 2;
            case Opcodes.ICONST_3 -> 3;
            case Opcodes.ICONST_4 -> 4;
            case Opcodes.ICONST_5 -> 5;
            default -> (insn instanceof IntInsnNode ii && ii.getOpcode() == Opcodes.BIPUSH) ? ii.operand : -1;
        };
    }

    private static AbstractInsnNode makeSmallIntConst(int val) {
        return switch (val) {
            case 0 -> new InsnNode(Opcodes.ICONST_0);
            case 1 -> new InsnNode(Opcodes.ICONST_1);
            case 2 -> new InsnNode(Opcodes.ICONST_2);
            case 3 -> new InsnNode(Opcodes.ICONST_3);
            case 4 -> new InsnNode(Opcodes.ICONST_4);
            case 5 -> new InsnNode(Opcodes.ICONST_5);
            default -> new IntInsnNode(Opcodes.BIPUSH, val);
        };
    }

    private static int patchFtbMouseButtonSdl3(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        String rel = "dev/ftb/mods/ftblibrary/client/gui/input/MouseButton.class";
        String owner = "dev/ftb/mods/ftblibrary/client/gui/input/MouseButton";
        String desc = "L" + owner + ";";
        ClassNode cn = readClass(inDir, rel, 0);
        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        if (clinit == null) {
            System.err.println("PRECOND_FAIL: FTB MouseButton missing <clinit>");
            System.exit(RC_PRECOND_FAIL);
        }

        Map<String, Integer> glfwExpected = Map.of(
                "LEFT", 0, "RIGHT", 1, "MIDDLE", 2, "BACK", 3, "NEXT", 4);
        Map<String, Integer> sdl3Target = Map.of(
                "LEFT", 1, "RIGHT", 3, "MIDDLE", 2, "BACK", 4, "NEXT", 5);

        Map<String, AbstractInsnNode> constInsns = new LinkedHashMap<>();
        Map<String, Integer> observed = new LinkedHashMap<>();
        for (AbstractInsnNode insn = clinit.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof FieldInsnNode fi
                    && fi.getOpcode() == Opcodes.PUTSTATIC
                    && fi.owner.equals(owner)
                    && fi.desc.equals(desc)
                    && sdl3Target.containsKey(fi.name)) {
                AbstractInsnNode p1 = prevReal(fi);
                AbstractInsnNode p2 = prevReal(p1);
                if (p1 instanceof MethodInsnNode mi
                        && mi.getOpcode() == Opcodes.INVOKESTATIC
                        && mi.owner.equals(owner)
                        && mi.name.equals("get")
                        && mi.desc.equals("(I)" + desc)) {
                    int val = readSmallIntConst(p2);
                    if (val >= 0) {
                        constInsns.put(fi.name, p2);
                        observed.put(fi.name, val);
                    }
                }
            }
        }

        if (observed.equals(sdl3Target)) {
            return 0;
        }
        if (!observed.equals(glfwExpected)) {
            System.err.println("PRECOND_FAIL: FTB MouseButton.<clinit> button IDs mismatch: " + observed);
            System.exit(RC_PRECOND_FAIL);
        }
        if (checkOnly) {
            return 1;
        }

        for (Map.Entry<String, Integer> entry : sdl3Target.entrySet()) {
            AbstractInsnNode oldInsn = constInsns.get(entry.getKey());
            clinit.instructions.set(oldInsn, makeSmallIntConst(entry.getValue()));
        }
        writeClass(inDir, outDir, rel, cn, 0);
        return 1;
    }
}
'''


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def find_java_tools() -> tuple[str, str]:
    java_home = os.environ.get("JAVA_HOME")
    if java_home:
        jh = pathlib.Path(java_home) / "bin"
        exe = ".exe" if os.name == "nt" else ""
        javac = jh / f"javac{exe}"
        java = jh / f"java{exe}"
        if javac.is_file() and java.is_file():
            return str(javac), str(java)
    javac = shutil.which("javac")
    java = shutil.which("java")
    if not javac or not java:
        raise RuntimeError("javac/java not found; set JAVA_HOME or PATH")
    return javac, java


def collect_asm_cp(asm_dir: pathlib.Path) -> str:
    jars = sorted(asm_dir.rglob("*.jar"))
    asm_jars = [str(p) for p in jars if "asm" in p.name.lower()]
    if not asm_jars:
        raise RuntimeError(f"No OW2 ASM jars found under {asm_dir}")
    return os.pathsep.join(asm_jars)


def compile_java_patcher(tmp_dir: pathlib.Path, asm_cp: str, javac: str) -> pathlib.Path:
    src = tmp_dir / "V20ItemFixesPatcher.java"
    src.write_text(JAVA_PATCHER_SRC, encoding="utf-8", newline="\n")
    res = subprocess.run(
        [javac, "-cp", asm_cp, "-d", str(tmp_dir), str(src)],
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        raise RuntimeError(f"javac failed:\n{res.stdout}\n{res.stderr}")
    return tmp_dir


def rewrite_jar_deterministic(jar_path: pathlib.Path, replacements: dict[str, bytes]) -> None:
    tmp_jar = jar_path.with_suffix(jar_path.suffix + ".tmp")
    with zipfile.ZipFile(jar_path, "r") as zin:
        entries: list[tuple[str, zipfile.ZipInfo, bytes]] = []
        seen: set[str] = set()
        for zi in zin.infolist():
            name = zi.filename
            if name in seen:
                continue
            seen.add(name)
            data = replacements[name] if name in replacements else zin.read(name)
            entries.append((name, zi, data))
        for name, data in replacements.items():
            if name not in seen:
                zi = zipfile.ZipInfo(name)
                zi.compress_type = zipfile.ZIP_DEFLATED
                entries.append((name, zi, data))
        entries.sort(key=lambda item: item[0])

        with zipfile.ZipFile(tmp_jar, "w") as zout:
            for name, orig_zi, data in entries:
                out_zi = zipfile.ZipInfo(name, date_time=ZIP_DT)
                is_dir = name.endswith("/")
                is_nested_jar = name.startswith("META-INF/jars/") and name.endswith(".jar")
                if is_dir or is_nested_jar or orig_zi.compress_type == zipfile.ZIP_STORED:
                    out_zi.compress_type = zipfile.ZIP_STORED
                else:
                    out_zi.compress_type = zipfile.ZIP_DEFLATED
                out_zi.external_attr = orig_zi.external_attr
                zout.writestr(out_zi, data)

    with zipfile.ZipFile(tmp_jar, "r") as zchk:
        bad = zchk.testzip()
        if bad is not None:
            tmp_jar.unlink(missing_ok=True)
            raise RuntimeError(f"ZIP integrity check failed on {jar_path}: bad entry {bad}")
    os.replace(tmp_jar, jar_path)


def run_class_target(
    target: str,
    jar_path: pathlib.Path,
    class_entries: tuple[str, ...],
    check_only: bool,
    java_exe: str,
    cp: str,
    work_dir: pathlib.Path,
) -> int:
    in_dir = work_dir / f"{target}_in"
    out_dir = work_dir / f"{target}_out"
    in_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)

    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for rel in class_entries:
            if rel not in names:
                print(f"[PRECOND_FAIL] {jar_path.name}: missing {rel}", file=sys.stderr)
                return 2
            dst = in_dir / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(zf.read(rel))

    mode = "check" if check_only else "apply"
    res = subprocess.run(
        [java_exe, "-cp", cp, "V20ItemFixesPatcher", mode, target, str(in_dir), str(out_dir)],
        capture_output=True,
        text=True,
    )
    if res.stderr:
        sys.stderr.write(res.stderr)
    if res.returncode == 2:
        return 2
    if check_only:
        return res.returncode

    if res.returncode != 0:
        print(f"[ERROR] java patcher failed for {target}: rc={res.returncode}", file=sys.stderr)
        return 2

    replacements: dict[str, bytes] = {}
    for rel in class_entries:
        patched = out_dir / rel
        if patched.is_file():
            replacements[rel] = patched.read_bytes()

    if replacements:
        rewrite_jar_deterministic(jar_path, replacements)
        print(f"[PATCHED] {jar_path.name} ({len(replacements)} class(es)) sha256={sha256_file(jar_path)}")
    else:
        print(f"[OK] {jar_path.name} already patched sha256={sha256_file(jar_path)}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="v1.0.20 Item Crash & Laptop/UI Polish Patcher (MC 26.4)")
    ap.add_argument("--asm-dir", type=pathlib.Path, required=True, help="Directory containing OW2 ASM 9.x jars")
    ap.add_argument("--arphex-jar", type=pathlib.Path, help="Path to arphex-26.4.jar")
    ap.add_argument("--ironfurnaces-jar", type=pathlib.Path, help="Path to ironfurnaces-neoforge-26.4-4.4.2.jar")
    ap.add_argument("--jei-jar", type=pathlib.Path, help="Path to JEI-Suite-26.4.jar")
    ap.add_argument("--jegn-jar", type=pathlib.Path, help="Path to jegn-1.8.5+neoforge26.4.jar")
    ap.add_argument("--ftb-jar", type=pathlib.Path, help="Path to FTB-Suite-26.4.jar")
    ap.add_argument("--check", action="store_true", help="Check only (exit 0=patched, 1=needs patch, 2=precondition mismatch)")
    args = ap.parse_args()

    targets = [
        ("arphex", args.arphex_jar, (ARPHEX_CLASS,)),
        ("ironfurnaces", args.ironfurnaces_jar, IRONFURNACES_CLASSES),
        ("jei", args.jei_jar, (JEI_TYPED_STACK_CLASS,)),
        ("jegn", args.jegn_jar, (JEGN_SCREEN_CLASS,)),
        ("ftb", args.ftb_jar, (FTB_MOUSE_BUTTON_CLASS,)),
    ]
    active = [(n, p, c) for (n, p, c) in targets if p is not None]
    if not active:
        print("No target JARs specified.", file=sys.stderr)
        return 2

    overall_rc = 0
    with tempfile.TemporaryDirectory(prefix="v20_item_fixes_") as td:
        tmp_dir = pathlib.Path(td)
        javac, java_exe = find_java_tools()
        asm_cp = collect_asm_cp(args.asm_dir)
        compile_java_patcher(tmp_dir, asm_cp, javac)
        cp = f"{tmp_dir}{os.pathsep}{asm_cp}"

        for name, jar_path, entries in active:
            if not jar_path.is_file():
                print(f"[PRECOND_FAIL] missing JAR: {jar_path}", file=sys.stderr)
                return 2
            rc = run_class_target(name, jar_path, entries, args.check, java_exe, cp, tmp_dir)
            if rc == 2:
                return 2
            if rc == 1:
                overall_rc = 1

    return overall_rc


if __name__ == "__main__":
    raise SystemExit(main())
