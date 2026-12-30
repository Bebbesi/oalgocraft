package com.latexcraft.v2.mob.v8.mount.client;

import com.latexcraft.v2.mob.v8.mount.AbyssalMantaMountEntity;
import com.latexcraft.v2.mob.v8.mount.MountPhysicsV8Math;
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
 * Articulated MC 26.4 {@link EntityModel} for {@code latexcraft:abyssal_manta_mount}:
 * 22 non-overlapping cubes on a {@code 128x128} Box UV atlas — wide-span bioluminescent ocean
 * &amp; cliff-gliding manta with golden-velvet rider harness, twin cephalic horns + pearl orbs,
 * 3-segment travelling-wave sweeping wings, pelvic stabilizers, and a 4-segment ribbon whip-tail
 * ending in a glowing abyssal lantern lure. Zero per-frame allocations.
 */
public class AbyssalMantaMountModel extends EntityModel<AbyssalMantaMountRenderState> {
    public static final ModelLayerLocation LAYER_LOCATION = new ModelLayerLocation(
            Identifier.fromNamespaceAndPath("latexcraft", AbyssalMantaMountEntity.ENTITY_ID), "main");

    private final ModelPart bodyCore;
    private final ModelPart cephalicL;
    private final ModelPart cephalicR;
    private final ModelPart wingLInner;
    private final ModelPart wingLOuter;
    private final ModelPart wingLTip;
    private final ModelPart wingRInner;
    private final ModelPart wingROuter;
    private final ModelPart wingRTip;
    private final ModelPart pelvicL;
    private final ModelPart pelvicR;
    private final ModelPart tail1;
    private final ModelPart tail2;
    private final ModelPart tail3;
    private final ModelPart tail4;

    public AbyssalMantaMountModel(ModelPart root) {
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
        this.pelvicL = this.bodyCore.getChild("pelvic_l");
        this.pelvicR = this.bodyCore.getChild("pelvic_r");
        this.tail1 = this.bodyCore.getChild("tail_1");
        this.tail2 = this.tail1.getChild("tail_2");
        this.tail3 = this.tail2.getChild("tail_3");
        this.tail4 = this.tail3.getChild("tail_4");
    }

    public static LayerDefinition createBodyLayer() {
        MeshDefinition mesh = new MeshDefinition();
        PartDefinition root = mesh.getRoot();

        // Sculpted hydrodynamic diamond body core
        PartDefinition bodyCore = root.addOrReplaceChild("body_core",
                CubeListBuilder.create()
                        .texOffs(0, 0).addBox(-6.0F, -2.5F, -8.0F, 12.0F, 5.0F, 16.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 18.0F, 0.0F));

        // Velvet-gold rider saddle cradle + front grip arch
        bodyCore.addOrReplaceChild("rider_harness",
                CubeListBuilder.create()
                        .texOffs(58, 14).addBox(-4.0F, -4.6F, -3.5F, 8.0F, 2.0F, 8.0F, CubeDeformation.NONE),
                PartPose.ZERO);

        bodyCore.addOrReplaceChild("harness_arch",
                CubeListBuilder.create()
                        .texOffs(94, 16).addBox(-4.0F, -6.4F, -4.8F, 8.0F, 3.0F, 2.0F, CubeDeformation.NONE),
                PartPose.ZERO);

        // Glowing abyssal dorsal stabilizer crest behind rider
        bodyCore.addOrReplaceChild("dorsal_crest",
                CubeListBuilder.create()
                        .texOffs(94, 24).addBox(-1.0F, -6.6F, 2.5F, 2.0F, 4.0F, 10.0F, CubeDeformation.NONE),
                PartPose.ZERO);

        // Broad front manta head lobe + twin curved cephalic horns & luminous pearl orbs
        PartDefinition headLobe = bodyCore.addOrReplaceChild("head_lobe",
                CubeListBuilder.create()
                        .texOffs(58, 0).addBox(-5.0F, -2.0F, -7.0F, 10.0F, 4.0F, 7.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.0F, -8.1F));

        PartDefinition cephalicL = headLobe.addOrReplaceChild("cephalic_l",
                CubeListBuilder.create()
                        .texOffs(94, 0).addBox(-1.0F, -1.0F, -6.0F, 2.0F, 2.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-4.2F, 0.2F, -6.2F, 0.0F, 0.18F, 0.0F));
        cephalicL.addOrReplaceChild("cephalic_orb_l",
                CubeListBuilder.create()
                        .texOffs(94, 10).addBox(-1.0F, -1.0F, -2.1F, 2.0F, 2.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.0F, -6.0F));

        PartDefinition cephalicR = headLobe.addOrReplaceChild("cephalic_r",
                CubeListBuilder.create()
                        .texOffs(112, 0).addBox(-1.0F, -1.0F, -6.0F, 2.0F, 2.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(4.2F, 0.2F, -6.2F, 0.0F, -0.18F, 0.0F));
        cephalicR.addOrReplaceChild("cephalic_orb_r",
                CubeListBuilder.create()
                        .texOffs(104, 10).addBox(-1.0F, -1.0F, -2.1F, 2.0F, 2.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.0F, -6.0F));

        // Left 3-segment sweeping bioluminescent manta wing
        PartDefinition wingLInner = bodyCore.addOrReplaceChild("wing_l_inner",
                CubeListBuilder.create()
                        .texOffs(0, 24).addBox(-11.0F, -1.0F, -7.0F, 11.0F, 2.0F, 14.0F, CubeDeformation.NONE),
                PartPose.offset(-6.1F, 0.0F, -0.5F));

        PartDefinition wingLOuter = wingLInner.addOrReplaceChild("wing_l_outer",
                CubeListBuilder.create()
                        .texOffs(52, 26).addBox(-10.0F, -1.0F, -5.0F, 10.0F, 2.0F, 10.0F, CubeDeformation.NONE),
                PartPose.offset(-11.1F, 0.0F, 1.2F));

        wingLOuter.addOrReplaceChild("wing_l_tip",
                CubeListBuilder.create()
                        .texOffs(0, 42).addBox(-7.0F, -0.5F, -3.0F, 7.0F, 1.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offset(-10.1F, 0.0F, 1.8F));

        // Right 3-segment sweeping bioluminescent manta wing
        PartDefinition wingRInner = bodyCore.addOrReplaceChild("wing_r_inner",
                CubeListBuilder.create()
                        .texOffs(0, 52).addBox(0.0F, -1.0F, -7.0F, 11.0F, 2.0F, 14.0F, CubeDeformation.NONE),
                PartPose.offset(6.1F, 0.0F, -0.5F));

        PartDefinition wingROuter = wingRInner.addOrReplaceChild("wing_r_outer",
                CubeListBuilder.create()
                        .texOffs(52, 52).addBox(0.0F, -1.0F, -5.0F, 10.0F, 2.0F, 10.0F, CubeDeformation.NONE),
                PartPose.offset(11.1F, 0.0F, 1.2F));

        wingROuter.addOrReplaceChild("wing_r_tip",
                CubeListBuilder.create()
                        .texOffs(28, 42).addBox(0.0F, -0.5F, -3.0F, 7.0F, 1.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offset(10.1F, 0.0F, 1.8F));

        // Trailing pelvic stabilizers flanking tail root
        bodyCore.addOrReplaceChild("pelvic_l",
                CubeListBuilder.create()
                        .texOffs(56, 42).addBox(-5.0F, -0.5F, 0.0F, 5.0F, 1.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-2.6F, 0.5F, 7.6F, 0.0F, -0.18F, 0.0F));

        bodyCore.addOrReplaceChild("pelvic_r",
                CubeListBuilder.create()
                        .texOffs(80, 42).addBox(0.0F, -0.5F, 0.0F, 5.0F, 1.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(2.6F, 0.5F, 7.6F, 0.0F, 0.18F, 0.0F));

        // 4-segment trailing abyssal ribbon whip-tail + glowing pearl lantern
        PartDefinition tail1 = bodyCore.addOrReplaceChild("tail_1",
                CubeListBuilder.create()
                        .texOffs(0, 72).addBox(-1.5F, -1.0F, 0.0F, 3.0F, 2.0F, 8.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.0F, 8.1F));

        PartDefinition tail2 = tail1.addOrReplaceChild("tail_2",
                CubeListBuilder.create()
                        .texOffs(24, 72).addBox(-1.0F, -1.0F, 0.0F, 2.0F, 2.0F, 9.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.0F, 8.1F));

        PartDefinition tail3 = tail2.addOrReplaceChild("tail_3",
                CubeListBuilder.create()
                        .texOffs(48, 72).addBox(-1.0F, -0.5F, 0.0F, 2.0F, 1.0F, 10.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.0F, 9.1F));

        PartDefinition tail4 = tail3.addOrReplaceChild("tail_4",
                CubeListBuilder.create()
                        .texOffs(74, 72).addBox(-0.5F, -0.5F, 0.0F, 1.0F, 1.0F, 10.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.0F, 10.1F));

        tail4.addOrReplaceChild("tail_lantern",
                CubeListBuilder.create()
                        .texOffs(98, 72).addBox(-1.0F, -1.0F, 0.0F, 2.0F, 2.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.0F, 10.1F));

        return LayerDefinition.create(mesh, 128, 128);
    }

    @Override
    public void setupAnim(AbyssalMantaMountRenderState state) {
        super.setupAnim(state);
        this.resetPose();

        float age = Float.isFinite(state.ageInTicks) ? state.ageInTicks : 0.0F;
        float bank = Float.isFinite(state.bankRoll)
                ? Math.clamp(state.bankRoll, -MountPhysicsV8Math.MAX_BANK_ROLL, MountPhysicsV8Math.MAX_BANK_ROLL)
                : 0.0F;
        float pitch = Float.isFinite(state.pitchTilt)
                ? Math.clamp(state.pitchTilt, -MountPhysicsV8Math.MAX_PITCH_TILT, MountPhysicsV8Math.MAX_PITCH_TILT)
                : 0.0F;

        float rate;
        float ampInner;
        float ampOuter;
        float ampTip;
        float dihedral;
        if (state.gliding) {
            // Wide soaring hang-glide dihedral with subtle aerodynamic wingtip ripples
            rate = state.sprinting ? 0.19F : 0.14F;
            ampInner = 0.09F;
            ampOuter = 0.14F;
            ampTip = 0.22F;
            dihedral = -0.10F;
        } else if (state.inLiquid) {
            // Deep oceanic travelling-wave manta stroke
            rate = state.sprinting ? 0.26F : 0.17F;
            ampInner = 0.34F;
            ampOuter = 0.40F;
            ampTip = 0.46F;
            dihedral = 0.0F;
        } else {
            // Calm shoreline hover ripple
            rate = 0.13F;
            ampInner = 0.16F;
            ampOuter = 0.20F;
            ampTip = 0.24F;
            dihedral = -0.04F;
        }

        float omega = age * rate;

        // Smooth vertical hover bob + banking roll + dive/climb pitch
        this.bodyCore.y += Mth.sin(omega) * (state.gliding ? 0.45F : 0.85F);
        this.bodyCore.zRot += bank;
        this.bodyCore.xRot += pitch + Mth.cos(omega) * 0.04F;

        // Cephalic lure sway
        float hornSway = Mth.sin(omega * 0.72F) * 0.09F;
        this.cephalicL.yRot += hornSway;
        this.cephalicR.yRot -= hornSway;

        // Travelling-wave 3-stage wing undulation (inner -> outer -> tip phase lag)
        float flapInner = dihedral + Mth.sin(omega) * ampInner;
        float flapOuter = Mth.sin(omega - 0.72F) * ampOuter;
        float flapTip = Mth.sin(omega - 1.42F) * ampTip;

        this.wingLInner.zRot += flapInner;
        this.wingLOuter.zRot += flapOuter;
        this.wingLTip.zRot += flapTip;

        this.wingRInner.zRot -= flapInner;
        this.wingROuter.zRot -= flapOuter;
        this.wingRTip.zRot -= flapTip;

        // Pelvic stabilizers gentle feathering
        float pelvicWave = Mth.sin(omega - 0.50F) * 0.12F;
        this.pelvicL.xRot += pelvicWave;
        this.pelvicR.xRot += pelvicWave;

        // 4-segment abyssal ribbon whip-tail undulation
        this.tail1.xRot += Mth.sin(omega - 0.55F) * 0.13F;
        this.tail2.xRot += Mth.sin(omega - 1.15F) * 0.16F;
        this.tail3.xRot += Mth.sin(omega - 1.75F) * 0.19F;
        this.tail4.xRot += Mth.sin(omega - 2.35F) * 0.22F;

        this.tail2.yRot += Mth.cos(omega * 0.65F) * 0.09F - bank * 0.25F;
        this.tail3.yRot += Mth.cos(omega * 0.65F - 0.65F) * 0.13F - bank * 0.30F;
        this.tail4.yRot += Mth.cos(omega * 0.65F - 1.30F) * 0.16F - bank * 0.35F;
    }
}
