package com.oalgocraft.core.mixin.client;

import com.oalgocraft.core.client.PlayerSkinResolver;
import java.util.UUID;
import net.minecraft.world.entity.player.PlayerSkin;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/**
 * Redirects Gravestone's {@code PlayerSkins.getSkin(UUID)} through {@link PlayerSkinResolver} so
 * graves display real SkinRestorer / Mojang player skins instead of default Alex/Steve skulls on
 * offline-mode servers.
 */
@Pseudo
@Mixin(targets = "de.maxhenkel.gravestone.corelib.client.PlayerSkins", remap = false)
public abstract class GravestonePlayerSkinsMixin {
    @Inject(
            method = "getSkin(Ljava/util/UUID;)Lnet/minecraft/world/entity/player/PlayerSkin;",
            at = @At("HEAD"),
            cancellable = true,
            remap = false,
            require = 0)
    private static void oalgocraft$resolveOfflineModeSkin(UUID uuid, CallbackInfoReturnable<PlayerSkin> cir) {
        if (uuid == null) {
            return;
        }
        cir.setReturnValue(PlayerSkinResolver.resolveSkin(uuid, null));
    }
}
