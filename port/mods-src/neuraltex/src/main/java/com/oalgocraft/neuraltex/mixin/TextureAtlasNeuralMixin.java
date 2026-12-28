package com.oalgocraft.neuraltex.mixin;

import com.oalgocraft.neuraltex.pipeline.DynamicLodStreamingManager;
import net.minecraft.client.renderer.texture.SpriteLoader;
import net.minecraft.client.renderer.texture.TextureAtlas;
import net.minecraft.resources.Identifier;
import org.spongepowered.asm.mixin.Final;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/**
 * Attaches the live Vulkan {@code blocks.png} {@link TextureAtlas} to {@link DynamicLodStreamingManager}
 * right after upload so runtime distance-based dynamic LOD updates write directly to the active GPU atlas.
 */
@Mixin(TextureAtlas.class)
public abstract class TextureAtlasNeuralMixin {
    @Shadow
    @Final
    private Identifier location;

    @Inject(method = "upload(Lnet/minecraft/client/renderer/texture/SpriteLoader$Preparations;)V", at = @At("TAIL"))
    private void neuraltex$onAtlasUploaded(SpriteLoader.Preparations preparations, CallbackInfo ci) {
        if (TextureAtlas.LOCATION_BLOCKS.equals(this.location)) {
            DynamicLodStreamingManager.get().attachBlocksAtlas((TextureAtlas) (Object) this);
        }
    }
}
