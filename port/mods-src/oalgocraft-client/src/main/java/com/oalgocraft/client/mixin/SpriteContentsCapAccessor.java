package com.oalgocraft.client.mixin;

import java.util.List;
import net.minecraft.client.renderer.texture.MipmapStrategy;
import net.minecraft.client.renderer.texture.SpriteContents;
import net.minecraft.server.packs.metadata.MetadataSectionType;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.gen.Accessor;

/**
 * Read-only accessor for rebuilding oversized non-animated vanilla {@link SpriteContents} in
 * {@code SpriteLoader.stitch} without losing metadata or mipmap settings.
 */
@Mixin(SpriteContents.class)
public interface SpriteContentsCapAccessor {
    @Accessor("additionalMetadata")
    List<MetadataSectionType.WithValue<?>> oalgocraft$getAdditionalMetadata();

    @Accessor("mipmapStrategy")
    MipmapStrategy oalgocraft$getMipmapStrategy();

    @Accessor("alphaCutoffBias")
    float oalgocraft$getAlphaCutoffBias();
}
