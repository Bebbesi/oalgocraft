package com.oalgocraft.core.mixin;

import com.illusivesoulworks.polymorph.common.network.client.CPacketPlayerRecipeSelection;
import com.oalgocraft.core.crafting.CraftingConflictManager;
import net.minecraft.server.level.ServerPlayer;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/**
 * Bridges Polymorph's {@code CPacketPlayerRecipeSelection} (sent by JEI {@code +} transfer via
 * {@code PolymorphJeiPlugin} as well as Polymorph widgets) into {@link CraftingConflictManager}
 * so clicking JEI {@code +} for a colliding recipe immediately selects that exact output.
 * Gated by {@code OalgoMixinPlugin}.
 */
@Pseudo
@Mixin(targets = "com.illusivesoulworks.polymorph.common.network.client.CPacketPlayerRecipeSelection", remap = false)
public abstract class PolymorphSelectionConflictMixin {
    @Inject(
            method = "handle(Lcom/illusivesoulworks/polymorph/common/network/client/CPacketPlayerRecipeSelection;Lnet/minecraft/server/level/ServerPlayer;)V",
            at = @At("HEAD"),
            remap = false,
            require = 1)
    private static void oalgocraft$honorPolymorphRecipeSelection(
            CPacketPlayerRecipeSelection packet,
            ServerPlayer player,
            CallbackInfo ci) {
        if (packet != null && packet.recipe() != null && player != null) {
            CraftingConflictManager.onPolymorphRecipeSelected(player, packet.recipe());
        }
    }
}
