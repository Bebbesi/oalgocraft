package com.oalgocraft.core.mixin;

import com.oalgocraft.core.crafting.CraftingConflictManager;
import net.minecraft.world.Container;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.inventory.AbstractCraftingMenu;
import org.spongepowered.asm.mixin.Final;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/**
 * Routes Curios's 2x2 inventory {@code CuriosMenu.slotsChanged} through {@link CraftingConflictManager}.
 * Curios extends {@link AbstractCraftingMenu} (so FastWorkbench replaces its output slot with
 * {@code CraftResultSlotExt} whose {@code set()} is a no-op) yet bypassed
 * {@code CraftingMenu.slotChangedCraftingGrid}, breaking both conflict selection and client output sync.
 * Gated by {@code OalgoMixinPlugin}.
 */
@Pseudo
@Mixin(targets = "top.theillusivec4.curios.common.inventory.container.CuriosMenu", remap = false)
public abstract class CuriosMenuConflictMixin {
    @Shadow(remap = false)
    @Final
    public Player player;

    @Inject(method = "slotsChanged(Lnet/minecraft/world/Container;)V", at = @At("HEAD"), cancellable = true, remap = false, require = 1)
    private void oalgocraft$curiosConflictSlotsChanged(Container container, CallbackInfo ci) {
        if (CraftingConflictManager.onAbstractCraftingMenuSlotsChanged(
                (AbstractCraftingMenu) (Object) this, this.player)) {
            ci.cancel();
        }
    }
}
