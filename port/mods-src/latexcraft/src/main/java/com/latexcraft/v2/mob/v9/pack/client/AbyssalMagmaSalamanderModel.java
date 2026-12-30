package com.latexcraft.v2.mob.v9.pack.client;

import com.latexcraft.v2.mob.v9.pack.AbyssalMagmaSalamanderEntity;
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
 * Articulated MC 26.4 model for {@code latexcraft:abyssal_magma_salamander} (64x64 strict
 * zero-overlap Box-UV, 14 cubes: basalt torso + magma dorsal crest, broad head w/ frilled volcanic
 * gills, 4 splayed clawed legs, and 3-segment undulating tail w/ fin; zero per-frame allocations).
 */
public final class AbyssalMagmaSalamanderModel extends EntityModel<AbyssalMagmaSalamanderRenderState> {

    public static final ModelLayerLocation LAYER_LOCATION = new ModelLayerLocation(
            Identifier.fromNamespaceAndPath("latexcraft", AbyssalMagmaSalamanderEntity.ENTITY_ID), "main");

    public static final Identifier TEXTURE_LOCATION = Identifier.fromNamespaceAndPath(
            "latexcraft", "textures/entity/v9/" + AbyssalMagmaSalamanderEntity.ENTITY_ID + ".png");

    public static final Identifier EMISSIVE_TEXTURE_LOCATION = Identifier.fromNamespaceAndPath(
            "latexcraft", "textures/entity/v9/" + AbyssalMagmaSalamanderEntity.ENTITY_ID + "_emissive.png");

    private final ModelPart body;
    private final ModelPart head;
    private final ModelPart gillLeft;
    private final ModelPart gillRight;
    private final ModelPart legFL;
    private final ModelPart legFR;
    private final ModelPart legBL;
    private final ModelPart legBR;
    private final ModelPart tail1;
    private final ModelPart tail2;
    private final ModelPart tail3;

    public AbyssalMagmaSalamanderModel(ModelPart root) {
        super(root);
        this.body = root.getChild("body");
        this.head = this.body.getChild("head");
        this.gillLeft = this.head.getChild("gill_left");
        this.gillRight = this.head.getChild("gill_right");
        this.legFL = this.body.getChild("leg_fl");
        this.legFR = this.body.getChild("leg_fr");
        this.legBL = this.body.getChild("leg_bl");
        this.legBR = this.body.getChild("leg_br");
        this.tail1 = this.body.getChild("tail_1");
        this.tail2 = this.tail1.getChild("tail_2");
        this.tail3 = this.tail2.getChild("tail_3");
    }

    public static LayerDefinition createBodyLayer() {
        MeshDefinition mesh = new MeshDefinition();
        PartDefinition root = mesh.getRoot();

        PartDefinition body = root.addOrReplaceChild(
                "body",
                CubeListBuilder.create()
                        .texOffs(0, 0).addBox(-3.0F, -2.0F, -5.0F, 6.0F, 4.0F, 10.0F, CubeDeformation.NONE)
                        .texOffs(32, 0).addBox(-1.0F, -4.0F, -4.0F, 2.0F, 2.0F, 8.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 20.5F, 0.0F));

        PartDefinition head = body.addOrReplaceChild(
                "head",
                CubeListBuilder.create()
                        .texOffs(0, 14).addBox(-3.0F, -1.8F, -5.0F, 6.0F, 3.0F, 5.0F, CubeDeformation.NONE)
                        .texOffs(14, 28).addBox(-2.0F, -1.2F, -7.0F, 4.0F, 2.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -0.4F, -5.0F));

        head.addOrReplaceChild(
                "gill_left",
                CubeListBuilder.create()
                        .texOffs(14, 24).addBox(0.0F, -1.0F, -0.5F, 3.0F, 2.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(2.8F, -0.6F, -1.0F, 0.0F, -0.35F, -0.22F));

        head.addOrReplaceChild(
                "gill_right",
                CubeListBuilder.create()
                        .texOffs(22, 24).addBox(-3.0F, -1.0F, -0.5F, 3.0F, 2.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-2.8F, -0.6F, -1.0F, 0.0F, 0.35F, 0.22F));

        // 4 Splayed salamander legs grounded at Y = 24.0
        body.addOrReplaceChild(
                "leg_fl",
                CubeListBuilder.create()
                        .texOffs(30, 24).addBox(-1.0F, 0.0F, -1.0F, 2.0F, 3.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(3.0F, 0.8F, -3.2F, 0.0F, 0.0F, -0.26F));
        body.addOrReplaceChild(
                "leg_fr",
                CubeListBuilder.create()
                        .texOffs(38, 24).addBox(-1.0F, 0.0F, -1.0F, 2.0F, 3.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-3.0F, 0.8F, -3.2F, 0.0F, 0.0F, 0.26F));
        body.addOrReplaceChild(
                "leg_bl",
                CubeListBuilder.create()
                        .texOffs(46, 24).addBox(-1.0F, 0.0F, -1.0F, 2.0F, 3.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(3.0F, 0.8F, 3.4F, 0.0F, 0.0F, -0.26F));
        body.addOrReplaceChild(
                "leg_br",
                CubeListBuilder.create()
                        .texOffs(54, 24).addBox(-1.0F, 0.0F, -1.0F, 2.0F, 3.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-3.0F, 0.8F, 3.4F, 0.0F, 0.0F, 0.26F));

        // 3-Segment undulating lava-veined tail
        PartDefinition t1 = body.addOrReplaceChild(
                "tail_1",
                CubeListBuilder.create()
                        .texOffs(22, 14).addBox(-2.0F, -1.5F, 0.0F, 4.0F, 3.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.3F, 4.8F));
        PartDefinition t2 = t1.addOrReplaceChild(
                "tail_2",
                CubeListBuilder.create()
                        .texOffs(42, 14).addBox(-1.5F, -1.0F, 0.0F, 3.0F, 2.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.3F, 5.8F));
        t2.addOrReplaceChild(
                "tail_3",
                CubeListBuilder.create()
                        .texOffs(0, 24).addBox(-1.0F, -1.0F, 0.0F, 2.0F, 2.0F, 5.0F, CubeDeformation.NONE)
                        .texOffs(0, 32).addBox(-0.5F, -2.5F, 0.5F, 1.0F, 2.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.0F, 5.8F));

        return LayerDefinition.create(mesh, 64, 64);
    }

    @Override
    public void setupAnim(AbyssalMagmaSalamanderRenderState state) {
        super.setupAnim(state);
        this.resetPose();

        float age = Float.isFinite(state.ageInTicks) ? state.ageInTicks : 0.0F;
        float walkPos = Float.isFinite(state.walkAnimationPos) ? state.walkAnimationPos : 0.0F;
        float walkAmt = Float.isFinite(state.walkAnimationSpeed) ? Math.clamp(state.walkAnimationSpeed, 0.0F, 1.0F) : 0.0F;

        float headYaw = Float.isFinite(state.yRot) ? Math.clamp(state.yRot, -45.0F, 45.0F) * Mth.DEG_TO_RAD : 0.0F;
        float headPitch = Float.isFinite(state.xRot) ? Math.clamp(state.xRot, -25.0F, 25.0F) * Mth.DEG_TO_RAD : 0.0F;
        this.head.yRot = headYaw;
        this.head.xRot = headPitch;

        float stride = Mth.cos(walkPos * 0.9F) * 0.65F * walkAmt;
        this.legFL.xRot = stride;
        this.legBR.xRot = stride;
        this.legFR.xRot = -stride;
        this.legBL.xRot = -stride;

        float swayRate = state.glowSurging ? 0.28F : 0.14F;
        float swayAmp = state.glowSurging ? 0.30F : 0.18F;
        this.tail1.yRot = Mth.sin(age * swayRate + walkPos * 0.7F) * swayAmp;
        this.tail2.yRot = Mth.sin(age * swayRate + walkPos * 0.7F - 0.85F) * (swayAmp * 1.25F);
        this.tail3.yRot = Mth.sin(age * swayRate + walkPos * 0.7F - 1.70F) * (swayAmp * 1.45F);

        float gillPulse = Mth.sin(age * 0.25F) * (state.glowSurging ? 0.25F : 0.12F);
        this.gillLeft.yRot -= gillPulse;
        this.gillRight.yRot += gillPulse;
    }
}
