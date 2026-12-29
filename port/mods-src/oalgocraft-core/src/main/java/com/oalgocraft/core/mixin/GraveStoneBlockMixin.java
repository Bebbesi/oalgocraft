package com.oalgocraft.core.mixin;

import com.oalgocraft.core.commands.DeathBackCommand;
import com.oalgocraft.core.compat.GravestoneCuriosSupport;
import de.maxhenkel.gravestone.corelib.death.Death;
import net.minecraft.core.NonNullList;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.ItemStack;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/**
 * Restores Curios items from {@code Death.getAdditionalItems()} back into the player's Curios slots before Gravestone
 * dumps {@code additionalItems} into the regular inventory, and marks the owner's {@code /back} entry consumed when
 * their gravestone is recovered. Gated by {@code OalgoMixinPlugin} when Gravestone is absent.
 */
@Pseudo
@Mixin(targets = "de.maxhenkel.gravestone.blocks.GraveStoneBlock", remap = false)
public abstract class GraveStoneBlockMixin {
    @Inject(
            method = "fillPlayerInventory(Lnet/minecraft/world/entity/player/Player;Lde/maxhenkel/gravestone/corelib/death/Death;)Lnet/minecraft/core/NonNullList;",
            at = @At("HEAD"),
            remap = false,
            require = 1)
    private void oalgocraft$restoreCuriosOnBreak(
            Player player, Death death, CallbackInfoReturnable<NonNullList<ItemStack>> cir) {
        if (player == null || death == null) return;
        GravestoneCuriosSupport.restoreCuriosFromDeath(player, death.getId(), death.getAdditionalItems());
        DeathBackCommand.onGravestoneBroken(player, death.getPlayerUUID(), death.getId());
    }
}
