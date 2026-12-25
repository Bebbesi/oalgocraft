package com.oalgocraft.core.mixin;

import committee.nova.mods.avaritia.init.config.ModConfig;
import java.util.List;
import net.minecraft.core.BlockPos;
import net.minecraft.world.level.Level;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Coerce;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/**
 * The Infinity Axe breaks the first blocks of the tree up to {@code axe_chain_count}, but first it collected every log
 * and leaf block that touches the tree. In a forest that is the whole forest, and the server froze.
 */
@Pseudo
@Mixin(targets = "committee.nova.mods.avaritia.util.ToolUtils", remap = false)
abstract class InfinityAxeMixin {
    @Inject(method = "collectLogs", at = @At("HEAD"), cancellable = true)
    private static void oalgocraft$stopAtLimit(Level level, BlockPos pos, @Coerce List<BlockPos> found,
                                               CallbackInfo info) {
        if (found.size() >= ModConfig.axeChainCount.get()) info.cancel();
    }
}
