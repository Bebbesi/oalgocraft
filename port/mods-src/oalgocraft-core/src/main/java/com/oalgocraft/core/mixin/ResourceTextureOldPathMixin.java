package com.oalgocraft.core.mixin;

import com.oalgocraft.core.resources.TexturePaths;
import net.minecraft.core.ClientAsset;
import net.minecraft.resources.Identifier;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.ModifyVariable;

/**
 * Many mods still give the background of their advancement tab as {@code textures/block/x.png}. Minecraft adds the
 * folder and the ending itself now, so it looked for {@code textures/textures/block/x.png.png} and showed the pink and
 * black texture.
 */
@Mixin(ClientAsset.ResourceTexture.class)
public abstract class ResourceTextureOldPathMixin {
    @ModifyVariable(method = "<init>(Lnet/minecraft/resources/Identifier;)V", at = @At("HEAD"), argsOnly = true)
    private static Identifier oalgocraft$acceptOldPath(Identifier id) {
        return id.withPath(TexturePaths.withoutFolderAndEnding(id.getPath()));
    }
}
