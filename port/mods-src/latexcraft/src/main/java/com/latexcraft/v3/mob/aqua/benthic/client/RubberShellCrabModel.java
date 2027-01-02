package com.latexcraft.v3.mob.aqua.benthic.client;

import com.latexcraft.v3.mob.aqua.benthic.RubberShellCrabEntity;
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
 * Articulated MC 26.4 {@link EntityModel} for {@code latexcraft:v3_rubber_shell_crab}
 * (128x128 strict non-overlapping Box-UV, 26 cubes, 0 per-frame allocations).
 *
 * <p>Features a domed glossy vulcanized-rubber carapace with lateral dorsal ridges, twin stalked
 * luminous eyes, massive articulated snapping pincers with glowing neon-teal tips, and 6 jointed
 * 2-segment crustacean legs grounded cleanly at {@code Y = 24.0}.
 */
public final class RubberShellCrabModel extends EntityModel<RubberShellCrabRenderState> {

    public static final ModelLayerLocation LAYER_LOCATION = new ModelLayerLocation(
            Identifier.fromNamespaceAndPath("latexcraft", RubberShellCrabEntity.ENTITY_ID), "main");

    public static final Identifier TEXTURE_LOCATION = Identifier.fromNamespaceAndPath(
            "latexcraft", "textures/entity/v3/" + RubberShellCrabEntity.ENTITY_ID + ".png");

    public static final Identifier EMISSIVE_TEXTURE_LOCATION = Identifier.fromNamespaceAndPath(
            "latexcraft", "textures/entity/v3/" + RubberShellCrabEntity.ENTITY_ID + "_emissive.png");

    private final ModelPart carapace;
    private final ModelPart eyeLeft;
    private final ModelPart eyeRight;
    private final ModelPart pincerArmRight;
    private final ModelPart clawRightUpper;
    private final ModelPart clawRightLower;
    private final ModelPart pincerArmLeft;
    private final ModelPart clawLeftUpper;
    private final ModelPart clawLeftLower;
    private final ModelPart legR1;
    private final ModelPart legR2;
    private final ModelPart legR3;
    private final ModelPart legL1;
    private final ModelPart legL2;
    private final ModelPart legL3;

    public RubberShellCrabModel(ModelPart root) {
        super(root);
        this.carapace = root.getChild("carapace");
        this.eyeLeft = this.carapace.getChild("eye_left");
        this.eyeRight = this.carapace.getChild("eye_right");
        this.pincerArmRight = this.carapace.getChild("pincer_arm_right");
        this.clawRightUpper = this.pincerArmRight.getChild("claw_right_upper");
        this.clawRightLower = this.pincerArmRight.getChild("claw_right_lower");
        this.pincerArmLeft = this.carapace.getChild("pincer_arm_left");
        this.clawLeftUpper = this.pincerArmLeft.getChild("claw_left_upper");
        this.clawLeftLower = this.pincerArmLeft.getChild("claw_left_lower");
        this.legR1 = this.carapace.getChild("leg_r1");
        this.legR2 = this.carapace.getChild("leg_r2");
        this.legR3 = this.carapace.getChild("leg_r3");
        this.legL1 = this.carapace.getChild("leg_l1");
        this.legL2 = this.carapace.getChild("leg_l2");
        this.legL3 = this.carapace.getChild("leg_l3");
    }

    public static LayerDefinition createBodyLayer() {
        MeshDefinition mesh = new MeshDefinition();
        PartDefinition root = mesh.getRoot();

        // Ground at Y = 24.0; carapace at Y = 18.0 with domed vulcanized shell & dorsal ridges
        PartDefinition carapace = root.addOrReplaceChild(
                "carapace",
                CubeListBuilder.create()
                        .texOffs(0, 0).addBox(-6.0F, -3.0F, -5.0F, 12.0F, 4.0F, 10.0F, CubeDeformation.NONE)
                        .texOffs(46, 0).addBox(-4.5F, -5.0F, -3.5F, 9.0F, 2.0F, 7.0F, CubeDeformation.NONE)
                        .texOffs(80, 0).addBox(-5.0F, 1.0F, -4.0F, 10.0F, 2.0F, 8.0F, CubeDeformation.NONE)
                        .texOffs(46, 11).addBox(3.0F, -4.0F, -2.5F, 2.0F, 1.0F, 5.0F, CubeDeformation.NONE)
                        .texOffs(62, 11).addBox(-5.0F, -4.0F, -2.5F, 2.0F, 1.0F, 5.0F, CubeDeformation.NONE)
                        .texOffs(80, 12).addBox(-3.0F, -1.0F, 5.0F, 6.0F, 3.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 18.0F, 0.0F));

        // Twin stalked glowing crab eyes
        carapace.addOrReplaceChild(
                "eye_left",
                CubeListBuilder.create()
                        .texOffs(98, 12).addBox(-1.0F, -3.0F, -1.0F, 2.0F, 3.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(2.5F, -2.2F, -5.1F, 0.28F, 0.14F, 0.0F));

        carapace.addOrReplaceChild(
                "eye_right",
                CubeListBuilder.create()
                        .texOffs(108, 12).addBox(-1.0F, -3.0F, -1.0F, 2.0F, 3.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-2.5F, -2.2F, -5.1F, 0.28F, -0.14F, 0.0F));

        // Right Snapping Pincer (arm + upper & lower glowing-tipped claws)
        PartDefinition armR = carapace.addOrReplaceChild(
                "pincer_arm_right",
                CubeListBuilder.create()
                        .texOffs(0, 18).addBox(-1.5F, -1.5F, -5.0F, 3.0F, 3.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-6.1F, 0.2F, -3.8F, 0.06F, 0.34F, 0.0F));

        armR.addOrReplaceChild(
                "claw_right_upper",
                CubeListBuilder.create()
                        .texOffs(18, 18).addBox(-2.0F, -2.0F, -6.0F, 4.0F, 3.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, -0.3F, -5.1F, -0.18F, -0.16F, 0.0F));

        armR.addOrReplaceChild(
                "claw_right_lower",
                CubeListBuilder.create()
                        .texOffs(40, 18).addBox(-1.5F, 0.0F, -5.0F, 3.0F, 2.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, 0.7F, -5.1F, 0.22F, -0.16F, 0.0F));

        // Left Snapping Pincer
        PartDefinition armL = carapace.addOrReplaceChild(
                "pincer_arm_left",
                CubeListBuilder.create()
                        .texOffs(58, 18).addBox(-1.5F, -1.5F, -5.0F, 3.0F, 3.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(6.1F, 0.2F, -3.8F, 0.06F, -0.34F, 0.0F));

        armL.addOrReplaceChild(
                "claw_left_upper",
                CubeListBuilder.create()
                        .texOffs(76, 18).addBox(-2.0F, -2.0F, -6.0F, 4.0F, 3.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, -0.3F, -5.1F, -0.18F, 0.16F, 0.0F));

        armL.addOrReplaceChild(
                "claw_left_lower",
                CubeListBuilder.create()
                        .texOffs(98, 18).addBox(-1.5F, 0.0F, -5.0F, 3.0F, 2.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, 0.7F, -5.1F, 0.22F, 0.16F, 0.0F));

        // 6 Articulated 2-Segment Crustacean Walking Legs (strictly non-overlapping unique UVs)
        addCrabLeg(carapace, "leg_r1", true, -2.4F, 0.26F, 0, 0);
        addCrabLeg(carapace, "leg_r2", true, 0.4F, 0.0F, 16, 10);
        addCrabLeg(carapace, "leg_r3", true, 3.2F, -0.26F, 32, 20);
        addCrabLeg(carapace, "leg_l1", false, -2.4F, -0.26F, 48, 30);
        addCrabLeg(carapace, "leg_l2", false, 0.4F, 0.0F, 64, 40);
        addCrabLeg(carapace, "leg_l3", false, 3.2F, 0.26F, 80, 50);

        return LayerDefinition.create(mesh, 128, 128);
    }

    private static void addCrabLeg(
            PartDefinition carapace,
            String name,
            boolean rightSide,
            float zOffset,
            float yRot,
            int upperU,
            int tipU
    ) {
        if (rightSide) {
            PartDefinition upper = carapace.addOrReplaceChild(
                    name,
                    CubeListBuilder.create()
                            .texOffs(upperU, 30).addBox(-5.0F, -1.0F, -1.0F, 5.0F, 2.0F, 2.0F, CubeDeformation.NONE),
                    PartPose.offsetAndRotation(-6.1F, 1.0F, zOffset, 0.0F, yRot, -0.18F));
            upper.addOrReplaceChild(
                    name + "_tip",
                    CubeListBuilder.create()
                            .texOffs(tipU, 38).addBox(-1.0F, 0.0F, -1.0F, 2.0F, 5.0F, 2.0F, CubeDeformation.NONE),
                    PartPose.offsetAndRotation(-4.8F, 0.5F, 0.0F, 0.0F, 0.0F, 0.26F));
        } else {
            PartDefinition upper = carapace.addOrReplaceChild(
                    name,
                    CubeListBuilder.create()
                            .texOffs(upperU, 30).addBox(0.0F, -1.0F, -1.0F, 5.0F, 2.0F, 2.0F, CubeDeformation.NONE),
                    PartPose.offsetAndRotation(6.1F, 1.0F, zOffset, 0.0F, yRot, 0.18F));
            upper.addOrReplaceChild(
                    name + "_tip",
                    CubeListBuilder.create()
                            .texOffs(tipU, 38).addBox(-1.0F, 0.0F, -1.0F, 2.0F, 5.0F, 2.0F, CubeDeformation.NONE),
                    PartPose.offsetAndRotation(4.8F, 0.5F, 0.0F, 0.0F, 0.0F, -0.26F));
        }
    }

    @Override
    public void setupAnim(RubberShellCrabRenderState state) {
        super.setupAnim(state);
        this.resetPose();

        float age = Float.isFinite(state.ageInTicks) ? state.ageInTicks : 0.0F;
        float walkPos = Float.isFinite(state.walkAnimationPos) ? state.walkAnimationPos : 0.0F;
        float walkSpeed = Float.isFinite(state.walkAnimationSpeed)
                ? Math.clamp(state.walkAnimationSpeed, 0.0F, 1.0F) : 0.0F;
        float headYaw = Float.isFinite(state.yRot) ? Math.clamp(state.yRot, -50.0F, 50.0F) * Mth.DEG_TO_RAD : 0.0F;
        float guard = Float.isFinite(state.guardCharge) ? Math.clamp(state.guardCharge, 0.0F, 1.0F) : 0.0F;
        float snap = Float.isFinite(state.pincerSnapProgress)
                ? Math.clamp(state.pincerSnapProgress, 0.0F, 1.0F) : 0.0F;

        float breath = Mth.sin(age * 0.15F);
        this.carapace.y += 0.16F * breath + 1.05F * guard;
        this.carapace.zRot += Mth.sin(walkPos * 0.90F) * 0.07F * walkSpeed;
        if (state.inLiquid) {
            this.carapace.xRot += 0.05F * Mth.sin(age * 0.18F);
        }

        this.eyeLeft.yRot += headYaw * 0.55F;
        this.eyeRight.yRot += headYaw * 0.55F;
        this.eyeLeft.xRot += 0.05F * breath;
        this.eyeRight.xRot += 0.05F * breath;

        // Alternating-tripod 6-leg crustacean scuttling gait
        float stride = Mth.sin(walkPos * 1.40F) * 0.38F * walkSpeed;
        float strideOpp = -stride;
        float liftA = Math.max(0.0F, Mth.cos(walkPos * 1.40F)) * 0.26F * walkSpeed;
        float liftB = Math.max(0.0F, -Mth.cos(walkPos * 1.40F)) * 0.26F * walkSpeed;

        this.legR1.yRot += stride;
        this.legL2.yRot += stride;
        this.legR3.yRot += stride;
        this.legR1.zRot += liftA;
        this.legL2.zRot -= liftA;
        this.legR3.zRot += liftA;

        this.legL1.yRot += strideOpp;
        this.legR2.yRot += strideOpp;
        this.legL3.yRot += strideOpp;
        this.legL1.zRot -= liftB;
        this.legR2.zRot += liftB;
        this.legL3.zRot -= liftB;

        // Articulated snapping pincer animation
        float idleClack = 0.08F * Mth.sin(age * (state.alert ? 0.35F : 0.20F));
        float openDelta = idleClack + 0.30F * guard;
        float thrust = 0.0F;
        if (snap > 0.001F) {
            thrust = Mth.sin(snap * Mth.PI);
            openDelta += snap < 0.42F ? (snap / 0.42F) * 0.40F : -0.26F * thrust;
        }
        this.pincerArmRight.xRot -= 0.22F * guard + 0.32F * thrust;
        this.pincerArmLeft.xRot -= 0.22F * guard + 0.32F * thrust;
        this.pincerArmRight.yRot -= 0.24F * guard - 0.16F * thrust;
        this.pincerArmLeft.yRot += 0.24F * guard - 0.16F * thrust;

        this.clawRightUpper.xRot -= openDelta;
        this.clawRightLower.xRot += openDelta;
        this.clawLeftUpper.xRot -= openDelta;
        this.clawLeftLower.xRot += openDelta;
    }
}
