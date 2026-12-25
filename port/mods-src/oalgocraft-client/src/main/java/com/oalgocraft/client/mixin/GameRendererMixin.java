package com.oalgocraft.client.mixin;

import com.oalgocraft.client.render.EndOfFramePostEffectGuard;
import java.util.Set;
import net.minecraft.client.Minecraft;
import net.minecraft.client.renderer.GameRenderer;
import net.minecraft.client.renderer.ShaderManager;
import net.minecraft.resources.Identifier;
import org.spongepowered.asm.mixin.Final;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Redirect;

/**
 * Avoids the spurious {@code ShaderManager: Requested post effect does not exist: minecraft:end_of_frame}
 * warning logged on the first world frame after every MC 26.4 client boot and resource reload.
 * Vanilla {@link GameRenderer#update} always appends {@code END_OF_FRAME_POST_EFFECT} even though MC 26.4
 * ships no {@code assets/minecraft/post_effect/end_of_frame.json}. When a resource pack does provide it,
 * validation proceeds normally.
 */
@Mixin(GameRenderer.class)
public abstract class GameRendererMixin {
    @Shadow
    @Final
    private Minecraft minecraft;

    @Redirect(
            method = "preparePostEffects",
            at = @At(
                    value = "INVOKE",
                    target =
                            "Lnet/minecraft/client/renderer/ShaderManager;isPostEffectValid(Lnet/minecraft/resources/Identifier;Ljava/util/Set;)Z"))
    private boolean oalgocraft$skipMissingEndOfFrame(
            ShaderManager shaderManager, Identifier id, Set<Identifier> allowedTargets) {
        if (EndOfFramePostEffectGuard.shouldSkipMissing(
                id,
                GameRenderer.END_OF_FRAME_POST_EFFECT,
                resourceId -> this.minecraft.getResourceManager().getResource(resourceId).isPresent())) {
            return false;
        }
        return shaderManager.isPostEffectValid(id, allowedTargets);
    }
}
