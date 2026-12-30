package com.latexcraft.v2.mob.v4.land.client;

import com.latexcraft.v2.mob.v4.land.AmethystCrystalBeetleEntity;
import net.minecraft.client.model.EntityModel;
import net.minecraft.client.model.geom.ModelLayerLocation;
import net.minecraft.client.model.geom.ModelPart;
import net.minecraft.client.model.geom.PartPose;
import net.minecraft.client.model.geom.builders.CubeDeformation;
import net.minecraft.client.model.geom.builders.CubeListBuilder;
import net.minecraft.client.model.geom.builders.LayerDefinition;
import net.minecraft.client.model.geom.builders.MeshDefinition;
import net.minecraft.client.model.geom.builders.PartDefinition;
import net.minecraft.resources.Identifier;
import net.minecraft.util.Mth;

/**
 * MC 26.4 {@link EntityModel} for {@code latexcraft:amethyst_crystal_beetle} (64x64 zero-overlap
 * Box UV, zero coplanar Z-fighting, flush {@code Y=24.0} 6-leg stance, zero per-frame allocations).
 *
 * <p>Articulates an iridescent faceted amethyst-crystal carapace with 3 dorsal crystal spires,
 * armored beetle head with clicking mandibles and swaying antennae, and 6 skittering legs driven
 * by an authentic insect alternating tripod gait.
 */
public final class AmethystCrystalBeetleModel extends EntityModel<AmethystCrystalBeetleRenderState> {
    public static final ModelLayerLocation LAYER_LOCATION = new ModelLayerLocation(
            Identifier.fromNamespaceAndPath("latexcraft", AmethystCrystalBeetleEntity.ENTITY_ID), "main");

    public static final int LEG_COUNT = 6;

    private final ModelPart bodyRoot;
    private final ModelPart head;
    private final ModelPart mandibleLeft;
    private final ModelPart mandibleRight;
    private final ModelPart antennaLeft;
    private final ModelPart antennaRight;
    private final ModelPart[] legs = new ModelPart[LEG_COUNT];

    public AmethystCrystalBeetleModel(ModelPart root) {
        super(root);
        this.bodyRoot = root.getChild("body_root");
        this.head = this.bodyRoot.getChild("head");
        this.mandibleLeft = this.head.getChild("mandible_left");
        this.mandibleRight = this.head.getChild("mandible_right");
        this.antennaLeft = this.head.getChild("antenna_left");
        this.antennaRight = this.head.getChild("antenna_right");

        this.legs[0] = this.bodyRoot.getChild("leg_l0");
        this.legs[1] = this.bodyRoot.getChild("leg_l1");
        this.legs[2] = this.bodyRoot.getChild("leg_l2");
        this.legs[3] = this.bodyRoot.getChild("leg_r0");
        this.legs[4] = this.bodyRoot.getChild("leg_r1");
        this.legs[5] = this.bodyRoot.getChild("leg_r2");
    }

    public static LayerDefinition createBodyLayer() {
        MeshDefinition mesh = new MeshDefinition();
        PartDefinition root = mesh.getRoot();

        // Faceted iridescent amethyst carapace + stepped elytra ridge
        PartDefinition bodyRoot = root.addOrReplaceChild(
                "body_root",
                CubeListBuilder.create()
                        .texOffs(0, 0).addBox(-3.0F, -2.5F, -3.5F, 6.0F, 3.0F, 8.0F, CubeDeformation.NONE)
                        .texOffs(30, 0).addBox(-2.0F, -3.5F, -2.5F, 4.0F, 1.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 21.0F, 0.0F));

        // 3 sculpted glowing amethyst crystal spires emerging from dorsal carapace
        bodyRoot.addOrReplaceChild(
                "crystal_center",
                CubeListBuilder.create()
                        .texOffs(0, 13).addBox(-1.0F, -4.6F, -1.0F, 2.0F, 5.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, -3.4F, 0.2F, -0.18F, 0.0F, 0.0F));

        bodyRoot.addOrReplaceChild(
                "crystal_left",
                CubeListBuilder.create()
                        .texOffs(10, 13).addBox(-1.0F, -3.6F, -1.0F, 2.0F, 4.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(1.6F, -2.8F, 1.4F, -0.25F, 0.0F, 0.36F));

        bodyRoot.addOrReplaceChild(
                "crystal_right",
                CubeListBuilder.create()
                        .texOffs(20, 13).addBox(-1.0F, -3.6F, -1.0F, 2.0F, 4.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-1.6F, -2.8F, 1.4F, -0.25F, 0.0F, -0.36F));

        // Armored beetle head + clicking pincer mandibles + swaying antennae
        PartDefinition head = bodyRoot.addOrReplaceChild(
                "head",
                CubeListBuilder.create()
                        .texOffs(30, 13).addBox(-2.0F, -1.5F, -3.0F, 4.0F, 3.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -0.8F, -3.5F));

        head.addOrReplaceChild(
                "mandible_left",
                CubeListBuilder.create()
                        .texOffs(46, 13).addBox(-0.5F, -0.5F, -2.8F, 1.0F, 1.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(1.2F, 0.5F, -2.8F, 0.0F, 0.26F, 0.0F));

        head.addOrReplaceChild(
                "mandible_right",
                CubeListBuilder.create()
                        .texOffs(55, 13).addBox(-0.5F, -0.5F, -2.8F, 1.0F, 1.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-1.2F, 0.5F, -2.8F, 0.0F, -0.26F, 0.0F));

        head.addOrReplaceChild(
                "antenna_left",
                CubeListBuilder.create()
                        .texOffs(0, 22).addBox(-0.5F, -0.5F, -3.8F, 1.0F, 1.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(1.4F, -1.1F, -2.6F, -0.45F, -0.32F, 0.0F));

        head.addOrReplaceChild(
                "antenna_right",
                CubeListBuilder.create()
                        .texOffs(12, 22).addBox(-0.5F, -0.5F, -3.8F, 1.0F, 1.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-1.4F, -1.1F, -2.6F, -0.45F, 0.32F, 0.0F));

        // 6 outward-splayed skittering legs contacting ground cleanly around Y = 24.0
        bodyRoot.addOrReplaceChild(
                "leg_l0",
                CubeListBuilder.create()
                        .texOffs(0, 30).addBox(0.0F, -0.5F, -0.5F, 4.0F, 1.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(2.9F, 0.5F, -2.0F, 0.0F, 0.36F, 0.64F));
        bodyRoot.addOrReplaceChild(
                "leg_l1",
                CubeListBuilder.create()
                        .texOffs(12, 30).addBox(0.0F, -0.5F, -0.5F, 4.0F, 1.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(2.9F, 0.5F, 0.3F, 0.0F, 0.0F, 0.64F));
        bodyRoot.addOrReplaceChild(
                "leg_l2",
                CubeListBuilder.create()
                        .texOffs(24, 30).addBox(0.0F, -0.5F, -0.5F, 4.0F, 1.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(2.9F, 0.5F, 2.6F, 0.0F, -0.36F, 0.64F));

        bodyRoot.addOrReplaceChild(
                "leg_r0",
                CubeListBuilder.create()
                        .texOffs(0, 34).addBox(-4.0F, -0.5F, -0.5F, 4.0F, 1.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-2.9F, 0.5F, -2.0F, 0.0F, -0.36F, -0.64F));
        bodyRoot.addOrReplaceChild(
                "leg_r1",
                CubeListBuilder.create()
                        .texOffs(12, 34).addBox(-4.0F, -0.5F, -0.5F, 4.0F, 1.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-2.9F, 0.5F, 0.3F, 0.0F, 0.0F, -0.64F));
        bodyRoot.addOrReplaceChild(
                "leg_r2",
                CubeListBuilder.create()
                        .texOffs(24, 34).addBox(-4.0F, -0.5F, -0.5F, 4.0F, 1.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-2.9F, 0.5F, 2.6F, 0.0F, 0.36F, -0.64F));

        return LayerDefinition.create(mesh, 64, 64);
    }

    @Override
    public void setupAnim(AmethystCrystalBeetleRenderState state) {
        super.setupAnim(state);
        this.resetPose();

        float age = Float.isFinite(state.ageInTicks) ? state.ageInTicks : 0.0F;
        float walkPos = Float.isFinite(state.walkAnimationPos) ? state.walkAnimationPos : 0.0F;
        float walkSpeed = Float.isFinite(state.walkAnimationSpeed)
                ? Math.clamp(state.walkAnimationSpeed, 0.0F, 1.5F) : 0.0F;
        float deathFactor = (Float.isFinite(state.deathTime) && state.deathTime > 0.0F)
                ? Math.clamp(state.deathTime / 16.0F, 0.0F, 1.0F) : 0.0F;
        float aliveScale = 1.0F - deathFactor;

        // Subtle armored chassis sway during rapid skittering
        float skitterBoost = state.startled ? 1.55F : (state.skittering ? 1.25F : 1.0F);
        float phase = walkPos * 1.45F * skitterBoost + age * (state.startled ? 0.32F : 0.06F);
        float legAmp = (0.08F + walkSpeed * 0.48F * skitterBoost) * aliveScale;

        this.bodyRoot.zRot = Mth.sin(phase) * 0.045F * walkSpeed * aliveScale;
        this.bodyRoot.y += Mth.sin(age * 0.16F) * 0.14F * aliveScale;

        // Head look + rhythmic clicking mandibles + twitching antennae
        float headYaw = Float.isFinite(state.yRot) ? Math.clamp(state.yRot, -36.0F, 36.0F) * Mth.DEG_TO_RAD * 0.55F : 0.0F;
        float headPitch = Float.isFinite(state.xRot) ? Math.clamp(state.xRot, -24.0F, 24.0F) * Mth.DEG_TO_RAD * 0.45F : 0.0F;
        this.head.yRot = headYaw * aliveScale;
        this.head.xRot = headPitch * aliveScale;

        float mandibleFreq = state.startled ? 0.65F : 0.24F;
        float mandibleSnap = Math.abs(Mth.sin(age * mandibleFreq)) * (state.startled ? 0.36F : 0.20F) * aliveScale;
        this.mandibleLeft.yRot -= mandibleSnap;
        this.mandibleRight.yRot += mandibleSnap;

        float antWave = Mth.sin(age * 0.30F) * 0.16F * aliveScale;
        this.antennaLeft.xRot += antWave;
        this.antennaRight.xRot -= antWave;
        this.antennaLeft.yRot += Mth.cos(age * 0.22F) * 0.12F * aliveScale;
        this.antennaRight.yRot -= Mth.cos(age * 0.22F) * 0.12F * aliveScale;

        // Authentic insect alternating tripod gait: Tripod A = {L0, R1, L2}, Tripod B = {R0, L1, R2}
        float yawA = Mth.sin(phase) * legAmp;
        float liftA = Math.max(0.0F, Mth.cos(phase)) * legAmp * 0.55F;
        float yawB = -yawA;
        float liftB = Math.max(0.0F, -Mth.cos(phase)) * legAmp * 0.55F;

        // Left legs: L0 (A), L1 (B), L2 (A)
        this.legs[0].yRot += yawA;
        this.legs[0].zRot -= liftA;
        this.legs[1].yRot += yawB;
        this.legs[1].zRot -= liftB;
        this.legs[2].yRot += yawA;
        this.legs[2].zRot -= liftA;

        // Right legs: R0 (B), R1 (A), R2 (B)
        this.legs[3].yRot -= yawB;
        this.legs[3].zRot += liftB;
        this.legs[4].yRot -= yawA;
        this.legs[4].zRot += liftA;
        this.legs[5].yRot -= yawB;
        this.legs[5].zRot += liftB;

        if (deathFactor > 0.001F) {
            float ease = deathFactor * deathFactor * (3.0F - 2.0F * deathFactor);
            this.bodyRoot.zRot += Mth.PI * ease;
            this.bodyRoot.y += 1.6F * ease;
        }
    }

    public ModelPart getLeg(int index) {
        return this.legs[index];
    }

    public ModelPart getMandibleLeft() {
        return this.mandibleLeft;
    }

    public ModelPart getMandibleRight() {
        return this.mandibleRight;
    }
}
