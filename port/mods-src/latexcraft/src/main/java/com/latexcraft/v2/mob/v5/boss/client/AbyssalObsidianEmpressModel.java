package com.latexcraft.v2.mob.v5.boss.client;

import com.latexcraft.v2.mob.v5.boss.AbyssalObsidianEmpressEntity;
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
 * MC 26.4 {@link EntityModel} for Boss 5 {@code latexcraft:abyssal_obsidian_empress} (128x128
 * zero-overlap Box UV, zero coplanar Z-fighting, grounded {@code Y=24.0} gothic mantle hem, zero
 * per-frame allocations).
 *
 * <p>Towering 4-armed gothic latex empress with flowing obsidian mantle, rotating floating crystal
 * halo crown, twin sweeping obsidian-rose scythe-blades, and 6 articulated 3-segment
 * tentacle-ribbons ({@code 18} ribbon bones) driven by multi-harmonic wave kinematics.
 */
public final class AbyssalObsidianEmpressModel extends EntityModel<AbyssalObsidianEmpressRenderState> {
    public static final ModelLayerLocation LAYER_LOCATION = new ModelLayerLocation(
            Identifier.fromNamespaceAndPath("latexcraft", AbyssalObsidianEmpressEntity.ENTITY_ID), "main");

    public static final int RIBBON_COUNT = 6;
    public static final int RIBBON_SEGMENTS = 3;

    // 6 symmetric dorsal tentacle-ribbon anchors: (x, y, z, restPitch, restYaw)
    private static final float[][] RIBBON_ANCHORS = {
            { 3.6F, -5.5F, 3.2F,  0.28F,  0.55F},
            { 4.4F, -1.0F, 3.4F,  0.05F,  0.72F},
            { 3.8F,  3.5F, 3.6F, -0.22F,  0.52F},
            {-3.6F, -5.5F, 3.2F,  0.28F, -0.55F},
            {-4.4F, -1.0F, 3.4F,  0.05F, -0.72F},
            {-3.8F,  3.5F, 3.6F, -0.22F, -0.52F}
    };

    private final ModelPart bodyRoot;
    private final ModelPart head;
    private final ModelPart haloCrown;
    private final ModelPart upperArmLeft;
    private final ModelPart upperArmRight;
    private final ModelPart lowerArmLeft;
    private final ModelPart lowerArmRight;
    private final ModelPart scytheLeft;
    private final ModelPart scytheRight;
    private final ModelPart[] ribbonBases = new ModelPart[RIBBON_COUNT];
    private final ModelPart[] ribbonMids = new ModelPart[RIBBON_COUNT];
    private final ModelPart[] ribbonTips = new ModelPart[RIBBON_COUNT];

    public AbyssalObsidianEmpressModel(ModelPart root) {
        super(root);
        this.bodyRoot = root.getChild("body_root");
        this.head = this.bodyRoot.getChild("head");
        this.haloCrown = this.head.getChild("halo_crown");
        this.upperArmLeft = this.bodyRoot.getChild("upper_arm_left");
        this.upperArmRight = this.bodyRoot.getChild("upper_arm_right");
        this.lowerArmLeft = this.bodyRoot.getChild("lower_arm_left");
        this.lowerArmRight = this.bodyRoot.getChild("lower_arm_right");
        this.scytheLeft = this.upperArmLeft.getChild("scythe_left");
        this.scytheRight = this.upperArmRight.getChild("scythe_right");

        for (int i = 0; i < RIBBON_COUNT; i++) {
            this.ribbonBases[i] = this.bodyRoot.getChild("ribbon_" + i + "_base");
            this.ribbonMids[i] = this.ribbonBases[i].getChild("ribbon_" + i + "_mid");
            this.ribbonTips[i] = this.ribbonMids[i].getChild("ribbon_" + i + "_tip");
        }
    }

    public static LayerDefinition createBodyLayer() {
        MeshDefinition mesh = new MeshDefinition();
        PartDefinition root = mesh.getRoot();

        // Flowing obsidian gothic mantle (hem flush at Y = 2.0 + 22.0 = 24.0) + corseted bodice + royal collar
        PartDefinition bodyRoot = root.addOrReplaceChild(
                "body_root",
                CubeListBuilder.create()
                        .texOffs(0, 0).addBox(-7.0F, 12.0F, -6.0F, 14.0F, 10.0F, 12.0F, CubeDeformation.NONE)
                        .texOffs(54, 0).addBox(-5.5F, 4.0F, -4.5F, 11.0F, 8.0F, 9.0F, CubeDeformation.NONE)
                        .texOffs(0, 24).addBox(-5.0F, -8.0F, -3.0F, 10.0F, 12.0F, 6.0F, CubeDeformation.NONE)
                        .texOffs(34, 24).addBox(-2.0F, -6.0F, -4.05F, 4.0F, 4.0F, 1.0F, CubeDeformation.NONE)
                        .texOffs(46, 24).addBox(-6.0F, -13.0F, 2.0F, 12.0F, 5.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(76, 24).addBox(5.0F, -9.0F, -3.0F, 5.0F, 4.0F, 6.0F, CubeDeformation.NONE)
                        .texOffs(100, 24).addBox(-10.0F, -9.0F, -3.0F, 5.0F, 4.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 2.0F, 0.0F));

        // Regal veiled head + obsidian-gold diadem brow
        PartDefinition head = bodyRoot.addOrReplaceChild(
                "head",
                CubeListBuilder.create()
                        .texOffs(96, 0).addBox(-4.0F, -8.0F, -4.0F, 8.0F, 8.0F, 8.0F, CubeDeformation.NONE)
                        .texOffs(32, 66).addBox(-3.0F, -9.5F, -4.6F, 6.0F, 3.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -8.5F, 0.0F));

        // Floating rotating crystal halo crown behind/above head
        PartDefinition haloCrown = head.addOrReplaceChild(
                "halo_crown",
                CubeListBuilder.create()
                        .texOffs(50, 66).addBox(-5.0F, -5.0F, -1.0F, 10.0F, 2.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(76, 66).addBox(-1.0F, -11.0F, -1.0F, 2.0F, 6.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(106, 66).addBox(7.2F, -3.0F, -1.0F, 2.0F, 2.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(116, 66).addBox(-9.2F, -3.0F, -1.0F, 2.0F, 2.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -11.5F, 2.5F));

        haloCrown.addOrReplaceChild(
                "halo_spire_left",
                CubeListBuilder.create()
                        .texOffs(86, 66).addBox(-1.0F, -5.0F, -1.0F, 2.0F, 5.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(4.5F, -4.0F, 0.0F, 0.0F, 0.0F, 0.38F));

        haloCrown.addOrReplaceChild(
                "halo_spire_right",
                CubeListBuilder.create()
                        .texOffs(96, 66).addBox(-1.0F, -5.0F, -1.0F, 2.0F, 5.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-4.5F, -4.0F, 0.0F, 0.0F, 0.0F, -0.38F));

        // Upper pair of arms wielding twin sweeping crescent scythe-blades
        PartDefinition upperArmLeft = bodyRoot.addOrReplaceChild(
                "upper_arm_left",
                CubeListBuilder.create()
                        .texOffs(0, 44).addBox(-1.5F, -1.0F, -1.5F, 3.0F, 12.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(6.5F, -6.5F, 0.0F, -0.45F, 0.0F, -0.18F));

        upperArmLeft.addOrReplaceChild(
                "scythe_left",
                CubeListBuilder.create()
                        .texOffs(56, 44).addBox(-1.0F, -10.0F, -1.0F, 2.0F, 18.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(76, 44).addBox(-0.5F, -13.5F, -10.5F, 1.0F, 5.0F, 10.0F, CubeDeformation.NONE)
                        .texOffs(0, 66).addBox(-0.5F, -10.5F, -15.5F, 1.0F, 4.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, 9.5F, -1.5F, 0.35F, -0.12F, 0.0F));

        PartDefinition upperArmRight = bodyRoot.addOrReplaceChild(
                "upper_arm_right",
                CubeListBuilder.create()
                        .texOffs(14, 44).addBox(-1.5F, -1.0F, -1.5F, 3.0F, 12.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-6.5F, -6.5F, 0.0F, -0.45F, 0.0F, 0.18F));

        upperArmRight.addOrReplaceChild(
                "scythe_right",
                CubeListBuilder.create()
                        .texOffs(66, 44).addBox(-1.0F, -10.0F, -1.0F, 2.0F, 18.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(100, 44).addBox(-0.5F, -13.5F, -10.5F, 1.0F, 5.0F, 10.0F, CubeDeformation.NONE)
                        .texOffs(16, 66).addBox(-0.5F, -10.5F, -15.5F, 1.0F, 4.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, 9.5F, -1.5F, 0.35F, 0.12F, 0.0F));

        // Lower pair of poised gothic casting arms
        bodyRoot.addOrReplaceChild(
                "lower_arm_left",
                CubeListBuilder.create()
                        .texOffs(28, 44).addBox(-1.5F, -1.0F, -1.5F, 3.0F, 10.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(5.8F, 0.5F, 0.6F, -0.35F, 0.0F, -0.32F));

        bodyRoot.addOrReplaceChild(
                "lower_arm_right",
                CubeListBuilder.create()
                        .texOffs(42, 44).addBox(-1.5F, -1.0F, -1.5F, 3.0F, 10.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-5.8F, 0.5F, 0.6F, -0.35F, 0.0F, 0.32F));

        // 6 Articulated 3-segment tentacle-ribbons (18 bones total!) radiating gracefully from back
        for (int i = 0; i < RIBBON_COUNT; i++) {
            float[] a = RIBBON_ANCHORS[i];
            PartDefinition base = bodyRoot.addOrReplaceChild(
                    "ribbon_" + i + "_base",
                    CubeListBuilder.create()
                            .texOffs(i * 21, 82).addBox(-1.0F, -1.0F, 0.0F, 2.0F, 2.0F, 8.0F, CubeDeformation.NONE),
                    PartPose.offsetAndRotation(a[0], a[1], a[2], a[3], a[4], 0.0F));

            PartDefinition mid = base.addOrReplaceChild(
                    "ribbon_" + i + "_mid",
                    CubeListBuilder.create()
                            .texOffs(i * 19, 96).addBox(-1.0F, -1.0F, 0.0F, 2.0F, 2.0F, 7.0F, CubeDeformation.NONE),
                    PartPose.offset(0.0F, 0.0F, 7.6F));

            mid.addOrReplaceChild(
                    "ribbon_" + i + "_tip",
                    CubeListBuilder.create()
                            .texOffs(i * 15, 110).addBox(-0.5F, -1.0F, 0.0F, 1.0F, 2.0F, 6.0F, CubeDeformation.NONE),
                    PartPose.offset(0.0F, 0.0F, 6.6F));
        }

        return LayerDefinition.create(mesh, 128, 128);
    }

    @Override
    public void setupAnim(AbyssalObsidianEmpressRenderState state) {
        super.setupAnim(state);
        this.resetPose();

        float age = Float.isFinite(state.ageInTicks) ? state.ageInTicks : 0.0F;
        float walkPos = Float.isFinite(state.walkAnimationPos) ? state.walkAnimationPos : 0.0F;
        float walkSpeed = Float.isFinite(state.walkAnimationSpeed)
                ? Math.clamp(state.walkAnimationSpeed, 0.0F, 1.5F) : 0.0F;
        float windup = Float.isFinite(state.windupProgress) ? Math.clamp(state.windupProgress, 0.0F, 1.0F) : 0.0F;
        float scythe = Float.isFinite(state.scytheProgress) ? Math.clamp(state.scytheProgress, 0.0F, 1.0F) : 0.0F;
        float blink = Float.isFinite(state.blinkProgress) ? Math.clamp(state.blinkProgress, 0.0F, 1.0F) : 0.0F;
        float nova = Float.isFinite(state.novaProgress) ? Math.clamp(state.novaProgress, 0.0F, 1.0F) : 0.0F;
        float roar = Float.isFinite(state.roarProgress) ? Math.clamp(state.roarProgress, 0.0F, 1.0F) : 0.0F;
        float deathFactor = (Float.isFinite(state.deathTime) && state.deathTime > 0.0F)
                ? Math.clamp(state.deathTime / 20.0F, 0.0F, 1.0F) : 0.0F;
        float aliveScale = 1.0F - deathFactor;

        float phaseBoost = state.phase2Ascendant ? 1.45F : 1.0F;
        float scytheArc = Mth.sin(scythe * Mth.PI) * aliveScale;
        float novaArc = Mth.sin(nova * Mth.PI) * aliveScale;
        float roarArc = Mth.sin(roar * Mth.PI) * aliveScale;
        float blinkArc = Mth.sin(blink * Mth.PI) * aliveScale;

        // Regal levitating glide hover & sway
        this.bodyRoot.y += (Mth.sin(age * 0.10F * phaseBoost) * 0.85F - (state.domainActive ? 1.6F : 0.0F) - roarArc * 1.4F)
                * aliveScale;
        this.bodyRoot.xRot = (walkSpeed * 0.10F + blinkArc * 0.28F - roarArc * 0.18F) * aliveScale;
        this.bodyRoot.zRot = Mth.sin(walkPos * 0.55F) * 0.05F * walkSpeed * aliveScale;

        // Head look & floating crystal halo crown orbit/tilt
        float headYaw = Float.isFinite(state.yRot) ? Math.clamp(state.yRot, -48.0F, 48.0F) * Mth.DEG_TO_RAD : 0.0F;
        float headPitch = Float.isFinite(state.xRot) ? Math.clamp(state.xRot, -30.0F, 30.0F) * Mth.DEG_TO_RAD : 0.0F;
        this.head.yRot = headYaw * aliveScale;
        this.head.xRot = (headPitch - roarArc * 0.28F) * aliveScale;

        this.haloCrown.zRot = Mth.sin(age * 0.06F * phaseBoost) * 0.14F * aliveScale
                + (state.domainActive ? age * 0.16F * aliveScale : 0.0F);
        this.haloCrown.y += (Mth.cos(age * 0.14F * phaseBoost) * 0.65F - novaArc * 1.5F) * aliveScale;

        // Upper Scythe Arms: sweeping twin-crescent cleave, windup coil, and orbital nova flare
        float armIdle = Mth.sin(age * 0.12F * phaseBoost) * 0.09F * aliveScale;
        float sweepPitch = (-windup * 1.15F + scytheArc * 1.65F - novaArc * 0.95F - roarArc * 0.85F) * aliveScale;
        float sweepYaw = (windup * 0.45F - scytheArc * 0.85F + novaArc * 0.55F) * aliveScale;
        this.upperArmLeft.xRot += armIdle + sweepPitch;
        this.upperArmRight.xRot -= armIdle - sweepPitch;
        this.upperArmLeft.yRot = sweepYaw;
        this.upperArmRight.yRot = -sweepYaw;
        this.upperArmLeft.zRot -= (novaArc * 0.65F + roarArc * 0.45F) * aliveScale;
        this.upperArmRight.zRot += (novaArc * 0.65F + roarArc * 0.45F) * aliveScale;

        this.scytheLeft.xRot += scytheArc * 0.55F * aliveScale;
        this.scytheRight.xRot += scytheArc * 0.55F * aliveScale;

        // Lower Casting Arms: raised ritual gestures during Domain Vortex & Orbital Nova
        float castLift = (state.domainActive ? 0.95F : 0.0F) + novaArc * 1.10F + roarArc * 0.80F;
        this.lowerArmLeft.xRot += (-castLift + Mth.cos(age * 0.16F) * 0.12F) * aliveScale;
        this.lowerArmRight.xRot += (-castLift - Mth.cos(age * 0.16F) * 0.12F) * aliveScale;
        this.lowerArmLeft.zRot -= (castLift * 0.45F + armIdle) * aliveScale;
        this.lowerArmRight.zRot += (castLift * 0.45F + armIdle) * aliveScale;

        // 6 Articulated 3-segment tentacle-ribbons (18 bones): multi-harmonic gothic silk wave!
        float waveFreq = (state.domainActive ? 0.28F : 0.15F) * phaseBoost;
        float ampBase = (state.domainActive ? 0.34F : 0.20F) * (1.0F + novaArc * 0.65F + roarArc * 0.50F) * aliveScale;
        for (int i = 0; i < RIBBON_COUNT; i++) {
            float side = (i < 3) ? 1.0F : -1.0F;
            float rPhase = age * waveFreq + i * 1.0472F;

            this.ribbonBases[i].yRot += (Mth.sin(rPhase) * ampBase + side * (novaArc * 0.45F + windup * 0.25F)) * aliveScale;
            this.ribbonBases[i].xRot += (Mth.cos(rPhase * 0.85F) * ampBase * 0.72F + roarArc * 0.28F) * aliveScale;

            this.ribbonMids[i].yRot = Mth.sin(rPhase - 0.85F) * ampBase * 1.30F;
            this.ribbonMids[i].xRot = Mth.cos(rPhase * 0.85F - 0.75F) * ampBase * 0.95F;

            this.ribbonTips[i].yRot = Mth.sin(rPhase - 1.70F) * ampBase * 1.65F;
            this.ribbonTips[i].xRot = Mth.cos(rPhase * 0.85F - 1.50F) * ampBase * 1.15F;
        }

        // Dramatic death collapse
        if (deathFactor > 0.001F) {
            float ease = deathFactor * deathFactor * (3.0F - 2.0F * deathFactor);
            this.bodyRoot.xRot += 0.65F * ease;
            this.bodyRoot.y += 4.5F * ease;
            this.haloCrown.y += 3.0F * ease;
        }
    }

    public ModelPart getHaloCrown() {
        return this.haloCrown;
    }

    public ModelPart getUpperArmLeft() {
        return this.upperArmLeft;
    }

    public ModelPart getLowerArmLeft() {
        return this.lowerArmLeft;
    }

    public ModelPart getRibbonBase(int index) {
        return this.ribbonBases[index];
    }

    public ModelPart getRibbonMid(int index) {
        return this.ribbonMids[index];
    }

    public ModelPart getRibbonTip(int index) {
        return this.ribbonTips[index];
    }
}
