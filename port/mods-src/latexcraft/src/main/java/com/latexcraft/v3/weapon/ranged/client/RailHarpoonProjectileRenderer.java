package com.latexcraft.v3.weapon.ranged.client;

import com.latexcraft.client.render.ProceduralLatexTextures;
import com.latexcraft.v3.weapon.ranged.RailHarpoonProjectileEntity;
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
 * Renders {@link RailHarpoonProjectileEntity} as a sleek barbed rubber-steel rail harpoon spear
 * with glowing amber accelerator rings AND a live taut elastic tether cable trailing back to the
 * shooter.
 */
public final class RailHarpoonProjectileRenderer
        extends EntityRenderer<RailHarpoonProjectileEntity, RailHarpoonProjectileRenderer.HarpoonRenderState> {

    private final Quaternionf scratchRot = new Quaternionf();

    public RailHarpoonProjectileRenderer(EntityRendererProvider.Context context) {
        super(context);
        this.shadowRadius = 0.16F;
        this.shadowStrength = 0.40F;
    }

    @Override
    protected boolean affectedByCulling(RailHarpoonProjectileEntity entity) {
        return entity.getShooterEntityId() < 0;
    }

    @Override
    public HarpoonRenderState createRenderState() {
        return new HarpoonRenderState();
    }

    @Override
    public void extractRenderState(
            RailHarpoonProjectileEntity entity,
            HarpoonRenderState state,
            float partialTick
    ) {
        super.extractRenderState(entity, state, partialTick);
        Vec3 vel = entity.getDeltaMovement();
        double speed = vel.length();
        state.rollRad = (entity.tickCount + partialTick) * 0.45F;
        if (speed > 1.0E-4) {
            state.yawRad = (float) Math.atan2(vel.x, vel.z);
            double horiz = Math.hypot(vel.x, vel.z);
            state.pitchRad = (float) Math.atan2(-vel.y, horiz);
        } else {
            state.yawRad = 0.0F;
            state.pitchRad = 0.0F;
        }

        state.hasTether = false;
        int shooterId = entity.getShooterEntityId();
        if (shooterId >= 0) {
            Entity shooter = entity.level().getEntity(shooterId);
            if (shooter != null && shooter.isAlive()) {
                Vec3 projPos = entity.getPosition(partialTick);
                Vec3 ownerPos = shooter.getPosition(partialTick);
                state.tetherEndX = (float) (ownerPos.x - projPos.x);
                state.tetherEndY = (float) ((ownerPos.y + shooter.getBbHeight() * 0.68) - (projPos.y + 0.15));
                state.tetherEndZ = (float) (ownerPos.z - projPos.z);
                state.hasTether = true;
            }
        }
    }

    @Override
    public void submit(
            HarpoonRenderState state,
            PoseStack poseStack,
            SubmitNodeCollector collector,
            CameraRenderState cameraRenderState
    ) {
        ProceduralLatexTextures.ensureRegistered();
        int light = state.lightCoords;

        // 1. Live elastic steel-rubber reel cable back to shooter (world-aligned)
        if (state.hasTether) {
            poseStack.pushPose();
            poseStack.translate(0.0F, 0.15F, 0.0F);
            collector.submitCustomGeometry(
                    poseStack,
                    RenderTypes.entitySolid(ProceduralLatexTextures.CORD_BASE),
                    (pose, consumer) -> RangedProjectileGeometry.emitTetherTube(
                            pose, consumer,
                            0.0F, 0.0F, 0.0F,
                            state.tetherEndX, state.tetherEndY, state.tetherEndZ,
                            0.020F, 0.16F, 8,
                            34, 38, 48, 255, light
                    )
            );
            poseStack.popPose();
        }

        // 2. Oriented barbed vulcanized rubber-steel rail harpoon spear
        poseStack.pushPose();
        poseStack.translate(0.0F, 0.15F, 0.0F);
        poseStack.rotate(scratchRot.rotationYXZ(state.yawRad, state.pitchRad, state.rollRad));

        // Glossy vulcanized rubber shaft core
        collector.submitCustomGeometry(
                poseStack,
                RenderTypes.entitySolid(ProceduralLatexTextures.CORD_BASE),
                (pose, consumer) -> {
                    RangedProjectileGeometry.emitSolidBox(pose, consumer, -0.042F, -0.042F, -0.58F, 0.042F, 0.042F, 0.22F, 28, 31, 40, light);
                    RangedProjectileGeometry.emitSolidBox(pose, consumer, -0.024F, 0.038F, -0.50F, 0.024F, 0.048F, 0.18F, 108, 120, 142, light);
                }
        );

        // Barbed rubber-steel spearhead & stabilizer tail fins
        collector.submitCustomGeometry(
                poseStack,
                RenderTypes.entitySolid(ProceduralLatexTextures.HARDWARE_STEEL),
                (pose, consumer) -> {
                    // Forward heavy steel collar & tapered barbed spear tip (+Z)
                    RangedProjectileGeometry.emitSolidBox(pose, consumer, -0.068F, -0.068F, 0.18F, 0.068F, 0.068F, 0.28F, 198, 206, 218, light);
                    RangedProjectileGeometry.emitSolidBox(pose, consumer, -0.046F, -0.046F, 0.28F, 0.046F, 0.046F, 0.44F, 224, 232, 240, light);
                    RangedProjectileGeometry.emitSolidBox(pose, consumer, -0.022F, -0.022F, 0.44F, 0.022F, 0.022F, 0.60F, 238, 242, 248, light);
                    // Twin side barbs
                    RangedProjectileGeometry.emitSolidBox(pose, consumer, -0.145F, -0.018F, 0.10F, -0.048F, 0.018F, 0.34F, 212, 220, 232, light);
                    RangedProjectileGeometry.emitSolidBox(pose, consumer, 0.048F, -0.018F, 0.10F, 0.145F, 0.018F, 0.34F, 212, 220, 232, light);
                    // Rear brass-steel cruciform fins (-Z)
                    RangedProjectileGeometry.emitSolidBox(pose, consumer, -0.115F, -0.014F, -0.62F, 0.115F, 0.014F, -0.42F, 206, 168, 86, light);
                    RangedProjectileGeometry.emitSolidBox(pose, consumer, -0.014F, -0.115F, -0.62F, 0.014F, 0.115F, -0.42F, 206, 168, 86, light);
                }
        );

        // Glowing vulcanite-amber electromagnetic rail rings
        collector.submitCustomGeometry(
                poseStack,
                RenderTypes.entityTranslucentEmissive(ProceduralLatexTextures.ARMOR_BASE),
                (pose, consumer) -> {
                    RangedProjectileGeometry.emitBox(pose, consumer, -0.056F, -0.056F, -0.26F, 0.056F, 0.056F, -0.20F, 226, 134, 48, 230, LightCoordsUtil.FULL_BRIGHT);
                    RangedProjectileGeometry.emitBox(pose, consumer, -0.056F, -0.056F, 0.02F, 0.056F, 0.056F, 0.08F, 226, 134, 48, 230, LightCoordsUtil.FULL_BRIGHT);
                }
        );

        poseStack.popPose();
        super.submit(state, poseStack, collector, cameraRenderState);
    }

    public static final class HarpoonRenderState extends EntityRenderState {
        public float yawRad;
        public float pitchRad;
        public float rollRad;
        public boolean hasTether;
        public float tetherEndX;
        public float tetherEndY;
        public float tetherEndZ;
    }
}
