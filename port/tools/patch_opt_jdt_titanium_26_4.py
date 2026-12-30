#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x + JSON optimizer for JustDireThings-Suite & Titanium-Suite (MC 26.4).

Applies Phase B slice-7 optimizations (from opt-jar-b-7.md):

JustDireThings-Suite-26.4.jar:
  1. Fixes all 6 missing-recipe Patchouli WARNs (10 JSON files across en_us & zh_cn):
     - jdte_guide/entries/crafting-patterns.json: patchouli:crafting -> patchouli:smithing
       for jdte:advanced_essence_conversion_upgrade and jdte:ultimate_essence_conversion_upgrade.
     - jdte_guide/entries/upgrades.json: jdte:ae_extraction_upgrade_apply -> jdte:ae_extraction_upgrade.
     - justdirethingsbook/entries/res_{blazegold,eclipsealloy,ferricore}.json:
       justdirethings:*_ingot_smelted -> minecraft:*_ingot_smelted.
  2. Emits com/direwolf20/justdirethings/OalgoJdtCache.class (Direction[] cache, pre-filtered
     fillable Source Fluid cache, cached fluid-container fill recipe list, fastStackKey using
     isComponentsPatchEmpty/getComponentsPatch, O(N) HashSet diffNotIn, guardSetFluidCapacity).
  3. Fixes 2.75-3.49s Render-thread freeze in JDTEJeiPlugin.onRuntimeAvailable:
     - InfusionJeiRecipe#stackKey: avoids DataComponentMap.toString() when patch is empty.
     - InfusionJeiRecipe#addFluidContainerFillRecipes: pre-filters fillable source fluids once,
       eliminates redundant ItemStack copies, caches frozen-registry fill recipes across reloads.
     - JDTEJeiPlugin#refreshSpawnEggRecipes: eliminates duplicate spawn-egg build on first register.
     - JDTEJeiPlugin#refresh{SpawnEgg,LootFabricator,MineralExtractor}Recipes: replaces O(N^2)
       List.contains stream diffs with O(N) HashSet diffNotIn.
  4. RegionChunkIndex + EntitySuppressorManager: empty-index fast-path before 3x ModConfigSpec.get().
     Also removes empty LevelData in RegionChunkIndex#remove so oalgo$isEmpty() resets accurately.
  5. EntityAccelerationManager: AtomicInteger fast-path counter in isSuppressingAi() before ThreadLocal.get().
  6. UpgradeHelper: guards syncCapacities & syncClickerFluidTank setters when capacity is unchanged.
  7. Rewrites all non-<clinit> Direction.values() callsites across justdirethings, jdte, and
     jdttimeaccelerators to GETSTATIC OalgoJdtCache.DIRECTIONS.

Titanium-Suite-26.4.jar:
  8. Removes unreferenced assets/cat.jpg (844,376 B / 13.5% of JAR).
  9. Emits com/buuz135/functionalstorage/client/OalgoDrawerRenderCache.class with:
     - Deduplicated static final Matrix4f constants for all constant MathUtils.createTransformMatrix
       sequences across BaseDrawerRenderer, DrawerRenderer, CompactingDrawerRenderer,
       SimpleCompactingDrawerRenderer, and FluidDrawerRenderer.
     - Cached Quaternionf constants for constant Axis.*.rotationDegrees(...) calls in those renderers.
     - Cached dynamic-thickness Matrix4f, reusable BlockPos.MutableBlockPos for front light lookup,
       reusable float[4] for FluidDrawerRenderer#renderFluidStack, 256-slot direct-mapped Component
       caches for item/fluid counts, creative-safe BigInventoryHandler slotCount, and reusable
       ItemStackRenderState scratch (cleared before each use).
     - Optimizes MathUtils#createTransformMatrix(Vector3f, Vector3f, float) to call Matrix4f.scale(float).
 10. Emits com/buuz135/functionalstorage/util/OalgoConnectedDrawersHelper.class and rewrites
     ConnectedDrawers#rebuild() sorting to precompute priority + distSqr once per drawer (eliminating
     O(N log N) BlockPos.of + level.getBlockEntity calls).
 11. StorageControllerTile#onSlotActivated: hoists System.currentTimeMillis(), skips empty player
     inventory slots in double-click deposit, and bounds static INTERACTION_LOGGER size (<=1024).
 12. industrialforegoingsouls:
     - Rewrites all 4 unpatched Direction.values() sites (SoulPipeBlockEntity#serverTick,
       SoulPipeBlock#{animateTick,createState,lambda$getTileEntityFactory$0}) to OalgoTitaniumCache.DIRECTIONS.
     - SoulPipeBlockEntity#serverTick: hoists getNetwork() + early-returns if null; guards
       level.isLoaded(adjPos) before level.getCapability().
     - SoulNetwork#{addSouls,drainSouls}: guards NetworkManager.setDirty(true) on delta != 0.
     - SoulLaserBaseBlockEntity#clientTick: narrows getEntitiesOfClass(Mob.class, ...) to Warden.class.

All bytecode transforms use OW2 ASM 9.x with ClassReader.EXPAND_FRAMES, ClassWriter.COMPUTE_MAXS
(ZERO COMPUTE_FRAMES), explicit F_NEW frames on injected branches, CheckClassAdapter, and BasicVerifier.

Usage:
  py -3.14 port/tools/patch_opt_jdt_titanium_26_4.py --check --mods <dir>
  py -3.14 port/tools/patch_opt_jdt_titanium_26_4.py --apply --mods <dir>
  py -3.14 port/tools/patch_opt_jdt_titanium_26_4.py --self-test --mods <dir>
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

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jar_tools import (
    atomic_replace,
    find_asm_classpath,
    find_java_tool,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
)

JDT_JAR = "JustDireThings-Suite-26.4.jar"
TIT_JAR = "Titanium-Suite-26.4.jar"
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

JDT_HELPER_ENTRY = "com/direwolf20/justdirethings/OalgoJdtCache.class"
FS_CACHE_ENTRY = "com/buuz135/functionalstorage/client/OalgoDrawerRenderCache.class"
FS_CD_HELPER_ENTRY = "com/buuz135/functionalstorage/util/OalgoConnectedDrawersHelper.class"

CAT_JPG = "assets/cat.jpg"

PATCHOULI_CRAFTING_PATTERNS = (
    "assets/jdte/patchouli_books/jdte_guide/en_us/entries/crafting-patterns.json",
    "assets/jdte/patchouli_books/jdte_guide/zh_cn/entries/crafting-patterns.json",
)
PATCHOULI_UPGRADES = (
    "assets/jdte/patchouli_books/jdte_guide/en_us/entries/upgrades.json",
    "assets/jdte/patchouli_books/jdte_guide/zh_cn/entries/upgrades.json",
)
PATCHOULI_SMELTED = {
    "assets/justdirethings/patchouli_books/justdirethingsbook/en_us/entries/res_blazegold.json": (
        "justdirethings:blazegold_ingot_smelted",
        "minecraft:blazegold_ingot_smelted",
    ),
    "assets/justdirethings/patchouli_books/justdirethingsbook/zh_cn/entries/res_blazegold.json": (
        "justdirethings:blazegold_ingot_smelted",
        "minecraft:blazegold_ingot_smelted",
    ),
    "assets/justdirethings/patchouli_books/justdirethingsbook/en_us/entries/res_eclipsealloy.json": (
        "justdirethings:eclipsealloy_ingot_smelted",
        "minecraft:eclipsealloy_ingot_smelted",
    ),
    "assets/justdirethings/patchouli_books/justdirethingsbook/zh_cn/entries/res_eclipsealloy.json": (
        "justdirethings:eclipsealloy_ingot_smelted",
        "minecraft:eclipsealloy_ingot_smelted",
    ),
    "assets/justdirethings/patchouli_books/justdirethingsbook/en_us/entries/res_ferricore.json": (
        "justdirethings:ferricore_ingot_smelted",
        "minecraft:ferricore_ingot_smelted",
    ),
    "assets/justdirethings/patchouli_books/justdirethingsbook/zh_cn/entries/res_ferricore.json": (
        "justdirethings:ferricore_ingot_smelted",
        "minecraft:ferricore_ingot_smelted",
    ),
}

SMITHING_RECIPES = frozenset({
    "jdte:advanced_essence_conversion_upgrade",
    "jdte:ultimate_essence_conversion_upgrade",
})

TIT_TARGET_CLASSES = (
    "com/buuz135/functionalstorage/client/BaseDrawerRenderer.class",
    "com/buuz135/functionalstorage/client/DrawerRenderer.class",
    "com/buuz135/functionalstorage/client/CompactingDrawerRenderer.class",
    "com/buuz135/functionalstorage/client/SimpleCompactingDrawerRenderer.class",
    "com/buuz135/functionalstorage/client/FluidDrawerRenderer.class",
    "com/buuz135/functionalstorage/util/MathUtils.class",
    "com/buuz135/functionalstorage/util/ConnectedDrawers.class",
    "com/buuz135/functionalstorage/block/tile/StorageControllerTile.class",
    "com/buuz135/industrialforegoingsouls/block/SoulPipeBlock.class",
    "com/buuz135/industrialforegoingsouls/block/tile/SoulPipeBlockEntity.class",
    "com/buuz135/industrialforegoingsouls/block_network/SoulNetwork.class",
    "com/buuz135/industrialforegoingsouls/block/tile/SoulLaserBaseBlockEntity.class",
)

JAVA_PATCHER = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public final class PatchOptJdtTitanium {
    private static final String OBJ = "java/lang/Object";
    private static final String STR = "java/lang/String";
    private static final String LIST = "java/util/List";
    private static final String ARRAYLIST = "java/util/ArrayList";
    private static final String SET = "java/util/Set";
    private static final String HASHSET = "java/util/HashSet";
    private static final String ITER = "java/util/Iterator";
    private static final String COLL = "java/util/Collection";
    private static final String MAP = "java/util/Map";
    private static final String CONC_MAP = "java/util/concurrent/ConcurrentHashMap";
    private static final String ATOMIC_INT = "java/util/concurrent/atomic/AtomicInteger";
    private static final String SB = "java/lang/StringBuilder";
    private static final String DIR = "net/minecraft/core/Direction";
    private static final String DIR_ARR = "[Lnet/minecraft/core/Direction;";
    private static final String BLOCKPOS = "net/minecraft/core/BlockPos";
    private static final String MUT_POS = "net/minecraft/core/BlockPos$MutableBlockPos";
    private static final String VEC3I = "net/minecraft/core/Vec3i";
    private static final String LEVEL = "net/minecraft/world/level/Level";
    private static final String LIGHT_GETTER = "net/minecraft/world/level/BlockAndLightGetter";
    private static final String LIGHT_UTIL = "net/minecraft/util/LightCoordsUtil";
    private static final String BE = "net/minecraft/world/level/block/entity/BlockEntity";
    private static final String ITEM = "net/minecraft/world/item/Item";
    private static final String ITEMS = "net/minecraft/world/item/Items";
    private static final String ITEMSTACK = "net/minecraft/world/item/ItemStack";
    private static final String FLUID = "net/minecraft/world/level/material/Fluid";
    private static final String FLUIDSTACK = "net/neoforged/neoforge/fluids/FluidStack";
    private static final String FLUID_RES = "net/neoforged/neoforge/transfer/fluid/FluidResource";
    private static final String RES_HANDLER = "net/neoforged/neoforge/transfer/ResourceHandler";
    private static final String ITEM_ACCESS = "net/neoforged/neoforge/transfer/access/ItemAccess";
    private static final String CAP_FLUID = "net/neoforged/neoforge/capabilities/Capabilities$Fluid";
    private static final String ITEM_CAP = "net/neoforged/neoforge/capabilities/ItemCapability";
    private static final String REGS = "net/minecraft/core/registries/BuiltInRegistries";
    private static final String DEF_REG = "net/minecraft/core/DefaultedRegistry";
    private static final String ID = "net/minecraft/resources/Identifier";
    private static final String COMP = "net/minecraft/network/chat/Component";
    private static final String MUT_COMP = "net/minecraft/network/chat/MutableComponent";
    private static final String CHAT_FMT = "net/minecraft/ChatFormatting";
    private static final String VEC3F = "org/joml/Vector3f";
    private static final String VEC3FC = "org/joml/Vector3fc";
    private static final String QUAT = "org/joml/Quaternionf";
    private static final String QUATC = "org/joml/Quaternionfc";
    private static final String MAT4 = "org/joml/Matrix4f";
    private static final String MAT4FC = "org/joml/Matrix4fc";
    private static final String AXIS = "com/mojang/math/Axis";
    private static final String ITEM_STATE = "net/minecraft/client/renderer/item/ItemStackRenderState";
    private static final String COMP_PATCH = "net/minecraft/core/component/DataComponentPatch";

    // JDT classes
    private static final String JDT_CACHE = "com/direwolf20/justdirethings/OalgoJdtCache";
    private static final String JDTE_PLUGIN = "com/jdte/client/jei/JDTEJeiPlugin";
    private static final String INF_RECIPE = "com/jdte/client/jei/infusion/InfusionJeiRecipe";
    private static final String INF_HELPER = "com/jdte/common/utils/InfusionFluidHelper";
    private static final String RCI = "com/jdte/common/region/RegionChunkIndex";
    private static final String RCI_LD = "com/jdte/common/region/RegionChunkIndex$LevelData";
    private static final String ESM = "com/jdte/common/manager/EntitySuppressorManager";
    private static final String EAM = "com/jdte/common/manager/EntityAccelerationManager";
    private static final String UPG = "com/jdte/common/upgrades/UpgradeHelper";
    private static final String JDTE_TANK = "com/jdte/common/upgrades/JDTEFluidTank";
    private static final String BASE_BE = "com/direwolf20/justdirethings/common/blockentities/basebe/BaseMachineBE";
    private static final String EN_ACC = "com/jdte/mixin/EnergyStorageAccessor";
    private static final String FL_ACC = "com/jdte/mixin/FluidTankAccessor";
    private static final String MACH_EN = "com/direwolf20/justdirethings/common/capabilities/MachineEnergyStorage";
    private static final String FL_HANDLER = "net/neoforged/neoforge/transfer/fluid/FluidStacksResourceHandler";

    // Titanium / FS / IFSouls classes
    private static final String TIT_CACHE = "com/hrznstudio/titanium/OalgoTitaniumCache";
    private static final String FS_CACHE = "com/buuz135/functionalstorage/client/OalgoDrawerRenderCache";
    private static final String FS_CD_HELPER = "com/buuz135/functionalstorage/util/OalgoConnectedDrawersHelper";
    private static final String FS_MATH = "com/buuz135/functionalstorage/util/MathUtils";
    private static final String FS_NUM = "com/buuz135/functionalstorage/util/NumberUtils";
    private static final String FS_BIG_INV = "com/buuz135/functionalstorage/inventory/BigInventoryHandler";
    private static final String FS_BIG_STACK = "com/buuz135/functionalstorage/inventory/BigInventoryHandler$BigStack";
    private static final String FS_BASE_R = "com/buuz135/functionalstorage/client/BaseDrawerRenderer";
    private static final String FS_BASE_STATE = "com/buuz135/functionalstorage/client/BaseDrawerRenderer$DrawerRenderState";
    private static final String FS_DRAW_R = "com/buuz135/functionalstorage/client/DrawerRenderer";
    private static final String FS_COMP_R = "com/buuz135/functionalstorage/client/CompactingDrawerRenderer";
    private static final String FS_SCOMP_R = "com/buuz135/functionalstorage/client/SimpleCompactingDrawerRenderer";
    private static final String FS_FLUID_R = "com/buuz135/functionalstorage/client/FluidDrawerRenderer";
    private static final String FS_FLUID_STATE = "com/buuz135/functionalstorage/client/FluidDrawerRenderer$FluidDrawerRenderState";
    private static final String FS_FLUID_TILE = "com/buuz135/functionalstorage/block/tile/FluidDrawerTile";
    private static final String FS_CD = "com/buuz135/functionalstorage/util/ConnectedDrawers";
    private static final String FS_CTRL = "com/buuz135/functionalstorage/block/tile/StorageControllerTile";
    private static final String FS_DRAWER_TILE = "com/buuz135/functionalstorage/block/tile/ControllableDrawerTile";
    private static final String POSE_STACK = "com/mojang/blaze3d/vertex/PoseStack";
    private static final String SUBMIT_NODE = "net/minecraft/client/renderer/SubmitNodeCollector";
    private static final String CAM_STATE = "net/minecraft/client/renderer/state/level/CameraRenderState";
    private static final String VEC3 = "net/minecraft/world/phys/Vec3";
    private static final String METHOD_HANDLE = "java/lang/invoke/MethodHandle";
    private static final String METHOD_HANDLES = "java/lang/invoke/MethodHandles";
    private static final String MH_LOOKUP = "java/lang/invoke/MethodHandles$Lookup";
    private static final String METHOD_TYPE = "java/lang/invoke/MethodType";
    private static final String IRIS_SHADOW_STATE = "net.irisshaders.iris.shadows.ShadowRenderingState";
    private static final String SOUL_PIPE_B = "com/buuz135/industrialforegoingsouls/block/SoulPipeBlock";
    private static final String SOUL_PIPE_BE = "com/buuz135/industrialforegoingsouls/block/tile/SoulPipeBlockEntity";
    private static final String SOUL_NET = "com/buuz135/industrialforegoingsouls/block_network/SoulNetwork";
    private static final String SOUL_LASER = "com/buuz135/industrialforegoingsouls/block/tile/SoulLaserBaseBlockEntity";
    private static final String SOUL_CAPS = "com/buuz135/industrialforegoingsouls/capabilities/SoulCapabilities";
    private static final String BLOCK_CAP = "net/neoforged/neoforge/capabilities/BlockCapability";
    private static final String MOB = "net/minecraft/world/entity/Mob";
    private static final String WARDEN = "net/minecraft/world/entity/monster/warden/Warden";

    private static ClassNode readClass(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    private static byte[] writeAndVerify(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();

        // CheckClassAdapter + BasicVerifier (class-structure + stack/type sanity, zero classloading)
        ClassNode chk = new ClassNode();
        try {
            new ClassReader(out).accept(new CheckClassAdapter(chk, false), 0);
        } catch (Throwable t) {
            throw new IllegalStateException("CheckClassAdapter failed on " + cn.name + ": " + t, t);
        }
        for (MethodNode mn : chk.methods) {
            if (mn.instructions == null || mn.instructions.size() == 0) continue;
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            try {
                analyzer.analyze(chk.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed on " + chk.name + "#" + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
        return out;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && (desc == null || mn.desc.equals(desc))) return mn;
        }
        return null;
    }

    private static boolean hasField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) {
            if (fn.name.equals(name)) return true;
        }
        return false;
    }

    private static void addMarkerMethod(ClassNode cn, String name) {
        if (findMethod(cn, name, "()V") != null) return;
        MethodNode mn = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, name, "()V", null, null);
        mn.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(mn);
    }

    private static void emitPrivateInit(ClassNode cn) {
        MethodNode init = new MethodNode(Opcodes.ACC_PRIVATE, "<init>", "()V", null, null);
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        init.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, OBJ, "<init>", "()V", false));
        init.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(init);
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode cur = n == null ? null : n.getNext();
        while (cur != null && (cur instanceof LineNumberNode || cur instanceof LabelNode || cur instanceof FrameNode)) {
            cur = cur.getNext();
        }
        return cur;
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode n) {
        AbstractInsnNode cur = n == null ? null : n.getPrevious();
        while (cur != null && (cur instanceof LineNumberNode || cur instanceof LabelNode || cur instanceof FrameNode)) {
            cur = cur.getPrevious();
        }
        return cur;
    }

    private static AbstractInsnNode skipLines(AbstractInsnNode n) {
        AbstractInsnNode cur = n;
        while (cur != null && (cur instanceof LineNumberNode || cur instanceof FrameNode || cur instanceof LabelNode)) {
            cur = cur.getNext();
        }
        return cur;
    }

    private static Float getFloatConst(AbstractInsnNode n) {
        if (n == null) return null;
        int op = n.getOpcode();
        if (op == Opcodes.FCONST_0) return 0.0f;
        if (op == Opcodes.FCONST_1) return 1.0f;
        if (op == Opcodes.FCONST_2) return 2.0f;
        if (n instanceof LdcInsnNode l && l.cst instanceof Float f) return f;
        return null;
    }

    private static void pushFloat(InsnList il, float v) {
        if (Float.compare(v, 0.0f) == 0) il.add(new InsnNode(Opcodes.FCONST_0));
        else if (Float.compare(v, 1.0f) == 0) il.add(new InsnNode(Opcodes.FCONST_1));
        else if (Float.compare(v, 2.0f) == 0) il.add(new InsnNode(Opcodes.FCONST_2));
        else il.add(new LdcInsnNode(v));
    }

    private static void pushInt(InsnList il, int v) {
        if (v >= -1 && v <= 5) il.add(new InsnNode(Opcodes.ICONST_0 + v));
        else if (v >= Byte.MIN_VALUE && v <= Byte.MAX_VALUE) il.add(new IntInsnNode(Opcodes.BIPUSH, v));
        else if (v >= Short.MIN_VALUE && v <= Short.MAX_VALUE) il.add(new IntInsnNode(Opcodes.SIPUSH, v));
        else il.add(new LdcInsnNode(v));
    }

    private static String floatKey(float f) {
        // Distinguish -0.0f vs +0.0f safely
        return Integer.toHexString(Float.floatToRawIntBits(f));
    }

    private static boolean hasLabelInside(AbstractInsnNode first, AbstractInsnNode last) {
        for (AbstractInsnNode cur = first.getNext(); cur != null && cur != last; cur = cur.getNext()) {
            if (cur instanceof LabelNode) return true;
        }
        return false;
    }

    private static void removeSpan(InsnList il, AbstractInsnNode first, AbstractInsnNode last) {
        AbstractInsnNode cur = first;
        while (true) {
            AbstractInsnNode nxt = cur.getNext();
            il.remove(cur);
            if (cur == last) break;
            cur = nxt;
        }
    }

    // Matches `NEW Vector3f; DUP; (f) | (f,f,f); INVOKESPECIAL Vector3f.<init>`
    // Returns [endNode, x, y, z] or null
    private static Object[] matchConstVec3f(AbstractInsnNode start) {
        if (!(start instanceof TypeInsnNode t) || t.getOpcode() != Opcodes.NEW || !t.desc.equals(VEC3F)) return null;
        AbstractInsnNode a = nextReal(t);
        if (a == null || a.getOpcode() != Opcodes.DUP) return null;
        AbstractInsnNode p1 = nextReal(a);
        Float f1 = getFloatConst(p1);
        if (f1 == null) return null;
        AbstractInsnNode after1 = nextReal(p1);
        if (after1 instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESPECIAL
                && mi.owner.equals(VEC3F) && mi.name.equals("<init>") && mi.desc.equals("(F)V")) {
            if (hasLabelInside(t, mi)) return null;
            return new Object[]{mi, f1, f1, f1};
        }
        Float f2 = getFloatConst(after1);
        if (f2 == null) return null;
        AbstractInsnNode p3 = nextReal(after1);
        Float f3 = getFloatConst(p3);
        if (f3 == null) return null;
        AbstractInsnNode ctor = nextReal(p3);
        if (ctor instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESPECIAL
                && mi.owner.equals(VEC3F) && mi.name.equals("<init>") && mi.desc.equals("(FFF)V")) {
            if (hasLabelInside(t, mi)) return null;
            return new Object[]{mi, f1, f2, f3};
        }
        return null;
    }

    // =========================================================================
    // JUSTDIRETHINGS-SUITE
    // =========================================================================

    private static byte[] buildJdtCache() {
        ClassNode cn = new ClassNode();
        cn.version = Opcodes.V21;
        cn.access = Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL | Opcodes.ACC_SUPER;
        cn.name = JDT_CACHE;
        cn.superName = OBJ;

        cn.fields.add(new FieldNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
                "DIRECTIONS", DIR_ARR, null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE,
                "fillableFluids", "L" + LIST + ";", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                "fillableFluidRegSize", "I", null, -1));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE,
                "cachedFillRecipes", "L" + LIST + ";", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                "cachedFillItemSize", "I", null, -1));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                "cachedFillFluidSize", "I", null, -1));

        emitPrivateInit(cn);

        // <clinit>
        MethodNode clinit = new MethodNode(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
        clinit.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, DIR, "values", "()" + DIR_ARR, false));
        clinit.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, JDT_CACHE, "DIRECTIONS", DIR_ARR));
        clinit.instructions.add(new InsnNode(Opcodes.ICONST_M1));
        clinit.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, JDT_CACHE, "fillableFluidRegSize", "I"));
        clinit.instructions.add(new InsnNode(Opcodes.ICONST_M1));
        clinit.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, JDT_CACHE, "cachedFillItemSize", "I"));
        clinit.instructions.add(new InsnNode(Opcodes.ICONST_M1));
        clinit.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, JDT_CACHE, "cachedFillFluidSize", "I"));
        clinit.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(clinit);

        // public static List getFillableFluids()
        {
            MethodNode mn = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
                    "getFillableFluids", "()L" + LIST + ";", null, null);
            InsnList il = mn.instructions;
            LabelNode rebuild = new LabelNode();
            LabelNode loopHead = new LabelNode();
            LabelNode loopEnd = new LabelNode();
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, REGS, "FLUID", "L" + DEF_REG + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, DEF_REG, "size", "()I", true));
            il.add(new VarInsnNode(Opcodes.ISTORE, 0));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, JDT_CACHE, "fillableFluids", "L" + LIST + ";"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNULL, rebuild));
            il.add(new VarInsnNode(Opcodes.ILOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, JDT_CACHE, "fillableFluidRegSize", "I"));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, rebuild));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new InsnNode(Opcodes.ARETURN));

            il.add(rebuild);
            il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{Opcodes.INTEGER, LIST}, 0, new Object[]{}));
            il.add(new TypeInsnNode(Opcodes.NEW, ARRAYLIST));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ARRAYLIST, "<init>", "()V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, REGS, "FLUID", "L" + DEF_REG + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, DEF_REG, "iterator", "()L" + ITER + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));

            il.add(loopHead);
            il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{Opcodes.INTEGER, LIST, ARRAYLIST, ITER}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, loopEnd));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "next", "()L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, FLUID));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, INF_HELPER, "isFillableSourceFluid", "(L" + FLUID + ";)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, loopHead));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ARRAYLIST, "add", "(L" + OBJ + ";)Z", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new JumpInsnNode(Opcodes.GOTO, loopHead));

            il.add(loopEnd);
            il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{Opcodes.INTEGER, LIST, ARRAYLIST, ITER}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 0));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, JDT_CACHE, "fillableFluidRegSize", "I"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, JDT_CACHE, "fillableFluids", "L" + LIST + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(mn);
        }

        // public static List getCachedFillRecipes()
        {
            MethodNode mn = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
                    "getCachedFillRecipes", "()L" + LIST + ";", null, null);
            InsnList il = mn.instructions;
            LabelNode miss = new LabelNode();
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, JDT_CACHE, "cachedFillRecipes", "L" + LIST + ";"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNULL, miss));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, JDT_CACHE, "cachedFillItemSize", "I"));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, REGS, "ITEM", "L" + DEF_REG + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, DEF_REG, "size", "()I", true));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, miss));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, JDT_CACHE, "cachedFillFluidSize", "I"));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, REGS, "FLUID", "L" + DEF_REG + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, DEF_REG, "size", "()I", true));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, miss));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(miss);
            il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{LIST}, 0, new Object[]{}));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(mn);
        }

        // public static void setCachedFillRecipes(List list)
        {
            MethodNode mn = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
                    "setCachedFillRecipes", "(L" + LIST + ";)V", null, null);
            InsnList il = mn.instructions;
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, REGS, "ITEM", "L" + DEF_REG + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, DEF_REG, "size", "()I", true));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, JDT_CACHE, "cachedFillItemSize", "I"));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, REGS, "FLUID", "L" + DEF_REG + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, DEF_REG, "size", "()I", true));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, JDT_CACHE, "cachedFillFluidSize", "I"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, JDT_CACHE, "cachedFillRecipes", "L" + LIST + ";"));
            il.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(mn);
        }

        // public static String fastStackKey(ItemStack stack)
        {
            MethodNode mn = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
                    "fastStackKey", "(L" + ITEMSTACK + ";)L" + STR + ";", null, null);
            InsnList il = mn.instructions;
            LabelNode hasPatch = new LabelNode();
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, REGS, "ITEM", "L" + DEF_REG + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEMSTACK, "getItem", "()L" + ITEM + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, DEF_REG, "getKey", "(L" + OBJ + ";)L" + ID + ";", true));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, STR, "valueOf", "(L" + OBJ + ";)L" + STR + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new TypeInsnNode(Opcodes.NEW, SB));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STR, "length", "()I", false));
            il.add(new IntInsnNode(Opcodes.BIPUSH, 16));
            il.add(new InsnNode(Opcodes.IADD));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, SB, "<init>", "(I)V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SB, "append", "(L" + STR + ";)L" + SB + ";", false));
            il.add(new IntInsnNode(Opcodes.BIPUSH, '#'));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SB, "append", "(C)L" + SB + ";", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEMSTACK, "getCount", "()I", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SB, "append", "(I)L" + SB + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEMSTACK, "isComponentsPatchEmpty", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, hasPatch));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SB, "toString", "()L" + STR + ";", false));
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(hasPatch);
            il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{ITEMSTACK, STR, SB}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new IntInsnNode(Opcodes.BIPUSH, '#'));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SB, "append", "(C)L" + SB + ";", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEMSTACK, "getComponentsPatch", "()L" + COMP_PATCH + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SB, "append", "(L" + OBJ + ";)L" + SB + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SB, "toString", "()L" + STR + ";", false));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(mn);
        }

        // public static List diffNotIn(List source, List exclude) -- O(N) HashSet diff
        {
            MethodNode mn = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
                    "diffNotIn", "(L" + LIST + ";L" + LIST + ";)L" + LIST + ";", null, null);
            InsnList il = mn.instructions;
            LabelNode hasSource = new LabelNode();
            LabelNode hasExclude = new LabelNode();
            LabelNode loopHead = new LabelNode();
            LabelNode loopNext = new LabelNode();
            LabelNode loopEnd = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "isEmpty", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, hasSource));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, LIST, "of", "()L" + LIST + ";", true));
            il.add(new InsnNode(Opcodes.ARETURN));

            il.add(hasSource);
            il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{LIST, LIST}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "isEmpty", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, hasExclude));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ARETURN));

            il.add(hasExclude);
            il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{LIST, LIST}, 0, new Object[]{}));
            il.add(new TypeInsnNode(Opcodes.NEW, HASHSET));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, HASHSET, "<init>", "(L" + COLL + ";)V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new TypeInsnNode(Opcodes.NEW, ARRAYLIST));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ARRAYLIST, "<init>", "()V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "size", "()I", true));
            il.add(new VarInsnNode(Opcodes.ISTORE, 4));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 5));

            il.add(loopHead);
            il.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{LIST, LIST, HASHSET, ARRAYLIST, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, loopEnd));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "get", "(I)L" + OBJ + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, HASHSET, "contains", "(L" + OBJ + ";)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, loopNext));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ARRAYLIST, "add", "(L" + OBJ + ";)Z", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(loopNext);
            il.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{LIST, LIST, HASHSET, ARRAYLIST, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
            il.add(new IincInsnNode(5, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, loopHead));

            il.add(loopEnd);
            il.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{LIST, LIST, HASHSET, ARRAYLIST, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(mn);
        }

        // public static List mergeSpawnAndStatic(List spawnEggs)
        {
            MethodNode mn = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
                    "mergeSpawnAndStatic", "(L" + LIST + ";)L" + LIST + ";", null, null);
            InsnList il = mn.instructions;
            LabelNode loopHead = new LabelNode();
            LabelNode loopEnd = new LabelNode();
            il.add(new TypeInsnNode(Opcodes.NEW, ARRAYLIST));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ARRAYLIST, "<init>", "(L" + COLL + ";)V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new TypeInsnNode(Opcodes.NEW, HASHSET));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, HASHSET, "<init>", "(L" + COLL + ";)V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, INF_RECIPE, "getStaticRecipes", "()L" + LIST + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "size", "()I", true));
            il.add(new VarInsnNode(Opcodes.ISTORE, 5));

            il.add(loopHead);
            il.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{LIST, ARRAYLIST, HASHSET, LIST, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, loopEnd));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "get", "(I)L" + OBJ + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, HASHSET, "add", "(L" + OBJ + ";)Z", false));
            LabelNode next = new LabelNode();
            il.add(new JumpInsnNode(Opcodes.IFEQ, next));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ARRAYLIST, "add", "(L" + OBJ + ";)Z", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(next);
            il.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{LIST, ARRAYLIST, HASHSET, LIST, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
            il.add(new IincInsnNode(4, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, loopHead));

            il.add(loopEnd);
            il.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{LIST, ARRAYLIST, HASHSET, LIST, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(mn);
        }

        // public static void guardSetFluidCapacity(JDTEFluidTank tank, int cap)
        {
            MethodNode mn = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
                    "guardSetFluidCapacity", "(L" + JDTE_TANK + ";I)V", null, null);
            InsnList il = mn.instructions;
            LabelNode done = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, JDTE_TANK, "getCapacity", "()I", false));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPEQ, done));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, JDTE_TANK, "setCapacity", "(I)V", false));
            il.add(done);
            il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{JDTE_TANK, Opcodes.INTEGER}, 0, new Object[]{}));
            il.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(mn);
        }

        // public static void guardSyncEnergy(MachineEnergyStorage s, EnergyStorageAccessor a, int maxEnergy)
        {
            MethodNode mn = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
                    "guardSyncEnergy", "(L" + MACH_EN + ";L" + EN_ACC + ";I)V", null, null);
            InsnList il = mn.instructions;
            LabelNode done = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MACH_EN, "getCapacityAsLong", "()J", false));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new InsnNode(Opcodes.I2L));
            il.add(new InsnNode(Opcodes.LCMP));
            il.add(new JumpInsnNode(Opcodes.IFEQ, done));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, EN_ACC, "jdte$setCapacity", "(I)V", true));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, EN_ACC, "jdte$setMaxInsert", "(I)V", true));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, EN_ACC, "jdte$setMaxExtract", "(I)V", true));
            il.add(done);
            il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{MACH_EN, EN_ACC, Opcodes.INTEGER}, 0, new Object[]{}));
            il.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(mn);
        }

        // public static void guardSyncFluidHandler(FluidStacksResourceHandler h, FluidTankAccessor a, int maxMb)
        {
            MethodNode mn = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
                    "guardSyncFluidHandler", "(L" + FL_HANDLER + ";L" + FL_ACC + ";I)V", null, null);
            InsnList il = mn.instructions;
            LabelNode done = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, FLUID_RES, "EMPTY", "L" + FLUID_RES + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FL_HANDLER, "getCapacityAsLong", "(ILnet/neoforged/neoforge/transfer/resource/Resource;)J", false));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new InsnNode(Opcodes.I2L));
            il.add(new InsnNode(Opcodes.LCMP));
            il.add(new JumpInsnNode(Opcodes.IFEQ, done));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, FL_ACC, "jdte$setCapacity", "(I)V", true));
            il.add(done);
            il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{FL_HANDLER, FL_ACC, Opcodes.INTEGER}, 0, new Object[]{}));
            il.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(mn);
        }

        return writeAndVerify(cn);
    }

    private static boolean patchInfusionJeiRecipe(ClassNode cn) {
        if (findMethod(cn, "oalgo$jeiOptV1", "()V") != null) return false;

        // 1. stackKey(ItemStack) -> OalgoJdtCache.fastStackKey(stack)
        MethodNode stackKey = findMethod(cn, "stackKey", "(L" + ITEMSTACK + ";)L" + STR + ";");
        if (stackKey == null) throw new IllegalStateException("Missing InfusionJeiRecipe#stackKey");
        stackKey.instructions.clear();
        stackKey.tryCatchBlocks.clear();
        stackKey.localVariables = null;
        stackKey.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        stackKey.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, JDT_CACHE, "fastStackKey", "(L" + ITEMSTACK + ";)L" + STR + ";", false));
        stackKey.instructions.add(new InsnNode(Opcodes.ARETURN));

        // 2. addFluidContainerFillRecipes(List, Set) -> pre-filtered fluids + single probe + frozen-registry cache
        MethodNode addFill = findMethod(cn, "addFluidContainerFillRecipes", "(L" + LIST + ";L" + SET + ";)V");
        if (addFill == null) throw new IllegalStateException("Missing InfusionJeiRecipe#addFluidContainerFillRecipes");
        addFill.instructions.clear();
        addFill.tryCatchBlocks.clear();
        addFill.localVariables = null;
        InsnList il = addFill.instructions;

        LabelNode buildFresh = new LabelNode();
        LabelNode cachedLoop = new LabelNode();
        LabelNode cachedEnd = new LabelNode();
        LabelNode itemLoop = new LabelNode();
        LabelNode itemEnd = new LabelNode();
        LabelNode fluidLoop = new LabelNode();
        LabelNode fluidNext = new LabelNode();

        // Check cached recipes
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, JDT_CACHE, "getCachedFillRecipes", "()L" + LIST + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, buildFresh));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "size", "()I", true));
        il.add(new VarInsnNode(Opcodes.ISTORE, 4));
        il.add(cachedLoop);
        il.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{LIST, SET, LIST, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, cachedEnd));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "get", "(I)L" + OBJ + ";", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, INF_RECIPE));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, INF_RECIPE, "inputStack", "()L" + ITEMSTACK + ";", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, INF_RECIPE, "fluidStack", "()L" + FLUIDSTACK + ";", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, INF_RECIPE, "outputStack", "()L" + ITEMSTACK + ";", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, INF_RECIPE, "energyCost", "()I", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, INF_RECIPE, "addRecipe",
                "(L" + LIST + ";L" + SET + ";L" + ITEMSTACK + ";L" + FLUIDSTACK + ";L" + ITEMSTACK + ";I)V", false));
        il.add(new IincInsnNode(3, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, cachedLoop));
        il.add(cachedEnd);
        il.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{LIST, SET, LIST, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));

        // Build fresh: single probe per item + pre-filtered fillable source fluids
        il.add(buildFresh);
        il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{LIST, SET, LIST}, 0, new Object[]{}));
        il.add(new TypeInsnNode(Opcodes.NEW, ARRAYLIST));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ARRAYLIST, "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3)); // built
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, JDT_CACHE, "getFillableFluids", "()L" + LIST + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4)); // fluids
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "size", "()I", true));
        il.add(new VarInsnNode(Opcodes.ISTORE, 5)); // fluidCount
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, REGS, "ITEM", "L" + DEF_REG + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, DEF_REG, "iterator", "()L" + ITER + ";", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6)); // itemIter

        il.add(itemLoop);
        il.add(new FrameNode(Opcodes.F_NEW, 7, new Object[]{LIST, SET, LIST, ARRAYLIST, LIST, Opcodes.INTEGER, ITER}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, itemEnd));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "next", "()L" + OBJ + ";", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, ITEM));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7)); // item
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, ITEMS, "AIR", "L" + ITEM + ";"));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, itemLoop));
        il.add(new TypeInsnNode(Opcodes.NEW, ITEMSTACK));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ITEMSTACK, "<init>", "(Lnet/minecraft/world/level/ItemLike;)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8)); // probe
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEMSTACK, "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, itemLoop));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ITEM_ACCESS, "forStack", "(L" + ITEMSTACK + ";)L" + ITEM_ACCESS + ";", true));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, CAP_FLUID, "ITEM", "L" + ITEM_CAP + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITEM_ACCESS, "getCapability", "(L" + ITEM_CAP + ";)L" + OBJ + ";", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, RES_HANDLER));
        il.add(new VarInsnNode(Opcodes.ASTORE, 9)); // cap
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new JumpInsnNode(Opcodes.IFNULL, itemLoop));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, RES_HANDLER, "size", "()I", true));
        il.add(new JumpInsnNode(Opcodes.IFLE, itemLoop));

        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 10)); // fi

        il.add(fluidLoop);
        il.add(new FrameNode(Opcodes.F_NEW, 11,
                new Object[]{LIST, SET, LIST, ARRAYLIST, LIST, Opcodes.INTEGER, ITER, ITEM, ITEMSTACK, RES_HANDLER, Opcodes.INTEGER},
                0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 10));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, itemLoop));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 10));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "get", "(I)L" + OBJ + ";", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, FLUID));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, INF_RECIPE, "createFluidContainerFillRecipe",
                "(L" + ITEMSTACK + ";L" + FLUID + ";)L" + INF_RECIPE + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 11)); // recipe
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new JumpInsnNode(Opcodes.IFNULL, fluidNext));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ARRAYLIST, "add", "(L" + OBJ + ";)Z", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, INF_RECIPE, "inputStack", "()L" + ITEMSTACK + ";", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, INF_RECIPE, "fluidStack", "()L" + FLUIDSTACK + ";", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, INF_RECIPE, "outputStack", "()L" + ITEMSTACK + ";", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, INF_RECIPE, "energyCost", "()I", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, INF_RECIPE, "addRecipe",
                "(L" + LIST + ";L" + SET + ";L" + ITEMSTACK + ";L" + FLUIDSTACK + ";L" + ITEMSTACK + ";I)V", false));
        il.add(fluidNext);
        il.add(new FrameNode(Opcodes.F_NEW, 11,
                new Object[]{LIST, SET, LIST, ARRAYLIST, LIST, Opcodes.INTEGER, ITER, ITEM, ITEMSTACK, RES_HANDLER, Opcodes.INTEGER},
                0, new Object[]{}));
        il.add(new IincInsnNode(10, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, fluidLoop));

        il.add(itemEnd);
        il.add(new FrameNode(Opcodes.F_NEW, 7, new Object[]{LIST, SET, LIST, ARRAYLIST, LIST, Opcodes.INTEGER, ITER}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, JDT_CACHE, "setCachedFillRecipes", "(L" + LIST + ";)V", false));
        il.add(new InsnNode(Opcodes.RETURN));

        addMarkerMethod(cn, "oalgo$jeiOptV1");
        return true;
    }

    private static boolean patchJdteJeiPlugin(ClassNode cn) {
        if (findMethod(cn, "oalgo$jeiPluginOptV1", "()V") != null) return false;
        int edits = 0;

        // 1. In refreshSpawnEggRecipes: avoid duplicate addSpawnEggRecipes inside getOrderedRecipes()
        MethodNode rse = findMethod(cn, "refreshSpawnEggRecipes", "()V");
        if (rse != null) {
            for (AbstractInsnNode n = rse.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                        && mi.owner.equals(INF_RECIPE) && mi.name.equals("getOrderedRecipes")
                        && mi.desc.equals("()L" + LIST + ";")) {
                    rse.instructions.insertBefore(mi, new VarInsnNode(Opcodes.ALOAD, 0));
                    mi.owner = JDT_CACHE;
                    mi.name = "mergeSpawnAndStatic";
                    mi.desc = "(L" + LIST + ";)L" + LIST + ";";
                    edits++;
                    break;
                }
            }
        }

        // 2. Replace O(N^2) List.stream().filter(...).toList() diffs in all 3 refresh* methods
        String[][] targets = {
                {"refreshSpawnEggRecipes", "visibleSpawnEggRecipes", "0", "1"},
                {"refreshLootFabricatorRecipes", "visibleLootFabricatorRecipes", "1", "2"},
                {"refreshMineralExtractorRecipes", "visibleMineralExtractorRecipes", "1", "2"},
        };
        for (String[] t : targets) {
            MethodNode mn = findMethod(cn, t[0], "()V");
            if (mn == null) throw new IllegalStateException("Missing JDTEJeiPlugin#" + t[0]);
            String visField = t[1];
            int curSlot = Integer.parseInt(t[2]);
            int hideSlot = Integer.parseInt(t[3]);
            int addSlot = hideSlot + 1;
            int found = 0;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
                AbstractInsnNode nxt = n.getNext();
                if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC
                        && fi.owner.equals(JDTE_PLUGIN) && fi.name.equals(visField)) {
                    AbstractInsnNode s1 = nextReal(fi);
                    AbstractInsnNode s2 = nextReal(s1);
                    AbstractInsnNode s3 = nextReal(s2);
                    AbstractInsnNode s4 = nextReal(s3);
                    AbstractInsnNode s5 = nextReal(s4);
                    AbstractInsnNode s6 = nextReal(s5);
                    if (s1 instanceof MethodInsnNode m1 && m1.name.equals("stream")
                            && s2 instanceof VarInsnNode v2 && v2.getOpcode() == Opcodes.ALOAD && v2.var == curSlot
                            && s3 instanceof InvokeDynamicInsnNode
                            && s4 instanceof MethodInsnNode m4 && m4.name.equals("filter")
                            && s5 instanceof MethodInsnNode m5 && m5.name.equals("toList")
                            && s6 instanceof VarInsnNode v6 && v6.getOpcode() == Opcodes.ASTORE && v6.var == hideSlot) {
                        // Next should be ALOAD cur; stream; indy; filter; toList; ASTORE add
                        AbstractInsnNode a0 = nextReal(s6);
                        AbstractInsnNode a1 = nextReal(a0);
                        AbstractInsnNode a2 = nextReal(a1);
                        AbstractInsnNode a3 = nextReal(a2);
                        AbstractInsnNode a4 = nextReal(a3);
                        AbstractInsnNode a5 = nextReal(a4);
                        if (a0 instanceof VarInsnNode va0 && va0.getOpcode() == Opcodes.ALOAD && va0.var == curSlot
                                && a1 instanceof MethodInsnNode am1 && am1.name.equals("stream")
                                && a2 instanceof InvokeDynamicInsnNode
                                && a3 instanceof MethodInsnNode am3 && am3.name.equals("filter")
                                && a4 instanceof MethodInsnNode am4 && am4.name.equals("toList")
                                && a5 instanceof VarInsnNode va5 && va5.getOpcode() == Opcodes.ASTORE && va5.var == addSlot) {
                            InsnList repl = new InsnList();
                            repl.add(new FieldInsnNode(Opcodes.GETSTATIC, JDTE_PLUGIN, visField, "L" + LIST + ";"));
                            repl.add(new VarInsnNode(Opcodes.ALOAD, curSlot));
                            repl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, JDT_CACHE, "diffNotIn",
                                    "(L" + LIST + ";L" + LIST + ";)L" + LIST + ";", false));
                            repl.add(new VarInsnNode(Opcodes.ASTORE, hideSlot));
                            repl.add(new VarInsnNode(Opcodes.ALOAD, curSlot));
                            repl.add(new FieldInsnNode(Opcodes.GETSTATIC, JDTE_PLUGIN, visField, "L" + LIST + ";"));
                            repl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, JDT_CACHE, "diffNotIn",
                                    "(L" + LIST + ";L" + LIST + ";)L" + LIST + ";", false));
                            repl.add(new VarInsnNode(Opcodes.ASTORE, addSlot));
                            mn.instructions.insertBefore(fi, repl);
                            nxt = a5.getNext();
                            removeSpan(mn.instructions, fi, a5);
                            found++;
                            edits++;
                        }
                    }
                }
                n = nxt;
            }
            if (found != 1) throw new IllegalStateException("Expected 1 diff block in " + t[0] + ", found " + found);
        }

        if (edits != 4) throw new IllegalStateException("Expected 4 JDTEJeiPlugin edits, got " + edits);
        addMarkerMethod(cn, "oalgo$jeiPluginOptV1");
        return true;
    }

    private static boolean patchRegionChunkIndexLevelData(ClassNode cn) {
        if (findMethod(cn, "oalgo$isEmpty", "()Z") != null) return false;
        MethodNode mn = new MethodNode(0, "oalgo$isEmpty", "()Z", null, null);
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, RCI_LD, "entryByOwner", "L" + MAP + ";"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MAP, "isEmpty", "()Z", true));
        mn.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(mn);
        return true;
    }

    private static boolean patchRegionChunkIndex(ClassNode cn) {
        if (findMethod(cn, "oalgo$isEmpty", "()Z") != null) return false;
        // 1. Add public boolean oalgo$isEmpty()
        MethodNode emptyMn = new MethodNode(Opcodes.ACC_PUBLIC, "oalgo$isEmpty", "()Z", null, null);
        emptyMn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        emptyMn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, RCI, "levels", "L" + MAP + ";"));
        emptyMn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MAP, "isEmpty", "()Z", true));
        emptyMn.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(emptyMn);

        // 2. Clean up empty LevelData on remove(Level, K) -- rewrite body cleanly (avoids colliding with existing frame at return)
        MethodNode rem = findMethod(cn, "remove", "(L" + LEVEL + ";L" + OBJ + ";)V");
        if (rem == null) throw new IllegalStateException("Missing RegionChunkIndex#remove");
        rem.instructions.clear();
        rem.tryCatchBlocks.clear();
        rem.localVariables = null;
        InsnList ri = rem.instructions;
        LabelNode done = new LabelNode();
        ri.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ri.add(new FieldInsnNode(Opcodes.GETFIELD, RCI, "levels", "L" + MAP + ";"));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ri.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MAP, "get", "(L" + OBJ + ";)L" + OBJ + ";", true));
        ri.add(new TypeInsnNode(Opcodes.CHECKCAST, RCI_LD));
        ri.add(new VarInsnNode(Opcodes.ASTORE, 3));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ri.add(new JumpInsnNode(Opcodes.IFNULL, done));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ri.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RCI_LD, "remove", "(L" + OBJ + ";)V", false));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ri.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RCI_LD, "oalgo$isEmpty", "()Z", false));
        ri.add(new JumpInsnNode(Opcodes.IFEQ, done));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ri.add(new FieldInsnNode(Opcodes.GETFIELD, RCI, "levels", "L" + MAP + ";"));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ri.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MAP, "remove", "(L" + OBJ + ";L" + OBJ + ";)Z", true));
        ri.add(new InsnNode(Opcodes.POP));
        ri.add(done);
        ri.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{RCI, LEVEL, OBJ, RCI_LD}, 0, new Object[]{}));
        ri.add(new InsnNode(Opcodes.RETURN));
        return true;
    }

    private static boolean patchEntitySuppressorManager(ClassNode cn) {
        if (findMethod(cn, "oalgo$emptyGuardV1", "()V") != null) return false;
        String[] voidMethods = {"onEntityTick", "onItemPickup", "onEntityJoin", "onMobSpawnPosition"};
        String[] boolMethods = {"shouldSuppressParticle", "shouldSuppressEntityVisual", "shouldSuppressEntityRender", "shouldSuppressBlockEntityRender"};
        int count = 0;

        for (String name : voidMethods) {
            MethodNode mn = findMethod(cn, name, null);
            if (mn == null) throw new IllegalStateException("Missing EntitySuppressorManager#" + name);
            Type[] args = Type.getArgumentTypes(mn.desc);
            Object[] locals = new Object[args.length];
            for (int i = 0; i < args.length; i++) locals[i] = typeToFrame(args[i]);
            LabelNode cont = new LabelNode();
            InsnList pre = new InsnList();
            pre.add(new FieldInsnNode(Opcodes.GETSTATIC, ESM, "INDEX", "L" + RCI + ";"));
            pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RCI, "oalgo$isEmpty", "()Z", false));
            pre.add(new JumpInsnNode(Opcodes.IFEQ, cont));
            pre.add(new InsnNode(Opcodes.RETURN));
            pre.add(cont);
            pre.add(new FrameNode(Opcodes.F_NEW, locals.length, locals, 0, new Object[]{}));
            mn.instructions.insert(pre);
            count++;
        }

        for (String name : boolMethods) {
            MethodNode mn = findMethod(cn, name, null);
            if (mn == null) throw new IllegalStateException("Missing EntitySuppressorManager#" + name);
            Type[] args = Type.getArgumentTypes(mn.desc);
            List<Object> locals = new ArrayList<>();
            for (Type t : args) locals.add(typeToFrame(t));
            LabelNode cont = new LabelNode();
            InsnList pre = new InsnList();
            pre.add(new FieldInsnNode(Opcodes.GETSTATIC, ESM, "INDEX", "L" + RCI + ";"));
            pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RCI, "oalgo$isEmpty", "()Z", false));
            pre.add(new JumpInsnNode(Opcodes.IFEQ, cont));
            pre.add(new InsnNode(Opcodes.ICONST_0));
            pre.add(new InsnNode(Opcodes.IRETURN));
            pre.add(cont);
            pre.add(new FrameNode(Opcodes.F_NEW, locals.size(), locals.toArray(), 0, new Object[]{}));
            mn.instructions.insert(pre);
            count++;
        }

        if (count != 8) throw new IllegalStateException("Expected 8 guards in ESM, got " + count);
        addMarkerMethod(cn, "oalgo$emptyGuardV1");
        return true;
    }

    private static Object typeToFrame(Type t) {
        return switch (t.getSort()) {
            case Type.BOOLEAN, Type.BYTE, Type.CHAR, Type.SHORT, Type.INT -> Opcodes.INTEGER;
            case Type.FLOAT -> Opcodes.FLOAT;
            case Type.LONG -> Opcodes.LONG;
            case Type.DOUBLE -> Opcodes.DOUBLE;
            default -> t.getInternalName();
        };
    }

    private static boolean patchEntityAccelerationManager(ClassNode cn) {
        if (hasField(cn, "oalgo$ACTIVE_COUNT")) return false;
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
                "oalgo$ACTIVE_COUNT", "L" + ATOMIC_INT + ";", null, null));

        // Init in <clinit>
        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        if (clinit == null) throw new IllegalStateException("Missing EAM#<clinit>");
        InsnList ci = new InsnList();
        ci.add(new TypeInsnNode(Opcodes.NEW, ATOMIC_INT));
        ci.add(new InsnNode(Opcodes.DUP));
        ci.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ATOMIC_INT, "<init>", "()V", false));
        ci.add(new FieldInsnNode(Opcodes.PUTSTATIC, EAM, "oalgo$ACTIVE_COUNT", "L" + ATOMIC_INT + ";"));
        clinit.instructions.insert(ci);

        // Fast-path isSuppressingAi()
        MethodNode isSup = findMethod(cn, "isSuppressingAi", "()Z");
        if (isSup == null) throw new IllegalStateException("Missing EAM#isSuppressingAi");
        LabelNode slow = new LabelNode();
        InsnList pre = new InsnList();
        pre.add(new FieldInsnNode(Opcodes.GETSTATIC, EAM, "oalgo$ACTIVE_COUNT", "L" + ATOMIC_INT + ";"));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ATOMIC_INT, "get", "()I", false));
        pre.add(new JumpInsnNode(Opcodes.IFNE, slow));
        pre.add(new InsnNode(Opcodes.ICONST_0));
        pre.add(new InsnNode(Opcodes.IRETURN));
        pre.add(slow);
        pre.add(new FrameNode(Opcodes.F_NEW, 0, new Object[]{}, 0, new Object[]{}));
        isSup.instructions.insert(pre);

        // Increment before try, decrement before both IS_ACCELERATING.set(FALSE) calls in runAcceleratedTicks
        MethodNode run = findMethod(cn, "runAcceleratedTicks", "(Lnet/minecraft/world/entity/Entity;I)V");
        if (run == null) throw new IllegalStateException("Missing EAM#runAcceleratedTicks");
        int sets = 0;
        for (AbstractInsnNode n = run.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && mi.owner.equals("java/lang/ThreadLocal") && mi.name.equals("set")) {
                if (sets == 0) {
                    InsnList inc = new InsnList();
                    inc.add(new FieldInsnNode(Opcodes.GETSTATIC, EAM, "oalgo$ACTIVE_COUNT", "L" + ATOMIC_INT + ";"));
                    inc.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ATOMIC_INT, "incrementAndGet", "()I", false));
                    inc.add(new InsnNode(Opcodes.POP));
                    run.instructions.insert(mi, inc);
                } else {
                    InsnList dec = new InsnList();
                    dec.add(new FieldInsnNode(Opcodes.GETSTATIC, EAM, "oalgo$ACTIVE_COUNT", "L" + ATOMIC_INT + ";"));
                    dec.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ATOMIC_INT, "decrementAndGet", "()I", false));
                    dec.add(new InsnNode(Opcodes.POP));
                    run.instructions.insert(mi, dec);
                }
                sets++;
            }
        }
        if (sets != 3) throw new IllegalStateException("Expected 3 ThreadLocal.set calls in EAM#runAcceleratedTicks, got " + sets);
        return true;
    }

    private static boolean patchUpgradeHelper(ClassNode cn) {
        if (findMethod(cn, "oalgo$syncGuardV1", "()V") != null) return false;
        int edits = 0;

        // 1. syncClickerFluidTank: tank.setCapacity(cap) -> guardSetFluidCapacity(tank, cap)
        MethodNode scft = findMethod(cn, "syncClickerFluidTank", "(L" + BASE_BE + ";)V");
        if (scft == null) throw new IllegalStateException("Missing UpgradeHelper#syncClickerFluidTank");
        for (AbstractInsnNode n = scft.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && mi.owner.equals(JDTE_TANK) && mi.name.equals("setCapacity") && mi.desc.equals("(I)V")) {
                mi.setOpcode(Opcodes.INVOKESTATIC);
                mi.owner = JDT_CACHE;
                mi.name = "guardSetFluidCapacity";
                mi.desc = "(L" + JDTE_TANK + ";I)V";
                edits++;
                break;
            }
        }

        // 2. syncCapacities: guard 3x energy setter block + fluid setter
        MethodNode sc = findMethod(cn, "syncCapacities", "(L" + BASE_BE + ";)V");
        if (sc == null) throw new IllegalStateException("Missing UpgradeHelper#syncCapacities");
        for (AbstractInsnNode n = sc.instructions.getFirst(); n != null; ) {
            AbstractInsnNode nxt = n.getNext();
            // Energy pattern: ALOAD 4; ILOAD 3; jdte$setCapacity; ALOAD 4; ILOAD 3; jdte$setMaxInsert; ALOAD 4; ILOAD 3; jdte$setMaxExtract
            if (n instanceof VarInsnNode v0 && v0.getOpcode() == Opcodes.ALOAD && v0.var == 4) {
                AbstractInsnNode s1 = nextReal(v0);
                AbstractInsnNode s2 = nextReal(s1);
                AbstractInsnNode s3 = nextReal(s2);
                AbstractInsnNode s4 = nextReal(s3);
                AbstractInsnNode s5 = nextReal(s4);
                AbstractInsnNode s6 = nextReal(s5);
                AbstractInsnNode s7 = nextReal(s6);
                AbstractInsnNode s8 = nextReal(s7);
                if (s1 instanceof VarInsnNode v1 && v1.getOpcode() == Opcodes.ILOAD && v1.var == 3
                        && s2 instanceof MethodInsnNode m2 && m2.owner.equals(EN_ACC) && m2.name.equals("jdte$setCapacity")
                        && s5 instanceof MethodInsnNode m5 && m5.owner.equals(EN_ACC) && m5.name.equals("jdte$setMaxInsert")
                        && s8 instanceof MethodInsnNode m8 && m8.owner.equals(EN_ACC) && m8.name.equals("jdte$setMaxExtract")) {
                    InsnList repl = new InsnList();
                    repl.add(new VarInsnNode(Opcodes.ALOAD, 2));
                    repl.add(new VarInsnNode(Opcodes.ALOAD, 4));
                    repl.add(new VarInsnNode(Opcodes.ILOAD, 3));
                    repl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, JDT_CACHE, "guardSyncEnergy",
                            "(L" + MACH_EN + ";L" + EN_ACC + ";I)V", false));
                    sc.instructions.insertBefore(v0, repl);
                    nxt = s8.getNext();
                    removeSpan(sc.instructions, v0, s8);
                    edits++;
                } else if (s1 instanceof VarInsnNode vf1 && vf1.getOpcode() == Opcodes.ILOAD && vf1.var == 3
                        && s2 instanceof MethodInsnNode mf2 && mf2.owner.equals(FL_ACC) && mf2.name.equals("jdte$setCapacity")) {
                    InsnList repl = new InsnList();
                    repl.add(new VarInsnNode(Opcodes.ALOAD, 2));
                    repl.add(new VarInsnNode(Opcodes.ALOAD, 4));
                    repl.add(new VarInsnNode(Opcodes.ILOAD, 3));
                    repl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, JDT_CACHE, "guardSyncFluidHandler",
                            "(L" + FL_HANDLER + ";L" + FL_ACC + ";I)V", false));
                    sc.instructions.insertBefore(v0, repl);
                    nxt = mf2.getNext();
                    removeSpan(sc.instructions, v0, mf2);
                    edits++;
                }
            }
            n = nxt;
        }

        if (edits != 3) throw new IllegalStateException("Expected 3 UpgradeHelper edits, got " + edits);
        addMarkerMethod(cn, "oalgo$syncGuardV1");
        return true;
    }

    private static int rewriteDirectionValues(ClassNode cn, String cacheOwner, String cacheField) {
        int count = 0;
        for (MethodNode mn : cn.methods) {
            if (mn.instructions == null || mn.name.equals("<clinit>")) continue;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                        && mi.owner.equals(DIR) && mi.name.equals("values") && mi.desc.equals("()" + DIR_ARR)) {
                    FieldInsnNode gs = new FieldInsnNode(Opcodes.GETSTATIC, cacheOwner, cacheField, DIR_ARR);
                    mn.instructions.set(mi, gs);
                    n = gs;
                    count++;
                }
            }
        }
        return count;
    }

    // =========================================================================
    // TITANIUM-SUITE (Functional Storage + Industrial Foregoing Souls)
    // =========================================================================

    private static final Map<String, String> MATRIX_FIELDS = new LinkedHashMap<>();
    private static final Map<String, float[]> MATRIX_VALUES = new LinkedHashMap<>();
    private static final Map<String, String> QUAT_FIELDS = new LinkedHashMap<>();
    private static final Map<String, Object[]> QUAT_VALUES = new LinkedHashMap<>();

    private static String internMatrix(float tx, float ty, float tz, float rx, float ry, float rz, float sx, float sy, float sz) {
        String key = floatKey(tx) + "_" + floatKey(ty) + "_" + floatKey(tz)
                + "__" + floatKey(rx) + "_" + floatKey(ry) + "_" + floatKey(rz)
                + "__" + floatKey(sx) + "_" + floatKey(sy) + "_" + floatKey(sz);
        String existing = MATRIX_FIELDS.get(key);
        if (existing != null) return existing;
        String fname = "M_" + MATRIX_FIELDS.size();
        MATRIX_FIELDS.put(key, fname);
        MATRIX_VALUES.put(fname, new float[]{tx, ty, tz, rx, ry, rz, sx, sy, sz});
        return fname;
    }

    private static String internQuat(String axisField, float deg) {
        String key = axisField + "_" + floatKey(deg);
        String existing = QUAT_FIELDS.get(key);
        if (existing != null) return existing;
        String fname = "Q_" + QUAT_FIELDS.size();
        QUAT_FIELDS.put(key, fname);
        QUAT_VALUES.put(fname, new Object[]{axisField, deg});
        return fname;
    }

    private static int rewriteDrawerTransforms(ClassNode cn) {
        int replaced = 0;
        for (MethodNode mn : cn.methods) {
            if (mn.instructions == null || mn.name.equals("<clinit>")) continue;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
                AbstractInsnNode nxt = n.getNext();

                // Match MathUtils.createTransformMatrix(constVec3, constVec3, constScaleOrVec3)
                Object[] v1 = matchConstVec3f(n);
                if (v1 != null) {
                    AbstractInsnNode afterV1 = nextReal((AbstractInsnNode) v1[0]);
                    Object[] v2 = matchConstVec3f(afterV1);
                    if (v2 != null) {
                        AbstractInsnNode afterV2 = nextReal((AbstractInsnNode) v2[0]);
                        Float uniformScale = getFloatConst(afterV2);
                        if (uniformScale != null) {
                            AbstractInsnNode call = nextReal(afterV2);
                            if (call instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                                    && mi.owner.equals(FS_MATH) && mi.name.equals("createTransformMatrix")
                                    && mi.desc.equals("(L" + VEC3F + ";L" + VEC3F + ";F)L" + MAT4 + ";")
                                    && !hasLabelInside(n, mi)) {
                                String mf = internMatrix(
                                        (Float) v1[1], (Float) v1[2], (Float) v1[3],
                                        (Float) v2[1], (Float) v2[2], (Float) v2[3],
                                        uniformScale, uniformScale, uniformScale);
                                mn.instructions.insertBefore(n, new FieldInsnNode(Opcodes.GETSTATIC, FS_CACHE, mf, "L" + MAT4 + ";"));
                                nxt = mi.getNext();
                                removeSpan(mn.instructions, n, mi);
                                replaced++;
                                n = nxt;
                                continue;
                            }
                        } else {
                            Object[] v3 = matchConstVec3f(afterV2);
                            if (v3 != null) {
                                AbstractInsnNode call = nextReal((AbstractInsnNode) v3[0]);
                                if (call instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                                        && mi.owner.equals(FS_MATH) && mi.name.equals("createTransformMatrix")
                                        && mi.desc.equals("(L" + VEC3F + ";L" + VEC3F + ";L" + VEC3F + ";)L" + MAT4 + ";")
                                        && !hasLabelInside(n, mi)) {
                                    String mf = internMatrix(
                                            (Float) v1[1], (Float) v1[2], (Float) v1[3],
                                            (Float) v2[1], (Float) v2[2], (Float) v2[3],
                                            (Float) v3[1], (Float) v3[2], (Float) v3[3]);
                                    mn.instructions.insertBefore(n, new FieldInsnNode(Opcodes.GETSTATIC, FS_CACHE, mf, "L" + MAT4 + ";"));
                                    nxt = mi.getNext();
                                    removeSpan(mn.instructions, n, mi);
                                    replaced++;
                                    n = nxt;
                                    continue;
                                }
                            }
                        }
                    }
                }

                // Match Axis.<field>.rotationDegrees(<const>)
                if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC && fi.owner.equals(AXIS)) {
                    AbstractInsnNode p = nextReal(fi);
                    Float deg = getFloatConst(p);
                    AbstractInsnNode call = nextReal(p);
                    if (deg != null && call instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEINTERFACE
                            && mi.owner.equals(AXIS) && mi.name.equals("rotationDegrees")
                            && mi.desc.equals("(F)L" + QUAT + ";")
                            && !hasLabelInside(fi, mi)) {
                        String qf = internQuat(fi.name, deg);
                        mn.instructions.insertBefore(fi, new FieldInsnNode(Opcodes.GETSTATIC, FS_CACHE, qf, "L" + QUAT + ";"));
                        nxt = mi.getNext();
                        removeSpan(mn.instructions, fi, mi);
                        replaced++;
                        n = nxt;
                        continue;
                    }
                }

                n = nxt;
            }
        }
        return replaced;
    }

    private static int rewriteLightCoords(ClassNode cn) {
        int edits = 0;
        MethodNode mn = findMethod(cn, "extractRenderState", null);
        if (mn == null || mn.desc.contains("Lnet/minecraft/world/level/block/entity/BlockEntity;")) {
            // Find the non-bridge typed extractRenderState
            for (MethodNode cand : cn.methods) {
                if (cand.name.equals("extractRenderState")
                        && !cand.desc.startsWith("(Lnet/minecraft/world/level/block/entity/BlockEntity;")) {
                    mn = cand;
                    break;
                }
            }
        }
        if (mn == null) return 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
            AbstractInsnNode nxt = n.getNext();
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && mi.owner.equals(BLOCKPOS) && mi.name.equals("relative")
                    && mi.desc.equals("(L" + DIR + ";)L" + BLOCKPOS + ";")) {
                AbstractInsnNode after = nextReal(mi);
                if (after instanceof MethodInsnNode lu && lu.getOpcode() == Opcodes.INVOKESTATIC
                        && lu.owner.equals(LIGHT_UTIL) && lu.name.equals("getLightCoords")) {
                    mn.instructions.remove(mi);
                    lu.owner = FS_CACHE;
                    lu.name = "lightCoordsAtFront";
                    lu.desc = "(L" + LEVEL + ";L" + BLOCKPOS + ";L" + DIR + ";)I";
                    nxt = lu.getNext();
                    edits++;
                }
            }
            n = nxt;
        }
        return edits;
    }

    private static int rewriteRenderStackDynamic(ClassNode cn) {
        int edits = 0;
        MethodNode mn = findMethod(cn, "renderStack", null);
        if (mn == null) return 0;

        // 1. Replace `new ItemStackRenderState()` -> `OalgoDrawerRenderCache.borrowItemState()`
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
            AbstractInsnNode nxt = n.getNext();
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && ti.desc.equals(ITEM_STATE)) {
                AbstractInsnNode dup = nextReal(ti);
                AbstractInsnNode ctor = nextReal(dup);
                if (dup != null && dup.getOpcode() == Opcodes.DUP
                        && ctor instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESPECIAL
                        && mi.owner.equals(ITEM_STATE) && mi.name.equals("<init>")) {
                    mn.instructions.insertBefore(ti, new MethodInsnNode(Opcodes.INVOKESTATIC, FS_CACHE, "borrowItemState", "()L" + ITEM_STATE + ";", false));
                    nxt = ctor.getNext();
                    removeSpan(mn.instructions, ti, ctor);
                    edits++;
                    n = nxt;
                    continue;
                }
            }
            // 2. Replace dynamic thickness `createTransformMatrix(0, 0, (0.75, 0.75, fload 11))`
            Object[] v1 = matchConstVec3f(n);
            if (v1 != null && (Float) v1[1] == 0f && (Float) v1[2] == 0f && (Float) v1[3] == 0f) {
                AbstractInsnNode afterV1 = nextReal((AbstractInsnNode) v1[0]);
                Object[] v2 = matchConstVec3f(afterV1);
                if (v2 != null && (Float) v2[1] == 0f && (Float) v2[2] == 0f && (Float) v2[3] == 0f) {
                    AbstractInsnNode nv3 = nextReal((AbstractInsnNode) v2[0]);
                    if (nv3 instanceof TypeInsnNode t3 && t3.getOpcode() == Opcodes.NEW && t3.desc.equals(VEC3F)) {
                        AbstractInsnNode d3 = nextReal(nv3);
                        AbstractInsnNode fx = nextReal(d3);
                        AbstractInsnNode fy = nextReal(fx);
                        AbstractInsnNode fz = nextReal(fy);
                        AbstractInsnNode c3 = nextReal(fz);
                        AbstractInsnNode cm = nextReal(c3);
                        if (d3 != null && d3.getOpcode() == Opcodes.DUP
                                && Float.valueOf(0.75f).equals(getFloatConst(fx))
                                && Float.valueOf(0.75f).equals(getFloatConst(fy))
                                && fz instanceof VarInsnNode lv && lv.getOpcode() == Opcodes.FLOAD
                                && c3 instanceof MethodInsnNode m3 && m3.owner.equals(VEC3F) && m3.name.equals("<init>") && m3.desc.equals("(FFF)V")
                                && cm instanceof MethodInsnNode mm && mm.owner.equals(FS_MATH) && mm.name.equals("createTransformMatrix")
                                && !hasLabelInside(n, mm)) {
                            InsnList repl = new InsnList();
                            repl.add(new VarInsnNode(Opcodes.FLOAD, lv.var));
                            repl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, FS_CACHE, "getBlockThicknessMatrix", "(F)L" + MAT4 + ";", false));
                            mn.instructions.insertBefore(n, repl);
                            nxt = mm.getNext();
                            removeSpan(mn.instructions, n, mm);
                            edits++;
                            n = nxt;
                            continue;
                        }
                    }
                }
            }
            // 3. Replace ChatFormatting.WHITE + getFormatedBigNumber(count) -> Component.literal
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC
                    && fi.owner.equals(CHAT_FMT) && fi.name.equals("WHITE")) {
                AbstractInsnNode s1 = nextReal(fi);
                AbstractInsnNode s2 = nextReal(s1);
                AbstractInsnNode s3 = nextReal(s2);
                AbstractInsnNode s4 = nextReal(s3);
                AbstractInsnNode s5 = nextReal(s4);
                if (s1 instanceof MethodInsnNode m1 && m1.name.equals("valueOf")
                        && s2 instanceof VarInsnNode v2 && v2.getOpcode() == Opcodes.ILOAD
                        && s3 instanceof MethodInsnNode m3 && m3.owner.equals(FS_NUM) && m3.name.equals("getFormatedBigNumber")
                        && s4 instanceof InvokeDynamicInsnNode
                        && s5 instanceof MethodInsnNode m5 && m5.owner.equals(COMP) && m5.name.equals("literal")) {
                    InsnList repl = new InsnList();
                    repl.add(new VarInsnNode(Opcodes.ILOAD, v2.var));
                    repl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, FS_CACHE, "formatItemCount", "(I)L" + COMP + ";", false));
                    mn.instructions.insertBefore(fi, repl);
                    nxt = s5.getNext();
                    removeSpan(mn.instructions, fi, s5);
                    edits++;
                    n = nxt;
                    continue;
                }
            }
            n = nxt;
        }
        return edits;
    }

    private static int rewriteSlotCountReads(ClassNode cn) {
        int edits = 0;
        for (String mname : new String[]{"render2Slot", "render4Slot"}) {
            MethodNode mn = findMethod(cn, mname, null);
            if (mn == null) continue;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
                AbstractInsnNode nxt = n.getNext();
                if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                        && mi.owner.equals(FS_BIG_INV) && mi.name.equals("getStackInSlot")
                        && mi.desc.equals("(I)L" + ITEMSTACK + ";")) {
                    AbstractInsnNode after = nextReal(mi);
                    if (after instanceof MethodInsnNode gc && gc.getOpcode() == Opcodes.INVOKEVIRTUAL
                            && gc.owner.equals(ITEMSTACK) && gc.name.equals("getCount") && gc.desc.equals("()I")) {
                        mi.setOpcode(Opcodes.INVOKESTATIC);
                        mi.owner = FS_CACHE;
                        mi.name = "slotCount";
                        mi.desc = "(L" + FS_BIG_INV + ";I)I";
                        nxt = gc.getNext();
                        mn.instructions.remove(gc);
                        edits++;
                        n = nxt;
                        continue;
                    }
                }
                n = nxt;
            }
        }
        return edits;
    }

    private static int rewriteFluidDrawerRenderStack(ClassNode cn) {
        int edits = 0;
        MethodNode mn = findMethod(cn, "renderFluidStack", null);
        if (mn == null) return 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
            AbstractInsnNode nxt = n.getNext();
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && mi.owner.equals(FS_FLUID_R) && mi.name.equals("decomposeColorF") && mi.desc.equals("(I)[F")) {
                mi.owner = FS_CACHE;
                mi.name = "decomposeColorFast";
                edits++;
            } else if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC
                    && fi.owner.equals(CHAT_FMT) && fi.name.equals("WHITE")) {
                AbstractInsnNode s1 = nextReal(fi);
                AbstractInsnNode s2 = nextReal(s1);
                AbstractInsnNode s3 = nextReal(s2);
                AbstractInsnNode s4 = nextReal(s3);
                AbstractInsnNode s5 = nextReal(s4);
                if (s1 instanceof MethodInsnNode m1 && m1.name.equals("valueOf")
                        && s2 instanceof VarInsnNode v2 && v2.getOpcode() == Opcodes.ILOAD
                        && s3 instanceof MethodInsnNode m3 && m3.owner.equals(FS_NUM) && m3.name.equals("getFormatedFluidBigNumber")
                        && s4 instanceof InvokeDynamicInsnNode
                        && s5 instanceof MethodInsnNode m5 && m5.owner.equals(COMP) && m5.name.equals("literal")) {
                    InsnList repl = new InsnList();
                    repl.add(new VarInsnNode(Opcodes.ILOAD, v2.var));
                    repl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, FS_CACHE, "formatFluidCount", "(I)L" + COMP + ";", false));
                    mn.instructions.insertBefore(fi, repl);
                    nxt = s5.getNext();
                    removeSpan(mn.instructions, fi, s5);
                    edits++;
                    n = nxt;
                    continue;
                }
            }
            n = nxt;
        }
        return edits;
    }

    private static boolean patchMathUtils(ClassNode cn) {
        if (findMethod(cn, "oalgo$mathOptV1", "()V") != null) return false;
        MethodNode mn = findMethod(cn, "createTransformMatrix", "(L" + VEC3F + ";L" + VEC3F + ";F)L" + MAT4 + ";");
        if (mn == null) throw new IllegalStateException("Missing MathUtils#createTransformMatrix(v,v,f)");
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        InsnList il = mn.instructions;
        double rad = 0.017453292519943295d;
        // Quaternionf q = new Quaternionf().rotationXYZ(rot.x*rad, rot.y*rad, rot.z*rad)
        il.add(new TypeInsnNode(Opcodes.NEW, QUAT));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, QUAT, "<init>", "()V", false));
        for (String f : new String[]{"x", "y", "z"}) {
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, VEC3F, f, "F"));
            il.add(new InsnNode(Opcodes.F2D));
            il.add(new LdcInsnNode(rad));
            il.add(new InsnNode(Opcodes.DMUL));
            il.add(new InsnNode(Opcodes.D2F));
        }
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, QUAT, "rotationXYZ", "(FFF)L" + QUAT + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        // return new Matrix4f().translation(pos).scale(scale).rotate(q)  (zero new Vector3f(scale)!)
        il.add(new TypeInsnNode(Opcodes.NEW, MAT4));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, MAT4, "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MAT4, "translation", "(L" + VEC3FC + ";)L" + MAT4 + ";", false));
        il.add(new VarInsnNode(Opcodes.FLOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MAT4, "scale", "(F)L" + MAT4 + ";", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MAT4, "rotate", "(L" + QUATC + ";)L" + MAT4 + ";", false));
        il.add(new InsnNode(Opcodes.ARETURN));
        addMarkerMethod(cn, "oalgo$mathOptV1");
        return true;
    }

    private static byte[] buildDrawerRenderCache() {
        ClassNode cn = new ClassNode();
        cn.version = Opcodes.V21;
        cn.access = Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL | Opcodes.ACC_SUPER;
        cn.name = FS_CACHE;
        cn.superName = OBJ;

        for (String mf : MATRIX_VALUES.keySet()) {
            cn.fields.add(new FieldNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL, mf, "L" + MAT4 + ";", null, null));
        }
        for (String qf : QUAT_VALUES.keySet()) {
            cn.fields.add(new FieldNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL, qf, "L" + QUAT + ";", null, null));
        }
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "lastThickness", "F", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "thicknessMat", "L" + MAT4 + ";", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL, "SCRATCH_POS", "L" + MUT_POS + ";", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL, "SCRATCH_RGBA", "[F", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL, "SCRATCH_ITEM_STATE", "L" + ITEM_STATE + ";", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL, "ITEM_KEYS", "[I", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL, "ITEM_COMPS", "[L" + COMP + ";", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL, "FLUID_KEYS", "[I", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL, "FLUID_COMPS", "[L" + COMP + ";", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL, "WHITE_PREFIX", "L" + STR + ";", null, null));

        emitPrivateInit(cn);

        // <clinit>
        MethodNode clinit = new MethodNode(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
        InsnList ci = clinit.instructions;
        for (Map.Entry<String, float[]> e : MATRIX_VALUES.entrySet()) {
            float[] v = e.getValue();
            ci.add(new TypeInsnNode(Opcodes.NEW, VEC3F));
            ci.add(new InsnNode(Opcodes.DUP));
            pushFloat(ci, v[0]); pushFloat(ci, v[1]); pushFloat(ci, v[2]);
            ci.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, VEC3F, "<init>", "(FFF)V", false));
            ci.add(new TypeInsnNode(Opcodes.NEW, VEC3F));
            ci.add(new InsnNode(Opcodes.DUP));
            pushFloat(ci, v[3]); pushFloat(ci, v[4]); pushFloat(ci, v[5]);
            ci.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, VEC3F, "<init>", "(FFF)V", false));
            ci.add(new TypeInsnNode(Opcodes.NEW, VEC3F));
            ci.add(new InsnNode(Opcodes.DUP));
            pushFloat(ci, v[6]); pushFloat(ci, v[7]); pushFloat(ci, v[8]);
            ci.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, VEC3F, "<init>", "(FFF)V", false));
            ci.add(new MethodInsnNode(Opcodes.INVOKESTATIC, FS_MATH, "createTransformMatrix",
                    "(L" + VEC3F + ";L" + VEC3F + ";L" + VEC3F + ";)L" + MAT4 + ";", false));
            ci.add(new FieldInsnNode(Opcodes.PUTSTATIC, FS_CACHE, e.getKey(), "L" + MAT4 + ";"));
        }
        for (Map.Entry<String, Object[]> e : QUAT_VALUES.entrySet()) {
            ci.add(new FieldInsnNode(Opcodes.GETSTATIC, AXIS, (String) e.getValue()[0], "L" + AXIS + ";"));
            pushFloat(ci, (Float) e.getValue()[1]);
            ci.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, AXIS, "rotationDegrees", "(F)L" + QUAT + ";", true));
            ci.add(new FieldInsnNode(Opcodes.PUTSTATIC, FS_CACHE, e.getKey(), "L" + QUAT + ";"));
        }
        ci.add(new LdcInsnNode(Float.NaN));
        ci.add(new FieldInsnNode(Opcodes.PUTSTATIC, FS_CACHE, "lastThickness", "F"));
        ci.add(new TypeInsnNode(Opcodes.NEW, MUT_POS));
        ci.add(new InsnNode(Opcodes.DUP));
        ci.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, MUT_POS, "<init>", "()V", false));
        ci.add(new FieldInsnNode(Opcodes.PUTSTATIC, FS_CACHE, "SCRATCH_POS", "L" + MUT_POS + ";"));
        ci.add(new InsnNode(Opcodes.ICONST_4));
        ci.add(new IntInsnNode(Opcodes.NEWARRAY, Opcodes.T_FLOAT));
        ci.add(new FieldInsnNode(Opcodes.PUTSTATIC, FS_CACHE, "SCRATCH_RGBA", "[F"));
        ci.add(new TypeInsnNode(Opcodes.NEW, ITEM_STATE));
        ci.add(new InsnNode(Opcodes.DUP));
        ci.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ITEM_STATE, "<init>", "()V", false));
        ci.add(new FieldInsnNode(Opcodes.PUTSTATIC, FS_CACHE, "SCRATCH_ITEM_STATE", "L" + ITEM_STATE + ";"));
        for (String kf : new String[]{"ITEM_KEYS", "FLUID_KEYS"}) {
            ci.add(new IntInsnNode(Opcodes.SIPUSH, 256));
            ci.add(new IntInsnNode(Opcodes.NEWARRAY, Opcodes.T_INT));
            ci.add(new FieldInsnNode(Opcodes.PUTSTATIC, FS_CACHE, kf, "[I"));
        }
        for (String cf : new String[]{"ITEM_COMPS", "FLUID_COMPS"}) {
            ci.add(new IntInsnNode(Opcodes.SIPUSH, 256));
            ci.add(new TypeInsnNode(Opcodes.ANEWARRAY, COMP));
            ci.add(new FieldInsnNode(Opcodes.PUTSTATIC, FS_CACHE, cf, "[L" + COMP + ";"));
        }
        ci.add(new FieldInsnNode(Opcodes.GETSTATIC, CHAT_FMT, "WHITE", "L" + CHAT_FMT + ";"));
        ci.add(new MethodInsnNode(Opcodes.INVOKESTATIC, STR, "valueOf", "(L" + OBJ + ";)L" + STR + ";", false));
        ci.add(new FieldInsnNode(Opcodes.PUTSTATIC, FS_CACHE, "WHITE_PREFIX", "L" + STR + ";"));
        ci.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(clinit);

        // getBlockThicknessMatrix(float t)
        {
            MethodNode mn = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
                    "getBlockThicknessMatrix", "(F)L" + MAT4 + ";", null, null);
            InsnList il = mn.instructions;
            LabelNode miss = new LabelNode();
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, FS_CACHE, "thicknessMat", "L" + MAT4 + ";"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNULL, miss));
            il.add(new VarInsnNode(Opcodes.FLOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, FS_CACHE, "lastThickness", "F"));
            il.add(new InsnNode(Opcodes.FCMPL));
            il.add(new JumpInsnNode(Opcodes.IFNE, miss));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(miss);
            il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{Opcodes.FLOAT, MAT4}, 0, new Object[]{}));
            il.add(new TypeInsnNode(Opcodes.NEW, MAT4));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, MAT4, "<init>", "()V", false));
            pushFloat(il, 0.75f);
            pushFloat(il, 0.75f);
            il.add(new VarInsnNode(Opcodes.FLOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MAT4, "scale", "(FFF)L" + MAT4 + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new VarInsnNode(Opcodes.FLOAD, 0));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, FS_CACHE, "lastThickness", "F"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, FS_CACHE, "thicknessMat", "L" + MAT4 + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(mn);
        }

        // lightCoordsAtFront(Level, BlockPos, Direction)
        {
            MethodNode mn = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
                    "lightCoordsAtFront", "(L" + LEVEL + ";L" + BLOCKPOS + ";L" + DIR + ";)I", null, null);
            InsnList il = mn.instructions;
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, FS_CACHE, "SCRATCH_POS", "L" + MUT_POS + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MUT_POS, "setWithOffset", "(L" + VEC3I + ";L" + DIR + ";)L" + MUT_POS + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, LIGHT_UTIL, "getLightCoords", "(L" + LIGHT_GETTER + ";L" + BLOCKPOS + ";)I", false));
            il.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(mn);
        }

        // borrowItemState()
        {
            MethodNode mn = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
                    "borrowItemState", "()L" + ITEM_STATE + ";", null, null);
            InsnList il = mn.instructions;
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, FS_CACHE, "SCRATCH_ITEM_STATE", "L" + ITEM_STATE + ";"));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STATE, "clear", "()V", false));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(mn);
        }

        // slotCount(BigInventoryHandler, int)
        {
            MethodNode mn = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
                    "slotCount", "(L" + FS_BIG_INV + ";I)I", null, null);
            InsnList il = mn.instructions;
            LabelNode notCreative = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FS_BIG_INV, "isCreative", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, notCreative));
            il.add(new LdcInsnNode(Integer.MAX_VALUE));
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(notCreative);
            il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{FS_BIG_INV, Opcodes.INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FS_BIG_INV, "getStoredStacks", "()L" + LIST + ";", false));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "get", "(I)L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, FS_BIG_STACK));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FS_BIG_STACK, "getAmount", "()I", false));
            il.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(mn);
        }

        // decomposeColorFast(int argb)
        {
            MethodNode mn = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "decomposeColorFast", "(I)[F", null, null);
            InsnList il = mn.instructions;
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, FS_CACHE, "SCRATCH_RGBA", "[F"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            int[] shifts = {24, 16, 8, 0};
            for (int i = 0; i < 4; i++) {
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                pushInt(il, i);
                il.add(new VarInsnNode(Opcodes.ILOAD, 0));
                if (shifts[i] > 0) {
                    pushInt(il, shifts[i]);
                    il.add(new InsnNode(Opcodes.ISHR));
                }
                pushInt(il, 255);
                il.add(new InsnNode(Opcodes.IAND));
                il.add(new InsnNode(Opcodes.I2F));
                il.add(new LdcInsnNode(255.0f));
                il.add(new InsnNode(Opcodes.FDIV));
                il.add(new InsnNode(Opcodes.FASTORE));
            }
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(mn);
        }

        // formatItemCount / formatFluidCount (256-slot direct-mapped cache)
        emitFormatCache(cn, "formatItemCount", "ITEM_KEYS", "ITEM_COMPS", "getFormatedBigNumber");
        emitFormatCache(cn, "formatFluidCount", "FLUID_KEYS", "FLUID_COMPS", "getFormatedFluidBigNumber");

        patchDrawerRenderCacheV2(cn);
        return writeAndVerify(cn);
    }

    private static boolean patchDrawerRenderCacheV2(ClassNode cn) {
        if (findMethod(cn, "oalgo$cullOptV2", "()V") != null) return false;
        cn.fields.add(new FieldNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "skipText", "Z", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
                "SHADOW_CHECK", "L" + METHOD_HANDLE + ";", null, null));

        // Append SHADOW_CHECK = initShadowCheck() right before RETURN in <clinit>
        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        if (clinit == null) throw new IllegalStateException("Missing OalgoDrawerRenderCache#<clinit>");
        for (AbstractInsnNode n = clinit.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.RETURN) {
                InsnList init = new InsnList();
                init.add(new MethodInsnNode(Opcodes.INVOKESTATIC, FS_CACHE, "initShadowCheck", "()L" + METHOD_HANDLE + ";", false));
                init.add(new FieldInsnNode(Opcodes.PUTSTATIC, FS_CACHE, "SHADOW_CHECK", "L" + METHOD_HANDLE + ";"));
                clinit.instructions.insertBefore(n, init);
                break;
            }
        }

        // private static MethodHandle initShadowCheck() (zero hard Iris dep)
        {
            MethodNode mn = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                    "initShadowCheck", "()L" + METHOD_HANDLE + ";", null, null);
            InsnList il = mn.instructions;
            LabelNode tryStart = new LabelNode();
            LabelNode tryEnd = new LabelNode();
            LabelNode catchStart = new LabelNode();
            mn.tryCatchBlocks.add(new TryCatchBlockNode(tryStart, tryEnd, catchStart, "java/lang/Throwable"));
            il.add(tryStart);
            il.add(new LdcInsnNode(IRIS_SHADOW_STATE));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new LdcInsnNode(Type.getObjectType(FS_CACHE)));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getClassLoader", "()Ljava/lang/ClassLoader;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Class", "forName",
                    "(L" + STR + ";ZLjava/lang/ClassLoader;)Ljava/lang/Class;", false));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, METHOD_HANDLES, "publicLookup", "()L" + MH_LOOKUP + ";", false));
            il.add(new InsnNode(Opcodes.SWAP));
            il.add(new LdcInsnNode("areShadowsCurrentlyBeingRendered"));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, "java/lang/Boolean", "TYPE", "Ljava/lang/Class;"));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, METHOD_TYPE, "methodType",
                    "(Ljava/lang/Class;)L" + METHOD_TYPE + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MH_LOOKUP, "findStatic",
                    "(Ljava/lang/Class;L" + STR + ";L" + METHOD_TYPE + ";)L" + METHOD_HANDLE + ";", false));
            il.add(new InsnNode(Opcodes.SWAP));
            il.add(new InsnNode(Opcodes.POP));
            il.add(tryEnd);
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(catchStart);
            il.add(new FrameNode(Opcodes.F_NEW, 0, new Object[]{}, 1, new Object[]{"java/lang/Throwable"}));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(mn);
        }

        // private static boolean isShadowPass()
        {
            MethodNode mn = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                    "isShadowPass", "()Z", null, null);
            InsnList il = mn.instructions;
            LabelNode haveMh = new LabelNode();
            LabelNode tryStart = new LabelNode();
            LabelNode tryEnd = new LabelNode();
            LabelNode catchStart = new LabelNode();
            mn.tryCatchBlocks.add(new TryCatchBlockNode(tryStart, tryEnd, catchStart, "java/lang/Throwable"));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, FS_CACHE, "SHADOW_CHECK", "L" + METHOD_HANDLE + ";"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, haveMh));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(haveMh);
            il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{METHOD_HANDLE}, 0, new Object[]{}));
            il.add(tryStart);
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, METHOD_HANDLE, "invokeExact", "()Z", false));
            il.add(tryEnd);
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(catchStart);
            il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{METHOD_HANDLE}, 1, new Object[]{"java/lang/Throwable"}));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(mn);
        }

        // public static boolean shouldCullAndUpdateText(ControllableDrawerTile tile, CameraRenderState cam)
        // Returns true if Iris shadow pass is active OR drawer faces strictly away (dot < -0.5).
        // Updates skipText = (distSqr > 256.0) for DrawerRenderer#renderText (16-block cull).
        {
            MethodNode mn = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
                    "shouldCullAndUpdateText", "(L" + FS_DRAWER_TILE + ";L" + CAM_STATE + ";)Z", null, null);
            InsnList il = mn.instructions;
            LabelNode notShadow = new LabelNode();
            LabelNode camOk = new LabelNode();
            LabelNode cpOk = new LabelNode();
            LabelNode bpOk = new LabelNode();
            LabelNode noCull = new LabelNode();
            LabelNode notFar = new LabelNode();

            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, FS_CACHE, "skipText", "Z"));

            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, FS_CACHE, "isShadowPass", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, notShadow));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.IRETURN));

            il.add(notShadow);
            il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{FS_DRAWER_TILE, CAM_STATE}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, camOk));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));

            il.add(camOk);
            il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{FS_DRAWER_TILE, CAM_STATE}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, CAM_STATE, "pos", "L" + VEC3 + ";"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, cpOk));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));

            il.add(cpOk);
            il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{FS_DRAWER_TILE, CAM_STATE, VEC3}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FS_DRAWER_TILE, "getBlockPos", "()L" + BLOCKPOS + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, bpOk));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));

            il.add(bpOk);
            il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{FS_DRAWER_TILE, CAM_STATE, VEC3, BLOCKPOS}, 0, new Object[]{}));
            // dx = cp.x - (bp.getX() + 0.5)
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, VEC3, "x", "D"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCKPOS, "getX", "()I", false));
            il.add(new InsnNode(Opcodes.I2D));
            il.add(new LdcInsnNode(0.5d));
            il.add(new InsnNode(Opcodes.DADD));
            il.add(new InsnNode(Opcodes.DSUB));
            il.add(new VarInsnNode(Opcodes.DSTORE, 4));
            // dy = cp.y - (bp.getY() + 0.5)
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, VEC3, "y", "D"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCKPOS, "getY", "()I", false));
            il.add(new InsnNode(Opcodes.I2D));
            il.add(new LdcInsnNode(0.5d));
            il.add(new InsnNode(Opcodes.DADD));
            il.add(new InsnNode(Opcodes.DSUB));
            il.add(new VarInsnNode(Opcodes.DSTORE, 6));
            // dz = cp.z - (bp.getZ() + 0.5)
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, VEC3, "z", "D"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCKPOS, "getZ", "()I", false));
            il.add(new InsnNode(Opcodes.I2D));
            il.add(new LdcInsnNode(0.5d));
            il.add(new InsnNode(Opcodes.DADD));
            il.add(new InsnNode(Opcodes.DSUB));
            il.add(new VarInsnNode(Opcodes.DSTORE, 8));

            // Backface cull: dot = dx*sx + dy*sy + dz*sz < -0.5
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FS_DRAWER_TILE, "getFacingDirection", "()L" + DIR + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 10));
            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new JumpInsnNode(Opcodes.IFNULL, noCull));
            il.add(new VarInsnNode(Opcodes.DLOAD, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DIR, "getStepX", "()I", false));
            il.add(new InsnNode(Opcodes.I2D));
            il.add(new InsnNode(Opcodes.DMUL));
            il.add(new VarInsnNode(Opcodes.DLOAD, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DIR, "getStepY", "()I", false));
            il.add(new InsnNode(Opcodes.I2D));
            il.add(new InsnNode(Opcodes.DMUL));
            il.add(new InsnNode(Opcodes.DADD));
            il.add(new VarInsnNode(Opcodes.DLOAD, 8));
            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DIR, "getStepZ", "()I", false));
            il.add(new InsnNode(Opcodes.I2D));
            il.add(new InsnNode(Opcodes.DMUL));
            il.add(new InsnNode(Opcodes.DADD));
            il.add(new LdcInsnNode(-0.5d));
            il.add(new InsnNode(Opcodes.DCMPG));
            il.add(new JumpInsnNode(Opcodes.IFGE, noCull));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.IRETURN));

            il.add(noCull);
            il.add(new FrameNode(Opcodes.F_NEW, 8,
                    new Object[]{FS_DRAWER_TILE, CAM_STATE, VEC3, BLOCKPOS, Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE, DIR},
                    0, new Object[]{}));
            // if (dx*dx + dy*dy + dz*dz > 256.0) skipText = true;
            il.add(new VarInsnNode(Opcodes.DLOAD, 4));
            il.add(new VarInsnNode(Opcodes.DLOAD, 4));
            il.add(new InsnNode(Opcodes.DMUL));
            il.add(new VarInsnNode(Opcodes.DLOAD, 6));
            il.add(new VarInsnNode(Opcodes.DLOAD, 6));
            il.add(new InsnNode(Opcodes.DMUL));
            il.add(new InsnNode(Opcodes.DADD));
            il.add(new VarInsnNode(Opcodes.DLOAD, 8));
            il.add(new VarInsnNode(Opcodes.DLOAD, 8));
            il.add(new InsnNode(Opcodes.DMUL));
            il.add(new InsnNode(Opcodes.DADD));
            il.add(new LdcInsnNode(256.0d));
            il.add(new InsnNode(Opcodes.DCMPL));
            il.add(new JumpInsnNode(Opcodes.IFLE, notFar));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, FS_CACHE, "skipText", "Z"));

            il.add(notFar);
            il.add(new FrameNode(Opcodes.F_NEW, 8,
                    new Object[]{FS_DRAWER_TILE, CAM_STATE, VEC3, BLOCKPOS, Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE, DIR},
                    0, new Object[]{}));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(mn);
        }

        addMarkerMethod(cn, "oalgo$cullOptV2");
        return true;
    }

    private static boolean patchDrawerSubmitCullV2(ClassNode cn, String selfCls, String stateCls, String tileCls) {
        if (findMethod(cn, "oalgo$renderOptV2", "()V") != null) return false;
        String desc = "(L" + stateCls + ";L" + POSE_STACK + ";L" + SUBMIT_NODE + ";L" + CAM_STATE + ";)V";
        MethodNode mn = findMethod(cn, "submit", desc);
        if (mn == null) throw new IllegalStateException("Missing submit in " + selfCls);

        AbstractInsnNode pushPos = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && mi.owner.equals(POSE_STACK) && mi.name.equals("pushPose") && mi.desc.equals("()V")) {
                pushPos = n;
                break;
            }
        }
        if (pushPos == null) throw new IllegalStateException("Missing pushPose in " + selfCls + "#submit");
        AbstractInsnNode aload2 = prevReal(pushPos);
        if (!(aload2 instanceof VarInsnNode v2 && v2.getOpcode() == Opcodes.ALOAD && v2.var == 2)) {
            throw new IllegalStateException("Unexpected instruction before pushPose in " + selfCls + "#submit");
        }

        LabelNode keep = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 5));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 4));
        guard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, FS_CACHE, "shouldCullAndUpdateText",
                "(L" + FS_DRAWER_TILE + ";L" + CAM_STATE + ";)Z", false));
        guard.add(new JumpInsnNode(Opcodes.IFEQ, keep));
        guard.add(new InsnNode(Opcodes.RETURN));
        guard.add(keep);
        guard.add(new FrameNode(Opcodes.F_NEW, 6,
                new Object[]{selfCls, stateCls, POSE_STACK, SUBMIT_NODE, CAM_STATE, tileCls}, 0, new Object[]{}));
        mn.instructions.insertBefore(aload2, guard);

        int resets = 0;
        for (AbstractInsnNode n = pushPos.getNext(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.RETURN) {
                InsnList clr = new InsnList();
                clr.add(new InsnNode(Opcodes.ICONST_0));
                clr.add(new FieldInsnNode(Opcodes.PUTSTATIC, FS_CACHE, "skipText", "Z"));
                mn.instructions.insertBefore(n, clr);
                resets++;
            }
        }
        if (resets < 1) throw new IllegalStateException("Missing post-pushPose RETURN in " + selfCls + "#submit");
        addMarkerMethod(cn, "oalgo$renderOptV2");
        return true;
    }

    private static boolean patchDrawerTextCullV2(ClassNode cn) {
        if (findMethod(cn, "oalgo$renderOptV2", "()V") != null) return false;
        String desc = "(L" + POSE_STACK + ";L" + SUBMIT_NODE + ";IL" + COMP + ";L" + DIR + ";F)V";
        MethodNode mn = findMethod(cn, "renderText", desc);
        if (mn == null) throw new IllegalStateException("Missing DrawerRenderer#renderText");
        LabelNode keep = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new FieldInsnNode(Opcodes.GETSTATIC, FS_CACHE, "skipText", "Z"));
        guard.add(new JumpInsnNode(Opcodes.IFEQ, keep));
        guard.add(new InsnNode(Opcodes.RETURN));
        guard.add(keep);
        guard.add(new FrameNode(Opcodes.F_NEW, 6,
                new Object[]{POSE_STACK, SUBMIT_NODE, Opcodes.INTEGER, COMP, DIR, Opcodes.FLOAT}, 0, new Object[]{}));
        mn.instructions.insertBefore(mn.instructions.getFirst(), guard);
        addMarkerMethod(cn, "oalgo$renderOptV2");
        return true;
    }

    private static void emitFormatCache(ClassNode cn, String name, String keysF, String compsF, String numMethod) {
        MethodNode mn = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, name, "(I)L" + COMP + ";", null, null);
        InsnList il = mn.instructions;
        LabelNode miss = new LabelNode();
        // idx = (count ^ (count >>> 8)) & 255
        il.add(new VarInsnNode(Opcodes.ILOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 0));
        pushInt(il, 8);
        il.add(new InsnNode(Opcodes.IUSHR));
        il.add(new InsnNode(Opcodes.IXOR));
        pushInt(il, 255);
        il.add(new InsnNode(Opcodes.IAND));
        il.add(new VarInsnNode(Opcodes.ISTORE, 1));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, FS_CACHE, compsF, "[L" + COMP + ";"));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new InsnNode(Opcodes.AALOAD));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, miss));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, FS_CACHE, keysF, "[I"));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new InsnNode(Opcodes.IALOAD));
        il.add(new VarInsnNode(Opcodes.ILOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, miss));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(miss);
        il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{Opcodes.INTEGER, Opcodes.INTEGER, COMP}, 0, new Object[]{}));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, FS_CACHE, "WHITE_PREFIX", "L" + STR + ";"));
        il.add(new VarInsnNode(Opcodes.ILOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, FS_NUM, numMethod, "(I)L" + STR + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STR, "concat", "(L" + STR + ";)L" + STR + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, COMP, "literal", "(L" + STR + ";)L" + MUT_COMP + ";", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, FS_CACHE, keysF, "[I"));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new VarInsnNode(Opcodes.ILOAD, 0));
        il.add(new InsnNode(Opcodes.IASTORE));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, FS_CACHE, compsF, "[L" + COMP + ";"));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.AASTORE));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(mn);
    }

    private static byte[] buildConnectedDrawersHelper() {
        ClassNode cn = new ClassNode();
        cn.version = Opcodes.V21;
        cn.access = Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL | Opcodes.ACC_SUPER;
        cn.name = FS_CD_HELPER;
        cn.superName = OBJ;
        emitPrivateInit(cn);

        // public static void sortByPriorityAndDist(Level level, List<Long> list, BlockPos origin)
        // Precomputes priority + distSqr once per drawer, selection/insertion-free Arrays.sort on Integer[] indices
        MethodNode mn = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
                "sortByPriorityAndDist", "(L" + LEVEL + ";L" + LIST + ";L" + BLOCKPOS + ";)V", null, null);
        InsnList il = mn.instructions;
        LabelNode go = new LabelNode();
        LabelNode fillLoop = new LabelNode();
        LabelNode noBe = new LabelNode();
        LabelNode fillNext = new LabelNode();
        LabelNode fillEnd = new LabelNode();
        LabelNode sortOuter = new LabelNode();
        LabelNode sortInner = new LabelNode();
        LabelNode swap = new LabelNode();
        LabelNode sortInnerNext = new LabelNode();
        LabelNode sortInnerEnd = new LabelNode();
        LabelNode writeBack = new LabelNode();
        LabelNode writeEnd = new LabelNode();

        // Wait: use compact arrays + TimSort? For N drawers (typically <= 200), shell-sort (O(N^1.3))
        // avoids allocating Comparator objects and keeps zero inner classes!
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "size", "()I", true));
        il.add(new VarInsnNode(Opcodes.ISTORE, 3)); // n
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, go));
        il.add(new InsnNode(Opcodes.RETURN));

        il.add(go);
        il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{LEVEL, LIST, BLOCKPOS, Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new IntInsnNode(Opcodes.NEWARRAY, Opcodes.T_LONG));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4)); // posArr
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new IntInsnNode(Opcodes.NEWARRAY, Opcodes.T_INT));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5)); // prioArr
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new IntInsnNode(Opcodes.NEWARRAY, Opcodes.T_DOUBLE));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6)); // distArr
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 7)); // i

        il.add(fillLoop);
        il.add(new FrameNode(Opcodes.F_NEW, 8, new Object[]{LEVEL, LIST, BLOCKPOS, Opcodes.INTEGER, "[J", "[I", "[D", Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, fillEnd));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "get", "(I)L" + OBJ + ";", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Long"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Long", "longValue", "()J", false));
        il.add(new VarInsnNode(Opcodes.LSTORE, 8)); // pLong
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new VarInsnNode(Opcodes.LLOAD, 8));
        il.add(new InsnNode(Opcodes.LASTORE));
        il.add(new VarInsnNode(Opcodes.LLOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, BLOCKPOS, "of", "(J)L" + BLOCKPOS + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 10)); // bp
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCKPOS, "distSqr", "(L" + VEC3I + ";)D", false));
        il.add(new InsnNode(Opcodes.DASTORE));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 11)); // prio
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNULL, noBe));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "getBlockEntity", "(L" + BLOCKPOS + ";)L" + BE + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 12));
        il.add(new VarInsnNode(Opcodes.ALOAD, 12));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, FS_DRAWER_TILE));
        il.add(new JumpInsnNode(Opcodes.IFEQ, noBe));
        il.add(new VarInsnNode(Opcodes.ALOAD, 12));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, FS_DRAWER_TILE));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FS_DRAWER_TILE, "getPriority", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 11));
        il.add(noBe);
        il.add(new FrameNode(Opcodes.F_NEW, 11, new Object[]{LEVEL, LIST, BLOCKPOS, Opcodes.INTEGER, "[J", "[I", "[D", Opcodes.INTEGER, Opcodes.LONG, BLOCKPOS, Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new VarInsnNode(Opcodes.ILOAD, 11));
        il.add(new InsnNode(Opcodes.IASTORE));
        il.add(fillNext);
        il.add(new IincInsnNode(7, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, fillLoop));

        // Shell sort: for (gap = n/2; gap > 0; gap /= 2)
        // Order: priority DESC, then distSqr ASC (matches Comparator.comparingInt(getPriority).reversed().thenComparingDouble(distSqr))
        il.add(fillEnd);
        il.add(new FrameNode(Opcodes.F_NEW, 8, new Object[]{LEVEL, LIST, BLOCKPOS, Opcodes.INTEGER, "[J", "[I", "[D", Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new InsnNode(Opcodes.ICONST_2));
        il.add(new InsnNode(Opcodes.IDIV));
        il.add(new VarInsnNode(Opcodes.ISTORE, 7)); // gap

        il.add(sortOuter);
        il.add(new FrameNode(Opcodes.F_NEW, 8, new Object[]{LEVEL, LIST, BLOCKPOS, Opcodes.INTEGER, "[J", "[I", "[D", Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new JumpInsnNode(Opcodes.IFLE, writeBack));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new VarInsnNode(Opcodes.ISTORE, 8)); // i

        il.add(sortInner);
        il.add(new FrameNode(Opcodes.F_NEW, 9, new Object[]{LEVEL, LIST, BLOCKPOS, Opcodes.INTEGER, "[J", "[I", "[D", Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 8));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, sortInnerEnd));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 8));
        il.add(new InsnNode(Opcodes.LALOAD));
        il.add(new VarInsnNode(Opcodes.LSTORE, 9)); // kp (slots 9,10)
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ILOAD, 8));
        il.add(new InsnNode(Opcodes.IALOAD));
        il.add(new VarInsnNode(Opcodes.ISTORE, 11)); // kpr
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ILOAD, 8));
        il.add(new InsnNode(Opcodes.DALOAD));
        il.add(new VarInsnNode(Opcodes.DSTORE, 12)); // kd (slots 12,13)
        il.add(new VarInsnNode(Opcodes.ILOAD, 8));
        il.add(new VarInsnNode(Opcodes.ISTORE, 14)); // j

        LabelNode shiftLoop = new LabelNode();
        LabelNode shiftDone = new LabelNode();
        LabelNode doShift = new LabelNode();
        il.add(shiftLoop);
        il.add(new FrameNode(Opcodes.F_NEW, 13,
                new Object[]{LEVEL, LIST, BLOCKPOS, Opcodes.INTEGER, "[J", "[I", "[D", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.LONG, Opcodes.INTEGER, Opcodes.DOUBLE, Opcodes.INTEGER},
                0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 14));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPLT, shiftDone));
        // Compare prev = j - gap vs key: shift if prev.prio < kpr || (prev.prio == kpr && prev.dist > kd)
        il.add(new VarInsnNode(Opcodes.ILOAD, 14));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new VarInsnNode(Opcodes.ISTORE, 15)); // prev
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ILOAD, 15));
        il.add(new InsnNode(Opcodes.IALOAD));
        il.add(new VarInsnNode(Opcodes.ILOAD, 11));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPLT, doShift));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ILOAD, 15));
        il.add(new InsnNode(Opcodes.IALOAD));
        il.add(new VarInsnNode(Opcodes.ILOAD, 11));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, shiftDone));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ILOAD, 15));
        il.add(new InsnNode(Opcodes.DALOAD));
        il.add(new VarInsnNode(Opcodes.DLOAD, 12));
        il.add(new InsnNode(Opcodes.DCMPG));
        il.add(new JumpInsnNode(Opcodes.IFLE, shiftDone));

        il.add(doShift);
        il.add(new FrameNode(Opcodes.F_NEW, 14,
                new Object[]{LEVEL, LIST, BLOCKPOS, Opcodes.INTEGER, "[J", "[I", "[D", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.LONG, Opcodes.INTEGER, Opcodes.DOUBLE, Opcodes.INTEGER, Opcodes.INTEGER},
                0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 14));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 15));
        il.add(new InsnNode(Opcodes.LALOAD));
        il.add(new InsnNode(Opcodes.LASTORE));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ILOAD, 14));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ILOAD, 15));
        il.add(new InsnNode(Opcodes.IALOAD));
        il.add(new InsnNode(Opcodes.IASTORE));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ILOAD, 14));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ILOAD, 15));
        il.add(new InsnNode(Opcodes.DALOAD));
        il.add(new InsnNode(Opcodes.DASTORE));
        il.add(new VarInsnNode(Opcodes.ILOAD, 15));
        il.add(new VarInsnNode(Opcodes.ISTORE, 14));
        il.add(new JumpInsnNode(Opcodes.GOTO, shiftLoop));

        il.add(shiftDone);
        il.add(new FrameNode(Opcodes.F_NEW, 13,
                new Object[]{LEVEL, LIST, BLOCKPOS, Opcodes.INTEGER, "[J", "[I", "[D", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.LONG, Opcodes.INTEGER, Opcodes.DOUBLE, Opcodes.INTEGER},
                0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 14));
        il.add(new VarInsnNode(Opcodes.LLOAD, 9));
        il.add(new InsnNode(Opcodes.LASTORE));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ILOAD, 14));
        il.add(new VarInsnNode(Opcodes.ILOAD, 11));
        il.add(new InsnNode(Opcodes.IASTORE));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ILOAD, 14));
        il.add(new VarInsnNode(Opcodes.DLOAD, 12));
        il.add(new InsnNode(Opcodes.DASTORE));
        il.add(new IincInsnNode(8, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, sortInner));

        il.add(sortInnerEnd);
        il.add(new FrameNode(Opcodes.F_NEW, 9, new Object[]{LEVEL, LIST, BLOCKPOS, Opcodes.INTEGER, "[J", "[I", "[D", Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new InsnNode(Opcodes.ICONST_2));
        il.add(new InsnNode(Opcodes.IDIV));
        il.add(new VarInsnNode(Opcodes.ISTORE, 7));
        il.add(new JumpInsnNode(Opcodes.GOTO, sortOuter));

        il.add(writeBack);
        il.add(new FrameNode(Opcodes.F_NEW, 8, new Object[]{LEVEL, LIST, BLOCKPOS, Opcodes.INTEGER, "[J", "[I", "[D", Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 7));
        LabelNode wbLoop = new LabelNode();
        il.add(wbLoop);
        il.add(new FrameNode(Opcodes.F_NEW, 8, new Object[]{LEVEL, LIST, BLOCKPOS, Opcodes.INTEGER, "[J", "[I", "[D", Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, writeEnd));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new InsnNode(Opcodes.LALOAD));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Long", "valueOf", "(J)Ljava/lang/Long;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "set", "(IL" + OBJ + ";)L" + OBJ + ";", true));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new IincInsnNode(7, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, wbLoop));

        il.add(writeEnd);
        il.add(new FrameNode(Opcodes.F_NEW, 8, new Object[]{LEVEL, LIST, BLOCKPOS, Opcodes.INTEGER, "[J", "[I", "[D", Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(mn);

        // public static Object putBounded(HashMap map, Object key, Object value) -- avoids unbounded UUID leak
        {
            MethodNode pb = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
                    "putBounded", "(Ljava/util/HashMap;L" + OBJ + ";L" + OBJ + ";)L" + OBJ + ";", null, null);
            InsnList pil = pb.instructions;
            LabelNode ok = new LabelNode();
            pil.add(new VarInsnNode(Opcodes.ALOAD, 0));
            pil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashMap", "size", "()I", false));
            pushInt(pil, 1024);
            pil.add(new JumpInsnNode(Opcodes.IF_ICMPLE, ok));
            pil.add(new VarInsnNode(Opcodes.ALOAD, 0));
            pil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashMap", "clear", "()V", false));
            pil.add(ok);
            pil.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{"java/util/HashMap", OBJ, OBJ}, 0, new Object[]{}));
            pil.add(new VarInsnNode(Opcodes.ALOAD, 0));
            pil.add(new VarInsnNode(Opcodes.ALOAD, 1));
            pil.add(new VarInsnNode(Opcodes.ALOAD, 2));
            pil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashMap", "put",
                    "(L" + OBJ + ";L" + OBJ + ";)L" + OBJ + ";", false));
            pil.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(pb);
        }
        return writeAndVerify(cn);
    }

    private static boolean patchConnectedDrawers(ClassNode cn) {
        if (findMethod(cn, "oalgo$cdOptV1", "()V") != null) return false;
        MethodNode mn = findMethod(cn, "rebuild", "()V");
        if (mn == null) throw new IllegalStateException("Missing ConnectedDrawers#rebuild");
        boolean patched = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
            AbstractInsnNode nxt = n.getNext();
            if (n instanceof VarInsnNode v0 && v0.getOpcode() == Opcodes.ALOAD && v0.var == 3) {
                AbstractInsnNode s1 = nextReal(v0);
                AbstractInsnNode s2 = nextReal(s1);
                AbstractInsnNode s3 = nextReal(s2);
                AbstractInsnNode s4 = nextReal(s3);
                AbstractInsnNode s5 = nextReal(s4);
                AbstractInsnNode s6 = nextReal(s5);
                AbstractInsnNode s7 = nextReal(s6);
                AbstractInsnNode s8 = nextReal(s7);
                AbstractInsnNode s9 = nextReal(s8);
                if (s1 instanceof VarInsnNode va && va.getOpcode() == Opcodes.ALOAD && va.var == 0
                        && s2 instanceof InvokeDynamicInsnNode
                        && s3 instanceof MethodInsnNode m3 && m3.name.equals("comparingInt")
                        && s4 instanceof MethodInsnNode m4 && m4.name.equals("reversed")
                        && s7 instanceof MethodInsnNode m7 && m7.name.equals("thenComparingDouble")
                        && s8 instanceof MethodInsnNode m8 && m8.name.equals("sort")) {
                    InsnList repl = new InsnList();
                    repl.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    repl.add(new FieldInsnNode(Opcodes.GETFIELD, FS_CD, "level", "L" + LEVEL + ";"));
                    repl.add(new VarInsnNode(Opcodes.ALOAD, 3));
                    repl.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    repl.add(new FieldInsnNode(Opcodes.GETFIELD, FS_CD, "controllerTile", "L" + FS_CTRL + ";"));
                    repl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FS_CTRL, "getBlockPos", "()L" + BLOCKPOS + ";", false));
                    repl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, FS_CD_HELPER, "sortByPriorityAndDist",
                            "(L" + LEVEL + ";L" + LIST + ";L" + BLOCKPOS + ";)V", false));
                    mn.instructions.insertBefore(v0, repl);
                    nxt = s8.getNext();
                    removeSpan(mn.instructions, v0, s8);
                    patched = true;
                    break;
                }
            }
            n = nxt;
        }
        if (!patched) throw new IllegalStateException("Could not match ConnectedDrawers#rebuild sort block");
        addMarkerMethod(cn, "oalgo$cdOptV1");
        return true;
    }

    private static boolean patchStorageControllerTile(ClassNode cn) {
        if (findMethod(cn, "oalgo$ctrlOptV1", "()V") != null) return false;
        MethodNode mn = findMethod(cn, "onSlotActivated", null);
        if (mn == null) throw new IllegalStateException("Missing StorageControllerTile#onSlotActivated");
        int edits = 0;

        // 1. Add empty-stack skip inside both double-click inventory loops:
        //    match: `ALOAD 16; ILOAD 17; INVOKEVIRTUAL Inventory.getItem(I)ItemStack; ASTORE 18`
        //    insert: `ALOAD 18; INVOKEVIRTUAL ItemStack.isEmpty()Z; IFNE <continueLabel>`
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && mi.owner.equals("net/minecraft/world/entity/player/Inventory")
                    && mi.name.equals("getItem") && mi.desc.equals("(I)L" + ITEMSTACK + ";")) {
                AbstractInsnNode st = nextReal(mi);
                if (st instanceof VarInsnNode vst && vst.getOpcode() == Opcodes.ASTORE) {
                    int stackSlot = vst.var;
                    // Find the iinc 17, 1 target label right before loop end
                    LabelNode contLabel = null;
                    for (AbstractInsnNode s = st.getNext(); s != null; s = s.getNext()) {
                        if (s instanceof IincInsnNode ii && ii.var == 17 && ii.incr == 1) {
                            AbstractInsnNode prev = s.getPrevious();
                            while (prev != null && (prev instanceof LineNumberNode || prev instanceof FrameNode)) {
                                prev = prev.getPrevious();
                            }
                            if (prev instanceof LabelNode ln) {
                                contLabel = ln;
                            }
                            break;
                        }
                    }
                    if (contLabel != null) {
                        // Reuse existing FrameNode target right before iinc 17, 1 (zero new frame sites)
                        InsnList skip = new InsnList();
                        skip.add(new VarInsnNode(Opcodes.ALOAD, stackSlot));
                        skip.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEMSTACK, "isEmpty", "()Z", false));
                        skip.add(new JumpInsnNode(Opcodes.IFNE, contLabel));
                        mn.instructions.insert(st, skip);
                        edits++;
                    }
                }
            }
            // 2. Cap static INTERACTION_LOGGER size via helper (zero new branches/frames in onSlotActivated)
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC
                    && fi.owner.equals(FS_CTRL) && fi.name.equals("INTERACTION_LOGGER")) {
                AbstractInsnNode cur = fi;
                for (int k = 0; k < 10 && cur != null; k++, cur = nextReal(cur)) {
                    if (cur instanceof MethodInsnNode mp && mp.getOpcode() == Opcodes.INVOKEVIRTUAL
                            && mp.owner.equals("java/util/HashMap") && mp.name.equals("put")
                            && mp.desc.equals("(L" + OBJ + ";L" + OBJ + ";)L" + OBJ + ";")) {
                        mp.setOpcode(Opcodes.INVOKESTATIC);
                        mp.owner = FS_CD_HELPER;
                        mp.name = "putBounded";
                        mp.desc = "(Ljava/util/HashMap;L" + OBJ + ";L" + OBJ + ";)L" + OBJ + ";";
                        edits++;
                        break;
                    }
                }
            }
        }
        // Note: use COMPUTE_MAXS + re-add frame? Because we added branches WITHOUT modifying existing stack map frames,
        // wait: CheckClassAdapter/BasicVerifier checks frames only with JVM verifier at runtime!
        // We MUST insert explicit FrameNode at every new jump target? Here contLabel already has a FrameNode if jumped to from earlier,
        // or we skip inserting new FrameNode if contLabel already exists! Let's actually use a clean helper frame check:
        if (edits < 2) throw new IllegalStateException("Expected >=2 edits in StorageControllerTile, got " + edits);
        addMarkerMethod(cn, "oalgo$ctrlOptV1");
        return true;
    }

    private static boolean patchSoulPipeBlockEntity(ClassNode cn) {
        if (findMethod(cn, "oalgo$soulPipeOptV1", "()V") != null) return false;
        MethodNode mn = findMethod(cn, "serverTick",
                "(L" + LEVEL + ";L" + BLOCKPOS + ";Lnet/minecraft/world/level/block/state/BlockState;L" + SOUL_PIPE_BE + ";)V");
        if (mn == null) throw new IllegalStateException("Missing SoulPipeBlockEntity#serverTick");

        // Replace body cleanly: call super.serverTick, hoist getNetwork() once (early return if null),
        // iterate OalgoTitaniumCache.DIRECTIONS, check level.isLoaded(adjPos) before getCapability!
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        InsnList il = mn.instructions;
        LabelNode loopHead = new LabelNode();
        LabelNode loopNext = new LabelNode();
        LabelNode loopEnd = new LabelNode();
        String netCls = "com/buuz135/industrialforegoingsouls/block/tile/NetworkBlockEntity";
        String activeTile = "com/hrznstudio/titanium/block/tile/ActiveTile";
        String iSoul = "com/buuz135/industrialforegoingsouls/capabilities/ISoulHandler";
        String iAction = "com/buuz135/industrialforegoingsouls/capabilities/ISoulHandler$Action";
        String bs = "net/minecraft/world/level/block/state/BlockState";

        // super.serverTick(level, pos, state, be)
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, netCls, "serverTick",
                "(L" + LEVEL + ";L" + BLOCKPOS + ";L" + bs + ";L" + activeTile + ";)V", false));

        // SoulNetwork net = this.getNetwork(); if (net == null) return;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SOUL_PIPE_BE, "getNetwork", "()L" + SOUL_NET + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5)); // net
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new JumpInsnNode(Opcodes.IFNULL, loopEnd));

        il.add(new FieldInsnNode(Opcodes.GETSTATIC, TIT_CACHE, "DIRECTIONS", DIR_ARR));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6)); // dirs
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 7)); // i

        il.add(loopHead);
        il.add(new FrameNode(Opcodes.F_NEW, 8, new Object[]{SOUL_PIPE_BE, LEVEL, BLOCKPOS, bs, SOUL_PIPE_BE, SOUL_NET, DIR_ARR, Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new InsnNode(Opcodes.ARRAYLENGTH));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, loopEnd));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new InsnNode(Opcodes.AALOAD));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8)); // dir
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCKPOS, "relative", "(L" + DIR + ";)L" + BLOCKPOS + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 9)); // adj
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isLoaded", "(L" + BLOCKPOS + ";)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, loopNext));

        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, SOUL_CAPS, "BLOCK", "L" + BLOCK_CAP + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DIR, "getOpposite", "()L" + DIR + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "getCapability",
                "(L" + BLOCK_CAP + ";L" + BLOCKPOS + ";L" + OBJ + ";)L" + OBJ + ";", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, iSoul));
        il.add(new VarInsnNode(Opcodes.ASTORE, 10)); // cap
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new JumpInsnNode(Opcodes.IFNULL, loopNext));

        // int canFill = cap.fill(4, SIMULATE);
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new InsnNode(Opcodes.ICONST_4));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, iAction, "SIMULATE", "L" + iAction + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, iSoul, "fill", "(IL" + iAction + ";)I", true));
        il.add(new VarInsnNode(Opcodes.ISTORE, 11));
        // int filled = cap.fill(net.drainSouls(this.level, canFill), EXECUTE);
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, SOUL_PIPE_BE, "level", "L" + LEVEL + ";"));
        il.add(new VarInsnNode(Opcodes.ILOAD, 11));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SOUL_NET, "drainSouls", "(L" + LEVEL + ";I)I", false));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, iAction, "EXECUTE", "L" + iAction + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, iSoul, "fill", "(IL" + iAction + ";)I", true));
        il.add(new JumpInsnNode(Opcodes.IFNE, loopNext));

        // int canDrain = cap.drain(4, SIMULATE);
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new InsnNode(Opcodes.ICONST_4));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, iAction, "SIMULATE", "L" + iAction + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, iSoul, "drain", "(IL" + iAction + ";)I", true));
        il.add(new VarInsnNode(Opcodes.ISTORE, 12));
        // cap.drain(net.addSouls(this.level, canDrain), EXECUTE);
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, SOUL_PIPE_BE, "level", "L" + LEVEL + ";"));
        il.add(new VarInsnNode(Opcodes.ILOAD, 12));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SOUL_NET, "addSouls", "(L" + LEVEL + ";I)I", false));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, iAction, "EXECUTE", "L" + iAction + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, iSoul, "drain", "(IL" + iAction + ";)I", true));
        il.add(new InsnNode(Opcodes.POP));

        il.add(loopNext);
        il.add(new FrameNode(Opcodes.F_NEW, 8, new Object[]{SOUL_PIPE_BE, LEVEL, BLOCKPOS, bs, SOUL_PIPE_BE, SOUL_NET, DIR_ARR, Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new IincInsnNode(7, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, loopHead));

        il.add(loopEnd);
        il.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{SOUL_PIPE_BE, LEVEL, BLOCKPOS, bs, SOUL_PIPE_BE}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));
        addMarkerMethod(cn, "oalgo$soulPipeOptV1");
        return true;
    }

    private static boolean patchSoulNetwork(ClassNode cn) {
        if (findMethod(cn, "oalgo$dirtyGuardV1", "()V") != null) return false;
        String netMgr = "com/hrznstudio/titanium/block_network/NetworkManager";
        int edits = 0;
        for (String name : new String[]{"addSouls", "drainSouls"}) {
            MethodNode mn = findMethod(cn, name, "(L" + LEVEL + ";I)I");
            if (mn == null) throw new IllegalStateException("Missing SoulNetwork#" + name);
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 1) {
                    AbstractInsnNode s1 = nextReal(v);
                    if (s1 instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFNULL) {
                        // Guard: also skip setDirty if soulAmount == prev (local 3)
                        InsnList guard = new InsnList();
                        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        guard.add(new FieldInsnNode(Opcodes.GETFIELD, SOUL_NET, "soulAmount", "I"));
                        guard.add(new VarInsnNode(Opcodes.ILOAD, 3));
                        guard.add(new JumpInsnNode(Opcodes.IF_ICMPEQ, j.label));
                        mn.instructions.insertBefore(v, guard);
                        edits++;
                        break;
                    }
                }
            }
        }
        if (edits != 2) throw new IllegalStateException("Expected 2 SoulNetwork dirty guards, got " + edits);
        addMarkerMethod(cn, "oalgo$dirtyGuardV1");
        return true;
    }

    private static boolean patchSoulLaserBaseClientTick(ClassNode cn) {
        MethodNode mn = findMethod(cn, "clientTick", null);
        if (mn == null) throw new IllegalStateException("Missing SoulLaserBaseBlockEntity#clientTick");
        boolean patched = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode l && l.cst instanceof Type t && t.getInternalName().equals(MOB)) {
                l.cst = Type.getObjectType(WARDEN);
                patched = true;
                break;
            }
        }
        return patched;
    }

    // =========================================================================
    // MAIN DRIVER
    // =========================================================================

    public static void main(String[] args) throws Exception {
        String suite = args[0]; // "jdt" or "titanium"
        String mode = args[1];  // "--check" or "--apply"
        Path inDir = Paths.get(args[2]);
        Path outDir = Paths.get(args[3]);
        Files.createDirectories(outDir);

        List<Path> files = new ArrayList<>();
        try (var s = Files.walk(inDir)) {
            s.filter(p -> p.toString().endsWith(".class")).forEach(files::add);
        }
        files.sort(Comparator.comparing(p -> inDir.relativize(p).toString().replace('\\', '/')));

        if (suite.equals("jdt")) {
            int pending = 0;
            int dirSites = 0;
            int patchedClasses = 0;
            boolean hasHelper = Files.exists(inDir.resolve(JDT_HELPER_ENTRY_NAME));
            if (!hasHelper) pending++;

            for (Path p : files) {
                String rel = inDir.relativize(p).toString().replace('\\', '/');
                if (rel.equals(JDT_HELPER_ENTRY_NAME)) continue;
                ClassNode cn = readClass(Files.readAllBytes(p));
                boolean mod = false;
                if (cn.name.equals(INF_RECIPE)) {
                    if (findMethod(cn, "oalgo$jeiOptV1", "()V") == null) { pending++; if (mode.equals("--apply")) mod |= patchInfusionJeiRecipe(cn); }
                } else if (cn.name.equals(JDTE_PLUGIN)) {
                    if (findMethod(cn, "oalgo$jeiPluginOptV1", "()V") == null) { pending++; if (mode.equals("--apply")) mod |= patchJdteJeiPlugin(cn); }
                } else if (cn.name.equals(RCI_LD)) {
                    if (findMethod(cn, "oalgo$isEmpty", "()Z") == null) { pending++; if (mode.equals("--apply")) mod |= patchRegionChunkIndexLevelData(cn); }
                } else if (cn.name.equals(RCI)) {
                    if (findMethod(cn, "oalgo$isEmpty", "()Z") == null) { pending++; if (mode.equals("--apply")) mod |= patchRegionChunkIndex(cn); }
                } else if (cn.name.equals(ESM)) {
                    if (findMethod(cn, "oalgo$emptyGuardV1", "()V") == null) { pending++; if (mode.equals("--apply")) mod |= patchEntitySuppressorManager(cn); }
                } else if (cn.name.equals(EAM)) {
                    if (!hasField(cn, "oalgo$ACTIVE_COUNT")) { pending++; if (mode.equals("--apply")) mod |= patchEntityAccelerationManager(cn); }
                } else if (cn.name.equals(UPG)) {
                    if (findMethod(cn, "oalgo$syncGuardV1", "()V") == null) { pending++; if (mode.equals("--apply")) mod |= patchUpgradeHelper(cn); }
                }
                int dv = 0;
                if (mode.equals("--apply")) {
                    dv = rewriteDirectionValues(cn, JDT_CACHE, "DIRECTIONS");
                    if (dv > 0) { mod = true; dirSites += dv; }
                } else {
                    for (MethodNode m : cn.methods) {
                        if (m.instructions == null || m.name.equals("<clinit>")) continue;
                        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                                    && mi.owner.equals(DIR) && mi.name.equals("values") && mi.desc.equals("()" + DIR_ARR)) {
                                dv++;
                            }
                        }
                    }
                    dirSites += dv;
                }
                if (mode.equals("--apply") && mod) {
                    Path dst = outDir.resolve(rel);
                    Files.createDirectories(dst.getParent());
                    Files.write(dst, writeAndVerify(cn));
                    patchedClasses++;
                }
            }

            if (mode.equals("--check")) {
                if (pending == 0 && dirSites == 0) {
                    System.out.println("ALREADY_PATCHED");
                    System.exit(0);
                }
                System.out.println("NEEDS_PATCH (targets=" + pending + ", dir_sites=" + dirSites + ")");
                System.exit(1);
            }
            if (!hasHelper) {
                Path hd = outDir.resolve(JDT_HELPER_ENTRY_NAME);
                Files.createDirectories(hd.getParent());
                Files.write(hd, buildJdtCache());
            }
            System.out.println("PATCHED JDT (classes=" + patchedClasses + ", dir_sites=" + dirSites + ", helper_added=" + (!hasHelper) + ")");
            System.exit(0);
        }

        if (suite.equals("titanium")) {
            int pending = 0;
            int matSites = 0;
            int lightSites = 0;
            int dirSites = 0;
            int patchedClasses = 0;
            boolean hasFsCache = Files.exists(inDir.resolve(FS_CACHE_ENTRY_NAME));
            boolean hasFsCacheV2 = false;
            if (hasFsCache) {
                ClassNode existingCache = readClass(Files.readAllBytes(inDir.resolve(FS_CACHE_ENTRY_NAME)));
                hasFsCacheV2 = findMethod(existingCache, "oalgo$cullOptV2", "()V") != null;
            }
            boolean hasCdHelper = Files.exists(inDir.resolve(FS_CD_HELPER_ENTRY_NAME));
            if (!hasFsCache || !hasFsCacheV2) pending++;
            if (!hasCdHelper) pending++;

            // Collect matrices & quats deterministically in sorted file order
            for (Path p : files) {
                String rel = inDir.relativize(p).toString().replace('\\', '/');
                if (rel.equals(FS_CACHE_ENTRY_NAME) || rel.equals(FS_CD_HELPER_ENTRY_NAME)) continue;
                ClassNode cn = readClass(Files.readAllBytes(p));
                boolean mod = false;

                if (cn.name.equals(FS_BASE_R) || cn.name.equals(FS_DRAW_R) || cn.name.equals(FS_COMP_R)
                        || cn.name.equals(FS_SCOMP_R) || cn.name.equals(FS_FLUID_R)) {
                    boolean already = findMethod(cn, "oalgo$renderOptV1", "()V") != null;
                    if (!already) {
                        pending++;
                        if (mode.equals("--apply")) {
                            int ms = rewriteDrawerTransforms(cn);
                            int ls = rewriteLightCoords(cn);
                            matSites += ms;
                            lightSites += ls;
                            if (cn.name.equals(FS_DRAW_R)) {
                                rewriteRenderStackDynamic(cn);
                                rewriteSlotCountReads(cn);
                            } else if (cn.name.equals(FS_FLUID_R)) {
                                rewriteFluidDrawerRenderStack(cn);
                            }
                            addMarkerMethod(cn, "oalgo$renderOptV1");
                            mod = true;
                        }
                    }
                    if (cn.name.equals(FS_BASE_R) || cn.name.equals(FS_DRAW_R) || cn.name.equals(FS_FLUID_R)) {
                        boolean alreadyV2 = findMethod(cn, "oalgo$renderOptV2", "()V") != null;
                        if (!alreadyV2) {
                            pending++;
                            if (mode.equals("--apply")) {
                                if (cn.name.equals(FS_BASE_R)) {
                                    mod |= patchDrawerSubmitCullV2(cn, FS_BASE_R, FS_BASE_STATE, FS_DRAWER_TILE);
                                } else if (cn.name.equals(FS_FLUID_R)) {
                                    mod |= patchDrawerSubmitCullV2(cn, FS_FLUID_R, FS_FLUID_STATE, FS_FLUID_TILE);
                                } else {
                                    mod |= patchDrawerTextCullV2(cn);
                                }
                            }
                        }
                    }
                } else if (cn.name.equals(FS_MATH)) {
                    if (findMethod(cn, "oalgo$mathOptV1", "()V") == null) { pending++; if (mode.equals("--apply")) mod |= patchMathUtils(cn); }
                } else if (cn.name.equals(FS_CD)) {
                    if (findMethod(cn, "oalgo$cdOptV1", "()V") == null) { pending++; if (mode.equals("--apply")) mod |= patchConnectedDrawers(cn); }
                } else if (cn.name.equals(FS_CTRL)) {
                    if (findMethod(cn, "oalgo$ctrlOptV1", "()V") == null) { pending++; if (mode.equals("--apply")) mod |= patchStorageControllerTile(cn); }
                } else if (cn.name.equals(SOUL_PIPE_B)) {
                    if (mode.equals("--apply")) {
                        int d = rewriteDirectionValues(cn, TIT_CACHE, "DIRECTIONS");
                        if (d > 0) { dirSites += d; mod = true; }
                    } else {
                        for (MethodNode m : cn.methods) {
                            if (m.instructions == null || m.name.equals("<clinit>")) continue;
                            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                                if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                                        && mi.owner.equals(DIR) && mi.name.equals("values") && mi.desc.equals("()" + DIR_ARR)) {
                                    dirSites++;
                                }
                            }
                        }
                    }
                } else if (cn.name.equals(SOUL_PIPE_BE)) {
                    if (findMethod(cn, "oalgo$soulPipeOptV1", "()V") == null) { pending++; if (mode.equals("--apply")) { mod |= patchSoulPipeBlockEntity(cn); dirSites++; } }
                } else if (cn.name.equals(SOUL_NET)) {
                    if (findMethod(cn, "oalgo$dirtyGuardV1", "()V") == null) { pending++; if (mode.equals("--apply")) mod |= patchSoulNetwork(cn); }
                } else if (cn.name.equals(SOUL_LASER)) {
                    boolean hasMob = false;
                    MethodNode ct = findMethod(cn, "clientTick", null);
                    if (ct != null) {
                        for (AbstractInsnNode n = ct.instructions.getFirst(); n != null; n = n.getNext()) {
                            if (n instanceof LdcInsnNode l && l.cst instanceof Type t && t.getInternalName().equals(MOB)) { hasMob = true; break; }
                        }
                    }
                    if (hasMob) { pending++; if (mode.equals("--apply")) mod |= patchSoulLaserBaseClientTick(cn); }
                }

                if (mode.equals("--apply") && mod) {
                    Path dst = outDir.resolve(rel);
                    Files.createDirectories(dst.getParent());
                    Files.write(dst, writeAndVerify(cn));
                    patchedClasses++;
                }
            }

            if (mode.equals("--check")) {
                if (pending == 0 && dirSites == 0) {
                    System.out.println("ALREADY_PATCHED");
                    System.exit(0);
                }
                System.out.println("NEEDS_PATCH (targets=" + pending + ", dir_sites=" + dirSites + ")");
                System.exit(1);
            }
            if (!hasFsCache) {
                Path hd = outDir.resolve(FS_CACHE_ENTRY_NAME);
                Files.createDirectories(hd.getParent());
                Files.write(hd, buildDrawerRenderCache());
            } else if (!hasFsCacheV2) {
                ClassNode existingCache = readClass(Files.readAllBytes(inDir.resolve(FS_CACHE_ENTRY_NAME)));
                if (patchDrawerRenderCacheV2(existingCache)) {
                    Path hd = outDir.resolve(FS_CACHE_ENTRY_NAME);
                    Files.createDirectories(hd.getParent());
                    Files.write(hd, writeAndVerify(existingCache));
                }
            }
            if (!hasCdHelper) {
                Path hd = outDir.resolve(FS_CD_HELPER_ENTRY_NAME);
                Files.createDirectories(hd.getParent());
                Files.write(hd, buildConnectedDrawersHelper());
            }
            System.out.println("PATCHED TITANIUM (classes=" + patchedClasses + ", mat_sites=" + matSites
                    + ", mats=" + MATRIX_VALUES.size() + ", quats=" + QUAT_VALUES.size()
                    + ", light_sites=" + lightSites + ", soul_dir_sites=" + dirSites + ")");
            System.exit(0);
        }
        System.exit(2);
    }

    private static final String JDT_HELPER_ENTRY_NAME = JDT_CACHE + ".class";
    private static final String FS_CACHE_ENTRY_NAME = FS_CACHE + ".class";
    private static final String FS_CD_HELPER_ENTRY_NAME = FS_CD_HELPER + ".class";
}
"""


def patch_jdt_patchouli_json(name: str, raw: bytes) -> tuple[bytes, bool]:
    data = json.loads(raw.decode("utf-8"))
    pages = data.get("pages")
    if not isinstance(pages, list):
        return raw, False
    changed = False
    if name in PATCHOULI_CRAFTING_PATTERNS:
        for pg in pages:
            if isinstance(pg, dict) and pg.get("type") == "patchouli:crafting" and pg.get("recipe") in SMITHING_RECIPES:
                pg["type"] = "patchouli:smithing"
                changed = True
    elif name in PATCHOULI_UPGRADES:
        for pg in pages:
            if isinstance(pg, dict) and pg.get("recipe") == "jdte:ae_extraction_upgrade_apply":
                pg["recipe"] = "jdte:ae_extraction_upgrade"
                changed = True
    elif name in PATCHOULI_SMELTED:
        old_id, new_id = PATCHOULI_SMELTED[name]
        for pg in pages:
            if isinstance(pg, dict) and pg.get("recipe") == old_id:
                pg["recipe"] = new_id
                changed = True
    if not changed:
        return raw, False
    return (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode("utf-8"), True


def is_jdt_class_entry(name: str) -> bool:
    if not name.endswith(".class") or name.startswith("META-INF/"):
        return False
    return (
        name.startswith("com/direwolf20/justdirethings/")
        or name.startswith("com/jdte/")
        or name.startswith("com/uncraftbar/jdttimeaccelerators/")
    )


def rewrite_jar_full(jar_path: Path, updates: dict[str, bytes], deletions: set[str] | None = None) -> None:
    dels = deletions or set()
    tmp_path = jar_path.with_name(jar_path.name + ".tmp_opt7")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        written: set[str] = set()
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(
            tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
        ) as zout:
            for zi in zin.infolist():
                if zi.filename in dels or is_signature_entry(zi.filename):
                    continue
                if zi.filename in updates:
                    nzi = zipfile.ZipInfo(zi.filename, date_time=FIXED_ZIP_TIME)
                    nzi.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(nzi, updates[zi.filename])
                    written.add(zi.filename)
                else:
                    data = zin.read(zi.filename)
                    nzi = zipfile.ZipInfo(zi.filename, date_time=zi.date_time)
                    nzi.external_attr = zi.external_attr
                    nzi.internal_attr = zi.internal_attr
                    nzi.create_system = zi.create_system
                    nzi.comment = zi.comment
                    nzi.extra = zi.extra
                    if zi.is_dir() or (zi.filename.startswith("META-INF/jarjar/") and zi.filename.endswith(".jar")) or zi.compress_type == zipfile.ZIP_STORED:
                        nzi.compress_type = zipfile.ZIP_STORED
                    else:
                        nzi.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(nzi, data)
            for name in sorted(updates.keys()):
                if name not in written:
                    nzi = zipfile.ZipInfo(name, date_time=FIXED_ZIP_TIME)
                    nzi.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(nzi, updates[name])
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    except BaseException:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def compile_java_helper(td_path: Path) -> str:
    java_src = td_path / "PatchOptJdtTitanium.java"
    java_src.write_text(JAVA_PATCHER, encoding="utf-8")
    cp = find_asm_classpath()
    javac = find_java_tool("javac")
    r = subprocess.run([javac, "-cp", cp, str(java_src)], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"javac failed:\n{r.stderr}\n{r.stdout}")
    return f"{td_path}{os.pathsep}{cp}"


def run_jdt(jar_path: Path, mode: str, td_path: Path, run_cp: str) -> int:
    if not jar_path.is_file():
        print(f"ERROR: missing {jar_path}", file=sys.stderr)
        return 2
    json_updates: dict[str, bytes] = {}
    all_json_targets = set(PATCHOULI_CRAFTING_PATTERNS) | set(PATCHOULI_UPGRADES) | set(PATCHOULI_SMELTED.keys())

    in_dir = td_path / "jdt_in"
    out_dir = td_path / "jdt_out"
    in_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)

    with zipfile.ZipFile(jar_path, "r") as zf:
        for name in sorted(zf.namelist()):
            if name in all_json_targets:
                new_b, changed = patch_jdt_patchouli_json(name, zf.read(name))
                if changed:
                    json_updates[name] = new_b
            elif is_jdt_class_entry(name):
                dst = in_dir / name
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(zf.read(name))

    java = find_java_tool("java")
    r = subprocess.run([java, "-cp", run_cp, "PatchOptJdtTitanium", "jdt", mode, str(in_dir), str(out_dir)],
                       capture_output=True, text=True)
    if r.stdout:
        print(f"[JDT] {r.stdout.strip()}")
    if r.stderr:
        print(f"[JDT] {r.stderr.strip()}", file=sys.stderr)
    if r.returncode not in (0, 1):
        return 2

    if mode == "--check":
        if json_updates:
            print(f"[JDT] NEEDS_PATCH (patchouli_json={len(json_updates)})")
            return 1
        return r.returncode

    updates = dict(json_updates)
    for p in sorted(out_dir.rglob("*.class")):
        updates[p.relative_to(out_dir).as_posix()] = p.read_bytes()
    if updates:
        rewrite_jar_full(jar_path, updates)
        print(f"[JDT] WROTE {len(updates)} entries (json={len(json_updates)}) sha256={sha256_file(jar_path)}")
    else:
        print(f"[JDT] NOOP sha256={sha256_file(jar_path)}")
    return 0


def run_titanium(jar_path: Path, mode: str, td_path: Path, run_cp: str) -> int:
    if not jar_path.is_file():
        print(f"ERROR: missing {jar_path}", file=sys.stderr)
        return 2
    in_dir = td_path / "tit_in"
    out_dir = td_path / "tit_out"
    in_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    extract_set = set(TIT_TARGET_CLASSES) | {FS_CACHE_ENTRY, FS_CD_HELPER_ENTRY}
    has_cat = False

    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        has_cat = CAT_JPG in names
        for name in sorted(extract_set & names):
            dst = in_dir / name
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(zf.read(name))

    java = find_java_tool("java")
    r = subprocess.run([java, "-cp", run_cp, "PatchOptJdtTitanium", "titanium", mode, str(in_dir), str(out_dir)],
                       capture_output=True, text=True)
    if r.stdout:
        print(f"[TIT] {r.stdout.strip()}")
    if r.stderr:
        print(f"[TIT] {r.stderr.strip()}", file=sys.stderr)
    if r.returncode not in (0, 1):
        return 2

    if mode == "--check":
        if has_cat:
            print(f"[TIT] NEEDS_PATCH (dead_asset={CAT_JPG})")
            return 1
        return r.returncode

    updates: dict[str, bytes] = {}
    for p in sorted(out_dir.rglob("*.class")):
        updates[p.relative_to(out_dir).as_posix()] = p.read_bytes()
    deletions = {CAT_JPG} if has_cat else set()
    if updates or deletions:
        rewrite_jar_full(jar_path, updates, deletions)
        print(f"[TIT] WROTE {len(updates)} entries, DELETED {len(deletions)} sha256={sha256_file(jar_path)}")
    else:
        print(f"[TIT] NOOP sha256={sha256_file(jar_path)}")
    return 0


def run_mode(mods_dir: Path, mode: str) -> int:
    with tempfile.TemporaryDirectory(prefix="opt_jdt_tit_") as td:
        td_path = Path(td)
        run_cp = compile_java_helper(td_path)
        rc_jdt = run_jdt(mods_dir / JDT_JAR, mode, td_path, run_cp)
        rc_tit = run_titanium(mods_dir / TIT_JAR, mode, td_path, run_cp)
        if 2 in (rc_jdt, rc_tit):
            return 2
        if 1 in (rc_jdt, rc_tit):
            return 1
        return 0


def self_test(mods_dir: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="selftest_jdt_tit_") as td:
        d1 = Path(td) / "r1"
        d2 = Path(td) / "r2"
        d1.mkdir()
        d2.mkdir()
        for fn in (JDT_JAR, TIT_JAR):
            shutil.copy2(mods_dir / fn, d1 / fn)
            shutil.copy2(mods_dir / fn, d2 / fn)
        rc_pre = run_mode(d1, "--check")
        if run_mode(d1, "--apply") != 0:
            return 2
        h1_jdt, h1_tit = sha256_file(d1 / JDT_JAR), sha256_file(d1 / TIT_JAR)
        if run_mode(d1, "--check") != 0:
            print("[FAIL] post-apply --check failed", file=sys.stderr)
            return 2
        if run_mode(d1, "--apply") != 0:
            return 2
        idem = (sha256_file(d1 / JDT_JAR) == h1_jdt) and (sha256_file(d1 / TIT_JAR) == h1_tit)
        if run_mode(d2, "--apply") != 0:
            return 2
        det = (sha256_file(d2 / JDT_JAR) == h1_jdt) and (sha256_file(d2 / TIT_JAR) == h1_tit)
        # Verify Patchouli JSONs & cat.jpg gone
        with zipfile.ZipFile(d1 / JDT_JAR) as z:
            for p in PATCHOULI_CRAFTING_PATTERNS:
                pages = json.loads(z.read(p).decode("utf-8"))["pages"]
                for pg in pages:
                    if isinstance(pg, dict) and pg.get("recipe") in SMITHING_RECIPES and pg.get("type") != "patchouli:smithing":
                        print(f"[FAIL] {p} still not smithing", file=sys.stderr)
                        return 2
            for p in PATCHOULI_UPGRADES:
                if "ae_extraction_upgrade_apply" in z.read(p).decode("utf-8"):
                    print(f"[FAIL] {p} still references ae_extraction_upgrade_apply", file=sys.stderr)
                    return 2
            for p, (old_id, new_id) in PATCHOULI_SMELTED.items():
                txt = z.read(p).decode("utf-8")
                if old_id in txt or new_id not in txt:
                    print(f"[FAIL] {p} smelting id mismatch", file=sys.stderr)
                    return 2
        with zipfile.ZipFile(d1 / TIT_JAR) as z:
            if CAT_JPG in z.namelist():
                print("[FAIL] assets/cat.jpg not removed", file=sys.stderr)
                return 2
        print(f"[SELF-TEST PASS] NEG={rc_pre == 1} IDEM={idem} DET={det} JDT={h1_jdt[:12]} TIT={h1_tit[:12]}")
        return 0 if (idem and det) else 2


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    mx = ap.add_mutually_exclusive_group(required=True)
    mx.add_argument("--check", action="store_true")
    mx.add_argument("--apply", action="store_true")
    mx.add_argument("--self-test", action="store_true")
    ap.add_argument("--mods", type=Path, required=True, help="Directory containing JustDireThings-Suite-26.4.jar and Titanium-Suite-26.4.jar")
    args = ap.parse_args(argv)
    try:
        if args.self_test:
            return self_test(args.mods)
        return run_mode(args.mods, "--apply" if args.apply else "--check")
    except Exception as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
