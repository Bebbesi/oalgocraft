package com.oalgocraft.client.mixin;

import com.oalgocraft.client.render.GuiModelPass;
import org.spongepowered.asm.mixin.Dynamic;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.ModifyArg;

/**
 * Create's block models already have their shading in the vertex colour, so they come without normals and get one that
 * points up, which means full light. In menus up is the other way, and the same normal left them at 40% light.
 */
@Pseudo
@Mixin(
        targets = "com.simibubi.create.foundation.render.CreateSubmitNodeBufferSource$RecordingVertexConsumer",
        remap = false
)
public abstract class CreateGuiNormalMixin {
    @Dynamic("Added by a jar patch of Create-Suite")
    @ModifyArg(
            method = "oalgo$fillMissingVertexElements",
            at = @At(
                    value = "INVOKE",
                    target = "Lcom/mojang/blaze3d/vertex/VertexConsumer;setNormal(FFF)Lcom/mojang/blaze3d/vertex/VertexConsumer;"
            ),
            index = 1,
            remap = false,
            require = 0
    )
    private static float oalgo$pointToTheLight(float up) {
        return GuiModelPass.isActive() ? -up : up;
    }
}
