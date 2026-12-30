#!/usr/bin/env python3
"""Phase B UI/HUD/Minimap/Atlas optimization & live-crash fix patcher (MC 26.4).

Deterministic, idempotent OW2 ASM 9.x patcher (COMPUTE_MAXS only, CheckClassAdapter +
BasicVerifier verified) covering 5 JARs from Slice 9 audit (opt-jar-a-9.md + #2228):

  1. Jade-mc26.4-NeoForge-26.4.1.jar
     - snownee/jade/util/CommonProxy.getModIdFromItem:
       Wrap Item.getCreatorModId(ItemStack) with oalgo$safeCreatorModId catching
       NoSuchElementException (fixes live ironjetpacks unbound-holder crash in
       JadeErrorOutput.txt, falling back to BuiltInRegistries.ITEM.getKey namespace).
     - snownee/jade/addon/universal/FluidStorageProvider$Client.lambda$appendTooltip$0:
       Hoist per-tick new ItemStack(Items.BUCKET) into lazy static oalgo$bucketIcon().
     - snownee/jade/addon/vanilla/ItemTooltipProvider.appendTooltip:
       Replace Stream.map().forEach() pipeline with indexed loop helper
       oalgo$copyStrippedLines(List, List).

  2. journeymap-neoforge-26.4-6.0.12.jar
     - All 7 unsafe checkcast JmDynamicTexture sites after TextureCache.getTexture(...)
       (fixes 214x hidden Render-thread ClassCastException: TextureResources ->
       JmDynamicTexture + 2x Error creating icon in journeymap/journeymap.log):
       * MobIconCache: getMobIcon, addIconIfMissing (x2, incl. Cobblemon NPC safe
         helper), mergeImages, ensureMobIconsLoaded (safe MobIconMask pixels)
       * GridEditorPopup: <init> oalgo$asJmDynTex + checkColorPicker null guard
       * WaypointPanel: extractItem safe MobIconBG draw helper
     - journeymap/client/data/WorldData:
       * getSystemTime(): cache DateTimeFormatter + ZonedDateTime.now() (fallback to
         SimpleDateFormat only on IllegalArgumentException)
       * getServerName(): hoist Pattern.compile("\\W+") and replace regex "~" with
         literal String.replace("~", "")
     - journeymap/client/cartography/render/{BiomeRenderer,TopoRenderer}:
       Replace Exception.printStackTrace() in paintBiome/paintContour with
       JMLogger.throwLogOnce(String, Throwable).

  3. Iceberg-Suite-26.4.jar
     - com/anthonyhilyard/itemborders/config/ItemBordersConfig:
       * Bound cachedCustomBorders at 1024 entries (prevents unbounded durability/NBT
         leak) via oalgo$boundedPut(Map, ItemKey, Pair)
       * Probe cachedCustomBorders using live stack.getComponents() without copying
         PatchedDataComponentMap on cache hits; copy only on cache miss
       * Defer manualBorders Pair(lambda, lambda) allocation until color != null
         and Selectors.itemMatches(...) succeeds
     - com/anthonyhilyard/itemborders/ItemBorders.render:
       * Reuse lazy static OALGO$WHITE_PAIR instead of allocating Pair per null slot
       * Reuse ItemBordersConfig.getInstance() in local slot 15 (1 Map.get vs 5)

  4. FancyMenu-Suite-26.4.jar
     - de/keksuccino/fancymenu/util/event/acara/EventHandler:
       * Maintain pre-sorted COW ListenerContainer[] snapshots in ConcurrentHashMap
         rebuilt only on registerListener / unregisterListenersOf
       * postEvent(EventBase) iterates snapshot lock-free with 0 ArrayList allocs and
         0 per-frame List.sort() calls

  5. AntiqueAtlas-Suite-26.4.jar
     - hunternif/mc/impl/atlas/client/gui/GuiAtlas:
       * Reuse TileRenderIterator + Rect fields across frames in extractRenderState
       * Replace BlockPos + ChunkPos.containing allocation with x>>4 / z>>4 shift
       * Cache cursor tooltip Component list keyed by (worldX, worldZ, tileId)
       * Pre-split zoomNames and cache Font.width values for renderScaleOverlay
     - hunternif/mc/impl/atlas/core/TileDataStorage.<init>:
       * Raise ConcurrentHashMap initial capacity from 2 to 256

Usage:
  py -3.14 port/tools/patch_opt_ui_jade_jm_fancymenu_26_4.py --check --mods <dir>
  py -3.14 port/tools/patch_opt_ui_jade_jm_fancymenu_26_4.py --apply --mods <dir>
  py -3.14 port/tools/patch_opt_ui_jade_jm_fancymenu_26_4.py --self-test --mods <dir>
  py -3.14 port/tools/patch_opt_ui_jade_jm_fancymenu_26_4.py --check <jar_or_dir>
Exit code: 0 ok/applied, 1 pending (--check), 2 error.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import (
    find_asm_jars,
    find_java_tool,
    rewrite_jar_atomic,
    sha256_file,
    verify_zip_integrity,
)

JAR_TARGETS: dict[str, tuple[str, ...]] = {
    "Jade-mc26.4-NeoForge-26.4.1.jar": (
        "snownee/jade/util/CommonProxy.class",
        "snownee/jade/addon/universal/FluidStorageProvider$Client.class",
        "snownee/jade/addon/vanilla/ItemTooltipProvider.class",
    ),
    "journeymap-neoforge-26.4-6.0.12.jar": (
        "journeymap/client/render/draw/MobIconCache.class",
        "journeymap/client/ui/dialog/GridEditorPopup.class",
        "journeymap/client/ui/waypointmanager/waypoint/WaypointPanel.class",
        "journeymap/client/data/WorldData.class",
        "journeymap/client/cartography/render/BiomeRenderer.class",
        "journeymap/client/cartography/render/TopoRenderer.class",
    ),
    "Iceberg-Suite-26.4.jar": (
        "com/anthonyhilyard/itemborders/config/ItemBordersConfig.class",
        "com/anthonyhilyard/itemborders/ItemBorders.class",
    ),
    "FancyMenu-Suite-26.4.jar": (
        "de/keksuccino/fancymenu/util/event/acara/EventHandler.class",
    ),
    "AntiqueAtlas-Suite-26.4.jar": (
        "hunternif/mc/impl/atlas/client/gui/GuiAtlas.class",
        "hunternif/mc/impl/atlas/core/TileDataStorage.class",
    ),
}

JAVA_SOURCE = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public final class PatchOptUiJadeJmFancyMenu {
    static int pending = 0;
    static int already = 0;

    static boolean isMeta(AbstractInsnNode n) {
        return n instanceof LabelNode || n instanceof LineNumberNode || n instanceof FrameNode;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        if (n == null) return null;
        n = n.getNext();
        while (n != null && isMeta(n)) n = n.getNext();
        return n;
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        if (n == null) return null;
        n = n.getPrevious();
        while (n != null && isMeta(n)) n = n.getPrevious();
        return n;
    }

    static MethodNode reqMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && m.desc.equals(desc)) return m;
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && m.desc.equals(desc)) return m;
        }
        return null;
    }

    static boolean hasMethod(ClassNode cn, String name) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name)) return true;
        }
        return false;
    }

    static boolean hasField(ClassNode cn, String name) {
        for (FieldNode f : cn.fields) {
            if (f.name.equals(name)) return true;
        }
        return false;
    }

    static ClassNode readClass(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    static byte[] writeAndVerify(ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        StringWriter sw = new StringWriter();
        PrintWriter pw = new PrintWriter(sw);
        ClassReader cr = new ClassReader(out);
        ClassNode vcn = new ClassNode();
        cr.accept(new CheckClassAdapter(vcn, false), ClassReader.EXPAND_FRAMES);
        String checkText = sw.toString();
        if (!checkText.isEmpty()) {
            throw new IllegalStateException("CheckClassAdapter error in " + cn.name + ":\n" + checkText);
        }
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode m : vcn.methods) {
            if ((m.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            try {
                analyzer.analyze(vcn.name, m);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed on " + vcn.name + "." + m.name + m.desc + ": " + e.getMessage(), e);
            }
        }
        return out;
    }

    static void ensureNoBranchInto(MethodNode m, AbstractInsnNode fromIncl, AbstractInsnNode toIncl) {
        Set<AbstractInsnNode> range = new HashSet<>();
        Set<LabelNode> inside = new HashSet<>();
        for (AbstractInsnNode n = fromIncl; n != null; n = n.getNext()) {
            range.add(n);
            if (n instanceof LabelNode ln && n != fromIncl) inside.add(ln);
            if (n == toIncl) break;
        }
        if (inside.isEmpty()) return;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (range.contains(n)) continue;
            if (n instanceof JumpInsnNode ji && inside.contains(ji.label)) {
                throw new IllegalStateException("Unexpected jump into replaced range in " + m.name);
            }
            if (n instanceof TableSwitchInsnNode ts) {
                if (inside.contains(ts.dflt)) throw new IllegalStateException("Unexpected tableswitch dflt into range in " + m.name);
                for (LabelNode l : ts.labels) if (inside.contains(l)) throw new IllegalStateException("Unexpected tableswitch target into range in " + m.name);
            }
            if (n instanceof LookupSwitchInsnNode ls) {
                if (inside.contains(ls.dflt)) throw new IllegalStateException("Unexpected lookupswitch dflt into range in " + m.name);
                for (LabelNode l : ls.labels) if (inside.contains(l)) throw new IllegalStateException("Unexpected lookupswitch target into range in " + m.name);
            }
        }
    }

    static void removeRange(InsnList list, AbstractInsnNode fromIncl, AbstractInsnNode toIncl) {
        AbstractInsnNode n = fromIncl;
        while (n != null) {
            AbstractInsnNode next = n.getNext();
            list.remove(n);
            if (n == toIncl) break;
            n = next;
        }
    }

    static void addLocalEntryToExpandedFrames(MethodNode m, int minOffsetIdx, int slot, Object type) {
        int idx = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext(), idx++) {
            if (idx < minOffsetIdx) continue;
            if (n instanceof FrameNode fn) {
                if (fn.type != Opcodes.F_NEW) {
                    throw new IllegalStateException("Expected F_NEW frame in " + m.name + ", got " + fn.type);
                }
                List<Object> locs = new ArrayList<>();
                if (fn.local != null) locs.addAll(fn.local);
                // Compute logical slot count (long/double occupy 2 slots conceptually, but ASM F_NEW stores 1 entry per var).
                // For ItemBorders.render all locals 0..14 are 1-word slots, so list size == slot index.
                while (locs.size() < slot) locs.add(Opcodes.TOP);
                if (locs.size() == slot) locs.add(type);
                else locs.set(slot, type);
                fn.local = locs;
            }
        }
    }

    // -----------------------------------------------------------------------
    // 1. JADE
    // -----------------------------------------------------------------------

    static boolean patchJadeCommonProxy(ClassNode cn) {
        String helper = "oalgo$safeCreatorModId";
        if (hasMethod(cn, helper)) {
            already++;
            return false;
        }
        String helperDesc = "(Lnet/minecraft/world/item/Item;Lnet/minecraft/world/item/ItemStack;)Ljava/lang/String;";
        MethodNode m = reqMethod(cn, "getModIdFromItem", "(Lnet/minecraft/world/item/ItemStack;)Ljava/lang/String;");
        int hits = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && "net/minecraft/world/item/Item".equals(mi.owner)
                    && "getCreatorModId".equals(mi.name)
                    && "(Lnet/minecraft/world/item/ItemStack;)Ljava/lang/String;".equals(mi.desc)) {
                m.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, helper, helperDesc, false));
                hits++;
            }
        }
        if (hits != 1) {
            throw new IllegalStateException("Expected 1 getCreatorModId call in CommonProxy.getModIdFromItem, got " + hits);
        }

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, helper, helperDesc, null, null);
        InsnList il = h.instructions;
        LabelNode lStart = new LabelNode(), lEnd = new LabelNode(), lCatch = new LabelNode(), lFallback = new LabelNode();
        h.tryCatchBlocks.add(new TryCatchBlockNode(lStart, lEnd, lCatch, "java/util/NoSuchElementException"));

        il.add(lStart);
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/Item", "getCreatorModId", "(Lnet/minecraft/world/item/ItemStack;)Ljava/lang/String;", false));
        il.add(lEnd);
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lCatch);
        il.add(new FrameNode(Opcodes.F_NEW, 2,
                new Object[]{"net/minecraft/world/item/Item", "net/minecraft/world/item/ItemStack"},
                1, new Object[]{"java/util/NoSuchElementException"}));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/core/registries/BuiltInRegistries", "ITEM", "Lnet/minecraft/core/DefaultedRegistry;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/DefaultedRegistry", "getKey", "(Ljava/lang/Object;)Lnet/minecraft/resources/Identifier;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lFallback));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/resources/Identifier", "getNamespace", "()Ljava/lang/String;", false));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lFallback);
        il.add(new FrameNode(Opcodes.F_NEW, 4,
                new Object[]{"net/minecraft/world/item/Item", "net/minecraft/world/item/ItemStack", "java/util/NoSuchElementException", "net/minecraft/resources/Identifier"},
                0, new Object[]{}));
        il.add(new LdcInsnNode("minecraft"));
        il.add(new InsnNode(Opcodes.ARETURN));

        cn.methods.add(h);
        pending++;
        return true;
    }

    static boolean patchJadeFluidClient(ClassNode cn) {
        String helper = "oalgo$bucketIcon";
        if (hasMethod(cn, helper)) {
            already++;
            return false;
        }
        String field = "OALGO$BUCKET_ICON";
        String itemStackDesc = "Lnet/minecraft/world/item/ItemStack;";
        MethodNode m = reqMethod(cn, "lambda$appendTooltip$0",
                "(ZLsnownee/jade/api/config/IPluginConfig;Lsnownee/jade/api/Accessor;Lsnownee/jade/api/ITooltip;Lsnownee/jade/api/view/ClientViewGroup;)V");
        int hits = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && "net/minecraft/world/item/ItemStack".equals(ti.desc)) {
                AbstractInsnNode n1 = nextReal(ti);
                AbstractInsnNode n2 = nextReal(n1);
                AbstractInsnNode n3 = nextReal(n2);
                if (n1 != null && n1.getOpcode() == Opcodes.DUP
                        && n2 instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC
                        && "net/minecraft/world/item/Items".equals(fi.owner) && "BUCKET".equals(fi.name)
                        && n3 instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESPECIAL
                        && "net/minecraft/world/item/ItemStack".equals(mi.owner) && "<init>".equals(mi.name)) {
                    ensureNoBranchInto(m, n1, n3);
                    m.instructions.insertBefore(ti, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, helper, "()" + itemStackDesc, false));
                    removeRange(m.instructions, ti, n3);
                    hits++;
                    break;
                }
            }
        }
        if (hits != 1) {
            throw new IllegalStateException("Expected 1 new ItemStack(Items.BUCKET) in FluidStorageProvider$Client, got " + hits);
        }
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, field, itemStackDesc, null, null));
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, helper, "()" + itemStackDesc, null, null);
        InsnList il = h.instructions;
        LabelNode lRet = new LabelNode();
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, field, itemStackDesc));
        il.add(new VarInsnNode(Opcodes.ASTORE, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lRet));
        il.add(new TypeInsnNode(Opcodes.NEW, "net/minecraft/world/item/ItemStack"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/item/Items", "BUCKET", "Lnet/minecraft/world/item/Item;"));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/world/item/ItemStack", "<init>", "(Lnet/minecraft/world/level/ItemLike;)V", false));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ASTORE, 0));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, field, itemStackDesc));
        il.add(lRet);
        il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"net/minecraft/world/item/ItemStack"}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(h);
        pending++;
        return true;
    }

    static boolean patchJadeItemTooltipProvider(ClassNode cn) {
        String helper = "oalgo$copyStrippedLines";
        if (hasMethod(cn, helper)) {
            already++;
            return false;
        }
        MethodNode m = reqMethod(cn, "appendTooltip",
                "(Lsnownee/jade/api/ITooltip;Lsnownee/jade/api/EntityAccessor;Lsnownee/jade/api/config/IPluginConfig;)V");
        AbstractInsnNode start = null, end = null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEINTERFACE
                    && "java/util/List".equals(mi.owner) && "stream".equals(mi.name) && "()Ljava/util/stream/Stream;".equals(mi.desc)) {
                start = mi;
                AbstractInsnNode cur = nextReal(mi);
                // map lambda, Stream.map, aload 6, requireNonNull, pop, forEach lambda, Stream.forEach
                for (int k = 0; k < 20 && cur != null; k++, cur = nextReal(cur)) {
                    if (cur instanceof MethodInsnNode mi2 && "java/util/stream/Stream".equals(mi2.owner) && "forEach".equals(mi2.name)) {
                        end = mi2;
                        break;
                    }
                }
                break;
            }
        }
        if (start == null || end == null) {
            throw new IllegalStateException("Could not locate Stream.map.forEach pipeline in ItemTooltipProvider.appendTooltip");
        }
        ensureNoBranchInto(m, start, end);
        m.instructions.insertBefore(start, new VarInsnNode(Opcodes.ALOAD, 6));
        m.instructions.insertBefore(start, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, helper, "(Ljava/util/List;Ljava/util/List;)V", false));
        removeRange(m.instructions, start, end);

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, helper, "(Ljava/util/List;Ljava/util/List;)V", null, null);
        InsnList il = h.instructions;
        LabelNode lLoop = new LabelNode(), lEnd = new LabelNode(), lAdd = new LabelNode();
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        il.add(new VarInsnNode(Opcodes.ISTORE, 3));
        il.add(lLoop);
        il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{"java/util/List", "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lEnd));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/network/chat/Component"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/network/chat/Component", "getString", "()Ljava/lang/String;", true));
        il.add(new InsnNode(Opcodes.POP));
        // Reuse existing lambda$appendTooltip$0(Component)Component exact behavior (strip TextColor only if non-null)
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "lambda$appendTooltip$0",
                "(Lnet/minecraft/network/chat/Component;)Lnet/minecraft/network/chat/Component;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(lAdd);
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new IincInsnNode(2, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        il.add(lEnd);
        il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{"java/util/List", "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));
        // Remove the redundant getString/POP above so we don't do extra work per line
        for (AbstractInsnNode x = h.instructions.getFirst(); x != null; x = x.getNext()) {
            if (x instanceof MethodInsnNode mi && "getString".equals(mi.name)) {
                AbstractInsnNode prev = x.getPrevious();
                AbstractInsnNode next = x.getNext();
                h.instructions.remove(prev);
                h.instructions.remove(x);
                h.instructions.remove(next);
                break;
            }
        }
        cn.methods.add(h);
        pending++;
        return true;
    }

    // -----------------------------------------------------------------------
    // 2. JOURNEYMAP
    // -----------------------------------------------------------------------

    static final String JM_TEX_HANDLE = "net/minecraft/client/renderer/texture/TextureHandle";
    static final String JM_DYN_TEX = "journeymap/client/texture/JmDynamicTexture";
    static final String JM_TEX_CACHE = "journeymap/client/texture/TextureCache";
    static final String NATIVE_IMG = "com/mojang/blaze3d/platform/NativeImage";

    static void addAsJmDynTexHelper(ClassNode cn) {
        String name = "oalgo$asJmDynTex";
        if (hasMethod(cn, name)) return;
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                name, "(L" + JM_TEX_HANDLE + ";)L" + JM_DYN_TEX + ";", null, null);
        InsnList il = h.instructions;
        LabelNode lNull = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, JM_DYN_TEX));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNull));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, JM_DYN_TEX));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(lNull);
        il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{JM_TEX_HANDLE}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(h);
    }

    static boolean patchJmMobIconCache(ClassNode cn) {
        if (hasMethod(cn, "oalgo$asJmDynTex")) {
            already++;
            return false;
        }
        addAsJmDynTexHelper(cn);

        // Helper: safe getPixels(TextureHandle) -> NativeImage (null if non-JmDynamicTexture)
        String safePx = "oalgo$safeGetPixels";
        MethodNode pxH = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                safePx, "(L" + JM_TEX_HANDLE + ";)L" + NATIVE_IMG + ";", null, null);
        {
            InsnList il = pxH.instructions;
            LabelNode lNull = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new TypeInsnNode(Opcodes.INSTANCEOF, JM_DYN_TEX));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lNull));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, JM_DYN_TEX));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, JM_DYN_TEX, "getPixels", "()L" + NATIVE_IMG + ";", false));
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(lNull);
            il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{JM_TEX_HANDLE}, 0, new Object[]{}));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new InsnNode(Opcodes.ARETURN));
        }
        cn.methods.add(pxH);

        // Helper: safe Cobblemon NPC icon pipeline (returns null if non-JmDynamicTexture or null pixels)
        String safeNpc = "oalgo$safeNpcIcon";
        MethodNode npcH = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                safeNpc, "(L" + JM_TEX_HANDLE + ";)L" + NATIVE_IMG + ";", null, null);
        {
            InsnList il = npcH.instructions;
            LabelNode lNull = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, safePx, "(L" + JM_TEX_HANDLE + ";)L" + NATIVE_IMG + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lNull));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "journeymap/client/texture/IgnSkin", "cropToFace", "(L" + NATIVE_IMG + ";)L" + NATIVE_IMG + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "cropImage", "(L" + NATIVE_IMG + ";)L" + NATIVE_IMG + ";", false));
            il.add(new InsnNode(Opcodes.ICONST_4));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "resizeImage", "(L" + NATIVE_IMG + ";IZ)L" + NATIVE_IMG + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "maskImage", "(L" + NATIVE_IMG + ";)V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(lNull);
            il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{JM_TEX_HANDLE, NATIVE_IMG}, 0, new Object[]{}));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new InsnNode(Opcodes.ARETURN));
        }
        cn.methods.add(npcH);

        int replaced = 0;
        for (MethodNode m : cn.methods) {
            if (m.name.startsWith("oalgo$")) continue;
            List<AbstractInsnNode> targets = new ArrayList<>();
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                        && JM_TEX_CACHE.equals(mi.owner) && "getTexture".equals(mi.name)
                        && ("(Lnet/minecraft/resources/Identifier;)L" + JM_TEX_HANDLE + ";").equals(mi.desc)) {
                    AbstractInsnNode nxt = nextReal(mi);
                    if (nxt instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.CHECKCAST && JM_DYN_TEX.equals(ti.desc)) {
                        targets.add(ti);
                    }
                }
            }
            for (TypeInsnNode ti : toTypeList(targets)) {
                if ("ensureMobIconsLoaded".equals(m.name)) {
                    AbstractInsnNode gp = nextReal(ti);
                    if (!(gp instanceof MethodInsnNode mi && "getPixels".equals(mi.name))) {
                        throw new IllegalStateException("Unexpected ensureMobIconsLoaded MobIconMask sequence");
                    }
                    ensureNoBranchInto(m, ti, gp);
                    m.instructions.insertBefore(ti, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, safePx, "(L" + JM_TEX_HANDLE + ";)L" + NATIVE_IMG + ";", false));
                    removeRange(m.instructions, ti, gp);
                    replaced++;
                } else if ("addIconIfMissing".equals(m.name)) {
                    AbstractInsnNode a1 = nextReal(ti); // astore 17 or astore 8
                    AbstractInsnNode a2 = nextReal(a1); // aload 17 if Cobblemon
                    AbstractInsnNode a3 = nextReal(a2); // getPixels if Cobblemon
                    if (a1 instanceof VarInsnNode v1 && v1.getOpcode() == Opcodes.ASTORE
                            && a2 instanceof VarInsnNode v2 && v2.getOpcode() == Opcodes.ALOAD && v2.var == v1.var
                            && a3 instanceof MethodInsnNode m3 && "getPixels".equals(m3.name)) {
                        // Cobblemon NPC branch: replace checkcast..maskImage with safeNpcIcon
                        AbstractInsnNode end = a3;
                        for (int k = 0; k < 15 && end != null; k++, end = nextReal(end)) {
                            if (end instanceof MethodInsnNode mm && "maskImage".equals(mm.name)) break;
                        }
                        if (!(end instanceof MethodInsnNode mm && "maskImage".equals(mm.name))) {
                            throw new IllegalStateException("Could not find maskImage end in Cobblemon branch of addIconIfMissing");
                        }
                        ensureNoBranchInto(m, ti, end);
                        m.instructions.insertBefore(ti, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, safeNpc, "(L" + JM_TEX_HANDLE + ";)L" + NATIVE_IMG + ";", false));
                        m.instructions.insertBefore(ti, new VarInsnNode(Opcodes.ASTORE, 2));
                        removeRange(m.instructions, ti, end);
                        replaced++;
                    } else {
                        m.instructions.set(ti, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$asJmDynTex", "(L" + JM_TEX_HANDLE + ";)L" + JM_DYN_TEX + ";", false));
                        replaced++;
                    }
                } else {
                    m.instructions.set(ti, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$asJmDynTex", "(L" + JM_TEX_HANDLE + ";)L" + JM_DYN_TEX + ";", false));
                    replaced++;
                }
            }
        }
        if (replaced != 5) {
            throw new IllegalStateException("Expected 5 JmDynamicTexture casts in MobIconCache, got " + replaced);
        }
        pending++;
        return true;
    }

    static List<TypeInsnNode> toTypeList(List<AbstractInsnNode> nodes) {
        List<TypeInsnNode> out = new ArrayList<>(nodes.size());
        for (AbstractInsnNode n : nodes) out.add((TypeInsnNode) n);
        return out;
    }

    static boolean patchJmGridEditorPopup(ClassNode cn) {
        if (hasMethod(cn, "oalgo$asJmDynTex")) {
            already++;
            return false;
        }
        addAsJmDynTexHelper(cn);
        int replaced = 0;
        for (MethodNode m : cn.methods) {
            if (m.name.startsWith("oalgo$")) continue;
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                        && JM_TEX_CACHE.equals(mi.owner) && "getTexture".equals(mi.name)) {
                    AbstractInsnNode nxt = nextReal(mi);
                    if (nxt instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.CHECKCAST && JM_DYN_TEX.equals(ti.desc)) {
                        m.instructions.set(ti, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$asJmDynTex", "(L" + JM_TEX_HANDLE + ";)L" + JM_DYN_TEX + ";", false));
                        replaced++;
                    }
                }
            }
        }
        if (replaced != 1) {
            throw new IllegalStateException("Expected 1 JmDynamicTexture cast in GridEditorPopup, got " + replaced);
        }
        // Guard checkColorPicker against null colorPickerTex via wrapper (0 StackMapFrame changes in original body)
        MethodNode orig = reqMethod(cn, "checkColorPicker", "(DD)V");
        String impl = "oalgo$checkColorPickerImpl";
        orig.name = impl;
        orig.access = Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC;
        MethodNode wrap = new MethodNode(Opcodes.ACC_PROTECTED, "checkColorPicker", "(DD)V", null, null);
        InsnList il = wrap.instructions;
        LabelNode lOk = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "colorPickerTex", "L" + JM_DYN_TEX + ";"));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lOk));
        il.add(new InsnNode(Opcodes.RETURN));
        il.add(lOk);
        il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{cn.name, Opcodes.DOUBLE, Opcodes.DOUBLE}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.DLOAD, 1));
        il.add(new VarInsnNode(Opcodes.DLOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, impl, "(DD)V", false));
        il.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(wrap);
        pending++;
        return true;
    }

    static boolean patchJmWaypointPanel(ClassNode cn) {
        String helper = "oalgo$drawMobIconBg";
        if (hasMethod(cn, helper)) {
            already++;
            return false;
        }
        MethodNode m = reqMethod(cn, "extractItem",
                "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;Ljourneymap/client/ui/component/Slot;)V");
        AbstractInsnNode start = null, end = null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC
                    && JM_TEX_CACHE.equals(fi.owner) && "MobIconBG".equals(fi.name)) {
                AbstractInsnNode n1 = nextReal(fi);
                AbstractInsnNode n2 = nextReal(n1);
                if (n1 instanceof MethodInsnNode mi && "getTexture".equals(mi.name)
                        && n2 instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.CHECKCAST && JM_DYN_TEX.equals(ti.desc)) {
                    start = fi;
                    for (AbstractInsnNode cur = n2; cur != null; cur = nextReal(cur)) {
                        if (cur instanceof MethodInsnNode mm && "journeymap/client/render/draw/DrawUtil".equals(mm.owner) && "drawColoredTexture".equals(mm.name)) {
                            end = mm;
                            break;
                        }
                    }
                    break;
                }
            }
        }
        if (start == null || end == null) {
            throw new IllegalStateException("Could not locate MobIconBG block in WaypointPanel.extractItem");
        }
        ensureNoBranchInto(m, start, end);
        // Replace entire MobIconBG fetch + cast + drawColoredTexture with helper(graphics, cx, cy, scale)
        m.instructions.insertBefore(start, new VarInsnNode(Opcodes.ALOAD, 1));
        m.instructions.insertBefore(start, new VarInsnNode(Opcodes.ILOAD, 14));
        m.instructions.insertBefore(start, new VarInsnNode(Opcodes.ILOAD, 15));
        m.instructions.insertBefore(start, new VarInsnNode(Opcodes.FLOAD, 13));
        m.instructions.insertBefore(start, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, helper,
                "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;IIF)V", false));
        removeRange(m.instructions, start, end);

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, helper,
                "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;IIF)V", null, null);
        InsnList il = h.instructions;
        LabelNode lRet = new LabelNode();
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, JM_TEX_CACHE, "MobIconBG", "Lnet/minecraft/resources/Identifier;"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, JM_TEX_CACHE, "getTexture", "(Lnet/minecraft/resources/Identifier;)L" + JM_TEX_HANDLE + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, JM_DYN_TEX));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, JM_DYN_TEX));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, JM_DYN_TEX, "getPixels", "()L" + NATIVE_IMG + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, NATIVE_IMG, "getWidth", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, NATIVE_IMG, "getHeight", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 7));
        // float x = cx - w * scale / 2f; float y = cy - h * scale / 2f;
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new InsnNode(Opcodes.I2F));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new InsnNode(Opcodes.I2F));
        il.add(new VarInsnNode(Opcodes.FLOAD, 3));
        il.add(new InsnNode(Opcodes.FMUL));
        il.add(new InsnNode(Opcodes.FCONST_2));
        il.add(new InsnNode(Opcodes.FDIV));
        il.add(new InsnNode(Opcodes.FSUB));
        il.add(new VarInsnNode(Opcodes.FSTORE, 8));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new InsnNode(Opcodes.I2F));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new InsnNode(Opcodes.I2F));
        il.add(new VarInsnNode(Opcodes.FLOAD, 3));
        il.add(new InsnNode(Opcodes.FMUL));
        il.add(new InsnNode(Opcodes.FCONST_2));
        il.add(new InsnNode(Opcodes.FDIV));
        il.add(new InsnNode(Opcodes.FSUB));
        il.add(new VarInsnNode(Opcodes.FSTORE, 9));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, JM_TEX_CACHE, "MobIconBG", "Lnet/minecraft/resources/Identifier;"));
        il.add(new LdcInsnNode(16711680));
        il.add(new LdcInsnNode(0.4f));
        il.add(new VarInsnNode(Opcodes.FLOAD, 8));
        il.add(new InsnNode(Opcodes.F2D));
        il.add(new VarInsnNode(Opcodes.FLOAD, 9));
        il.add(new InsnNode(Opcodes.F2D));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new InsnNode(Opcodes.I2D));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new InsnNode(Opcodes.I2D));
        il.add(new VarInsnNode(Opcodes.FLOAD, 3));
        il.add(new InsnNode(Opcodes.DCONST_0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "journeymap/client/render/draw/DrawUtil", "drawColoredTexture",
                "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;Lnet/minecraft/resources/Identifier;IFDDDDFD)V", false));
        il.add(lRet);
        il.add(new FrameNode(Opcodes.F_NEW, 4,
                new Object[]{"net/minecraft/client/gui/GuiGraphicsExtractor", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.FLOAT},
                0, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(h);
        pending++;
        return true;
    }

    static boolean patchJmWorldData(ClassNode cn) {
        if (hasField(cn, "OALGO$NON_WORD")) {
            already++;
            return false;
        }
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, "OALGO$NON_WORD", "Ljava/util/regex/Pattern;", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC, "oalgo$lastSysFmt", "Ljava/lang/String;", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC, "oalgo$sysDtf", "Ljava/time/format/DateTimeFormatter;", null, null));

        // 1. Replace getServerName() replaceAll("\\W+", "~") and replaceAll("~", "")
        MethodNode gsn = reqMethod(cn, "getServerName", "()Ljava/lang/String;");
        int nonWordHits = 0, tildeHits = 0;
        for (AbstractInsnNode n = gsn.instructions.getFirst(); n != null; ) {
            AbstractInsnNode next = n.getNext();
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && "java/lang/String".equals(mi.owner) && "replaceAll".equals(mi.name)
                    && "(Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;".equals(mi.desc)) {
                AbstractInsnNode p2 = prevReal(mi);
                AbstractInsnNode p1 = prevReal(p2);
                if (p1 instanceof LdcInsnNode l1 && p2 instanceof LdcInsnNode l2) {
                    if ("\\W+".equals(l1.cst) && "~".equals(l2.cst)) {
                        ensureNoBranchInto(gsn, p1, mi);
                        gsn.instructions.insertBefore(p1, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$replaceNonWord", "(Ljava/lang/String;)Ljava/lang/String;", false));
                        removeRange(gsn.instructions, p1, mi);
                        nonWordHits++;
                    } else if ("~".equals(l1.cst) && "".equals(l2.cst)) {
                        ensureNoBranchInto(gsn, p1, mi);
                        gsn.instructions.insertBefore(p1, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$stripTilde", "(Ljava/lang/String;)Ljava/lang/String;", false));
                        removeRange(gsn.instructions, p1, mi);
                        tildeHits++;
                    }
                }
            }
            n = next;
        }
        if (nonWordHits < 1 || tildeHits < 1) {
            throw new IllegalStateException("Unexpected replaceAll counts in WorldData.getServerName: nw=" + nonWordHits + " tilde=" + tildeHits);
        }

        // Helper oalgo$replaceNonWord(String) -> String (lazy compiles Pattern once)
        {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                    "oalgo$replaceNonWord", "(Ljava/lang/String;)Ljava/lang/String;", null, null);
            InsnList il = h.instructions;
            LabelNode lOk = new LabelNode();
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "OALGO$NON_WORD", "Ljava/util/regex/Pattern;"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, lOk));
            il.add(new LdcInsnNode("\\W+"));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/regex/Pattern", "compile", "(Ljava/lang/String;)Ljava/util/regex/Pattern;", false));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "OALGO$NON_WORD", "Ljava/util/regex/Pattern;"));
            il.add(lOk);
            il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{"java/lang/String", "java/util/regex/Pattern"}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/regex/Pattern", "matcher", "(Ljava/lang/CharSequence;)Ljava/util/regex/Matcher;", false));
            il.add(new LdcInsnNode("~"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/regex/Matcher", "replaceAll", "(Ljava/lang/String;)Ljava/lang/String;", false));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(h);
        }
        // Helper oalgo$stripTilde(String) -> String (literal replace, zero regex)
        {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                    "oalgo$stripTilde", "(Ljava/lang/String;)Ljava/lang/String;", null, null);
            InsnList il = h.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new LdcInsnNode("~"));
            il.add(new LdcInsnNode(""));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "replace", "(Ljava/lang/CharSequence;Ljava/lang/CharSequence;)Ljava/lang/String;", false));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(h);
        }

        // 2. Replace getSystemTime() with cached DateTimeFormatter (fallback to SimpleDateFormat on IllegalArgumentException)
        MethodNode gst = reqMethod(cn, "getSystemTime", "()Ljava/lang/String;");
        gst.instructions.clear();
        gst.tryCatchBlocks.clear();
        gst.localVariables = null;
        {
            InsnList il = gst.instructions;
            LabelNode lFmt = new LabelNode(), lTryS = new LabelNode(), lTryE = new LabelNode(), lCatch = new LabelNode();
            gst.tryCatchBlocks.add(new TryCatchBlockNode(lTryS, lTryE, lCatch, "java/lang/IllegalArgumentException"));

            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "journeymap/client/JourneymapClient", "getInstance", "()Ljourneymap/client/JourneymapClient;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "journeymap/client/JourneymapClient", "getActiveMiniMapProperties", "()Ljourneymap/client/properties/MiniMapProperties;", false));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, "journeymap/client/properties/MiniMapProperties", "systemTimeRealFormat", "Ljourneymap/common/properties/config/StringField;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "journeymap/common/properties/config/StringField", "get", "()Ljava/lang/String;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 0));

            il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$sysDtf", "Ljava/time/format/DateTimeFormatter;"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lTryS));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$lastSysFmt", "Ljava/lang/String;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lFmt));

            il.add(lTryS);
            il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{"java/lang/String", "java/time/format/DateTimeFormatter"}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/time/format/DateTimeFormatter", "ofPattern", "(Ljava/lang/String;)Ljava/time/format/DateTimeFormatter;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$lastSysFmt", "Ljava/lang/String;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$sysDtf", "Ljava/time/format/DateTimeFormatter;"));
            il.add(lTryE);

            il.add(lFmt);
            il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{"java/lang/String", "java/time/format/DateTimeFormatter"}, 0, new Object[]{}));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/time/ZonedDateTime", "now", "()Ljava/time/ZonedDateTime;", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/time/ZonedDateTime", "format", "(Ljava/time/format/DateTimeFormatter;)Ljava/lang/String;", false));
            il.add(new InsnNode(Opcodes.ARETURN));

            il.add(lCatch);
            il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{"java/lang/String", "java/time/format/DateTimeFormatter"}, 1, new Object[]{"java/lang/IllegalArgumentException"}));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new TypeInsnNode(Opcodes.NEW, "java/text/SimpleDateFormat"));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/text/SimpleDateFormat", "<init>", "(Ljava/lang/String;)V", false));
            il.add(new TypeInsnNode(Opcodes.NEW, "java/util/Date"));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/Date", "<init>", "()V", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/text/DateFormat", "format", "(Ljava/util/Date;)Ljava/lang/String;", false));
            il.add(new InsnNode(Opcodes.ARETURN));
        }
        pending++;
        return true;
    }

    static boolean patchJmPrintStackTrace(ClassNode cn, String methodName, String label) {
        String helper = "oalgo$logRenderErr";
        if (hasMethod(cn, helper)) {
            already++;
            return false;
        }
        int hits = 0;
        for (MethodNode m : cn.methods) {
            if (!methodName.equals(m.name)) continue;
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                        && "printStackTrace".equals(mi.name) && "()V".equals(mi.desc)) {
                    m.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, helper, "(Ljava/lang/Throwable;)V", false));
                    hits++;
                }
            }
        }
        if (hits < 1) {
            throw new IllegalStateException("Expected printStackTrace() in " + cn.name + "." + methodName + ", got " + hits);
        }
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                helper, "(Ljava/lang/Throwable;)V", null, null);
        InsnList il = h.instructions;
        il.add(new LdcInsnNode(label));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "journeymap/client/log/JMLogger", "throwLogOnce",
                "(Ljava/lang/String;Ljava/lang/Throwable;)V", false));
        il.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(h);
        pending++;
        return true;
    }

    // -----------------------------------------------------------------------
    // 3. ICEBERG (ItemBordersConfig + ItemBorders)
    // -----------------------------------------------------------------------

    static boolean patchItemBordersConfig(ClassNode cn) {
        if (hasMethod(cn, "oalgo$boundedPut")) {
            already++;
            return false;
        }
        String pairDesc = "Lcom/mojang/datafixers/util/Pair;";
        String itemKeyOwner = "com/anthonyhilyard/itemborders/config/ItemBordersConfig$ItemKey";
        String patchedMapOwner = "net/minecraft/core/component/PatchedDataComponentMap";
        MethodNode m = reqMethod(cn, "oalgo$origGetBorderColorForItem",
                "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/core/HolderLookup$Provider;)" + pairDesc);

        // 1. Replace unconditional PatchedDataComponentMap copy in ItemKey probe with direct stack.getComponents()
        int copyRemoved = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && patchedMapOwner.equals(ti.desc)) {
                AbstractInsnNode n1 = nextReal(ti); // dup
                AbstractInsnNode n2 = nextReal(n1); // aload 1
                AbstractInsnNode n3 = nextReal(n2); // getComponents
                AbstractInsnNode n4 = nextReal(n3); // invokespecial <init>(DataComponentMap)
                if (n1 != null && n1.getOpcode() == Opcodes.DUP
                        && n2 instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 1
                        && n3 instanceof MethodInsnNode g && "getComponents".equals(g.name)
                        && n4 instanceof MethodInsnNode init && "<init>".equals(init.name) && patchedMapOwner.equals(init.owner)) {
                    ensureNoBranchInto(m, ti, n4);
                    // keep only: aload 1; invokevirtual getComponents
                    m.instructions.remove(ti);
                    m.instructions.remove(n1);
                    m.instructions.remove(n4);
                    copyRemoved++;
                    break;
                }
            }
        }
        if (copyRemoved != 1) {
            throw new IllegalStateException("Expected 1 PatchedDataComponentMap copy in oalgo$origGetBorderColorForItem, got " + copyRemoved);
        }

        // 2. Route all cachedCustomBorders.put(ItemKey, Pair) through oalgo$boundedPut (snapshots PatchedDataComponentMap on miss + caps at 1024)
        int putHits = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEINTERFACE
                    && "java/util/Map".equals(mi.owner) && "put".equals(mi.name)
                    && "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;".equals(mi.desc)) {
                m.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$boundedPut",
                        "(Ljava/util/Map;Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
                putHits++;
            }
        }
        if (putHits < 1) {
            throw new IllegalStateException("Expected cachedCustomBorders.put sites in oalgo$origGetBorderColorForItem");
        }

        // 3. Defer manualBorders Pair(lambda, lambda) allocation until Selectors.itemMatches succeeds (skip allocation when color == null or non-matching)
        // Pattern in bytecode:
        //   aload 6; invokestatic getColor -> astore 7
        //   new Pair; dup; aload 7; indy #2; aload 7; indy #3; invokespecial Pair.<init>; astore 8
        //   aload 7; ifnonnull ...
        int deferred = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && "com/mojang/datafixers/util/Pair".equals(ti.desc)) {
                AbstractInsnNode dup = nextReal(ti);
                AbstractInsnNode a7a = nextReal(dup);
                AbstractInsnNode ind1 = nextReal(a7a);
                AbstractInsnNode a7b = nextReal(ind1);
                AbstractInsnNode ind2 = nextReal(a7b);
                AbstractInsnNode init = nextReal(ind2);
                AbstractInsnNode st8 = nextReal(init);
                if (dup != null && dup.getOpcode() == Opcodes.DUP
                        && a7a instanceof VarInsnNode va && va.var == 7
                        && ind1 instanceof InvokeDynamicInsnNode
                        && a7b instanceof VarInsnNode vb && vb.var == 7
                        && ind2 instanceof InvokeDynamicInsnNode
                        && init instanceof MethodInsnNode mi && "com/mojang/datafixers/util/Pair".equals(mi.owner) && "<init>".equals(mi.name)
                        && st8 instanceof VarInsnNode vs && vs.getOpcode() == Opcodes.ASTORE && vs.var == 8) {
                    ensureNoBranchInto(m, ti, st8);
                    // Wait: replace pair construction with aconst_null; astore 8, and replace every subsequent `aload 8` before `astore 8` with `aload 7; invokestatic oalgo$pairFor(TextColor)`.
                    // Actually even cleaner: keep `aload 8` only after itemMatches; replace each `aload 8` up to the end of the manualBorders loop!
                    AbstractInsnNode scan = st8.getNext();
                    int aload8Replaced = 0;
                    while (scan != null) {
                        if (scan instanceof VarInsnNode vv && vv.getOpcode() == Opcodes.ASTORE && vv.var == 8) break;
                        if (scan instanceof VarInsnNode vv && vv.getOpcode() == Opcodes.ALOAD && vv.var == 8) {
                            // Verify it's one of the 4 match/return uses inside manualBorders
                            m.instructions.insertBefore(vv, new VarInsnNode(Opcodes.ALOAD, 7));
                            AbstractInsnNode nextScan = vv.getNext();
                            m.instructions.set(vv, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$pairFor",
                                    "(Lnet/minecraft/network/chat/TextColor;)" + pairDesc, false));
                            aload8Replaced++;
                            scan = nextScan;
                            continue;
                        }
                        scan = scan.getNext();
                    }
                    // Replace new Pair..astore 8 with aconst_null; astore 8
                    m.instructions.insertBefore(ti, new InsnNode(Opcodes.ACONST_NULL));
                    m.instructions.insertBefore(ti, new VarInsnNode(Opcodes.ASTORE, 8));
                    removeRange(m.instructions, ti, st8);
                    // Wait: pairFor could be called twice (put + return) for the same winning item — reuse via store!
                    // Actually, inside the 2 winning branches, put then return only fires ONCE per lookup (on cache miss),
                    // so creating Pair once in oalgo$pairFor and caching it is even simpler: only 1 call on match if we store into slot 8?
                    // Zero overhead for non-matches (99%+ of loop iterations). Keep 2 tiny calls or reuse in pairFor.
                    if (aload8Replaced < 2) {
                        throw new IllegalStateException("Expected >=2 aload 8 uses in manualBorders loop, got " + aload8Replaced);
                    }
                    deferred++;
                    break;
                }
            }
        }
        if (deferred != 1) {
            throw new IllegalStateException("Expected 1 eager manualBorders Pair allocation in ItemBordersConfig, got " + deferred);
        }

        // Helper: oalgo$boundedPut(Map, Object, Object) -> Object
        {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                    "oalgo$boundedPut", "(Ljava/util/Map;Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", null, null);
            InsnList il = h.instructions;
            LabelNode lNoClear = new LabelNode(), lPut = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "size", "()I", true));
            il.add(new IntInsnNode(Opcodes.SIPUSH, 1024));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPLT, lNoClear));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "containsKey", "(Ljava/lang/Object;)Z", true));
            il.add(new JumpInsnNode(Opcodes.IFNE, lNoClear));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "clear", "()V", true));
            il.add(lNoClear);
            il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{"java/util/Map", "java/lang/Object", "java/lang/Object"}, 0, new Object[]{}));
            // Snapshot PatchedDataComponentMap on cache miss only if key is ItemKey
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new TypeInsnNode(Opcodes.INSTANCEOF, itemKeyOwner));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lPut));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, itemKeyOwner));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new TypeInsnNode(Opcodes.NEW, itemKeyOwner));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, itemKeyOwner, "item", "()Lnet/minecraft/world/item/Item;", false));
            il.add(new TypeInsnNode(Opcodes.NEW, patchedMapOwner));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, itemKeyOwner, "components", "()Lnet/minecraft/core/component/DataComponentMap;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, patchedMapOwner, "<init>", "(Lnet/minecraft/core/component/DataComponentMap;)V", false));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, itemKeyOwner, "<init>", "(Lnet/minecraft/world/item/Item;Lnet/minecraft/core/component/DataComponentMap;)V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(lPut);
            il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{"java/util/Map", "java/lang/Object", "java/lang/Object"}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(h);
        }

        // Helper: oalgo$pairFor(TextColor) -> Pair<Supplier<Integer>, Supplier<Integer>>
        {
            cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, "oalgo$colorCache", "Ljava/util/concurrent/ConcurrentHashMap;", null, null));
            // Find oalgo$colorVal helper avoiding bootstrap duplication — wrap TextColor.getValue() via lambda-free Integer cached supplier!
            // Actually use java.util.function.Supplier via existing static lambda? Better: reuse oalgo$getColorVal or a static Supplier field?
            // Simplest zero-bootstrap: store Pair<Supplier<Integer>, Supplier<Integer>>? Wait — we can invoke existing bsm on lambda!
            // Find exact InvokeDynamic pair args we saved? Let's grab the TextColor Integer.valueOf via ConcurrentHashMap cache? Still needs Supplier.
            // Easy: reuse Java's existing ItemBordersConfig lambda$oalgo$origGetBorderColorForItem$0? Even simpler:
            // Scan cn.methods for (TextColor)Integer static lambda generated by javac!
            String tcLambda = null;
            for (MethodNode mm : cn.methods) {
                if ((mm.access & Opcodes.ACC_STATIC) != 0
                        && "(Lnet/minecraft/network/chat/TextColor;)Ljava/lang/Integer;".equals(mm.desc)) {
                    tcLambda = mm.name;
                    break;
                }
            }
            if (tcLambda == null) {
                throw new IllegalStateException("No (TextColor)Integer lambda helper found in ItemBordersConfig");
            }
            Handle bsm = new Handle(Opcodes.H_INVOKESTATIC, "java/lang/invoke/LambdaMetafactory", "metafactory",
                    "(Ljava/lang/invoke/MethodHandles$Lookup;Ljava/lang/String;Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodHandle;Ljava/lang/invoke/MethodType;)Ljava/lang/invoke/CallSite;", false);
            Handle impl = new Handle(Opcodes.H_INVOKESTATIC, cn.name, tcLambda, "(Lnet/minecraft/network/chat/TextColor;)Ljava/lang/Integer;", false);
            Type objSupplier = Type.getType("()Ljava/lang/Object;");
            Type intSupplier = Type.getType("()Ljava/lang/Integer;");

            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                    "oalgo$pairFor", "(Lnet/minecraft/network/chat/TextColor;)" + pairDesc, null, null);
            InsnList il = h.instructions;
            LabelNode lOk = new LabelNode(), lRet = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, lOk));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(lOk);
            il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"net/minecraft/network/chat/TextColor"}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InvokeDynamicInsnNode("get", "(Lnet/minecraft/network/chat/TextColor;)Ljava/util/function/Supplier;", bsm, objSupplier, impl, intSupplier));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new TypeInsnNode(Opcodes.NEW, "com/mojang/datafixers/util/Pair"));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "com/mojang/datafixers/util/Pair", "<init>", "(Ljava/lang/Object;Ljava/lang/Object;)V", false));
            il.add(lRet);
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(h);
        }

        // Remove unused field we didn't need
        cn.fields.removeIf(f -> "oalgo$colorCache".equals(f.name));

        pending++;
        return true;
    }

    static boolean patchItemBordersRender(ClassNode cn) {
        if (hasMethod(cn, "oalgo$whitePair")) {
            already++;
            return false;
        }
        String cfgOwner = "com/anthonyhilyard/itemborders/config/ItemBordersConfig";
        String pairDesc = "Lcom/mojang/datafixers/util/Pair;";
        MethodNode m = reqMethod(cn, "render", "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;Lnet/minecraft/world/item/ItemStack;II)V");

        // Save lambda$render$0 BSM/Handle for lazy OALGO$WHITE_PAIR
        InvokeDynamicInsnNode whiteIndy = null;
        int pairReplaced = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && "com/mojang/datafixers/util/Pair".equals(ti.desc)) {
                AbstractInsnNode dup = nextReal(ti);
                AbstractInsnNode i1 = nextReal(dup);
                AbstractInsnNode i2 = nextReal(i1);
                AbstractInsnNode init = nextReal(i2);
                if (dup != null && dup.getOpcode() == Opcodes.DUP
                        && i1 instanceof InvokeDynamicInsnNode ind1
                        && i2 instanceof InvokeDynamicInsnNode
                        && init instanceof MethodInsnNode mi && "<init>".equals(mi.name)) {
                    whiteIndy = new InvokeDynamicInsnNode(ind1.name, ind1.desc, ind1.bsm, ind1.bsmArgs);
                    ensureNoBranchInto(m, ti, init);
                    m.instructions.insertBefore(ti, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$whitePair", "()" + pairDesc, false));
                    removeRange(m.instructions, ti, init);
                    pairReplaced++;
                    break;
                }
            }
        }
        if (pairReplaced != 1 || whiteIndy == null) {
            throw new IllegalStateException("Expected 1 null-fallback Pair in ItemBorders.render, got " + pairReplaced);
        }

        // Cache ItemBordersConfig.getInstance() into local slot 15 (replaces 4 redundant Map.get lookups)
        int cfgHits = 0;
        int firstCfgIdx = -1;
        List<AbstractInsnNode> cfgNodes = new ArrayList<>();
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && cfgOwner.equals(mi.owner) && "getInstance".equals(mi.name)) {
                cfgNodes.add(mi);
            }
        }
        if (cfgNodes.size() < 2) {
            throw new IllegalStateException("Expected >=2 ItemBordersConfig.getInstance() calls in ItemBorders.render, got " + cfgNodes.size());
        }
        // First one stores into slot 15 via DUP + ASTORE 15
        AbstractInsnNode firstCfg = cfgNodes.get(0);
        m.instructions.insert(firstCfg, new VarInsnNode(Opcodes.ASTORE, 15));
        m.instructions.insert(firstCfg, new InsnNode(Opcodes.DUP));
        firstCfgIdx = m.instructions.indexOf(firstCfg) + 2;
        for (int i = 1; i < cfgNodes.size(); i++) {
            m.instructions.set(cfgNodes.get(i), new VarInsnNode(Opcodes.ALOAD, 15));
            cfgHits++;
        }
        addLocalEntryToExpandedFrames(m, firstCfgIdx + 1, 15, cfgOwner);

        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, "OALGO$WHITE_PAIR", pairDesc, null, null));
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, "oalgo$whitePair", "()" + pairDesc, null, null);
        InsnList il = h.instructions;
        LabelNode lRet = new LabelNode();
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "OALGO$WHITE_PAIR", pairDesc));
        il.add(new VarInsnNode(Opcodes.ASTORE, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lRet));
        il.add(whiteIndy);
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new TypeInsnNode(Opcodes.NEW, "com/mojang/datafixers/util/Pair"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "com/mojang/datafixers/util/Pair", "<init>", "(Ljava/lang/Object;Ljava/lang/Object;)V", false));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ASTORE, 0));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "OALGO$WHITE_PAIR", pairDesc));
        il.add(lRet);
        il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"com/mojang/datafixers/util/Pair"}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(h);
        if (cfgHits < 1) throw new IllegalStateException("Expected reused getInstance calls");
        pending++;
        return true;
    }

    // -----------------------------------------------------------------------
    // 4. FANCYMENU (EventHandler pre-sorted COW snapshot)
    // -----------------------------------------------------------------------

    static boolean patchFancyMenuEventHandler(ClassNode cn) {
        if (hasField(cn, "oalgo$snapshots")) {
            already++;
            return false;
        }
        String lcOwner = "de/keksuccino/fancymenu/util/event/acara/EventHandler$ListenerContainer";
        String lcArrDesc = "[L" + lcOwner + ";";
        String chmOwner = "java/util/concurrent/ConcurrentHashMap";
        String chmDesc = "L" + chmOwner + ";";
        String eventBaseDesc = "Lde/keksuccino/fancymenu/util/event/acara/EventBase;";

        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC, "oalgo$snapshots", chmDesc, null, null));

        // 1. Initialize oalgo$snapshots in <init>()V
        MethodNode init = reqMethod(cn, "<init>", "()V");
        AbstractInsnNode ret = init.instructions.getLast();
        while (ret != null && ret.getOpcode() != Opcodes.RETURN) ret = ret.getPrevious();
        if (ret == null) throw new IllegalStateException("No RETURN in EventHandler.<init>");
        InsnList initAdd = new InsnList();
        initAdd.add(new VarInsnNode(Opcodes.ALOAD, 0));
        initAdd.add(new TypeInsnNode(Opcodes.NEW, chmOwner));
        initAdd.add(new InsnNode(Opcodes.DUP));
        initAdd.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, chmOwner, "<init>", "()V", false));
        initAdd.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "oalgo$snapshots", chmDesc));
        init.instructions.insertBefore(ret, initAdd);

        // 2. Helper: oalgo$rebuildSnapshot(Class)V (called inside synchronized(this.events))
        {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC, "oalgo$rebuildSnapshot", "(Ljava/lang/Class;)V", null, null);
            InsnList il = h.instructions;
            LabelNode lRemove = new LabelNode(), lOuter = new LabelNode(), lInner = new LabelNode(), lBreakInner = new LabelNode(), lStore = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "events", "Ljava/util/Map;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/List"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lRemove));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFNE, lRemove));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            il.add(new TypeInsnNode(Opcodes.ANEWARRAY, lcOwner));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "toArray", "([Ljava/lang/Object;)[Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, lcArrDesc));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            // Stable descending insertion sort by priority (exact match to lambda$postEvent$0)
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new VarInsnNode(Opcodes.ISTORE, 4));
            il.add(lOuter);
            il.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{cn.name, "java/lang/Class", "java/util/List", lcArrDesc, Opcodes.INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new InsnNode(Opcodes.ARRAYLENGTH));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lStore));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new InsnNode(Opcodes.AALOAD));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.ISUB));
            il.add(new VarInsnNode(Opcodes.ISTORE, 6));
            il.add(lInner);
            il.add(new FrameNode(Opcodes.F_NEW, 7, new Object[]{cn.name, "java/lang/Class", "java/util/List", lcArrDesc, Opcodes.INTEGER, lcOwner, Opcodes.INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 6));
            il.add(new JumpInsnNode(Opcodes.IFLT, lBreakInner));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ILOAD, 6));
            il.add(new InsnNode(Opcodes.AALOAD));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, lcOwner, "priority", "I"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, lcOwner, "priority", "I"));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lBreakInner));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ILOAD, 6));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.IADD));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ILOAD, 6));
            il.add(new InsnNode(Opcodes.AALOAD));
            il.add(new InsnNode(Opcodes.AASTORE));
            il.add(new IincInsnNode(6, -1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lInner));
            il.add(lBreakInner);
            il.add(new FrameNode(Opcodes.F_NEW, 7, new Object[]{cn.name, "java/lang/Class", "java/util/List", lcArrDesc, Opcodes.INTEGER, lcOwner, Opcodes.INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ILOAD, 6));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.IADD));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new InsnNode(Opcodes.AASTORE));
            il.add(new IincInsnNode(4, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lOuter));
            il.add(lStore);
            il.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{cn.name, "java/lang/Class", "java/util/List", lcArrDesc, Opcodes.INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "oalgo$snapshots", chmDesc));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, chmOwner, "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new InsnNode(Opcodes.RETURN));
            il.add(lRemove);
            il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{cn.name, "java/lang/Class", "java/util/List"}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "oalgo$snapshots", chmDesc));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, chmOwner, "remove", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(h);
        }

        // 3. Call oalgo$rebuildSnapshot(listener.eventType) inside registerListener(ListenerContainer) right after List.add
        MethodNode reg = reqMethod(cn, "registerListener", "(L" + lcOwner + ";)V");
        int regHits = 0;
        for (AbstractInsnNode n = reg.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEINTERFACE
                    && "java/util/List".equals(mi.owner) && "add".equals(mi.name)) {
                AbstractInsnNode pop = nextReal(mi);
                InsnList add = new InsnList();
                add.add(new VarInsnNode(Opcodes.ALOAD, 0));
                add.add(new VarInsnNode(Opcodes.ALOAD, 1));
                add.add(new FieldInsnNode(Opcodes.GETFIELD, lcOwner, "eventType", "Ljava/lang/Class;"));
                add.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, "oalgo$rebuildSnapshot", "(Ljava/lang/Class;)V", false));
                reg.instructions.insert(pop, add);
                regHits++;
                break;
            }
        }
        if (regHits != 1) throw new IllegalStateException("Expected List.add in EventHandler.registerListener");

        // 4. Rebuild snapshots inside unregisterListenersOf(Object) right before monitorexit (via helper oalgo$rebuildAllSnapshots)
        {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC, "oalgo$rebuildAllSnapshots", "()V", null, null);
            InsnList il = h.instructions;
            LabelNode lLoop = new LabelNode(), lDone = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "oalgo$snapshots", chmDesc));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, chmOwner, "clear", "()V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "events", "Ljava/util/Map;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "keySet", "()Ljava/util/Set;", true));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(lLoop);
            il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{cn.name, "java/util/Iterator"}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Class"));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, "oalgo$rebuildSnapshot", "(Ljava/lang/Class;)V", false));
            il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
            il.add(lDone);
            il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{cn.name, "java/util/Iterator"}, 0, new Object[]{}));
            il.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(h);
        }
        MethodNode unreg = reqMethod(cn, "unregisterListenersOf", "(Ljava/lang/Object;)V");
        int unregHits = 0;
        for (AbstractInsnNode n = unreg.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.MONITOREXIT) {
                AbstractInsnNode p = prevReal(n);
                AbstractInsnNode nx = nextReal(n);
                if (p instanceof VarInsnNode v && v.var == 2
                        && nx instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.GOTO) {
                    InsnList add = new InsnList();
                    add.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    add.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, "oalgo$rebuildAllSnapshots", "()V", false));
                    unreg.instructions.insertBefore(p, add);
                    unregHits++;
                }
            }
        }
        if (unregHits != 1) throw new IllegalStateException("Expected 1 normal monitorexit in unregisterListenersOf, got " + unregHits);

        // 5. Replace postEvent(EventBase) with lock-free snapshot array iteration
        MethodNode post = reqMethod(cn, "postEvent", "(" + eventBaseDesc + ")V");
        post.instructions.clear();
        post.tryCatchBlocks.clear();
        post.localVariables = null;
        {
            InsnList il = post.instructions;
            LabelNode lLoop = new LabelNode(), lEnd = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "oalgo$snapshots", chmDesc));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Object", "getClass", "()Ljava/lang/Class;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, chmOwner, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, lcArrDesc));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lEnd));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new InsnNode(Opcodes.ARRAYLENGTH));
            il.add(new VarInsnNode(Opcodes.ISTORE, 4));
            il.add(lLoop);
            il.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{cn.name, "de/keksuccino/fancymenu/util/event/acara/EventBase", lcArrDesc, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lEnd));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new InsnNode(Opcodes.AALOAD));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, lcOwner, "notifyListener", "(" + eventBaseDesc + ")V", false));
            il.add(new IincInsnNode(3, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
            il.add(lEnd);
            il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{cn.name, "de/keksuccino/fancymenu/util/event/acara/EventBase", lcArrDesc}, 0, new Object[]{}));
            il.add(new InsnNode(Opcodes.RETURN));
        }

        pending++;
        return true;
    }

    // -----------------------------------------------------------------------
    // 5. ANTIQUE ATLAS
    // -----------------------------------------------------------------------

    static boolean patchAaTileDataStorage(ClassNode cn) {
        MethodNode init = reqMethod(cn, "<init>", "()V");
        for (AbstractInsnNode n = init.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESPECIAL
                    && "java/util/concurrent/ConcurrentHashMap".equals(mi.owner)
                    && "<init>".equals(mi.name) && "(IFI)V".equals(mi.desc)) {
                AbstractInsnNode p3 = prevReal(mi); // iconst_2 (concurrencyLevel)
                AbstractInsnNode p2 = prevReal(p3); // ldc 0.75f
                AbstractInsnNode p1 = prevReal(p2); // iconst_2 (initialCapacity)
                if (p1 != null && p1.getOpcode() == Opcodes.ICONST_2) {
                    init.instructions.set(p1, new IntInsnNode(Opcodes.SIPUSH, 256));
                    pending++;
                    return true;
                }
                if (p1 instanceof IntInsnNode ii && ii.getOpcode() == Opcodes.SIPUSH && ii.operand == 256) {
                    already++;
                    return false;
                }
                throw new IllegalStateException("Unexpected ConcurrentHashMap capacity opcode in TileDataStorage.<init>");
            }
        }
        throw new IllegalStateException("Missing ConcurrentHashMap(IFI)V in TileDataStorage.<init>");
    }

    static boolean patchAaGuiAtlas(ClassNode cn) {
        if (hasField(cn, "oalgo$tileIter")) {
            already++;
            return false;
        }
        String iterOwner = "hunternif/mc/impl/atlas/client/TileRenderIterator";
        String iterDesc = "L" + iterOwner + ";";
        String rectOwner = "hunternif/mc/impl/atlas/util/Rect";
        String rectDesc = "L" + rectOwner + ";";
        String storageOwner = "hunternif/mc/impl/atlas/core/ITileStorage";
        String storageDesc = "L" + storageOwner + ";";
        String worldDataOwner = "hunternif/mc/impl/atlas/core/WorldData";
        String worldDataDesc = "L" + worldDataOwner + ";";
        String idOwner = "net/minecraft/resources/Identifier";
        String idDesc = "L" + idOwner + ";";
        String fontDesc = "Lnet/minecraft/client/gui/Font;";

        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC, "oalgo$tileIter", iterDesc, null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC, "oalgo$tileIterSrc", storageDesc, null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC, "oalgo$scopeRect", rectDesc, null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC, "oalgo$lastWX", "I", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC, "oalgo$lastWZ", "I", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC, "oalgo$lastTile", idDesc, null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC, "oalgo$lastTooltip", "Ljava/util/List;", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC, "oalgo$cachedFont", fontDesc, null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC, "oalgo$xWidth", "I", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC, "oalgo$zoomParts", "[[Ljava/lang/String;", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC, "oalgo$zoomWidths", "[[I", null, null));

        // 1. In extractRenderState: reuse TileRenderIterator + Rect
        MethodNode ers = reqMethod(cn, "extractRenderState", "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;)V");
        {
            int iterReplaced = 0;
            for (AbstractInsnNode n = ers.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && iterOwner.equals(ti.desc)) {
                    // Sequence: new TileRenderIterator; dup; aload 0; getfield biomeData; invokespecial <init>(ITileStorage); astore 15
                    AbstractInsnNode dup = nextReal(ti);
                    AbstractInsnNode a0 = nextReal(dup);
                    AbstractInsnNode gf = nextReal(a0);
                    AbstractInsnNode init = nextReal(gf);
                    if (dup != null && dup.getOpcode() == Opcodes.DUP
                            && gf instanceof FieldInsnNode fi && "biomeData".equals(fi.name)
                            && init instanceof MethodInsnNode mi && iterOwner.equals(mi.owner) && "<init>".equals(mi.name)) {
                        ensureNoBranchInto(ers, ti, init);
                        InsnList rep = new InsnList();
                        rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        rep.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "biomeData", worldDataDesc));
                        rep.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, "oalgo$getTileIter", "(" + storageDesc + ")" + iterDesc, false));
                        ers.instructions.insertBefore(ti, rep);
                        removeRange(ers.instructions, ti, init);
                        iterReplaced++;
                        break;
                    }
                }
            }
            if (iterReplaced != 1) throw new IllegalStateException("Expected 1 new TileRenderIterator in GuiAtlas.extractRenderState, got " + iterReplaced);

            int rectReplaced = 0;
            for (AbstractInsnNode n = ers.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && rectOwner.equals(ti.desc)) {
                    AbstractInsnNode dup = nextReal(ti);
                    AbstractInsnNode l1 = nextReal(dup);
                    AbstractInsnNode l2 = nextReal(l1);
                    AbstractInsnNode l3 = nextReal(l2);
                    AbstractInsnNode l4 = nextReal(l3);
                    AbstractInsnNode init = nextReal(l4);
                    if (dup != null && dup.getOpcode() == Opcodes.DUP
                            && init instanceof MethodInsnNode mi && rectOwner.equals(mi.owner) && "<init>".equals(mi.name) && "(IIII)V".equals(mi.desc)) {
                        ensureNoBranchInto(ers, ti, init);
                        ers.instructions.insertBefore(ti, new VarInsnNode(Opcodes.ALOAD, 0));
                        ers.instructions.set(init, new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, "oalgo$reuseScope", "(IIII)" + rectDesc, false));
                        ers.instructions.remove(ti);
                        ers.instructions.remove(dup);
                        rectReplaced++;
                        break;
                    }
                }
            }
            if (rectReplaced != 1) throw new IllegalStateException("Expected 1 new Rect in GuiAtlas.extractRenderState, got " + rectReplaced);

            // 2. Replace cursor tooltip block (ldc "Coords: %d / %d" .. drawTooltip) with oalgo$drawCursorTooltip(worldX, worldZ)
            AbstractInsnNode cStart = null, cEnd = null;
            for (AbstractInsnNode n = ers.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof LdcInsnNode ldc && "Coords: %d / %d".equals(ldc.cst)) {
                    cStart = ldc;
                    for (AbstractInsnNode cur = ldc; cur != null; cur = cur.getNext()) {
                        if (cur instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD
                                && cn.name.equals(fi.owner) && "state".equals(fi.name)) {
                            // stop right before `aload 0; getfield state`
                            cEnd = prevReal(prevReal(cur));
                            break;
                        }
                    }
                    break;
                }
            }
            if (cStart == null || cEnd == null) {
                throw new IllegalStateException("Could not locate cursor tooltip block in GuiAtlas.extractRenderState");
            }
            ensureNoBranchInto(ers, cStart, cEnd);
            InsnList tip = new InsnList();
            tip.add(new VarInsnNode(Opcodes.ALOAD, 0));
            tip.add(new VarInsnNode(Opcodes.ILOAD, 22));
            tip.add(new VarInsnNode(Opcodes.ILOAD, 23));
            tip.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, "oalgo$drawCursorTooltip", "(II)V", false));
            ers.instructions.insertBefore(cStart, tip);
            removeRange(ers.instructions, cStart, cEnd);
        }

        // Helper: oalgo$getTileIter(ITileStorage) -> TileRenderIterator
        {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC, "oalgo$getTileIter", "(" + storageDesc + ")" + iterDesc, null, null);
            InsnList il = h.instructions;
            LabelNode lNew = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "oalgo$tileIter", iterDesc));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lNew));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "oalgo$tileIterSrc", storageDesc));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lNew));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(lNew);
            il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{cn.name, storageOwner, iterOwner}, 0, new Object[]{}));
            il.add(new TypeInsnNode(Opcodes.NEW, iterOwner));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, iterOwner, "<init>", "(" + storageDesc + ")V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "oalgo$tileIter", iterDesc));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "oalgo$tileIterSrc", storageDesc));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(h);
        }

        // Helper: oalgo$reuseScope(IIII) -> Rect
        {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC, "oalgo$reuseScope", "(IIII)" + rectDesc, null, null);
            InsnList il = h.instructions;
            LabelNode lNew = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "oalgo$scopeRect", rectDesc));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lNew));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, rectOwner, "set", "(IIII)" + rectDesc, false));
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(lNew);
            il.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{cn.name, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, rectOwner}, 0, new Object[]{}));
            il.add(new TypeInsnNode(Opcodes.NEW, rectOwner));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, rectOwner, "<init>", "(IIII)V", false));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "oalgo$scopeRect", rectDesc));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(h);
        }

        // Helper: oalgo$drawCursorTooltip(int worldX, int worldZ)V (no BlockPos, no ChunkPos, cached List<Component>)
        {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC, "oalgo$drawCursorTooltip", "(II)V", null, null);
            InsnList il = h.instructions;
            LabelNode lRebuild = new LabelNode(), lHasTile = new LabelNode(), lDraw = new LabelNode();
            // int cx = worldX >> 4; int cz = worldZ >> 4;
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new InsnNode(Opcodes.ICONST_4));
            il.add(new InsnNode(Opcodes.ISHR));
            il.add(new VarInsnNode(Opcodes.ISTORE, 3));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new InsnNode(Opcodes.ICONST_4));
            il.add(new InsnNode(Opcodes.ISHR));
            il.add(new VarInsnNode(Opcodes.ISTORE, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "biomeData", worldDataDesc));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, worldDataOwner, "getTile", "(II)" + idDesc, false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));

            // Check cache: oalgo$lastTooltip != null && worldX == oalgo$lastWX && worldZ == oalgo$lastWZ && Objects.equals(tile, oalgo$lastTile)
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "oalgo$lastTooltip", "Ljava/util/List;"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lRebuild));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "oalgo$lastWX", "I"));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lRebuild));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "oalgo$lastWZ", "I"));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lRebuild));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "oalgo$lastTile", idDesc));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Objects", "equals", "(Ljava/lang/Object;Ljava/lang/Object;)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lDraw));

            il.add(lRebuild);
            il.add(new FrameNode(Opcodes.F_NEW, 7, new Object[]{cn.name, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, idOwner, "java/util/List"}, 0, new Object[]{}));
            // Build coords & chunks Components via StringBuilder (no String.format)
            il.add(new TypeInsnNode(Opcodes.NEW, "java/lang/StringBuilder"));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new LdcInsnNode("Coords: "));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/StringBuilder", "<init>", "(Ljava/lang/String;)V", false));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(I)Ljava/lang/StringBuilder;", false));
            il.add(new LdcInsnNode(" / "));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(I)Ljava/lang/StringBuilder;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "toString", "()Ljava/lang/String;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/network/chat/Component", "literal", "(Ljava/lang/String;)Lnet/minecraft/network/chat/MutableComponent;", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 7));

            il.add(new TypeInsnNode(Opcodes.NEW, "java/lang/StringBuilder"));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new LdcInsnNode("Chunks: "));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/StringBuilder", "<init>", "(Ljava/lang/String;)V", false));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(I)Ljava/lang/StringBuilder;", false));
            il.add(new LdcInsnNode(" / "));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(I)Ljava/lang/StringBuilder;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "toString", "()Ljava/lang/String;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/network/chat/Component", "literal", "(Ljava/lang/String;)Lnet/minecraft/network/chat/MutableComponent;", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 8));

            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, lHasTile));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/List", "of", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/util/List;", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 6));
            il.add(new JumpInsnNode(Opcodes.GOTO, lDraw));

            il.add(lHasTile);
            il.add(new FrameNode(Opcodes.F_NEW, 9, new Object[]{cn.name, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, idOwner, "java/util/List", "net/minecraft/network/chat/Component", "net/minecraft/network/chat/Component"}, 0, new Object[]{}));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "hunternif/mc/impl/atlas/client/TileTextureMap", "instance", "()Lhunternif/mc/impl/atlas/client/TileTextureMap;", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "hunternif/mc/impl/atlas/client/TileTextureMap", "getTextureSet", "(" + idDesc + ")Lhunternif/mc/impl/atlas/client/TextureSet;", false));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, "hunternif/mc/impl/atlas/client/TextureSet", "name", idDesc));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, idOwner, "toString", "()Ljava/lang/String;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 9));

            il.add(new TypeInsnNode(Opcodes.NEW, "java/lang/StringBuilder"));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new LdcInsnNode("Tile: "));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/StringBuilder", "<init>", "(Ljava/lang/String;)V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, idOwner, "toString", "()Ljava/lang/String;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "toString", "()Ljava/lang/String;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/network/chat/Component", "literal", "(Ljava/lang/String;)Lnet/minecraft/network/chat/MutableComponent;", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 10));

            il.add(new TypeInsnNode(Opcodes.NEW, "java/lang/StringBuilder"));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new LdcInsnNode("Texture Set: "));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/StringBuilder", "<init>", "(Ljava/lang/String;)V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "toString", "()Ljava/lang/String;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/network/chat/Component", "literal", "(Ljava/lang/String;)Lnet/minecraft/network/chat/MutableComponent;", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 11));

            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new VarInsnNode(Opcodes.ALOAD, 11));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/List", "of", "(Ljava/lang/Object;Ljava/lang/Object;Ljava/lang/Object;Ljava/lang/Object;)Ljava/util/List;", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 6));

            // Save cache (note: on cache hit we redundantly store? Actually jump straight to draw!)
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "oalgo$lastWX", "I"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "oalgo$lastWZ", "I"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "oalgo$lastTile", idDesc));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "oalgo$lastTooltip", "Ljava/util/List;"));

            il.add(lDraw);
            il.add(new FrameNode(Opcodes.F_NEW, 7, new Object[]{cn.name, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, idOwner, "java/util/List"}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "font", fontDesc));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "drawTooltip", "(Ljava/util/List;" + fontDesc + ")V", false));
            il.add(new InsnNode(Opcodes.RETURN));
            // Also save cache when tile == null! Insert cache store before GOTO lDraw
            // (Let's add a tiny shared lSave label.)
            cn.methods.add(h);
            // Actually wire tile==null path to also cache: find GOTO lDraw inside h and redirect to a clean lSave
            LabelNode lSave = new LabelNode();
            AbstractInsnNode storeBlock = null;
            for (AbstractInsnNode x = h.instructions.getFirst(); x != null; x = x.getNext()) {
                if (x instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTFIELD && "oalgo$lastWX".equals(fi.name)) {
                    storeBlock = prevReal(prevReal(fi));
                    break;
                }
            }
            if (storeBlock != null) {
                h.instructions.insertBefore(storeBlock, lSave);
                h.instructions.insertBefore(storeBlock, new FrameNode(Opcodes.F_NEW, 9,
                        new Object[]{cn.name, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, idOwner, "java/util/List", "net/minecraft/network/chat/Component", "net/minecraft/network/chat/Component"},
                        0, new Object[]{}));
                for (AbstractInsnNode x = h.instructions.getFirst(); x != null; x = x.getNext()) {
                    if (x instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.GOTO && ji.label == lDraw) {
                        ji.label = lSave;
                        break;
                    }
                }
            }
        }

        // 3. Rewrite renderScaleOverlay to use cached split + Font.width values (zero split("/") or Font.width per frame!)
        MethodNode rso = reqMethod(cn, "renderScaleOverlay", "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;J)V");
        rso.instructions.clear();
        rso.tryCatchBlocks.clear();
        rso.localVariables = null;
        {
            // First add helper oalgo$ensureZoomCache()V
            MethodNode ez = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC, "oalgo$ensureZoomCache", "()V", null, null);
            InsnList el = ez.instructions;
            LabelNode lRebuild = new LabelNode(), lLoop = new LabelNode(), lNonFrac = new LabelNode(), lNext = new LabelNode(), lDone = new LabelNode();
            el.add(new VarInsnNode(Opcodes.ALOAD, 0));
            el.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "oalgo$cachedFont", fontDesc));
            el.add(new VarInsnNode(Opcodes.ALOAD, 0));
            el.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "font", fontDesc));
            el.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lRebuild));
            el.add(new VarInsnNode(Opcodes.ALOAD, 0));
            el.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "oalgo$zoomWidths", "[[I"));
            el.add(new JumpInsnNode(Opcodes.IFNONNULL, lDone));

            el.add(lRebuild);
            el.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{cn.name}, 0, new Object[]{}));
            el.add(new VarInsnNode(Opcodes.ALOAD, 0));
            el.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "font", fontDesc));
            el.add(new VarInsnNode(Opcodes.ASTORE, 1));
            el.add(new VarInsnNode(Opcodes.ALOAD, 0));
            el.add(new VarInsnNode(Opcodes.ALOAD, 1));
            el.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "oalgo$cachedFont", fontDesc));
            el.add(new VarInsnNode(Opcodes.ALOAD, 0));
            el.add(new VarInsnNode(Opcodes.ALOAD, 1));
            el.add(new LdcInsnNode("x"));
            el.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/gui/Font", "width", "(Ljava/lang/String;)I", false));
            el.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "oalgo$xWidth", "I"));
            el.add(new VarInsnNode(Opcodes.ALOAD, 0));
            el.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "zoomNames", "[Ljava/lang/String;"));
            el.add(new VarInsnNode(Opcodes.ASTORE, 2));
            el.add(new VarInsnNode(Opcodes.ALOAD, 2));
            el.add(new InsnNode(Opcodes.ARRAYLENGTH));
            el.add(new VarInsnNode(Opcodes.ISTORE, 3));
            el.add(new VarInsnNode(Opcodes.ILOAD, 3));
            el.add(new TypeInsnNode(Opcodes.ANEWARRAY, "[Ljava/lang/String;"));
            el.add(new VarInsnNode(Opcodes.ASTORE, 4));
            el.add(new VarInsnNode(Opcodes.ILOAD, 3));
            el.add(new TypeInsnNode(Opcodes.ANEWARRAY, "[I"));
            el.add(new VarInsnNode(Opcodes.ASTORE, 5));
            el.add(new InsnNode(Opcodes.ICONST_0));
            el.add(new VarInsnNode(Opcodes.ISTORE, 6));

            el.add(lLoop);
            el.add(new FrameNode(Opcodes.F_NEW, 7, new Object[]{cn.name, "net/minecraft/client/gui/Font", "[Ljava/lang/String;", Opcodes.INTEGER, "[[Ljava/lang/String;", "[[I", Opcodes.INTEGER}, 0, new Object[]{}));
            el.add(new VarInsnNode(Opcodes.ILOAD, 6));
            el.add(new VarInsnNode(Opcodes.ILOAD, 3));
            el.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
            el.add(new VarInsnNode(Opcodes.ALOAD, 2));
            el.add(new VarInsnNode(Opcodes.ILOAD, 6));
            el.add(new InsnNode(Opcodes.AALOAD));
            el.add(new VarInsnNode(Opcodes.ASTORE, 7));
            el.add(new VarInsnNode(Opcodes.ALOAD, 7));
            el.add(new IntInsnNode(Opcodes.BIPUSH, '/'));
            el.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "indexOf", "(I)I", false));
            el.add(new VarInsnNode(Opcodes.ISTORE, 8));
            el.add(new VarInsnNode(Opcodes.ILOAD, 8));
            el.add(new JumpInsnNode(Opcodes.IFLT, lNonFrac));
            // fraction: parts = [sub(0, idx), sub(idx+1)]
            el.add(new VarInsnNode(Opcodes.ALOAD, 7));
            el.add(new InsnNode(Opcodes.ICONST_0));
            il_sub(el, 8);
            el.add(new VarInsnNode(Opcodes.ASTORE, 9));
            el.add(new VarInsnNode(Opcodes.ALOAD, 7));
            el.add(new VarInsnNode(Opcodes.ILOAD, 8));
            el.add(new InsnNode(Opcodes.ICONST_1));
            el.add(new InsnNode(Opcodes.IADD));
            el.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "substring", "(I)Ljava/lang/String;", false));
            el.add(new VarInsnNode(Opcodes.ASTORE, 10));
            el.add(new VarInsnNode(Opcodes.ALOAD, 4));
            el.add(new VarInsnNode(Opcodes.ILOAD, 6));
            el.add(new InsnNode(Opcodes.ICONST_2));
            el.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/String"));
            el.add(new InsnNode(Opcodes.DUP));
            el.add(new InsnNode(Opcodes.ICONST_0));
            el.add(new VarInsnNode(Opcodes.ALOAD, 9));
            el.add(new InsnNode(Opcodes.AASTORE));
            el.add(new InsnNode(Opcodes.DUP));
            el.add(new InsnNode(Opcodes.ICONST_1));
            el.add(new VarInsnNode(Opcodes.ALOAD, 10));
            el.add(new InsnNode(Opcodes.AASTORE));
            el.add(new InsnNode(Opcodes.AASTORE));
            // widths = [numW, denW, max(numW, denW) / 2]
            el.add(new VarInsnNode(Opcodes.ALOAD, 1));
            el.add(new VarInsnNode(Opcodes.ALOAD, 9));
            el.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/gui/Font", "width", "(Ljava/lang/String;)I", false));
            el.add(new VarInsnNode(Opcodes.ISTORE, 11));
            el.add(new VarInsnNode(Opcodes.ALOAD, 1));
            el.add(new VarInsnNode(Opcodes.ALOAD, 10));
            el.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/gui/Font", "width", "(Ljava/lang/String;)I", false));
            el.add(new VarInsnNode(Opcodes.ISTORE, 12));
            el.add(new VarInsnNode(Opcodes.ALOAD, 5));
            el.add(new VarInsnNode(Opcodes.ILOAD, 6));
            el.add(new InsnNode(Opcodes.ICONST_3));
            el.add(new IntInsnNode(Opcodes.NEWARRAY, Opcodes.T_INT));
            el.add(new InsnNode(Opcodes.DUP));
            el.add(new InsnNode(Opcodes.ICONST_0));
            el.add(new VarInsnNode(Opcodes.ILOAD, 11));
            el.add(new InsnNode(Opcodes.IASTORE));
            el.add(new InsnNode(Opcodes.DUP));
            el.add(new InsnNode(Opcodes.ICONST_1));
            el.add(new VarInsnNode(Opcodes.ILOAD, 12));
            el.add(new InsnNode(Opcodes.IASTORE));
            el.add(new InsnNode(Opcodes.DUP));
            el.add(new InsnNode(Opcodes.ICONST_2));
            el.add(new VarInsnNode(Opcodes.ILOAD, 11));
            el.add(new VarInsnNode(Opcodes.ILOAD, 12));
            el.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
            el.add(new InsnNode(Opcodes.ICONST_2));
            el.add(new InsnNode(Opcodes.IDIV));
            el.add(new InsnNode(Opcodes.IASTORE));
            el.add(new InsnNode(Opcodes.AASTORE));
            el.add(new JumpInsnNode(Opcodes.GOTO, lNext));

            el.add(lNonFrac);
            el.add(new FrameNode(Opcodes.F_NEW, 9, new Object[]{cn.name, "net/minecraft/client/gui/Font", "[Ljava/lang/String;", Opcodes.INTEGER, "[[Ljava/lang/String;", "[[I", Opcodes.INTEGER, "java/lang/String", Opcodes.INTEGER}, 0, new Object[]{}));
            el.add(new VarInsnNode(Opcodes.ALOAD, 5));
            el.add(new VarInsnNode(Opcodes.ILOAD, 6));
            el.add(new InsnNode(Opcodes.ICONST_1));
            el.add(new IntInsnNode(Opcodes.NEWARRAY, Opcodes.T_INT));
            el.add(new InsnNode(Opcodes.DUP));
            el.add(new InsnNode(Opcodes.ICONST_0));
            el.add(new VarInsnNode(Opcodes.ALOAD, 1));
            el.add(new VarInsnNode(Opcodes.ALOAD, 7));
            el.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/gui/Font", "width", "(Ljava/lang/String;)I", false));
            el.add(new InsnNode(Opcodes.IASTORE));
            el.add(new InsnNode(Opcodes.AASTORE));

            el.add(lNext);
            el.add(new FrameNode(Opcodes.F_NEW, 7, new Object[]{cn.name, "net/minecraft/client/gui/Font", "[Ljava/lang/String;", Opcodes.INTEGER, "[[Ljava/lang/String;", "[[I", Opcodes.INTEGER}, 0, new Object[]{}));
            el.add(new IincInsnNode(6, 1));
            el.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

            el.add(lDone);
            el.add(new FrameNode(Opcodes.F_NEW, 7, new Object[]{cn.name, "net/minecraft/client/gui/Font", "[Ljava/lang/String;", Opcodes.INTEGER, "[[Ljava/lang/String;", "[[I", Opcodes.INTEGER}, 0, new Object[]{}));
            // Wait: if we jumped from entry directly to lDone, locals 1..6 aren't initialized — fix by returning early!
            el.clear();
            // Build cleanly with separate lRet (1 local) and lDoneLoop (7 locals)
            LabelNode lRetEarly = new LabelNode(), lRebuild2 = new LabelNode(), lLoop2 = new LabelNode(), lNonFrac2 = new LabelNode(), lNext2 = new LabelNode(), lStoreFields = new LabelNode();
            el.add(new VarInsnNode(Opcodes.ALOAD, 0));
            el.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "oalgo$cachedFont", fontDesc));
            el.add(new VarInsnNode(Opcodes.ALOAD, 0));
            el.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "font", fontDesc));
            el.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lRebuild2));
            el.add(new VarInsnNode(Opcodes.ALOAD, 0));
            el.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "oalgo$zoomWidths", "[[I"));
            el.add(new JumpInsnNode(Opcodes.IFNULL, lRebuild2));
            el.add(lRetEarly);
            el.add(new InsnNode(Opcodes.RETURN));

            el.add(lRebuild2);
            el.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{cn.name}, 0, new Object[]{}));
            el.add(new VarInsnNode(Opcodes.ALOAD, 0));
            el.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "font", fontDesc));
            el.add(new VarInsnNode(Opcodes.ASTORE, 1));
            el.add(new VarInsnNode(Opcodes.ALOAD, 0));
            el.add(new VarInsnNode(Opcodes.ALOAD, 1));
            el.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "oalgo$cachedFont", fontDesc));
            el.add(new VarInsnNode(Opcodes.ALOAD, 0));
            el.add(new VarInsnNode(Opcodes.ALOAD, 1));
            el.add(new LdcInsnNode("x"));
            el.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/gui/Font", "width", "(Ljava/lang/String;)I", false));
            el.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "oalgo$xWidth", "I"));
            el.add(new VarInsnNode(Opcodes.ALOAD, 0));
            el.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "zoomNames", "[Ljava/lang/String;"));
            el.add(new VarInsnNode(Opcodes.ASTORE, 2));
            el.add(new VarInsnNode(Opcodes.ALOAD, 2));
            el.add(new InsnNode(Opcodes.ARRAYLENGTH));
            el.add(new VarInsnNode(Opcodes.ISTORE, 3));
            el.add(new VarInsnNode(Opcodes.ILOAD, 3));
            el.add(new TypeInsnNode(Opcodes.ANEWARRAY, "[Ljava/lang/String;"));
            el.add(new VarInsnNode(Opcodes.ASTORE, 4));
            el.add(new VarInsnNode(Opcodes.ILOAD, 3));
            el.add(new TypeInsnNode(Opcodes.ANEWARRAY, "[I"));
            el.add(new VarInsnNode(Opcodes.ASTORE, 5));
            el.add(new InsnNode(Opcodes.ICONST_0));
            el.add(new VarInsnNode(Opcodes.ISTORE, 6));

            el.add(lLoop2);
            el.add(new FrameNode(Opcodes.F_NEW, 7, new Object[]{cn.name, "net/minecraft/client/gui/Font", "[Ljava/lang/String;", Opcodes.INTEGER, "[[Ljava/lang/String;", "[[I", Opcodes.INTEGER}, 0, new Object[]{}));
            el.add(new VarInsnNode(Opcodes.ILOAD, 6));
            el.add(new VarInsnNode(Opcodes.ILOAD, 3));
            el.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lStoreFields));
            el.add(new VarInsnNode(Opcodes.ALOAD, 2));
            el.add(new VarInsnNode(Opcodes.ILOAD, 6));
            el.add(new InsnNode(Opcodes.AALOAD));
            el.add(new VarInsnNode(Opcodes.ASTORE, 7));
            el.add(new VarInsnNode(Opcodes.ALOAD, 7));
            el.add(new IntInsnNode(Opcodes.BIPUSH, '/'));
            el.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "indexOf", "(I)I", false));
            el.add(new VarInsnNode(Opcodes.ISTORE, 8));
            el.add(new VarInsnNode(Opcodes.ILOAD, 8));
            el.add(new JumpInsnNode(Opcodes.IFLT, lNonFrac2));
            el.add(new VarInsnNode(Opcodes.ALOAD, 7));
            el.add(new InsnNode(Opcodes.ICONST_0));
            el.add(new VarInsnNode(Opcodes.ILOAD, 8));
            el.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "substring", "(II)Ljava/lang/String;", false));
            el.add(new VarInsnNode(Opcodes.ASTORE, 9));
            el.add(new VarInsnNode(Opcodes.ALOAD, 7));
            el.add(new VarInsnNode(Opcodes.ILOAD, 8));
            el.add(new InsnNode(Opcodes.ICONST_1));
            el.add(new InsnNode(Opcodes.IADD));
            el.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "substring", "(I)Ljava/lang/String;", false));
            el.add(new VarInsnNode(Opcodes.ASTORE, 10));
            el.add(new VarInsnNode(Opcodes.ALOAD, 4));
            el.add(new VarInsnNode(Opcodes.ILOAD, 6));
            el.add(new InsnNode(Opcodes.ICONST_2));
            el.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/String"));
            el.add(new InsnNode(Opcodes.DUP));
            el.add(new InsnNode(Opcodes.ICONST_0));
            el.add(new VarInsnNode(Opcodes.ALOAD, 9));
            el.add(new InsnNode(Opcodes.AASTORE));
            el.add(new InsnNode(Opcodes.DUP));
            el.add(new InsnNode(Opcodes.ICONST_1));
            el.add(new VarInsnNode(Opcodes.ALOAD, 10));
            el.add(new InsnNode(Opcodes.AASTORE));
            el.add(new InsnNode(Opcodes.AASTORE));
            el.add(new VarInsnNode(Opcodes.ALOAD, 1));
            el.add(new VarInsnNode(Opcodes.ALOAD, 9));
            el.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/gui/Font", "width", "(Ljava/lang/String;)I", false));
            el.add(new VarInsnNode(Opcodes.ISTORE, 11));
            el.add(new VarInsnNode(Opcodes.ALOAD, 1));
            el.add(new VarInsnNode(Opcodes.ALOAD, 10));
            el.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/gui/Font", "width", "(Ljava/lang/String;)I", false));
            el.add(new VarInsnNode(Opcodes.ISTORE, 12));
            el.add(new VarInsnNode(Opcodes.ALOAD, 5));
            el.add(new VarInsnNode(Opcodes.ILOAD, 6));
            el.add(new InsnNode(Opcodes.ICONST_3));
            el.add(new IntInsnNode(Opcodes.NEWARRAY, Opcodes.T_INT));
            el.add(new InsnNode(Opcodes.DUP));
            el.add(new InsnNode(Opcodes.ICONST_0));
            el.add(new VarInsnNode(Opcodes.ILOAD, 11));
            el.add(new InsnNode(Opcodes.IASTORE));
            el.add(new InsnNode(Opcodes.DUP));
            el.add(new InsnNode(Opcodes.ICONST_1));
            el.add(new VarInsnNode(Opcodes.ILOAD, 12));
            el.add(new InsnNode(Opcodes.IASTORE));
            el.add(new InsnNode(Opcodes.DUP));
            el.add(new InsnNode(Opcodes.ICONST_2));
            el.add(new VarInsnNode(Opcodes.ILOAD, 11));
            el.add(new VarInsnNode(Opcodes.ILOAD, 12));
            el.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
            el.add(new InsnNode(Opcodes.ICONST_2));
            el.add(new InsnNode(Opcodes.IDIV));
            el.add(new InsnNode(Opcodes.IASTORE));
            el.add(new InsnNode(Opcodes.AASTORE));
            el.add(new JumpInsnNode(Opcodes.GOTO, lNext2));

            el.add(lNonFrac2);
            el.add(new FrameNode(Opcodes.F_NEW, 9, new Object[]{cn.name, "net/minecraft/client/gui/Font", "[Ljava/lang/String;", Opcodes.INTEGER, "[[Ljava/lang/String;", "[[I", Opcodes.INTEGER, "java/lang/String", Opcodes.INTEGER}, 0, new Object[]{}));
            el.add(new VarInsnNode(Opcodes.ALOAD, 5));
            el.add(new VarInsnNode(Opcodes.ILOAD, 6));
            el.add(new InsnNode(Opcodes.ICONST_1));
            el.add(new IntInsnNode(Opcodes.NEWARRAY, Opcodes.T_INT));
            el.add(new InsnNode(Opcodes.DUP));
            el.add(new InsnNode(Opcodes.ICONST_0));
            el.add(new VarInsnNode(Opcodes.ALOAD, 1));
            el.add(new VarInsnNode(Opcodes.ALOAD, 7));
            el.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/gui/Font", "width", "(Ljava/lang/String;)I", false));
            el.add(new InsnNode(Opcodes.IASTORE));
            el.add(new InsnNode(Opcodes.AASTORE));

            el.add(lNext2);
            el.add(new FrameNode(Opcodes.F_NEW, 7, new Object[]{cn.name, "net/minecraft/client/gui/Font", "[Ljava/lang/String;", Opcodes.INTEGER, "[[Ljava/lang/String;", "[[I", Opcodes.INTEGER}, 0, new Object[]{}));
            el.add(new IincInsnNode(6, 1));
            el.add(new JumpInsnNode(Opcodes.GOTO, lLoop2));

            el.add(lStoreFields);
            el.add(new FrameNode(Opcodes.F_NEW, 7, new Object[]{cn.name, "net/minecraft/client/gui/Font", "[Ljava/lang/String;", Opcodes.INTEGER, "[[Ljava/lang/String;", "[[I", Opcodes.INTEGER}, 0, new Object[]{}));
            el.add(new VarInsnNode(Opcodes.ALOAD, 0));
            el.add(new VarInsnNode(Opcodes.ALOAD, 4));
            el.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "oalgo$zoomParts", "[[Ljava/lang/String;"));
            el.add(new VarInsnNode(Opcodes.ALOAD, 0));
            el.add(new VarInsnNode(Opcodes.ALOAD, 5));
            el.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "oalgo$zoomWidths", "[[I"));
            el.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(ez);

            // Rewrite renderScaleOverlay matching exact original drawing & alpha fade math
            InsnList rl = rso.instructions;
            LabelNode lNonFracR = new LabelNode(), lPop = new LabelNode(), lNz = new LabelNode(), lClamp = new LabelNode(), lRet = new LabelNode();
            rl.add(new VarInsnNode(Opcodes.ALOAD, 0));
            rl.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "scaleAlpha", "I"));
            rl.add(new InsnNode(Opcodes.ICONST_3));
            rl.add(new JumpInsnNode(Opcodes.IF_ICMPLE, lRet));
            rl.add(new VarInsnNode(Opcodes.ALOAD, 0));
            rl.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, "oalgo$ensureZoomCache", "()V", false));

            rl.add(new VarInsnNode(Opcodes.ALOAD, 1));
            rl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/gui/GuiGraphicsExtractor", "pose", "()Lorg/joml/Matrix3x2fStack;", false));
            rl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "org/joml/Matrix3x2fStack", "pushMatrix", "()Lorg/joml/Matrix3x2fStack;", false));
            rl.add(new InsnNode(Opcodes.POP));
            rl.add(new VarInsnNode(Opcodes.ALOAD, 1));
            rl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/gui/GuiGraphicsExtractor", "pose", "()Lorg/joml/Matrix3x2fStack;", false));
            rl.add(new VarInsnNode(Opcodes.ALOAD, 0));
            rl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getGuiX", "()I", false));
            rl.add(new IntInsnNode(Opcodes.SIPUSH, 310));
            rl.add(new InsnNode(Opcodes.IADD));
            rl.add(new IntInsnNode(Opcodes.BIPUSH, 13));
            rl.add(new InsnNode(Opcodes.ISUB));
            rl.add(new InsnNode(Opcodes.I2F));
            rl.add(new VarInsnNode(Opcodes.ALOAD, 0));
            rl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getGuiY", "()I", false));
            rl.add(new IntInsnNode(Opcodes.BIPUSH, 12));
            rl.add(new InsnNode(Opcodes.IADD));
            rl.add(new InsnNode(Opcodes.I2F));
            rl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "org/joml/Matrix3x2fStack", "translate", "(FF)Lorg/joml/Matrix3x2f;", false));
            rl.add(new InsnNode(Opcodes.POP));

            rl.add(new VarInsnNode(Opcodes.ALOAD, 0));
            rl.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "scaleAlpha", "I"));
            rl.add(new IntInsnNode(Opcodes.BIPUSH, 24));
            rl.add(new InsnNode(Opcodes.ISHL));
            rl.add(new VarInsnNode(Opcodes.ISTORE, 4));
            rl.add(new VarInsnNode(Opcodes.ALOAD, 0));
            rl.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "oalgo$xWidth", "I"));
            rl.add(new InsnNode(Opcodes.DUP));
            rl.add(new VarInsnNode(Opcodes.ISTORE, 5));
            rl.add(new InsnNode(Opcodes.ICONST_1));
            rl.add(new InsnNode(Opcodes.IADD));
            rl.add(new VarInsnNode(Opcodes.ISTORE, 6));
            rl.add(new VarInsnNode(Opcodes.ALOAD, 1));
            rl.add(new VarInsnNode(Opcodes.ALOAD, 0));
            rl.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "font", fontDesc));
            rl.add(new LdcInsnNode("x"));
            rl.add(new VarInsnNode(Opcodes.ILOAD, 5));
            rl.add(new InsnNode(Opcodes.INEG));
            rl.add(new InsnNode(Opcodes.ICONST_0));
            rl.add(new VarInsnNode(Opcodes.ILOAD, 4));
            rl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/gui/GuiGraphicsExtractor", "text", "(" + fontDesc + "Ljava/lang/String;III)V", false));

            rl.add(new VarInsnNode(Opcodes.ALOAD, 0));
            rl.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "zoomLevel", "I"));
            rl.add(new VarInsnNode(Opcodes.ISTORE, 7));
            rl.add(new VarInsnNode(Opcodes.ALOAD, 0));
            rl.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "oalgo$zoomParts", "[[Ljava/lang/String;"));
            rl.add(new VarInsnNode(Opcodes.ILOAD, 7));
            rl.add(new InsnNode(Opcodes.AALOAD));
            rl.add(new VarInsnNode(Opcodes.ASTORE, 8));
            rl.add(new VarInsnNode(Opcodes.ALOAD, 0));
            rl.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "oalgo$zoomWidths", "[[I"));
            rl.add(new VarInsnNode(Opcodes.ILOAD, 7));
            rl.add(new InsnNode(Opcodes.AALOAD));
            rl.add(new VarInsnNode(Opcodes.ASTORE, 9));

            rl.add(new VarInsnNode(Opcodes.ALOAD, 8));
            rl.add(new JumpInsnNode(Opcodes.IFNULL, lNonFracR));
            // fraction branch
            rl.add(new VarInsnNode(Opcodes.ALOAD, 9));
            rl.add(new InsnNode(Opcodes.ICONST_2));
            rl.add(new InsnNode(Opcodes.IALOAD));
            rl.add(new VarInsnNode(Opcodes.ISTORE, 10)); // halfW
            rl.add(new VarInsnNode(Opcodes.ALOAD, 1));
            rl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/gui/GuiGraphicsExtractor", "pose", "()Lorg/joml/Matrix3x2fStack;", false));
            rl.add(new VarInsnNode(Opcodes.ILOAD, 6));
            rl.add(new InsnNode(Opcodes.INEG));
            rl.add(new VarInsnNode(Opcodes.ILOAD, 10));
            rl.add(new InsnNode(Opcodes.ISUB));
            rl.add(new InsnNode(Opcodes.I2F));
            rl.add(new LdcInsnNode(-4.5f));
            rl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "org/joml/Matrix3x2fStack", "translate", "(FF)Lorg/joml/Matrix3x2f;", false));
            rl.add(new InsnNode(Opcodes.POP));
            rl.add(new VarInsnNode(Opcodes.ALOAD, 1));
            rl.add(new VarInsnNode(Opcodes.ILOAD, 10));
            rl.add(new InsnNode(Opcodes.INEG));
            rl.add(new InsnNode(Opcodes.ICONST_1));
            rl.add(new InsnNode(Opcodes.ISUB));
            rl.add(new IntInsnNode(Opcodes.BIPUSH, 8));
            rl.add(new VarInsnNode(Opcodes.ILOAD, 10));
            rl.add(new IntInsnNode(Opcodes.BIPUSH, 9));
            rl.add(new VarInsnNode(Opcodes.ILOAD, 4));
            rl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/gui/GuiGraphicsExtractor", "fill", "(IIIII)V", false));
            rl.add(new VarInsnNode(Opcodes.ALOAD, 1));
            rl.add(new VarInsnNode(Opcodes.ALOAD, 0));
            rl.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "font", fontDesc));
            rl.add(new VarInsnNode(Opcodes.ALOAD, 8));
            rl.add(new InsnNode(Opcodes.ICONST_0));
            rl.add(new InsnNode(Opcodes.AALOAD));
            rl.add(new VarInsnNode(Opcodes.ALOAD, 9));
            rl.add(new InsnNode(Opcodes.ICONST_0));
            rl.add(new InsnNode(Opcodes.IALOAD));
            rl.add(new InsnNode(Opcodes.INEG));
            rl.add(new InsnNode(Opcodes.ICONST_2));
            rl.add(new InsnNode(Opcodes.IDIV));
            rl.add(new InsnNode(Opcodes.ICONST_0));
            rl.add(new VarInsnNode(Opcodes.ILOAD, 4));
            rl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/gui/GuiGraphicsExtractor", "text", "(" + fontDesc + "Ljava/lang/String;III)V", false));
            rl.add(new VarInsnNode(Opcodes.ALOAD, 1));
            rl.add(new VarInsnNode(Opcodes.ALOAD, 0));
            rl.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "font", fontDesc));
            rl.add(new VarInsnNode(Opcodes.ALOAD, 8));
            rl.add(new InsnNode(Opcodes.ICONST_1));
            rl.add(new InsnNode(Opcodes.AALOAD));
            rl.add(new VarInsnNode(Opcodes.ALOAD, 9));
            rl.add(new InsnNode(Opcodes.ICONST_1));
            rl.add(new InsnNode(Opcodes.IALOAD));
            rl.add(new InsnNode(Opcodes.INEG));
            rl.add(new InsnNode(Opcodes.ICONST_2));
            rl.add(new InsnNode(Opcodes.IDIV));
            rl.add(new IntInsnNode(Opcodes.BIPUSH, 10));
            rl.add(new VarInsnNode(Opcodes.ILOAD, 4));
            rl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/gui/GuiGraphicsExtractor", "text", "(" + fontDesc + "Ljava/lang/String;III)V", false));
            rl.add(new JumpInsnNode(Opcodes.GOTO, lPop));

            rl.add(lNonFracR);
            rl.add(new FrameNode(Opcodes.F_NEW, 9,
                    new Object[]{cn.name, "net/minecraft/client/gui/GuiGraphicsExtractor", Opcodes.LONG, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, "[Ljava/lang/String;", "[I"},
                    0, new Object[]{}));
            // Wait! long occupies 1 logical entry in ASM F_NEW locals array, so slots 0=this, 1=g, 2=delta(long), 4=alpha, 5=xW, 6=xOff, 7=zoomIdx, 8=parts, 9=widths -> 9 entries!
            rl.add(new VarInsnNode(Opcodes.ALOAD, 1));
            rl.add(new VarInsnNode(Opcodes.ALOAD, 0));
            rl.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "font", fontDesc));
            rl.add(new VarInsnNode(Opcodes.ALOAD, 0));
            rl.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "zoomNames", "[Ljava/lang/String;"));
            rl.add(new VarInsnNode(Opcodes.ILOAD, 7));
            rl.add(new InsnNode(Opcodes.AALOAD));
            rl.add(new VarInsnNode(Opcodes.ALOAD, 9));
            rl.add(new InsnNode(Opcodes.ICONST_0));
            rl.add(new InsnNode(Opcodes.IALOAD));
            rl.add(new InsnNode(Opcodes.INEG));
            rl.add(new VarInsnNode(Opcodes.ILOAD, 6));
            rl.add(new InsnNode(Opcodes.ISUB));
            rl.add(new InsnNode(Opcodes.ICONST_1));
            rl.add(new InsnNode(Opcodes.IADD));
            rl.add(new InsnNode(Opcodes.ICONST_2));
            rl.add(new VarInsnNode(Opcodes.ILOAD, 4));
            rl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/gui/GuiGraphicsExtractor", "text", "(" + fontDesc + "Ljava/lang/String;III)V", false));

            rl.add(lPop);
            rl.add(new FrameNode(Opcodes.F_NEW, 9,
                    new Object[]{cn.name, "net/minecraft/client/gui/GuiGraphicsExtractor", Opcodes.LONG, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, "[Ljava/lang/String;", "[I"},
                    0, new Object[]{}));
            rl.add(new VarInsnNode(Opcodes.ALOAD, 1));
            rl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/gui/GuiGraphicsExtractor", "pose", "()Lorg/joml/Matrix3x2fStack;", false));
            rl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "org/joml/Matrix3x2fStack", "popMatrix", "()Lorg/joml/Matrix3x2fStack;", false));
            rl.add(new InsnNode(Opcodes.POP));
            rl.add(new VarInsnNode(Opcodes.LLOAD, 2));
            rl.add(new InsnNode(Opcodes.L2D));
            rl.add(new LdcInsnNode(0.256d));
            rl.add(new InsnNode(Opcodes.DMUL));
            rl.add(new InsnNode(Opcodes.D2I));
            rl.add(new VarInsnNode(Opcodes.ISTORE, 10));
            rl.add(new VarInsnNode(Opcodes.ILOAD, 10));
            rl.add(new JumpInsnNode(Opcodes.IFNE, lNz));
            rl.add(new InsnNode(Opcodes.ICONST_1));
            rl.add(new VarInsnNode(Opcodes.ISTORE, 10));
            rl.add(lNz);
            rl.add(new FrameNode(Opcodes.F_NEW, 10,
                    new Object[]{cn.name, "net/minecraft/client/gui/GuiGraphicsExtractor", Opcodes.LONG, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, "[Ljava/lang/String;", "[I", Opcodes.INTEGER},
                    0, new Object[]{}));
            rl.add(new VarInsnNode(Opcodes.ALOAD, 0));
            rl.add(new InsnNode(Opcodes.DUP));
            rl.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "scaleAlpha", "I"));
            rl.add(new VarInsnNode(Opcodes.ILOAD, 10));
            rl.add(new InsnNode(Opcodes.ISUB));
            rl.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "scaleAlpha", "I"));
            rl.add(new VarInsnNode(Opcodes.ALOAD, 0));
            rl.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "scaleAlpha", "I"));
            rl.add(new JumpInsnNode(Opcodes.IFGE, lClamp));
            rl.add(new VarInsnNode(Opcodes.ALOAD, 0));
            rl.add(new InsnNode(Opcodes.ICONST_0));
            rl.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "scaleAlpha", "I"));
            rl.add(lClamp);
            rl.add(new FrameNode(Opcodes.F_NEW, 10,
                    new Object[]{cn.name, "net/minecraft/client/gui/GuiGraphicsExtractor", Opcodes.LONG, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, "[Ljava/lang/String;", "[I", Opcodes.INTEGER},
                    0, new Object[]{}));
            rl.add(lRet);
            rl.add(new FrameNode(Opcodes.F_NEW, 3,
                    new Object[]{cn.name, "net/minecraft/client/gui/GuiGraphicsExtractor", Opcodes.LONG},
                    0, new Object[]{}));
            rl.add(new InsnNode(Opcodes.RETURN));
            rl.insertBefore(lRet, new InsnNode(Opcodes.RETURN));
        }

        pending++;
        return true;
    }

    static void il_sub(InsnList el, int var) {
        el.add(new VarInsnNode(Opcodes.ILOAD, var));
        el.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "substring", "(II)Ljava/lang/String;", false));
    }

    public static void main(String[] args) throws Exception {
        String jarKind = args[0];
        boolean checkOnly = "check".equals(args[1]);
        Path work = Paths.get(args[2]);
        int count = Integer.parseInt(args[3]);
        String[] entries = new String[count];
        for (int i = 0; i < count; i++) entries[i] = args[4 + i];

        for (int i = 0; i < count; i++) {
            String entry = entries[i];
            byte[] in = Files.readAllBytes(work.resolve("in_" + i + ".class"));
            ClassNode cn = readClass(in);
            boolean changed = switch (entry) {
                case "snownee/jade/util/CommonProxy.class" -> patchJadeCommonProxy(cn);
                case "snownee/jade/addon/universal/FluidStorageProvider$Client.class" -> patchJadeFluidClient(cn);
                case "snownee/jade/addon/vanilla/ItemTooltipProvider.class" -> patchJadeItemTooltipProvider(cn);
                case "journeymap/client/render/draw/MobIconCache.class" -> patchJmMobIconCache(cn);
                case "journeymap/client/ui/dialog/GridEditorPopup.class" -> patchJmGridEditorPopup(cn);
                case "journeymap/client/ui/waypointmanager/waypoint/WaypointPanel.class" -> patchJmWaypointPanel(cn);
                case "journeymap/client/data/WorldData.class" -> patchJmWorldData(cn);
                case "journeymap/client/cartography/render/BiomeRenderer.class" -> patchJmPrintStackTrace(cn, "paintBiome", "Error in BiomeRenderer.paintBiome");
                case "journeymap/client/cartography/render/TopoRenderer.class" -> patchJmPrintStackTrace(cn, "paintContour", "Error in TopoRenderer.paintContour");
                case "com/anthonyhilyard/itemborders/config/ItemBordersConfig.class" -> patchItemBordersConfig(cn);
                case "com/anthonyhilyard/itemborders/ItemBorders.class" -> patchItemBordersRender(cn);
                case "de/keksuccino/fancymenu/util/event/acara/EventHandler.class" -> patchFancyMenuEventHandler(cn);
                case "hunternif/mc/impl/atlas/client/gui/GuiAtlas.class" -> patchAaGuiAtlas(cn);
                case "hunternif/mc/impl/atlas/core/TileDataStorage.class" -> patchAaTileDataStorage(cn);
                default -> throw new IllegalStateException("Unknown entry for " + jarKind + ": " + entry);
            };
            if (!checkOnly && changed) {
                Files.write(work.resolve("out_" + i + ".class"), writeAndVerify(cn));
            }
        }
        System.out.println("RESULT pending=" + pending + " already=" + already);
    }
}
"""


def compile_patcher(work: Path, asm_cp: str) -> None:
    javac = find_java_tool("javac")
    src = work / "PatchOptUiJadeJmFancyMenu.java"
    src.write_text(JAVA_SOURCE, encoding="utf-8")
    r = subprocess.run([javac, "-cp", asm_cp, "-d", str(work), str(src)], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"javac failed:\n{r.stderr}\n{r.stdout}")


def run_jar(jar_path: Path, targets: tuple[str, ...], work: Path, asm_cp: str, check_only: bool) -> tuple[int, dict[str, bytes]]:
    java = find_java_tool("java")
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        missing = [t for t in targets if t not in names]
        if missing:
            raise RuntimeError(f"PRECONDITION_MISMATCH: missing {missing} in {jar_path.name}")
        for i, target in enumerate(targets):
            (work / f"in_{i}.class").write_bytes(zf.read(target))
            out_f = work / f"out_{i}.class"
            if out_f.exists():
                out_f.unlink()
    mode = "check" if check_only else "apply"
    sep = ";" if sys.platform == "win32" else ":"
    cmd = [java, "-cp", f"{work}{sep}{asm_cp}", "PatchOptUiJadeJmFancyMenu", jar_path.name, mode, str(work), str(len(targets)), *targets]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"PatchOptUiJadeJmFancyMenu failed on {jar_path.name}:\n{r.stderr}\n{r.stdout}")
    lines = [ln for ln in r.stdout.splitlines() if ln.startswith("RESULT ")]
    if not lines:
        raise RuntimeError(f"Missing RESULT line on {jar_path.name}:\n{r.stdout}")
    kv = dict(tok.split("=") for tok in lines[-1].split()[1:])
    pending = int(kv["pending"])
    replacements: dict[str, bytes] = {}
    if not check_only:
        for i, target in enumerate(targets):
            out_f = work / f"out_{i}.class"
            if out_f.exists():
                replacements[target] = out_f.read_bytes()
    return pending, replacements


def resolve_jars(path: Path) -> list[tuple[Path, tuple[str, ...]]]:
    if path.is_file():
        targets = JAR_TARGETS.get(path.name)
        if targets is None:
            raise RuntimeError(f"PRECONDITION_MISMATCH: unsupported jar {path.name}")
        return [(path, targets)]
    if not path.is_dir():
        raise RuntimeError(f"PRECONDITION_MISMATCH: missing path {path}")
    found: list[tuple[Path, tuple[str, ...]]] = []
    for name, targets in JAR_TARGETS.items():
        candidate = path / name
        if candidate.is_file():
            found.append((candidate, targets))
    if not found:
        raise RuntimeError(f"PRECONDITION_MISMATCH: none of {list(JAR_TARGETS)} found in {path}")
    return found


def run_mode(target_path: Path, mode: str) -> int:
    jars = resolve_jars(target_path)
    asm_jars = find_asm_jars()
    sep = ";" if sys.platform == "win32" else ":"
    asm_cp = sep.join(str(p) for p in asm_jars)
    with tempfile.TemporaryDirectory(prefix="opt_ui_jade_jm_fm_") as td:
        work = Path(td)
        compile_patcher(work, asm_cp)
        total_pending = 0
        for jar_path, targets in jars:
            if mode == "check":
                pending, _ = run_jar(jar_path, targets, work, asm_cp, check_only=True)
                total_pending += pending
                print(f"{'PATCHED' if pending == 0 else 'UNPATCHED'} {jar_path.name} (pending={pending})")
            elif mode == "apply":
                pending, replacements = run_jar(jar_path, targets, work, asm_cp, check_only=False)
                if not replacements:
                    print(f"ALREADY_PATCHED {jar_path.name}")
                else:
                    rewrite_jar_atomic(jar_path, replacements)
                    verify_zip_integrity(jar_path)
                    print(f"APPLIED {jar_path.name} (classes={len(replacements)}, sha256={sha256_file(jar_path)})")
        if mode == "check":
            return 0 if total_pending == 0 else 1
        return 0


def run_self_test(target_path: Path) -> int:
    jars = resolve_jars(target_path)
    asm_jars = find_asm_jars()
    sep = ";" if sys.platform == "win32" else ":"
    asm_cp = sep.join(str(p) for p in asm_jars)
    with tempfile.TemporaryDirectory(prefix="opt_ui_st_") as td:
        tdir = Path(td)
        work = tdir / "work"
        work.mkdir()
        compile_patcher(work, asm_cp)
        ok_all = True
        for jar_path, targets in jars:
            a, b = tdir / f"a_{jar_path.name}", tdir / f"b_{jar_path.name}"
            shutil.copy2(jar_path, a)
            shutil.copy2(jar_path, b)
            p_pre, _ = run_jar(a, targets, work, asm_cp, check_only=True)
            _, r1 = run_jar(a, targets, work, asm_cp, check_only=False)
            if r1:
                rewrite_jar_atomic(a, r1)
                verify_zip_integrity(a)
            p_post, _ = run_jar(a, targets, work, asm_cp, check_only=True)
            h1 = sha256_file(a)
            _, r2 = run_jar(a, targets, work, asm_cp, check_only=False)
            h2 = sha256_file(a)
            _, rb = run_jar(b, targets, work, asm_cp, check_only=False)
            if rb:
                rewrite_jar_atomic(b, rb)
                verify_zip_integrity(b)
            hb = sha256_file(b)
            with zipfile.ZipFile(a, "r") as zf:
                tz = zf.testzip()
                bad_jij = [
                    i.filename for i in zf.infolist()
                    if i.filename.startswith("META-INF/jarjar/") and i.filename.endswith(".jar")
                    and i.compress_type != zipfile.ZIP_STORED
                ]
            ok = (p_post == 0 and not r2 and h1 == h2 and h1 == hb and tz is None and not bad_jij)
            ok_all = ok_all and ok
            print(f"SELF_TEST {jar_path.name}: pre={p_pre} post={p_post} idem={not r2 and h1 == h2} det={h1 == hb} testzip={tz} bad_jij={bad_jij} sha256={h1}")
        # Negative test on empty jar
        neg_jar = tdir / "Jade-mc26.4-NeoForge-26.4.1.jar"
        with zipfile.ZipFile(neg_jar, "w") as zout:
            zout.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")
        neg_ok = False
        try:
            run_jar(neg_jar, JAR_TARGETS["Jade-mc26.4-NeoForge-26.4.1.jar"], work, asm_cp, check_only=True)
        except RuntimeError as e:
            neg_ok = "PRECONDITION_MISMATCH" in str(e)
        print(f"SELF_TEST negative_precondition={neg_ok}")
        return 0 if (ok_all and neg_ok) else 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--self-test", action="store_true")
    ap.add_argument("--mods", type=Path, help="Mods directory containing target JARs")
    ap.add_argument("target", nargs="?", type=Path, help="Target JAR file or mods directory")
    args = ap.parse_args()
    target = args.mods or args.target
    if target is None:
        ap.error("Provide --mods <dir> or positional <jar_or_dir>")
    try:
        if args.self_test:
            return run_self_test(target)
        return run_mode(target, "check" if args.check else "apply")
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
