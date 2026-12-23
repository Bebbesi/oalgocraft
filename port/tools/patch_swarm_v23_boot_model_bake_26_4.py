#!/usr/bin/env python3
"""
Deterministic OW2 ASM 9.x patcher for 5 Cold Boot & Model-Bake speed targets (MC 26.4):

1. --target ferritecore (ferritecore-9.0.0-neoforge.jar):
   Wraps BlockStateCacheImpl.CACHE_COLLIDE and CACHE_FACE_STURDY in
   Collections.synchronizedMap(...) so oalgocraft-core's BlockCallbacksParallelInitMixin
   can safely parallelize all 2.12M BlockStateBase.initCache() calls across CPU cores.

2. --target alexscaves (AlexsCaves-Suite-26.4.jar):
   Replaces ClientProxy.bakeModels's O(2.12M) ArrayList copy + Stream.anyMatch loop
   (914 ms on Worker-Main) with an O(alexscaves blocks) iteration over BuiltInRegistries.BLOCK.

3. --target goety (goety-3.2.3.jar):
   Replaces ClientInitEvents.modelBake's O(2.12M) List.copyOf(blockStateModels.entrySet())
   scan with an O(goety leaves blocks) iteration over BuiltInRegistries.BLOCK.

4. --target ie (ImmersiveEngineering-Suite-26.4.jar):
   Replaces SplitModelHandler.onModifyBakingResult's O(2.12M) blockStateModels.keySet()
   scan with an O(MACHINES.size()) lookup via BuiltInRegistries.BLOCK.getValue(id).

5. --target aether (Aether-Suite-26.4.jar):
   Replaces AetherRenderers.bakeModels's O(2.12M) blockStateModels.entrySet() scan with
   a direct 2-block lookup for AetherBlocks.BERRY_BUSH and AetherBlocks.POTTED_BERRY_BUSH.

Usage:
    python patch_swarm_v23_boot_model_bake_26_4.py --target <target> --check <jar>
    python patch_swarm_v23_boot_model_bake_26_4.py --target <target> --apply <jar>
"""

import argparse
import os
import subprocess
import sys
import tempfile
import zipfile

TARGETS = {
    "ferritecore": "malte0811/ferritecore/impl/BlockStateCacheImpl.class",
    "alexscaves": "com/github/alexmodguy/alexscaves/client/ClientProxy.class",
    "goety": "com/Polarice3/Goety/init/ClientInitEvents.class",
    "ie": "com/immersiveconvergence/api/client/split/SplitModelHandler.class",
    "aether": "com/aetherteam/aether/client/renderer/AetherRenderers.class",
}

JAVA_SRC = r'''
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import java.nio.file.*;

public class PatchBootModelBake {
    static final String MARKER_DESC = "()Z";

    static boolean hasMarker(ClassNode cn, String name) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name)) return true;
        }
        return false;
    }

    static void addMarker(ClassNode cn, String name) {
        MethodNode m = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, name, MARKER_DESC, null, null);
        m.instructions.add(new InsnNode(Opcodes.ICONST_1));
        m.instructions.add(new InsnNode(Opcodes.IRETURN));
        m.maxStack = 1;
        m.maxLocals = 0;
        cn.methods.add(m);
    }

    static MethodNode requireMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        }
        throw new IllegalStateException("Missing " + name + desc + " in " + cn.name);
    }

    static void verifyClass(ClassNode cn) throws Exception {
        for (MethodNode mn : cn.methods) {
            if (mn.instructions.size() == 0) continue;
            Analyzer<BasicValue> a = new Analyzer<>(new BasicVerifier());
            a.analyze(cn.name, mn);
        }
    }

    static void patchFerriteCore(ClassNode cn) {
        MethodNode clinit = requireMethod(cn, "<clinit>", "()V");
        int wrapped = 0;
        for (AbstractInsnNode insn = clinit.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof FieldInsnNode fi
                    && fi.getOpcode() == Opcodes.PUTSTATIC
                    && fi.owner.equals("malte0811/ferritecore/impl/BlockStateCacheImpl")
                    && ("CACHE_COLLIDE".equals(fi.name) || "CACHE_FACE_STURDY".equals(fi.name))) {
                clinit.instructions.insertBefore(
                        fi,
                        new MethodInsnNode(
                                Opcodes.INVOKESTATIC,
                                "java/util/Collections",
                                "synchronizedMap",
                                "(Ljava/util/Map;)Ljava/util/Map;",
                                false));
                wrapped++;
            }
        }
        if (wrapped != 2) {
            throw new IllegalStateException("Expected 2 PUTSTATIC map wraps in BlockStateCacheImpl.<clinit>, got " + wrapped);
        }
        addMarker(cn, "oalgo$ferriteCacheSync");
    }

    static void patchAlexsCaves(ClassNode cn) {
        String owner = "com/github/alexmodguy/alexscaves/client/ClientProxy";
        MethodNode m = requireMethod(
                cn,
                "bakeModels",
                "(Lnet/neoforged/neoforge/client/event/ModelEvent$ModifyBakingResult;)V");
        m.instructions.clear();
        m.tryCatchBlocks.clear();
        m.localVariables = null;

        InsnList il = m.instructions;
        LabelNode lRun = new LabelNode();
        LabelNode lBlockLoop = new LabelNode();
        LabelNode lStateLoop = new LabelNode();
        LabelNode lNextState = new LabelNode();
        LabelNode lNextBlock = new LabelNode();
        LabelNode lDoneLoop = new LabelNode();
        LabelNode lReturn = new LabelNode();

        // if (CLIENT_CONFIG_SPEC.isLoaded() && !CLIENT_CONFIG.emissiveBlockModels.get()) return;
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/github/alexmodguy/alexscaves/AlexsCaves", "CLIENT_CONFIG_SPEC", "Lnet/neoforged/neoforge/common/ModConfigSpec;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/common/ModConfigSpec", "isLoaded", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRun));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/github/alexmodguy/alexscaves/AlexsCaves", "CLIENT_CONFIG", "Lcom/github/alexmodguy/alexscaves/client/config/ACClientConfig;"));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, "com/github/alexmodguy/alexscaves/client/config/ACClientConfig", "emissiveBlockModels", "Lnet/neoforged/neoforge/common/ModConfigSpec$BooleanValue;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/common/ModConfigSpec$BooleanValue", "get", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Boolean"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lReturn));

        il.add(lRun);
        il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{owner, "net/neoforged/neoforge/client/event/ModelEvent$ModifyBakingResult"}, 0, new Object[]{}));

        // long t0 = System.currentTimeMillis(); (local 2-3)
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/System", "currentTimeMillis", "()J", false));
        il.add(new VarInsnNode(Opcodes.LSTORE, 2));

        // Map<BlockState, BlockStateModel> map = event.getBakingResult().blockStateModels(); (local 4)
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/client/event/ModelEvent$ModifyBakingResult", "getBakingResult", "()Lnet/minecraft/client/resources/model/ModelBakery$BakingResult;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/resources/model/ModelBakery$BakingResult", "blockStateModels", "()Ljava/util/Map;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));

        // Iterator<Block> bit = BuiltInRegistries.BLOCK.iterator(); (local 5)
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/core/registries/BuiltInRegistries", "BLOCK", "Lnet/minecraft/core/DefaultedRegistry;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/DefaultedRegistry", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));

        il.add(lBlockLoop);
        il.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{owner, "net/neoforged/neoforge/client/event/ModelEvent$ModifyBakingResult", Opcodes.LONG, "java/util/Map", "java/util/Iterator"}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lDoneLoop));

        // Block b = (Block) bit.next(); (local 6)
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/level/block/Block"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));

        // Identifier id = BuiltInRegistries.BLOCK.getKey(b);
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/core/registries/BuiltInRegistries", "BLOCK", "Lnet/minecraft/core/DefaultedRegistry;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/DefaultedRegistry", "getKey", "(Ljava/lang/Object;)Lnet/minecraft/resources/Identifier;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/resources/Identifier", "getNamespace", "()Ljava/lang/String;", false));
        il.add(new LdcInsnNode("alexscaves"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNextBlock));

        // Iterator<BlockState> sit = b.getStateDefinition().getPossibleStates().iterator(); (local 7)
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/Block", "getStateDefinition", "()Lnet/minecraft/world/level/block/state/StateDefinition;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/state/StateDefinition", "getPossibleStates", "()Lcom/google/common/collect/ImmutableList;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));

        il.add(lStateLoop);
        il.add(new FrameNode(Opcodes.F_FULL, 7, new Object[]{owner, "net/neoforged/neoforge/client/event/ModelEvent$ModifyBakingResult", Opcodes.LONG, "java/util/Map", "java/util/Iterator", "net/minecraft/world/level/block/Block", "java/util/Iterator"}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNextBlock));

        // BlockState st = (BlockState) sit.next(); (local 8)
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/level/block/state/BlockState"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));

        // if (!isFullbrightState(st)) continue;
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "isFullbrightState", "(Lnet/minecraft/world/level/block/state/BlockState;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNextState));

        // BlockStateModel existing = (BlockStateModel) map.get(st); (local 9)
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/client/renderer/block/dispatch/BlockStateModel"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 9));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lNextState));

        // map.put(st, new BakedModelShadeLayerFullbright(existing));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new TypeInsnNode(Opcodes.NEW, "com/github/alexmodguy/alexscaves/client/model/baked/BakedModelShadeLayerFullbright"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "com/github/alexmodguy/alexscaves/client/model/baked/BakedModelShadeLayerFullbright", "<init>", "(Lnet/minecraft/client/renderer/block/dispatch/BlockStateModel;)V", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new InsnNode(Opcodes.POP));

        il.add(lNextState);
        il.add(new FrameNode(Opcodes.F_FULL, 7, new Object[]{owner, "net/neoforged/neoforge/client/event/ModelEvent$ModifyBakingResult", Opcodes.LONG, "java/util/Map", "java/util/Iterator", "net/minecraft/world/level/block/Block", "java/util/Iterator"}, 0, new Object[]{}));
        il.add(new JumpInsnNode(Opcodes.GOTO, lStateLoop));

        il.add(lNextBlock);
        il.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{owner, "net/neoforged/neoforge/client/event/ModelEvent$ModifyBakingResult", Opcodes.LONG, "java/util/Map", "java/util/Iterator"}, 0, new Object[]{}));
        il.add(new JumpInsnNode(Opcodes.GOTO, lBlockLoop));

        il.add(lDoneLoop);
        il.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{owner, "net/neoforged/neoforge/client/event/ModelEvent$ModifyBakingResult", Opcodes.LONG, "java/util/Map", "java/util/Iterator"}, 0, new Object[]{}));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/github/alexmodguy/alexscaves/AlexsCaves", "LOGGER", "Lorg/slf4j/Logger;"));
        il.add(new LdcInsnNode("Loaded emissive block models in {} ms"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/System", "currentTimeMillis", "()J", false));
        il.add(new VarInsnNode(Opcodes.LLOAD, 2));
        il.add(new InsnNode(Opcodes.LSUB));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Long", "valueOf", "(J)Ljava/lang/Long;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "org/slf4j/Logger", "info", "(Ljava/lang/String;Ljava/lang/Object;)V", true));

        il.add(lReturn);
        il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{owner, "net/neoforged/neoforge/client/event/ModelEvent$ModifyBakingResult"}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));
        m.maxStack = 6;
        m.maxLocals = 10;
        addMarker(cn, "oalgo$fastEmissiveBake");
    }

    static void patchGoety(ClassNode cn) {
        MethodNode m = requireMethod(
                cn,
                "modelBake",
                "(Lnet/neoforged/neoforge/client/event/ModelEvent$ModifyBakingResult;)V");
        m.instructions.clear();
        m.tryCatchBlocks.clear();
        m.localVariables = null;

        InsnList il = m.instructions;
        LabelNode lBlockLoop = new LabelNode();
        LabelNode lFullTrue = new LabelNode();
        LabelNode lFullDone = new LabelNode();
        LabelNode lStateLoop = new LabelNode();
        LabelNode lUseBaked = new LabelNode();
        LabelNode lNextState = new LabelNode();
        LabelNode lNextBlock = new LabelNode();
        LabelNode lReturn = new LabelNode();

        // Map map = event.getBakingResult().blockStateModels(); (local 1)
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/client/event/ModelEvent$ModifyBakingResult", "getBakingResult", "()Lnet/minecraft/client/resources/model/ModelBakery$BakingResult;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/resources/model/ModelBakery$BakingResult", "blockStateModels", "()Ljava/util/Map;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));

        // Iterator<Block> bit = BuiltInRegistries.BLOCK.iterator(); (local 2)
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/core/registries/BuiltInRegistries", "BLOCK", "Lnet/minecraft/core/DefaultedRegistry;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/DefaultedRegistry", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));

        il.add(lBlockLoop);
        il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{"net/neoforged/neoforge/client/event/ModelEvent$ModifyBakingResult", "java/util/Map", "java/util/Iterator"}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lReturn));

        // Block b = (Block) bit.next(); (local 3)
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/level/block/Block"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));

        // Identifier id = BuiltInRegistries.BLOCK.getKey(b); (local 4)
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/core/registries/BuiltInRegistries", "BLOCK", "Lnet/minecraft/core/DefaultedRegistry;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/DefaultedRegistry", "getKey", "(Ljava/lang/Object;)Lnet/minecraft/resources/Identifier;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));

        // if (!"goety".equals(id.getNamespace())) continue;
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/resources/Identifier", "getNamespace", "()Ljava/lang/String;", false));
        il.add(new LdcInsnNode("goety"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNextBlock));

        // String path = id.getPath(); (local 5)
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/resources/Identifier", "getPath", "()Ljava/lang/String;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));

        // if (!path.contains("leaves")) continue;
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new LdcInsnNode("leaves"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "contains", "(Ljava/lang/CharSequence;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNextBlock));

        // boolean full = path.contains("mcd") || path.contains("chorus"); (local 6)
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new LdcInsnNode("mcd"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "contains", "(Ljava/lang/CharSequence;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lFullTrue));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new LdcInsnNode("chorus"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "contains", "(Ljava/lang/CharSequence;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lFullTrue));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 6));
        il.add(new JumpInsnNode(Opcodes.GOTO, lFullDone));

        il.add(lFullTrue);
        il.add(new FrameNode(Opcodes.F_FULL, 6, new Object[]{"net/neoforged/neoforge/client/event/ModelEvent$ModifyBakingResult", "java/util/Map", "java/util/Iterator", "net/minecraft/world/level/block/Block", "net/minecraft/resources/Identifier", "java/lang/String"}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new VarInsnNode(Opcodes.ISTORE, 6));

        il.add(lFullDone);
        il.add(new FrameNode(Opcodes.F_FULL, 7, new Object[]{"net/neoforged/neoforge/client/event/ModelEvent$ModifyBakingResult", "java/util/Map", "java/util/Iterator", "net/minecraft/world/level/block/Block", "net/minecraft/resources/Identifier", "java/lang/String", Opcodes.INTEGER}, 0, new Object[]{}));

        // Iterator<BlockState> sit = b.getStateDefinition().getPossibleStates().iterator(); (local 7)
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/Block", "getStateDefinition", "()Lnet/minecraft/world/level/block/state/StateDefinition;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/state/StateDefinition", "getPossibleStates", "()Lcom/google/common/collect/ImmutableList;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));

        il.add(lStateLoop);
        il.add(new FrameNode(Opcodes.F_FULL, 8, new Object[]{"net/neoforged/neoforge/client/event/ModelEvent$ModifyBakingResult", "java/util/Map", "java/util/Iterator", "net/minecraft/world/level/block/Block", "net/minecraft/resources/Identifier", "java/lang/String", Opcodes.INTEGER, "java/util/Iterator"}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNextBlock));

        // BlockState st = (BlockState) sit.next(); (local 8)
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/level/block/state/BlockState"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));

        // BlockStateModel existing = (BlockStateModel) map.get(st); (local 9)
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/client/renderer/block/dispatch/BlockStateModel"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 9));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lNextState));

        // if (!full) goto lUseBaked;
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lUseBaked));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new TypeInsnNode(Opcodes.NEW, "com/Polarice3/Goety/client/render/block/FullLeavesModel"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "com/Polarice3/Goety/client/render/block/FullLeavesModel", "<init>", "(Lnet/minecraft/client/renderer/block/dispatch/BlockStateModel;)V", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new JumpInsnNode(Opcodes.GOTO, lNextState));

        il.add(lUseBaked);
        il.add(new FrameNode(Opcodes.F_FULL, 10, new Object[]{"net/neoforged/neoforge/client/event/ModelEvent$ModifyBakingResult", "java/util/Map", "java/util/Iterator", "net/minecraft/world/level/block/Block", "net/minecraft/resources/Identifier", "java/lang/String", Opcodes.INTEGER, "java/util/Iterator", "net/minecraft/world/level/block/state/BlockState", "net/minecraft/client/renderer/block/dispatch/BlockStateModel"}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new TypeInsnNode(Opcodes.NEW, "com/Polarice3/Goety/client/render/block/BakedLeavesModel"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "com/Polarice3/Goety/client/render/block/BakedLeavesModel", "<init>", "(Lnet/minecraft/client/renderer/block/dispatch/BlockStateModel;)V", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new InsnNode(Opcodes.POP));

        il.add(lNextState);
        il.add(new FrameNode(Opcodes.F_FULL, 8, new Object[]{"net/neoforged/neoforge/client/event/ModelEvent$ModifyBakingResult", "java/util/Map", "java/util/Iterator", "net/minecraft/world/level/block/Block", "net/minecraft/resources/Identifier", "java/lang/String", Opcodes.INTEGER, "java/util/Iterator"}, 0, new Object[]{}));
        il.add(new JumpInsnNode(Opcodes.GOTO, lStateLoop));

        il.add(lNextBlock);
        il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{"net/neoforged/neoforge/client/event/ModelEvent$ModifyBakingResult", "java/util/Map", "java/util/Iterator"}, 0, new Object[]{}));
        il.add(new JumpInsnNode(Opcodes.GOTO, lBlockLoop));

        il.add(lReturn);
        il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{"net/neoforged/neoforge/client/event/ModelEvent$ModifyBakingResult", "java/util/Map", "java/util/Iterator"}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));
        m.maxStack = 6;
        m.maxLocals = 10;
        addMarker(cn, "oalgo$fastGoetyLeavesBake");
    }

    static void patchIE(ClassNode cn) {
        String owner = "com/immersiveconvergence/api/client/split/SplitModelHandler";
        MethodNode m = requireMethod(
                cn,
                "onModifyBakingResult",
                "(Lnet/neoforged/neoforge/client/event/ModelEvent$ModifyBakingResult;)V");

        // Locate the first loop: starts at ALOAD 1; INVOKEINTERFACE Map.keySet, ends right before NEW java/util/HashMap; ... ASTORE 3
        AbstractInsnNode loopStart = null;
        AbstractInsnNode loopEnd = null;
        for (AbstractInsnNode insn = m.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (loopStart == null
                    && insn instanceof VarInsnNode vi
                    && vi.getOpcode() == Opcodes.ALOAD && vi.var == 1
                    && insn.getNext() instanceof MethodInsnNode mi
                    && mi.name.equals("keySet")) {
                loopStart = insn;
            }
            if (loopStart != null
                    && insn instanceof TypeInsnNode ti
                    && ti.getOpcode() == Opcodes.NEW
                    && ti.desc.equals("java/util/HashMap")) {
                // Find the label immediately preceding this NEW HashMap (the target of IFEQ from the first loop)
                AbstractInsnNode prev = insn.getPrevious();
                while (prev != null && !(prev instanceof LabelNode)) {
                    prev = prev.getPrevious();
                }
                loopEnd = (prev != null) ? prev : insn;
                break;
            }
        }
        if (loopStart == null || loopEnd == null) {
            throw new IllegalStateException("Could not locate first keySet loop in SplitModelHandler.onModifyBakingResult");
        }

        // Remove [loopStart .. loopEnd) and replace with oalgo$collectTargets(map, targets)
        AbstractInsnNode cur = loopStart;
        while (cur != null && cur != loopEnd) {
            AbstractInsnNode next = cur.getNext();
            m.instructions.remove(cur);
            cur = next;
        }
        InsnList call = new InsnList();
        call.add(new VarInsnNode(Opcodes.ALOAD, 1));
        call.add(new VarInsnNode(Opcodes.ALOAD, 2));
        call.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "oalgo$collectTargets", "(Ljava/util/Map;Ljava/util/Map;)V", false));
        m.instructions.insertBefore(loopEnd, call);

        // Fix the frame right after loopEnd (if it's a FrameNode) to ensure locals = [event, map, targets]
        AbstractInsnNode afterEnd = loopEnd.getNext();
        while (afterEnd != null && (afterEnd instanceof LineNumberNode)) {
            afterEnd = afterEnd.getNext();
        }
        if (afterEnd instanceof FrameNode) {
            m.instructions.set(
                    afterEnd,
                    new FrameNode(
                            Opcodes.F_FULL,
                            3,
                            new Object[]{
                                "net/neoforged/neoforge/client/event/ModelEvent$ModifyBakingResult",
                                "java/util/Map",
                                "java/util/Map"
                            },
                            0,
                            new Object[]{}));
        }

        // Add helper: private static void oalgo$collectTargets(Map models, Map targets)
        MethodNode helper = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                "oalgo$collectTargets",
                "(Ljava/util/Map;Ljava/util/Map;)V",
                null,
                null);
        InsnList il = helper.instructions;
        LabelNode lMachineLoop = new LabelNode();
        LabelNode lStateLoop = new LabelNode();
        LabelNode lNextState = new LabelNode();
        LabelNode lNextMachine = new LabelNode();
        LabelNode lReturn = new LabelNode();

        // Iterator mit = MACHINES.entrySet().iterator(); (local 2)
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "MACHINES", "Ljava/util/Map;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "entrySet", "()Ljava/util/Set;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));

        il.add(lMachineLoop);
        il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{"java/util/Map", "java/util/Map", "java/util/Iterator"}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lReturn));

        // Map.Entry e = (Map.Entry) mit.next(); (local 3)
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Map$Entry"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));

        // Block b = (Block) BuiltInRegistries.BLOCK.getValue((Identifier) e.getKey()); (local 4)
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/core/registries/BuiltInRegistries", "BLOCK", "Lnet/minecraft/core/DefaultedRegistry;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getKey", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/resources/Identifier"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/DefaultedRegistry", "getValue", "(Lnet/minecraft/resources/Identifier;)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/level/block/Block"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lNextMachine));

        // Machine machine = (Machine) e.getValue(); (local 5)
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getValue", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, owner + "$Machine"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lNextMachine));

        // Iterator sit = b.getStateDefinition().getPossibleStates().iterator(); (local 6)
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/Block", "getStateDefinition", "()Lnet/minecraft/world/level/block/state/StateDefinition;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/state/StateDefinition", "getPossibleStates", "()Lcom/google/common/collect/ImmutableList;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));

        il.add(lStateLoop);
        il.add(new FrameNode(Opcodes.F_FULL, 7, new Object[]{"java/util/Map", "java/util/Map", "java/util/Iterator", "java/util/Map$Entry", "net/minecraft/world/level/block/Block", owner + "$Machine", "java/util/Iterator"}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNextMachine));

        // BlockState st = (BlockState) sit.next(); (local 7)
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/level/block/state/BlockState"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));

        // if (!models.containsKey(st)) continue;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "containsKey", "(Ljava/lang/Object;)Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNextState));

        // EnumProperty prop = findFacingProperty(st); (local 8)
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "findFacingProperty", "(Lnet/minecraft/world/level/block/state/BlockState;)Lnet/minecraft/world/level/block/state/properties/EnumProperty;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lNextState));

        // Direction dir = (Direction) st.getValue(prop); (local 9)
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/state/BlockState", "getValue", "(Lnet/minecraft/world/level/block/state/properties/Property;)Ljava/lang/Comparable;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/core/Direction"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 9));

        // targets.put(st, new Target(machine, prop, dir));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new TypeInsnNode(Opcodes.NEW, owner + "$Target"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, owner + "$Target", "<init>", "(L" + owner + "$Machine;Lnet/minecraft/world/level/block/state/properties/EnumProperty;Lnet/minecraft/core/Direction;)V", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new InsnNode(Opcodes.POP));

        il.add(lNextState);
        il.add(new FrameNode(Opcodes.F_FULL, 7, new Object[]{"java/util/Map", "java/util/Map", "java/util/Iterator", "java/util/Map$Entry", "net/minecraft/world/level/block/Block", owner + "$Machine", "java/util/Iterator"}, 0, new Object[]{}));
        il.add(new JumpInsnNode(Opcodes.GOTO, lStateLoop));

        il.add(lNextMachine);
        il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{"java/util/Map", "java/util/Map", "java/util/Iterator"}, 0, new Object[]{}));
        il.add(new JumpInsnNode(Opcodes.GOTO, lMachineLoop));

        il.add(lReturn);
        il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{"java/util/Map", "java/util/Map", "java/util/Iterator"}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));
        helper.maxStack = 7;
        helper.maxLocals = 10;
        cn.methods.add(helper);

        addMarker(cn, "oalgo$fastSplitModelCollect");
    }

    static void patchAether(ClassNode cn) {
        String owner = "com/aetherteam/aether/client/renderer/AetherRenderers";
        MethodNode m = requireMethod(
                cn,
                "bakeModels",
                "(Lnet/neoforged/neoforge/client/event/ModelEvent$ModifyBakingResult;)V");
        m.instructions.clear();
        m.tryCatchBlocks.clear();
        m.localVariables = null;

        InsnList il = m.instructions;
        // Map map = event.getBakingResult().blockStateModels(); (local 1)
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/client/event/ModelEvent$ModifyBakingResult", "getBakingResult", "()Lnet/minecraft/client/resources/model/ModelBakery$BakingResult;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/resources/model/ModelBakery$BakingResult", "blockStateModels", "()Ljava/util/Map;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));

        // oalgo$wrapFastBlock(map, (Block) AetherBlocks.BERRY_BUSH.get());
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/aetherteam/aether/block/AetherBlocks", "BERRY_BUSH", "Lnet/neoforged/neoforge/registries/DeferredBlock;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/registries/DeferredBlock", "get", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/level/block/Block"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "oalgo$wrapFastBlock", "(Ljava/util/Map;Lnet/minecraft/world/level/block/Block;)V", false));

        // oalgo$wrapFastBlock(map, (Block) AetherBlocks.POTTED_BERRY_BUSH.get());
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/aetherteam/aether/block/AetherBlocks", "POTTED_BERRY_BUSH", "Lnet/neoforged/neoforge/registries/DeferredBlock;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/registries/DeferredBlock", "get", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/level/block/Block"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "oalgo$wrapFastBlock", "(Ljava/util/Map;Lnet/minecraft/world/level/block/Block;)V", false));

        il.add(new InsnNode(Opcodes.RETURN));
        m.maxStack = 3;
        m.maxLocals = 2;

        // Add helper: private static void oalgo$wrapFastBlock(Map map, Block block)
        MethodNode helper = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                "oalgo$wrapFastBlock",
                "(Ljava/util/Map;Lnet/minecraft/world/level/block/Block;)V",
                null,
                null);
        InsnList hl = helper.instructions;
        LabelNode lLoop = new LabelNode();
        LabelNode lNext = new LabelNode();
        LabelNode lRet = new LabelNode();

        hl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/Block", "getStateDefinition", "()Lnet/minecraft/world/level/block/state/StateDefinition;", false));
        hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/state/StateDefinition", "getPossibleStates", "()Lcom/google/common/collect/ImmutableList;", false));
        hl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "iterator", "()Ljava/util/Iterator;", true));
        hl.add(new VarInsnNode(Opcodes.ASTORE, 2));

        hl.add(lLoop);
        hl.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{"java/util/Map", "net/minecraft/world/level/block/Block", "java/util/Iterator"}, 0, new Object[]{}));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        hl.add(new JumpInsnNode(Opcodes.IFEQ, lRet));

        hl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        hl.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/level/block/state/BlockState"));
        hl.add(new VarInsnNode(Opcodes.ASTORE, 3));

        hl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 3));
        hl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        hl.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/client/renderer/block/dispatch/BlockStateModel"));
        hl.add(new VarInsnNode(Opcodes.ASTORE, 4));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 4));
        hl.add(new JumpInsnNode(Opcodes.IFNULL, lNext));

        hl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 3));
        hl.add(new TypeInsnNode(Opcodes.NEW, "com/aetherteam/aether/client/renderer/block/FastModel"));
        hl.add(new InsnNode(Opcodes.DUP));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 4));
        hl.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "com/aetherteam/aether/client/renderer/block/FastModel", "<init>", "(Lnet/minecraft/client/renderer/block/dispatch/BlockStateModel;)V", false));
        hl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "replace", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        hl.add(new InsnNode(Opcodes.POP));

        hl.add(lNext);
        hl.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{"java/util/Map", "net/minecraft/world/level/block/Block", "java/util/Iterator"}, 0, new Object[]{}));
        hl.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        hl.add(lRet);
        hl.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{"java/util/Map", "net/minecraft/world/level/block/Block", "java/util/Iterator"}, 0, new Object[]{}));
        hl.add(new InsnNode(Opcodes.RETURN));
        helper.maxStack = 5;
        helper.maxLocals = 5;
        cn.methods.add(helper);

        addMarker(cn, "oalgo$fastAetherBerryBake");
    }

    static String markerFor(String target) {
        switch (target) {
            case "ferritecore": return "oalgo$ferriteCacheSync";
            case "alexscaves": return "oalgo$fastEmissiveBake";
            case "goety": return "oalgo$fastGoetyLeavesBake";
            case "ie": return "oalgo$fastSplitModelCollect";
            case "aether": return "oalgo$fastAetherBerryBake";
            default: throw new IllegalArgumentException("Unknown target: " + target);
        }
    }

    public static void main(String[] args) throws Exception {
        String target = args[0];
        String mode = args[1];
        Path inPath = Paths.get(args[2]);
        Path outPath = args.length > 3 ? Paths.get(args[3]) : null;
        byte[] bytes = Files.readAllBytes(inPath);

        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);

        String marker = markerFor(target);
        boolean patched = hasMarker(cn, marker);
        if ("--check".equals(mode)) {
            System.out.println(cn.name + ": " + (patched ? "PATCHED" : "UNPATCHED"));
            System.exit(patched ? 0 : 1);
        }
        if (patched) {
            Files.write(outPath, bytes);
            System.out.println(cn.name + ": ALREADY_PATCHED");
            return;
        }

        switch (target) {
            case "ferritecore": patchFerriteCore(cn); break;
            case "alexscaves": patchAlexsCaves(cn); break;
            case "goety": patchGoety(cn); break;
            case "ie": patchIE(cn); break;
            case "aether": patchAether(cn); break;
            default: throw new IllegalArgumentException("Unknown target: " + target);
        }

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] outBytes = cw.toByteArray();

        ClassNode vcn = new ClassNode();
        new ClassReader(outBytes).accept(vcn, 0);
        verifyClass(vcn);

        Files.write(outPath, outBytes);
        System.out.println(cn.name + ": PATCHED_OK (" + outBytes.length + " bytes)");
    }
}
'''


def find_asm_classpath():
    roots = [
        r"C:\oalgocraft\_tech_lab_server\libraries\org\ow2\asm",
        r"C:\oalgocraft\_build\asm",
    ]
    jars = []
    for root in roots:
        if os.path.isdir(root):
            for dp, _, fns in os.walk(root):
                for fn in sorted(fns):
                    if fn.endswith(".jar"):
                        jars.append(os.path.join(dp, fn))
            if jars:
                break
    if not jars:
        raise RuntimeError("Could not locate OW2 ASM 9.x JARs")
    return os.pathsep.join(jars)


def rewrite_jar_deterministic(jar_path, replacements):
    tmp_jar = jar_path + ".tmp"
    with zipfile.ZipFile(jar_path, "r") as zin:
        infos = sorted(zin.infolist(), key=lambda i: i.filename)
        with zipfile.ZipFile(tmp_jar, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
            for info in infos:
                data = replacements.get(info.filename, zin.read(info.filename))
                zi = zipfile.ZipInfo(info.filename, date_time=(2026, 1, 1, 0, 0, 0))
                zi.compress_type = zipfile.ZIP_STORED if info.filename.endswith("/") else zipfile.ZIP_DEFLATED
                zi.external_attr = info.external_attr
                zout.writestr(zi, data)
    os.replace(tmp_jar, jar_path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--target", required=True, choices=sorted(TARGETS.keys()))
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    ap.add_argument("jar_path")
    args = ap.parse_args()

    target_class = TARGETS[args.target]
    if not os.path.isfile(args.jar_path):
        print(f"ERROR: JAR not found: {args.jar_path}", file=sys.stderr)
        sys.exit(2)

    try:
        with zipfile.ZipFile(args.jar_path, "r") as z:
            if target_class not in z.namelist():
                print(f"ERROR: Target class not found: {target_class}", file=sys.stderr)
                sys.exit(2)
    except zipfile.BadZipFile:
        print(f"ERROR: Not a valid JAR/ZIP: {args.jar_path}", file=sys.stderr)
        sys.exit(2)

    asm_cp = find_asm_classpath()
    with tempfile.TemporaryDirectory() as tmp:
        src = os.path.join(tmp, "PatchBootModelBake.java")
        with open(src, "w", encoding="utf-8") as f:
            f.write(JAVA_SRC)
        subprocess.run(["javac", "-cp", asm_cp, "-d", tmp, src], check=True)
        cp = tmp + os.pathsep + asm_cp

        in_f = os.path.join(tmp, "in.class")
        out_f = os.path.join(tmp, "out.class")
        with zipfile.ZipFile(args.jar_path, "r") as z:
            with open(in_f, "wb") as f:
                f.write(z.read(target_class))

        if args.check:
            r = subprocess.run(["java", "-cp", cp, "PatchBootModelBake", args.target, "--check", in_f])
            sys.exit(r.returncode)

        subprocess.run(["java", "-cp", cp, "PatchBootModelBake", args.target, "--apply", in_f, out_f], check=True)
        with open(out_f, "rb") as f:
            patched_bytes = f.read()
        rewrite_jar_deterministic(args.jar_path, {target_class: patched_bytes})
        print(f"OK: Patched {args.target} ({target_class}) in {args.jar_path}")


if __name__ == "__main__":
    main()
