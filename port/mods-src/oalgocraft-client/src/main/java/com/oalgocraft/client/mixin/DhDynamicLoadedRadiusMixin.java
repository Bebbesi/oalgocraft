package com.oalgocraft.client.mixin;

import com.oalgocraft.client.dh.DhHorizonPolicy;
import com.seibel.distanthorizons.core.util.RenderUtil;
import java.lang.ref.WeakReference;
import net.minecraft.client.Minecraft;
import net.minecraft.client.multiplayer.ClientChunkCache;
import net.minecraft.client.multiplayer.ClientLevel;
import net.minecraft.client.player.LocalPlayer;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/**
 * Eliminates the post-{@code /tp} white void moat around freshly loaded vanilla chunks while
 * preserving Distant Horizons' native {@code 0.90f} shaders-OFF overdraw protection once
 * chunks finish loading.
 *
 * <p>Probes 8 rays (4 cardinal + 4 diagonal) via {@code ClientChunkCache#hasChunk} every
 * {@code 4} ticks (or immediately on player chunk / level change, {@code <0.002 ms}) to measure
 * {@code minLoadedRadius}. While {@code minLoadedRadius < optionsRD}, scales DH's near clip
 * plane down proportionally to {@code max(0, minLoadedRadius - 1)}; once all {@code optionsRD}
 * chunks are loaded, returns DH's native near clip value unchanged.
 */
@Mixin(value = RenderUtil.class, remap = false)
public abstract class DhDynamicLoadedRadiusMixin {
    @Unique
    private static final long OALGO$PROBE_INTERVAL_TICKS = 4L;

    @Unique
    private record Oalgo$ProbeCache(
            WeakReference<ClientLevel> levelRef,
            int pcx,
            int pcz,
            int optionsRd,
            long probeTick,
            int loadedRadius,
            boolean playerChunkLoaded) {}

    @Unique
    private static volatile Oalgo$ProbeCache oalgo$probeCache;

    @Inject(
            method = "getNearClipPlaneDistanceInBlocks(F)F",
            at = @At("RETURN"),
            cancellable = true,
            remap = false,
            require = 0
    )
    private static void oalgo$scaleNearClipToLoadedChunks(float overdrawPrevention, CallbackInfoReturnable<Float> cir) {
        Float nativeClipObj = cir.getReturnValue();
        if (nativeClipObj == null) {
            return;
        }
        float nativeClip = nativeClipObj;
        if (nativeClip <= DhHorizonPolicy.MIN_DYNAMIC_NEAR_CLIP_BLOCKS) {
            return;
        }

        Minecraft mc = Minecraft.getInstance();
        if (mc == null || mc.options == null) {
            return;
        }
        ClientLevel level = mc.level;
        LocalPlayer player = mc.player;
        if (level == null || player == null) {
            oalgo$probeCache = null;
            return;
        }

        int optionsRd = mc.options.getEffectiveRenderDistance();
        if (optionsRd <= 1) {
            return;
        }

        int pcx = player.getBlockX() >> 4;
        int pcz = player.getBlockZ() >> 4;
        long gameTime = level.getGameTime();

        Oalgo$ProbeCache cache = oalgo$probeCache;
        boolean sameLevel = cache != null && level == cache.levelRef().get();
        if (!sameLevel
                || pcx != cache.pcx()
                || pcz != cache.pcz()
                || optionsRd != cache.optionsRd()
                || Math.abs(gameTime - cache.probeTick()) >= OALGO$PROBE_INTERVAL_TICKS) {
            ClientChunkCache chunkSource = level.getChunkSource();
            boolean playerChunkLoaded = chunkSource != null && chunkSource.hasChunk(pcx, pcz);
            int loadedRadius = oalgo$probeSecondSmallestLoadedRadius(chunkSource, pcx, pcz, optionsRd);
            WeakReference<ClientLevel> levelRef = sameLevel ? cache.levelRef() : new WeakReference<>(level);
            cache = new Oalgo$ProbeCache(levelRef, pcx, pcz, optionsRd, gameTime, loadedRadius, playerChunkLoaded);
            oalgo$probeCache = cache;
        }

        float adjusted = DhHorizonPolicy.computeDynamicNearClip(
                nativeClip, optionsRd, cache.loadedRadius(), cache.playerChunkLoaded());
        if (adjusted != nativeClip) {
            cir.setReturnValue(adjusted);
        }
    }

    @Unique
    private static int oalgo$probeSecondSmallestLoadedRadius(
            ClientChunkCache chunkSource, int pcx, int pcz, int maxRd) {
        if (chunkSource == null) {
            return maxRd;
        }
        int[] dxs = DhHorizonPolicy.PROBE_RAY_DX;
        int[] dzs = DhHorizonPolicy.PROBE_RAY_DZ;
        int min1 = Integer.MAX_VALUE;
        int min2 = Integer.MAX_VALUE;
        for (int i = 0; i < dxs.length; i++) {
            int dx = dxs[i];
            int dz = dzs[i];
            int rayLoaded = 0;
            for (int r = 1; r <= maxRd; r++) {
                if (chunkSource.hasChunk(pcx + dx * r, pcz + dz * r)) {
                    rayLoaded = r;
                } else {
                    break;
                }
            }
            if (rayLoaded <= min1) {
                min2 = min1;
                min1 = rayLoaded;
            } else if (rayLoaded < min2) {
                min2 = rayLoaded;
            }
        }
        return min2 == Integer.MAX_VALUE ? 0 : min2;
    }
}
