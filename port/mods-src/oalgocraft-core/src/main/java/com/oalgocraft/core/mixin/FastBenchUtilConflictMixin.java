package com.oalgocraft.core.mixin;

import com.oalgocraft.core.crafting.CraftingConflictManager;
import dev.shadowsoffire.fastbench.util.CraftingInventoryExt;
import dev.shadowsoffire.fastbench.util.FastBenchUtil;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.inventory.AbstractContainerMenu;
import net.minecraft.world.inventory.ResultContainer;
import net.minecraft.world.inventory.Slot;
import net.minecraft.world.item.ItemStack;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/**
 * Integrates sticky crafting conflict selection into FastWorkbench's grid evaluation and shift-craft
 * loop. Gated by {@code OalgoMixinPlugin} when FastWorkbench is not installed.
 */
@Pseudo
@Mixin(targets = "dev.shadowsoffire.fastbench.util.FastBenchUtil", remap = false)
public abstract class FastBenchUtilConflictMixin {
    @Inject(
            method = "slotChangedCraftingGrid(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/world/entity/player/Player;Ldev/shadowsoffire/fastbench/util/CraftingInventoryExt;Lnet/minecraft/world/inventory/ResultContainer;)V",
            at = @At("HEAD"),
            cancellable = true,
            remap = false,
            require = 1)
    private static void oalgocraft$fastBenchConflictSlotChanged(
            ServerLevel level,
            Player player,
            CraftingInventoryExt inv,
            ResultContainer result,
            CallbackInfo ci) {
        if (!inv.checkChanges) {
            ci.cancel();
            return;
        }
        CraftingConflictManager.onFastBenchSlotChanged(level, player, inv, result);
        ci.cancel();
    }

    @Inject(
            method = "handleShiftCraft(Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/world/inventory/AbstractContainerMenu;Lnet/minecraft/world/inventory/Slot;Ldev/shadowsoffire/fastbench/util/CraftingInventoryExt;Lnet/minecraft/world/inventory/ResultContainer;Ldev/shadowsoffire/fastbench/util/FastBenchUtil$OutputMover;)Lnet/minecraft/world/item/ItemStack;",
            at = @At("HEAD"),
            remap = false,
            require = 1)
    private static void oalgocraft$ensureStickyRecipeOnShiftCraft(
            Player player,
            AbstractContainerMenu container,
            Slot resultSlot,
            CraftingInventoryExt craftMatrix,
            ResultContainer craftResult,
            FastBenchUtil.OutputMover mover,
            CallbackInfoReturnable<ItemStack> cir) {
        if (player instanceof ServerPlayer serverPlayer && player.level() instanceof ServerLevel serverLevel) {
            CraftingConflictManager.ensureSelectedRecipeBeforeShiftCraft(
                    serverLevel, serverPlayer, container, craftMatrix, craftResult);
        }
    }
}
