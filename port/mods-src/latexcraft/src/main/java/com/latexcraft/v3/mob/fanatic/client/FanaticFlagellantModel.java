package com.latexcraft.v3.mob.fanatic.client;

import com.latexcraft.ModIds;
import com.latexcraft.v3.mob.fanatic.ModMobFanaticsV3;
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
 * Articulated MC 26.4 {@link EntityModel} for {@code latexcraft:v3_fanatic_flagellant} (128x128
 * Box UV + emissive lenses/harness/whip-tip overlay).
 *
 * <p>Features a lean crimson-strapped latex zealot with spiked penitent collar, respirator
 * half-mask with glowing amber-crimson lenses, fluttering waist pennants, and twin articulated
 * 3-segment latex whips that snap and recoil independently during rapid dual-lash combos.
 */
public class FanaticFlagellantModel extends EntityModel<FanaticFlagellantRenderState> {

    public static final ModelLayerLocation LAYER_LOCATION =
            new ModelLayerLocation(ModIds.id(ModMobFanaticsV3.V3_FANATIC_FLAGELLANT), "main");

    public static final Identifier TEXTURE_LOCATION =
            ModIds.id("textures/entity/" + ModMobFanaticsV3.V3_FANATIC_FLAGELLANT + ".png");

    public static final Identifier EMISSIVE_TEXTURE_LOCATION =
            ModIds.id("textures/entity/" + ModMobFanaticsV3.V3_FANATIC_FLAGELLANT + "_emissive.png");

    private final ModelPart head;
    private final ModelPart body;
    private final ModelPart sashFront;
    private final ModelPart sashBack;
    private final ModelPart rightArm;
    private final ModelPart rightWhipBase;
    private final ModelPart rightWhipMid;
    private final ModelPart rightWhipTip;
    private final ModelPart leftArm;
    private final ModelPart leftWhipBase;
    private final ModelPart leftWhipMid;
    private final ModelPart leftWhipTip;
    private final ModelPart rightLeg;
    private final ModelPart leftLeg;

    public FanaticFlagellantModel(ModelPart root) {
        super(root);
        this.head = root.getChild("head");
        this.body = root.getChild("body");
        this.sashFront = this.body.getChild("sash_front");
        this.sashBack = this.body.getChild("sash_back");
        this.rightArm = root.getChild("right_arm");
        this.rightWhipBase = this.rightArm.getChild("right_whip_base");
        this.rightWhipMid = this.rightWhipBase.getChild("right_whip_mid");
        this.rightWhipTip = this.rightWhipMid.getChild("right_whip_tip");
        this.leftArm = root.getChild("left_arm");
        this.leftWhipBase = this.leftArm.getChild("left_whip_base");
        this.leftWhipMid = this.leftWhipBase.getChild("left_whip_mid");
        this.leftWhipTip = this.leftWhipMid.getChild("left_whip_tip");
        this.rightLeg = root.getChild("right_leg");
        this.leftLeg = root.getChild("left_leg");
    }

    public static LayerDefinition createBodyLayer() {
        MeshDefinition mesh = new MeshDefinition();
        PartDefinition root = mesh.getRoot();

        // HEAD: tight latex hood + ridge crest + amber-crimson respirator lenses + breather cone
        root.addOrReplaceChild(
                "head",
                CubeListBuilder.create()
                        .texOffs(0, 0).addBox(-4.0F, -8.0F, -4.0F, 8.0F, 8.0F, 8.0F, CubeDeformation.NONE)
                        .texOffs(34, 0).addBox(-4.4F, -9.2F, -4.4F, 9.0F, 3.0F, 9.0F, CubeDeformation.NONE)
                        .texOffs(72, 0).addBox(-1.5F, -11.0F, -3.5F, 3.0F, 2.0F, 7.0F, CubeDeformation.NONE)
                        .texOffs(94, 0).addBox(-3.4F, -5.4F, -4.8F, 3.0F, 2.0F, 1.0F, CubeDeformation.NONE)
                        .texOffs(104, 0).addBox(0.4F, -5.4F, -4.8F, 3.0F, 2.0F, 1.0F, CubeDeformation.NONE)
                        .texOffs(94, 5).addBox(-1.8F, -3.2F, -6.0F, 4.0F, 3.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(108, 5).addBox(2.0F, -2.6F, -5.4F, 2.0F, 2.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(117, 5).addBox(-4.0F, -2.6F, -5.4F, 2.0F, 2.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.0F, 0.0F));

        // BODY: lean strapped torso + spiked penitent collar + chest harness + twin crimson sashes
        PartDefinition body = root.addOrReplaceChild(
                "body",
                CubeListBuilder.create()
                        .texOffs(0, 18).addBox(-4.0F, 0.0F, -2.0F, 8.0F, 12.0F, 4.0F, CubeDeformation.NONE)
                        .texOffs(26, 18).addBox(-4.8F, -1.2F, -3.0F, 10.0F, 2.0F, 6.0F, CubeDeformation.NONE)
                        .texOffs(60, 18).addBox(4.2F, -2.6F, -1.0F, 2.0F, 2.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(70, 18).addBox(-6.2F, -2.6F, -1.0F, 2.0F, 2.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(80, 18).addBox(-4.2F, 1.5F, -2.5F, 8.0F, 7.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.0F, 0.0F));

        body.addOrReplaceChild(
                "sash_front",
                CubeListBuilder.create()
                        .texOffs(108, 18).addBox(-2.5F, 0.0F, -0.5F, 5.0F, 9.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 10.5F, -2.3F));

        body.addOrReplaceChild(
                "sash_back",
                CubeListBuilder.create()
                        .texOffs(108, 30).addBox(-3.0F, 0.0F, -0.5F, 6.0F, 10.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 10.5F, 2.3F));

        // RIGHT ARM + 3-SEGMENT ARTICULATED LATEX WHIP
        PartDefinition rightArm = root.addOrReplaceChild(
                "right_arm",
                CubeListBuilder.create()
                        .texOffs(0, 36).addBox(-3.0F, -2.0F, -2.0F, 4.0F, 12.0F, 4.0F, CubeDeformation.NONE)
                        .texOffs(18, 36).addBox(-3.3F, 6.5F, -2.3F, 4.0F, 3.0F, 4.0F, new CubeDeformation(0.28F)),
                PartPose.offset(-5.0F, 2.0F, 0.0F));

        PartDefinition rightWhipBase = rightArm.addOrReplaceChild(
                "right_whip_base",
                CubeListBuilder.create()
                        .texOffs(36, 36).addBox(-0.8F, -1.0F, -1.5F, 2.0F, 2.0F, 4.0F, CubeDeformation.NONE)
                        .texOffs(50, 36).addBox(-0.5F, -0.5F, -8.5F, 1.0F, 1.0F, 7.0F, CubeDeformation.NONE),
                PartPose.offset(-1.0F, 9.5F, -1.5F));

        PartDefinition rightWhipMid = rightWhipBase.addOrReplaceChild(
                "right_whip_mid",
                CubeListBuilder.create()
                        .texOffs(68, 36).addBox(-0.5F, -0.5F, -7.5F, 1.0F, 1.0F, 8.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.0F, -8.5F));

        rightWhipMid.addOrReplaceChild(
                "right_whip_tip",
                CubeListBuilder.create()
                        .texOffs(88, 36).addBox(-0.5F, -0.5F, -6.5F, 1.0F, 1.0F, 7.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.0F, -7.5F));

        // LEFT ARM + 3-SEGMENT ARTICULATED LATEX WHIP
        PartDefinition leftArm = root.addOrReplaceChild(
                "left_arm",
                CubeListBuilder.create()
                        .texOffs(0, 56).addBox(-1.0F, -2.0F, -2.0F, 4.0F, 12.0F, 4.0F, CubeDeformation.NONE)
                        .texOffs(18, 56).addBox(-1.0F, 6.5F, -2.3F, 4.0F, 3.0F, 4.0F, new CubeDeformation(0.28F)),
                PartPose.offset(5.0F, 2.0F, 0.0F));

        PartDefinition leftWhipBase = leftArm.addOrReplaceChild(
                "left_whip_base",
                CubeListBuilder.create()
                        .texOffs(36, 56).addBox(-1.2F, -1.0F, -1.5F, 2.0F, 2.0F, 4.0F, CubeDeformation.NONE)
                        .texOffs(50, 56).addBox(-0.5F, -0.5F, -8.5F, 1.0F, 1.0F, 7.0F, CubeDeformation.NONE),
                PartPose.offset(1.0F, 9.5F, -1.5F));

        PartDefinition leftWhipMid = leftWhipBase.addOrReplaceChild(
                "left_whip_mid",
                CubeListBuilder.create()
                        .texOffs(68, 56).addBox(-0.5F, -0.5F, -7.5F, 1.0F, 1.0F, 8.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.0F, -8.5F));

        leftWhipMid.addOrReplaceChild(
                "left_whip_tip",
                CubeListBuilder.create()
                        .texOffs(88, 56).addBox(-0.5F, -0.5F, -6.5F, 1.0F, 1.0F, 7.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.0F, -7.5F));

        // LEGS & BUCKLED ZEALOT BOOTS
        root.addOrReplaceChild(
                "right_leg",
                CubeListBuilder.create()
                        .texOffs(0, 76).addBox(-2.0F, 0.0F, -2.0F, 4.0F, 12.0F, 4.0F, CubeDeformation.NONE)
                        .texOffs(18, 76).addBox(-2.0F, 5.0F, -2.0F, 4.0F, 7.0F, 4.0F, new CubeDeformation(0.28F)),
                PartPose.offset(-2.0F, 12.0F, 0.0F));

        root.addOrReplaceChild(
                "left_leg",
                CubeListBuilder.create()
                        .texOffs(38, 76).addBox(-2.0F, 0.0F, -2.0F, 4.0F, 12.0F, 4.0F, CubeDeformation.NONE)
                        .texOffs(56, 76).addBox(-2.0F, 5.0F, -2.0F, 4.0F, 7.0F, 4.0F, new CubeDeformation(0.28F)),
                PartPose.offset(2.0F, 12.0F, 0.0F));

        return LayerDefinition.create(mesh, 128, 128);
    }

    @Override
    public void setupAnim(FanaticFlagellantRenderState state) {
        this.resetPose();

        float age = safe(state.ageInTicks);
        float walkPos = safe(state.walkAnimationPos);
        float walkSpeed = Math.clamp(safe(state.walkAnimationSpeed), 0.0F, 1.5F);
        float frenzy = Math.clamp(safe(state.frenzyProgress), 0.0F, 1.0F);
        float rightWhip = Math.clamp(safe(state.rightWhipProgress), 0.0F, 1.0F);
        float leftWhip = Math.clamp(safe(state.leftWhipProgress), 0.0F, 1.0F);

        this.head.yRot = safe(state.yRot) * Mth.DEG_TO_RAD;
        this.head.xRot = safe(state.xRot) * Mth.DEG_TO_RAD;

        float legSwing = Mth.cos(walkPos * 0.6662F) * 1.30F * walkSpeed;
        this.rightLeg.xRot = legSwing;
        this.leftLeg.xRot = -legSwing;

        // Forward predatory zealot posture + frenzy hunch
        float hunch = 0.14F + 0.18F * frenzy + Math.min(1.0F, walkSpeed) * 0.10F;
        this.body.xRot = hunch;
        this.head.xRot += 0.08F * frenzy;
        this.head.zRot = Mth.sin(age * 0.34F) * 0.12F * frenzy;

        // Sash trail
        float sashBillow = Math.min(1.0F, walkSpeed) * 0.45F + 0.15F * frenzy;
        this.sashBack.xRot = 0.16F + sashBillow + Mth.sin(age * 0.22F) * 0.08F;
        this.sashFront.xRot = -0.10F - sashBillow * 0.40F;

        // Idle & stride whip sway (curled downward when relaxed)
        float idleCoil = Mth.sin(age * 0.15F) * 0.14F;
        this.rightArm.xRot = Mth.cos(walkPos * 0.6662F + Mth.PI) * 0.72F * walkSpeed - 0.18F;
        this.leftArm.xRot = Mth.cos(walkPos * 0.6662F) * 0.72F * walkSpeed - 0.18F;
        this.rightArm.zRot = 0.22F + 0.14F * frenzy;
        this.leftArm.zRot = -0.22F - 0.14F * frenzy;

        this.rightWhipBase.xRot = 0.45F + idleCoil;
        this.rightWhipMid.xRot = 0.55F - idleCoil * 0.8F;
        this.rightWhipTip.xRot = 0.45F + idleCoil * 1.1F;

        this.leftWhipBase.xRot = 0.45F - idleCoil;
        this.leftWhipMid.xRot = 0.55F + idleCoil * 0.8F;
        this.leftWhipTip.xRot = 0.45F - idleCoil * 1.1F;

        // Right whip crack wave propagating base -> mid -> tip
        if (rightWhip > 0.001F) {
            float armSnap = Mth.sin(rightWhip * Mth.PI);
            float midWave = Mth.sin(Math.clamp((rightWhip - 0.15F) / 0.85F, 0.0F, 1.0F) * Mth.PI);
            float tipWave = Mth.sin(Math.clamp((rightWhip - 0.30F) / 0.70F, 0.0F, 1.0F) * Mth.PI);
            this.rightArm.xRot = -1.75F * armSnap;
            this.rightArm.yRot = -0.38F * armSnap;
            this.rightWhipBase.xRot = Mth.lerp(armSnap, this.rightWhipBase.xRot, -0.35F);
            this.rightWhipMid.xRot = Mth.lerp(midWave, this.rightWhipMid.xRot, -0.45F);
            this.rightWhipTip.xRot = Mth.lerp(tipWave, this.rightWhipTip.xRot, 0.55F);
            this.body.yRot += 0.24F * armSnap;
        }

        // Left whip crack wave propagating base -> mid -> tip
        if (leftWhip > 0.001F) {
            float armSnap = Mth.sin(leftWhip * Mth.PI);
            float midWave = Mth.sin(Math.clamp((leftWhip - 0.15F) / 0.85F, 0.0F, 1.0F) * Mth.PI);
            float tipWave = Mth.sin(Math.clamp((leftWhip - 0.30F) / 0.70F, 0.0F, 1.0F) * Mth.PI);
            this.leftArm.xRot = -1.75F * armSnap;
            this.leftArm.yRot = 0.38F * armSnap;
            this.leftWhipBase.xRot = Mth.lerp(armSnap, this.leftWhipBase.xRot, -0.35F);
            this.leftWhipMid.xRot = Mth.lerp(midWave, this.leftWhipMid.xRot, -0.45F);
            this.leftWhipTip.xRot = Mth.lerp(tipWave, this.leftWhipTip.xRot, 0.55F);
            this.body.yRot -= 0.24F * armSnap;
        }

        if (state.deathTime > 0.0F) {
            float d = Math.clamp(safe(state.deathTime) / 16.0F, 0.0F, 1.0F);
            this.head.y += d * 4.5F;
            this.body.y += d * 4.5F;
            this.rightArm.y += d * 4.5F;
            this.leftArm.y += d * 4.5F;
            this.body.xRot += d * 0.82F;
        }
    }

    private static float safe(float v) {
        return Float.isFinite(v) ? v : 0.0F;
    }

    public ModelPart getRightWhipBase() {
        return this.rightWhipBase;
    }

    public ModelPart getLeftWhipBase() {
        return this.leftWhipBase;
    }

    public ModelPart getRightWhipTip() {
        return this.rightWhipTip;
    }
}
