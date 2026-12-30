#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x performance & asset patcher for
ImmersiveEngineering-Suite-26.4.jar (MC 26.4 / NeoForge 26.4.0.32-beta / Java 25).

Implemented optimizations:
  1. sguest/jeimultiblocks/jei/MultiblockRecipeCategory:
     - Caches SpecialManualElement per Identifier in a WeakReference<ClientLevel>
       & WeakReference<ManualInstance>-gated HashMap instead of rebuilding a
       JsonObject + ManualElementMultiblock + MultiblockRenderInfo + fake
       TemplateWorld every single frame (also restores the 500ms layer animation).
  2. blusunrize/immersiveengineering/api/wires/localhandlers/EnergyTransferHandler:
     - Converts private field `limits` from HashMap<Connection, List<Double>> to
       HashMap<Connection, double[]> ([0]=cap, [1]=remaining), removing per-tick
       new Double[2], Arrays.asList, Double.valueOf boxing, and 4x redundant
       HashMap lookups per limiting wire path (plus containsKey+get double lookup
       and empty transferPaths fast-exit).
  3. blusunrize/immersiveengineering/api/crafting/ClocheRecipe:
     - Adds a reload-safe, single-volatile-snapshot Item -> ClocheRecipe[] index
       built from CachedRecipeList.getRecipes(level) (using Ingredient.getValues()
       and Ingredient.items() for custom ingredients, falling back to full scan if
       any recipe has zero enumerable items) so findRecipe() checks only matching
       seed candidates instead of linearly scanning all 1,293 recipes.
  4. com/immersiveconvergence/core/integration/immersiveengineering/IERecipeMissMemo:
     - Replaces all 3 stream().map(...).toList() chains with plain indexed loops
       and replaces clear()-all overflow thrashing at MAX_MISSES=12 with FIFO
       single-entry eviction (remove(0)).
  5. blusunrize/immersiveengineering/common/blocks/multiblocks/logic/bottling_machine/BottlingMachineLogic:
     - Hoists BlockPos(0,1,1) to static final OALGO_INPUT_CELL, checks
       isClientSide / instanceof ItemEntity / isAlive / pos equality first, and
       replaces all 3 stream pipelines in onEntityCollision() with direct loops.
  6. com/chen1335/immersiveMechanical/common/blocks/multiblocks/logic/GreenHouseLogic:
     - Gates the 40-tick GreenHouseGrowsPack broadcast on !state.processUnits.isEmpty(),
       reuses the already-fetched ServerLevel local, and replaces the stream().map().toList()
       pipeline with a pre-sized ArrayList loop.
  7. Dead assets & lossless JSON minification (zero lossy audio re-encoding):
     - Removes unreferenced assets/immersiveengineering/manual_old/ (1,070 files;
       dynamically verifies 0 references in all .class and .json files first).
     - Losslessly minifies pretty-printed .json entries (verifies exact parsed
       JSON equality before replacing).

OW2 ASM 9.x: ClassReader.EXPAND_FRAMES, ClassWriter.COMPUTE_MAXS only (zero
COMPUTE_FRAMES), explicit Opcodes.F_NEW FrameNodes, CheckClassAdapter +
BasicVerifier on every transformed class, ZIP_STORED preserved on nested
META-INF/jarjar/*.jar entries, atomic replace, testzip() integrity check.

Usage:
    py -3.14 port/tools/patch_opt_ie_26_4.py --check --mods <dir>
    py -3.14 port/tools/patch_opt_ie_26_4.py --apply --mods <dir>
    py -3.14 port/tools/patch_opt_ie_26_4.py --check <jar-or-dir>
    py -3.14 port/tools/patch_opt_ie_26_4.py --apply --jar <jar>

Exit codes:
    0: patched (or already patched under --check)
    1: unpatched (under --check)
    2: precondition mismatch or error
"""

from __future__ import annotations

import argparse
import json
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
    sha256_file,
    verify_zip_integrity,
)

JAR_NAME = "ImmersiveEngineering-Suite-26.4.jar"
MANUAL_OLD_PREFIX = "assets/immersiveengineering/manual_old/"

TARGET_CLASSES = (
    "sguest/jeimultiblocks/jei/MultiblockRecipeCategory.class",
    "blusunrize/immersiveengineering/api/wires/localhandlers/EnergyTransferHandler.class",
    "blusunrize/immersiveengineering/api/crafting/ClocheRecipe.class",
    "com/immersiveconvergence/core/integration/immersiveengineering/IERecipeMissMemo.class",
    "blusunrize/immersiveengineering/common/blocks/multiblocks/logic/bottling_machine/BottlingMachineLogic.class",
    "com/chen1335/immersiveMechanical/common/blocks/multiblocks/logic/GreenHouseLogic.class",
)

JAVA_PATCHER_SOURCE = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

import java.io.*;
import java.nio.file.*;
import java.util.*;

public final class PatchOptIE {
    private static final String C_MB_CAT = "sguest/jeimultiblocks/jei/MultiblockRecipeCategory";
    private static final String C_ETH = "blusunrize/immersiveengineering/api/wires/localhandlers/EnergyTransferHandler";
    private static final String C_CLOCHE = "blusunrize/immersiveengineering/api/crafting/ClocheRecipe";
    private static final String C_MISS = "com/immersiveconvergence/core/integration/immersiveengineering/IERecipeMissMemo";
    private static final String C_BOTTLE = "blusunrize/immersiveengineering/common/blocks/multiblocks/logic/bottling_machine/BottlingMachineLogic";
    private static final String C_GH = "com/chen1335/immersiveMechanical/common/blocks/multiblocks/logic/GreenHouseLogic";

    private static final String OBJ = "java/lang/Object";
    private static final String STR = "java/lang/String";
    private static final String LIST = "java/util/List";
    private static final String ARRAYLIST = "java/util/ArrayList";
    private static final String MAP = "java/util/Map";
    private static final String HASHMAP = "java/util/HashMap";
    private static final String ITER = "java/util/Iterator";
    private static final String COLL = "java/util/Collection";
    private static final String STREAM = "java/util/stream/Stream";
    private static final String WEAKREF = "java/lang/ref/WeakReference";
    private static final String IDENT = "net/minecraft/resources/Identifier";
    private static final String MC = "net/minecraft/client/Minecraft";
    private static final String CLIENT_LVL = "net/minecraft/client/multiplayer/ClientLevel";
    private static final String LEVEL = "net/minecraft/world/level/Level";
    private static final String SERVER_LVL = "net/minecraft/server/level/ServerLevel";
    private static final String ITEM = "net/minecraft/world/item/Item";
    private static final String ITEMSTACK = "net/minecraft/world/item/ItemStack";
    private static final String FLUIDSTACK = "net/neoforged/neoforge/fluids/FluidStack";
    private static final String ING = "net/minecraft/world/item/crafting/Ingredient";
    private static final String HOLDER = "net/minecraft/core/Holder";
    private static final String HOLDERSET = "net/minecraft/core/HolderSet";
    private static final String RHOLDER = "net/minecraft/world/item/crafting/RecipeHolder";
    private static final String BLOCKPOS = "net/minecraft/core/BlockPos";
    private static final String ENTITY = "net/minecraft/world/entity/Entity";
    private static final String ITEMENTITY = "net/minecraft/world/entity/item/ItemEntity";
    private static final String NONNULLLIST = "net/minecraft/core/NonNullList";
    private static final String AABB = "net/minecraft/world/phys/AABB";
    private static final String VEC3 = "net/minecraft/world/phys/Vec3";
    private static final String CHUNKPOS = "net/minecraft/world/level/ChunkPos";
    private static final String MANUAL_HELPER = "blusunrize/immersiveengineering/api/ManualHelper";
    private static final String MANUAL_INST = "blusunrize/lib/manual/ManualInstance";
    private static final String MANUAL_SCREEN = "blusunrize/lib/manual/gui/ManualScreen";
    private static final String SPECIAL_ELEM = "blusunrize/lib/manual/SpecialManualElement";
    private static final String JSONOBJ = "com/google/gson/JsonObject";
    private static final String FUNC = "java/util/function/Function";
    private static final String IMB = "blusunrize/immersiveengineering/api/multiblocks/MultiblockHandler$IMultiblock";
    private static final String SLOTSVIEW = "mezz/jei/api/gui/ingredient/IRecipeSlotsView";
    private static final String GFX = "net/minecraft/client/gui/GuiGraphicsExtractor";
    private static final String CONN = "blusunrize/immersiveengineering/api/wires/Connection";
    private static final String CP = "blusunrize/immersiveengineering/api/wires/ConnectionPoint";
    private static final String ECONN = C_ETH + "$EnergyConnector";
    private static final String LCONN = C_ETH + "$LimitingEnergyConnector";
    private static final String PATH = C_ETH + "$Path";
    private static final String SINK_PATH = C_ETH + "$SinkPath";
    private static final String SINK_PATHS_SRC = C_ETH + "$SinkPathsFromSource";
    private static final String OUT_DATA = C_ETH + "$1OutputData";
    private static final String LOCAL_NET = "blusunrize/immersiveengineering/api/wires/LocalWireNetwork";
    private static final String O2D_MAP = "it/unimi/dsi/fastutil/objects/Object2DoubleOpenHashMap";
    private static final String CACHED_RCPS = "blusunrize/immersiveengineering/api/crafting/cache/CachedRecipeList";
    private static final String MISS_REC = C_MISS + "$Miss";
    private static final String BIPRED = "java/util/function/BiPredicate";
    private static final String SUPPLIER = "java/util/function/Supplier";
    private static final String MB_CTX = "blusunrize/immersiveengineering/api/multiblocks/blocks/env/IMultiblockContext";
    private static final String MB_LVL = "blusunrize/immersiveengineering/api/multiblocks/blocks/env/IMultiblockLevel";
    private static final String BOTTLE_STATE = C_BOTTLE + "$State";
    private static final String BOTTLE_PROC = "blusunrize/immersiveengineering/common/blocks/multiblocks/logic/bottling_machine/BottlingProcess";
    private static final String BOTTLE_RCP = "blusunrize/immersiveengineering/api/crafting/BottlingMachineRecipe";
    private static final String IN_WORLD_PROC = "blusunrize/immersiveengineering/common/blocks/multiblocks/process/MultiblockProcessor$InWorldProcessor";
    private static final String MB_PROCESS = "blusunrize/immersiveengineering/common/blocks/multiblocks/process/MultiblockProcess";
    private static final String FLUID_TANK = "blusunrize/immersiveengineering/api/compat/transfer/FluidTank";
    private static final String IE_UTILS = "blusunrize/immersiveengineering/common/util/Utils";
    private static final String GH_STATE = C_GH + "$State";
    private static final String GH_UNIT = C_GH + "$ProcessUnit";
    private static final String GH_PACK = "com/chen1335/immersiveMechanical/network/GreenHouseGrowsPack";
    private static final String INT_OBJ_MAP = "io/netty/util/collection/IntObjectMap";
    private static final String PKT_DIST = "net/neoforged/neoforge/network/PacketDistributor";
    private static final String PAYLOAD = "net/minecraft/network/protocol/common/custom/CustomPacketPayload";
    private static final String ENERGY_STOR = "blusunrize/immersiveengineering/api/energy/MutableEnergyStorage";
    private static final String BSTATE = "net/minecraft/world/level/block/state/BlockState";
    private static final String BSTATE_PROPS = "net/minecraft/world/level/block/state/properties/BlockStateProperties";
    private static final String PROP = "net/minecraft/world/level/block/state/properties/Property";
    private static final String BOOL_PROP = "net/minecraft/world/level/block/state/properties/BooleanProperty";

    private static ClassNode readClass(byte[] data) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    private static byte[] writeAndVerify(ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();

        // CheckClassAdapter structural check
        StringWriter sw = new StringWriter();
        PrintWriter pw = new PrintWriter(sw);
        ClassReader cr = new ClassReader(out);
        ClassNode checkNode = new ClassNode();
        cr.accept(new CheckClassAdapter(checkNode, false), ClassReader.EXPAND_FRAMES);

        // BasicVerifier bytecode/stack/type verification on every method
        for (MethodNode mn : checkNode.methods) {
            if ((mn.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            try {
                analyzer.analyze(checkNode.name, mn);
            } catch (AnalyzerException ex) {
                throw new IllegalStateException("BasicVerifier failed on " + checkNode.name + "." + mn.name + mn.desc + ": " + ex.getMessage(), ex);
            }
        }
        return out;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) return mn;
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    private static FieldNode findField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) {
            if (name.equals(fn.name)) return fn;
        }
        return null;
    }

    private static boolean hasField(ClassNode cn, String name) {
        return findField(cn, name) != null;
    }

    private static void resetMethod(MethodNode mn) {
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
        if (mn.visibleLocalVariableAnnotations != null) mn.visibleLocalVariableAnnotations.clear();
        if (mn.invisibleLocalVariableAnnotations != null) mn.invisibleLocalVariableAnnotations.clear();
    }

    private static FrameNode fNew(Object[] locals, Object... stack) {
        return new FrameNode(Opcodes.F_NEW, locals.length, locals, stack.length, stack);
    }

    private static FrameNode fNew0(Object... locals) {
        return new FrameNode(Opcodes.F_NEW, locals.length, locals, 0, new Object[0]);
    }

    private static void insertBeforeReturn(InsnList insns, InsnList extra) {
        for (AbstractInsnNode n = insns.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.RETURN) {
                insns.insertBefore(n, extra);
                return;
            }
        }
        throw new IllegalStateException("No RETURN found in <clinit>");
    }

    // -------------------------------------------------------------------------
    // 1. MultiblockRecipeCategory: WeakReference<ClientLevel> element cache
    // -------------------------------------------------------------------------
    private static boolean isMbCatPatched(ClassNode cn) {
        return hasField(cn, "oalgo$elemCache");
    }

    private static byte[] patchMbCat(byte[] data) throws Exception {
        ClassNode cn = readClass(data);
        if (isMbCatPatched(cn)) return null;

        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
                "oalgo$mbFactoryId", "L" + IDENT + ";", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
                "oalgo$elemCache", "L" + MAP + ";", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$lastLevel", "L" + WEAKREF + ";", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$lastManual", "L" + WEAKREF + ";", null, null));

        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        InsnList ci = new InsnList();
        ci.add(new LdcInsnNode("immersiveengineering"));
        ci.add(new LdcInsnNode("multiblock"));
        ci.add(new MethodInsnNode(Opcodes.INVOKESTATIC, IDENT, "fromNamespaceAndPath", "(L" + STR + ";L" + STR + ";)L" + IDENT + ";", false));
        ci.add(new FieldInsnNode(Opcodes.PUTSTATIC, C_MB_CAT, "oalgo$mbFactoryId", "L" + IDENT + ";"));
        ci.add(new TypeInsnNode(Opcodes.NEW, HASHMAP));
        ci.add(new InsnNode(Opcodes.DUP));
        ci.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, HASHMAP, "<init>", "()V", false));
        ci.add(new FieldInsnNode(Opcodes.PUTSTATIC, C_MB_CAT, "oalgo$elemCache", "L" + MAP + ";"));
        insertBeforeReturn(clinit.instructions, ci);

        MethodNode draw = findMethod(cn, "draw", "(L" + IMB + ";L" + SLOTSVIEW + ";L" + GFX + ";DD)V");
        resetMethod(draw);
        InsnList il = draw.instructions;
        // locals: 0=this, 1=multiblock, 2=slots, 3=gfx, 4-5=mouseX, 6-7=mouseY, 8=lvl, 9=manual, 10=id, 11=elem, 12=factory, 13=json
        LabelNode lLvlOk = new LabelNode();
        LabelNode lManOk = new LabelNode();
        LabelNode lDoClear = new LabelNode();
        LabelNode lCheckManual = new LabelNode();
        LabelNode lCacheValid = new LabelNode();
        LabelNode lHaveElem = new LabelNode();
        LabelNode lDone = new LabelNode();

        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MC, "getInstance", "()L" + MC + ";", false));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, MC, "level", "L" + CLIENT_LVL + ";"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lLvlOk));
        il.add(new InsnNode(Opcodes.RETURN));

        il.add(lLvlOk);
        il.add(fNew0(C_MB_CAT, IMB, SLOTSVIEW, GFX, Opcodes.DOUBLE, Opcodes.DOUBLE, CLIENT_LVL));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MANUAL_HELPER, "getManual", "()L" + MANUAL_INST + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 9));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lManOk));
        il.add(new InsnNode(Opcodes.RETURN));

        il.add(lManOk);
        il.add(fNew0(C_MB_CAT, IMB, SLOTSVIEW, GFX, Opcodes.DOUBLE, Opcodes.DOUBLE, CLIENT_LVL, MANUAL_INST));
        // Invalidate cache if level or manual changed
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, C_MB_CAT, "oalgo$lastLevel", "L" + WEAKREF + ";"));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lDoClear));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, C_MB_CAT, "oalgo$lastLevel", "L" + WEAKREF + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, WEAKREF, "get", "()L" + OBJ + ";", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lDoClear));

        il.add(lCheckManual);
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, C_MB_CAT, "oalgo$lastManual", "L" + WEAKREF + ";"));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lDoClear));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, C_MB_CAT, "oalgo$lastManual", "L" + WEAKREF + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, WEAKREF, "get", "()L" + OBJ + ";", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lCacheValid));

        il.add(lDoClear);
        il.add(fNew0(C_MB_CAT, IMB, SLOTSVIEW, GFX, Opcodes.DOUBLE, Opcodes.DOUBLE, CLIENT_LVL, MANUAL_INST));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, C_MB_CAT, "oalgo$elemCache", "L" + MAP + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MAP, "clear", "()V", true));
        il.add(new TypeInsnNode(Opcodes.NEW, WEAKREF));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, WEAKREF, "<init>", "(L" + OBJ + ";)V", false));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, C_MB_CAT, "oalgo$lastLevel", "L" + WEAKREF + ";"));
        il.add(new TypeInsnNode(Opcodes.NEW, WEAKREF));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, WEAKREF, "<init>", "(L" + OBJ + ";)V", false));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, C_MB_CAT, "oalgo$lastManual", "L" + WEAKREF + ";"));

        il.add(lCacheValid);
        il.add(fNew0(C_MB_CAT, IMB, SLOTSVIEW, GFX, Opcodes.DOUBLE, Opcodes.DOUBLE, CLIENT_LVL, MANUAL_INST));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, IMB, "getUniqueName", "()L" + IDENT + ";", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 10));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, C_MB_CAT, "oalgo$elemCache", "L" + MAP + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MAP, "get", "(L" + OBJ + ";)L" + OBJ + ";", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, SPECIAL_ELEM));
        il.add(new VarInsnNode(Opcodes.ASTORE, 11));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lHaveElem));

        // Miss: build once and cache
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, C_MB_CAT, "oalgo$mbFactoryId", "L" + IDENT + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MANUAL_INST, "getElementFactory", "(L" + IDENT + ";)L" + FUNC + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 12));
        il.add(new VarInsnNode(Opcodes.ALOAD, 12));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lDone));
        il.add(new TypeInsnNode(Opcodes.NEW, JSONOBJ));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, JSONOBJ, "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 13));
        il.add(new VarInsnNode(Opcodes.ALOAD, 13));
        il.add(new LdcInsnNode("name"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IDENT, "toString", "()L" + STR + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, JSONOBJ, "addProperty", "(L" + STR + ";L" + STR + ";)V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 12));
        il.add(new VarInsnNode(Opcodes.ALOAD, 13));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, FUNC, "apply", "(L" + OBJ + ";)L" + OBJ + ";", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, SPECIAL_ELEM));
        il.add(new VarInsnNode(Opcodes.ASTORE, 11));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lDone));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, C_MB_CAT, "oalgo$elemCache", "L" + MAP + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MAP, "put", "(L" + OBJ + ";L" + OBJ + ";)L" + OBJ + ";", true));
        il.add(new InsnNode(Opcodes.POP));

        il.add(lHaveElem);
        il.add(fNew0(C_MB_CAT, IMB, SLOTSVIEW, GFX, Opcodes.DOUBLE, Opcodes.DOUBLE, CLIENT_LVL, MANUAL_INST, IDENT, SPECIAL_ELEM));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MANUAL_INST, "getGui", "()L" + MANUAL_SCREEN + ";", false));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 30));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 20));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SPECIAL_ELEM, "render", "(L" + GFX + ";L" + MANUAL_SCREEN + ";IIII)V", false));

        il.add(lDone);
        il.add(fNew0(C_MB_CAT, IMB, SLOTSVIEW, GFX, Opcodes.DOUBLE, Opcodes.DOUBLE, CLIENT_LVL, MANUAL_INST, IDENT, SPECIAL_ELEM));
        il.add(new InsnNode(Opcodes.RETURN));

        return writeAndVerify(cn);
    }

    // -------------------------------------------------------------------------
    // 2. EnergyTransferHandler: primitive double[2] limits (zero boxing/asList)
    // -------------------------------------------------------------------------
    private static boolean isEthPatched(ClassNode cn) {
        return hasField(cn, "oalgo$doubleLimitsV1");
    }

    private static byte[] patchEth(byte[] data) throws Exception {
        ClassNode cn = readClass(data);
        if (isEthPatched(cn)) return null;

        // Verify expected private limits field and update signature to HashMap<Connection, double[]>
        FieldNode limitsField = findField(cn, "limits");
        if (limitsField == null || !("L" + HASHMAP + ";").equals(limitsField.desc)) {
            throw new IllegalStateException("Unexpected EnergyTransferHandler.limits field");
        }
        limitsField.signature = "L" + HASHMAP + "<L" + CONN + ";[D>;";

        // Marker field (never allocated, compile-time constant marker)
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
                "oalgo$doubleLimitsV1", "Z", null, Boolean.TRUE));

        // 2a. Patch updateSourcesAndSinks: replace Arrays.asList(Double.valueOf(lim), Double.valueOf(lim)) with new double[]{lim, lim}
        MethodNode updateSS = findMethod(cn, "updateSourcesAndSinks", "()V");
        int putSites = 0;
        for (AbstractInsnNode n = updateSS.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD
                    && C_ETH.equals(fi.owner) && "limits".equals(fi.name)) {
                // Find the matching Arrays.asList + HashMap.put sequence
                AbstractInsnNode put = n;
                while (put != null && !(put instanceof MethodInsnNode mi && HASHMAP.equals(mi.owner) && "put".equals(mi.name))) {
                    put = put.getNext();
                }
                if (put == null) throw new IllegalStateException("limits.put not found in updateSourcesAndSinks");
                // Find aload 7 (conn) right after GETFIELD limits, then replace everything up to put with:
                // double p = limiter.getPowerLimit(); limits.put(conn, new double[]{p, p});
                AbstractInsnNode afterGetField = n.getNext();
                // Skip to ICON_2 ANEWARRAY Double
                AbstractInsnNode iconst2 = afterGetField;
                while (iconst2 != null && iconst2.getOpcode() != Opcodes.ICONST_2) {
                    iconst2 = iconst2.getNext();
                }
                if (iconst2 == null) throw new IllegalStateException("ICONST_2 not found in updateSourcesAndSinks limits.put");
                InsnList rep = new InsnList();
                // Stack currently has: limits, conn
                rep.add(new VarInsnNode(Opcodes.ALOAD, 5)); // LimitingEnergyConnector
                rep.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LCONN, "getPowerLimit", "()D", true));
                rep.add(new VarInsnNode(Opcodes.DSTORE, 8));
                rep.add(new InsnNode(Opcodes.ICONST_2));
                rep.add(new IntInsnNode(Opcodes.NEWARRAY, Opcodes.T_DOUBLE));
                rep.add(new InsnNode(Opcodes.DUP));
                rep.add(new InsnNode(Opcodes.ICONST_0));
                rep.add(new VarInsnNode(Opcodes.DLOAD, 8));
                rep.add(new InsnNode(Opcodes.DASTORE));
                rep.add(new InsnNode(Opcodes.DUP));
                rep.add(new InsnNode(Opcodes.ICONST_1));
                rep.add(new VarInsnNode(Opcodes.DLOAD, 8));
                rep.add(new InsnNode(Opcodes.DASTORE));
                // Remove from iconst2 up to (but excluding) put
                AbstractInsnNode cur = iconst2;
                while (cur != put) {
                    AbstractInsnNode nxt = cur.getNext();
                    updateSS.instructions.remove(cur);
                    cur = nxt;
                }
                updateSS.instructions.insertBefore(put, rep);
                putSites++;
                break;
            }
        }
        if (putSites != 1) {
            throw new IllegalStateException("Expected 1 limits.put site in updateSourcesAndSinks, found " + putSites);
        }

        // 2b. Rewrite resetLimits(): arr[1] = arr[0]
        MethodNode resetLimits = findMethod(cn, "resetLimits", "()V");
        resetMethod(resetLimits);
        {
            InsnList il = resetLimits.instructions;
            LabelNode lLoop = new LabelNode();
            LabelNode lEnd = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, C_ETH, "limits", "L" + HASHMAP + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, HASHMAP, "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lEnd));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, C_ETH, "limits", "L" + HASHMAP + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, HASHMAP, "values", "()L" + COLL + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, COLL, "iterator", "()L" + ITER + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(lLoop);
            il.add(fNew0(C_ETH, ITER));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lEnd));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "next", "()L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "[D"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.DALOAD));
            il.add(new InsnNode(Opcodes.DASTORE));
            il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
            il.add(lEnd);
            il.add(fNew0(C_ETH));
            il.add(new InsnNode(Opcodes.RETURN));
        }

        // Remove dead lambda$resetLimits$0 if present (previously read List<Double>)
        cn.methods.removeIf(m -> "lambda$resetLimits$0".equals(m.name));

        // 2c. Rewrite transferPower(): empty fast-exit + single HashMap.get + in-place double[1] update
        MethodNode tp = findMethod(cn, "transferPower", "()V");
        resetMethod(tp);
        {
            InsnList il = tp.instructions;
            // locals:
            // 0=this, 1=srcIt, 2=srcEntry, 3=srcCP, 4=srcConn, 5=avail(I), 6-7=totalOut(D), 8=outputs(ArrayList),
            // 9=sinkIt, 10=sinkPath, 11=sinkConn, 12=req(I), 13-14=minLimit(D), 15=limitArr([D),
            // 16=conns([Conn), 17=connsLen(I), 18=ci(I), 19=conn, 20=entry([D), 21-22=m(D)
            // After conn loop:
            // 16=delivered(I), 17-18=toTake(D)
            // Second loop (outputs):
            // 9-10=ratio(D), 11=outIt, 12=outData, 13=path, 14-15=sent(D), 16-17=mult(D),
            // 18=curCP, 19=conns([Conn), 20=connsLen(I), 21=ci(I), 22=conn, 23-24=thru(D), 25=passConn
            LabelNode lSrcLoop = new LabelNode();
            LabelNode lSrcEnd = new LabelNode();
            LabelNode lHasAvail = new LabelNode();
            LabelNode lSinkLoop = new LabelNode();
            LabelNode lSinkEnd = new LabelNode();
            LabelNode lHasReq = new LabelNode();
            LabelNode lConnLoop = new LabelNode();
            LabelNode lConnNext = new LabelNode();
            LabelNode lConnEnd = new LabelNode();
            LabelNode lHasDeliv = new LabelNode();
            LabelNode lNoLimit = new LabelNode();
            LabelNode lDoSend = new LabelNode();
            LabelNode lOutLoop = new LabelNode();
            LabelNode lOutEnd = new LabelNode();
            LabelNode lOutConnLoop = new LabelNode();
            LabelNode lOutConnNext = new LabelNode();
            LabelNode lOutConnEnd = new LabelNode();
            LabelNode lExtractFull = new LabelNode();
            LabelNode lSrcContinue = new LabelNode();

            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, C_ETH, "updateSourcesAndSinks", "()V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, C_ETH, "transferPaths", "L" + LIST + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "isEmpty", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFNE, lSrcEnd));

            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, C_ETH, "transferPaths", "L" + LIST + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "iterator", "()L" + ITER + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));

            il.add(lSrcLoop);
            il.add(fNew0(C_ETH, ITER));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lSrcEnd));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "next", "()L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, SINK_PATHS_SRC));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SINK_PATHS_SRC, "sourceCP", "()L" + CP + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SINK_PATHS_SRC, "sourceConnector", "()L" + ECONN + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ECONN, "getAvailableEnergy", "()I", true));
            il.add(new VarInsnNode(Opcodes.ISTORE, 5));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new JumpInsnNode(Opcodes.IFGT, lHasAvail));
            il.add(new JumpInsnNode(Opcodes.GOTO, lSrcLoop));

            il.add(lHasAvail);
            il.add(fNew0(C_ETH, ITER, SINK_PATHS_SRC, CP, ECONN, Opcodes.INTEGER));
            il.add(new InsnNode(Opcodes.DCONST_0));
            il.add(new VarInsnNode(Opcodes.DSTORE, 6));
            il.add(new TypeInsnNode(Opcodes.NEW, ARRAYLIST));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SINK_PATHS_SRC, "paths", "()L" + LIST + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "size", "()I", true));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ARRAYLIST, "<init>", "(I)V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 8));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SINK_PATHS_SRC, "paths", "()L" + LIST + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "iterator", "()L" + ITER + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 9));

            il.add(lSinkLoop);
            il.add(fNew0(C_ETH, ITER, SINK_PATHS_SRC, CP, ECONN, Opcodes.INTEGER, Opcodes.DOUBLE, LIST, ITER));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lSinkEnd));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "next", "()L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, SINK_PATH));
            il.add(new VarInsnNode(Opcodes.ASTORE, 10));
            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SINK_PATH, "sinkConnector", "()L" + ECONN + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 11));
            il.add(new VarInsnNode(Opcodes.ALOAD, 11));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ECONN, "getRequestedEnergy", "()I", true));
            il.add(new VarInsnNode(Opcodes.ISTORE, 12));
            il.add(new VarInsnNode(Opcodes.ILOAD, 12));
            il.add(new JumpInsnNode(Opcodes.IFGT, lHasReq));
            il.add(new JumpInsnNode(Opcodes.GOTO, lSinkLoop));

            il.add(lHasReq);
            il.add(fNew0(C_ETH, ITER, SINK_PATHS_SRC, CP, ECONN, Opcodes.INTEGER, Opcodes.DOUBLE, LIST, ITER, SINK_PATH, ECONN, Opcodes.INTEGER));
            il.add(new LdcInsnNode(Double.MAX_VALUE));
            il.add(new VarInsnNode(Opcodes.DSTORE, 13));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new VarInsnNode(Opcodes.ASTORE, 15));
            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SINK_PATH, "pathTo", "()L" + PATH + ";", false));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, PATH, "conns", "[L" + CONN + ";"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 16));
            il.add(new VarInsnNode(Opcodes.ALOAD, 16));
            il.add(new InsnNode(Opcodes.ARRAYLENGTH));
            il.add(new VarInsnNode(Opcodes.ISTORE, 17));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 18));

            il.add(lConnLoop);
            il.add(fNew0(C_ETH, ITER, SINK_PATHS_SRC, CP, ECONN, Opcodes.INTEGER, Opcodes.DOUBLE, LIST, ITER, SINK_PATH, ECONN, Opcodes.INTEGER, Opcodes.DOUBLE, "[D", "[L" + CONN + ";", Opcodes.INTEGER, Opcodes.INTEGER));
            il.add(new VarInsnNode(Opcodes.ILOAD, 18));
            il.add(new VarInsnNode(Opcodes.ILOAD, 17));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lConnEnd));
            il.add(new VarInsnNode(Opcodes.ALOAD, 16));
            il.add(new VarInsnNode(Opcodes.ILOAD, 18));
            il.add(new InsnNode(Opcodes.AALOAD));
            il.add(new VarInsnNode(Opcodes.ASTORE, 19));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, C_ETH, "limits", "L" + HASHMAP + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 19));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, HASHMAP, "get", "(L" + OBJ + ";)L" + OBJ + ";", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "[D"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 20));
            il.add(new VarInsnNode(Opcodes.ALOAD, 20));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lConnNext));
            il.add(new VarInsnNode(Opcodes.ALOAD, 20));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.DALOAD));
            il.add(new VarInsnNode(Opcodes.DLOAD, 13));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(DD)D", false));
            il.add(new VarInsnNode(Opcodes.DSTORE, 21));
            il.add(new VarInsnNode(Opcodes.DLOAD, 21));
            il.add(new VarInsnNode(Opcodes.DLOAD, 13));
            il.add(new InsnNode(Opcodes.DCMPG));
            il.add(new JumpInsnNode(Opcodes.IFGE, lConnNext));
            il.add(new VarInsnNode(Opcodes.ALOAD, 20));
            il.add(new VarInsnNode(Opcodes.ASTORE, 15));
            il.add(new VarInsnNode(Opcodes.DLOAD, 21));
            il.add(new VarInsnNode(Opcodes.DSTORE, 13));

            il.add(lConnNext);
            il.add(fNew0(C_ETH, ITER, SINK_PATHS_SRC, CP, ECONN, Opcodes.INTEGER, Opcodes.DOUBLE, LIST, ITER, SINK_PATH, ECONN, Opcodes.INTEGER, Opcodes.DOUBLE, "[D", "[L" + CONN + ";", Opcodes.INTEGER, Opcodes.INTEGER));
            il.add(new IincInsnNode(18, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lConnLoop));

            il.add(lConnEnd);
            il.add(fNew0(C_ETH, ITER, SINK_PATHS_SRC, CP, ECONN, Opcodes.INTEGER, Opcodes.DOUBLE, LIST, ITER, SINK_PATH, ECONN, Opcodes.INTEGER, Opcodes.DOUBLE, "[D"));
            il.add(new VarInsnNode(Opcodes.ILOAD, 12));
            il.add(new InsnNode(Opcodes.I2D));
            il.add(new VarInsnNode(Opcodes.DLOAD, 13));
            il.add(new InsnNode(Opcodes.DCONST_1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SINK_PATH, "pathTo", "()L" + PATH + ";", false));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, PATH, "loss", "D"));
            il.add(new InsnNode(Opcodes.DSUB));
            il.add(new InsnNode(Opcodes.DMUL));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(DD)D", false));
            il.add(new InsnNode(Opcodes.D2I));
            il.add(new VarInsnNode(Opcodes.ISTORE, 16));
            il.add(new VarInsnNode(Opcodes.ILOAD, 16));
            il.add(new JumpInsnNode(Opcodes.IFGT, lHasDeliv));
            il.add(new JumpInsnNode(Opcodes.GOTO, lSinkLoop));

            il.add(lHasDeliv);
            il.add(fNew0(C_ETH, ITER, SINK_PATHS_SRC, CP, ECONN, Opcodes.INTEGER, Opcodes.DOUBLE, LIST, ITER, SINK_PATH, ECONN, Opcodes.INTEGER, Opcodes.DOUBLE, "[D", Opcodes.INTEGER));
            il.add(new VarInsnNode(Opcodes.ILOAD, 16));
            il.add(new InsnNode(Opcodes.I2D));
            il.add(new InsnNode(Opcodes.DCONST_1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SINK_PATH, "pathTo", "()L" + PATH + ";", false));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, PATH, "loss", "D"));
            il.add(new InsnNode(Opcodes.DSUB));
            il.add(new InsnNode(Opcodes.DDIV));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new InsnNode(Opcodes.I2D));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(DD)D", false));
            il.add(new VarInsnNode(Opcodes.DSTORE, 17));
            il.add(new VarInsnNode(Opcodes.ALOAD, 15));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lNoLimit));
            // In-place primitive update: limitArr[1] = minLimit - Math.min(toTake, Math.max(0.0, avail - totalOut))
            il.add(new VarInsnNode(Opcodes.ALOAD, 15));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new VarInsnNode(Opcodes.DLOAD, 13));
            il.add(new VarInsnNode(Opcodes.DLOAD, 17));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new InsnNode(Opcodes.I2D));
            il.add(new VarInsnNode(Opcodes.DLOAD, 6));
            il.add(new InsnNode(Opcodes.DSUB));
            il.add(new InsnNode(Opcodes.DCONST_0));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(DD)D", false));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(DD)D", false));
            il.add(new InsnNode(Opcodes.DSUB));
            il.add(new InsnNode(Opcodes.DASTORE));

            il.add(lNoLimit);
            il.add(fNew0(C_ETH, ITER, SINK_PATHS_SRC, CP, ECONN, Opcodes.INTEGER, Opcodes.DOUBLE, LIST, ITER, SINK_PATH, ECONN, Opcodes.INTEGER, Opcodes.DOUBLE, "[D", Opcodes.INTEGER, Opcodes.DOUBLE));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new TypeInsnNode(Opcodes.NEW, OUT_DATA));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.DLOAD, 17));
            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SINK_PATH, "pathTo", "()L" + PATH + ";", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 11));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, OUT_DATA, "<init>", "(DL" + PATH + ";L" + ECONN + ";)V", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "add", "(L" + OBJ + ";)Z", true));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new VarInsnNode(Opcodes.DLOAD, 6));
            il.add(new VarInsnNode(Opcodes.DLOAD, 17));
            il.add(new InsnNode(Opcodes.DADD));
            il.add(new VarInsnNode(Opcodes.DSTORE, 6));
            il.add(new JumpInsnNode(Opcodes.GOTO, lSinkLoop));

            il.add(lSinkEnd);
            il.add(fNew0(C_ETH, ITER, SINK_PATHS_SRC, CP, ECONN, Opcodes.INTEGER, Opcodes.DOUBLE, LIST));
            il.add(new VarInsnNode(Opcodes.DLOAD, 6));
            il.add(new InsnNode(Opcodes.DCONST_0));
            il.add(new InsnNode(Opcodes.DCMPL));
            il.add(new JumpInsnNode(Opcodes.IFNE, lDoSend));
            il.add(new JumpInsnNode(Opcodes.GOTO, lSrcLoop));

            il.add(lDoSend);
            il.add(fNew0(C_ETH, ITER, SINK_PATHS_SRC, CP, ECONN, Opcodes.INTEGER, Opcodes.DOUBLE, LIST));
            il.add(new InsnNode(Opcodes.DCONST_1));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new InsnNode(Opcodes.I2D));
            il.add(new VarInsnNode(Opcodes.DLOAD, 6));
            il.add(new InsnNode(Opcodes.DDIV));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(DD)D", false));
            il.add(new VarInsnNode(Opcodes.DSTORE, 9));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "iterator", "()L" + ITER + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 11));

            il.add(lOutLoop);
            il.add(fNew0(C_ETH, ITER, SINK_PATHS_SRC, CP, ECONN, Opcodes.INTEGER, Opcodes.DOUBLE, LIST, Opcodes.DOUBLE, ITER));
            il.add(new VarInsnNode(Opcodes.ALOAD, 11));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lOutEnd));
            il.add(new VarInsnNode(Opcodes.ALOAD, 11));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "next", "()L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, OUT_DATA));
            il.add(new VarInsnNode(Opcodes.ASTORE, 12));
            il.add(new VarInsnNode(Opcodes.ALOAD, 12));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OUT_DATA, "path", "()L" + PATH + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 13));
            il.add(new VarInsnNode(Opcodes.DLOAD, 9));
            il.add(new VarInsnNode(Opcodes.ALOAD, 12));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OUT_DATA, "amount", "()D", false));
            il.add(new InsnNode(Opcodes.DMUL));
            il.add(new VarInsnNode(Opcodes.DSTORE, 14));
            il.add(new InsnNode(Opcodes.DCONST_1));
            il.add(new VarInsnNode(Opcodes.DSTORE, 16));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ASTORE, 18));
            il.add(new VarInsnNode(Opcodes.ALOAD, 13));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, PATH, "conns", "[L" + CONN + ";"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 19));
            il.add(new VarInsnNode(Opcodes.ALOAD, 19));
            il.add(new InsnNode(Opcodes.ARRAYLENGTH));
            il.add(new VarInsnNode(Opcodes.ISTORE, 20));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 21));

            il.add(lOutConnLoop);
            il.add(fNew0(C_ETH, ITER, SINK_PATHS_SRC, CP, ECONN, Opcodes.INTEGER, Opcodes.DOUBLE, LIST, Opcodes.DOUBLE, ITER, OUT_DATA, PATH, Opcodes.DOUBLE, Opcodes.DOUBLE, CP, "[L" + CONN + ";", Opcodes.INTEGER, Opcodes.INTEGER));
            il.add(new VarInsnNode(Opcodes.ILOAD, 21));
            il.add(new VarInsnNode(Opcodes.ILOAD, 20));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lOutConnEnd));
            il.add(new VarInsnNode(Opcodes.ALOAD, 19));
            il.add(new VarInsnNode(Opcodes.ILOAD, 21));
            il.add(new InsnNode(Opcodes.AALOAD));
            il.add(new VarInsnNode(Opcodes.ASTORE, 22));
            il.add(new VarInsnNode(Opcodes.ALOAD, 22));
            il.add(new VarInsnNode(Opcodes.ALOAD, 18));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CONN, "getOtherEnd", "(L" + CP + ";)L" + CP + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 18));
            il.add(new VarInsnNode(Opcodes.DLOAD, 16));
            il.add(new InsnNode(Opcodes.DCONST_1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 22));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, C_ETH, "getBasicLoss", "(L" + CONN + ";)D", false));
            il.add(new InsnNode(Opcodes.DSUB));
            il.add(new InsnNode(Opcodes.DMUL));
            il.add(new VarInsnNode(Opcodes.DSTORE, 16));
            il.add(new VarInsnNode(Opcodes.DLOAD, 14));
            il.add(new VarInsnNode(Opcodes.DLOAD, 16));
            il.add(new InsnNode(Opcodes.DMUL));
            il.add(new VarInsnNode(Opcodes.DSTORE, 23));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, C_ETH, "transferredNextTick", "L" + O2D_MAP + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 22));
            il.add(new VarInsnNode(Opcodes.DLOAD, 23));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, O2D_MAP, "addTo", "(L" + OBJ + ";D)D", false));
            il.add(new InsnNode(Opcodes.POP2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 18));
            il.add(new VarInsnNode(Opcodes.ALOAD, 13));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, PATH, "end", "L" + CP + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CP, "equals", "(L" + OBJ + ";)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lOutConnNext));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, C_ETH, "localNet", "L" + LOCAL_NET + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 18));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LOCAL_NET, "getConnector", "(L" + CP + ";)Lblusunrize/immersiveengineering/api/wires/IImmersiveConnectable;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 25));
            il.add(new VarInsnNode(Opcodes.ALOAD, 25));
            il.add(new TypeInsnNode(Opcodes.INSTANCEOF, ECONN));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lOutConnNext));
            il.add(new VarInsnNode(Opcodes.ALOAD, 25));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, ECONN));
            il.add(new VarInsnNode(Opcodes.DLOAD, 23));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ECONN, "onEnergyPassedThrough", "(D)V", true));

            il.add(lOutConnNext);
            il.add(fNew0(C_ETH, ITER, SINK_PATHS_SRC, CP, ECONN, Opcodes.INTEGER, Opcodes.DOUBLE, LIST, Opcodes.DOUBLE, ITER, OUT_DATA, PATH, Opcodes.DOUBLE, Opcodes.DOUBLE, CP, "[L" + CONN + ";", Opcodes.INTEGER, Opcodes.INTEGER));
            il.add(new IincInsnNode(21, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lOutConnLoop));

            il.add(lOutConnEnd);
            il.add(fNew0(C_ETH, ITER, SINK_PATHS_SRC, CP, ECONN, Opcodes.INTEGER, Opcodes.DOUBLE, LIST, Opcodes.DOUBLE, ITER, OUT_DATA, PATH, Opcodes.DOUBLE, Opcodes.DOUBLE, CP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 12));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, OUT_DATA, "output", "L" + ECONN + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.DLOAD, 14));
            il.add(new VarInsnNode(Opcodes.DLOAD, 16));
            il.add(new InsnNode(Opcodes.DMUL));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, C_ETH, "ceilIfClose", "(D)I", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ECONN, "insertEnergy", "(I)V", true));
            il.add(new JumpInsnNode(Opcodes.GOTO, lOutLoop));

            il.add(lOutEnd);
            il.add(fNew0(C_ETH, ITER, SINK_PATHS_SRC, CP, ECONN, Opcodes.INTEGER, Opcodes.DOUBLE, LIST, Opcodes.DOUBLE));
            il.add(new VarInsnNode(Opcodes.DLOAD, 9));
            il.add(new InsnNode(Opcodes.DCONST_1));
            il.add(new InsnNode(Opcodes.DCMPG));
            il.add(new JumpInsnNode(Opcodes.IFGE, lExtractFull));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ECONN, "extractEnergy", "(I)V", true));
            il.add(new JumpInsnNode(Opcodes.GOTO, lSrcContinue));

            il.add(lExtractFull);
            il.add(fNew0(C_ETH, ITER, SINK_PATHS_SRC, CP, ECONN, Opcodes.INTEGER, Opcodes.DOUBLE, LIST, Opcodes.DOUBLE));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new VarInsnNode(Opcodes.DLOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/util/Mth", "ceil", "(D)I", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ECONN, "extractEnergy", "(I)V", true));

            il.add(lSrcContinue);
            il.add(fNew0(C_ETH, ITER, SINK_PATHS_SRC, CP, ECONN, Opcodes.INTEGER, Opcodes.DOUBLE, LIST, Opcodes.DOUBLE));
            il.add(new JumpInsnNode(Opcodes.GOTO, lSrcLoop));

            il.add(lSrcEnd);
            il.add(fNew0(C_ETH));
            il.add(new InsnNode(Opcodes.RETURN));
        }

        return writeAndVerify(cn);
    }

    // -------------------------------------------------------------------------
    // 3. ClocheRecipe: reload-safe single-volatile-snapshot Item -> ClocheRecipe[] index
    // -------------------------------------------------------------------------
    private static boolean isClochePatched(ClassNode cn) {
        return hasField(cn, "oalgo$index");
    }

    private static byte[] patchClocheClean(byte[] data) throws Exception {
        ClassNode cn = readClass(data);
        if (isClochePatched(cn)) return null;

        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC,
                "oalgo$index", "[L" + OBJ + ";", null, null));

        MethodNode build = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$buildIndex", "(L" + LIST + ";)[L" + OBJ + ";", null, null);
        {
            InsnList il = build.instructions;
            LabelNode lOuter = new LabelNode();
            LabelNode lOuterEnd = new LabelNode();
            LabelNode lCustom = new LabelNode();
            LabelNode lFallback = new LabelNode();
            LabelNode lValuesLoop = new LabelNode();
            LabelNode lValuesNext = new LabelNode();
            LabelNode lCustomLoop = new LabelNode();
            LabelNode lCustomHasLst = new LabelNode();
            LabelNode lCustomCheckDup = new LabelNode();
            LabelNode lOuterNext = new LabelNode();
            LabelNode lSimpleHasLst = new LabelNode();
            LabelNode lSimpleCheckDup = new LabelNode();
            LabelNode lEntryLoop = new LabelNode();
            LabelNode lEntryEnd = new LabelNode();
            LabelNode lCatchCustom = new LabelNode();
            LabelNode lCustomAfterTry = new LabelNode();
            LabelNode lTryStart = new LabelNode();
            LabelNode lTryEnd = new LabelNode();

            il.add(new TypeInsnNode(Opcodes.NEW, HASHMAP));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, HASHMAP, "<init>", "()V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "size", "()I", true));
            il.add(new VarInsnNode(Opcodes.ISTORE, 2));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 3));

            il.add(lOuter);
            il.add(fNew0(LIST, HASHMAP, Opcodes.INTEGER, Opcodes.INTEGER));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lOuterEnd));

            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "get", "(I)L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, RHOLDER));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RHOLDER, "value", "()Lnet/minecraft/world/item/crafting/Recipe;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, C_CLOCHE));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, C_CLOCHE, "seed", "L" + ING + ";"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));

            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ING, "isCustom", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lCustom));

            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ING, "getValues", "()L" + HOLDERSET + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, HOLDERSET, "isBound", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lFallback));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, HOLDERSET, "size", "()I", true));
            il.add(new VarInsnNode(Opcodes.ISTORE, 7));
            il.add(new VarInsnNode(Opcodes.ILOAD, 7));
            il.add(new JumpInsnNode(Opcodes.IFLE, lOuterNext));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 8));

            il.add(lValuesLoop);
            il.add(fNew0(LIST, HASHMAP, Opcodes.INTEGER, Opcodes.INTEGER, C_CLOCHE, ING, HOLDERSET, Opcodes.INTEGER, Opcodes.INTEGER));
            il.add(new VarInsnNode(Opcodes.ILOAD, 8));
            il.add(new VarInsnNode(Opcodes.ILOAD, 7));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lOuterNext));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new VarInsnNode(Opcodes.ILOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, HOLDERSET, "get", "(I)L" + HOLDER + ";", true));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, HOLDER, "value", "()L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, ITEM));
            il.add(new VarInsnNode(Opcodes.ASTORE, 9));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, HASHMAP, "get", "(L" + OBJ + ";)L" + OBJ + ";", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, ARRAYLIST));
            il.add(new VarInsnNode(Opcodes.ASTORE, 10));
            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, lSimpleHasLst));
            il.add(new TypeInsnNode(Opcodes.NEW, ARRAYLIST));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new InsnNode(Opcodes.ICONST_4));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ARRAYLIST, "<init>", "(I)V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 10));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, HASHMAP, "put", "(L" + OBJ + ";L" + OBJ + ";)L" + OBJ + ";", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(lSimpleHasLst);
            il.add(fNew0(LIST, HASHMAP, Opcodes.INTEGER, Opcodes.INTEGER, C_CLOCHE, ING, HOLDERSET, Opcodes.INTEGER, Opcodes.INTEGER, ITEM, ARRAYLIST));
            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ARRAYLIST, "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lSimpleCheckDup));
            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ARRAYLIST, "size", "()I", false));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.ISUB));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ARRAYLIST, "get", "(I)L" + OBJ + ";", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lValuesNext));
            il.add(lSimpleCheckDup);
            il.add(fNew0(LIST, HASHMAP, Opcodes.INTEGER, Opcodes.INTEGER, C_CLOCHE, ING, HOLDERSET, Opcodes.INTEGER, Opcodes.INTEGER, ITEM, ARRAYLIST));
            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ARRAYLIST, "add", "(L" + OBJ + ";)Z", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(lValuesNext);
            il.add(fNew0(LIST, HASHMAP, Opcodes.INTEGER, Opcodes.INTEGER, C_CLOCHE, ING, HOLDERSET, Opcodes.INTEGER, Opcodes.INTEGER));
            il.add(new IincInsnNode(8, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lValuesLoop));

            il.add(lCustom);
            il.add(fNew0(LIST, HASHMAP, Opcodes.INTEGER, Opcodes.INTEGER, C_CLOCHE, ING));
            il.add(lTryStart);
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ING, "items", "()L" + STREAM + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, STREAM, "iterator", "()L" + ITER + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 6));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 7));

            il.add(lCustomLoop);
            il.add(fNew0(LIST, HASHMAP, Opcodes.INTEGER, Opcodes.INTEGER, C_CLOCHE, ING, ITER, Opcodes.INTEGER));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lCustomAfterTry));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "next", "()L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, HOLDER));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, HOLDER, "value", "()L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, ITEM));
            il.add(new VarInsnNode(Opcodes.ASTORE, 9));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new VarInsnNode(Opcodes.ISTORE, 7));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, HASHMAP, "get", "(L" + OBJ + ";)L" + OBJ + ";", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, ARRAYLIST));
            il.add(new VarInsnNode(Opcodes.ASTORE, 10));
            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, lCustomHasLst));
            il.add(new TypeInsnNode(Opcodes.NEW, ARRAYLIST));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new InsnNode(Opcodes.ICONST_4));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ARRAYLIST, "<init>", "(I)V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 10));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, HASHMAP, "put", "(L" + OBJ + ";L" + OBJ + ";)L" + OBJ + ";", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(lCustomHasLst);
            il.add(fNew0(LIST, HASHMAP, Opcodes.INTEGER, Opcodes.INTEGER, C_CLOCHE, ING, ITER, Opcodes.INTEGER, Opcodes.TOP, ITEM, ARRAYLIST));
            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ARRAYLIST, "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lCustomCheckDup));
            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ARRAYLIST, "size", "()I", false));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.ISUB));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ARRAYLIST, "get", "(I)L" + OBJ + ";", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lCustomLoop));
            il.add(lCustomCheckDup);
            il.add(fNew0(LIST, HASHMAP, Opcodes.INTEGER, Opcodes.INTEGER, C_CLOCHE, ING, ITER, Opcodes.INTEGER, Opcodes.TOP, ITEM, ARRAYLIST));
            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ARRAYLIST, "add", "(L" + OBJ + ";)Z", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new JumpInsnNode(Opcodes.GOTO, lCustomLoop));

            il.add(lCustomAfterTry);
            il.add(fNew0(LIST, HASHMAP, Opcodes.INTEGER, Opcodes.INTEGER, C_CLOCHE, ING, ITER, Opcodes.INTEGER));
            il.add(lTryEnd);
            il.add(new VarInsnNode(Opcodes.ILOAD, 7));
            il.add(new JumpInsnNode(Opcodes.IFNE, lOuterNext));
            il.add(new JumpInsnNode(Opcodes.GOTO, lFallback));

            il.add(lCatchCustom);
            il.add(fNew(new Object[]{LIST, HASHMAP, Opcodes.INTEGER, Opcodes.INTEGER, C_CLOCHE, ING}, "java/lang/Throwable"));
            il.add(new InsnNode(Opcodes.POP));
            il.add(lFallback);
            il.add(fNew0(LIST, HASHMAP, Opcodes.INTEGER, Opcodes.INTEGER));
            il.add(new InsnNode(Opcodes.ICONST_2));
            il.add(new TypeInsnNode(Opcodes.ANEWARRAY, OBJ));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.AASTORE));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new InsnNode(Opcodes.AASTORE));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, C_CLOCHE, "oalgo$index", "[L" + OBJ + ";"));
            il.add(new InsnNode(Opcodes.ARETURN));

            build.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatchCustom, "java/lang/Throwable"));

            il.add(lOuterNext);
            il.add(fNew0(LIST, HASHMAP, Opcodes.INTEGER, Opcodes.INTEGER));
            il.add(new IincInsnNode(3, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lOuter));

            il.add(lOuterEnd);
            il.add(fNew0(LIST, HASHMAP, Opcodes.INTEGER, Opcodes.INTEGER));
            il.add(new TypeInsnNode(Opcodes.NEW, HASHMAP));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, HASHMAP, "size", "()I", false));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, HASHMAP, "<init>", "(I)V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, HASHMAP, "entrySet", "()Ljava/util/Set;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "iterator", "()L" + ITER + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));

            il.add(lEntryLoop);
            il.add(fNew0(LIST, HASHMAP, HASHMAP, ITER));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lEntryEnd));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "next", "()L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Map$Entry"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getValue", "()L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, ARRAYLIST));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getKey", "()L" + OBJ + ";", true));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ARRAYLIST, "size", "()I", false));
            il.add(new TypeInsnNode(Opcodes.ANEWARRAY, C_CLOCHE));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ARRAYLIST, "toArray", "([L" + OBJ + ";)[L" + OBJ + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, HASHMAP, "put", "(L" + OBJ + ";L" + OBJ + ";)L" + OBJ + ";", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new JumpInsnNode(Opcodes.GOTO, lEntryLoop));

            il.add(lEntryEnd);
            il.add(fNew0(LIST, HASHMAP, HASHMAP, ITER));
            il.add(new InsnNode(Opcodes.ICONST_2));
            il.add(new TypeInsnNode(Opcodes.ANEWARRAY, OBJ));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.AASTORE));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new InsnNode(Opcodes.AASTORE));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, C_CLOCHE, "oalgo$index", "[L" + OBJ + ";"));
            il.add(new InsnNode(Opcodes.ARETURN));
        }
        cn.methods.add(build);

        MethodNode find = findMethod(cn, "findRecipe",
                "(L" + LEVEL + ";L" + ITEMSTACK + ";L" + ITEMSTACK + ";L" + FLUIDSTACK + ";L" + C_CLOCHE + ";)L" + C_CLOCHE + ";");
        resetMethod(find);
        {
            InsnList il = find.instructions;
            LabelNode lNonEmpty = new LabelNode();
            LabelNode lScan = new LabelNode();
            LabelNode lSnapOk = new LabelNode();
            LabelNode lRebuild = new LabelNode();
            LabelNode lFullScan = new LabelNode();
            LabelNode lBucketLoop = new LabelNode();
            LabelNode lBucketNext = new LabelNode();
            LabelNode lFullLoop = new LabelNode();
            LabelNode lFullNext = new LabelNode();
            LabelNode lRetNull = new LabelNode();

            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEMSTACK, "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lRetNull));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEMSTACK, "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lNonEmpty));
            il.add(lRetNull);
            il.add(fNew0(LEVEL, ITEMSTACK, ITEMSTACK, FLUIDSTACK, C_CLOCHE));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new InsnNode(Opcodes.ARETURN));

            il.add(lNonEmpty);
            il.add(fNew0(LEVEL, ITEMSTACK, ITEMSTACK, FLUIDSTACK, C_CLOCHE));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lScan));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, C_CLOCHE, "matches", "(L" + ITEMSTACK + ";L" + ITEMSTACK + ";L" + FLUIDSTACK + ";)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lScan));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new InsnNode(Opcodes.ARETURN));

            il.add(lScan);
            il.add(fNew0(LEVEL, ITEMSTACK, ITEMSTACK, FLUIDSTACK, C_CLOCHE));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, C_CLOCHE, "RECIPES", "L" + CACHED_RCPS + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CACHED_RCPS, "getRecipes", "(L" + LEVEL + ";)L" + LIST + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, C_CLOCHE, "oalgo$index", "[L" + OBJ + ";"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lRebuild));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.AALOAD));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lSnapOk));

            il.add(lRebuild);
            il.add(fNew0(LEVEL, ITEMSTACK, ITEMSTACK, FLUIDSTACK, C_CLOCHE, LIST, "[L" + OBJ + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, C_CLOCHE, "oalgo$buildIndex", "(L" + LIST + ";)[L" + OBJ + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 6));

            il.add(lSnapOk);
            il.add(fNew0(LEVEL, ITEMSTACK, ITEMSTACK, FLUIDSTACK, C_CLOCHE, LIST, "[L" + OBJ + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.AALOAD));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, MAP));
            il.add(new VarInsnNode(Opcodes.ASTORE, 7));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lFullScan));

            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEMSTACK, "getItem", "()L" + ITEM + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MAP, "get", "(L" + OBJ + ";)L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "[L" + C_CLOCHE + ";"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 8));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lRetNull));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 9));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new InsnNode(Opcodes.ARRAYLENGTH));
            il.add(new VarInsnNode(Opcodes.ISTORE, 10));

            il.add(lBucketLoop);
            il.add(fNew0(LEVEL, ITEMSTACK, ITEMSTACK, FLUIDSTACK, C_CLOCHE, LIST, "[L" + OBJ + ";", MAP, "[L" + C_CLOCHE + ";", Opcodes.INTEGER, Opcodes.INTEGER));
            il.add(new VarInsnNode(Opcodes.ILOAD, 9));
            il.add(new VarInsnNode(Opcodes.ILOAD, 10));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lRetNull));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new VarInsnNode(Opcodes.ILOAD, 9));
            il.add(new InsnNode(Opcodes.AALOAD));
            il.add(new VarInsnNode(Opcodes.ASTORE, 11));
            il.add(new VarInsnNode(Opcodes.ALOAD, 11));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, C_CLOCHE, "matches", "(L" + ITEMSTACK + ";L" + ITEMSTACK + ";L" + FLUIDSTACK + ";)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lBucketNext));
            il.add(new VarInsnNode(Opcodes.ALOAD, 11));
            il.add(new InsnNode(Opcodes.ARETURN));

            il.add(lBucketNext);
            il.add(fNew0(LEVEL, ITEMSTACK, ITEMSTACK, FLUIDSTACK, C_CLOCHE, LIST, "[L" + OBJ + ";", MAP, "[L" + C_CLOCHE + ";", Opcodes.INTEGER, Opcodes.INTEGER));
            il.add(new IincInsnNode(9, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lBucketLoop));

            il.add(lFullScan);
            il.add(fNew0(LEVEL, ITEMSTACK, ITEMSTACK, FLUIDSTACK, C_CLOCHE, LIST, "[L" + OBJ + ";", MAP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "size", "()I", true));
            il.add(new VarInsnNode(Opcodes.ISTORE, 8));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 9));

            il.add(lFullLoop);
            il.add(fNew0(LEVEL, ITEMSTACK, ITEMSTACK, FLUIDSTACK, C_CLOCHE, LIST, "[L" + OBJ + ";", MAP, Opcodes.INTEGER, Opcodes.INTEGER));
            il.add(new VarInsnNode(Opcodes.ILOAD, 9));
            il.add(new VarInsnNode(Opcodes.ILOAD, 8));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lRetNull));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new VarInsnNode(Opcodes.ILOAD, 9));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "get", "(I)L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, RHOLDER));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RHOLDER, "value", "()Lnet/minecraft/world/item/crafting/Recipe;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, C_CLOCHE));
            il.add(new VarInsnNode(Opcodes.ASTORE, 10));
            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, C_CLOCHE, "matches", "(L" + ITEMSTACK + ";L" + ITEMSTACK + ";L" + FLUIDSTACK + ";)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lFullNext));
            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new InsnNode(Opcodes.ARETURN));

            il.add(lFullNext);
            il.add(fNew0(LEVEL, ITEMSTACK, ITEMSTACK, FLUIDSTACK, C_CLOCHE, LIST, "[L" + OBJ + ";", MAP, Opcodes.INTEGER, Opcodes.INTEGER));
            il.add(new IincInsnNode(9, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lFullLoop));
        }

        return writeAndVerify(cn);
    }

    // -------------------------------------------------------------------------
    // 4. IERecipeMissMemo: FIFO single eviction + destreamed copy helpers
    // -------------------------------------------------------------------------
    private static boolean isMissPatched(ClassNode cn) {
        for (MethodNode mn : cn.methods) {
            if ("oalgo$copyItems".equals(mn.name)) return true;
        }
        return false;
    }

    private static byte[] patchMiss(byte[] data) throws Exception {
        ClassNode cn = readClass(data);
        if (isMissPatched(cn)) return null;

        // private static List<ItemStack> oalgo$copyItems(List<ItemStack> src)
        MethodNode copyItems = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$copyItems", "(L" + LIST + ";)L" + LIST + ";", null, null);
        {
            InsnList il = copyItems.instructions;
            LabelNode lNonEmpty = new LabelNode();
            LabelNode lLoop = new LabelNode();
            LabelNode lEnd = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "size", "()I", true));
            il.add(new VarInsnNode(Opcodes.ISTORE, 1));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNE, lNonEmpty));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, LIST, "of", "()L" + LIST + ";", true));
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(lNonEmpty);
            il.add(fNew0(LIST, Opcodes.INTEGER));
            il.add(new TypeInsnNode(Opcodes.NEW, ARRAYLIST));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ARRAYLIST, "<init>", "(I)V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 3));
            il.add(lLoop);
            il.add(fNew0(LIST, Opcodes.INTEGER, ARRAYLIST, Opcodes.INTEGER));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lEnd));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "get", "(I)L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, ITEMSTACK));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEMSTACK, "copy", "()L" + ITEMSTACK + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ARRAYLIST, "add", "(L" + OBJ + ";)Z", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new IincInsnNode(3, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
            il.add(lEnd);
            il.add(fNew0(LIST, Opcodes.INTEGER, ARRAYLIST, Opcodes.INTEGER));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new InsnNode(Opcodes.ARETURN));
        }
        cn.methods.add(copyItems);

        // private static List<FluidStack> oalgo$copyFluids(List<FluidStack> src)
        MethodNode copyFluids = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$copyFluids", "(L" + LIST + ";)L" + LIST + ";", null, null);
        {
            InsnList il = copyFluids.instructions;
            LabelNode lNonEmpty = new LabelNode();
            LabelNode lLoop = new LabelNode();
            LabelNode lEnd = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "size", "()I", true));
            il.add(new VarInsnNode(Opcodes.ISTORE, 1));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNE, lNonEmpty));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, LIST, "of", "()L" + LIST + ";", true));
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(lNonEmpty);
            il.add(fNew0(LIST, Opcodes.INTEGER));
            il.add(new TypeInsnNode(Opcodes.NEW, ARRAYLIST));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ARRAYLIST, "<init>", "(I)V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 3));
            il.add(lLoop);
            il.add(fNew0(LIST, Opcodes.INTEGER, ARRAYLIST, Opcodes.INTEGER));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lEnd));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "get", "(I)L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, FLUIDSTACK));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FLUIDSTACK, "copy", "()L" + FLUIDSTACK + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ARRAYLIST, "add", "(L" + OBJ + ";)Z", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new IincInsnNode(3, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
            il.add(lEnd);
            il.add(fNew0(LIST, Opcodes.INTEGER, ARRAYLIST, Opcodes.INTEGER));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new InsnNode(Opcodes.ARETURN));
        }
        cn.methods.add(copyFluids);

        // Clean rewrite of reset(List<ItemStack>)
        MethodNode resetM = findMethod(cn, "reset", "(L" + LIST + ";)V");
        resetMethod(resetM);
        {
            InsnList il = resetM.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, C_MISS, "misses", "L" + LIST + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "clear", "()V", true));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, C_MISS, "oalgo$copyItems", "(L" + LIST + ";)L" + LIST + ";", false));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, C_MISS, "context", "L" + LIST + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CACHED_RCPS, "getReloadCount", "()I", false));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, C_MISS, "reloadCount", "I"));
            il.add(new InsnNode(Opcodes.RETURN));
        }

        // Direct in-place patch of find(...):
        // - replace `if (misses.size() == 12) misses.clear();` with `if (misses.size() >= 12) misses.remove(0);`
        // - replace both `.stream().map(...).toList()` chains with `oalgo$copyItems(items)` and `oalgo$copyFluids(fluids)`
        MethodNode findM = findMethod(cn, "find", "(L" + LIST + ";L" + LIST + ";L" + LIST + ";L" + SUPPLIER + ";)L" + OBJ + ";");
        int clearReplaced = 0;
        for (AbstractInsnNode n = findM.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof IntInsnNode ii && ii.getOpcode() == Opcodes.BIPUSH && ii.operand == 12) {
                AbstractInsnNode j = n.getNext();
                if (j instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IF_ICMPNE) {
                    ji.setOpcode(Opcodes.IF_ICMPLT);
                    // Find misses.clear() before ji.label
                    AbstractInsnNode c = j.getNext();
                    while (c != null && c != ji.label) {
                        if (c instanceof MethodInsnNode mi && LIST.equals(mi.owner) && "clear".equals(mi.name)) {
                            MethodInsnNode rm = new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "remove", "(I)L" + OBJ + ";", true);
                            findM.instructions.insertBefore(c, new InsnNode(Opcodes.ICONST_0));
                            findM.instructions.set(c, rm);
                            findM.instructions.insert(rm, new InsnNode(Opcodes.POP));
                            clearReplaced++;
                            break;
                        }
                        c = c.getNext();
                    }
                    break;
                }
            }
        }
        if (clearReplaced != 1) {
            throw new IllegalStateException("Expected 1 misses.clear() site in IERecipeMissMemo.find, found " + clearReplaced);
        }

        // Replace the two stream().map(...).toList() chains with oalgo$copyItems / oalgo$copyFluids
        int streamReplaced = 0;
        for (AbstractInsnNode n = findM.instructions.getFirst(); n != null; ) {
            AbstractInsnNode nxt = n.getNext();
            if (n instanceof MethodInsnNode mi && LIST.equals(mi.owner) && "stream".equals(mi.name)) {
                AbstractInsnNode a = n.getNext(); // invokedynamic map
                AbstractInsnNode b = (a != null) ? a.getNext() : null; // Stream.map
                AbstractInsnNode c = (b != null) ? b.getNext() : null; // Stream.toList
                if (a instanceof InvokeDynamicInsnNode && b instanceof MethodInsnNode && c instanceof MethodInsnNode cm
                        && STREAM.equals(cm.owner) && "toList".equals(cm.name)) {
                    String helper = (streamReplaced == 0) ? "oalgo$copyItems" : "oalgo$copyFluids";
                    MethodInsnNode call = new MethodInsnNode(Opcodes.INVOKESTATIC, C_MISS, helper, "(L" + LIST + ";)L" + LIST + ";", false);
                    nxt = c.getNext();
                    findM.instructions.set(n, call);
                    findM.instructions.remove(a);
                    findM.instructions.remove(b);
                    findM.instructions.remove(c);
                    streamReplaced++;
                }
            }
            n = nxt;
        }
        if (streamReplaced != 2) {
            throw new IllegalStateException("Expected 2 stream chains in IERecipeMissMemo.find, found " + streamReplaced);
        }

        return writeAndVerify(cn);
    }

    // -------------------------------------------------------------------------
    // 5. BottlingMachineLogic: hoist BlockPos(0,1,1), reorder guard, destream
    // -------------------------------------------------------------------------
    private static boolean isBottlePatched(ClassNode cn) {
        return hasField(cn, "OALGO_INPUT_CELL");
    }

    private static byte[] patchBottle(byte[] data) throws Exception {
        ClassNode cn = readClass(data);
        if (isBottlePatched(cn)) return null;

        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
                "OALGO_INPUT_CELL", "L" + BLOCKPOS + ";", null, null));

        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        InsnList ci = new InsnList();
        ci.add(new TypeInsnNode(Opcodes.NEW, BLOCKPOS));
        ci.add(new InsnNode(Opcodes.DUP));
        ci.add(new InsnNode(Opcodes.ICONST_0));
        ci.add(new InsnNode(Opcodes.ICONST_1));
        ci.add(new InsnNode(Opcodes.ICONST_1));
        ci.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, BLOCKPOS, "<init>", "(III)V", false));
        ci.add(new FieldInsnNode(Opcodes.PUTSTATIC, C_BOTTLE, "OALGO_INPUT_CELL", "L" + BLOCKPOS + ";"));
        insertBeforeReturn(clinit.instructions, ci);

        MethodNode m = findMethod(cn, "onEntityCollision", "(L" + MB_CTX + ";L" + BLOCKPOS + ";L" + ENTITY + ";)V");
        resetMethod(m);
        {
            InsnList il = m.instructions;
            // locals:
            // 0=this, 1=ctx, 2=pos, 3=entity, 4=level, 5=state, 6=absPos, 7=entities(List<ItemEntity>),
            // 8=n(I), 9=stacks(ItemStack[]), 10=i(I), 11=holder(RecipeHolder), 12=process, 13=display(NonNullList),
            // 14=single(ItemStack) / dispIt(Iterator), 15=toConsume(ItemStack), 16=j(I), 17=copy(ItemStack), 18=ent(ItemEntity)
            LabelNode lGuardItem = new LabelNode();
            LabelNode lGuardPos = new LabelNode();
            LabelNode lRet = new LabelNode();
            LabelNode lFillLoop = new LabelNode();
            LabelNode lFillEnd = new LabelNode();
            LabelNode lProceed = new LabelNode();
            LabelNode lHasRecipe = new LabelNode();
            LabelNode lQueue = new LabelNode();
            LabelNode lDispLoop = new LabelNode();
            LabelNode lInnerLoop = new LabelNode();
            LabelNode lInnerNext = new LabelNode();

            // Zero-alloc fast guards: clientSide, ItemEntity+isAlive, static BlockPos.equals
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENTITY, "level", "()L" + LEVEL + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isClientSide", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lGuardItem));
            il.add(new InsnNode(Opcodes.RETURN));

            il.add(lGuardItem);
            il.add(fNew0(C_BOTTLE, MB_CTX, BLOCKPOS, ENTITY, LEVEL));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new TypeInsnNode(Opcodes.INSTANCEOF, ITEMENTITY));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENTITY, "isAlive", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lGuardPos));
            il.add(new InsnNode(Opcodes.RETURN));

            il.add(lGuardPos);
            il.add(fNew0(C_BOTTLE, MB_CTX, BLOCKPOS, ENTITY, LEVEL));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, C_BOTTLE, "OALGO_INPUT_CELL", "L" + BLOCKPOS + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCKPOS, "equals", "(L" + OBJ + ";)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));

            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MB_CTX, "getState", "()L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, BOTTLE_STATE));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MB_CTX, "getLevel", "()L" + MB_LVL + ";", true));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MB_LVL, "toAbsolute", "(L" + BLOCKPOS + ";)L" + BLOCKPOS + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 6));

            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new LdcInsnNode(Type.getObjectType(ITEMENTITY)));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, VEC3, "atLowerCornerOf", "(Lnet/minecraft/core/Vec3i;)L" + VEC3 + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, AABB, "unitCubeFromLowerCorner", "(L" + VEC3 + ";)L" + AABB + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "getEntitiesOfClass", "(Ljava/lang/Class;L" + AABB + ";)L" + LIST + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 7));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "size", "()I", true));
            il.add(new VarInsnNode(Opcodes.ISTORE, 8));
            il.add(new VarInsnNode(Opcodes.ILOAD, 8));
            il.add(new JumpInsnNode(Opcodes.IFLE, lRet));

            // Single indexed loop replacing 2 stream pipelines + Pair wrapper list
            il.add(new VarInsnNode(Opcodes.ILOAD, 8));
            il.add(new TypeInsnNode(Opcodes.ANEWARRAY, ITEMSTACK));
            il.add(new VarInsnNode(Opcodes.ASTORE, 9));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 10));

            il.add(lFillLoop);
            il.add(fNew0(C_BOTTLE, MB_CTX, BLOCKPOS, ENTITY, LEVEL, BOTTLE_STATE, BLOCKPOS, LIST, Opcodes.INTEGER, "[L" + ITEMSTACK + ";", Opcodes.INTEGER));
            il.add(new VarInsnNode(Opcodes.ILOAD, 10));
            il.add(new VarInsnNode(Opcodes.ILOAD, 8));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lFillEnd));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new VarInsnNode(Opcodes.ILOAD, 10));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new VarInsnNode(Opcodes.ILOAD, 10));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "get", "(I)L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, ITEMENTITY));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEMENTITY, "getItem", "()L" + ITEMSTACK + ";", false));
            il.add(new InsnNode(Opcodes.AASTORE));
            il.add(new IincInsnNode(10, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lFillLoop));

            il.add(lFillEnd);
            il.add(fNew0(C_BOTTLE, MB_CTX, BLOCKPOS, ENTITY, LEVEL, BOTTLE_STATE, BLOCKPOS, LIST, Opcodes.INTEGER, "[L" + ITEMSTACK + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, BOTTLE_STATE, "tank", "L" + FLUID_TANK + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FLUID_TANK, "getFluid", "()L" + FLUIDSTACK + ";", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, BOTTLE_RCP, "findRecipe", "(L" + LEVEL + ";L" + FLUIDSTACK + ";[L" + ITEMSTACK + ";)L" + RHOLDER + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 11));
            il.add(new VarInsnNode(Opcodes.ALOAD, 11));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, lProceed));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.AALOAD));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, IE_UTILS, "isFluidRelatedItemStack", "(L" + ITEMSTACK + ";)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));

            il.add(lProceed);
            il.add(fNew0(C_BOTTLE, MB_CTX, BLOCKPOS, ENTITY, LEVEL, BOTTLE_STATE, BLOCKPOS, LIST, Opcodes.INTEGER, "[L" + ITEMSTACK + ";", Opcodes.TOP, RHOLDER));
            il.add(new VarInsnNode(Opcodes.ALOAD, 11));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, lHasRecipe));
            // Fluid-container fallback path
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.AALOAD));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEMSTACK, "copyWithCount", "(I)L" + ITEMSTACK + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 14));
            il.add(new VarInsnNode(Opcodes.ALOAD, 14));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, IE_UTILS, "createNonNullItemStackListFromItemStack", "(L" + ITEMSTACK + ";)L" + NONNULLLIST + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 13));
            il.add(new TypeInsnNode(Opcodes.NEW, BOTTLE_PROC));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 14));
            il.add(new VarInsnNode(Opcodes.ALOAD, 14));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEMSTACK, "copy", "()L" + ITEMSTACK + ";", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, BOTTLE_PROC, "<init>", "(L" + ITEMSTACK + ";L" + ITEMSTACK + ";L" + BOTTLE_STATE + ";)V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 12));
            il.add(new JumpInsnNode(Opcodes.GOTO, lQueue));

            il.add(lHasRecipe);
            il.add(fNew0(C_BOTTLE, MB_CTX, BLOCKPOS, ENTITY, LEVEL, BOTTLE_STATE, BLOCKPOS, LIST, Opcodes.INTEGER, "[L" + ITEMSTACK + ";", Opcodes.TOP, RHOLDER));
            il.add(new VarInsnNode(Opcodes.ALOAD, 11));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RHOLDER, "value", "()Lnet/minecraft/world/item/crafting/Recipe;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, BOTTLE_RCP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BOTTLE_RCP, "getDisplayStacks", "([L" + ITEMSTACK + ";)L" + NONNULLLIST + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 13));
            il.add(new TypeInsnNode(Opcodes.NEW, BOTTLE_PROC));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 11));
            il.add(new VarInsnNode(Opcodes.ALOAD, 13));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, BOTTLE_PROC, "<init>", "(L" + RHOLDER + ";L" + NONNULLLIST + ";L" + BOTTLE_STATE + ";)V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 12));

            il.add(lQueue);
            il.add(fNew0(C_BOTTLE, MB_CTX, BLOCKPOS, ENTITY, LEVEL, BOTTLE_STATE, BLOCKPOS, LIST, Opcodes.INTEGER, "[L" + ITEMSTACK + ";", Opcodes.TOP, RHOLDER, BOTTLE_PROC, NONNULLLIST));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, BOTTLE_STATE, "processor", "L" + IN_WORLD_PROC + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 12));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IN_WORLD_PROC, "addProcessToQueue", "(L" + MB_PROCESS + ";L" + LEVEL + ";Z)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));

            // Destreamed consumption loop (replaces stream().filter().findFirst().ifPresent())
            il.add(new VarInsnNode(Opcodes.ALOAD, 13));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, NONNULLLIST, "iterator", "()L" + ITER + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 14));

            il.add(lDispLoop);
            il.add(fNew0(C_BOTTLE, MB_CTX, BLOCKPOS, ENTITY, LEVEL, BOTTLE_STATE, BLOCKPOS, LIST, Opcodes.INTEGER, "[L" + ITEMSTACK + ";", Opcodes.TOP, RHOLDER, BOTTLE_PROC, NONNULLLIST, ITER));
            il.add(new VarInsnNode(Opcodes.ALOAD, 14));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 14));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "next", "()L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, ITEMSTACK));
            il.add(new VarInsnNode(Opcodes.ASTORE, 15));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 16));

            il.add(lInnerLoop);
            il.add(fNew0(C_BOTTLE, MB_CTX, BLOCKPOS, ENTITY, LEVEL, BOTTLE_STATE, BLOCKPOS, LIST, Opcodes.INTEGER, "[L" + ITEMSTACK + ";", Opcodes.TOP, RHOLDER, BOTTLE_PROC, NONNULLLIST, ITER, ITEMSTACK, Opcodes.INTEGER));
            il.add(new VarInsnNode(Opcodes.ILOAD, 16));
            il.add(new VarInsnNode(Opcodes.ILOAD, 8));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDispLoop));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new VarInsnNode(Opcodes.ILOAD, 16));
            il.add(new InsnNode(Opcodes.AALOAD));
            il.add(new VarInsnNode(Opcodes.ALOAD, 15));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ITEMSTACK, "isSameItemSameComponents", "(L" + ITEMSTACK + ";L" + ITEMSTACK + ";)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lInnerNext));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new VarInsnNode(Opcodes.ILOAD, 16));
            il.add(new InsnNode(Opcodes.AALOAD));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEMSTACK, "copy", "()L" + ITEMSTACK + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 17));
            il.add(new VarInsnNode(Opcodes.ALOAD, 17));
            il.add(new VarInsnNode(Opcodes.ALOAD, 15));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEMSTACK, "getCount", "()I", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEMSTACK, "shrink", "(I)V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new VarInsnNode(Opcodes.ILOAD, 16));
            il.add(new VarInsnNode(Opcodes.ALOAD, 17));
            il.add(new InsnNode(Opcodes.AASTORE));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new VarInsnNode(Opcodes.ILOAD, 16));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "get", "(I)L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, ITEMENTITY));
            il.add(new VarInsnNode(Opcodes.ASTORE, 18));
            il.add(new VarInsnNode(Opcodes.ALOAD, 18));
            il.add(new VarInsnNode(Opcodes.ALOAD, 17));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEMENTITY, "setItem", "(L" + ITEMSTACK + ";)V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 17));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEMSTACK, "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lDispLoop));
            il.add(new VarInsnNode(Opcodes.ALOAD, 18));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEMENTITY, "discard", "()V", false));
            il.add(new JumpInsnNode(Opcodes.GOTO, lDispLoop));

            il.add(lInnerNext);
            il.add(fNew0(C_BOTTLE, MB_CTX, BLOCKPOS, ENTITY, LEVEL, BOTTLE_STATE, BLOCKPOS, LIST, Opcodes.INTEGER, "[L" + ITEMSTACK + ";", Opcodes.TOP, RHOLDER, BOTTLE_PROC, NONNULLLIST, ITER, ITEMSTACK, Opcodes.INTEGER));
            il.add(new IincInsnNode(16, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lInnerLoop));

            il.add(lRet);
            il.add(fNew0(C_BOTTLE, MB_CTX, BLOCKPOS, ENTITY, LEVEL));
            il.add(new InsnNode(Opcodes.RETURN));
        }

        // Remove dead lambdas from onEntityCollision
        cn.methods.removeIf(mn -> mn.name.startsWith("lambda$onEntityCollision$"));

        return writeAndVerify(cn);
    }

    // -------------------------------------------------------------------------
    // 6. GreenHouseLogic: gate idle 40-tick broadcast + destream growth list
    // -------------------------------------------------------------------------
    private static boolean isGhPatched(ClassNode cn) {
        MethodNode mn = findMethod(cn, "tickServer", "(L" + MB_CTX + ";)V");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && INT_OBJ_MAP.equals(mi.owner) && "isEmpty".equals(mi.name)) {
                return true;
            }
        }
        return false;
    }

    private static byte[] patchGh(byte[] data) throws Exception {
        ClassNode cn = readClass(data);
        if (isGhPatched(cn)) return null;

        MethodNode mn = findMethod(cn, "tickServer", "(L" + MB_CTX + ";)V");
        // Find the existing InvokeDynamic #0 (ProcessUnit::tick consumer) to preserve exact BSM without recreating it
        InvokeDynamicInsnNode tickConsumerIndy = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof InvokeDynamicInsnNode idy && "accept".equals(idy.name)) {
                tickConsumerIndy = idy;
                break;
            }
        }
        if (tickConsumerIndy == null) {
            throw new IllegalStateException("GreenHouseLogic.tickServer Consumer InvokeDynamic not found");
        }
        InvokeDynamicInsnNode savedIndy = new InvokeDynamicInsnNode(
                tickConsumerIndy.name, tickConsumerIndy.desc, tickConsumerIndy.bsm, tickConsumerIndy.bsmArgs);

        resetMethod(mn);
        {
            InsnList il = mn.instructions;
            LabelNode lAfterTick = new LabelNode();
            LabelNode lAfterSync = new LabelNode();
            LabelNode lGrowLoop = new LabelNode();
            LabelNode lGrowEnd = new LabelNode();
            LabelNode lCheckLitOff = new LabelNode();
            LabelNode lSaveOld = new LabelNode();
            LabelNode lEnd = new LabelNode();

            // state = ctx.getState()
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MB_CTX, "getState", "()L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, GH_STATE));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));

            // Only iterate processUnits if non-empty
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, GH_STATE, "processUnits", "L" + INT_OBJ_MAP + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, INT_OBJ_MAP, "isEmpty", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFNE, lAfterTick));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, GH_STATE, "processUnits", "L" + INT_OBJ_MAP + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, INT_OBJ_MAP, "values", "()L" + COLL + ";", true));
            il.add(savedIndy);
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, COLL, "forEach", "(Ljava/util/function/Consumer;)V", true));

            // Reuse serverLevel local 3; only broadcast every 40 ticks when processUnits is non-empty
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MB_CTX, "getLevel", "()L" + MB_LVL + ";", true));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MB_LVL, "getRawLevel", "()L" + LEVEL + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, SERVER_LVL));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SERVER_LVL, "getGameTime", "()J", false));
            il.add(new LdcInsnNode(40L));
            il.add(new InsnNode(Opcodes.LREM));
            il.add(new InsnNode(Opcodes.LCONST_0));
            il.add(new InsnNode(Opcodes.LCMP));
            il.add(new JumpInsnNode(Opcodes.IFNE, lAfterSync));

            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, GH_STATE, "processUnits", "L" + INT_OBJ_MAP + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, INT_OBJ_MAP, "values", "()L" + COLL + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(new TypeInsnNode(Opcodes.NEW, ARRAYLIST));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, COLL, "size", "()I", true));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ARRAYLIST, "<init>", "(I)V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, COLL, "iterator", "()L" + ITER + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 6));

            il.add(lGrowLoop);
            il.add(fNew0(C_GH, MB_CTX, GH_STATE, SERVER_LVL, COLL, ARRAYLIST, ITER));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lGrowEnd));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "next", "()L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, GH_UNIT));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, GH_UNIT, "growth", "F"));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Float", "valueOf", "(F)Ljava/lang/Float;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ARRAYLIST, "add", "(L" + OBJ + ";)Z", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new JumpInsnNode(Opcodes.GOTO, lGrowLoop));

            il.add(lGrowEnd);
            il.add(fNew0(C_GH, MB_CTX, GH_STATE, SERVER_LVL, COLL, ARRAYLIST, ITER));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, GH_STATE, "masterBlockPose", "L" + BLOCKPOS + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CHUNKPOS, "containing", "(L" + BLOCKPOS + ";)L" + CHUNKPOS + ";", false));
            il.add(new TypeInsnNode(Opcodes.NEW, GH_PACK));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, GH_STATE, "masterBlockPose", "L" + BLOCKPOS + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, GH_PACK, "<init>", "(L" + BLOCKPOS + ";L" + LIST + ";)V", false));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new TypeInsnNode(Opcodes.ANEWARRAY, PAYLOAD));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, PKT_DIST, "sendToPlayersTrackingChunk", "(L" + SERVER_LVL + ";L" + CHUNKPOS + ";L" + PAYLOAD + ";[L" + PAYLOAD + ";)V", false));

            il.add(lAfterTick);
            il.add(lAfterSync);
            il.add(fNew0(C_GH, MB_CTX, GH_STATE));
            // Original energy LIT state update (unchanged semantics)
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, GH_STATE, "energyStorage", "L" + ENERGY_STOR + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENERGY_STOR, "getEnergyStored", "()I", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, GH_STATE, "oldEnergy", "I"));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPEQ, lEnd));

            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, GH_STATE, "levelSupplier", "L" + SUPPLIER + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, SUPPLIER, "get", "()L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, LEVEL));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, GH_STATE, "masterBlockPose", "L" + BLOCKPOS + ";"));
            il.add(new InsnNode(Opcodes.ICONST_3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCKPOS, "above", "(I)L" + BLOCKPOS + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 6));

            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, GH_STATE, "oldEnergy", "I"));
            il.add(new JumpInsnNode(Opcodes.IFGT, lCheckLitOff));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new JumpInsnNode(Opcodes.IFLE, lCheckLitOff));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "getBlockState", "(L" + BLOCKPOS + ";)L" + BSTATE + ";", false));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, BSTATE_PROPS, "LIT", "L" + BOOL_PROP + ";"));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Boolean", "valueOf", "(Z)Ljava/lang/Boolean;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BSTATE, "setValue", "(L" + PROP + ";Ljava/lang/Comparable;)L" + OBJ + ";", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, BSTATE));
            il.add(new InsnNode(Opcodes.ICONST_2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "setBlock", "(L" + BLOCKPOS + ";L" + BSTATE + ";I)Z", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, GH_STATE, "syncRunnable", "Ljava/lang/Runnable;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/lang/Runnable", "run", "()V", true));
            il.add(new JumpInsnNode(Opcodes.GOTO, lSaveOld));

            il.add(lCheckLitOff);
            il.add(fNew0(C_GH, MB_CTX, GH_STATE, Opcodes.TOP, Opcodes.INTEGER, LEVEL, BLOCKPOS));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new JumpInsnNode(Opcodes.IFGT, lSaveOld));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, GH_STATE, "oldEnergy", "I"));
            il.add(new JumpInsnNode(Opcodes.IFLE, lSaveOld));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "getBlockState", "(L" + BLOCKPOS + ";)L" + BSTATE + ";", false));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, BSTATE_PROPS, "LIT", "L" + BOOL_PROP + ";"));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Boolean", "valueOf", "(Z)Ljava/lang/Boolean;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BSTATE, "setValue", "(L" + PROP + ";Ljava/lang/Comparable;)L" + OBJ + ";", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, BSTATE));
            il.add(new InsnNode(Opcodes.ICONST_2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "setBlock", "(L" + BLOCKPOS + ";L" + BSTATE + ";I)Z", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, GH_STATE, "syncRunnable", "Ljava/lang/Runnable;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/lang/Runnable", "run", "()V", true));

            il.add(lSaveOld);
            il.add(fNew0(C_GH, MB_CTX, GH_STATE, Opcodes.TOP, Opcodes.INTEGER, LEVEL, BLOCKPOS));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, GH_STATE, "energyStorage", "L" + ENERGY_STOR + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENERGY_STOR, "getEnergyStored", "()I", false));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, GH_STATE, "oldEnergy", "I"));

            il.add(lEnd);
            il.add(fNew0(C_GH, MB_CTX, GH_STATE, Opcodes.TOP, Opcodes.INTEGER));
            il.add(new InsnNode(Opcodes.RETURN));
        }

        // Note: wait — lAfterTick and lAfterSync are at the same bytecode offset with frame locals (this, ctx, state).
        // That is valid in JVM bytecode because lAfterTick is jumped to from IFNE with (this, ctx, state) and lAfterSync
        // is jumped to from IFNE with (this, ctx, state, serverLevel) — both satisfy prefix (this, ctx, state)!
        return writeAndVerify(cn);
    }

    public static void main(String[] args) throws Exception {
        if (args.length < 3) {
            System.err.println("Usage: PatchOptIE <check|apply> <inDir> <outDir>");
            System.exit(2);
        }
        String mode = args[0];
        Path inDir = Path.of(args[1]);
        Path outDir = Path.of(args[2]);
        Files.createDirectories(outDir);

        String[] files = {
            "MultiblockRecipeCategory.class",
            "EnergyTransferHandler.class",
            "ClocheRecipe.class",
            "IERecipeMissMemo.class",
            "BottlingMachineLogic.class",
            "GreenHouseLogic.class",
        };
        int unpatched = 0;
        for (String name : files) {
            byte[] raw = Files.readAllBytes(inDir.resolve(name));
            ClassNode probe = readClass(raw);
            boolean already = switch (name) {
                case "MultiblockRecipeCategory.class" -> isMbCatPatched(probe);
                case "EnergyTransferHandler.class" -> isEthPatched(probe);
                case "ClocheRecipe.class" -> isClochePatched(probe);
                case "IERecipeMissMemo.class" -> isMissPatched(probe);
                case "BottlingMachineLogic.class" -> isBottlePatched(probe);
                case "GreenHouseLogic.class" -> isGhPatched(probe);
                default -> throw new IllegalStateException(name);
            };
            if ("check".equals(mode)) {
                System.out.println("CLASS " + name + ": " + (already ? "PATCHED" : "UNPATCHED"));
                if (!already) unpatched++;
            } else {
                if (already) {
                    System.out.println("CLASS " + name + ": ALREADY_PATCHED");
                    continue;
                }
                byte[] out = switch (name) {
                    case "MultiblockRecipeCategory.class" -> patchMbCat(raw);
                    case "EnergyTransferHandler.class" -> patchEth(raw);
                    case "ClocheRecipe.class" -> patchClocheClean(raw);
                    case "IERecipeMissMemo.class" -> patchMiss(raw);
                    case "BottlingMachineLogic.class" -> patchBottle(raw);
                    case "GreenHouseLogic.class" -> patchGh(raw);
                    default -> throw new IllegalStateException(name);
                };
                Files.write(outDir.resolve(name), out);
                System.out.println("CLASS " + name + ": PATCHED (" + raw.length + " -> " + out.length + " B, CheckClassAdapter+BasicVerifier OK)");
            }
        }
        if ("check".equals(mode) && unpatched > 0) {
            System.exit(1);
        }
    }
}
"""


class _DupKeyError(Exception):
    pass


def _no_dup_pairs(pairs: list[tuple[str, object]]) -> dict[str, object]:
    out: dict[str, object] = {}
    for k, v in pairs:
        if k in out:
            raise _DupKeyError(k)
        out[k] = v
    return out


def _minify_json_bytes(raw: bytes) -> bytes | None:
    """Return losslessly minified UTF-8 JSON bytes if strictly smaller and round-trip equal."""
    if b"\n" not in raw and b"\r" not in raw and b"\t" not in raw and b"  " not in raw:
        return None
    try:
        text = raw.decode("utf-8")
        obj = json.loads(text, object_pairs_hook=_no_dup_pairs)
    except Exception:
        return None
    try:
        compact = json.dumps(obj, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")
    except Exception:
        return None
    if len(compact) >= len(raw):
        return None
    # Verify exact semantic round-trip equality
    try:
        if json.loads(compact.decode("utf-8")) != obj:
            return None
    except Exception:
        return None
    return compact


def _has_manual_old_refs(zf: zipfile.ZipFile) -> list[str]:
    refs: list[str] = []
    for name in zf.namelist():
        if name.startswith(MANUAL_OLD_PREFIX):
            continue
        if name.endswith(".class") or name.endswith(".json"):
            if b"manual_old" in zf.read(name):
                refs.append(name)
    return refs


def _resolve_jar(args: argparse.Namespace) -> Path:
    if args.jar:
        return Path(args.jar)
    if args.mods:
        return Path(args.mods) / JAR_NAME
    if args.target:
        p = Path(args.target)
        return p / JAR_NAME if p.is_dir() else p
    raise ValueError("Provide --mods <dir>, --jar <path>, or a positional jar/mods path")


def _compile_and_run_asm(mode: str, in_dir: Path, out_dir: Path, asm_dir: str | None) -> subprocess.CompletedProcess[str]:
    javac, java = find_java_tools()
    asm_cp = find_asm_classpath(asm_dir)
    with tempfile.TemporaryDirectory(prefix="oalgo_opt_ie_asm_") as td:
        src = Path(td) / "PatchOptIE.java"
        src.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8")
        comp = subprocess.run([javac, "-cp", asm_cp, "-d", td, str(src)], capture_output=True, text=True)
        if comp.returncode != 0:
            raise RuntimeError(f"javac failed:\n{comp.stdout}\n{comp.stderr}")
        import os
        cp = td + os.pathsep + asm_cp
        return subprocess.run([java, "-cp", cp, "PatchOptIE", mode, str(in_dir), str(out_dir)], capture_output=True, text=True)


def run_check(jar_path: Path, asm_dir: str | None) -> int:
    if not jar_path.is_file():
        print(f"ERROR: jar not found: {jar_path}", file=sys.stderr)
        return 2
    with tempfile.TemporaryDirectory(prefix="oalgo_opt_ie_chk_") as td:
        in_dir = Path(td) / "in"
        out_dir = Path(td) / "out"
        in_dir.mkdir()
        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            for cls in TARGET_CLASSES:
                if cls not in names:
                    print(f"ERROR: missing target class {cls}", file=sys.stderr)
                    return 2
                (in_dir / Path(cls).name).write_bytes(zf.read(cls))
            manual_old_count = sum(1 for n in names if n.startswith(MANUAL_OLD_PREFIX))
            minifiable = 0
            for info in zf.infolist():
                if info.filename.endswith(".json") and not info.filename.startswith(MANUAL_OLD_PREFIX):
                    if _minify_json_bytes(zf.read(info.filename)) is not None:
                        minifiable += 1

        res = _compile_and_run_asm("check", in_dir, out_dir, asm_dir)
        sys.stdout.write(res.stdout)
        if res.stderr:
            sys.stderr.write(res.stderr)
        print(f"ASSET manual_old entries: {manual_old_count}")
        print(f"ASSET minifiable JSON entries: {minifiable}")
        if res.returncode == 0 and manual_old_count == 0 and minifiable == 0:
            print("STATUS: ALREADY_PATCHED")
            return 0
        if res.returncode in (0, 1):
            print("STATUS: UNPATCHED")
            return 1
        return 2


def run_apply(jar_path: Path, asm_dir: str | None) -> int:
    if not jar_path.is_file():
        print(f"ERROR: jar not found: {jar_path}", file=sys.stderr)
        return 2
    before_size = jar_path.stat().st_size
    before_sha = sha256_file(jar_path)
    with tempfile.TemporaryDirectory(prefix="oalgo_opt_ie_app_") as td:
        in_dir = Path(td) / "in"
        out_dir = Path(td) / "out"
        in_dir.mkdir()
        out_dir.mkdir()
        cls_by_basename = {Path(c).name: c for c in TARGET_CLASSES}
        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            for cls in TARGET_CLASSES:
                if cls not in names:
                    print(f"ERROR: missing target class {cls}", file=sys.stderr)
                    return 2
                (in_dir / Path(cls).name).write_bytes(zf.read(cls))
            refs = _has_manual_old_refs(zf)
            drop_manual_old = not refs
            if refs:
                print(f"WARN: keeping manual_old due to refs: {refs[:5]}")

        res = _compile_and_run_asm("apply", in_dir, out_dir, asm_dir)
        sys.stdout.write(res.stdout)
        if res.stderr:
            sys.stderr.write(res.stderr)
        if res.returncode != 0:
            return 2

        class_replacements: dict[str, bytes] = {}
        for p in out_dir.glob("*.class"):
            class_replacements[cls_by_basename[p.name]] = p.read_bytes()

        tmp_jar = jar_path.with_name(jar_path.name + ".tmp")
        if tmp_jar.exists():
            tmp_jar.unlink()

        removed_manual_old = 0
        minified_count = 0
        minified_saved = 0
        dropped_sigs = 0
        try:
            with zipfile.ZipFile(jar_path, "r") as zin:
                seen: set[str] = set()
                with zipfile.ZipFile(tmp_jar, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                    for info in zin.infolist():
                        fn = info.filename
                        if fn in seen:
                            raise ValueError(f"Duplicate entry in source jar: {fn}")
                        seen.add(fn)
                        if is_signature_entry(fn):
                            dropped_sigs += 1
                            continue
                        if drop_manual_old and fn.startswith(MANUAL_OLD_PREFIX):
                            removed_manual_old += 1
                            continue

                        data = class_replacements.get(fn)
                        if data is None:
                            data = zin.read(fn)
                            if fn.endswith(".json"):
                                compact = _minify_json_bytes(data)
                                if compact is not None:
                                    minified_saved += len(data) - len(compact)
                                    minified_count += 1
                                    data = compact

                        out_info = zipfile.ZipInfo(fn, date_time=info.date_time)
                        out_info.external_attr = info.external_attr
                        out_info.internal_attr = info.internal_attr
                        out_info.create_system = info.create_system
                        out_info.comment = info.comment
                        out_info.extra = info.extra if info.compress_type == zipfile.ZIP_STORED else b""
                        if info.is_dir() or info.compress_type == zipfile.ZIP_STORED or fn.startswith("META-INF/jarjar/") and fn.endswith(".jar"):
                            out_info.compress_type = zipfile.ZIP_STORED
                        else:
                            out_info.compress_type = zipfile.ZIP_DEFLATED
                        zout.writestr(out_info, data)

            verify_zip_integrity(tmp_jar)
            with zipfile.ZipFile(tmp_jar, "r") as zchk:
                nl = zchk.namelist()
                if len(nl) != len(set(nl)):
                    raise ValueError("Duplicate entries detected in output jar")
            changed = bool(class_replacements) or removed_manual_old > 0 or minified_count > 0 or dropped_sigs > 0
            if changed:
                atomic_replace(tmp_jar, jar_path)
            else:
                tmp_jar.unlink()
        except BaseException:
            if tmp_jar.exists():
                try:
                    tmp_jar.unlink()
                except OSError:
                    pass
            raise

    after_size = jar_path.stat().st_size
    after_sha = sha256_file(jar_path)
    print(f"DONE: classes={len(class_replacements)} manual_old_removed={removed_manual_old} json_minified={minified_count} (-{minified_saved} B uncomp) sigs_dropped={dropped_sigs}")
    print(f"SIZE: {before_size} -> {after_size} B (delta {after_size - before_size:+d} B)")
    print(f"SHA256: {before_sha} -> {after_sha}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="OW2 ASM 9.x optimizer for ImmersiveEngineering-Suite-26.4.jar")
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Exit 0 if patched, 1 if unpatched")
    mode.add_argument("--apply", action="store_true", help="Apply patches atomically")
    ap.add_argument("--mods", help="Directory containing ImmersiveEngineering-Suite-26.4.jar")
    ap.add_argument("--jar", help="Explicit path to ImmersiveEngineering-Suite-26.4.jar")
    ap.add_argument("--asm-dir", help="Optional folder containing OW2 ASM 9.x jars")
    ap.add_argument("target", nargs="?", help="Optional positional jar or mods directory")
    args = ap.parse_args()
    jar_path = _resolve_jar(args)
    if args.check:
        return run_check(jar_path, args.asm_dir)
    return run_apply(jar_path, args.asm_dir)


if __name__ == "__main__":
    raise SystemExit(main())
