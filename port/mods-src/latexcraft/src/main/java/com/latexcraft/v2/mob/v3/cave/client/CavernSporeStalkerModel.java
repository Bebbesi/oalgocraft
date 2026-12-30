package com.latexcraft.v2.mob.v3.cave.client;

import com.latexcraft.v2.mob.v3.cave.CavernSporeStalkerEntity;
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
 * MC 26.4 articulated lanky fungal-latex stalker {@link EntityModel} for
 * {@code latexcraft:cavern_spore_stalker} (64x64 non-overlapping Box UV, zero Z-fighting).
 */
public class CavernSporeStalkerModel extends EntityModel<CavernSporeStalkerRenderState> {
    public static final ModelLayerLocation LAYER_LOCATION = new ModelLayerLocation(
            Identifier.fromNamespaceAndPath("latexcraft", CavernSporeStalkerEntity.ENTITY_ID), "main");

    private final ModelPart pelvis;
    private final ModelPart torso;
    private final ModelPart neck;
    private final ModelPart head;
    private final ModelPart capRim;
    private final ModelPart capDome;
    private final ModelPart rightArm;
    private final ModelPart rightForearm;
    private final ModelPart leftArm;
    private final ModelPart leftForearm;
    private final ModelPart rightLeg;
    private final ModelPart rightShin;
    private final ModelPart leftLeg;
    private final ModelPart leftShin;

    public CavernSporeStalkerModel(ModelPart root) {
        super(root);
        this.pelvis = root.getChild("pelvis");
        this.torso = this.pelvis.getChild("torso");
        this.neck = this.torso.getChild("neck");
        this.head = this.neck.getChild("head");
        this.capRim = this.head.getChild("cap_rim");
        this.capDome = this.capRim.getChild("cap_dome");
        this.rightArm = this.torso.getChild("right_arm");
        this.rightForearm = this.rightArm.getChild("right_forearm");
        this.leftArm = this.torso.getChild("left_arm");
        this.leftForearm = this.leftArm.getChild("left_forearm");
        this.rightLeg = this.pelvis.getChild("right_leg");
        this.rightShin = this.rightLeg.getChild("right_shin");
        this.leftLeg = this.pelvis.getChild("left_leg");
        this.leftShin = this.leftLeg.getChild("left_shin");
    }

    public static LayerDefinition createBodyLayer() {
        MeshDefinition mesh = new MeshDefinition();
        PartDefinition root = mesh.getRoot();

        // Ground is Y=24.0; legs: 12.0 + 1.0 + 5.5 + 5.5 = 24.0
        PartDefinition pelvis = root.addOrReplaceChild("pelvis",
                CubeListBuilder.create()
                        .texOffs(0, 0).addBox(-3.0F, -2.0F, -2.0F, 6.0F, 4.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 12.0F, 0.0F));

        PartDefinition torso = pelvis.addOrReplaceChild("torso",
                CubeListBuilder.create()
                        .texOffs(20, 0).addBox(-2.5F, -9.0F, -2.0F, 5.0F, 9.0F, 4.0F, CubeDeformation.NONE)
                        .texOffs(50, 37).addBox(-2.0F, -8.5F, 2.1F, 4.0F, 3.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, -2.1F, 0.0F, 0.14F, 0.0F, 0.0F));

        PartDefinition neck = torso.addOrReplaceChild("neck",
                CubeListBuilder.create()
                        .texOffs(38, 0).addBox(-1.5F, -3.0F, -1.5F, 3.0F, 3.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, -9.1F, -0.2F, 0.16F, 0.0F, 0.0F));

        PartDefinition head = neck.addOrReplaceChild("head",
                CubeListBuilder.create()
                        .texOffs(0, 14).addBox(-2.0F, -4.0F, -2.5F, 4.0F, 4.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, -3.1F, -0.2F, -0.22F, 0.0F, 0.0F));

        PartDefinition capRim = head.addOrReplaceChild("cap_rim",
                CubeListBuilder.create()
                        .texOffs(0, 22).addBox(-6.0F, -3.0F, -6.0F, 12.0F, 3.0F, 12.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -4.1F, -0.3F));

        capRim.addOrReplaceChild("cap_dome",
                CubeListBuilder.create()
                        .texOffs(0, 37).addBox(-4.0F, -3.0F, -4.0F, 8.0F, 3.0F, 8.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -3.1F, 0.0F));

        // Elongated 2-segment claw arms cleanly offset from torso sides (|x| >= 2.7 -> zero overlap!)
        PartDefinition rightArm = torso.addOrReplaceChild("right_arm",
                CubeListBuilder.create()
                        .texOffs(48, 0).addBox(-2.0F, -0.5F, -1.0F, 2.0F, 8.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-2.7F, -8.0F, 0.0F, -0.18F, 0.0F, 0.14F));

        rightArm.addOrReplaceChild("right_forearm",
                CubeListBuilder.create()
                        .texOffs(56, 0).addBox(-1.0F, 0.0F, -1.0F, 2.0F, 8.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(50, 10).addBox(-0.5F, 8.1F, -1.8F, 1.0F, 4.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-1.0F, 7.6F, 0.0F, -0.42F, 0.0F, -0.06F));

        PartDefinition leftArm = torso.addOrReplaceChild("left_arm",
                CubeListBuilder.create()
                        .texOffs(48, 0).mirror().addBox(0.0F, -0.5F, -1.0F, 2.0F, 8.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(2.7F, -8.0F, 0.0F, -0.18F, 0.0F, -0.14F));

        leftArm.addOrReplaceChild("left_forearm",
                CubeListBuilder.create()
                        .texOffs(56, 0).mirror().addBox(-1.0F, 0.0F, -1.0F, 2.0F, 8.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(50, 10).mirror().addBox(-0.5F, 8.1F, -1.8F, 1.0F, 4.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(1.0F, 7.6F, 0.0F, -0.42F, 0.0F, 0.06F));

        // Jointed lanky legs landing flush at Y=24.0
        PartDefinition rightLeg = pelvis.addOrReplaceChild("right_leg",
                CubeListBuilder.create()
                        .texOffs(32, 37).addBox(-1.0F, 0.0F, -1.5F, 2.0F, 6.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offset(-2.0F, 2.1F, 0.0F));

        rightLeg.addOrReplaceChild("right_shin",
                CubeListBuilder.create()
                        .texOffs(42, 37).addBox(-1.0F, 0.0F, -1.0F, 2.0F, 7.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 5.1F, 0.2F));

        PartDefinition leftLeg = pelvis.addOrReplaceChild("left_leg",
                CubeListBuilder.create()
                        .texOffs(32, 37).mirror().addBox(-1.0F, 0.0F, -1.5F, 2.0F, 6.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offset(2.0F, 2.1F, 0.0F));

        leftLeg.addOrReplaceChild("left_shin",
                CubeListBuilder.create()
                        .texOffs(42, 37).mirror().addBox(-1.0F, 0.0F, -1.0F, 2.0F, 7.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 5.1F, 0.2F));

        return LayerDefinition.create(mesh, 64, 64);
    }

    @Override
    public void setupAnim(CavernSporeStalkerRenderState state) {
        super.setupAnim(state);
        this.resetPose();

        float age = Float.isFinite(state.ageInTicks) ? state.ageInTicks : 0.0F;
        float walkPos = Float.isFinite(state.walkAnimationPos) ? state.walkAnimationPos : 0.0F;
        float walkSpeed = Float.isFinite(state.walkAnimationSpeed)
                ? Math.clamp(state.walkAnimationSpeed, 0.0F, 1.0F)
                : 0.0F;
        float headYaw = Float.isFinite(state.yRot) ? Math.clamp(state.yRot, -75.0F, 75.0F) * Mth.DEG_TO_RAD : 0.0F;
        float headPitch = Float.isFinite(state.xRot) ? Math.clamp(state.xRot, -45.0F, 45.0F) * Mth.DEG_TO_RAD : 0.0F;
        float burstCharge = Float.isFinite(state.burstCharge) ? Math.clamp(state.burstCharge, 0.0F, 1.0F) : 0.0F;
        float burstProg = Float.isFinite(state.burstProgress) ? Math.clamp(state.burstProgress, 0.0F, 1.0F) : 0.0F;
        float slashProg = Float.isFinite(state.slashProgress) ? Math.clamp(state.slashProgress, 0.0F, 1.0F) : 0.0F;

        // Idle eerie breathing & fungal cap sway
        float breath = Mth.sin(age * 0.11F);
        float sway = Mth.cos(age * 0.075F);
        this.torso.xRot += 0.04F * breath + 0.18F * walkSpeed;
        this.torso.zRot += 0.035F * sway;
        this.head.yRot += headYaw * 0.72F;
        this.head.xRot += headPitch * 0.65F;
        this.neck.yRot += headYaw * 0.28F;
        this.capRim.zRot += 0.04F * Mth.sin(age * 0.16F);
        this.capDome.y += 0.12F * breath;

        // Lanky bipedal stalking stride
        float stride = Mth.cos(walkPos * 0.68F) * walkSpeed;
        float strideOpp = Mth.cos(walkPos * 0.68F + Mth.PI) * walkSpeed;
        this.pelvis.y += Math.abs(Mth.sin(walkPos * 0.68F)) * 0.85F * walkSpeed;
        this.rightLeg.xRot += stride * 0.72F;
        this.rightShin.xRot += Math.max(0.0F, -stride) * 0.48F;
        this.leftLeg.xRot += strideOpp * 0.72F;
        this.leftShin.xRot += Math.max(0.0F, -strideOpp) * 0.48F;

        // Elongated counter-swinging claw arms
        this.rightArm.xRot += strideOpp * 0.52F + 0.06F * breath;
        this.leftArm.xRot += stride * 0.52F - 0.06F * breath;
        this.rightForearm.xRot += -0.10F * walkSpeed + 0.05F * Mth.sin(age * 0.15F);
        this.leftForearm.xRot += -0.10F * walkSpeed - 0.05F * Mth.sin(age * 0.15F);

        // Spore-cloud burst charge crouch -> violent gill-flaring eruption!
        if (burstCharge > 0.001F) {
            float jitter = Mth.sin(age * 1.4F) * 0.06F * burstCharge;
            this.pelvis.y += 2.2F * burstCharge;
            this.torso.xRot += 0.34F * burstCharge;
            this.capRim.y += -0.6F * burstCharge;
            this.capRim.zRot += jitter;
            this.rightArm.zRot += 0.45F * burstCharge;
            this.leftArm.zRot -= 0.45F * burstCharge;
        }
        if (burstProg > 0.001F) {
            float pulse = Mth.sin(burstProg * Mth.PI);
            this.pelvis.y -= 1.6F * pulse;
            this.torso.xRot -= 0.38F * pulse;
            this.capRim.y -= 1.1F * pulse;
            this.rightArm.xRot -= 0.85F * pulse;
            this.leftArm.xRot -= 0.85F * pulse;
            this.rightArm.zRot += 0.65F * pulse;
            this.leftArm.zRot -= 0.65F * pulse;
        }

        // Elongated twin claw swipe
        if (slashProg > 0.001F) {
            float swing = Mth.sin(slashProg * Mth.PI);
            this.rightArm.xRot -= 1.25F * swing;
            this.rightForearm.xRot -= 0.35F * swing;
            this.leftArm.xRot -= 0.65F * swing;
            this.torso.yRot += 0.28F * swing;
        }
    }
}
