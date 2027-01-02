package com.latexcraft.v3.mob.aqua.predators.client;

import com.latexcraft.v3.mob.aqua.predators.BiolumLatexSharkEntity;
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
 * MC 26.4 articulated hydrodynamic {@link EntityModel} for
 * {@code latexcraft:v3_biolum_latex_shark} (128x128 non-overlapping Box UV, zero per-frame allocs).
 *
 * <p>Sculpts a sleek glossy black-rubber fusiform shark with tapered predatory snout, recessed
 * serrated jaw, tall swept-back dorsal fin, rear dorsal finlet, wide swept hydrofoil pectoral
 * fins, stabilizer pelvics, 2-segment muscular peduncle tail, and asymmetrical heterocercal shark
 * caudal lobes.
 */
public class BiolumLatexSharkModel extends EntityModel<BiolumLatexSharkRenderState> {

    public static final ModelLayerLocation LAYER_LOCATION = new ModelLayerLocation(
            Identifier.fromNamespaceAndPath("latexcraft", BiolumLatexSharkEntity.ENTITY_ID), "main");

    private final ModelPart bodyRoot;
    private final ModelPart torso;
    private final ModelPart head;
    private final ModelPart lowerJaw;
    private final ModelPart dorsalFinMain;
    private final ModelPart dorsalFinRear;
    private final ModelPart pectoralLeft;
    private final ModelPart pectoralRight;
    private final ModelPart pelvicLeft;
    private final ModelPart pelvicRight;
    private final ModelPart tail1;
    private final ModelPart tail2;
    private final ModelPart caudalFin;

    public BiolumLatexSharkModel(ModelPart root) {
        super(root);
        this.bodyRoot = root.getChild("body_root");
        this.torso = this.bodyRoot.getChild("torso");
        this.head = this.torso.getChild("head");
        this.lowerJaw = this.head.getChild("lower_jaw");
        this.dorsalFinMain = this.torso.getChild("dorsal_fin_main");
        this.dorsalFinRear = this.torso.getChild("dorsal_fin_rear");
        this.pectoralLeft = this.torso.getChild("pectoral_left");
        this.pectoralRight = this.torso.getChild("pectoral_right");
        this.pelvicLeft = this.torso.getChild("pelvic_left");
        this.pelvicRight = this.torso.getChild("pelvic_right");
        this.tail1 = this.torso.getChild("tail_1");
        this.tail2 = this.tail1.getChild("tail_2");
        this.caudalFin = this.tail2.getChild("caudal_fin");
    }

    public static LayerDefinition createBodyLayer() {
        MeshDefinition mesh = new MeshDefinition();
        PartDefinition root = mesh.getRoot();

        PartDefinition bodyRoot = root.addOrReplaceChild(
                "body_root",
                CubeListBuilder.create(),
                PartPose.offset(0.0F, 16.5F, -2.0F));

        // Sleek fusiform glossy black-rubber trunk + sculpted dorsal hydrodynamic ridge
        PartDefinition torso = bodyRoot.addOrReplaceChild(
                "torso",
                CubeListBuilder.create()
                        .texOffs(0, 0).addBox(-5.0F, -4.0F, -7.0F, 10.0F, 8.0F, 14.0F, CubeDeformation.NONE)
                        .texOffs(50, 0).addBox(-3.0F, -5.8F, -5.5F, 6.0F, 2.0F, 12.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.0F, 0.0F));

        // Predatory shark cranium + tapered hydrodynamic snout + gleaming upper teeth
        PartDefinition head = torso.addOrReplaceChild(
                "head",
                CubeListBuilder.create()
                        .texOffs(0, 24).addBox(-4.5F, -3.4F, -9.0F, 9.0F, 6.0F, 9.0F, CubeDeformation.NONE)
                        .texOffs(38, 24).addBox(-3.0F, -2.4F, -15.1F, 6.0F, 4.0F, 6.0F, CubeDeformation.NONE)
                        .texOffs(88, 0).addBox(-3.0F, 1.7F, -11.6F, 6.0F, 2.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -0.2F, -7.15F));

        // Recessed predatory lower shark jaw + serrated lower teeth
        head.addOrReplaceChild(
                "lower_jaw",
                CubeListBuilder.create()
                        .texOffs(64, 24).addBox(-3.5F, 0.0F, -7.0F, 7.0F, 2.0F, 7.0F, CubeDeformation.NONE)
                        .texOffs(104, 0).addBox(-2.5F, -2.0F, -6.5F, 5.0F, 2.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, 2.0F, -3.8F, 0.14F, 0.0F, 0.0F));

        // Iconic tall swept-back shark dorsal fin with neon-cyan edge stripe
        torso.addOrReplaceChild(
                "dorsal_fin_main",
                CubeListBuilder.create()
                        .texOffs(94, 16).addBox(-1.0F, -9.0F, -3.0F, 2.0F, 9.0F, 7.0F, CubeDeformation.NONE)
                        .texOffs(114, 16).addBox(-0.5F, -13.6F, 0.2F, 1.0F, 5.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, -5.6F, -0.8F, -0.34F, 0.0F, 0.0F));

        torso.addOrReplaceChild(
                "dorsal_fin_rear",
                CubeListBuilder.create()
                        .texOffs(114, 26).addBox(-0.5F, -4.0F, -2.0F, 1.0F, 4.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, -4.1F, 5.6F, -0.40F, 0.0F, 0.0F));

        // Long swept hydrofoil pectoral shark wings
        torso.addOrReplaceChild(
                "pectoral_left",
                CubeListBuilder.create()
                        .texOffs(0, 42).addBox(0.0F, -0.5F, -3.0F, 11.0F, 1.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(5.15F, 1.8F, -2.2F, 0.06F, -0.42F, 0.22F));

        torso.addOrReplaceChild(
                "pectoral_right",
                CubeListBuilder.create()
                        .texOffs(36, 42).addBox(-11.0F, -0.5F, -3.0F, 11.0F, 1.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-5.15F, 1.8F, -2.2F, 0.06F, 0.42F, -0.22F));

        // Rear stabilizer pelvic fins
        torso.addOrReplaceChild(
                "pelvic_left",
                CubeListBuilder.create()
                        .texOffs(72, 42).addBox(0.0F, -0.5F, -2.0F, 5.0F, 1.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(4.65F, 2.5F, 4.6F, 0.05F, -0.48F, 0.24F));

        torso.addOrReplaceChild(
                "pelvic_right",
                CubeListBuilder.create()
                        .texOffs(92, 42).addBox(-5.0F, -0.5F, -2.0F, 5.0F, 1.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-4.65F, 2.5F, 4.6F, 0.05F, 0.48F, -0.24F));

        // Articulated 2-segment muscular propulsion tail + heterocercal caudal fin
        PartDefinition tail1 = torso.addOrReplaceChild(
                "tail_1",
                CubeListBuilder.create()
                        .texOffs(0, 52).addBox(-3.5F, -3.0F, 0.0F, 7.0F, 6.0F, 9.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -0.1F, 7.15F));

        PartDefinition tail2 = tail1.addOrReplaceChild(
                "tail_2",
                CubeListBuilder.create()
                        .texOffs(34, 52).addBox(-2.0F, -2.0F, 0.0F, 4.0F, 4.0F, 8.0F, CubeDeformation.NONE)
                        .texOffs(60, 52).addBox(-3.0F, -0.5F, 1.0F, 6.0F, 1.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.0F, 9.15F));

        tail2.addOrReplaceChild(
                "caudal_fin",
                CubeListBuilder.create()
                        .texOffs(86, 52).addBox(-1.0F, -10.5F, 0.0F, 2.0F, 11.0F, 5.0F, CubeDeformation.NONE)
                        .texOffs(102, 52).addBox(-1.0F, 0.6F, 0.5F, 2.0F, 7.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, 0.0F, 8.15F, -0.22F, 0.0F, 0.0F));

        return LayerDefinition.create(mesh, 128, 128);
    }

    @Override
    public void setupAnim(BiolumLatexSharkRenderState state) {
        super.setupAnim(state);
        this.resetPose();

        float age = Float.isFinite(state.ageInTicks) ? state.ageInTicks : 0.0F;
        float speed = Float.isFinite(state.swimSpeed) ? Math.clamp(state.swimSpeed, 0.0F, 2.0F) : 0.0F;
        float pitch = Float.isFinite(state.verticalPitch) ? Math.clamp(state.verticalPitch, -0.55F, 0.55F) : 0.0F;
        float bank = Float.isFinite(state.bankRoll) ? Math.clamp(state.bankRoll, -0.55F, 0.55F) : 0.0F;
        float charge = Float.isFinite(state.stripeCharge) ? Math.clamp(state.stripeCharge, 0.0F, 1.0F) : 0.2F;
        float bite = Float.isFinite(state.biteProgress) ? Math.clamp(state.biteProgress, 0.0F, 1.0F) : 0.0F;

        float thrustRate = (state.darting ? 0.44F : (state.inLiquid ? 0.25F : 0.16F)) + speed * 0.15F;
        float phase = age * thrustRate;
        float tailAmp = (state.darting ? 0.34F : 0.18F) + speed * 0.12F;

        // Hydrodynamic body pitch, glide bob, and turn bank roll
        this.bodyRoot.xRot += pitch;
        this.bodyRoot.y += Mth.sin(age * 0.11F) * (state.inLiquid ? 0.42F : 0.12F);
        this.bodyRoot.zRot += bank + Mth.sin(phase) * 0.07F;
        this.torso.yRot += Mth.sin(phase) * tailAmp * 0.24F;

        // Counter-stabilized predatory head tracking
        this.head.yRot -= Mth.sin(phase) * tailAmp * 0.18F;

        // Sweeping 3-joint shark caudal propulsion wave
        this.tail1.yRot += Mth.sin(phase - 0.72F) * tailAmp * 0.92F;
        this.tail2.yRot += Mth.sin(phase - 1.48F) * tailAmp * 1.38F;
        this.caudalFin.yRot += Mth.sin(phase - 2.20F) * tailAmp * 1.75F;

        // Hydrofoil pectoral & pelvic wing trim during darting strikes
        float wingTrim = (state.darting ? -0.18F : 0.0F) + Mth.sin(phase * 0.5F) * 0.08F;
        this.pectoralLeft.zRot += wingTrim + bank * 0.25F;
        this.pectoralRight.zRot -= wingTrim - bank * 0.25F;
        this.pelvicLeft.zRot += wingTrim * 0.6F;
        this.pelvicRight.zRot -= wingTrim * 0.6F;

        // Dorsal fin micro-flex under high-speed thrust
        this.dorsalFinMain.zRot -= Mth.sin(phase) * 0.05F;
        this.dorsalFinRear.zRot -= Mth.sin(phase - 0.45F) * 0.06F;

        // Predatory shark bite snap + darting jaw gape
        float idleBreath = 0.05F * Mth.sin(age * 0.14F) + (state.darting ? 0.26F : charge * 0.10F);
        float snapAngle = 0.0F;
        if (bite > 0.001F) {
            snapAngle = bite < 0.42F
                    ? (bite / 0.42F) * 0.68F
                    : (1.0F - (bite - 0.42F) / 0.58F) * 0.68F - 0.14F;
        }
        this.lowerJaw.xRot += Math.clamp(idleBreath + snapAngle, -0.16F, 0.85F);
    }
}
