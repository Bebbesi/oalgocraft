package com.latexcraft.v2.mob.v7.canopy.client;

import com.latexcraft.v2.mob.v7.canopy.PrismaticCrystalWraithEntity;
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
 * MC 26.4 hovering crystalline specter {@link EntityModel} for
 * {@code latexcraft:prismatic_crystal_wraith} (128x128 non-overlapping Box UV, 19 cubes,
 * 4 orbiting crystal prism shards + flowing spectral mantle + articulated crystal claws,
 * zero per-frame allocations).
 */
public class PrismaticCrystalWraithModel extends EntityModel<PrismaticCrystalWraithRenderState> {
    public static final ModelLayerLocation LAYER_LOCATION = new ModelLayerLocation(
            Identifier.fromNamespaceAndPath("latexcraft", PrismaticCrystalWraithEntity.ENTITY_ID), "main");

    public static final int SHARD_COUNT = 4;

    private final ModelPart torsoCore;
    private final ModelPart hoodHead;
    private final ModelPart armLUpper;
    private final ModelPart armLClaw;
    private final ModelPart armRUpper;
    private final ModelPart armRClaw;
    private final ModelPart robeFront;
    private final ModelPart robeBack;
    private final ModelPart robeLeft;
    private final ModelPart robeRight;
    private final ModelPart shardOrbit;
    private final ModelPart[] shards = new ModelPart[SHARD_COUNT];

    public PrismaticCrystalWraithModel(ModelPart root) {
        super(root);
        this.torsoCore = root.getChild("torso_core");
        this.hoodHead = this.torsoCore.getChild("hood_head");
        this.armLUpper = this.torsoCore.getChild("arm_l_upper");
        this.armLClaw = this.armLUpper.getChild("arm_l_claw");
        this.armRUpper = this.torsoCore.getChild("arm_r_upper");
        this.armRClaw = this.armRUpper.getChild("arm_r_claw");
        this.robeFront = this.torsoCore.getChild("robe_front");
        this.robeBack = this.torsoCore.getChild("robe_back");
        this.robeLeft = this.torsoCore.getChild("robe_left");
        this.robeRight = this.torsoCore.getChild("robe_right");
        this.shardOrbit = this.torsoCore.getChild("shard_orbit");
        for (int i = 0; i < SHARD_COUNT; i++) {
            this.shards[i] = this.shardOrbit.getChild("shard_" + i);
        }
    }

    public static LayerDefinition createBodyLayer() {
        MeshDefinition mesh = new MeshDefinition();
        PartDefinition root = mesh.getRoot();

        // Hovering spectral crystalline torso
        PartDefinition torsoCore = root.addOrReplaceChild("torso_core",
                CubeListBuilder.create()
                        .texOffs(0, 0).addBox(-4.0F, -10.0F, -3.0F, 8.0F, 10.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 11.0F, 0.0F));

        // Glowing prismatic heart core inset flush on chest front
        torsoCore.addOrReplaceChild("prism_heart",
                CubeListBuilder.create()
                        .texOffs(28, 0).addBox(-2.0F, -2.5F, -1.0F, 4.0F, 5.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -5.5F, -3.2F));

        // Spectral cowl head + crystalline crown spire + glowing prism visor
        PartDefinition hoodHead = torsoCore.addOrReplaceChild("hood_head",
                CubeListBuilder.create()
                        .texOffs(40, 0).addBox(-3.5F, -7.0F, -3.5F, 7.0F, 7.0F, 7.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -10.2F, 0.0F));

        hoodHead.addOrReplaceChild("crystal_crown",
                CubeListBuilder.create()
                        .texOffs(68, 0).addBox(-2.5F, -5.0F, -2.5F, 5.0F, 5.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -7.1F, 0.0F));

        hoodHead.addOrReplaceChild("visor_gem",
                CubeListBuilder.create()
                        .texOffs(88, 0).addBox(-2.0F, -1.0F, -0.5F, 4.0F, 2.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -3.6F, -3.65F));

        // Sculpted obsidian-amethyst crystal shoulder pauldrons
        torsoCore.addOrReplaceChild("pauldron_l",
                CubeListBuilder.create()
                        .texOffs(0, 20).addBox(-5.0F, -2.0F, -2.5F, 5.0F, 4.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-4.1F, -8.5F, 0.0F, 0.0F, 0.0F, -0.18F));

        torsoCore.addOrReplaceChild("pauldron_r",
                CubeListBuilder.create()
                        .texOffs(20, 20).addBox(0.0F, -2.0F, -2.5F, 5.0F, 4.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(4.1F, -8.5F, 0.0F, 0.0F, 0.0F, 0.18F));

        // Articulated left & right crystalline wraith arms + claws
        PartDefinition armLUpper = torsoCore.addOrReplaceChild("arm_l_upper",
                CubeListBuilder.create()
                        .texOffs(40, 20).addBox(-1.5F, 0.0F, -1.5F, 3.0F, 7.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offset(-5.8F, -6.4F, 0.0F));

        armLUpper.addOrReplaceChild("arm_l_claw",
                CubeListBuilder.create()
                        .texOffs(52, 20).addBox(-1.0F, 0.0F, -1.0F, 2.0F, 6.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, 7.1F, 0.0F, -0.35F, 0.0F, 0.0F));

        PartDefinition armRUpper = torsoCore.addOrReplaceChild("arm_r_upper",
                CubeListBuilder.create()
                        .texOffs(60, 20).addBox(-1.5F, 0.0F, -1.5F, 3.0F, 7.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offset(5.8F, -6.4F, 0.0F));

        armRUpper.addOrReplaceChild("arm_r_claw",
                CubeListBuilder.create()
                        .texOffs(72, 20).addBox(-1.0F, 0.0F, -1.0F, 2.0F, 6.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, 7.1F, 0.0F, -0.35F, 0.0F, 0.0F));

        // 4 tattered flowing spectral mantle robes trailing below torso
        torsoCore.addOrReplaceChild("robe_front",
                CubeListBuilder.create()
                        .texOffs(0, 34).addBox(-3.0F, 0.0F, -0.5F, 6.0F, 10.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, 0.1F, -2.5F, -0.08F, 0.0F, 0.0F));

        torsoCore.addOrReplaceChild("robe_back",
                CubeListBuilder.create()
                        .texOffs(16, 34).addBox(-3.5F, 0.0F, -0.5F, 7.0F, 11.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, 0.1F, 2.5F, 0.12F, 0.0F, 0.0F));

        torsoCore.addOrReplaceChild("robe_left",
                CubeListBuilder.create()
                        .texOffs(34, 34).addBox(-0.5F, 0.0F, -2.5F, 1.0F, 9.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-3.5F, 0.1F, 0.0F, 0.0F, 0.0F, 0.10F));

        torsoCore.addOrReplaceChild("robe_right",
                CubeListBuilder.create()
                        .texOffs(48, 34).addBox(-0.5F, 0.0F, -2.5F, 1.0F, 9.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(3.5F, 0.1F, 0.0F, 0.0F, 0.0F, -0.10F));

        // 4 orbiting faceted crystal prism shards rotating smoothly around the wraith
        PartDefinition shardOrbit = torsoCore.addOrReplaceChild("shard_orbit",
                CubeListBuilder.create(),
                PartPose.offset(0.0F, -5.0F, 0.0F));

        float[][] shardPoses = {
                {  9.5F, 0.0F,  0.0F},
                { -9.5F, 0.0F,  0.0F},
                {  0.0F, 0.0F,  9.5F},
                {  0.0F, 0.0F, -9.5F}
        };
        for (int i = 0; i < SHARD_COUNT; i++) {
            shardOrbit.addOrReplaceChild("shard_" + i,
                    CubeListBuilder.create()
                            .texOffs(64 + i * 10, 34).addBox(-1.0F, -3.0F, -1.0F, 2.0F, 6.0F, 2.0F, CubeDeformation.NONE),
                    PartPose.offset(shardPoses[i][0], shardPoses[i][1], shardPoses[i][2]));
        }

        return LayerDefinition.create(mesh, 128, 128);
    }

    @Override
    public void setupAnim(PrismaticCrystalWraithRenderState state) {
        super.setupAnim(state);
        this.resetPose();

        float age = Float.isFinite(state.ageInTicks) ? state.ageInTicks : 0.0F;
        float charge = Float.isFinite(state.pulseCharge) ? Math.clamp(state.pulseCharge, 0.0F, 1.0F) : 0.0F;
        float headYaw = Float.isFinite(state.yRot) ? Math.clamp(state.yRot, -55.0F, 55.0F) * Mth.DEG_TO_RAD : 0.0F;
        float headPitch = Float.isFinite(state.xRot) ? Math.clamp(state.xRot, -35.0F, 35.0F) * Mth.DEG_TO_RAD : 0.0F;

        // Ethereal levitation hover bob
        this.torsoCore.y += Mth.sin(age * 0.14F) * 1.4F;
        this.hoodHead.yRot += headYaw;
        this.hoodHead.xRot += headPitch;

        // Arms rise into crystal-channeling stance during prismatic pulse charge
        float armBob = Mth.sin(age * 0.12F) * 0.08F;
        float castRaise = charge * 1.15F;
        this.armLUpper.xRot += -0.25F - castRaise + armBob;
        this.armRUpper.xRot += -0.25F - castRaise - armBob;
        this.armLUpper.zRot += -0.14F - charge * 0.20F;
        this.armRUpper.zRot += 0.14F + charge * 0.20F;
        this.armLClaw.xRot += -charge * 0.35F;
        this.armRClaw.xRot += -charge * 0.35F;

        // Flowing spectral mantle wave
        this.robeFront.xRot += Mth.sin(age * 0.16F) * 0.12F;
        this.robeBack.xRot += Mth.sin(age * 0.16F + 1.1F) * 0.16F;
        this.robeLeft.zRot += Mth.cos(age * 0.15F) * 0.10F;
        this.robeRight.zRot -= Mth.cos(age * 0.15F) * 0.10F;

        // Orbiting prism shards accelerate smoothly when charging a pulse
        this.shardOrbit.yRot = age * (0.08F + charge * 0.22F);
        for (int i = 0; i < SHARD_COUNT; i++) {
            this.shards[i].y += Mth.sin(age * 0.22F + i * Mth.HALF_PI) * (1.2F + charge * 1.0F);
            this.shards[i].xRot += 0.22F * Mth.sin(age * 0.18F + i);
            this.shards[i].yRot += age * 0.12F;
        }
    }
}
