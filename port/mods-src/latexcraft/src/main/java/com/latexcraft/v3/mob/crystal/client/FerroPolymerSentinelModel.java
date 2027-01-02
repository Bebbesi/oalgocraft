package com.latexcraft.v3.mob.crystal.client;

import com.latexcraft.v3.mob.crystal.CrystalMobsV3Ids;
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
 * Articulated MC 26.4 model for {@code latexcraft:v3_ferro_polymer_sentinel} (128x128 strict
 * zero-overlap Box-UV, 20 cubes: armored ferro-polymer torso, recessed reactor core, visor sentinel
 * helm with comms crest, broad pauldrons, forearm energy shield emitter, kinetic baton-gauntlet,
 * articulated armored legs/boots, and twin floating dorsal shield-pulse pylons).
 */
public final class FerroPolymerSentinelModel extends EntityModel<FerroPolymerSentinelRenderState> {

    public static final ModelLayerLocation LAYER_LOCATION = new ModelLayerLocation(
            CrystalMobsV3Ids.id(CrystalMobsV3Ids.FERRO_POLYMER_SENTINEL), "main");

    public static final Identifier TEXTURE_LOCATION = CrystalMobsV3Ids.id(
            "textures/entity/v3/" + CrystalMobsV3Ids.FERRO_POLYMER_SENTINEL + ".png");

    public static final Identifier EMISSIVE_TEXTURE_LOCATION = CrystalMobsV3Ids.id(
            "textures/entity/v3/" + CrystalMobsV3Ids.FERRO_POLYMER_SENTINEL + "_emissive.png");

    private final ModelPart torso;
    private final ModelPart head;
    private final ModelPart armLeft;
    private final ModelPart armRight;
    private final ModelPart legLeft;
    private final ModelPart legRight;
    private final ModelPart pylonLeft;
    private final ModelPart pylonRight;
    private final ModelPart energyRing;

    public FerroPolymerSentinelModel(ModelPart root) {
        super(root);
        this.torso = root.getChild("torso");
        this.head = this.torso.getChild("head");
        this.armLeft = this.torso.getChild("arm_left");
        this.armRight = this.torso.getChild("arm_right");
        this.pylonLeft = this.torso.getChild("pylon_left");
        this.pylonRight = this.torso.getChild("pylon_right");
        this.energyRing = this.torso.getChild("energy_ring");
        this.legLeft = root.getChild("leg_left");
        this.legRight = root.getChild("leg_right");
    }

    public static LayerDefinition createBodyLayer() {
        MeshDefinition mesh = new MeshDefinition();
        PartDefinition root = mesh.getRoot();

        PartDefinition torso = root.addOrReplaceChild(
                "torso",
                CubeListBuilder.create()
                        .texOffs(0, 0).addBox(-6.0F, -8.0F, -4.0F, 12.0F, 12.0F, 8.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 8.0F, 0.0F));

        torso.addOrReplaceChild(
                "chest_plate",
                CubeListBuilder.create()
                        .texOffs(40, 0).addBox(-5.0F, -7.0F, -5.0F, 10.0F, 8.0F, 2.0F, CubeDeformation.NONE),
                PartPose.ZERO);

        torso.addOrReplaceChild(
                "reactor_core",
                CubeListBuilder.create()
                        .texOffs(40, 10).addBox(-2.0F, -5.0F, -6.0F, 4.0F, 4.0F, 2.0F, CubeDeformation.NONE),
                PartPose.ZERO);

        torso.addOrReplaceChild(
                "pelvis",
                CubeListBuilder.create()
                        .texOffs(64, 0).addBox(-5.0F, 4.0F, -3.0F, 10.0F, 4.0F, 6.0F, CubeDeformation.NONE),
                PartPose.ZERO);

        torso.addOrReplaceChild(
                "energy_ring",
                CubeListBuilder.create()
                        .texOffs(0, 74).addBox(-7.0F, -2.0F, -5.0F, 14.0F, 2.0F, 10.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.5F, 0.0F));

        // Sentinel armored helm with recessed glowing visor & dorsal comms crest
        PartDefinition head = torso.addOrReplaceChild(
                "head",
                CubeListBuilder.create()
                        .texOffs(0, 20).addBox(-4.0F, -7.0F, -4.0F, 8.0F, 7.0F, 8.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -8.5F, -0.5F));

        head.addOrReplaceChild(
                "visor",
                CubeListBuilder.create()
                        .texOffs(32, 20).addBox(-3.5F, -5.0F, -5.0F, 7.0F, 2.0F, 2.0F, CubeDeformation.NONE),
                PartPose.ZERO);

        head.addOrReplaceChild(
                "crest",
                CubeListBuilder.create()
                        .texOffs(50, 20).addBox(-1.0F, -10.0F, -3.0F, 2.0F, 4.0F, 7.0F, CubeDeformation.NONE),
                PartPose.ZERO);

        // Left arm with heavy pauldron & forearm energy shield emitter
        PartDefinition armLeft = torso.addOrReplaceChild(
                "arm_left",
                CubeListBuilder.create()
                        .texOffs(0, 36).addBox(-1.0F, -1.0F, -2.0F, 4.0F, 12.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offset(7.0F, -6.0F, 0.0F));

        armLeft.addOrReplaceChild(
                "pauldron_left",
                CubeListBuilder.create()
                        .texOffs(68, 10).addBox(-1.0F, -3.0F, -3.5F, 6.0F, 5.0F, 7.0F, CubeDeformation.NONE),
                PartPose.ZERO);

        armLeft.addOrReplaceChild(
                "shield_emitter",
                CubeListBuilder.create()
                        .texOffs(16, 36).addBox(2.5F, 2.0F, -4.0F, 2.0F, 8.0F, 8.0F, CubeDeformation.NONE),
                PartPose.ZERO);

        // Right arm with heavy pauldron & rubber-steel kinetic baton gauntlet
        PartDefinition armRight = torso.addOrReplaceChild(
                "arm_right",
                CubeListBuilder.create()
                        .texOffs(36, 36).addBox(-3.0F, -1.0F, -2.0F, 4.0F, 12.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offset(-7.0F, -6.0F, 0.0F));

        armRight.addOrReplaceChild(
                "pauldron_right",
                CubeListBuilder.create()
                        .texOffs(94, 10).addBox(-5.0F, -3.0F, -3.5F, 6.0F, 5.0F, 7.0F, CubeDeformation.NONE),
                PartPose.ZERO);

        armRight.addOrReplaceChild(
                "baton_gauntlet",
                CubeListBuilder.create()
                        .texOffs(52, 36).addBox(-3.5F, 8.0F, -7.0F, 3.0F, 3.0F, 10.0F, CubeDeformation.NONE),
                PartPose.ZERO);

        // Twin floating dorsal energy shield generator pylons
        torso.addOrReplaceChild(
                "pylon_left",
                CubeListBuilder.create()
                        .texOffs(96, 24).addBox(-1.5F, -6.0F, -1.5F, 3.0F, 10.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(6.0F, -6.0F, 5.0F, 0.14F, 0.0F, 0.18F));

        torso.addOrReplaceChild(
                "pylon_right",
                CubeListBuilder.create()
                        .texOffs(108, 24).addBox(-1.5F, -6.0F, -1.5F, 3.0F, 10.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-6.0F, -6.0F, 5.0F, 0.14F, 0.0F, -0.18F));

        // Heavy armored legs + grounded rubber-steel boots (Y = 12 + 12 = 24.0)
        PartDefinition legLeft = root.addOrReplaceChild(
                "leg_left",
                CubeListBuilder.create()
                        .texOffs(0, 54).addBox(-2.5F, 0.0F, -2.5F, 5.0F, 12.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offset(3.2F, 12.0F, 0.0F));

        legLeft.addOrReplaceChild(
                "boot_left",
                CubeListBuilder.create()
                        .texOffs(20, 54).addBox(-3.0F, 9.0F, -3.5F, 6.0F, 3.0F, 7.0F, CubeDeformation.NONE),
                PartPose.ZERO);

        PartDefinition legRight = root.addOrReplaceChild(
                "leg_right",
                CubeListBuilder.create()
                        .texOffs(46, 54).addBox(-2.5F, 0.0F, -2.5F, 5.0F, 12.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offset(-3.2F, 12.0F, 0.0F));

        legRight.addOrReplaceChild(
                "boot_right",
                CubeListBuilder.create()
                        .texOffs(66, 54).addBox(-3.0F, 9.0F, -3.5F, 6.0F, 3.0F, 7.0F, CubeDeformation.NONE),
                PartPose.ZERO);

        return LayerDefinition.create(mesh, 128, 128);
    }

    @Override
    public void setupAnim(FerroPolymerSentinelRenderState state) {
        super.setupAnim(state);
        this.resetPose();

        float age = Float.isFinite(state.ageInTicks) ? state.ageInTicks : 0.0F;
        float walkPos = Float.isFinite(state.walkAnimationPos) ? state.walkAnimationPos : 0.0F;
        float walkAmt = Float.isFinite(state.walkAnimationSpeed)
                ? Math.clamp(state.walkAnimationSpeed, 0.0F, 1.0F)
                : 0.0F;
        float headYaw = Float.isFinite(state.yRot) ? state.yRot * Mth.DEG_TO_RAD : 0.0F;
        float headPitch = Float.isFinite(state.xRot) ? state.xRot * Mth.DEG_TO_RAD : 0.0F;
        float charge = Float.isFinite(state.shieldCharge) ? Math.clamp(state.shieldCharge, 0.0F, 1.0F) : 0.0F;

        this.head.yRot = Math.clamp(headYaw, -0.78F, 0.78F);
        this.head.xRot = Math.clamp(headPitch, -0.45F, 0.45F);

        float stride = Mth.cos(walkPos * 0.65F) * 0.52F * walkAmt;
        this.legLeft.xRot = stride;
        this.legRight.xRot = -stride;
        this.armRight.xRot = stride * 0.62F - 0.14F;
        this.armLeft.xRot = -stride * 0.45F - 0.18F;

        // Heavy patrol stomp bob
        this.torso.y += Math.abs(Mth.sin(walkPos * 0.65F)) * 0.45F * walkAmt;

        // Energy Shield Pulse flare animation
        float flare = state.shieldPulseActive ? Math.max(0.45F, charge) : charge;
        float pylonBob = Mth.sin(age * (flare > 0.1F ? 0.48F : 0.12F)) * (flare > 0.1F ? 0.85F : 0.35F);
        this.pylonLeft.y += pylonBob - flare * 1.4F;
        this.pylonRight.y += -pylonBob - flare * 1.4F;
        this.pylonLeft.zRot += flare * 0.48F;
        this.pylonRight.zRot -= flare * 0.48F;
        this.energyRing.y += Mth.sin(age * 0.22F) * (0.25F + flare * 0.55F);

        if (flare > 0.1F) {
            // Raise left forearm shield emitter defensively during discharge
            this.armLeft.xRot = -0.85F - flare * 0.25F;
            this.armLeft.yRot = 0.42F;
        }
    }
}
