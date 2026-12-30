package com.latexcraft.v2.mob.v9.pack.client;

import com.latexcraft.v2.mob.v9.pack.ObsidianGargoyleStalkerEntity;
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
 * Articulated MC 26.4 winged gargoyle model for {@code latexcraft:obsidian_gargoyle_stalker}
 * (128x128 strict zero-overlap Box-UV, 18 cubes: armored obsidian torso w/ glowing amethyst chest
 * sigil, horned gargoyle head + jaw, twin pauldrons, clawed arms, taloned legs, 2-segment sweeping
 * obsidian bat wings, and 2-segment barbed tail; zero per-frame allocations).
 */
public final class ObsidianGargoyleStalkerModel extends EntityModel<ObsidianGargoyleStalkerRenderState> {

    public static final ModelLayerLocation LAYER_LOCATION = new ModelLayerLocation(
            Identifier.fromNamespaceAndPath("latexcraft", ObsidianGargoyleStalkerEntity.ENTITY_ID), "main");

    public static final Identifier TEXTURE_LOCATION = Identifier.fromNamespaceAndPath(
            "latexcraft", "textures/entity/v9/" + ObsidianGargoyleStalkerEntity.ENTITY_ID + ".png");

    public static final Identifier EMISSIVE_TEXTURE_LOCATION = Identifier.fromNamespaceAndPath(
            "latexcraft", "textures/entity/v9/" + ObsidianGargoyleStalkerEntity.ENTITY_ID + "_emissive.png");

    private final ModelPart torso;
    private final ModelPart head;
    private final ModelPart wingLIn;
    private final ModelPart wingLOut;
    private final ModelPart wingRIn;
    private final ModelPart wingROut;
    private final ModelPart armL;
    private final ModelPart armR;
    private final ModelPart legL;
    private final ModelPart legR;
    private final ModelPart tailBase;
    private final ModelPart tailTip;

    public ObsidianGargoyleStalkerModel(ModelPart root) {
        super(root);
        this.torso = root.getChild("torso");
        this.head = this.torso.getChild("head");
        this.wingLIn = this.torso.getChild("wing_l_in");
        this.wingLOut = this.wingLIn.getChild("wing_l_out");
        this.wingRIn = this.torso.getChild("wing_r_in");
        this.wingROut = this.wingRIn.getChild("wing_r_out");
        this.armL = this.torso.getChild("arm_l");
        this.armR = this.torso.getChild("arm_r");
        this.legL = this.torso.getChild("leg_l");
        this.legR = this.torso.getChild("leg_r");
        this.tailBase = this.torso.getChild("tail_base");
        this.tailTip = this.tailBase.getChild("tail_tip");
    }

    public static LayerDefinition createBodyLayer() {
        MeshDefinition mesh = new MeshDefinition();
        PartDefinition root = mesh.getRoot();

        PartDefinition torso = root.addOrReplaceChild(
                "torso",
                CubeListBuilder.create()
                        .texOffs(0, 0).addBox(-4.0F, -5.0F, -3.0F, 8.0F, 10.0F, 6.0F, CubeDeformation.NONE)
                        .texOffs(70, 16).addBox(-2.0F, -3.5F, -3.6F, 4.0F, 4.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 11.0F, 0.0F));

        // Horned Gargoyle Head + Snarling Jaw
        PartDefinition head = torso.addOrReplaceChild(
                "head",
                CubeListBuilder.create()
                        .texOffs(28, 0).addBox(-3.0F, -6.0F, -3.0F, 6.0F, 6.0F, 6.0F, CubeDeformation.NONE)
                        .texOffs(16, 30).addBox(-2.0F, -2.0F, -5.0F, 4.0F, 2.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -5.0F, -0.8F));

        head.addOrReplaceChild(
                "horn_l",
                CubeListBuilder.create()
                        .texOffs(0, 30).addBox(-1.0F, -5.0F, -1.0F, 2.0F, 5.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(2.4F, -5.2F, 0.4F, -0.42F, 0.0F, 0.36F));

        head.addOrReplaceChild(
                "horn_r",
                CubeListBuilder.create()
                        .texOffs(8, 30).addBox(-1.0F, -5.0F, -1.0F, 2.0F, 5.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-2.4F, -5.2F, 0.4F, -0.42F, 0.0F, -0.36F));

        // Armored Shoulder Pauldrons & Clawed Arms
        PartDefinition armL = torso.addOrReplaceChild(
                "arm_l",
                CubeListBuilder.create()
                        .texOffs(22, 16).addBox(0.0F, -1.0F, -1.5F, 3.0F, 10.0F, 3.0F, CubeDeformation.NONE)
                        .texOffs(30, 30).addBox(-0.5F, -2.4F, -2.0F, 4.0F, 3.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(4.0F, -3.5F, 0.0F, -0.32F, 0.0F, -0.14F));

        PartDefinition armR = torso.addOrReplaceChild(
                "arm_r",
                CubeListBuilder.create()
                        .texOffs(34, 16).addBox(-3.0F, -1.0F, -1.5F, 3.0F, 10.0F, 3.0F, CubeDeformation.NONE)
                        .texOffs(46, 30).addBox(-3.5F, -2.4F, -2.0F, 4.0F, 3.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-4.0F, -3.5F, 0.0F, -0.32F, 0.0F, 0.14F));

        // Hunched Taloned Legs
        torso.addOrReplaceChild(
                "leg_l",
                CubeListBuilder.create()
                        .texOffs(46, 16).addBox(-1.5F, 0.0F, -1.5F, 3.0F, 9.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(2.2F, 4.8F, 0.4F, 0.25F, 0.0F, 0.0F));

        torso.addOrReplaceChild(
                "leg_r",
                CubeListBuilder.create()
                        .texOffs(58, 16).addBox(-1.5F, 0.0F, -1.5F, 3.0F, 9.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-2.2F, 4.8F, 0.4F, 0.25F, 0.0F, 0.0F));

        // Sweeping 2-Segment Obsidian Gargoyle Bat Wings
        PartDefinition wingLIn = torso.addOrReplaceChild(
                "wing_l_in",
                CubeListBuilder.create()
                        .texOffs(52, 0).addBox(0.0F, -4.0F, -0.5F, 10.0F, 8.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(3.5F, -2.5F, 2.8F, 0.0F, -0.25F, 0.0F));
        wingLIn.addOrReplaceChild(
                "wing_l_out",
                CubeListBuilder.create()
                        .texOffs(96, 0).addBox(0.0F, -3.5F, -0.5F, 10.0F, 7.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(9.8F, -0.2F, 0.0F, 0.0F, -0.18F, 0.0F));

        PartDefinition wingRIn = torso.addOrReplaceChild(
                "wing_r_in",
                CubeListBuilder.create()
                        .texOffs(74, 0).addBox(-10.0F, -4.0F, -0.5F, 10.0F, 8.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-3.5F, -2.5F, 2.8F, 0.0F, 0.25F, 0.0F));
        wingRIn.addOrReplaceChild(
                "wing_r_out",
                CubeListBuilder.create()
                        .texOffs(0, 16).addBox(-10.0F, -3.5F, -0.5F, 10.0F, 7.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-9.8F, -0.2F, 0.0F, 0.0F, 0.18F, 0.0F));

        // 2-Segment Barbed Obsidian Tail
        PartDefinition tailBase = torso.addOrReplaceChild(
                "tail_base",
                CubeListBuilder.create()
                        .texOffs(80, 16).addBox(-1.0F, -1.0F, 0.0F, 2.0F, 2.0F, 7.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, 3.8F, 2.8F, -0.35F, 0.0F, 0.0F));
        tailBase.addOrReplaceChild(
                "tail_tip",
                CubeListBuilder.create()
                        .texOffs(98, 16).addBox(-1.0F, -1.0F, 0.0F, 2.0F, 2.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, 0.0F, 6.8F, 0.28F, 0.0F, 0.0F));

        return LayerDefinition.create(mesh, 128, 128);
    }

    @Override
    public void setupAnim(ObsidianGargoyleStalkerRenderState state) {
        super.setupAnim(state);
        this.resetPose();

        float age = Float.isFinite(state.ageInTicks) ? state.ageInTicks : 0.0F;
        float headYaw = Float.isFinite(state.yRot) ? Math.clamp(state.yRot, -55.0F, 55.0F) * Mth.DEG_TO_RAD : 0.0F;
        float headPitch = Float.isFinite(state.xRot) ? Math.clamp(state.xRot, -35.0F, 35.0F) * Mth.DEG_TO_RAD : 0.0F;

        this.head.yRot = headYaw;
        this.head.xRot = headPitch;

        float hover = Mth.sin(age * 0.22F) * 1.1F;
        this.torso.y += hover;
        this.torso.xRot = state.swooping ? 0.48F : 0.16F;

        float flapSpeed = state.swooping ? 0.50F : 0.28F;
        float flapAmp = state.swooping ? 0.36F : 0.62F;
        float innerY = Mth.sin(age * flapSpeed) * flapAmp;
        float outerY = Mth.sin(age * flapSpeed - 0.75F) * (flapAmp * 0.78F);

        this.wingLIn.yRot = (state.swooping ? -0.62F : -0.24F) + innerY;
        this.wingLOut.yRot = -0.18F + outerY;
        this.wingRIn.yRot = (state.swooping ? 0.62F : 0.24F) - innerY;
        this.wingROut.yRot = 0.18F - outerY;

        float armSwing = state.swooping ? -0.82F : (-0.30F + Mth.sin(age * 0.22F) * 0.14F);
        this.armL.xRot = armSwing;
        this.armR.xRot = armSwing;

        float legTuck = state.swooping ? 0.68F : (0.28F + Mth.cos(age * 0.22F) * 0.12F);
        this.legL.xRot = legTuck;
        this.legR.xRot = legTuck;

        this.tailBase.yRot = Mth.sin(age * 0.20F) * 0.22F;
        this.tailTip.yRot = Mth.sin(age * 0.20F - 0.85F) * 0.30F;
    }
}
