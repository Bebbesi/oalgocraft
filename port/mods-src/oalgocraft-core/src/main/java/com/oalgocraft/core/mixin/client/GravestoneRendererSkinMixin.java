package com.oalgocraft.core.mixin.client;

import com.oalgocraft.core.client.PlayerSkinResolver;
import de.maxhenkel.gravestone.corelib.death.Death;
import de.maxhenkel.gravestone.tileentity.GraveStoneTileEntity;
import de.maxhenkel.gravestone.tileentity.render.GravestoneRenderState;
import net.minecraft.client.renderer.feature.ModelFeatureRenderer;
import net.minecraft.world.phys.Vec3;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/**
 * Records {@code Death.getPlayerUUID()} -> {@code Death.getPlayerName()} during gravestone render
 * extraction so {@link GravestonePlayerSkinsMixin} can resolve real skins on offline-mode servers.
 */
@Pseudo
@Mixin(targets = "de.maxhenkel.gravestone.tileentity.render.GravestoneRenderer", remap = false)
public abstract class GravestoneRendererSkinMixin {
    @Inject(
            method = "extractRenderState(Lde/maxhenkel/gravestone/tileentity/GraveStoneTileEntity;Lde/maxhenkel/gravestone/tileentity/render/GravestoneRenderState;FLnet/minecraft/world/phys/Vec3;Lnet/minecraft/client/renderer/feature/ModelFeatureRenderer$CrumblingOverlay;)V",
            at = @At("HEAD"),
            remap = false,
            require = 0)
    private void oalgocraft$rememberGravestoneOwner(
            GraveStoneTileEntity tileEntity,
            GravestoneRenderState state,
            float partialTick,
            Vec3 cameraPos,
            ModelFeatureRenderer.CrumblingOverlay crumblingOverlay,
            CallbackInfo ci) {
        if (tileEntity == null) {
            return;
        }
        Death death = tileEntity.getDeath();
        if (death != null) {
            PlayerSkinResolver.rememberName(death.getPlayerUUID(), death.getPlayerName());
        }
    }
}
