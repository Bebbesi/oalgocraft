package com.oalgocraft.client.mixin;

import com.oalgocraft.client.dh.DhHorizonPolicy;
import com.seibel.distanthorizons.core.pos.DhSectionPos;
import com.seibel.distanthorizons.core.pos.blockPos.DhBlockPos2D;
import com.seibel.distanthorizons.core.render.CameraZoom;
import com.seibel.distanthorizons.core.render.QuadTree.LodQuadTree;
import com.seibel.distanthorizons.core.render.QuadTree.LodRenderSection;
import java.util.HashSet;
import net.minecraft.client.Minecraft;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/**
 * Prioritizes missing Distant Horizons LOD sections inside the near border ring
 * ({@code max(RD * 16 + 384, 640)} blocks) ahead of far-away coarsest tree-root sections
 * so the horizon border immediately outside vanilla render distance fills seamlessly first.
 *
 * <p>Snapshots the near-ring radius once per {@code loadQueuedSections} pass so render-distance
 * slider changes on the render thread cannot mutate bucket boundaries mid-{@code TimSort}, and
 * avoids per-comparison {@code Minecraft.getInstance()} lookups and {@code Integer} boxing.
 */
@Mixin(value = LodQuadTree.class, remap = false)
public abstract class DhNearRingPriorityMixin {
    @Unique
    private volatile long oalgocraft$sortNearRadiusSq = -1L;

    @Inject(
            method = "loadQueuedSections(Lcom/seibel/distanthorizons/core/pos/blockPos/DhBlockPos2D;Ljava/util/HashSet;)V",
            at = @At("HEAD"),
            remap = false,
            require = 0
    )
    private void oalgocraft$snapshotNearRingRadius(
            DhBlockPos2D playerPos,
            HashSet<LodRenderSection> queuedSections,
            CallbackInfo ci) {
        this.oalgocraft$sortNearRadiusSq = oalgocraft$computeCurrentNearRadiusSq();
    }

    @Inject(
            method = "lambda$loadQueuedSections$0(ZLcom/seibel/distanthorizons/core/render/CameraZoom;Lcom/seibel/distanthorizons/core/pos/blockPos/DhBlockPos2D;Lcom/seibel/distanthorizons/core/render/QuadTree/LodRenderSection;Lcom/seibel/distanthorizons/core/render/QuadTree/LodRenderSection;)I",
            at = @At("HEAD"),
            cancellable = true,
            remap = false,
            require = 0
    )
    private void oalgocraft$prioritizeNearRing(
            boolean zoomActive,
            CameraZoom cameraZoom,
            DhBlockPos2D playerPos,
            LodRenderSection a,
            LodRenderSection b,
            CallbackInfoReturnable<Integer> cir) {
        if (DhHorizonPolicy.shouldYieldToDhNative(zoomActive, playerPos != null, a != null, b != null)) {
            return;
        }
        long nearRadiusSq = this.oalgocraft$sortNearRadiusSq;
        if (nearRadiusSq < 0L) {
            nearRadiusSq = oalgocraft$computeCurrentNearRadiusSq();
            this.oalgocraft$sortNearRadiusSq = nearRadiusSq;
        }

        long aPos = a.pos;
        long bPos = b.pos;
        int result = DhHorizonPolicy.comparePreDhInt(
                a.canRender(),
                a.renderDataDirty,
                aPos,
                DhSectionPos.getDetailLevel(aPos),
                DhSectionPos.getCenterBlockPosX(aPos),
                DhSectionPos.getCenterBlockPosZ(aPos),
                b.canRender(),
                b.renderDataDirty,
                bPos,
                DhSectionPos.getDetailLevel(bPos),
                DhSectionPos.getCenterBlockPosX(bPos),
                DhSectionPos.getCenterBlockPosZ(bPos),
                playerPos.x,
                playerPos.z,
                nearRadiusSq
        );
        if (result != DhHorizonPolicy.DELEGATE_TO_DH) {
            cir.setReturnValue(result);
        }
    }

    @Unique
    private static long oalgocraft$computeCurrentNearRadiusSq() {
        Minecraft mc = Minecraft.getInstance();
        int rd = (mc != null && mc.options != null) ? mc.options.getEffectiveRenderDistance() : 12;
        long nearRadius = DhHorizonPolicy.nearRingRadiusBlocks(rd);
        return nearRadius * nearRadius;
    }
}
