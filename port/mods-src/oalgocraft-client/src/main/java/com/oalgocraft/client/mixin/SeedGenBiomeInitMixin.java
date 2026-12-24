package com.oalgocraft.client.mixin;

import com.oalgocraft.client.dh.SeedGenBiomeInitHelper;
import mobius.seedrenderer.dh.WorldBasis;
import net.minecraft.resources.Identifier;
import net.minecraft.resources.ResourceKey;
import net.minecraft.world.level.Level;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/**
 * Hooks {@code WorldBasis.fromSeed} (which runs AFTER SeedGen's worldgen fingerprint handshake
 * succeeds) to initialize TerraBlender, Blueprint {@code ModdedBiomeSource}, and Biolith on the
 * client-side {@link WorldBasis} so distant LOD biomes match the server's modded biome source.
 */
@Mixin(value = WorldBasis.class, remap = false)
public abstract class SeedGenBiomeInitMixin {
    @Inject(
            method = "fromSeed(Lnet/minecraft/resources/ResourceKey;JLnet/minecraft/resources/Identifier;)Lmobius/seedrenderer/dh/WorldBasis;",
            at = @At("RETURN"),
            cancellable = true,
            remap = false,
            require = 0
    )
    private static void oalgocraft$initClientModdedBiomes(
            ResourceKey<Level> dimension,
            long seed,
            Identifier worldType,
            CallbackInfoReturnable<WorldBasis> cir) {
        WorldBasis basis = cir.getReturnValue();
        if (basis == null) {
            return;
        }
        WorldBasis updated = SeedGenBiomeInitHelper.initializeClientBiomes(basis);
        if (updated != null && updated != basis) {
            cir.setReturnValue(updated);
        }
    }
}
