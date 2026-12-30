package com.latexcraft.v2.mob.v3.cave.client;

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
 * MC 26.4 articulated model for {@code latexcraft:stalactite_lurker} (64x64 Box UV).
 *
 * <p>Features a jagged obsidian-resin carapace topped with 5 angled crystal stalactite spikes,
 * snapping serrated mandibles, and 4 two-segment articulated climbing legs with clinging claws.
 */
public class StalactiteLurkerModel extends EntityModel<StalactiteLurkerRenderState> {

    public static final ModelLayerLocation LAYER_LOCATION =
            new ModelLayerLocation(Identifier.fromNamespaceAndPath("latexcraft", "stalactite_lurker"), "main");
    public static final Identifier TEXTURE_LOCATION =
            Identifier.fromNamespaceAndPath("latexcraft", "textures/entity/v3/stalactite_lurker.png");
    public static final Identifier EMISSIVE_TEXTURE_LOCATION =
            Identifier.fromNamespaceAndPath("latexcraft", "textures/entity/v3/stalactite_lurker_emissive.png");

    public static final float BODY_REST_Y = 17.5F;

    private final ModelPart body;
    private final ModelPart head;
    private final ModelPart mandibleLeft;
    private final ModelPart mandibleRight;
    private final ModelPart spikeCenter;
    private final ModelPart spikeFrontLeft;
    private final ModelPart spikeFrontRight;
    private final ModelPart spikeBackLeft;
    private final ModelPart spikeBackRight;

    private final ModelPart legFl;
    private final ModelPart legFlTibia;
    private final ModelPart legFlClaw;
    private final ModelPart legFr;
    private final ModelPart legFrTibia;
    private final ModelPart legFrClaw;
    private final ModelPart legBl;
    private final ModelPart legBlTibia;
    private final ModelPart legBlClaw;
    private final ModelPart legBr;
    private final ModelPart legBrTibia;
    private final ModelPart legBrClaw;

    public StalactiteLurkerModel(ModelPart root) {
        super(root);
        this.body = root.getChild("body");
        this.head = this.body.getChild("head");
        this.mandibleLeft = this.head.getChild("mandible_left");
        this.mandibleRight = this.head.getChild("mandible_right");
        this.spikeCenter = this.body.getChild("spike_center");
        this.spikeFrontLeft = this.body.getChild("spike_fl");
        this.spikeFrontRight = this.body.getChild("spike_fr");
        this.spikeBackLeft = this.body.getChild("spike_bl");
        this.spikeBackRight = this.body.getChild("spike_br");

        this.legFl = this.body.getChild("leg_fl");
        this.legFlTibia = this.legFl.getChild("leg_fl_tibia");
        this.legFlClaw = this.legFlTibia.getChild("leg_fl_claw");

        this.legFr = this.body.getChild("leg_fr");
        this.legFrTibia = this.legFr.getChild("leg_fr_tibia");
        this.legFrClaw = this.legFrTibia.getChild("leg_fr_claw");

        this.legBl = this.body.getChild("leg_bl");
        this.legBlTibia = this.legBl.getChild("leg_bl_tibia");
        this.legBlClaw = this.legBlTibia.getChild("leg_bl_claw");

        this.legBr = this.body.getChild("leg_br");
        this.legBrTibia = this.legBr.getChild("leg_br_tibia");
        this.legBrClaw = this.legBrTibia.getChild("leg_br_claw");
    }

    public static LayerDefinition createBodyLayer() {
        MeshDefinition mesh = new MeshDefinition();
        PartDefinition root = mesh.getRoot();

        // Main jagged obsidian-resin carapace + non-overlapping dorsal crest & rear stalactite tail
        PartDefinition body = root.addOrReplaceChild(
                "body",
                CubeListBuilder.create()
                        .texOffs(0, 0).addBox(-4.0F, -2.0F, -5.0F, 8.0F, 4.0F, 10.0F, CubeDeformation.NONE)
                        .texOffs(36, 0).addBox(-2.0F, -4.0F, -4.0F, 4.0F, 2.0F, 7.0F, CubeDeformation.NONE)
                        .texOffs(0, 14).addBox(-2.0F, -1.5F, 5.0F, 4.0F, 3.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, BODY_REST_Y, 0.0F));

        // 5 angled crystal-spike carapace prongs perched cleanly above carapace/crest (0 coplanar overlap)
        body.addOrReplaceChild(
                "spike_center",
                CubeListBuilder.create()
                        .texOffs(18, 14).addBox(-1.0F, -5.0F, -1.0F, 2.0F, 5.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, -4.0F, -0.5F, -0.32F, 0.0F, 0.0F));

        body.addOrReplaceChild(
                "spike_fl",
                CubeListBuilder.create()
                        .texOffs(26, 14).addBox(-1.0F, -4.0F, -1.0F, 2.0F, 4.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(2.8F, -2.0F, -2.8F, -0.22F, 0.0F, 0.34F));

        body.addOrReplaceChild(
                "spike_fr",
                CubeListBuilder.create()
                        .texOffs(26, 14).addBox(-1.0F, -4.0F, -1.0F, 2.0F, 4.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-2.8F, -2.0F, -2.8F, -0.22F, 0.0F, -0.34F));

        body.addOrReplaceChild(
                "spike_bl",
                CubeListBuilder.create()
                        .texOffs(34, 14).addBox(-1.0F, -3.0F, -1.0F, 2.0F, 3.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(2.5F, -2.0F, 2.2F, -0.45F, 0.0F, 0.38F));

        body.addOrReplaceChild(
                "spike_br",
                CubeListBuilder.create()
                        .texOffs(34, 14).addBox(-1.0F, -3.0F, -1.0F, 2.0F, 3.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-2.5F, -2.0F, 2.2F, -0.45F, 0.0F, -0.38F));

        // Predatory head + brow horn + twin snapping serrated mandibles
        PartDefinition head = body.addOrReplaceChild(
                "head",
                CubeListBuilder.create()
                        .texOffs(42, 14).addBox(-3.0F, -2.0F, -4.0F, 6.0F, 4.0F, 4.0F, CubeDeformation.NONE)
                        .texOffs(0, 22).addBox(-2.0F, -3.0F, -3.0F, 4.0F, 1.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -0.2F, -5.0F));

        head.addOrReplaceChild(
                "mandible_left",
                CubeListBuilder.create()
                        .texOffs(14, 22).addBox(-1.0F, -1.0F, -4.0F, 2.0F, 2.0F, 4.0F, CubeDeformation.NONE)
                        .texOffs(26, 22).addBox(-1.0F, -0.5F, -5.0F, 1.0F, 2.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(2.2F, 0.8F, -4.0F, 0.12F, -0.24F, 0.0F));

        head.addOrReplaceChild(
                "mandible_right",
                CubeListBuilder.create()
                        .texOffs(30, 22).addBox(-1.0F, -1.0F, -4.0F, 2.0F, 2.0F, 4.0F, CubeDeformation.NONE)
                        .texOffs(42, 22).addBox(0.0F, -0.5F, -5.0F, 1.0F, 2.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-2.2F, 0.8F, -4.0F, 0.12F, 0.24F, 0.0F));

        // 4 articulated 2-segment climbing legs + clinging obsidian claws (grounded cleanly at Y=24.0)
        addClimbingLeg(body, "leg_fl", true, -3.0F, -0.34F);
        addClimbingLeg(body, "leg_fr", false, -3.0F, 0.34F);
        addClimbingLeg(body, "leg_bl", true, 3.0F, 0.38F);
        addClimbingLeg(body, "leg_br", false, 3.0F, -0.38F);

        return LayerDefinition.create(mesh, 64, 64);
    }

    private static void addClimbingLeg(
            PartDefinition body,
            String name,
            boolean leftSide,
            float zOffset,
            float yRestAngle) {
        float xAnchor = leftSide ? 4.0F : -4.0F;
        float femurMinX = leftSide ? 0.0F : -6.0F;
        float kneeX = leftSide ? 5.8F : -5.8F;
        float femurRestZ = leftSide ? -0.55F : 0.55F;
        float tibiaRestZ = leftSide ? 0.72F : -0.72F;
        int femurU = leftSide ? 0 : 16;
        int tibiaU = leftSide ? 0 : 10;

        PartDefinition femur = body.addOrReplaceChild(
                name,
                CubeListBuilder.create()
                        .texOffs(femurU, 30).addBox(femurMinX, -1.0F, -1.0F, 6.0F, 2.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(xAnchor, 0.2F, zOffset, 0.0F, yRestAngle, femurRestZ));

        PartDefinition tibia = femur.addOrReplaceChild(
                name + "_tibia",
                CubeListBuilder.create()
                        .texOffs(tibiaU, 36).addBox(-1.0F, 0.0F, -1.0F, 2.0F, 9.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(kneeX, 0.0F, 0.0F, 0.0F, 0.0F, tibiaRestZ));

        tibia.addOrReplaceChild(
                name + "_claw",
                CubeListBuilder.create()
                        .texOffs(20, 36).addBox(-1.0F, 0.0F, -2.0F, 2.0F, 1.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 9.0F, 0.0F));
    }

    @Override
    public void setupAnim(StalactiteLurkerRenderState state) {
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

        float headYaw = Float.isFinite(state.yRot)
                ? Math.clamp(state.yRot, -45.0F, 45.0F) * Mth.DEG_TO_RAD * 0.72F
                : 0.0F;
        float headPitch = Float.isFinite(state.xRot)
                ? Math.clamp(state.xRot, -30.0F, 30.0F) * Mth.DEG_TO_RAD * 0.65F
                : 0.0F;
        this.head.yRot = headYaw * alive;
        this.head.xRot = headPitch * alive;

        float ambush = Float.isFinite(state.ambushProgress)
                ? Math.clamp(state.ambushProgress, 0.0F, 1.0F) * alive
                : 0.0F;
        float crouchCurve = ambush <= 0.75F
                ? Math.clamp(ambush / 0.75F, 0.0F, 1.0F)
                : Math.clamp((1.0F - ambush) / 0.25F, 0.0F, 1.0F);
        float lungeArc = ambush > 0.75F ? Mth.sin(((ambush - 0.75F) / 0.25F) * Mth.PI) : 0.0F;

        float snapNorm = Float.isFinite(state.snapProgress)
                ? Math.clamp(state.snapProgress, 0.0F, 1.0F)
                : 0.0F;
        float snap = Mth.sin(snapNorm * Mth.PI) * alive;

        float climbFactor = state.climbing ? alive : 0.0F;
        float gaitFreq = state.climbing ? 1.15F : 0.86F;
        float gait = walkPos * gaitFreq;
        float effWalk = Math.max(walkSpeed, climbFactor * 0.55F) * alive;
        float breath = Mth.sin(age * 0.16F) * alive;

        // Body posture: climbing pitch-up, ambush crouch compression, stride bob & roll
        this.body.y += breath * 0.18F - Math.abs(Mth.sin(gait)) * 0.42F * effWalk + crouchCurve * 2.2F - lungeArc * 1.4F;
        this.body.xRot += -climbFactor * 0.34F + crouchCurve * 0.16F - lungeArc * 0.24F;
        this.body.zRot += Mth.sin(gait) * 0.045F * effWalk;

        // Crystal carapace spines bristle during ambush crouch and quiver subtly on idle
        float bristle = (crouchCurve * 0.22F + Math.abs(Mth.sin(age * 0.65F)) * 0.06F * crouchCurve) * alive;
        this.spikeCenter.xRot -= bristle + breath * 0.03F;
        this.spikeFrontLeft.zRot += bristle * 0.9F;
        this.spikeFrontRight.zRot -= bristle * 0.9F;
        this.spikeBackLeft.zRot += bristle * 0.75F;
        this.spikeBackRight.zRot -= bristle * 0.75F;

        // Snapping mandibles: idle click, ambush threat flare, fast snapping bite shut!
        float mandibleSpread = Mth.sin(age * 0.28F) * 0.08F * alive + crouchCurve * 0.44F - snap * 0.58F;
        this.mandibleLeft.yRot -= mandibleSpread;
        this.mandibleRight.yRot += mandibleSpread;
        this.mandibleLeft.xRot -= snap * 0.26F + crouchCurve * 0.14F;
        this.mandibleRight.xRot -= snap * 0.26F + crouchCurve * 0.14F;

        // Diagonal alternating 4-leg climbing gait (FL+BR vs FR+BL)
        animateLeg(this.legFl, this.legFlTibia, this.legFlClaw, true, gait, effWalk, crouchCurve, climbFactor, breath);
        animateLeg(this.legBr, this.legBrTibia, this.legBrClaw, false, gait, effWalk, crouchCurve, climbFactor, breath);
        animateLeg(this.legFr, this.legFrTibia, this.legFrClaw, false, gait + Mth.PI, effWalk, crouchCurve, climbFactor, breath);
        animateLeg(this.legBl, this.legBlTibia, this.legBlClaw, true, gait + Mth.PI, effWalk, crouchCurve, climbFactor, breath);

        // Death curl collapse
        if (deathFactor > 0.001F) {
            float ease = deathFactor * deathFactor * (3.0F - 2.0F * deathFactor);
            this.body.y += 4.0F * ease;
            this.head.xRot += 0.35F * ease;
            this.legFl.zRot -= 0.48F * ease;
            this.legBl.zRot -= 0.48F * ease;
            this.legFr.zRot += 0.48F * ease;
            this.legBr.zRot += 0.48F * ease;
            this.legFlTibia.zRot += 0.85F * ease;
            this.legBlTibia.zRot += 0.85F * ease;
            this.legFrTibia.zRot -= 0.85F * ease;
            this.legBrTibia.zRot -= 0.85F * ease;
        }
    }

    private static void animateLeg(
            ModelPart femur,
            ModelPart tibia,
            ModelPart claw,
            boolean leftSide,
            float phase,
            float speed,
            float crouch,
            float climb,
            float breath) {
        float sideSign = leftSide ? 1.0F : -1.0F;
        float swing = Mth.cos(phase) * (0.28F + climb * 0.14F) * speed;
        float lift = Math.max(0.0F, Mth.sin(phase)) * speed;

        femur.yRot += -sideSign * swing;
        femur.zRot += -sideSign * (lift * 0.32F + crouch * 0.34F + breath * 0.02F);
        tibia.zRot += sideSign * (lift * 0.18F + crouch * 0.28F);
        claw.xRot += lift * 0.35F + climb * 0.22F;
    }
}
