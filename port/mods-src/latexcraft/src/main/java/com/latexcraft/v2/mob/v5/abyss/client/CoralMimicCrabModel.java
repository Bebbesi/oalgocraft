package com.latexcraft.v2.mob.v5.abyss.client;

import com.latexcraft.v2.mob.v5.abyss.CoralMimicCrabEntity;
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
 * MC 26.4 articulated armored amethyst-coral giant reef crab {@link EntityModel} for
 * {@code latexcraft:coral_mimic_crab} (64x64 non-overlapping Box UV, zero Z-fighting,
 * zero per-frame allocations).
 *
 * <p>Features a domed basalt-amethyst carapace crowned with glowing coral crystal spires,
 * stalked eyes, snapping twin articulated pincers (upper + lower jaws on both arms), and
 * 6 animated 2-segment crustacean legs.
 */
public class CoralMimicCrabModel extends EntityModel<CoralMimicCrabRenderState> {
    public static final ModelLayerLocation LAYER_LOCATION = new ModelLayerLocation(
            Identifier.fromNamespaceAndPath("latexcraft", CoralMimicCrabEntity.ENTITY_ID), "main");

    private final ModelPart carapace;
    private final ModelPart eyeRight;
    private final ModelPart eyeLeft;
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

    public CoralMimicCrabModel(ModelPart root) {
        super(root);
        this.carapace = root.getChild("carapace");
        this.eyeRight = this.carapace.getChild("eye_right");
        this.eyeLeft = this.carapace.getChild("eye_left");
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

        // Ground is Y=24.0; carapace at Y=18.2, 6 jointed legs reach down to Y=24.0
        PartDefinition carapace = root.addOrReplaceChild("carapace",
                CubeListBuilder.create()
                        .texOffs(0, 0).addBox(-6.0F, -3.5F, -5.0F, 12.0F, 5.0F, 10.0F, CubeDeformation.NONE)
                        .texOffs(0, 15).addBox(-5.0F, 1.6F, -4.0F, 10.0F, 2.0F, 8.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 18.2F, 0.0F));

        // Glowing sculpted amethyst-coral crystal spires crowning the carapace (clean clearance above Y=-3.6)
        carapace.addOrReplaceChild("coral_crest_center",
                CubeListBuilder.create()
                        .texOffs(0, 26).addBox(-2.0F, -6.0F, -2.0F, 4.0F, 6.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, -3.6F, 0.0F, -0.10F, 0.25F, 0.0F));

        carapace.addOrReplaceChild("coral_crest_right",
                CubeListBuilder.create()
                        .texOffs(16, 26).addBox(-1.5F, -5.0F, -1.5F, 3.0F, 5.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-3.6F, -3.6F, 0.4F, 0.08F, 0.0F, -0.34F));

        carapace.addOrReplaceChild("coral_crest_left",
                CubeListBuilder.create()
                        .texOffs(16, 26).mirror().addBox(-1.5F, -5.0F, -1.5F, 3.0F, 5.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(3.6F, -3.6F, 0.4F, 0.08F, 0.0F, 0.34F));

        carapace.addOrReplaceChild("coral_crest_back",
                CubeListBuilder.create()
                        .texOffs(44, 0).addBox(-2.0F, -4.0F, -1.5F, 4.0F, 4.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, -3.6F, 3.2F, -0.36F, 0.0F, 0.0F));

        // Stalked glowing reef eyes
        carapace.addOrReplaceChild("eye_right",
                CubeListBuilder.create()
                        .texOffs(28, 48).addBox(-1.0F, -3.0F, -1.0F, 2.0F, 3.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-2.6F, -2.5F, -5.15F, 0.28F, -0.14F, 0.0F));

        carapace.addOrReplaceChild("eye_left",
                CubeListBuilder.create()
                        .texOffs(28, 48).mirror().addBox(-1.0F, -3.0F, -1.0F, 2.0F, 3.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(2.6F, -2.5F, -5.15F, 0.28F, 0.14F, 0.0F));

        // Twin Armored Snapping Pincers (Right & Left: arm + articulated upper & lower claws)
        PartDefinition armR = carapace.addOrReplaceChild("pincer_arm_right",
                CubeListBuilder.create()
                        .texOffs(28, 26).addBox(-1.5F, -1.5F, -5.0F, 3.0F, 3.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-6.15F, 0.2F, -4.0F, 0.06F, 0.34F, 0.0F));

        armR.addOrReplaceChild("claw_right_upper",
                CubeListBuilder.create()
                        .texOffs(0, 38).addBox(-2.0F, -2.5F, -6.0F, 4.0F, 3.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, -0.4F, -5.15F, -0.18F, -0.18F, 0.0F));

        armR.addOrReplaceChild("claw_right_lower",
                CubeListBuilder.create()
                        .texOffs(20, 38).addBox(-2.0F, 0.0F, -5.0F, 4.0F, 2.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, 0.6F, -5.15F, 0.22F, -0.18F, 0.0F));

        PartDefinition armL = carapace.addOrReplaceChild("pincer_arm_left",
                CubeListBuilder.create()
                        .texOffs(28, 26).mirror().addBox(-1.5F, -1.5F, -5.0F, 3.0F, 3.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(6.15F, 0.2F, -4.0F, 0.06F, -0.34F, 0.0F));

        armL.addOrReplaceChild("claw_left_upper",
                CubeListBuilder.create()
                        .texOffs(0, 38).mirror().addBox(-2.0F, -2.5F, -6.0F, 4.0F, 3.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, -0.4F, -5.15F, -0.18F, 0.18F, 0.0F));

        armL.addOrReplaceChild("claw_left_lower",
                CubeListBuilder.create()
                        .texOffs(20, 38).mirror().addBox(-2.0F, 0.0F, -5.0F, 4.0F, 2.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, 0.6F, -5.15F, 0.22F, 0.18F, 0.0F));

        // 6 Animated 2-Segment Crustacean Crab Legs (3 pairs mounted cleanly outside carapace |x| >= 6.15)
        addCrabLeg(carapace, "leg_r1", true, -2.4F, 0.26F);
        addCrabLeg(carapace, "leg_r2", true, 0.4F, 0.0F);
        addCrabLeg(carapace, "leg_r3", true, 3.2F, -0.28F);

        addCrabLeg(carapace, "leg_l1", false, -2.4F, -0.26F);
        addCrabLeg(carapace, "leg_l2", false, 0.4F, 0.0F);
        addCrabLeg(carapace, "leg_l3", false, 3.2F, 0.28F);

        return LayerDefinition.create(mesh, 64, 64);
    }

    private static void addCrabLeg(
            PartDefinition carapace, String name, boolean rightSide, float zOffset, float yRot) {
        if (rightSide) {
            PartDefinition upper = carapace.addOrReplaceChild(name,
                    CubeListBuilder.create()
                            .texOffs(0, 48).addBox(-5.0F, -1.0F, -1.0F, 5.0F, 2.0F, 2.0F, CubeDeformation.NONE),
                    PartPose.offsetAndRotation(-6.15F, 0.9F, zOffset, 0.0F, yRot, -0.18F));
            upper.addOrReplaceChild(name + "_tip",
                    CubeListBuilder.create()
                            .texOffs(16, 48).addBox(-1.0F, 0.0F, -1.0F, 2.0F, 5.0F, 2.0F, CubeDeformation.NONE),
                    PartPose.offsetAndRotation(-4.8F, 0.6F, 0.0F, 0.0F, 0.0F, 0.28F));
        } else {
            PartDefinition upper = carapace.addOrReplaceChild(name,
                    CubeListBuilder.create()
                            .texOffs(0, 48).mirror().addBox(0.0F, -1.0F, -1.0F, 5.0F, 2.0F, 2.0F, CubeDeformation.NONE),
                    PartPose.offsetAndRotation(6.15F, 0.9F, zOffset, 0.0F, yRot, 0.18F));
            upper.addOrReplaceChild(name + "_tip",
                    CubeListBuilder.create()
                            .texOffs(16, 48).mirror().addBox(-1.0F, 0.0F, -1.0F, 2.0F, 5.0F, 2.0F, CubeDeformation.NONE),
                    PartPose.offsetAndRotation(4.8F, 0.6F, 0.0F, 0.0F, 0.0F, -0.28F));
        }
    }

    @Override
    public void setupAnim(CoralMimicCrabRenderState state) {
        super.setupAnim(state);
        this.resetPose();

        float age = Float.isFinite(state.ageInTicks) ? state.ageInTicks : 0.0F;
        float walkPos = Float.isFinite(state.walkAnimationPos) ? state.walkAnimationPos : 0.0F;
        float walkSpeed = Float.isFinite(state.walkAnimationSpeed)
                ? Math.clamp(state.walkAnimationSpeed, 0.0F, 1.0F)
                : 0.0F;
        float headYaw = Float.isFinite(state.yRot) ? Math.clamp(state.yRot, -55.0F, 55.0F) * Mth.DEG_TO_RAD : 0.0F;
        float guard = Float.isFinite(state.guardCharge) ? Math.clamp(state.guardCharge, 0.0F, 1.0F) : 0.0F;
        float snap = Float.isFinite(state.pincerSnapProgress) ? Math.clamp(state.pincerSnapProgress, 0.0F, 1.0F) : 0.0F;

        // Subtle armored breathing & eye-stalk tracking
        float breath = Mth.sin(age * 0.14F);
        this.carapace.y += 0.18F * breath + 1.15F * guard;
        this.carapace.zRot += Mth.sin(walkPos * 0.85F) * 0.07F * walkSpeed;
        this.eyeRight.yRot += headYaw * 0.55F;
        this.eyeLeft.yRot += headYaw * 0.55F;
        this.eyeRight.xRot += 0.05F * breath;
        this.eyeLeft.xRot += 0.05F * breath;

        // Authentic alternating-tripod 6-leg crustacean scuttling gait
        float stride = Mth.sin(walkPos * 1.35F) * 0.38F * walkSpeed;
        float strideOpp = -stride;
        float liftA = Math.max(0.0F, Mth.cos(walkPos * 1.35F)) * 0.28F * walkSpeed;
        float liftB = Math.max(0.0F, -Mth.cos(walkPos * 1.35F)) * 0.28F * walkSpeed;

        // Tripod A: R1, L2, R3
        this.legR1.yRot += stride;
        this.legL2.yRot += stride;
        this.legR3.yRot += stride;
        this.legR1.zRot += liftA;
        this.legL2.zRot -= liftA;
        this.legR3.zRot += liftA;

        // Tripod B: L1, R2, L3
        this.legL1.yRot += strideOpp;
        this.legR2.yRot += strideOpp;
        this.legL3.yRot += strideOpp;
        this.legL1.zRot -= liftB;
        this.legR2.zRot += liftB;
        this.legL3.zRot -= liftB;

        // Snapping twin armored pincers (idle intimidation clack, guard hunker, & violent twin clamp!)
        float idleClack = 0.07F * Mth.sin(age * 0.24F);
        float openDelta = idleClack + 0.32F * guard;
        float thrust = 0.0F;
        if (snap > 0.001F) {
            thrust = Mth.sin(snap * Mth.PI);
            // Wide open at start of snap, then clamps shut forcefully
            openDelta += snap < 0.42F ? (snap / 0.42F) * 0.42F : -0.26F * thrust;
        }
        this.pincerArmRight.xRot -= 0.22F * guard + 0.34F * thrust;
        this.pincerArmLeft.xRot -= 0.22F * guard + 0.34F * thrust;
        this.pincerArmRight.yRot -= 0.26F * guard - 0.18F * thrust;
        this.pincerArmLeft.yRot += 0.26F * guard - 0.18F * thrust;

        this.clawRightUpper.xRot -= openDelta;
        this.clawRightLower.xRot += openDelta;
        this.clawLeftUpper.xRot -= openDelta;
        this.clawLeftLower.xRot += openDelta;
    }
}
