package com.oalgocraft.core.mixin;

import com.oalgocraft.core.crafting.CraftingConflictManager;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.ItemStack;
import org.jspecify.annotations.Nullable;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/**
 * Integrates sticky crafting conflict resolution into Tinkers' Construct's
 * {@code CraftingStationBlockEntity}. Gated by {@code OalgoMixinPlugin}.
 */
@Pseudo
@Mixin(targets = "slimeknights.tconstruct.tables.block.entity.table.CraftingStationBlockEntity", remap = false)
public abstract class TinkersCraftingStationConflictMixin {
    @Inject(
            method = "calcResult(Lnet/minecraft/world/entity/player/Player;)Lnet/minecraft/world/item/ItemStack;",
            at = @At("HEAD"),
            cancellable = true,
            remap = false,
            require = 1)
    private void oalgocraft$tinkersCalcResultConflict(
            @Nullable Player player,
            CallbackInfoReturnable<ItemStack> cir) {
        ItemStack result = CraftingConflictManager.onTinkersCalcResult(this, player);
        if (result != null) {
            cir.setReturnValue(result);
        }
    }

    @Inject(
            method = "getResultForPlayer(Lnet/minecraft/world/entity/player/Player;)Lnet/minecraft/world/item/ItemStack;",
            at = @At("HEAD"),
            remap = false,
            require = 1)
    private void oalgocraft$tinkersPreparePlayerRecipeForResult(
            Player player,
            CallbackInfoReturnable<ItemStack> cir) {
        CraftingConflictManager.onTinkersPrepareRecipeForPlayer(this, player);
    }

    @Inject(
            method = "takeResult(Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/world/item/ItemStack;I)V",
            at = @At("HEAD"),
            remap = false,
            require = 1)
    private void oalgocraft$tinkersPreparePlayerRecipeForTake(
            Player player,
            ItemStack result,
            int amountCrafted,
            CallbackInfo ci) {
        CraftingConflictManager.onTinkersPrepareRecipeForPlayer(this, player);
    }

    @Inject(
            method = "setItem(ILnet/minecraft/world/item/ItemStack;)V",
            at = @At("TAIL"),
            remap = false,
            require = 1)
    private void oalgocraft$tinkersClearEmptyConflict(int slot, ItemStack stack, CallbackInfo ci) {
        CraftingConflictManager.onTinkersSlotUpdated(this);
    }
}
