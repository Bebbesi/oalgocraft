package com.oalgocraft.playtest.mixin.profiler;

import com.oalgocraft.playtest.StartupProfiler;
import net.minecraft.network.Connection;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.server.network.CommonListenerCookie;
import net.minecraft.server.players.PlayerList;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

@Mixin(PlayerList.class)
public abstract class PlayerListMixin {
    @Unique
    private static final ThreadLocal<Long> oalgo$placeStart = new ThreadLocal<>();

    @Inject(method = "placeNewPlayer", at = @At("HEAD"))
    private void oalgo$onPlaceHead(Connection connection, ServerPlayer player, CommonListenerCookie cookie, CallbackInfo ci) {
        oalgo$placeStart.set(System.nanoTime());
    }

    @Inject(method = "placeNewPlayer", at = @At("RETURN"))
    private void oalgo$onPlaceReturn(Connection connection, ServerPlayer player, CommonListenerCookie cookie, CallbackInfo ci) {
        Long start = oalgo$placeStart.get();
        oalgo$placeStart.remove();
        if (start != null && player != null) {
            StartupProfiler.recordAlways("place_new_player", player.getGameProfile().name(), System.nanoTime() - start);
        }
    }
}
