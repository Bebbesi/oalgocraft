package com.oalgocraft.client.mixin;

import com.geckolib.cache.model.GeoBone;
import com.geckolib.cache.model.cuboid.CuboidGeoBone;
import com.geckolib.cache.model.cuboid.GeoCube;
import com.geckolib.renderer.base.RenderPassInfo;
import com.oalgocraft.client.fbx.FbxArms;
import com.oalgocraft.client.fbx.GunArmPlacement;
import net.minecraft.client.renderer.SubmitNodeCollector;
import net.minecraft.client.renderer.rendertype.RenderType;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/** The arms that hold the guns of Point Blank. */
@Pseudo
@Mixin(targets = "com.vicmatskiv.pointblank.client.render.layer.GunHandsItemLayer")
public abstract class FbxArmPointBlankMixin {
    @Shadow(remap = false) private float[] getCubeCenter(GeoCube cube) { throw new AssertionError(); }

    @Inject(method = "submitHandRenderTask", at = @At("HEAD"), cancellable = true, remap = false)
    private void oalgocraft$avatarArm(RenderPassInfo<?> pass, GeoBone bone, SubmitNodeCollector collector, RenderType type,
            int light, int overlay, int color, CallbackInfo ci) {
        if (!(bone instanceof CuboidGeoBone box) || box.cubes.length == 0) return;
        boolean right = "rightarm".equals(bone.name());
        float[] centre = getCubeCenter(box.cubes[0]);
        if (FbxArms.draw(pass.poseStack(), collector, light, right, GunArmPlacement.pointBlank(right, centre[0], centre[1], centre[2]))) ci.cancel();
    }
}
