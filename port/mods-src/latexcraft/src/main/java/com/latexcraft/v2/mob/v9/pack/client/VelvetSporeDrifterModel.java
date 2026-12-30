package com.latexcraft.v2.mob.v9.pack.client;

import com.latexcraft.v2.mob.v9.pack.VelvetSporeDrifterEntity;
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
 * Articulated MC 26.4 model for {@code latexcraft:velvet_spore_drifter} (64x64 strict zero-overlap
 * Box-UV, 16 cubes: 3-tier pulsing mushroom bell cap, glowing spore lantern core, 4 orbiting spore
 * buds, and 4 articulated 2-segment trailing ribbons; zero per-frame allocations).
 */
public final class VelvetSporeDrifterModel extends EntityModel<VelvetSporeDrifterRenderState> {

    public static final ModelLayerLocation LAYER_LOCATION = new ModelLayerLocation(
            Identifier.fromNamespaceAndPath("latexcraft", VelvetSporeDrifterEntity.ENTITY_ID), "main");

    public static final Identifier TEXTURE_LOCATION = Identifier.fromNamespaceAndPath(
            "latexcraft", "textures/entity/v9/" + VelvetSporeDrifterEntity.ENTITY_ID + ".png");

    public static final Identifier EMISSIVE_TEXTURE_LOCATION = Identifier.fromNamespaceAndPath(
            "latexcraft", "textures/entity/v9/" + VelvetSporeDrifterEntity.ENTITY_ID + "_emissive.png");

    private final ModelPart bell;
    private final ModelPart sporeCore;
    private final ModelPart budRing;
    private final ModelPart tendril1;
    private final ModelPart tendrilTip1;
    private final ModelPart tendril2;
    private final ModelPart tendrilTip2;
    private final ModelPart tendril3;
    private final ModelPart tendrilTip3;
    private final ModelPart tendril4;
    private final ModelPart tendrilTip4;

    public VelvetSporeDrifterModel(ModelPart root) {
        super(root);
        this.bell = root.getChild("bell");
        this.sporeCore = this.bell.getChild("spore_core");
        this.budRing = this.bell.getChild("bud_ring");
        this.tendril1 = this.bell.getChild("tendril_1");
        this.tendrilTip1 = this.tendril1.getChild("tendril_tip_1");
        this.tendril2 = this.bell.getChild("tendril_2");
        this.tendrilTip2 = this.tendril2.getChild("tendril_tip_2");
        this.tendril3 = this.bell.getChild("tendril_3");
        this.tendrilTip3 = this.tendril3.getChild("tendril_tip_3");
        this.tendril4 = this.bell.getChild("tendril_4");
        this.tendrilTip4 = this.tendril4.getChild("tendril_tip_4");
    }

    public static LayerDefinition createBodyLayer() {
        MeshDefinition mesh = new MeshDefinition();
        PartDefinition root = mesh.getRoot();

        // Tiered pulsing velvet mushroom bell
        PartDefinition bell = root.addOrReplaceChild(
                "bell",
                CubeListBuilder.create()
                        .texOffs(0, 0).addBox(-5.0F, -2.0F, -5.0F, 10.0F, 3.0F, 10.0F, CubeDeformation.NONE)
                        .texOffs(0, 13).addBox(-4.0F, -5.0F, -4.0F, 8.0F, 3.0F, 8.0F, CubeDeformation.NONE)
                        .texOffs(32, 13).addBox(-2.0F, -7.0F, -2.0F, 4.0F, 2.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 13.0F, 0.0F));

        bell.addOrReplaceChild(
                "spore_core",
                CubeListBuilder.create()
                        .texOffs(40, 0).addBox(-2.0F, 0.5F, -2.0F, 4.0F, 4.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.5F, 0.0F));

        // 4 Orbiting bioluminescent spore buds
        PartDefinition budRing = bell.addOrReplaceChild(
                "bud_ring",
                CubeListBuilder.create()
                        .texOffs(32, 24).addBox(5.5F, -1.5F, -1.0F, 2.0F, 2.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(40, 24).addBox(-7.5F, -1.5F, -1.0F, 2.0F, 2.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(48, 24).addBox(-1.0F, -1.5F, 5.5F, 2.0F, 2.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(56, 24).addBox(-1.0F, -1.5F, -7.5F, 2.0F, 2.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -1.0F, 0.0F));

        // 4 Articulated 2-segment trailing spore ribbons
        PartDefinition t1 = bell.addOrReplaceChild(
                "tendril_1",
                CubeListBuilder.create()
                        .texOffs(0, 24).addBox(-0.5F, 0.0F, -0.5F, 1.0F, 8.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offset(2.6F, 1.0F, 2.6F));
        t1.addOrReplaceChild(
                "tendril_tip_1",
                CubeListBuilder.create()
                        .texOffs(16, 24).addBox(-0.5F, 0.0F, -0.5F, 1.0F, 6.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 7.8F, 0.0F));

        PartDefinition t2 = bell.addOrReplaceChild(
                "tendril_2",
                CubeListBuilder.create()
                        .texOffs(4, 24).addBox(-0.5F, 0.0F, -0.5F, 1.0F, 8.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offset(-2.6F, 1.0F, 2.6F));
        t2.addOrReplaceChild(
                "tendril_tip_2",
                CubeListBuilder.create()
                        .texOffs(20, 24).addBox(-0.5F, 0.0F, -0.5F, 1.0F, 6.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 7.8F, 0.0F));

        PartDefinition t3 = bell.addOrReplaceChild(
                "tendril_3",
                CubeListBuilder.create()
                        .texOffs(8, 24).addBox(-0.5F, 0.0F, -0.5F, 1.0F, 8.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offset(2.6F, 1.0F, -2.6F));
        t3.addOrReplaceChild(
                "tendril_tip_3",
                CubeListBuilder.create()
                        .texOffs(24, 24).addBox(-0.5F, 0.0F, -0.5F, 1.0F, 6.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 7.8F, 0.0F));

        PartDefinition t4 = bell.addOrReplaceChild(
                "tendril_4",
                CubeListBuilder.create()
                        .texOffs(12, 24).addBox(-0.5F, 0.0F, -0.5F, 1.0F, 8.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offset(-2.6F, 1.0F, -2.6F));
        t4.addOrReplaceChild(
                "tendril_tip_4",
                CubeListBuilder.create()
                        .texOffs(28, 24).addBox(-0.5F, 0.0F, -0.5F, 1.0F, 6.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 7.8F, 0.0F));

        return LayerDefinition.create(mesh, 64, 64);
    }

    @Override
    public void setupAnim(VelvetSporeDrifterRenderState state) {
        super.setupAnim(state);
        this.resetPose();

        float age = Float.isFinite(state.ageInTicks) ? state.ageInTicks : 0.0F;
        float bob = Mth.sin(age * 0.14F) * 1.4F;
        this.bell.y += bob;
        this.bell.xRot = Mth.sin(age * 0.09F) * 0.10F;
        this.bell.zRot = Mth.cos(age * 0.08F) * 0.10F;

        float orbitSpeed = state.bloomGlowing ? 0.11F : 0.055F;
        this.budRing.yRot = age * orbitSpeed;
        this.budRing.y += Mth.cos(age * 0.16F) * 0.65F;
        this.sporeCore.yRot = -age * 0.04F;

        float w1 = Mth.sin(age * 0.16F) * 0.24F;
        float w2 = Mth.sin(age * 0.16F + 1.57F) * 0.24F;
        this.tendril1.xRot = w1;
        this.tendril1.zRot = -w2 * 0.7F;
        this.tendrilTip1.xRot = Mth.sin(age * 0.16F - 0.9F) * 0.34F;

        this.tendril2.xRot = -w1;
        this.tendril2.zRot = w2 * 0.7F;
        this.tendrilTip2.xRot = Mth.sin(age * 0.16F + 0.7F) * 0.34F;

        this.tendril3.xRot = w2;
        this.tendril3.zRot = w1 * 0.7F;
        this.tendrilTip3.xRot = Mth.sin(age * 0.16F + 2.1F) * 0.34F;

        this.tendril4.xRot = -w2;
        this.tendril4.zRot = -w1 * 0.7F;
        this.tendrilTip4.xRot = Mth.sin(age * 0.16F + 3.4F) * 0.34F;
    }
}
