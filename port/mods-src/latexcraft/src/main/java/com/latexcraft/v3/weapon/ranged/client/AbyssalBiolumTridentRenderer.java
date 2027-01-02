package com.latexcraft.v3.weapon.ranged.client;

import com.latexcraft.client.render.ProceduralLatexTextures;
import com.latexcraft.v3.weapon.ranged.AbyssalBiolumTridentEntity;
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
 * Renders {@link AbyssalBiolumTridentEntity} as a sculpted 3D glowing deep-sea abyssal trident
 * with twin barbed outer prongs, fluted dark-abyssal shaft, hydro-tail fins, and pulsing
 * fullbright cyan-violet bioluminescent channels.
 */
public final class AbyssalBiolumTridentRenderer
        extends EntityRenderer<AbyssalBiolumTridentEntity, AbyssalBiolumTridentRenderer.TridentRenderState> {

    private final Quaternionf scratchRot = new Quaternionf();

    public AbyssalBiolumTridentRenderer(EntityRendererProvider.Context context) {
        super(context);
        this.shadowRadius = 0.22F;
        this.shadowStrength = 0.42F;
    }

    @Override
    public TridentRenderState createRenderState() {
        return new TridentRenderState();
    }

    @Override
    public void extractRenderState(
            AbyssalBiolumTridentEntity entity,
            TridentRenderState state,
            float partialTick
    ) {
        super.extractRenderState(entity, state, partialTick);
        state.pulsePhase = (entity.tickCount + partialTick) * 0.35F;
        state.returning = entity.isReturning();
        Vec3 vel = entity.getDeltaMovement();
        double speed = vel.length();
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
            TridentRenderState state,
            PoseStack poseStack,
            SubmitNodeCollector collector,
            CameraRenderState cameraRenderState
    ) {
        ProceduralLatexTextures.ensureRegistered();
        int light = state.lightCoords;
        float glowBoost = 0.85F + 0.15F * (float) Math.sin(state.pulsePhase);
        int cyanG = Math.round(218 * glowBoost);
        int cyanB = Math.round(230 * glowBoost);

        poseStack.pushPose();
        poseStack.translate(0.0F, 0.20F, 0.0F);
        float spin = state.returning ? state.pulsePhase * 2.2F : 0.0F;
        poseStack.rotate(scratchRot.rotationYXZ(state.yawRad, state.pitchRad, spin));

        // 1. Dark abyssal-latexite fluted shaft & crossguard base
        collector.submitCustomGeometry(
                poseStack,
                RenderTypes.entitySolid(ProceduralLatexTextures.CORD_BASE),
                (pose, consumer) -> {
                    RangedProjectileGeometry.emitSolidBox(pose, consumer, -0.040F, -0.040F, -0.82F, 0.040F, 0.040F, 0.36F, 22, 30, 52, light);
                    // Crossguard crown
                    RangedProjectileGeometry.emitSolidBox(pose, consumer, -0.24F, -0.048F, 0.26F, 0.24F, 0.048F, 0.38F, 28, 42, 68, light);
                    // Tail hydro fins (-Z)
                    RangedProjectileGeometry.emitSolidBox(pose, consumer, -0.14F, -0.016F, -0.88F, 0.14F, 0.016F, -0.68F, 36, 56, 88, light);
                }
        );

        // 2. Gleaming alloy central + twin outer barbed trident prongs (+Z)
        collector.submitCustomGeometry(
                poseStack,
                RenderTypes.entitySolid(ProceduralLatexTextures.HARDWARE_STEEL),
                (pose, consumer) -> {
                    // Center spear prong
                    RangedProjectileGeometry.emitSolidBox(pose, consumer, -0.036F, -0.036F, 0.38F, 0.036F, 0.036F, 0.78F, 152, 206, 224, light);
                    RangedProjectileGeometry.emitSolidBox(pose, consumer, -0.018F, -0.018F, 0.78F, 0.018F, 0.018F, 0.96F, 198, 232, 240, light);
                    // Left outer prong
                    RangedProjectileGeometry.emitSolidBox(pose, consumer, -0.23F, -0.028F, 0.36F, -0.16F, 0.028F, 0.76F, 142, 196, 218, light);
                    RangedProjectileGeometry.emitSolidBox(pose, consumer, -0.21F, -0.016F, 0.76F, -0.17F, 0.016F, 0.88F, 190, 226, 238, light);
                    // Right outer prong
                    RangedProjectileGeometry.emitSolidBox(pose, consumer, 0.16F, -0.028F, 0.36F, 0.23F, 0.028F, 0.76F, 142, 196, 218, light);
                    RangedProjectileGeometry.emitSolidBox(pose, consumer, 0.17F, -0.016F, 0.76F, 0.21F, 0.016F, 0.88F, 190, 226, 238, light);
                }
        );

        // 3. Pulsing fullbright bioluminescent cyan-violet gem core & prong energy veins
        collector.submitCustomGeometry(
                poseStack,
                RenderTypes.entityTranslucentEmissive(ProceduralLatexTextures.ARMOR_BASE),
                (pose, consumer) -> {
                    // Central sonar gem core at crown
                    RangedProjectileGeometry.emitBox(pose, consumer, -0.072F, -0.072F, 0.24F, 0.072F, 0.072F, 0.42F, 48, cyanG, cyanB, 236, LightCoordsUtil.FULL_BRIGHT);
                    // Bioluminescent shaft grip rings
                    RangedProjectileGeometry.emitBox(pose, consumer, -0.052F, -0.052F, -0.34F, 0.052F, 0.052F, -0.26F, 146, 78, 228, 225, LightCoordsUtil.FULL_BRIGHT);
                    RangedProjectileGeometry.emitBox(pose, consumer, -0.052F, -0.052F, -0.04F, 0.052F, 0.052F, 0.04F, 48, cyanG, cyanB, 225, LightCoordsUtil.FULL_BRIGHT);
                    // Glowing prong edge veins
                    RangedProjectileGeometry.emitBox(pose, consumer, -0.24F, -0.014F, 0.42F, -0.15F, 0.014F, 0.74F, 48, cyanG, cyanB, 210, LightCoordsUtil.FULL_BRIGHT);
                    RangedProjectileGeometry.emitBox(pose, consumer, 0.15F, -0.014F, 0.42F, 0.24F, 0.014F, 0.74F, 48, cyanG, cyanB, 210, LightCoordsUtil.FULL_BRIGHT);
                }
        );

        poseStack.popPose();
        super.submit(state, poseStack, collector, cameraRenderState);
    }

    public static final class TridentRenderState extends EntityRenderState {
        public float yawRad;
        public float pitchRad;
        public float pulsePhase;
        public boolean returning;
    }
}
