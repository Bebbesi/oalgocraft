package com.latexcraft.v3.mob.lush.client;

import com.latexcraft.ModIds;
import com.latexcraft.v3.mob.lush.VelvetStalkerLynxEntity;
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
 * Articulated MC 26.4 quadrupedal feline {@link EntityModel} for
 * {@code latexcraft:v3_velvet_stalker_lynx} (128x128 non-overlapping Box UV, flush {@code Y=24.0}
 * digitigrade paws, zero per-frame allocations).
 *
 * <p>Features lynx cheek ruffs, tall tufted ears, snapping jaw, bobbed twitching lynx tail,
 * sinuous S-curve spine locomotion, low-slung crouch stalk, and explosive airborne pounce pose.
 */
public final class VelvetStalkerLynxModel extends EntityModel<VelvetStalkerLynxRenderState> {

    public static final ModelLayerLocation LAYER_LOCATION =
            new ModelLayerLocation(ModIds.id(VelvetStalkerLynxEntity.ENTITY_ID), "main");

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
    private final ModelPart tailTip;
    private final ModelPart frontRightLeg;
    private final ModelPart frontRightPaw;
    private final ModelPart frontLeftLeg;
    private final ModelPart frontLeftPaw;
    private final ModelPart backRightLeg;
    private final ModelPart backRightPaw;
    private final ModelPart backLeftLeg;
    private final ModelPart backLeftPaw;

    public VelvetStalkerLynxModel(ModelPart root) {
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
        this.tailTip = this.tailBase.getChild("tail_tip");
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

        // Ground at Y=24.0: body (13.5) + leg (0.5) + paw (4.0) + paw foot bottom (6.0) = 24.0
        PartDefinition body = root.addOrReplaceChild(
                "body",
                CubeListBuilder.create(),
                PartPose.offset(0.0F, 13.5F, 0.0F)
        );

        PartDefinition ribcage = body.addOrReplaceChild(
                "ribcage",
                CubeListBuilder.create()
                        .texOffs(0, 0).addBox(-3.5F, -3.0F, -4.5F, 7.0F, 6.0F, 8.0F, CubeDeformation.NONE)
                        .texOffs(32, 0).addBox(-2.0F, -4.0F, -3.5F, 4.0F, 2.0F, 7.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -0.8F, -3.8F)
        );

        PartDefinition neck = ribcage.addOrReplaceChild(
                "neck",
                CubeListBuilder.create()
                        .texOffs(58, 0).addBox(-2.5F, -2.0F, -3.5F, 5.0F, 4.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, -1.2F, -3.8F, -0.18F, 0.0F, 0.0F)
        );

        PartDefinition head = neck.addOrReplaceChild(
                "head",
                CubeListBuilder.create()
                        .texOffs(0, 18).addBox(-3.0F, -3.0F, -5.0F, 6.0F, 5.0F, 6.0F, CubeDeformation.NONE)
                        .texOffs(28, 18).addBox(-2.0F, -1.0F, -7.8F, 4.0F, 2.0F, 3.0F, CubeDeformation.NONE)
                        .texOffs(46, 18).addBox(-4.2F, -1.2F, -3.8F, 2.0F, 3.0F, 3.0F, CubeDeformation.NONE)
                        .texOffs(60, 18).addBox(2.2F, -1.2F, -3.8F, 2.0F, 3.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, -0.8F, -3.0F, 0.18F, 0.0F, 0.0F)
        );

        head.addOrReplaceChild(
                "jaw",
                CubeListBuilder.create()
                        .texOffs(74, 18).addBox(-1.8F, 0.0F, -4.5F, 4.0F, 2.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.9F, -2.6F)
        );

        head.addOrReplaceChild(
                "right_ear",
                CubeListBuilder.create()
                        .texOffs(96, 18).addBox(-1.0F, -3.5F, -1.0F, 2.0F, 4.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(106, 18).addBox(-0.5F, -5.2F, -0.5F, 1.0F, 2.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-2.2F, -2.8F, -1.4F, -0.22F, 0.0F, -0.28F)
        );

        head.addOrReplaceChild(
                "left_ear",
                CubeListBuilder.create()
                        .texOffs(112, 18).addBox(-1.0F, -3.5F, -1.0F, 2.0F, 4.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(122, 18).addBox(-0.5F, -5.2F, -0.5F, 1.0F, 2.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(2.2F, -2.8F, -1.4F, -0.22F, 0.0F, 0.28F)
        );

        PartDefinition waist = body.addOrReplaceChild(
                "waist",
                CubeListBuilder.create()
                        .texOffs(0, 32).addBox(-2.5F, -2.2F, -1.0F, 5.0F, 4.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -0.5F, 0.0F)
        );

        PartDefinition pelvis = waist.addOrReplaceChild(
                "pelvis",
                CubeListBuilder.create()
                        .texOffs(24, 32).addBox(-3.0F, -2.5F, -0.5F, 6.0F, 5.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.0F, 3.6F)
        );

        // Signature bobbed lynx tail
        PartDefinition tailBase = pelvis.addOrReplaceChild(
                "tail_base",
                CubeListBuilder.create()
                        .texOffs(52, 32).addBox(-1.0F, -1.0F, 0.0F, 2.0F, 2.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, -1.6F, 5.2F, 0.36F, 0.0F, 0.0F)
        );
        tailBase.addOrReplaceChild(
                "tail_tip",
                CubeListBuilder.create()
                        .texOffs(68, 32).addBox(-1.2F, -1.2F, 0.0F, 2.0F, 2.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, 0.0F, 3.8F, 0.22F, 0.0F, 0.0F)
        );

        // 4 jointed digitigrade feline legs
        PartDefinition frLeg = body.addOrReplaceChild(
                "front_right_leg",
                CubeListBuilder.create()
                        .texOffs(0, 48).addBox(-1.5F, -0.5F, -1.5F, 3.0F, 5.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offset(-3.1F, 0.5F, -5.2F)
        );
        frLeg.addOrReplaceChild(
                "front_right_paw",
                CubeListBuilder.create()
                        .texOffs(14, 48).addBox(-1.0F, 0.0F, -1.2F, 2.0F, 5.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(24, 48).addBox(-1.5F, 4.0F, -3.0F, 3.0F, 2.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 4.0F, 0.4F)
        );

        PartDefinition flLeg = body.addOrReplaceChild(
                "front_left_leg",
                CubeListBuilder.create()
                        .texOffs(42, 48).addBox(-1.5F, -0.5F, -1.5F, 3.0F, 5.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offset(3.1F, 0.5F, -5.2F)
        );
        flLeg.addOrReplaceChild(
                "front_left_paw",
                CubeListBuilder.create()
                        .texOffs(56, 48).addBox(-1.0F, 0.0F, -1.2F, 2.0F, 5.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(66, 48).addBox(-1.5F, 4.0F, -3.0F, 3.0F, 2.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 4.0F, 0.4F)
        );

        PartDefinition brLeg = body.addOrReplaceChild(
                "back_right_leg",
                CubeListBuilder.create()
                        .texOffs(0, 62).addBox(-1.5F, -1.0F, -2.0F, 3.0F, 6.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offset(-3.0F, 0.5F, 5.8F)
        );
        brLeg.addOrReplaceChild(
                "back_right_paw",
                CubeListBuilder.create()
                        .texOffs(16, 62).addBox(-1.0F, 0.0F, -1.0F, 2.0F, 5.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(26, 62).addBox(-1.5F, 4.0F, -3.0F, 3.0F, 2.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 4.0F, 0.8F)
        );

        PartDefinition blLeg = body.addOrReplaceChild(
                "back_left_leg",
                CubeListBuilder.create()
                        .texOffs(44, 62).addBox(-1.5F, -1.0F, -2.0F, 3.0F, 6.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offset(3.0F, 0.5F, 5.8F)
        );
        blLeg.addOrReplaceChild(
                "back_left_paw",
                CubeListBuilder.create()
                        .texOffs(60, 62).addBox(-1.0F, 0.0F, -1.0F, 2.0F, 5.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(70, 62).addBox(-1.5F, 4.0F, -3.0F, 3.0F, 2.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 4.0F, 0.8F)
        );

        return LayerDefinition.create(mesh, 128, 128);
    }

    @Override
    public void setupAnim(VelvetStalkerLynxRenderState state) {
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

        float breath = Mth.sin(age * 0.14F) * alive;
        float strideSin = Mth.sin(walkPos * 0.6662F);
        float strideCos = Mth.cos(walkPos * 0.6662F);
        float stride = strideCos * 0.92F * walkSpeed * alive;
        float strideOpp = -stride;

        this.body.y += breath * 0.24F;
        this.ribcage.yRot += strideCos * 0.08F * walkSpeed * alive;
        this.waist.yRot -= strideCos * 0.10F * walkSpeed * alive;
        this.pelvis.yRot -= strideSin * 0.10F * walkSpeed * alive;

        float headYaw = Float.isFinite(state.yRot) ? Math.clamp(state.yRot, -55.0F, 55.0F) * Mth.DEG_TO_RAD : 0.0F;
        float headPitch = Float.isFinite(state.xRot) ? Math.clamp(state.xRot, -35.0F, 35.0F) * Mth.DEG_TO_RAD : 0.0F;
        this.neck.yRot += headYaw * 0.35F * alive;
        this.head.yRot = headYaw * 0.65F * alive;
        this.head.xRot += headPitch * alive;

        // Alert lynx ear flicks
        float earFlick = Math.max(0.0F, Mth.sin(age * 0.09F) - 0.84F) * 2.0F * alive;
        this.rightEar.zRot -= earFlick;
        this.leftEar.zRot += earFlick * 0.75F;

        // Digitigrade stride
        this.frontRightLeg.xRot += stride;
        this.frontLeftLeg.xRot += strideOpp;
        this.backRightLeg.xRot += strideOpp * 0.95F;
        this.backLeftLeg.xRot += stride * 0.95F;

        this.frontRightPaw.xRot += Math.max(0.0F, -stride) * 0.48F;
        this.frontLeftPaw.xRot += Math.max(0.0F, -strideOpp) * 0.48F;
        this.backRightPaw.xRot += Math.max(0.0F, -strideOpp) * 0.50F;
        this.backLeftPaw.xRot += Math.max(0.0F, -stride) * 0.50F;

        // Low-slung feline stalk coil
        float charge = Float.isFinite(state.pounceCharge) ? Math.clamp(state.pounceCharge, 0.0F, 1.0F) : 0.0F;
        if (state.stalking && alive > 0.05F) {
            float coil = Math.clamp(0.45F + charge * 0.55F, 0.0F, 1.0F) * alive;
            this.body.y += 2.30F * coil;
            this.ribcage.xRot += 0.16F * coil;
            this.neck.xRot += 0.22F * coil;
            this.head.xRot -= 0.26F * coil;
            this.rightEar.xRot -= 0.42F * coil;
            this.leftEar.xRot -= 0.42F * coil;
            this.frontRightLeg.xRot -= 0.52F * coil;
            this.frontLeftLeg.xRot -= 0.52F * coil;
            this.frontRightPaw.xRot += 0.56F * coil;
            this.frontLeftPaw.xRot += 0.56F * coil;
            this.backRightLeg.xRot += 0.46F * coil;
            this.backLeftLeg.xRot += 0.46F * coil;
            this.jaw.xRot += 0.24F * charge * alive;
        }

        // Explosive airborne pounce extension
        float pounceNorm = Float.isFinite(state.pounceProgress) ? Math.clamp(state.pounceProgress, 0.0F, 1.0F) : 0.0F;
        float pounce = Mth.sin(pounceNorm * Mth.PI) * alive;
        if (pounce > 0.01F) {
            this.body.xRot -= pounce * 0.36F;
            this.body.y -= pounce * 1.4F;
            this.frontRightLeg.xRot = -1.20F * pounce;
            this.frontLeftLeg.xRot = -1.20F * pounce;
            this.backRightLeg.xRot = 1.10F * pounce;
            this.backLeftLeg.xRot = 1.10F * pounce;
            this.jaw.xRot += 0.58F * pounce;
        }

        // Swift melee claw slash
        float atk = Float.isFinite(state.attackProgress) ? Math.clamp(state.attackProgress, 0.0F, 1.0F) : 0.0F;
        if (atk > 0.001F && alive > 0.05F) {
            float slash = Mth.sin(atk * Mth.PI) * alive;
            this.ribcage.yRot += 0.26F * slash;
            this.frontRightLeg.xRot -= 0.96F * slash;
            this.frontLeftLeg.xRot -= 0.42F * slash;
            this.jaw.xRot += 0.52F * slash;
        }

        // Agile bobbed lynx tail twitch
        float tailSpeed = state.stalking ? 0.34F : 0.16F;
        this.tailBase.yRot = Mth.sin(age * tailSpeed) * (state.stalking ? 0.34F : 0.20F) * alive;
        this.tailTip.yRot = Mth.sin(age * tailSpeed - 0.8F) * 0.26F * alive;
        this.tailTip.xRot += Mth.cos(age * 0.18F) * 0.10F * alive;

        // Smooth death collapse
        if (deathFactor > 0.001F) {
            float ease = deathFactor * deathFactor * (3.0F - 2.0F * deathFactor);
            this.body.y += 5.2F * ease;
            this.body.xRot += 0.22F * ease;
            this.neck.xRot += 0.40F * ease;
            this.jaw.xRot += 0.44F * ease;
            this.frontRightLeg.xRot -= 0.82F * ease;
            this.frontLeftLeg.xRot -= 0.70F * ease;
            this.backRightLeg.xRot += 0.84F * ease;
            this.backLeftLeg.xRot += 0.72F * ease;
        }
    }
}
