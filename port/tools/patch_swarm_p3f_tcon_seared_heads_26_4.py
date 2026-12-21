#!/usr/bin/env python3
"""p3f fix for Tinkers' Construct seared/scorched tanks and 9 invisible mob heads (MC 26.4 / NeoForge 26.4.0.32-beta).

Root causes:
  1. Raw `item.tconstruct.*` names & missing tooltips (e.g. `item.tconstruct.seared_fuel_tank`,
     `item.tconstruct.blaze_head`, etc.):
     Since MC 1.21.2, `BlockItem` uses `item.<ns>.<id>` unless `Item.Properties.useBlockDescriptionPrefix()`
     is called. While `TinkerModule.BLOCK_ITEM`/`TOOLTIP_BLOCK_ITEM` call it, the 3 `TankItem` factory
     lambdas in `TinkerSmeltery` (seared/scorched fuel/ingot tanks & gauges, lanterns, casting tanks,
     fluid cannons) and `TinkerWorld.makeHeadItem` (all 9 mob heads) omitted `useBlockDescriptionPrefix()`.
     That broke both the item display name (`block.tconstruct.<id>`) and `TranslationHelper.addOptionalTooltip`
     (`block.tconstruct.<id>.tooltip`).

  2. Nine invisible Tinkers mob heads in inventory/GUI/hand (`blaze_head`, `cave_spider_head`, `drowned_head`,
     `enderman_head`, `husk_head`, `piglin_brute_head`, `spider_head`, `stray_head`, `zombified_piglin_head`):
     (a) `assets/tconstruct/items/<name>_head.json` used `minecraft:model` pointing at `tconstruct:item/<name>_head`
         -> `minecraft:item/template_skull` (which has display transforms only and zero quads in 26.4) instead of
         `minecraft:special` with `minecraft:head`.
     (b) `TinkerHeadType.<init>` never registered its 9 constants into `SkullBlock.Type.TYPES`, so
         `SkullBlock.Type.CODEC` could not decode them from item model JSON. Registering under namespaced key
         `"tconstruct:" + getSerializedName()` avoids colliding with EnderIO's `"enderman"` entry in `TYPES`.
     (c) `WorldClientEvents.registerSkullModels` runs on `EntityRenderersEvent.CreateSkullModels` BEFORE
         `FMLClientSetupEvent.enqueueWork` populates `SkullBlockRenderer.SKIN_BY_TYPE`, so it passed
         `textures/entity/skeleton/skeleton.png` to `registerSkullModel(...)`, which `SkullSpecialRenderer.Unbaked.bake`
         then permanently baked as the head's `RenderType`.

  3. Secondary crash hardening in `TankModel` (`DynamicTankItemModel.update` & `DynamicTankBlockPart.getPart`):
     Guava `Cache.get(key, Callable)` wraps unchecked exceptions (such as NPEs from broken modded fluids) in
     `UncheckedExecutionException`, which bypasses `catch (ExecutionException)` and crashes the client when
     viewing `"seared"` / `"scorched"` filled tanks in JEI or Creative. Widening both handlers to
     `java/lang/Exception` ensures graceful fallback to the empty tank model (composing cleanly with PR #104
     `patch_swarm_p3f_fluid_tint_null_26_4.py`, which fixes the primary `FluidModel.fluidTintSource()` null NPE
     so lava and untinted modded fluids render their fluid normally).

Fix (idempotent, deterministic, OW2 ASM 9.x + JSON asset update):
  - `slimeknights/tconstruct/smeltery/TinkerSmeltery.class`: insert `useBlockDescriptionPrefix()` after
    `Item$Properties.setId(...)` in the 3 `TankItem` factory methods.
  - `slimeknights/tconstruct/world/TinkerWorld.class`: insert `useBlockDescriptionPrefix()` after
    `Item$Properties.setId(...)` in `makeHeadItem`.
  - `slimeknights/tconstruct/world/TinkerHeadType.class`: register `"tconstruct:" + getSerializedName()` into
    `SkullBlock$Type.TYPES` (synchronized on `TYPES`) via synthetic helper called from `<init>` (common-safe).
  - `slimeknights/tconstruct/world/WorldClientEvents.class`: resolve each `TinkerHeadType`'s actual texture
    in `registerSkullModels` via synthetic helper replacing `Map.getOrDefault`.
  - `slimeknights/tconstruct/library/client/model/block/TankModel$DynamicTankItemModel.class` and
    `TankModel$DynamicTankBlockPart.class`: widen `ExecutionException` catch handler to `java/lang/Exception`.
  - `assets/tconstruct/items/<name>_head.json` (x9): switch to vanilla 26.4 `minecraft:special` + `minecraft:head`
    with `"kind": "tconstruct:<name>"`.

Usage:
  python -B port/tools/patch_swarm_p3f_tcon_seared_heads_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]
  python -B port/tools/patch_swarm_p3f_tcon_seared_heads_26_4.py --check <mods_dir_or_jar>... [--asm-dir <path>]
Exit code: 0 up to date or applied, 1 pending changes (--check), 2 error.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import zipfile
import zlib
from pathlib import Path

HELPER = "PatchTconSearedHeads"
MARKER_CLASS = "slimeknights/tconstruct/world/TinkerHeadType.class"
TARGET_CLASSES = [
    "slimeknights/tconstruct/smeltery/TinkerSmeltery.class",
    "slimeknights/tconstruct/world/TinkerWorld.class",
    "slimeknights/tconstruct/world/TinkerHeadType.class",
    "slimeknights/tconstruct/world/WorldClientEvents.class",
    "slimeknights/tconstruct/library/client/model/block/TankModel$DynamicTankItemModel.class",
    "slimeknights/tconstruct/library/client/model/block/TankModel$DynamicTankBlockPart.class",
]
HEAD_KINDS = [
    "blaze",
    "cave_spider",
    "drowned",
    "enderman",
    "husk",
    "piglin_brute",
    "spider",
    "stray",
    "zombified_piglin",
]
DEFLATE_LEVEL = 6
ENTRY_TIME = (2026, 4, 1, 0, 0, 0)
SIG_RE = re.compile(r"^META-INF/[^/]+\.(?:SF|RSA|DSA|EC)$", re.IGNORECASE)
DEFAULT_ASM_DIRS = [
    os.path.join(os.environ.get("LOCALAPPDATA", ""), "OalgoCraft", "_client", "libraries", "org", "ow2", "asm"),
    os.path.join(os.environ.get("USERPROFILE", ""), "Documents", "OalgoCraft Server", "libraries", "org", "ow2", "asm"),
]


def expected_head_item_json(kind: str) -> bytes:
    payload = {
        "model": {
            "type": "minecraft:special",
            "base": "minecraft:item/template_skull",
            "model": {
                "type": "minecraft:head",
                "kind": f"tconstruct:{kind}",
            },
            "transformation": {
                "left_rotation": [1.0, 0.0, 0.0, -0.0],
                "right_rotation": [0.0, 0.0, 0.0, 1.0],
                "scale": [1.0, 1.0, 1.0],
                "translation": [0.5, 0.0, 0.5],
            },
        }
    }
    return (json.dumps(payload, indent=2) + "\n").encode("utf-8")


JAVA_SRC = r"""
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchTconSearedHeads {
    static final String ITEM_PROPS = "net/minecraft/world/item/Item$Properties";
    static final String SET_ID_DESC = "(Lnet/minecraft/resources/ResourceKey;)L" + ITEM_PROPS + ";";
    static final String USE_BLOCK_PREFIX_DESC = "()L" + ITEM_PROPS + ";";
    static final String TANK_ITEM = "slimeknights/tconstruct/smeltery/item/TankItem";
    static final String HEAD_TYPE = "slimeknights/tconstruct/world/TinkerHeadType";
    static final String SKULL_TYPE = "net/minecraft/world/level/block/SkullBlock$Type";
    static final String IDENTIFIER = "net/minecraft/resources/Identifier";
    static final String TCONSTRUCT = "slimeknights/tconstruct/TConstruct";
    static final String EXEC_EX = "java/util/concurrent/ExecutionException";
    static final String GEN_EX = "java/lang/Exception";

    static final String REG_HELPER = "oalgo$registerSkullType";
    static final String REG_HELPER_DESC = "(L" + HEAD_TYPE + ";)V";
    static final String SKIN_HELPER = "oalgo$resolveHeadSkin";
    static final String SKIN_HELPER_DESC = "(Ljava/util/Map;Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;";

    static AbstractInsnNode nextReal(AbstractInsnNode i) {
        for (i = i.getNext(); i != null && i.getOpcode() < 0; i = i.getNext()) {}
        return i;
    }

    static boolean isSetId(AbstractInsnNode n) {
        return n instanceof MethodInsnNode m
            && m.getOpcode() == Opcodes.INVOKEVIRTUAL
            && ITEM_PROPS.equals(m.owner)
            && "setId".equals(m.name)
            && SET_ID_DESC.equals(m.desc);
    }

    static boolean isUseBlockPrefix(AbstractInsnNode n) {
        return n instanceof MethodInsnNode m
            && m.getOpcode() == Opcodes.INVOKEVIRTUAL
            && ITEM_PROPS.equals(m.owner)
            && "useBlockDescriptionPrefix".equals(m.name)
            && USE_BLOCK_PREFIX_DESC.equals(m.desc);
    }

    static boolean methodConstructsTankItem(MethodNode m) {
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode t && t.getOpcode() == Opcodes.NEW && TANK_ITEM.equals(t.desc)) {
                return true;
            }
        }
        return false;
    }

    static int patchTinkerSmeltery(ClassNode cn, boolean apply) {
        int totalTankMethods = 0;
        int unpatched = 0;
        for (MethodNode m : cn.methods) {
            if ((m.access & Opcodes.ACC_STATIC) == 0) continue;
            if (!"(Lnet/minecraft/world/level/block/Block;)Lnet/minecraft/world/item/BlockItem;".equals(m.desc)) continue;
            if (!methodConstructsTankItem(m)) continue;
            totalTankMethods++;
            int setIdCount = 0;
            for (AbstractInsnNode n : m.instructions.toArray()) {
                if (isSetId(n)) {
                    setIdCount++;
                    if (!isUseBlockPrefix(nextReal(n))) {
                        unpatched++;
                        if (apply) {
                            m.instructions.insert(n, new MethodInsnNode(
                                Opcodes.INVOKEVIRTUAL, ITEM_PROPS, "useBlockDescriptionPrefix", USE_BLOCK_PREFIX_DESC, false));
                        }
                    }
                }
            }
            if (setIdCount != 1) {
                throw new IllegalStateException("Expected 1 setId in TinkerSmeltery." + m.name + ", got " + setIdCount);
            }
        }
        if (totalTankMethods != 3) {
            throw new IllegalStateException("Expected 3 TankItem factory methods in TinkerSmeltery, got " + totalTankMethods);
        }
        return unpatched;
    }

    static int patchTinkerWorld(ClassNode cn, boolean apply) {
        MethodNode target = null;
        for (MethodNode m : cn.methods) {
            if ("makeHeadItem".equals(m.name)
                && "(Lslimeknights/tconstruct/world/TinkerHeadType;)Lnet/minecraft/world/item/StandingAndWallBlockItem;".equals(m.desc)) {
                target = m;
                break;
            }
        }
        if (target == null) {
            throw new IllegalStateException("Missing TinkerWorld.makeHeadItem");
        }
        int setIdCount = 0;
        int unpatched = 0;
        for (AbstractInsnNode n : target.instructions.toArray()) {
            if (isSetId(n)) {
                setIdCount++;
                if (!isUseBlockPrefix(nextReal(n))) {
                    unpatched++;
                    if (apply) {
                        target.instructions.insert(n, new MethodInsnNode(
                            Opcodes.INVOKEVIRTUAL, ITEM_PROPS, "useBlockDescriptionPrefix", USE_BLOCK_PREFIX_DESC, false));
                    }
                }
            }
        }
        if (setIdCount != 1) {
            throw new IllegalStateException("Expected 1 setId in TinkerWorld.makeHeadItem, got " + setIdCount);
        }
        return unpatched;
    }

    static MethodNode buildRegisterSkullTypeHelper() {
        // private static synthetic void oalgo$registerSkullType(TinkerHeadType type) {
        //     Map<String, SkullBlock.Type> types = SkullBlock.Type.TYPES;
        //     synchronized (types) {
        //         types.put("tconstruct:".concat(type.getSerializedName()), type);
        //     }
        // }
        MethodNode mn = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            REG_HELPER, REG_HELPER_DESC, null, null);
        InsnList il = mn.instructions;
        LabelNode lTryStart = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        LabelNode lExit = new LabelNode();
        mn.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, null));

        il.add(new FieldInsnNode(Opcodes.GETSTATIC, SKULL_TYPE, "TYPES", "Ljava/util/Map;"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new InsnNode(Opcodes.MONITORENTER));
        il.add(lTryStart);
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new LdcInsnNode("tconstruct:"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, HEAD_TYPE, "getSerializedName", "()Ljava/lang/String;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "concat", "(Ljava/lang/String;)Ljava/lang/String;", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new InsnNode(Opcodes.MONITOREXIT));
        il.add(lTryEnd);
        il.add(new JumpInsnNode(Opcodes.GOTO, lExit));

        il.add(lCatch);
        il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{HEAD_TYPE, "java/util/Map"}, 1, new Object[]{"java/lang/Throwable"}));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new InsnNode(Opcodes.MONITOREXIT));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ATHROW));

        il.add(lExit);
        il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{HEAD_TYPE, "java/util/Map"}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));
        return mn;
    }

    static int patchTinkerHeadType(ClassNode cn, boolean apply) {
        boolean hasHelper = false;
        for (MethodNode m : cn.methods) {
            if (REG_HELPER.equals(m.name) && REG_HELPER_DESC.equals(m.desc)) {
                hasHelper = true;
            }
        }
        MethodNode ctor = null;
        for (MethodNode m : cn.methods) {
            if ("<init>".equals(m.name) && "(Ljava/lang/String;ILjava/util/function/Supplier;)V".equals(m.desc)) {
                ctor = m;
                break;
            }
        }
        if (ctor == null) {
            throw new IllegalStateException("Missing TinkerHeadType.<init>");
        }
        int callCount = 0;
        int retCount = 0;
        for (AbstractInsnNode n : ctor.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi && HEAD_TYPE.equals(mi.owner) && REG_HELPER.equals(mi.name) && REG_HELPER_DESC.equals(mi.desc)) {
                callCount++;
            }
            if (n.getOpcode() == Opcodes.RETURN) {
                retCount++;
            }
        }
        if (hasHelper && callCount == retCount && retCount > 0) {
            return 0;
        }
        if (hasHelper || callCount != 0 || retCount == 0) {
            throw new IllegalStateException("Unexpected TinkerHeadType state: hasHelper=" + hasHelper + " callCount=" + callCount + " retCount=" + retCount);
        }
        if (apply) {
            for (AbstractInsnNode n : ctor.instructions.toArray()) {
                if (n.getOpcode() == Opcodes.RETURN) {
                    InsnList patch = new InsnList();
                    patch.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    patch.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HEAD_TYPE, REG_HELPER, REG_HELPER_DESC, false));
                    ctor.instructions.insertBefore(n, patch);
                }
            }
            cn.methods.add(buildRegisterSkullTypeHelper());
        }
        return 1;
    }

    static MethodNode buildResolveHeadSkinHelper(String owner) {
        // private static synthetic Object oalgo$resolveHeadSkin(Map map, Object key, Object fallback) {
        //     Object existing = map.get(key);
        //     if (existing != null) return existing;
        //     if (key instanceof TinkerHeadType) {
        //         String n = ((TinkerHeadType) key).getSerializedName();
        //         if ("blaze".equals(n)) return Identifier.parse("textures/entity/blaze/blaze.png");
        //         if ("enderman".equals(n)) return TConstruct.getResource("textures/entity/skull/enderman.png");
        //         if ("stray".equals(n)) return TConstruct.getResource("textures/entity/skull/stray.png");
        //         if ("husk".equals(n)) return Identifier.parse("textures/entity/zombie/husk.png");
        //         if ("drowned".equals(n)) return TConstruct.getResource("textures/entity/skull/drowned.png");
        //         if ("spider".equals(n)) return Identifier.parse("textures/entity/spider/spider.png");
        //         if ("cave_spider".equals(n)) return Identifier.parse("textures/entity/spider/cave_spider.png");
        //         if ("piglin_brute".equals(n)) return Identifier.parse("textures/entity/piglin/piglin_brute.png");
        //         if ("zombified_piglin".equals(n)) return Identifier.parse("textures/entity/piglin/zombified_piglin.png");
        //     }
        //     return fallback;
        // }
        String[][] mappings = new String[][]{
            {"blaze", "mc", "textures/entity/blaze/blaze.png"},
            {"enderman", "tc", "textures/entity/skull/enderman.png"},
            {"stray", "tc", "textures/entity/skull/stray.png"},
            {"husk", "mc", "textures/entity/zombie/husk.png"},
            {"drowned", "tc", "textures/entity/skull/drowned.png"},
            {"spider", "mc", "textures/entity/spider/spider.png"},
            {"cave_spider", "mc", "textures/entity/spider/cave_spider.png"},
            {"piglin_brute", "mc", "textures/entity/piglin/piglin_brute.png"},
            {"zombified_piglin", "mc", "textures/entity/piglin/zombified_piglin.png"},
        };
        MethodNode mn = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            SKIN_HELPER, SKIN_HELPER_DESC, null, null);
        InsnList il = mn.instructions;
        LabelNode lCheckType = new LabelNode();
        LabelNode lFallback = new LabelNode();

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lCheckType));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lCheckType);
        il.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{"java/util/Map", "java/lang/Object", "java/lang/Object", "java/lang/Object"}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, HEAD_TYPE));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lFallback));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, HEAD_TYPE));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, HEAD_TYPE, "getSerializedName", "()Ljava/lang/String;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));

        for (int idx = 0; idx < mappings.length; idx++) {
            String[] row = mappings[idx];
            boolean isLast = (idx == mappings.length - 1);
            LabelNode lNext = isLast ? lFallback : new LabelNode();
            il.add(new LdcInsnNode(row[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
            il.add(new LdcInsnNode(row[2]));
            if ("tc".equals(row[1])) {
                il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, TCONSTRUCT, "getResource", "(Ljava/lang/String;)L" + IDENTIFIER + ";", false));
            } else {
                il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, IDENTIFIER, "parse", "(Ljava/lang/String;)L" + IDENTIFIER + ";", false));
            }
            il.add(new InsnNode(Opcodes.ARETURN));
            if (!isLast) {
                il.add(lNext);
                il.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{"java/util/Map", "java/lang/Object", "java/lang/Object", "java/lang/Object", "java/lang/String"}, 0, new Object[]{}));
            }
        }

        il.add(lFallback);
        il.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{"java/util/Map", "java/lang/Object", "java/lang/Object", "java/lang/Object"}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ARETURN));
        return mn;
    }

    static int patchWorldClientEvents(ClassNode cn, boolean apply) {
        boolean hasHelper = false;
        for (MethodNode m : cn.methods) {
            if (SKIN_HELPER.equals(m.name) && SKIN_HELPER_DESC.equals(m.desc)) {
                hasHelper = true;
            }
        }
        MethodNode target = null;
        for (MethodNode m : cn.methods) {
            if ((m.access & Opcodes.ACC_STATIC) != 0
                && "(Lnet/neoforged/neoforge/client/event/EntityRenderersEvent$CreateSkullModels;Lslimeknights/tconstruct/world/TinkerHeadType;Lnet/minecraft/client/model/geom/ModelLayerLocation;)V".equals(m.desc)) {
                target = m;
                break;
            }
        }
        if (target == null) {
            throw new IllegalStateException("Missing WorldClientEvents registerSkullModels lambda");
        }
        int oldCalls = 0;
        int newCalls = 0;
        for (AbstractInsnNode n : target.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi) {
                if (mi.getOpcode() == Opcodes.INVOKEINTERFACE && "java/util/Map".equals(mi.owner)
                    && "getOrDefault".equals(mi.name) && "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;".equals(mi.desc)) {
                    oldCalls++;
                } else if (mi.getOpcode() == Opcodes.INVOKESTATIC && cn.name.equals(mi.owner)
                    && SKIN_HELPER.equals(mi.name) && SKIN_HELPER_DESC.equals(mi.desc)) {
                    newCalls++;
                }
            }
        }
        if (hasHelper && oldCalls == 0 && newCalls == 1) {
            return 0;
        }
        if (hasHelper || oldCalls != 1 || newCalls != 0) {
            throw new IllegalStateException("Unexpected WorldClientEvents state: hasHelper=" + hasHelper + " old=" + oldCalls + " new=" + newCalls);
        }
        if (apply) {
            for (AbstractInsnNode n : target.instructions.toArray()) {
                if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEINTERFACE
                    && "java/util/Map".equals(mi.owner) && "getOrDefault".equals(mi.name)
                    && "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;".equals(mi.desc)) {
                    target.instructions.set(n, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, SKIN_HELPER, SKIN_HELPER_DESC, false));
                }
            }
            cn.methods.add(buildResolveHeadSkinHelper(cn.name));
        }
        return 1;
    }

    static int patchTankCacheCatch(ClassNode cn, String methodName, boolean apply) {
        MethodNode target = null;
        for (MethodNode m : cn.methods) {
            if (methodName.equals(m.name)) {
                target = m;
                break;
            }
        }
        if (target == null) {
            throw new IllegalStateException("Missing method " + cn.name + "." + methodName);
        }
        int execCount = 0;
        int genCount = 0;
        for (TryCatchBlockNode tcb : target.tryCatchBlocks) {
            if (EXEC_EX.equals(tcb.type)) execCount++;
            else if (GEN_EX.equals(tcb.type)) genCount++;
        }
        if (execCount == 0 && genCount == 1) {
            return 0;
        }
        if (execCount != 1 || genCount != 0) {
            throw new IllegalStateException("Unexpected try-catch in " + cn.name + "." + methodName + ": exec=" + execCount + " gen=" + genCount);
        }
        if (apply) {
            Set<LabelNode> handlerLabels = new HashSet<>();
            for (TryCatchBlockNode tcb : target.tryCatchBlocks) {
                if (EXEC_EX.equals(tcb.type)) {
                    tcb.type = GEN_EX;
                    handlerLabels.add(tcb.handler);
                }
            }
            for (AbstractInsnNode n = target.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FrameNode fn) {
                    if (fn.stack != null) {
                        for (int i = 0; i < fn.stack.size(); i++) {
                            if (EXEC_EX.equals(fn.stack.get(i))) {
                                fn.stack.set(i, GEN_EX);
                            }
                        }
                    }
                    if (fn.local != null) {
                        for (int i = 0; i < fn.local.size(); i++) {
                            if (EXEC_EX.equals(fn.local.get(i))) {
                                fn.local.set(i, GEN_EX);
                            }
                        }
                    }
                }
            }
        }
        return 1;
    }

    static int patchClass(String entry, byte[] raw, Path outDir, boolean apply) throws Exception {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, ClassReader.EXPAND_FRAMES);

        int sites;
        if (entry.endsWith("/TinkerSmeltery.class")) {
            sites = patchTinkerSmeltery(cn, apply);
        } else if (entry.endsWith("/TinkerWorld.class")) {
            sites = patchTinkerWorld(cn, apply);
        } else if (entry.endsWith("/TinkerHeadType.class")) {
            sites = patchTinkerHeadType(cn, apply);
        } else if (entry.endsWith("/WorldClientEvents.class")) {
            sites = patchWorldClientEvents(cn, apply);
        } else if (entry.endsWith("/TankModel$DynamicTankItemModel.class")) {
            sites = patchTankCacheCatch(cn, "update", apply);
        } else if (entry.endsWith("/TankModel$DynamicTankBlockPart.class")) {
            sites = patchTankCacheCatch(cn, "getPart", apply);
        } else {
            throw new IllegalArgumentException("Unexpected class: " + entry);
        }

        if (sites > 0 && apply) {
            ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
            cn.accept(cw);
            byte[] outBytes = cw.toByteArray();
            new ClassReader(outBytes).accept(new CheckClassAdapter(new ClassWriter(0), true), 0);
            Path outPath = outDir.resolve(entry);
            Files.createDirectories(outPath.getParent());
            Files.write(outPath, outBytes);
            System.out.println("M " + entry);
        }
        return sites;
    }

    public static void main(String[] args) throws Exception {
        String jarPath = args[0];
        Path outDir = Path.of(args[1]);
        boolean apply = args.length >= 3 && "apply".equals(args[2]);
        String[] entries = new String[]{
            "slimeknights/tconstruct/smeltery/TinkerSmeltery.class",
            "slimeknights/tconstruct/world/TinkerWorld.class",
            "slimeknights/tconstruct/world/TinkerHeadType.class",
            "slimeknights/tconstruct/world/WorldClientEvents.class",
            "slimeknights/tconstruct/library/client/model/block/TankModel$DynamicTankItemModel.class",
            "slimeknights/tconstruct/library/client/model/block/TankModel$DynamicTankBlockPart.class",
        };
        int totalSites = 0;
        try (ZipFile z = new ZipFile(jarPath)) {
            for (String entry : entries) {
                ZipEntry ze = z.getEntry(entry);
                if (ze == null) {
                    throw new IllegalStateException("Missing expected entry in jar: " + entry);
                }
                byte[] raw = z.getInputStream(ze).readAllBytes();
                totalSites += patchClass(entry, raw, outDir, apply);
            }
        }
        System.out.println("SITES " + totalSites);
    }
}
"""


def find_asm_cp(explicit: str | None) -> str:
    dirs = [explicit] if explicit else DEFAULT_ASM_DIRS
    jars: dict[str, Path] = {}
    for d in dirs:
        if not d or not os.path.isdir(d):
            continue
        for p in sorted(Path(d).rglob("*.jar")):
            name = p.name
            if name.startswith("asm-") and not name.endswith(("-sources.jar", "-javadoc.jar")):
                parts = name.split("-", 2)
                if len(parts) >= 2:
                    key = parts[1] if parts[1] in ("commons", "tree", "util", "analysis") else "core"
                    jars[key] = p
        if all(k in jars for k in ("core", "tree", "util", "analysis")):
            break
    missing = [k for k in ("core", "tree", "util", "analysis") if k not in jars]
    if missing:
        raise FileNotFoundError(f"Missing OW2 ASM jars ({missing}) in {dirs}")
    return os.pathsep.join(str(jars[k]) for k in ("core", "tree", "util", "analysis"))


def compile_helper(tmp: Path, asm_cp: str) -> str:
    src = tmp / f"{HELPER}.java"
    src.write_text(JAVA_SRC, encoding="utf-8")
    subprocess.run(["javac", "-cp", asm_cp, "-d", str(tmp), str(src)], check=True)
    return f"{tmp}{os.pathsep}{asm_cp}"


def is_tconstruct_jar(p: Path) -> bool:
    try:
        with zipfile.ZipFile(p) as z:
            return MARKER_CLASS in z.namelist()
    except zipfile.BadZipFile:
        return False


def collect_targets(paths: list[str]) -> list[Path]:
    out: list[Path] = []
    for raw in paths:
        p = Path(raw)
        cands = [p] if p.is_file() else sorted(p.glob("*.jar")) if p.is_dir() else []
        out += [c for c in cands if is_tconstruct_jar(c)]
    return out


def atomic_replace(src: Path, dst: Path) -> None:
    for attempt in range(8):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if attempt == 7:
                raise
            time.sleep(0.5)


def rewrite_jar(jar_path: Path, replace: dict[str, bytes], add: dict[str, bytes]) -> None:
    out_fd, out_name = tempfile.mkstemp(prefix=".p3f_", suffix=".jar", dir=str(jar_path.parent))
    os.close(out_fd)
    out_path = Path(out_name)
    try:
        expected: list[tuple[str, int, int]] = []
        seen: set[str] = set()
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(out_path, "w") as zout:
            def put(name: str, data: bytes, date_time: tuple[int, int, int, int, int, int], attr: int, stored: bool) -> None:
                zi = zipfile.ZipInfo(name, date_time=date_time)
                zi.external_attr = attr
                if stored:
                    zi.compress_type = zipfile.ZIP_STORED
                    zout.writestr(zi, data)
                else:
                    zi.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(zi, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL)
                expected.append((name, len(data), zlib.crc32(data) & 0xFFFFFFFF))

            for info in zin.infolist():
                if SIG_RE.match(info.filename) or info.filename in seen:
                    continue
                seen.add(info.filename)
                data = b"" if info.is_dir() else replace.get(info.filename, zin.read(info.filename))
                put(
                    info.filename,
                    data,
                    info.date_time or ENTRY_TIME,
                    info.external_attr,
                    info.is_dir() or info.compress_type == zipfile.ZIP_STORED,
                )
            for name in sorted(add):
                if name not in seen:
                    put(name, add[name], ENTRY_TIME, 0o644 << 16, False)
        with zipfile.ZipFile(out_path, "r") as zv:
            if zv.testzip() is not None:
                raise RuntimeError("testzip failed")
            if [(i.filename, i.file_size, i.CRC & 0xFFFFFFFF) for i in zv.infolist()] != expected:
                raise RuntimeError("Archive entry verification mismatch")
        atomic_replace(out_path, jar_path)
    finally:
        if out_path.exists():
            try:
                out_path.unlink()
            except OSError:
                pass


def plan_head_assets(jar_path: Path) -> tuple[dict[str, bytes], dict[str, bytes]]:
    replace: dict[str, bytes] = {}
    add: dict[str, bytes] = {}
    with zipfile.ZipFile(jar_path, "r") as z:
        names = set(z.namelist())
        for kind in HEAD_KINDS:
            entry = f"assets/tconstruct/items/{kind}_head.json"
            want = expected_head_item_json(kind)
            if entry in names:
                if z.read(entry) != want:
                    replace[entry] = want
            else:
                add[entry] = want
    return replace, add


def process_jar(jar: Path, cp: str, apply: bool, tmp: Path) -> int:
    outd = Path(tempfile.mkdtemp(dir=tmp))
    res = subprocess.run(
        ["java", "-cp", cp, HELPER, str(jar), str(outd)] + (["apply"] if apply else []),
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        raise RuntimeError(f"{HELPER} failed (rc={res.returncode}):\n{res.stderr or res.stdout}")
    tokens = res.stdout.split()
    bc_sites = int(tokens[tokens.index("SITES") + 1])
    asset_replace, asset_add = plan_head_assets(jar)
    asset_sites = len(asset_replace) + len(asset_add)
    total = bc_sites + asset_sites
    if total == 0:
        print(f"ALREADY_PATCHED: {jar}")
        return 0
    if not apply:
        print(f"UNPATCHED: {jar} ({bc_sites} bytecode site(s), {asset_sites} head item def(s))")
        return 1
    replace = dict(asset_replace)
    add = dict(asset_add)
    for ln in res.stdout.splitlines():
        kind, _, name = ln.partition(" ")
        if kind == "M":
            replace[name] = (outd / name).read_bytes()
    rewrite_jar(jar, replace, add)
    print(f"PATCHED: {jar} ({bc_sites} bytecode site(s), {asset_sites} head item def(s))")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--check", action="store_true")
    ap.add_argument("targets", nargs="+", help="mods directory or TinkersConstruct jar path(s)")
    ap.add_argument("--asm-dir", default=None)
    args = ap.parse_args()
    jars = collect_targets(args.targets)
    if not jars:
        print(f"ERROR: no TinkersConstruct jar found in {args.targets}", file=sys.stderr)
        return 2
    try:
        asm_cp = find_asm_cp(args.asm_dir)
        with tempfile.TemporaryDirectory(prefix="p3f_tcon_") as td:
            cp = compile_helper(Path(td), asm_cp)
            rc = 0
            for j in jars:
                rc = max(rc, process_jar(j, cp, args.apply, Path(td)))
            return rc
    except Exception as exc:  # noqa: BLE001
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
