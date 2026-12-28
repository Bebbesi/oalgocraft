package net.irisshaders.iris.pbr.loader;

import com.mojang.blaze3d.platform.NativeImage;
import net.irisshaders.iris.pbr.texture.PBRType;
import net.minecraft.client.renderer.texture.SpriteContents;
import net.minecraft.client.renderer.texture.TextureAtlas;
import net.minecraft.client.renderer.texture.TextureAtlasSprite;
import net.minecraft.client.resources.metadata.animation.AnimationMetadataSection;
import net.minecraft.client.resources.metadata.animation.FrameSize;
import net.minecraft.client.resources.metadata.texture.TextureMetadataSection;
import net.minecraft.resources.Identifier;
import net.minecraft.server.packs.resources.ResourceManager;

import java.util.Optional;

public class AtlasPBRLoader {
    protected PBRTextureAtlasSprite createPBRSprite(
            TextureAtlasSprite sprite,
            ResourceManager resourceManager,
            TextureAtlas atlas,
            int atlasWidth,
            int atlasHeight,
            int mipLevel,
            PBRType pbrType) {
        throw new UnsupportedOperationException("Compile-only stub");
    }

    public static class PBRSpriteContents extends SpriteContents {
        protected final PBRType pbrType;

        public PBRSpriteContents(
                Identifier name,
                FrameSize frameSize,
                NativeImage image,
                Optional<AnimationMetadataSection> anim,
                Optional<TextureMetadataSection> texMeta,
                PBRType pbrType) {
            super(name, frameSize, image);
            this.pbrType = pbrType;
        }
    }

    public static class PBRTextureAtlasSprite extends TextureAtlasSprite {
        protected final TextureAtlasSprite baseSprite;

        public PBRTextureAtlasSprite(
                Identifier atlasLocation,
                PBRSpriteContents contents,
                int atlasWidth,
                int atlasHeight,
                int x,
                int y,
                TextureAtlasSprite baseSprite) {
            super(atlasLocation, contents, atlasWidth, atlasHeight, x, y, 0);
            this.baseSprite = baseSprite;
        }
    }
}
