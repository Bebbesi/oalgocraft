package com.oalgocraft.client.mixin;

import com.mojang.blaze3d.vertex.PoseStack;
import com.oalgocraft.client.sable.SableSubLevelOutlineBridge;
import com.oalgocraft.client.sable.SableSubLevelOutlineHelper;
import dev.ryanhcode.sable.sublevel.ClientSubLevel;
import dev.ryanhcode.sable.util.SublevelRenderOffsetHelper;
import java.util.List;
import net.createmod.catnip.api.client.render.SuperRenderTypeBuffer;
import net.minecraft.core.BlockPos;
import net.minecraft.world.phys.Vec3;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.ModifyVariable;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/**
 * Projects Catnip {@code BlockClusterOutline} renders from Sable plot space into world space.
 *
 * <p>Sable 2.0.7 ships {@code BlockClusterOutlineMixin} compiled against a stale
 * {@code SubmitNodeCollector} render signature and omits it from {@code sable-neoforge.mixins.json}.
 * On MC 26.4 Catnip's actual signature takes {@link SuperRenderTypeBuffer}, so cluster outlines
 * (e.g. Super Glue / contraption / subgrid selections) stayed unprojected at raw plot coordinates.
 */
@Pseudo
@Mixin(targets = "net.createmod.catnip.api.client.outliner.BlockClusterOutline")
public abstract class SableCreateBlockClusterOutlineMixin {
    @Unique
    private List<BlockPos> oalgo$samplePositions;

    @Unique
    private Vec3 oalgo$subLevelCenter;

    @Unique
    private boolean oalgo$pushedPose;

    @Unique
    private boolean oalgo$lookupDone;

    @Unique
    private ClientSubLevel oalgo$resolvedSubLevel;

    @Inject(method = "<init>(Ljava/lang/Iterable;)V", at = @At("TAIL"), remap = false)
    private void oalgo$captureClusterSamplePositions(Iterable<BlockPos> selection, CallbackInfo ci) {
        this.oalgo$samplePositions = SableSubLevelOutlineHelper.snapshotChunkRepresentatives(selection);
        this.oalgo$subLevelCenter = null;
        this.oalgo$resolvedSubLevel = null;
        this.oalgo$lookupDone = false;
        this.oalgo$pushedPose = false;
    }

    @Unique
    private void oalgo$ensureSubLevelResolved() {
        if (this.oalgo$lookupDone) {
            return;
        }
        this.oalgo$lookupDone = true;
        SableSubLevelOutlineHelper.SubLevelMatch<ClientSubLevel> match =
                SableSubLevelOutlineBridge.findClientSubLevel(this.oalgo$samplePositions);
        if (match != null) {
            this.oalgo$resolvedSubLevel = match.subLevel();
            this.oalgo$subLevelCenter = match.center();
        } else {
            this.oalgo$resolvedSubLevel = null;
            this.oalgo$subLevelCenter = null;
        }
    }

    @Inject(
            method = "render(Lcom/mojang/blaze3d/vertex/PoseStack;Lnet/createmod/catnip/api/client/render/SuperRenderTypeBuffer;Lnet/minecraft/world/phys/Vec3;F)V",
            at = @At("HEAD"),
            remap = false
    )
    private void oalgo$pushSubLevelPose(
            PoseStack ms, SuperRenderTypeBuffer buffer, Vec3 camera, float pt, CallbackInfo ci) {
        this.oalgo$pushedPose = false;
        this.oalgo$ensureSubLevelResolved();
        if (this.oalgo$resolvedSubLevel != null) {
            ms.pushPose();
            this.oalgo$pushedPose = true;
            SublevelRenderOffsetHelper.posePlotToProjected(this.oalgo$resolvedSubLevel, ms);
        }
    }

    @ModifyVariable(
            method = "render(Lcom/mojang/blaze3d/vertex/PoseStack;Lnet/createmod/catnip/api/client/render/SuperRenderTypeBuffer;Lnet/minecraft/world/phys/Vec3;F)V",
            at = @At("HEAD"),
            argsOnly = true,
            remap = false
    )
    private Vec3 oalgo$offsetClusterCamera(Vec3 camera) {
        this.oalgo$ensureSubLevelResolved();
        Vec3 center = this.oalgo$subLevelCenter;
        if (center == null) {
            return camera;
        }
        return SableSubLevelOutlineHelper.adjustClusterCamera(
                camera, SublevelRenderOffsetHelper.translation(center));
    }

    @Inject(
            method = "render(Lcom/mojang/blaze3d/vertex/PoseStack;Lnet/createmod/catnip/api/client/render/SuperRenderTypeBuffer;Lnet/minecraft/world/phys/Vec3;F)V",
            at = @At("RETURN"),
            remap = false
    )
    private void oalgo$popSubLevelPose(
            PoseStack ms, SuperRenderTypeBuffer buffer, Vec3 camera, float pt, CallbackInfo ci) {
        if (this.oalgo$pushedPose) {
            ms.popPose();
            this.oalgo$pushedPose = false;
        }
        this.oalgo$subLevelCenter = null;
        this.oalgo$resolvedSubLevel = null;
        this.oalgo$lookupDone = false;
    }
}
