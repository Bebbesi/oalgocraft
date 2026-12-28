package com.oalgocraft.core.mixin;

import com.oalgocraft.core.util.SimulatedBurnTimeGuard;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.level.Level;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/**
 * Prevents {@code NullPointerException} in Create Aeronautics'
 * {@code NeoForgeSimItemService.getBurnTime(Level, ItemStack)}, which passes {@code null} as the
 * {@link net.minecraft.world.level.storage.loot.LootContext} to {@code ResolvableInt.get(null, 0)}.
 */
@Pseudo
@Mixin(targets = "dev.simulated_team.simulated.neoforge.service.NeoForgeSimItemService", remap = false)
public abstract class SimulatedBurnTimeMixin {
    @Inject(
            method = "getBurnTime(Lnet/minecraft/world/level/Level;Lnet/minecraft/world/item/ItemStack;)I",
            at = @At("HEAD"),
            cancellable = true,
            require = 0)
    private void oalgo$safeGetBurnTime(Level level, ItemStack stack, CallbackInfoReturnable<Integer> cir) {
        cir.setReturnValue(SimulatedBurnTimeGuard.resolveBurnTime(level, stack));
    }
}
