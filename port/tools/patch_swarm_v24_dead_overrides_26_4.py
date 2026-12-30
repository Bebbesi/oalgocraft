#!/usr/bin/env python3
"""Connect methods of ported mods that Minecraft no longer calls, for MC 26.4.

Bug: Minecraft changed the parameters of many methods that mods override. The port updated the calls to super inside
these methods, but not the methods themselves. They compile without @Override, but nothing calls them. For example,
checkFallDamage(double, boolean, BlockState, BlockPos) lost its first parameter: flying mobs override it with an empty
method to never take fall damage, and now they do.

Fix: add the method that Minecraft calls now, which calls the old one. The old method stays as it is, except for one call:
an old checkFallDamage may start with applyEffectsFromBlocks() (checkInsideBlocks() before MC 26.4), as the Strider did.
That method calls checkFallDamage itself now, so connecting both was an endless loop that crashed the game when a
Straddler of Alex's Mobs ticked. The Strider of MC 26.4 does not make this call any more, so the patch removes it.

The .txt file next to this script lists the classes. Left out on purpose: updateTrades in Ad Astra, because its body
adds no trades yet, and methods whose replacement works in a different way (canSustainPlant, getExpDrop).

Usage:
  patch_swarm_v24_dead_overrides_26_4.py --jar mods/AlexsMobs-Suite-26.4.jar
  patch_swarm_v24_dead_overrides_26_4.py --jar mods/AlexsMobs-Suite-26.4.jar --check

--jar can be repeated. Each jar must hold at least one of the listed classes.

Exit codes:
  0: patched (or already patched)
  1: unpatched (under --check) or runtime error
  2: a class does not look as expected, the jar was not changed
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

FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)
SITES = {line.split()[0]: line.split()[1:]
         for line in Path(__file__).with_suffix(".txt").read_text(encoding="utf-8").splitlines()
         if line and not line.startswith("#")}

JAVA_PATCHER_SOURCE = r"""
import java.nio.file.*;
import java.util.*;
import java.util.stream.Stream;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import static org.objectweb.asm.Opcodes.*;

public final class PatchDeadOverrides {
    private static final String MC = "net/minecraft/", LEVEL = MC + "world/level/", BLOCK = LEVEL + "block/";
    /** Short names for the rules below. A path that starts with a slash is not in net/minecraft/. */
    private static final String[] TYPES = {
            "BlockState", "world/level/block/state/BlockState",
            "BlockPos", "core/BlockPos",
            "Level", "world/level/Level",
            "ServerLevel", "server/level/ServerLevel",
            "LivingEntity", "world/entity/LivingEntity",
            "DamageSource", "world/damagesource/DamageSource",
            "BlockGetter", "world/level/BlockGetter",
            "Block", "world/level/block/Block",
            "Direction", "core/Direction",
            "LevelAccessor", "world/level/LevelAccessor",
            "LevelReader", "world/level/LevelReader",
            "ScheduledTickAccess", "world/level/ScheduledTickAccess",
            "RandomSource", "util/RandomSource",
            "Random", "/java/util/Random",
            "Orientation", "world/level/redstone/Orientation",
            "ItemStack", "world/item/ItemStack",
            "Player", "world/entity/player/Player",
            "ServerPlayer", "server/level/ServerPlayer",
            "Entity", "world/entity/Entity",
            "Fluid", "world/level/material/Fluid",
            "FluidState", "world/level/material/FluidState",
            "Explosion", "world/level/Explosion",
            "BlockEntity", "world/level/block/entity/BlockEntity",
            "HitResult", "world/phys/HitResult",
            "BonemealSource", "world/level/block/BonemealSource",
            "RemovalReason", "world/entity/Entity$RemovalReason",
            "VoxelShape", "world/phys/shapes/VoxelShape",
            "ItemInstance", "world/item/ItemInstance",
            "ItemAbility", "/net/neoforged/neoforge/common/ItemAbility",
            "StructureBlockInfo", "world/level/levelgen/structure/templatesystem/StructureTemplate$StructureBlockInfo",
            "StructurePlaceSettings", "world/level/levelgen/structure/templatesystem/StructurePlaceSettings",
            "MobEffectInstance", "world/effect/MobEffectInstance",
            "TooltipContext", "world/item/Item$TooltipContext",
            "TooltipFlag", "world/item/TooltipFlag",
            "Object", "/java/lang/Object",
            "List", "/java/util/List",
            "StructureTemplate", "world/level/levelgen/structure/templatesystem/StructureTemplate",
            "PathComputationType", "world/level/pathfinder/PathComputationType",
            "InsideBlockEffectApplier", "world/entity/InsideBlockEffectApplier",
            "TooltipDisplay", "world/item/component/TooltipDisplay",
            "Consumer", "/java/util/function/Consumer",
            "BooleanSupplier", "/java/util/function/BooleanSupplier",
            "InteractionHand", "world/InteractionHand",
            "InteractionResult", "world/InteractionResult",
            "SwingAnimation", "world/item/component/SwingAnimation",
            "InputWithModifiers", "client/input/InputWithModifiers",
            "HumanoidArm", "world/entity/HumanoidArm",
            "PoseStack", "/com/mojang/blaze3d/vertex/PoseStack",
            "EntityRenderState", "client/renderer/entity/state/EntityRenderState",
            "EquipmentSlot", "world/entity/EquipmentSlot",
            "Vec3", "world/phys/Vec3",
            "String", "/java/lang/String",
            "Component", "network/chat/Component",
            "BlockHitResult", "world/phys/BlockHitResult",
            "AdAstraItemResult", "/earth/terrarium/adastra/compat264/InteractionResultHolderCompat",
            "AdAstraBlockResult", "/earth/terrarium/adastra/compat264/ItemInteractionResultCompat"
    };

    private static String descriptor(String type) {
        switch (type) {
            case "boolean": return "Z";
            case "int": return "I";
            case "float": return "F";
            case "double": return "D";
            case "void": return "V";
        }
        for (int i = 0; i < TYPES.length; i += 2) {
            if (TYPES[i].equals(type)) return "L" + (TYPES[i + 1].startsWith("/") ? "" : MC)
                    + TYPES[i + 1].replaceFirst("^/", "") + ";";
        }
        throw new IllegalArgumentException(type);
    }

    private static String descriptor(String parameters, String result) {
        StringBuilder text = new StringBuilder("(");
        for (String type : parameters.isEmpty() ? new String[0] : parameters.split(" ")) text.append(descriptor(type));
        return text.append(")").append(descriptor(result)).toString();
    }

    /**
     * Name of the old method (then " > " and the new name, if it changed), parameters of the old method (* for any
     * single one), parameters of the new method, result, and what the old method gets: a number is a parameter of the
     * new method, counted from 1. After a colon follows a conversion. Other words are fixed values or fields. The
     * result is "old > new" if it changed too.
     */
    private record Rule(String name, String oldParameters, String newParameters, String result, String arguments) {
        String oldName() {
            return name.split(" > ")[0];
        }

        String newName() {
            return name.substring(name.lastIndexOf(' ') + 1);
        }

        String oldResult() {
            return result.split(" > ")[0];
        }

        String newResult() {
            return result.substring(result.lastIndexOf(' ') + 1);
        }

        String newDesc() {
            return descriptor(newParameters, newResult());
        }

        boolean matches(MethodNode method) {
            if (!method.name.equals(oldName()) || (method.access & (ACC_STATIC | ACC_SYNTHETIC)) != 0) return false;
            return oldParameters.equals("*") ? Type.getArgumentTypes(method.desc).length == 1
                    : method.desc.equals(descriptor(oldParameters, oldResult()));
        }
    }

    private static final Rule[] RULES = {
        new Rule("checkFallDamage", "double boolean BlockState BlockPos",
                "boolean BlockState BlockPos",
                "void", "zero 1 2 3"),
        new Rule("checkFallDamage", "double BlockState BlockPos",
                "boolean BlockState BlockPos",
                "void", "zero 2 3"),
        new Rule("causeFallDamage", "float float",
                "double float DamageSource",
                "boolean", "1:float 2"),
        new Rule("causeFallDamage", "float float DamageSource",
                "double float DamageSource",
                "boolean", "1:float 2 3"),
        new Rule("calculateFallDamage", "float float",
                "double float",
                "int", "1:float 2"),
        new Rule("propagatesSkylightDown", "BlockState BlockGetter BlockPos",
                "BlockState",
                "boolean", "1 empty origin"),
        new Rule("getOcclusionShape", "BlockState BlockGetter BlockPos",
                "BlockState",
                "VoxelShape", "1 empty origin"),
        new Rule("neighborChanged", "BlockState Level BlockPos Block BlockPos boolean",
                "BlockState Level BlockPos Block Orientation boolean",
                "void", "1 2 3 4 3 6"),
        new Rule("neighborChanged", "BlockState Level BlockPos Block BlockPos",
                "BlockState Level BlockPos Block Orientation boolean",
                "void", "1 2 3 4 3"),
        new Rule("updateShape", "BlockState Direction BlockState LevelAccessor BlockPos BlockPos",
                "BlockState LevelReader ScheduledTickAccess BlockPos Direction BlockPos BlockState RandomSource",
                "BlockState", "1 5 7 2:cast 4 6"),
        new Rule("applyEffectTick", "LivingEntity int",
                "ServerLevel LivingEntity int",
                "boolean", "2 3"),
        new Rule("onMobRemoved", "LivingEntity int RemovalReason",
                "ServerLevel LivingEntity int RemovalReason",
                "void", "2 3 4"),
        new Rule("processBlock", "LevelReader BlockPos BlockPos"
                + " StructureBlockInfo StructureBlockInfo StructurePlaceSettings",
                "LevelReader BlockPos BlockPos"
                + " StructureBlockInfo StructureBlockInfo StructurePlaceSettings StructureTemplate",
                "StructureBlockInfo", "1 2 3 4 5 6"),
        new Rule("getCloneItemStack", "LevelReader BlockPos BlockState",
                "LevelReader BlockPos BlockState boolean Player",
                "ItemStack", "1 2 3"),
        new Rule("getCloneItemStack", "BlockState HitResult BlockGetter BlockPos Player",
                "LevelReader BlockPos BlockState boolean Player",
                "ItemStack", "3 null 1 2 5"),
        new Rule("onCraftedBy", "ItemStack Level Player",
                "ItemStack Player",
                "void", "1 2:level 2"),
        new Rule("fallOn", "Level BlockState BlockPos Entity float",
                "Level BlockState BlockPos Entity double",
                "void", "1 2 3 4 5:float"),
        new Rule("playStepSound", "BlockPos Block",
                "BlockPos BlockState",
                "void", "1 2:block"),
        new Rule("canTrample", "BlockState BlockPos float",
                "ServerLevel BlockState BlockPos double",
                "boolean", "2 3 4:float"),
        new Rule("tick", "BlockState ServerLevel BlockPos Random",
                "BlockState ServerLevel BlockPos RandomSource",
                "void", "1 2 3 random"),
        new Rule("animateTick", "BlockState Level BlockPos Random",
                "BlockState Level BlockPos RandomSource",
                "void", "1 2 3 random"),
        new Rule("performBonemeal", "ServerLevel RandomSource BlockPos BlockState",
                "ServerLevel RandomSource BlockPos BlockState BonemealSource",
                "void", "1 2 3 4"),
        new Rule("isBonemealSuccess", "Level RandomSource BlockPos BlockState",
                "Level RandomSource BlockPos BlockState BonemealSource",
                "boolean", "1 2 3 4"),
        new Rule("isValidBonemealTarget", "LevelReader BlockPos BlockState",
                "LevelReader BlockPos BlockState BonemealSource",
                "boolean", "1 2 3"),
        new Rule("isValidBonemealTarget", "LevelReader BlockPos BlockState boolean",
                "LevelReader BlockPos BlockState BonemealSource",
                "boolean", "1 2 3 false"),
        new Rule("canBeLeashed", "Player",
                "",
                "boolean", "null"),
        new Rule("canPerformAction", "ItemStack ItemAbility",
                "ItemInstance ItemAbility",
                "boolean", "null 2"),
        new Rule("getEnchantPowerBonus", "BlockState LevelReader BlockPos",
                "BlockState BlockGetter BlockPos",
                "float", "1 null 3"),
        new Rule("wasExploded", "Level BlockPos Explosion",
                "ServerLevel BlockPos Explosion",
                "void", "1 2 3"),
        new Rule("playerDestroy", "Level Player BlockPos BlockState BlockEntity ItemStack",
                "ServerLevel ServerPlayer BlockPos BlockState BlockEntity ItemStack",
                "void", "1 2 3 4 5 6"),
        new Rule("canStandOnFluid", "Fluid",
                "FluidState",
                "boolean", "1:fluid"),
        new Rule("ignoreExplosion", "",
                "Explosion",
                "boolean", ""),
        new Rule("pickupBlock", "LevelAccessor BlockPos BlockState",
                "LivingEntity LevelAccessor BlockPos BlockState",
                "ItemStack", "2 3 4"),
        new Rule("dropItem", "Entity",
                "ServerLevel Entity",
                "void", "2"),
        new Rule("canBeCollidedWith", "",
                "Entity",
                "boolean", ""),
        new Rule("canConvertToSource", "FluidState Level BlockPos",
                "FluidState ServerLevel BlockPos",
                "boolean", "1 2 3"),
        new Rule("shouldRenderOffScreen", "*",
                "",
                "boolean", "null"),
        new Rule("canConnectRedstone > shouldRedstoneWireConnectTo", "BlockState BlockGetter BlockPos Direction",
                "BlockState BlockGetter BlockPos Direction",
                "boolean", "1 2 3 4"),
        new Rule("getLightBlock > getLightDampening", "BlockState BlockGetter BlockPos",
                "BlockState",
                "int", "1 empty origin"),
        new Rule("canChangeDimensions > canTeleport", "",
                "Level Level",
                "boolean", ""),
        new Rule("blockedByShield > blockedByItem", "LivingEntity",
                "LivingEntity DamageSource float boolean",
                "void", "1"),
        new Rule("getTooltip", "MobEffectInstance TooltipFlag",
                "Object TooltipContext Player TooltipFlag",
                "List", "1:cast 4"),
        new Rule("blockedByItem", "LivingEntity",
                "LivingEntity DamageSource float boolean",
                "void", "1"),
        new Rule("entityInside", "BlockState Level BlockPos Entity",
                "BlockState Level BlockPos Entity InsideBlockEffectApplier boolean",
                "void", "1 2 3 4"),
        new Rule("getAnalogOutputSignal", "BlockState Level BlockPos",
                "BlockState Level BlockPos Direction",
                "int", "1 2 3"),
        new Rule("isPathfindable", "BlockState BlockGetter BlockPos PathComputationType",
                "BlockState PathComputationType",
                "boolean", "1 empty origin 2"),
        new Rule("onCaughtFire", "BlockState Level BlockPos Direction LivingEntity",
                "BlockState Level BlockPos Direction LivingEntity ItemStack",
                "boolean", "1 2 3 4 5"),
        new Rule("onCaughtFire", "BlockState Level BlockPos Direction LivingEntity",
                "BlockState Level BlockPos Direction LivingEntity ItemStack",
                "void > boolean", "1 2 3 4 5"),
        new Rule("appendHoverText", "ItemStack TooltipContext List TooltipFlag",
                "ItemStack TooltipContext TooltipDisplay Consumer TooltipFlag",
                "void", "1 2 4:lines 5"),
        new Rule("getDescriptionId > getName", "ItemStack",
                "ItemStack",
                "String > Component", "1"),
        new Rule("inventoryTick", "ItemStack Level Entity int boolean",
                "ItemStack ServerLevel Entity EquipmentSlot",
                "void", "1 2 3 false false"),
        new Rule("shouldDropLoot", "",
                "ServerLevel",
                "boolean", ""),
        new Rule("getExperienceReward > getBaseExperienceReward", "",
                "ServerLevel",
                "int", ""),
        new Rule("handleAirSupply", "int",
                "ServerLevel int",
                "void", "2"),
        new Rule("wantsToPickUp", "ItemStack",
                "ServerLevel ItemStack",
                "boolean", "2"),
        new Rule("onInsideBlock", "BlockState",
                "BlockState BooleanSupplier",
                "void", "1"),
        new Rule("lerpMotion", "double double double",
                "Vec3",
                "void", "1:x 1:y 1:z"),
        new Rule("swing", "InteractionHand",
                "InteractionHand SwingAnimation",
                "void", "1"),
        new Rule("interact", "Player InteractionHand",
                "Player InteractionHand Vec3",
                "InteractionResult", "1 2"),
        new Rule("checkAndPerformAttack", "LivingEntity double",
                "LivingEntity",
                "void", "1 distance"),
        new Rule("translateToHand", "HumanoidArm PoseStack",
                "EntityRenderState HumanoidArm PoseStack",
                "void", "2 3"),
        new Rule("onPress", "",
                "InputWithModifiers",
                "void", ""),
        new Rule("hasClickedOutside", "double double int int",
                "double double",
                "boolean", "1 2 leftPos topPos"),
        new Rule("use", "Level Player InteractionHand",
                "Level Player InteractionHand",
                "AdAstraItemResult > InteractionResult", "1 2 3"),
        new Rule("useItemOn", "ItemStack BlockState Level BlockPos Player InteractionHand BlockHitResult",
                "ItemStack BlockState Level BlockPos Player InteractionHand BlockHitResult",
                "AdAstraBlockResult > InteractionResult", "1 2 3 4 5 6 7")
    };

    /** Local variable after the parameters of appendHoverText. */
    private static final int LINES = 6;

    private static void argument(MethodNode code, String argument, Type[] parameters, Type wanted) {
        switch (argument) {
            case "null" -> code.visitInsn(ACONST_NULL);
            case "false" -> code.visitInsn(ICONST_0);
            case "zero" -> code.visitInsn(DCONST_0);
            case "empty" -> code.visitFieldInsn(GETSTATIC, LEVEL + "EmptyBlockGetter", "INSTANCE",
                    "L" + LEVEL + "EmptyBlockGetter;");
            case "origin" -> code.visitFieldInsn(GETSTATIC, MC + "core/BlockPos", "ZERO", "L" + MC + "core/BlockPos;");
            case "leftPos", "topPos" -> {
                code.visitVarInsn(ALOAD, 0);
                code.visitFieldInsn(GETFIELD, MC + "client/gui/screens/inventory/AbstractContainerScreen", argument, "I");
            }
            case "distance" -> { // mob.distanceToSqr(target)
                code.visitVarInsn(ALOAD, 0);
                code.visitFieldInsn(GETFIELD, MC + "world/entity/ai/goal/MeleeAttackGoal", "mob",
                        "L" + MC + "world/entity/PathfinderMob;");
                code.visitVarInsn(ALOAD, 1);
                code.visitMethodInsn(INVOKEVIRTUAL, MC + "world/entity/Entity", "distanceToSqr",
                        "(L" + MC + "world/entity/Entity;)D", false);
            }
            case "random" -> { // new Random(random.nextLong())
                code.visitTypeInsn(NEW, "java/util/Random");
                code.visitInsn(DUP);
                code.visitVarInsn(ALOAD, 4);
                code.visitMethodInsn(INVOKEINTERFACE, MC + "util/RandomSource", "nextLong", "()J", true);
                code.visitMethodInsn(INVOKESPECIAL, "java/util/Random", "<init>", "(J)V", false);
            }
            default -> {
                String[] parts = argument.split(":");
                int index = Integer.parseInt(parts[0]) - 1, slot = 1;
                for (int i = 0; i < index; i++) slot += parameters[i].getSize();
                code.visitVarInsn(parameters[index].getOpcode(ILOAD), slot);
                switch (parts.length == 1 ? "" : parts[1]) {
                    case "" -> { }
                    case "float" -> code.visitInsn(D2F);
                    case "x", "y", "z" -> code.visitFieldInsn(GETFIELD, MC + "world/phys/Vec3", parts[1], "D");
                    case "lines" -> { // the new list stays in a local variable, bridge() passes its lines on
                        code.visitInsn(POP);
                        code.visitTypeInsn(NEW, "java/util/ArrayList");
                        code.visitInsn(DUP);
                        code.visitMethodInsn(INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false);
                        code.visitInsn(DUP);
                        code.visitVarInsn(ASTORE, LINES);
                    }
                    case "cast" -> code.visitTypeInsn(CHECKCAST, wanted.getInternalName());
                    case "level" -> code.visitMethodInsn(INVOKEVIRTUAL, MC + "world/entity/player/Player", "level",
                            "()L" + LEVEL + "Level;", false);
                    case "block" -> code.visitMethodInsn(INVOKEVIRTUAL, BLOCK + "state/BlockState", "getBlock",
                            "()L" + BLOCK + "Block;", false);
                    case "fluid" -> code.visitMethodInsn(INVOKEVIRTUAL, LEVEL + "material/FluidState", "getType",
                            "()L" + LEVEL + "material/Fluid;", false);
                    default -> throw new IllegalArgumentException(argument);
                }
            }
        }
    }

    private static void interactionResult(MethodNode code, String name, String type) {
        String result = MC + "world/InteractionResult";
        code.visitFieldInsn(GETSTATIC, result, name, "L" + result + "$" + type + ";");
    }

    private static MethodNode bridge(ClassNode owner, MethodNode old, Rule rule) {
        MethodNode code = new MethodNode(ACC_PUBLIC, rule.newName(), rule.newDesc(), null, null);
        Type[] parameters = Type.getArgumentTypes(rule.newDesc()), wanted = Type.getArgumentTypes(old.desc);
        String[] arguments = rule.arguments.isEmpty() ? new String[0] : rule.arguments.split(" ");
        code.visitCode();
        code.visitVarInsn(ALOAD, 0);
        for (int i = 0; i < arguments.length; i++) argument(code, arguments[i], parameters, wanted[i]);
        code.visitMethodInsn(INVOKEVIRTUAL, owner.name, old.name, old.desc, false);
        if (rule.arguments.contains(":lines")) {
            code.visitVarInsn(ALOAD, LINES);
            code.visitVarInsn(ALOAD, 4);
            code.visitMethodInsn(INVOKEVIRTUAL, "java/util/ArrayList", "forEach", "(Ljava/util/function/Consumer;)V",
                    false);
        }
        switch (rule.result) {
            case "void > boolean" -> code.visitInsn(ICONST_1);
            case "String > Component" -> code.visitMethodInsn(INVOKESTATIC, MC + "network/chat/Component",
                    "translatable", "(Ljava/lang/String;)L" + MC + "network/chat/MutableComponent;", true);
            case "AdAstraItemResult > InteractionResult" -> { // these methods always return "pass"
                code.visitInsn(POP);
                interactionResult(code, "PASS", "Pass");
            }
            case "AdAstraBlockResult > InteractionResult" -> {
                Label pass = new Label();
                String result = Type.getReturnType(old.desc).getInternalName();
                code.visitFieldInsn(GETSTATIC, result, "SUCCESS", "L" + result + ";");
                code.visitJumpInsn(IF_ACMPNE, pass);
                interactionResult(code, "SUCCESS", "Success");
                code.visitInsn(ARETURN);
                code.visitLabel(pass);
                code.visitFrame(F_SAME, 0, null, 0, null);
                interactionResult(code, "TRY_WITH_EMPTY_HAND", "TryEmptyHandInteraction");
            }
            default -> { }
        }
        code.visitInsn(Type.getReturnType(rule.newDesc()).getOpcode(IRETURN));
        code.visitMaxs(0, 0);
        code.visitEnd();
        return code;
    }

    /** Removes this.applyEffectsFromBlocks() from an old checkFallDamage. Minecraft calls the two the other way round. */
    private static boolean breakLoop(MethodNode old) {
        boolean changed = false;
        for (AbstractInsnNode insn : old.instructions.toArray()) {
            if (insn instanceof MethodInsnNode call && call.name.equals("applyEffectsFromBlocks") && call.desc.equals("()V")
                    && call.getPrevious() instanceof VarInsnNode self && self.getOpcode() == ALOAD && self.var == 0) {
                old.instructions.remove(self);
                old.instructions.remove(call);
                changed = true;
            }
        }
        return changed;
    }

    /** Argument: a file with lines "before.class after.class method method ...", separated by tabs. */
    public static void main(String[] args) throws Exception {
        for (String line : Files.readAllLines(Path.of(args[0]))) {
            String[] site = line.split("\t");
            ClassNode node = new ClassNode();
            new ClassReader(Files.readAllBytes(Path.of(site[0]))).accept(node, 0);
            List<MethodNode> added = new ArrayList<>();
            boolean changed = false;
            for (String name : Arrays.asList(site).subList(2, site.length)) {
                int found = 0;
                for (Rule rule : RULES) {
                    if (!rule.oldName().equals(name)) continue;
                    for (MethodNode old : node.methods) {
                        if (!rule.matches(old)) continue;
                        found++;
                        if (name.equals("checkFallDamage")) changed |= breakLoop(old);
                        MethodNode bridge = bridge(node, old, rule);
                        if (Stream.concat(node.methods.stream(), added.stream())
                                .noneMatch(m -> (m.name + m.desc).equals(bridge.name + bridge.desc))) added.add(bridge);
                    }
                }
                if (found == 0) {
                    System.err.println("MISMATCH " + node.name + ": no old " + name);
                    System.exit(2);
                }
            }
            if (added.isEmpty() && !changed) continue;
            node.methods.addAll(added);
            ClassWriter writer = new ClassWriter(ClassWriter.COMPUTE_MAXS);
            node.accept(writer);
            Files.write(Path.of(site[1]), writer.toByteArray());
        }
    }
}
"""


def find_java_bin(tool: str) -> str:
    java_home = os.environ.get("JAVA_HOME")
    if java_home:
        candidate = Path(java_home) / "bin" / (f"{tool}.exe" if os.name == "nt" else tool)
        if candidate.is_file():
            return str(candidate)
    found = shutil.which(tool)
    if not found:
        raise RuntimeError(f"Could not locate {tool} (set JAVA_HOME to a JDK 25)")
    return found


def find_asm_jars(explicit_dir: str | None) -> list[Path]:
    gradle_home = Path(os.environ.get("GRADLE_USER_HOME", str(Path.home() / ".gradle")))
    roots = [Path(d) for d in (explicit_dir, os.environ.get("ASM_LIB_DIR")) if d]
    roots.append(gradle_home / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm")
    roots.append(Path.home() / ".m2" / "repository" / "org" / "ow2" / "asm")
    for root in roots:
        # Both jars from one root and one version: mixing ASM versions fails at runtime.
        for core in sorted(root.rglob("asm-9.*.jar"), reverse=True):
            tree = next(iter(root.rglob(core.name.replace("asm-", "asm-tree-", 1))), None)
            if tree:
                return [core, tree]
    raise RuntimeError("Could not locate asm-9.*.jar with its asm-tree jar; set --asm-dir or ASM_LIB_DIR")


def rewrite_jar(jar_path: Path, replacements: dict[str, bytes]) -> None:
    """Replace the given entries and keep every other entry's data, order, date and compression."""
    fd, tmp_name = tempfile.mkstemp(prefix=jar_path.name + ".", suffix=".tmp", dir=jar_path.parent)
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        with zipfile.ZipFile(jar_path) as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            for info in zin.infolist():
                data = replacements.get(info.filename)
                out = zipfile.ZipInfo(info.filename, info.date_time if data is None else FIXED_ZIP_TIME)
                out.compress_type = info.compress_type
                out.external_attr = info.external_attr
                out.create_system = info.create_system
                zout.writestr(out, zin.read(info) if data is None else data)
        with zipfile.ZipFile(tmp_path) as check:
            bad = check.testzip()
            if bad is not None:
                raise RuntimeError(f"Corrupt ZIP entry after rewrite: {bad}")
        os.replace(tmp_path, jar_path)
    finally:
        tmp_path.unlink(missing_ok=True)


def run(jar_path: Path, check_only: bool, asm_dir: str | None) -> int:
    with zipfile.ZipFile(jar_path) as jar:
        names = set(jar.namelist())
        classes = {name: jar.read(name + ".class") for name in SITES if name + ".class" in names}
    if not classes:
        print(f"MISMATCH {jar_path.name}: none of the classes to patch", file=sys.stderr)
        return 2
    asm = os.pathsep.join(str(p) for p in find_asm_jars(asm_dir))
    with tempfile.TemporaryDirectory(prefix="patch_dead_overrides_") as tmp_name:
        tmp = Path(tmp_name)
        source = tmp / "PatchDeadOverrides.java"
        source.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8", newline="\n")
        if subprocess.run([find_java_bin("javac"), "-cp", asm, "-d", str(tmp), str(source)]).returncode != 0:
            return 1
        lines, results = [], {}
        for number, (name, data) in enumerate(classes.items()):
            before, results[name] = tmp / f"{number}-before.class", tmp / f"{number}-after.class"
            before.write_bytes(data)
            lines.append("\t".join([str(before), str(results[name]), *SITES[name]]))
        sites = tmp / "sites.txt"
        sites.write_text("\n".join(lines), encoding="utf-8")
        code = subprocess.run([find_java_bin("java"), "-cp", os.pathsep.join((asm, str(tmp))), "PatchDeadOverrides",
                               str(sites)]).returncode
        if code != 0:
            return code
        patched = {name: path.read_bytes() for name, path in results.items() if path.is_file()}
    state = "ALREADY_PATCHED" if not patched else "UNPATCHED" if check_only else "PATCHED"
    print(f"{state} {jar_path.name}: {len(patched) or len(classes)} classes")
    if patched and not check_only:
        rewrite_jar(jar_path, {name + ".class": data for name, data in patched.items()})
    return 1 if patched and check_only else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Connect methods of ported mods that Minecraft no longer calls.")
    parser.add_argument("--jar", required=True, action="append", type=Path, help="Path to a mod jar, can be repeated")
    parser.add_argument("--check", action="store_true", help="Only report: 0=patched, 1=unpatched, 2=mismatch")
    parser.add_argument("--asm-dir", help="Directory with the OW2 ASM 9.x jars (asm and asm-tree)")
    args = parser.parse_args(argv)
    status = 0
    for jar_path in args.jar:
        if not jar_path.is_file():
            print(f"ERROR: JAR not found: {jar_path}", file=sys.stderr)
            return 1
        status = max(status, run(jar_path, args.check, args.asm_dir))
    return status


if __name__ == "__main__":
    raise SystemExit(main())
