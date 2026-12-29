package com.latexcraft.v2.client.model;

import com.latexcraft.v2.ModIdsV2;
import net.minecraft.client.model.EntityModel;
import net.minecraft.client.model.geom.ModelLayerLocation;
import net.minecraft.client.model.geom.ModelPart;
import net.minecraft.client.model.geom.PartPose;
import net.minecraft.client.model.geom.builders.CubeDeformation;
import net.minecraft.client.model.geom.builders.CubeListBuilder;
import net.minecraft.client.model.geom.builders.LayerDefinition;
import net.minecraft.client.model.geom.builders.MeshDefinition;
import net.minecraft.client.model.geom.builders.PartDefinition;
import net.minecraft.client.renderer.entity.state.LivingEntityRenderState;
import net.minecraft.util.Mth;

/**
 * MC 26.4 entity model for {@code latexcraft:goo_slime_stalker} (~1.4m hunched dripping goo/latex
 * predator).
 *
 * <p>Exact box coordinates, pivots, and 64x64 UV offsets exported 1:1 from
 * {@code blockbench_models/w5/goo_slime_stalker.bbmodel}.
 */
public class GooSlimeStalkerModel extends EntityModel<LivingEntityRenderState> {
    public static final ModelLayerLocation LAYER_LOCATION =
            new ModelLayerLocation(ModIdsV2.id(ModIdsV2.GOO_SLIME_STALKER), "main");

    private final ModelPart body;
    private final ModelPart torsoUpper;
    private final ModelPart head;
    private final ModelPart jaw;
    private final ModelPart rightArm;
    private final ModelPart rightForearm;
    private final ModelPart leftArm;
    private final ModelPart leftForearm;
    private final ModelPart rightLeg;
    private final ModelPart rightShin;
    private final ModelPart leftLeg;
    private final ModelPart leftShin;
    private final ModelPart tendrilLeft;
    private final ModelPart tendrilLeftTip;
    private final ModelPart tendrilRight;
    private final ModelPart tendrilRightTip;

    public GooSlimeStalkerModel(ModelPart root) {
        super(root);
        this.body = root.getChild("body");
        this.torsoUpper = this.body.getChild("torso_upper");
        this.head = this.torsoUpper.getChild("head");
        this.jaw = this.head.getChild("jaw");
        this.rightArm = this.torsoUpper.getChild("right_arm");
        this.rightForearm = this.rightArm.getChild("right_forearm");
        this.leftArm = this.torsoUpper.getChild("left_arm");
        this.leftForearm = this.leftArm.getChild("left_forearm");
        this.rightLeg = this.body.getChild("right_leg");
        this.rightShin = this.rightLeg.getChild("right_shin");
        this.leftLeg = this.body.getChild("left_leg");
        this.leftShin = this.leftLeg.getChild("left_shin");
        this.tendrilLeft = this.torsoUpper.getChild("tendril_left");
        this.tendrilLeftTip = this.tendrilLeft.getChild("tendril_left_tip");
        this.tendrilRight = this.torsoUpper.getChild("tendril_right");
        this.tendrilRightTip = this.tendrilRight.getChild("tendril_right_tip");
    }

    public static LayerDefinition createBodyLayer() {
        MeshDefinition meshdefinition = new MeshDefinition();
        PartDefinition root = meshdefinition.getRoot();

        PartDefinition body = root.addOrReplaceChild("body",
                CubeListBuilder.create()
                        .texOffs(0, 25).addBox(-3.0F, -2.0F, -2.5F, 6.0F, 4.0F, 5.0F, CubeDeformation.NONE) // pelvis
                , PartPose.offset(0.0F, 13.0F, 1.5F));

        PartDefinition torso_upper = body.addOrReplaceChild("torso_upper",
                CubeListBuilder.create()
                        .texOffs(0, 0).addBox(-4.0F, -5.0F, -5.5F, 8.0F, 6.0F, 7.0F, CubeDeformation.NONE) // ribcage
                        .texOffs(40, 41).addBox(-3.0F, -7.0F, -4.0F, 6.0F, 2.0F, 5.0F, CubeDeformation.NONE) // shoulder_hump
                        .texOffs(56, 48).addBox(-1.0F, -9.0F, -2.5F, 2.0F, 3.0F, 2.0F, CubeDeformation.NONE) // spine_upper
                        .texOffs(20, 49).addBox(-1.0F, -7.5F, 0.0F, 2.0F, 3.0F, 2.0F, CubeDeformation.NONE) // spine_mid
                        .texOffs(28, 49).addBox(-1.0F, -3.5F, 1.5F, 2.0F, 3.0F, 2.0F, CubeDeformation.NONE) // spine_lower
                        .texOffs(26, 54).addBox(-2.0F, 1.0F, -5.5F, 4.0F, 2.0F, 1.0F, CubeDeformation.NONE) // chest_drip
                , PartPose.offset(0.0F, -2.5F, -1.0F));

        PartDefinition head = torso_upper.addOrReplaceChild("head",
                CubeListBuilder.create()
                        .texOffs(30, 0).addBox(-3.5F, -4.5F, -7.0F, 7.0F, 6.0F, 7.0F, CubeDeformation.NONE) // head_cranium
                        .texOffs(0, 49).addBox(-2.5F, -5.5F, -6.0F, 5.0F, 1.0F, 5.0F, CubeDeformation.NONE) // head_dome
                , PartPose.offset(0.0F, -3.0F, -5.5F));

        PartDefinition jaw = head.addOrReplaceChild("jaw",
                CubeListBuilder.create()
                        .texOffs(22, 33).addBox(-3.0F, 0.0F, -5.5F, 6.0F, 2.0F, 6.0F, CubeDeformation.NONE) // jaw_main
                        .texOffs(36, 49).addBox(-2.5F, 2.0F, -5.0F, 1.0F, 3.0F, 1.0F, CubeDeformation.NONE) // jaw_drip_r
                        .texOffs(56, 30).addBox(1.5F, 2.0F, -5.0F, 1.0F, 2.0F, 1.0F, CubeDeformation.NONE) // jaw_drip_l
                , PartPose.offset(0.0F, 1.5F, -1.0F));

        PartDefinition right_arm = torso_upper.addOrReplaceChild("right_arm",
                CubeListBuilder.create()
                        .texOffs(32, 23).addBox(-2.0F, -0.5F, -1.5F, 3.0F, 7.0F, 3.0F, CubeDeformation.NONE) // r_upper_arm
                , PartPose.offset(-4.5F, -3.0F, -3.0F));

        PartDefinition right_forearm = right_arm.addOrReplaceChild("right_forearm",
                CubeListBuilder.create()
                        .texOffs(44, 23).addBox(-1.5F, 0.0F, -2.5F, 3.0F, 7.0F, 3.0F, CubeDeformation.NONE) // r_forearm
                        .texOffs(58, 6).addBox(-1.5F, 6.5F, -3.5F, 1.0F, 3.0F, 2.0F, CubeDeformation.NONE) // r_claw_outer
                        .texOffs(16, 34).addBox(0.5F, 6.5F, -3.5F, 1.0F, 3.0F, 2.0F, CubeDeformation.NONE) // r_claw_inner
                , PartPose.offset(-0.5F, 6.5F, 0.0F));

        PartDefinition left_arm = torso_upper.addOrReplaceChild("left_arm",
                CubeListBuilder.create()
                        .texOffs(0, 13).addBox(-1.0F, -1.0F, -2.0F, 4.0F, 8.0F, 4.0F, CubeDeformation.NONE) // l_upper_arm
                , PartPose.offset(4.5F, -3.0F, -3.0F));

        PartDefinition left_forearm = left_arm.addOrReplaceChild("left_forearm",
                CubeListBuilder.create()
                        .texOffs(16, 13).addBox(-2.0F, 0.0F, -3.5F, 4.0F, 7.0F, 4.0F, CubeDeformation.NONE) // l_forearm
                        .texOffs(58, 0).addBox(1.0F, 5.5F, -4.5F, 1.0F, 4.0F, 2.0F, CubeDeformation.NONE) // l_claw_outer
                        .texOffs(56, 53).addBox(-0.5F, 6.5F, -5.0F, 1.0F, 3.0F, 2.0F, CubeDeformation.NONE) // l_claw_mid
                        .texOffs(20, 54).addBox(-2.0F, 6.0F, -4.5F, 1.0F, 3.0F, 2.0F, CubeDeformation.NONE) // l_claw_inner
                , PartPose.offset(1.0F, 7.0F, 0.0F));

        PartDefinition right_leg = body.addOrReplaceChild("right_leg",
                CubeListBuilder.create()
                        .texOffs(32, 13).addBox(-2.0F, -1.0F, -2.0F, 3.0F, 6.0F, 4.0F, CubeDeformation.NONE) // r_thigh
                , PartPose.offset(-3.0F, 1.0F, 0.5F));

        PartDefinition right_shin = right_leg.addOrReplaceChild("right_shin",
                CubeListBuilder.create()
                        .texOffs(56, 23).addBox(-1.0F, -0.5F, -1.0F, 2.0F, 5.0F, 2.0F, CubeDeformation.NONE) // r_shin
                        .texOffs(0, 42).addBox(-1.5F, 3.5F, -4.0F, 3.0F, 2.0F, 5.0F, CubeDeformation.NONE) // r_foot
                , PartPose.offset(-0.5F, 4.5F, 1.0F));

        PartDefinition left_leg = body.addOrReplaceChild("left_leg",
                CubeListBuilder.create()
                        .texOffs(46, 13).addBox(-1.0F, -1.0F, -2.0F, 3.0F, 6.0F, 4.0F, CubeDeformation.NONE) // l_thigh
                , PartPose.offset(3.0F, 1.0F, 0.5F));

        PartDefinition left_shin = left_leg.addOrReplaceChild("left_shin",
                CubeListBuilder.create()
                        .texOffs(22, 24).addBox(-1.0F, -0.5F, -1.0F, 2.0F, 5.0F, 2.0F, CubeDeformation.NONE) // l_shin
                        .texOffs(40, 48).addBox(-1.5F, 3.5F, -4.0F, 3.0F, 2.0F, 5.0F, CubeDeformation.NONE) // l_foot
                , PartPose.offset(0.5F, 4.5F, 1.0F));

        PartDefinition tendril_left = torso_upper.addOrReplaceChild("tendril_left",
                CubeListBuilder.create()
                        .texOffs(46, 33).addBox(-1.0F, -0.5F, 0.0F, 2.0F, 2.0F, 6.0F, CubeDeformation.NONE) // tl_base
                , PartPose.offset(2.5F, -4.0F, 1.5F));

        PartDefinition tendril_left_tip = tendril_left.addOrReplaceChild("tendril_left_tip",
                CubeListBuilder.create()
                        .texOffs(16, 41).addBox(0.0F, -1.0F, 0.0F, 1.0F, 3.0F, 5.0F, CubeDeformation.NONE) // tl_tip
                        .texOffs(60, 11).addBox(0.0F, 2.0F, 3.5F, 1.0F, 4.0F, 1.0F, CubeDeformation.NONE) // tl_drip
                , PartPose.offset(0.0F, 1.5F, 6.0F));

        PartDefinition tendril_right = torso_upper.addOrReplaceChild("tendril_right",
                CubeListBuilder.create()
                        .texOffs(0, 34).addBox(-1.0F, -0.5F, 0.0F, 2.0F, 2.0F, 6.0F, CubeDeformation.NONE) // tr_base
                , PartPose.offset(-2.5F, -4.0F, 1.5F));

        PartDefinition tendril_right_tip = tendril_right.addOrReplaceChild("tendril_right_tip",
                CubeListBuilder.create()
                        .texOffs(28, 41).addBox(-1.0F, -1.0F, 0.0F, 1.0F, 3.0F, 5.0F, CubeDeformation.NONE) // tr_tip
                        .texOffs(60, 16).addBox(-1.0F, 2.0F, 3.5F, 1.0F, 4.0F, 1.0F, CubeDeformation.NONE) // tr_drip
                , PartPose.offset(0.0F, 1.5F, 6.0F));
        return LayerDefinition.create(meshdefinition, 64, 64);
    }

    @Override
    public void setupAnim(LivingEntityRenderState state) {
        super.setupAnim(state);

        float age = state.ageInTicks;
        float walkPos = state.walkAnimationPos;
        float walkSpeed = Math.clamp(state.walkAnimationSpeed, 0.0F, 1.0F);

        // Head look tracking
        this.head.yRot = Math.clamp(state.yRot, -60.0F, 60.0F) * Mth.DEG_TO_RAD;
        this.head.xRot = Math.clamp(state.xRot, -45.0F, 45.0F) * Mth.DEG_TO_RAD;

        // Predatory hunched breathing & idle sway
        float breath = Mth.sin(age * 0.14F);
        float sway = Mth.cos(age * 0.09F);
        this.body.y += breath * 0.35F + Math.abs(Mth.sin(walkPos * 0.6662F)) * walkSpeed * 0.75F;
        this.body.zRot = sway * 0.035F;
        this.torsoUpper.xRot = 0.08F + breath * 0.045F + walkSpeed * 0.14F;

        // Dripping jagged jaw pulse (snaps wider during kinetic hit / lunge)
        float attackPulse = state.ticksSinceKineticHitFeedback > 0.0F
                ? Mth.sin(Math.clamp(state.ticksSinceKineticHitFeedback / 10.0F, 0.0F, 1.0F) * Mth.PI)
                : 0.0F;
        this.jaw.xRot = 0.12F + Math.max(0.0F, Mth.sin(age * 0.21F)) * 0.14F + attackPulse * 0.48F;

        // Crouching digitigrade stride
        float legSwing = Mth.cos(walkPos * 0.6662F) * 0.95F * walkSpeed;
        float legSwingOpp = Mth.cos(walkPos * 0.6662F + Mth.PI) * 0.95F * walkSpeed;
        this.rightLeg.xRot = legSwing - 0.12F;
        this.leftLeg.xRot = legSwingOpp - 0.12F;
        this.rightShin.xRot = 0.18F + Math.max(0.0F, -legSwing) * 0.55F;
        this.leftShin.xRot = 0.18F + Math.max(0.0F, -legSwingOpp) * 0.55F;

        // Long asymmetrical clawed arms (heavier left slam-claw reaches lower/further)
        this.rightArm.xRot = legSwingOpp * 0.75F - 0.18F + breath * 0.05F - attackPulse * 0.85F;
        this.rightArm.zRot = 0.08F + sway * 0.04F;
        this.rightForearm.xRot = -0.28F - Math.abs(legSwingOpp) * 0.22F - attackPulse * 0.35F;

        this.leftArm.xRot = legSwing * 0.82F - 0.24F - breath * 0.06F - attackPulse * 1.15F;
        this.leftArm.zRot = -0.10F - sway * 0.05F;
        this.leftForearm.xRot = -0.34F - Math.abs(legSwing) * 0.25F - attackPulse * 0.40F;

        // 2 dripping trailing back tendrils: sinuous out-of-phase wave
        float tWaveL = Mth.sin(age * 0.18F);
        float tWaveR = Mth.sin(age * 0.18F + 1.8F);
        this.tendrilLeft.xRot = -0.12F + tWaveL * 0.16F + walkSpeed * 0.22F;
        this.tendrilLeft.yRot = 0.18F + Mth.cos(age * 0.13F) * 0.18F;
        this.tendrilLeftTip.xRot = -0.18F + Mth.sin(age * 0.18F - 0.9F) * 0.26F;
        this.tendrilLeftTip.yRot = Mth.cos(age * 0.13F - 0.8F) * 0.22F;

        this.tendrilRight.xRot = -0.12F + tWaveR * 0.16F + walkSpeed * 0.22F;
        this.tendrilRight.yRot = -0.18F - Mth.cos(age * 0.13F + 1.2F) * 0.18F;
        this.tendrilRightTip.xRot = -0.18F + Mth.sin(age * 0.18F + 0.9F) * 0.26F;
        this.tendrilRightTip.yRot = -Mth.cos(age * 0.13F + 0.4F) * 0.22F;
    }

    /**
     * Optional helper for custom renderers/states with an explicit melee lunge progress {@code [0..1]}.
     */
    public void applyAttackLunge(float attackProgress) {
        float p = Mth.sin(Math.clamp(attackProgress, 0.0F, 1.0F) * Mth.PI);
        this.torsoUpper.xRot += p * 0.28F;
        this.jaw.xRot += p * 0.55F;
        this.leftArm.xRot -= p * 1.25F;
        this.rightArm.xRot -= p * 0.95F;
    }
}
