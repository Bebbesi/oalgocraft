package com.oalgocraft.core.mixin;

import com.oalgocraft.core.events.CoreEvents;
import com.oalgocraft.core.rules.ContainerAgeLock;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.inventory.AbstractContainerMenu;
import net.minecraft.world.inventory.ContainerInput;
import net.minecraft.world.item.ItemStack;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

@Mixin(AbstractContainerMenu.class)
public abstract class AbstractContainerMenuMixin {
    @Shadow public abstract ItemStack getCarried();

    @Inject(method = "clicked", at = @At("HEAD"), cancellable = true)
    private void oalgocraft$blockLockedContainerTransfers(int slotId, int button, ContainerInput clickType, Player player, CallbackInfo ci) {
        AbstractContainerMenu self = (AbstractContainerMenu) (Object) this;
        if (ContainerAgeLock.shouldCancelClick(self, slotId, button, clickType, player, getCarried())) {
            ci.cancel();
            if (player instanceof ServerPlayer serverPlayer) {
                CoreEvents.notifyLocked(serverPlayer);
            }
        }
    }
}
