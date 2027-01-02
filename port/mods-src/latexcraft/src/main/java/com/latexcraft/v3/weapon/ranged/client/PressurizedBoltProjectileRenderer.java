package com.latexcraft.v3.weapon.ranged.client;

import com.latexcraft.client.render.ProceduralLatexTextures;
import com.latexcraft.v3.weapon.ranged.PressurizedBoltProjectileEntity;
import com.mojang.blaze3d.vertex.PoseStack;
import net.minecraft.client.renderer.SubmitNodeCollector;
import net.minecraft.client.renderer.entity.EntityRenderer;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.state.EntityRenderState;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.client.renderer.state.level.CameraRenderState;
import net.minecraft.util.LightCoordsUtil;
import net.minecraft.world.phys.Vec3;
import org.joml.Quaternionf;

/**
 * Renders {@link PressurizedBoltProjectileEntity} as a sleek chrome-ferrite armor-piercing bolt
 * with an emissive pressurized cyan elastomer jacket and stabilized tail fins.
 */
public final class PressurizedBoltProjectileRenderer
        extends EntityRenderer<PressurizedBoltProjectileEntity, PressurizedBoltProjectileRenderer.BoltRenderState> {

    private final Quaternionf scratchRot = new Quaternionf();

    public PressurizedBoltProjectileRenderer(EntityRendererProvider.Context context) {
        super(context);
        this.shadowRadius = 0.08F;
        this.shadowStrength = 0.25F;
    }

    @Override
    public BoltRenderState createRenderState() {
        return new BoltRenderState();
    }

    @Override
    public void extractRenderState(
            PressurizedBoltProjectileEntity entity,
            BoltRenderState state,
            float partialTick
    ) {
        super.extractRenderState(entity, state, partialTick);
        Vec3 vel = entity.getDeltaMovement();
        double speed = vel.length();
        state.rollRad = (entity.tickCount + partialTick) * 1.15F;
        if (speed > 1.0E-4) {
            state.yawRad = (float) Math.atan2(vel.x, vel.z);
            double horiz = Math.hypot(vel.x, vel.z);
            state.pitchRad = (float) Math.atan2(-vel.y, horiz);
        } else {
            state.yawRad = 0.0F;
            state.pitchRad = 0.0F;
        }
    }

    @Override
    public void submit(
            BoltRenderState state,
            PoseStack poseStack,
            SubmitNodeCollector collector,
            CameraRenderState cameraRenderState
    ) {
        ProceduralLatexTextures.ensureRegistered();
        int light = state.lightCoords;

        poseStack.pushPose();
        poseStack.translate(0.0F, 0.12F, 0.0F);
        poseStack.rotate(scratchRot.rotationYXZ(state.yawRad, state.pitchRad, state.rollRad));

        // Chrome-ferrite bolt shaft, needle tip, and rear fins
        collector.submitCustomGeometry(
                poseStack,
                RenderTypes.entitySolid(ProceduralLatexTextures.HARDWARE_STEEL),
                (pose, consumer) -> {
                    RangedProjectileGeometry.emitSolidBox(pose, consumer, -0.028F, -0.028F, -0.34F, 0.028F, 0.028F, 0.20F, 210, 220, 232, light);
                    RangedProjectileGeometry.emitSolidBox(pose, consumer, -0.036F, -0.036F, 0.16F, 0.036F, 0.036F, 0.26F, 232, 238, 245, light);
                    RangedProjectileGeometry.emitSolidBox(pose, consumer, -0.016F, -0.016F, 0.26F, 0.016F, 0.016F, 0.42F, 242, 246, 252, light);
                    RangedProjectileGeometry.emitSolidBox(pose, consumer, -0.082F, -0.010F, -0.38F, 0.082F, 0.010F, -0.22F, 185, 198, 214, light);
                    RangedProjectileGeometry.emitSolidBox(pose, consumer, -0.010F, -0.082F, -0.38F, 0.010F, 0.082F, -0.22F, 185, 198, 214, light);
                }
        );

        // Luminous pressurized cyan elastomer core jacket
        collector.submitCustomGeometry(
                poseStack,
                RenderTypes.entityTranslucentEmissive(ProceduralLatexTextures.ARMOR_BASE),
                (pose, consumer) -> {
                    RangedProjectileGeometry.emitBox(pose, consumer, -0.036F, -0.036F, -0.16F, 0.036F, 0.036F, 0.10F, 68, 214, 230, 228, LightCoordsUtil.FULL_BRIGHT);
                }
        );

        poseStack.popPose();
        super.submit(state, poseStack, collector, cameraRenderState);
    }

    public static final class BoltRenderState extends EntityRenderState {
        public float yawRad;
        public float pitchRad;
        public float rollRad;
    }
}
