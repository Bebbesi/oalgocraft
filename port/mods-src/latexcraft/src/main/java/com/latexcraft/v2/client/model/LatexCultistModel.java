package com.latexcraft.v2.client.model;

import com.latexcraft.v2.ModIdsV2;
import com.mojang.blaze3d.vertex.PoseStack;
import net.minecraft.client.model.ArmedModel;
import net.minecraft.client.model.EntityModel;
import net.minecraft.client.model.HumanoidModel;
import net.minecraft.client.model.geom.ModelLayerLocation;
import net.minecraft.client.model.geom.ModelPart;
import net.minecraft.client.model.geom.PartPose;
import net.minecraft.client.model.geom.builders.CubeDeformation;
import net.minecraft.client.model.geom.builders.CubeListBuilder;
import net.minecraft.client.model.geom.builders.LayerDefinition;
import net.minecraft.client.model.geom.builders.MeshDefinition;
import net.minecraft.client.model.geom.builders.PartDefinition;
import net.minecraft.client.renderer.entity.state.ArmedEntityRenderState;
import net.minecraft.client.renderer.entity.state.LivingEntityRenderState;
import net.minecraft.resources.Identifier;
import net.minecraft.util.Mth;
import net.minecraft.world.entity.HumanoidArm;

/**
 * MC 26.4 {@link EntityModel} for the LatexCraft v2.0 {@code latex_cultist} mob.
 *
 * <p>Exact 1:1 bone/pivot/box-UV export from {@code blockbench_models/w5/latex_cultist.bbmodel}
 * mapped onto the 64x64 {@code assets/latexcraft/textures/entity/latex_cultist.png} atlas.
 * Implements {@link ArmedModel} with a dedicated {@code right_hand_anchor} child bone for cleanly
 * holding {@code cult_goo_glaive} or other cult weapons.
 */
public class LatexCultistModel<S extends LivingEntityRenderState>
        extends EntityModel<S> implements ArmedModel<S> {

    public static final ModelLayerLocation LAYER_LOCATION =
            new ModelLayerLocation(ModIdsV2.id(ModIdsV2.LATEX_CULTIST), "main");

    public static final Identifier TEXTURE_LOCATION =
            ModIdsV2.id("textures/entity/latex_cultist.png");

    /**
     * Optional render-state contract that {@code LatexCultistRenderState} may implement so
     * {@link #setupAnim(LivingEntityRenderState)} automatically drives attack swings, eerie
     * chanting sway, and ritual arm-raise poses without tight coupling.
     */
    public interface CultistPoseProvider {
        /** Normalized melee/glaive attack progress in {@code [0, 1]}. */
        default float getCultistAttackProgress() {
            return 0.0F;
        }

        /** Normalized chanting intensity in {@code [0, 1]}. */
        default float getCultistChantProgress() {
            return 0.0F;
        }

        /** Normalized arm-raise / casting pose intensity in {@code [0, 1]}. */
        default float getCultistArmRaiseProgress() {
            return 0.0F;
        }
    }

    private final ModelPart head;
    private final ModelPart body;
    private final ModelPart coattailBack;
    private final ModelPart tabardFront;
    private final ModelPart coattailLeft;
    private final ModelPart coattailRight;
    private final ModelPart rightArm;
    private final ModelPart rightHandAnchor;
    private final ModelPart leftArm;
    private final ModelPart rightLeg;
    private final ModelPart leftLeg;

    public LatexCultistModel(ModelPart root) {
        super(root);
        this.head = root.getChild("head");
        this.body = root.getChild("body");
        this.coattailBack = this.body.getChild("coattail_back");
        this.tabardFront = this.body.getChild("tabard_front");
        this.coattailLeft = this.body.getChild("coattail_left");
        this.coattailRight = this.body.getChild("coattail_right");
        this.rightArm = root.getChild("right_arm");
        this.rightHandAnchor = this.rightArm.getChild("right_hand_anchor");
        this.leftArm = root.getChild("left_arm");
        this.rightLeg = root.getChild("right_leg");
        this.leftLeg = root.getChild("left_leg");
    }

    public static LayerDefinition createBodyLayer() {
        MeshDefinition mesh = new MeshDefinition();
        PartDefinition root = mesh.getRoot();

        // --- HEAD: hooded latex cowl + dual-filter gas-mask respirator ---
        root.addOrReplaceChild(
                "head",
                CubeListBuilder.create()
                        .texOffs(0, 0).addBox(-4.0F, -8.0F, -4.0F, 8.0F, 8.0F, 8.0F, CubeDeformation.NONE)
                        .texOffs(0, 32).addBox(-4.0F, -9.0F, -2.0F, 8.0F, 1.0F, 7.0F, CubeDeformation.NONE)
                        .texOffs(32, 8).addBox(-4.0F, -8.0F, 4.0F, 8.0F, 7.0F, 1.0F, CubeDeformation.NONE)
                        .texOffs(0, 54).addBox(-4.0F, -8.0F, -5.0F, 8.0F, 1.0F, 1.0F, CubeDeformation.NONE)
                        .texOffs(50, 8).addBox(-2.0F, -3.0F, -6.0F, 4.0F, 3.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(56, 0).addBox(2.0F, -2.0F, -6.0F, 2.0F, 2.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(56, 0).mirror(true).addBox(-4.0F, -2.0F, -6.0F, 2.0F, 2.0F, 2.0F, CubeDeformation.NONE)
                        .mirror(false),
                PartPose.offset(0.0F, 1.0F, 0.0F));

        // --- BODY: glossy catsuit torso, steel-ring harness & cult sigil, collar, belt pack ---
        PartDefinition body = root.addOrReplaceChild(
                "body",
                CubeListBuilder.create()
                        .texOffs(0, 16).addBox(-4.0F, 0.0F, -2.0F, 8.0F, 11.0F, 4.0F, CubeDeformation.NONE)
                        .texOffs(32, 0).addBox(-3.0F, -1.0F, -3.0F, 6.0F, 2.0F, 6.0F, CubeDeformation.NONE)
                        .texOffs(50, 32).addBox(-3.0F, 2.0F, -3.0F, 6.0F, 4.0F, 1.0F, CubeDeformation.NONE)
                        .texOffs(50, 37).addBox(-3.0F, 8.0F, 2.0F, 6.0F, 3.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 1.0F, 0.0F));

        // Flowing split rubber coat-tails & front tabard hanging from belt
        body.addOrReplaceChild(
                "coattail_back",
                CubeListBuilder.create()
                        .texOffs(32, 42).addBox(1.0F, 0.0F, 0.0F, 3.0F, 9.0F, 1.0F, CubeDeformation.NONE)
                        .texOffs(32, 42).mirror(true).addBox(-4.0F, 0.0F, 0.0F, 3.0F, 9.0F, 1.0F, CubeDeformation.NONE)
                        .mirror(false),
                PartPose.offset(0.0F, 10.0F, 2.0F));

        body.addOrReplaceChild(
                "tabard_front",
                CubeListBuilder.create()
                        .texOffs(40, 42).addBox(-2.0F, 0.0F, -1.0F, 4.0F, 8.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 10.0F, -2.0F));

        body.addOrReplaceChild(
                "coattail_left",
                CubeListBuilder.create()
                        .texOffs(50, 42).addBox(0.0F, 0.0F, -2.0F, 1.0F, 7.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offset(4.0F, 10.0F, 0.0F));

        body.addOrReplaceChild(
                "coattail_right",
                CubeListBuilder.create()
                        .texOffs(50, 42).mirror(true).addBox(-1.0F, 0.0F, -2.0F, 1.0F, 7.0F, 4.0F, CubeDeformation.NONE)
                        .mirror(false),
                PartPose.offset(-4.0F, 10.0F, 0.0F));

        // --- RIGHT ARM: flared shoulder pauldron + glossy sleeve + armored gauntlet + weapon anchor ---
        PartDefinition rightArm = root.addOrReplaceChild(
                "right_arm",
                CubeListBuilder.create()
                        .texOffs(24, 16).addBox(-3.0F, -2.0F, -2.0F, 4.0F, 12.0F, 4.0F, CubeDeformation.NONE)
                        .texOffs(30, 32).addBox(-4.0F, -3.0F, -3.0F, 4.0F, 4.0F, 6.0F, CubeDeformation.NONE)
                        .texOffs(0, 49).addBox(-3.0F, -3.0F, -2.0F, 4.0F, 1.0F, 4.0F, CubeDeformation.NONE)
                        .texOffs(0, 40).addBox(-3.0F, 4.0F, -2.0F, 4.0F, 5.0F, 4.0F, new CubeDeformation(0.35F)),
                PartPose.offset(-5.0F, 3.0F, 0.0F));

        rightArm.addOrReplaceChild(
                "right_hand_anchor",
                CubeListBuilder.create(),
                PartPose.offset(-1.0F, 9.0F, -1.0F));

        // --- LEFT ARM: mirrored pauldron + glossy sleeve + armored gauntlet ---
        root.addOrReplaceChild(
                "left_arm",
                CubeListBuilder.create()
                        .texOffs(24, 16).mirror(true).addBox(-1.0F, -2.0F, -2.0F, 4.0F, 12.0F, 4.0F, CubeDeformation.NONE)
                        .texOffs(30, 32).mirror(true).addBox(0.0F, -3.0F, -3.0F, 4.0F, 4.0F, 6.0F, CubeDeformation.NONE)
                        .texOffs(0, 49).mirror(true).addBox(-1.0F, -3.0F, -2.0F, 4.0F, 1.0F, 4.0F, CubeDeformation.NONE)
                        .texOffs(0, 40).mirror(true).addBox(-1.0F, 4.0F, -2.0F, 4.0F, 5.0F, 4.0F, new CubeDeformation(0.35F))
                        .mirror(false),
                PartPose.offset(5.0F, 3.0F, 0.0F));

        // --- RIGHT LEG & TALL BUCKLED LATEX BOOT ---
        root.addOrReplaceChild(
                "right_leg",
                CubeListBuilder.create()
                        .texOffs(40, 16).addBox(-2.0F, 0.0F, -2.0F, 4.0F, 12.0F, 4.0F, CubeDeformation.NONE)
                        .texOffs(16, 42).addBox(-2.0F, 4.0F, -2.0F, 4.0F, 8.0F, 4.0F, new CubeDeformation(0.35F)),
                PartPose.offset(-2.0F, 12.0F, 0.0F));

        // --- LEFT LEG & TALL BUCKLED LATEX BOOT ---
        root.addOrReplaceChild(
                "left_leg",
                CubeListBuilder.create()
                        .texOffs(40, 16).mirror(true).addBox(-2.0F, 0.0F, -2.0F, 4.0F, 12.0F, 4.0F, CubeDeformation.NONE)
                        .texOffs(16, 42).mirror(true).addBox(-2.0F, 4.0F, -2.0F, 4.0F, 8.0F, 4.0F, new CubeDeformation(0.35F))
                        .mirror(false),
                PartPose.offset(2.0F, 12.0F, 0.0F));

        return LayerDefinition.create(mesh, 64, 64);
    }

    @Override
    public void setupAnim(S state) {
        this.resetPose();

        float age = state.ageInTicks;
        float walkPos = state.walkAnimationPos;
        float walkSpeed = state.walkAnimationSpeed;

        // 1. Head look
        this.head.yRot = state.yRot * Mth.DEG_TO_RAD;
        this.head.xRot = state.xRot * Mth.DEG_TO_RAD;

        // 2. Stride & idle breathing
        float limbSwing = Mth.cos(walkPos * 0.6662F) * 1.15F * walkSpeed;
        this.rightLeg.xRot = limbSwing;
        this.leftLeg.xRot = -limbSwing;

        float armSwing = Mth.cos(walkPos * 0.6662F + Mth.PI) * 0.78F * walkSpeed;
        this.rightArm.xRot = armSwing;
        this.leftArm.xRot = -armSwing;

        // Subtle gothic breathing & menacing idle arm flare
        float breath = Mth.sin(age * 0.08F);
        this.rightArm.zRot = 0.06F + breath * 0.03F;
        this.leftArm.zRot = -0.06F - breath * 0.03F;
        this.rightArm.xRot += Mth.sin(age * 0.06F) * 0.04F;
        this.leftArm.xRot -= Mth.sin(age * 0.06F) * 0.04F;

        // 3. Flowing split rubber coat-tails & tabard kinematics
        float walkBillow = Math.min(1.0F, walkSpeed) * 0.34F;
        float flutter = Mth.sin(age * 0.14F) * 0.04F;
        this.coattailBack.xRot = 0.10F + walkBillow + Math.abs(limbSwing) * 0.16F + flutter;
        this.tabardFront.xRot = -0.05F - walkBillow * 0.45F - Mth.sin(walkPos * 0.6662F) * 0.12F * walkSpeed;
        this.coattailLeft.zRot = -0.08F - walkBillow * 0.30F - Math.abs(limbSwing) * 0.10F;
        this.coattailRight.zRot = 0.08F + walkBillow * 0.30F + Math.abs(limbSwing) * 0.10F;

        // 4. ArmedEntityRenderState integration (glaive hold + swing)
        float attackProgress = 0.0F;
        float chantProgress = 0.0F;
        float armRaiseProgress = 0.0F;

        if (state instanceof ArmedEntityRenderState armed) {
            attackProgress = Math.max(attackProgress, armed.swingAnimation);
            if (armed.rightArmPose == HumanoidModel.ArmPose.ITEM) {
                this.rightArm.xRot = this.rightArm.xRot * 0.5F - 0.35F;
            } else if (armed.rightArmPose == HumanoidModel.ArmPose.THROW_TRIDENT
                    || armed.rightArmPose == HumanoidModel.ArmPose.SPEAR) {
                armRaiseProgress = Math.max(armRaiseProgress, 0.85F);
            }
            if (armed.leftArmPose == HumanoidModel.ArmPose.ITEM) {
                this.leftArm.xRot = this.leftArm.xRot * 0.5F - 0.30F;
            }
        }

        if (state instanceof CultistPoseProvider provider) {
            attackProgress = Math.max(attackProgress, provider.getCultistAttackProgress());
            chantProgress = Math.max(chantProgress, provider.getCultistChantProgress());
            armRaiseProgress = Math.max(armRaiseProgress, provider.getCultistArmRaiseProgress());
        }

        applyCombatAndChantPose(attackProgress, chantProgress, armRaiseProgress, age);
    }

    /**
     * Applies glaive attack swing, eerie cultist chanting sway, and ritual arm-raise poses.
     * Can also be called directly from a custom renderer if desired.
     */
    public void applyCombatAndChantPose(
            float attackProgress,
            float chantProgress,
            float armRaiseProgress,
            float ageInTicks) {

        // Glaive slash / lunge swing
        if (attackProgress > 0.001F) {
            float p = Math.clamp(attackProgress, 0.0F, 1.0F);
            float slash = Mth.sin(p * Mth.PI);
            float windup = Mth.sin((1.0F - (1.0F - p) * (1.0F - p)) * Mth.PI);
            this.body.yRot = Mth.sin(Mth.sqrt(p) * Mth.TWO_PI) * 0.22F;
            this.rightArm.xRot = -1.65F * slash + 0.35F * windup;
            this.rightArm.yRot = -0.35F * slash;
            this.rightArm.zRot += 0.18F * slash;
            this.leftArm.xRot = -0.45F * slash;
            this.coattailBack.xRot += 0.18F * slash;
        }

        // Eerie masked chanting sway
        if (chantProgress > 0.001F) {
            float c = Math.clamp(chantProgress, 0.0F, 1.0F);
            float sway = Mth.sin(ageInTicks * 0.22F);
            this.head.xRot += (-0.18F + Mth.cos(ageInTicks * 0.22F) * 0.08F) * c;
            this.head.zRot += sway * 0.12F * c;
            this.body.xRot += 0.06F * c;
            this.leftArm.xRot = Mth.lerp(c, this.leftArm.xRot, -1.25F + sway * 0.15F);
            this.leftArm.zRot = Mth.lerp(c, this.leftArm.zRot, -0.38F);
            this.rightArm.xRot = Mth.lerp(c, this.rightArm.xRot, -0.85F - sway * 0.10F);
            this.coattailBack.xRot += 0.12F * c;
        }

        // Ritual / summoning arm-raise pose (both arms lifted high, glaive raised)
        if (armRaiseProgress > 0.001F) {
            float r = Math.clamp(armRaiseProgress, 0.0F, 1.0F);
            float tremor = Mth.sin(ageInTicks * 0.55F) * 0.09F;
            this.rightArm.xRot = Mth.lerp(r, this.rightArm.xRot, -2.55F + tremor);
            this.rightArm.zRot = Mth.lerp(r, this.rightArm.zRot, 0.36F);
            this.leftArm.xRot = Mth.lerp(r, this.leftArm.xRot, -2.45F - tremor);
            this.leftArm.zRot = Mth.lerp(r, this.leftArm.zRot, -0.36F);
            this.head.xRot = Mth.lerp(r, this.head.xRot, -0.25F);
        }
    }

    @Override
    public void translateToHand(S state, HumanoidArm arm, PoseStack poseStack) {
        if (arm == HumanoidArm.RIGHT) {
            this.rightArm.translateAndRotate(poseStack);
            this.rightHandAnchor.translateAndRotate(poseStack);
        } else {
            this.leftArm.translateAndRotate(poseStack);
            poseStack.translate(1.0F / 16.0F, 9.0F / 16.0F, -1.0F / 16.0F);
        }
    }

    public ModelPart getHead() {
        return this.head;
    }

    public ModelPart getBody() {
        return this.body;
    }

    public ModelPart getRightArm() {
        return this.rightArm;
    }

    public ModelPart getRightHandAnchor() {
        return this.rightHandAnchor;
    }

    public ModelPart getLeftArm() {
        return this.leftArm;
    }
}
