package com.oalgocraft.client.mixin;

import com.oalgocraft.client.render.GuiModelPass;
import org.joml.Matrix4f;
import org.spongepowered.asm.mixin.Dynamic;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Redirect;

/**
 * Create's models reverse their quads when they are drawn mirrored, so that the front faces stay in front. That is
 * right in the level, but every model in a menu is mirrored and the menu's projection mirrors it back. There the
 * reversed quads show the inside of each block, so the check has to be the other way round.
 */
@Pseudo
@Mixin(targets = "net.createmod.catnip.api.client.render.ShadeSeparatingSuperByteBuffer", remap = false)
public abstract class CatnipGuiWindingMixin {
    @Dynamic("Added by patch_swarm_v21_create_schematics_ponder_26_4.py")
    @Redirect(
            method = "oalgo$prepareWinding",
            at = @At(value = "INVOKE", target = "Lorg/joml/Matrix4f;determinant()F"),
            remap = false,
            require = 0
    )
    private float oalgo$flipInMenus(Matrix4f transform) {
        return GuiModelPass.isActive() ? -transform.determinant() : transform.determinant();
    }
}
