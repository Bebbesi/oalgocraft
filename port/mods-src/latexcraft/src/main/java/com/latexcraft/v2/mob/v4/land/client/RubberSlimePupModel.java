package com.latexcraft.v2.mob.v4.land.client;

import com.latexcraft.v2.mob.v4.land.RubberSlimePupEntity;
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
 * MC 26.4 {@link EntityModel} for {@code latexcraft:rubber_slime_pup} (64x64 zero-overlap Box UV,
 * zero coplanar Z-fighting, flush {@code Y=24.0} paw contact, zero per-frame allocations).
 *
 * <p>Articulates bouncy squash-and-stretch torso, head with glossy snout, twin floppy ears,
 * 2-segment wagging tail, and 4 stubby paws with cheerful trot and happy-hop poses.
 */
public final class RubberSlimePupModel extends EntityModel<RubberSlimePupRenderState> {
    public static final ModelLayerLocation LAYER_LOCATION = new ModelLayerLocation(
            Identifier.fromNamespaceAndPath("latexcraft", RubberSlimePupEntity.ENTITY_ID), "main");

    private final ModelPart bodyRoot;
    private final ModelPart head;
    private final ModelPart earLeft;
    private final ModelPart earRight;
    private final ModelPart tailBase;
    private final ModelPart tailTip;
    private final ModelPart legFl;
    private final ModelPart legFr;
    private final ModelPart legBl;
    private final ModelPart legBr;

    public RubberSlimePupModel(ModelPart root) {
        super(root);
        this.bodyRoot = root.getChild("body_root");
        this.head = this.bodyRoot.getChild("head");
        this.earLeft = this.head.getChild("ear_left");
        this.earRight = this.head.getChild("ear_right");
        this.tailBase = this.bodyRoot.getChild("tail_base");
        this.tailTip = this.tailBase.getChild("tail_tip");
        this.legFl = this.bodyRoot.getChild("leg_fl");
        this.legFr = this.bodyRoot.getChild("leg_fr");
        this.legBl = this.bodyRoot.getChild("leg_bl");
        this.legBr = this.bodyRoot.getChild("leg_br");
    }

    public static LayerDefinition createBodyLayer() {
        MeshDefinition mesh = new MeshDefinition();
        PartDefinition root = mesh.getRoot();

        // Bouncy glossy-obsidian torso + proud pink collar band + dorsal slime nub
        PartDefinition bodyRoot = root.addOrReplaceChild(
                "body_root",
                CubeListBuilder.create()
                        .texOffs(0, 0).addBox(-3.0F, -2.5F, -4.0F, 6.0F, 5.0F, 8.0F, CubeDeformation.NONE)
                        .texOffs(28, 0).addBox(-3.5F, -2.2F, -4.6F, 7.0F, 2.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(46, 0).addBox(-1.0F, -3.5F, -1.0F, 2.0F, 1.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 19.0F, 0.0F));

        // Expressive rounded head + proud glossy snout
        PartDefinition head = bodyRoot.addOrReplaceChild(
                "head",
                CubeListBuilder.create()
                        .texOffs(0, 14).addBox(-3.0F, -3.2F, -4.5F, 6.0F, 5.0F, 5.0F, CubeDeformation.NONE)
                        .texOffs(24, 14).addBox(-1.5F, -0.7F, -6.5F, 3.0F, 2.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -1.8F, -4.2F));

        // Twin long articulated floppy ears
        head.addOrReplaceChild(
                "ear_left",
                CubeListBuilder.create()
                        .texOffs(36, 14).addBox(0.0F, 0.0F, -1.5F, 2.0F, 4.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(3.05F, -2.6F, -1.8F, 0.0F, 0.0F, -0.22F));

        head.addOrReplaceChild(
                "ear_right",
                CubeListBuilder.create()
                        .texOffs(48, 14).addBox(-2.0F, 0.0F, -1.5F, 2.0F, 4.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-3.05F, -2.6F, -1.8F, 0.0F, 0.0F, 0.22F));

        // 2-segment articulated wagging tail with glowing pink tip
        PartDefinition tailBase = bodyRoot.addOrReplaceChild(
                "tail_base",
                CubeListBuilder.create()
                        .texOffs(0, 26).addBox(-1.0F, -1.0F, 0.0F, 2.0F, 2.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, -1.2F, 3.8F, 0.42F, 0.0F, 0.0F));

        tailBase.addOrReplaceChild(
                "tail_tip",
                CubeListBuilder.create()
                        .texOffs(12, 26).addBox(-1.0F, -1.0F, 0.0F, 2.0F, 2.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, 0.0F, 2.8F, 0.25F, 0.0F, 0.0F));

        // 4 stubby glossy paws resting flush at Y = 19.0 + 2.0 + 3.0 = 24.0
        bodyRoot.addOrReplaceChild(
                "leg_fl",
                CubeListBuilder.create()
                        .texOffs(24, 26).addBox(-1.0F, 0.0F, -1.0F, 2.0F, 3.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offset(1.9F, 2.0F, -2.4F));

        bodyRoot.addOrReplaceChild(
                "leg_fr",
                CubeListBuilder.create()
                        .texOffs(34, 26).addBox(-1.0F, 0.0F, -1.0F, 2.0F, 3.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offset(-1.9F, 2.0F, -2.4F));

        bodyRoot.addOrReplaceChild(
                "leg_bl",
                CubeListBuilder.create()
                        .texOffs(44, 26).addBox(-1.0F, 0.0F, -1.0F, 2.0F, 3.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offset(1.9F, 2.0F, 2.4F));

        bodyRoot.addOrReplaceChild(
                "leg_br",
                CubeListBuilder.create()
                        .texOffs(54, 26).addBox(-1.0F, 0.0F, -1.0F, 2.0F, 3.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offset(-1.9F, 2.0F, 2.4F));

        return LayerDefinition.create(mesh, 64, 64);
    }

    @Override
    public void setupAnim(RubberSlimePupRenderState state) {
        super.setupAnim(state);
        this.resetPose();

        float age = Float.isFinite(state.ageInTicks) ? state.ageInTicks : 0.0F;
        float walkPos = Float.isFinite(state.walkAnimationPos) ? state.walkAnimationPos : 0.0F;
        float walkSpeed = Float.isFinite(state.walkAnimationSpeed)
                ? Math.clamp(state.walkAnimationSpeed, 0.0F, 1.5F) : 0.0F;
        float happyProg = Float.isFinite(state.happyProgress)
                ? Math.clamp(state.happyProgress, 0.0F, 1.0F) : 0.0F;
        float deathFactor = (Float.isFinite(state.deathTime) && state.deathTime > 0.0F)
                ? Math.clamp(state.deathTime / 16.0F, 0.0F, 1.0F) : 0.0F;
        float aliveScale = 1.0F - deathFactor;

        // Rubbery squash-and-stretch breathing + bouncy trot / happy-hop jiggle
        float idlePulse = Mth.sin(age * 0.22F) * 0.035F;
        float happyBounce = happyProg > 0.001F ? Mth.sin(age * 0.72F) * 0.12F * happyProg : 0.0F;
        float strideBob = Math.abs(Mth.sin(walkPos * 0.85F)) * walkSpeed * 0.85F;
        float squash = (idlePulse + happyBounce) * aliveScale;

        this.bodyRoot.yScale = 1.0F + squash;
        this.bodyRoot.xScale = 1.0F - squash * 0.55F;
        this.bodyRoot.zScale = 1.0F - squash * 0.55F;
        this.bodyRoot.y -= (strideBob + (happyProg > 0.001F ? Math.abs(Mth.sin(age * 0.36F)) * 1.4F * happyProg : 0.0F))
                * aliveScale;

        // Expressive head look + cute inquisitive head tilt when tempted by latex_goo_ball
        float headYaw = Float.isFinite(state.yRot) ? Math.clamp(state.yRot, -48.0F, 48.0F) * Mth.DEG_TO_RAD : 0.0F;
        float headPitch = Float.isFinite(state.xRot) ? Math.clamp(state.xRot, -32.0F, 32.0F) * Mth.DEG_TO_RAD : 0.0F;
        this.head.yRot = headYaw * aliveScale;
        this.head.xRot = (headPitch - (state.tempted ? 0.12F : 0.0F)) * aliveScale;
        this.head.zRot = (state.tempted ? 0.18F : Mth.sin(age * 0.14F) * 0.04F) * aliveScale;

        // Floppy ears bounce dynamically with stride, lift playfully on happy hop / mid-air
        float earFlap = (Mth.sin(walkPos * 0.85F) * 0.24F * walkSpeed
                + (state.happy ? Math.abs(Mth.sin(age * 0.58F)) * 0.42F : 0.0F)
                + (!state.onGround ? 0.32F : 0.0F)
                + (state.tempted ? 0.16F : 0.0F)) * aliveScale;
        this.earLeft.zRot -= earFlap;
        this.earRight.zRot += earFlap;
        this.earLeft.xRot = Mth.cos(walkPos * 0.85F) * 0.14F * walkSpeed * aliveScale;
        this.earRight.xRot = -this.earLeft.xRot;

        // Joyful 2-segment wagging tail (gentle idle wag -> hyper happy/tempted wag!)
        float wagFreq = state.happy ? 0.78F : (state.tempted ? 0.52F : 0.26F);
        float wagAmp = (state.happy ? 0.52F : (state.tempted ? 0.36F : 0.20F)) * aliveScale;
        float wagPhase = age * wagFreq;
        this.tailBase.yRot = Mth.sin(wagPhase) * wagAmp;
        this.tailBase.xRot += (state.happy ? 0.24F : (state.tempted ? 0.14F : 0.0F)) * aliveScale;
        this.tailTip.yRot = Mth.sin(wagPhase - 0.75F) * wagAmp * 1.35F;

        // Bouncy diagonal quadruped trot or cute mid-air tucked paws
        float swing = Mth.cos(walkPos * 0.85F) * 0.68F * walkSpeed * aliveScale;
        float airTuck = (!state.onGround ? 0.45F : 0.0F) * aliveScale;
        this.legFl.xRot = swing + airTuck;
        this.legBr.xRot = swing - airTuck * 0.6F;
        this.legFr.xRot = -swing + airTuck;
        this.legBl.xRot = -swing - airTuck * 0.6F;

        if (deathFactor > 0.001F) {
            float ease = deathFactor * deathFactor * (3.0F - 2.0F * deathFactor);
            this.bodyRoot.zRot += Mth.HALF_PI * ease;
            this.bodyRoot.y += 2.6F * ease;
        }
    }

    public ModelPart getEarLeft() {
        return this.earLeft;
    }

    public ModelPart getEarRight() {
        return this.earRight;
    }

    public ModelPart getTailBase() {
        return this.tailBase;
    }

    public ModelPart getTailTip() {
        return this.tailTip;
    }
}
