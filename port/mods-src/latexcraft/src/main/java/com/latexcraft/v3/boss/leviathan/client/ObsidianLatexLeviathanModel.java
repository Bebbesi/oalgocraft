package com.latexcraft.v3.boss.leviathan.client;

import com.latexcraft.v3.boss.leviathan.ObsidianLeviathanIds;
import com.latexcraft.v3.boss.leviathan.ObsidianLeviathanMath;
import net.minecraft.client.model.EntityModel;
import net.minecraft.client.model.geom.ModelLayerLocation;
import net.minecraft.client.model.geom.ModelPart;
import net.minecraft.client.model.geom.PartPose;
import net.minecraft.client.model.geom.builders.CubeDeformation;
import net.minecraft.client.model.geom.builders.CubeListBuilder;
import net.minecraft.client.model.geom.builders.LayerDefinition;
import net.minecraft.client.model.geom.builders.MeshDefinition;
import net.minecraft.client.model.geom.builders.PartDefinition;
import net.minecraft.util.Mth;

/**
 * MC 26.4 articulated 12-segment volcanic serpentine {@link EntityModel} for Giant Boss #1
 * ({@code latexcraft:v3_obsidian_leviathan}), strictly packed into 128x128 non-overlapping Box UV
 * with zero per-frame allocations and full NaN/Infinity safety.
 *
 * <p>Features <b>38 articulated bones</b>: grounded serpentine root, 12 chained tapering obsidian
 * body segments ({@code seg_1..seg_12}) with 12 flaring dorsal magma spines
 * ({@code spine_1..spine_12}), twin volcanic pectoral brace fins, serrated magma tail stinger,
 * 2-segment rearing cobra neck with flaring obsidian heat-vent hood ribs, and a horned dragon-serpent
 * skull with hinged molten jaw and volcanic cheek mandibles.
 */
public final class ObsidianLatexLeviathanModel extends EntityModel<ObsidianLatexLeviathanRenderState> {

    public static final ModelLayerLocation LAYER_LOCATION = new ModelLayerLocation(
            ObsidianLeviathanIds.id(ObsidianLeviathanIds.ENTITY_ID), "main");

    public static final int SEGMENT_COUNT = 12;
    public static final int ARTICULATED_BONE_COUNT = 38;

    private static final float[] SEG_W = {10.0F, 10.0F, 9.0F, 9.0F, 8.0F, 8.0F, 7.0F, 7.0F, 6.0F, 5.0F, 4.0F, 3.0F};
    private static final float[] SEG_H = {8.0F, 8.0F, 8.0F, 7.0F, 7.0F, 7.0F, 6.0F, 6.0F, 5.0F, 5.0F, 4.0F, 3.0F};
    private static final float SEG_D = 6.0F;

    private static final int[][] SEG_UV = {
            {40, 0}, {72, 0}, {30, 16}, {82, 16},
            {28, 30}, {56, 30}, {0, 43}, {26, 43},
            {52, 43}, {76, 43}, {20, 55}, {94, 55}
    };

    private static final float[] SPINE_H = {5.0F, 5.0F, 5.0F, 5.0F, 4.0F, 4.0F, 4.0F, 4.0F, 3.0F, 3.0F, 3.0F, 3.0F};
    private static final int[][] SPINE_UV = {
            {112, 55}, {0, 65}, {12, 65}, {24, 65},
            {60, 65}, {72, 65}, {84, 65}, {96, 65},
            {24, 81}, {106, 74}, {0, 81}, {12, 81}
    };

    private final ModelPart bodyRoot;
    private final ModelPart neckBase;
    private final ModelPart neckUpper;
    private final ModelPart cobraHoodLeft;
    private final ModelPart cobraHoodRight;
    private final ModelPart headUpper;
    private final ModelPart jawLower;
    private final ModelPart hornCrownLeft;
    private final ModelPart hornCrownRight;
    private final ModelPart cheekFangLeft;
    private final ModelPart cheekFangRight;
    private final ModelPart finLeft;
    private final ModelPart finRight;
    private final ModelPart tailStinger;
    private final ModelPart[] segments = new ModelPart[SEGMENT_COUNT];
    private final ModelPart[] spines = new ModelPart[SEGMENT_COUNT];

    public ObsidianLatexLeviathanModel(ModelPart root) {
        super(root);
        this.bodyRoot = root.getChild("body_root");
        ModelPart cursor = this.bodyRoot;
        for (int i = 0; i < SEGMENT_COUNT; i++) {
            int idx = i + 1;
            ModelPart seg = cursor.getChild("seg_" + idx);
            this.segments[i] = seg;
            this.spines[i] = seg.getChild("spine_" + idx);
            cursor = seg;
        }
        this.neckBase = this.segments[0].getChild("neck_base");
        this.cobraHoodLeft = this.neckBase.getChild("cobra_hood_left");
        this.cobraHoodRight = this.neckBase.getChild("cobra_hood_right");
        this.neckUpper = this.neckBase.getChild("neck_upper");
        this.headUpper = this.neckUpper.getChild("head_upper");
        this.jawLower = this.headUpper.getChild("jaw_lower");
        this.hornCrownLeft = this.headUpper.getChild("horn_crown_left");
        this.hornCrownRight = this.headUpper.getChild("horn_crown_right");
        this.cheekFangLeft = this.headUpper.getChild("cheek_fang_left");
        this.cheekFangRight = this.headUpper.getChild("cheek_fang_right");
        this.finLeft = this.segments[1].getChild("fin_left");
        this.finRight = this.segments[1].getChild("fin_right");
        this.tailStinger = this.segments[SEGMENT_COUNT - 1].getChild("tail_stinger");
    }

    public static LayerDefinition createBodyLayer() {
        MeshDefinition mesh = new MeshDefinition();
        PartDefinition root = mesh.getRoot();

        // Grounded ventral coil anchor: seg_1 spans y=[-4..+4] -> Y=20.0+4.0=24.0 exact ground contact
        PartDefinition bodyRoot = root.addOrReplaceChild(
                "body_root",
                CubeListBuilder.create(),
                PartPose.offset(0.0F, 20.0F, -10.0F)
        );

        // 12 Chained Articulated Volcanic Serpentine Segments + 12 Dorsal Magma Spines
        PartDefinition parent = bodyRoot;
        PartDefinition seg1Def = null;
        PartDefinition seg2Def = null;
        PartDefinition seg12Def = null;

        for (int i = 0; i < SEGMENT_COUNT; i++) {
            int idx = i + 1;
            float w = SEG_W[i];
            float h = SEG_H[i];
            float yDrop = (i == 0) ? 0.0F : (SEG_H[i - 1] - h) * 0.5F;
            float zOff = (i == 0) ? 0.0F : 5.4F;

            PartDefinition seg = parent.addOrReplaceChild(
                    "seg_" + idx,
                    CubeListBuilder.create()
                            .texOffs(SEG_UV[i][0], SEG_UV[i][1])
                            .addBox(-w * 0.5F, -h * 0.5F, 0.0F, w, h, SEG_D, CubeDeformation.NONE),
                    PartPose.offset(0.0F, yDrop, zOff)
            );

            float sh = SPINE_H[i];
            seg.addOrReplaceChild(
                    "spine_" + idx,
                    CubeListBuilder.create()
                            .texOffs(SPINE_UV[i][0], SPINE_UV[i][1])
                            .addBox(-1.0F, -sh, -2.0F, 2.0F, sh, 4.0F, CubeDeformation.NONE),
                    PartPose.offsetAndRotation(0.0F, -h * 0.5F, 3.0F, -0.26F, 0.0F, 0.0F)
            );

            if (i == 0) {
                seg1Def = seg;
            } else if (i == 1) {
                seg2Def = seg;
            } else if (i == SEGMENT_COUNT - 1) {
                seg12Def = seg;
            }
            parent = seg;
        }

        // Rearing 2-Segment Volcanic Cobra Neck + Flaring Obsidian Heat-Vent Hood Ribs
        PartDefinition neckBase = seg1Def.addOrReplaceChild(
                "neck_base",
                CubeListBuilder.create()
                        .texOffs(0, 16)
                        .addBox(-4.5F, -8.0F, -4.5F, 9.0F, 8.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, -1.5F, 0.5F, 0.32F, 0.0F, 0.0F)
        );

        neckBase.addOrReplaceChild(
                "cobra_hood_left",
                CubeListBuilder.create()
                        .texOffs(40, 55)
                        .addBox(0.0F, -7.5F, -1.0F, 5.0F, 8.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(4.2F, -1.0F, -1.5F, 0.08F, -0.28F, 0.14F)
        );

        neckBase.addOrReplaceChild(
                "cobra_hood_right",
                CubeListBuilder.create()
                        .texOffs(54, 55)
                        .addBox(-5.0F, -7.5F, -1.0F, 5.0F, 8.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-4.2F, -1.0F, -1.5F, 0.08F, 0.28F, -0.14F)
        );

        PartDefinition neckUpper = neckBase.addOrReplaceChild(
                "neck_upper",
                CubeListBuilder.create()
                        .texOffs(0, 30)
                        .addBox(-4.0F, -7.0F, -4.5F, 8.0F, 7.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, -7.2F, -0.8F, 0.18F, 0.0F, 0.0F)
        );

        // Sculpted Armored Volcanic Dragon-Serpent Skull + Snout + Crown Horns + Molten Jaw + Mandibles
        PartDefinition headUpper = neckUpper.addOrReplaceChild(
                "head_upper",
                CubeListBuilder.create()
                        .texOffs(0, 0)
                        .addBox(-5.0F, -4.5F, -9.0F, 10.0F, 6.0F, 10.0F, CubeDeformation.NONE)
                        .texOffs(68, 55)
                        .addBox(-4.0F, -2.5F, -13.8F, 8.0F, 4.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, -6.2F, -2.2F, -0.44F, 0.0F, 0.0F)
        );

        headUpper.addOrReplaceChild(
                "jaw_lower",
                CubeListBuilder.create()
                        .texOffs(84, 30)
                        .addBox(-4.0F, 0.0F, -8.8F, 8.0F, 3.0F, 9.0F, CubeDeformation.NONE)
                        .texOffs(36, 65)
                        .addBox(-3.0F, -1.6F, -7.5F, 6.0F, 2.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 1.5F, -1.2F)
        );

        headUpper.addOrReplaceChild(
                "horn_crown_left",
                CubeListBuilder.create()
                        .texOffs(98, 43)
                        .addBox(-1.0F, -1.0F, 0.0F, 2.0F, 2.0F, 8.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(3.6F, -4.2F, -2.0F, 0.34F, 0.24F, 0.0F)
        );

        headUpper.addOrReplaceChild(
                "horn_crown_right",
                CubeListBuilder.create()
                        .texOffs(0, 55)
                        .addBox(-1.0F, -1.0F, 0.0F, 2.0F, 2.0F, 8.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-3.6F, -4.2F, -2.0F, 0.34F, -0.24F, 0.0F)
        );

        headUpper.addOrReplaceChild(
                "cheek_fang_left",
                CubeListBuilder.create()
                        .texOffs(78, 74)
                        .addBox(-1.0F, -1.0F, -5.0F, 2.0F, 2.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(4.6F, 0.4F, -7.2F, 0.14F, -0.34F, 0.0F)
        );

        headUpper.addOrReplaceChild(
                "cheek_fang_right",
                CubeListBuilder.create()
                        .texOffs(92, 74)
                        .addBox(-1.0F, -1.0F, -5.0F, 2.0F, 2.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-4.6F, 0.4F, -7.2F, 0.14F, 0.34F, 0.0F)
        );

        // Twin Pectoral Obsidian Brace Fins on Upper Coil (seg_2)
        seg2Def.addOrReplaceChild(
                "fin_left",
                CubeListBuilder.create()
                        .texOffs(0, 74)
                        .addBox(0.0F, -1.0F, -2.5F, 8.0F, 2.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(4.8F, 1.5F, 2.8F, 0.08F, -0.26F, 0.28F)
        );

        seg2Def.addOrReplaceChild(
                "fin_right",
                CubeListBuilder.create()
                        .texOffs(26, 74)
                        .addBox(-8.0F, -1.0F, -2.5F, 8.0F, 2.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-4.8F, 1.5F, 2.8F, 0.08F, 0.26F, -0.28F)
        );

        // Serrated Volcanic Magma Tail Lance-Stinger on seg_12
        seg12Def.addOrReplaceChild(
                "tail_stinger",
                CubeListBuilder.create()
                        .texOffs(60, 16)
                        .addBox(-1.0F, -2.5F, 0.0F, 2.0F, 5.0F, 9.0F, CubeDeformation.NONE)
                        .texOffs(52, 74)
                        .addBox(-4.0F, -1.0F, 1.2F, 8.0F, 2.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.0F, 5.5F)
        );

        return LayerDefinition.create(mesh, 128, 128);
    }

    @Override
    public void setupAnim(ObsidianLatexLeviathanRenderState state) {
        super.setupAnim(state);
        this.resetPose();

        float age = Float.isFinite(state.ageInTicks) ? state.ageInTicks : 0.0F;
        float walkPos = Float.isFinite(state.walkAnimationPos) ? state.walkAnimationPos : 0.0F;
        float walkSpeed = Float.isFinite(state.walkAnimationSpeed)
                ? Math.clamp(state.walkAnimationSpeed, 0.0F, 1.5F) : 0.0F;
        float windup = Float.isFinite(state.windupProgress) ? Math.clamp(state.windupProgress, 0.0F, 1.0F) : 0.0F;
        float geyser = Float.isFinite(state.geyserSlamProgress) ? Math.clamp(state.geyserSlamProgress, 0.0F, 1.0F) : 0.0F;
        float coil = Float.isFinite(state.coilSweepProgress) ? Math.clamp(state.coilSweepProgress, 0.0F, 1.0F) : 0.0F;
        float breath = Float.isFinite(state.breathWaveProgress) ? Math.clamp(state.breathWaveProgress, 0.0F, 1.0F) : 0.0F;
        float shard = Float.isFinite(state.shardRingProgress) ? Math.clamp(state.shardRingProgress, 0.0F, 1.0F) : 0.0F;
        float eruption = Float.isFinite(state.eruptionProgress) ? Math.clamp(state.eruptionProgress, 0.0F, 1.0F) : 0.0F;
        float roar = Float.isFinite(state.roarProgress) ? Math.clamp(state.roarProgress, 0.0F, 1.0F) : 0.0F;
        float deathFactor = (Float.isFinite(state.deathTime) && state.deathTime > 0.0F)
                ? Math.clamp(state.deathTime / 20.0F, 0.0F, 1.0F) : 0.0F;
        float alive = 1.0F - deathFactor;

        int phase = Math.clamp(
                state.bossPhase,
                ObsidianLeviathanMath.PHASE_1_MOLTEN_COIL,
                ObsidianLeviathanMath.PHASE_3_CALDERA_FURY
        );
        float phaseTempo = phase >= 3 ? 1.42F : (phase == 2 ? 1.20F : 1.0F);

        float geyserArc = Mth.sin(geyser * Mth.PI) * alive;
        float coilArc = Mth.sin(coil * Mth.PI) * alive;
        float breathArc = (state.breathActive ? 1.0F : Mth.sin(breath * Mth.PI)) * alive;
        float shardArc = Mth.sin(shard * Mth.PI) * alive;
        float eruptionArc = Mth.sin(eruption * Mth.PI) * alive;
        float roarArc = Mth.sin(roar * Mth.PI) * alive;

        // Grounded coil heave + rearing volcanic strike posture
        float rearLift = (windup * 1.4F + roarArc * 2.2F + eruptionArc * 2.6F + breathArc * 1.3F
                - geyserArc * 1.6F) * alive;
        this.bodyRoot.y += -rearLift + deathFactor * 2.4F;
        this.bodyRoot.zRot = (Mth.sin(age * 0.14F * phaseTempo) * 0.05F + coilArc * 0.16F) * alive;

        // Rearing 2-segment cobra neck & cobra heat-vent hood ribs
        float neckRear = (-windup * 0.34F - roarArc * 0.42F - eruptionArc * 0.46F - breathArc * 0.24F
                + geyserArc * 0.58F + Mth.sin(age * 0.12F * phaseTempo) * 0.06F) * alive;
        this.neckBase.xRot += neckRear + deathFactor * 0.55F;
        this.neckBase.yRot = (Mth.sin(age * 0.15F * phaseTempo) * 0.10F
                + Mth.sin(coil * Mth.TWO_PI) * 0.48F * alive) * alive;
        this.neckUpper.xRot += (neckRear * 0.72F + breathArc * 0.18F) * alive;

        float hoodFlare = (0.10F + Mth.sin(age * 0.18F * phaseTempo) * 0.08F
                + windup * 0.45F + breathArc * 0.62F + roarArc * 0.58F
                + eruptionArc * 0.65F + shardArc * 0.42F) * alive;
        this.cobraHoodLeft.yRot -= hoodFlare;
        this.cobraHoodRight.yRot += hoodFlare;
        this.cobraHoodLeft.zRot += hoodFlare * 0.32F;
        this.cobraHoodRight.zRot -= hoodFlare * 0.32F;

        // Head look tracking, snapping molten jaw & flaring cheek mandibles
        float headYaw = Float.isFinite(state.yRot) ? Math.clamp(state.yRot, -48.0F, 48.0F) * Mth.DEG_TO_RAD : 0.0F;
        float headPitch = Float.isFinite(state.xRot) ? Math.clamp(state.xRot, -28.0F, 28.0F) * Mth.DEG_TO_RAD : 0.0F;
        this.headUpper.yRot = headYaw * alive;
        this.headUpper.xRot += (headPitch - roarArc * 0.28F - eruptionArc * 0.24F + geyserArc * 0.32F) * alive;

        float jawOpen = 0.08F
                + Mth.sin(age * 0.14F * phaseTempo) * 0.05F
                + windup * 0.44F
                + geyserArc * 0.52F
                + breathArc * 0.96F
                + roarArc * 0.92F
                + eruptionArc * 0.88F;
        this.jawLower.xRot = Math.clamp(jawOpen, 0.0F, 1.18F) * alive;

        float fangSpread = (0.08F + windup * 0.32F + breathArc * 0.42F + roarArc * 0.38F) * alive;
        this.cheekFangLeft.yRot -= fangSpread;
        this.cheekFangRight.yRot += fangSpread;

        // Twin volcanic pectoral brace fins
        float finBeat = (Mth.sin(age * 0.16F * phaseTempo) * 0.18F
                + geyserArc * 0.52F + shardArc * 0.44F + eruptionArc * 0.38F) * alive;
        this.finLeft.zRot += finBeat;
        this.finRight.zRot -= finBeat;

        // Travelling serpentine slither wave across all 12 chained body segments + flaring dorsal spines!
        float slitherPhase = age * 0.17F * phaseTempo + walkPos * 0.42F;
        float slitherAmp = (0.14F + walkSpeed * 0.20F + (phase >= 3 ? 0.06F : 0.0F)) * alive;
        float coilWhip = Mth.sin(coil * Mth.TWO_PI) * 0.36F * alive;

        for (int i = 0; i < SEGMENT_COUNT; i++) {
            float segDelay = i * 0.55F;
            float taperBoost = 0.80F + (i / (float) SEGMENT_COUNT) * 0.85F;
            float yawWave = Mth.sin(slitherPhase - segDelay) * slitherAmp * taperBoost
                    + coilWhip * (0.45F + i * 0.08F);
            float pitchWave = Mth.cos(slitherPhase * 0.72F - segDelay) * 0.045F * alive
                    + (i < 4 ? geyserArc * 0.10F : -eruptionArc * 0.04F);

            this.segments[i].yRot = yawWave;
            this.segments[i].xRot = pitchWave;

            // Sequential pressure-vent spine flare along the dorsal crest
            float spinePulse = (Mth.sin(age * 0.22F * phaseTempo - i * 0.45F) * 0.10F
                    + windup * 0.34F + shardArc * 0.56F + eruptionArc * 0.52F
                    + breathArc * 0.30F) * alive;
            this.spines[i].xRot += -spinePulse;
        }

        // Tail lance-stinger whips violently during Magma Coil Sweep and Caldera Eruption Fury
        this.tailStinger.yRot = (Mth.sin(slitherPhase - SEGMENT_COUNT * 0.55F) * slitherAmp * 1.9F
                + coilWhip * 1.55F) * alive;
        this.tailStinger.xRot = (Mth.cos(age * 0.20F * phaseTempo) * 0.16F
                + shardArc * 0.36F + eruptionArc * 0.32F) * alive;
    }

    public ModelPart getNeckBase() {
        return this.neckBase;
    }

    public ModelPart getHeadUpper() {
        return this.headUpper;
    }

    public ModelPart getJawLower() {
        return this.jawLower;
    }

    public ModelPart getCobraHoodLeft() {
        return this.cobraHoodLeft;
    }

    public ModelPart getCobraHoodRight() {
        return this.cobraHoodRight;
    }

    public ModelPart getSegment(int index) {
        return this.segments[index];
    }

    public ModelPart getSpine(int index) {
        return this.spines[index];
    }

    public ModelPart getTailStinger() {
        return this.tailStinger;
    }
}
