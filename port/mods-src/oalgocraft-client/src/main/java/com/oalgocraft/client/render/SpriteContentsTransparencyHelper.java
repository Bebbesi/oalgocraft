package com.oalgocraft.client.render;

import com.mojang.blaze3d.platform.NativeImage;
import com.mojang.blaze3d.platform.Transparency;
import java.util.function.BooleanSupplier;
import java.util.function.Supplier;

/**
 * Pure helper backing {@link com.oalgocraft.client.mixin.SpriteContentsTransparencyMixin}.
 *
 * <p>MC 26.4 {@code SpriteContents.computeTransparency(u0, v0, u1, v1)} reads {@code originalImage}
 * whenever a non-opaque sprite is queried on a sub-UV rectangle. If {@code originalImage} was
 * already freed — either by {@code SpriteContents.close()} during an F3+T resource reload or by
 * {@link AtlasBaseImageReleaser} after GPU upload (for example {@code mekanism:textures/atlas/robit.png}
 * before {@code RobitSkinManager.bake()} lazily bakes a Robit model) — {@code NativeImage.checkAllocated()}
 * throws {@code IllegalStateException: Image is not allocated.}.
 *
 * <p>Capturing the sprite's real {@link Transparency} before close and returning it whenever
 * {@code originalImage} is unallocated protects {@code RobitSkinManager} and every other lazy-baked
 * mod model without weakening native-memory release.
 */
public final class SpriteContentsTransparencyHelper {
    private SpriteContentsTransparencyHelper() {}

    public static boolean isUnallocated(NativeImage image) {
        return image == null || image.isClosed();
    }

    public static Transparency captureBeforeClose(
            Transparency cached, Transparency ctorTransparency, NativeImage originalImage) {
        return captureBeforeClose(
                cached,
                ctorTransparency,
                () -> isUnallocated(originalImage),
                originalImage == null ? null : originalImage::computeTransparency);
    }

    static Transparency captureBeforeClose(
            Transparency cached,
            Transparency ctorTransparency,
            BooleanSupplier isUnallocated,
            Supplier<Transparency> liveCompute) {
        if (cached != null) {
            return cached;
        }
        if (ctorTransparency != null) {
            return ctorTransparency;
        }
        if (liveCompute != null && isUnallocated != null && !isUnallocated.getAsBoolean()) {
            try {
                Transparency computed = liveCompute.get();
                if (computed != null) {
                    return computed;
                }
            } catch (IllegalStateException ignored) {
                // Image was closed concurrently between the check and computeTransparency().
            }
        }
        return Transparency.TRANSPARENT;
    }

    public static Transparency resolveFallback(Transparency cached, Transparency ctorTransparency) {
        if (cached != null) {
            return cached;
        }
        if (ctorTransparency != null) {
            return ctorTransparency;
        }
        return Transparency.TRANSPARENT;
    }
}
