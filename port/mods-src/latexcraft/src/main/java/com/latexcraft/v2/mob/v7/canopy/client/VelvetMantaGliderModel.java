package com.latexcraft.v2.mob.v7.canopy.client;

import com.latexcraft.v2.mob.v7.canopy.VelvetMantaGliderEntity;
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
 * MC 26.4 ethereal wide-winged sky manta {@link EntityModel} for
 * {@code latexcraft:velvet_manta_glider} (128x128 non-overlapping Box UV, 17 cubes,
 * phase-lagged 3-segment sweeping wings + 3-segment ribbon tail, zero per-frame allocations).
 */
public class VelvetMantaGliderModel extends EntityModel<VelvetMantaGliderRenderState> {
    public static final ModelLayerLocation LAYER_LOCATION = new ModelLayerLocation(
            Identifier.fromNamespaceAndPath("latexcraft", VelvetMantaGliderEntity.ENTITY_ID), "main");

    private final ModelPart bodyCore;
    private final ModelPart wingLInner;
    private final ModelPart wingLOuter;
    private final ModelPart wingLTip;
    private final ModelPart wingRInner;
    private final ModelPart wingROuter;
    private final ModelPart wingRTip;
    private final ModelPart tail1;
    private final ModelPart tail2;
    private final ModelPart tail3;
    private final ModelPart cephalicL;
    private final ModelPart cephalicR;

    public VelvetMantaGliderModel(ModelPart root) {
        super(root);
        this.bodyCore = root.getChild("body_core");
        ModelPart headLobe = this.bodyCore.getChild("head_lobe");
        this.cephalicL = headLobe.getChild("cephalic_l");
        this.cephalicR = headLobe.getChild("cephalic_r");
        this.wingLInner = this.bodyCore.getChild("wing_l_inner");
        this.wingLOuter = this.wingLInner.getChild("wing_l_outer");
        this.wingLTip = this.wingLOuter.getChild("wing_l_tip");
        this.wingRInner = this.bodyCore.getChild("wing_r_inner");
        this.wingROuter = this.wingRInner.getChild("wing_r_outer");
        this.wingRTip = this.wingROuter.getChild("wing_r_tip");
        this.tail1 = this.bodyCore.getChild("tail_1");
        this.tail2 = this.tail1.getChild("tail_2");
        this.tail3 = this.tail2.getChild("tail_3");
    }

    public static LayerDefinition createBodyLayer() {
        MeshDefinition mesh = new MeshDefinition();
        PartDefinition root = mesh.getRoot();

        // Streamlined diamond velvet manta body centered in mid-air
        PartDefinition bodyCore = root.addOrReplaceChild("body_core",
                CubeListBuilder.create()
                        .texOffs(0, 0).addBox(-5.0F, -2.0F, -7.0F, 10.0F, 4.0F, 14.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 18.0F, 0.0F));

        // Broad front manta head lobe + twin curved cephalic fins
        PartDefinition headLobe = bodyCore.addOrReplaceChild("head_lobe",
                CubeListBuilder.create()
                        .texOffs(48, 0).addBox(-4.0F, -1.5F, -6.0F, 8.0F, 3.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.0F, -7.1F));

        headLobe.addOrReplaceChild("cephalic_l",
                CubeListBuilder.create()
                        .texOffs(76, 0).addBox(-1.0F, -1.0F, -5.0F, 2.0F, 2.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-3.6F, 0.2F, -5.2F, 0.0F, 0.16F, 0.0F));

        headLobe.addOrReplaceChild("cephalic_r",
                CubeListBuilder.create()
                        .texOffs(90, 0).addBox(-1.0F, -1.0F, -5.0F, 2.0F, 2.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(3.6F, 0.2F, -5.2F, 0.0F, -0.16F, 0.0F));

        // Graceful glowing twilight dorsal ridge crest
        bodyCore.addOrReplaceChild("dorsal_crest",
                CubeListBuilder.create()
                        .texOffs(104, 0).addBox(-1.0F, -3.0F, -5.0F, 2.0F, 3.0F, 10.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -2.1F, 0.5F));

        // Left 3-segment sweeping manta wing (inner -> outer -> swept tip)
        PartDefinition wingLInner = bodyCore.addOrReplaceChild("wing_l_inner",
                CubeListBuilder.create()
                        .texOffs(0, 20).addBox(-9.0F, -1.0F, -6.0F, 9.0F, 2.0F, 12.0F, CubeDeformation.NONE),
                PartPose.offset(-5.1F, 0.0F, -0.5F));

        PartDefinition wingLOuter = wingLInner.addOrReplaceChild("wing_l_outer",
                CubeListBuilder.create()
                        .texOffs(42, 20).addBox(-8.0F, -0.5F, -4.5F, 8.0F, 1.0F, 9.0F, CubeDeformation.NONE),
                PartPose.offset(-9.1F, 0.0F, 1.0F));

        wingLOuter.addOrReplaceChild("wing_l_tip",
                CubeListBuilder.create()
                        .texOffs(76, 20).addBox(-6.0F, -0.5F, -2.5F, 6.0F, 1.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offset(-8.1F, 0.0F, 1.5F));

        // Right 3-segment sweeping manta wing (inner -> outer -> swept tip)
        PartDefinition wingRInner = bodyCore.addOrReplaceChild("wing_r_inner",
                CubeListBuilder.create()
                        .texOffs(0, 38).addBox(0.0F, -1.0F, -6.0F, 9.0F, 2.0F, 12.0F, CubeDeformation.NONE),
                PartPose.offset(5.1F, 0.0F, -0.5F));

        PartDefinition wingROuter = wingRInner.addOrReplaceChild("wing_r_outer",
                CubeListBuilder.create()
                        .texOffs(42, 38).addBox(0.0F, -0.5F, -4.5F, 8.0F, 1.0F, 9.0F, CubeDeformation.NONE),
                PartPose.offset(9.1F, 0.0F, 1.0F));

        wingROuter.addOrReplaceChild("wing_r_tip",
                CubeListBuilder.create()
                        .texOffs(76, 38).addBox(0.0F, -0.5F, -2.5F, 6.0F, 1.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offset(8.1F, 0.0F, 1.5F));

        // Trailing pelvic fins flanking tail base
        bodyCore.addOrReplaceChild("fin_l",
                CubeListBuilder.create()
                        .texOffs(72, 56).addBox(-4.0F, -0.5F, 0.0F, 4.0F, 1.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-2.2F, 0.4F, 6.6F, 0.0F, -0.18F, 0.0F));

        bodyCore.addOrReplaceChild("fin_r",
                CubeListBuilder.create()
                        .texOffs(92, 56).addBox(0.0F, -0.5F, 0.0F, 4.0F, 1.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(2.2F, 0.4F, 6.6F, 0.0F, 0.18F, 0.0F));

        // 3-segment trailing twilight ribbon tail + glowing pearl lure tip
        PartDefinition tail1 = bodyCore.addOrReplaceChild("tail_1",
                CubeListBuilder.create()
                        .texOffs(0, 56).addBox(-1.5F, -1.0F, 0.0F, 3.0F, 2.0F, 8.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.0F, 7.1F));

        PartDefinition tail2 = tail1.addOrReplaceChild("tail_2",
                CubeListBuilder.create()
                        .texOffs(24, 56).addBox(-1.0F, -0.5F, 0.0F, 2.0F, 1.0F, 9.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.0F, 8.1F));

        PartDefinition tail3 = tail2.addOrReplaceChild("tail_3",
                CubeListBuilder.create()
                        .texOffs(48, 56).addBox(-0.5F, -0.5F, 0.0F, 1.0F, 1.0F, 10.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.0F, 9.1F));

        tail3.addOrReplaceChild("lantern_lure",
                CubeListBuilder.create()
                        .texOffs(112, 56).addBox(-1.0F, -1.0F, 0.0F, 2.0F, 2.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.0F, 10.1F));

        return LayerDefinition.create(mesh, 128, 128);
    }

    @Override
    public void setupAnim(VelvetMantaGliderRenderState state) {
        super.setupAnim(state);
        this.resetPose();

        float age = Float.isFinite(state.ageInTicks) ? state.ageInTicks : 0.0F;
        float bank = Float.isFinite(state.bankRoll) ? Math.clamp(state.bankRoll, -0.65F, 0.65F) : 0.0F;
        float speedMult = state.panicGliding ? 1.85F : 1.0F;
        float omega = age * 0.16F * speedMult;

        // Graceful soaring bob & aerodynamic turn bank
        this.bodyCore.y += Mth.sin(omega) * 1.15F;
        this.bodyCore.zRot += bank;
        this.bodyCore.xRot += Mth.cos(omega) * 0.06F;

        // Cephalic horn sway
        float hornSway = Mth.sin(omega * 0.75F) * 0.08F;
        this.cephalicL.yRot += hornSway;
        this.cephalicR.yRot -= hornSway;

        // Travelling-wave manta wing flap (inner -> outer -> tip phase lag!)
        float flapInner = Mth.sin(omega) * 0.34F;
        float flapOuter = Mth.sin(omega - 0.75F) * 0.38F;
        float flapTip = Mth.sin(omega - 1.45F) * 0.42F;

        this.wingLInner.zRot += flapInner;
        this.wingLOuter.zRot += flapOuter;
        this.wingLTip.zRot += flapTip;

        this.wingRInner.zRot -= flapInner;
        this.wingROuter.zRot -= flapOuter;
        this.wingRTip.zRot -= flapTip;

        // Ribbon whip tail undulation
        this.tail1.xRot += Mth.sin(omega - 0.60F) * 0.14F;
        this.tail2.xRot += Mth.sin(omega - 1.25F) * 0.18F;
        this.tail3.xRot += Mth.sin(omega - 1.90F) * 0.22F;
        this.tail2.yRot += Mth.cos(omega * 0.65F) * 0.10F;
        this.tail3.yRot += Mth.cos(omega * 0.65F - 0.7F) * 0.14F;
    }
}
