package com.latexcraft.v2.client.model;

import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.entity.goo.client.GooSlimeStalkerRenderState;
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
 * Upgraded MC 26.4 entity model for {@code latexcraft:goo_slime_stalker} (~1.4m hunched dripping
 * obsidian-latex predator, 128x128 Box UV with dedicated non-overlapping faces &amp; emissive
 * {@code goo_slime_stalker_eyes.png} support).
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
                        .texOffs(0, 0).addBox(-3.0F, -2.0F, -2.5F, 6.0F, 4.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 13.0F, 1.5F));

        PartDefinition torsoUpper = body.addOrReplaceChild("torso_upper",
                CubeListBuilder.create()
                        .texOffs(24, 0).addBox(-4.0F, -5.0F, -5.5F, 8.0F, 6.0F, 7.0F, CubeDeformation.NONE)
                        .texOffs(56, 0).addBox(-3.0F, -7.0F, -4.0F, 6.0F, 2.0F, 5.0F, CubeDeformation.NONE)
                        .texOffs(80, 0).addBox(-4.4F, -4.5F, -5.0F, 1.0F, 5.0F, 6.0F, CubeDeformation.NONE)
                        .texOffs(96, 0).addBox(3.4F, -4.5F, -5.0F, 1.0F, 5.0F, 6.0F, CubeDeformation.NONE)
                        .texOffs(112, 0).addBox(-1.0F, -9.2F, -2.5F, 2.0F, 3.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(112, 6).addBox(-1.0F, -7.5F, 0.0F, 2.0F, 3.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(120, 0).addBox(-1.0F, -3.5F, 1.5F, 2.0F, 3.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(112, 12).addBox(-2.0F, 1.0F, -5.5F, 4.0F, 2.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -2.5F, -1.0F));

        PartDefinition head = torsoUpper.addOrReplaceChild("head",
                CubeListBuilder.create()
                        .texOffs(0, 16).addBox(-3.5F, -4.5F, -7.0F, 7.0F, 6.0F, 7.0F, CubeDeformation.NONE)
                        .texOffs(30, 16).addBox(-2.5F, -5.5F, -6.0F, 5.0F, 1.0F, 5.0F, CubeDeformation.NONE)
                        .texOffs(52, 16).addBox(-3.5F, -4.8F, -7.5F, 7.0F, 1.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(110, 16).addBox(-2.4F, 1.3F, -6.6F, 1.0F, 1.0F, 1.0F, CubeDeformation.NONE)
                        .texOffs(116, 16).addBox(1.4F, 1.3F, -6.6F, 1.0F, 1.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -3.0F, -5.5F));

        head.addOrReplaceChild("jaw",
                CubeListBuilder.create()
                        .texOffs(72, 16).addBox(-3.0F, 0.0F, -5.5F, 6.0F, 2.0F, 6.0F, CubeDeformation.NONE)
                        .texOffs(98, 16).addBox(-2.5F, 2.0F, -5.0F, 1.0F, 3.0F, 1.0F, CubeDeformation.NONE)
                        .texOffs(104, 16).addBox(1.5F, 2.0F, -5.0F, 1.0F, 2.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 1.5F, -1.0F));

        PartDefinition rightArm = torsoUpper.addOrReplaceChild("right_arm",
                CubeListBuilder.create()
                        .texOffs(0, 32).addBox(-2.0F, -0.5F, -1.5F, 3.0F, 7.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offset(-4.5F, -3.0F, -3.0F));

        rightArm.addOrReplaceChild("right_forearm",
                CubeListBuilder.create()
                        .texOffs(14, 32).addBox(-1.5F, 0.0F, -2.5F, 3.0F, 7.0F, 3.0F, CubeDeformation.NONE)
                        .texOffs(28, 32).addBox(-1.5F, 6.5F, -3.5F, 1.0F, 3.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(36, 32).addBox(0.5F, 6.5F, -3.5F, 1.0F, 3.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offset(-0.5F, 6.5F, 0.0F));

        PartDefinition leftArm = torsoUpper.addOrReplaceChild("left_arm",
                CubeListBuilder.create()
                        .texOffs(46, 32).addBox(-1.0F, -1.0F, -2.0F, 4.0F, 8.0F, 4.0F, CubeDeformation.NONE)
                        .texOffs(82, 32).addBox(-1.5F, -2.2F, -2.5F, 5.0F, 3.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offset(4.5F, -3.0F, -3.0F));

        leftArm.addOrReplaceChild("left_forearm",
                CubeListBuilder.create()
                        .texOffs(64, 32).addBox(-2.0F, 0.0F, -3.5F, 4.0F, 7.0F, 4.0F, CubeDeformation.NONE)
                        .texOffs(104, 32).addBox(1.0F, 5.5F, -4.5F, 1.0F, 4.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(112, 32).addBox(-0.5F, 6.2F, -5.0F, 1.0F, 4.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(120, 32).addBox(-2.0F, 6.0F, -4.5F, 1.0F, 3.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offset(1.0F, 7.0F, 0.0F));

        PartDefinition rightLeg = body.addOrReplaceChild("right_leg",
                CubeListBuilder.create()
                        .texOffs(0, 48).addBox(-2.0F, -1.0F, -2.0F, 3.0F, 6.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offset(-3.0F, 1.0F, 0.5F));

        rightLeg.addOrReplaceChild("right_shin",
                CubeListBuilder.create()
                        .texOffs(16, 48).addBox(-1.0F, -0.5F, -1.0F, 2.0F, 5.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(26, 48).addBox(-1.5F, 3.5F, -4.0F, 3.0F, 2.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offset(-0.5F, 4.5F, 1.0F));

        PartDefinition leftLeg = body.addOrReplaceChild("left_leg",
                CubeListBuilder.create()
                        .texOffs(44, 48).addBox(-1.0F, -1.0F, -2.0F, 3.0F, 6.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offset(3.0F, 1.0F, 0.5F));

        leftLeg.addOrReplaceChild("left_shin",
                CubeListBuilder.create()
                        .texOffs(60, 48).addBox(-1.0F, -0.5F, -1.0F, 2.0F, 5.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(70, 48).addBox(-1.5F, 3.5F, -4.0F, 3.0F, 2.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offset(0.5F, 4.5F, 1.0F));

        PartDefinition tendrilLeft = torsoUpper.addOrReplaceChild("tendril_left",
                CubeListBuilder.create()
                        .texOffs(0, 64).addBox(-1.0F, -0.5F, 0.0F, 2.0F, 2.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offset(2.5F, -4.0F, 1.5F));

        tendrilLeft.addOrReplaceChild("tendril_left_tip",
                CubeListBuilder.create()
                        .texOffs(18, 64).addBox(0.0F, -1.0F, 0.0F, 1.0F, 3.0F, 5.0F, CubeDeformation.NONE)
                        .texOffs(32, 64).addBox(0.0F, 2.0F, 3.5F, 1.0F, 4.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 1.5F, 6.0F));

        PartDefinition tendrilRight = torsoUpper.addOrReplaceChild("tendril_right",
                CubeListBuilder.create()
                        .texOffs(40, 64).addBox(-1.0F, -0.5F, 0.0F, 2.0F, 2.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offset(-2.5F, -4.0F, 1.5F));

        tendrilRight.addOrReplaceChild("tendril_right_tip",
                CubeListBuilder.create()
                        .texOffs(58, 64).addBox(-1.0F, -1.0F, 0.0F, 1.0F, 3.0F, 5.0F, CubeDeformation.NONE)
                        .texOffs(72, 64).addBox(-1.0F, 2.0F, 3.5F, 1.0F, 4.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 1.5F, 6.0F));

        return LayerDefinition.create(meshdefinition, 128, 128);
    }

    @Override
    public void setupAnim(LivingEntityRenderState state) {
        super.setupAnim(state);
        this.resetPose();

        float age = Float.isFinite(state.ageInTicks) ? state.ageInTicks : 0.0F;
        float walkPos = Float.isFinite(state.walkAnimationPos) ? state.walkAnimationPos : 0.0F;
        float walkSpeed = Float.isFinite(state.walkAnimationSpeed)
                ? Math.clamp(state.walkAnimationSpeed, 0.0F, 1.0F)
                : 0.0F;
        float deathFactor = state.deathTime > 0.0F
                ? Math.clamp(state.deathTime / 18.0F, 0.0F, 1.0F)
                : 0.0F;
        float aliveScale = 1.0F - deathFactor;

        boolean leaping = state instanceof GooSlimeStalkerRenderState gooState && gooState.isLeaping;
        float windup = state instanceof GooSlimeStalkerRenderState gooState
                && Float.isFinite(gooState.pounceWindupProgress)
                ? Math.clamp(gooState.pounceWindupProgress, 0.0F, 1.0F) * aliveScale
                : 0.0F;

        // 1. Head look tracking
        float headYaw = Float.isFinite(state.yRot) ? Math.clamp(state.yRot, -60.0F, 60.0F) * Mth.DEG_TO_RAD : 0.0F;
        float headPitch = Float.isFinite(state.xRot) ? Math.clamp(state.xRot, -45.0F, 45.0F) * Mth.DEG_TO_RAD : 0.0F;
        this.head.yRot = headYaw * aliveScale;
        this.head.xRot = headPitch * aliveScale;

        // 2. Predatory hunched breathing & idle sway
        float breath = Mth.sin(age * 0.14F) * aliveScale;
        float sway = Mth.cos(age * 0.09F) * aliveScale;
        this.body.y += breath * 0.35F + Math.abs(Mth.sin(walkPos * 0.6662F)) * walkSpeed * 0.75F * aliveScale;
        this.body.zRot = sway * 0.035F;
        this.torsoUpper.xRot = (0.10F + breath * 0.045F + walkSpeed * 0.16F) * aliveScale;

        // Dripping jagged jaw pulse (snaps wider during kinetic hit / windup / leap)
        float attackPulse = state.ticksSinceKineticHitFeedback > 0.0F
                ? Mth.sin(Math.clamp(state.ticksSinceKineticHitFeedback / 10.0F, 0.0F, 1.0F) * Mth.PI) * aliveScale
                : 0.0F;
        this.jaw.xRot = (0.12F + Math.max(0.0F, Mth.sin(age * 0.21F)) * 0.14F) * aliveScale
                + attackPulse * 0.48F + windup * 0.42F + (leaping ? 0.38F * aliveScale : 0.0F);

        // 3. Multi-phase limbs: windup coil, airborne leap, or hunched digitigrade lope
        if (windup > 0.02F) {
            float coil = Mth.sin(windup * Mth.HALF_PI);
            this.body.y += 2.8F * coil;
            this.torsoUpper.xRot += 0.26F * coil;
            this.rightLeg.xRot = -0.42F * coil;
            this.leftLeg.xRot = -0.42F * coil;
            this.rightShin.xRot = 0.62F * coil;
            this.leftShin.xRot = 0.62F * coil;
            // Pull giant left slam-claw back overhead in dramatic telegraph!
            this.leftArm.xRot = -1.65F * coil;
            this.leftArm.zRot = -0.25F * coil;
            this.leftForearm.xRot = -0.45F * coil;
            this.rightArm.xRot = -0.65F * coil;
            this.rightForearm.xRot = -0.35F * coil;
        } else if (leaping && aliveScale > 0.05F) {
            this.body.xRot = -0.22F * aliveScale;
            this.rightLeg.xRot = 0.55F * aliveScale;
            this.leftLeg.xRot = 0.55F * aliveScale;
            this.rightShin.xRot = 0.45F * aliveScale;
            this.leftShin.xRot = 0.45F * aliveScale;
            this.rightArm.xRot = -1.05F * aliveScale;
            this.leftArm.xRot = -1.25F * aliveScale;
            this.rightForearm.xRot = -0.35F * aliveScale;
            this.leftForearm.xRot = -0.42F * aliveScale;
        } else {
            float legSwing = Mth.cos(walkPos * 0.6662F) * 0.95F * walkSpeed * aliveScale;
            float legSwingOpp = Mth.cos(walkPos * 0.6662F + Mth.PI) * 0.95F * walkSpeed * aliveScale;
            this.rightLeg.xRot = legSwing - 0.12F * aliveScale;
            this.leftLeg.xRot = legSwingOpp - 0.12F * aliveScale;
            this.rightShin.xRot = (0.18F + Math.max(0.0F, -legSwing) * 0.55F) * aliveScale;
            this.leftShin.xRot = (0.18F + Math.max(0.0F, -legSwingOpp) * 0.55F) * aliveScale;

            this.rightArm.xRot = legSwingOpp * 0.75F - 0.18F * aliveScale + breath * 0.05F - attackPulse * 0.85F;
            this.rightArm.zRot = (0.08F + sway * 0.04F) * aliveScale;
            this.rightForearm.xRot = (-0.28F - Math.abs(legSwingOpp) * 0.22F) * aliveScale - attackPulse * 0.35F;

            this.leftArm.xRot = legSwing * 0.82F - 0.24F * aliveScale - breath * 0.06F - attackPulse * 1.15F;
            this.leftArm.zRot = (-0.10F - sway * 0.05F) * aliveScale;
            this.leftForearm.xRot = (-0.34F - Math.abs(legSwing) * 0.25F) * aliveScale - attackPulse * 0.40F;
        }

        // 4. Two dripping trailing back tendrils: sinuous out-of-phase wave
        float tWaveL = Mth.sin(age * 0.18F) * aliveScale;
        float tWaveR = Mth.sin(age * 0.18F + 1.8F) * aliveScale;
        this.tendrilLeft.xRot = (-0.12F + walkSpeed * 0.22F) * aliveScale + tWaveL * 0.16F;
        this.tendrilLeft.yRot = (0.18F + Mth.cos(age * 0.13F) * 0.18F) * aliveScale;
        this.tendrilLeftTip.xRot = (-0.18F + Mth.sin(age * 0.18F - 0.9F) * 0.26F) * aliveScale;
        this.tendrilLeftTip.yRot = Mth.cos(age * 0.13F - 0.8F) * 0.22F * aliveScale;

        this.tendrilRight.xRot = (-0.12F + walkSpeed * 0.22F) * aliveScale + tWaveR * 0.16F;
        this.tendrilRight.yRot = (-0.18F - Mth.cos(age * 0.13F + 1.2F) * 0.18F) * aliveScale;
        this.tendrilRightTip.xRot = (-0.18F + Mth.sin(age * 0.18F + 0.9F) * 0.26F) * aliveScale;
        this.tendrilRightTip.yRot = -Mth.cos(age * 0.13F + 0.4F) * 0.22F * aliveScale;

        // 5. Melting viscous death collapse
        if (deathFactor > 0.001F) {
            float ease = deathFactor * deathFactor * (3.0F - 2.0F * deathFactor);
            this.body.y += 6.2F * ease;
            this.torsoUpper.xRot += 0.65F * ease;
            this.head.xRot += 0.35F * ease;
            this.jaw.xRot += 0.52F * ease;
            this.leftArm.xRot -= 0.72F * ease;
            this.leftArm.zRot -= 0.65F * ease;
            this.rightArm.xRot -= 0.60F * ease;
            this.rightArm.zRot += 0.60F * ease;
            this.tendrilLeft.xRot -= 0.68F * ease;
            this.tendrilRight.xRot -= 0.68F * ease;
        }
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
