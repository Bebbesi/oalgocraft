package com.latexcraft.v3.mob.aqua.predators.client;

import com.latexcraft.v3.mob.aqua.predators.AbyssalAnglerEelEntity;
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
 * MC 26.4 articulated multi-segment serpentine {@link EntityModel} for
 * {@code latexcraft:v3_abyssal_angler_eel} (128x128 non-overlapping Box UV, zero per-frame allocs).
 *
 * <p>Features a wide abyssal angler cranium, snapping fanged lower jaw, 3-joint overarching
 * bioluminescent esca lure stalk + glowing bulb, twin cheek frills, rowing pectoral fins, and a
 * 7-segment chained serpentine spine ending in a ribbon caudal fin.
 */
public class AbyssalAnglerEelModel extends EntityModel<AbyssalAnglerEelRenderState> {

    public static final ModelLayerLocation LAYER_LOCATION = new ModelLayerLocation(
            Identifier.fromNamespaceAndPath("latexcraft", AbyssalAnglerEelEntity.ENTITY_ID), "main");

    public static final int SEGMENT_COUNT = 7;

    private final ModelPart bodyRoot;
    private final ModelPart head;
    private final ModelPart lowerJaw;
    private final ModelPart escaStalkBase;
    private final ModelPart escaStalkMid;
    private final ModelPart escaStalkTip;
    private final ModelPart escaLantern;
    private final ModelPart cheekFinLeft;
    private final ModelPart cheekFinRight;
    private final ModelPart pectoralLeft;
    private final ModelPart pectoralRight;
    private final ModelPart[] segments = new ModelPart[SEGMENT_COUNT];

    public AbyssalAnglerEelModel(ModelPart root) {
        super(root);
        this.bodyRoot = root.getChild("body_root");
        this.head = this.bodyRoot.getChild("head");
        this.lowerJaw = this.head.getChild("lower_jaw");
        this.escaStalkBase = this.head.getChild("esca_stalk_base");
        this.escaStalkMid = this.escaStalkBase.getChild("esca_stalk_mid");
        this.escaStalkTip = this.escaStalkMid.getChild("esca_stalk_tip");
        this.escaLantern = this.escaStalkTip.getChild("esca_lantern");
        this.cheekFinLeft = this.head.getChild("cheek_fin_left");
        this.cheekFinRight = this.head.getChild("cheek_fin_right");

        ModelPart cursor = this.bodyRoot.getChild("seg_1");
        this.segments[0] = cursor;
        this.pectoralLeft = cursor.getChild("pectoral_left");
        this.pectoralRight = cursor.getChild("pectoral_right");
        for (int i = 1; i < SEGMENT_COUNT; i++) {
            cursor = cursor.getChild("seg_" + (i + 1));
            this.segments[i] = cursor;
        }
    }

    public static LayerDefinition createBodyLayer() {
        MeshDefinition mesh = new MeshDefinition();
        PartDefinition root = mesh.getRoot();

        PartDefinition bodyRoot = root.addOrReplaceChild(
                "body_root",
                CubeListBuilder.create(),
                PartPose.offset(0.0F, 18.0F, -10.0F));

        // Wide abyssal cranium + forward snout + serrated upper fangs
        PartDefinition head = bodyRoot.addOrReplaceChild(
                "head",
                CubeListBuilder.create()
                        .texOffs(0, 0).addBox(-3.5F, -2.5F, -7.0F, 7.0F, 5.0F, 7.0F, CubeDeformation.NONE)
                        .texOffs(30, 0).addBox(-2.5F, -1.8F, -11.1F, 5.0F, 3.0F, 4.0F, CubeDeformation.NONE)
                        .texOffs(50, 0).addBox(-3.0F, 1.3F, -10.8F, 6.0F, 2.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.0F, -0.15F));

        // Hinged snapping lower jaw with gleaming fang row
        head.addOrReplaceChild(
                "lower_jaw",
                CubeListBuilder.create()
                        .texOffs(0, 14).addBox(-3.0F, 0.0F, -7.0F, 6.0F, 3.0F, 7.0F, CubeDeformation.NONE)
                        .texOffs(50, 5).addBox(-2.5F, -2.1F, -6.8F, 5.0F, 2.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, 1.6F, -3.9F, 0.22F, 0.0F, 0.0F));

        // 3-joint overarching bioluminescent angler esca rod + lantern orb
        PartDefinition escaBase = head.addOrReplaceChild(
                "esca_stalk_base",
                CubeListBuilder.create()
                        .texOffs(66, 0).addBox(-0.5F, -6.0F, -0.5F, 1.0F, 6.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, -2.6F, -4.5F, 0.56F, 0.0F, 0.0F));

        PartDefinition escaMid = escaBase.addOrReplaceChild(
                "esca_stalk_mid",
                CubeListBuilder.create()
                        .texOffs(72, 0).addBox(-0.5F, -6.0F, -0.5F, 1.0F, 6.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, -6.1F, 0.0F, 0.72F, 0.0F, 0.0F));

        PartDefinition escaTip = escaMid.addOrReplaceChild(
                "esca_stalk_tip",
                CubeListBuilder.create()
                        .texOffs(78, 0).addBox(-0.5F, -5.0F, -0.5F, 1.0F, 5.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, -6.1F, 0.0F, 0.65F, 0.0F, 0.0F));

        escaTip.addOrReplaceChild(
                "esca_lantern",
                CubeListBuilder.create()
                        .texOffs(84, 0).addBox(-1.5F, -1.5F, -1.5F, 3.0F, 3.0F, 3.0F, CubeDeformation.NONE)
                        .texOffs(98, 0).addBox(-2.5F, -0.5F, -2.5F, 5.0F, 1.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -6.2F, 0.0F));

        // Twin abyssal cheek frills cleanly offset outside cranium
        head.addOrReplaceChild(
                "cheek_fin_left",
                CubeListBuilder.create()
                        .texOffs(30, 10).addBox(0.0F, -1.0F, -2.0F, 4.0F, 2.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(3.65F, 0.4F, -2.5F, 0.0F, -0.40F, 0.16F));

        head.addOrReplaceChild(
                "cheek_fin_right",
                CubeListBuilder.create()
                        .texOffs(48, 10).addBox(-4.0F, -1.0F, -2.0F, 4.0F, 2.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-3.65F, 0.4F, -2.5F, 0.0F, 0.40F, -0.16F));

        // 7 chained serpentine spine segments with bioluminescent dorsal crests
        PartDefinition seg1 = bodyRoot.addOrReplaceChild(
                "seg_1",
                CubeListBuilder.create()
                        .texOffs(0, 26).addBox(-3.0F, -2.5F, 0.0F, 6.0F, 5.0F, 7.0F, CubeDeformation.NONE)
                        .texOffs(28, 26).addBox(-0.5F, -6.6F, 0.5F, 1.0F, 4.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.0F, 0.0F));

        seg1.addOrReplaceChild(
                "pectoral_left",
                CubeListBuilder.create()
                        .texOffs(66, 10).addBox(0.0F, -0.5F, -2.0F, 6.0F, 1.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(3.15F, 1.2F, 2.5F, 0.0F, -0.32F, 0.20F));

        seg1.addOrReplaceChild(
                "pectoral_right",
                CubeListBuilder.create()
                        .texOffs(90, 10).addBox(-6.0F, -0.5F, -2.0F, 6.0F, 1.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-3.15F, 1.2F, 2.5F, 0.0F, 0.32F, -0.20F));

        PartDefinition seg2 = seg1.addOrReplaceChild(
                "seg_2",
                CubeListBuilder.create()
                        .texOffs(44, 26).addBox(-2.5F, -2.5F, 0.0F, 5.0F, 5.0F, 7.0F, CubeDeformation.NONE)
                        .texOffs(70, 26).addBox(-0.5F, -6.6F, 0.5F, 1.0F, 4.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.0F, 7.1F));

        PartDefinition seg3 = seg2.addOrReplaceChild(
                "seg_3",
                CubeListBuilder.create()
                        .texOffs(86, 26).addBox(-2.5F, -2.0F, 0.0F, 5.0F, 4.0F, 7.0F, CubeDeformation.NONE)
                        .texOffs(112, 26).addBox(-0.5F, -5.1F, 0.5F, 1.0F, 3.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.0F, 7.1F));

        PartDefinition seg4 = seg3.addOrReplaceChild(
                "seg_4",
                CubeListBuilder.create()
                        .texOffs(0, 42).addBox(-2.0F, -2.0F, 0.0F, 4.0F, 4.0F, 7.0F, CubeDeformation.NONE)
                        .texOffs(24, 42).addBox(-0.5F, -5.1F, 0.5F, 1.0F, 3.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.0F, 7.1F));

        PartDefinition seg5 = seg4.addOrReplaceChild(
                "seg_5",
                CubeListBuilder.create()
                        .texOffs(40, 42).addBox(-1.5F, -1.5F, 0.0F, 3.0F, 3.0F, 7.0F, CubeDeformation.NONE)
                        .texOffs(62, 42).addBox(-0.5F, -4.6F, 0.5F, 1.0F, 3.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.0F, 7.1F));

        PartDefinition seg6 = seg5.addOrReplaceChild(
                "seg_6",
                CubeListBuilder.create()
                        .texOffs(78, 42).addBox(-1.5F, -1.5F, 0.0F, 3.0F, 3.0F, 6.0F, CubeDeformation.NONE)
                        .texOffs(98, 42).addBox(-0.5F, -3.6F, 0.5F, 1.0F, 2.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.0F, 7.1F));

        seg6.addOrReplaceChild(
                "seg_7",
                CubeListBuilder.create()
                        .texOffs(0, 58).addBox(-1.0F, -1.0F, 0.0F, 2.0F, 2.0F, 6.0F, CubeDeformation.NONE)
                        .texOffs(18, 58).addBox(-0.5F, -3.0F, 6.1F, 1.0F, 6.0F, 8.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.0F, 6.1F));

        return LayerDefinition.create(mesh, 128, 128);
    }

    @Override
    public void setupAnim(AbyssalAnglerEelRenderState state) {
        super.setupAnim(state);
        this.resetPose();

        float age = Float.isFinite(state.ageInTicks) ? state.ageInTicks : 0.0F;
        float speed = Float.isFinite(state.swimSpeed) ? Math.clamp(state.swimSpeed, 0.0F, 2.0F) : 0.0F;
        float pitch = Float.isFinite(state.verticalPitch) ? Math.clamp(state.verticalPitch, -0.55F, 0.55F) : 0.0F;
        float flicker = Float.isFinite(state.lureFlicker) ? Math.clamp(state.lureFlicker, 0.0F, 1.0F) : 0.35F;
        float jawSnap = Float.isFinite(state.jawSnapProgress) ? Math.clamp(state.jawSnapProgress, 0.0F, 1.0F) : 0.0F;

        float swimRate = (state.lunging ? 0.38F : (state.inLiquid ? 0.22F : 0.15F)) + speed * 0.12F;
        float phase = age * swimRate;
        float baseAmp = (state.lunging ? 0.28F : 0.16F) + speed * 0.10F;

        // Buoyant serpentine roll & pitch
        this.bodyRoot.xRot += pitch;
        this.bodyRoot.y += Mth.sin(age * 0.13F) * (state.inLiquid ? 0.65F : 0.20F);
        this.bodyRoot.zRot += Mth.sin(phase) * 0.11F;

        // Menacing head counter-sway & cheek-frill flare
        this.head.yRot -= Mth.sin(phase) * 0.10F;
        float frillBeat = Mth.sin(age * 0.24F) * 0.18F + flicker * 0.14F;
        this.cheekFinLeft.yRot -= frillBeat;
        this.cheekFinRight.yRot += frillBeat;

        // Hypnotic 3-joint esca lantern sway & flicker bob
        float escaWave = Mth.sin(age * (0.18F + flicker * 0.24F));
        this.escaStalkBase.zRot += escaWave * (0.10F + flicker * 0.16F);
        this.escaStalkBase.xRot += Mth.cos(age * 0.16F) * 0.08F + (state.lunging ? 0.22F : 0.0F);
        this.escaStalkMid.xRot += Mth.sin(age * 0.22F) * 0.10F + flicker * 0.10F;
        this.escaStalkTip.zRot -= escaWave * 0.14F;
        this.escaLantern.yRot += age * (0.10F + flicker * 0.12F);

        // Wide ambush jaw gape -> violent bite snap clamp
        float idleGape = 0.07F * Mth.sin(age * 0.15F) + (state.lunging ? 0.34F : flicker * 0.16F);
        float snapAngle = 0.0F;
        if (jawSnap > 0.001F) {
            snapAngle = jawSnap < 0.45F
                    ? (jawSnap / 0.45F) * 0.70F
                    : (1.0F - (jawSnap - 0.45F) / 0.55F) * 0.70F - 0.18F;
        }
        this.lowerJaw.xRot += Math.clamp(idleGape + snapAngle, -0.20F, 0.92F);

        // Travelling serpentine wave cascading cleanly through all 7 body segments
        for (int i = 0; i < SEGMENT_COUNT; i++) {
            float segPhase = phase - i * 0.70F;
            float segGain = 0.52F + i * 0.14F;
            this.segments[i].yRot += Mth.sin(segPhase) * baseAmp * segGain;
            this.segments[i].xRot += Mth.cos(segPhase * 0.5F) * 0.05F * segGain;
        }

        // Pectoral fin rowing synchronized to wave
        float pecWave = Mth.sin(phase - 0.35F) * 0.28F;
        this.pectoralLeft.zRot += pecWave;
        this.pectoralRight.zRot -= pecWave;
    }

    /** Exposes spine segments for deterministic JUnit kinematics verification. */
    public ModelPart getSegment(int index) {
        return this.segments[index];
    }
}
