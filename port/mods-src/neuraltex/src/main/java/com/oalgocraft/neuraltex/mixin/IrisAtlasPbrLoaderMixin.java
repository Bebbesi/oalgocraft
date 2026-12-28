package com.oalgocraft.neuraltex.mixin;

import com.mojang.blaze3d.platform.NativeImage;
import com.oalgocraft.neuraltex.config.NeuralTexConfig;
import com.oalgocraft.neuraltex.pipeline.HybridTexturePipeline;
import com.oalgocraft.neuraltex.pipeline.TextureMaterialTriple;
import net.irisshaders.iris.pbr.loader.AtlasPBRLoader;
import net.irisshaders.iris.pbr.texture.PBRType;
import net.minecraft.client.renderer.texture.TextureAtlas;
import net.minecraft.client.renderer.texture.TextureAtlasSprite;
import net.minecraft.client.resources.metadata.animation.FrameSize;
import net.minecraft.resources.Identifier;
import net.minecraft.server.packs.resources.ResourceManager;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

import java.util.Optional;

/**
 * Feeds our generated 256x256 LabPBR 1.3 Normal/AO/Height ({@code _n}) and Specular/Smoothness/F0/Porosity/SSS/Emissive
 * ({@code _s}) textures directly into Iris 1.12.5's Vulkan {@code PBRAtlasTexture} builder whenever no manual
 * resourcepack PBR override exists for a block sprite.
 */
@Pseudo
@Mixin(value = AtlasPBRLoader.class, remap = false)
public abstract class IrisAtlasPbrLoaderMixin {

    @Inject(
            method = "createPBRSprite(Lnet/minecraft/client/renderer/texture/TextureAtlasSprite;Lnet/minecraft/server/packs/resources/ResourceManager;Lnet/minecraft/client/renderer/texture/TextureAtlas;IIILnet/irisshaders/iris/pbr/texture/PBRType;)Lnet/irisshaders/iris/pbr/loader/AtlasPBRLoader$PBRTextureAtlasSprite;",
            at = @At("RETURN"),
            cancellable = true,
            require = 0)
    private void neuraltex$supplySynthesizedLabPbr(
            TextureAtlasSprite sprite,
            ResourceManager resourceManager,
            TextureAtlas atlas,
            int atlasWidth,
            int atlasHeight,
            int mipLevel,
            PBRType pbrType,
            CallbackInfoReturnable<AtlasPBRLoader.PBRTextureAtlasSprite> cir) {

        // Respect explicit user resourcepack PBR overrides if Iris already found one
        if (cir.getReturnValue() != null) {
            return;
        }
        NeuralTexConfig cfg = NeuralTexConfig.get();
        if (!cfg.enabled || cfg.mode == NeuralTexConfig.Mode.OFF) {
            return;
        }
        HybridTexturePipeline pipe = HybridTexturePipeline.getIfInitialized();
        if (pipe == null || sprite == null || sprite.contents() == null) {
            return;
        }

        Identifier spriteId = sprite.contents().name();
        TextureMaterialTriple triple = pipe.getRegisteredPbr(spriteId.toString());
        if (triple == null) {
            return;
        }

        int sw = sprite.contents().width();
        int sh = sprite.contents().height();
        if (triple.width != sw || triple.height != sh) {
            return;
        }

        int[] pixels = (pbrType == PBRType.NORMAL) ? triple.normalArgb : triple.specularArgb;
        NativeImage img = new NativeImage(NativeImage.Format.RGBA, sw, sh, false);
        for (int y = 0; y < sh; y++) {
            int row = y * sw;
            for (int x = 0; x < sw; x++) {
                img.setPixel(x, y, pixels[row + x]);
            }
        }

        Identifier pbrId = Identifier.fromNamespaceAndPath(
                spriteId.getNamespace(), spriteId.getPath() + pbrType.getSuffix());
        AtlasPBRLoader.PBRSpriteContents contents = new AtlasPBRLoader.PBRSpriteContents(
                pbrId,
                new FrameSize(sw, sh),
                img,
                Optional.empty(),
                Optional.empty(),
                pbrType);
        try {
            contents.increaseMipLevel(mipLevel);
            AtlasPBRLoader.PBRTextureAtlasSprite pbrSprite = new AtlasPBRLoader.PBRTextureAtlasSprite(
                    atlas.location(),
                    contents,
                    atlasWidth,
                    atlasHeight,
                    sprite.getX(),
                    sprite.getY(),
                    sprite);
            cir.setReturnValue(pbrSprite);
        } catch (Throwable t) {
            contents.close();
        }
    }
}
