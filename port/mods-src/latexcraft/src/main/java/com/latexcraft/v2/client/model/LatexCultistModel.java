package com.latexcraft.v2.client.model;

import com.latexcraft.v2.ModIdsV2;
import com.mojang.blaze3d.vertex.PoseStack;
import com.mojang.math.Axis;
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
 * Upgraded MC 26.4 {@link EntityModel} for {@code latexcraft:latex_cultist} (128x128 Box UV +
 * emissive layer).
 *
 * <p>Features a pointed gothic ritual hood with cowl overhang, sculpted dual-canister gas-mask
 * respirator with glowing cyan goggle lenses and breathing tube, layered mantle collar, embossed
 * occult chest sigil, hip alchemy goo vials, tiered winged spaulders, flowing split rubber
 * coattails &amp; runed tabard, and buckled knee-high boots. Preserves full {@link ArmedModel}
 * compatibility with {@code right_hand_anchor} for wielding {@code cult_goo_glaive}.
 */
public class LatexCultistModel<S extends LivingEntityRenderState>
        extends EntityModel<S> implements ArmedModel<S> {

    public static final ModelLayerLocation LAYER_LOCATION =
            new ModelLayerLocation(ModIdsV2.id(ModIdsV2.LATEX_CULTIST), "main");

    public static final Identifier TEXTURE_LOCATION =
            ModIdsV2.id("textures/entity/latex_cultist.png");

    public static final Identifier EMISSIVE_TEXTURE_LOCATION =
            ModIdsV2.id("textures/entity/latex_cultist_emissive.png");

    /**
     * Optional render-state contract that {@code LatexCultistRenderState} implements so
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

    private static final float RIGHT_HAND_ANCHOR_REST_X = -1.0F;
    private static final float RIGHT_HAND_ANCHOR_REST_Y = 9.0F;
    private static final float RIGHT_HAND_ANCHOR_REST_Z = -1.0F;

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
    private float activeLevitation;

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

        // --- HEAD: pointed ritual hood + beveled cyan respirator goggles + dual canisters + tube ---
        root.addOrReplaceChild(
                "head",
                CubeListBuilder.create()
                        .texOffs(0, 0).addBox(-4.0F, -8.0F, -4.0F, 8.0F, 8.0F, 8.0F, CubeDeformation.NONE)
                        .texOffs(88, 13).addBox(-4.5F, -10.2F, -4.0F, 9.0F, 3.0F, 9.0F, CubeDeformation.NONE)
                        .texOffs(44, 25).addBox(-2.5F, -10.5F, 3.5F, 5.0F, 5.0F, 4.0F, CubeDeformation.NONE)
                        .texOffs(8, 31).addBox(-4.5F, -8.6F, -5.4F, 9.0F, 2.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(44, 16).addBox(-4.0F, -8.0F, 3.5F, 8.0F, 7.0F, 2.0F, CubeDeformation.NONE)
                        // Sculpted dual-canister gas mask & glowing ocular goggle lenses
                        .texOffs(30, 31).addBox(-3.5F, -5.6F, -4.8F, 3.0F, 2.0F, 1.0F, CubeDeformation.NONE)
                        .texOffs(30, 31).mirror(true).addBox(0.5F, -5.6F, -4.8F, 3.0F, 2.0F, 1.0F, CubeDeformation.NONE)
                        .mirror(false)
                        .texOffs(110, 25).addBox(-2.0F, -3.2F, -6.5F, 4.0F, 3.0F, 3.0F, CubeDeformation.NONE)
                        .texOffs(24, 26).addBox(2.0F, -2.5F, -6.2F, 2.0F, 2.0F, 3.0F, CubeDeformation.NONE)
                        .texOffs(24, 26).mirror(true).addBox(-4.0F, -2.5F, -6.2F, 2.0F, 2.0F, 3.0F, CubeDeformation.NONE)
                        .mirror(false)
                        .texOffs(34, 26).addBox(-1.0F, -0.5F, -5.5F, 2.0F, 3.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 1.0F, 0.0F));

        // --- BODY: glossy catsuit torso, high gothic mantle collar, glowing chest sigil & hip vials ---
        PartDefinition body = root.addOrReplaceChild(
                "body",
                CubeListBuilder.create()
                        .texOffs(64, 0).addBox(-4.0F, 0.0F, -2.0F, 8.0F, 11.0F, 4.0F, CubeDeformation.NONE)
                        .texOffs(0, 16).addBox(-5.0F, -1.5F, -3.5F, 10.0F, 3.0F, 7.0F, CubeDeformation.NONE)
                        .texOffs(96, 25).addBox(-3.0F, 2.0F, -2.8F, 6.0F, 5.0F, 1.0F, CubeDeformation.NONE)
                        .texOffs(8, 26).addBox(-3.0F, 8.0F, 2.0F, 6.0F, 3.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(0, 26).addBox(-5.0F, 7.5F, -1.0F, 2.0F, 4.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(0, 26).mirror(true).addBox(3.0F, 7.5F, -1.0F, 2.0F, 4.0F, 2.0F, CubeDeformation.NONE)
                        .mirror(false),
                PartPose.offset(0.0F, 1.0F, 0.0F));

        // Flowing split rubber coat-tails & runed front tabard hanging from belt
        body.addOrReplaceChild(
                "coattail_back",
                CubeListBuilder.create()
                        .texOffs(116, 0).addBox(0.5F, 0.0F, 0.0F, 4.0F, 10.0F, 1.0F, CubeDeformation.NONE)
                        .texOffs(116, 0).mirror(true).addBox(-4.5F, 0.0F, 0.0F, 4.0F, 10.0F, 1.0F, CubeDeformation.NONE)
                        .mirror(false),
                PartPose.offset(0.0F, 10.0F, 2.0F));

        body.addOrReplaceChild(
                "tabard_front",
                CubeListBuilder.create()
                        .texOffs(34, 16).addBox(-2.0F, 0.0F, -1.0F, 4.0F, 9.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 10.0F, -2.0F));

        body.addOrReplaceChild(
                "coattail_left",
                CubeListBuilder.create()
                        .texOffs(88, 0).addBox(0.0F, 0.0F, -2.5F, 1.0F, 8.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offset(4.0F, 10.0F, 0.0F));

        body.addOrReplaceChild(
                "coattail_right",
                CubeListBuilder.create()
                        .texOffs(88, 0).mirror(true).addBox(-1.0F, 0.0F, -2.5F, 1.0F, 8.0F, 5.0F, CubeDeformation.NONE)
                        .mirror(false),
                PartPose.offset(-4.0F, 10.0F, 0.0F));

        // --- RIGHT ARM: tiered winged spaulder + glossy sleeve + runed gauntlet + weapon anchor ---
        PartDefinition rightArm = root.addOrReplaceChild(
                "right_arm",
                CubeListBuilder.create()
                        .texOffs(32, 0).addBox(-3.0F, -2.0F, -2.0F, 4.0F, 12.0F, 4.0F, CubeDeformation.NONE)
                        .texOffs(64, 15).addBox(-4.5F, -3.2F, -3.0F, 5.0F, 4.0F, 6.0F, CubeDeformation.NONE)
                        .texOffs(78, 25).addBox(-5.2F, -4.4F, -2.5F, 4.0F, 2.0F, 5.0F, CubeDeformation.NONE)
                        .texOffs(62, 25).addBox(-3.0F, 4.2F, -2.0F, 4.0F, 5.0F, 4.0F, new CubeDeformation(0.38F)),
                PartPose.offset(-5.0F, 3.0F, 0.0F));

        rightArm.addOrReplaceChild(
                "right_hand_anchor",
                CubeListBuilder.create(),
                PartPose.offset(
                        RIGHT_HAND_ANCHOR_REST_X,
                        RIGHT_HAND_ANCHOR_REST_Y,
                        RIGHT_HAND_ANCHOR_REST_Z));

        // --- LEFT ARM: mirrored tiered spaulder + glossy sleeve + runed gauntlet ---
        root.addOrReplaceChild(
                "left_arm",
                CubeListBuilder.create()
                        .texOffs(32, 0).mirror(true).addBox(-1.0F, -2.0F, -2.0F, 4.0F, 12.0F, 4.0F, CubeDeformation.NONE)
                        .texOffs(64, 15).mirror(true).addBox(-0.5F, -3.2F, -3.0F, 5.0F, 4.0F, 6.0F, CubeDeformation.NONE)
                        .texOffs(78, 25).mirror(true).addBox(1.2F, -4.4F, -2.5F, 4.0F, 2.0F, 5.0F, CubeDeformation.NONE)
                        .texOffs(62, 25).mirror(true).addBox(-1.0F, 4.2F, -2.0F, 4.0F, 5.0F, 4.0F, new CubeDeformation(0.38F))
                        .mirror(false),
                PartPose.offset(5.0F, 3.0F, 0.0F));

        // --- RIGHT LEG & TALL BUCKLED LATEX BOOT ---
        root.addOrReplaceChild(
                "right_leg",
                CubeListBuilder.create()
                        .texOffs(48, 0).addBox(-2.0F, 0.0F, -2.0F, 4.0F, 12.0F, 4.0F, CubeDeformation.NONE)
                        .texOffs(100, 0).addBox(-2.0F, 4.0F, -2.0F, 4.0F, 8.0F, 4.0F, new CubeDeformation(0.38F)),
                PartPose.offset(-2.0F, 12.0F, 0.0F));

        // --- LEFT LEG & TALL BUCKLED LATEX BOOT ---
        root.addOrReplaceChild(
                "left_leg",
                CubeListBuilder.create()
                        .texOffs(48, 0).mirror(true).addBox(-2.0F, 0.0F, -2.0F, 4.0F, 12.0F, 4.0F, CubeDeformation.NONE)
                        .texOffs(100, 0).mirror(true).addBox(-2.0F, 4.0F, -2.0F, 4.0F, 8.0F, 4.0F, new CubeDeformation(0.38F))
                        .mirror(false),
                PartPose.offset(2.0F, 12.0F, 0.0F));

        return LayerDefinition.create(mesh, 128, 128);
    }

    @Override
    public void setupAnim(S state) {
        this.resetPose();
        this.activeLevitation = 0.0F;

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

        // Ritual death collapse
        if (state.deathTime > 0.0F) {
            float d = Math.clamp(state.deathTime / 18.0F, 0.0F, 1.0F);
            this.head.y += d * 5.0F;
            this.body.y += d * 5.0F;
            this.rightArm.y += d * 5.0F;
            this.leftArm.y += d * 5.0F;
            this.body.xRot += d * 0.72F;
            this.head.xRot += d * 0.45F;
        }
    }

    /**
     * Applies glaive attack swing, eerie cultist chanting sway, and ritual staff levitation poses.
     * Can also be called directly from a custom renderer or unit test.
     */
    public void applyCombatAndChantPose(
            float attackProgress,
            float chantProgress,
            float armRaiseProgress,
            float ageInTicks) {
        float age = Float.isFinite(ageInTicks) ? ageInTicks : 0.0F;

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

        if (chantProgress > 0.001F) {
            float c = Math.clamp(chantProgress, 0.0F, 1.0F);
            float sway = Mth.sin(age * 0.22F);
            this.head.xRot += (-0.18F + Mth.cos(age * 0.22F) * 0.08F) * c;
            this.head.zRot += sway * 0.12F * c;
            this.body.xRot += 0.06F * c;
            this.leftArm.xRot = Mth.lerp(c, this.leftArm.xRot, -1.25F + sway * 0.15F);
            this.leftArm.zRot = Mth.lerp(c, this.leftArm.zRot, -0.38F);
            this.rightArm.xRot = Mth.lerp(c, this.rightArm.xRot, -0.85F - sway * 0.10F);
            this.coattailBack.xRot += 0.14F * c;
        }

        // Ritual staff levitation: cultist rises eerily off the ground while the held glaive
        // levitates and gently orbits forward in front of their outstretched hands
        float levitation = Math.max(
                Math.clamp(armRaiseProgress, 0.0F, 1.0F),
                Math.clamp(chantProgress, 0.0F, 1.0F) * 0.65F);
        this.activeLevitation = levitation;
        if (levitation > 0.001F) {
            float bob = Mth.sin(age * 0.18F) * 0.85F;
            float liftPx = (2.6F + bob) * levitation;
            this.head.y -= liftPx;
            this.body.y -= liftPx;
            this.rightArm.y -= liftPx;
            this.leftArm.y -= liftPx;
            this.rightLeg.y -= liftPx;
            this.leftLeg.y -= liftPx;

            // Hovering tucked legs + arcane updraft billowing split coattails & tabard
            this.rightLeg.xRot = Mth.lerp(levitation, this.rightLeg.xRot, 0.34F + Mth.sin(age * 0.16F) * 0.08F);
            this.leftLeg.xRot = Mth.lerp(levitation, this.leftLeg.xRot, 0.24F - Mth.sin(age * 0.16F) * 0.08F);
            this.coattailBack.xRot += 0.32F * levitation + Mth.sin(age * 0.28F) * 0.08F * levitation;
            this.tabardFront.xRot -= 0.22F * levitation;
            this.coattailLeft.zRot -= 0.26F * levitation;
            this.coattailRight.zRot += 0.26F * levitation;

            // Subtle floating orbital offset on right_hand_anchor so cult_goo_glaive levitates
            this.rightHandAnchor.y -= (1.8F + Mth.sin(age * 0.32F) * 0.7F) * levitation;
            this.rightHandAnchor.z -= (1.4F + Mth.cos(age * 0.26F) * 0.5F) * levitation;
            this.rightHandAnchor.yRot += Mth.sin(age * 0.24F) * 0.28F * levitation;
        }

        if (armRaiseProgress > 0.001F) {
            float r = Math.clamp(armRaiseProgress, 0.0F, 1.0F);
            float tremor = Mth.sin(age * 0.55F) * 0.09F;
            this.rightArm.xRot = Mth.lerp(r, this.rightArm.xRot, -2.55F + tremor);
            this.rightArm.zRot = Mth.lerp(r, this.rightArm.zRot, 0.36F);
            this.leftArm.xRot = Mth.lerp(r, this.leftArm.xRot, -2.45F - tremor);
            this.leftArm.zRot = Mth.lerp(r, this.leftArm.zRot, -0.36F);
            this.head.xRot = Mth.lerp(r, this.head.xRot, -0.25F);
        }
    }

    @Override
    public void translateToHand(S state, HumanoidArm arm, PoseStack poseStack) {
        // Match vanilla HumanoidModel.translateToHand: ItemInHandLayer already applies the
        // standard (-1px, +10px, -2px) arm-to-fist offset, so we must NOT apply right_hand_anchor's
        // rest (+9px) offset or left-arm (+9px) drop on top of it.
        if (arm == HumanoidArm.RIGHT) {
            this.rightArm.translateAndRotate(poseStack);
            if (this.activeLevitation > 0.01F) {
                float dx = (this.rightHandAnchor.x - RIGHT_HAND_ANCHOR_REST_X) / 16.0F;
                float dy = (this.rightHandAnchor.y - RIGHT_HAND_ANCHOR_REST_Y) / 16.0F;
                float dz = (this.rightHandAnchor.z - RIGHT_HAND_ANCHOR_REST_Z) / 16.0F;
                poseStack.translate(dx, dy, dz);
                if (Math.abs(this.rightHandAnchor.yRot) > 1.0E-4F) {
                    poseStack.rotate(Axis.YP.rotation(this.rightHandAnchor.yRot));
                }
            }
        } else {
            this.leftArm.translateAndRotate(poseStack);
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
