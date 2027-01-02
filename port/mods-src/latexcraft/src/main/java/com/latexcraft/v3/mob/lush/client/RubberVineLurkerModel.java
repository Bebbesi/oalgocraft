package com.latexcraft.v3.mob.lush.client;

import com.latexcraft.ModIds;
import com.latexcraft.v3.mob.lush.RubberVineLurkerEntity;
import net.minecraft.client.model.EntityModel;
import net.minecraft.client.model.geom.ModelLayerLocation;
import net.minecraft.client.model.geom.ModelPart;
import net.minecraft.client.model.geom.PartPose;
import net.minecraft.client.model.geom.builders.CubeDeformation;
import net.minecraft.client.model.geom.builders.CubeListBuilder;
import net.minecraft.client.model.geom.builders.LayerDefinition;
import net.minecraft.client.model.geom.builders.MeshDefinition;
import net.minecraft.client.model.geom.builders.PartDefinition;
import net.minecraft.util.Mth;

/**
 * Articulated MC 26.4 {@link EntityModel} for {@code latexcraft:v3_rubber_vine_lurker}
 * (128x128 non-overlapping Box UV, flush {@code Y=24.0} creeping root-legs, zero per-frame
 * allocations).
 *
 * <p>Features a crouching vine-camouflaged ambush stance, hooded leafy cranium with snapping
 * jaw, swaying dorsal canopy tendrils, shoulder vine fronds, and dual 3-segment pull-lash whip
 * arms that coil back during charge and snap forward during lash strikes.
 */
public final class RubberVineLurkerModel extends EntityModel<RubberVineLurkerRenderState> {

    public static final ModelLayerLocation LAYER_LOCATION =
            new ModelLayerLocation(ModIds.id(RubberVineLurkerEntity.ENTITY_ID), "main");

    private final ModelPart bodyRoot;
    private final ModelPart upperTorso;
    private final ModelPart head;
    private final ModelPart jaw;
    private final ModelPart rightFrond;
    private final ModelPart leftFrond;
    private final ModelPart rightArm;
    private final ModelPart rightForearm;
    private final ModelPart rightWhip;
    private final ModelPart leftArm;
    private final ModelPart leftForearm;
    private final ModelPart leftWhip;
    private final ModelPart rootFl;
    private final ModelPart rootFr;
    private final ModelPart rootBl;
    private final ModelPart rootBr;
    private final ModelPart backTendrilL;
    private final ModelPart backTendrilR;

    public RubberVineLurkerModel(ModelPart root) {
        super(root);
        this.bodyRoot = root.getChild("body_root");
        this.upperTorso = this.bodyRoot.getChild("upper_torso");
        this.head = this.upperTorso.getChild("head");
        this.jaw = this.head.getChild("jaw");
        this.rightFrond = this.upperTorso.getChild("right_frond");
        this.leftFrond = this.upperTorso.getChild("left_frond");
        this.rightArm = this.upperTorso.getChild("right_arm");
        this.rightForearm = this.rightArm.getChild("right_forearm");
        this.rightWhip = this.rightForearm.getChild("right_whip");
        this.leftArm = this.upperTorso.getChild("left_arm");
        this.leftForearm = this.leftArm.getChild("left_forearm");
        this.leftWhip = this.leftForearm.getChild("left_whip");
        this.rootFl = this.bodyRoot.getChild("root_fl");
        this.rootFr = this.bodyRoot.getChild("root_fr");
        this.rootBl = this.bodyRoot.getChild("root_bl");
        this.rootBr = this.bodyRoot.getChild("root_br");
        this.backTendrilL = this.upperTorso.getChild("back_tendril_l");
        this.backTendrilR = this.upperTorso.getChild("back_tendril_r");
    }

    public static LayerDefinition createBodyLayer() {
        MeshDefinition mesh = new MeshDefinition();
        PartDefinition root = mesh.getRoot();

        // Ground at Y=24.0: body_root (14.0) + root_legs offset (3.0) + height (7.0) = 24.0
        PartDefinition bodyRoot = root.addOrReplaceChild(
                "body_root",
                CubeListBuilder.create()
                        .texOffs(0, 0).addBox(-3.5F, -2.0F, -3.5F, 7.0F, 6.0F, 7.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 14.0F, 0.0F)
        );

        PartDefinition upperTorso = bodyRoot.addOrReplaceChild(
                "upper_torso",
                CubeListBuilder.create()
                        .texOffs(32, 0).addBox(-4.0F, -8.0F, -3.0F, 8.0F, 8.0F, 6.0F, CubeDeformation.NONE)
                        .texOffs(64, 0).addBox(-5.0F, -8.5F, -3.5F, 10.0F, 3.0F, 7.0F, CubeDeformation.NONE)
                        .texOffs(100, 0).addBox(-2.0F, -7.0F, 2.8F, 4.0F, 6.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -2.0F, 0.0F)
        );

        PartDefinition head = upperTorso.addOrReplaceChild(
                "head",
                CubeListBuilder.create()
                        .texOffs(0, 18).addBox(-3.5F, -6.0F, -4.0F, 7.0F, 6.0F, 7.0F, CubeDeformation.NONE)
                        .texOffs(32, 18).addBox(-4.0F, -6.8F, -4.6F, 8.0F, 2.0F, 8.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -8.5F, -1.0F)
        );

        head.addOrReplaceChild(
                "jaw",
                CubeListBuilder.create()
                        .texOffs(68, 18).addBox(-2.5F, 0.0F, -3.5F, 5.0F, 2.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -0.5F, -1.5F)
        );

        upperTorso.addOrReplaceChild(
                "right_frond",
                CubeListBuilder.create()
                        .texOffs(90, 18).addBox(-1.5F, 0.0F, -2.5F, 2.0F, 7.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-4.8F, -7.6F, 0.0F, 0.0F, 0.0F, 0.22F)
        );

        upperTorso.addOrReplaceChild(
                "left_frond",
                CubeListBuilder.create()
                        .texOffs(108, 18).addBox(-0.5F, 0.0F, -2.5F, 2.0F, 7.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(4.8F, -7.6F, 0.0F, 0.0F, 0.0F, -0.22F)
        );

        // Right 3-segment pull-lash vine arm
        PartDefinition rightArm = upperTorso.addOrReplaceChild(
                "right_arm",
                CubeListBuilder.create()
                        .texOffs(0, 36).addBox(-2.0F, -1.0F, -1.5F, 3.0F, 7.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-4.8F, -7.2F, 0.0F, -0.15F, 0.0F, 0.18F)
        );
        PartDefinition rightForearm = rightArm.addOrReplaceChild(
                "right_forearm",
                CubeListBuilder.create()
                        .texOffs(16, 36).addBox(-1.0F, 0.0F, -1.0F, 2.0F, 7.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-0.5F, 5.6F, 0.0F, -0.28F, 0.0F, 0.0F)
        );
        rightForearm.addOrReplaceChild(
                "right_whip",
                CubeListBuilder.create()
                        .texOffs(28, 36).addBox(-1.0F, 0.0F, -1.0F, 2.0F, 8.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(38, 36).addBox(-1.5F, 6.5F, -1.5F, 3.0F, 3.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, 6.6F, 0.0F, -0.22F, 0.0F, 0.0F)
        );

        // Left 3-segment pull-lash vine arm
        PartDefinition leftArm = upperTorso.addOrReplaceChild(
                "left_arm",
                CubeListBuilder.create()
                        .texOffs(54, 36).addBox(-1.0F, -1.0F, -1.5F, 3.0F, 7.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(4.8F, -7.2F, 0.0F, -0.15F, 0.0F, -0.18F)
        );
        PartDefinition leftForearm = leftArm.addOrReplaceChild(
                "left_forearm",
                CubeListBuilder.create()
                        .texOffs(70, 36).addBox(-1.0F, 0.0F, -1.0F, 2.0F, 7.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.5F, 5.6F, 0.0F, -0.28F, 0.0F, 0.0F)
        );
        leftForearm.addOrReplaceChild(
                "left_whip",
                CubeListBuilder.create()
                        .texOffs(82, 36).addBox(-1.0F, 0.0F, -1.0F, 2.0F, 8.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(92, 36).addBox(-1.5F, 6.5F, -1.5F, 3.0F, 3.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, 6.6F, 0.0F, -0.22F, 0.0F, 0.0F)
        );

        // 4 articulated creeping root-legs reaching Y=24.0
        bodyRoot.addOrReplaceChild(
                "root_fl",
                CubeListBuilder.create()
                        .texOffs(0, 52).addBox(-1.5F, 0.0F, -1.5F, 3.0F, 7.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offset(2.4F, 3.0F, -2.4F)
        );
        bodyRoot.addOrReplaceChild(
                "root_fr",
                CubeListBuilder.create()
                        .texOffs(16, 52).addBox(-1.5F, 0.0F, -1.5F, 3.0F, 7.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offset(-2.4F, 3.0F, -2.4F)
        );
        bodyRoot.addOrReplaceChild(
                "root_bl",
                CubeListBuilder.create()
                        .texOffs(32, 52).addBox(-1.5F, 0.0F, -1.5F, 3.0F, 7.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offset(2.4F, 3.0F, 2.4F)
        );
        bodyRoot.addOrReplaceChild(
                "root_br",
                CubeListBuilder.create()
                        .texOffs(48, 52).addBox(-1.5F, 0.0F, -1.5F, 3.0F, 7.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offset(-2.4F, 3.0F, 2.4F)
        );

        // 2 swaying dorsal canopy tendrils
        upperTorso.addOrReplaceChild(
                "back_tendril_l",
                CubeListBuilder.create()
                        .texOffs(64, 52).addBox(-1.0F, 0.0F, -1.0F, 2.0F, 9.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(2.2F, -7.8F, 3.2F, 0.35F, 0.0F, -0.18F)
        );
        upperTorso.addOrReplaceChild(
                "back_tendril_r",
                CubeListBuilder.create()
                        .texOffs(76, 52).addBox(-1.0F, 0.0F, -1.0F, 2.0F, 9.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-2.2F, -7.8F, 3.2F, 0.35F, 0.0F, 0.18F)
        );

        return LayerDefinition.create(mesh, 128, 128);
    }

    @Override
    public void setupAnim(RubberVineLurkerRenderState state) {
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
        float alive = 1.0F - deathFactor;

        float sway = Mth.sin(age * 0.10F) * alive;
        float headYaw = Float.isFinite(state.yRot) ? Math.clamp(state.yRot, -55.0F, 55.0F) * Mth.DEG_TO_RAD : 0.0F;
        float headPitch = Float.isFinite(state.xRot) ? Math.clamp(state.xRot, -35.0F, 35.0F) * Mth.DEG_TO_RAD : 0.0F;
        this.head.yRot = headYaw * alive;
        this.head.xRot = headPitch * alive;

        // Creeping 4-root alternating gait
        float stride = Mth.cos(walkPos * 0.6662F) * 0.72F * walkSpeed * alive;
        this.rootFl.xRot += stride;
        this.rootBr.xRot += stride;
        this.rootFr.xRot -= stride;
        this.rootBl.xRot -= stride;

        // Organic jungle vine sway
        this.upperTorso.zRot += sway * 0.045F;
        this.rightFrond.zRot += Mth.sin(age * 0.12F) * 0.10F * alive;
        this.leftFrond.zRot -= Mth.sin(age * 0.12F + 0.6F) * 0.10F * alive;
        this.backTendrilL.xRot += Mth.sin(age * 0.14F) * 0.18F * alive;
        this.backTendrilR.xRot += Mth.cos(age * 0.14F) * 0.18F * alive;

        // Camouflage ambush crouch: hunkers low and tucks vine arms inward like hanging foliage
        if (state.camouflaged && alive > 0.05F) {
            this.bodyRoot.y += 4.2F * alive;
            this.upperTorso.xRot += 0.32F * alive;
            this.head.xRot -= 0.24F * alive;
            this.rightArm.xRot += 0.42F * alive;
            this.leftArm.xRot += 0.42F * alive;
            this.rightArm.zRot -= 0.24F * alive;
            this.leftArm.zRot += 0.24F * alive;
            this.rightForearm.xRot -= 0.65F * alive;
            this.leftForearm.xRot -= 0.65F * alive;
            this.rootFl.zRot -= 0.48F * alive;
            this.rootFr.zRot += 0.48F * alive;
            this.rootBl.zRot -= 0.48F * alive;
            this.rootBr.zRot += 0.48F * alive;
        } else {
            this.rightArm.xRot += Mth.sin(age * 0.11F) * 0.12F * alive - stride * 0.45F;
            this.leftArm.xRot -= Mth.sin(age * 0.11F) * 0.12F * alive - stride * 0.45F;
            this.rightWhip.xRot += Mth.sin(age * 0.16F - 0.8F) * 0.22F * alive;
            this.leftWhip.xRot += Mth.cos(age * 0.16F - 0.8F) * 0.22F * alive;
        }

        // Pull-lash telegraph wind-up coil
        float charge = Float.isFinite(state.lashCharge) ? Math.clamp(state.lashCharge, 0.0F, 1.0F) : 0.0F;
        if (charge > 0.01F && alive > 0.05F) {
            float c = charge * alive;
            this.upperTorso.xRot -= 0.26F * c;
            this.rightArm.xRot -= 1.25F * c;
            this.leftArm.xRot -= 1.25F * c;
            this.rightArm.zRot += 0.42F * c;
            this.leftArm.zRot -= 0.42F * c;
            this.rightForearm.xRot -= 0.55F * c;
            this.leftForearm.xRot -= 0.55F * c;
            this.jaw.xRot += 0.46F * c;
        }

        // Pull-lash whip strike snap forward + yank back
        float lash = Float.isFinite(state.lashProgress) ? Math.clamp(state.lashProgress, 0.0F, 1.0F) : 0.0F;
        if (lash > 0.001F && alive > 0.05F) {
            float snap = Mth.sin(lash * Mth.PI) * alive;
            this.upperTorso.xRot += 0.34F * snap;
            this.rightArm.xRot = -1.68F * snap;
            this.leftArm.xRot = -1.68F * snap;
            this.rightForearm.xRot = -0.15F * snap;
            this.leftForearm.xRot = -0.15F * snap;
            this.rightWhip.xRot = -0.35F * snap;
            this.leftWhip.xRot = -0.35F * snap;
            this.jaw.xRot += 0.58F * snap;
        }

        // Close melee vine swipe
        float atk = Float.isFinite(state.attackProgress) ? Math.clamp(state.attackProgress, 0.0F, 1.0F) : 0.0F;
        if (atk > 0.001F && alive > 0.05F) {
            float swing = Mth.sin(atk * Mth.PI) * alive;
            this.upperTorso.yRot += 0.30F * swing;
            this.rightArm.xRot -= 1.30F * swing;
            this.jaw.xRot += 0.40F * swing;
        }

        // Smooth death wilt collapse
        if (deathFactor > 0.001F) {
            float ease = deathFactor * deathFactor * (3.0F - 2.0F * deathFactor);
            this.bodyRoot.y += 6.2F * ease;
            this.upperTorso.xRot += 0.85F * ease;
            this.head.xRot += 0.42F * ease;
            this.rightArm.zRot += 0.72F * ease;
            this.leftArm.zRot -= 0.72F * ease;
            this.jaw.xRot += 0.50F * ease;
        }
    }
}
