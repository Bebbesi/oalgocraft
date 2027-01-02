package com.latexcraft.v3.mob.aqua.benthic.client;

import com.latexcraft.v3.mob.aqua.benthic.ThermalVentPupEntity;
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
 * Articulated MC 26.4 {@link EntityModel} for {@code latexcraft:v3_thermal_vent_pup}
 * (128x128 strict non-overlapping Box-UV, 22 cubes, 0 per-frame allocations).
 *
 * <p>Armored volcanic-basalt crustacean-amphibian pup crowned with 3 sculpted glowing amber
 * hydrothermal chimney vents, expressive broad head with luminous gill frills, 4 splayed webbed
 * paddle-claw legs grounded at {@code Y = 24.0}, and a 3-segment undulating finned swimming tail.
 */
public final class ThermalVentPupModel extends EntityModel<ThermalVentPupRenderState> {

    public static final ModelLayerLocation LAYER_LOCATION = new ModelLayerLocation(
            Identifier.fromNamespaceAndPath("latexcraft", ThermalVentPupEntity.ENTITY_ID), "main");

    public static final Identifier TEXTURE_LOCATION = Identifier.fromNamespaceAndPath(
            "latexcraft", "textures/entity/v3/" + ThermalVentPupEntity.ENTITY_ID + ".png");

    public static final Identifier EMISSIVE_TEXTURE_LOCATION = Identifier.fromNamespaceAndPath(
            "latexcraft", "textures/entity/v3/" + ThermalVentPupEntity.ENTITY_ID + "_emissive.png");

    private final ModelPart body;
    private final ModelPart ventFront;
    private final ModelPart ventMid;
    private final ModelPart ventRear;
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

    public ThermalVentPupModel(ModelPart root) {
        super(root);
        this.body = root.getChild("body");
        this.ventFront = this.body.getChild("vent_front");
        this.ventMid = this.body.getChild("vent_mid");
        this.ventRear = this.body.getChild("vent_rear");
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

        // Armored basalt-vulcanite torso grounded cleanly at Y = 24.0 via splayed webbed feet
        PartDefinition body = root.addOrReplaceChild(
                "body",
                CubeListBuilder.create()
                        .texOffs(0, 0).addBox(-4.0F, -2.5F, -5.0F, 8.0F, 5.0F, 10.0F, CubeDeformation.NONE)
                        .texOffs(38, 0).addBox(-4.5F, -3.2F, -3.5F, 9.0F, 2.0F, 7.0F, CubeDeformation.NONE)
                        .texOffs(72, 0).addBox(-3.0F, 2.5F, -4.0F, 6.0F, 1.0F, 8.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 19.6F, 0.0F));

        // 3 Sculpted glowing amber dorsal hydrothermal chimney vents
        body.addOrReplaceChild(
                "vent_front",
                CubeListBuilder.create()
                        .texOffs(102, 0).addBox(-1.5F, -3.0F, -1.5F, 3.0F, 3.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, -3.2F, -2.2F, 0.14F, 0.0F, 0.0F));

        body.addOrReplaceChild(
                "vent_mid",
                CubeListBuilder.create()
                        .texOffs(0, 18).addBox(-2.0F, -4.0F, -2.0F, 4.0F, 4.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -3.2F, 0.8F));

        body.addOrReplaceChild(
                "vent_rear",
                CubeListBuilder.create()
                        .texOffs(18, 18).addBox(-1.5F, -3.0F, -1.5F, 3.0F, 3.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, -3.2F, 3.8F, -0.16F, 0.0F, 0.0F));

        // Expressive broad amphibious-crustacean head + snout + glowing amber gill frills
        PartDefinition head = body.addOrReplaceChild(
                "head",
                CubeListBuilder.create()
                        .texOffs(32, 18).addBox(-3.5F, -2.5F, -5.0F, 7.0F, 5.0F, 5.0F, CubeDeformation.NONE)
                        .texOffs(58, 18).addBox(-2.5F, -1.0F, -7.0F, 5.0F, 3.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -0.3F, -5.0F));

        head.addOrReplaceChild(
                "gill_left",
                CubeListBuilder.create()
                        .texOffs(74, 18).addBox(0.0F, -1.5F, -1.0F, 3.0F, 3.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(3.5F, -0.5F, -1.5F, 0.0F, -0.32F, -0.16F));

        head.addOrReplaceChild(
                "gill_right",
                CubeListBuilder.create()
                        .texOffs(86, 18).addBox(-3.0F, -1.5F, -1.0F, 3.0F, 3.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-3.5F, -0.5F, -1.5F, 0.0F, 0.32F, 0.16F));

        // 4 Splayed webbed paddle-claw legs reaching Y = 24.0 cleanly
        body.addOrReplaceChild(
                "leg_fl",
                CubeListBuilder.create()
                        .texOffs(0, 30).addBox(-1.0F, 0.0F, -1.0F, 2.0F, 3.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(10, 30).addBox(-1.5F, 2.6F, -2.0F, 3.0F, 1.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(3.8F, 1.0F, -3.4F, 0.0F, 0.0F, -0.22F));

        body.addOrReplaceChild(
                "leg_fr",
                CubeListBuilder.create()
                        .texOffs(24, 30).addBox(-1.0F, 0.0F, -1.0F, 2.0F, 3.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(34, 30).addBox(-1.5F, 2.6F, -2.0F, 3.0F, 1.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-3.8F, 1.0F, -3.4F, 0.0F, 0.0F, 0.22F));

        body.addOrReplaceChild(
                "leg_bl",
                CubeListBuilder.create()
                        .texOffs(48, 30).addBox(-1.0F, 0.0F, -1.0F, 2.0F, 3.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(58, 30).addBox(-1.5F, 2.6F, -2.0F, 3.0F, 1.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(3.8F, 1.0F, 3.2F, 0.0F, 0.0F, -0.22F));

        body.addOrReplaceChild(
                "leg_br",
                CubeListBuilder.create()
                        .texOffs(72, 30).addBox(-1.0F, 0.0F, -1.0F, 2.0F, 3.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(82, 30).addBox(-1.5F, 2.6F, -2.0F, 3.0F, 1.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-3.8F, 1.0F, 3.2F, 0.0F, 0.0F, 0.22F));

        // 3-Segment articulated swimming tail + luminous amber paddle fin
        PartDefinition t1 = body.addOrReplaceChild(
                "tail_1",
                CubeListBuilder.create()
                        .texOffs(0, 38).addBox(-2.5F, -1.5F, 0.0F, 5.0F, 3.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.2F, 5.0F));

        PartDefinition t2 = t1.addOrReplaceChild(
                "tail_2",
                CubeListBuilder.create()
                        .texOffs(22, 38).addBox(-1.5F, -1.0F, 0.0F, 3.0F, 2.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.2F, 5.0F));

        t2.addOrReplaceChild(
                "tail_3",
                CubeListBuilder.create()
                        .texOffs(40, 38).addBox(-1.0F, -1.0F, 0.0F, 2.0F, 2.0F, 4.0F, CubeDeformation.NONE)
                        .texOffs(54, 38).addBox(-0.5F, -2.5F, 0.0F, 1.0F, 4.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.0F, 5.0F));

        return LayerDefinition.create(mesh, 128, 128);
    }

    @Override
    public void setupAnim(ThermalVentPupRenderState state) {
        super.setupAnim(state);
        this.resetPose();

        float age = Float.isFinite(state.ageInTicks) ? state.ageInTicks : 0.0F;
        float walkPos = Float.isFinite(state.walkAnimationPos) ? state.walkAnimationPos : 0.0F;
        float walkAmt = Float.isFinite(state.walkAnimationSpeed)
                ? Math.clamp(state.walkAnimationSpeed, 0.0F, 1.0F) : 0.0F;
        float headYaw = Float.isFinite(state.yRot) ? Math.clamp(state.yRot, -45.0F, 45.0F) * Mth.DEG_TO_RAD : 0.0F;
        float headPitch = Float.isFinite(state.xRot) ? Math.clamp(state.xRot, -25.0F, 25.0F) * Mth.DEG_TO_RAD : 0.0F;
        float pressure = Float.isFinite(state.ventPressure) ? Math.clamp(state.ventPressure, 0.0F, 1.0F) : 0.25F;
        float puff = Float.isFinite(state.ventPuffProgress) ? Math.clamp(state.ventPuffProgress, 0.0F, 1.0F) : 0.0F;

        float puffPulse = puff > 0.001F ? Mth.sin(puff * Mth.PI) : 0.0F;

        // Playful curious head tilt & gill breathing
        this.head.yRot = headYaw;
        this.head.xRot = headPitch + Mth.sin(age * 0.14F) * 0.05F;
        float gillWave = Mth.sin(age * 0.24F) * (0.12F + pressure * 0.14F) + puffPulse * 0.22F;
        this.gillLeft.yRot -= gillWave;
        this.gillRight.yRot += gillWave;

        // Hydrothermal chimney vents pulse slightly upward during pressure release
        float ventLift = (Mth.sin(age * 0.22F) * 0.18F * pressure) + (puffPulse * 0.55F);
        this.ventFront.y -= ventLift * 0.75F;
        this.ventMid.y -= ventLift;
        this.ventRear.y -= ventLift * 0.75F;

        // Amphibious walk / paddle stride
        float stride = Mth.cos(walkPos * 1.05F) * 0.60F * walkAmt;
        this.legFL.xRot = stride;
        this.legBR.xRot = stride;
        this.legFR.xRot = -stride;
        this.legBL.xRot = -stride;

        // Expressive 3-segment tail undulation (stronger while swimming)
        float swayRate = state.inLiquid ? 0.28F : 0.16F;
        float swayAmp = (state.inLiquid ? 0.28F : 0.16F) + puffPulse * 0.14F;
        this.tail1.yRot = Mth.sin(age * swayRate + walkPos * 0.65F) * swayAmp;
        this.tail2.yRot = Mth.sin(age * swayRate + walkPos * 0.65F - 0.85F) * (swayAmp * 1.25F);
        this.tail3.yRot = Mth.sin(age * swayRate + walkPos * 0.65F - 1.70F) * (swayAmp * 1.45F);
    }
}
