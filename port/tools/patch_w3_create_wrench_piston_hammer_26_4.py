#!/usr/bin/env python3
"""Prevent Create WrenchEventHandler from hijacking IE Engineer's Hammer on vanilla pistons.

Root cause (cross-mod interaction in Create-Suite-26.4.jar + AE2-Suite-26.4.jar):
  1. `AE2-Suite-26.4.jar` (`data/c/tags/item/tools/wrench.json`) adds
     `{"id": "immersiveengineering:hammer", "required": false}` to `c:tools/wrench`
     (`net.neoforged.neoforge.common.Tags$Items.TOOLS_WRENCH`).
  2. `Create-Suite-26.4.jar` (`dev.lopyluna.dndesires.mixins.PistonBaseBlockMixin`,
     always enabled by `DesiresMixinPlugin`) makes vanilla
     `net.minecraft.world.level.block.piston.PistonBaseBlock` implement Create's
     `com.simibubi.create.content.equipment.wrench.IWrenchable`.
  3. `Create-Suite-26.4.jar`
     (`com.simibubi.create.content.equipment.wrench.WrenchEventHandler.useOwnWrenchLogicForCreateBlocks`)
     listens on `PlayerInteractEvent$RightClickBlock` (`EventPriority.HIGH`),
     which in `ServerPlayerGameMode.useItemOn` fires BEFORE `ItemStack.onItemUseFirst`.
  4. Right-clicking a vanilla `minecraft:piston[facing=down]` (the trigger block
     of Immersive Engineering's Metal Press `[1,1,0]` and part of Squeezer `[1,2,1]`)
     with `immersiveengineering:hammer` hits `WrenchEventHandler`:
       - `itemStack.is(Tags$Items.TOOLS_WRENCH)` is `true`
       - `state.getBlock() instanceof IWrenchable` is `true`
       - `IWrenchable.onWrenched` calls `Direction.DOWN.getClockWise(Axis.Z)` -> `WEST`
       - `RightClickBlock` is canceled, so `HammerItem.onItemUseFirst` never runs.

Fix (idempotent, deterministic, OW2 ASM 9.x):
  Renames `WrenchEventHandler.useOwnWrenchLogicForCreateBlocks` (moving its
  `@SubscribeEvent` annotations onto a new wrapper of the original name/descriptor)
  to `private static synthetic oalgo$useOwnWrenchLogicForCreateBlocksImpl`, and
  adds `private static synthetic boolean oalgo$shouldSkipPistonForIeHammer(RightClickBlock)`.
  When the clicked block is a `PistonBaseBlock` and the held item key is
  `immersiveengineering:hammer`, the wrapper returns early without canceling
  `RightClickBlock`, allowing `HammerItem.onItemUseFirst` to form the Metal Press
  or Squeezer normally.

  - No hard class dependency on Immersive Engineering.
  - `create:wrench` and other wrenches continue rotating vanilla pistons.
  - `immersiveengineering:hammer` continues wrenching non-piston Create blocks.
  - Uses `ClassReader.EXPAND_FRAMES` + `ClassWriter.COMPUTE_MAXS` with explicit
    `FrameNode`s, leaving the original method body and stack map table untouched.
  - Verifies emitted bytecode with `CheckClassAdapter` (data-flow) + `BasicVerifier`.
  - Uses `jar_tools.rewrite_jar_atomic` preserving entry order, timestamps,
    attributes, and `ZIP_STORED` on nested JARs.

Usage:
  python port/tools/patch_w3_create_wrench_piston_hammer_26_4.py --check <jar_or_mods_dir>
  python port/tools/patch_w3_create_wrench_piston_hammer_26_4.py --apply <jar_or_mods_dir>
  python port/tools/patch_w3_create_wrench_piston_hammer_26_4.py --self-test <jar_or_mods_dir>
Exit code: 0 patched/up to date, 1 unpatched (--check), 2 error.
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
    find_asm_classpath,
    find_java_tool,
    find_java_tools,
    is_signature_entry,
    rewrite_jar_atomic,
    sha256_file,
    verify_zip_integrity,
)

TARGET_JAR_NAME = "Create-Suite-26.4.jar"
TARGET_CLASS = "com/simibubi/create/content/equipment/wrench/WrenchEventHandler"
TARGET_ENTRY = TARGET_CLASS + ".class"
NEG_CLASS = "com/simibubi/create/content/equipment/wrench/IWrenchable.class"

JAVA_HELPER = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public class PatchCreateWrenchPistonHammer {
    static final String OWNER = "com/simibubi/create/content/equipment/wrench/WrenchEventHandler";
    static final String EVENT = "net/neoforged/neoforge/event/entity/player/PlayerInteractEvent$RightClickBlock";
    static final String EVENT_DESC = "L" + EVENT + ";";
    static final String METHOD_NAME = "useOwnWrenchLogicForCreateBlocks";
    static final String METHOD_DESC = "(" + EVENT_DESC + ")V";
    static final String IMPL_NAME = "oalgo$useOwnWrenchLogicForCreateBlocksImpl";
    static final String HELPER_NAME = "oalgo$shouldSkipPistonForIeHammer";
    static final String HELPER_DESC = "(" + EVENT_DESC + ")Z";

    static final String LEVEL = "net/minecraft/world/level/Level";
    static final String LEVEL_DESC = "L" + LEVEL + ";";
    static final String BLOCK_POS = "net/minecraft/core/BlockPos";
    static final String BLOCK_POS_DESC = "L" + BLOCK_POS + ";";
    static final String BLOCK_STATE = "net/minecraft/world/level/block/state/BlockState";
    static final String BLOCK_STATE_DESC = "L" + BLOCK_STATE + ";";
    static final String BLOCK = "net/minecraft/world/level/block/Block";
    static final String BLOCK_DESC = "L" + BLOCK + ";";
    static final String PISTON = "net/minecraft/world/level/block/piston/PistonBaseBlock";
    static final String STACK = "net/minecraft/world/item/ItemStack";
    static final String STACK_DESC = "L" + STACK + ";";
    static final String ITEM = "net/minecraft/world/item/Item";
    static final String ITEM_DESC = "L" + ITEM + ";";
    static final String REGISTRIES = "net/minecraft/core/registries/BuiltInRegistries";
    static final String DEF_REG = "net/minecraft/core/DefaultedRegistry";
    static final String DEF_REG_DESC = "L" + DEF_REG + ";";
    static final String ID = "net/minecraft/resources/Identifier";
    static final String ID_DESC = "L" + ID + ";";

    static final int PRIV_STAT_SYN = Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC;

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        if ("synth".equals(mode)) {
            buildSynth(Path.of(args[1]));
            System.out.println("SYNTH_BUILT");
            return;
        }
        if ("check".equals(mode) || "negcheck".equals(mode)) {
            byte[] data = Files.readAllBytes(Path.of(args[1]));
            ClassNode cn = readCn(data);
            String state = inspect(cn);
            if ("negcheck".equals(mode)) {
                throw new IllegalStateException("NEG_UNEXPECTED_STATE " + state);
            }
            if ("PATCHED".equals(state)) {
                System.out.println("PATCHED " + OWNER);
                return;
            }
            if ("UNPATCHED".equals(state)) {
                System.out.println("UNPATCHED " + OWNER);
                System.exit(1);
            }
            throw new IllegalStateException("UNEXPECTED_STATE " + state);
        }
        if ("apply".equals(mode)) {
            Path inPath = Path.of(args[1]);
            Path outPath = Path.of(args[2]);
            byte[] data = Files.readAllBytes(inPath);
            ClassNode cn = readCn(data);
            String state = inspect(cn);
            if ("PATCHED".equals(state)) {
                System.out.println("ALREADY_PATCHED " + OWNER);
                return;
            }
            if (!"UNPATCHED".equals(state)) {
                throw new IllegalStateException("PRECONDITION_FAIL " + state);
            }
            patch(cn);
            byte[] out = writeAndVerify(cn);
            Files.write(outPath, out);
            System.out.println("PATCHED_OK " + OWNER + " bytes=" + out.length);
            return;
        }
        throw new IllegalArgumentException("Unknown mode: " + mode);
    }

    static ClassNode readCn(byte[] data) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && desc.equals(m.desc)) {
                return m;
            }
        }
        return null;
    }

    static String inspect(ClassNode cn) {
        if (!OWNER.equals(cn.name)) {
            return "WRONG_OWNER:" + cn.name;
        }
        MethodNode orig = findMethod(cn, METHOD_NAME, METHOD_DESC);
        MethodNode impl = findMethod(cn, IMPL_NAME, METHOD_DESC);
        MethodNode helper = findMethod(cn, HELPER_NAME, HELPER_DESC);
        if (orig == null) {
            return "MISSING_METHOD:" + METHOD_NAME;
        }
        if ((orig.access & Opcodes.ACC_STATIC) == 0) {
            return "NOT_STATIC:" + METHOD_NAME;
        }
        if (impl != null && helper != null) {
            return "PATCHED";
        }
        if (impl != null || helper != null) {
            return "PARTIAL_PATCH";
        }
        return "UNPATCHED";
    }

    static void patch(ClassNode cn) {
        MethodNode orig = findMethod(cn, METHOD_NAME, METHOD_DESC);
        if (orig == null) {
            throw new IllegalStateException("Missing " + METHOD_NAME + METHOD_DESC);
        }

        // Preserve annotations (including @SubscribeEvent(priority = HIGH)) on the wrapper.
        List<AnnotationNode> visAnn = orig.visibleAnnotations;
        List<AnnotationNode> invisAnn = orig.invisibleAnnotations;
        List<TypeAnnotationNode> visTypeAnn = orig.visibleTypeAnnotations;
        List<TypeAnnotationNode> invisTypeAnn = orig.invisibleTypeAnnotations;
        List<AnnotationNode>[] visParamAnn = orig.visibleParameterAnnotations;
        List<AnnotationNode>[] invisParamAnn = orig.invisibleParameterAnnotations;
        int visAnnotParamCount = orig.visibleAnnotableParameterCount;
        int invisAnnotParamCount = orig.invisibleAnnotableParameterCount;
        int wrapperAccess = orig.access;
        String wrapperSignature = orig.signature;
        String[] wrapperExceptions = orig.exceptions == null ? null : orig.exceptions.toArray(new String[0]);

        orig.name = IMPL_NAME;
        orig.access = PRIV_STAT_SYN;
        orig.visibleAnnotations = null;
        orig.invisibleAnnotations = null;
        orig.visibleTypeAnnotations = null;
        orig.invisibleTypeAnnotations = null;
        orig.visibleParameterAnnotations = null;
        orig.invisibleParameterAnnotations = null;
        orig.visibleAnnotableParameterCount = 0;
        orig.invisibleAnnotableParameterCount = 0;

        MethodNode wrapper = new MethodNode(wrapperAccess, METHOD_NAME, METHOD_DESC, wrapperSignature, wrapperExceptions);
        wrapper.visibleAnnotations = visAnn;
        wrapper.invisibleAnnotations = invisAnn;
        wrapper.visibleTypeAnnotations = visTypeAnn;
        wrapper.invisibleTypeAnnotations = invisTypeAnn;
        wrapper.visibleParameterAnnotations = visParamAnn;
        wrapper.invisibleParameterAnnotations = invisParamAnn;
        wrapper.visibleAnnotableParameterCount = visAnnotParamCount;
        wrapper.invisibleAnnotableParameterCount = invisAnnotParamCount;

        InsnList wi = wrapper.instructions;
        LabelNode callImpl = new LabelNode();
        wi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        wi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OWNER, HELPER_NAME, HELPER_DESC, false));
        wi.add(new JumpInsnNode(Opcodes.IFEQ, callImpl));
        wi.add(new InsnNode(Opcodes.RETURN));
        wi.add(callImpl);
        wi.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        wi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        wi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OWNER, IMPL_NAME, METHOD_DESC, false));
        wi.add(new InsnNode(Opcodes.RETURN));

        MethodNode helper = new MethodNode(PRIV_STAT_SYN, HELPER_NAME, HELPER_DESC, null, null);
        InsnList hi = helper.instructions;
        LabelNode retFalse = new LabelNode();
        LabelNode retFalseAfterLevel = new LabelNode();
        LabelNode retFalseAfterStack = new LabelNode();
        LabelNode retFalseAfterBlock = new LabelNode();
        LabelNode retFalseAfterId = new LabelNode();
        LabelNode retTrue = new LabelNode();

        // if (event == null || event.isCanceled()) return false;
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new JumpInsnNode(Opcodes.IFNULL, retFalse));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, EVENT, "isCanceled", "()Z", false));
        hi.add(new JumpInsnNode(Opcodes.IFNE, retFalse));

        // Level level = event.getLevel(); if (level == null) return false;
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, EVENT, "getLevel", "()" + LEVEL_DESC, false));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 1));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new JumpInsnNode(Opcodes.IFNULL, retFalseAfterLevel));

        // ItemStack stack = event.getItemStack(); if (stack == null || stack.isEmpty()) return false;
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, EVENT, "getItemStack", "()" + STACK_DESC, false));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 2));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hi.add(new JumpInsnNode(Opcodes.IFNULL, retFalseAfterStack));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STACK, "isEmpty", "()Z", false));
        hi.add(new JumpInsnNode(Opcodes.IFNE, retFalseAfterStack));

        // Block block = level.getBlockState(event.getPos()).getBlock();
        // if (!(block instanceof PistonBaseBlock)) return false;
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, EVENT, "getPos", "()" + BLOCK_POS_DESC, false));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "getBlockState", "(" + BLOCK_POS_DESC + ")" + BLOCK_STATE_DESC, false));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_STATE, "getBlock", "()" + BLOCK_DESC, false));
        hi.add(new TypeInsnNode(Opcodes.INSTANCEOF, PISTON));
        hi.add(new JumpInsnNode(Opcodes.IFEQ, retFalseAfterBlock));

        // Identifier id = BuiltInRegistries.ITEM.getKey(stack.getItem());
        // return id != null && "immersiveengineering".equals(id.getNamespace()) && "hammer".equals(id.getPath());
        hi.add(new FieldInsnNode(Opcodes.GETSTATIC, REGISTRIES, "ITEM", DEF_REG_DESC));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STACK, "getItem", "()" + ITEM_DESC, false));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, DEF_REG, "getKey", "(Ljava/lang/Object;)" + ID_DESC, true));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 3));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        hi.add(new JumpInsnNode(Opcodes.IFNULL, retFalseAfterId));

        hi.add(new LdcInsnNode("immersiveengineering"));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ID, "getNamespace", "()Ljava/lang/String;", false));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
        hi.add(new JumpInsnNode(Opcodes.IFEQ, retFalseAfterId));

        hi.add(new LdcInsnNode("hammer"));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ID, "getPath", "()Ljava/lang/String;", false));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
        hi.add(new JumpInsnNode(Opcodes.IFNE, retTrue));

        hi.add(retFalseAfterId);
        hi.add(new FrameNode(Opcodes.F_FULL, 4, new Object[] { EVENT, LEVEL, STACK, ID }, 0, new Object[0]));
        hi.add(new InsnNode(Opcodes.ICONST_0));
        hi.add(new InsnNode(Opcodes.IRETURN));

        hi.add(retFalseAfterBlock);
        hi.add(new FrameNode(Opcodes.F_FULL, 3, new Object[] { EVENT, LEVEL, STACK }, 0, new Object[0]));
        hi.add(new InsnNode(Opcodes.ICONST_0));
        hi.add(new InsnNode(Opcodes.IRETURN));

        hi.add(retFalseAfterStack);
        hi.add(new FrameNode(Opcodes.F_FULL, 3, new Object[] { EVENT, LEVEL, STACK }, 0, new Object[0]));
        hi.add(new InsnNode(Opcodes.ICONST_0));
        hi.add(new InsnNode(Opcodes.IRETURN));

        hi.add(retFalseAfterLevel);
        hi.add(new FrameNode(Opcodes.F_FULL, 2, new Object[] { EVENT, LEVEL }, 0, new Object[0]));
        hi.add(new InsnNode(Opcodes.ICONST_0));
        hi.add(new InsnNode(Opcodes.IRETURN));

        hi.add(retFalse);
        hi.add(new FrameNode(Opcodes.F_FULL, 1, new Object[] { EVENT }, 0, new Object[0]));
        hi.add(new InsnNode(Opcodes.ICONST_0));
        hi.add(new InsnNode(Opcodes.IRETURN));

        hi.add(retTrue);
        hi.add(new FrameNode(Opcodes.F_FULL, 4, new Object[] { EVENT, LEVEL, STACK, ID }, 0, new Object[0]));
        hi.add(new InsnNode(Opcodes.ICONST_1));
        hi.add(new InsnNode(Opcodes.IRETURN));

        cn.methods.add(wrapper);
        cn.methods.add(helper);
    }

    static byte[] writeAndVerify(ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        CheckClassAdapter cca = new CheckClassAdapter(cw, true);
        cn.accept(cca);
        byte[] bytes = cw.toByteArray();

        ClassNode vcn = readCn(bytes);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : vcn.methods) {
            if (METHOD_NAME.equals(mn.name) || IMPL_NAME.equals(mn.name) || HELPER_NAME.equals(mn.name)) {
                analyzer.analyze(vcn.name, mn);
            }
        }
        return bytes;
    }

    static void buildSynth(Path outDir) throws Exception {
        Files.createDirectories(outDir);
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cw.visit(Opcodes.V21, Opcodes.ACC_PUBLIC | Opcodes.ACC_SUPER, OWNER, null, "java/lang/Object", null);
        cw.visitField(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "implCalled", "Z", null, null).visitEnd();

        MethodVisitor init = cw.visitMethod(Opcodes.ACC_PUBLIC, "<init>", "()V", null, null);
        init.visitCode();
        init.visitVarInsn(Opcodes.ALOAD, 0);
        init.visitMethodInsn(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false);
        init.visitInsn(Opcodes.RETURN);
        init.visitMaxs(1, 1);
        init.visitEnd();

        MethodVisitor m = cw.visitMethod(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, METHOD_NAME, METHOD_DESC, null, null);
        AnnotationVisitor av = m.visitAnnotation("Lnet/neoforged/bus/api/SubscribeEvent;", true);
        av.visitEnum("priority", "Lnet/neoforged/bus/api/EventPriority;", "HIGH");
        av.visitEnd();
        m.visitCode();
        m.visitInsn(Opcodes.ICONST_1);
        m.visitFieldInsn(Opcodes.PUTSTATIC, OWNER, "implCalled", "Z");
        m.visitInsn(Opcodes.RETURN);
        m.visitMaxs(1, 1);
        m.visitEnd();
        cw.visitEnd();
        Files.write(outDir.resolve("synth_buggy.class"), cw.toByteArray());

        // Partial patch class (only IMPL present, no HELPER)
        ClassNode partial = readCn(cw.toByteArray());
        MethodNode pm = new MethodNode(PRIV_STAT_SYN, IMPL_NAME, METHOD_DESC, null, null);
        pm.instructions.add(new InsnNode(Opcodes.RETURN));
        partial.methods.add(pm);
        ClassWriter pcw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        partial.accept(pcw);
        Files.write(outDir.resolve("synth_partial.class"), pcw.toByteArray());
    }
}
"""

SYNTH_RUNTIME_HARNESS = {
    "net/neoforged/bus/api/EventPriority.java": """
package net.neoforged.bus.api;
public enum EventPriority { HIGHEST, HIGH, NORMAL, LOW, LOWEST }
""",
    "net/neoforged/bus/api/SubscribeEvent.java": """
package net.neoforged.bus.api;
import java.lang.annotation.*;
@Retention(RetentionPolicy.RUNTIME)
@Target(ElementType.METHOD)
public @interface SubscribeEvent { EventPriority priority() default EventPriority.NORMAL; }
""",
    "net/minecraft/resources/Identifier.java": """
package net.minecraft.resources;
public class Identifier {
    private final String ns, path;
    public Identifier(String ns, String path) { this.ns = ns; this.path = path; }
    public String getNamespace() { return ns; }
    public String getPath() { return path; }
}
""",
    "net/minecraft/core/BlockPos.java": """
package net.minecraft.core;
public class BlockPos {}
""",
    "net/minecraft/core/Registry.java": """
package net.minecraft.core;
public interface Registry<T> {}
""",
    "net/minecraft/core/DefaultedRegistry.java": """
package net.minecraft.core;
import net.minecraft.resources.Identifier;
public interface DefaultedRegistry<T> extends Registry<T> {
    Identifier getKey(T value);
}
""",
    "net/minecraft/world/item/Item.java": """
package net.minecraft.world.item;
import net.minecraft.resources.Identifier;
public class Item {
    public final Identifier id;
    public Item(Identifier id) { this.id = id; }
}
""",
    "net/minecraft/world/item/ItemStack.java": """
package net.minecraft.world.item;
public class ItemStack {
    private final Item item;
    private final boolean empty;
    public ItemStack(Item item, boolean empty) { this.item = item; this.empty = empty; }
    public Item getItem() { return item; }
    public boolean isEmpty() { return empty; }
}
""",
    "net/minecraft/core/registries/BuiltInRegistries.java": """
package net.minecraft.core.registries;
import net.minecraft.core.DefaultedRegistry;
import net.minecraft.resources.Identifier;
import net.minecraft.world.item.Item;
public class BuiltInRegistries {
    public static final DefaultedRegistry<Item> ITEM = new DefaultedRegistry<Item>() {
        public Identifier getKey(Item value) { return value == null ? null : value.id; }
    };
}
""",
    "net/minecraft/world/level/block/Block.java": """
package net.minecraft.world.level.block;
public class Block {}
""",
    "net/minecraft/world/level/block/piston/PistonBaseBlock.java": """
package net.minecraft.world.level.block.piston;
import net.minecraft.world.level.block.Block;
public class PistonBaseBlock extends Block {}
""",
    "net/minecraft/world/level/block/state/BlockState.java": """
package net.minecraft.world.level.block.state;
import net.minecraft.world.level.block.Block;
public class BlockState {
    private final Block block;
    public BlockState(Block block) { this.block = block; }
    public Block getBlock() { return block; }
}
""",
    "net/minecraft/world/level/Level.java": """
package net.minecraft.world.level;
import net.minecraft.core.BlockPos;
import net.minecraft.world.level.block.state.BlockState;
public class Level {
    private final BlockState state;
    public Level(BlockState state) { this.state = state; }
    public BlockState getBlockState(BlockPos pos) { return state; }
}
""",
    "net/neoforged/neoforge/event/entity/player/PlayerInteractEvent.java": """
package net.neoforged.neoforge.event.entity.player;
import net.minecraft.core.BlockPos;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.level.Level;
public class PlayerInteractEvent {
    public static class RightClickBlock {
        private final Level level;
        private final BlockPos pos;
        private final ItemStack stack;
        private final boolean canceled;
        public RightClickBlock(Level level, BlockPos pos, ItemStack stack, boolean canceled) {
            this.level = level; this.pos = pos; this.stack = stack; this.canceled = canceled;
        }
        public Level getLevel() { return level; }
        public BlockPos getPos() { return pos; }
        public ItemStack getItemStack() { return stack; }
        public boolean isCanceled() { return canceled; }
    }
}
""",
    "RunSynthTest.java": """
import java.lang.reflect.*;
import net.minecraft.core.BlockPos;
import net.minecraft.resources.Identifier;
import net.minecraft.world.item.*;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.piston.PistonBaseBlock;
import net.minecraft.world.level.block.state.BlockState;
import net.neoforged.bus.api.SubscribeEvent;
import net.neoforged.neoforge.event.entity.player.PlayerInteractEvent;

public class RunSynthTest {
    public static void main(String[] args) throws Exception {
        Class<?> c = Class.forName("com.simibubi.create.content.equipment.wrench.WrenchEventHandler");
        Field called = c.getField("implCalled");
        Method m = c.getMethod("useOwnWrenchLogicForCreateBlocks", PlayerInteractEvent.RightClickBlock.class);
        Method impl = c.getDeclaredMethod("oalgo$useOwnWrenchLogicForCreateBlocksImpl", PlayerInteractEvent.RightClickBlock.class);
        if (!m.isAnnotationPresent(SubscribeEvent.class)) {
            throw new AssertionError("SubscribeEvent missing on wrapper");
        }
        if (impl.isAnnotationPresent(SubscribeEvent.class)) {
            throw new AssertionError("SubscribeEvent leaked onto impl");
        }

        Level pistonLevel = new Level(new BlockState(new PistonBaseBlock()));
        Level otherLevel = new Level(new BlockState(new Block()));
        BlockPos pos = new BlockPos();
        ItemStack ieHammer = new ItemStack(new Item(new Identifier("immersiveengineering", "hammer")), false);
        ItemStack otherTool = new ItemStack(new Item(new Identifier("ae2", "certus_quartz_wrench")), false);
        ItemStack empty = new ItemStack(null, true);
        ItemStack nullId = new ItemStack(new Item(null), false);

        // 1. IE hammer on PistonBaseBlock -> MUST skip wrapper (implCalled == false)
        called.setBoolean(null, false);
        m.invoke(null, new PlayerInteractEvent.RightClickBlock(pistonLevel, pos, ieHammer, false));
        if (called.getBoolean(null)) throw new AssertionError("IE hammer on piston was NOT skipped");

        // 2. IE hammer on non-piston Create block -> MUST call impl
        called.setBoolean(null, false);
        m.invoke(null, new PlayerInteractEvent.RightClickBlock(otherLevel, pos, ieHammer, false));
        if (!called.getBoolean(null)) throw new AssertionError("IE hammer on non-piston should call impl");

        // 3. Other wrench on PistonBaseBlock -> MUST call impl
        called.setBoolean(null, false);
        m.invoke(null, new PlayerInteractEvent.RightClickBlock(pistonLevel, pos, otherTool, false));
        if (!called.getBoolean(null)) throw new AssertionError("AE2 wrench on piston should call impl");

        // 4. Empty stack / null level / null id / canceled -> MUST forward safely to impl
        called.setBoolean(null, false);
        m.invoke(null, new PlayerInteractEvent.RightClickBlock(pistonLevel, pos, empty, false));
        if (!called.getBoolean(null)) throw new AssertionError("empty stack should forward");

        called.setBoolean(null, false);
        m.invoke(null, new PlayerInteractEvent.RightClickBlock(null, pos, ieHammer, false));
        if (!called.getBoolean(null)) throw new AssertionError("null level should forward");

        called.setBoolean(null, false);
        m.invoke(null, new PlayerInteractEvent.RightClickBlock(pistonLevel, pos, nullId, false));
        if (!called.getBoolean(null)) throw new AssertionError("null id should forward");

        called.setBoolean(null, false);
        m.invoke(null, new PlayerInteractEvent.RightClickBlock(pistonLevel, pos, ieHammer, true));
        if (!called.getBoolean(null)) throw new AssertionError("canceled event should forward");

        System.out.println("SYNTH_RUNTIME_OK");
    }
}
""",
}


def resolve_jar(target: Path) -> Path:
    return target / TARGET_JAR_NAME if target.is_dir() else target


def compile_helper(wd: Path, asm_cp: str) -> None:
    javac = find_java_tool("javac")
    src = wd / "PatchCreateWrenchPistonHammer.java"
    src.write_text(JAVA_HELPER.lstrip(), encoding="utf-8")
    r = subprocess.run([javac, "-cp", asm_cp, "-d", str(wd), str(src)], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"Helper javac failed:\n{r.stderr}\n{r.stdout}")


def run_helper(wd: Path, asm_cp: str, *args: str) -> tuple[int, str]:
    java = find_java_tool("java")
    cp = f"{wd}{';' if sys.platform == 'win32' else ':'}{asm_cp}"
    r = subprocess.run([java, "-cp", cp, "PatchCreateWrenchPistonHammer", *args], capture_output=True, text=True)
    return r.returncode, (r.stdout + r.stderr).strip()


def verify_jar_structure(jar_path: Path) -> tuple[str | None, list[str], int]:
    verify_zip_integrity(jar_path)
    bad_jij: list[str] = []
    sigs: list[str] = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = zf.namelist()
        dupes = len(names) - len(set(names))
        for info in zf.infolist():
            if info.filename.endswith(".jar") and info.compress_type != zipfile.ZIP_STORED:
                bad_jij.append(info.filename)
            if is_signature_entry(info.filename):
                sigs.append(info.filename)
    if sigs:
        raise RuntimeError(f"Unexpected signature entries in {jar_path.name}: {sigs}")
    return None, bad_jij, dupes


def run_javap_check(jar_path: Path) -> None:
    javap = find_java_tool("javap")
    with tempfile.TemporaryDirectory(prefix="w3_wh_javap_") as td:
        cls_file = Path(td) / "WrenchEventHandler.class"
        with zipfile.ZipFile(jar_path, "r") as zf:
            cls_file.write_bytes(zf.read(TARGET_ENTRY))
        r = subprocess.run([javap, "-c", "-p", "-v", str(cls_file)], capture_output=True, text=True, errors="replace")
        if r.returncode != 0 or "Error:" in r.stderr:
            raise RuntimeError(f"javap failed: {r.stderr[:1000]}")
        out = r.stdout
        for needle in (
            "useOwnWrenchLogicForCreateBlocks(",
            "oalgo$useOwnWrenchLogicForCreateBlocksImpl(",
            "oalgo$shouldSkipPistonForIeHammer(",
            "net/minecraft/world/level/block/piston/PistonBaseBlock",
            "immersiveengineering",
            "net.neoforged.bus.api.SubscribeEvent",
        ):
            if needle not in out:
                raise RuntimeError(f"javap missing marker: {needle}")


def check_jar(jar_path: Path, wd: Path, asm_cp: str) -> tuple[int, str]:
    with zipfile.ZipFile(jar_path, "r") as zf:
        if TARGET_ENTRY not in zf.namelist():
            return 2, f"MISSING_CLASS {TARGET_ENTRY}"
        cls_file = wd / "chk.class"
        cls_file.write_bytes(zf.read(TARGET_ENTRY))
    return run_helper(wd, asm_cp, "check", str(cls_file))


def apply_jar(jar_path: Path, wd: Path, asm_cp: str) -> tuple[int, str]:
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for entry in names:
            if is_signature_entry(entry):
                return 2, f"SIGNATURE_ENTRY_PRESENT {entry}"
        if TARGET_ENTRY not in names:
            return 2, f"MISSING_CLASS {TARGET_ENTRY}"
        in_cls = wd / "in.class"
        out_cls = wd / "out.class"
        if out_cls.exists():
            out_cls.unlink()
        in_cls.write_bytes(zf.read(TARGET_ENTRY))
    rc, msg = run_helper(wd, asm_cp, "apply", str(in_cls), str(out_cls))
    if rc != 0:
        return rc, msg
    if not out_cls.exists():
        return 0, msg
    rewrite_jar_atomic(jar_path, {TARGET_ENTRY: out_cls.read_bytes()})
    return 0, msg


def run_synthetic_tests(wd: Path, asm_cp: str) -> None:
    synth_dir = wd / "synth"
    rc, msg = run_helper(wd, asm_cp, "synth", str(synth_dir))
    if rc != 0:
        raise RuntimeError(f"synth build failed: {msg}")
    buggy = synth_dir / "synth_buggy.class"
    partial = synth_dir / "synth_partial.class"
    patched = synth_dir / "synth_patched.class"

    rc_pre, msg_pre = run_helper(wd, asm_cp, "check", str(buggy))
    if rc_pre != 1 or "UNPATCHED" not in msg_pre:
        raise RuntimeError(f"synth pre-check failed: rc={rc_pre} {msg_pre}")

    rc_part, _ = run_helper(wd, asm_cp, "apply", str(partial), str(synth_dir / "partial_out.class"))
    if rc_part == 0:
        raise RuntimeError("synth partial negative check unexpectedly succeeded")

    rc_app, msg_app = run_helper(wd, asm_cp, "apply", str(buggy), str(patched))
    if rc_app != 0 or not patched.exists():
        raise RuntimeError(f"synth apply failed: rc={rc_app} {msg_app}")

    rc_post, msg_post = run_helper(wd, asm_cp, "check", str(patched))
    if rc_post != 0 or "PATCHED" not in msg_post:
        raise RuntimeError(f"synth post-check failed: rc={rc_post} {msg_post}")

    rc_idem, msg_idem = run_helper(wd, asm_cp, "apply", str(patched), str(synth_dir / "idem_out.class"))
    if rc_idem != 0 or "ALREADY_PATCHED" not in msg_idem or (synth_dir / "idem_out.class").exists():
        raise RuntimeError(f"synth idempotency failed: rc={rc_idem} {msg_idem}")

    rt_src = wd / "rt_src"
    rt_cls = wd / "rt_cls"
    rt_src.mkdir(parents=True, exist_ok=True)
    rt_cls.mkdir(parents=True, exist_ok=True)
    java_files: list[str] = []
    for rel, code in SYNTH_RUNTIME_HARNESS.items():
        p = rt_src / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(code.lstrip(), encoding="utf-8")
        java_files.append(str(p))

    javac, java = find_java_tools()
    comp = subprocess.run([javac, "-d", str(rt_cls), *java_files], capture_output=True, text=True)
    if comp.returncode != 0:
        raise RuntimeError(f"synth runtime javac failed:\n{comp.stderr}\n{comp.stdout}")

    dst = rt_cls / TARGET_ENTRY
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_bytes(patched.read_bytes())

    run = subprocess.run([java, "-Xverify:all", "-cp", str(rt_cls), "RunSynthTest"], capture_output=True, text=True)
    if run.returncode != 0 or "SYNTH_RUNTIME_OK" not in run.stdout:
        raise RuntimeError(f"synth runtime execution failed:\n{run.stderr}\n{run.stdout}")


def self_test(jar_path: Path) -> int:
    asm_cp = find_asm_classpath()
    with tempfile.TemporaryDirectory(prefix="w3_create_wh_st_") as td:
        wd = Path(td)
        compile_helper(wd, asm_cp)
        run_synthetic_tests(wd, asm_cp)

        s1 = wd / "s1.jar"
        s2 = wd / "s2.jar"
        shutil.copy2(jar_path, s1)
        shutil.copy2(jar_path, s2)

        rc_pre, msg_pre = check_jar(s1, wd, asm_cp)
        if rc_pre != 1:
            raise RuntimeError(f"real jar expected UNPATCHED (rc=1), got rc={rc_pre} {msg_pre}")

        rc1, msg1 = apply_jar(s1, wd, asm_cp)
        if rc1 != 0:
            raise RuntimeError(f"real jar apply #1 failed: rc={rc1} {msg1}")
        h1 = sha256_file(s1)

        rc_post, msg_post = check_jar(s1, wd, asm_cp)
        if rc_post != 0:
            raise RuntimeError(f"real jar post-check failed: rc={rc_post} {msg_post}")

        rc_idem, msg_idem = apply_jar(s1, wd, asm_cp)
        h1b = sha256_file(s1)
        idem = rc_idem == 0 and "ALREADY_PATCHED" in msg_idem and h1 == h1b

        rc2, msg2 = apply_jar(s2, wd, asm_cp)
        if rc2 != 0:
            raise RuntimeError(f"real jar apply #2 failed: rc={rc2} {msg2}")
        det = h1 == sha256_file(s2)

        bad, bad_jij, dupes = verify_jar_structure(s1)
        run_javap_check(s1)

        neg_cls = wd / "neg.class"
        with zipfile.ZipFile(jar_path, "r") as zf:
            neg_cls.write_bytes(zf.read(NEG_CLASS))
        neg_rc, _ = run_helper(wd, asm_cp, "negcheck", str(neg_cls))
        neg_ok = neg_rc != 0

        print(
            f"SELF_TEST SYNTH=OK r1={msg1} post={msg_post} IDEM={idem} DET={det} "
            f"NEG={neg_ok} testzip={bad} bad_jij={len(bad_jij)} dupes={dupes} sha256={h1}"
        )
        ok = idem and det and neg_ok and bad is None and not bad_jij and dupes == 0
        return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--self-test", action="store_true")
    ap.add_argument("target", type=Path, help=f"Path to {TARGET_JAR_NAME} or mods directory")
    args = ap.parse_args()

    jar_path = resolve_jar(args.target)
    if not jar_path.is_file():
        print(f"ERROR: JAR not found: {jar_path}", file=sys.stderr)
        return 2

    if args.self_test:
        return self_test(jar_path)

    asm_cp = find_asm_classpath()
    with tempfile.TemporaryDirectory(prefix="w3_create_wh_") as td:
        wd = Path(td)
        compile_helper(wd, asm_cp)
        if args.check:
            rc, msg = check_jar(jar_path, wd, asm_cp)
            print(f"CHECK {jar_path.name}: {msg}")
            return rc
        rc, msg = apply_jar(jar_path, wd, asm_cp)
        if rc != 0:
            print(f"ERROR {jar_path.name}: {msg}", file=sys.stderr)
            return rc
        run_javap_check(jar_path)
        print(f"APPLY {jar_path.name}: {msg} sha256={sha256_file(jar_path)}")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
