package com.oalgocraft.core.mixin;

import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.level.border.WorldBorder;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/**
 * Caches each {@link ServerLevel}'s singleton {@link WorldBorder} after its initial
 * {@code applyInitialSettings(gameTime)} call so hot callers avoid repeated
 * {@code SavedDataStorage.computeIfAbsent(WorldBorder.TYPE)} map lookups on every query
 * (measured at 1.60% active server CPU via {@code SavedDataStorage.computeIfAbsent} in Spark).
 *
 * <p>Cleared on {@link ServerLevel#close()} so unloaded worlds are never retained.
 * Kill-switch: {@code -Doalgocraft.worldborder_cache=false}.
 */
@Mixin(ServerLevel.class)
public abstract class ServerLevelWorldBorderCacheMixin {
    @Unique
    private static final boolean OALGO$ENABLED =
            !"false".equalsIgnoreCase(System.getProperty("oalgocraft.worldborder_cache", "true"));

    @Unique
    private volatile WorldBorder oalgo$cachedWorldBorder;

    @Inject(method = "getWorldBorder()Lnet/minecraft/world/level/border/WorldBorder;", at = @At("HEAD"), cancellable = true)
    private void oalgo$getCachedWorldBorder(CallbackInfoReturnable<WorldBorder> cir) {
        if (!OALGO$ENABLED) {
            return;
        }
        WorldBorder cached = this.oalgo$cachedWorldBorder;
        if (cached != null) {
            cir.setReturnValue(cached);
        }
    }

    @Inject(method = "getWorldBorder()Lnet/minecraft/world/level/border/WorldBorder;", at = @At("RETURN"))
    private void oalgo$storeCachedWorldBorder(CallbackInfoReturnable<WorldBorder> cir) {
        if (!OALGO$ENABLED) {
            return;
        }
        WorldBorder border = cir.getReturnValue();
        if (border != null && this.oalgo$cachedWorldBorder != border) {
            this.oalgo$cachedWorldBorder = border;
        }
    }

    @Inject(method = "close()V", at = @At("HEAD"))
    private void oalgo$clearCachedWorldBorder(CallbackInfo ci) {
        this.oalgo$cachedWorldBorder = null;
    }
}
