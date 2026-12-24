package com.oalgocraft.client.mixin;

import com.oalgocraft.client.adastra.AdAstraRenderers;
import net.minecraft.resources.Identifier;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.ModifyArg;

/** The class that registers the empty renderers for the block entities of Ad Astra. */
@Pseudo
@Mixin(targets = "earth.terrarium.adastra.client.compat264.Pass38ClientCompat$3", remap = false)
abstract class AdAstraBlockRenderersMixin {
    @ModifyArg(method = "register", index = 1, at = @At(value = "INVOKE", target =
            "Lnet/neoforged/neoforge/registries/RegisterEvent$RegisterHelper;"
            + "register(Lnet/minecraft/resources/Identifier;Ljava/lang/Object;)V"))
    private Object oalgocraft$realRenderer(Identifier type, Object empty) {
        Object renderer = AdAstraRenderers.blockEntity(type);
        return renderer == null ? empty : renderer;
    }
}
