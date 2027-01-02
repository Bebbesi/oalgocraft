package com.latexcraft.v3.weapon.ranged.client;

import com.latexcraft.client.render.ProceduralLatexTextures;
import com.latexcraft.v3.weapon.ranged.TendrilGrappleProjectileEntity;
import com.mojang.blaze3d.vertex.PoseStack;
import net.minecraft.client.renderer.SubmitNodeCollector;
import net.minecraft.client.renderer.entity.EntityRenderer;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.state.EntityRenderState;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.client.renderer.state.level.CameraRenderState;
import net.minecraft.util.LightCoordsUtil;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.phys.Vec3;
import org.joml.Quaternionf;

/**
 * Renders {@link TendrilGrappleProjectileEntity} as a 3-prong glossy-black &amp; luminous-magenta
 * elastic latex grapple claw with a live stretching tendril cord back to the wielder's hand.
 */
public final class TendrilGrappleProjectileRenderer
        extends EntityRenderer<TendrilGrappleProjectileEntity, TendrilGrappleProjectileRenderer.GrappleRenderState> {

    private final Quaternionf scratchRot = new Quaternionf();

    public TendrilGrappleProjectileRenderer(EntityRendererProvider.Context context) {
        super(context);
        this.shadowRadius = 0.14F;
        this.shadowStrength = 0.35F;
    }

    @Override
    protected boolean affectedByCulling(TendrilGrappleProjectileEntity entity) {
        return entity.getShooterEntityId() < 0;
    }

    @Override
    public GrappleRenderState createRenderState() {
        return new GrappleRenderState();
    }

    @Override
    public void extractRenderState(
            TendrilGrappleProjectileEntity entity,
            GrappleRenderState state,
            float partialTick
    ) {
        super.extractRenderState(entity, state, partialTick);
        Vec3 vel = entity.getDeltaMovement();
        double speed = vel.length();
        state.spinRad = (entity.tickCount + partialTick) * 0.72F;
        if (speed > 1.0E-4) {
            state.yawRad = (float) Math.atan2(vel.x, vel.z);
            double horiz = Math.hypot(vel.x, vel.z);
            state.pitchRad = (float) Math.atan2(-vel.y, horiz);
        } else {
            state.yawRad = 0.0F;
            state.pitchRad = 0.0F;
        }

        state.hasCord = false;
        int shooterId = entity.getShooterEntityId();
        if (shooterId >= 0) {
            Entity shooter = entity.level().getEntity(shooterId);
            if (shooter != null && shooter.isAlive()) {
                Vec3 projPos = entity.getPosition(partialTick);
                Vec3 ownerPos = shooter.getPosition(partialTick);
                state.cordEndX = (float) (ownerPos.x - projPos.x);
                state.cordEndY = (float) ((ownerPos.y + shooter.getBbHeight() * 0.68) - (projPos.y + 0.14));
                state.cordEndZ = (float) (ownerPos.z - projPos.z);
                state.hasCord = true;
            }
        }
    }

    @Override
    public void submit(
            GrappleRenderState state,
            PoseStack poseStack,
            SubmitNodeCollector collector,
            CameraRenderState cameraRenderState
    ) {
        ProceduralLatexTextures.ensureRegistered();
        int light = state.lightCoords;

        // 1. Live stretching glossy-black elastic latex tendril cord
        if (state.hasCord) {
            poseStack.pushPose();
            poseStack.translate(0.0F, 0.14F, 0.0F);
            collector.submitCustomGeometry(
                    poseStack,
                    RenderTypes.entitySolid(ProceduralLatexTextures.CORD_BASE),
                    (pose, consumer) -> RangedProjectileGeometry.emitTetherTube(
                            pose, consumer,
                            0.0F, 0.0F, 0.0F,
                            state.cordEndX, state.cordEndY, state.cordEndZ,
                            0.028F, 0.22F, 10,
                            28, 22, 38, 255, light
                    )
            );
            // Glowing magenta elastic vein core
            collector.submitCustomGeometry(
                    poseStack,
                    RenderTypes.entityTranslucentEmissive(ProceduralLatexTextures.CORD_BASE),
                    (pose, consumer) -> RangedProjectileGeometry.emitTetherTube(
                            pose, consumer,
                            0.0F, 0.0F, 0.0F,
                            state.cordEndX, state.cordEndY, state.cordEndZ,
                            0.013F, 0.22F, 10,
                            198, 66, 218, 200, LightCoordsUtil.FULL_BRIGHT
                    )
            );
            poseStack.popPose();
        }

        // 2. Articulated 3-prong grapple claw head
        poseStack.pushPose();
        poseStack.translate(0.0F, 0.14F, 0.0F);
        poseStack.rotate(scratchRot.rotationYXZ(state.yawRad, state.pitchRad, state.spinRad));

        collector.submitCustomGeometry(
                poseStack,
                RenderTypes.entitySolid(ProceduralLatexTextures.CORD_BASE),
                (pose, consumer) -> {
                    RangedProjectileGeometry.emitSolidBox(pose, consumer, -0.068F, -0.068F, -0.14F, 0.068F, 0.068F, 0.14F, 26, 22, 36, light);
                    // 3 splayed grapple prongs reaching forward (+Z)
                    RangedProjectileGeometry.emitSolidBox(pose, consumer, -0.15F, 0.04F, 0.04F, -0.05F, 0.12F, 0.28F, 34, 28, 46, light);
                    RangedProjectileGeometry.emitSolidBox(pose, consumer, 0.05F, 0.04F, 0.04F, 0.15F, 0.12F, 0.28F, 34, 28, 46, light);
                    RangedProjectileGeometry.emitSolidBox(pose, consumer, -0.045F, -0.15F, 0.04F, 0.045F, -0.05F, 0.28F, 34, 28, 46, light);
                }
        );

        // Glowing magenta claw tips & central resin bulb
        collector.submitCustomGeometry(
                poseStack,
                RenderTypes.entityTranslucentEmissive(ProceduralLatexTextures.GOO_ORB),
                (pose, consumer) -> {
                    RangedProjectileGeometry.emitBox(pose, consumer, -0.052F, -0.052F, 0.10F, 0.052F, 0.052F, 0.22F, 208, 72, 226, 232, LightCoordsUtil.FULL_BRIGHT);
                    RangedProjectileGeometry.emitBox(pose, consumer, -0.14F, 0.06F, 0.24F, -0.07F, 0.12F, 0.34F, 218, 96, 230, 225, LightCoordsUtil.FULL_BRIGHT);
                    RangedProjectileGeometry.emitBox(pose, consumer, 0.07F, 0.06F, 0.24F, 0.14F, 0.12F, 0.34F, 218, 96, 230, 225, LightCoordsUtil.FULL_BRIGHT);
                    RangedProjectileGeometry.emitBox(pose, consumer, -0.036F, -0.14F, 0.24F, 0.036F, -0.07F, 0.34F, 218, 96, 230, 225, LightCoordsUtil.FULL_BRIGHT);
                }
        );

        poseStack.popPose();
        super.submit(state, poseStack, collector, cameraRenderState);
    }

    public static final class GrappleRenderState extends EntityRenderState {
        public float yawRad;
        public float pitchRad;
        public float spinRad;
        public boolean hasCord;
        public float cordEndX;
        public float cordEndY;
        public float cordEndZ;
    }
}
