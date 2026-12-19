#!/usr/bin/env python3
"""Swarm Phase 2 (#301) Run A bug-fix & hot-path ASM patcher for MC 26.4.

Deterministic, idempotent --apply / --check patcher using OW2 ASM 9.11
(EXPAND_FRAMES + COMPUTE_MAXS + explicit F_NEW frames) covering ONLY these 5
jars (6 classes; BrandonsCore is intentionally untouched):

  1. productivebees-26.4-13.13.0.jar
     - cy/jdkdigital/productivebees/common/item/GeneBottle::appendHoverText:
       When hovering an uninitialized/empty gene_bottle without
       ModDataComponents.BEE_NAME, stack.get(BEE_NAME) returns null and
       Component.literal(null) throws NullPointerException: text is null.
       Fix: skip the "productivebees.gene_bottle.tooltip.bee" line when
       stack.get(BEE_NAME) == null, preserving the ".use" line.

  2. AE2-Suite-26.4.jar
     - appeng/debug/ItemGenBlockEntity::addPossibleItem(Item, Queue):
       Placing ae2:debug_item_gen calls initGlobalPossibleItems(), iterating all
       35,564 BuiltInRegistries.ITEM entries and allocating `maxDamage`
       separate ItemStack.copy() objects per damageable item into static
       SHARED_POSSIBLE_ITEMS (tens of millions of copies from high-durability
       modded tools -> 8 GB heap OOM).
       Fix: return early when queue.size() >= 65536 and clamp maxDamage via
       Math.min(maxDamage, 4).
       Preserves ZIP_DEFLATED compresslevel=6 on .class entries and ZIP_STORED
       + exact size/CRC32 on nested jarjar entries.

  3. curios-neoforge-18.0.0-beta.2+26.4.jar
     - top/theillusivec4/curios/CuriosCommonMod::itemCacheKey(ItemStack):
       Called on every findFirstCurio(Item) / findCurios(Item) lookup (per-tick
       across many mods). CurioInventory's Guava caches are already bounded
       (maximumSize=100, expireAfterWrite=1s), NOT an unbounded leak, but
       itemCacheKey ran Stream.map(TypedDataComponent::toString)
       .reduce((s, s2) -> s + s2) -> O(N^2) StringConcatHelper + Stream/Optional
       allocations on every call (in MC 26.4 nearly every item has 6-10 default
       components so isEmpty() is always false).
       Fix: replace body with a single-pass StringBuilder producing the exact
       character-for-character identical key (`id` when empty, or
       `id + "Optional[" + c0 + c1 + ... + "]"` when non-empty). Kept intact
       for any external callers.
     - top/theillusivec4/curios/common/capability/CurioInventoryCapability
       (#348 FPS fix):
       `findFirstCurio(Item)` / `findCurios(Item)` called
       `item.getDefaultInstance()` (allocating a fresh ItemStack) and
       `CuriosCommonMod.itemCacheKey(...)` (serializing every DataComponent and
       Holder$Reference via `.toString()`), then queried a Guava LocalCache
       (and the Predicate overloads unconditionally called `cache.put("", ...)`
       even when `cacheKey` was empty), plus `getCurios()` wrapped `asMap()` in
       `Collections.unmodifiableMap` and did `keySet()` + `map.get()`. In live
       profiling (#347), this burned 4/5 (80%) of steady-state Render thread
       samples (`Xaero` `RadarStateUpdater` -> `irons_spellbooks`
       `isInvisibleTo` -> `CurioBaseItem.isEquippedBy`), 1/10 of Server thread
       samples, and ~2 full cores of G1 concurrent marking.
       Fix: replace `findFirstCurio(Item)`, `findFirstCurio(Predicate, boolean,
       String)`, `findCurios(Item)`, and `findCurios(Predicate, boolean, String)`
       with direct, cache-free scans over `this.curioInventory.asMap()` using
       `isEmpty()` fast-path and `entrySet().iterator()`. Preserves exact
       semantics: `stack.getItem() == item`, `includeInactive` /
       `getActiveStates()`, `getRenders()` -> `SlotContext(id, livingEntity, i,
       false, visible)`, `Optional.empty()` / mutable `ArrayList<SlotResult>`,
       and `0` calls to `itemCacheKey` or `firstCurioCache`/`findCuriosCache`.

  4. enderio-1.0.0.0-port-26.4+51b5c4ad37.jar
     - com/enderio/enderio/init/EIOMenuScreens::<clinit>:
       SoulEngineScreen (standard 3-arg ctor) and SoulEngineMenu /
       EIOMenus.SOUL_ENGINE exist (plus textures/gui/screen/soul_engine.png),
       but EIOMenuScreens omitted registering SOUL_ENGINE.
       Fix: append MENU_SCREENS.registerScreen(EIOMenus.SOUL_ENGINE,
       SoulEngineScreen::new) right before return in <clinit>.

  5. kubejs-neoforge-26.4-8.0.6.jar
     - dev/latvian/mods/kubejs/client/KubeJSClientEventHandler:
       KubeJSMenus.MENU ("kubejs:menu") is registered and KubeJSScreen is
       already ported to MC 26.4 (standard 3-arg ctor, extractRenderState /
       extractBackground, generic_background.png present), but had 0 callers
       registering it to ClientRegistries.MENU_SCREEN.
       Fix: add @SubscribeEvent public static void
       oalgo$registerMenuScreens(RegisterEvent) (plus private static synthetic
       oalgo$kubejsScreenConstructor()) calling
       event.register(ClientRegistries.MENU_SCREEN,
       Identifier.fromNamespaceAndPath("kubejs", "menu"),
       KubeJSClientEventHandler::oalgo$kubejsScreenConstructor).

Intentionally NOT modified:
  - BrandonsCore-26.4-3.2.1.9999.jar (brandonscore:player_access): 0 Screen /
    AbstractContainerScreen subclasses exist in the jar, and
    ClientPacketHandler cases 5 (C_PLAYER_ACCESS) and 6
    (C_PLAYER_ACCESS_UPDATE) are both immediate no-op returns (unported admin
    command stub).

Usage:
  python port/tools/patch_swarm_p2_runA_fixes_26_4.py --check [mods_dir] [--asm-dir <dir>]
  python port/tools/patch_swarm_p2_runA_fixes_26_4.py --apply [mods_dir] [--asm-dir <dir>]
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import tempfile
import time
import zipfile
import zlib
from pathlib import Path

CLIENT_DIR = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local")) / "OalgoCraft" / "_client"
DEFAULT_MODS_DIR = Path(os.environ.get("OALGO_MODS_DIR", str(CLIENT_DIR / "game" / "mods")))
DEFAULT_ASM_DIR = Path(os.environ.get("OALGO_ASM_DIR", str(CLIENT_DIR / "libraries" / "org" / "ow2" / "asm")))
DEFAULT_JAVA = Path(os.environ.get("OALGO_JAVA_EXE", str(CLIENT_DIR / "runtime" / "java-25" / "bin" / "java.exe")))
DEFAULT_JAVAC = Path(
    os.environ.get(
        "OALGO_JAVAC_EXE",
        r"C:\Program Files\Eclipse Adoptium\jdk-21.0.12.8-hotspot\bin\javac.exe",
    )
)

PB_JAR = "productivebees-26.4-13.13.0.jar"
AE2_JAR = "AE2-Suite-26.4.jar"
CURIOS_JAR = "curios-neoforge-18.0.0-beta.2+26.4.jar"
EIO_JAR = "enderio-1.0.0.0-port-26.4+51b5c4ad37.jar"
KJS_JAR = "kubejs-neoforge-26.4-8.0.6.jar"

TARGETS: tuple[tuple[str, str, str], ...] = (
    ("pb", PB_JAR, "cy/jdkdigital/productivebees/common/item/GeneBottle.class"),
    ("ae2", AE2_JAR, "appeng/debug/ItemGenBlockEntity.class"),
    ("curios", CURIOS_JAR, "top/theillusivec4/curios/CuriosCommonMod.class"),
    ("curios_cap", CURIOS_JAR, "top/theillusivec4/curios/common/capability/CurioInventoryCapability.class"),
    ("eio", EIO_JAR, "com/enderio/enderio/init/EIOMenuScreens.class"),
    ("kjs", KJS_JAR, "dev/latvian/mods/kubejs/client/KubeJSClientEventHandler.class"),
)
OWNED_JARS = frozenset(jar for _, jar, _ in TARGETS)

FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)
SIG_RE = re.compile(r"^META-INF/[^/]+\.(?:SF|RSA|DSA|EC)$", re.IGNORECASE)

JAVA_ASM_SRC = r"""
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Arrays;

import org.objectweb.asm.AnnotationVisitor;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Handle;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.Type;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.AnnotationNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.IincInsnNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.IntInsnNode;
import org.objectweb.asm.tree.InvokeDynamicInsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.LdcInsnNode;
import org.objectweb.asm.tree.LineNumberNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TypeInsnNode;
import org.objectweb.asm.tree.VarInsnNode;

public final class SwarmP2RunAAsmPatcher {
    private static final Handle LMF = new Handle(
            Opcodes.H_INVOKESTATIC,
            "java/lang/invoke/LambdaMetafactory",
            "metafactory",
            "(Ljava/lang/invoke/MethodHandles$Lookup;Ljava/lang/String;Ljava/lang/invoke/MethodType;"
                    + "Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodHandle;Ljava/lang/invoke/MethodType;)"
                    + "Ljava/lang/invoke/CallSite;",
            false);

    private static final String SCREEN_CTOR_DESC = "Lnet/minecraft/client/gui/screens/MenuScreens$ScreenConstructor;";
    private static final String SCREEN_SAM_DESC =
            "(Lnet/minecraft/world/inventory/AbstractContainerMenu;"
                    + "Lnet/minecraft/world/entity/player/Inventory;"
                    + "Lnet/minecraft/network/chat/Component;)"
                    + "Lnet/minecraft/client/gui/screens/Screen;";

    public static void main(String[] args) throws IOException {
        if (args.length != 3) {
            System.err.println("Usage: SwarmP2RunAAsmPatcher (--check|--apply) <key> <classFile>");
            System.exit(2);
        }
        boolean apply;
        if ("--apply".equals(args[0])) {
            apply = true;
        } else if ("--check".equals(args[0])) {
            apply = false;
        } else {
            System.err.println("Invalid mode: " + args[0]);
            System.exit(2);
            return;
        }
        String key = args[1];
        Path clsPath = Path.of(args[2]);
        byte[] orig = Files.readAllBytes(clsPath);

        ClassReader cr = new ClassReader(orig);
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        cr.accept(cn, ClassReader.EXPAND_FRAMES);

        boolean changed;
        switch (key) {
            case "pb":
                changed = patchGeneBottle(cn);
                break;
            case "ae2":
                changed = patchItemGenBlockEntity(cn);
                break;
            case "curios":
                changed = patchCuriosCommonMod(cn);
                break;
            case "curios_cap":
                changed = patchCurioInventoryCapability(cn);
                break;
            case "eio":
                changed = patchEIOMenuScreens(cn);
                break;
            case "kjs":
                changed = patchKubeJSClientEventHandler(cn);
                break;
            default:
                throw new IllegalArgumentException("Unknown patch key: " + key);
        }

        if (!changed) {
            System.out.println("ALREADY_PATCHED " + key);
            return;
        }
        if (!apply) {
            System.out.println("NEEDS_PATCH " + key);
            System.exit(10);
            return;
        }

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();

        // Re-parse to confirm ASM structural integrity
        ClassReader verifyCr = new ClassReader(out);
        ClassNode verifyCn = new ClassNode(Opcodes.ASM9);
        verifyCr.accept(verifyCn, ClassReader.EXPAND_FRAMES);

        Files.write(clsPath, out);
        System.out.println("PATCHED " + key + " " + orig.length + " -> " + out.length);
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && desc.equals(m.desc)) {
                return m;
            }
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode n) {
        AbstractInsnNode cur = n == null ? null : n.getPrevious();
        while (cur != null && (cur instanceof LabelNode || cur instanceof LineNumberNode || cur instanceof FrameNode)) {
            cur = cur.getPrevious();
        }
        return cur;
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode cur = n == null ? null : n.getNext();
        while (cur != null && (cur instanceof LabelNode || cur instanceof LineNumberNode || cur instanceof FrameNode)) {
            cur = cur.getNext();
        }
        return cur;
    }

    private static AbstractInsnNode firstReal(InsnList list) {
        AbstractInsnNode cur = list.getFirst();
        while (cur != null && (cur instanceof LabelNode || cur instanceof LineNumberNode || cur instanceof FrameNode)) {
            cur = cur.getNext();
        }
        return cur;
    }

    // 1. ProductiveBees GeneBottle.appendHoverText null-guard on BEE_NAME
    private static boolean patchGeneBottle(ClassNode cn) {
        String owner = "cy/jdkdigital/productivebees/common/item/GeneBottle";
        String desc = "(Lnet/minecraft/world/item/ItemStack;"
                + "Lnet/minecraft/world/item/Item$TooltipContext;"
                + "Lnet/minecraft/world/item/component/TooltipDisplay;"
                + "Ljava/util/function/Consumer;"
                + "Lnet/minecraft/world/item/TooltipFlag;)V";
        if (!owner.equals(cn.name)) {
            throw new IllegalStateException("Unexpected class: " + cn.name);
        }
        MethodNode mn = findMethod(cn, "appendHoverText", desc);

        LdcInsnNode beeLdc = null;
        LdcInsnNode useLdc = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode) {
                Object cst = ((LdcInsnNode) n).cst;
                if ("productivebees.gene_bottle.tooltip.bee".equals(cst)) {
                    beeLdc = (LdcInsnNode) n;
                } else if ("productivebees.gene_bottle.tooltip.use".equals(cst)) {
                    useLdc = (LdcInsnNode) n;
                }
            }
        }
        if (beeLdc == null || useLdc == null) {
            throw new IllegalStateException("Missing expected GeneBottle tooltip LDC constants");
        }

        // Idempotency: check if BEE_NAME IFNULL guard already precedes beeLdc
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null && n != beeLdc; n = n.getNext()) {
            if (n instanceof JumpInsnNode && n.getOpcode() == Opcodes.IFNULL) {
                AbstractInsnNode p = prevReal(n);
                if (p instanceof MethodInsnNode
                        && "net/minecraft/world/item/ItemStack".equals(((MethodInsnNode) p).owner)
                        && "get".equals(((MethodInsnNode) p).name)) {
                    return false;
                }
            }
        }

        AbstractInsnNode beeAnchor = prevReal(beeLdc);
        AbstractInsnNode useAnchor = prevReal(useLdc);
        if (!(beeAnchor instanceof VarInsnNode) || beeAnchor.getOpcode() != Opcodes.ALOAD || ((VarInsnNode) beeAnchor).var != 4) {
            throw new IllegalStateException("Expected ALOAD 4 before .bee LDC");
        }
        if (!(useAnchor instanceof VarInsnNode) || useAnchor.getOpcode() != Opcodes.ALOAD || ((VarInsnNode) useAnchor).var != 4) {
            throw new IllegalStateException("Expected ALOAD 4 before .use LDC");
        }

        LabelNode useLabel = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 1));
        guard.add(new FieldInsnNode(
                Opcodes.GETSTATIC,
                "cy/jdkdigital/productivebees/init/ModDataComponents",
                "BEE_NAME",
                "Ljava/util/function/Supplier;"));
        guard.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL,
                "net/minecraft/world/item/ItemStack",
                "get",
                "(Ljava/util/function/Supplier;)Ljava/lang/Object;",
                false));
        guard.add(new JumpInsnNode(Opcodes.IFNULL, useLabel));
        mn.instructions.insertBefore(beeAnchor, guard);

        InsnList target = new InsnList();
        target.add(useLabel);
        target.add(new FrameNode(
                Opcodes.F_NEW,
                6,
                new Object[] {
                    owner,
                    "net/minecraft/world/item/ItemStack",
                    "net/minecraft/world/item/Item$TooltipContext",
                    "net/minecraft/world/item/component/TooltipDisplay",
                    "java/util/function/Consumer",
                    "net/minecraft/world/item/TooltipFlag"
                },
                0,
                new Object[0]));
        mn.instructions.insertBefore(useAnchor, target);
        return true;
    }

    // 2. AE2 ItemGenBlockEntity.addPossibleItem cap queue size (65536) & maxDamage (4)
    private static boolean patchItemGenBlockEntity(ClassNode cn) {
        String owner = "appeng/debug/ItemGenBlockEntity";
        String desc = "(Lnet/minecraft/world/item/Item;Ljava/util/Queue;)V";
        if (!owner.equals(cn.name)) {
            throw new IllegalStateException("Unexpected class: " + cn.name);
        }
        MethodNode mn = findMethod(cn, "addPossibleItem", desc);

        boolean hasQueueCap = false;
        boolean hasDmgCap = false;
        MethodInsnNode getMaxDmg = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode && Integer.valueOf(65536).equals(((LdcInsnNode) n).cst)) {
                hasQueueCap = true;
            }
            if (n instanceof MethodInsnNode) {
                MethodInsnNode mi = (MethodInsnNode) n;
                if ("java/lang/Math".equals(mi.owner) && "min".equals(mi.name) && "(II)I".equals(mi.desc)) {
                    hasDmgCap = true;
                }
                if ("net/minecraft/world/item/ItemStack".equals(mi.owner)
                        && "getMaxDamage".equals(mi.name)
                        && "()I".equals(mi.desc)) {
                    getMaxDmg = mi;
                }
            }
        }
        if (hasQueueCap && hasDmgCap) {
            return false;
        }
        if (hasQueueCap || hasDmgCap) {
            throw new IllegalStateException("Partially patched ItemGenBlockEntity.addPossibleItem");
        }
        if (getMaxDmg == null) {
            throw new IllegalStateException("Missing ItemStack.getMaxDamage() in addPossibleItem");
        }

        AbstractInsnNode first = firstReal(mn.instructions);
        if (first == null) {
            throw new IllegalStateException("Empty addPossibleItem");
        }

        LabelNode contLabel = new LabelNode();
        InsnList capGuard = new InsnList();
        capGuard.add(new VarInsnNode(Opcodes.ALOAD, 1));
        capGuard.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Queue", "size", "()I", true));
        capGuard.add(new LdcInsnNode(Integer.valueOf(65536)));
        capGuard.add(new JumpInsnNode(Opcodes.IF_ICMPLT, contLabel));
        capGuard.add(new InsnNode(Opcodes.RETURN));
        capGuard.add(contLabel);
        capGuard.add(new FrameNode(
                Opcodes.F_NEW,
                2,
                new Object[] {"net/minecraft/world/item/Item", "java/util/Queue"},
                0,
                new Object[0]));
        mn.instructions.insertBefore(first, capGuard);

        InsnList clamp = new InsnList();
        clamp.add(new InsnNode(Opcodes.ICONST_4));
        clamp.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
        mn.instructions.insert(getMaxDmg, clamp);
        return true;
    }

    // 3. Curios CuriosCommonMod.itemCacheKey O(N) StringBuilder (exact output preserved)
    private static boolean patchCuriosCommonMod(ClassNode cn) {
        String owner = "top/theillusivec4/curios/CuriosCommonMod";
        String desc = "(Lnet/minecraft/world/item/ItemStack;)Ljava/lang/String;";
        if (!owner.equals(cn.name)) {
            throw new IllegalStateException("Unexpected class: " + cn.name);
        }
        MethodNode mn = findMethod(cn, "itemCacheKey", desc);

        boolean hasSb = false;
        boolean hasStream = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode && n.getOpcode() == Opcodes.NEW
                    && "java/lang/StringBuilder".equals(((TypeInsnNode) n).desc)) {
                hasSb = true;
            }
            if (n instanceof MethodInsnNode && "stream".equals(((MethodInsnNode) n).name)) {
                hasStream = true;
            }
        }
        if (hasSb && !hasStream) {
            return false;
        }
        if (!hasStream) {
            throw new IllegalStateException("Unexpected CuriosCommonMod.itemCacheKey body (no stream call)");
        }

        // locals: 0=stack, 1=id, 2=comps, 3=sb, 4=it
        InsnList insns = new InsnList();
        LabelNode nonEmpty = new LabelNode();
        LabelNode loopHead = new LabelNode();
        LabelNode loopEnd = new LabelNode();

        // String id = BuiltInRegistries.ITEM.getKey(stack.getItem()).toString();
        insns.add(new FieldInsnNode(
                Opcodes.GETSTATIC,
                "net/minecraft/core/registries/BuiltInRegistries",
                "ITEM",
                "Lnet/minecraft/core/DefaultedRegistry;"));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL,
                "net/minecraft/world/item/ItemStack",
                "getItem",
                "()Lnet/minecraft/world/item/Item;",
                false));
        insns.add(new MethodInsnNode(
                Opcodes.INVOKEINTERFACE,
                "net/minecraft/core/DefaultedRegistry",
                "getKey",
                "(Ljava/lang/Object;)Lnet/minecraft/resources/Identifier;",
                true));
        insns.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL,
                "net/minecraft/resources/Identifier",
                "toString",
                "()Ljava/lang/String;",
                false));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 1));

        // DataComponentMap comps = stack.getComponents();
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL,
                "net/minecraft/world/item/ItemStack",
                "getComponents",
                "()Lnet/minecraft/core/component/DataComponentMap;",
                false));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 2));

        // if (comps.isEmpty()) return id;
        insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
        insns.add(new MethodInsnNode(
                Opcodes.INVOKEINTERFACE,
                "net/minecraft/core/component/DataComponentMap",
                "isEmpty",
                "()Z",
                true));
        insns.add(new JumpInsnNode(Opcodes.IFEQ, nonEmpty));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new InsnNode(Opcodes.ARETURN));

        // nonEmpty: StringBuilder sb = new StringBuilder(id.length() + (comps.size() << 5) + 10);
        insns.add(nonEmpty);
        insns.add(new FrameNode(
                Opcodes.F_NEW,
                3,
                new Object[] {
                    "net/minecraft/world/item/ItemStack",
                    "java/lang/String",
                    "net/minecraft/core/component/DataComponentMap"
                },
                0,
                new Object[0]));
        insns.add(new TypeInsnNode(Opcodes.NEW, "java/lang/StringBuilder"));
        insns.add(new InsnNode(Opcodes.DUP));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "length", "()I", false));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
        insns.add(new MethodInsnNode(
                Opcodes.INVOKEINTERFACE,
                "net/minecraft/core/component/DataComponentMap",
                "size",
                "()I",
                true));
        insns.add(new InsnNode(Opcodes.ICONST_5));
        insns.add(new InsnNode(Opcodes.ISHL));
        insns.add(new InsnNode(Opcodes.IADD));
        insns.add(new IntInsnNode(Opcodes.BIPUSH, 10));
        insns.add(new InsnNode(Opcodes.IADD));
        insns.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/StringBuilder", "<init>", "(I)V", false));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 3));

        // sb.append(id).append("Optional[");
        insns.add(new VarInsnNode(Opcodes.ALOAD, 3));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
        insns.add(new LdcInsnNode("Optional["));
        insns.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
        insns.add(new InsnNode(Opcodes.POP));

        // Iterator it = comps.iterator();
        insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
        insns.add(new MethodInsnNode(
                Opcodes.INVOKEINTERFACE,
                "net/minecraft/core/component/DataComponentMap",
                "iterator",
                "()Ljava/util/Iterator;",
                true));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 4));

        // while (it.hasNext()) sb.append(it.next());
        insns.add(loopHead);
        insns.add(new FrameNode(
                Opcodes.F_NEW,
                5,
                new Object[] {
                    "net/minecraft/world/item/ItemStack",
                    "java/lang/String",
                    "net/minecraft/core/component/DataComponentMap",
                    "java/lang/StringBuilder",
                    "java/util/Iterator"
                },
                0,
                new Object[0]));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 4));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        insns.add(new JumpInsnNode(Opcodes.IFEQ, loopEnd));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 3));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 4));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        insns.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/Object;)Ljava/lang/StringBuilder;", false));
        insns.add(new InsnNode(Opcodes.POP));
        insns.add(new JumpInsnNode(Opcodes.GOTO, loopHead));

        // sb.append(']'); return sb.toString();
        insns.add(loopEnd);
        insns.add(new FrameNode(
                Opcodes.F_NEW,
                5,
                new Object[] {
                    "net/minecraft/world/item/ItemStack",
                    "java/lang/String",
                    "net/minecraft/core/component/DataComponentMap",
                    "java/lang/StringBuilder",
                    "java/util/Iterator"
                },
                0,
                new Object[0]));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 3));
        insns.add(new IntInsnNode(Opcodes.BIPUSH, ']'));
        insns.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(C)Ljava/lang/StringBuilder;", false));
        insns.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "toString", "()Ljava/lang/String;", false));
        insns.add(new InsnNode(Opcodes.ARETURN));

        mn.instructions.clear();
        mn.instructions.add(insns);
        mn.tryCatchBlocks = new ArrayList<>();
        mn.localVariables = new ArrayList<>();
        mn.visibleLocalVariableAnnotations = null;
        mn.invisibleLocalVariableAnnotations = null;
        return true;
    }

    // 3b. Curios CurioInventoryCapability: direct cache-free slot scan (#348 FPS fix)
    private static boolean patchCurioInventoryCapability(ClassNode cn) {
        String owner = "top/theillusivec4/curios/common/capability/CurioInventoryCapability";
        if (!owner.equals(cn.name)) {
            throw new IllegalStateException("Unexpected class: " + cn.name);
        }
        MethodNode mFirstItem = findMethod(
                cn, "findFirstCurio", "(Lnet/minecraft/world/item/Item;)Ljava/util/Optional;");
        MethodNode mFirstPred = findMethod(
                cn, "findFirstCurio", "(Ljava/util/function/Predicate;ZLjava/lang/String;)Ljava/util/Optional;");
        MethodNode mAllItem = findMethod(
                cn, "findCurios", "(Lnet/minecraft/world/item/Item;)Ljava/util/List;");
        MethodNode mAllPred = findMethod(
                cn, "findCurios", "(Ljava/util/function/Predicate;ZLjava/lang/String;)Ljava/util/List;");

        int oldMarkers = 0;
        if (hasMethodCall(mFirstItem, "top/theillusivec4/curios/CuriosCommonMod", "itemCacheKey")) {
            oldMarkers++;
        }
        if (hasMethodCall(mAllItem, "top/theillusivec4/curios/CuriosCommonMod", "itemCacheKey")) {
            oldMarkers++;
        }
        if (hasFieldRef(mFirstPred, "top/theillusivec4/curios/common/capability/CurioInventory", "firstCurioCache")) {
            oldMarkers++;
        }
        if (hasFieldRef(mAllPred, "top/theillusivec4/curios/common/capability/CurioInventory", "findCuriosCache")) {
            oldMarkers++;
        }

        int newMarkers = 0;
        for (MethodNode mn : new MethodNode[] { mFirstItem, mFirstPred, mAllItem, mAllPred }) {
            if (hasMethodCall(mn, "top/theillusivec4/curios/common/capability/CurioInventory", "asMap")) {
                newMarkers++;
            }
        }
        if (oldMarkers == 0 && newMarkers == 4) {
            return false;
        }
        if (oldMarkers != 4 || newMarkers != 0) {
            throw new IllegalStateException("Unexpected CurioInventoryCapability state (old="
                    + oldMarkers + ", new=" + newMarkers + ")");
        }

        replaceMethodBody(mFirstItem, buildCurioScanBody(true, false));
        replaceMethodBody(mFirstPred, buildCurioScanBody(false, false));
        replaceMethodBody(mAllItem, buildCurioScanBody(true, true));
        replaceMethodBody(mAllPred, buildCurioScanBody(false, true));
        return true;
    }

    private static boolean hasMethodCall(MethodNode mn, String owner, String name) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode) {
                MethodInsnNode mi = (MethodInsnNode) n;
                if (owner.equals(mi.owner) && name.equals(mi.name)) {
                    return true;
                }
            }
        }
        return false;
    }

    private static boolean hasFieldRef(MethodNode mn, String owner, String name) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode) {
                FieldInsnNode fi = (FieldInsnNode) n;
                if (owner.equals(fi.owner) && name.equals(fi.name)) {
                    return true;
                }
            }
        }
        return false;
    }

    private static void replaceMethodBody(MethodNode mn, InsnList insns) {
        mn.instructions.clear();
        mn.instructions.add(insns);
        mn.tryCatchBlocks = new ArrayList<>();
        mn.localVariables = new ArrayList<>();
        mn.visibleLocalVariableAnnotations = null;
        mn.invisibleLocalVariableAnnotations = null;
    }

    private static Object[] concatLocals(Object[] base, Object... extra) {
        Object[] out = Arrays.copyOf(base, base.length + extra.length);
        System.arraycopy(extra, 0, out, base.length, extra.length);
        return out;
    }

    private static InsnList buildCurioScanBody(boolean byItem, boolean findAll) {
        final String CIC = "top/theillusivec4/curios/common/capability/CurioInventoryCapability";
        final String CINV = "top/theillusivec4/curios/common/capability/CurioInventory";
        final String HANDLER = "top/theillusivec4/curios/api/type/inventory/ICurioStacksHandler";
        final String DYN = "top/theillusivec4/curios/api/type/inventory/IDynamicStackHandler";
        final String SCTX = "top/theillusivec4/curios/api/SlotContext";
        final String SRES = "top/theillusivec4/curios/api/SlotResult";
        final String ITEM = "net/minecraft/world/item/Item";
        final String STACK = "net/minecraft/world/item/ItemStack";
        final String LIVING = "net/minecraft/world/entity/LivingEntity";
        final String NNL = "net/minecraft/core/NonNullList";
        final String MAP = "java/util/Map";
        final String ENTRY = "java/util/Map$Entry";
        final String SET = "java/util/Set";
        final String ITER = "java/util/Iterator";
        final String PRED = "java/util/function/Predicate";
        final String OPT = "java/util/Optional";
        final String ALIST = "java/util/ArrayList";
        final String BOOL = "java/lang/Boolean";
        final String STR = "java/lang/String";

        int base = byItem ? 2 : 4;
        int lMap = base;
        int lRes = findAll ? base + 1 : -1;
        int lIt = findAll ? base + 2 : base + 1;
        int lEntry = lIt + 1;
        int lHandler = lIt + 2;
        int lStacks = lIt + 3;
        int lSlots = lIt + 4;
        int lIdx = lIt + 5;
        int lStack = lIt + 6;
        int lRenders = lIt + 7;
        int lVis = lIt + 8;

        Object[] paramLocals = byItem
                ? new Object[] { CIC, ITEM }
                : new Object[] { CIC, PRED, Opcodes.INTEGER, STR };
        Object[] mapLocals = concatLocals(paramLocals, MAP);
        Object[] outerLocals = findAll
                ? concatLocals(mapLocals, ALIST, ITER)
                : concatLocals(mapLocals, ITER);
        Object[] innerLocals = concatLocals(outerLocals, ENTRY, HANDLER, DYN, Opcodes.INTEGER, Opcodes.INTEGER);
        Object[] stackLocals = concatLocals(innerLocals, STACK);
        Object[] visLocals = concatLocals(stackLocals, NNL, Opcodes.INTEGER);
        Object[] emptyStack = new Object[0];

        InsnList il = new InsnList();
        LabelNode lNonEmpty = new LabelNode();
        LabelNode lOuter = new LabelNode();
        LabelNode lInner = new LabelNode();
        LabelNode lTestPred = new LabelNode();
        LabelNode lMatched = new LabelNode();
        LabelNode lVisDone = new LabelNode();
        LabelNode lNextSlot = new LabelNode();
        LabelNode lDone = new LabelNode();

        // Map curios = this.curioInventory.asMap();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, CIC, "curioInventory", "L" + CINV + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CINV, "asMap", "()Ljava/util/Map;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, lMap));

        // if (curios.isEmpty()) return Optional.empty() / new ArrayList<>();
        il.add(new VarInsnNode(Opcodes.ALOAD, lMap));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MAP, "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNonEmpty));
        if (findAll) {
            il.add(new TypeInsnNode(Opcodes.NEW, ALIST));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ALIST, "<init>", "()V", false));
        } else {
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OPT, "empty", "()Ljava/util/Optional;", false));
        }
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lNonEmpty);
        il.add(new FrameNode(Opcodes.F_NEW, mapLocals.length, mapLocals, 0, emptyStack));
        if (findAll) {
            il.add(new TypeInsnNode(Opcodes.NEW, ALIST));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ALIST, "<init>", "()V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, lRes));
        }
        // Iterator it = curios.entrySet().iterator();
        il.add(new VarInsnNode(Opcodes.ALOAD, lMap));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MAP, "entrySet", "()Ljava/util/Set;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, SET, "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, lIt));

        // while (it.hasNext())
        il.add(lOuter);
        il.add(new FrameNode(Opcodes.F_NEW, outerLocals.length, outerLocals, 0, emptyStack));
        il.add(new VarInsnNode(Opcodes.ALOAD, lIt));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
        il.add(new VarInsnNode(Opcodes.ALOAD, lIt));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, ENTRY));
        il.add(new VarInsnNode(Opcodes.ASTORE, lEntry));
        il.add(new VarInsnNode(Opcodes.ALOAD, lEntry));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ENTRY, "getValue", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, HANDLER));
        il.add(new VarInsnNode(Opcodes.ASTORE, lHandler));
        il.add(new VarInsnNode(Opcodes.ALOAD, lHandler));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, HANDLER, "getStacks", "()L" + DYN + ";", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, lStacks));
        il.add(new VarInsnNode(Opcodes.ALOAD, lStacks));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, DYN, "getSlots", "()I", true));
        il.add(new VarInsnNode(Opcodes.ISTORE, lSlots));
        il.add(new VarInsnNode(Opcodes.ILOAD, lSlots));
        il.add(new JumpInsnNode(Opcodes.IFLE, lOuter));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, lIdx));

        // for (int i = 0; i < slots; i++)
        il.add(lInner);
        il.add(new FrameNode(Opcodes.F_NEW, innerLocals.length, innerLocals, 0, emptyStack));
        il.add(new VarInsnNode(Opcodes.ILOAD, lIdx));
        il.add(new VarInsnNode(Opcodes.ILOAD, lSlots));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lOuter));
        il.add(new VarInsnNode(Opcodes.ALOAD, lStacks));
        il.add(new VarInsnNode(Opcodes.ILOAD, lIdx));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, DYN, "getStackInSlot", "(I)L" + STACK + ";", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, lStack));
        il.add(new VarInsnNode(Opcodes.ALOAD, lStack));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STACK, "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lNextSlot));

        if (byItem) {
            // Check item identity first so non-matching slots never call getActiveStates().
            il.add(new VarInsnNode(Opcodes.ALOAD, lStack));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STACK, "getItem", "()L" + ITEM + ";", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lNextSlot));
            // if (active.size() > i && !active.get(i)) continue;
            il.add(new VarInsnNode(Opcodes.ALOAD, lHandler));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, HANDLER, "getActiveStates", "()L" + NNL + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, lRenders));
            il.add(new VarInsnNode(Opcodes.ALOAD, lRenders));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, NNL, "size", "()I", false));
            il.add(new VarInsnNode(Opcodes.ILOAD, lIdx));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPLE, lMatched));
            il.add(new VarInsnNode(Opcodes.ALOAD, lRenders));
            il.add(new VarInsnNode(Opcodes.ILOAD, lIdx));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, NNL, "get", "(I)Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, BOOL));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BOOL, "booleanValue", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lNextSlot));
            il.add(lMatched);
            il.add(new FrameNode(Opcodes.F_NEW, stackLocals.length, stackLocals, 0, emptyStack));
        } else {
            // Check activeStates before invoking caller Predicate when !includeInactive.
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new JumpInsnNode(Opcodes.IFNE, lTestPred));
            il.add(new VarInsnNode(Opcodes.ALOAD, lHandler));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, HANDLER, "getActiveStates", "()L" + NNL + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, lRenders));
            il.add(new VarInsnNode(Opcodes.ALOAD, lRenders));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, NNL, "size", "()I", false));
            il.add(new VarInsnNode(Opcodes.ILOAD, lIdx));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPLE, lTestPred));
            il.add(new VarInsnNode(Opcodes.ALOAD, lRenders));
            il.add(new VarInsnNode(Opcodes.ILOAD, lIdx));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, NNL, "get", "(I)Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, BOOL));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BOOL, "booleanValue", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lNextSlot));
            il.add(lTestPred);
            il.add(new FrameNode(Opcodes.F_NEW, stackLocals.length, stackLocals, 0, emptyStack));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, lStack));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, PRED, "test", "(Ljava/lang/Object;)Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lNextSlot));
        }

        // boolean visible = renders.size() > i && renders.get(i);
        il.add(new VarInsnNode(Opcodes.ALOAD, lHandler));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, HANDLER, "getRenders", "()L" + NNL + ";", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, lRenders));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, lVis));
        il.add(new VarInsnNode(Opcodes.ALOAD, lRenders));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, NNL, "size", "()I", false));
        il.add(new VarInsnNode(Opcodes.ILOAD, lIdx));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPLE, lVisDone));
        il.add(new VarInsnNode(Opcodes.ALOAD, lRenders));
        il.add(new VarInsnNode(Opcodes.ILOAD, lIdx));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, NNL, "get", "(I)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, BOOL));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BOOL, "booleanValue", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lVisDone));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new VarInsnNode(Opcodes.ISTORE, lVis));

        il.add(lVisDone);
        il.add(new FrameNode(Opcodes.F_NEW, visLocals.length, visLocals, 0, emptyStack));
        il.add(new TypeInsnNode(Opcodes.NEW, SRES));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new TypeInsnNode(Opcodes.NEW, SCTX));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, lEntry));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ENTRY, "getKey", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, STR));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, CIC, "livingEntity", "L" + LIVING + ";"));
        il.add(new VarInsnNode(Opcodes.ILOAD, lIdx));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ILOAD, lVis));
        il.add(new MethodInsnNode(
                Opcodes.INVOKESPECIAL, SCTX, "<init>", "(Ljava/lang/String;L" + LIVING + ";IZZ)V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, lStack));
        il.add(new MethodInsnNode(
                Opcodes.INVOKESPECIAL, SRES, "<init>", "(L" + SCTX + ";L" + STACK + ";)V", false));
        if (findAll) {
            il.add(new VarInsnNode(Opcodes.ALOAD, lRes));
            il.add(new InsnNode(Opcodes.SWAP));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ALIST, "add", "(Ljava/lang/Object;)Z", false));
            il.add(new InsnNode(Opcodes.POP));
        } else {
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OPT, "of", "(Ljava/lang/Object;)Ljava/util/Optional;", false));
            il.add(new InsnNode(Opcodes.ARETURN));
        }

        il.add(lNextSlot);
        il.add(new FrameNode(Opcodes.F_NEW, innerLocals.length, innerLocals, 0, emptyStack));
        il.add(new IincInsnNode(lIdx, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lInner));

        il.add(lDone);
        il.add(new FrameNode(Opcodes.F_NEW, outerLocals.length, outerLocals, 0, emptyStack));
        if (findAll) {
            il.add(new VarInsnNode(Opcodes.ALOAD, lRes));
        } else {
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OPT, "empty", "()Ljava/util/Optional;", false));
        }
        il.add(new InsnNode(Opcodes.ARETURN));
        return il;
    }

    // 4. EnderIO EIOMenuScreens.<clinit>: register SOUL_ENGINE -> SoulEngineScreen::new
    private static boolean patchEIOMenuScreens(ClassNode cn) {
        String owner = "com/enderio/enderio/init/EIOMenuScreens";
        if (!owner.equals(cn.name)) {
            throw new IllegalStateException("Unexpected class: " + cn.name);
        }
        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        AbstractInsnNode lastRet = null;
        for (AbstractInsnNode n = clinit.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode
                    && "com/enderio/enderio/init/EIOMenus".equals(((FieldInsnNode) n).owner)
                    && "SOUL_ENGINE".equals(((FieldInsnNode) n).name)) {
                return false;
            }
            if (n.getOpcode() == Opcodes.RETURN) {
                lastRet = n;
            }
        }
        if (lastRet == null) {
            throw new IllegalStateException("Missing RETURN in EIOMenuScreens.<clinit>");
        }

        String screenOwner = "com/enderio/enderio/client/content/machines/gui/screen/SoulEngineScreen";
        String ctorDesc = "(Lcom/enderio/enderio/content/machines/soul_engine/SoulEngineMenu;"
                + "Lnet/minecraft/world/entity/player/Inventory;"
                + "Lnet/minecraft/network/chat/Component;)V";
        String instDesc = "(Lcom/enderio/enderio/content/machines/soul_engine/SoulEngineMenu;"
                + "Lnet/minecraft/world/entity/player/Inventory;"
                + "Lnet/minecraft/network/chat/Component;)L" + screenOwner + ";";

        InsnList add = new InsnList();
        add.add(new FieldInsnNode(
                Opcodes.GETSTATIC,
                owner,
                "MENU_SCREENS",
                "Lnet/neoforged/neoforge/client/registries/DependentDeferredRegister$MenuScreen;"));
        add.add(new FieldInsnNode(
                Opcodes.GETSTATIC,
                "com/enderio/enderio/init/EIOMenus",
                "SOUL_ENGINE",
                "Lnet/neoforged/neoforge/registries/DeferredHolder;"));
        add.add(new InvokeDynamicInsnNode(
                "create",
                "()" + SCREEN_CTOR_DESC,
                LMF,
                Type.getMethodType(SCREEN_SAM_DESC),
                new Handle(Opcodes.H_NEWINVOKESPECIAL, screenOwner, "<init>", ctorDesc, false),
                Type.getMethodType(instDesc)));
        add.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL,
                "net/neoforged/neoforge/client/registries/DependentDeferredRegister$MenuScreen",
                "registerScreen",
                "(Lnet/neoforged/neoforge/registries/DeferredHolder;" + SCREEN_CTOR_DESC + ")"
                        + "Lnet/neoforged/neoforge/registries/DeferredHolder;",
                false));
        add.add(new InsnNode(Opcodes.POP));
        clinit.instructions.insertBefore(lastRet, add);
        return true;
    }

    // 5. KubeJS KubeJSClientEventHandler: register kubejs:menu -> KubeJSScreen::new
    private static boolean patchKubeJSClientEventHandler(ClassNode cn) {
        String owner = "dev/latvian/mods/kubejs/client/KubeJSClientEventHandler";
        String regName = "oalgo$registerMenuScreens";
        String regDesc = "(Lnet/neoforged/neoforge/registries/RegisterEvent;)V";
        String supName = "oalgo$kubejsScreenConstructor";
        String supDesc = "()" + SCREEN_CTOR_DESC;
        if (!owner.equals(cn.name)) {
            throw new IllegalStateException("Unexpected class: " + cn.name);
        }
        boolean hasReg = false;
        boolean hasSup = false;
        for (MethodNode m : cn.methods) {
            if (regName.equals(m.name) && regDesc.equals(m.desc)) {
                hasReg = true;
            } else if (supName.equals(m.name) && supDesc.equals(m.desc)) {
                hasSup = true;
            }
        }
        if (hasReg && hasSup) {
            return false;
        }
        if (hasReg || hasSup) {
            throw new IllegalStateException("Partially patched KubeJSClientEventHandler");
        }

        // @SubscribeEvent public static void oalgo$registerMenuScreens(RegisterEvent event)
        MethodNode reg = new MethodNode(Opcodes.ASM9, Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, regName, regDesc, null, null);
        reg.visibleAnnotations = new ArrayList<>();
        reg.visibleAnnotations.add(new AnnotationNode("Lnet/neoforged/bus/api/SubscribeEvent;"));
        reg.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        reg.instructions.add(new FieldInsnNode(
                Opcodes.GETSTATIC,
                "net/minecraft/client/core/registries/ClientRegistries",
                "MENU_SCREEN",
                "Lnet/minecraft/resources/ResourceKey;"));
        reg.instructions.add(new LdcInsnNode("kubejs"));
        reg.instructions.add(new LdcInsnNode("menu"));
        reg.instructions.add(new MethodInsnNode(
                Opcodes.INVOKESTATIC,
                "net/minecraft/resources/Identifier",
                "fromNamespaceAndPath",
                "(Ljava/lang/String;Ljava/lang/String;)Lnet/minecraft/resources/Identifier;",
                false));
        reg.instructions.add(new InvokeDynamicInsnNode(
                "get",
                "()Ljava/util/function/Supplier;",
                LMF,
                Type.getMethodType("()Ljava/lang/Object;"),
                new Handle(Opcodes.H_INVOKESTATIC, owner, supName, supDesc, false),
                Type.getMethodType(supDesc)));
        reg.instructions.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL,
                "net/neoforged/neoforge/registries/RegisterEvent",
                "register",
                "(Lnet/minecraft/resources/ResourceKey;Lnet/minecraft/resources/Identifier;Ljava/util/function/Supplier;)V",
                false));
        reg.instructions.add(new InsnNode(Opcodes.RETURN));

        // private static synthetic MenuScreens.ScreenConstructor oalgo$kubejsScreenConstructor()
        String screenOwner = "dev/latvian/mods/kubejs/gui/KubeJSScreen";
        String ctorDesc = "(Ldev/latvian/mods/kubejs/gui/KubeJSMenu;"
                + "Lnet/minecraft/world/entity/player/Inventory;"
                + "Lnet/minecraft/network/chat/Component;)V";
        String instDesc = "(Ldev/latvian/mods/kubejs/gui/KubeJSMenu;"
                + "Lnet/minecraft/world/entity/player/Inventory;"
                + "Lnet/minecraft/network/chat/Component;)L" + screenOwner + ";";
        MethodNode sup = new MethodNode(
                Opcodes.ASM9, Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, supName, supDesc, null, null);
        sup.instructions.add(new InvokeDynamicInsnNode(
                "create",
                "()" + SCREEN_CTOR_DESC,
                LMF,
                Type.getMethodType(SCREEN_SAM_DESC),
                new Handle(Opcodes.H_NEWINVOKESPECIAL, screenOwner, "<init>", ctorDesc, false),
                Type.getMethodType(instDesc)));
        sup.instructions.add(new InsnNode(Opcodes.ARETURN));

        cn.methods.add(reg);
        cn.methods.add(sup);
        return true;
    }
}
"""


def find_asm_jars(asm_dir: Path) -> list[Path]:
    needed = ("asm", "asm-tree", "asm-commons", "asm-util")
    found: list[Path] = []
    for mod in needed:
        cands = sorted(asm_dir.glob(f"{mod}/*/{mod}-*.jar"))
        cands = [c for c in cands if not c.name.endswith(("-sources.jar", "-javadoc.jar"))]
        if not cands:
            cands = sorted(asm_dir.glob(f"{mod}-*.jar"))
            cands = [c for c in cands if not c.name.endswith(("-sources.jar", "-javadoc.jar"))]
        if not cands:
            raise FileNotFoundError(f"Could not locate OW2 {mod} jar under {asm_dir}")
        found.append(cands[-1])
    return found


def compile_asm_helper(work_dir: Path, asm_jars: list[Path], javac_exe: Path) -> Path:
    src_path = work_dir / "SwarmP2RunAAsmPatcher.java"
    out_dir = work_dir / "classes"
    out_dir.mkdir(parents=True, exist_ok=True)
    src_path.write_text(JAVA_ASM_SRC, encoding="utf-8", newline="\n")
    cp = os.pathsep.join(str(p) for p in asm_jars)
    res = subprocess.run(
        [str(javac_exe), "--release", "21", "-cp", cp, "-d", str(out_dir), str(src_path)],
        capture_output=True,
    )
    if res.returncode != 0:
        msg = (res.stdout + res.stderr).decode("utf-8", "replace")
        raise RuntimeError(f"javac failed (rc={res.returncode}):\n{msg}")
    return out_dir


def _atomic_replace(src: Path, dst: Path, retries: int = 8) -> None:
    last_err: OSError | None = None
    for attempt in range(retries):
        try:
            os.replace(src, dst)
            return
        except PermissionError as exc:
            last_err = exc
            time.sleep(0.15 * (attempt + 1))
    assert last_err is not None
    raise last_err


def rewrite_jar_entry(jar_path: Path, entry_name: str, new_bytes: bytes) -> None:
    if jar_path.name not in OWNED_JARS:
        raise RuntimeError(f"Refusing to modify unowned jar: {jar_path.name}")
    fd, tmp_name = tempfile.mkstemp(prefix=jar_path.name + ".", suffix=".tmp", dir=str(jar_path.parent))
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        replaced = False
        with (
            zipfile.ZipFile(jar_path, "r") as zin,
            zipfile.ZipFile(tmp_path, "w") as zout,
        ):
            for zi in zin.infolist():
                name = zi.filename
                if SIG_RE.match(name):
                    continue
                if name == entry_name:
                    replaced = True
                    zinfo = zipfile.ZipInfo(filename=name, date_time=FIXED_ZIP_TIME)
                    # Preserve ZIP_DEFLATED compresslevel=6 on .class entries (or STORED if originally stored)
                    ctype = zipfile.ZIP_STORED if zi.compress_type == zipfile.ZIP_STORED else zipfile.ZIP_DEFLATED
                    zinfo.compress_type = ctype
                    zinfo.external_attr = zi.external_attr
                    if ctype == zipfile.ZIP_STORED:
                        zinfo.file_size = len(new_bytes)
                        zinfo.CRC = zlib.crc32(new_bytes) & 0xFFFFFFFF
                        zout.writestr(zinfo, new_bytes)
                    else:
                        zout.writestr(zinfo, new_bytes, compress_type=zipfile.ZIP_DEFLATED, compresslevel=6)
                else:
                    payload = zin.read(name)
                    zinfo = zipfile.ZipInfo(filename=name, date_time=zi.date_time)
                    zinfo.compress_type = zi.compress_type
                    zinfo.external_attr = zi.external_attr
                    zinfo.comment = zi.comment
                    zinfo.extra = zi.extra
                    if zi.compress_type == zipfile.ZIP_STORED:
                        zinfo.file_size = len(payload)
                        zinfo.CRC = zlib.crc32(payload) & 0xFFFFFFFF
                        zout.writestr(zinfo, payload)
                    else:
                        zout.writestr(zinfo, payload, compress_type=zi.compress_type, compresslevel=6)
        if not replaced:
            raise RuntimeError(f"Entry {entry_name} not found in {jar_path.name}")
        _atomic_replace(tmp_path, jar_path)
    finally:
        tmp_path.unlink(missing_ok=True)


def run_patcher(
    mods_dir: Path,
    apply: bool,
    asm_dir: Path,
    java_exe: Path,
    javac_exe: Path,
) -> int:
    asm_jars = find_asm_jars(asm_dir)
    if not java_exe.is_file():
        raise FileNotFoundError(f"java executable not found: {java_exe}")
    if not javac_exe.is_file():
        raise FileNotFoundError(f"javac executable not found: {javac_exe}")

    missing_jars = [jar for _, jar, _ in TARGETS if not (mods_dir / jar).is_file()]
    if missing_jars:
        for mj in missing_jars:
            print(f"[MISS] {mj} not found in {mods_dir}", file=sys.stderr)
        return 1

    problems = 0
    patched = 0
    with tempfile.TemporaryDirectory(prefix="swarm_p2_runA_") as td:
        work_dir = Path(td)
        cls_out = compile_asm_helper(work_dir, asm_jars, javac_exe)
        cp = os.pathsep.join([str(cls_out), *(str(p) for p in asm_jars)])

        for key, jar_name, entry_name in TARGETS:
            jar_path = mods_dir / jar_name
            with zipfile.ZipFile(jar_path, "r") as zf:
                if entry_name not in zf.namelist():
                    print(f"[FAIL] {jar_name}: missing {entry_name}")
                    problems += 1
                    continue
                orig_bytes = zf.read(entry_name)
                # Guard nested jarjar STORED compression if originally stored in AE2/EnderIO
                for zi in zf.infolist():
                    if zi.filename.endswith(("ae2wtlib_api-260.0.0-SNAPSHOT.jar", "endercore-1.0.0.0-port-26.4+51b5c4ad37.jar")):
                        if zi.compress_type != zipfile.ZIP_STORED:
                            print(f"[FAIL] {jar_name}: {zi.filename} expected STORED (0), got {zi.compress_type}")
                            problems += 1

            tmp_cls = work_dir / f"{key}.class"
            tmp_cls.write_bytes(orig_bytes)
            mode_flag = "--apply" if apply else "--check"
            res = subprocess.run(
                [str(java_exe), "-cp", cp, "SwarmP2RunAAsmPatcher", mode_flag, key, str(tmp_cls)],
                capture_output=True,
            )
            out = (res.stdout + res.stderr).decode("utf-8", "replace").strip()

            if res.returncode == 0:
                if apply and out.startswith("PATCHED "):
                    new_bytes = tmp_cls.read_bytes()
                    rewrite_jar_entry(jar_path, entry_name, new_bytes)
                    patched += 1
                    print(f"[PATCH] {jar_name} :: {entry_name} ({out})")
                elif apply:
                    print(f"[SKIP]  {jar_name} :: {entry_name} (already patched)")
                else:
                    print(f"[OK]    {jar_name} :: {entry_name}")
            elif not apply and res.returncode == 10:
                print(f"[FAIL]  {jar_name} :: {entry_name} ({out})")
                problems += 1
            else:
                raise RuntimeError(f"ASM helper failed on {jar_name}::{entry_name} (rc={res.returncode}): {out}")

    if apply:
        print(f"SUMMARY: applied to {patched}/{len(TARGETS)} target(s) across {len(OWNED_JARS)} jar(s) in {mods_dir}")
        return 0 if problems == 0 else 1
    print(f"Checked {len(OWNED_JARS)} jar(s) ({len(TARGETS)} class(es)): {problems} problem(s).")
    return 0 if problems == 0 else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Swarm Phase 2 (#301) Run A ASM bytecode patcher.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply", action="store_true", help="Apply patches idempotently.")
    mode.add_argument("--check", action="store_true", help="Verify patches without modifying jars.")
    parser.add_argument("mods_dir", nargs="?", default=str(DEFAULT_MODS_DIR), help="Mods directory.")
    parser.add_argument("--asm-dir", default=str(DEFAULT_ASM_DIR), help="OW2 ASM 9.x libraries directory.")
    parser.add_argument("--java", default=str(DEFAULT_JAVA), help="Java 21+ executable.")
    parser.add_argument("--javac", default=str(DEFAULT_JAVAC), help="javac executable (JDK 21+).")
    args = parser.parse_args(argv)

    mods_dir = Path(args.mods_dir)
    if not mods_dir.is_dir():
        print(f"Mods directory not found: {mods_dir}", file=sys.stderr)
        return 1
    return run_patcher(
        mods_dir=mods_dir,
        apply=args.apply,
        asm_dir=Path(args.asm_dir),
        java_exe=Path(args.java),
        javac_exe=Path(args.javac),
    )


if __name__ == "__main__":
    raise SystemExit(main())
