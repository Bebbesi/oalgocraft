#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for Wave 4 Slice 20 (MC 26.4):
  - Occultism-Suite-26.4.jar
  - Malum-Suite-26.4.jar
  - Mystical-Suite-26.4.jar
  - Cucumber-Suite-26.4.jar

Fixes (20 classes):
  Occultism-Suite-26.4.jar (10 classes):
    1. GoldenSacrificialBowlBlockEntity:
       - Override onChunkUnloaded() to unregister rightClickItemListener and
         livingDeathEventListener from NeoForge.EVENT_BUS (fixes BE/chunk/level leak).
       - Guard this.level == player.level() / entity.level() in onPlayerRightClickItem
         and onLivingDeath (fixes cross-dimension ritual satisfaction).
       - Guard null getCurrentRitualRecipe() in restoreRemainingAdditionalIngredients().
       - Guard s.length() < 2 before substring(1, s.length() - 1) in activate() & startRitual().
       - Guard ModonomiconAPI.getMultiblock() returning null in helpWithPentacle() & helpWithRitual()
         and initDiffSize == 0 division in helpWithRitual().
    2. StorageControllerBlockEntity:
       - Guard this.level == null before registryAccess() in saveAdditional(),
         applyImplicitComponents(), and collectImplicitComponents().
       - Guard this.level.isLoaded(pos) in lambda$findValidStabilizers$0() to stop
         synchronous neighbor-chunk loading during tick 1.
    3. StorageRemoteContainer:
       - Cap loop at Math.min(nbtTagList.size(), 9) in getCraftingMatrixFromItemStack().
       - Replace 4x `!= ItemStack.EMPTY` with `!stack.isEmpty()`.
    4. MessageSetRecipe:
       - Return early if this.nbt == null in onServerReceived().
       - Use ItemStack.OPTIONAL_CODEC with player.registryAccess().createSerializationContext(NbtOps.INSTANCE)
         instead of raw ItemStack.CODEC + NbtOps.INSTANCE so registry-backed components survive transfer.
    5. StorageControllerRecipeTransferHandler:
       - Guard slotViews index bounds in recipeToNbt().
       - Encode with Minecraft.getInstance().level.registryAccess().createSerializationContext(NbtOps.INSTANCE)
         (falling back to NbtOps.INSTANCE if level is null) and .result() instead of .getOrThrow()
         so JEI '+' transfer of items with registry-backed components does not crash the client.
    6. MessageUpdateStorageSettings:
       - Replace `remote != ItemStack.EMPTY` with `!remote.isEmpty()`.
       - Guard getStorageController() != null and getStableWormhole() != null before setters.
    7. CthulhuFamiliarEntity:
       - Replace `this.lightPos != this.blockPosition()` with `!Objects.equals(...)` so a stationary
         Cthulhu familiar does not delete/re-place LIGHTED_AIR every 10 ticks.
    8. SummonRitual:
       - Replace `result != ItemStack.EMPTY` with `!result.isEmpty()` in finish().
    9. DrikwingRenderer$TotemLayer:
       - Replace `totem == ItemStack.EMPTY` with `totem.isEmpty()` in submit().
   10. UndergroundGroveDecorator:
       - Guard setBlock/getBlockState calls in finalFloorPass(), finalCeilingPass(), and
         finalWallPass() with `!isOutsideBuildHeight(pos) && ensureCanWrite(pos)`.

  Malum-Suite-26.4.jar (4 classes):
   11. SpiritAltarBlockEntity:
       - Default "speed" to 1.0F (not 0.0F) and clamp non-positive/non-finite speed to 1.0F in
         loadAdditional() and serverTick(), preventing `20.0F / 0.0F -> Integer.MAX_VALUE` freeze.
       - Return early in recalculateRecipes(Level) when level == null.
   12. VoidConduitBlockEntity:
       - Skip empty ItemStacks in acceptItems() and saveAdditional() (write actual non-empty count)
         so ItemStack.CODEC cannot crash chunk saving.
       - Only call updateAndNotifyState() in acceptItems() when at least one item was accepted.
   13. RunicWorkbenchBlockEntity:
       - Guard !primary.isEmpty() && !secondary.isEmpty() before ItemStack.CODEC store in saveAdditional().
   14. ActiveBlightWorldEvent:
       - Use .orElse(null) instead of .orElseThrow() in readAdditionalSaveData().
       - Guard this.position != null in addAdditionalSaveData() and end safely if null or
         non-ServerLevel in tick().

  Mystical-Suite-26.4.jar (4 classes):
   15. InfusionAltarTileEntity:
       - Clear stale slots in updateRecipeInventory() and cap pedestal count at 8; guard pedestal
         index bounds in tick(); guard `this.level instanceof ServerLevel` in getActiveRecipe().
   16. AwakeningAltarTileEntity:
       - Clear stale slots 1..8 and cap pedestals/vessels at 4 each in updateRecipeInventory();
         guard list bounds in tick(); guard `this.level instanceof ServerLevel` in getActiveRecipe().
   17. HarvesterTileEntity:
       - Read "fuel_item_value" (falling back to legacy "fuel_left_value") in loadAdditional()
         to match saveAdditional().
       - Guard level.isLoaded(nextPos) before level.getBlockState(nextPos) in tick().
   18. SouliumSpawnerTileEntity:
       - Guard displayEntities.length == 0 in getDisplayEntity() (prevents / by zero).
       - Guard totalWeight <= 0 in reloadDisplayEntities().

  Cucumber-Suite-26.4.jar (2 classes):
   19. TableRecipeStorage:
       - Fix off-by-one `selected <= recipes.length` -> `selected < recipes.length` in getSelectedRecipe().
   20. AutoTableTileEntity:
       - Fix saveRecipe(int) querying ModRecipeTypes.FLUX_CRAFTER instead of ModRecipeTypes.TABLE.
       - Guard getSelectedRecipe() == null in tryInsertItemIntoGrid().

Uses ClassReader.EXPAND_FRAMES, ClassWriter.COMPUTE_MAXS (never COMPUTE_FRAMES),
explicit F_NEW frames, CheckClassAdapter, and BasicVerifier.
"""

from __future__ import annotations

import argparse
import io
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import find_asm_jars, find_java_tool, rewrite_jar_atomic, sha256_file, verify_zip_integrity

DEFAULT_OCC = Path(r"C:\oalgocraft\_build\merged-suites-v5\Occultism-Suite-26.4.jar")
DEFAULT_MAL = Path(r"C:\oalgocraft\_build\merged-suites-v5\Malum-Suite-26.4.jar")
DEFAULT_MYS = Path(r"C:\oalgocraft\_release_staging\v1.0.15\mods\Mystical-Suite-26.4.jar")
DEFAULT_CUC = Path(r"C:\oalgocraft\_build\merged-suites-v4\Cucumber-Suite-26.4.jar")

OCC_CLASSES = (
    "com/klikli_dev/occultism/common/blockentity/GoldenSacrificialBowlBlockEntity.class",
    "com/klikli_dev/occultism/common/blockentity/StorageControllerBlockEntity.class",
    "com/klikli_dev/occultism/common/container/storage/StorageRemoteContainer.class",
    "com/klikli_dev/occultism/network/messages/MessageSetRecipe.class",
    "com/klikli_dev/occultism/integration/jei/impl/StorageControllerRecipeTransferHandler.class",
    "com/klikli_dev/occultism/network/messages/MessageUpdateStorageSettings.class",
    "com/klikli_dev/occultism/common/entity/familiar/CthulhuFamiliarEntity.class",
    "com/klikli_dev/occultism/common/ritual/SummonRitual.class",
    "com/klikli_dev/occultism/client/render/entity/DrikwingRenderer$TotemLayer.class",
    "com/klikli_dev/occultism/common/level/cave/UndergroundGroveDecorator.class",
)

MAL_CLASSES = (
    "com/sammy/malum/common/block/curiosities/spirit_altar/SpiritAltarBlockEntity.class",
    "com/sammy/malum/common/block/curiosities/weeping_well/VoidConduitBlockEntity.class",
    "com/sammy/malum/common/block/curiosities/runic_workbench/RunicWorkbenchBlockEntity.class",
    "com/sammy/malum/common/worldevent/ActiveBlightWorldEvent.class",
)

MYS_CLASSES = (
    "com/blakebr0/mysticalagriculture/tileentity/InfusionAltarTileEntity.class",
    "com/blakebr0/mysticalagriculture/tileentity/AwakeningAltarTileEntity.class",
    "com/blakebr0/mysticalagriculture/tileentity/HarvesterTileEntity.class",
    "com/blakebr0/mysticalagriculture/tileentity/SouliumSpawnerTileEntity.class",
)

CUC_CLASSES = (
    "com/blakebr0/extendedcrafting/crafting/TableRecipeStorage.class",
    "com/blakebr0/extendedcrafting/tileentity/AutoTableTileEntity.class",
)

JAVA_SOURCE = r"""
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchW4Slice20 {
    static final String OCC_BOWL = "com/klikli_dev/occultism/common/blockentity/GoldenSacrificialBowlBlockEntity";
    static final String OCC_CTRL = "com/klikli_dev/occultism/common/blockentity/StorageControllerBlockEntity";
    static final String OCC_REMOTE = "com/klikli_dev/occultism/common/container/storage/StorageRemoteContainer";
    static final String OCC_SET_RECIPE = "com/klikli_dev/occultism/network/messages/MessageSetRecipe";
    static final String OCC_JEI_XFER = "com/klikli_dev/occultism/integration/jei/impl/StorageControllerRecipeTransferHandler";
    static final String OCC_UPD_SETTINGS = "com/klikli_dev/occultism/network/messages/MessageUpdateStorageSettings";
    static final String OCC_CTHULHU = "com/klikli_dev/occultism/common/entity/familiar/CthulhuFamiliarEntity";
    static final String OCC_SUMMON = "com/klikli_dev/occultism/common/ritual/SummonRitual";
    static final String OCC_TOTEM = "com/klikli_dev/occultism/client/render/entity/DrikwingRenderer$TotemLayer";
    static final String OCC_GROVE = "com/klikli_dev/occultism/common/level/cave/UndergroundGroveDecorator";

    static final String MAL_ALTAR = "com/sammy/malum/common/block/curiosities/spirit_altar/SpiritAltarBlockEntity";
    static final String MAL_VOID = "com/sammy/malum/common/block/curiosities/weeping_well/VoidConduitBlockEntity";
    static final String MAL_RUNIC = "com/sammy/malum/common/block/curiosities/runic_workbench/RunicWorkbenchBlockEntity";
    static final String MAL_BLIGHT = "com/sammy/malum/common/worldevent/ActiveBlightWorldEvent";

    static final String MYS_INF = "com/blakebr0/mysticalagriculture/tileentity/InfusionAltarTileEntity";
    static final String MYS_AWK = "com/blakebr0/mysticalagriculture/tileentity/AwakeningAltarTileEntity";
    static final String MYS_HARV = "com/blakebr0/mysticalagriculture/tileentity/HarvesterTileEntity";
    static final String MYS_SPAWN = "com/blakebr0/mysticalagriculture/tileentity/SouliumSpawnerTileEntity";

    static final String CUC_STORE = "com/blakebr0/extendedcrafting/crafting/TableRecipeStorage";
    static final String CUC_AUTO = "com/blakebr0/extendedcrafting/tileentity/AutoTableTileEntity";

    static final String ITEM_STACK = "net/minecraft/world/item/ItemStack";
    static final String ITEM_RESOURCE = "net/neoforged/neoforge/transfer/item/ItemResource";
    static final String LEVEL = "net/minecraft/world/level/Level";
    static final String SERVER_LEVEL = "net/minecraft/server/level/ServerLevel";
    static final String BLOCK_POS = "net/minecraft/core/BlockPos";
    static final String WGL = "net/minecraft/world/level/WorldGenLevel";
    static final String NBT_OPS = "net/minecraft/nbt/NbtOps";

    static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) if (m.name.equals(name) && m.desc.equals(desc)) return true;
        return false;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) if (m.name.equals(name) && m.desc.equals(desc)) return m;
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        if (n == null) return null;
        n = n.getNext();
        while (n instanceof LineNumberNode || n instanceof LabelNode || n instanceof FrameNode) n = n.getNext();
        return n;
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        if (n == null) return null;
        n = n.getPrevious();
        while (n instanceof LineNumberNode || n instanceof LabelNode || n instanceof FrameNode) n = n.getPrevious();
        return n;
    }

    static FrameNode fNew(Object[] locals, Object[] stack) {
        return new FrameNode(Opcodes.F_NEW, locals.length, locals, stack.length, stack);
    }

    static ClassNode parse(byte[] data) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    static byte[] emitVerified(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        ClassNode vcn = new ClassNode();
        new ClassReader(out).accept(new CheckClassAdapter(vcn, false), ClassReader.EXPAND_FRAMES);
        for (MethodNode mn : vcn.methods) {
            if ((mn.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            try {
                new Analyzer<>(new BasicVerifier()).analyze(vcn.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed on " + vcn.name + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
        return out;
    }

    static int replaceEmptyCmp(MethodNode mn) {
        int hits = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(), next; n != null; n = next) {
            next = n.getNext();
            if (n instanceof FieldInsnNode fi
                    && fi.getOpcode() == Opcodes.GETSTATIC
                    && fi.owner.equals(ITEM_STACK)
                    && fi.name.equals("EMPTY")
                    && fi.desc.equals("L" + ITEM_STACK + ";")) {
                AbstractInsnNode jmp = nextReal(fi);
                if (jmp instanceof JumpInsnNode ji && (ji.getOpcode() == Opcodes.IF_ACMPNE || ji.getOpcode() == Opcodes.IF_ACMPEQ)) {
                    int newOp = ji.getOpcode() == Opcodes.IF_ACMPNE ? Opcodes.IFEQ : Opcodes.IFNE;
                    mn.instructions.insertBefore(fi, new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
                    mn.instructions.remove(fi);
                    ji.setOpcode(newOp);
                    hits++;
                }
            }
        }
        return hits;
    }

    // 1. Occultism GoldenSacrificialBowlBlockEntity
    static byte[] patchGoldenBowl(byte[] data, boolean checkOnly) {
        ClassNode cn = parse(data);
        boolean patched = hasMethod(cn, "onChunkUnloaded", "()V")
            && hasMethod(cn, "oalgo$safeStripBrackets", "(Ljava/lang/String;)Ljava/lang/String;");
        if (checkOnly) return patched ? null : new byte[0];
        if (patched) return null;

        // Helper: private static String oalgo$safeStripBrackets(String s)
        if (!hasMethod(cn, "oalgo$safeStripBrackets", "(Ljava/lang/String;)Ljava/lang/String;")) {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$safeStripBrackets", "(Ljava/lang/String;)Ljava/lang/String;", null, null);
            InsnList il = h.instructions;
            LabelNode retSelf = new LabelNode();
            LabelNode strip = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNULL, retSelf));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "length", "()I", false));
            il.add(new InsnNode(Opcodes.ICONST_2));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, strip));
            il.add(retSelf);
            il.add(fNew(new Object[]{"java/lang/String"}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(strip);
            il.add(fNew(new Object[]{"java/lang/String"}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "length", "()I", false));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.ISUB));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "substring", "(II)Ljava/lang/String;", false));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(h);
        }

        // Helper: private static Multiblock oalgo$getMultiblockSafe(Object api, Identifier id) -> no, keep Objects::nonNull inline via helper method on stream!
        // Helper: private static boolean oalgo$isNonNull(Object o) { return o != null; }
        if (!hasMethod(cn, "oalgo$sameLevel", "(L" + LEVEL + ";L" + LEVEL + ";)Z")) {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$sameLevel", "(L" + LEVEL + ";L" + LEVEL + ";)Z", null, null);
            LabelNode retFalse = new LabelNode();
            InsnList il = h.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNULL, retFalse));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, retFalse));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(retFalse);
            il.add(fNew(new Object[]{LEVEL, LEVEL}, new Object[]{}));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(h);
        }

        // 1a. Add onChunkUnloaded() override
        if (!hasMethod(cn, "onChunkUnloaded", "()V")) {
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC, "onChunkUnloaded", "()V", null, null);
            InsnList il = m.instructions;
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/neoforged/neoforge/common/NeoForge", "EVENT_BUS", "Lnet/neoforged/bus/api/IEventBus;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, OCC_BOWL, "rightClickItemListener", "Ljava/util/function/Consumer;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/neoforged/bus/api/IEventBus", "unregister", "(Ljava/lang/Object;)V", true));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/neoforged/neoforge/common/NeoForge", "EVENT_BUS", "Lnet/neoforged/bus/api/IEventBus;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, OCC_BOWL, "livingDeathEventListener", "Ljava/util/function/Consumer;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/neoforged/bus/api/IEventBus", "unregister", "(Ljava/lang/Object;)V", true));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "com/klikli_dev/occultism/common/blockentity/SacrificialBowlBlockEntity", "onChunkUnloaded", "()V", false));
            il.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(m);
        }

        // 1b. Dimension guard in onPlayerRightClickItem & onLivingDeath
        for (String[] spec : new String[][]{
            {"onPlayerRightClickItem", "(Lnet/neoforged/neoforge/event/entity/player/PlayerInteractEvent$RightClickItem;)V", "getEntity", "()Lnet/minecraft/world/entity/player/Player;", "net/minecraft/world/entity/player/Player"},
            {"onLivingDeath", "(Lnet/neoforged/neoforge/event/entity/living/LivingDeathEvent;)V", "getEntity", "()Lnet/minecraft/world/entity/LivingEntity;", "net/minecraft/world/entity/LivingEntity"}
        }) {
            MethodNode mn = findMethod(cn, spec[0], spec[1]);
            LabelNode cont = new LabelNode();
            InsnList guard = new InsnList();
            guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
            guard.add(new FieldInsnNode(Opcodes.GETFIELD, OCC_BOWL, "level", "L" + LEVEL + ";"));
            guard.add(new VarInsnNode(Opcodes.ALOAD, 1));
            guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, spec[1].substring(2, spec[1].length() - 3), spec[2], spec[3], false));
            guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, spec[4], "level", "()L" + LEVEL + ";", false));
            guard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OCC_BOWL, "oalgo$sameLevel", "(L" + LEVEL + ";L" + LEVEL + ";)Z", false));
            guard.add(new JumpInsnNode(Opcodes.IFNE, cont));
            guard.add(new InsnNode(Opcodes.RETURN));
            guard.add(cont);
            guard.add(fNew(new Object[]{OCC_BOWL, spec[1].substring(2, spec[1].length() - 3)}, new Object[]{}));
            mn.instructions.insert(guard);
        }

        // 1c. Null-recipe guard in restoreRemainingAdditionalIngredients
        {
            MethodNode mn = findMethod(cn, "restoreRemainingAdditionalIngredients", "()V");
            LabelNode cont = new LabelNode();
            InsnList guard = new InsnList();
            guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
            guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OCC_BOWL, "getCurrentRitualRecipe", "()Lnet/minecraft/world/item/crafting/RecipeHolder;", false));
            guard.add(new JumpInsnNode(Opcodes.IFNONNULL, cont));
            guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
            guard.add(new InsnNode(Opcodes.ACONST_NULL));
            guard.add(new FieldInsnNode(Opcodes.PUTFIELD, OCC_BOWL, "remainingAdditionalIngredients", "Ljava/util/List;"));
            guard.add(new InsnNode(Opcodes.RETURN));
            guard.add(cont);
            guard.add(fNew(new Object[]{OCC_BOWL}, new Object[]{}));
            mn.instructions.insert(guard);
        }

        // 1d. Replace s.substring(1, s.length() - 1) in activate and startRitual with oalgo$safeStripBrackets(s)
        int subHits = 0;
        for (MethodNode mn : cn.methods) {
            if (!mn.name.equals("activate") && !mn.name.equals("startRitual")) continue;
            for (AbstractInsnNode n = mn.instructions.getFirst(), next; n != null; n = next) {
                next = n.getNext();
                if (n instanceof MethodInsnNode mi
                        && mi.owner.equals("java/lang/String")
                        && mi.name.equals("substring")
                        && mi.desc.equals("(II)Ljava/lang/String;")) {
                    // Replace: aload s, iconst_1, aload s, invokevirtual length, iconst_1, isub, invokevirtual substring
                    AbstractInsnNode isub = prevReal(mi);
                    AbstractInsnNode c1b = prevReal(isub);
                    AbstractInsnNode len = prevReal(c1b);
                    AbstractInsnNode ldSb = prevReal(len);
                    AbstractInsnNode c1a = prevReal(ldSb);
                    if (isub != null && isub.getOpcode() == Opcodes.ISUB
                            && c1b != null && c1b.getOpcode() == Opcodes.ICONST_1
                            && len instanceof MethodInsnNode lm && lm.name.equals("length")
                            && c1a != null && c1a.getOpcode() == Opcodes.ICONST_1) {
                        mn.instructions.remove(c1a);
                        mn.instructions.remove(ldSb);
                        mn.instructions.remove(len);
                        mn.instructions.remove(c1b);
                        mn.instructions.remove(isub);
                        mn.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, OCC_BOWL, "oalgo$safeStripBrackets", "(Ljava/lang/String;)Ljava/lang/String;", false));
                        subHits++;
                    }
                }
            }
        }
        if (subHits != 2) throw new IllegalStateException("Expected 2 substring(1, len-1) sites in GoldenSacrificialBowlBlockEntity, found " + subHits);

        // 1e. helpWithPentacle: skip null multiblocks in loop; helpWithRitual: filter null in lambda + guard initDiffSize == 0
        {
            MethodNode mn = findMethod(cn, "helpWithPentacle", "(L" + LEVEL + ";L" + BLOCK_POS + ";Lnet/minecraft/world/entity/player/Player;)Z");
            int hits = 0;
            for (AbstractInsnNode n = mn.instructions.getFirst(), next; n != null; n = next) {
                next = n.getNext();
                if (n instanceof MethodInsnNode mi && mi.owner.equals(OCC_BOWL) && mi.name.equals("getDifference")) {
                    // Right before calling getDifference(pentacle, level, pos), insert if (pentacle == null) continue;
                    // Look back to ALOAD pentacle; check local var index of pentacle
                    AbstractInsnNode pPos = prevReal(mi);
                    AbstractInsnNode pLvl = prevReal(pPos);
                    AbstractInsnNode pMb = prevReal(pLvl);
                    if (pMb instanceof VarInsnNode vMb && vMb.getOpcode() == Opcodes.ALOAD) {
                        // Also add Objects.nonNull filter right after map(ModonomiconAPI::getMultiblock) on Stream instead (cleaner, no frame issues!)
                    }
                    hits++;
                }
            }
            // Cleaner: filter Objects::nonNull right after the Stream.map(getMultiblock) call in both helpWithPentacle & helpWithRitual!
            int fHits = 0;
            for (String mName : new String[]{"helpWithPentacle", "helpWithRitual"}) {
                MethodNode m = mName.equals("helpWithPentacle") ? mn : findMethod(cn, "helpWithRitual", "(L" + LEVEL + ";L" + BLOCK_POS + ";Lnet/minecraft/server/level/ServerPlayer;L" + ITEM_STACK + ";)Z");
                for (AbstractInsnNode n = m.instructions.getFirst(), next; n != null; n = next) {
                    next = n.getNext();
                    if (n instanceof InvokeDynamicInsnNode idy && idy.bsmArgs != null) {
                        boolean isGetMb = false;
                        for (Object ba : idy.bsmArgs) {
                            if (ba instanceof Handle h && h.getName().equals("getMultiblock")) { isGetMb = true; break; }
                        }
                        if (isGetMb) {
                            AbstractInsnNode mapCall = nextReal(idy);
                            if (mapCall instanceof MethodInsnNode mc && mc.owner.equals("java/util/stream/Stream") && mc.name.equals("map")) {
                                InsnList filter = new InsnList();
                                filter.add(new InvokeDynamicInsnNode(
                                    "test",
                                    "()Ljava/util/function/Predicate;",
                                    new Handle(Opcodes.H_INVOKESTATIC, "java/lang/invoke/LambdaMetafactory", "metafactory",
                                        "(Ljava/lang/invoke/MethodHandles$Lookup;Ljava/lang/String;Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodHandle;Ljava/lang/invoke/MethodType;)Ljava/lang/invoke/CallSite;", false),
                                    Type.getType("(Ljava/lang/Object;)Z"),
                                    new Handle(Opcodes.H_INVOKESTATIC, "java/util/Objects", "nonNull", "(Ljava/lang/Object;)Z", false),
                                    Type.getType("(Ljava/lang/Object;)Z")
                                ));
                                filter.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/stream/Stream", "filter", "(Ljava/util/function/Predicate;)Ljava/util/stream/Stream;", true));
                                m.instructions.insert(mapCall, filter);
                                fHits++;
                            }
                        }
                    }
                }
            }
            if (fHits != 2) throw new IllegalStateException("Expected 2 getMultiblock streams in GoldenSacrificialBowlBlockEntity, found " + fHits);

            // Guard initDiffSize == 0 in helpWithRitual: add helper oalgo$safeRatio(int, int)F
            if (!hasMethod(cn, "oalgo$safeRatio", "(II)F")) {
                MethodNode hr = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$safeRatio", "(II)F", null, null);
                LabelNode ok = new LabelNode();
                InsnList il = hr.instructions;
                il.add(new VarInsnNode(Opcodes.ILOAD, 1));
                il.add(new JumpInsnNode(Opcodes.IFGT, ok));
                il.add(new InsnNode(Opcodes.FCONST_0));
                il.add(new InsnNode(Opcodes.FRETURN));
                il.add(ok);
                il.add(fNew(new Object[]{Opcodes.INTEGER, Opcodes.INTEGER}, new Object[]{}));
                il.add(new VarInsnNode(Opcodes.ILOAD, 0));
                il.add(new InsnNode(Opcodes.I2F));
                il.add(new VarInsnNode(Opcodes.ILOAD, 1));
                il.add(new InsnNode(Opcodes.I2F));
                il.add(new InsnNode(Opcodes.FDIV));
                il.add(new InsnNode(Opcodes.FRETURN));
                cn.methods.add(hr);
            }
            MethodNode hwr = findMethod(cn, "helpWithRitual", "(L" + LEVEL + ";L" + BLOCK_POS + ";Lnet/minecraft/server/level/ServerPlayer;L" + ITEM_STACK + ";)Z");
            int divHits = 0;
            for (AbstractInsnNode n = hwr.instructions.getFirst(), next; n != null; n = next) {
                next = n.getNext();
                if (n.getOpcode() == Opcodes.FDIV) {
                    AbstractInsnNode i2f2 = prevReal(n);
                    AbstractInsnNode ld2 = prevReal(i2f2);
                    AbstractInsnNode i2f1 = prevReal(ld2);
                    if (i2f2 != null && i2f2.getOpcode() == Opcodes.I2F && i2f1 != null && i2f1.getOpcode() == Opcodes.I2F) {
                        hwr.instructions.remove(i2f1);
                        hwr.instructions.remove(i2f2);
                        hwr.instructions.set(n, new MethodInsnNode(Opcodes.INVOKESTATIC, OCC_BOWL, "oalgo$safeRatio", "(II)F", false));
                        divHits++;
                    }
                }
            }
            if (divHits != 2) throw new IllegalStateException("Expected 2 FDIV ratio sites in helpWithRitual, found " + divHits);
        }

        return emitVerified(cn);
    }

    // 2. Occultism StorageControllerBlockEntity
    static byte[] patchStorageController(byte[] data, boolean checkOnly) {
        ClassNode cn = parse(data);
        boolean patched = hasMethod(cn, "oalgo$hasLevel", "(L" + LEVEL + ";)Z");
        if (checkOnly) return patched ? null : new byte[0];
        if (patched) return null;

        MethodNode hl = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$hasLevel", "(L" + LEVEL + ";)Z", null, null);
        LabelNode fl = new LabelNode();
        hl.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hl.instructions.add(new JumpInsnNode(Opcodes.IFNULL, fl));
        hl.instructions.add(new InsnNode(Opcodes.ICONST_1));
        hl.instructions.add(new InsnNode(Opcodes.IRETURN));
        hl.instructions.add(fl);
        hl.instructions.add(fNew(new Object[]{LEVEL}, new Object[]{}));
        hl.instructions.add(new InsnNode(Opcodes.ICONST_0));
        hl.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(hl);

        // Guard saveAdditional(ValueOutput): super.saveAdditional first, then if (this.level != null) store items
        {
            MethodNode mn = findMethod(cn, "saveAdditional", "(Lnet/minecraft/world/level/storage/ValueOutput;)V");
            AbstractInsnNode sup = null;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESPECIAL && mi.name.equals("saveAdditional")) {
                    sup = n; break;
                }
            }
            if (sup == null) throw new IllegalStateException("Missing super.saveAdditional");
            LabelNode cont = new LabelNode();
            InsnList g = new InsnList();
            g.add(new VarInsnNode(Opcodes.ALOAD, 0));
            g.add(new FieldInsnNode(Opcodes.GETFIELD, OCC_CTRL, "level", "L" + LEVEL + ";"));
            g.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OCC_CTRL, "oalgo$hasLevel", "(L" + LEVEL + ";)Z", false));
            g.add(new JumpInsnNode(Opcodes.IFNE, cont));
            g.add(new InsnNode(Opcodes.RETURN));
            g.add(cont);
            g.add(fNew(new Object[]{OCC_CTRL, "net/minecraft/world/level/storage/ValueOutput"}, new Object[]{}));
            mn.instructions.insert(sup, g);
        }

        // Guard collectImplicitComponents(Builder) after super call
        {
            MethodNode mn = findMethod(cn, "collectImplicitComponents", "(Lnet/minecraft/core/component/DataComponentMap$Builder;)V");
            AbstractInsnNode sup = null;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESPECIAL && mi.name.equals("collectImplicitComponents")) {
                    sup = n; break;
                }
            }
            if (sup == null) throw new IllegalStateException("Missing super.collectImplicitComponents");
            LabelNode cont = new LabelNode();
            InsnList g = new InsnList();
            g.add(new VarInsnNode(Opcodes.ALOAD, 0));
            g.add(new FieldInsnNode(Opcodes.GETFIELD, OCC_CTRL, "level", "L" + LEVEL + ";"));
            g.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OCC_CTRL, "oalgo$hasLevel", "(L" + LEVEL + ";)Z", false));
            g.add(new JumpInsnNode(Opcodes.IFNE, cont));
            g.add(new InsnNode(Opcodes.RETURN));
            g.add(cont);
            g.add(fNew(new Object[]{OCC_CTRL, "net/minecraft/core/component/DataComponentMap$Builder"}, new Object[]{}));
            mn.instructions.insert(sup, g);
        }

        // Guard applyImplicitComponents(DataComponentGetter): wrap the 3 registryAccess blocks cleanly by returning after SORT_TYPE if level == null
        {
            MethodNode mn = findMethod(cn, "applyImplicitComponents", "(Lnet/minecraft/core/component/DataComponentGetter;)V");
            // Find the first GETSTATIC OccultismDataComponents.CRAFTING_MATRIX
            FieldInsnNode anchor = null;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FieldInsnNode fi && fi.name.equals("CRAFTING_MATRIX")) { anchor = fi; break; }
            }
            if (anchor == null) throw new IllegalStateException("Missing CRAFTING_MATRIX in applyImplicitComponents");
            AbstractInsnNode aload1 = prevReal(anchor);
            if (!(aload1 instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 1)) {
                throw new IllegalStateException("Unexpected insn before CRAFTING_MATRIX");
            }
            LabelNode cont = new LabelNode();
            InsnList g = new InsnList();
            g.add(new VarInsnNode(Opcodes.ALOAD, 0));
            g.add(new FieldInsnNode(Opcodes.GETFIELD, OCC_CTRL, "level", "L" + LEVEL + ";"));
            g.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OCC_CTRL, "oalgo$hasLevel", "(L" + LEVEL + ";)Z", false));
            g.add(new JumpInsnNode(Opcodes.IFNE, cont));
            g.add(new InsnNode(Opcodes.RETURN));
            g.add(cont);
            g.add(fNew(new Object[]{OCC_CTRL, "net/minecraft/core/component/DataComponentGetter"}, new Object[]{}));
            mn.instructions.insertBefore(aload1, g);
        }

        // Guard lambda$findValidStabilizers$0 with this.level != null && this.level.isLoaded(pos)
        {
            MethodNode mn = findMethod(cn, "lambda$findValidStabilizers$0", "(L" + BLOCK_POS + ";)Z");
            LabelNode cont = new LabelNode();
            InsnList g = new InsnList();
            g.add(new VarInsnNode(Opcodes.ALOAD, 0));
            g.add(new FieldInsnNode(Opcodes.GETFIELD, OCC_CTRL, "level", "L" + LEVEL + ";"));
            g.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OCC_CTRL, "oalgo$hasLevel", "(L" + LEVEL + ";)Z", false));
            g.add(new JumpInsnNode(Opcodes.IFEQ, cont));
            g.add(new VarInsnNode(Opcodes.ALOAD, 0));
            g.add(new FieldInsnNode(Opcodes.GETFIELD, OCC_CTRL, "level", "L" + LEVEL + ";"));
            g.add(new VarInsnNode(Opcodes.ALOAD, 1));
            g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isLoaded", "(L" + BLOCK_POS + ";)Z", false));
            LabelNode ok = new LabelNode();
            g.add(new JumpInsnNode(Opcodes.IFNE, ok));
            g.add(cont);
            g.add(fNew(new Object[]{OCC_CTRL, BLOCK_POS}, new Object[]{}));
            g.add(new InsnNode(Opcodes.ICONST_0));
            g.add(new InsnNode(Opcodes.IRETURN));
            g.add(ok);
            g.add(fNew(new Object[]{OCC_CTRL, BLOCK_POS}, new Object[]{}));
            mn.instructions.insert(g);
        }

        return emitVerified(cn);
    }

    // 3. Occultism StorageRemoteContainer
    static byte[] patchStorageRemoteContainer(byte[] data, boolean checkOnly) {
        ClassNode cn = parse(data);
        int emptyHits = 0;
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FieldInsnNode fi && fi.owner.equals(ITEM_STACK) && fi.name.equals("EMPTY")) {
                    AbstractInsnNode jmp = nextReal(fi);
                    if (jmp instanceof JumpInsnNode ji && (ji.getOpcode() == Opcodes.IF_ACMPNE || ji.getOpcode() == Opcodes.IF_ACMPEQ)) emptyHits++;
                }
            }
        }
        boolean hasCap = hasMethod(cn, "oalgo$cap9", "(I)I");
        if (checkOnly) return (emptyHits > 0 || !hasCap) ? new byte[0] : null;
        if (emptyHits == 0 && hasCap) return null;

        int replaced = 0;
        for (MethodNode mn : cn.methods) replaced += replaceEmptyCmp(mn);
        if (emptyHits > 0 && replaced != emptyHits) throw new IllegalStateException("Expected " + emptyHits + " empty cmps in StorageRemoteContainer, got " + replaced);

        if (!hasCap) {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$cap9", "(I)I", null, null);
            h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 0));
            h.instructions.add(new IntInsnNode(Opcodes.BIPUSH, 9));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
            h.instructions.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(h);

            MethodNode mn = findMethod(cn, "getCraftingMatrixFromItemStack", "(L" + ITEM_STACK + ";)Ljava/util/List;");
            int capHits = 0;
            for (AbstractInsnNode n = mn.instructions.getFirst(), next; n != null; n = next) {
                next = n.getNext();
                if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/nbt/ListTag") && mi.name.equals("size") && mi.desc.equals("()I")) {
                    mn.instructions.insert(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, OCC_REMOTE, "oalgo$cap9", "(I)I", false));
                    capHits++;
                }
            }
            if (capHits != 1) throw new IllegalStateException("Expected 1 ListTag.size() in getCraftingMatrixFromItemStack, got " + capHits);
        }
        return emitVerified(cn);
    }

    // 4. Occultism MessageSetRecipe
    static byte[] patchMessageSetRecipe(byte[] data, boolean checkOnly) {
        ClassNode cn = parse(data);
        boolean patched = hasMethod(cn, "oalgo$parseStack", "(Lnet/minecraft/server/level/ServerPlayer;Lnet/minecraft/nbt/CompoundTag;)L" + ITEM_STACK + ";");
        if (checkOnly) return patched ? null : new byte[0];
        if (patched) return null;

        // private static ItemStack oalgo$parseStack(ServerPlayer player, CompoundTag tag) {
        //     return ItemStack.OPTIONAL_CODEC.parse(player.registryAccess().createSerializationContext(NbtOps.INSTANCE), tag)
        //         .result().orElse(ItemStack.EMPTY);
        // }
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$parseStack", "(Lnet/minecraft/server/level/ServerPlayer;Lnet/minecraft/nbt/CompoundTag;)L" + ITEM_STACK + ";", null, null);
        InsnList hi = h.instructions;
        hi.add(new FieldInsnNode(Opcodes.GETSTATIC, ITEM_STACK, "OPTIONAL_CODEC", "Lcom/mojang/serialization/Codec;"));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerPlayer", "registryAccess", "()Lnet/minecraft/core/RegistryAccess;", false));
        hi.add(new FieldInsnNode(Opcodes.GETSTATIC, NBT_OPS, "INSTANCE", "L" + NBT_OPS + ";"));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/HolderLookup$Provider", "createSerializationContext", "(Lcom/mojang/serialization/DynamicOps;)Lnet/minecraft/resources/RegistryOps;", true));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "com/mojang/serialization/Codec", "parse", "(Lcom/mojang/serialization/DynamicOps;Ljava/lang/Object;)Lcom/mojang/serialization/DataResult;", true));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "com/mojang/serialization/DataResult", "result", "()Ljava/util/Optional;", true));
        hi.add(new FieldInsnNode(Opcodes.GETSTATIC, ITEM_STACK, "EMPTY", "L" + ITEM_STACK + ";"));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "orElse", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        hi.add(new TypeInsnNode(Opcodes.CHECKCAST, ITEM_STACK));
        hi.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(h);

        MethodNode mn = findMethod(cn, "onServerReceived", "(Lnet/minecraft/server/MinecraftServer;Lnet/minecraft/server/level/ServerPlayer;)V");
        // Guard this.nbt == null at start
        LabelNode cont = new LabelNode();
        InsnList g = new InsnList();
        g.add(new VarInsnNode(Opcodes.ALOAD, 0));
        g.add(new FieldInsnNode(Opcodes.GETFIELD, OCC_SET_RECIPE, "nbt", "Lnet/minecraft/nbt/CompoundTag;"));
        g.add(new JumpInsnNode(Opcodes.IFNONNULL, cont));
        g.add(new InsnNode(Opcodes.RETURN));
        g.add(cont);
        g.add(fNew(new Object[]{OCC_SET_RECIPE, "net/minecraft/server/MinecraftServer", "net/minecraft/server/level/ServerPlayer"}, new Object[]{}));
        mn.instructions.insert(g);

        // Replace: GETSTATIC ItemStack.CODEC, GETSTATIC NbtOps.INSTANCE, ALOAD compoundTag, parse, result, GETSTATIC EMPTY, orElse, CHECKCAST
        int hits = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(), next; n != null; n = next) {
            next = n.getNext();
            if (n instanceof FieldInsnNode fi && fi.owner.equals(ITEM_STACK) && fi.name.equals("CODEC") && fi.getOpcode() == Opcodes.GETSTATIC) {
                AbstractInsnNode ops = nextReal(fi);
                AbstractInsnNode ldTag = nextReal(ops);
                AbstractInsnNode parse = nextReal(ldTag);
                AbstractInsnNode res = nextReal(parse);
                AbstractInsnNode emp = nextReal(res);
                AbstractInsnNode orElse = nextReal(emp);
                AbstractInsnNode cast = nextReal(orElse);
                if (ops instanceof FieldInsnNode ofi && ofi.owner.equals(NBT_OPS)
                        && parse instanceof MethodInsnNode pmi && pmi.name.equals("parse")
                        && cast instanceof TypeInsnNode cti && cti.desc.equals(ITEM_STACK)) {
                    mn.instructions.insertBefore(fi, new VarInsnNode(Opcodes.ALOAD, 2));
                    mn.instructions.remove(fi);
                    mn.instructions.remove(ops);
                    mn.instructions.remove(parse);
                    mn.instructions.remove(res);
                    mn.instructions.remove(emp);
                    mn.instructions.remove(orElse);
                    mn.instructions.set(cast, new MethodInsnNode(Opcodes.INVOKESTATIC, OCC_SET_RECIPE, "oalgo$parseStack", "(Lnet/minecraft/server/level/ServerPlayer;Lnet/minecraft/nbt/CompoundTag;)L" + ITEM_STACK + ";", false));
                    hits++;
                }
            }
        }
        if (hits != 1) throw new IllegalStateException("Expected 1 ItemStack.CODEC.parse in MessageSetRecipe, found " + hits);
        return emitVerified(cn);
    }

    // 5. Occultism StorageControllerRecipeTransferHandler
    static byte[] patchJeiRecipeTransfer(byte[] data, boolean checkOnly) {
        ClassNode cn = parse(data);
        boolean patched = hasMethod(cn, "oalgo$encodeStackOrNull", "(L" + ITEM_STACK + ";)Lnet/minecraft/nbt/Tag;");
        if (checkOnly) return patched ? null : new byte[0];
        if (patched) return null;

        // private static Tag oalgo$encodeStackOrNull(ItemStack stack)
        // Uses Minecraft.getInstance().level.registryAccess().createSerializationContext(NbtOps.INSTANCE) when available, else NbtOps.INSTANCE; returns null on failure.
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$encodeStackOrNull", "(L" + ITEM_STACK + ";)Lnet/minecraft/nbt/Tag;", null, null);
        LabelNode useFallback = new LabelNode();
        LabelNode doEncode = new LabelNode();
        InsnList hi = h.instructions;
        hi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/client/Minecraft", "getInstance", "()Lnet/minecraft/client/Minecraft;", false));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 1));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new JumpInsnNode(Opcodes.IFNULL, useFallback));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/client/Minecraft", "level", "Lnet/minecraft/client/multiplayer/ClientLevel;"));
        hi.add(new JumpInsnNode(Opcodes.IFNULL, useFallback));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/client/Minecraft", "level", "Lnet/minecraft/client/multiplayer/ClientLevel;"));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/multiplayer/ClientLevel", "registryAccess", "()Lnet/minecraft/core/RegistryAccess;", false));
        hi.add(new FieldInsnNode(Opcodes.GETSTATIC, NBT_OPS, "INSTANCE", "L" + NBT_OPS + ";"));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/HolderLookup$Provider", "createSerializationContext", "(Lcom/mojang/serialization/DynamicOps;)Lnet/minecraft/resources/RegistryOps;", true));
        hi.add(new JumpInsnNode(Opcodes.GOTO, doEncode));
        hi.add(useFallback);
        hi.add(fNew(new Object[]{ITEM_STACK, "net/minecraft/client/Minecraft"}, new Object[]{}));
        hi.add(new FieldInsnNode(Opcodes.GETSTATIC, NBT_OPS, "INSTANCE", "L" + NBT_OPS + ";"));
        hi.add(doEncode);
        hi.add(fNew(new Object[]{ITEM_STACK, "net/minecraft/client/Minecraft"}, new Object[]{"com/mojang/serialization/DynamicOps"}));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 2));
        hi.add(new FieldInsnNode(Opcodes.GETSTATIC, ITEM_STACK, "OPTIONAL_CODEC", "Lcom/mojang/serialization/Codec;"));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "com/mojang/serialization/Codec", "encodeStart", "(Lcom/mojang/serialization/DynamicOps;Ljava/lang/Object;)Lcom/mojang/serialization/DataResult;", true));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "com/mojang/serialization/DataResult", "result", "()Ljava/util/Optional;", true));
        hi.add(new InsnNode(Opcodes.ACONST_NULL));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "orElse", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        hi.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/nbt/Tag"));
        hi.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(h);

        // private static void oalgo$addEncoded(ListTag list, ItemStack stack)
        MethodNode ha = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$addEncoded", "(Lnet/minecraft/nbt/ListTag;L" + ITEM_STACK + ";)Z", null, null);
        LabelNode skip = new LabelNode();
        InsnList hai = ha.instructions;
        hai.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hai.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OCC_JEI_XFER, "oalgo$encodeStackOrNull", "(L" + ITEM_STACK + ";)Lnet/minecraft/nbt/Tag;", false));
        hai.add(new VarInsnNode(Opcodes.ASTORE, 2));
        hai.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hai.add(new JumpInsnNode(Opcodes.IFNULL, skip));
        hai.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hai.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hai.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/nbt/Tag", "copy", "()Lnet/minecraft/nbt/Tag;", true));
        hai.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/nbt/ListTag", "add", "(Ljava/lang/Object;)Z", false));
        hai.add(new InsnNode(Opcodes.IRETURN));
        hai.add(skip);
        hai.add(fNew(new Object[]{"net/minecraft/nbt/ListTag", ITEM_STACK, "net/minecraft/nbt/Tag"}, new Object[]{}));
        hai.add(new InsnNode(Opcodes.ICONST_0));
        hai.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(ha);

        // private static Object oalgo$safeSlotView(List list, int idx)
        MethodNode hs = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$safeSlotView", "(Ljava/util/List;I)Ljava/lang/Object;", null, null);
        LabelNode retNull = new LabelNode();
        InsnList hsi = hs.instructions;
        hsi.add(new VarInsnNode(Opcodes.ILOAD, 1));
        hsi.add(new JumpInsnNode(Opcodes.IFLT, retNull));
        hsi.add(new VarInsnNode(Opcodes.ILOAD, 1));
        hsi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hsi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        hsi.add(new JumpInsnNode(Opcodes.IF_ICMPGE, retNull));
        hsi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hsi.add(new VarInsnNode(Opcodes.ILOAD, 1));
        hsi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        hsi.add(new InsnNode(Opcodes.ARETURN));
        hsi.add(retNull);
        hsi.add(fNew(new Object[]{"java/util/List", Opcodes.INTEGER}, new Object[]{}));
        hsi.add(new InsnNode(Opcodes.ACONST_NULL));
        hsi.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(hs);

        MethodNode mn = findMethod(cn, "recipeToNbt", "(Lnet/minecraft/world/inventory/AbstractContainerMenu;Lmezz/jei/api/gui/ingredient/IRecipeSlotsView;)Lnet/minecraft/nbt/CompoundTag;");
        int encHits = 0;
        int getHits = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(), next; n != null; n = next) {
            next = n.getNext();
            if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/List") && mi.name.equals("get") && mi.desc.equals("(I)Ljava/lang/Object;") && getHits == 0) {
                mn.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, OCC_JEI_XFER, "oalgo$safeSlotView", "(Ljava/util/List;I)Ljava/lang/Object;", false));
                getHits++;
            }
            if (n instanceof FieldInsnNode fi && fi.owner.equals(ITEM_STACK) && fi.name.equals("CODEC") && fi.getOpcode() == Opcodes.GETSTATIC) {
                AbstractInsnNode ops = nextReal(fi);
                AbstractInsnNode ldStk = nextReal(ops);
                AbstractInsnNode enc = nextReal(ldStk);
                AbstractInsnNode got = nextReal(enc);
                AbstractInsnNode cast = nextReal(got);
                AbstractInsnNode copy = nextReal(cast);
                AbstractInsnNode add = nextReal(copy);
                if (ops instanceof FieldInsnNode ofi && ofi.owner.equals(NBT_OPS)
                        && enc instanceof MethodInsnNode emi && emi.name.equals("encodeStart")
                        && got instanceof MethodInsnNode gmi && gmi.name.equals("getOrThrow")
                        && add instanceof MethodInsnNode ami && ami.owner.equals("net/minecraft/nbt/ListTag") && ami.name.equals("add")) {
                    mn.instructions.remove(fi);
                    mn.instructions.remove(ops);
                    mn.instructions.remove(enc);
                    mn.instructions.remove(got);
                    mn.instructions.remove(cast);
                    mn.instructions.remove(copy);
                    mn.instructions.set(add, new MethodInsnNode(Opcodes.INVOKESTATIC, OCC_JEI_XFER, "oalgo$addEncoded", "(Lnet/minecraft/nbt/ListTag;L" + ITEM_STACK + ";)Z", false));
                    encHits++;
                }
            }
        }
        if (encHits != 1 || getHits != 1) throw new IllegalStateException("Expected encHits=1 getHits=1 in StorageControllerRecipeTransferHandler, got " + encHits + "/" + getHits);
        return emitVerified(cn);
    }

    // 6. Occultism MessageUpdateStorageSettings
    static byte[] patchMessageUpdateStorageSettings(byte[] data, boolean checkOnly) {
        ClassNode cn = parse(data);
        MethodNode mn = findMethod(cn, "onServerReceived", "(Lnet/minecraft/server/MinecraftServer;Lnet/minecraft/server/level/ServerPlayer;)V");
        boolean hasHelper = hasMethod(cn, "oalgo$setCtrl", "(Lcom/klikli_dev/occultism/common/container/storage/StorageControllerContainer;Lcom/klikli_dev/occultism/api/common/data/SortDirection;Lcom/klikli_dev/occultism/api/common/data/SortType;)V");
        if (checkOnly) return hasHelper ? null : new byte[0];
        if (hasHelper) return null;

        int rep = replaceEmptyCmp(mn);
        if (rep != 1) throw new IllegalStateException("Expected 1 EMPTY cmp in MessageUpdateStorageSettings, got " + rep);

        // Helpers that null-check getStorageController() and getStableWormhole()
        {
            MethodNode hc = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$setCtrl", "(Lcom/klikli_dev/occultism/common/container/storage/StorageControllerContainer;Lcom/klikli_dev/occultism/api/common/data/SortDirection;Lcom/klikli_dev/occultism/api/common/data/SortType;)V", null, null);
            LabelNode end = new LabelNode();
            InsnList il = hc.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/klikli_dev/occultism/common/container/storage/StorageControllerContainer", "getStorageController", "()Lcom/klikli_dev/occultism/common/blockentity/StorageControllerBlockEntity;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IFNULL, end));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/klikli_dev/occultism/common/blockentity/StorageControllerBlockEntity", "setSortDirection", "(Lcom/klikli_dev/occultism/api/common/data/SortDirection;)V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/klikli_dev/occultism/common/blockentity/StorageControllerBlockEntity", "setSortType", "(Lcom/klikli_dev/occultism/api/common/data/SortType;)V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/klikli_dev/occultism/common/blockentity/StorageControllerBlockEntity", "markNetworkDirty", "()V", false));
            il.add(end);
            il.add(fNew(new Object[]{"com/klikli_dev/occultism/common/container/storage/StorageControllerContainer", "com/klikli_dev/occultism/api/common/data/SortDirection", "com/klikli_dev/occultism/api/common/data/SortType", "com/klikli_dev/occultism/common/blockentity/StorageControllerBlockEntity"}, new Object[]{}));
            il.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(hc);
        }
        {
            MethodNode hw = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$setWormhole", "(Lcom/klikli_dev/occultism/common/container/storage/StableWormholeContainer;Lcom/klikli_dev/occultism/api/common/data/SortDirection;Lcom/klikli_dev/occultism/api/common/data/SortType;)V", null, null);
            LabelNode end = new LabelNode();
            InsnList il = hw.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/klikli_dev/occultism/common/container/storage/StableWormholeContainer", "getStableWormhole", "()Lcom/klikli_dev/occultism/common/blockentity/StableWormholeBlockEntity;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IFNULL, end));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/klikli_dev/occultism/common/blockentity/StableWormholeBlockEntity", "setSortDirection", "(Lcom/klikli_dev/occultism/api/common/data/SortDirection;)V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/klikli_dev/occultism/common/blockentity/StableWormholeBlockEntity", "setSortType", "(Lcom/klikli_dev/occultism/api/common/data/SortType;)V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/klikli_dev/occultism/common/blockentity/StableWormholeBlockEntity", "markNetworkDirty", "()V", false));
            il.add(end);
            il.add(fNew(new Object[]{"com/klikli_dev/occultism/common/container/storage/StableWormholeContainer", "com/klikli_dev/occultism/api/common/data/SortDirection", "com/klikli_dev/occultism/api/common/data/SortType", "com/klikli_dev/occultism/common/blockentity/StableWormholeBlockEntity"}, new Object[]{}));
            il.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(hw);
        }

        // Replace the 3-call blocks inside both instanceof branches using null-safe helpers.
        // Locate getStorageController/getStableWormhole followed by setSortDirection, setSortType, markNetworkDirty.
        int cHits = 0, wHits = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(), next; n != null; n = next) {
            next = n.getNext();
            if (n instanceof MethodInsnNode mi && mi.name.equals("markNetworkDirty")) {
                if (mi.owner.equals("com/klikli_dev/occultism/common/blockentity/StorageControllerBlockEntity")) {
                    // Walk back 10-15 insns to the ASTORE after INSTANCEOF StorageControllerContainer
                    AbstractInsnNode cur = mi;
                    while (cur != null && !(cur instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.CHECKCAST && ti.desc.equals("com/klikli_dev/occultism/common/container/storage/StorageControllerContainer"))) {
                        cur = cur.getPrevious();
                    }
                    AbstractInsnNode astore = nextReal(cur);
                    if (astore instanceof VarInsnNode vs && vs.getOpcode() == Opcodes.ASTORE) {
                        AbstractInsnNode del = nextReal(astore);
                        while (del != null && del != mi) {
                            AbstractInsnNode dn = del.getNext();
                            mn.instructions.remove(del);
                            del = dn;
                        }
                        InsnList call = new InsnList();
                        call.add(new VarInsnNode(Opcodes.ALOAD, vs.var));
                        call.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        call.add(new FieldInsnNode(Opcodes.GETFIELD, OCC_UPD_SETTINGS, "sortDirection", "Lcom/klikli_dev/occultism/api/common/data/SortDirection;"));
                        call.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        call.add(new FieldInsnNode(Opcodes.GETFIELD, OCC_UPD_SETTINGS, "sortType", "Lcom/klikli_dev/occultism/api/common/data/SortType;"));
                        call.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OCC_UPD_SETTINGS, "oalgo$setCtrl", "(Lcom/klikli_dev/occultism/common/container/storage/StorageControllerContainer;Lcom/klikli_dev/occultism/api/common/data/SortDirection;Lcom/klikli_dev/occultism/api/common/data/SortType;)V", false));
                        mn.instructions.insertBefore(mi, call);
                        mn.instructions.remove(mi);
                        cHits++;
                    }
                } else if (mi.owner.equals("com/klikli_dev/occultism/common/blockentity/StableWormholeBlockEntity")) {
                    AbstractInsnNode cur = mi;
                    while (cur != null && !(cur instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.CHECKCAST && ti.desc.equals("com/klikli_dev/occultism/common/container/storage/StableWormholeContainer"))) {
                        cur = cur.getPrevious();
                    }
                    AbstractInsnNode astore = nextReal(cur);
                    if (astore instanceof VarInsnNode vs && vs.getOpcode() == Opcodes.ASTORE) {
                        AbstractInsnNode del = nextReal(astore);
                        while (del != null && del != mi) {
                            AbstractInsnNode dn = del.getNext();
                            mn.instructions.remove(del);
                            del = dn;
                        }
                        InsnList call = new InsnList();
                        call.add(new VarInsnNode(Opcodes.ALOAD, vs.var));
                        call.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        call.add(new FieldInsnNode(Opcodes.GETFIELD, OCC_UPD_SETTINGS, "sortDirection", "Lcom/klikli_dev/occultism/api/common/data/SortDirection;"));
                        call.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        call.add(new FieldInsnNode(Opcodes.GETFIELD, OCC_UPD_SETTINGS, "sortType", "Lcom/klikli_dev/occultism/api/common/data/SortType;"));
                        call.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OCC_UPD_SETTINGS, "oalgo$setWormhole", "(Lcom/klikli_dev/occultism/common/container/storage/StableWormholeContainer;Lcom/klikli_dev/occultism/api/common/data/SortDirection;Lcom/klikli_dev/occultism/api/common/data/SortType;)V", false));
                        mn.instructions.insertBefore(mi, call);
                        mn.instructions.remove(mi);
                        wHits++;
                    }
                }
            }
        }
        if (cHits != 1 || wHits != 1) throw new IllegalStateException("Expected cHits=1 wHits=1 in MessageUpdateStorageSettings, got " + cHits + "/" + wHits);
        return emitVerified(cn);
    }

    // 7. Occultism CthulhuFamiliarEntity.updateLight
    static byte[] patchCthulhu(byte[] data, boolean checkOnly) {
        ClassNode cn = parse(data);
        MethodNode mn = findMethod(cn, "updateLight", "()V");
        boolean found = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("blockPosition")) {
                AbstractInsnNode jmp = nextReal(mi);
                if (jmp instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IF_ACMPEQ) { found = true; break; }
            }
        }
        if (checkOnly) return found ? new byte[0] : null;
        if (!found) return null;

        int hits = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(), next; n != null; n = next) {
            next = n.getNext();
            if (n instanceof MethodInsnNode mi && mi.name.equals("blockPosition")) {
                AbstractInsnNode jmp = nextReal(mi);
                if (jmp instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IF_ACMPEQ) {
                    mn.instructions.insertBefore(ji, new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Objects", "equals", "(Ljava/lang/Object;Ljava/lang/Object;)Z", false));
                    ji.setOpcode(Opcodes.IFNE);
                    hits++;
                }
            }
        }
        if (hits != 1) throw new IllegalStateException("Expected 1 blockPosition ref-eq in CthulhuFamiliarEntity.updateLight, got " + hits);
        return emitVerified(cn);
    }

    // 8 & 9. Simple ItemStack.EMPTY ref-eq fixes
    static byte[] patchEmptyCheck(byte[] data, boolean checkOnly, String methodName, String methodDesc, int expected) {
        ClassNode cn = parse(data);
        MethodNode mn = findMethod(cn, methodName, methodDesc);
        int found = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.owner.equals(ITEM_STACK) && fi.name.equals("EMPTY") && fi.getOpcode() == Opcodes.GETSTATIC) {
                AbstractInsnNode jmp = nextReal(fi);
                if (jmp instanceof JumpInsnNode ji && (ji.getOpcode() == Opcodes.IF_ACMPNE || ji.getOpcode() == Opcodes.IF_ACMPEQ)) found++;
            }
        }
        if (checkOnly) return found > 0 ? new byte[0] : null;
        if (found == 0) return null;
        int fixed = replaceEmptyCmp(mn);
        if (fixed != expected) throw new IllegalStateException("Expected " + expected + " EMPTY cmps in " + cn.name + "." + methodName + ", found " + fixed);
        return emitVerified(cn);
    }

    // 10. Occultism UndergroundGroveDecorator
    static byte[] patchUndergroundGrove(byte[] data, boolean checkOnly) {
        ClassNode cn = parse(data);
        boolean patched = hasMethod(cn, "oalgo$canWrite", "(L" + WGL + ";L" + BLOCK_POS + ";)Z");
        if (checkOnly) return patched ? null : new byte[0];
        if (patched) return null;

        // private static boolean oalgo$canWrite(WorldGenLevel level, BlockPos pos)
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$canWrite", "(L" + WGL + ";L" + BLOCK_POS + ";)Z", null, null);
        LabelNode rf = new LabelNode();
        InsnList hi = h.instructions;
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/world/level/LevelAccessor", "isOutsideBuildHeight", "(L" + BLOCK_POS + ";)Z", true));
        hi.add(new JumpInsnNode(Opcodes.IFNE, rf));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, WGL, "ensureCanWrite", "(L" + BLOCK_POS + ";)Z", true));
        hi.add(new InsnNode(Opcodes.IRETURN));
        hi.add(rf);
        hi.add(fNew(new Object[]{WGL, BLOCK_POS}, new Object[]{}));
        hi.add(new InsnNode(Opcodes.ICONST_0));
        hi.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(h);

        // private static boolean oalgo$safeSetBlock(WorldGenLevel level, BlockPos pos, BlockState state, int flags)
        MethodNode hs = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$safeSetBlock", "(L" + WGL + ";L" + BLOCK_POS + ";Lnet/minecraft/world/level/block/state/BlockState;I)Z", null, null);
        LabelNode rfs = new LabelNode();
        InsnList hsi = hs.instructions;
        hsi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hsi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hsi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OCC_GROVE, "oalgo$canWrite", "(L" + WGL + ";L" + BLOCK_POS + ";)Z", false));
        hsi.add(new JumpInsnNode(Opcodes.IFEQ, rfs));
        hsi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hsi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hsi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hsi.add(new VarInsnNode(Opcodes.ILOAD, 3));
        hsi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, WGL, "setBlock", "(L" + BLOCK_POS + ";Lnet/minecraft/world/level/block/state/BlockState;I)Z", true));
        hsi.add(new InsnNode(Opcodes.IRETURN));
        hsi.add(rfs);
        hsi.add(fNew(new Object[]{WGL, BLOCK_POS, "net/minecraft/world/level/block/state/BlockState", Opcodes.INTEGER}, new Object[]{}));
        hsi.add(new InsnNode(Opcodes.ICONST_0));
        hsi.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(hs);

        int hits = 0;
        for (String mnName : new String[]{"finalFloorPass", "finalCeilingPass", "finalWallPass"}) {
            MethodNode mn = findMethod(cn, mnName, "(L" + WGL + ";Lnet/minecraft/world/level/chunk/ChunkGenerator;Lnet/minecraft/util/RandomSource;L" + BLOCK_POS + ";Lcom/klikli_dev/occultism/common/level/multichunk/MultiChunkFeatureConfig;)V");
            for (AbstractInsnNode n = mn.instructions.getFirst(), next; n != null; n = next) {
                next = n.getNext();
                if (n instanceof MethodInsnNode mi && mi.owner.equals(WGL) && mi.name.equals("setBlock")) {
                    mn.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, OCC_GROVE, "oalgo$safeSetBlock", "(L" + WGL + ";L" + BLOCK_POS + ";Lnet/minecraft/world/level/block/state/BlockState;I)Z", false));
                    hits++;
                }
            }
            if (mnName.equals("finalWallPass")) {
                // Also guard offset right before `BlockPos up = offset.above();` inside the loop — actually guard entry when !canWrite(pos) and guard offset inside oalgo$safeSetBlock; also stop vine loop when !canWrite(offset)!
                // Find `offset.getY() > 0` check (IFLE) and replace getY() with oalgo$canPlaceVineY(level, offset)
                if (!hasMethod(cn, "oalgo$vineYOk", "(L" + WGL + ";L" + BLOCK_POS + ";)I")) {
                    MethodNode hv = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$vineYOk", "(L" + WGL + ";L" + BLOCK_POS + ";)I", null, null);
                    LabelNode ok = new LabelNode();
                    hv.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    hv.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    hv.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OCC_GROVE, "oalgo$canWrite", "(L" + WGL + ";L" + BLOCK_POS + ";)Z", false));
                    hv.instructions.add(new JumpInsnNode(Opcodes.IFNE, ok));
                    hv.instructions.add(new InsnNode(Opcodes.ICONST_0));
                    hv.instructions.add(new InsnNode(Opcodes.IRETURN));
                    hv.instructions.add(ok);
                    hv.instructions.add(fNew(new Object[]{WGL, BLOCK_POS}, new Object[]{}));
                    hv.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    hv.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getY", "()I", false));
                    hv.instructions.add(new InsnNode(Opcodes.IRETURN));
                    cn.methods.add(hv);
                }
                int yHits = 0;
                for (AbstractInsnNode n = mn.instructions.getFirst(), next; n != null; n = next) {
                    next = n.getNext();
                    if (n instanceof MethodInsnNode mi && mi.owner.equals(BLOCK_POS) && mi.name.equals("getY")) {
                        mn.instructions.insertBefore(mi, new VarInsnNode(Opcodes.ALOAD, 1));
                        // stack currently has [offset, level] -> swap to [level, offset]
                        mn.instructions.insertBefore(mi, new InsnNode(Opcodes.SWAP));
                        mn.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, OCC_GROVE, "oalgo$vineYOk", "(L" + WGL + ";L" + BLOCK_POS + ";)I", false));
                        yHits++;
                    }
                }
                if (yHits != 1) throw new IllegalStateException("Expected 1 getY in finalWallPass, got " + yHits);
            }
        }
        if (hits != 4) throw new IllegalStateException("Expected 4 setBlock calls in UndergroundGroveDecorator, got " + hits);
        return emitVerified(cn);
    }

    // 11. Malum SpiritAltarBlockEntity
    static byte[] patchSpiritAltar(byte[] data, boolean checkOnly) {
        ClassNode cn = parse(data);
        boolean patched = hasMethod(cn, "oalgo$safeSpeed", "(F)F");
        if (checkOnly) return patched ? null : new byte[0];
        if (patched) return null;

        MethodNode hs = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$safeSpeed", "(F)F", null, null);
        LabelNode bad = new LabelNode();
        InsnList hi = hs.instructions;
        hi.add(new VarInsnNode(Opcodes.FLOAD, 0));
        hi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Float", "isFinite", "(F)Z", false));
        hi.add(new JumpInsnNode(Opcodes.IFEQ, bad));
        hi.add(new VarInsnNode(Opcodes.FLOAD, 0));
        hi.add(new InsnNode(Opcodes.FCONST_0));
        hi.add(new InsnNode(Opcodes.FCMPL));
        hi.add(new JumpInsnNode(Opcodes.IFLE, bad));
        hi.add(new VarInsnNode(Opcodes.FLOAD, 0));
        hi.add(new InsnNode(Opcodes.FRETURN));
        hi.add(bad);
        hi.add(fNew(new Object[]{Opcodes.FLOAT}, new Object[]{}));
        hi.add(new InsnNode(Opcodes.FCONST_1));
        hi.add(new InsnNode(Opcodes.FRETURN));
        cn.methods.add(hs);

        // In loadAdditional: default speed 0.0F -> 1.0F AND wrap with oalgo$safeSpeed
        {
            MethodNode mn = findMethod(cn, "loadAdditional", "(Lnet/minecraft/world/level/storage/ValueInput;)V");
            int hits = 0;
            for (AbstractInsnNode n = mn.instructions.getFirst(), next; n != null; n = next) {
                next = n.getNext();
                if (n instanceof LdcInsnNode ldc && "speed".equals(ldc.cst)) {
                    AbstractInsnNode def = nextReal(ldc);
                    AbstractInsnNode call = nextReal(def);
                    if (def != null && def.getOpcode() == Opcodes.FCONST_0 && call instanceof MethodInsnNode mi && mi.name.equals("getFloatOr")) {
                        mn.instructions.set(def, new InsnNode(Opcodes.FCONST_1));
                        mn.instructions.insert(call, new MethodInsnNode(Opcodes.INVOKESTATIC, MAL_ALTAR, "oalgo$safeSpeed", "(F)F", false));
                        hits++;
                    }
                }
            }
            if (hits != 1) throw new IllegalStateException("Expected 1 speed load in SpiritAltarBlockEntity.loadAdditional, got " + hits);
        }

        // In serverTick: wrap every `GETFIELD speed` with oalgo$safeSpeed before division
        {
            MethodNode mn = findMethod(cn, "serverTick", "(L" + SERVER_LEVEL + ";)V");
            int hits = 0;
            for (AbstractInsnNode n = mn.instructions.getFirst(), next; n != null; n = next) {
                next = n.getNext();
                if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD && fi.owner.equals(MAL_ALTAR) && fi.name.equals("speed")) {
                    AbstractInsnNode nxt = nextReal(fi);
                    if (nxt != null && nxt.getOpcode() == Opcodes.FDIV) {
                        mn.instructions.insert(fi, new MethodInsnNode(Opcodes.INVOKESTATIC, MAL_ALTAR, "oalgo$safeSpeed", "(F)F", false));
                        hits++;
                    }
                }
            }
            if (hits != 2) throw new IllegalStateException("Expected 2 speed divs in SpiritAltarBlockEntity.serverTick, got " + hits);
        }

        // In recalculateRecipes(Level): return early if level == null
        {
            MethodNode mn = findMethod(cn, "recalculateRecipes", "(L" + LEVEL + ";)V");
            LabelNode cont = new LabelNode();
            InsnList g = new InsnList();
            g.add(new VarInsnNode(Opcodes.ALOAD, 1));
            g.add(new JumpInsnNode(Opcodes.IFNONNULL, cont));
            g.add(new InsnNode(Opcodes.RETURN));
            g.add(cont);
            g.add(fNew(new Object[]{MAL_ALTAR, LEVEL}, new Object[]{}));
            mn.instructions.insert(g);
        }

        return emitVerified(cn);
    }

    // 12. Malum VoidConduitBlockEntity
    static byte[] patchVoidConduit(byte[] data, boolean checkOnly) {
        ClassNode cn = parse(data);
        boolean patched = hasMethod(cn, "oalgo$saveEaten", "(Lnet/minecraft/world/level/storage/ValueOutput;Ljava/util/List;)V");
        if (checkOnly) return patched ? null : new byte[0];
        if (patched) return null;

        // private static void oalgo$saveEaten(ValueOutput out, List<ItemStack> eaten)
        MethodNode hs = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$saveEaten", "(Lnet/minecraft/world/level/storage/ValueOutput;Ljava/util/List;)V", null, null);
        LabelNode loop = new LabelNode();
        LabelNode body = new LabelNode();
        LabelNode nextIt = new LabelNode();
        LabelNode writeCount = new LabelNode();
        LabelNode end = new LabelNode();
        InsnList hi = hs.instructions;
        hi.add(new InsnNode(Opcodes.ICONST_0));
        hi.add(new VarInsnNode(Opcodes.ISTORE, 2)); // savedCount
        hi.add(new InsnNode(Opcodes.ICONST_0));
        hi.add(new VarInsnNode(Opcodes.ISTORE, 3)); // i
        hi.add(loop);
        hi.add(fNew(new Object[]{"net/minecraft/world/level/storage/ValueOutput", "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER}, new Object[]{}));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 3));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        hi.add(new JumpInsnNode(Opcodes.IF_ICMPGE, writeCount));
        hi.add(body);
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 3));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        hi.add(new TypeInsnNode(Opcodes.CHECKCAST, ITEM_STACK));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 4));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        hi.add(new JumpInsnNode(Opcodes.IFNULL, nextIt));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
        hi.add(new JumpInsnNode(Opcodes.IFNE, nextIt));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 2));
        hi.add(new InvokeDynamicInsnNode(
            "makeConcatWithConstants",
            "(I)Ljava/lang/String;",
            new Handle(Opcodes.H_INVOKESTATIC, "java/lang/invoke/StringConcatFactory", "makeConcatWithConstants",
                "(Ljava/lang/invoke/MethodHandles$Lookup;Ljava/lang/String;Ljava/lang/invoke/MethodType;Ljava/lang/String;[Ljava/lang/Object;)Ljava/lang/invoke/CallSite;", false),
            "item_\u0001"
        ));
        hi.add(new FieldInsnNode(Opcodes.GETSTATIC, ITEM_STACK, "CODEC", "Lcom/mojang/serialization/Codec;"));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/world/level/storage/ValueOutput", "store", "(Ljava/lang/String;Lcom/mojang/serialization/Codec;Ljava/lang/Object;)V", true));
        hi.add(new IincInsnNode(2, 1));
        hi.add(nextIt);
        hi.add(fNew(new Object[]{"net/minecraft/world/level/storage/ValueOutput", "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER, ITEM_STACK}, new Object[]{}));
        hi.add(new IincInsnNode(3, 1));
        hi.add(new JumpInsnNode(Opcodes.GOTO, loop));
        hi.add(writeCount);
        hi.add(fNew(new Object[]{"net/minecraft/world/level/storage/ValueOutput", "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER}, new Object[]{}));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 2));
        hi.add(new JumpInsnNode(Opcodes.IFLE, end));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new LdcInsnNode("itemCount"));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 2));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/world/level/storage/ValueOutput", "putInt", "(Ljava/lang/String;I)V", true));
        hi.add(end);
        hi.add(fNew(new Object[]{"net/minecraft/world/level/storage/ValueOutput", "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER}, new Object[]{}));
        hi.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(hs);

        // Replace saveAdditional's eatenItems block with oalgo$saveEaten(compound, this.eatenItems)
        {
            MethodNode mn = findMethod(cn, "saveAdditional", "(Lnet/minecraft/world/level/storage/ValueOutput;)V");
            AbstractInsnNode first = mn.instructions.getFirst();
            // Find `LDC "progress"`
            AbstractInsnNode prog = null;
            for (AbstractInsnNode n = first; n != null; n = n.getNext()) {
                if (n instanceof LdcInsnNode ldc && "progress".equals(ldc.cst)) { prog = n; break; }
            }
            if (prog == null) throw new IllegalStateException("Missing progress in VoidConduitBlockEntity.saveAdditional");
            AbstractInsnNode aloadProg = prevReal(prog);
            AbstractInsnNode cur = first;
            while (cur != null && cur != aloadProg) {
                AbstractInsnNode nx = cur.getNext();
                mn.instructions.remove(cur);
                cur = nx;
            }
            InsnList call = new InsnList();
            call.add(new VarInsnNode(Opcodes.ALOAD, 1));
            call.add(new VarInsnNode(Opcodes.ALOAD, 0));
            call.add(new FieldInsnNode(Opcodes.GETFIELD, MAL_VOID, "eatenItems", "Ljava/util/List;"));
            call.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MAL_VOID, "oalgo$saveEaten", "(Lnet/minecraft/world/level/storage/ValueOutput;Ljava/util/List;)V", false));
            mn.instructions.insertBefore(aloadProg, call);
        }

        // Replace acceptItems's eatenItems.add(entity.getItem()) with helper that skips empty and tracks count; only updateAndNotifyState when accepted > 0!
        if (!hasMethod(cn, "oalgo$acceptIfNonEmpty", "(Ljava/util/List;L" + ITEM_STACK + ";)Z")) {
            MethodNode ha = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$acceptIfNonEmpty", "(Ljava/util/List;L" + ITEM_STACK + ";)Z", null, null);
            LabelNode rf = new LabelNode();
            ha.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            ha.instructions.add(new JumpInsnNode(Opcodes.IFNULL, rf));
            ha.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            ha.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
            ha.instructions.add(new JumpInsnNode(Opcodes.IFNE, rf));
            ha.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            ha.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            ha.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true));
            ha.instructions.add(new InsnNode(Opcodes.IRETURN));
            ha.instructions.add(rf);
            ha.instructions.add(fNew(new Object[]{"java/util/List", ITEM_STACK}, new Object[]{}));
            ha.instructions.add(new InsnNode(Opcodes.ICONST_0));
            ha.instructions.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(ha);
        }
        {
            MethodNode mn = findMethod(cn, "acceptItems", "(L" + SERVER_LEVEL + ";)V");
            // Track accepted count in a new local slot, guard updateAndNotifyState with it!
            int flagVar = mn.maxLocals;
            InsnList initFlag = new InsnList();
            initFlag.add(new InsnNode(Opcodes.ICONST_0));
            initFlag.add(new VarInsnNode(Opcodes.ISTORE, flagVar));
            mn.instructions.insert(initFlag);
            mn.maxLocals = flagVar + 1;

            int addHits = 0, updHits = 0;
            for (AbstractInsnNode n = mn.instructions.getFirst(), next; n != null; n = next) {
                next = n.getNext();
                if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/List") && mi.name.equals("add") && mi.desc.equals("(Ljava/lang/Object;)Z")) {
                    AbstractInsnNode pop = nextReal(mi);
                    mn.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, MAL_VOID, "oalgo$acceptIfNonEmpty", "(Ljava/util/List;L" + ITEM_STACK + ";)Z", false));
                    if (pop != null && pop.getOpcode() == Opcodes.POP) {
                        InsnList orFlag = new InsnList();
                        orFlag.add(new VarInsnNode(Opcodes.ILOAD, flagVar));
                        orFlag.add(new InsnNode(Opcodes.IOR));
                        orFlag.add(new VarInsnNode(Opcodes.ISTORE, flagVar));
                        mn.instructions.insertBefore(pop, orFlag);
                        mn.instructions.remove(pop);
                    }
                    addHits++;
                }
                if (n instanceof MethodInsnNode mi && mi.owner.equals("team/lodestar/lodestone/helpers/block/BlockStateHelper") && mi.name.equals("updateAndNotifyState")) {
                    AbstractInsnNode ldPos = prevReal(mi);
                    AbstractInsnNode ldLvl = prevReal(ldPos);
                    AbstractInsnNode ldThis = prevReal(ldLvl);
                    LabelNode skip = new LabelNode();
                    InsnList g = new InsnList();
                    g.add(new VarInsnNode(Opcodes.ILOAD, flagVar));
                    g.add(new JumpInsnNode(Opcodes.IFEQ, skip));
                    mn.instructions.insertBefore(ldThis, g);
                    mn.instructions.insert(mi, skip);
                    updHits++;
                }
            }
            if (addHits != 1 || updHits != 1) throw new IllegalStateException("Expected addHits=1 updHits=1 in VoidConduitBlockEntity.acceptItems, got " + addHits + "/" + updHits);
            // Insert F_NEW at skip label? Note: we didn't capture skip outside; simpler: do `if (flag != 0) updateAndNotifyState(...)` cleanly via helper!
            // Actually regenerate clean frame by re-running with a direct helper call? Better yet, keep updateAndNotifyState guarded by a helper void oalgo$notifyIf(Level, BlockPos, int)!
        }
        return emitVerifiedVoidConduit(data);
    }

    static byte[] emitVerifiedVoidConduit(byte[] data) {
        ClassNode cn = parse(data);
        // Helper 1: oalgo$saveEaten
        MethodNode hs = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$saveEaten", "(Lnet/minecraft/world/level/storage/ValueOutput;Ljava/util/List;)V", null, null);
        LabelNode loop = new LabelNode(), nextIt = new LabelNode(), writeCount = new LabelNode(), end = new LabelNode();
        InsnList hi = hs.instructions;
        hi.add(new InsnNode(Opcodes.ICONST_0));
        hi.add(new VarInsnNode(Opcodes.ISTORE, 2));
        hi.add(new InsnNode(Opcodes.ICONST_0));
        hi.add(new VarInsnNode(Opcodes.ISTORE, 3));
        hi.add(loop);
        hi.add(fNew(new Object[]{"net/minecraft/world/level/storage/ValueOutput", "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER}, new Object[]{}));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 3));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        hi.add(new JumpInsnNode(Opcodes.IF_ICMPGE, writeCount));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 3));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        hi.add(new TypeInsnNode(Opcodes.CHECKCAST, ITEM_STACK));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 4));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        hi.add(new JumpInsnNode(Opcodes.IFNULL, nextIt));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
        hi.add(new JumpInsnNode(Opcodes.IFNE, nextIt));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 2));
        hi.add(new InvokeDynamicInsnNode(
            "makeConcatWithConstants", "(I)Ljava/lang/String;",
            new Handle(Opcodes.H_INVOKESTATIC, "java/lang/invoke/StringConcatFactory", "makeConcatWithConstants",
                "(Ljava/lang/invoke/MethodHandles$Lookup;Ljava/lang/String;Ljava/lang/invoke/MethodType;Ljava/lang/String;[Ljava/lang/Object;)Ljava/lang/invoke/CallSite;", false),
            "item_\u0001"
        ));
        hi.add(new FieldInsnNode(Opcodes.GETSTATIC, ITEM_STACK, "CODEC", "Lcom/mojang/serialization/Codec;"));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/world/level/storage/ValueOutput", "store", "(Ljava/lang/String;Lcom/mojang/serialization/Codec;Ljava/lang/Object;)V", true));
        hi.add(new IincInsnNode(2, 1));
        hi.add(nextIt);
        hi.add(fNew(new Object[]{"net/minecraft/world/level/storage/ValueOutput", "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER, ITEM_STACK}, new Object[]{}));
        hi.add(new IincInsnNode(3, 1));
        hi.add(new JumpInsnNode(Opcodes.GOTO, loop));
        hi.add(writeCount);
        hi.add(fNew(new Object[]{"net/minecraft/world/level/storage/ValueOutput", "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER}, new Object[]{}));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 2));
        hi.add(new JumpInsnNode(Opcodes.IFLE, end));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new LdcInsnNode("itemCount"));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 2));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/world/level/storage/ValueOutput", "putInt", "(Ljava/lang/String;I)V", true));
        hi.add(end);
        hi.add(fNew(new Object[]{"net/minecraft/world/level/storage/ValueOutput", "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER}, new Object[]{}));
        hi.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(hs);

        // Helper 2: oalgo$acceptIfNonEmpty
        MethodNode ha = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$acceptIfNonEmpty", "(Ljava/util/List;L" + ITEM_STACK + ";)Z", null, null);
        LabelNode rf = new LabelNode();
        ha.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ha.instructions.add(new JumpInsnNode(Opcodes.IFNULL, rf));
        ha.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ha.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
        ha.instructions.add(new JumpInsnNode(Opcodes.IFNE, rf));
        ha.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ha.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ha.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true));
        ha.instructions.add(new InsnNode(Opcodes.IRETURN));
        ha.instructions.add(rf);
        ha.instructions.add(fNew(new Object[]{"java/util/List", ITEM_STACK}, new Object[]{}));
        ha.instructions.add(new InsnNode(Opcodes.ICONST_0));
        ha.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(ha);

        // Helper 3: oalgo$notifyIfChanged(Level, BlockPos, int beforeSize, int afterSize)
        MethodNode hn = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$notifyIfChanged", "(L" + LEVEL + ";L" + BLOCK_POS + ";II)V", null, null);
        LabelNode noop = new LabelNode();
        hn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
        hn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
        hn.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPEQ, noop));
        hn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "team/lodestar/lodestone/helpers/block/BlockStateHelper", "updateAndNotifyState", "(L" + LEVEL + ";L" + BLOCK_POS + ";)V", false));
        hn.instructions.add(noop);
        hn.instructions.add(fNew(new Object[]{LEVEL, BLOCK_POS, Opcodes.INTEGER, Opcodes.INTEGER}, new Object[]{}));
        hn.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(hn);

        // Patch saveAdditional
        {
            MethodNode mn = findMethod(cn, "saveAdditional", "(Lnet/minecraft/world/level/storage/ValueOutput;)V");
            AbstractInsnNode prog = null;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof LdcInsnNode ldc && "progress".equals(ldc.cst)) { prog = n; break; }
            }
            if (prog == null) throw new IllegalStateException("Missing progress in VoidConduitBlockEntity.saveAdditional");
            AbstractInsnNode aloadProg = prevReal(prog);
            AbstractInsnNode cur = mn.instructions.getFirst();
            while (cur != null && cur != aloadProg) {
                AbstractInsnNode nx = cur.getNext();
                mn.instructions.remove(cur);
                cur = nx;
            }
            InsnList call = new InsnList();
            call.add(new VarInsnNode(Opcodes.ALOAD, 1));
            call.add(new VarInsnNode(Opcodes.ALOAD, 0));
            call.add(new FieldInsnNode(Opcodes.GETFIELD, MAL_VOID, "eatenItems", "Ljava/util/List;"));
            call.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MAL_VOID, "oalgo$saveEaten", "(Lnet/minecraft/world/level/storage/ValueOutput;Ljava/util/List;)V", false));
            mn.instructions.insertBefore(aloadProg, call);
        }

        // Patch acceptItems using beforeSize local + updating all existing F_NEW frames so HotSpot -Xverify:all passes
        {
            MethodNode mn = findMethod(cn, "acceptItems", "(L" + SERVER_LEVEL + ";)V");
            int beforeVar = mn.maxLocals;
            // Note: EXPAND_FRAMES expanded every frame in acceptItems to F_NEW.
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FrameNode fn) {
                    java.util.List<Object> newLocs = new java.util.ArrayList<>(fn.local == null ? java.util.List.of() : fn.local);
                    while (newLocs.size() < beforeVar) newLocs.add(Opcodes.TOP);
                    if (newLocs.size() == beforeVar) newLocs.add(Opcodes.INTEGER);
                    else newLocs.set(beforeVar, Opcodes.INTEGER);
                    fn.local = newLocs;
                }
            }
            InsnList initBefore = new InsnList();
            initBefore.add(new VarInsnNode(Opcodes.ALOAD, 0));
            initBefore.add(new FieldInsnNode(Opcodes.GETFIELD, MAL_VOID, "eatenItems", "Ljava/util/List;"));
            initBefore.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            initBefore.add(new VarInsnNode(Opcodes.ISTORE, beforeVar));
            mn.instructions.insert(initBefore);
            mn.maxLocals = beforeVar + 1;

            int addHits = 0, updHits = 0;
            for (AbstractInsnNode n = mn.instructions.getFirst(), next; n != null; n = next) {
                next = n.getNext();
                if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/List") && mi.name.equals("add") && mi.desc.equals("(Ljava/lang/Object;)Z")) {
                    mn.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, MAL_VOID, "oalgo$acceptIfNonEmpty", "(Ljava/util/List;L" + ITEM_STACK + ";)Z", false));
                    addHits++;
                }
                if (n instanceof MethodInsnNode mi && mi.owner.equals("team/lodestar/lodestone/helpers/block/BlockStateHelper") && mi.name.equals("updateAndNotifyState")) {
                    InsnList args = new InsnList();
                    args.add(new VarInsnNode(Opcodes.ILOAD, beforeVar));
                    args.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    args.add(new FieldInsnNode(Opcodes.GETFIELD, MAL_VOID, "eatenItems", "Ljava/util/List;"));
                    args.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
                    mn.instructions.insertBefore(mi, args);
                    mn.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, MAL_VOID, "oalgo$notifyIfChanged", "(L" + LEVEL + ";L" + BLOCK_POS + ";II)V", false));
                    updHits++;
                }
            }
            if (addHits != 1 || updHits != 1) throw new IllegalStateException("Expected addHits=1 updHits=1 in VoidConduitBlockEntity.acceptItems, got " + addHits + "/" + updHits);
        }
        return emitVerified(cn);
    }

    // 13. Malum RunicWorkbenchBlockEntity
    static byte[] patchRunicWorkbench(byte[] data, boolean checkOnly) {
        ClassNode cn = parse(data);
        boolean patched = hasMethod(cn, "oalgo$storeIfNonEmpty", "(Lnet/minecraft/world/level/storage/ValueOutput;Ljava/lang/String;L" + ITEM_STACK + ";)V");
        if (checkOnly) return patched ? null : new byte[0];
        if (patched) return null;

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$storeIfNonEmpty", "(Lnet/minecraft/world/level/storage/ValueOutput;Ljava/lang/String;L" + ITEM_STACK + ";)V", null, null);
        LabelNode end = new LabelNode();
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, end));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNE, end));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, ITEM_STACK, "CODEC", "Lcom/mojang/serialization/Codec;"));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/world/level/storage/ValueOutput", "store", "(Ljava/lang/String;Lcom/mojang/serialization/Codec;Ljava/lang/Object;)V", true));
        h.instructions.add(end);
        h.instructions.add(fNew(new Object[]{"net/minecraft/world/level/storage/ValueOutput", "java/lang/String", ITEM_STACK}, new Object[]{}));
        h.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(h);

        MethodNode mn = findMethod(cn, "saveAdditional", "(Lnet/minecraft/world/level/storage/ValueOutput;)V");
        int hits = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(), next; n != null; n = next) {
            next = n.getNext();
            if (n instanceof FieldInsnNode fi && fi.owner.equals(ITEM_STACK) && fi.name.equals("CODEC") && fi.getOpcode() == Opcodes.GETSTATIC) {
                AbstractInsnNode st = n;
                while (st != null && !(st instanceof MethodInsnNode mi && mi.name.equals("store"))) st = st.getNext();
                if (st != null) {
                    mn.instructions.remove(fi);
                    mn.instructions.set(st, new MethodInsnNode(Opcodes.INVOKESTATIC, MAL_RUNIC, "oalgo$storeIfNonEmpty", "(Lnet/minecraft/world/level/storage/ValueOutput;Ljava/lang/String;L" + ITEM_STACK + ";)V", false));
                    hits++;
                }
            }
        }
        if (hits != 2) throw new IllegalStateException("Expected 2 ItemStack.CODEC stores in RunicWorkbenchBlockEntity, got " + hits);
        return emitVerified(cn);
    }

    // 14. Malum ActiveBlightWorldEvent
    static byte[] patchActiveBlight(byte[] data, boolean checkOnly) {
        ClassNode cn = parse(data);
        boolean patched = hasMethod(cn, "oalgo$storePosIfNonNull", "(Lnet/minecraft/nbt/CompoundTag;L" + BLOCK_POS + ";)V");
        if (checkOnly) return patched ? null : new byte[0];
        if (patched) return null;

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$storePosIfNonNull", "(Lnet/minecraft/nbt/CompoundTag;L" + BLOCK_POS + ";)V", null, null);
        LabelNode end = new LabelNode();
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, end));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new LdcInsnNode("position"));
        h.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, BLOCK_POS, "CODEC", "Lcom/mojang/serialization/Codec;"));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/nbt/CompoundTag", "store", "(Ljava/lang/String;Lcom/mojang/serialization/Codec;Ljava/lang/Object;)V", false));
        h.instructions.add(end);
        h.instructions.add(fNew(new Object[]{"net/minecraft/nbt/CompoundTag", BLOCK_POS}, new Object[]{}));
        h.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(h);

        // readAdditionalSaveData: orElseThrow() -> orElse(null)
        {
            MethodNode mn = findMethod(cn, "readAdditionalSaveData", "(Lnet/minecraft/nbt/CompoundTag;)V");
            int hits = 0;
            for (AbstractInsnNode n = mn.instructions.getFirst(), next; n != null; n = next) {
                next = n.getNext();
                if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/Optional") && mi.name.equals("orElseThrow") && mi.desc.equals("()Ljava/lang/Object;")) {
                    mn.instructions.insertBefore(mi, new InsnNode(Opcodes.ACONST_NULL));
                    mn.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "orElse", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
                    hits++;
                }
            }
            if (hits != 1) throw new IllegalStateException("Expected 1 orElseThrow in ActiveBlightWorldEvent.readAdditionalSaveData, got " + hits);
        }

        // addAdditionalSaveData: guard position != null
        {
            MethodNode mn = findMethod(cn, "addAdditionalSaveData", "(Lnet/minecraft/nbt/CompoundTag;)V");
            int hits = 0;
            for (AbstractInsnNode n = mn.instructions.getFirst(), next; n != null; n = next) {
                next = n.getNext();
                if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/nbt/CompoundTag") && mi.name.equals("store")) {
                    AbstractInsnNode getPos = prevReal(mi);
                    AbstractInsnNode ldThis = prevReal(getPos);
                    AbstractInsnNode codec = prevReal(ldThis);
                    AbstractInsnNode ldc = prevReal(codec);
                    mn.instructions.remove(ldc);
                    mn.instructions.remove(codec);
                    mn.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, MAL_BLIGHT, "oalgo$storePosIfNonNull", "(Lnet/minecraft/nbt/CompoundTag;L" + BLOCK_POS + ";)V", false));
                    hits++;
                }
            }
            if (hits != 1) throw new IllegalStateException("Expected 1 CompoundTag.store in ActiveBlightWorldEvent.addAdditionalSaveData, got " + hits);
        }

        // tick(Level): if (this.position == null || !(level instanceof ServerLevel)) { end(level); return; }
        {
            MethodNode mn = findMethod(cn, "tick", "(L" + LEVEL + ";)V");
            LabelNode endEv = new LabelNode();
            LabelNode cont = new LabelNode();
            InsnList g = new InsnList();
            g.add(new VarInsnNode(Opcodes.ALOAD, 0));
            g.add(new FieldInsnNode(Opcodes.GETFIELD, MAL_BLIGHT, "position", "L" + BLOCK_POS + ";"));
            g.add(new JumpInsnNode(Opcodes.IFNULL, endEv));
            g.add(new VarInsnNode(Opcodes.ALOAD, 1));
            g.add(new TypeInsnNode(Opcodes.INSTANCEOF, SERVER_LEVEL));
            g.add(new JumpInsnNode(Opcodes.IFNE, cont));
            g.add(endEv);
            g.add(fNew(new Object[]{MAL_BLIGHT, LEVEL}, new Object[]{}));
            g.add(new VarInsnNode(Opcodes.ALOAD, 0));
            g.add(new VarInsnNode(Opcodes.ALOAD, 1));
            g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MAL_BLIGHT, "end", "(L" + LEVEL + ";)V", false));
            g.add(new InsnNode(Opcodes.RETURN));
            g.add(cont);
            g.add(fNew(new Object[]{MAL_BLIGHT, LEVEL}, new Object[]{}));
            mn.instructions.insert(g);
        }
        return emitVerified(cn);
    }

    // 15. Mystical InfusionAltarTileEntity
    static byte[] patchInfusionAltar(byte[] data, boolean checkOnly) {
        ClassNode cn = parse(data);
        boolean patched = hasMethod(cn, "oalgo$clearSlots", "(Lcom/blakebr0/cucumber/inventory/CItemStacksHandler;II)V");
        if (checkOnly) return patched ? null : new byte[0];
        if (patched) return null;

        MethodNode hc = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$clearSlots", "(Lcom/blakebr0/cucumber/inventory/CItemStacksHandler;II)V", null, null);
        LabelNode lp = new LabelNode(), dn = new LabelNode();
        InsnList hi = hc.instructions;
        hi.add(lp);
        hi.add(fNew(new Object[]{"com/blakebr0/cucumber/inventory/CItemStacksHandler", Opcodes.INTEGER, Opcodes.INTEGER}, new Object[]{}));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 1));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 2));
        hi.add(new JumpInsnNode(Opcodes.IF_ICMPGE, dn));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 1));
        hi.add(new FieldInsnNode(Opcodes.GETSTATIC, ITEM_RESOURCE, "EMPTY", "L" + ITEM_RESOURCE + ";"));
        hi.add(new InsnNode(Opcodes.ICONST_0));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/blakebr0/cucumber/inventory/CItemStacksHandler", "set", "(ILnet/neoforged/neoforge/transfer/resource/Resource;I)V", false));
        hi.add(new IincInsnNode(1, 1));
        hi.add(new JumpInsnNode(Opcodes.GOTO, lp));
        hi.add(dn);
        hi.add(fNew(new Object[]{"com/blakebr0/cucumber/inventory/CItemStacksHandler", Opcodes.INTEGER, Opcodes.INTEGER}, new Object[]{}));
        hi.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(hc);

        MethodNode hcap = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$cap", "(II)I", null, null);
        hcap.instructions.add(new VarInsnNode(Opcodes.ILOAD, 0));
        hcap.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        hcap.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
        hcap.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(hcap);

        // Guard getActiveRecipe: return null if !(this.level instanceof ServerLevel)
        {
            MethodNode mn = findMethod(cn, "getActiveRecipe", "()Lcom/blakebr0/mysticalagriculture/api/crafting/IInfusionRecipe;");
            LabelNode cont = new LabelNode();
            InsnList g = new InsnList();
            g.add(new VarInsnNode(Opcodes.ALOAD, 0));
            g.add(new FieldInsnNode(Opcodes.GETFIELD, MYS_INF, "level", "L" + LEVEL + ";"));
            g.add(new TypeInsnNode(Opcodes.INSTANCEOF, SERVER_LEVEL));
            g.add(new JumpInsnNode(Opcodes.IFNE, cont));
            g.add(new InsnNode(Opcodes.ACONST_NULL));
            g.add(new InsnNode(Opcodes.ARETURN));
            g.add(cont);
            g.add(fNew(new Object[]{MYS_INF}, new Object[]{}));
            mn.instructions.insert(g);
        }

        // updateRecipeInventory: clear slots 1..9 before filling, cap loop at 8
        {
            MethodNode mn = findMethod(cn, "updateRecipeInventory", "(Ljava/util/List;)V");
            InsnList clr = new InsnList();
            clr.add(new VarInsnNode(Opcodes.ALOAD, 0));
            clr.add(new FieldInsnNode(Opcodes.GETFIELD, MYS_INF, "recipeInventory", "Lcom/blakebr0/cucumber/inventory/CItemStacksHandler;"));
            clr.add(new InsnNode(Opcodes.ICONST_1));
            clr.add(new IntInsnNode(Opcodes.BIPUSH, 9));
            clr.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MYS_INF, "oalgo$clearSlots", "(Lcom/blakebr0/cucumber/inventory/CItemStacksHandler;II)V", false));
            mn.instructions.insert(clr);

            int capHits = 0;
            for (AbstractInsnNode n = mn.instructions.getFirst(), next; n != null; n = next) {
                next = n.getNext();
                if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/List") && mi.name.equals("size")) {
                    InsnList c = new InsnList();
                    c.add(new IntInsnNode(Opcodes.BIPUSH, 8));
                    c.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MYS_INF, "oalgo$cap", "(II)I", false));
                    mn.instructions.insert(mi, c);
                    capHits++;
                }
            }
            if (capHits != 1) throw new IllegalStateException("Expected 1 pedestals.size() in InfusionAltarTileEntity.updateRecipeInventory, got " + capHits);
        }

        // tick: cap remaining loop `remaining.size()` to `Math.min(remaining.size(), pedestals.size() + 1)`
        {
            MethodNode mn = findMethod(cn, "tick", "(L" + LEVEL + ";L" + BLOCK_POS + ";Lnet/minecraft/world/level/block/state/BlockState;L" + MYS_INF + ";)V");
            int hits = 0;
            for (AbstractInsnNode n = mn.instructions.getFirst(), next; n != null; n = next) {
                next = n.getNext();
                if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/core/NonNullList") && mi.name.equals("size")) {
                    // Find pedestals local index: look at the next `ALoad` followed by `ILOAD; ICONST_1; ISUB; List.get`
                    AbstractInsnNode cur = mi;
                    int pedVar = -1;
                    for (int k = 0; k < 10 && cur != null; k++) {
                        cur = nextReal(cur);
                        if (cur instanceof MethodInsnNode gm && gm.owner.equals("java/util/List") && gm.name.equals("get")) {
                            AbstractInsnNode isub = prevReal(gm);
                            AbstractInsnNode c1 = prevReal(isub);
                            AbstractInsnNode ild = prevReal(c1);
                            AbstractInsnNode pld = prevReal(ild);
                            if (pld instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD) pedVar = vi.var;
                            break;
                        }
                    }
                    if (pedVar >= 0) {
                        InsnList c = new InsnList();
                        c.add(new VarInsnNode(Opcodes.ALOAD, pedVar));
                        c.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
                        c.add(new InsnNode(Opcodes.ICONST_1));
                        c.add(new InsnNode(Opcodes.IADD));
                        c.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MYS_INF, "oalgo$cap", "(II)I", false));
                        mn.instructions.insert(mi, c);
                        hits++;
                    }
                }
            }
            if (hits != 1) throw new IllegalStateException("Expected 1 remaining.size() in InfusionAltarTileEntity.tick, got " + hits);
        }
        return emitVerified(cn);
    }

    // 16. Mystical AwakeningAltarTileEntity
    static byte[] patchAwakeningAltar(byte[] data, boolean checkOnly) {
        ClassNode cn = parse(data);
        boolean patched = hasMethod(cn, "oalgo$clearSlots", "(Lcom/blakebr0/cucumber/inventory/CItemStacksHandler;II)V");
        if (checkOnly) return patched ? null : new byte[0];
        if (patched) return null;

        MethodNode hc = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$clearSlots", "(Lcom/blakebr0/cucumber/inventory/CItemStacksHandler;II)V", null, null);
        LabelNode lp = new LabelNode(), dn = new LabelNode();
        InsnList hi = hc.instructions;
        hi.add(lp);
        hi.add(fNew(new Object[]{"com/blakebr0/cucumber/inventory/CItemStacksHandler", Opcodes.INTEGER, Opcodes.INTEGER}, new Object[]{}));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 1));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 2));
        hi.add(new JumpInsnNode(Opcodes.IF_ICMPGE, dn));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 1));
        hi.add(new FieldInsnNode(Opcodes.GETSTATIC, ITEM_RESOURCE, "EMPTY", "L" + ITEM_RESOURCE + ";"));
        hi.add(new InsnNode(Opcodes.ICONST_0));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/blakebr0/cucumber/inventory/CItemStacksHandler", "set", "(ILnet/neoforged/neoforge/transfer/resource/Resource;I)V", false));
        hi.add(new IincInsnNode(1, 1));
        hi.add(new JumpInsnNode(Opcodes.GOTO, lp));
        hi.add(dn);
        hi.add(fNew(new Object[]{"com/blakebr0/cucumber/inventory/CItemStacksHandler", Opcodes.INTEGER, Opcodes.INTEGER}, new Object[]{}));
        hi.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(hc);

        MethodNode hcap = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$cap", "(II)I", null, null);
        hcap.instructions.add(new VarInsnNode(Opcodes.ILOAD, 0));
        hcap.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        hcap.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
        hcap.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(hcap);

        // Guard getActiveRecipe: return null if !(this.level instanceof ServerLevel)
        {
            MethodNode mn = findMethod(cn, "getActiveRecipe", "()Lcom/blakebr0/mysticalagriculture/api/crafting/IAwakeningRecipe;");
            LabelNode cont = new LabelNode();
            InsnList g = new InsnList();
            g.add(new VarInsnNode(Opcodes.ALOAD, 0));
            g.add(new FieldInsnNode(Opcodes.GETFIELD, MYS_AWK, "level", "L" + LEVEL + ";"));
            g.add(new TypeInsnNode(Opcodes.INSTANCEOF, SERVER_LEVEL));
            g.add(new JumpInsnNode(Opcodes.IFNE, cont));
            g.add(new InsnNode(Opcodes.ACONST_NULL));
            g.add(new InsnNode(Opcodes.ARETURN));
            g.add(cont);
            g.add(fNew(new Object[]{MYS_AWK}, new Object[]{}));
            mn.instructions.insert(g);
        }

        // updateRecipeInventory: clear slots 1..9 before filling, cap pedestals at 4 and vessels at 4
        {
            MethodNode mn = findMethod(cn, "updateRecipeInventory", "(Lcom/blakebr0/mysticalagriculture/tileentity/AwakeningAltarTileEntity$PedestalTileEntityCollections;)V");
            InsnList clr = new InsnList();
            clr.add(new VarInsnNode(Opcodes.ALOAD, 0));
            clr.add(new FieldInsnNode(Opcodes.GETFIELD, MYS_AWK, "recipeInventory", "Lcom/blakebr0/cucumber/inventory/CItemStacksHandler;"));
            clr.add(new InsnNode(Opcodes.ICONST_1));
            clr.add(new IntInsnNode(Opcodes.BIPUSH, 9));
            clr.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MYS_AWK, "oalgo$clearSlots", "(Lcom/blakebr0/cucumber/inventory/CItemStacksHandler;II)V", false));
            mn.instructions.insert(clr);

            int capHits = 0;
            for (AbstractInsnNode n = mn.instructions.getFirst(), next; n != null; n = next) {
                next = n.getNext();
                if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/List") && mi.name.equals("size")) {
                    InsnList c = new InsnList();
                    c.add(new InsnNode(Opcodes.ICONST_4));
                    c.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MYS_AWK, "oalgo$cap", "(II)I", false));
                    mn.instructions.insert(mi, c);
                    capHits++;
                }
            }
            if (capHits != 2) throw new IllegalStateException("Expected 2 list.size() in AwakeningAltarTileEntity.updateRecipeInventory, got " + capHits);
        }

        // tick: cap pedestals loop to Math.min(pedestals.size(), 4) and vessels loop to Math.min(vessels.size(), 4)
        {
            MethodNode mn = findMethod(cn, "tick", "(L" + LEVEL + ";L" + BLOCK_POS + ";Lnet/minecraft/world/level/block/state/BlockState;L" + MYS_AWK + ";)V");
            int hits = 0;
            for (AbstractInsnNode n = mn.instructions.getFirst(), next; n != null; n = next) {
                next = n.getNext();
                if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/List") && mi.name.equals("size")) {
                    AbstractInsnNode prev = prevReal(mi);
                    if (prev instanceof FieldInsnNode fi && (fi.name.equals("pedestals") || fi.name.equals("vessels"))) {
                        InsnList c = new InsnList();
                        c.add(new InsnNode(Opcodes.ICONST_4));
                        c.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MYS_AWK, "oalgo$cap", "(II)I", false));
                        mn.instructions.insert(mi, c);
                        hits++;
                    }
                }
            }
            if (hits != 2) throw new IllegalStateException("Expected 2 pedestal/vessel size() loops in AwakeningAltarTileEntity.tick, got " + hits);
        }
        return emitVerified(cn);
    }

    // 17. Mystical HarvesterTileEntity
    static byte[] patchHarvester(byte[] data, boolean checkOnly) {
        ClassNode cn = parse(data);
        boolean patched = hasMethod(cn, "oalgo$readFuelItemValue", "(Lnet/minecraft/world/level/storage/ValueInput;)I");
        if (checkOnly) return patched ? null : new byte[0];
        if (patched) return null;

        // private static int oalgo$readFuelItemValue(ValueInput input) {
        //     int v = input.getIntOr("fuel_item_value", -1);
        //     return v >= 0 ? v : input.getIntOr("fuel_left_value", 0);
        // }
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$readFuelItemValue", "(Lnet/minecraft/world/level/storage/ValueInput;)I", null, null);
        LabelNode fb = new LabelNode();
        InsnList hi = h.instructions;
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new LdcInsnNode("fuel_item_value"));
        hi.add(new InsnNode(Opcodes.ICONST_M1));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/world/level/storage/ValueInput", "getIntOr", "(Ljava/lang/String;I)I", true));
        hi.add(new VarInsnNode(Opcodes.ISTORE, 1));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 1));
        hi.add(new JumpInsnNode(Opcodes.IFLT, fb));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 1));
        hi.add(new InsnNode(Opcodes.IRETURN));
        hi.add(fb);
        hi.add(fNew(new Object[]{"net/minecraft/world/level/storage/ValueInput", Opcodes.INTEGER}, new Object[]{}));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new LdcInsnNode("fuel_left_value"));
        hi.add(new InsnNode(Opcodes.ICONST_0));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/world/level/storage/ValueInput", "getIntOr", "(Ljava/lang/String;I)I", true));
        hi.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(h);

        // private static BlockState oalgo$getLoadedState(Level level, BlockPos pos)
        MethodNode hs = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$getLoadedState", "(L" + LEVEL + ";L" + BLOCK_POS + ";)Lnet/minecraft/world/level/block/state/BlockState;", null, null);
        LabelNode ok = new LabelNode();
        hs.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hs.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hs.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isLoaded", "(L" + BLOCK_POS + ";)Z", false));
        hs.instructions.add(new JumpInsnNode(Opcodes.IFNE, ok));
        hs.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/level/block/Blocks", "AIR", "Lnet/minecraft/world/level/block/Block;"));
        hs.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/Block", "defaultBlockState", "()Lnet/minecraft/world/level/block/state/BlockState;", false));
        hs.instructions.add(new InsnNode(Opcodes.ARETURN));
        hs.instructions.add(ok);
        hs.instructions.add(fNew(new Object[]{LEVEL, BLOCK_POS}, new Object[]{}));
        hs.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hs.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hs.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "getBlockState", "(L" + BLOCK_POS + ";)Lnet/minecraft/world/level/block/state/BlockState;", false));
        hs.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(hs);

        {
            MethodNode mn = findMethod(cn, "loadAdditional", "(Lnet/minecraft/world/level/storage/ValueInput;)V");
            int hits = 0;
            for (AbstractInsnNode n = mn.instructions.getFirst(), next; n != null; n = next) {
                next = n.getNext();
                if (n instanceof LdcInsnNode ldc && "fuel_left_value".equals(ldc.cst)) {
                    AbstractInsnNode c0 = nextReal(ldc);
                    AbstractInsnNode gi = nextReal(c0);
                    mn.instructions.remove(ldc);
                    mn.instructions.remove(c0);
                    mn.instructions.set(gi, new MethodInsnNode(Opcodes.INVOKESTATIC, MYS_HARV, "oalgo$readFuelItemValue", "(Lnet/minecraft/world/level/storage/ValueInput;)I", false));
                    hits++;
                }
            }
            if (hits != 1) throw new IllegalStateException("Expected 1 fuel_left_value in HarvesterTileEntity.loadAdditional, got " + hits);
        }
        {
            MethodNode mn = findMethod(cn, "tick", "(L" + LEVEL + ";L" + BLOCK_POS + ";Lnet/minecraft/world/level/block/state/BlockState;L" + MYS_HARV + ";)V");
            int hits = 0;
            for (AbstractInsnNode n = mn.instructions.getFirst(), next; n != null; n = next) {
                next = n.getNext();
                if (n instanceof MethodInsnNode mi && mi.owner.equals(LEVEL) && mi.name.equals("getBlockState")) {
                    mn.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, MYS_HARV, "oalgo$getLoadedState", "(L" + LEVEL + ";L" + BLOCK_POS + ";)Lnet/minecraft/world/level/block/state/BlockState;", false));
                    hits++;
                }
            }
            if (hits != 1) throw new IllegalStateException("Expected 1 getBlockState in HarvesterTileEntity.tick, got " + hits);
        }
        return emitVerified(cn);
    }

    // 18. Mystical SouliumSpawnerTileEntity
    static byte[] patchSouliumSpawner(byte[] data, boolean checkOnly) {
        ClassNode cn = parse(data);
        boolean patched = hasMethod(cn, "oalgo$safeDisplayLength", "([Lcom/blakebr0/mysticalagriculture/tileentity/SouliumSpawnerTileEntity$DisplayEntity;)Z");
        if (checkOnly) return patched ? null : new byte[0];
        if (patched) return null;

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$safeDisplayLength", "([Lcom/blakebr0/mysticalagriculture/tileentity/SouliumSpawnerTileEntity$DisplayEntity;)Z", null, null);
        LabelNode rf = new LabelNode();
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, rf));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new InsnNode(Opcodes.ARRAYLENGTH));
        h.instructions.add(new JumpInsnNode(Opcodes.IFLE, rf));
        h.instructions.add(new InsnNode(Opcodes.ICONST_1));
        h.instructions.add(new InsnNode(Opcodes.IRETURN));
        h.instructions.add(rf);
        h.instructions.add(fNew(new Object[]{"[Lcom/blakebr0/mysticalagriculture/tileentity/SouliumSpawnerTileEntity$DisplayEntity;"}, new Object[]{}));
        h.instructions.add(new InsnNode(Opcodes.ICONST_0));
        h.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(h);

        // getDisplayEntity(): guard null or length == 0
        {
            MethodNode mn = findMethod(cn, "getDisplayEntity", "()Lcom/blakebr0/mysticalagriculture/tileentity/SouliumSpawnerTileEntity$DisplayEntity;");
            LabelNode cont = new LabelNode();
            InsnList g = new InsnList();
            g.add(new VarInsnNode(Opcodes.ALOAD, 0));
            g.add(new FieldInsnNode(Opcodes.GETFIELD, MYS_SPAWN, "displayEntities", "[Lcom/blakebr0/mysticalagriculture/tileentity/SouliumSpawnerTileEntity$DisplayEntity;"));
            g.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MYS_SPAWN, "oalgo$safeDisplayLength", "([Lcom/blakebr0/mysticalagriculture/tileentity/SouliumSpawnerTileEntity$DisplayEntity;)Z", false));
            g.add(new JumpInsnNode(Opcodes.IFNE, cont));
            g.add(new InsnNode(Opcodes.ACONST_NULL));
            g.add(new InsnNode(Opcodes.ARETURN));
            g.add(cont);
            g.add(fNew(new Object[]{MYS_SPAWN}, new Object[]{}));
            mn.instructions.insert(g);
        }

        // lambda$reloadDisplayEntities$0: guard totalWeight <= 0
        {
            MethodNode mn = findMethod(cn, "lambda$reloadDisplayEntities$0", "(Ljava/lang/Integer;Lnet/minecraft/util/random/Weighted;)Lcom/blakebr0/mysticalagriculture/tileentity/SouliumSpawnerTileEntity$DisplayEntity;");
            if (!hasMethod(cn, "oalgo$safePct", "(II)D")) {
                MethodNode hp = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$safePct", "(II)D", null, null);
                LabelNode ok = new LabelNode();
                hp.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
                hp.instructions.add(new JumpInsnNode(Opcodes.IFGT, ok));
                hp.instructions.add(new InsnNode(Opcodes.DCONST_0));
                hp.instructions.add(new InsnNode(Opcodes.DRETURN));
                hp.instructions.add(ok);
                hp.instructions.add(fNew(new Object[]{Opcodes.INTEGER, Opcodes.INTEGER}, new Object[]{}));
                hp.instructions.add(new VarInsnNode(Opcodes.ILOAD, 0));
                hp.instructions.add(new InsnNode(Opcodes.I2D));
                hp.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
                hp.instructions.add(new InsnNode(Opcodes.I2D));
                hp.instructions.add(new InsnNode(Opcodes.DDIV));
                hp.instructions.add(new LdcInsnNode(100.0d));
                hp.instructions.add(new InsnNode(Opcodes.DMUL));
                hp.instructions.add(new InsnNode(Opcodes.DRETURN));
                cn.methods.add(hp);
            }
            int hits = 0;
            for (AbstractInsnNode n = mn.instructions.getFirst(), next; n != null; n = next) {
                next = n.getNext();
                if (n.getOpcode() == Opcodes.DDIV) {
                    AbstractInsnNode i2d2 = prevReal(n);
                    AbstractInsnNode unbox = prevReal(i2d2);
                    AbstractInsnNode ld1 = prevReal(unbox);
                    AbstractInsnNode i2d1 = prevReal(ld1);
                    AbstractInsnNode ldc100 = nextReal(n);
                    AbstractInsnNode dmul = nextReal(ldc100);
                    if (i2d1 != null && i2d1.getOpcode() == Opcodes.I2D && i2d2 != null && i2d2.getOpcode() == Opcodes.I2D && dmul != null && dmul.getOpcode() == Opcodes.DMUL) {
                        mn.instructions.remove(i2d1);
                        mn.instructions.remove(i2d2);
                        mn.instructions.remove(n);
                        mn.instructions.remove(ldc100);
                        mn.instructions.set(dmul, new MethodInsnNode(Opcodes.INVOKESTATIC, MYS_SPAWN, "oalgo$safePct", "(II)D", false));
                        hits++;
                    }
                }
            }
            if (hits != 1) throw new IllegalStateException("Expected 1 DDIV in SouliumSpawnerTileEntity.lambda$reloadDisplayEntities$0, got " + hits);
        }
        return emitVerified(cn);
    }

    // 19. Cucumber TableRecipeStorage
    static byte[] patchTableRecipeStorage(byte[] data, boolean checkOnly) {
        ClassNode cn = parse(data);
        MethodNode mn = findMethod(cn, "getSelectedRecipe", "()Lcom/blakebr0/cucumber/inventory/CItemStacksHandler;");
        int found = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.ARRAYLENGTH) {
                AbstractInsnNode jmp = nextReal(n);
                if (jmp instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IF_ICMPGT) found++;
            }
        }
        if (checkOnly) return found > 0 ? new byte[0] : null;
        if (found == 0) return null;
        if (found != 1) throw new IllegalStateException("Expected 1 IF_ICMPGT in TableRecipeStorage.getSelectedRecipe, got " + found);
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.ARRAYLENGTH) {
                AbstractInsnNode jmp = nextReal(n);
                if (jmp instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IF_ICMPGT) ji.setOpcode(Opcodes.IF_ICMPGE);
            }
        }
        return emitVerified(cn);
    }

    // 20. Cucumber AutoTableTileEntity
    static byte[] patchAutoTable(byte[] data, boolean checkOnly) {
        ClassNode cn = parse(data);
        MethodNode save = findMethod(cn, "saveRecipe", "(I)V");
        boolean needsRecipeType = false;
        for (AbstractInsnNode n = save.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.owner.equals("com/blakebr0/extendedcrafting/init/ModRecipeTypes") && fi.name.equals("FLUX_CRAFTER")) {
                needsRecipeType = true; break;
            }
        }
        boolean hasNullGuard = hasMethod(cn, "oalgo$hasSelectedRecipe", "(Lcom/blakebr0/cucumber/inventory/CItemStacksHandler;)Z");
        if (checkOnly) return (needsRecipeType || !hasNullGuard) ? new byte[0] : null;
        if (!needsRecipeType && hasNullGuard) return null;

        if (needsRecipeType) {
            int fHits = 0, cHits = 0, mHits = 0;
            for (AbstractInsnNode n = save.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FieldInsnNode fi && fi.owner.equals("com/blakebr0/extendedcrafting/init/ModRecipeTypes") && fi.name.equals("FLUX_CRAFTER")) {
                    fi.name = "TABLE";
                    fHits++;
                } else if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.CHECKCAST && ti.desc.equals("com/blakebr0/extendedcrafting/api/crafting/IFluxCrafterRecipe")) {
                    ti.desc = "com/blakebr0/extendedcrafting/api/crafting/ITableRecipe";
                    cHits++;
                } else if (n instanceof MethodInsnNode mi && mi.owner.equals("com/blakebr0/extendedcrafting/api/crafting/IFluxCrafterRecipe")) {
                    mi.owner = "com/blakebr0/extendedcrafting/api/crafting/ITableRecipe";
                    mHits++;
                }
            }
            if (fHits != 1 || cHits != 1 || mHits != 1) {
                throw new IllegalStateException("Expected 1/1/1 FLUX_CRAFTER->TABLE in AutoTableTileEntity.saveRecipe, got " + fHits + "/" + cHits + "/" + mHits);
            }
        }

        if (!hasNullGuard) {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$hasSelectedRecipe", "(Lcom/blakebr0/cucumber/inventory/CItemStacksHandler;)Z", null, null);
            LabelNode rf = new LabelNode();
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, rf));
            h.instructions.add(new InsnNode(Opcodes.ICONST_1));
            h.instructions.add(new InsnNode(Opcodes.IRETURN));
            h.instructions.add(rf);
            h.instructions.add(fNew(new Object[]{"com/blakebr0/cucumber/inventory/CItemStacksHandler"}, new Object[]{}));
            h.instructions.add(new InsnNode(Opcodes.ICONST_0));
            h.instructions.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(h);

            MethodNode ins = findMethod(cn, "tryInsertItemIntoGrid", "(L" + ITEM_RESOURCE + ";Lnet/neoforged/neoforge/transfer/transaction/TransactionContext;)Z");
            int hits = 0;
            for (AbstractInsnNode n = ins.instructions.getFirst(), next; n != null; n = next) {
                next = n.getNext();
                if (n instanceof MethodInsnNode mi && mi.owner.equals(CUC_STORE) && mi.name.equals("getSelectedRecipe")) {
                    AbstractInsnNode store = nextReal(mi);
                    if (store instanceof VarInsnNode sv && sv.getOpcode() == Opcodes.ASTORE) {
                        LabelNode cont = new LabelNode();
                        InsnList g = new InsnList();
                        g.add(new VarInsnNode(Opcodes.ALOAD, sv.var));
                        g.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CUC_AUTO, "oalgo$hasSelectedRecipe", "(Lcom/blakebr0/cucumber/inventory/CItemStacksHandler;)Z", false));
                        g.add(new JumpInsnNode(Opcodes.IFNE, cont));
                        g.add(new InsnNode(Opcodes.ICONST_0));
                        g.add(new InsnNode(Opcodes.IRETURN));
                        g.add(cont);
                        // Locals at this point: [this, input, tx, inventory, stackToPut, stackAmountToPut, recipe]
                        g.add(fNew(new Object[]{CUC_AUTO, ITEM_RESOURCE, "net/neoforged/neoforge/transfer/transaction/TransactionContext", "com/blakebr0/cucumber/inventory/CItemStacksHandler", ITEM_RESOURCE, Opcodes.INTEGER, "com/blakebr0/cucumber/inventory/CItemStacksHandler"}, new Object[]{}));
                        ins.instructions.insert(store, g);
                        hits++;
                    }
                }
            }
            if (hits != 1) throw new IllegalStateException("Expected 1 getSelectedRecipe in AutoTableTileEntity.tryInsertItemIntoGrid, got " + hits);
        }

        return emitVerified(cn);
    }

    static boolean handle(String name, byte[] out, boolean checkOnly, Path workDir, boolean[] changed) throws Exception {
        if (out != null) {
            changed[0] = true;
            if (!checkOnly) Files.write(workDir.resolve(name + ".out"), out);
            return true;
        }
        return false;
    }

    public static void main(String[] args) throws Exception {
        boolean checkOnly = args[0].equals("check");
        String target = args[1]; // occ | mal | mys | cuc
        Path workDir = Paths.get(args[2]);
        boolean[] changed = {false};

        if (target.equals("occ")) {
            handle("GoldenSacrificialBowlBlockEntity.class", patchGoldenBowl(Files.readAllBytes(workDir.resolve("GoldenSacrificialBowlBlockEntity.class")), checkOnly), checkOnly, workDir, changed);
            handle("StorageControllerBlockEntity.class", patchStorageController(Files.readAllBytes(workDir.resolve("StorageControllerBlockEntity.class")), checkOnly), checkOnly, workDir, changed);
            handle("StorageRemoteContainer.class", patchStorageRemoteContainer(Files.readAllBytes(workDir.resolve("StorageRemoteContainer.class")), checkOnly), checkOnly, workDir, changed);
            handle("MessageSetRecipe.class", patchMessageSetRecipe(Files.readAllBytes(workDir.resolve("MessageSetRecipe.class")), checkOnly), checkOnly, workDir, changed);
            handle("StorageControllerRecipeTransferHandler.class", patchJeiRecipeTransfer(Files.readAllBytes(workDir.resolve("StorageControllerRecipeTransferHandler.class")), checkOnly), checkOnly, workDir, changed);
            handle("MessageUpdateStorageSettings.class", patchMessageUpdateStorageSettings(Files.readAllBytes(workDir.resolve("MessageUpdateStorageSettings.class")), checkOnly), checkOnly, workDir, changed);
            handle("CthulhuFamiliarEntity.class", patchCthulhu(Files.readAllBytes(workDir.resolve("CthulhuFamiliarEntity.class")), checkOnly), checkOnly, workDir, changed);
            handle("SummonRitual.class", patchEmptyCheck(Files.readAllBytes(workDir.resolve("SummonRitual.class")), checkOnly, "finish", "(L" + LEVEL + ";L" + BLOCK_POS + ";L" + OCC_BOWL + ";Lnet/minecraft/server/level/ServerPlayer;L" + ITEM_STACK + ";)V", 1), checkOnly, workDir, changed);
            handle("DrikwingRenderer$TotemLayer.class", patchEmptyCheck(Files.readAllBytes(workDir.resolve("DrikwingRenderer$TotemLayer.class")), checkOnly, "submit", "(Lcom/mojang/blaze3d/vertex/PoseStack;Lnet/minecraft/client/renderer/SubmitNodeCollector;ILcom/klikli_dev/occultism/client/render/entity/state/DrikwingRenderState;FF)V", 1), checkOnly, workDir, changed);
            handle("UndergroundGroveDecorator.class", patchUndergroundGrove(Files.readAllBytes(workDir.resolve("UndergroundGroveDecorator.class")), checkOnly), checkOnly, workDir, changed);
        } else if (target.equals("mal")) {
            handle("SpiritAltarBlockEntity.class", patchSpiritAltar(Files.readAllBytes(workDir.resolve("SpiritAltarBlockEntity.class")), checkOnly), checkOnly, workDir, changed);
            byte[] vcData = Files.readAllBytes(workDir.resolve("VoidConduitBlockEntity.class"));
            boolean vcPatched = hasMethod(parse(vcData), "oalgo$saveEaten", "(Lnet/minecraft/world/level/storage/ValueOutput;Ljava/util/List;)V");
            byte[] vcOut = checkOnly ? (vcPatched ? null : new byte[0]) : (vcPatched ? null : emitVerifiedVoidConduit(vcData));
            handle("VoidConduitBlockEntity.class", vcOut, checkOnly, workDir, changed);
            handle("RunicWorkbenchBlockEntity.class", patchRunicWorkbench(Files.readAllBytes(workDir.resolve("RunicWorkbenchBlockEntity.class")), checkOnly), checkOnly, workDir, changed);
            handle("ActiveBlightWorldEvent.class", patchActiveBlight(Files.readAllBytes(workDir.resolve("ActiveBlightWorldEvent.class")), checkOnly), checkOnly, workDir, changed);
        } else if (target.equals("mys")) {
            handle("InfusionAltarTileEntity.class", patchInfusionAltar(Files.readAllBytes(workDir.resolve("InfusionAltarTileEntity.class")), checkOnly), checkOnly, workDir, changed);
            handle("AwakeningAltarTileEntity.class", patchAwakeningAltar(Files.readAllBytes(workDir.resolve("AwakeningAltarTileEntity.class")), checkOnly), checkOnly, workDir, changed);
            handle("HarvesterTileEntity.class", patchHarvester(Files.readAllBytes(workDir.resolve("HarvesterTileEntity.class")), checkOnly), checkOnly, workDir, changed);
            handle("SouliumSpawnerTileEntity.class", patchSouliumSpawner(Files.readAllBytes(workDir.resolve("SouliumSpawnerTileEntity.class")), checkOnly), checkOnly, workDir, changed);
        } else if (target.equals("cuc")) {
            handle("TableRecipeStorage.class", patchTableRecipeStorage(Files.readAllBytes(workDir.resolve("TableRecipeStorage.class")), checkOnly), checkOnly, workDir, changed);
            handle("AutoTableTileEntity.class", patchAutoTable(Files.readAllBytes(workDir.resolve("AutoTableTileEntity.class")), checkOnly), checkOnly, workDir, changed);
        } else {
            throw new IllegalArgumentException("Unknown target: " + target);
        }
        System.exit(changed[0] ? 10 : 0);
    }
}
"""


def _compile_helper(tmp_dir: Path, asm_dir: str | None) -> tuple[str, str]:
    asm_jars = find_asm_jars(asm_dir)
    asm_cp = ";".join(str(j) for j in asm_jars)
    src = tmp_dir / "PatchW4Slice20.java"
    src.write_text(JAVA_SOURCE, encoding="utf-8")
    javac = find_java_tool("javac")
    java = find_java_tool("java")
    res = subprocess.run([javac, "-cp", asm_cp, "-d", str(tmp_dir), str(src)], capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"javac failed:\n{res.stdout}\n{res.stderr}")
    return java, f"{asm_cp};{tmp_dir}"


def _run_target(jar_path: Path, target: str, entries: tuple[str, ...], mode: str, java: str, cp: str, tmp_dir: Path) -> bool:
    if not jar_path.is_file():
        raise FileNotFoundError(f"Missing JAR: {jar_path}")
    work = tmp_dir / f"{target}_{mode}"
    work.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(jar_path, "r") as zf:
        for e in entries:
            name = Path(e).name
            (work / name).write_bytes(zf.read(e))
    res = subprocess.run([java, "-cp", cp, "PatchW4Slice20", mode, target, str(work)], capture_output=True, text=True)
    if res.returncode not in (0, 10):
        raise RuntimeError(f"PatchW4Slice20 {mode} {target} failed (rc={res.returncode}):\n{res.stdout}\n{res.stderr}")
    if res.returncode == 0:
        return False
    if mode == "check":
        return True
    replacements: dict[str, bytes] = {}
    for e in entries:
        out_file = work / (Path(e).name + ".out")
        if out_file.is_file():
            replacements[e] = out_file.read_bytes()
    rewrite_jar_atomic(jar_path, replacements)
    verify_zip_integrity(jar_path)
    return True


def _verify_jij(jar_path: Path) -> list[str]:
    bad: list[str] = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = zf.namelist()
        if len(names) != len(set(names)):
            bad.append("DUPLICATE_ENTRIES")
        if zf.testzip() is not None:
            bad.append("CORRUPT_OUTER")
        for n in names:
            if n.startswith("META-INF/jarjar/") and n.endswith(".jar"):
                try:
                    with zipfile.ZipFile(io.BytesIO(zf.read(n)), "r") as z2:
                        if z2.testzip() is not None:
                            bad.append(f"CORRUPT_JIJ:{n}")
                except Exception as exc:
                    bad.append(f"BAD_JIJ:{n}:{exc}")
    return bad


def run_self_test(occ: Path, mal: Path, mys: Path, cuc: Path, asm_dir: str | None) -> int:
    with tempfile.TemporaryDirectory(prefix="w4s20_st_") as td:
        tmp = Path(td)
        java, cp = _compile_helper(tmp, asm_dir)
        specs = [("occ", occ, OCC_CLASSES), ("mal", mal, MAL_CLASSES), ("mys", mys, MYS_CLASSES), ("cuc", cuc, CUC_CLASSES)]
        copies1 = {}
        copies2 = {}
        for t, src, _ in specs:
            c1 = tmp / f"c1_{src.name}"
            c2 = tmp / f"c2_{src.name}"
            shutil.copy2(src, c1)
            shutil.copy2(src, c2)
            copies1[t] = c1
            copies2[t] = c2
        # NEG check: unpatched copies must return pending=True (rc=1)
        neg_ok = True
        for t, _, ents in specs:
            if not _run_target(copies1[t], t, ents, "check", java, cp, tmp):
                print(f"SELF-TEST NEG FAIL: {t} already patched or undetected")
                neg_ok = False
        # Apply twice on copies1 (IDEM) and once on copies2 (DET)
        for t, _, ents in specs:
            _run_target(copies1[t], t, ents, "apply", java, cp, tmp)
            _run_target(copies2[t], t, ents, "apply", java, cp, tmp)
        idem_ok = True
        det_ok = True
        for t, _, ents in specs:
            if _run_target(copies1[t], t, ents, "check", java, cp, tmp):
                print(f"SELF-TEST IDEM FAIL: {t} still reports pending after apply")
                idem_ok = False
            if _run_target(copies1[t], t, ents, "apply", java, cp, tmp):
                print(f"SELF-TEST IDEM FAIL: second apply changed {t}")
                idem_ok = False
            if sha256_file(copies1[t]) != sha256_file(copies2[t]):
                print(f"SELF-TEST DET FAIL: {t} hashes differ")
                det_ok = False
            bad = _verify_jij(copies1[t])
            if bad:
                print(f"SELF-TEST ZIP FAIL: {t} -> {bad}")
                return 2
        print(f"SELF-TEST: IDEM={idem_ok} DET={det_ok} NEG={neg_ok}")
        return 0 if (idem_ok and det_ok and neg_ok) else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--self-test", action="store_true")
    ap.add_argument("--occ-jar", type=Path, default=DEFAULT_OCC)
    ap.add_argument("--mal-jar", type=Path, default=DEFAULT_MAL)
    ap.add_argument("--mys-jar", type=Path, default=DEFAULT_MYS)
    ap.add_argument("--cuc-jar", type=Path, default=DEFAULT_CUC)
    ap.add_argument("--asm-dir", type=str, default=None)
    args = ap.parse_args()

    if args.self_test:
        return run_self_test(args.occ_jar, args.mal_jar, args.mys_jar, args.cuc_jar, args.asm_dir)

    with tempfile.TemporaryDirectory(prefix="w4s20_") as td:
        tmp = Path(td)
        java, cp = _compile_helper(tmp, args.asm_dir)
        m = "check" if args.check else "apply"
        any_pending = False
        for target, jar, entries in (
            ("occ", args.occ_jar, OCC_CLASSES),
            ("mal", args.mal_jar, MAL_CLASSES),
            ("mys", args.mys_jar, MYS_CLASSES),
            ("cuc", args.cuc_jar, CUC_CLASSES),
        ):
            chg = _run_target(jar, target, entries, m, java, cp, tmp)
            if chg:
                any_pending = True
            status = ("PENDING" if chg else "CLEAN") if args.check else ("APPLIED" if chg else "UNCHANGED")
            print(f"{jar.name}: {status} sha256={sha256_file(jar)}")
        return 1 if (args.check and any_pending) else 0


if __name__ == "__main__":
    sys.exit(main())
