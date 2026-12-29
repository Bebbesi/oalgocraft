package com.oalgocraft.client.mixin;

import net.minecraft.client.Minecraft;
import net.minecraft.client.renderer.CubeMap;
import net.minecraft.resources.Identifier;
import org.spongepowered.asm.mixin.Final;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/**
 * Ensures the cubemap panorama texture is uploaded to the GPU before {@link CubeMap#render(float, float)}
 * opens a Vulkan {@code RenderPass}. Under RenderPearl/Vulkan, calling {@code TextureManager.getTexture}
 * for an unuploaded texture (e.g. a Cumulus/Aether panorama) inside an active {@code RenderPass} triggers
 * {@code NativeImage.writeToGpuTexture} -> {@code FrontendCommandEncoder.writeToTexture} and throws
 * {@code IllegalStateException: Close the existing render pass before performing additional commands}.
 */
@Mixin(CubeMap.class)
public abstract class CubeMapPreloadMixin {
    @Shadow
    @Final
    private Identifier location;

    @Inject(method = "render(FF)V", at = @At("HEAD"))
    private void oalgocraft$preloadCubeMapTexture(float xRot, float yRot, CallbackInfo ci) {
        Minecraft mc = Minecraft.getInstance();
        if (mc != null && this.location != null && mc.getTextureManager() != null) {
            mc.getTextureManager().getTexture(this.location);
        }
    }
}
