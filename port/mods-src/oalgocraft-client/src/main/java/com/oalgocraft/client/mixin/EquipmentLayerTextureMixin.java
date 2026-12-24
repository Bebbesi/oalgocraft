package com.oalgocraft.client.mixin;

import net.minecraft.client.resources.model.EquipmentClientInfo;
import net.minecraft.resources.Identifier;
import org.spongepowered.asm.mixin.Final;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/**
 * Lets the files in {@code assets/<mod>/equipment} name a texture by its full path. Many mods still have their armor
 * textures in {@code textures/models/armor}, where Minecraft no longer looks.
 */
@Mixin(EquipmentClientInfo.Layer.class)
abstract class EquipmentLayerTextureMixin {
    @Shadow
    @Final
    private Identifier textureId;

    @Inject(method = "getTextureLocation", at = @At("HEAD"), cancellable = true)
    private void oalgocraft$fullPath(EquipmentClientInfo.LayerType type, CallbackInfoReturnable<Identifier> result) {
        if (this.textureId.getPath().startsWith("textures/")) result.setReturnValue(this.textureId.withSuffix(".png"));
    }
}
