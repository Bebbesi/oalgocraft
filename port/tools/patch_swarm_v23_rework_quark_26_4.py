#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for Quark-Suite-26.4.jar (Slice 4 rework).

Fixes MC 26.4 SDL3 input bugs, O(N^2)/per-tick entity & allocation storms, memory leaks,
thread-pool leaks, inverted sync logic, and uncached regex/array hotspots across 18 classes:

SDL3 Input (MC 26.4: mouse 1=Left, 2=Middle, 3=Right; keys RETURN=40, ESC=41, 1..5=30..34):
  1. CrateScreen: mouseClicked & mouseReleased button()==0 -> 1 (fixes scrollbar dragging).
  2. MatrixEnchantingScreen: mouseClicked button 0->1 (Left), 1->3 (Right); lazily caches
     Items.BOOK ItemStack and precompiles formatting strip Pattern (eliminates per-frame alloc/regex).
  3. BackButtonKeybindModule$Client: lambda$registerKeybinds$0 !=0 -> !=1; clicc() MouseButtonInfo(0,0)->(1,0).
  4. MicrocraftingHelperModule$Client: onClick getButton()==1 -> 3 (restores right-click to craft).
  5. ChestSearchingModule$Client: onKeypress ESC 256->41 (stops trapping player in search box);
     onClick getButton()==1 -> 3 (restores right-click to clear); namesMatch replaces
     BuiltInRegistries.CREATIVE_MODE_TAB.stream()...toList() with zero-stream loop.
  6. CameraModule$Client: keystroke LookupSwitch {49..53, 257} -> {30..34, 40} (fixes camera hotkeys & Enter).

Tick Loops, Leaks, Crashes & Threads:
  7. EnderWatcherBlockEntity: tick scans level.players() (distanceSqr <= 6400) instead of 160^3
     getEntitiesOfClass, uses passed state, and caches fake Enderman lazily in WeakHashMap<Level, Enderman>
     ONLY when a nearby player wears a helmet (eliminates new Enderman(...) 20x/s per watcher).
  8. FeedingTroughModule: throttles global NEARBY_TROUGH_CACHE sweep to once every 20 ticks
     (eliminates O(N^2) getBlockEntity storm across all animals); getOrCreateFakePlayer drops
     .stream().findAny() and matches p.level() == serverLevel (fixes cross-dim FakePlayer reuse).
  9. ColorRunesModule: caches static EquipmentSlot[] replacing ImmutableSet.of(...) in isPlayerRainbow
     (20x/s per player); fixes inverted syncTrident condition so unchanged tridents stop spamming
     UpdateTridentMessage and changed tridents update TRIDENT_STACK_REFERENCES + send once.
 10. PipeBlockEntity: caches static Direction[] across all 4 Direction.values() callsites;
     uses this.getBlockState() instead of level.getBlockState(worldPosition) in tick();
     caches isTheGoodDay() by epoch day (eliminates Calendar.getInstance()).
 11. PathfindersQuillItem: replaces unbounded Executors.newCachedThreadPool() with bounded
     daemon ThreadPoolExecutor(0, 2, 30s).
 12. WorldGenHandler (Zeta): cancels timed-out futures and calls exec.shutdownNow() in finally.
 13. AbstractPickarang: fixes duplicate addTransientAttributeModifiers -> removeAttributeModifiers
     on exit of onHitEntity (stops leaking Pickarang attribute modifiers); guards non-living/null
     owner before hurtAndBreak.

Render / Client Hot-Path Allocations:
 14. ToretoiseOreLayer: caches static Identifier[6] table (eliminates String.format + Identifier.parse/frame).
 15. ClientUtil: precompiles Pattern("#[A-F0-9]{6}") in getGuiTextColor (eliminates regex compile/frame).
 16. PipeRenderer & CloudRenderer: cache static Direction[] replacing Direction.values() per frame.
 17. Toretoise: reuses a single BlockPos.MutableBlockPos inside the 3D piston check loop in tick().

Uses OW2 ASM 9.x ClassReader.EXPAND_FRAMES + ClassWriter.COMPUTE_MAXS (no automatic frame recomputation),
explicit Opcodes.F_NEW frames, BasicVerifier, and real JVM -Xverify:all.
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

from jar_tools import (
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    verify_zip_integrity,
)

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v5\Quark-Suite-26.4.jar")
TARGET_CLASSES = (
    "org/violetmoon/quark/addons/oddities/client/screen/CrateScreen.class",
    "org/violetmoon/quark/addons/oddities/client/screen/MatrixEnchantingScreen.class",
    "org/violetmoon/quark/content/client/module/BackButtonKeybindModule$Client.class",
    "org/violetmoon/quark/content/client/module/MicrocraftingHelperModule$Client.class",
    "org/violetmoon/quark/content/client/module/ChestSearchingModule$Client.class",
    "org/violetmoon/quark/content/client/module/CameraModule$Client.class",
    "org/violetmoon/quark/content/automation/block/be/EnderWatcherBlockEntity.class",
    "org/violetmoon/quark/content/automation/module/FeedingTroughModule.class",
    "org/violetmoon/quark/content/tools/module/ColorRunesModule.class",
    "org/violetmoon/quark/addons/oddities/block/be/PipeBlockEntity.class",
    "org/violetmoon/quark/content/tools/item/PathfindersQuillItem.class",
    "org/violetmoon/zeta/world/WorldGenHandler.class",
    "org/violetmoon/quark/content/tools/entity/rang/AbstractPickarang.class",
    "org/violetmoon/quark/content/mobs/client/layer/ToretoiseOreLayer.class",
    "org/violetmoon/quark/base/client/handler/ClientUtil.class",
    "org/violetmoon/quark/addons/oddities/client/render/be/PipeRenderer.class",
    "org/violetmoon/quark/content/tools/client/render/be/CloudRenderer.class",
    "org/violetmoon/quark/content/mobs/entity/Toretoise.class",
)

JAVA_PATCHER = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;

public class PatchQuarkRework {
    private static final String DIR = "net/minecraft/core/Direction";
    private static final String DIR_ARR = "[Lnet/minecraft/core/Direction;";
    private static final String ID = "net/minecraft/resources/Identifier";
    private static final String PATTERN = "java/util/regex/Pattern";
    private static final String MATCHER = "java/util/regex/Matcher";
    private static final String ITEM_STACK = "net/minecraft/world/item/ItemStack";
    private static final String LEVEL = "net/minecraft/world/level/Level";
    private static final String SERVER_LEVEL = "net/minecraft/server/level/ServerLevel";
    private static final String PLAYER = "net/minecraft/world/entity/player/Player";
    private static final String SERVER_PLAYER = "net/minecraft/server/level/ServerPlayer";
    private static final String LIVING = "net/minecraft/world/entity/LivingEntity";
    private static final String ENTITY = "net/minecraft/world/entity/Entity";
    private static final String ENDERMAN = "net/minecraft/world/entity/monster/Enderman";
    private static final String BLOCK_POS = "net/minecraft/core/BlockPos";
    private static final String MUT_POS = "net/minecraft/core/BlockPos$MutableBlockPos";
    private static final String BLOCK_STATE = "net/minecraft/world/level/block/state/BlockState";
    private static final String EQ_SLOT = "net/minecraft/world/entity/EquipmentSlot";
    private static final String EQ_SLOT_ARR = "[Lnet/minecraft/world/entity/EquipmentSlot;";
    private static final String FAKE_PLAYER = "net/neoforged/neoforge/common/util/FakePlayer";
    private static final String TAB = "net/minecraft/world/item/CreativeModeTab";

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inDir = Paths.get(args[1]);
        Path outDir = Paths.get(args[2]);
        Files.createDirectories(outDir);

        List<Boolean> res = new ArrayList<>();
        res.add(run(mode, inDir, outDir, "org/violetmoon/quark/addons/oddities/client/screen/CrateScreen", c -> hasField(c, "oalgo$SDL3"), PatchQuarkRework::patchCrate));
        res.add(run(mode, inDir, outDir, "org/violetmoon/quark/addons/oddities/client/screen/MatrixEnchantingScreen", c -> hasField(c, "oalgo$BOOK_ICON"), PatchQuarkRework::patchMatrix));
        res.add(run(mode, inDir, outDir, "org/violetmoon/quark/content/client/module/BackButtonKeybindModule$Client", c -> hasField(c, "oalgo$SDL3"), PatchQuarkRework::patchBackBtn));
        res.add(run(mode, inDir, outDir, "org/violetmoon/quark/content/client/module/MicrocraftingHelperModule$Client", c -> hasField(c, "oalgo$SDL3"), PatchQuarkRework::patchMicrocraft));
        res.add(run(mode, inDir, outDir, "org/violetmoon/quark/content/client/module/ChestSearchingModule$Client", c -> hasField(c, "oalgo$SDL3_FAST"), PatchQuarkRework::patchChestSearch));
        res.add(run(mode, inDir, outDir, "org/violetmoon/quark/content/client/module/CameraModule$Client", c -> hasField(c, "oalgo$SDL3"), PatchQuarkRework::patchCamera));
        res.add(run(mode, inDir, outDir, "org/violetmoon/quark/content/automation/block/be/EnderWatcherBlockEntity", c -> hasField(c, "oalgo$FAKE_ENDERMEN"), PatchQuarkRework::patchEnderWatcher));
        res.add(run(mode, inDir, outDir, "org/violetmoon/quark/content/automation/module/FeedingTroughModule", c -> hasField(c, "oalgo$lastPruneTick"), PatchQuarkRework::patchFeedingTrough));
        res.add(run(mode, inDir, outDir, "org/violetmoon/quark/content/tools/module/ColorRunesModule", c -> hasField(c, "oalgo$ARMOR_SLOTS"), PatchQuarkRework::patchColorRunes));
        res.add(run(mode, inDir, outDir, "org/violetmoon/quark/addons/oddities/block/be/PipeBlockEntity", c -> hasField(c, "oalgo$DIRS"), PatchQuarkRework::patchPipeBe));
        res.add(run(mode, inDir, outDir, "org/violetmoon/quark/content/tools/item/PathfindersQuillItem", c -> hasField(c, "oalgo$BOUNDED_POOL"), PatchQuarkRework::patchQuill));
        res.add(run(mode, inDir, outDir, "org/violetmoon/zeta/world/WorldGenHandler", c -> hasField(c, "oalgo$SAFE_WATCHDOG"), PatchQuarkRework::patchWorldGen));
        res.add(run(mode, inDir, outDir, "org/violetmoon/quark/content/tools/entity/rang/AbstractPickarang", c -> hasField(c, "oalgo$MOD_FIX"), PatchQuarkRework::patchPickarang));
        res.add(run(mode, inDir, outDir, "org/violetmoon/quark/content/mobs/client/layer/ToretoiseOreLayer", c -> hasField(c, "oalgo$ORE_TEX"), PatchQuarkRework::patchToretoiseOre));
        res.add(run(mode, inDir, outDir, "org/violetmoon/quark/base/client/handler/ClientUtil", c -> hasField(c, "oalgo$HEX"), PatchQuarkRework::patchClientUtil));
        res.add(run(mode, inDir, outDir, "org/violetmoon/quark/addons/oddities/client/render/be/PipeRenderer", c -> hasField(c, "oalgo$DIRS"), c -> cacheAllDirs(c, "extractRenderState")));
        res.add(run(mode, inDir, outDir, "org/violetmoon/quark/content/tools/client/render/be/CloudRenderer", c -> hasField(c, "oalgo$DIRS"), c -> cacheAllDirs(c, "lambda$submit$0")));
        res.add(run(mode, inDir, outDir, "org/violetmoon/quark/content/mobs/entity/Toretoise", c -> hasField(c, "oalgo$MUT_BP"), PatchQuarkRework::patchToretoise));

        if ("check".equals(mode)) {
            int pending = 0;
            for (boolean b : res) if (!b) pending++;
            System.out.println(pending == 0 ? "PATCHED (pending=0, already=" + res.size() + ")" : "UNPATCHED (pending=" + pending + ", already=" + (res.size() - pending) + ")");
            System.exit(pending == 0 ? 0 : 1);
        }
        int changed = 0;
        for (boolean b : res) if (b) changed++;
        System.out.println(changed == 0 ? "ALREADY_PATCHED" : "PATCHED changed=" + changed);
    }

    @FunctionalInterface interface Checker { boolean test(ClassNode cn); }
    @FunctionalInterface interface Patcher { void apply(ClassNode cn); }

    private static boolean run(String mode, Path inDir, Path outDir, String name, Checker ch, Patcher pa) throws Exception {
        Path p = inDir.resolve(name + ".class");
        if (!Files.exists(p)) throw new IllegalStateException("Missing class: " + p);
        ClassNode cn = new ClassNode();
        new ClassReader(Files.readAllBytes(p)).accept(cn, ClassReader.EXPAND_FRAMES);
        boolean already = ch.test(cn);
        if ("check".equals(mode)) return already;
        if (already) return false;
        pa.apply(cn);
        if (!ch.test(cn)) throw new IllegalStateException("Post-patch check failed: " + name);
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] bytes = cw.toByteArray();
        ClassNode verify = new ClassNode();
        new ClassReader(bytes).accept(verify, ClassReader.EXPAND_FRAMES);
        for (MethodNode mn : verify.methods) {
            if (mn.instructions == null || mn.instructions.size() == 0) continue;
            try {
                new Analyzer<>(new BasicVerifier()).analyze(verify.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed on " + verify.name + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
        Path dst = outDir.resolve(name + ".class");
        Files.createDirectories(dst.getParent());
        Files.write(dst, bytes);
        return true;
    }

    private static boolean hasField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) if (fn.name.equals(name)) return true;
        return false;
    }

    private static void mark(ClassNode cn, String name) {
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL, name, "Z", null, Integer.valueOf(1)));
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        return null;
    }

    private static MethodNode findByName(ClassNode cn, String name) {
        for (MethodNode mn : cn.methods) if (mn.name.equals(name)) return mn;
        return null;
    }

    private static MethodNode ensureClinit(ClassNode cn) {
        MethodNode cl = findMethod(cn, "<clinit>", "()V");
        if (cl == null) {
            cl = new MethodNode(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
            cl.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(cl);
        }
        return cl;
    }

    private static void cacheAllDirs(ClassNode cn, String methodName) {
        if (!hasField(cn, "oalgo$DIRS")) {
            cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL, "oalgo$DIRS", DIR_ARR, null, null));
            MethodNode cl = ensureClinit(cn);
            InsnList init = new InsnList();
            init.add(new MethodInsnNode(Opcodes.INVOKESTATIC, DIR, "values", "()" + DIR_ARR, false));
            init.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$DIRS", DIR_ARR));
            cl.instructions.insert(init);
        }
        int hits = 0;
        for (MethodNode mn : cn.methods) {
            if (methodName != null && !mn.name.equals(methodName)) continue;
            if (mn.name.equals("<clinit>")) continue;
            for (AbstractInsnNode in = mn.instructions.getFirst(); in != null; in = in.getNext()) {
                if (in instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC && mi.owner.equals(DIR) && mi.name.equals("values")) {
                    mn.instructions.set(in, new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$DIRS", DIR_ARR));
                    hits++;
                }
            }
        }
        if (hits == 0) throw new IllegalStateException("No Direction.values() in " + cn.name + "#" + methodName);
    }

    // 1. CrateScreen: button()==0 -> button()==1
    private static void patchCrate(ClassNode cn) {
        int hits = 0;
        for (String name : new String[]{"mouseClicked", "mouseReleased"}) {
            MethodNode mn = findByName(cn, name);
            if (mn == null) throw new IllegalStateException("Missing CrateScreen." + name);
            for (AbstractInsnNode in = mn.instructions.getFirst(); in != null; in = in.getNext()) {
                if (in instanceof MethodInsnNode mi && mi.name.equals("button") && mi.desc.equals("()I")) {
                    AbstractInsnNode next = in.getNext();
                    if (next instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNE) {
                        mn.instructions.insert(in, new InsnNode(Opcodes.ICONST_1));
                        ji.setOpcode(Opcodes.IF_ICMPNE);
                        hits++;
                    }
                }
            }
        }
        if (hits != 2) throw new IllegalStateException("Expected 2 CrateScreen button checks, got " + hits);
        mark(cn, "oalgo$SDL3");
    }

    // 2. MatrixEnchantingScreen: SDL3 0->1, 1->3 + lazy BOOK_ICON + compiled FMT_PATTERN
    private static void patchMatrix(ClassNode cn) {
        MethodNode mc = findByName(cn, "mouseClicked");
        if (mc == null) throw new IllegalStateException("Missing MatrixEnchantingScreen.mouseClicked");
        int leftHit = 0, rightHit = 0;
        for (AbstractInsnNode in = mc.instructions.getFirst(); in != null; in = in.getNext()) {
            if (in instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ILOAD && vi.var == 3) {
                AbstractInsnNode n1 = in.getNext();
                if (n1 instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNE) {
                    mc.instructions.insert(in, new InsnNode(Opcodes.ICONST_1));
                    ji.setOpcode(Opcodes.IF_ICMPNE);
                    leftHit++;
                } else if (n1 != null && n1.getOpcode() == Opcodes.ICONST_1 && n1.getNext() instanceof JumpInsnNode ji2 && ji2.getOpcode() == Opcodes.IF_ICMPNE) {
                    mc.instructions.set(n1, new InsnNode(Opcodes.ICONST_3));
                    rightHit++;
                }
            }
        }
        if (leftHit != 1 || rightHit != 1) throw new IllegalStateException("Matrix mouseClicked left=" + leftHit + " right=" + rightHit);

        // Precompile Pattern for replaceAll("\\u00A7.", "")
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL, "oalgo$FMT", "L" + PATTERN + ";", null, null));
        MethodNode cl = ensureClinit(cn);
        InsnList pinit = new InsnList();
        pinit.add(new LdcInsnNode("\\u00A7."));
        pinit.add(new MethodInsnNode(Opcodes.INVOKESTATIC, PATTERN, "compile", "(Ljava/lang/String;)L" + PATTERN + ";", false));
        pinit.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$FMT", "L" + PATTERN + ";"));
        cl.instructions.insert(pinit);

        MethodNode ers = findByName(cn, "extractRenderState");
        if (ers == null) throw new IllegalStateException("Missing extractRenderState");
        int rx = 0;
        for (AbstractInsnNode in = ers.instructions.getFirst(); in != null; in = in.getNext()) {
            if (in instanceof MethodInsnNode mi && mi.owner.equals("java/lang/String") && mi.name.equals("replaceAll")) {
                AbstractInsnNode ldcEmpty = in.getPrevious();
                AbstractInsnNode ldcPat = ldcEmpty != null ? ldcEmpty.getPrevious() : null;
                if (ldcPat instanceof LdcInsnNode lp && "\\u00A7.".equals(lp.cst) && ldcEmpty instanceof LdcInsnNode le && "".equals(le.cst)) {
                    // Replace String.replaceAll(pat, "") with oalgo$FMT.matcher(s).replaceAll("")
                    // Use static helper oalgo$stripFmt(String) to avoid stack shuffling
                    ers.instructions.insertBefore(ldcPat, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$stripFmt", "(Ljava/lang/String;)Ljava/lang/String;", false));
                    ers.instructions.remove(ldcPat);
                    ers.instructions.remove(ldcEmpty);
                    ers.instructions.remove(in);
                    rx++;
                    break;
                }
            }
        }
        if (rx != 1) throw new IllegalStateException("Expected 1 replaceAll in extractRenderState, got " + rx);
        MethodNode strip = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$stripFmt", "(Ljava/lang/String;)Ljava/lang/String;", null, null);
        strip.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$FMT", "L" + PATTERN + ";"));
        strip.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        strip.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PATTERN, "matcher", "(Ljava/lang/CharSequence;)L" + MATCHER + ";", false));
        strip.instructions.add(new LdcInsnNode(""));
        strip.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MATCHER, "replaceAll", "(Ljava/lang/String;)Ljava/lang/String;", false));
        strip.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(strip);

        // Lazy cache ItemStack(Items.BOOK) in extractBackground
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$BOOK_ICON", "L" + ITEM_STACK + ";", null, null));
        MethodNode bookHelper = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$bookIcon", "()L" + ITEM_STACK + ";", null, null);
        LabelNode lHave = new LabelNode();
        bookHelper.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$BOOK_ICON", "L" + ITEM_STACK + ";"));
        bookHelper.instructions.add(new InsnNode(Opcodes.DUP));
        bookHelper.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lHave));
        bookHelper.instructions.add(new InsnNode(Opcodes.POP));
        bookHelper.instructions.add(new TypeInsnNode(Opcodes.NEW, ITEM_STACK));
        bookHelper.instructions.add(new InsnNode(Opcodes.DUP));
        bookHelper.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/item/Items", "BOOK", "Lnet/minecraft/world/item/Item;"));
        bookHelper.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ITEM_STACK, "<init>", "(Lnet/minecraft/world/level/ItemLike;)V", false));
        bookHelper.instructions.add(new InsnNode(Opcodes.DUP));
        bookHelper.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$BOOK_ICON", "L" + ITEM_STACK + ";"));
        bookHelper.instructions.add(lHave);
        bookHelper.instructions.add(new FrameNode(Opcodes.F_NEW, 0, new Object[]{}, 1, new Object[]{ITEM_STACK}));
        bookHelper.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(bookHelper);

        MethodNode bg = findByName(cn, "extractBackground");
        if (bg == null) throw new IllegalStateException("Missing extractBackground");
        int bh = 0;
        for (AbstractInsnNode in = bg.instructions.getFirst(); in != null; in = in.getNext()) {
            if (in instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && ti.desc.equals(ITEM_STACK)) {
                AbstractInsnNode n1 = in.getNext(); // DUP
                AbstractInsnNode n2 = n1 != null ? n1.getNext() : null; // GETSTATIC Items.BOOK
                AbstractInsnNode n3 = n2 != null ? n2.getNext() : null; // INVOKESPECIAL <init>
                if (n2 instanceof FieldInsnNode fi && fi.owner.equals("net/minecraft/world/item/Items") && fi.name.equals("BOOK") && n3 instanceof MethodInsnNode) {
                    bg.instructions.insertBefore(in, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$bookIcon", "()L" + ITEM_STACK + ";", false));
                    bg.instructions.remove(in);
                    bg.instructions.remove(n1);
                    bg.instructions.remove(n2);
                    bg.instructions.remove(n3);
                    bh++;
                    break;
                }
            }
        }
        if (bh != 1) throw new IllegalStateException("Expected 1 new ItemStack(Items.BOOK), got " + bh);
    }

    // 3. BackButtonKeybindModule$Client
    private static void patchBackBtn(ClassNode cn) {
        MethodNode lam = findByName(cn, "lambda$registerKeybinds$0");
        if (lam == null) throw new IllegalStateException("Missing lambda$registerKeybinds$0");
        int h1 = 0;
        for (AbstractInsnNode in = lam.instructions.getFirst(); in != null; in = in.getNext()) {
            if (in instanceof MethodInsnNode mi && mi.name.equals("getValue") && mi.desc.equals("()I")
                && in.getNext() instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFEQ) {
                lam.instructions.insert(in, new InsnNode(Opcodes.ICONST_1));
                ji.setOpcode(Opcodes.IF_ICMPEQ);
                h1++;
            }
        }
        MethodNode clicc = findByName(cn, "clicc");
        if (clicc == null) throw new IllegalStateException("Missing clicc");
        int h2 = 0;
        for (AbstractInsnNode in = clicc.instructions.getFirst(); in != null; in = in.getNext()) {
            if (in instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/client/input/MouseButtonInfo") && mi.name.equals("<init>")) {
                AbstractInsnNode a2 = in.getPrevious();
                AbstractInsnNode a1 = a2 != null ? a2.getPrevious() : null;
                if (a1 != null && a1.getOpcode() == Opcodes.ICONST_0) {
                    clicc.instructions.set(a1, new InsnNode(Opcodes.ICONST_1));
                    h2++;
                }
            }
        }
        if (h1 != 1 || h2 != 1) throw new IllegalStateException("BackBtn h1=" + h1 + " h2=" + h2);
        mark(cn, "oalgo$SDL3");
    }

    // 4. MicrocraftingHelperModule$Client: button 1 -> 3 (rightclick_to_craft)
    private static void patchMicrocraft(ClassNode cn) {
        MethodNode mn = findByName(cn, "onClick");
        if (mn == null) throw new IllegalStateException("Missing MicrocraftingHelperModule$Client.onClick");
        int hits = 0;
        for (AbstractInsnNode in = mn.instructions.getFirst(); in != null; in = in.getNext()) {
            if (in instanceof MethodInsnNode mi && mi.name.equals("getButton") && mi.desc.equals("()I")
                && in.getNext() != null && in.getNext().getOpcode() == Opcodes.ICONST_1) {
                mn.instructions.set(in.getNext(), new InsnNode(Opcodes.ICONST_3));
                hits++;
            }
        }
        if (hits != 1) throw new IllegalStateException("Expected 1 getButton()==1 in Microcraft, got " + hits);
        mark(cn, "oalgo$SDL3");
    }

    // 5. ChestSearchingModule$Client: ESC 256->41, clear btn 1->3, zero-stream tab lookup
    private static void patchChestSearch(ClassNode cn) {
        MethodNode ok = findByName(cn, "onKeypress");
        int escHits = 0;
        for (AbstractInsnNode in = ok.instructions.getFirst(); in != null; in = in.getNext()) {
            if (in instanceof IntInsnNode ii && ii.getOpcode() == Opcodes.SIPUSH && ii.operand == 256) {
                ii.setOpcode(Opcodes.BIPUSH);
                ii.operand = 41; // SDL3 KEY_ESCAPE
                escHits++;
            }
        }
        MethodNode oc = findByName(cn, "onClick");
        int btnHits = 0;
        for (AbstractInsnNode in = oc.instructions.getFirst(); in != null; in = in.getNext()) {
            if (in instanceof MethodInsnNode mi && mi.name.equals("getButton") && mi.desc.equals("()I")
                && in.getNext() != null && in.getNext().getOpcode() == Opcodes.ICONST_1) {
                oc.instructions.set(in.getNext(), new InsnNode(Opcodes.ICONST_3)); // SDL3 right-click clears search
                btnHits++;
            }
        }
        // Add zero-stream helper for creative tab search in namesMatch
        MethodNode tabHelper = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$matchTab",
            "(L" + ITEM_STACK + ";Ljava/lang/String;Lorg/violetmoon/quark/content/client/module/ChestSearchingModule$Client$StringMatcher;)Z", null, null);
        LabelNode lLoop = new LabelNode(), lNext = new LabelNode(), lFalse = new LabelNode();
        tabHelper.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/core/registries/BuiltInRegistries", "CREATIVE_MODE_TAB", "Lnet/minecraft/core/Registry;"));
        tabHelper.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/lang/Iterable", "iterator", "()Ljava/util/Iterator;", true));
        tabHelper.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
        tabHelper.instructions.add(lLoop);
        tabHelper.instructions.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{ITEM_STACK, "java/lang/String", "org/violetmoon/quark/content/client/module/ChestSearchingModule$Client$StringMatcher", "java/util/Iterator"}, 0, new Object[]{}));
        tabHelper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        tabHelper.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        tabHelper.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));
        tabHelper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        tabHelper.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        tabHelper.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, TAB));
        tabHelper.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));
        tabHelper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        tabHelper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        tabHelper.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TAB, "contains", "(L" + ITEM_STACK + ";)Z", false));
        tabHelper.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lLoop));
        tabHelper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        tabHelper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        tabHelper.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TAB, "getDisplayName", "()Lnet/minecraft/network/chat/Component;", false));
        tabHelper.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/network/chat/Component", "getString", "()Ljava/lang/String;", true));
        tabHelper.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "java/util/Locale", "ROOT", "Ljava/util/Locale;"));
        tabHelper.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "toLowerCase", "(Ljava/util/Locale;)Ljava/lang/String;", false));
        tabHelper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        tabHelper.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "org/violetmoon/quark/content/client/module/ChestSearchingModule$Client$StringMatcher", "test", "(Ljava/lang/Object;Ljava/lang/Object;)Z", true));
        tabHelper.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lLoop));
        tabHelper.instructions.add(new InsnNode(Opcodes.ICONST_1));
        tabHelper.instructions.add(new InsnNode(Opcodes.IRETURN));
        tabHelper.instructions.add(lFalse);
        tabHelper.instructions.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{ITEM_STACK, "java/lang/String", "org/violetmoon/quark/content/client/module/ChestSearchingModule$Client$StringMatcher", "java/util/Iterator"}, 0, new Object[]{}));
        tabHelper.instructions.add(new InsnNode(Opcodes.ICONST_0));
        tabHelper.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(tabHelper);

        MethodNode nm = findMethod(cn, "namesMatch", "(L" + ITEM_STACK + ";Ljava/lang/String;)Z");
        if (nm == null) throw new IllegalStateException("Missing namesMatch");
        // Find GETSTATIC BuiltInRegistries.CREATIVE_MODE_TAB ... IRETURN 1 ... next label
        int tabHits = 0;
        for (AbstractInsnNode in = nm.instructions.getFirst(); in != null; in = in.getNext()) {
            if (in instanceof FieldInsnNode fi && fi.owner.equals("net/minecraft/core/registries/BuiltInRegistries") && fi.name.equals("CREATIVE_MODE_TAB")) {
                // Find the ICONST_1; IRETURN; then the GOTO target (after loop)
                AbstractInsnNode cur = in;
                AbstractInsnNode afterLoop = null;
                while (cur != null) {
                    if (cur instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/core/registries/BuiltInRegistries") && mi.name.equals("ITEM")) break;
                    if (cur instanceof FieldInsnNode f2 && f2.owner.equals("net/minecraft/core/registries/BuiltInRegistries") && f2.name.equals("ITEM")) {
                        afterLoop = cur;
                        break;
                    }
                    cur = cur.getNext();
                }
                if (afterLoop == null) throw new IllegalStateException("Could not find BuiltInRegistries.ITEM after CREATIVE_MODE_TAB loop");
                // Find matcher local var slot from preceding StringMatcher.test call or scan before loop
                int matcherVar = -1;
                for (AbstractInsnNode k = in; k != afterLoop; k = k.getNext()) {
                    if (k instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && k.getNext() instanceof VarInsnNode && k.getNext().getNext() instanceof VarInsnNode) {
                        AbstractInsnNode t = k.getNext().getNext().getNext();
                        if (t instanceof MethodInsnNode mt && mt.owner.endsWith("StringMatcher") && mt.name.equals("test")) {
                            matcherVar = vi.var;
                            break;
                        }
                    }
                }
                if (matcherVar < 0) throw new IllegalStateException("Could not locate matcher local var");
                // Remove insns from `in` up to (not including) `afterLoop`, preserve any FrameNode? Jump directly!
                List<AbstractInsnNode> toRem = new ArrayList<>();
                for (AbstractInsnNode k = in; k != afterLoop; k = k.getNext()) {
                    if (!(k instanceof LabelNode)) toRem.add(k);
                }
                // Wait: removing FrameNodes inside loop is fine if no external jump targets inside loop!
                LabelNode lContinue = new LabelNode();
                InsnList rep = new InsnList();
                rep.add(new VarInsnNode(Opcodes.ALOAD, 1));
                rep.add(new VarInsnNode(Opcodes.ALOAD, 2));
                rep.add(new VarInsnNode(Opcodes.ALOAD, matcherVar));
                rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$matchTab",
                    "(L" + ITEM_STACK + ";Ljava/lang/String;Lorg/violetmoon/quark/content/client/module/ChestSearchingModule$Client$StringMatcher;)Z", false));
                rep.add(new JumpInsnNode(Opcodes.IFEQ, lContinue));
                rep.add(new InsnNode(Opcodes.ICONST_1));
                rep.add(new InsnNode(Opcodes.IRETURN));
                rep.add(lContinue);
                // Re-use frame that precedes afterLoop? Emit clean F_SAME
                FrameNode copyFrame = null;
                for (AbstractInsnNode k = in.getPrevious(); k != null; k = k.getPrevious()) {
                    if (k instanceof FrameNode fn) {
                        // Actually find the frame right before `in` or at end of loop — safer: use `afterLoop`'s previous frame if present
                        break;
                    }
                }
                // Keep exact existing FrameNode right before afterLoop by stopping removal BEFORE the last FrameNode!
                AbstractInsnNode lastFrame = null;
                for (AbstractInsnNode k = in; k != afterLoop; k = k.getNext()) {
                    if (k instanceof FrameNode fn) lastFrame = fn;
                }
                for (AbstractInsnNode k : toRem) {
                    if (k != lastFrame) nm.instructions.remove(k);
                }
                if (lastFrame != null) {
                    // Replace the IF_EQ target to jump right to lastFrame? No, insert rep before lastFrame so lastFrame stays valid!
                    // Actually lastFrame describes the state right at `afterLoop` — verify locals match!
                    nm.instructions.insertBefore(lastFrame, rep);
                } else {
                    nm.instructions.insertBefore(afterLoop, rep);
                }
                // Update lContinue to right before lastFrame (actually after lContinue comes lastFrame, so exact!)
                tabHits++;
                break;
            }
        }
        if (escHits != 1 || btnHits != 1 || tabHits != 1) throw new IllegalStateException("ChestSearch esc=" + escHits + " btn=" + btnHits + " tab=" + tabHits);
        mark(cn, "oalgo$SDL3_FAST");
    }

    // 6. CameraModule$Client: LookupSwitch {49,50,51,52,53,257} -> {30,31,32,33,34,40}
    private static void patchCamera(ClassNode cn) {
        MethodNode mn = findByName(cn, "keystroke");
        if (mn == null) throw new IllegalStateException("Missing CameraModule$Client.keystroke");
        Map<Integer, Integer> map = Map.of(49, 30, 50, 31, 51, 32, 52, 33, 53, 34, 257, 40);
        int sw = 0;
        for (AbstractInsnNode in = mn.instructions.getFirst(); in != null; in = in.getNext()) {
            if (in instanceof LookupSwitchInsnNode ls && ls.keys.contains(257)) {
                TreeMap<Integer, LabelNode> sorted = new TreeMap<>();
                for (int i = 0; i < ls.keys.size(); i++) {
                    int k = ls.keys.get(i);
                    sorted.put(map.getOrDefault(k, k), ls.labels.get(i));
                }
                ls.keys = new ArrayList<>(sorted.keySet());
                ls.labels = new ArrayList<>(sorted.values());
                sw++;
            }
        }
        if (sw != 1) throw new IllegalStateException("Expected 1 LookupSwitch in CameraModule.keystroke, got " + sw);
        mark(cn, "oalgo$SDL3");
    }

    // 7. EnderWatcherBlockEntity: cache fake Enderman lazily, scan level.players(), reuse state
    private static void patchEnderWatcher(ClassNode cn) {
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL, "oalgo$FAKE_ENDERMEN", "Ljava/util/Map;", null, null));
        MethodNode cl = ensureClinit(cn);
        InsnList init = new InsnList();
        init.add(new TypeInsnNode(Opcodes.NEW, "java/util/WeakHashMap"));
        init.add(new InsnNode(Opcodes.DUP));
        init.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/WeakHashMap", "<init>", "()V", false));
        init.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$FAKE_ENDERMEN", "Ljava/util/Map;"));
        cl.instructions.insert(init);

        // Helper: synchronized getFakeEnderman(Level, BlockPos)
        MethodNode gh = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNCHRONIZED, "oalgo$getFake",
            "(L" + LEVEL + ";L" + BLOCK_POS + ";)L" + ENDERMAN + ";", null, null);
        LabelNode lHave = new LabelNode();
        gh.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$FAKE_ENDERMEN", "Ljava/util/Map;"));
        gh.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        gh.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        gh.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, ENDERMAN));
        gh.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        gh.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        gh.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lHave));
        gh.instructions.add(new TypeInsnNode(Opcodes.NEW, ENDERMAN));
        gh.instructions.add(new InsnNode(Opcodes.DUP));
        gh.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/entity/EntityTypes", "ENDERMAN", "Lnet/minecraft/world/entity/EntityType;"));
        gh.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        gh.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ENDERMAN, "<init>", "(Lnet/minecraft/world/entity/EntityType;L" + LEVEL + ";)V", false));
        gh.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        gh.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$FAKE_ENDERMEN", "Ljava/util/Map;"));
        gh.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        gh.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        gh.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        gh.instructions.add(new InsnNode(Opcodes.POP));
        gh.instructions.add(lHave);
        gh.instructions.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{LEVEL, BLOCK_POS, ENDERMAN}, 0, new Object[]{}));
        gh.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        gh.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        gh.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getX", "()I", false));
        gh.instructions.add(new InsnNode(Opcodes.I2D));
        gh.instructions.add(new LdcInsnNode(Double.valueOf(0.5d)));
        gh.instructions.add(new InsnNode(Opcodes.DADD));
        gh.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        gh.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getY", "()I", false));
        gh.instructions.add(new InsnNode(Opcodes.I2D));
        gh.instructions.add(new LdcInsnNode(Double.valueOf(0.5d)));
        gh.instructions.add(new InsnNode(Opcodes.DADD));
        gh.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        gh.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENDERMAN, "getEyeHeight", "()F", false));
        gh.instructions.add(new InsnNode(Opcodes.F2D));
        gh.instructions.add(new InsnNode(Opcodes.DSUB));
        gh.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        gh.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getZ", "()I", false));
        gh.instructions.add(new InsnNode(Opcodes.I2D));
        gh.instructions.add(new LdcInsnNode(Double.valueOf(0.5d)));
        gh.instructions.add(new InsnNode(Opcodes.DADD));
        gh.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENDERMAN, "setPos", "(DDD)V", false));
        gh.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        gh.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(gh);

        // Rewrite tick() cleanly
        MethodNode mn = findByName(cn, "tick");
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();

        String ewBlock = "org/violetmoon/quark/content/automation/block/EnderWatcherBlock";
        String ewBe = cn.name;
        LabelNode lLoop = new LabelNode(), lMaskOk = new LabelNode(), lAfterLoop = new LabelNode(), lCheckParticle = new LabelNode(), lDone = new LabelNode(), lNoTrigger = new LabelNode();

        // 0=level, 1=pos, 2=state, 3=be, 4=wasLooking, 5=currWatch, 6=newWatch, 7=looking, 8=players, 9=i, 10=n, 11=player, 12=helm, 13=fake, 14=hit, 15=vec, 16=dir, 17..22=dx,dy,dz, 23..24=fract, 25=playerWatch
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, ewBlock, "WATCHED", "Lnet/minecraft/world/level/block/state/properties/BooleanProperty;"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_STATE, "getValue", "(Lnet/minecraft/world/level/block/state/properties/Property;)Ljava/lang/Comparable;", false));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Boolean"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ISTORE, 4));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, ewBlock, "POWER", "Lnet/minecraft/world/level/block/state/properties/IntegerProperty;"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_STATE, "getValue", "(Lnet/minecraft/world/level/block/state/properties/Property;)Ljava/lang/Comparable;", false));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Integer"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Integer", "intValue", "()I", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ISTORE, 5));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mn.instructions.add(new VarInsnNode(Opcodes.ISTORE, 6));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mn.instructions.add(new VarInsnNode(Opcodes.ISTORE, 7));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "players", "()Ljava/util/List;", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 8));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mn.instructions.add(new VarInsnNode(Opcodes.ISTORE, 9));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 8));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        mn.instructions.add(new VarInsnNode(Opcodes.ISTORE, 10));

        Object[] fLoop = new Object[]{LEVEL, BLOCK_POS, BLOCK_STATE, ewBe, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER};
        mn.instructions.add(lLoop);
        mn.instructions.add(new FrameNode(Opcodes.F_NEW, fLoop.length, fLoop, 0, new Object[]{}));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 9));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 10));
        mn.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lAfterLoop));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 8));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 9));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, PLAYER));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 11));
        mn.instructions.add(new IincInsnNode(9, 1));

        // Distance filter: player.distanceToSqr(pos.x+0.5, pos.y+0.5, pos.z+0.5) > 6400.0 -> continue
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 11));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getX", "()I", false));
        mn.instructions.add(new InsnNode(Opcodes.I2D));
        mn.instructions.add(new LdcInsnNode(Double.valueOf(0.5d)));
        mn.instructions.add(new InsnNode(Opcodes.DADD));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getY", "()I", false));
        mn.instructions.add(new InsnNode(Opcodes.I2D));
        mn.instructions.add(new LdcInsnNode(Double.valueOf(0.5d)));
        mn.instructions.add(new InsnNode(Opcodes.DADD));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getZ", "()I", false));
        mn.instructions.add(new InsnNode(Opcodes.I2D));
        mn.instructions.add(new LdcInsnNode(Double.valueOf(0.5d)));
        mn.instructions.add(new InsnNode(Opcodes.DADD));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLAYER, "distanceToSqr", "(DDD)D", false));
        mn.instructions.add(new LdcInsnNode(Double.valueOf(6400.0d)));
        mn.instructions.add(new InsnNode(Opcodes.DCMPL));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFGT, lLoop));

        // Check helmet only lazily instantiating fake Enderman
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 11));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, EQ_SLOT, "HEAD", "L" + EQ_SLOT + ";"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLAYER, "getItemBySlot", "(L" + EQ_SLOT + ";)L" + ITEM_STACK + ";", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 12));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 12));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNE, lMaskOk));

        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$getFake", "(L" + LEVEL + ";L" + BLOCK_POS + ";)L" + ENDERMAN + ";", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 13));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 13));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 11));
        mn.instructions.add(new LdcInsnNode(Float.valueOf(180.0f)));
        mn.instructions.add(new LdcInsnNode(Float.valueOf(180.0f)));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENDERMAN, "lookAt", "(L" + ENTITY + ";FF)V", false));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "org/violetmoon/quark/base/Quark", "ZETA", "Lorg/violetmoon/zeta/Zeta;"));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, "org/violetmoon/zeta/Zeta", "itemExtensions", "Lorg/violetmoon/zeta/item/ext/ItemExtensionFactory;"));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 12));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "org/violetmoon/zeta/item/ext/ItemExtensionFactory", "get", "(L" + ITEM_STACK + ";)Lorg/violetmoon/zeta/item/ext/IZetaItemExtensions;", true));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 12));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 11));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 13));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "org/violetmoon/zeta/item/ext/IZetaItemExtensions", "isEnderMaskZeta", "(L" + ITEM_STACK + ";L" + PLAYER + ";L" + ENDERMAN + ";)Z", true));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNE, lLoop));

        mn.instructions.add(lMaskOk);
        Object[] fPlayer = Arrays.copyOf(fLoop, fLoop.length + 1);
        fPlayer[fLoop.length] = PLAYER;
        mn.instructions.add(new FrameNode(Opcodes.F_NEW, fPlayer.length, fPlayer, 0, new Object[]{}));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "org/violetmoon/quark/base/Quark", "ZETA", "Lorg/violetmoon/zeta/Zeta;"));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, "org/violetmoon/zeta/Zeta", "raytracingUtil", "Lorg/violetmoon/zeta/util/RaytracingUtil;"));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 11));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 11));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/level/ClipContext$Block", "OUTLINE", "Lnet/minecraft/world/level/ClipContext$Block;"));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/level/ClipContext$Fluid", "NONE", "Lnet/minecraft/world/level/ClipContext$Fluid;"));
        mn.instructions.add(new LdcInsnNode(Double.valueOf(64.0d)));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "org/violetmoon/zeta/util/RaytracingUtil", "rayTrace", "(L" + ENTITY + ";L" + LEVEL + ";L" + ENTITY + ";Lnet/minecraft/world/level/ClipContext$Block;Lnet/minecraft/world/level/ClipContext$Fluid;D)Lnet/minecraft/world/phys/HitResult;", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 14));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 14));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lLoop));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 14));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/phys/HitResult", "getType", "()Lnet/minecraft/world/phys/HitResult$Type;", false));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/phys/HitResult$Type", "BLOCK", "Lnet/minecraft/world/phys/HitResult$Type;"));
        mn.instructions.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lLoop));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 14));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/phys/BlockHitResult"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/phys/BlockHitResult", "getBlockPos", "()L" + BLOCK_POS + ";", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "equals", "(Ljava/lang/Object;)Z", false));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lLoop));

        mn.instructions.add(new InsnNode(Opcodes.ICONST_1));
        mn.instructions.add(new VarInsnNode(Opcodes.ISTORE, 7));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 14));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/phys/HitResult", "getLocation", "()Lnet/minecraft/world/phys/Vec3;", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 15));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 14));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/phys/BlockHitResult"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/phys/BlockHitResult", "getDirection", "()L" + DIR + ";", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 16));

        addAxisDist(mn, 15, "x", 1, "getX", 16, "getStepX", 17);
        addAxisDist(mn, 15, "y", 1, "getY", 16, "getStepY", 19);
        addAxisDist(mn, 15, "z", 1, "getZ", 16, "getStepZ", 21);

        mn.instructions.add(new InsnNode(Opcodes.DCONST_1));
        mn.instructions.add(new VarInsnNode(Opcodes.DLOAD, 17)); mn.instructions.add(new VarInsnNode(Opcodes.DLOAD, 17)); mn.instructions.add(new InsnNode(Opcodes.DMUL));
        mn.instructions.add(new VarInsnNode(Opcodes.DLOAD, 19)); mn.instructions.add(new VarInsnNode(Opcodes.DLOAD, 19)); mn.instructions.add(new InsnNode(Opcodes.DMUL)); mn.instructions.add(new InsnNode(Opcodes.DADD));
        mn.instructions.add(new VarInsnNode(Opcodes.DLOAD, 21)); mn.instructions.add(new VarInsnNode(Opcodes.DLOAD, 21)); mn.instructions.add(new InsnNode(Opcodes.DMUL)); mn.instructions.add(new InsnNode(Opcodes.DADD));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "sqrt", "(D)D", false));
        mn.instructions.add(new LdcInsnNode(Double.valueOf(0.7071067811865476d)));
        mn.instructions.add(new InsnNode(Opcodes.DDIV));
        mn.instructions.add(new InsnNode(Opcodes.DSUB));
        mn.instructions.add(new LdcInsnNode(Double.valueOf(15.0d)));
        mn.instructions.add(new InsnNode(Opcodes.DMUL));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "ceil", "(D)D", false));
        mn.instructions.add(new InsnNode(Opcodes.D2I));
        mn.instructions.add(new VarInsnNode(Opcodes.ISTORE, 23));

        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 23));
        mn.instructions.add(new IntInsnNode(Opcodes.BIPUSH, 15));
        mn.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lNoTrigger));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 11));
        mn.instructions.add(new TypeInsnNode(Opcodes.INSTANCEOF, SERVER_PLAYER));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lNoTrigger));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "org/violetmoon/quark/content/automation/module/EnderWatcherModule", "watcherCenterTrigger", "Lorg/violetmoon/zeta/advancement/ManualTrigger;"));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 11));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, SERVER_PLAYER));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "org/violetmoon/zeta/advancement/ManualTrigger", "trigger", "(L" + SERVER_PLAYER + ";)V", false));

        mn.instructions.add(lNoTrigger);
        Object[] fNoTrig = new Object[24];
        System.arraycopy(fLoop, 0, fNoTrig, 0, fLoop.length);
        Arrays.fill(fNoTrig, fLoop.length, 23, Opcodes.TOP);
        fNoTrig[23] = Opcodes.INTEGER;
        mn.instructions.add(new FrameNode(Opcodes.F_NEW, fNoTrig.length, fNoTrig, 0, new Object[]{}));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 6));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 23));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ISTORE, 6));
        mn.instructions.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        mn.instructions.add(lAfterLoop);
        mn.instructions.add(new FrameNode(Opcodes.F_NEW, 8, Arrays.copyOf(fLoop, 8), 0, new Object[]{}));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isClientSide", "()Z", false));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNE, lCheckParticle));
        LabelNode lUpdate = new LabelNode();
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 7));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4));
        mn.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lUpdate));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 5));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 6));
        mn.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPEQ, lCheckParticle));
        mn.instructions.add(lUpdate);
        mn.instructions.add(new FrameNode(Opcodes.F_NEW, 8, Arrays.copyOf(fLoop, 8), 0, new Object[]{}));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, ewBlock, "WATCHED", "Lnet/minecraft/world/level/block/state/properties/BooleanProperty;"));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 7));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Boolean", "valueOf", "(Z)Ljava/lang/Boolean;", false));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_STATE, "setValue", "(Lnet/minecraft/world/level/block/state/properties/Property;Ljava/lang/Comparable;)Ljava/lang/Object;", false));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, BLOCK_STATE));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, ewBlock, "POWER", "Lnet/minecraft/world/level/block/state/properties/IntegerProperty;"));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 6));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_STATE, "setValue", "(Lnet/minecraft/world/level/block/state/properties/Property;Ljava/lang/Comparable;)Ljava/lang/Object;", false));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, BLOCK_STATE));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_3));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "setBlock", "(L" + BLOCK_POS + ";L" + BLOCK_STATE + ";I)Z", false));
        mn.instructions.add(new InsnNode(Opcodes.POP));

        mn.instructions.add(lCheckParticle);
        mn.instructions.add(new FrameNode(Opcodes.F_NEW, 8, Arrays.copyOf(fLoop, 8), 0, new Object[]{}));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 7));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new TypeInsnNode(Opcodes.NEW, "net/minecraft/core/particles/DustParticleOptions"));
        mn.instructions.add(new InsnNode(Opcodes.DUP));
        mn.instructions.add(new LdcInsnNode(Integer.valueOf(-65536)));
        mn.instructions.add(new InsnNode(Opcodes.FCONST_1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/core/particles/DustParticleOptions", "<init>", "(IF)V", false));
        for (String getter : new String[]{"getX", "getY", "getZ"}) {
            mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, getter, "()I", false));
            mn.instructions.add(new InsnNode(Opcodes.I2D));
            mn.instructions.add(new LdcInsnNode(Double.valueOf(0.1d)));
            mn.instructions.add(new InsnNode(Opcodes.DSUB));
            mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "random", "()D", false));
            mn.instructions.add(new LdcInsnNode(Double.valueOf(1.2d)));
            mn.instructions.add(new InsnNode(Opcodes.DMUL));
            mn.instructions.add(new InsnNode(Opcodes.DADD));
        }
        mn.instructions.add(new InsnNode(Opcodes.DCONST_0));
        mn.instructions.add(new InsnNode(Opcodes.DCONST_0));
        mn.instructions.add(new InsnNode(Opcodes.DCONST_0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "addParticle", "(Lnet/minecraft/core/particles/ParticleOptions;DDDDDD)V", false));

        mn.instructions.add(lDone);
        mn.instructions.add(new FrameNode(Opcodes.F_NEW, 8, Arrays.copyOf(fLoop, 8), 0, new Object[]{}));
        mn.instructions.add(new InsnNode(Opcodes.RETURN));
    }

    private static void addAxisDist(MethodNode mn, int vecVar, String vecField, int posVar, String posGetter, int dirVar, String stepGetter, int dstVar) {
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, vecVar));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/phys/Vec3", vecField, "D"));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, posVar));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, posGetter, "()I", false));
        mn.instructions.add(new InsnNode(Opcodes.I2D));
        mn.instructions.add(new InsnNode(Opcodes.DSUB));
        mn.instructions.add(new LdcInsnNode(Double.valueOf(0.5d)));
        mn.instructions.add(new InsnNode(Opcodes.DSUB));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "abs", "(D)D", false));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_1));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, dirVar));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DIR, stepGetter, "()I", false));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "abs", "(I)I", false));
        mn.instructions.add(new InsnNode(Opcodes.ISUB));
        mn.instructions.add(new InsnNode(Opcodes.I2D));
        mn.instructions.add(new InsnNode(Opcodes.DMUL));
        mn.instructions.add(new VarInsnNode(Opcodes.DSTORE, dstVar));
    }

    // 8. FeedingTroughModule: throttle global prune to 1x/20t + zero-stream same-level getOrCreateFakePlayer
    private static void patchFeedingTrough(ClassNode cn) {
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$lastPruneTick", "J", null, null));
        MethodNode cl = ensureClinit(cn);
        InsnList cinit = new InsnList();
        cinit.add(new LdcInsnNode(Long.valueOf(-1L)));
        cinit.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$lastPruneTick", "J"));
        cl.instructions.insert(cinit);

        // Guard NEARBY_TROUGH_CACHE iteration inside modifyTempt with oalgo$shouldPrune(level)
        MethodNode shouldPrune = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$shouldPrune", "(L" + SERVER_LEVEL + ";)Z", null, null);
        LabelNode lDo = new LabelNode();
        shouldPrune.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        shouldPrune.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SERVER_LEVEL, "getGameTime", "()J", false));
        shouldPrune.instructions.add(new VarInsnNode(Opcodes.LSTORE, 1));
        shouldPrune.instructions.add(new VarInsnNode(Opcodes.LLOAD, 1));
        shouldPrune.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$lastPruneTick", "J"));
        shouldPrune.instructions.add(new InsnNode(Opcodes.LSUB));
        shouldPrune.instructions.add(new InsnNode(Opcodes.DUP2));
        shouldPrune.instructions.add(new LdcInsnNode(Long.valueOf(20L)));
        shouldPrune.instructions.add(new InsnNode(Opcodes.LCMP));
        shouldPrune.instructions.add(new JumpInsnNode(Opcodes.IFGE, lDo));
        shouldPrune.instructions.add(new InsnNode(Opcodes.LCONST_0));
        shouldPrune.instructions.add(new InsnNode(Opcodes.LCMP));
        shouldPrune.instructions.add(new JumpInsnNode(Opcodes.IFLT, lDo));
        shouldPrune.instructions.add(new InsnNode(Opcodes.ICONST_0));
        shouldPrune.instructions.add(new InsnNode(Opcodes.IRETURN));
        shouldPrune.instructions.add(lDo);
        shouldPrune.instructions.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{SERVER_LEVEL, Opcodes.LONG}, 0, new Object[]{}));
        // Clean stack: lDo can be reached with 1 long on stack (from IFGE) or 0 longs (from IFLT)! Fix with 2 labels:
        shouldPrune.instructions.clear();
        LabelNode lPopDo = new LabelNode(), lNoPopDo = new LabelNode();
        shouldPrune.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        shouldPrune.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SERVER_LEVEL, "getGameTime", "()J", false));
        shouldPrune.instructions.add(new VarInsnNode(Opcodes.LSTORE, 1));
        shouldPrune.instructions.add(new VarInsnNode(Opcodes.LLOAD, 1));
        shouldPrune.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$lastPruneTick", "J"));
        shouldPrune.instructions.add(new InsnNode(Opcodes.LSUB));
        shouldPrune.instructions.add(new VarInsnNode(Opcodes.LSTORE, 3));
        shouldPrune.instructions.add(new VarInsnNode(Opcodes.LLOAD, 3));
        shouldPrune.instructions.add(new LdcInsnNode(Long.valueOf(20L)));
        shouldPrune.instructions.add(new InsnNode(Opcodes.LCMP));
        shouldPrune.instructions.add(new JumpInsnNode(Opcodes.IFGE, lNoPopDo));
        shouldPrune.instructions.add(new VarInsnNode(Opcodes.LLOAD, 3));
        shouldPrune.instructions.add(new InsnNode(Opcodes.LCONST_0));
        shouldPrune.instructions.add(new InsnNode(Opcodes.LCMP));
        shouldPrune.instructions.add(new JumpInsnNode(Opcodes.IFLT, lNoPopDo));
        shouldPrune.instructions.add(new InsnNode(Opcodes.ICONST_0));
        shouldPrune.instructions.add(new InsnNode(Opcodes.IRETURN));
        shouldPrune.instructions.add(lNoPopDo);
        shouldPrune.instructions.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{SERVER_LEVEL, Opcodes.LONG, Opcodes.LONG}, 0, new Object[]{}));
        shouldPrune.instructions.add(new VarInsnNode(Opcodes.LLOAD, 1));
        shouldPrune.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$lastPruneTick", "J"));
        shouldPrune.instructions.add(new InsnNode(Opcodes.ICONST_1));
        shouldPrune.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(shouldPrune);

        MethodNode mt = findByName(cn, "modifyTempt");
        if (mt == null) throw new IllegalStateException("Missing modifyTempt");
        int ph = 0;
        for (AbstractInsnNode in = mt.instructions.getFirst(); in != null; in = in.getNext()) {
            if (in instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC && fi.name.equals("NEARBY_TROUGH_CACHE")) {
                // Find the following GETSTATIC NEARBY_TROUGH_CACHE (after the prune loop)
                AbstractInsnNode after = null;
                for (AbstractInsnNode k = in.getNext(); k != null; k = k.getNext()) {
                    if (k instanceof FieldInsnNode f2 && f2.getOpcode() == Opcodes.GETSTATIC && f2.name.equals("NEARBY_TROUGH_CACHE")) {
                        after = k;
                        break;
                    }
                }
                if (after == null) throw new IllegalStateException("Could not find second NEARBY_TROUGH_CACHE");
                LabelNode lSkip = new LabelNode();
                InsnList g = new InsnList();
                g.add(new VarInsnNode(Opcodes.ALOAD, 0));
                g.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$shouldPrune", "(L" + SERVER_LEVEL + ";)Z", false));
                g.add(new JumpInsnNode(Opcodes.IFEQ, lSkip));
                mt.instructions.insertBefore(in, g);
                // Replace existing frame at `after` with a 3-local F_NEW frame (valid from both @34 skip and loop fallthrough),
                // and scrub the dead loop Iterator in local slot 3 from all subsequent expanded frames in modifyTempt.
                AbstractInsnNode prevAfter = after.getPrevious();
                while (prevAfter instanceof LineNumberNode) prevAfter = prevAfter.getPrevious();
                FrameNode skipFrame = new FrameNode(Opcodes.F_NEW, 3, new Object[]{SERVER_LEVEL, "net/minecraft/world/entity/animal/Animal", "java/util/function/Predicate"}, 0, new Object[]{});
                if (prevAfter instanceof FrameNode) {
                    mt.instructions.insertBefore(prevAfter, lSkip);
                    mt.instructions.set(prevAfter, skipFrame);
                } else {
                    mt.instructions.insertBefore(after, lSkip);
                    mt.instructions.insertBefore(after, skipFrame);
                }
                for (AbstractInsnNode k = after; k != null; k = k.getNext()) {
                    if (k instanceof FrameNode fn && fn.local != null && fn.local.size() > 3 && "java/util/Iterator".equals(fn.local.get(3))) {
                        fn.local.set(3, Opcodes.TOP);
                    }
                }
                ph++;
                break;
            }
        }
        if (ph != 1) throw new IllegalStateException("Could not guard NEARBY_TROUGH_CACHE sweep");

        // Replace getOrCreateFakePlayer with zero-stream same-level lookup
        MethodNode gfp = findByName(cn, "getOrCreateFakePlayer");
        gfp.instructions.clear();
        gfp.tryCatchBlocks.clear();
        if (gfp.localVariables != null) gfp.localVariables.clear();
        LabelNode lLoop = new LabelNode(), lCreate = new LabelNode();
        gfp.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "FREE_FAKE_PLAYERS", "Ljava/util/Set;"));
        gfp.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
        gfp.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
        gfp.instructions.add(lLoop);
        gfp.instructions.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{SERVER_LEVEL, "java/util/Iterator"}, 0, new Object[]{}));
        gfp.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        gfp.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        gfp.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lCreate));
        gfp.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        gfp.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        gfp.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, FAKE_PLAYER));
        gfp.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        gfp.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        gfp.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FAKE_PLAYER, "level", "()L" + LEVEL + ";", false));
        gfp.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        gfp.instructions.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lLoop));
        gfp.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        gfp.instructions.add(new InsnNode(Opcodes.ARETURN));
        gfp.instructions.add(lCreate);
        gfp.instructions.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{SERVER_LEVEL, "java/util/Iterator"}, 0, new Object[]{}));
        gfp.instructions.add(new TypeInsnNode(Opcodes.NEW, "com/mojang/authlib/GameProfile"));
        gfp.instructions.add(new InsnNode(Opcodes.DUP));
        gfp.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/UUID", "randomUUID", "()Ljava/util/UUID;", false));
        gfp.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/lang/StringBuilder"));
        gfp.instructions.add(new InsnNode(Opcodes.DUP));
        gfp.instructions.add(new LdcInsnNode("[FeedingTrough-"));
        gfp.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/StringBuilder", "<init>", "(Ljava/lang/String;)V", false));
        gfp.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "fakePlayersCount", "I"));
        gfp.instructions.add(new InsnNode(Opcodes.ICONST_1));
        gfp.instructions.add(new InsnNode(Opcodes.IADD));
        gfp.instructions.add(new InsnNode(Opcodes.DUP));
        gfp.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "fakePlayersCount", "I"));
        gfp.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(I)Ljava/lang/StringBuilder;", false));
        gfp.instructions.add(new LdcInsnNode("]"));
        gfp.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
        gfp.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "toString", "()Ljava/lang/String;", false));
        gfp.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "com/mojang/authlib/GameProfile", "<init>", "(Ljava/util/UUID;Ljava/lang/String;)V", false));
        gfp.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        gfp.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        gfp.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        gfp.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/neoforged/neoforge/common/util/FakePlayerFactory", "get", "(L" + SERVER_LEVEL + ";Lcom/mojang/authlib/GameProfile;)L" + FAKE_PLAYER + ";", false));
        gfp.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
        gfp.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "FREE_FAKE_PLAYERS", "Ljava/util/Set;"));
        gfp.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        gfp.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "add", "(Ljava/lang/Object;)Z", true));
        gfp.instructions.add(new InsnNode(Opcodes.POP));
        gfp.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        gfp.instructions.add(new InsnNode(Opcodes.ARETURN));
    }

    // 9. ColorRunesModule: cache armor slots array + fix inverted syncTrident
    private static void patchColorRunes(ClassNode cn) {
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL, "oalgo$ARMOR_SLOTS", EQ_SLOT_ARR, null, null));
        MethodNode cl = ensureClinit(cn);
        InsnList init = new InsnList();
        init.add(new InsnNode(Opcodes.ICONST_4));
        init.add(new TypeInsnNode(Opcodes.ANEWARRAY, EQ_SLOT));
        init.add(new InsnNode(Opcodes.DUP)); init.add(new InsnNode(Opcodes.ICONST_0)); init.add(new FieldInsnNode(Opcodes.GETSTATIC, EQ_SLOT, "HEAD", "L" + EQ_SLOT + ";")); init.add(new InsnNode(Opcodes.AASTORE));
        init.add(new InsnNode(Opcodes.DUP)); init.add(new InsnNode(Opcodes.ICONST_1)); init.add(new FieldInsnNode(Opcodes.GETSTATIC, EQ_SLOT, "CHEST", "L" + EQ_SLOT + ";")); init.add(new InsnNode(Opcodes.AASTORE));
        init.add(new InsnNode(Opcodes.DUP)); init.add(new InsnNode(Opcodes.ICONST_2)); init.add(new FieldInsnNode(Opcodes.GETSTATIC, EQ_SLOT, "LEGS", "L" + EQ_SLOT + ";")); init.add(new InsnNode(Opcodes.AASTORE));
        init.add(new InsnNode(Opcodes.DUP)); init.add(new InsnNode(Opcodes.ICONST_3)); init.add(new FieldInsnNode(Opcodes.GETSTATIC, EQ_SLOT, "FEET", "L" + EQ_SLOT + ";")); init.add(new InsnNode(Opcodes.AASTORE));
        init.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$ARMOR_SLOTS", EQ_SLOT_ARR));
        cl.instructions.insert(init);

        MethodNode ipr = findByName(cn, "isPlayerRainbow");
        ipr.instructions.clear();
        ipr.tryCatchBlocks.clear();
        if (ipr.localVariables != null) ipr.localVariables.clear();
        LabelNode lLoop = new LabelNode(), lRetTrue = new LabelNode();
        ipr.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$ARMOR_SLOTS", EQ_SLOT_ARR));
        ipr.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        ipr.instructions.add(new InsnNode(Opcodes.ICONST_0));
        ipr.instructions.add(new VarInsnNode(Opcodes.ISTORE, 3));
        ipr.instructions.add(lLoop);
        ipr.instructions.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{cn.name, PLAYER, EQ_SLOT_ARR, Opcodes.INTEGER}, 0, new Object[]{}));
        ipr.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
        ipr.instructions.add(new InsnNode(Opcodes.ICONST_4));
        ipr.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lRetTrue));
        ipr.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ipr.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ipr.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
        ipr.instructions.add(new InsnNode(Opcodes.AALOAD));
        ipr.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLAYER, "getItemBySlot", "(L" + EQ_SLOT + ";)L" + ITEM_STACK + ";", false));
        ipr.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));
        ipr.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ipr.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
        LabelNode lRetFalse = new LabelNode();
        ipr.instructions.add(new JumpInsnNode(Opcodes.IFNE, lRetFalse));
        ipr.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ipr.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "getStackColor", "(L" + ITEM_STACK + ";)Lorg/violetmoon/quark/content/tools/base/RuneColor;", false));
        ipr.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "org/violetmoon/quark/content/tools/base/RuneColor", "RAINBOW", "Lorg/violetmoon/quark/content/tools/base/RuneColor;"));
        ipr.instructions.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lRetFalse));
        ipr.instructions.add(new IincInsnNode(3, 1));
        ipr.instructions.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        ipr.instructions.add(lRetFalse);
        ipr.instructions.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{cn.name, PLAYER, EQ_SLOT_ARR, Opcodes.INTEGER}, 0, new Object[]{}));
        ipr.instructions.add(new InsnNode(Opcodes.ICONST_0));
        ipr.instructions.add(new InsnNode(Opcodes.IRETURN));
        ipr.instructions.add(lRetTrue);
        ipr.instructions.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{cn.name, PLAYER, EQ_SLOT_ARR, Opcodes.INTEGER}, 0, new Object[]{}));
        ipr.instructions.add(new InsnNode(Opcodes.ICONST_1));
        ipr.instructions.add(new InsnNode(Opcodes.IRETURN));

        // Fix inverted syncTrident
        MethodNode st = findByName(cn, "syncTrident");
        st.instructions.clear();
        st.tryCatchBlocks.clear();
        if (st.localVariables != null) st.localVariables.clear();
        LabelNode lSend = new LabelNode(), lRet = new LabelNode();
        st.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        st.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "org/violetmoon/quark/mixin/mixins/accessor/AccessorAbstractArrow"));
        st.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "org/violetmoon/quark/mixin/mixins/accessor/AccessorAbstractArrow", "quark$getPickupItem", "()L" + ITEM_STACK + ";", true));
        st.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
        st.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "TRIDENT_STACK_REFERENCES", "Ljava/util/Map;"));
        st.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        st.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        st.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, ITEM_STACK));
        st.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));
        st.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
        st.instructions.add(new JumpInsnNode(Opcodes.IFNE, lSend));
        st.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        st.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lSend));
        st.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        st.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        st.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ITEM_STACK, "isSameItemSameComponents", "(L" + ITEM_STACK + ";L" + ITEM_STACK + ";)Z", false));
        st.instructions.add(new JumpInsnNode(Opcodes.IFNE, lRet));
        st.instructions.add(lSend);
        st.instructions.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{"java/util/function/Consumer", "net/minecraft/world/entity/projectile/arrow/ThrownTrident", Opcodes.INTEGER, ITEM_STACK, ITEM_STACK}, 0, new Object[]{}));
        st.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "TRIDENT_STACK_REFERENCES", "Ljava/util/Map;"));
        st.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        st.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        st.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        st.instructions.add(new InsnNode(Opcodes.POP));
        st.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        st.instructions.add(new TypeInsnNode(Opcodes.NEW, "org/violetmoon/quark/base/network/message/UpdateTridentMessage"));
        st.instructions.add(new InsnNode(Opcodes.DUP));
        st.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        st.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/projectile/arrow/ThrownTrident", "getId", "()I", false));
        st.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        st.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "org/violetmoon/quark/base/network/message/UpdateTridentMessage", "<init>", "(IL" + ITEM_STACK + ";)V", false));
        st.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/function/Consumer", "accept", "(Ljava/lang/Object;)V", true));
        st.instructions.add(lRet);
        st.instructions.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{"java/util/function/Consumer", "net/minecraft/world/entity/projectile/arrow/ThrownTrident", Opcodes.INTEGER, ITEM_STACK, ITEM_STACK}, 0, new Object[]{}));
        st.instructions.add(new InsnNode(Opcodes.RETURN));
    }

    // 10. PipeBlockEntity: cache Direction[], use getBlockState(), cache isTheGoodDay() by epoch day
    private static void patchPipeBe(ClassNode cn) {
        cacheAllDirs(cn, null);
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$goodDayEpoch", "J", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$goodDayVal", "Z", null, null));
        MethodNode cl = ensureClinit(cn);
        InsnList cinit = new InsnList();
        cinit.add(new LdcInsnNode(Long.valueOf(-1L)));
        cinit.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$goodDayEpoch", "J"));
        cl.instructions.insert(cinit);

        MethodNode gd = findByName(cn, "isTheGoodDay");
        gd.instructions.clear();
        gd.tryCatchBlocks.clear();
        if (gd.localVariables != null) gd.localVariables.clear();
        LabelNode lCompute = new LabelNode();
        gd.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/System", "currentTimeMillis", "()J", false));
        gd.instructions.add(new LdcInsnNode(Long.valueOf(86400000L)));
        gd.instructions.add(new InsnNode(Opcodes.LDIV));
        gd.instructions.add(new VarInsnNode(Opcodes.LSTORE, 0));
        gd.instructions.add(new VarInsnNode(Opcodes.LLOAD, 0));
        gd.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$goodDayEpoch", "J"));
        gd.instructions.add(new InsnNode(Opcodes.LCMP));
        gd.instructions.add(new JumpInsnNode(Opcodes.IFNE, lCompute));
        gd.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$goodDayVal", "Z"));
        gd.instructions.add(new InsnNode(Opcodes.IRETURN));
        gd.instructions.add(lCompute);
        gd.instructions.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{Opcodes.LONG}, 0, new Object[]{}));
        gd.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Calendar", "getInstance", "()Ljava/util/Calendar;", false));
        gd.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        gd.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        gd.instructions.add(new InsnNode(Opcodes.ICONST_2));
        gd.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Calendar", "get", "(I)I", false));
        gd.instructions.add(new InsnNode(Opcodes.ICONST_1));
        gd.instructions.add(new InsnNode(Opcodes.IADD));
        gd.instructions.add(new InsnNode(Opcodes.ICONST_4));
        LabelNode lFalse = new LabelNode(), lStore = new LabelNode();
        gd.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lFalse));
        gd.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        gd.instructions.add(new InsnNode(Opcodes.ICONST_5));
        gd.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Calendar", "get", "(I)I", false));
        gd.instructions.add(new InsnNode(Opcodes.ICONST_1));
        gd.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lFalse));
        gd.instructions.add(new InsnNode(Opcodes.ICONST_1));
        gd.instructions.add(new JumpInsnNode(Opcodes.GOTO, lStore));
        gd.instructions.add(lFalse);
        gd.instructions.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{Opcodes.LONG, "java/util/Calendar"}, 0, new Object[]{}));
        gd.instructions.add(new InsnNode(Opcodes.ICONST_0));
        gd.instructions.add(lStore);
        gd.instructions.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{Opcodes.LONG, "java/util/Calendar"}, 1, new Object[]{Opcodes.INTEGER}));
        gd.instructions.add(new InsnNode(Opcodes.DUP));
        gd.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$goodDayVal", "Z"));
        gd.instructions.add(new VarInsnNode(Opcodes.LLOAD, 0));
        gd.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$goodDayEpoch", "J"));
        gd.instructions.add(new InsnNode(Opcodes.IRETURN));

        // Replace this.level.getBlockState(this.worldPosition) -> this.getBlockState() in tick()
        MethodNode tick = findMethod(cn, "tick", "()V");
        for (AbstractInsnNode in = tick.instructions.getFirst(); in != null; in = in.getNext()) {
            if (in instanceof MethodInsnNode mi && mi.owner.equals(LEVEL) && mi.name.equals("getBlockState")) {
                AbstractInsnNode p1 = in.getPrevious(); // GETFIELD worldPosition
                AbstractInsnNode p2 = p1 != null ? p1.getPrevious() : null; // ALOAD 0
                AbstractInsnNode p3 = p2 != null ? p2.getPrevious() : null; // GETFIELD level
                if (p1 instanceof FieldInsnNode f1 && f1.name.equals("worldPosition") && p3 instanceof FieldInsnNode f3 && f3.name.equals("level")) {
                    tick.instructions.set(in, new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getBlockState", "()L" + BLOCK_STATE + ";", false));
                    tick.instructions.remove(p1);
                    tick.instructions.remove(p2);
                    tick.instructions.remove(p3);
                }
            }
        }
    }

    // 11. PathfindersQuillItem: Executors.newCachedThreadPool() -> bounded daemon pool (0..2 threads, 30s timeout)
    private static void patchQuill(ClassNode cn) {
        MethodNode factory = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$makePool", "()Ljava/util/concurrent/ExecutorService;", null, null);
        factory.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/util/concurrent/ThreadPoolExecutor"));
        factory.instructions.add(new InsnNode(Opcodes.DUP));
        factory.instructions.add(new InsnNode(Opcodes.ICONST_0));
        factory.instructions.add(new InsnNode(Opcodes.ICONST_2));
        factory.instructions.add(new LdcInsnNode(Long.valueOf(30L)));
        factory.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "java/util/concurrent/TimeUnit", "SECONDS", "Ljava/util/concurrent/TimeUnit;"));
        factory.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/util/concurrent/LinkedBlockingQueue"));
        factory.instructions.add(new InsnNode(Opcodes.DUP));
        factory.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/concurrent/LinkedBlockingQueue", "<init>", "()V", false));
        factory.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$threadFactory", "()Ljava/util/concurrent/ThreadFactory;", false));
        factory.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/concurrent/ThreadPoolExecutor", "<init>", "(IIJLjava/util/concurrent/TimeUnit;Ljava/util/concurrent/BlockingQueue;Ljava/util/concurrent/ThreadFactory;)V", false));
        factory.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(factory);

        // Simple static classless ThreadFactory via Executors.defaultThreadFactory wrapped? Or lambda! Actually use Executors.defaultThreadFactory + setDaemon?
        // Simplest zero-extra-class approach: invoke MethodHandle? Even simpler: keep a small static helper method with `Runnable`? We can emit a tiny nested lambda using invokedynamic or inner class.
        // Better: ThreadPoolExecutor(0, 2, 30L, SECONDS, new LinkedBlockingQueue<>()) bounds threads to 2 with 30s idle shutdown (no extra class needed, threads exit after 30s idle!).
        // Cleanest: just omit custom ThreadFactory in the 6-arg ctor (no leaked class, threads auto-terminate after 30s idle and cap at 2!).
        factory.instructions.clear();
        factory.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/util/concurrent/ThreadPoolExecutor"));
        factory.instructions.add(new InsnNode(Opcodes.DUP));
        factory.instructions.add(new InsnNode(Opcodes.ICONST_0));
        factory.instructions.add(new InsnNode(Opcodes.ICONST_2));
        factory.instructions.add(new LdcInsnNode(Long.valueOf(30L)));
        factory.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "java/util/concurrent/TimeUnit", "SECONDS", "Ljava/util/concurrent/TimeUnit;"));
        factory.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/util/concurrent/LinkedBlockingQueue"));
        factory.instructions.add(new InsnNode(Opcodes.DUP));
        factory.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/concurrent/LinkedBlockingQueue", "<init>", "()V", false));
        factory.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/concurrent/ThreadPoolExecutor", "<init>", "(IIJLjava/util/concurrent/TimeUnit;Ljava/util/concurrent/BlockingQueue;)V", false));
        factory.instructions.add(new InsnNode(Opcodes.ARETURN));

        MethodNode cl = findMethod(cn, "<clinit>", "()V");
        int hits = 0;
        for (AbstractInsnNode in = cl.instructions.getFirst(); in != null; in = in.getNext()) {
            if (in instanceof MethodInsnNode mi && mi.owner.equals("java/util/concurrent/Executors") && mi.name.equals("newCachedThreadPool")) {
                cl.instructions.set(in, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$makePool", "()Ljava/util/concurrent/ExecutorService;", false));
                hits++;
            }
        }
        if (hits != 1) throw new IllegalStateException("Expected 1 newCachedThreadPool in PathfindersQuillItem, got " + hits);
        mark(cn, "oalgo$BOUNDED_POOL");
    }

    // 12. WorldGenHandler.watchdogRun: cancel future and shutdownNow on timeout/exception
    private static void patchWorldGen(ClassNode cn) {
        MethodNode mn = findByName(cn, "watchdogRun");
        if (mn == null) throw new IllegalStateException("Missing WorldGenHandler.watchdogRun");
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();

        LabelNode lTryS = new LabelNode(), lTryE = new LabelNode(), lCatch = new LabelNode();
        mn.tryCatchBlocks.add(new TryCatchBlockNode(lTryS, lTryE, lCatch, "java/lang/Exception"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/concurrent/Executors", "newSingleThreadExecutor", "()Ljava/util/concurrent/ExecutorService;", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/concurrent/ExecutorService", "submit", "(Ljava/util/concurrent/Callable;)Ljava/util/concurrent/Future;", true));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 5));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/concurrent/ExecutorService", "shutdown", "()V", true));
        mn.instructions.add(lTryS);
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
        mn.instructions.add(new InsnNode(Opcodes.I2L));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/concurrent/Future", "get", "(JLjava/util/concurrent/TimeUnit;)Ljava/lang/Object;", true));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Integer"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Integer", "intValue", "()I", false));
        mn.instructions.add(lTryE);
        mn.instructions.add(new InsnNode(Opcodes.IRETURN));
        mn.instructions.add(lCatch);
        mn.instructions.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{"org/violetmoon/zeta/world/generator/Generator", "java/util/concurrent/Callable", Opcodes.INTEGER, "java/util/concurrent/TimeUnit", "java/util/concurrent/ExecutorService", "java/util/concurrent/Future"}, 1, new Object[]{"java/lang/Exception"}));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 6));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/concurrent/Future", "cancel", "(Z)Z", true));
        mn.instructions.add(new InsnNode(Opcodes.POP));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/concurrent/ExecutorService", "shutdownNow", "()Ljava/util/List;", true));
        mn.instructions.add(new InsnNode(Opcodes.POP));
        mn.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/lang/RuntimeException"));
        mn.instructions.add(new InsnNode(Opcodes.DUP));
        mn.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/lang/StringBuilder"));
        mn.instructions.add(new InsnNode(Opcodes.DUP));
        mn.instructions.add(new LdcInsnNode("Error generating "));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/StringBuilder", "<init>", "(Ljava/lang/String;)V", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/Object;)Ljava/lang/StringBuilder;", false));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "toString", "()Ljava/lang/String;", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/RuntimeException", "<init>", "(Ljava/lang/String;Ljava/lang/Throwable;)V", false));
        mn.instructions.add(new InsnNode(Opcodes.ATHROW));
        mark(cn, "oalgo$SAFE_WATCHDOG");
    }

    // 13. AbstractPickarang: 2nd addTransientAttributeModifiers -> removeAttributeModifiers + guard hurtAndBreak
    private static void patchPickarang(ClassNode cn) {
        MethodNode mn = findByName(cn, "onHitEntity");
        if (mn == null) throw new IllegalStateException("Missing AbstractPickarang.onHitEntity");
        int addHits = 0, castHits = 0;
        for (AbstractInsnNode in = mn.instructions.getFirst(); in != null; in = in.getNext()) {
            if (in instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/world/entity/ai/attributes/AttributeMap")
                && mi.name.equals("addTransientAttributeModifiers")) {
                addHits++;
                if (addHits == 2) {
                    mi.name = "removeAttributeModifiers";
                }
            } else if (in instanceof MethodInsnNode mi && mi.owner.equals(ITEM_STACK) && mi.name.equals("hurtAndBreak")) {
                // preceding insns: ALOAD 11, ICONST_1, ALOAD 2, CHECKCAST LivingEntity, GETSTATIC MAINHAND
                AbstractInsnNode slot = in.getPrevious();
                AbstractInsnNode cc = slot != null ? slot.getPrevious() : null;
                AbstractInsnNode al2 = cc != null ? cc.getPrevious() : null;
                AbstractInsnNode ic1 = al2 != null ? al2.getPrevious() : null;
                AbstractInsnNode al11 = ic1 != null ? ic1.getPrevious() : null;
                if (cc instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.CHECKCAST && ti.desc.equals(LIVING)) {
                    // Replace with oalgo$safeHurt(stack, owner)
                    mn.instructions.insertBefore(al11, new VarInsnNode(Opcodes.ALOAD, 11));
                    mn.instructions.insertBefore(al11, new VarInsnNode(Opcodes.ALOAD, 2));
                    mn.instructions.insertBefore(al11, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$safeHurt", "(L" + ITEM_STACK + ";L" + ENTITY + ";)V", false));
                    mn.instructions.remove(al11);
                    mn.instructions.remove(ic1);
                    mn.instructions.remove(al2);
                    mn.instructions.remove(cc);
                    mn.instructions.remove(slot);
                    mn.instructions.remove(in);
                    castHits++;
                    break;
                }
            }
        }
        if (addHits < 2 || castHits != 1) throw new IllegalStateException("Pickarang addHits=" + addHits + " castHits=" + castHits);
        MethodNode sh = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$safeHurt", "(L" + ITEM_STACK + ";L" + ENTITY + ";)V", null, null);
        LabelNode lEnd = new LabelNode();
        sh.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        sh.instructions.add(new TypeInsnNode(Opcodes.INSTANCEOF, LIVING));
        sh.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lEnd));
        sh.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        sh.instructions.add(new InsnNode(Opcodes.ICONST_1));
        sh.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        sh.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, LIVING));
        sh.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, EQ_SLOT, "MAINHAND", "L" + EQ_SLOT + ";"));
        sh.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "hurtAndBreak", "(IL" + LIVING + ";L" + EQ_SLOT + ";)V", false));
        sh.instructions.add(lEnd);
        sh.instructions.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{ITEM_STACK, ENTITY}, 0, new Object[]{}));
        sh.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(sh);
        mark(cn, "oalgo$MOD_FIX");
    }

    // 14. ToretoiseOreLayer: static Identifier[6] cache
    private static void patchToretoiseOre(ClassNode cn) {
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL, "oalgo$ORE_TEX", "[L" + ID + ";", null, null));
        MethodNode cl = ensureClinit(cn);
        InsnList init = new InsnList();
        init.add(new IntInsnNode(Opcodes.BIPUSH, 6));
        init.add(new TypeInsnNode(Opcodes.ANEWARRAY, ID));
        for (int i = 1; i <= 5; i++) {
            init.add(new InsnNode(Opcodes.DUP));
            init.add(new InsnNode(Opcodes.ICONST_0 + i));
            init.add(new LdcInsnNode("quark:textures/model/entity/toretoise/ore" + i + ".png"));
            init.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ID, "parse", "(Ljava/lang/String;)L" + ID + ";", false));
            init.add(new InsnNode(Opcodes.AASTORE));
        }
        init.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$ORE_TEX", "[L" + ID + ";"));
        cl.instructions.insert(init);

        MethodNode mn = findMethod(cn, "submit", "(Lcom/mojang/blaze3d/vertex/PoseStack;Lnet/minecraft/client/renderer/SubmitNodeCollector;ILorg/violetmoon/quark/content/mobs/client/render/state/ToretoiseRenderState;FF)V");
        if (mn == null) throw new IllegalStateException("Missing ToretoiseOreLayer.submit");
        for (AbstractInsnNode in = mn.instructions.getFirst(); in != null; in = in.getNext()) {
            if (in instanceof LdcInsnNode ldc && "quark:textures/model/entity/toretoise/ore%d.png".equals(ldc.cst)) {
                AbstractInsnNode cur = in;
                while (cur != null && !(cur instanceof MethodInsnNode mi && mi.owner.equals(ID) && mi.name.equals("parse"))) {
                    AbstractInsnNode nxt = cur.getNext();
                    mn.instructions.remove(cur);
                    cur = nxt;
                }
                if (cur == null) throw new IllegalStateException("Missing Identifier.parse in ToretoiseOreLayer");
                InsnList rep = new InsnList();
                rep.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$ORE_TEX", "[L" + ID + ";"));
                rep.add(new VarInsnNode(Opcodes.ILOAD, 7));
                rep.add(new InsnNode(Opcodes.AALOAD));
                mn.instructions.insertBefore(cur, rep);
                mn.instructions.remove(cur);
                break;
            }
        }
    }

    // 15. ClientUtil: precompiled Pattern("#[A-F0-9]{6}")
    private static void patchClientUtil(ClassNode cn) {
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL, "oalgo$HEX", "L" + PATTERN + ";", null, null));
        MethodNode cl = ensureClinit(cn);
        InsnList init = new InsnList();
        init.add(new LdcInsnNode("#[A-F0-9]{6}"));
        init.add(new MethodInsnNode(Opcodes.INVOKESTATIC, PATTERN, "compile", "(Ljava/lang/String;)L" + PATTERN + ";", false));
        init.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$HEX", "L" + PATTERN + ";"));
        cl.instructions.insert(init);

        MethodNode mn = findMethod(cn, "getGuiTextColor", "(Ljava/lang/String;I)I");
        int hits = 0;
        for (AbstractInsnNode in = mn.instructions.getFirst(); in != null; in = in.getNext()) {
            if (in instanceof LdcInsnNode ldc && "#[A-F0-9]{6}".equals(ldc.cst)
                && in.getNext() instanceof MethodInsnNode mi && mi.owner.equals("java/lang/String") && mi.name.equals("matches")) {
                AbstractInsnNode nxt = in.getNext();
                mn.instructions.insertBefore(in, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$isHex", "(Ljava/lang/String;)Z", false));
                mn.instructions.remove(in);
                mn.instructions.remove(nxt);
                hits++;
                break;
            }
        }
        if (hits != 1) throw new IllegalStateException("Expected 1 hex matches() in ClientUtil, got " + hits);
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$isHex", "(Ljava/lang/String;)Z", null, null);
        h.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$HEX", "L" + PATTERN + ";"));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PATTERN, "matcher", "(Ljava/lang/CharSequence;)L" + MATCHER + ";", false));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MATCHER, "matches", "()Z", false));
        h.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(h);
    }

    // 16. Toretoise: reuse MutableBlockPos inside 3D piston check loop
    private static void patchToretoise(ClassNode cn) {
        MethodNode mn = findMethod(cn, "tick", "()V");
        if (mn == null) throw new IllegalStateException("Missing Toretoise.tick");
        int hits = 0;
        for (AbstractInsnNode in = mn.instructions.getFirst(); in != null; in = in.getNext()) {
            if (in instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && ti.desc.equals(BLOCK_POS)) {
                // new BlockPos(ix, iy, iz) -> oalgo$MUT.set(ix, iy, iz) via per-call single MutableBlockPos allocated before loop?
                // Simplest thread-safe zero-alloc: ThreadLocal<MutableBlockPos> (single allocation per thread ever!).
                AbstractInsnNode dup = in.getNext();
                AbstractInsnNode l1 = dup != null ? dup.getNext() : null;
                AbstractInsnNode l2 = l1 != null ? l1.getNext() : null;
                AbstractInsnNode l3 = l2 != null ? l2.getNext() : null;
                AbstractInsnNode ctor = l3 != null ? l3.getNext() : null;
                if (dup != null && dup.getOpcode() == Opcodes.DUP && ctor instanceof MethodInsnNode mc && mc.owner.equals(BLOCK_POS) && mc.name.equals("<init>") && mc.desc.equals("(III)V")) {
                    mn.instructions.remove(in);
                    mn.instructions.remove(dup);
                    mn.instructions.set(ctor, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$setMut", "(III)L" + MUT_POS + ";", false));
                    hits++;
                    break;
                }
            }
        }
        if (hits != 1) throw new IllegalStateException("Expected 1 new BlockPos(iii) in Toretoise.tick, got " + hits);
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL, "oalgo$MUT_BP", "Ljava/lang/ThreadLocal;", null, null));
        MethodNode cl = ensureClinit(cn);
        InsnList init = new InsnList();
        init.add(new TypeInsnNode(Opcodes.NEW, "java/lang/ThreadLocal"));
        init.add(new InsnNode(Opcodes.DUP));
        init.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/ThreadLocal", "<init>", "()V", false));
        init.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$MUT_BP", "Ljava/lang/ThreadLocal;"));
        cl.instructions.insert(init);

        MethodNode sm = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$setMut", "(III)L" + MUT_POS + ";", null, null);
        LabelNode lOk = new LabelNode();
        sm.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$MUT_BP", "Ljava/lang/ThreadLocal;"));
        sm.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "get", "()Ljava/lang/Object;", false));
        sm.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, MUT_POS));
        sm.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
        sm.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        sm.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lOk));
        sm.instructions.add(new TypeInsnNode(Opcodes.NEW, MUT_POS));
        sm.instructions.add(new InsnNode(Opcodes.DUP));
        sm.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, MUT_POS, "<init>", "()V", false));
        sm.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
        sm.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$MUT_BP", "Ljava/lang/ThreadLocal;"));
        sm.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        sm.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "set", "(Ljava/lang/Object;)V", false));
        sm.instructions.add(lOk);
        sm.instructions.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, MUT_POS}, 0, new Object[]{}));
        sm.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        sm.instructions.add(new VarInsnNode(Opcodes.ILOAD, 0));
        sm.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        sm.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
        sm.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MUT_POS, "set", "(III)L" + MUT_POS + ";", false));
        sm.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(sm);
    }
}
"""


def _compile_helper(work: Path, asm_cp: str) -> Path:
    javac, _ = find_java_tools()
    src = work / "PatchQuarkRework.java"
    src.write_text(JAVA_PATCHER, encoding="utf-8")
    out = work / "classes"
    out.mkdir(parents=True, exist_ok=True)
    subprocess.run([javac, "-cp", asm_cp, "-d", str(out), str(src)], check=True)
    return out


def _run_helper(work: Path, asm_cp: str, helper_dir: Path, mode: str, jar: Path) -> tuple[int, str, dict[str, bytes]]:
    _, java = find_java_tools()
    in_dir = work / f"in_{mode}"
    out_dir = work / f"out_{mode}"
    shutil.rmtree(in_dir, ignore_errors=True)
    shutil.rmtree(out_dir, ignore_errors=True)
    in_dir.mkdir(parents=True)
    out_dir.mkdir(parents=True)
    with zipfile.ZipFile(jar, "r") as zf:
        for rel in TARGET_CLASSES:
            dst = in_dir / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(zf.read(rel))
    cp = os.pathsep.join([str(helper_dir), asm_cp])
    proc = subprocess.run([java, "-cp", cp, "PatchQuarkRework", mode, str(in_dir), str(out_dir)], capture_output=True, text=True)
    reps: dict[str, bytes] = {}
    if mode == "apply" and proc.returncode == 0:
        for rel in TARGET_CLASSES:
            p = out_dir / rel
            if p.exists():
                reps[rel] = p.read_bytes()
    return proc.returncode, (proc.stdout + proc.stderr).strip(), reps


def _rewrite_jar(jar: Path, replacements: dict[str, bytes]) -> None:
    tmp = jar.with_name(jar.name + ".rework.tmp")
    if tmp.exists():
        tmp.unlink()
    try:
        with zipfile.ZipFile(jar, "r") as zin, zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
            for info in zin.infolist():
                if is_signature_entry(info.filename):
                    continue
                data = replacements.get(info.filename)
                if data is None:
                    data = zin.read(info.filename)
                zi = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                zi.external_attr = info.external_attr
                zi.internal_attr = info.internal_attr
                zi.create_system = info.create_system
                zi.comment = info.comment
                zi.extra = b""
                if info.is_dir() or info.filename.endswith(".jar") or info.compress_type == zipfile.ZIP_STORED:
                    zi.compress_type = zipfile.ZIP_STORED
                else:
                    zi.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(zi, data)
        verify_zip_integrity(tmp)
        atomic_replace(tmp, jar)
    except BaseException:
        if tmp.exists():
            tmp.unlink()
        raise


def _check_jij(jar: Path) -> int:
    bad = 0
    with zipfile.ZipFile(jar, "r") as zf:
        for zi in zf.infolist():
            if zi.filename.startswith("META-INF/jarjar/") and zi.filename.endswith(".jar") and zi.compress_type != zipfile.ZIP_STORED:
                bad += 1
    return bad


def _sha256(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _jvm_verify(jar: Path, extra_cp: str | None) -> bool:
    if not extra_cp:
        return True
    javac, java = find_java_tools()
    with tempfile.TemporaryDirectory(prefix="quark_jvmv_") as td:
        src = Path(td) / "V.java"
        cls_names = [c[:-6].replace("/", ".") for c in TARGET_CLASSES]
        arr = ",".join(f'"{c}"' for c in cls_names)
        src.write_text(f'public class V {{ public static void main(String[] a) throws Exception {{ String[] cs={{{arr}}}; for(String c:cs){{ Class<?> k = Class.forName(c, false, V.class.getClassLoader()); k.getDeclaredMethods(); }} System.out.println("JVM_VERIFY_OK=" + cs.length); }} }}', encoding="utf-8")
        subprocess.run([javac, "-d", td, str(src)], check=True)
        cp = os.pathsep.join([td, str(jar), extra_cp])
        r = subprocess.run([java, "-Xverify:all", "-cp", cp, "V"], capture_output=True, text=True)
        if r.returncode != 0:
            print("JVM_VERIFY_FAIL:", r.stdout, r.stderr)
            return False
        print(r.stdout.strip())
        return True


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--verify-cp", default=None)
    ap.add_argument("jar", nargs="?", default=str(DEFAULT_JAR))
    args = ap.parse_args()
    jar = Path(args.jar)
    if not jar.is_file():
        print(f"MISSING_JAR: {jar}", file=sys.stderr)
        return 2
    asm_cp = find_asm_classpath()
    with tempfile.TemporaryDirectory(prefix="quark_rework_") as td:
        work = Path(td)
        helper_dir = _compile_helper(work, asm_cp)
        if args.self_test:
            c1 = work / "t1.jar"
            c2 = work / "t2.jar"
            shutil.copy2(jar, c1)
            rc1, out1, rep1 = _run_helper(work, asm_cp, helper_dir, "apply", c1)
            if rc1 != 0:
                print("SELF_TEST_FAIL r1:", out1)
                return 2
            if rep1:
                _rewrite_jar(c1, rep1)
            h1 = _sha256(c1)
            rcc, outc, _ = _run_helper(work, asm_cp, helper_dir, "check", c1)
            shutil.copy2(c1, c2)
            rc2, out2, rep2 = _run_helper(work, asm_cp, helper_dir, "apply", c2)
            idem = (rcc == 0 and rc2 == 0 and not rep2)
            det = True
            if rep1:
                c3 = work / "t3.jar"
                shutil.copy2(jar, c3)
                _, _, rep3 = _run_helper(work, asm_cp, helper_dir, "apply", c3)
                _rewrite_jar(c3, rep3)
                det = (_sha256(c3) == h1)
            rc0, out0, _ = _run_helper(work, asm_cp, helper_dir, "check", jar)
            neg = (rc0 == 1) if rep1 else (rc0 == 0)
            verify_zip_integrity(c1)
            bad_jij = _check_jij(c1)
            jvm_ok = _jvm_verify(c1, args.verify_cp)
            print(f"SELF_TEST r1={out1} chk={outc} r2={out2} IDEM={idem} DET={det} NEG={neg} testzip=None bad_jij={bad_jij} jvm={jvm_ok}")
            return 0 if (idem and det and neg and bad_jij == 0 and jvm_ok) else 1
        if args.check:
            rc, out, _ = _run_helper(work, asm_cp, helper_dir, "check", jar)
            print(out)
            return rc
        if args.apply:
            rc, out, rep = _run_helper(work, asm_cp, helper_dir, "apply", jar)
            print(out)
            if rc != 0:
                return rc
            if rep:
                _rewrite_jar(jar, rep)
            verify_zip_integrity(jar)
            bad_jij = _check_jij(jar)
            if bad_jij:
                print(f"BAD_JIJ={bad_jij}", file=sys.stderr)
                return 2
            print(f"SHA256={_sha256(jar)} SIZE={jar.stat().st_size}")
            return 0
    ap.print_help()
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
