package com.oalgocraft.client.mixin;

import com.oalgocraft.client.sable.SableBlockLightHolder;
import com.oalgocraft.client.sable.SableSubLevelLighting;
import dev.ryanhcode.sable.companion.math.BoundingBox3dc;
import dev.ryanhcode.sable.companion.math.Pose3d;
import net.minecraft.client.multiplayer.ClientLevel;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/**
 * Samples main-world {@code LightLayer.BLOCK} light on Sable {@code ClientSubLevel} instances
 * every tick and merges it into {@code scaleLightColor(int)} so sublevel block entities (e.g.
 * Create Aeronautics Physics Assembler levers) receive ambient torch/lantern light indoors.
 */
@Pseudo
@Mixin(targets = "dev.ryanhcode.sable.sublevel.ClientSubLevel")
public abstract class SableClientSubLevelLightingMixin implements SableBlockLightHolder {
    @Shadow(remap = false)
    public abstract ClientLevel getLevel();

    @Shadow(remap = false)
    public abstract BoundingBox3dc boundingBox();

    @Shadow(remap = false)
    public abstract Pose3d logicalPose();

    @Unique
    private int oalgo$worldBlockLight = -1;

    @Override
    public int oalgo$getWorldBlockLight() {
        if (this.oalgo$worldBlockLight < 0) {
            this.oalgo$worldBlockLight = SableSubLevelLighting.sampleWorldBlockLight(
                    this.getLevel(), this.boundingBox(), this.logicalPose());
        }
        return this.oalgo$worldBlockLight;
    }

    @Override
    public void oalgo$setWorldBlockLight(int blockLight) {
        this.oalgo$worldBlockLight = blockLight;
    }

    @Inject(method = "tick()V", at = @At("TAIL"), remap = false)
    private void oalgo$updateWorldBlockLight(CallbackInfo ci) {
        this.oalgo$worldBlockLight = SableSubLevelLighting.sampleWorldBlockLight(
                this.getLevel(), this.boundingBox(), this.logicalPose());
    }

    @Inject(method = "scaleLightColor(I)I", at = @At("RETURN"), cancellable = true, remap = false)
    private void oalgo$mergeWorldBlockLight(int packedLight, CallbackInfoReturnable<Integer> cir) {
        cir.setReturnValue(SableSubLevelLighting.mergeBlockLight(cir.getReturnValueI(), this.oalgo$getWorldBlockLight()));
    }
}
