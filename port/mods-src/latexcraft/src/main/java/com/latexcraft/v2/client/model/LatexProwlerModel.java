package com.latexcraft.v2.client.model;

import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.entity.prowler.ModMobProwlerV2;
import com.latexcraft.v2.entity.prowler.client.LatexProwlerRenderState;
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
 * MC 26.4 quadrupedal panther EntityModel for {@code latexcraft:latex_prowler} (128x128 Box UV).
 *
 * <p>Features an articulated feline cranium, snapping fanged jaw, swept ears, segmented ribcage +
 * tapered waist + hindquarters, 4 jointed two-segment digitigrade legs, and a 3-segment sinuous
 * whip tail tipped with a glowing rose stinger.
 */
public class LatexProwlerModel extends EntityModel<LatexProwlerRenderState> {
    public static final ModelLayerLocation LAYER_LOCATION =
            new ModelLayerLocation(ModIdsV2.id(ModMobProwlerV2.ENTITY_ID), "main");

    private final ModelPart body;
    private final ModelPart ribcage;
    private final ModelPart neck;
    private final ModelPart head;
    private final ModelPart jaw;
    private final ModelPart rightEar;
    private final ModelPart leftEar;
    private final ModelPart waist;
    private final ModelPart pelvis;
    private final ModelPart tailBase;
    private final ModelPart tailMid;
    private final ModelPart tailTip;
    private final ModelPart frontRightLeg;
    private final ModelPart frontRightPaw;
    private final ModelPart frontLeftLeg;
    private final ModelPart frontLeftPaw;
    private final ModelPart backRightLeg;
    private final ModelPart backRightPaw;
    private final ModelPart backLeftLeg;
    private final ModelPart backLeftPaw;

    public LatexProwlerModel(ModelPart root) {
        super(root);
        this.body = root.getChild("body");
        this.ribcage = this.body.getChild("ribcage");
        this.neck = this.ribcage.getChild("neck");
        this.head = this.neck.getChild("head");
        this.jaw = this.head.getChild("jaw");
        this.rightEar = this.head.getChild("right_ear");
        this.leftEar = this.head.getChild("left_ear");
        this.waist = this.body.getChild("waist");
        this.pelvis = this.waist.getChild("pelvis");
        this.tailBase = this.pelvis.getChild("tail_base");
        this.tailMid = this.tailBase.getChild("tail_mid");
        this.tailTip = this.tailMid.getChild("tail_tip");
        this.frontRightLeg = this.body.getChild("front_right_leg");
        this.frontRightPaw = this.frontRightLeg.getChild("front_right_paw");
        this.frontLeftLeg = this.body.getChild("front_left_leg");
        this.frontLeftPaw = this.frontLeftLeg.getChild("front_left_paw");
        this.backRightLeg = this.body.getChild("back_right_leg");
        this.backRightPaw = this.backRightLeg.getChild("back_right_paw");
        this.backLeftLeg = this.body.getChild("back_left_leg");
        this.backLeftPaw = this.backLeftLeg.getChild("back_left_paw");
    }

    public static LayerDefinition createBodyLayer() {
        MeshDefinition mesh = new MeshDefinition();
        PartDefinition root = mesh.getRoot();

        // Ground is Y=24.0; feet land cleanly at 13.5 + 0.5 + 4.0 + 6.0 = 24.0
        PartDefinition body = root.addOrReplaceChild("body",
                CubeListBuilder.create(),
                PartPose.offset(0.0F, 13.5F, 0.0F));

        PartDefinition ribcage = body.addOrReplaceChild("ribcage",
                CubeListBuilder.create()
                        .texOffs(0, 0).addBox(-3.5F, -3.0F, -4.5F, 7.0F, 6.0F, 8.0F, CubeDeformation.NONE)
                        .texOffs(32, 0).addBox(-1.5F, -4.2F, -3.5F, 3.0F, 2.0F, 7.0F, CubeDeformation.NONE)
                        .texOffs(54, 0).addBox(-4.3F, -2.5F, -3.5F, 1.0F, 4.0F, 5.0F, CubeDeformation.NONE)
                        .texOffs(68, 0).addBox(3.3F, -2.5F, -3.5F, 1.0F, 4.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -0.8F, -4.0F));

        PartDefinition neck = ribcage.addOrReplaceChild("neck",
                CubeListBuilder.create()
                        .texOffs(82, 0).addBox(-2.5F, -2.2F, -3.8F, 5.0F, 4.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, -1.2F, -4.0F, -0.18F, 0.0F, 0.0F));

        PartDefinition head = neck.addOrReplaceChild("head",
                CubeListBuilder.create()
                        .texOffs(0, 16).addBox(-3.0F, -3.0F, -5.5F, 6.0F, 5.0F, 6.0F, CubeDeformation.NONE)
                        .texOffs(26, 16).addBox(-2.0F, -1.2F, -8.5F, 4.0F, 2.0F, 3.0F, CubeDeformation.NONE)
                        .texOffs(42, 16).addBox(-2.5F, -3.6F, -5.0F, 5.0F, 1.0F, 4.0F, CubeDeformation.NONE)
                        .texOffs(82, 16).addBox(-1.7F, 0.4F, -7.8F, 1.0F, 1.0F, 1.0F, CubeDeformation.NONE)
                        .texOffs(88, 16).addBox(0.7F, 0.4F, -7.8F, 1.0F, 1.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, -0.8F, -3.2F, 0.18F, 0.0F, 0.0F));

        head.addOrReplaceChild("jaw",
                CubeListBuilder.create()
                        .texOffs(62, 16).addBox(-2.0F, 0.0F, -5.0F, 4.0F, 2.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.8F, -3.0F));

        head.addOrReplaceChild("right_ear",
                CubeListBuilder.create()
                        .texOffs(94, 16).addBox(-1.0F, -3.0F, -1.0F, 2.0F, 3.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-2.3F, -2.8F, -1.4F, -0.26F, 0.0F, -0.32F));

        head.addOrReplaceChild("left_ear",
                CubeListBuilder.create()
                        .texOffs(104, 16).addBox(-1.0F, -3.0F, -1.0F, 2.0F, 3.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(2.3F, -2.8F, -1.4F, -0.26F, 0.0F, 0.32F));

        PartDefinition waist = body.addOrReplaceChild("waist",
                CubeListBuilder.create()
                        .texOffs(0, 30).addBox(-2.5F, -2.2F, -1.0F, 5.0F, 4.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -0.5F, 0.0F));

        PartDefinition pelvis = waist.addOrReplaceChild("pelvis",
                CubeListBuilder.create()
                        .texOffs(22, 30).addBox(-3.0F, -2.5F, -0.5F, 6.0F, 5.0F, 6.0F, CubeDeformation.NONE)
                        .texOffs(48, 30).addBox(-1.5F, -3.2F, 0.5F, 3.0F, 1.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.0F, 3.8F));

        PartDefinition tailBase = pelvis.addOrReplaceChild("tail_base",
                CubeListBuilder.create()
                        .texOffs(64, 30).addBox(-1.0F, -1.0F, 0.0F, 2.0F, 2.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, -1.4F, 5.2F, -0.22F, 0.0F, 0.0F));

        PartDefinition tailMid = tailBase.addOrReplaceChild("tail_mid",
                CubeListBuilder.create()
                        .texOffs(82, 30).addBox(-1.0F, -1.0F, 0.0F, 2.0F, 2.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, 0.0F, 5.6F, 0.16F, 0.0F, 0.0F));

        tailMid.addOrReplaceChild("tail_tip",
                CubeListBuilder.create()
                        .texOffs(100, 30).addBox(-1.0F, -1.0F, 0.0F, 2.0F, 2.0F, 5.0F, CubeDeformation.NONE)
                        .texOffs(114, 16).addBox(-1.5F, -0.5F, 4.5F, 3.0F, 1.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, 0.0F, 5.6F, 0.24F, 0.0F, 0.0F));

        // 4 Jointed Digitigrade Panther Legs
        PartDefinition frLeg = body.addOrReplaceChild("front_right_leg",
                CubeListBuilder.create()
                        .texOffs(0, 44).addBox(-1.5F, -0.5F, -1.5F, 3.0F, 5.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offset(-3.2F, 0.5F, -5.5F));
        frLeg.addOrReplaceChild("front_right_paw",
                CubeListBuilder.create()
                        .texOffs(14, 44).addBox(-1.0F, 0.0F, -1.2F, 2.0F, 5.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(24, 44).addBox(-1.5F, 4.0F, -3.0F, 3.0F, 2.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 4.0F, 0.4F));

        PartDefinition flLeg = body.addOrReplaceChild("front_left_leg",
                CubeListBuilder.create()
                        .texOffs(40, 44).addBox(-1.5F, -0.5F, -1.5F, 3.0F, 5.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offset(3.2F, 0.5F, -5.5F));
        flLeg.addOrReplaceChild("front_left_paw",
                CubeListBuilder.create()
                        .texOffs(54, 44).addBox(-1.0F, 0.0F, -1.2F, 2.0F, 5.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(64, 44).addBox(-1.5F, 4.0F, -3.0F, 3.0F, 2.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 4.0F, 0.4F));

        PartDefinition brLeg = body.addOrReplaceChild("back_right_leg",
                CubeListBuilder.create()
                        .texOffs(0, 56).addBox(-1.5F, -1.0F, -2.0F, 3.0F, 6.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offset(-3.0F, 0.5F, 6.2F));
        brLeg.addOrReplaceChild("back_right_paw",
                CubeListBuilder.create()
                        .texOffs(16, 56).addBox(-1.0F, 0.0F, -1.0F, 2.0F, 5.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(26, 56).addBox(-1.5F, 4.0F, -3.0F, 3.0F, 2.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 4.0F, 0.8F));

        PartDefinition blLeg = body.addOrReplaceChild("back_left_leg",
                CubeListBuilder.create()
                        .texOffs(42, 56).addBox(-1.5F, -1.0F, -2.0F, 3.0F, 6.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offset(3.0F, 0.5F, 6.2F));
        blLeg.addOrReplaceChild("back_left_paw",
                CubeListBuilder.create()
                        .texOffs(58, 56).addBox(-1.0F, 0.0F, -1.0F, 2.0F, 5.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(68, 56).addBox(-1.5F, 4.0F, -3.0F, 3.0F, 2.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 4.0F, 0.8F));

        return LayerDefinition.create(mesh, 128, 128);
    }

    @Override
    public void setupAnim(LatexProwlerRenderState state) {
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

        // 1. Idle feline breathing & sinuous panther spine rhythm
        float breath = Mth.sin(age * 0.14F) * aliveScale;
        float sprintBlend = Math.clamp((walkSpeed - 0.45F) / 0.55F, 0.0F, 1.0F) * aliveScale;
        float strideSin = Mth.sin(walkPos * 0.6662F);
        float strideCos = Mth.cos(walkPos * 0.6662F);
        float stride = strideCos * (0.90F + sprintBlend * 0.24F) * walkSpeed * aliveScale;
        float strideOpp = -stride;

        this.body.y += breath * 0.28F;
        this.ribcage.xRot += breath * 0.035F;
        this.waist.xRot -= breath * 0.02F;

        // Traveling lateral feline spine S-curve (ribcage -> waist -> pelvis)
        float spineYaw = strideCos * (0.09F + sprintBlend * 0.05F) * walkSpeed * aliveScale;
        float spineRoll = strideSin * (0.055F + sprintBlend * 0.03F) * walkSpeed * aliveScale;
        this.ribcage.yRot += spineYaw;
        this.ribcage.zRot += spineRoll;
        this.waist.yRot -= spineYaw * 1.15F;
        this.pelvis.yRot -= strideSin * (0.11F + sprintBlend * 0.05F) * walkSpeed * aliveScale;
        this.pelvis.zRot -= spineRoll * 1.15F;

        // 2. Stabilized predator gaze tracking + alert ear flicks
        float headYaw = Float.isFinite(state.yRot) ? Math.clamp(state.yRot, -55.0F, 55.0F) * Mth.DEG_TO_RAD : 0.0F;
        float headPitch = Float.isFinite(state.xRot) ? Math.clamp(state.xRot, -35.0F, 35.0F) * Mth.DEG_TO_RAD : 0.0F;
        this.neck.yRot += headYaw * 0.35F * aliveScale - this.ribcage.yRot * 0.55F;
        this.head.yRot = headYaw * 0.65F * aliveScale - this.ribcage.yRot * 0.35F;
        this.head.xRot += headPitch * aliveScale - breath * 0.02F;
        this.head.zRot = -this.ribcage.zRot * 0.55F;

        float earFlick = Math.max(0.0F, Mth.sin(age * 0.085F) - 0.85F) * 2.2F * aliveScale;
        this.rightEar.zRot -= earFlick;
        this.leftEar.zRot += earFlick * 0.7F;

        // Jointed digitigrade stride + sprint low-slung panther gallop extension
        this.frontRightLeg.xRot += stride;
        this.frontLeftLeg.xRot += strideOpp;
        this.backRightLeg.xRot += strideOpp * 0.95F;
        this.backLeftLeg.xRot += stride * 0.95F;

        this.frontRightPaw.xRot += Math.max(0.0F, -stride) * 0.48F;
        this.frontLeftPaw.xRot += Math.max(0.0F, -strideOpp) * 0.48F;
        this.backRightPaw.xRot += Math.max(0.0F, -strideOpp) * 0.52F;
        this.backLeftPaw.xRot += Math.max(0.0F, -stride) * 0.52F;

        float gallop = strideSin * walkSpeed * aliveScale;
        this.body.y += sprintBlend * 0.65F - Math.abs(gallop) * 0.55F * sprintBlend;
        this.waist.xRot += gallop * (0.12F + sprintBlend * 0.12F);
        this.pelvis.xRot -= gallop * (0.10F + sprintBlend * 0.10F);
        this.neck.xRot += sprintBlend * 0.14F;

        // 3. Progressive stealth-stalk telegraph wind-up coil (balanced paw flexion prevents floor clip)
        if (state.stalking && aliveScale > 0.05F) {
            float coil = Math.clamp(0.45F + state.stalkCharge * 0.55F, 0.0F, 1.0F) * aliveScale;
            float tremor = Mth.sin(age * 0.95F) * 0.04F * state.stalkCharge * aliveScale;
            this.body.y += 2.35F * coil;
            this.body.xRot += 0.10F * coil;
            this.ribcage.xRot += 0.16F * coil;
            this.neck.xRot += 0.24F * coil;
            this.head.xRot -= 0.28F * coil;
            this.rightEar.xRot -= 0.44F * coil;
            this.leftEar.xRot -= 0.44F * coil;
            this.frontRightLeg.xRot -= 0.54F * coil;
            this.frontLeftLeg.xRot -= 0.54F * coil;
            this.frontRightPaw.xRot += 0.60F * coil;
            this.frontLeftPaw.xRot += 0.60F * coil;
            this.backRightLeg.xRot += 0.48F * coil;
            this.backLeftLeg.xRot += 0.48F * coil;
            this.backRightPaw.xRot -= 0.44F * coil;
            this.backLeftPaw.xRot -= 0.44F * coil;
            this.pelvis.zRot += tremor;
            this.jaw.xRot += 0.22F * state.stalkCharge * aliveScale;
        }

        // 4. Explosive airborne pounce lunge & crisp two-phase melee claw swipe
        float pounceNorm = Float.isFinite(state.pounceProgress) ? Math.clamp(state.pounceProgress, 0.0F, 1.0F) : 0.0F;
        float pounce = Mth.sin(pounceNorm * Mth.PI) * aliveScale;
        if (pounce > 0.01F) {
            this.body.xRot -= pounce * 0.36F;
            this.body.y -= pounce * 1.4F;
            this.frontRightLeg.xRot = -1.22F * pounce;
            this.frontLeftLeg.xRot = -1.22F * pounce;
            this.frontRightPaw.xRot = -0.30F * pounce;
            this.frontLeftPaw.xRot = -0.30F * pounce;
            this.backRightLeg.xRot = 1.12F * pounce;
            this.backLeftLeg.xRot = 1.12F * pounce;
            this.jaw.xRot += 0.62F * pounce;
        }

        float atkNorm = Float.isFinite(state.attackProgress) ? Math.clamp(state.attackProgress, 0.0F, 1.0F) : 0.0F;
        this.jaw.xRot += (0.08F + Math.max(0.0F, Mth.sin(age * 0.19F)) * 0.08F) * aliveScale;
        if (atkNorm > 0.001F && aliveScale > 0.05F) {
            if (atkNorm < 0.28F) {
                float wind = Mth.sin((atkNorm / 0.28F) * Mth.HALF_PI) * aliveScale;
                this.ribcage.yRot -= 0.18F * wind;
                this.frontRightLeg.xRot += 0.30F * wind;
                this.frontRightPaw.xRot += 0.22F * wind;
                this.jaw.xRot += 0.38F * wind;
            } else if (atkNorm < 0.68F) {
                float slash = Mth.sin(((atkNorm - 0.28F) / 0.40F) * Mth.HALF_PI) * aliveScale;
                this.ribcage.yRot += Mth.lerp(slash, -0.18F * aliveScale, 0.28F * aliveScale);
                this.frontRightLeg.xRot -= Mth.lerp(slash, -0.30F * aliveScale, 1.02F * aliveScale);
                this.frontRightPaw.xRot -= 0.42F * slash;
                this.frontLeftLeg.xRot -= 0.46F * slash;
                this.jaw.xRot += 0.58F * slash;
            } else {
                float u = (atkNorm - 0.68F) / 0.32F;
                float fade = (1.0F - u * u * (3.0F - 2.0F * u)) * aliveScale;
                this.ribcage.yRot += 0.28F * fade;
                this.frontRightLeg.xRot -= 1.02F * fade;
                this.frontRightPaw.xRot -= 0.42F * fade;
                this.frontLeftLeg.xRot -= 0.46F * fade;
                this.jaw.xRot += 0.58F * fade;
            }
        }

        // Sinuous 3-segment harmonic whip tail (rapid quiver during stalk coil + subtle idle tip flick)
        float tailSpeed = state.stalking ? (0.30F + state.stalkCharge * 0.22F) : 0.15F;
        float tailAmp = (state.stalking ? 0.36F : 0.22F) * aliveScale;
        this.tailBase.yRot = Mth.sin(age * tailSpeed) * tailAmp - this.pelvis.yRot * 0.5F;
        this.tailMid.yRot = Mth.sin(age * tailSpeed - 0.85F) * (tailAmp * 1.25F);
        this.tailTip.yRot = Mth.sin(age * tailSpeed - 1.7F) * (tailAmp * 1.52F);
        this.tailBase.xRot += (pounce > 0.05F ? -0.22F : Mth.cos(age * 0.11F) * 0.08F) * aliveScale;
        this.tailTip.xRot += Mth.sin(age * 0.22F - 1.2F) * 0.12F * aliveScale;

        // 5. Smooth eased death collapse
        if (deathFactor > 0.001F) {
            float ease = deathFactor * deathFactor * (3.0F - 2.0F * deathFactor);
            this.body.y += 5.4F * ease;
            this.body.xRot += 0.22F * ease;
            this.ribcage.xRot += 0.18F * ease;
            this.neck.xRot += 0.42F * ease;
            this.head.xRot += 0.28F * ease;
            this.jaw.xRot += 0.45F * ease;
            this.rightEar.zRot -= 0.55F * ease;
            this.leftEar.zRot += 0.55F * ease;
            this.frontRightLeg.xRot -= 0.85F * ease;
            this.frontLeftLeg.xRot -= 0.72F * ease;
            this.frontRightLeg.zRot += 0.45F * ease;
            this.frontLeftLeg.zRot -= 0.45F * ease;
            this.backRightLeg.xRot += 0.88F * ease;
            this.backLeftLeg.xRot += 0.75F * ease;
            this.backRightLeg.zRot += 0.38F * ease;
            this.backLeftLeg.zRot -= 0.38F * ease;
            this.tailBase.xRot += 0.52F * ease;
            this.tailMid.xRot += 0.25F * ease;
        }
    }
}
