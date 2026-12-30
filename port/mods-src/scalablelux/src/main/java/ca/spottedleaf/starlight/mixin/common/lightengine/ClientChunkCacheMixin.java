package ca.spottedleaf.starlight.mixin.common.lightengine;

import ca.spottedleaf.starlight.common.light.vanillainterface.BaseLevelLightEngineVanillaInterface;
import com.llamalad7.mixinextras.injector.wrapoperation.Operation;
import com.llamalad7.mixinextras.injector.wrapoperation.WrapOperation;
import net.minecraft.client.multiplayer.ClientChunkCache;
import net.minecraft.world.level.chunk.LightChunkGetter;
import net.minecraft.world.level.lighting.LevelLightEngine;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;

@Mixin(ClientChunkCache.class)
public class ClientChunkCacheMixin {
    @WrapOperation(
            method = "<init>",
            at = @At(
                    value = "NEW",
                    target = "(Lnet/minecraft/world/level/chunk/LightChunkGetter;ZZ)Lnet/minecraft/world/level/lighting/LevelLightEngine;"
            )
    )
    private LevelLightEngine wrapLightEngine(
            LightChunkGetter chunkSource,
            boolean hasBlockLight,
            boolean hasSkyLight,
            Operation<LevelLightEngine> original
    ) {
        return new BaseLevelLightEngineVanillaInterface(chunkSource, hasBlockLight, hasSkyLight);
    }
}
