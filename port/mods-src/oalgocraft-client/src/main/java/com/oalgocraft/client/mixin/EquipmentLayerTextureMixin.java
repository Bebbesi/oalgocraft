package com.oalgocraft.client.mixin;

import java.util.concurrent.ConcurrentHashMap;
import net.minecraft.client.resources.model.EquipmentClientInfo;
import net.minecraft.resources.Identifier;
import org.spongepowered.asm.mixin.Final;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/**
 * Lets the files in {@code assets/<mod>/equipment} name a texture by its full path. Many mods still have their armor
 * textures in {@code textures/models/armor}, where Minecraft no longer looks.
 */
@Mixin(EquipmentClientInfo.Layer.class)
abstract class EquipmentLayerTextureMixin {
    @Unique
    private static final int OALGOCRAFT$MAX_CACHE = 256;
    @Unique
    private static final ConcurrentHashMap<Identifier, Identifier> OALGOCRAFT$PNG_CACHE = new ConcurrentHashMap<>();

    @Shadow
    @Final
    private Identifier textureId;

    @Inject(method = "getTextureLocation", at = @At("HEAD"), cancellable = true)
    private void oalgocraft$fullPath(EquipmentClientInfo.LayerType type, CallbackInfoReturnable<Identifier> result) {
        Identifier id = this.textureId;
        if (id != null && id.getPath().startsWith("textures/")) {
            Identifier cached = OALGOCRAFT$PNG_CACHE.get(id);
            if (cached == null) {
                cached = id.withSuffix(".png");
                if (OALGOCRAFT$PNG_CACHE.size() < OALGOCRAFT$MAX_CACHE) {
                    OALGOCRAFT$PNG_CACHE.putIfAbsent(id, cached);
                }
            }
            result.setReturnValue(cached);
        }
    }
}
