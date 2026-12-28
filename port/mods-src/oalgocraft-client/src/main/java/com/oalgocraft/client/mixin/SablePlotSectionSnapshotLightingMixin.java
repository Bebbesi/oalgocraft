package com.oalgocraft.client.mixin;

import com.mojang.blaze3d.vertex.VertexConsumer;
import com.oalgocraft.client.sable.SableBlockLightHolder;
import com.oalgocraft.client.sable.SableSubLevelLighting;
import dev.ryanhcode.sable.sublevel.ClientSubLevel;
import dev.ryanhcode.sable.sublevel.render.vanilla.PlotSectionMesh;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.Redirect;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/**
 * Propagates main-world {@code LightLayer.BLOCK} light from {@code ClientSubLevel} onto Sable
 * {@code PlotSectionMesh$Snapshot} terrain meshes so contraptions assembled indoors receive
 * surrounding torch/lantern lighting instead of rendering pitch dark.
 */
@Pseudo
@Mixin(targets = "dev.ryanhcode.sable.sublevel.render.vanilla.PlotSectionMesh$Snapshot")
public abstract class SablePlotSectionSnapshotLightingMixin implements SableBlockLightHolder {
    @Unique
    private int oalgo$worldBlockLight;

    @Override
    public int oalgo$getWorldBlockLight() {
        return this.oalgo$worldBlockLight;
    }

    @Override
    public void oalgo$setWorldBlockLight(int blockLight) {
        this.oalgo$worldBlockLight = blockLight;
    }

    @Inject(
            method = "withExtensions(Ldev/ryanhcode/sable/sublevel/ClientSubLevel;F)Ldev/ryanhcode/sable/sublevel/render/vanilla/PlotSectionMesh$Snapshot;",
            at = @At("RETURN"),
            remap = false
    )
    private void oalgo$attachWorldBlockLight(
            ClientSubLevel subLevel,
            float partialTick,
            CallbackInfoReturnable<PlotSectionMesh.Snapshot> cir) {
        Object result = cir.getReturnValue();
        if (result instanceof SableBlockLightHolder holder
                && (Object) subLevel instanceof SableBlockLightHolder provider) {
            holder.oalgo$setWorldBlockLight(provider.oalgo$getWorldBlockLight());
        }
    }

    @Redirect(
            method = "lambda$submit$0(Ljava/util/Map$Entry;Lcom/mojang/blaze3d/vertex/PoseStack$Pose;Lcom/mojang/blaze3d/vertex/VertexConsumer;)V",
            at = @At(
                    value = "INVOKE",
                    target = "Lcom/mojang/blaze3d/vertex/VertexConsumer;setLight(I)Lcom/mojang/blaze3d/vertex/VertexConsumer;"
            ),
            remap = false
    )
    private VertexConsumer oalgo$applyWorldBlockLight(VertexConsumer consumer, int packedLight) {
        return consumer.setLight(SableSubLevelLighting.mergeBlockLight(packedLight, this.oalgo$worldBlockLight));
    }
}
