package com.oalgocraft.core.mixin;

import com.oalgocraft.core.crafting.CraftingConflictManager;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.Container;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.inventory.AbstractContainerMenu;
import net.minecraft.world.inventory.ContainerLevelAccess;
import net.minecraft.world.inventory.CraftingContainer;
import net.minecraft.world.inventory.ResultContainer;
import org.spongepowered.asm.mixin.Final;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/**
 * Integrates sticky crafting conflict resolution into Immersive Engineering's Engineer's Workbench
 * / Crafting Table ({@code CraftingTableMenu}). Gated by {@code OalgoMixinPlugin}.
 */
@Pseudo
@Mixin(targets = "blusunrize.immersiveengineering.common.gui.CraftingTableMenu", remap = false)
public abstract class IeCraftingTableMenuConflictMixin {
    @Shadow(remap = false)
    @Final
    private CraftingContainer craftingInventory;

    @Shadow(remap = false)
    @Final
    private ResultContainer craftResultInventory;

    @Shadow(remap = false)
    @Final
    private Player player;

    @Shadow(remap = false)
    @Final
    private ContainerLevelAccess access;

    @Inject(method = "slotsChanged(Lnet/minecraft/world/Container;)V", at = @At("HEAD"), cancellable = true, remap = false, require = 1)
    private void oalgocraft$ieCraftingTableConflictSlotsChanged(Container container, CallbackInfo ci) {
        AbstractContainerMenu self = (AbstractContainerMenu) (Object) this;
        this.access.execute((level, pos) -> {
            if (level instanceof ServerLevel serverLevel) {
                CraftingConflictManager.onVanillaSlotChanged(
                        self, serverLevel, this.player, this.craftingInventory, this.craftResultInventory, null);
            }
        });
        ci.cancel();
    }
}
