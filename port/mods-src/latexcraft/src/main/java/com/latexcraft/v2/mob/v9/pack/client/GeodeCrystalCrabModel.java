package com.latexcraft.v2.mob.v9.pack.client;

import com.latexcraft.v2.mob.v9.pack.GeodeCrystalCrabEntity;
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
 * Articulated MC 26.4 model for {@code latexcraft:geode_crystal_crab} (64x64 strict zero-overlap
 * Box-UV, 16 cubes: obsidian carapace, 3 faceted amethyst geode spires, twin eyestalks, 2 front
 * articulated pincers, and 6 scuttling legs; zero per-frame allocations).
 */
public final class GeodeCrystalCrabModel extends EntityModel<GeodeCrystalCrabRenderState> {

    public static final ModelLayerLocation LAYER_LOCATION = new ModelLayerLocation(
            Identifier.fromNamespaceAndPath("latexcraft", GeodeCrystalCrabEntity.ENTITY_ID), "main");

    public static final Identifier TEXTURE_LOCATION = Identifier.fromNamespaceAndPath(
            "latexcraft", "textures/entity/v9/" + GeodeCrystalCrabEntity.ENTITY_ID + ".png");

    public static final Identifier EMISSIVE_TEXTURE_LOCATION = Identifier.fromNamespaceAndPath(
            "latexcraft", "textures/entity/v9/" + GeodeCrystalCrabEntity.ENTITY_ID + "_emissive.png");

    private final ModelPart body;
    private final ModelPart clawLeftArm;
    private final ModelPart clawRightArm;
    private final ModelPart legL1;
    private final ModelPart legL2;
    private final ModelPart legL3;
    private final ModelPart legR1;
    private final ModelPart legR2;
    private final ModelPart legR3;
    private final ModelPart eyeLeft;
    private final ModelPart eyeRight;

    public GeodeCrystalCrabModel(ModelPart root) {
        super(root);
        this.body = root.getChild("body");
        this.clawLeftArm = this.body.getChild("claw_arm_left");
        this.clawRightArm = this.body.getChild("claw_arm_right");
        this.legL1 = this.body.getChild("leg_l1");
        this.legL2 = this.body.getChild("leg_l2");
        this.legL3 = this.body.getChild("leg_l3");
        this.legR1 = this.body.getChild("leg_r1");
        this.legR2 = this.body.getChild("leg_r2");
        this.legR3 = this.body.getChild("leg_r3");
        this.eyeLeft = this.body.getChild("eye_left");
        this.eyeRight = this.body.getChild("eye_right");
    }

    public static LayerDefinition createBodyLayer() {
        MeshDefinition mesh = new MeshDefinition();
        PartDefinition root = mesh.getRoot();

        PartDefinition body = root.addOrReplaceChild(
                "body",
                CubeListBuilder.create()
                        .texOffs(0, 0).addBox(-5.0F, -2.0F, -4.0F, 10.0F, 4.0F, 8.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 20.0F, 0.0F));

        // 3 Amethyst Geode Spires sprouting from dorsal shell
        body.addOrReplaceChild(
                "crystal_main",
                CubeListBuilder.create()
                        .texOffs(36, 0).addBox(-2.0F, -5.0F, -2.0F, 4.0F, 5.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, -1.8F, 0.2F, -0.14F, 0.35F, 0.08F));

        body.addOrReplaceChild(
                "crystal_left",
                CubeListBuilder.create()
                        .texOffs(52, 0).addBox(-1.5F, -4.0F, -1.5F, 3.0F, 4.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(3.0F, -1.6F, -0.6F, 0.12F, -0.25F, 0.36F));

        body.addOrReplaceChild(
                "crystal_right",
                CubeListBuilder.create()
                        .texOffs(0, 12).addBox(-1.5F, -4.0F, -1.5F, 3.0F, 4.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-3.0F, -1.6F, 0.8F, -0.18F, 0.25F, -0.34F));

        // Twin stalked glowing eyes
        body.addOrReplaceChild(
                "eye_left",
                CubeListBuilder.create()
                        .texOffs(48, 12).addBox(-1.0F, -3.0F, -1.0F, 2.0F, 3.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(2.2F, -1.5F, -3.4F, 0.22F, 0.0F, 0.14F));

        body.addOrReplaceChild(
                "eye_right",
                CubeListBuilder.create()
                        .texOffs(56, 12).addBox(-1.0F, -3.0F, -1.0F, 2.0F, 3.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-2.2F, -1.5F, -3.4F, 0.22F, 0.0F, -0.14F));

        // Articulated left & right pincer arms + heavy crystal claws
        PartDefinition armL = body.addOrReplaceChild(
                "claw_arm_left",
                CubeListBuilder.create()
                        .texOffs(28, 24).addBox(-1.0F, -1.0F, -3.0F, 2.0F, 2.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(4.2F, 0.5F, -3.2F, 0.0F, -0.32F, 0.0F));
        armL.addOrReplaceChild(
                "claw_left",
                CubeListBuilder.create()
                        .texOffs(12, 12).addBox(-2.0F, -1.5F, -5.0F, 4.0F, 3.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.2F, 0.0F, -2.6F, 0.0F, 0.42F, 0.0F));

        PartDefinition armR = body.addOrReplaceChild(
                "claw_arm_right",
                CubeListBuilder.create()
                        .texOffs(38, 24).addBox(-1.0F, -1.0F, -3.0F, 2.0F, 2.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-4.2F, 0.5F, -3.2F, 0.0F, 0.32F, 0.0F));
        armR.addOrReplaceChild(
                "claw_right",
                CubeListBuilder.create()
                        .texOffs(30, 12).addBox(-2.0F, -1.5F, -5.0F, 4.0F, 3.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-0.2F, 0.0F, -2.6F, 0.0F, -0.42F, 0.0F));

        // 6 Splayed scuttling crab legs grounded at Y = 24.0
        body.addOrReplaceChild(
                "leg_l1",
                CubeListBuilder.create()
                        .texOffs(0, 20).addBox(0.0F, -1.0F, -1.0F, 5.0F, 2.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(4.6F, 1.2F, -2.0F, 0.0F, 0.25F, 0.52F));
        body.addOrReplaceChild(
                "leg_l2",
                CubeListBuilder.create()
                        .texOffs(14, 20).addBox(0.0F, -1.0F, -1.0F, 5.0F, 2.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(4.6F, 1.2F, 0.2F, 0.0F, 0.0F, 0.54F));
        body.addOrReplaceChild(
                "leg_l3",
                CubeListBuilder.create()
                        .texOffs(28, 20).addBox(0.0F, -1.0F, -1.0F, 5.0F, 2.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(4.6F, 1.2F, 2.4F, 0.0F, -0.28F, 0.52F));

        body.addOrReplaceChild(
                "leg_r1",
                CubeListBuilder.create()
                        .texOffs(42, 20).addBox(-5.0F, -1.0F, -1.0F, 5.0F, 2.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-4.6F, 1.2F, -2.0F, 0.0F, -0.25F, -0.52F));
        body.addOrReplaceChild(
                "leg_r2",
                CubeListBuilder.create()
                        .texOffs(0, 24).addBox(-5.0F, -1.0F, -1.0F, 5.0F, 2.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-4.6F, 1.2F, 0.2F, 0.0F, 0.0F, -0.54F));
        body.addOrReplaceChild(
                "leg_r3",
                CubeListBuilder.create()
                        .texOffs(14, 24).addBox(-5.0F, -1.0F, -1.0F, 5.0F, 2.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-4.6F, 1.2F, 2.4F, 0.0F, 0.28F, -0.52F));

        return LayerDefinition.create(mesh, 64, 64);
    }

    @Override
    public void setupAnim(GeodeCrystalCrabRenderState state) {
        super.setupAnim(state);
        this.resetPose();

        float age = Float.isFinite(state.ageInTicks) ? state.ageInTicks : 0.0F;
        float walkPos = Float.isFinite(state.walkAnimationPos) ? state.walkAnimationPos : 0.0F;
        float walkAmt = Float.isFinite(state.walkAnimationSpeed) ? Math.clamp(state.walkAnimationSpeed, 0.0F, 1.0F) : 0.0F;

        float scuttle = Mth.cos(walkPos * 1.35F) * 0.42F * walkAmt;
        this.legL1.yRot += scuttle;
        this.legL2.yRot -= scuttle;
        this.legL3.yRot += scuttle;
        this.legR1.yRot -= scuttle;
        this.legR2.yRot += scuttle;
        this.legR3.yRot -= scuttle;

        this.body.y += Mth.sin(walkPos * 2.7F) * 0.35F * walkAmt;

        float snap = state.pincerSnapping ? 0.38F : Mth.sin(age * 0.14F) * 0.10F;
        this.clawLeftArm.yRot += snap;
        this.clawRightArm.yRot -= snap;
        this.clawLeftArm.xRot = state.pincerSnapping ? -0.26F : 0.0F;
        this.clawRightArm.xRot = state.pincerSnapping ? -0.26F : 0.0F;

        float eyeBob = Mth.sin(age * 0.18F) * 0.08F;
        this.eyeLeft.xRot += eyeBob;
        this.eyeRight.xRot -= eyeBob;
    }
}
