#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher for Building Gadgets 2 runtime bugs on MC 26.4 / NeoForge 26.4.

Target: merged-suites-v5/QoL-Bundle-26.4.jar (preserves #352, #385, #398, fuse_v5)

Fixes 7 verified MC 26.4 runtime bugs in com.direwolf20.buildinggadgets2:
  1. [P0 Dedicated Server Crash] FakeRenderingWorld implements client-only
     net.minecraft.client.renderer.block.BlockAndTintGetter, causing
     NoClassDefFoundError on dedicated servers during every BuildingUtils.build()
     and BuildingUtils.exchange() call; getLightEngine() also calls client-only
     Minecraft.getInstance().level.getLightEngine() instead of realWorld.getLightEngine(),
     and getBlockEntity() dereferences EntityBlock.newBlockEntity() without a null check.
     Fix: strip BlockAndTintGetter + client-only methods from FakeRenderingWorld,
     make realWorld/lookingAt protected, fix getLightEngine() and null-guard
     getBlockEntity(); synthesize client-only ClientFakeRenderingWorld extending
     FakeRenderingWorld and implementing BlockAndTintGetter; wire VBORenderer's
     fakeRenderingWorld field & instantiation to ClientFakeRenderingWorld.
  2. [P0 Survival Energy Drain] BuildingUtils.useEnergy(ItemStack) extracts energy
     via detached OalgoEmptyItemAccess.forStack(stack) and commits the transaction
     without writing the updated DataComponentPatch back to the caller's ItemStack,
     leaving gadgets with infinite free energy in Survival.
     Fix: retain the ItemAccess and call
     stack.applyComponents(access.getResource().getComponentsPatch()) when
     extracted > 0.
  3. [P0 Nested Container Mutation Loss] BuildingUtils.checkInventoryForItems() and
     BuildingUtils.giveItemToPlayer() query Capabilities.Item.ITEM via detached
     OalgoEmptyItemAccess.forStack(slotStack) instead of
     ItemAccess.forHandlerIndex(PlayerInventoryWrapper.of(inv), i), silently dropping
     component updates on Shulker boxes and component-backed backpacks.
     Fix: switch both sites to ItemAccess.forHandlerIndex(PlayerInventoryWrapper.of(inv), i).
  4. [P1 Exchanging Wrong Pos] BuildingUtils.exchange() passes relative pos instead
     of pos.offset(lookingAt) into GadgetUtils.isValidBlockState(state, level, pos).
     Fix: pass pos.offset(lookingAt).
  5. [P1 Destruction Overlay] DestructionRenderer.render() checks anchor == null
     (impossible; getAnchorPos returns GadgetNBT.nullPos) and uses reference
     equality != against GadgetNBT.nullPos instead of .equals(...), and checks
     exact Blocks.AIR.defaultBlockState() instead of isAir().
     Fix: use isAir() + anchor.equals(GadgetNBT.nullPos) consistently.
  6. [P1 Cut-Paste NPE] ServerTickHandler.setCutStart(UUID, BlockPos) dereferences
     buildMap.get(uuid) without a null check, throwing NPE when a cut selection
     contains zero modifiable blocks.
     Fix: return early when buildMap.get(uuid) == null.
  7. [P2 Unbound Key Crash] ModeRadialMenu.tick() and DestructionGUI.tick() pass
     KeyBindings.menuSettings.getKey().getValue() directly to
     InputConstants.isKeyDown(int), throwing IndexOutOfBoundsException(-1) when
     unbound in MC 26.4 SDL3 ByteBuffer lookup.
     Fix: guard keyCode >= 0 via oalgo$isKeyDownSafe(int).

Zero mixins added; uses ClassReader.accept(cn, 0) + ClassWriter.COMPUTE_MAXS +
explicit FrameNodes only.

Exit codes:
  0 - patched (or up-to-date when --check)
  1 - pending (--check only)
  2 - invalid arguments / missing target / bytecode precondition mismatch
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

ZIP_DT = (2026, 4, 1, 0, 0, 0)

FAKE_WORLD_CLS = "com/direwolf20/buildinggadgets2/util/FakeRenderingWorld.class"
CLIENT_FAKE_WORLD_CLS = (
    "com/direwolf20/buildinggadgets2/client/renderer/ClientFakeRenderingWorld.class"
)
VBO_RENDERER_CLS = "com/direwolf20/buildinggadgets2/client/renderer/VBORenderer.class"
BUILDING_UTILS_CLS = "com/direwolf20/buildinggadgets2/util/BuildingUtils.class"
DESTRUCTION_RENDERER_CLS = (
    "com/direwolf20/buildinggadgets2/client/renderer/DestructionRenderer.class"
)
SERVER_TICK_CLS = (
    "com/direwolf20/buildinggadgets2/common/events/ServerTickHandler.class"
)
MODE_RADIAL_CLS = "com/direwolf20/buildinggadgets2/client/screen/ModeRadialMenu.class"
DESTRUCTION_GUI_CLS = (
    "com/direwolf20/buildinggadgets2/client/screen/DestructionGUI.class"
)

EXISTING_ENTRIES = (
    FAKE_WORLD_CLS,
    VBO_RENDERER_CLS,
    BUILDING_UTILS_CLS,
    DESTRUCTION_RENDERER_CLS,
    SERVER_TICK_CLS,
    MODE_RADIAL_CLS,
    DESTRUCTION_GUI_CLS,
)

JAVA_PATCHER = r"""
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Iterator;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.FieldNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TryCatchBlockNode;
import org.objectweb.asm.tree.TypeInsnNode;
import org.objectweb.asm.tree.VarInsnNode;

public final class Bg2RuntimeAsmPatcher implements Opcodes {
    private static final String FAKE_WORLD =
            "com/direwolf20/buildinggadgets2/util/FakeRenderingWorld";
    private static final String CLIENT_FAKE_WORLD =
            "com/direwolf20/buildinggadgets2/client/renderer/ClientFakeRenderingWorld";
    private static final String VBO_RENDERER =
            "com/direwolf20/buildinggadgets2/client/renderer/VBORenderer";
    private static final String BUILDING_UTILS =
            "com/direwolf20/buildinggadgets2/util/BuildingUtils";
    private static final String DESTRUCTION_RENDERER =
            "com/direwolf20/buildinggadgets2/client/renderer/DestructionRenderer";
    private static final String SERVER_TICK =
            "com/direwolf20/buildinggadgets2/common/events/ServerTickHandler";
    private static final String MODE_RADIAL =
            "com/direwolf20/buildinggadgets2/client/screen/ModeRadialMenu";
    private static final String DESTRUCTION_GUI =
            "com/direwolf20/buildinggadgets2/client/screen/DestructionGUI";

    private static final String BLOCK_AND_TINT =
            "net/minecraft/client/renderer/block/BlockAndTintGetter";
    private static final String LEVEL = "net/minecraft/world/level/Level";
    private static final String CLIENT_LEVEL = "net/minecraft/client/multiplayer/ClientLevel";
    private static final String BLOCK_POS = "net/minecraft/core/BlockPos";
    private static final String VEC3I = "net/minecraft/core/Vec3i";
    private static final String BLOCK_STATE = "net/minecraft/world/level/block/state/BlockState";
    private static final String BLOCK = "net/minecraft/world/level/block/Block";
    private static final String BLOCKS = "net/minecraft/world/level/block/Blocks";
    private static final String ENTITY_BLOCK = "net/minecraft/world/level/block/EntityBlock";
    private static final String BLOCK_ENTITY = "net/minecraft/world/level/block/entity/BlockEntity";
    private static final String CARDINAL_LIGHTING = "net/minecraft/world/level/CardinalLighting";
    private static final String COLOR_RESOLVER = "net/minecraft/world/level/ColorResolver";
    private static final String LIGHT_ENGINE =
            "net/minecraft/world/level/lighting/LevelLightEngine";
    private static final String MINECRAFT = "net/minecraft/client/Minecraft";
    private static final String INPUT_CONSTANTS = "com/mojang/blaze3d/platform/InputConstants";

    private static final String ITEM = "net/minecraft/world/item/Item";
    private static final String ITEM_STACK = "net/minecraft/world/item/ItemStack";
    private static final String DATA_COMPONENT_PATCH =
            "net/minecraft/core/component/DataComponentPatch";
    private static final String BASE_GADGET =
            "com/direwolf20/buildinggadgets2/common/items/BaseGadget";
    private static final String OALGO_EMPTY_ACCESS =
            "com/direwolf20/buildinggadgets2/util/OalgoEmptyItemAccess";
    private static final String ITEM_ACCESS =
            "net/neoforged/neoforge/transfer/access/ItemAccess";
    private static final String ITEM_RESOURCE =
            "net/neoforged/neoforge/transfer/item/ItemResource";
    private static final String PLAYER_INV_WRAPPER =
            "net/neoforged/neoforge/transfer/item/PlayerInventoryWrapper";
    private static final String RESOURCE_HANDLER =
            "net/neoforged/neoforge/transfer/ResourceHandler";
    private static final String CAP_ENERGY =
            "net/neoforged/neoforge/capabilities/Capabilities$Energy";
    private static final String CAP_ITEM =
            "net/neoforged/neoforge/capabilities/Capabilities$Item";
    private static final String ITEM_CAPABILITY =
            "net/neoforged/neoforge/capabilities/ItemCapability";
    private static final String ENERGY_HANDLER =
            "net/neoforged/neoforge/transfer/energy/EnergyHandler";
    private static final String TRANSACTION =
            "net/neoforged/neoforge/transfer/transaction/Transaction";
    private static final String TRANSACTION_CTX =
            "net/neoforged/neoforge/transfer/transaction/TransactionContext";
    private static final String GADGET_UTILS = "com/direwolf20/buildinggadgets2/util/GadgetUtils";
    private static final String GADGET_NBT = "com/direwolf20/buildinggadgets2/util/GadgetNBT";
    private static final String SERVER_BUILD_LIST =
            "com/direwolf20/buildinggadgets2/common/events/ServerBuildList";

    private static final String FAKE_INIT_DESC =
            "(Lnet/minecraft/world/level/Level;Ljava/util/ArrayList;Lnet/minecraft/core/BlockPos;)V";
    private static final String SAFE_KEY_HELPER = "oalgo$isKeyDownSafe";

    public static void main(String[] args) throws Exception {
        if (args.length != 2) {
            System.err.println("Usage: Bg2RuntimeAsmPatcher <check|apply> <dir>");
            System.exit(2);
        }
        boolean apply = "apply".equals(args[0]);
        if (!apply && !"check".equals(args[0])) {
            System.err.println("Unknown mode: " + args[0]);
            System.exit(2);
        }
        Path dir = Path.of(args[1]);
        try {
            boolean p1 = patchFakeRenderingWorld(dir, apply);
            boolean p2 = patchClientFakeRenderingWorld(dir, apply);
            boolean p3 = patchVboRenderer(dir, apply);
            boolean p4 = patchBuildingUtils(dir, apply);
            boolean p5 = patchDestructionRenderer(dir, apply);
            boolean p6 = patchServerTickHandler(dir, apply);
            boolean p7 = patchSafeIsKeyDown(dir, MODE_RADIAL, apply);
            boolean p8 = patchSafeIsKeyDown(dir, DESTRUCTION_GUI, apply);

            int pendingCount = (p1 ? 1 : 0) + (p2 ? 1 : 0) + (p3 ? 1 : 0) + (p4 ? 1 : 0)
                    + (p5 ? 1 : 0) + (p6 ? 1 : 0) + (p7 ? 1 : 0) + (p8 ? 1 : 0);
            if (!apply) {
                if (pendingCount == 0) {
                    System.exit(0);
                } else if (pendingCount == 8) {
                    System.exit(1);
                } else {
                    System.err.println(
                            "Precondition failed: partial patch state (" + pendingCount + "/8 pending): "
                                    + "fakeWorld=" + p1 + " clientFake=" + p2 + " vbo=" + p3
                                    + " buildUtils=" + p4 + " destRender=" + p5
                                    + " tickHandler=" + p6 + " radial=" + p7 + " destGui=" + p8);
                    System.exit(2);
                }
            }
        } catch (IllegalStateException e) {
            System.err.println(e.getMessage());
            System.exit(2);
        }
    }

    private static ClassNode readClass(Path path) throws IOException {
        ClassReader cr = new ClassReader(Files.readAllBytes(path));
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        return cn;
    }

    private static void writeClass(Path path, ClassNode cn) throws IOException {
        Files.createDirectories(path.getParent());
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Files.write(path, cw.toByteArray());
    }

    private static FieldNode findField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) {
            if (name.equals(fn.name)) {
                return fn;
            }
        }
        return null;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) {
                return mn;
            }
        }
        return null;
    }

    private static MethodNode requireMethod(ClassNode cn, String name, String desc) {
        MethodNode mn = findMethod(cn, name, desc);
        if (mn == null) {
            throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
        }
        return mn;
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        while (n != null && n.getOpcode() < 0) {
            n = n.getNext();
        }
        return n;
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode n) {
        while (n != null && n.getOpcode() < 0) {
            n = n.getPrevious();
        }
        return n;
    }

    // -------------------------------------------------------------------------
    // 1. FakeRenderingWorld: remove client-only BlockAndTintGetter & client calls
    // -------------------------------------------------------------------------
    private static boolean patchFakeRenderingWorld(Path dir, boolean apply) throws IOException {
        Path p = dir.resolve(FAKE_WORLD + ".class");
        ClassNode cn = readClass(p);

        FieldNode fReal = findField(cn, "realWorld");
        FieldNode fLook = findField(cn, "lookingAt");
        if (fReal == null || fLook == null) {
            throw new IllegalStateException("FakeRenderingWorld missing realWorld/lookingAt fields");
        }
        MethodNode mLight = requireMethod(cn, "getLightEngine", "()L" + LIGHT_ENGINE + ";");
        MethodNode mBe = requireMethod(cn, "getBlockEntity", "(L" + BLOCK_POS + ";)L" + BLOCK_ENTITY + ";");
        MethodNode mCard = findMethod(cn, "cardinalLighting", "()L" + CARDINAL_LIGHTING + ";");
        MethodNode mTint = findMethod(cn, "getBlockTint", "(L" + BLOCK_POS + ";L" + COLOR_RESOLVER + ";)I");

        boolean hasBlockAndTint = cn.interfaces.contains(BLOCK_AND_TINT);
        boolean fieldsProtected =
                (fReal.access & ACC_PROTECTED) != 0 && (fLook.access & ACC_PROTECTED) != 0;
        boolean fieldsPrivate =
                (fReal.access & ACC_PRIVATE) != 0 && (fLook.access & ACC_PRIVATE) != 0;

        boolean lightUsesMinecraft = false;
        boolean lightUsesRealWorld = false;
        for (AbstractInsnNode n = mLight.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && MINECRAFT.equals(mi.owner)) {
                lightUsesMinecraft = true;
            }
            if (n instanceof FieldInsnNode fi && FAKE_WORLD.equals(fi.owner) && "realWorld".equals(fi.name)) {
                lightUsesRealWorld = true;
            }
        }

        boolean beHasNullGuard = false;
        for (AbstractInsnNode n = mBe.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof JumpInsnNode ji && ji.getOpcode() == IFNULL) {
                beHasNullGuard = true;
                break;
            }
        }

        boolean isPatched = !hasBlockAndTint && fieldsProtected && mCard == null && mTint == null
                && !lightUsesMinecraft && lightUsesRealWorld && beHasNullGuard;
        boolean isOrig = hasBlockAndTint && fieldsPrivate && mCard != null && mTint != null
                && lightUsesMinecraft && !lightUsesRealWorld && !beHasNullGuard;

        if (isPatched) {
            return false;
        }
        if (!isOrig) {
            throw new IllegalStateException(
                    "Precondition failed in FakeRenderingWorld: hasBlockAndTint=" + hasBlockAndTint
                            + " fieldsProtected=" + fieldsProtected + " mCard=" + (mCard != null)
                            + " mTint=" + (mTint != null) + " lightMc=" + lightUsesMinecraft
                            + " lightReal=" + lightUsesRealWorld + " beGuard=" + beHasNullGuard);
        }
        if (!apply) {
            return true;
        }

        cn.interfaces.remove(BLOCK_AND_TINT);
        fReal.access = (fReal.access & ~ACC_PRIVATE) | ACC_PROTECTED;
        fLook.access = (fLook.access & ~ACC_PRIVATE) | ACC_PROTECTED;
        cn.methods.remove(mCard);
        cn.methods.remove(mTint);

        // Rewrite getLightEngine(): return this.realWorld.getLightEngine();
        mLight.instructions.clear();
        mLight.tryCatchBlocks.clear();
        mLight.localVariables = null;
        mLight.instructions.add(new VarInsnNode(ALOAD, 0));
        mLight.instructions.add(new FieldInsnNode(GETFIELD, FAKE_WORLD, "realWorld", "L" + LEVEL + ";"));
        mLight.instructions.add(
                new MethodInsnNode(INVOKEVIRTUAL, LEVEL, "getLightEngine", "()L" + LIGHT_ENGINE + ";", false));
        mLight.instructions.add(new InsnNode(ARETURN));

        // Rewrite getBlockEntity(BlockPos): add null-check before be.setLevel(this.realWorld)
        mBe.instructions.clear();
        mBe.tryCatchBlocks.clear();
        mBe.localVariables = null;
        LabelNode lRetBe = new LabelNode();
        LabelNode lRetNull = new LabelNode();
        InsnList beInsns = mBe.instructions;
        beInsns.add(new VarInsnNode(ALOAD, 0));
        beInsns.add(new VarInsnNode(ALOAD, 1));
        beInsns.add(new MethodInsnNode(
                INVOKEVIRTUAL, FAKE_WORLD, "getBlockState", "(L" + BLOCK_POS + ";)L" + BLOCK_STATE + ";", false));
        beInsns.add(new VarInsnNode(ASTORE, 2));
        beInsns.add(new VarInsnNode(ALOAD, 2));
        beInsns.add(new MethodInsnNode(INVOKEVIRTUAL, BLOCK_STATE, "hasBlockEntity", "()Z", false));
        beInsns.add(new JumpInsnNode(IFEQ, lRetNull));
        beInsns.add(new VarInsnNode(ALOAD, 2));
        beInsns.add(new MethodInsnNode(INVOKEVIRTUAL, BLOCK_STATE, "getBlock", "()L" + BLOCK + ";", false));
        beInsns.add(new TypeInsnNode(CHECKCAST, ENTITY_BLOCK));
        beInsns.add(new VarInsnNode(ALOAD, 1));
        beInsns.add(new VarInsnNode(ALOAD, 0));
        beInsns.add(new FieldInsnNode(GETFIELD, FAKE_WORLD, "lookingAt", "L" + BLOCK_POS + ";"));
        beInsns.add(new MethodInsnNode(
                INVOKEVIRTUAL, BLOCK_POS, "offset", "(L" + VEC3I + ";)L" + BLOCK_POS + ";", false));
        beInsns.add(new VarInsnNode(ALOAD, 2));
        beInsns.add(new MethodInsnNode(
                INVOKEINTERFACE,
                ENTITY_BLOCK,
                "newBlockEntity",
                "(L" + BLOCK_POS + ";L" + BLOCK_STATE + ";)L" + BLOCK_ENTITY + ";",
                true));
        beInsns.add(new VarInsnNode(ASTORE, 3));
        beInsns.add(new VarInsnNode(ALOAD, 3));
        beInsns.add(new JumpInsnNode(IFNULL, lRetBe));
        beInsns.add(new VarInsnNode(ALOAD, 3));
        beInsns.add(new VarInsnNode(ALOAD, 0));
        beInsns.add(new FieldInsnNode(GETFIELD, FAKE_WORLD, "realWorld", "L" + LEVEL + ";"));
        beInsns.add(new MethodInsnNode(INVOKEVIRTUAL, BLOCK_ENTITY, "setLevel", "(L" + LEVEL + ";)V", false));
        beInsns.add(lRetBe);
        beInsns.add(new FrameNode(
                F_FULL,
                4,
                new Object[] { FAKE_WORLD, BLOCK_POS, BLOCK_STATE, BLOCK_ENTITY },
                0,
                new Object[0]));
        beInsns.add(new VarInsnNode(ALOAD, 3));
        beInsns.add(new InsnNode(ARETURN));
        beInsns.add(lRetNull);
        beInsns.add(new FrameNode(
                F_FULL,
                3,
                new Object[] { FAKE_WORLD, BLOCK_POS, BLOCK_STATE },
                0,
                new Object[0]));
        beInsns.add(new InsnNode(ACONST_NULL));
        beInsns.add(new InsnNode(ARETURN));

        writeClass(p, cn);
        return true;
    }

    // -------------------------------------------------------------------------
    // 2. Synthesize client-only ClientFakeRenderingWorld
    // -------------------------------------------------------------------------
    private static boolean patchClientFakeRenderingWorld(Path dir, boolean apply) throws IOException {
        Path p = dir.resolve(CLIENT_FAKE_WORLD + ".class");
        if (Files.isRegularFile(p)) {
            ClassNode existing = readClass(p);
            if (!FAKE_WORLD.equals(existing.superName) || !existing.interfaces.contains(BLOCK_AND_TINT)) {
                throw new IllegalStateException("Unexpected existing ClientFakeRenderingWorld class");
            }
            return false;
        }
        if (!apply) {
            return true;
        }

        ClassNode cn = new ClassNode();
        cn.version = V21;
        cn.access = ACC_PUBLIC | ACC_SUPER;
        cn.name = CLIENT_FAKE_WORLD;
        cn.superName = FAKE_WORLD;
        cn.interfaces.add(BLOCK_AND_TINT);

        // Constructor: super(level, list, lookingAt)
        MethodNode init = new MethodNode(ACC_PUBLIC, "<init>", FAKE_INIT_DESC, null, null);
        init.instructions.add(new VarInsnNode(ALOAD, 0));
        init.instructions.add(new VarInsnNode(ALOAD, 1));
        init.instructions.add(new VarInsnNode(ALOAD, 2));
        init.instructions.add(new VarInsnNode(ALOAD, 3));
        init.instructions.add(new MethodInsnNode(INVOKESPECIAL, FAKE_WORLD, "<init>", FAKE_INIT_DESC, false));
        init.instructions.add(new InsnNode(RETURN));
        cn.methods.add(init);

        // public CardinalLighting cardinalLighting()
        MethodNode card = new MethodNode(
                ACC_PUBLIC, "cardinalLighting", "()L" + CARDINAL_LIGHTING + ";", null, null);
        LabelNode lCardFallback = new LabelNode();
        card.instructions.add(new VarInsnNode(ALOAD, 0));
        card.instructions.add(new FieldInsnNode(GETFIELD, CLIENT_FAKE_WORLD, "realWorld", "L" + LEVEL + ";"));
        card.instructions.add(new VarInsnNode(ASTORE, 1));
        card.instructions.add(new VarInsnNode(ALOAD, 1));
        card.instructions.add(new TypeInsnNode(INSTANCEOF, CLIENT_LEVEL));
        card.instructions.add(new JumpInsnNode(IFEQ, lCardFallback));
        card.instructions.add(new VarInsnNode(ALOAD, 1));
        card.instructions.add(new TypeInsnNode(CHECKCAST, CLIENT_LEVEL));
        card.instructions.add(new MethodInsnNode(
                INVOKEVIRTUAL, CLIENT_LEVEL, "cardinalLighting", "()L" + CARDINAL_LIGHTING + ";", false));
        card.instructions.add(new InsnNode(ARETURN));
        card.instructions.add(lCardFallback);
        card.instructions.add(new FrameNode(
                F_FULL, 2, new Object[] { CLIENT_FAKE_WORLD, LEVEL }, 0, new Object[0]));
        card.instructions.add(new FieldInsnNode(
                GETSTATIC, CARDINAL_LIGHTING, "DEFAULT", "L" + CARDINAL_LIGHTING + ";"));
        card.instructions.add(new InsnNode(ARETURN));
        cn.methods.add(card);

        // public int getBlockTint(BlockPos pos, ColorResolver resolver)
        MethodNode tint = new MethodNode(
                ACC_PUBLIC, "getBlockTint", "(L" + BLOCK_POS + ";L" + COLOR_RESOLVER + ";)I", null, null);
        LabelNode lTintFallback = new LabelNode();
        tint.instructions.add(new VarInsnNode(ALOAD, 0));
        tint.instructions.add(new FieldInsnNode(GETFIELD, CLIENT_FAKE_WORLD, "realWorld", "L" + LEVEL + ";"));
        tint.instructions.add(new VarInsnNode(ASTORE, 3));
        tint.instructions.add(new VarInsnNode(ALOAD, 3));
        tint.instructions.add(new TypeInsnNode(INSTANCEOF, CLIENT_LEVEL));
        tint.instructions.add(new JumpInsnNode(IFEQ, lTintFallback));
        tint.instructions.add(new VarInsnNode(ALOAD, 3));
        tint.instructions.add(new TypeInsnNode(CHECKCAST, CLIENT_LEVEL));
        tint.instructions.add(new VarInsnNode(ALOAD, 1));
        tint.instructions.add(new VarInsnNode(ALOAD, 0));
        tint.instructions.add(new FieldInsnNode(GETFIELD, CLIENT_FAKE_WORLD, "lookingAt", "L" + BLOCK_POS + ";"));
        tint.instructions.add(new MethodInsnNode(
                INVOKEVIRTUAL, BLOCK_POS, "offset", "(L" + VEC3I + ";)L" + BLOCK_POS + ";", false));
        tint.instructions.add(new VarInsnNode(ALOAD, 2));
        tint.instructions.add(new MethodInsnNode(
                INVOKEVIRTUAL,
                CLIENT_LEVEL,
                "getBlockTint",
                "(L" + BLOCK_POS + ";L" + COLOR_RESOLVER + ";)I",
                false));
        tint.instructions.add(new InsnNode(IRETURN));
        tint.instructions.add(lTintFallback);
        tint.instructions.add(new FrameNode(
                F_FULL,
                4,
                new Object[] { CLIENT_FAKE_WORLD, BLOCK_POS, COLOR_RESOLVER, LEVEL },
                0,
                new Object[0]));
        tint.instructions.add(new InsnNode(ICONST_M1));
        tint.instructions.add(new InsnNode(IRETURN));
        cn.methods.add(tint);

        writeClass(p, cn);
        return true;
    }

    // -------------------------------------------------------------------------
    // 3. VBORenderer: wire fakeRenderingWorld field & generateRender to ClientFakeRenderingWorld
    // -------------------------------------------------------------------------
    private static boolean patchVboRenderer(Path dir, boolean apply) throws IOException {
        Path p = dir.resolve(VBO_RENDERER + ".class");
        ClassNode cn = readClass(p);

        FieldNode fFake = findField(cn, "fakeRenderingWorld");
        if (fFake == null) {
            throw new IllegalStateException("VBORenderer missing fakeRenderingWorld field");
        }
        String origDesc = "L" + FAKE_WORLD + ";";
        String newDesc = "L" + CLIENT_FAKE_WORLD + ";";

        MethodNode mGen = requireMethod(
                cn,
                "generateRender",
                "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;"
                        + "Lnet/minecraft/world/item/ItemStack;FLjava/util/ArrayList;Ljava/util/Map;)V");

        int genNewOrig = 0;
        int genNewPatched = 0;
        for (AbstractInsnNode n = mGen.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == NEW) {
                if (FAKE_WORLD.equals(ti.desc)) {
                    genNewOrig++;
                } else if (CLIENT_FAKE_WORLD.equals(ti.desc)) {
                    genNewPatched++;
                }
            }
        }

        boolean isPatched = newDesc.equals(fFake.desc) && genNewOrig == 0 && genNewPatched == 1;
        boolean isOrig = origDesc.equals(fFake.desc) && genNewOrig == 1 && genNewPatched == 0;
        if (isPatched) {
            return false;
        }
        if (!isOrig) {
            throw new IllegalStateException(
                    "Precondition failed in VBORenderer: fieldDesc=" + fFake.desc
                            + " genNewOrig=" + genNewOrig + " genNewPatched=" + genNewPatched);
        }
        if (!apply) {
            return true;
        }

        fFake.desc = newDesc;
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FieldInsnNode fi
                        && VBO_RENDERER.equals(fi.owner)
                        && "fakeRenderingWorld".equals(fi.name)
                        && origDesc.equals(fi.desc)) {
                    fi.desc = newDesc;
                }
            }
        }
        for (AbstractInsnNode n = mGen.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == NEW && FAKE_WORLD.equals(ti.desc)) {
                ti.desc = CLIENT_FAKE_WORLD;
            } else if (n instanceof MethodInsnNode mi && mi.getOpcode() == INVOKESPECIAL
                    && FAKE_WORLD.equals(mi.owner) && "<init>".equals(mi.name)
                    && FAKE_INIT_DESC.equals(mi.desc)) {
                mi.owner = CLIENT_FAKE_WORLD;
            }
        }

        writeClass(p, cn);
        return true;
    }

    // -------------------------------------------------------------------------
    // 4. BuildingUtils: useEnergy write-back, forHandlerIndex in item loops, exchange pos.offset
    // -------------------------------------------------------------------------
    private static boolean patchBuildingUtils(Path dir, boolean apply) throws IOException {
        Path p = dir.resolve(BUILDING_UTILS + ".class");
        ClassNode cn = readClass(p);

        MethodNode mUseEnergy = requireMethod(cn, "useEnergy", "(L" + ITEM_STACK + ";)V");
        MethodNode mCheckInv = requireMethod(
                cn, "checkInventoryForItems", "(Lnet/minecraft/world/entity/player/Inventory;Ljava/util/List;Z)V");
        MethodNode mGiveItem = requireMethod(
                cn,
                "giveItemToPlayer",
                "(Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/world/item/ItemStack;"
                        + "Lnet/minecraft/core/GlobalPos;Lnet/minecraft/core/Direction;)V");
        MethodNode mExchange = requireMethod(
                cn,
                "exchange",
                "(Lnet/minecraft/world/level/Level;Lnet/minecraft/world/entity/player/Player;"
                        + "Ljava/util/ArrayList;Lnet/minecraft/core/BlockPos;"
                        + "Lnet/minecraft/world/item/ItemStack;ZZ)Ljava/util/UUID;");

        // 4a. Check useEnergy
        boolean energyHasApplyComp = false;
        boolean energyHasExtractPop = false;
        for (AbstractInsnNode n = mUseEnergy.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && ITEM_STACK.equals(mi.owner)
                    && "applyComponents".equals(mi.name)
                    && ("(L" + DATA_COMPONENT_PATCH + ";)V").equals(mi.desc)) {
                energyHasApplyComp = true;
            }
            if (n instanceof MethodInsnNode mi && ENERGY_HANDLER.equals(mi.owner)
                    && "extract".equals(mi.name)) {
                AbstractInsnNode nxt = nextReal(n.getNext());
                if (nxt != null && nxt.getOpcode() == POP) {
                    energyHasExtractPop = true;
                }
            }
        }

        // 4b. Check checkInventoryForItems (inv=local 0, idx=local 3, slotStack=local 4)
        MethodInsnNode checkInvOrig = findForStackItemCap(mCheckInv, 4);
        boolean checkInvPatched = hasHandlerIndexItemCap(mCheckInv, 0, 3);

        // 4c. Check giveItemToPlayer (inv=local 6, idx=local 7, slotStack=local 8)
        MethodInsnNode giveItemOrig = findForStackItemCap(mGiveItem, 8);
        boolean giveItemPatched = hasHandlerIndexItemCap(mGiveItem, 6, 7);

        // 4d. Check exchange isValidBlockState(..., level, pos) vs (..., level, pos.offset(lookingAt))
        MethodInsnNode exchIsValid = null;
        boolean exchUsesOffset = false;
        boolean exchUsesRawPos = false;
        for (AbstractInsnNode n = mExchange.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == INVOKESTATIC
                    && GADGET_UTILS.equals(mi.owner) && "isValidBlockState".equals(mi.name)
                    && ("(L" + BLOCK_STATE + ";L" + LEVEL + ";L" + BLOCK_POS + ";)Z").equals(mi.desc)) {
                if (exchIsValid != null) {
                    throw new IllegalStateException("Multiple isValidBlockState calls in BuildingUtils.exchange");
                }
                exchIsValid = mi;
                AbstractInsnNode prev = prevReal(n.getPrevious());
                if (prev instanceof VarInsnNode vi && vi.getOpcode() == ALOAD && vi.var == 14) {
                    exchUsesRawPos = true;
                } else if (prev instanceof MethodInsnNode pm && BLOCK_POS.equals(pm.owner)
                        && "offset".equals(pm.name)) {
                    exchUsesOffset = true;
                }
            }
        }

        boolean isPatched = energyHasApplyComp && !energyHasExtractPop
                && checkInvOrig == null && checkInvPatched
                && giveItemOrig == null && giveItemPatched
                && exchIsValid != null && exchUsesOffset && !exchUsesRawPos;
        boolean isOrig = !energyHasApplyComp && energyHasExtractPop
                && checkInvOrig != null && !checkInvPatched
                && giveItemOrig != null && !giveItemPatched
                && exchIsValid != null && !exchUsesOffset && exchUsesRawPos;

        if (isPatched) {
            return false;
        }
        if (!isOrig) {
            throw new IllegalStateException(
                    "Precondition failed in BuildingUtils: energyApply=" + energyHasApplyComp
                            + " energyPop=" + energyHasExtractPop
                            + " checkInvOrig=" + (checkInvOrig != null) + " checkInvPatched=" + checkInvPatched
                            + " giveOrig=" + (giveItemOrig != null) + " givePatched=" + giveItemPatched
                            + " exchOffset=" + exchUsesOffset + " exchRaw=" + exchUsesRawPos);
        }
        if (!apply) {
            return true;
        }

        // Apply 4a: rewrite useEnergy(ItemStack) cleanly with component write-back
        mUseEnergy.instructions.clear();
        mUseEnergy.tryCatchBlocks.clear();
        mUseEnergy.localVariables = null;

        LabelNode lIsGadget = new LabelNode();
        LabelNode lHasEnergy = new LabelNode();
        LabelNode lTryStart = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        LabelNode lRet = new LabelNode();
        mUseEnergy.tryCatchBlocks.add(
                new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, "java/lang/Throwable"));

        InsnList eu = mUseEnergy.instructions;
        eu.add(new VarInsnNode(ALOAD, 0));
        eu.add(new MethodInsnNode(INVOKEVIRTUAL, ITEM_STACK, "getItem", "()L" + ITEM + ";", false));
        eu.add(new InsnNode(DUP));
        eu.add(new TypeInsnNode(INSTANCEOF, BASE_GADGET));
        eu.add(new JumpInsnNode(IFNE, lIsGadget));
        eu.add(new InsnNode(POP));
        eu.add(new InsnNode(RETURN));
        eu.add(lIsGadget);
        eu.add(new FrameNode(F_FULL, 1, new Object[] { ITEM_STACK }, 1, new Object[] { ITEM }));
        eu.add(new TypeInsnNode(CHECKCAST, BASE_GADGET));
        eu.add(new VarInsnNode(ASTORE, 1));
        eu.add(new VarInsnNode(ALOAD, 0));
        eu.add(new MethodInsnNode(
                INVOKESTATIC, OALGO_EMPTY_ACCESS, "forStack", "(L" + ITEM_STACK + ";)L" + ITEM_ACCESS + ";", false));
        eu.add(new VarInsnNode(ASTORE, 2));
        eu.add(new VarInsnNode(ALOAD, 2));
        eu.add(new FieldInsnNode(GETSTATIC, CAP_ENERGY, "ITEM", "L" + ITEM_CAPABILITY + ";"));
        eu.add(new MethodInsnNode(
                INVOKEINTERFACE,
                ITEM_ACCESS,
                "getCapability",
                "(L" + ITEM_CAPABILITY + ";)Ljava/lang/Object;",
                true));
        eu.add(new TypeInsnNode(CHECKCAST, ENERGY_HANDLER));
        eu.add(new VarInsnNode(ASTORE, 3));
        eu.add(new VarInsnNode(ALOAD, 3));
        eu.add(new JumpInsnNode(IFNONNULL, lHasEnergy));
        eu.add(new InsnNode(RETURN));
        eu.add(lHasEnergy);
        eu.add(new FrameNode(
                F_FULL,
                4,
                new Object[] { ITEM_STACK, BASE_GADGET, ITEM_ACCESS, ENERGY_HANDLER },
                0,
                new Object[0]));
        eu.add(new VarInsnNode(ALOAD, 1));
        eu.add(new MethodInsnNode(INVOKEVIRTUAL, BASE_GADGET, "getEnergyCost", "()I", false));
        eu.add(new VarInsnNode(ISTORE, 4));
        eu.add(new MethodInsnNode(INVOKESTATIC, TRANSACTION, "openRoot", "()L" + TRANSACTION + ";", false));
        eu.add(new VarInsnNode(ASTORE, 5));
        eu.add(lTryStart);
        eu.add(new VarInsnNode(ALOAD, 3));
        eu.add(new VarInsnNode(ILOAD, 4));
        eu.add(new VarInsnNode(ALOAD, 5));
        eu.add(new MethodInsnNode(
                INVOKEINTERFACE, ENERGY_HANDLER, "extract", "(IL" + TRANSACTION_CTX + ";)I", true));
        eu.add(new VarInsnNode(ISTORE, 6));
        eu.add(new VarInsnNode(ALOAD, 5));
        eu.add(new MethodInsnNode(INVOKEVIRTUAL, TRANSACTION, "commit", "()V", false));
        eu.add(lTryEnd);
        eu.add(new VarInsnNode(ALOAD, 5));
        eu.add(new MethodInsnNode(INVOKEVIRTUAL, TRANSACTION, "close", "()V", false));
        eu.add(new VarInsnNode(ILOAD, 6));
        eu.add(new JumpInsnNode(IFLE, lRet));
        eu.add(new VarInsnNode(ALOAD, 0));
        eu.add(new VarInsnNode(ALOAD, 2));
        eu.add(new MethodInsnNode(
                INVOKEINTERFACE, ITEM_ACCESS, "getResource", "()L" + ITEM_RESOURCE + ";", true));
        eu.add(new MethodInsnNode(
                INVOKEVIRTUAL, ITEM_RESOURCE, "getComponentsPatch", "()L" + DATA_COMPONENT_PATCH + ";", false));
        eu.add(new MethodInsnNode(
                INVOKEVIRTUAL, ITEM_STACK, "applyComponents", "(L" + DATA_COMPONENT_PATCH + ";)V", false));
        eu.add(lRet);
        eu.add(new FrameNode(
                F_FULL,
                7,
                new Object[] { ITEM_STACK, BASE_GADGET, ITEM_ACCESS, ENERGY_HANDLER, INTEGER, TRANSACTION, INTEGER },
                0,
                new Object[0]));
        eu.add(new InsnNode(RETURN));
        eu.add(lCatch);
        eu.add(new FrameNode(
                F_FULL,
                6,
                new Object[] { ITEM_STACK, BASE_GADGET, ITEM_ACCESS, ENERGY_HANDLER, INTEGER, TRANSACTION },
                1,
                new Object[] { "java/lang/Throwable" }));
        eu.add(new VarInsnNode(ASTORE, 7));
        eu.add(new VarInsnNode(ALOAD, 5));
        eu.add(new MethodInsnNode(INVOKEVIRTUAL, TRANSACTION, "close", "()V", false));
        eu.add(new VarInsnNode(ALOAD, 7));
        eu.add(new InsnNode(ATHROW));

        // Apply 4b & 4c: replace ALOAD slotStack + OalgoEmptyItemAccess.forStack with
        // PlayerInventoryWrapper.of(inv) + ItemAccess.forHandlerIndex(wrapper, idx)
        replaceForStackWithHandlerIndex(mCheckInv, checkInvOrig, 0, 3);
        replaceForStackWithHandlerIndex(mGiveItem, giveItemOrig, 6, 7);

        // Apply 4d: insert ALOAD 3; INVOKEVIRTUAL BlockPos.offset(Vec3i)BlockPos before isValidBlockState
        InsnList off = new InsnList();
        off.add(new VarInsnNode(ALOAD, 3));
        off.add(new MethodInsnNode(
                INVOKEVIRTUAL, BLOCK_POS, "offset", "(L" + VEC3I + ";)L" + BLOCK_POS + ";", false));
        mExchange.instructions.insertBefore(exchIsValid, off);

        writeClass(p, cn);
        return true;
    }

    private static MethodInsnNode findForStackItemCap(MethodNode mn, int stackVar) {
        MethodInsnNode found = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == INVOKESTATIC
                    && OALGO_EMPTY_ACCESS.equals(mi.owner) && "forStack".equals(mi.name)) {
                AbstractInsnNode prev = prevReal(n.getPrevious());
                AbstractInsnNode nxt = nextReal(n.getNext());
                if (prev instanceof VarInsnNode vi && vi.getOpcode() == ALOAD && vi.var == stackVar
                        && nxt instanceof FieldInsnNode fi && fi.getOpcode() == GETSTATIC
                        && CAP_ITEM.equals(fi.owner) && "ITEM".equals(fi.name)) {
                    if (found != null) {
                        throw new IllegalStateException("Multiple forStack sites in " + mn.name);
                    }
                    found = mi;
                }
            }
        }
        return found;
    }

    private static boolean hasHandlerIndexItemCap(MethodNode mn, int invVar, int idxVar) {
        int count = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == INVOKESTATIC
                    && ITEM_ACCESS.equals(mi.owner) && "forHandlerIndex".equals(mi.name)) {
                AbstractInsnNode p1 = prevReal(n.getPrevious());
                AbstractInsnNode p2 = p1 != null ? prevReal(p1.getPrevious()) : null;
                AbstractInsnNode p3 = p2 != null ? prevReal(p2.getPrevious()) : null;
                AbstractInsnNode nxt = nextReal(n.getNext());
                if (p1 instanceof VarInsnNode vIdx && vIdx.getOpcode() == ILOAD && vIdx.var == idxVar
                        && p2 instanceof MethodInsnNode mOf && PLAYER_INV_WRAPPER.equals(mOf.owner)
                        && "of".equals(mOf.name)
                        && p3 instanceof VarInsnNode vInv && vInv.getOpcode() == ALOAD && vInv.var == invVar
                        && nxt instanceof FieldInsnNode fi && fi.getOpcode() == GETSTATIC
                        && CAP_ITEM.equals(fi.owner) && "ITEM".equals(fi.name)) {
                    count++;
                }
            }
        }
        return count == 1;
    }

    private static void replaceForStackWithHandlerIndex(
            MethodNode mn, MethodInsnNode forStackCall, int invVar, int idxVar) {
        AbstractInsnNode aloadStack = prevReal(forStackCall.getPrevious());
        InsnList rep = new InsnList();
        rep.add(new VarInsnNode(ALOAD, invVar));
        rep.add(new MethodInsnNode(
                INVOKESTATIC,
                PLAYER_INV_WRAPPER,
                "of",
                "(Lnet/minecraft/world/entity/player/Inventory;)L" + PLAYER_INV_WRAPPER + ";",
                false));
        rep.add(new VarInsnNode(ILOAD, idxVar));
        rep.add(new MethodInsnNode(
                INVOKESTATIC,
                ITEM_ACCESS,
                "forHandlerIndex",
                "(L" + RESOURCE_HANDLER + ";I)L" + ITEM_ACCESS + ";",
                true));
        mn.instructions.insertBefore(aloadStack, rep);
        mn.instructions.remove(aloadStack);
        mn.instructions.remove(forStackCall);
    }

    // -------------------------------------------------------------------------
    // 5. DestructionRenderer.render: isAir() + anchor.equals(GadgetNBT.nullPos)
    // -------------------------------------------------------------------------
    private static boolean patchDestructionRenderer(Path dir, boolean apply) throws IOException {
        Path p = dir.resolve(DESTRUCTION_RENDERER + ".class");
        ClassNode cn = readClass(p);
        MethodNode mRender = requireMethod(
                cn,
                "render",
                "(Lnet/neoforged/neoforge/client/event/SubmitCustomGeometryEvent;"
                        + "Lnet/minecraft/world/entity/player/Player;"
                        + "Lnet/minecraft/world/item/ItemStack;)V");

        // Pattern 1 (orig): GETSTATIC Blocks.AIR; INVOKEVIRTUAL defaultBlockState; IF_ACMPNE L1; ALOAD 5; IFNONNULL L1; RETURN
        FieldInsnNode origAir = null;
        MethodInsnNode origDefaultState = null;
        JumpInsnNode origAirJump = null;
        VarInsnNode origAnchorLoad = null;
        JumpInsnNode origAnchorNonNull = null;

        // Pattern 2 (orig): ALOAD 5; GETSTATIC GadgetNBT.nullPos; IF_ACMPNE L2
        JumpInsnNode origNullPosCmp = null;

        int patchedEqualsCount = 0;
        boolean patchedIsAir = false;

        for (AbstractInsnNode n = mRender.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == GETSTATIC
                    && BLOCKS.equals(fi.owner) && "AIR".equals(fi.name)) {
                AbstractInsnNode a1 = nextReal(n.getNext());
                AbstractInsnNode a2 = a1 != null ? nextReal(a1.getNext()) : null;
                AbstractInsnNode a3 = a2 != null ? nextReal(a2.getNext()) : null;
                AbstractInsnNode a4 = a3 != null ? nextReal(a3.getNext()) : null;
                if (a1 instanceof MethodInsnNode mDef && BLOCK.equals(mDef.owner)
                        && "defaultBlockState".equals(mDef.name)
                        && a2 instanceof JumpInsnNode j1 && j1.getOpcode() == IF_ACMPNE
                        && a3 instanceof VarInsnNode v5 && v5.getOpcode() == ALOAD && v5.var == 5
                        && a4 instanceof JumpInsnNode j2 && j2.getOpcode() == IFNONNULL
                        && j1.label == j2.label) {
                    origAir = fi;
                    origDefaultState = mDef;
                    origAirJump = j1;
                    origAnchorLoad = v5;
                    origAnchorNonNull = j2;
                }
            }
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == GETSTATIC
                    && GADGET_NBT.equals(fi.owner) && "nullPos".equals(fi.name)) {
                AbstractInsnNode nxt = nextReal(n.getNext());
                if (nxt instanceof JumpInsnNode ji && ji.getOpcode() == IF_ACMPNE) {
                    origNullPosCmp = ji;
                } else if (nxt instanceof MethodInsnNode mEq && BLOCK_POS.equals(mEq.owner)
                        && "equals".equals(mEq.name)) {
                    patchedEqualsCount++;
                }
            }
            if (n instanceof MethodInsnNode mi && BLOCK_STATE.equals(mi.owner)
                    && "isAir".equals(mi.name)) {
                patchedIsAir = true;
            }
        }

        boolean isPatched = origAir == null && origNullPosCmp == null
                && patchedIsAir && patchedEqualsCount == 2;
        boolean isOrig = origAir != null && origNullPosCmp != null
                && !patchedIsAir && patchedEqualsCount == 0;
        if (isPatched) {
            return false;
        }
        if (!isOrig) {
            throw new IllegalStateException(
                    "Precondition failed in DestructionRenderer.render: origAir=" + (origAir != null)
                            + " origNullPosCmp=" + (origNullPosCmp != null)
                            + " patchedIsAir=" + patchedIsAir
                            + " patchedEquals=" + patchedEqualsCount);
        }
        if (!apply) {
            return true;
        }

        // Replace Blocks.AIR.defaultBlockState() / if_acmpne L1 with BlockState.isAir() / ifeq L1
        LabelNode l1 = origAirJump.label;
        InsnList airRep = new InsnList();
        airRep.add(new MethodInsnNode(INVOKEVIRTUAL, BLOCK_STATE, "isAir", "()Z", false));
        airRep.add(new JumpInsnNode(IFEQ, l1));
        mRender.instructions.insertBefore(origAir, airRep);
        mRender.instructions.remove(origAir);
        mRender.instructions.remove(origDefaultState);
        mRender.instructions.remove(origAirJump);

        // Replace IFNONNULL L1 after ALOAD 5 with GETSTATIC GadgetNBT.nullPos; INVOKEVIRTUAL equals; IFEQ L1
        InsnList anchorRep = new InsnList();
        anchorRep.add(new FieldInsnNode(GETSTATIC, GADGET_NBT, "nullPos", "L" + BLOCK_POS + ";"));
        anchorRep.add(new MethodInsnNode(INVOKEVIRTUAL, BLOCK_POS, "equals", "(Ljava/lang/Object;)Z", false));
        anchorRep.add(new JumpInsnNode(IFEQ, l1));
        mRender.instructions.insertBefore(origAnchorNonNull, anchorRep);
        mRender.instructions.remove(origAnchorNonNull);

        // Replace IF_ACMPNE L2 after GETSTATIC GadgetNBT.nullPos with INVOKEVIRTUAL equals; IFEQ L2
        LabelNode l2 = origNullPosCmp.label;
        InsnList cmpRep = new InsnList();
        cmpRep.add(new MethodInsnNode(INVOKEVIRTUAL, BLOCK_POS, "equals", "(Ljava/lang/Object;)Z", false));
        cmpRep.add(new JumpInsnNode(IFEQ, l2));
        mRender.instructions.insertBefore(origNullPosCmp, cmpRep);
        mRender.instructions.remove(origNullPosCmp);

        // Keep unused reference check clean
        if (origAnchorLoad == null) {
            throw new IllegalStateException("Unexpected null origAnchorLoad");
        }
        writeClass(p, cn);
        return true;
    }

    // -------------------------------------------------------------------------
    // 6. ServerTickHandler.setCutStart: null-guard buildMap.get(uuid)
    // -------------------------------------------------------------------------
    private static boolean patchServerTickHandler(Path dir, boolean apply) throws IOException {
        Path p = dir.resolve(SERVER_TICK + ".class");
        ClassNode cn = readClass(p);
        MethodNode mSetCut = requireMethod(
                cn, "setCutStart", "(Ljava/util/UUID;L" + BLOCK_POS + ";)V");

        AbstractInsnNode first = nextReal(mSetCut.instructions.getFirst());
        AbstractInsnNode a1 = first != null ? nextReal(first.getNext()) : null;
        AbstractInsnNode a2 = a1 != null ? nextReal(a1.getNext()) : null;
        AbstractInsnNode a3 = a2 != null ? nextReal(a2.getNext()) : null;

        boolean looksHeadGet = first instanceof FieldInsnNode fi && fi.getOpcode() == GETSTATIC
                && SERVER_TICK.equals(fi.owner) && "buildMap".equals(fi.name)
                && a1 instanceof VarInsnNode vi && vi.getOpcode() == ALOAD && vi.var == 0
                && a2 instanceof MethodInsnNode mi && "java/util/HashMap".equals(mi.owner)
                && "get".equals(mi.name);

        boolean isOrig = looksHeadGet
                && a3 instanceof TypeInsnNode ti && ti.getOpcode() == CHECKCAST
                && SERVER_BUILD_LIST.equals(ti.desc);
        boolean isPatched = looksHeadGet
                && a3 instanceof JumpInsnNode ji && ji.getOpcode() == IFNONNULL;

        if (isPatched) {
            return false;
        }
        if (!isOrig) {
            throw new IllegalStateException("Precondition failed in ServerTickHandler.setCutStart");
        }
        if (!apply) {
            return true;
        }

        LabelNode lProceed = new LabelNode();
        InsnList head = new InsnList();
        head.add(new FieldInsnNode(GETSTATIC, SERVER_TICK, "buildMap", "Ljava/util/HashMap;"));
        head.add(new VarInsnNode(ALOAD, 0));
        head.add(new MethodInsnNode(
                INVOKEVIRTUAL, "java/util/HashMap", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        head.add(new JumpInsnNode(IFNONNULL, lProceed));
        head.add(new InsnNode(RETURN));
        head.add(lProceed);
        head.add(new FrameNode(F_SAME, 0, null, 0, null));
        mSetCut.instructions.insert(head);

        writeClass(p, cn);
        return true;
    }

    // -------------------------------------------------------------------------
    // 7. ModeRadialMenu & DestructionGUI: guard InputConstants.isKeyDown(int) for keyCode < 0
    // -------------------------------------------------------------------------
    private static boolean patchSafeIsKeyDown(Path dir, String owner, boolean apply) throws IOException {
        Path p = dir.resolve(owner + ".class");
        ClassNode cn = readClass(p);
        MethodNode mTick = requireMethod(cn, "tick", "()V");

        MethodInsnNode origCall = null;
        int patchedCalls = 0;
        for (AbstractInsnNode n = mTick.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == INVOKESTATIC
                    && "(I)Z".equals(mi.desc)) {
                if (INPUT_CONSTANTS.equals(mi.owner) && "isKeyDown".equals(mi.name)) {
                    if (origCall != null) {
                        throw new IllegalStateException("Multiple InputConstants.isKeyDown calls in " + owner + ".tick");
                    }
                    origCall = mi;
                } else if (owner.equals(mi.owner) && SAFE_KEY_HELPER.equals(mi.name)) {
                    patchedCalls++;
                }
            }
        }
        boolean hasHelper = findMethod(cn, SAFE_KEY_HELPER, "(I)Z") != null;

        if (origCall == null && patchedCalls == 1 && hasHelper) {
            return false;
        }
        if (origCall == null || patchedCalls != 0 || hasHelper) {
            throw new IllegalStateException(
                    "Precondition failed in " + owner + ".tick: orig=" + (origCall != null)
                            + " patched=" + patchedCalls + " helper=" + hasHelper);
        }
        if (!apply) {
            return true;
        }

        MethodNode helper = new MethodNode(ACC_PRIVATE | ACC_STATIC, SAFE_KEY_HELPER, "(I)Z", null, null);
        LabelNode lCheck = new LabelNode();
        helper.instructions.add(new VarInsnNode(ILOAD, 0));
        helper.instructions.add(new JumpInsnNode(IFGE, lCheck));
        helper.instructions.add(new InsnNode(ICONST_0));
        helper.instructions.add(new InsnNode(IRETURN));
        helper.instructions.add(lCheck);
        helper.instructions.add(new FrameNode(F_SAME, 0, null, 0, null));
        helper.instructions.add(new VarInsnNode(ILOAD, 0));
        helper.instructions.add(new MethodInsnNode(INVOKESTATIC, INPUT_CONSTANTS, "isKeyDown", "(I)Z", false));
        helper.instructions.add(new InsnNode(IRETURN));
        cn.methods.add(helper);

        origCall.owner = owner;
        origCall.name = SAFE_KEY_HELPER;

        writeClass(p, cn);
        return true;
    }
}
"""


def find_jdk_bin() -> tuple[str, str]:
    java_home = os.environ.get("JAVA_HOME", "").strip()
    if java_home:
        javac = pathlib.Path(java_home) / "bin" / ("javac.exe" if os.name == "nt" else "javac")
        java = pathlib.Path(java_home) / "bin" / ("java.exe" if os.name == "nt" else "java")
        if javac.is_file() and java.is_file():
            return str(javac), str(java)
    javac_path = shutil.which("javac")
    java_path = shutil.which("java")
    if javac_path and java_path:
        return javac_path, java_path
    raise RuntimeError("Could not locate javac/java on JAVA_HOME or PATH")


def find_asm_jars(asm_dir: pathlib.Path | None = None) -> list[pathlib.Path]:
    env_cp = os.environ.get("OALGO_ASM_CP", "").strip()
    if env_cp:
        parts = [pathlib.Path(p) for p in env_cp.split(os.pathsep) if p.strip()]
        if all(p.is_file() for p in parts) and len(parts) >= 2:
            return parts

    candidates: list[pathlib.Path] = []
    if asm_dir is not None:
        candidates.append(asm_dir)
    env_dir = os.environ.get("OALGOCRAFT_ASM_DIR", "").strip()
    if env_dir:
        candidates.append(pathlib.Path(env_dir))
    home = pathlib.Path.home()
    candidates.extend([
        home / "Documents" / "OalgoCraft Server" / "libraries" / "org" / "ow2" / "asm",
        home / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm",
    ])
    for root in candidates:
        if not root.is_dir():
            continue
        asm_core = None
        asm_tree = None
        for cand in sorted(root.rglob("asm-*.jar"), reverse=True):
            n = cand.name
            if n.endswith("-sources.jar") or n.endswith("-javadoc.jar"):
                continue
            if n.startswith("asm-tree-9.") and asm_tree is None:
                asm_tree = cand
            elif n.startswith("asm-9.") and asm_core is None:
                asm_core = cand
        if asm_core and asm_tree:
            return [asm_core, asm_tree]
    raise RuntimeError("Could not locate OW2 ASM 9.x asm + asm-tree jars")


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest().upper()


def rewrite_jar_deterministic(
    jar_path: pathlib.Path,
    replacements: dict[str, bytes],
    additions: dict[str, bytes],
) -> None:
    tmp_fd, tmp_name = tempfile.mkstemp(prefix=".bg2rt_", suffix=".jar", dir=str(jar_path.parent))
    os.close(tmp_fd)
    tmp_path = pathlib.Path(tmp_name)
    try:
        written: set[str] = set()
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            for info in zin.infolist():
                name = info.filename
                data = replacements.get(name)
                if data is None:
                    data = additions.get(name)
                if data is None:
                    data = zin.read(name)
                new_info = zipfile.ZipInfo(name, date_time=info.date_time)
                new_info.compress_type = (
                    zipfile.ZIP_STORED
                    if (name.startswith("META-INF/jarjar/") and name.endswith(".jar"))
                    else info.compress_type
                )
                new_info.external_attr = info.external_attr
                new_info.create_system = info.create_system
                new_info.comment = info.comment
                new_info.extra = info.extra
                zout.writestr(new_info, data)
                written.add(name)
            for name in sorted(additions):
                if name in written:
                    continue
                new_info = zipfile.ZipInfo(name, date_time=ZIP_DT)
                new_info.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(new_info, additions[name])
                written.add(name)
        os.replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)


def run_patch(jar_path: pathlib.Path, apply: bool, asm_dir: pathlib.Path | None) -> int:
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        missing = [e for e in EXISTING_ENTRIES if e not in names]
        if missing:
            print(f"ERROR: {jar_path.name} missing {missing[0]}", file=sys.stderr)
            return 2
        extracted = {e: zf.read(e) for e in EXISTING_ENTRIES}
        existing_client_fake = (
            zf.read(CLIENT_FAKE_WORLD_CLS) if CLIENT_FAKE_WORLD_CLS in names else None
        )

    try:
        javac, java = find_jdk_bin()
        asm_jars = find_asm_jars(asm_dir)
    except RuntimeError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    with tempfile.TemporaryDirectory(prefix="bg2rt_") as td_str:
        td = pathlib.Path(td_str)
        for entry, raw in extracted.items():
            out_cls = td / entry
            out_cls.parent.mkdir(parents=True, exist_ok=True)
            out_cls.write_bytes(raw)
        if existing_client_fake is not None:
            out_cf = td / CLIENT_FAKE_WORLD_CLS
            out_cf.parent.mkdir(parents=True, exist_ok=True)
            out_cf.write_bytes(existing_client_fake)

        src = td / "Bg2RuntimeAsmPatcher.java"
        src.write_text(JAVA_PATCHER, encoding="utf-8", newline="\n")
        cp = os.pathsep.join(str(p) for p in asm_jars)
        comp = subprocess.run(
            [javac, "--release", "21", "-cp", cp, str(src)],
            capture_output=True,
            text=True,
        )
        if comp.returncode != 0:
            sys.stderr.write(comp.stdout + comp.stderr)
            return 2

        run_cp = str(td) + os.pathsep + cp
        chk = subprocess.run(
            [java, "-cp", run_cp, "Bg2RuntimeAsmPatcher", "check", str(td)],
            capture_output=True,
            text=True,
        )
        if chk.stderr:
            sys.stderr.write(chk.stderr)
        if not apply:
            if chk.returncode == 0:
                print(f"{jar_path.name} [buildinggadgets2]: up-to-date")
            elif chk.returncode == 1:
                print(f"{jar_path.name} [buildinggadgets2]: pending")
            return chk.returncode

        if chk.returncode == 0:
            print(f"{jar_path.name} [buildinggadgets2]: already up-to-date")
            return 0
        if chk.returncode != 1:
            return 2

        res = subprocess.run(
            [java, "-cp", run_cp, "Bg2RuntimeAsmPatcher", "apply", str(td)],
            capture_output=True,
            text=True,
        )
        if res.stderr:
            sys.stderr.write(res.stderr)
        if res.returncode != 0:
            return 2

        replacements = {e: (td / e).read_bytes() for e in EXISTING_ENTRIES}
        additions = {CLIENT_FAKE_WORLD_CLS: (td / CLIENT_FAKE_WORLD_CLS).read_bytes()}
        rewrite_jar_deterministic(jar_path, replacements, additions)
        print(
            f"{jar_path.name} [buildinggadgets2]: patched "
            f"({jar_path.stat().st_size:,} B) sha256={sha256_file(jar_path)}"
        )
        return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument(
        "--check",
        action="store_true",
        help="Exit 0 if up-to-date, 1 if pending, 2 on error",
    )
    group.add_argument(
        "--apply",
        action="store_true",
        help="Apply patch deterministically in-place",
    )
    parser.add_argument(
        "--asm-dir",
        type=pathlib.Path,
        default=None,
        help="Directory containing OW2 ASM 9.x jars",
    )
    parser.add_argument("jar", type=pathlib.Path, help="Target QoL-Bundle-26.4.jar path")
    args = parser.parse_args(argv)

    if not args.jar.is_file():
        print(f"ERROR: JAR not found: {args.jar}", file=sys.stderr)
        return 2

    return run_patch(args.jar, args.apply, args.asm_dir)


if __name__ == "__main__":
    raise SystemExit(main())
