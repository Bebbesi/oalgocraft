#!/usr/bin/env python3
"""Wave 4 Slice 22 deterministic, idempotent OW2 ASM 9.x patcher (MC 26.4 / NeoForge 26.4).

Targets 5 canonical JARs (Fuzs-Suite, Almanac-Suite, Compass-Suite, better_lib audited CLEAN
for critical runtime crashes beyond Wave 3):

1. Iceberg-Suite-26.4.jar:
   - ItemBordersConfig.oalgo$origGetBorderColorForItem: guard null TextColor returned by
     ItemColors.getColorForItem(item, null) (webcolors.csv has no "transparent" entry, so
     WebColors.getColor("transparent") returns null), preventing NPE in ItemBorders.render.
   - LegendaryTooltipsHandler.getBorderColors (+ lambdas): guard null startBorder/endBorder
     Supplier<Integer> and null Integer values (matching LegendaryTooltips.getDefinitionColors),
     preventing NPE when synced via ItemBordersConfig or SubtleEffects ItemBordersCompat.
   - LegendaryTooltipsConfig.<clinit>: replace unbounded non-synchronized HashMap caches
     frameDefinitionCache (identity-keyed ItemStack leak) and formattedTitleCache with
     Collections.synchronizedMap(new WeakHashMap<>()) (supports null keys).
   - Highlighter.{newItemPickup,renderNewItemMark,renderHotBarItemMark}: guard mc.level /
     mc.player against null while preserving p3e's onItemTooltip CME guard untouched.

2. Balm-Suite-26.4.jar:
   - SinglePoolElementMixin.<clinit>: replace HashSet with ConcurrentHashMap.newKeySet() for
     waystones$generatedWaystones, eliminating concurrent worldgen ConcurrentModificationException
     and HashSet corruption during parallel village placement.

3. Darkhax-Suite-26.4.jar:
   - DataHelper.containerSubList: guard entry.getInt("Slot") Optional.isPresent() before
     Predicate.test, preventing NoSuchElementException on non-int Slot tags during
     BotanyPotBlockEntity.getUpdateTag sync.

4. Placebo-Suite-26.4.jar:
   - MapBackedCodec.lambda$decode$1: guard Optional.isPresent() before .get().getFirst() so
     malformed "type" ids return DataResult.error instead of throwing NoSuchElementException.
   - OptionalTemplateCodec$OptionalItemMapCodec.decode: propagate idDecoder/optDecoder
     DataResult.error instead of calling getOrThrow() out of Codec.decode.
   - TrailsManager / WingsManager: replace HashMap with ConcurrentHashMap (populated by
     background HTTP loader threads while WingLayer reads WingsManager.getType on render
     thread) and guard mc.player == null in keys(InputEvent.Key).

5. Fzzy-Effects-Suite-26.4.jar:
   - CommandBlockSpawnType.canTick, ModBlockTickers.lambda$init$27, and
     ScreenEffectRendererMixin.modifyAlpha: guard Minecraft.getInstance().player against null.

Uses OW2 ASM 9.x ClassReader.EXPAND_FRAMES + ClassWriter.COMPUTE_MAXS with explicit
F_NEW FrameNodes only (no frame recomputation). Preserves entry order, timestamps,
attributes, ZIP_STORED entries (including META-INF/jarjar/*.jar), checks testzip(),
duplicates, and nested JAR integrity before atomic replacement.

Usage:
  python -B port/tools/patch_swarm_w4_mod22_slice22_26_4.py --apply [--jar <path>...]
  python -B port/tools/patch_swarm_w4_mod22_slice22_26_4.py --check [--jar <path>...]
  python -B port/tools/patch_swarm_w4_mod22_slice22_26_4.py --self-test [--jar <path>...]
Exit codes: 0 applied/up-to-date/self-test-pass, 1 pending (--check), 2 error.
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

from jar_tools import find_asm_classpath, find_jdk_bin, sha256_file

DEFAULT_JARS = [
    r"C:\oalgocraft\_release_staging\v1.0.15\mods\Iceberg-Suite-26.4.jar",
    r"C:\oalgocraft\_build\merged-suites-v4\Balm-Suite-26.4.jar",
    r"C:\oalgocraft\_build\merged-suites-v3\Darkhax-Suite-26.4.jar",
    r"C:\oalgocraft\_build\merged-suites-v3\Placebo-Suite-26.4.jar",
    r"C:\oalgocraft\_build\merged-suites-v2\Fzzy-Effects-Suite-26.4.jar",
]

JAVA_TOOL_SRC = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.util.*;

public class W4Mod22Slice22Patcher {
    static final String MARK_ATTR_CLASS = "OalgoW4Mod22";
    static final byte[] MARK_BYTES = new byte[] { 'w', '4', '_', 'm', '2', '2' };
    static final String PRIOR_SLICE22_ATTR = "OalgoSlice22";

    // Iceberg-Suite
    static final String C_IB_CFG = "com/anthonyhilyard/itemborders/config/ItemBordersConfig.class";
    static final String C_LT_HANDLER = "com/anthonyhilyard/itemborders/compat/LegendaryTooltipsHandler.class";
    static final String C_LT_CFG = "com/anthonyhilyard/legendarytooltips/config/LegendaryTooltipsConfig.class";
    static final String C_HIGHLIGHTER = "com/anthonyhilyard/highlighter/Highlighter.class";

    // Balm-Suite
    static final String C_SINGLE_POOL = "net/blay09/mods/waystones/mixin/SinglePoolElementMixin.class";

    // Darkhax-Suite
    static final String C_DATA_HELPER = "net/darkhax/bookshelf/common/api/util/DataHelper.class";

    // Placebo-Suite
    static final String C_MAP_CODEC = "dev/shadowsoffire/placebo/codec/MapBackedCodec.class";
    static final String C_OPT_ITEM_CODEC = "dev/shadowsoffire/placebo/json/OptionalTemplateCodec$OptionalItemMapCodec.class";
    static final String C_TRAILS = "dev/shadowsoffire/placebo/patreon/TrailsManager.class";
    static final String C_WINGS = "dev/shadowsoffire/placebo/patreon/WingsManager.class";

    // Fzzy-Effects-Suite
    static final String C_CMD_SPAWN = "einstein/subtle_effects/configs/CommandBlockSpawnType.class";
    static final String C_BLOCK_TICKERS = "einstein/subtle_effects/init/ModBlockTickers.class";
    static final String C_SCREEN_EFFECT = "einstein/subtle_effects/mixin/client/ScreenEffectRendererMixin.class";

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        boolean apply = mode.equals("--apply");
        boolean check = mode.equals("--check");
        if (!apply && !check) throw new IllegalArgumentException("bad mode: " + mode);

        int pending = 0;
        int already = 0;
        int unknown = 0;
        for (int i = 1; i < args.length; i++) {
            Path jar = Path.of(args[i]);
            if (!Files.isRegularFile(jar)) {
                System.err.println("MISSING_JAR: " + jar);
                System.exit(2);
            }
            int res = processJar(jar, apply);
            if (res == 1) pending++;
            else if (res == 0) already++;
            else if (res == -1) {
                System.err.println("UNSUPPORTED_JAR: " + jar.getFileName());
                unknown++;
            }
        }
        System.out.println("SUMMARY mode=" + mode + " pending=" + pending + " already=" + already + " unknown=" + unknown);
        if (unknown > 0) System.exit(2);
        if (check && pending > 0) System.exit(1);
    }

    static boolean hasEntry(Path jar, String entry) throws IOException {
        try (ZipFile zf = new ZipFile(jar.toFile())) {
            return zf.getEntry(entry) != null;
        }
    }

    static byte[] readEntry(ZipFile zf, String name) throws IOException {
        ZipEntry ze = zf.getEntry(name);
        if (ze == null) throw new FileNotFoundException(name);
        try (InputStream is = zf.getInputStream(ze)) {
            return is.readAllBytes();
        }
    }

    static boolean hasMarker(ClassNode cn) {
        if (cn.attrs == null) return false;
        for (Attribute a : cn.attrs) {
            if (MARK_ATTR_CLASS.equals(a.type)) return true;
        }
        return false;
    }

    static void addMarker(ClassNode cn) {
        if (hasMarker(cn)) return;
        if (cn.attrs == null) cn.attrs = new ArrayList<>();
        cn.attrs.add(new Attribute(MARK_ATTR_CLASS) {
            @Override protected ByteVector write(ClassWriter cw, byte[] code, int len, int maxStack, int maxLocals) {
                ByteVector bv = new ByteVector(MARK_BYTES.length);
                bv.putByteArray(MARK_BYTES, 0, MARK_BYTES.length);
                return bv;
            }
        });
    }

    static ClassNode readClass(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(
            cn,
            new Attribute[] { new PassThroughAttr(MARK_ATTR_CLASS), new PassThroughAttr(PRIOR_SLICE22_ATTR) },
            ClassReader.EXPAND_FRAMES
        );
        return cn;
    }

    static class PassThroughAttr extends Attribute {
        final byte[] raw;
        PassThroughAttr(String type) { this(type, null); }
        PassThroughAttr(String type, byte[] raw) { super(type); this.raw = raw; }
        @Override
        protected Attribute read(ClassReader cr, int offset, int length, char[] buf, int codeOff, Label[] labels) {
            byte[] copy = new byte[length];
            System.arraycopy(cr.b, offset, copy, 0, length);
            return new PassThroughAttr(this.type, copy);
        }
        @Override
        protected ByteVector write(ClassWriter cw, byte[] code, int len, int maxStack, int maxLocals) {
            ByteVector bv = new ByteVector(raw == null ? 0 : raw.length);
            if (raw != null) bv.putByteArray(raw, 0, raw.length);
            return bv;
        }
    }

    static byte[] verifyAndEmit(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        // Structural + frame verification via CheckClassAdapter(checkDataFlow=true)
        new ClassReader(out).accept(new CheckClassAdapter(new ClassWriter(0), true), ClassReader.EXPAND_FRAMES);
        return out;
    }

    static int processJar(Path jar, boolean apply) throws Exception {
        String kind;
        if (hasEntry(jar, C_IB_CFG) && hasEntry(jar, C_LT_HANDLER) && hasEntry(jar, C_LT_CFG) && hasEntry(jar, C_HIGHLIGHTER)) kind = "iceberg";
        else if (hasEntry(jar, C_SINGLE_POOL)) kind = "balm";
        else if (hasEntry(jar, C_DATA_HELPER)) kind = "darkhax";
        else if (hasEntry(jar, C_MAP_CODEC) && hasEntry(jar, C_OPT_ITEM_CODEC) && hasEntry(jar, C_TRAILS) && hasEntry(jar, C_WINGS)) kind = "placebo";
        else if (hasEntry(jar, C_CMD_SPAWN) && hasEntry(jar, C_BLOCK_TICKERS) && hasEntry(jar, C_SCREEN_EFFECT)) kind = "fzzy";
        else return -1;

        Map<String, byte[]> replacements = new LinkedHashMap<>();
        try (ZipFile zf = new ZipFile(jar.toFile())) {
            switch (kind) {
                case "iceberg" -> {
                    patchIfChanged(zf, C_IB_CFG, W4Mod22Slice22Patcher::patchItemBordersConfig, replacements);
                    patchIfChanged(zf, C_LT_HANDLER, W4Mod22Slice22Patcher::patchLegendaryTooltipsHandler, replacements);
                    patchIfChanged(zf, C_LT_CFG, W4Mod22Slice22Patcher::patchLegendaryTooltipsConfig, replacements);
                    patchIfChanged(zf, C_HIGHLIGHTER, W4Mod22Slice22Patcher::patchHighlighter, replacements);
                }
                case "balm" -> patchIfChanged(zf, C_SINGLE_POOL, W4Mod22Slice22Patcher::patchSinglePoolElementMixin, replacements);
                case "darkhax" -> patchIfChanged(zf, C_DATA_HELPER, W4Mod22Slice22Patcher::patchDataHelper, replacements);
                case "placebo" -> {
                    patchIfChanged(zf, C_MAP_CODEC, W4Mod22Slice22Patcher::patchMapBackedCodec, replacements);
                    patchIfChanged(zf, C_OPT_ITEM_CODEC, W4Mod22Slice22Patcher::patchOptionalItemMapCodec, replacements);
                    patchIfChanged(zf, C_TRAILS, cn -> patchPatreonManager(cn, "TRAILS", "TRAILS"), replacements);
                    patchIfChanged(zf, C_WINGS, cn -> patchPatreonManager(cn, "WINGS", "WINGS"), replacements);
                }
                case "fzzy" -> {
                    patchIfChanged(zf, C_CMD_SPAWN, W4Mod22Slice22Patcher::patchCommandBlockSpawnType, replacements);
                    patchIfChanged(zf, C_BLOCK_TICKERS, W4Mod22Slice22Patcher::patchModBlockTickers, replacements);
                    patchIfChanged(zf, C_SCREEN_EFFECT, W4Mod22Slice22Patcher::patchScreenEffectRendererMixin, replacements);
                }
            }
        }

        if (replacements.isEmpty()) {
            System.out.println("UP_TO_DATE " + kind + " " + jar.getFileName());
            return 0;
        }
        System.out.println((apply ? "APPLYING " : "PENDING ") + kind + " " + jar.getFileName() + " classes=" + replacements.keySet());
        if (!apply) return 1;
        rewriteJarAtomic(jar, replacements);
        return 1;
    }

    @FunctionalInterface
    interface ClassPatcher {
        boolean apply(ClassNode cn);
    }

    static void patchIfChanged(ZipFile zf, String entryName, ClassPatcher patcher, Map<String, byte[]> replacements) throws IOException {
        byte[] orig = readEntry(zf, entryName);
        ClassNode cn = readClass(orig);
        if (patcher.apply(cn)) {
            byte[] next = verifyAndEmit(cn);
            if (!Arrays.equals(orig, next)) {
                replacements.put(entryName, next);
            }
        }
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && (desc == null || m.desc.equals(desc))) return m;
        }
        return null;
    }

    static boolean hasMethod(ClassNode cn, String name, String desc) {
        return findMethod(cn, name, desc) != null;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode cur = n != null ? n.getNext() : null;
        while (cur != null && (cur instanceof LabelNode || cur instanceof LineNumberNode || cur instanceof FrameNode)) {
            cur = cur.getNext();
        }
        return cur;
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        AbstractInsnNode cur = n != null ? n.getPrevious() : null;
        while (cur != null && (cur instanceof LabelNode || cur instanceof LineNumberNode || cur instanceof FrameNode)) {
            cur = cur.getPrevious();
        }
        return cur;
    }

    // -------------------------------------------------------------------------
    // 1a. Iceberg: ItemBordersConfig.oalgo$origGetBorderColorForItem
    // -------------------------------------------------------------------------
    static boolean patchItemBordersConfig(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode mn = findMethod(cn, "oalgo$origGetBorderColorForItem",
            "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/core/HolderLookup$Provider;)Lcom/mojang/datafixers/util/Pair;");
        if (mn == null) throw new IllegalStateException("Missing ItemBordersConfig.oalgo$origGetBorderColorForItem");

        int hits = 0;
        for (AbstractInsnNode a : mn.instructions.toArray()) {
            if (a instanceof MethodInsnNode mi
                && mi.owner.equals("com/anthonyhilyard/prism/item/ItemColors")
                && mi.name.equals("getColorForItem")
                && mi.desc.equals("(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/network/chat/TextColor;)Lnet/minecraft/network/chat/TextColor;")) {
                AbstractInsnNode st = nextReal(a);
                if (!(st instanceof VarInsnNode vi) || vi.getOpcode() != Opcodes.ASTORE) {
                    throw new IllegalStateException("Expected ASTORE after ItemColors.getColorForItem");
                }
                int colorSlot = vi.var;
                AbstractInsnNode cur = nextReal(st);
                MethodInsnNode pairInit = null;
                for (int k = 0; k < 12 && cur != null; k++, cur = nextReal(cur)) {
                    if (cur instanceof MethodInsnNode pm
                        && pm.getOpcode() == Opcodes.INVOKESPECIAL
                        && pm.owner.equals("com/mojang/datafixers/util/Pair")
                        && pm.name.equals("<init>")
                        && pm.desc.equals("(Ljava/lang/Object;Ljava/lang/Object;)V")) {
                        pairInit = pm;
                        break;
                    }
                }
                if (pairInit == null) throw new IllegalStateException("Could not find Pair.<init> after getColorForItem");
                InsnList add = new InsnList();
                add.add(new VarInsnNode(Opcodes.ALOAD, colorSlot));
                add.add(new MethodInsnNode(
                    Opcodes.INVOKESTATIC,
                    cn.name,
                    "oalgo$autoPairOrNull",
                    "(Lcom/mojang/datafixers/util/Pair;Lnet/minecraft/network/chat/TextColor;)Lcom/mojang/datafixers/util/Pair;",
                    false
                ));
                mn.instructions.insert(pairInit, add);
                hits++;
            }
        }
        if (hits != 1) throw new IllegalStateException("Expected 1 getColorForItem site in ItemBordersConfig, got " + hits);

        if (!hasMethod(cn, "oalgo$autoPairOrNull", "(Lcom/mojang/datafixers/util/Pair;Lnet/minecraft/network/chat/TextColor;)Lcom/mojang/datafixers/util/Pair;")) {
            MethodNode h = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$autoPairOrNull",
                "(Lcom/mojang/datafixers/util/Pair;Lnet/minecraft/network/chat/TextColor;)Lcom/mojang/datafixers/util/Pair;",
                null,
                null
            );
            LabelNode ok = new LabelNode();
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, ok));
            h.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
            h.instructions.add(new InsnNode(Opcodes.ARETURN));
            h.instructions.add(ok);
            h.instructions.add(new FrameNode(
                Opcodes.F_NEW, 2,
                new Object[] { "com/mojang/datafixers/util/Pair", "net/minecraft/network/chat/TextColor" },
                0, new Object[0]
            ));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new InsnNode(Opcodes.ARETURN));
            h.maxStack = 1;
            h.maxLocals = 2;
            cn.methods.add(h);
        }
        addMarker(cn);
        return true;
    }

    // -------------------------------------------------------------------------
    // 1b. Iceberg: LegendaryTooltipsHandler.getBorderColors (+ lambdas)
    // -------------------------------------------------------------------------
    static boolean patchLegendaryTooltipsHandler(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode mn = findMethod(cn, "getBorderColors", "(Lnet/minecraft/world/item/ItemStack;)Lcom/mojang/datafixers/util/Pair;");
        if (mn == null) throw new IllegalStateException("Missing LegendaryTooltipsHandler.getBorderColors");

        int pairHits = 0;
        for (AbstractInsnNode a : mn.instructions.toArray()) {
            if (a instanceof MethodInsnNode mi
                && mi.getOpcode() == Opcodes.INVOKESPECIAL
                && mi.owner.equals("com/mojang/datafixers/util/Pair")
                && mi.name.equals("<init>")
                && mi.desc.equals("(Ljava/lang/Object;Ljava/lang/Object;)V")) {
                InsnList add = new InsnList();
                add.add(new VarInsnNode(Opcodes.ALOAD, 2));
                add.add(new MethodInsnNode(
                    Opcodes.INVOKESTATIC,
                    cn.name,
                    "oalgo$safeBorderPair",
                    "(Lcom/mojang/datafixers/util/Pair;Lcom/anthonyhilyard/legendarytooltips/config/LegendaryTooltipsConfig$FrameDefinition;)Lcom/mojang/datafixers/util/Pair;",
                    false
                ));
                mn.instructions.insert(mi, add);
                pairHits++;
            }
        }
        if (pairHits != 1) throw new IllegalStateException("Expected 1 Pair.<init> in LegendaryTooltipsHandler.getBorderColors, got " + pairHits);

        int lamHits = 0;
        for (String lamName : new String[] { "lambda$getBorderColors$0", "lambda$getBorderColors$1" }) {
            MethodNode lam = findMethod(cn, lamName,
                "(Lcom/anthonyhilyard/legendarytooltips/config/LegendaryTooltipsConfig$FrameDefinition;)Ljava/lang/Integer;");
            if (lam == null) throw new IllegalStateException("Missing " + lamName);
            boolean replaced = false;
            for (AbstractInsnNode a : lam.instructions.toArray()) {
                if (a instanceof MethodInsnNode mi
                    && mi.owner.equals("java/util/function/Supplier")
                    && mi.name.equals("get")
                    && mi.desc.equals("()Ljava/lang/Object;")) {
                    AbstractInsnNode cc = nextReal(a);
                    AbstractInsnNode iv = cc != null ? nextReal(cc) : null;
                    if (cc instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.CHECKCAST && ti.desc.equals("java/lang/Integer")
                        && iv instanceof MethodInsnNode miv && miv.owner.equals("java/lang/Integer") && miv.name.equals("intValue") && miv.desc.equals("()I")) {
                        lam.instructions.remove(cc);
                        lam.instructions.remove(iv);
                        lam.instructions.set(a, new MethodInsnNode(
                            Opcodes.INVOKESTATIC,
                            cn.name,
                            "oalgo$safeRgb",
                            "(Ljava/util/function/Supplier;)I",
                            false
                        ));
                        replaced = true;
                        lamHits++;
                        break;
                    }
                }
            }
            if (!replaced) throw new IllegalStateException("Could not patch Supplier.get() in " + lamName);
        }
        if (lamHits != 2) throw new IllegalStateException("Expected 2 lambda patches, got " + lamHits);

        // Helper: oalgo$safeBorderPair(Pair, FrameDefinition) -> Pair
        MethodNode hp = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$safeBorderPair",
            "(Lcom/mojang/datafixers/util/Pair;Lcom/anthonyhilyard/legendarytooltips/config/LegendaryTooltipsConfig$FrameDefinition;)Lcom/mojang/datafixers/util/Pair;",
            null,
            null
        );
        LabelNode notBothNull = new LabelNode();
        LabelNode notBothNonNull = new LabelNode();
        LabelNode useSecond = new LabelNode();
        LabelNode buildOne = new LabelNode();
        String fd = "com/anthonyhilyard/legendarytooltips/config/LegendaryTooltipsConfig$FrameDefinition";
        hp.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hp.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, fd, "startBorder", "()Ljava/util/function/Supplier;", false));
        hp.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        hp.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hp.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, fd, "endBorder", "()Ljava/util/function/Supplier;", false));
        hp.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
        hp.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hp.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, notBothNull));
        hp.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        hp.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, notBothNull));
        hp.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        hp.instructions.add(new InsnNode(Opcodes.ARETURN));
        hp.instructions.add(notBothNull);
        hp.instructions.add(new FrameNode(
            Opcodes.F_NEW, 4,
            new Object[] { "com/mojang/datafixers/util/Pair", fd, "java/util/function/Supplier", "java/util/function/Supplier" },
            0, new Object[0]
        ));
        hp.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hp.instructions.add(new JumpInsnNode(Opcodes.IFNULL, useSecond));
        hp.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        hp.instructions.add(new JumpInsnNode(Opcodes.IFNULL, notBothNonNull));
        hp.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hp.instructions.add(new InsnNode(Opcodes.ARETURN));
        hp.instructions.add(notBothNonNull);
        hp.instructions.add(new FrameNode(
            Opcodes.F_NEW, 4,
            new Object[] { "com/mojang/datafixers/util/Pair", fd, "java/util/function/Supplier", "java/util/function/Supplier" },
            0, new Object[0]
        ));
        hp.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hp.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/mojang/datafixers/util/Pair", "getFirst", "()Ljava/lang/Object;", false));
        hp.instructions.add(new JumpInsnNode(Opcodes.GOTO, buildOne));
        hp.instructions.add(useSecond);
        hp.instructions.add(new FrameNode(
            Opcodes.F_NEW, 4,
            new Object[] { "com/mojang/datafixers/util/Pair", fd, "java/util/function/Supplier", "java/util/function/Supplier" },
            0, new Object[0]
        ));
        hp.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hp.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/mojang/datafixers/util/Pair", "getSecond", "()Ljava/lang/Object;", false));
        hp.instructions.add(buildOne);
        hp.instructions.add(new FrameNode(
            Opcodes.F_NEW, 4,
            new Object[] { "com/mojang/datafixers/util/Pair", fd, "java/util/function/Supplier", "java/util/function/Supplier" },
            1, new Object[] { "java/lang/Object" }
        ));
        hp.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));
        hp.instructions.add(new TypeInsnNode(Opcodes.NEW, "com/mojang/datafixers/util/Pair"));
        hp.instructions.add(new InsnNode(Opcodes.DUP));
        hp.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        hp.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        hp.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "com/mojang/datafixers/util/Pair", "<init>", "(Ljava/lang/Object;Ljava/lang/Object;)V", false));
        hp.instructions.add(new InsnNode(Opcodes.ARETURN));
        hp.maxStack = 4;
        hp.maxLocals = 5;
        cn.methods.add(hp);

        // Helper: oalgo$safeRgb(Supplier) -> int
        MethodNode hr = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$safeRgb",
            "(Ljava/util/function/Supplier;)I",
            null,
            null
        );
        LabelNode hasSup = new LabelNode();
        LabelNode fallback = new LabelNode();
        hr.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hr.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, hasSup));
        hr.instructions.add(new LdcInsnNode(0xFFFFFF));
        hr.instructions.add(new InsnNode(Opcodes.IRETURN));
        hr.instructions.add(hasSup);
        hr.instructions.add(new FrameNode(Opcodes.F_NEW, 1, new Object[] { "java/util/function/Supplier" }, 0, new Object[0]));
        hr.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hr.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/function/Supplier", "get", "()Ljava/lang/Object;", true));
        hr.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
        hr.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hr.instructions.add(new TypeInsnNode(Opcodes.INSTANCEOF, "java/lang/Integer"));
        hr.instructions.add(new JumpInsnNode(Opcodes.IFEQ, fallback));
        hr.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hr.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Integer"));
        hr.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Integer", "intValue", "()I", false));
        hr.instructions.add(new InsnNode(Opcodes.IRETURN));
        hr.instructions.add(fallback);
        hr.instructions.add(new FrameNode(Opcodes.F_NEW, 2, new Object[] { "java/util/function/Supplier", "java/lang/Object" }, 0, new Object[0]));
        hr.instructions.add(new LdcInsnNode(0xFFFFFF));
        hr.instructions.add(new InsnNode(Opcodes.IRETURN));
        hr.maxStack = 2;
        hr.maxLocals = 2;
        cn.methods.add(hr);

        addMarker(cn);
        return true;
    }

    // -------------------------------------------------------------------------
    // 1c. Iceberg: LegendaryTooltipsConfig.<clinit> WeakHashMap caches
    // -------------------------------------------------------------------------
    static boolean patchLegendaryTooltipsConfig(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode cl = findMethod(cn, "<clinit>", "()V");
        if (cl == null) throw new IllegalStateException("Missing LegendaryTooltipsConfig.<clinit>");
        int hits = 0;
        Set<String> targets = Set.of("frameDefinitionCache", "formattedTitleCache");
        for (AbstractInsnNode a : cl.instructions.toArray()) {
            if (a instanceof FieldInsnNode fi
                && fi.getOpcode() == Opcodes.PUTSTATIC
                && fi.owner.equals(cn.name)
                && targets.contains(fi.name)
                && fi.desc.equals("Ljava/util/Map;")) {
                AbstractInsnNode init = prevReal(a);
                AbstractInsnNode dup = init != null ? prevReal(init) : null;
                AbstractInsnNode nw = dup != null ? prevReal(dup) : null;
                if (nw instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && ti.desc.equals("java/util/HashMap")
                    && dup.getOpcode() == Opcodes.DUP
                    && init instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESPECIAL && mi.owner.equals("java/util/HashMap") && mi.name.equals("<init>") && mi.desc.equals("()V")) {
                    cl.instructions.remove(nw);
                    cl.instructions.remove(dup);
                    cl.instructions.set(init, new MethodInsnNode(
                        Opcodes.INVOKESTATIC, cn.name, "oalgo$newWeakSyncMap", "()Ljava/util/Map;", false
                    ));
                    hits++;
                } else {
                    throw new IllegalStateException("Unexpected init pattern for " + fi.name);
                }
            }
        }
        if (hits != 2) throw new IllegalStateException("Expected 2 HashMap caches in LegendaryTooltipsConfig.<clinit>, got " + hits);

        MethodNode hw = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$newWeakSyncMap",
            "()Ljava/util/Map;",
            null,
            null
        );
        hw.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/util/WeakHashMap"));
        hw.instructions.add(new InsnNode(Opcodes.DUP));
        hw.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/WeakHashMap", "<init>", "()V", false));
        hw.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Collections", "synchronizedMap", "(Ljava/util/Map;)Ljava/util/Map;", false));
        hw.instructions.add(new InsnNode(Opcodes.ARETURN));
        hw.maxStack = 2;
        hw.maxLocals = 0;
        cn.methods.add(hw);

        addMarker(cn);
        return true;
    }

    // -------------------------------------------------------------------------
    // 1d. Iceberg: Highlighter null guards (leaves p3e onItemTooltip untouched)
    // -------------------------------------------------------------------------
    static boolean patchHighlighter(ClassNode cn) {
        if (hasMarker(cn)) return false;
        int hits = 0;

        MethodNode nip = findMethod(cn, "newItemPickup", "(Ljava/util/UUID;Lnet/minecraft/world/item/ItemStack;)V");
        if (nip == null) throw new IllegalStateException("Missing Highlighter.newItemPickup");
        for (AbstractInsnNode a : nip.instructions.toArray()) {
            if (a instanceof MethodInsnNode mi
                && mi.owner.equals("net/minecraft/client/multiplayer/ClientLevel")
                && mi.name.equals("getPlayerByUUID")
                && mi.desc.equals("(Ljava/util/UUID;)Lnet/minecraft/world/entity/player/Player;")) {
                nip.instructions.set(a, new MethodInsnNode(
                    Opcodes.INVOKESTATIC,
                    cn.name,
                    "oalgo$getPlayerOrNull",
                    "(Lnet/minecraft/client/multiplayer/ClientLevel;Ljava/util/UUID;)Lnet/minecraft/world/entity/player/Player;",
                    false
                ));
                hits++;
                break;
            }
        }

        for (String[] spec : new String[][] {
            { "renderNewItemMark", "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;Lnet/minecraft/world/inventory/Slot;II)V" },
            { "renderHotBarItemMark", "(ILnet/minecraft/client/gui/GuiGraphicsExtractor;Lnet/minecraft/world/item/ItemStack;II)V" },
        }) {
            MethodNode m = findMethod(cn, spec[0], spec[1]);
            if (m == null) throw new IllegalStateException("Missing Highlighter." + spec[0]);
            for (AbstractInsnNode a : m.instructions.toArray()) {
                if (a instanceof MethodInsnNode mi
                    && mi.owner.equals("net/minecraft/client/player/LocalPlayer")
                    && mi.name.equals("isCreative")
                    && mi.desc.equals("()Z")) {
                    m.instructions.set(a, new MethodInsnNode(
                        Opcodes.INVOKESTATIC,
                        cn.name,
                        "oalgo$isCreativeOrNull",
                        "(Lnet/minecraft/client/player/LocalPlayer;)Z",
                        false
                    ));
                    hits++;
                    break;
                }
            }
        }
        if (hits != 3) throw new IllegalStateException("Expected 3 null guard sites in Highlighter, got " + hits);

        // oalgo$getPlayerOrNull
        MethodNode hp = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$getPlayerOrNull",
            "(Lnet/minecraft/client/multiplayer/ClientLevel;Ljava/util/UUID;)Lnet/minecraft/world/entity/player/Player;",
            null,
            null
        );
        LabelNode lvlOk = new LabelNode();
        hp.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hp.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lvlOk));
        hp.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        hp.instructions.add(new InsnNode(Opcodes.ARETURN));
        hp.instructions.add(lvlOk);
        hp.instructions.add(new FrameNode(Opcodes.F_NEW, 2, new Object[] { "net/minecraft/client/multiplayer/ClientLevel", "java/util/UUID" }, 0, new Object[0]));
        hp.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hp.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hp.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/multiplayer/ClientLevel", "getPlayerByUUID", "(Ljava/util/UUID;)Lnet/minecraft/world/entity/player/Player;", false));
        hp.instructions.add(new InsnNode(Opcodes.ARETURN));
        hp.maxStack = 2;
        hp.maxLocals = 2;
        cn.methods.add(hp);

        addIsCreativeOrNullHelper(cn);
        addMarker(cn);
        return true;
    }

    static void addIsCreativeOrNullHelper(ClassNode cn) {
        if (hasMethod(cn, "oalgo$isCreativeOrNull", "(Lnet/minecraft/client/player/LocalPlayer;)Z")) return;
        MethodNode hc = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$isCreativeOrNull",
            "(Lnet/minecraft/client/player/LocalPlayer;)Z",
            null,
            null
        );
        LabelNode pOk = new LabelNode();
        hc.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hc.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, pOk));
        hc.instructions.add(new InsnNode(Opcodes.ICONST_1));
        hc.instructions.add(new InsnNode(Opcodes.IRETURN));
        hc.instructions.add(pOk);
        hc.instructions.add(new FrameNode(Opcodes.F_NEW, 1, new Object[] { "net/minecraft/client/player/LocalPlayer" }, 0, new Object[0]));
        hc.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hc.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/player/LocalPlayer", "isCreative", "()Z", false));
        hc.instructions.add(new InsnNode(Opcodes.IRETURN));
        hc.maxStack = 1;
        hc.maxLocals = 1;
        cn.methods.add(hc);
    }

    // -------------------------------------------------------------------------
    // 2. Balm: SinglePoolElementMixin.<clinit> ConcurrentHashMap.newKeySet()
    // -------------------------------------------------------------------------
    static boolean patchSinglePoolElementMixin(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode cl = findMethod(cn, "<clinit>", "()V");
        if (cl == null) throw new IllegalStateException("Missing SinglePoolElementMixin.<clinit>");
        int hits = 0;
        for (AbstractInsnNode a : cl.instructions.toArray()) {
            if (a instanceof FieldInsnNode fi
                && fi.getOpcode() == Opcodes.PUTSTATIC
                && fi.name.equals("waystones$generatedWaystones")
                && fi.desc.equals("Ljava/util/Set;")) {
                AbstractInsnNode init = prevReal(a);
                AbstractInsnNode dup = init != null ? prevReal(init) : null;
                AbstractInsnNode nw = dup != null ? prevReal(dup) : null;
                if (nw instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && ti.desc.equals("java/util/HashSet")
                    && dup.getOpcode() == Opcodes.DUP
                    && init instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESPECIAL && mi.owner.equals("java/util/HashSet") && mi.name.equals("<init>") && mi.desc.equals("()V")) {
                    cl.instructions.remove(nw);
                    cl.instructions.remove(dup);
                    cl.instructions.set(init, new MethodInsnNode(
                        Opcodes.INVOKESTATIC,
                        "java/util/concurrent/ConcurrentHashMap",
                        "newKeySet",
                        "()Ljava/util/concurrent/ConcurrentHashMap$KeySetView;",
                        false
                    ));
                    hits++;
                } else {
                    throw new IllegalStateException("Unexpected HashSet init in SinglePoolElementMixin.<clinit>");
                }
            }
        }
        if (hits != 1) throw new IllegalStateException("Expected 1 waystones$generatedWaystones init, got " + hits);
        addMarker(cn);
        return true;
    }

    // -------------------------------------------------------------------------
    // 3. Darkhax: DataHelper.containerSubList Optional.get() guard
    // -------------------------------------------------------------------------
    static boolean patchDataHelper(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode mn = findMethod(cn, "containerSubList", "(Lnet/minecraft/nbt/ListTag;Ljava/util/function/Predicate;)Lnet/minecraft/nbt/ListTag;");
        if (mn == null) throw new IllegalStateException("Missing DataHelper.containerSubList");
        int hits = 0;
        for (AbstractInsnNode a : mn.instructions.toArray()) {
            if (a instanceof MethodInsnNode mi
                && mi.owner.equals("java/util/Optional")
                && mi.name.equals("get")
                && mi.desc.equals("()Ljava/lang/Object;")) {
                AbstractInsnNode cc = nextReal(a);
                AbstractInsnNode pt = cc != null ? nextReal(cc) : null;
                if (cc instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.CHECKCAST && ti.desc.equals("java/lang/Integer")
                    && pt instanceof MethodInsnNode mpt && mpt.owner.equals("java/util/function/Predicate") && mpt.name.equals("test") && mpt.desc.equals("(Ljava/lang/Object;)Z")) {
                    mn.instructions.remove(cc);
                    mn.instructions.remove(pt);
                    mn.instructions.set(a, new MethodInsnNode(
                        Opcodes.INVOKESTATIC,
                        cn.name,
                        "oalgo$testOptInt",
                        "(Ljava/util/function/Predicate;Ljava/util/Optional;)Z",
                        false
                    ));
                    hits++;
                    break;
                }
            }
        }
        if (hits != 1) throw new IllegalStateException("Expected 1 Optional.get() site in DataHelper.containerSubList, got " + hits);

        MethodNode h = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$testOptInt",
            "(Ljava/util/function/Predicate;Ljava/util/Optional;)Z",
            null,
            null
        );
        LabelNode retFalse = new LabelNode();
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, retFalse));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isPresent", "()Z", false));
        h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, retFalse));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/function/Predicate", "test", "(Ljava/lang/Object;)Z", true));
        h.instructions.add(new InsnNode(Opcodes.IRETURN));
        h.instructions.add(retFalse);
        h.instructions.add(new FrameNode(Opcodes.F_NEW, 2, new Object[] { "java/util/function/Predicate", "java/util/Optional" }, 0, new Object[0]));
        h.instructions.add(new InsnNode(Opcodes.ICONST_0));
        h.instructions.add(new InsnNode(Opcodes.IRETURN));
        h.maxStack = 2;
        h.maxLocals = 2;
        cn.methods.add(h);

        addMarker(cn);
        return true;
    }

    // -------------------------------------------------------------------------
    // 4a. Placebo: MapBackedCodec.lambda$decode$1 Optional.get() guard
    // -------------------------------------------------------------------------
    static boolean patchMapBackedCodec(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode mn = findMethod(cn, "lambda$decode$1", "(Lcom/mojang/serialization/DynamicOps;Ljava/lang/Object;)Lnet/minecraft/resources/Identifier;");
        if (mn == null) throw new IllegalStateException("Missing MapBackedCodec.lambda$decode$1");
        int hits = 0;
        for (AbstractInsnNode a : mn.instructions.toArray()) {
            if (a instanceof MethodInsnNode mi
                && mi.owner.equals("java/util/Optional")
                && mi.name.equals("get")
                && mi.desc.equals("()Ljava/lang/Object;")) {
                AbstractInsnNode n1 = nextReal(a);
                AbstractInsnNode n2 = n1 != null ? nextReal(n1) : null;
                AbstractInsnNode n3 = n2 != null ? nextReal(n2) : null;
                if (n1 instanceof TypeInsnNode t1 && t1.getOpcode() == Opcodes.CHECKCAST && t1.desc.equals("com/mojang/datafixers/util/Pair")
                    && n2 instanceof MethodInsnNode m2 && m2.owner.equals("com/mojang/datafixers/util/Pair") && m2.name.equals("getFirst") && m2.desc.equals("()Ljava/lang/Object;")
                    && n3 instanceof TypeInsnNode t3 && t3.getOpcode() == Opcodes.CHECKCAST && t3.desc.equals("net/minecraft/resources/Identifier")) {
                    mn.instructions.remove(n1);
                    mn.instructions.remove(n2);
                    mn.instructions.remove(n3);
                    mn.instructions.set(a, new MethodInsnNode(
                        Opcodes.INVOKESTATIC,
                        cn.name,
                        "oalgo$firstIdOrNull",
                        "(Ljava/util/Optional;)Lnet/minecraft/resources/Identifier;",
                        false
                    ));
                    hits++;
                    break;
                }
            }
        }
        if (hits != 1) throw new IllegalStateException("Expected 1 Optional.get() site in MapBackedCodec.lambda$decode$1, got " + hits);

        MethodNode h = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$firstIdOrNull",
            "(Ljava/util/Optional;)Lnet/minecraft/resources/Identifier;",
            null,
            null
        );
        LabelNode retNull = new LabelNode();
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, retNull));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isPresent", "()Z", false));
        h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, retNull));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
        h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "com/mojang/datafixers/util/Pair"));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/mojang/datafixers/util/Pair", "getFirst", "()Ljava/lang/Object;", false));
        h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/resources/Identifier"));
        h.instructions.add(new InsnNode(Opcodes.ARETURN));
        h.instructions.add(retNull);
        h.instructions.add(new FrameNode(Opcodes.F_NEW, 1, new Object[] { "java/util/Optional" }, 0, new Object[0]));
        h.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        h.instructions.add(new InsnNode(Opcodes.ARETURN));
        h.maxStack = 1;
        h.maxLocals = 1;
        cn.methods.add(h);

        addMarker(cn);
        return true;
    }

    // -------------------------------------------------------------------------
    // 4b. Placebo: OptionalTemplateCodec$OptionalItemMapCodec.decode
    // -------------------------------------------------------------------------
    static boolean patchOptionalItemMapCodec(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode mn = findMethod(cn, "decode", "(Lcom/mojang/serialization/DynamicOps;Lcom/mojang/serialization/MapLike;)Lcom/mojang/serialization/DataResult;");
        if (mn == null) throw new IllegalStateException("Missing OptionalItemMapCodec.decode");

        // Locate tail anchor: GETSTATIC BuiltInRegistries.ITEM
        AbstractInsnNode tailStart = null;
        for (AbstractInsnNode a : mn.instructions.toArray()) {
            if (a instanceof FieldInsnNode fi
                && fi.getOpcode() == Opcodes.GETSTATIC
                && fi.owner.equals("net/minecraft/core/registries/BuiltInRegistries")
                && fi.name.equals("ITEM")) {
                tailStart = a;
                break;
            }
        }
        if (tailStart == null) throw new IllegalStateException("Could not find BuiltInRegistries.ITEM anchor in OptionalItemMapCodec.decode");

        // Remove all instructions strictly before tailStart (keeping labels/lines after tailStart intact)
        AbstractInsnNode cur = mn.instructions.getFirst();
        while (cur != null && cur != tailStart) {
            AbstractInsnNode nxt = cur.getNext();
            mn.instructions.remove(cur);
            cur = nxt;
        }

        // Insert safe error-propagating prefix producing local 3 (Identifier) and local 4 (boolean)
        InsnList pre = new InsnList();
        LabelNode idOk = new LabelNode();
        LabelNode optOk = new LabelNode();

        // DataResult idRes = this.idDecoder.decode(ops, input);
        pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pre.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "idDecoder", "Lcom/mojang/serialization/MapCodec;"));
        pre.add(new VarInsnNode(Opcodes.ALOAD, 1));
        pre.add(new VarInsnNode(Opcodes.ALOAD, 2));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/mojang/serialization/MapCodec", "decode",
            "(Lcom/mojang/serialization/DynamicOps;Lcom/mojang/serialization/MapLike;)Lcom/mojang/serialization/DataResult;", false));
        pre.add(new VarInsnNode(Opcodes.ASTORE, 5));
        // Optional idErr = idRes.error();
        pre.add(new VarInsnNode(Opcodes.ALOAD, 5));
        pre.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "com/mojang/serialization/DataResult", "error", "()Ljava/util/Optional;", true));
        pre.add(new VarInsnNode(Opcodes.ASTORE, 6));
        pre.add(new VarInsnNode(Opcodes.ALOAD, 6));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isPresent", "()Z", false));
        pre.add(new JumpInsnNode(Opcodes.IFEQ, idOk));
        pre.add(new VarInsnNode(Opcodes.ALOAD, 6));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
        pre.add(new TypeInsnNode(Opcodes.CHECKCAST, "com/mojang/serialization/DataResult$Error"));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/mojang/serialization/DataResult$Error", "messageSupplier", "()Ljava/util/function/Supplier;", false));
        pre.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/mojang/serialization/DataResult", "error", "(Ljava/util/function/Supplier;)Lcom/mojang/serialization/DataResult;", true));
        pre.add(new InsnNode(Opcodes.ARETURN));
        pre.add(idOk);
        pre.add(new FrameNode(
            Opcodes.F_NEW, 7,
            new Object[] { cn.name, "com/mojang/serialization/DynamicOps", "com/mojang/serialization/MapLike", Opcodes.TOP, Opcodes.TOP, "com/mojang/serialization/DataResult", "java/util/Optional" },
            0, new Object[0]
        ));
        // Identifier id = (Identifier) idRes.result().get();
        pre.add(new VarInsnNode(Opcodes.ALOAD, 5));
        pre.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "com/mojang/serialization/DataResult", "result", "()Ljava/util/Optional;", true));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
        pre.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/resources/Identifier"));
        pre.add(new VarInsnNode(Opcodes.ASTORE, 3));

        // DataResult optRes = this.optDecoder.decode(ops, input);
        pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pre.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "optDecoder", "Lcom/mojang/serialization/MapCodec;"));
        pre.add(new VarInsnNode(Opcodes.ALOAD, 1));
        pre.add(new VarInsnNode(Opcodes.ALOAD, 2));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/mojang/serialization/MapCodec", "decode",
            "(Lcom/mojang/serialization/DynamicOps;Lcom/mojang/serialization/MapLike;)Lcom/mojang/serialization/DataResult;", false));
        pre.add(new VarInsnNode(Opcodes.ASTORE, 5));
        // Optional optErr = optRes.error();
        pre.add(new VarInsnNode(Opcodes.ALOAD, 5));
        pre.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "com/mojang/serialization/DataResult", "error", "()Ljava/util/Optional;", true));
        pre.add(new VarInsnNode(Opcodes.ASTORE, 6));
        pre.add(new VarInsnNode(Opcodes.ALOAD, 6));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isPresent", "()Z", false));
        pre.add(new JumpInsnNode(Opcodes.IFEQ, optOk));
        pre.add(new VarInsnNode(Opcodes.ALOAD, 6));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
        pre.add(new TypeInsnNode(Opcodes.CHECKCAST, "com/mojang/serialization/DataResult$Error"));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/mojang/serialization/DataResult$Error", "messageSupplier", "()Ljava/util/function/Supplier;", false));
        pre.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/mojang/serialization/DataResult", "error", "(Ljava/util/function/Supplier;)Lcom/mojang/serialization/DataResult;", true));
        pre.add(new InsnNode(Opcodes.ARETURN));
        pre.add(optOk);
        pre.add(new FrameNode(
            Opcodes.F_NEW, 7,
            new Object[] { cn.name, "com/mojang/serialization/DynamicOps", "com/mojang/serialization/MapLike", "net/minecraft/resources/Identifier", Opcodes.TOP, "com/mojang/serialization/DataResult", "java/util/Optional" },
            0, new Object[0]
        ));
        // boolean optional = ((Boolean) optRes.result().get()).booleanValue();
        pre.add(new VarInsnNode(Opcodes.ALOAD, 5));
        pre.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "com/mojang/serialization/DataResult", "result", "()Ljava/util/Optional;", true));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
        pre.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Boolean"));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
        pre.add(new VarInsnNode(Opcodes.ISTORE, 4));

        mn.instructions.insertBefore(tailStart, pre);
        // Local variable table could point to deleted start labels; clear debug LVT safely
        mn.localVariables = null;
        addMarker(cn);
        return true;
    }

    // -------------------------------------------------------------------------
    // 4c/4d. Placebo: TrailsManager & WingsManager
    // -------------------------------------------------------------------------
    static boolean patchPatreonManager(ClassNode cn, String mapField, String cosmeticEnum) {
        if (hasMarker(cn)) return false;
        MethodNode cl = findMethod(cn, "<clinit>", "()V");
        if (cl == null) throw new IllegalStateException("Missing <clinit> in " + cn.name);
        int mapHits = 0;
        for (AbstractInsnNode a : cl.instructions.toArray()) {
            if (a instanceof FieldInsnNode fi
                && fi.getOpcode() == Opcodes.PUTSTATIC
                && fi.owner.equals(cn.name)
                && fi.name.equals(mapField)
                && fi.desc.equals("Ljava/util/Map;")) {
                AbstractInsnNode init = prevReal(a);
                AbstractInsnNode dup = init != null ? prevReal(init) : null;
                AbstractInsnNode nw = dup != null ? prevReal(dup) : null;
                if (nw instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && ti.desc.equals("java/util/HashMap")
                    && dup.getOpcode() == Opcodes.DUP
                    && init instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESPECIAL && mi.owner.equals("java/util/HashMap") && mi.name.equals("<init>") && mi.desc.equals("()V")) {
                    ti.desc = "java/util/concurrent/ConcurrentHashMap";
                    mi.owner = "java/util/concurrent/ConcurrentHashMap";
                    mapHits++;
                } else {
                    throw new IllegalStateException("Unexpected HashMap init for " + cn.name + "." + mapField);
                }
            }
        }
        if (mapHits != 1) throw new IllegalStateException("Expected 1 map init in " + cn.name + ", got " + mapHits);

        MethodNode keys = findMethod(cn, "keys", "(Lnet/neoforged/neoforge/client/event/InputEvent$Key;)V");
        if (keys == null) throw new IllegalStateException("Missing keys() in " + cn.name);
        AbstractInsnNode newPayload = null;
        AbstractInsnNode sendCall = null;
        for (AbstractInsnNode a : keys.instructions.toArray()) {
            if (a instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && ti.desc.equals("dev/shadowsoffire/placebo/payloads/PatreonDisablePayload")) {
                newPayload = a;
            } else if (newPayload != null && a instanceof MethodInsnNode mi
                && mi.getOpcode() == Opcodes.INVOKESTATIC
                && mi.owner.equals("net/neoforged/neoforge/client/network/ClientPacketDistributor")
                && mi.name.equals("sendToServer")) {
                sendCall = a;
                break;
            }
        }
        if (newPayload == null || sendCall == null) {
            throw new IllegalStateException("Could not find sendToServer(new PatreonDisablePayload(...)) block in " + cn.name);
        }
        AbstractInsnNode cur = newPayload;
        while (cur != null && cur != sendCall) {
            AbstractInsnNode nxt = cur.getNext();
            keys.instructions.remove(cur);
            cur = nxt;
        }
        InsnList call = new InsnList();
        call.add(new FieldInsnNode(
            Opcodes.GETSTATIC,
            "dev/shadowsoffire/placebo/payloads/PatreonDisablePayload$CosmeticType",
            cosmeticEnum,
            "Ldev/shadowsoffire/placebo/payloads/PatreonDisablePayload$CosmeticType;"
        ));
        call.add(new MethodInsnNode(
            Opcodes.INVOKESTATIC,
            cn.name,
            "oalgo$sendDisable",
            "(Ldev/shadowsoffire/placebo/payloads/PatreonDisablePayload$CosmeticType;)V",
            false
        ));
        keys.instructions.insertBefore(sendCall, call);
        keys.instructions.remove(sendCall);

        MethodNode h = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$sendDisable",
            "(Ldev/shadowsoffire/placebo/payloads/PatreonDisablePayload$CosmeticType;)V",
            null,
            null
        );
        LabelNode done = new LabelNode();
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/client/Minecraft", "getInstance", "()Lnet/minecraft/client/Minecraft;", false));
        h.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/client/Minecraft", "player", "Lnet/minecraft/client/player/LocalPlayer;"));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, done));
        h.instructions.add(new TypeInsnNode(Opcodes.NEW, "dev/shadowsoffire/placebo/payloads/PatreonDisablePayload"));
        h.instructions.add(new InsnNode(Opcodes.DUP));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/player/LocalPlayer", "getUUID", "()Ljava/util/UUID;", false));
        h.instructions.add(new MethodInsnNode(
            Opcodes.INVOKESPECIAL,
            "dev/shadowsoffire/placebo/payloads/PatreonDisablePayload",
            "<init>",
            "(Ldev/shadowsoffire/placebo/payloads/PatreonDisablePayload$CosmeticType;Ljava/util/UUID;)V",
            false
        ));
        h.instructions.add(new InsnNode(Opcodes.ICONST_0));
        h.instructions.add(new TypeInsnNode(Opcodes.ANEWARRAY, "net/minecraft/network/protocol/common/custom/CustomPacketPayload"));
        h.instructions.add(new MethodInsnNode(
            Opcodes.INVOKESTATIC,
            "net/neoforged/neoforge/client/network/ClientPacketDistributor",
            "sendToServer",
            "(Lnet/minecraft/network/protocol/common/custom/CustomPacketPayload;[Lnet/minecraft/network/protocol/common/custom/CustomPacketPayload;)V",
            false
        ));
        h.instructions.add(done);
        h.instructions.add(new FrameNode(
            Opcodes.F_NEW, 2,
            new Object[] { "dev/shadowsoffire/placebo/payloads/PatreonDisablePayload$CosmeticType", "net/minecraft/client/player/LocalPlayer" },
            0, new Object[0]
        ));
        h.instructions.add(new InsnNode(Opcodes.RETURN));
        h.maxStack = 4;
        h.maxLocals = 2;
        cn.methods.add(h);

        addMarker(cn);
        return true;
    }

    // -------------------------------------------------------------------------
    // 5. Fzzy-Effects: SubtleEffects mc.player null guards
    // -------------------------------------------------------------------------
    static boolean patchCommandBlockSpawnType(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode mn = findMethod(cn, "canTick", "()Z");
        if (mn == null) throw new IllegalStateException("Missing CommandBlockSpawnType.canTick");
        int hits = 0;
        for (AbstractInsnNode a : mn.instructions.toArray()) {
            if (a instanceof MethodInsnNode mi
                && mi.owner.equals("net/minecraft/client/player/LocalPlayer")
                && mi.name.equals("isCreative")
                && mi.desc.equals("()Z")) {
                mn.instructions.set(a, new MethodInsnNode(
                    Opcodes.INVOKESTATIC,
                    cn.name,
                    "oalgo$isCreativeOrNull",
                    "(Lnet/minecraft/client/player/LocalPlayer;)Z",
                    false
                ));
                hits++;
                break;
            }
        }
        if (hits != 1) throw new IllegalStateException("Expected 1 isCreative() site in CommandBlockSpawnType.canTick, got " + hits);
        addIsCreativeOrNullHelper(cn);
        addMarker(cn);
        return true;
    }

    static boolean patchModBlockTickers(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode mn = findMethod(cn, "lambda$init$27", null);
        if (mn == null) throw new IllegalStateException("Missing ModBlockTickers.lambda$init$27");
        int hits = 0;
        for (AbstractInsnNode a : mn.instructions.toArray()) {
            if (a instanceof MethodInsnNode mi
                && mi.owner.equals("net/minecraft/client/player/LocalPlayer")
                && mi.name.equals("isCreative")
                && mi.desc.equals("()Z")) {
                mn.instructions.set(a, new MethodInsnNode(
                    Opcodes.INVOKESTATIC,
                    cn.name,
                    "oalgo$isCreativeOrNull",
                    "(Lnet/minecraft/client/player/LocalPlayer;)Z",
                    false
                ));
                hits++;
                break;
            }
        }
        if (hits != 1) throw new IllegalStateException("Expected 1 isCreative() site in ModBlockTickers.lambda$init$27, got " + hits);
        addIsCreativeOrNullHelper(cn);
        addMarker(cn);
        return true;
    }

    static boolean patchScreenEffectRendererMixin(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode mn = findMethod(cn, "modifyAlpha", "(I)I");
        if (mn == null) throw new IllegalStateException("Missing ScreenEffectRendererMixin.modifyAlpha");
        int hits = 0;
        for (AbstractInsnNode a : mn.instructions.toArray()) {
            if (a instanceof MethodInsnNode mi
                && mi.owner.equals("net/minecraft/client/player/LocalPlayer")
                && mi.name.equals("hasEffect")
                && mi.desc.equals("(Lnet/minecraft/core/Holder;)Z")) {
                mn.instructions.set(a, new MethodInsnNode(
                    Opcodes.INVOKESTATIC,
                    cn.name,
                    "oalgo$hasEffectSafe",
                    "(Lnet/minecraft/client/player/LocalPlayer;Lnet/minecraft/core/Holder;)Z",
                    false
                ));
                hits++;
                break;
            }
        }
        if (hits != 1) throw new IllegalStateException("Expected 1 hasEffect() site in ScreenEffectRendererMixin.modifyAlpha, got " + hits);

        MethodNode h = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$hasEffectSafe",
            "(Lnet/minecraft/client/player/LocalPlayer;Lnet/minecraft/core/Holder;)Z",
            null,
            null
        );
        LabelNode pOk = new LabelNode();
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, pOk));
        h.instructions.add(new InsnNode(Opcodes.ICONST_0));
        h.instructions.add(new InsnNode(Opcodes.IRETURN));
        h.instructions.add(pOk);
        h.instructions.add(new FrameNode(Opcodes.F_NEW, 2, new Object[] { "net/minecraft/client/player/LocalPlayer", "net/minecraft/core/Holder" }, 0, new Object[0]));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/player/LocalPlayer", "hasEffect", "(Lnet/minecraft/core/Holder;)Z", false));
        h.instructions.add(new InsnNode(Opcodes.IRETURN));
        h.maxStack = 2;
        h.maxLocals = 2;
        cn.methods.add(h);

        addMarker(cn);
        return true;
    }

    static void rewriteJarAtomic(Path jar, Map<String, byte[]> replacements) throws Exception {
        Path tmp = jar.resolveSibling(jar.getFileName().toString() + ".w4m22.tmp");
        Files.deleteIfExists(tmp);
        try (ZipFile zf = new ZipFile(jar.toFile());
             ZipOutputStream zos = new ZipOutputStream(new BufferedOutputStream(Files.newOutputStream(tmp)))) {
            zos.setLevel(6);
            Set<String> seen = new HashSet<>();
            Enumeration<? extends ZipEntry> en = zf.entries();
            while (en.hasMoreElements()) {
                ZipEntry src = en.nextElement();
                String name = src.getName();
                if (!seen.add(name)) throw new IllegalStateException("Duplicate entry: " + name);
                byte[] data = replacements.get(name);
                if (data == null) {
                    try (InputStream is = zf.getInputStream(src)) {
                        data = is.readAllBytes();
                    }
                }
                ZipEntry dst = new ZipEntry(name);
                dst.setTimeLocal(src.getTimeLocal());
                if (src.getComment() != null) dst.setComment(src.getComment());
                if (src.getMethod() == ZipEntry.STORED || src.isDirectory()) {
                    dst.setMethod(ZipEntry.STORED);
                    dst.setSize(data.length);
                    dst.setCompressedSize(data.length);
                    java.util.zip.CRC32 crc = new java.util.zip.CRC32();
                    crc.update(data);
                    dst.setCrc(crc.getValue());
                } else {
                    dst.setMethod(ZipEntry.DEFLATED);
                }
                zos.putNextEntry(dst);
                if (!src.isDirectory() && data.length > 0) zos.write(data);
                zos.closeEntry();
            }
        }
        // Validate zip integrity + duplicates + nested jarjar entries
        try (ZipFile chk = new ZipFile(tmp.toFile())) {
            Set<String> seen = new HashSet<>();
            Enumeration<? extends ZipEntry> en = chk.entries();
            byte[] buf = new byte[8192];
            while (en.hasMoreElements()) {
                ZipEntry ze = en.nextElement();
                if (!seen.add(ze.getName())) throw new IllegalStateException("Dup in output: " + ze.getName());
                try (InputStream is = chk.getInputStream(ze)) {
                    while (is.read(buf) >= 0) {}
                }
                if (ze.getName().startsWith("META-INF/jarjar/") && ze.getName().endsWith(".jar")) {
                    if (ze.getMethod() != ZipEntry.STORED) throw new IllegalStateException("JiJ not STORED: " + ze.getName());
                    byte[] nb;
                    try (InputStream is = chk.getInputStream(ze)) { nb = is.readAllBytes(); }
                    try (ZipInputStream zis = new ZipInputStream(new ByteArrayInputStream(nb))) {
                        ZipEntry ne;
                        while ((ne = zis.getNextEntry()) != null) {
                            while (zis.read(buf) >= 0) {}
                            zis.closeEntry();
                        }
                    }
                }
            }
        }
        try {
            Files.move(tmp, jar, StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE);
        } catch (AtomicMoveNotSupportedException e) {
            Files.move(tmp, jar, StandardCopyOption.REPLACE_EXISTING);
        }
    }
}
"""


def compile_tool(work_dir: Path, asm_dir: str | None) -> tuple[str, str]:
    jdk_bin = find_jdk_bin()
    javac = str(jdk_bin / ("javac.exe" if os.name == "nt" else "javac"))
    java = str(jdk_bin / ("java.exe" if os.name == "nt" else "java"))
    asm_cp = find_asm_classpath(asm_dir)
    src = work_dir / "W4Mod22Slice22Patcher.java"
    src.write_text(JAVA_TOOL_SRC, encoding="utf-8")
    proc = subprocess.run([javac, "-cp", asm_cp, str(src)], capture_output=True, text=True)
    if proc.returncode != 0:
        sys.stderr.write(proc.stdout + proc.stderr)
        raise RuntimeError("javac failed")
    return java, f"{asm_cp}{os.pathsep}{work_dir}"


def verify_zip_stats(jar: Path) -> tuple[str | None, int, list[str]]:
    bad_jij: list[str] = []
    with zipfile.ZipFile(jar, "r") as zf:
        names = zf.namelist()
        dups = len(names) - len(set(names))
        tz = zf.testzip()
        for n in names:
            if n.startswith("META-INF/jarjar/") and n.endswith(".jar"):
                zi = zf.getinfo(n)
                if zi.compress_type != zipfile.ZIP_STORED:
                    bad_jij.append(f"{n}:not_stored")
                    continue
                with zipfile.ZipFile(io.BytesIO(zf.read(n)), "r") as nz:
                    ntz = nz.testzip()
                    if ntz is not None:
                        bad_jij.append(f"{n}:{ntz}")
    return tz, dups, bad_jij


def run_tool(java: str, cp: str, mode: str, jars: list[str]) -> int:
    proc = subprocess.run([java, "-cp", cp, "W4Mod22Slice22Patcher", mode, *jars], capture_output=True, text=True)
    sys.stdout.write(proc.stdout)
    sys.stderr.write(proc.stderr)
    return proc.returncode


def self_test(java: str, cp: str, jars: list[str]) -> int:
    with tempfile.TemporaryDirectory(prefix="w4m22_st_") as td:
        tdir = Path(td)
        copies_a = []
        copies_b = []
        for idx, j in enumerate(jars):
            src = Path(j)
            pa = tdir / f"a_{idx}_{src.name}"
            pb = tdir / f"b_{idx}_{src.name}"
            shutil.copy2(src, pa)
            shutil.copy2(src, pb)
            copies_a.append(str(pa))
            copies_b.append(str(pb))

        dummy = tdir / "dummy.jar"
        with zipfile.ZipFile(dummy, "w") as zf:
            zf.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\r\n")
        neg_rc = run_tool(java, cp, "--check", [str(dummy)])
        neg_ok = neg_rc == 2

        r_chk0 = run_tool(java, cp, "--check", copies_a)
        r_app1 = run_tool(java, cp, "--apply", copies_a)
        ha1 = [sha256_file(Path(p)) for p in copies_a]
        r_chk1 = run_tool(java, cp, "--check", copies_a)
        r_app2 = run_tool(java, cp, "--apply", copies_a)
        ha2 = [sha256_file(Path(p)) for p in copies_a]
        r_app_b = run_tool(java, cp, "--apply", copies_b)
        hb = [sha256_file(Path(p)) for p in copies_b]

        idem = (ha1 == ha2) and (r_chk1 == 0) and (r_app2 == 0)
        det = (ha1 == hb)
        bad_stats = []
        for p in copies_a:
            tz, dups, bad_jij = verify_zip_stats(Path(p))
            if tz is not None or dups != 0 or bad_jij:
                bad_stats.append((Path(p).name, tz, dups, bad_jij))
        print(f"SELF_TEST r_chk0={r_chk0} r_app1={r_app1} r_chk1={r_chk1} r_app2={r_app2} r_app_b={r_app_b}")
        print(f"IDEM={idem} DET={det} NEG={neg_ok} testzip_dups_jij_ok={len(bad_stats) == 0} bad={bad_stats}")
        return 0 if (idem and det and neg_ok and not bad_stats and r_app1 == 0 and r_app_b == 0) else 2


def main() -> int:
    ap = argparse.ArgumentParser()
    grp = ap.add_mutually_exclusive_group(required=True)
    grp.add_argument("--apply", action="store_true")
    grp.add_argument("--check", action="store_true")
    grp.add_argument("--self-test", action="store_true")
    ap.add_argument("--jar", action="append", default=[], help="Target JAR path (repeatable)")
    ap.add_argument("--asm-dir", default=None)
    args = ap.parse_args()

    jars = args.jar if args.jar else list(DEFAULT_JARS)
    with tempfile.TemporaryDirectory(prefix="w4m22_asm_") as td:
        java, cp = compile_tool(Path(td), args.asm_dir)
        if args.self_test:
            return self_test(java, cp, jars)
        return run_tool(java, cp, "--apply" if args.apply else "--check", jars)


if __name__ == "__main__":
    raise SystemExit(main())
