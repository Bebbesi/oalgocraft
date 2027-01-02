package com.latexcraft.v3.weapon.ranged.client;

import com.latexcraft.client.render.ProceduralLatexTextures;
import com.latexcraft.v3.weapon.ranged.MoltenCoreGlobProjectileEntity;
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
 * Renders {@link MoltenCoreGlobProjectileEntity} as a boiling, velocity-stretched volcanic
 * obsidian-black latex glob glowing intensely with molten magma fissures and trailing embers.
 */
public final class MoltenCoreGlobProjectileRenderer
        extends EntityRenderer<MoltenCoreGlobProjectileEntity, MoltenCoreGlobProjectileRenderer.MoltenGlobRenderState> {

    private final Quaternionf scratchRot = new Quaternionf();

    public MoltenCoreGlobProjectileRenderer(EntityRendererProvider.Context context) {
        super(context);
        this.shadowRadius = 0.24F;
        this.shadowStrength = 0.45F;
    }

    @Override
    public MoltenGlobRenderState createRenderState() {
        return new MoltenGlobRenderState();
    }

    @Override
    public void extractRenderState(
            MoltenCoreGlobProjectileEntity entity,
            MoltenGlobRenderState state,
            float partialTick
    ) {
        super.extractRenderState(entity, state, partialTick);
        state.boilPhase = entity.getBoilPhase(partialTick);
        Vec3 vel = entity.getDeltaMovement();
        double speed = vel.length();
        state.stretch = (float) Math.clamp(speed * 0.28, 0.0, 0.45);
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
            MoltenGlobRenderState state,
            PoseStack poseStack,
            SubmitNodeCollector collector,
            CameraRenderState cameraRenderState
    ) {
        ProceduralLatexTextures.ensureRegistered();

        float pulse = 1.0F + 0.12F * (float) Math.sin(state.boilPhase);
        float invPulse = 1.0F - 0.08F * (float) Math.sin(state.boilPhase * 1.25F);
        int light = state.lightCoords;

        poseStack.pushPose();
        poseStack.translate(0.0F, 0.24F, 0.0F);
        poseStack.rotate(scratchRot.rotationYXZ(state.yawRad, state.pitchRad, state.boilPhase * 0.4F));
        poseStack.scale(pulse, invPulse, 1.0F + state.stretch);

        // Inner incandescent volcanic magma core (fullbright emissive)
        collector.submitCustomGeometry(
                poseStack,
                RenderTypes.entityTranslucentEmissive(ProceduralLatexTextures.GOO_ORB),
                (pose, consumer) -> {
                    RangedProjectileGeometry.emitBox(pose, consumer, -0.17F, -0.17F, -0.17F, 0.17F, 0.17F, 0.17F, 232, 112, 32, 245, LightCoordsUtil.FULL_BRIGHT);
                    RangedProjectileGeometry.emitBox(pose, consumer, -0.11F, -0.11F, -0.24F, 0.11F, 0.11F, 0.22F, 232, 170, 56, 235, LightCoordsUtil.FULL_BRIGHT);
                }
        );

        // Outer glossy obsidian-black vulcanized latex crust lobes
        collector.submitCustomGeometry(
                poseStack,
                RenderTypes.entitySolid(ProceduralLatexTextures.CORD_BASE),
                (pose, consumer) -> {
                    RangedProjectileGeometry.emitSolidBox(pose, consumer, -0.20F, 0.04F, -0.14F, 0.20F, 0.20F, 0.14F, 24, 20, 28, light);
                    RangedProjectileGeometry.emitSolidBox(pose, consumer, -0.19F, -0.20F, -0.13F, 0.19F, -0.04F, 0.13F, 24, 20, 28, light);
                    RangedProjectileGeometry.emitSolidBox(pose, consumer, -0.12F, -0.12F, -0.34F, 0.12F, 0.12F, -0.16F, 34, 26, 38, light);
                }
        );

        poseStack.popPose();
        super.submit(state, poseStack, collector, cameraRenderState);
    }

    public static final class MoltenGlobRenderState extends EntityRenderState {
        public float yawRad;
        public float pitchRad;
        public float boilPhase;
        public float stretch;
    }
}
