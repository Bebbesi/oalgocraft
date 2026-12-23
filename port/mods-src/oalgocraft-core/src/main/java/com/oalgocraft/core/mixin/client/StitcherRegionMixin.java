package com.oalgocraft.core.mixin.client;

import com.oalgocraft.core.client.perf.StitcherRegionBounds;
import com.oalgocraft.core.perf.OalgoPerfFlags;
import java.util.List;
import net.minecraft.client.renderer.texture.Stitcher;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Coerce;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/**
 * Prunes full or too-small subtrees in {@code Stitcher$Region.add(Holder)} in O(1), turning
 * vanilla MC 26.4's O(N^2) 40K-sprite guillotine tree walk into O(N log N) while producing a
 * 100% bit-identical atlas layout.
 *
 * <p>Invariant: {@code oalgocraft$maxFreeWidth} and {@code oalgocraft$maxFreeHeight} are upper
 * bounds on the width and height of any unoccupied descendant leaf in this subtree. If a sprite's
 * width exceeds {@code maxFreeWidth} or its height exceeds {@code maxFreeHeight}, no descendant
 * leaf can fit it. Whenever an insertion succeeds, each ancestor recomputes its bounds in O(1)
 * from its 1-3 {@code subSlots}.
 */
@Mixin(Stitcher.Region.class)
public abstract class StitcherRegionMixin<T extends Stitcher.Entry> implements StitcherRegionBounds {
    @Shadow
    private List<Stitcher.Region<T>> subSlots;

    @Unique
    private int oalgocraft$maxFreeWidth;

    @Unique
    private int oalgocraft$maxFreeHeight;

    @Inject(method = "<init>(IIII)V", at = @At("RETURN"))
    private void oalgocraft$initBounds(int originX, int originY, int width, int height, CallbackInfo ci) {
        this.oalgocraft$maxFreeWidth = width;
        this.oalgocraft$maxFreeHeight = height;
    }

    @Inject(method = "add", at = @At("HEAD"), cancellable = true)
    private void oalgocraft$pruneSubtree(@Coerce Object rawHolder, CallbackInfoReturnable<Boolean> cir) {
        if (!OalgoPerfFlags.FAST_STITCHER) {
            return;
        }
        StitcherHolderAccessor h = (StitcherHolderAccessor) rawHolder;
        if (h.oalgocraft$width() > this.oalgocraft$maxFreeWidth
                || h.oalgocraft$height() > this.oalgocraft$maxFreeHeight) {
            cir.setReturnValue(false);
        }
    }

    @Inject(method = "add", at = @At("RETURN"))
    private void oalgocraft$updateBounds(@Coerce Object rawHolder, CallbackInfoReturnable<Boolean> cir) {
        if (!OalgoPerfFlags.FAST_STITCHER || !cir.getReturnValueZ()) {
            return;
        }
        List<Stitcher.Region<T>> slots = this.subSlots;
        if (slots == null) {
            this.oalgocraft$maxFreeWidth = 0;
            this.oalgocraft$maxFreeHeight = 0;
            return;
        }
        int maxW = 0;
        int maxH = 0;
        for (int i = 0, n = slots.size(); i < n; i++) {
            StitcherRegionBounds child = (StitcherRegionBounds) slots.get(i);
            int cw = child.oalgocraft$getMaxFreeWidth();
            int ch = child.oalgocraft$getMaxFreeHeight();
            if (cw > maxW) {
                maxW = cw;
            }
            if (ch > maxH) {
                maxH = ch;
            }
        }
        this.oalgocraft$maxFreeWidth = maxW;
        this.oalgocraft$maxFreeHeight = maxH;
    }

    @Override
    public int oalgocraft$getMaxFreeWidth() {
        return this.oalgocraft$maxFreeWidth;
    }

    @Override
    public int oalgocraft$getMaxFreeHeight() {
        return this.oalgocraft$maxFreeHeight;
    }
}
