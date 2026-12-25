#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for KubeJS-Suite-26.4.jar (MC 26.4).

Wave 3 Slice 28 fixes (preserves all prior KubeJS/Rhino/LootJS/BAT patches):
1. `dev/latvian/mods/kubejs/plugin/KubeJSPlugins#lambda$loadFromFile$2`:
   Changes `Logger.warn(String)` to `Logger.debug(String)` strictly on the
   `" does not load on server side, skipping"` branch for plugins tagged `client`
   in `kubejs.plugins.txt` (stops the spurious `BuiltinKubeJSClientPlugin` WARN on
   every dedicated server boot while keeping `warn` for missing required mod plugins).
2. `dev/latvian/mods/kubejs/item/custom/SwordItemBuilder#createObject`:
   Builds `ToolMaterial` and `itemAttributeModifiers` BEFORE `createItemProperties()`,
   applies `props.sword(material, attackDamageBaseline, speedBaseline)` (restoring
   durability, repair tag, enchantability, sword tool rules, and attack damage/speed
   modifiers for all custom KubeJS swords/weapons — incl. all 96 OalgoCraft Age weapons),
   re-applies explicit `maxDamage`/`tool` overrides and `attributes`, and fixes
   `Weapon(1, disableBlockingForSeconds)` instead of `(int) attackDamageBaseline`
   durability loss per swing.
3. `dev/latvian/mods/kubejs/item/custom/DiggerItemBuilder#createObject`:
   Builds `ToolMaterial` and `itemAttributeModifiers` BEFORE `createItemProperties()`,
   dispatches `props.{axe,hoe,pickaxe,shovel}(material, attackDamageBaseline, speedBaseline)`
   directly for built-in subclasses (falling back to `this.function.apply` for custom
   subclasses), re-applies explicit `maxDamage`/`tool`/`attributes`, and overrides
   `DataComponents.WEAPON` only when `disableBlockingForSeconds > 0.0F` (preserving
   vanilla axe's `5.0F` shield-disable default).
4. `dev/latvian/mods/kubejs/block/entity/EnergyStorageAttachment$Wrapped#addEnergy`:
   Replaces `Math.clamp((long)(capacity - energy), 0, add)` (which throws
   `IllegalArgumentException: 0 > add` when `add < 0` on MC 26.4) with an explicit
   `if (add <= 0) return 0;` guard and `Math.min(Math.max(0, capacity - energy), add)`.

Uses ClassReader.EXPAND_FRAMES, ClassWriter.COMPUTE_MAXS (never COMPUTE_FRAMES), explicit
Opcodes.F_NEW FrameNodes, CheckClassAdapter, and BasicVerifier.

Usage:
  python -B port/tools/patch_swarm_v25_kubejs_suite_26_4.py --check <jar_or_dir>
  python -B port/tools/patch_swarm_v25_kubejs_suite_26_4.py --apply <jar_or_dir>
  python -B port/tools/patch_swarm_v25_kubejs_suite_26_4.py --self-test <jar_or_dir>
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import find_asm_paths, find_java_tools, rewrite_jar_atomic, sha256_file, verify_zip_integrity

TARGET_JAR = "KubeJS-Suite-26.4.jar"

TARGET_CLASSES = [
    "dev/latvian/mods/kubejs/plugin/KubeJSPlugins.class",
    "dev/latvian/mods/kubejs/item/custom/SwordItemBuilder.class",
    "dev/latvian/mods/kubejs/item/custom/DiggerItemBuilder.class",
    "dev/latvian/mods/kubejs/block/entity/EnergyStorageAttachment$Wrapped.class",
]

JAVA_SRC = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public final class KubeJSSuiteV25Patcher {
    static final String PLUGINS = "dev/latvian/mods/kubejs/plugin/KubeJSPlugins";
    static final String SWORD = "dev/latvian/mods/kubejs/item/custom/SwordItemBuilder";
    static final String DIGGER = "dev/latvian/mods/kubejs/item/custom/DiggerItemBuilder";
    static final String ENERGY = "dev/latvian/mods/kubejs/block/entity/EnergyStorageAttachment$Wrapped";

    static final String HANDHELD = "dev/latvian/mods/kubejs/item/custom/HandheldItemBuilder";
    static final String ITEM_BUILDER = "dev/latvian/mods/kubejs/item/ItemBuilder";
    static final String MUTABLE_TIER = "dev/latvian/mods/kubejs/item/MutableToolTier";
    static final String PROPS = "net/minecraft/world/item/Item$Properties";
    static final String TOOL_MAT = "net/minecraft/world/item/ToolMaterial";
    static final String ITEM = "net/minecraft/world/item/Item";
    static final String ATTR_MODS = "net/minecraft/world/item/component/ItemAttributeModifiers";
    static final String DATA_COMPONENTS = "net/minecraft/core/component/DataComponents";
    static final String DATA_COMP_TYPE = "net/minecraft/core/component/DataComponentType";
    static final String WEAPON = "net/minecraft/world/item/component/Weapon";
    static final String TOOL = "net/minecraft/world/item/component/Tool";

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path dir = Path.of(args[1]);
        int already = 0;
        int changed = 0;

        for (String cls : new String[]{PLUGINS, SWORD, DIGGER, ENERGY}) {
            Path p = dir.resolve(cls.replace('/', File.separatorChar) + ".class");
            if (!Files.isRegularFile(p)) {
                System.err.println("MISSING_CLASS: " + cls);
                System.exit(2);
            }
            byte[] in = Files.readAllBytes(p);
            ClassNode cn = new ClassNode();
            new ClassReader(in).accept(cn, ClassReader.EXPAND_FRAMES);
            boolean done = switch (cls) {
                case PLUGINS -> patchPlugins(cn, mode.equals("check"));
                case SWORD -> patchSwordBuilder(cn, mode.equals("check"));
                case DIGGER -> patchDiggerBuilder(cn, mode.equals("check"));
                case ENERGY -> patchEnergyAttachment(cn, mode.equals("check"));
                default -> throw new IllegalStateException(cls);
            };
            if (done) {
                already++;
            } else if (mode.equals("check")) {
                changed++;
            } else {
                Files.write(p, emitAndVerify(cn));
                changed++;
            }
        }
        System.out.println("MODE=" + mode + " ALREADY=" + already + " CHANGED=" + changed);
        if (mode.equals("check") && changed > 0) System.exit(1);
    }

    static byte[] emitAndVerify(ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] bytes = cw.toByteArray();
        ClassWriter sink = new ClassWriter(0);
        new ClassReader(bytes).accept(new CheckClassAdapter(sink, true), ClassReader.EXPAND_FRAMES);
        ClassNode vn = new ClassNode();
        new ClassReader(bytes).accept(vn, ClassReader.EXPAND_FRAMES);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : vn.methods) {
            try {
                analyzer.analyze(vn.name, mn);
            } catch (AnalyzerException ex) {
                throw new IllegalStateException("BasicVerifier failed for " + vn.name + "#" + mn.name + mn.desc + ": " + ex.getMessage(), ex);
            }
        }
        return bytes;
    }

    static MethodNode requireMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        }
        throw new IllegalStateException("Missing method " + name + desc + " in " + cn.name);
    }

    static boolean hasMethodCall(MethodNode mn, String owner, String name, String desc) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && m.owner.equals(owner) && m.name.equals(name) && m.desc.equals(desc)) {
                return true;
            }
        }
        return false;
    }

    static FrameNode fnew(Object[] locals, Object[] stack) {
        return new FrameNode(Opcodes.F_NEW, locals.length, locals, stack.length, stack);
    }

    static boolean isClientSkipIndy(AbstractInsnNode n) {
        if (!(n instanceof InvokeDynamicInsnNode indy)) return false;
        if (!"makeConcatWithConstants".equals(indy.name)) return false;
        for (Object arg : indy.bsmArgs) {
            if (arg instanceof String s && s.contains("does not load on server side")) {
                return true;
            }
        }
        return false;
    }

    static boolean patchPlugins(ClassNode cn, boolean checkOnly) {
        MethodNode mn = requireMethod(cn, "lambda$loadFromFile$2", "(ZLjava/lang/String;Ljava/lang/String;)Ljava/util/stream/Stream;");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isClientSkipIndy(n)) {
                AbstractInsnNode next = n.getNext();
                while (next instanceof LineNumberNode || next instanceof LabelNode || next instanceof FrameNode) {
                    next = next.getNext();
                }
                if (!(next instanceof MethodInsnNode call)
                        || call.getOpcode() != Opcodes.INVOKEINTERFACE
                        || !"org/slf4j/Logger".equals(call.owner)
                        || !"(Ljava/lang/String;)V".equals(call.desc)) {
                    throw new IllegalStateException("Unexpected call after client-skip concat in " + cn.name);
                }
                if ("debug".equals(call.name)) return true;
                if (!"warn".equals(call.name)) {
                    throw new IllegalStateException("Unexpected logger method " + call.name + " in " + cn.name);
                }
                if (!checkOnly) {
                    call.name = "debug";
                }
                return false;
            }
        }
        throw new IllegalStateException("Client-skip warning site not found in " + cn.name);
    }

    static boolean patchSwordBuilder(ClassNode cn, boolean checkOnly) {
        MethodNode mn = requireMethod(cn, "createObject", "()Lnet/minecraft/world/item/Item;");
        if (hasMethodCall(mn, PROPS, "sword", "(L" + TOOL_MAT + ";FF)L" + PROPS + ";")) {
            return true;
        }
        if (checkOnly) return false;

        InsnList il = new InsnList();
        LabelNode lAfterMaxDmg = new LabelNode();
        LabelNode lAfterTool = new LabelNode();
        Object[] locals = new Object[]{SWORD, TOOL_MAT, ATTR_MODS, PROPS};

        // ToolMaterial material = this.toolTier.build();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, HANDHELD, "toolTier", "L" + MUTABLE_TIER + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MUTABLE_TIER, "build", "()L" + TOOL_MAT + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));

        // ItemAttributeModifiers attrs = createToolAttributes(material, this.attackDamageBaseline, this.speedBaseline);
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, HANDHELD, "attackDamageBaseline", "F"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, HANDHELD, "speedBaseline", "F"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HANDHELD, "createToolAttributes", "(L" + TOOL_MAT + ";FF)L" + ATTR_MODS + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));

        // this.itemAttributeModifiers = attrs;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, ITEM_BUILDER, "itemAttributeModifiers", "L" + ATTR_MODS + ";"));

        // Properties props = this.createItemProperties();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_BUILDER, "createItemProperties", "()L" + PROPS + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));

        // props.sword(material, this.attackDamageBaseline, this.speedBaseline);
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, HANDHELD, "attackDamageBaseline", "F"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, HANDHELD, "speedBaseline", "F"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PROPS, "sword", "(L" + TOOL_MAT + ";FF)L" + PROPS + ";", false));
        il.add(new InsnNode(Opcodes.POP));

        // if (this.maxDamage > 0) props.durability(this.maxDamage);
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, ITEM_BUILDER, "maxDamage", "I"));
        il.add(new JumpInsnNode(Opcodes.IFLE, lAfterMaxDmg));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, ITEM_BUILDER, "maxDamage", "I"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PROPS, "durability", "(I)L" + PROPS + ";", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(lAfterMaxDmg);
        il.add(fnew(locals, new Object[]{}));

        // if (this.tool != null) props.component(DataComponents.TOOL, this.tool);
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, ITEM_BUILDER, "tool", "L" + TOOL + ";"));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lAfterTool));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, DATA_COMPONENTS, "TOOL", "L" + DATA_COMP_TYPE + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, ITEM_BUILDER, "tool", "L" + TOOL + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PROPS, "component", "(L" + DATA_COMP_TYPE + ";Ljava/lang/Object;)L" + PROPS + ";", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(lAfterTool);
        il.add(fnew(locals, new Object[]{}));

        // props.attributes(attrs);
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PROPS, "attributes", "(L" + ATTR_MODS + ";)L" + PROPS + ";", false));
        il.add(new InsnNode(Opcodes.POP));

        // props.component(DataComponents.WEAPON, new Weapon(1, this.disableBlockingForSeconds));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, DATA_COMPONENTS, "WEAPON", "L" + DATA_COMP_TYPE + ";"));
        il.add(new TypeInsnNode(Opcodes.NEW, WEAPON));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, HANDHELD, "disableBlockingForSeconds", "F"));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, WEAPON, "<init>", "(IF)V", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PROPS, "component", "(L" + DATA_COMP_TYPE + ";Ljava/lang/Object;)L" + PROPS + ";", false));
        il.add(new InsnNode(Opcodes.POP));

        // return new Item(props);
        il.add(new TypeInsnNode(Opcodes.NEW, ITEM));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ITEM, "<init>", "(L" + PROPS + ";)V", false));
        il.add(new InsnNode(Opcodes.ARETURN));

        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        mn.instructions.add(il);
        return false;
    }

    static boolean patchDiggerBuilder(ClassNode cn, boolean checkOnly) {
        MethodNode mn = requireMethod(cn, "createObject", "()Lnet/minecraft/world/item/Item;");
        if (hasMethodCall(mn, PROPS, "axe", "(L" + TOOL_MAT + ";FF)L" + PROPS + ";")) {
            return true;
        }
        if (checkOnly) return false;

        InsnList il = new InsnList();
        LabelNode lNotAxe = new LabelNode();
        LabelNode lNotHoe = new LabelNode();
        LabelNode lNotPickaxe = new LabelNode();
        LabelNode lNotShovel = new LabelNode();
        LabelNode lCommon = new LabelNode();
        LabelNode lAfterMaxDmg = new LabelNode();
        LabelNode lAfterTool = new LabelNode();
        LabelNode lAfterWeapon = new LabelNode();
        Object[] locals = new Object[]{DIGGER, TOOL_MAT, ATTR_MODS, PROPS};

        // ToolMaterial material = this.toolTier.build();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, HANDHELD, "toolTier", "L" + MUTABLE_TIER + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MUTABLE_TIER, "build", "()L" + TOOL_MAT + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));

        // ItemAttributeModifiers attrs = createToolAttributes(material, this.attackDamageBaseline, this.speedBaseline);
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, HANDHELD, "attackDamageBaseline", "F"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, HANDHELD, "speedBaseline", "F"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HANDHELD, "createToolAttributes", "(L" + TOOL_MAT + ";FF)L" + ATTR_MODS + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));

        // this.itemAttributeModifiers = attrs;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, ITEM_BUILDER, "itemAttributeModifiers", "L" + ATTR_MODS + ";"));

        // Properties props = this.createItemProperties();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_BUILDER, "createItemProperties", "()L" + PROPS + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));

        // if (this instanceof Axe) props.axe(material, attackDamageBaseline, speedBaseline);
        String[][] cases = new String[][]{
            {DIGGER + "$Axe", "axe"},
            {DIGGER + "$Hoe", "hoe"},
            {DIGGER + "$Pickaxe", "pickaxe"},
            {DIGGER + "$Shovel", "shovel"}
        };
        LabelNode[] nextLabels = new LabelNode[]{lNotAxe, lNotHoe, lNotPickaxe, lNotShovel};
        for (int i = 0; i < cases.length; i++) {
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new TypeInsnNode(Opcodes.INSTANCEOF, cases[i][0]));
            il.add(new JumpInsnNode(Opcodes.IFEQ, nextLabels[i]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, HANDHELD, "attackDamageBaseline", "F"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, HANDHELD, "speedBaseline", "F"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PROPS, cases[i][1], "(L" + TOOL_MAT + ";FF)L" + PROPS + ";", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new JumpInsnNode(Opcodes.GOTO, lCommon));
            il.add(nextLabels[i]);
            il.add(fnew(locals, new Object[]{}));
        }

        // else return (Item) this.function.apply(material, props);
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, DIGGER, "function", "Ljava/util/function/BiFunction;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/function/BiFunction", "apply", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, ITEM));
        il.add(new InsnNode(Opcodes.ARETURN));

        // Common post-tool overrides
        il.add(lCommon);
        il.add(fnew(locals, new Object[]{}));

        // if (this.maxDamage > 0) props.durability(this.maxDamage);
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, ITEM_BUILDER, "maxDamage", "I"));
        il.add(new JumpInsnNode(Opcodes.IFLE, lAfterMaxDmg));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, ITEM_BUILDER, "maxDamage", "I"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PROPS, "durability", "(I)L" + PROPS + ";", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(lAfterMaxDmg);
        il.add(fnew(locals, new Object[]{}));

        // if (this.tool != null) props.component(DataComponents.TOOL, this.tool);
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, ITEM_BUILDER, "tool", "L" + TOOL + ";"));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lAfterTool));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, DATA_COMPONENTS, "TOOL", "L" + DATA_COMP_TYPE + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, ITEM_BUILDER, "tool", "L" + TOOL + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PROPS, "component", "(L" + DATA_COMP_TYPE + ";Ljava/lang/Object;)L" + PROPS + ";", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(lAfterTool);
        il.add(fnew(locals, new Object[]{}));

        // props.attributes(attrs);
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PROPS, "attributes", "(L" + ATTR_MODS + ";)L" + PROPS + ";", false));
        il.add(new InsnNode(Opcodes.POP));

        // if (this.disableBlockingForSeconds > 0.0F) props.component(DataComponents.WEAPON, new Weapon(2, this.disableBlockingForSeconds));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, HANDHELD, "disableBlockingForSeconds", "F"));
        il.add(new InsnNode(Opcodes.FCONST_0));
        il.add(new InsnNode(Opcodes.FCMPL));
        il.add(new JumpInsnNode(Opcodes.IFLE, lAfterWeapon));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, DATA_COMPONENTS, "WEAPON", "L" + DATA_COMP_TYPE + ";"));
        il.add(new TypeInsnNode(Opcodes.NEW, WEAPON));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new InsnNode(Opcodes.ICONST_2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, HANDHELD, "disableBlockingForSeconds", "F"));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, WEAPON, "<init>", "(IF)V", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PROPS, "component", "(L" + DATA_COMP_TYPE + ";Ljava/lang/Object;)L" + PROPS + ";", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(lAfterWeapon);
        il.add(fnew(locals, new Object[]{}));

        // return new Item(props);
        il.add(new TypeInsnNode(Opcodes.NEW, ITEM));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ITEM, "<init>", "(L" + PROPS + ";)V", false));
        il.add(new InsnNode(Opcodes.ARETURN));

        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        mn.instructions.add(il);
        return false;
    }

    static boolean patchEnergyAttachment(ClassNode cn, boolean checkOnly) {
        MethodNode mn = requireMethod(cn, "addEnergy", "(IZ)I");
        boolean hasClamp = hasMethodCall(mn, "java/lang/Math", "clamp", "(JII)I");
        boolean hasMin = hasMethodCall(mn, "java/lang/Math", "min", "(II)I");
        if (!hasClamp && hasMin) {
            return true;
        }
        if (!hasClamp) {
            throw new IllegalStateException("Unexpected addEnergy bytecode in " + cn.name);
        }
        if (checkOnly) return false;

        InsnList il = new InsnList();
        LabelNode lPositive = new LabelNode();
        LabelNode lRet = new LabelNode();
        Object[] entryLocals = new Object[]{ENERGY, Opcodes.INTEGER, Opcodes.INTEGER};
        Object[] withI = new Object[]{ENERGY, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER};

        // if (add <= 0) return 0;
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFGT, lPositive));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(lPositive);
        il.add(fnew(entryLocals, new Object[]{}));

        // int i = Math.min(Math.max(0, this.capacity - this.energy), add);
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, ENERGY, "capacity", "I"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, ENERGY, "energy", "I"));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 3));

        // if (!simulate && i > 0) { this.energy += i; this.syncToAttachment(); }
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNE, lRet));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFLE, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, ENERGY, "energy", "I"));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, ENERGY, "energy", "I"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENERGY, "syncToAttachment", "()V", false));
        il.add(lRet);
        il.add(fnew(withI, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new InsnNode(Opcodes.IRETURN));

        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        mn.instructions.add(il);
        return false;
    }
}
"""


def resolve_jar(target: Path) -> Path:
    if target.is_file():
        return target
    if target.is_dir():
        cand = target / TARGET_JAR
        if cand.is_file():
            return cand
    raise FileNotFoundError(f"Could not find {TARGET_JAR} at {target}")


def run_patcher(jar_path: Path, mode: str, asm_dir: str | None) -> int:
    asm_jars = find_asm_paths(Path(asm_dir) if asm_dir else None)
    javac, java = find_java_tools()
    cp = os.pathsep.join(str(p) for p in asm_jars)

    with tempfile.TemporaryDirectory(prefix="kubejs_v25_") as td:
        work = Path(td)
        src = work / "KubeJSSuiteV25Patcher.java"
        src.write_text(JAVA_SRC, encoding="utf-8")
        c = subprocess.run([javac, "-cp", cp, "-d", str(work), str(src)], capture_output=True, text=True)
        if c.returncode != 0:
            sys.stderr.write(c.stdout + c.stderr)
            return 2

        cls_dir = work / "cls"
        cls_dir.mkdir()
        extracted: list[str] = []
        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            for rel in TARGET_CLASSES:
                if rel not in names:
                    sys.stderr.write(f"MISSING_CLASS: {rel}\n")
                    return 2
                out = cls_dir / rel
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_bytes(zf.read(rel))
                extracted.append(rel)

        full_cp = cp + os.pathsep + str(work)
        run = subprocess.run([java, "-cp", full_cp, "KubeJSSuiteV25Patcher", mode, str(cls_dir)], capture_output=True, text=True)
        if run.stdout:
            sys.stdout.write(run.stdout)
        if run.stderr:
            sys.stderr.write(run.stderr)
        if run.returncode != 0:
            return run.returncode

        if mode == "apply":
            if "CHANGED=0" in run.stdout:
                return 0
            replacements = {rel: (cls_dir / rel).read_bytes() for rel in extracted}
            rewrite_jar_atomic(jar_path, replacements)
            verify_zip_integrity(jar_path)
            print(f"APPLIED {jar_path.name} SHA256={sha256_file(jar_path)}")
        return 0


def self_test(jar_path: Path, asm_dir: str | None) -> int:
    with tempfile.TemporaryDirectory(prefix="kubejs_v25_selftest_") as td:
        tmp = Path(td)
        c1 = tmp / "c1.jar"
        c2 = tmp / "c2.jar"
        neg = tmp / "neg.jar"
        shutil.copy2(jar_path, c1)
        shutil.copy2(jar_path, c2)

        r1 = run_patcher(c1, "apply", asm_dir)
        h1 = sha256_file(c1)
        chk = run_patcher(c1, "check", asm_dir)
        r_idem = run_patcher(c1, "apply", asm_dir)
        h1_idem = sha256_file(c1)
        r2 = run_patcher(c2, "apply", asm_dir)
        h2 = sha256_file(c2)

        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(neg, "w") as zout:
            for info in zin.infolist():
                if info.filename != TARGET_CLASSES[0]:
                    zout.writestr(info, zin.read(info.filename))
        r_neg = run_patcher(neg, "check", asm_dir)

        with zipfile.ZipFile(c1, "r") as zf:
            names = zf.namelist()
            dups = len(names) - len(set(names))
            tz = zf.testzip()
            bad_jij = []
            for n in names:
                if n.endswith(".jar"):
                    import io
                    try:
                        with zipfile.ZipFile(io.BytesIO(zf.read(n))) as nz:
                            if nz.testzip() is not None:
                                bad_jij.append(n)
                    except Exception:
                        bad_jij.append(n)

        idem = (r1 == 0 and chk == 0 and r_idem == 0 and h1 == h1_idem)
        det = (r2 == 0 and h1 == h2)
        neg_ok = (r_neg == 2)
        ok = idem and det and neg_ok and tz is None and dups == 0 and not bad_jij
        print(f"SELF_TEST r1={r1} chk={chk} r_idem={r_idem} IDEM={idem} DET={det} NEG={neg_ok} testzip={tz} dups={dups} bad_jij={bad_jij} SHA256={h1}")
        return 0 if ok else 2


def main() -> int:
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--self-test", action="store_true")
    ap.add_argument("--asm-dir", default=None)
    ap.add_argument("target")
    args = ap.parse_args()
    jar = resolve_jar(Path(args.target))
    if args.self_test:
        return self_test(jar, args.asm_dir)
    return run_patcher(jar, "check" if args.check else "apply", args.asm_dir)


if __name__ == "__main__":
    sys.exit(main())
