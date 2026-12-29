package com.oalgocraft.core.mixin;

import appeng.helpers.InventoryAction;
import com.oalgocraft.core.events.CoreEvents;
import com.oalgocraft.core.rules.ContainerAgeLock;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.inventory.Slot;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/**
 * Blocks Age-locked crafting inside AE2 Crafting Terminals.
 *
 * <p>AE2's {@code AEBaseMenu.doAction} dispatches {@code CRAFT_ITEM}/{@code CRAFT_STACK}/
 * {@code CRAFT_SHIFT}/{@code CRAFT_ALL} directly to {@code CraftingTermSlot.doClick}, bypassing
 * vanilla's {@code AbstractContainerMenu.clicked} (and therefore {@link AbstractContainerMenuMixin}).
 * Gated via {@link com.oalgocraft.core.OalgoMixinPlugin} so packs without AE2 skip this mixin cleanly.
 */
@Pseudo
@Mixin(targets = "appeng.menu.slot.CraftingTermSlot", remap = false)
public abstract class Ae2CraftingTermSlotMixin {

    @Inject(
            method = "doClick(Lappeng/helpers/InventoryAction;Lnet/minecraft/world/entity/player/Player;)V",
            at = @At("HEAD"),
            cancellable = true,
            remap = false)
    private void oalgocraft$blockLockedAe2Craft(InventoryAction action, Player player, CallbackInfo ci) {
        if (ContainerAgeLock.shouldCancelDirectCraftSlot((Slot) (Object) this, player)) {
            ci.cancel();
            if (player instanceof ServerPlayer serverPlayer) {
                CoreEvents.notifyLocked(serverPlayer);
            }
        }
    }
}
