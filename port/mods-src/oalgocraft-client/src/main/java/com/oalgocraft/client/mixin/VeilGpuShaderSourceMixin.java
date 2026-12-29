package com.oalgocraft.client.mixin;

import com.oalgocraft.client.render.VeilShaderPathFallback;
import net.minecraft.resources.Identifier;
import net.minecraft.server.packs.resources.ResourceManager;
import org.spongepowered.asm.mixin.Final;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.ModifyVariable;

/**
 * Falls back to {@code shaders/<path>} when a caller passes a shader ID without the
 * {@code shaders/} prefix to Veil's {@code GpuShaderSource} (e.g. Simulated End Sea shaders
 * used in The Aether and The End).
 */
@Pseudo
@Mixin(targets = "foundry.veil.api.client.render.gpu.GpuShaderSource", remap = false)
public abstract class VeilGpuShaderSourceMixin {
    @Shadow
    @Final
    private ResourceManager resources;

    @ModifyVariable(
            method = "read(Lnet/minecraft/resources/Identifier;)Ljava/lang/String;",
            at = @At("HEAD"),
            argsOnly = true,
            require = 0)
    private Identifier oalgocraft$fallbackShadersPrefix(Identifier location) {
        return VeilShaderPathFallback.resolve(
                location, id -> this.resources != null && this.resources.getResource(id).isPresent());
    }
}
