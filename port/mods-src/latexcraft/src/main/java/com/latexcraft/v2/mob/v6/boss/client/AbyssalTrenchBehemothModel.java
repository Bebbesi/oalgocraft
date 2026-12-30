package com.latexcraft.v2.mob.v6.boss.client;

import com.latexcraft.v2.mob.v6.boss.AbyssalTrenchBehemothEntity;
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
 * MC 26.4 {@link EntityModel} for Boss 7 {@code latexcraft:abyssal_trench_behemoth} (128x128
 * strict non-overlapping Box UV, zero coplanar Z-fighting, grounded {@code Y=24.0} ventral keel,
 * zero per-frame allocations).
 *
 * <p>Features <b>32 articulated bones</b>: armored torso + dorsal fin-crests (2), bioluminescent
 * upper cranium &amp; wide-hinging snapping jaw, 3-part angler-lantern stalk + orb, twin gliding
 * pectoral flippers, 3-segment sea-serpent tail + crescent fluke, and <b>6 sweeping 3-segment
 * abyssal tentacles (18 tentacle bones)</b>.
 */
public final class AbyssalTrenchBehemothModel extends EntityModel<AbyssalTrenchBehemothRenderState> {
    public static final ModelLayerLocation LAYER_LOCATION = new ModelLayerLocation(
            Identifier.fromNamespaceAndPath("latexcraft", AbyssalTrenchBehemothEntity.ENTITY_ID), "main");

    public static final int TENTACLE_COUNT = 6;
    public static final int TENTACLE_SEGMENTS = 3;
    public static final int ARTICULATED_BONE_COUNT = 32;

    // 6 symmetric lateral abyssal tentacle anchors on torso: (x, y, z, restPitch, restYaw, restRoll)
    private static final float[][] TENTACLE_ANCHORS = {
            { 7.8F, -1.5F, -6.5F,  0.10F,  1.05F,  0.18F}, // Left Front
            { 8.2F,  0.5F,  0.0F,  0.05F,  1.52F,  0.22F}, // Left Mid
            { 7.4F, -0.5F,  6.5F, -0.08F,  2.15F,  0.16F}, // Left Rear
            {-7.8F, -1.5F, -6.5F,  0.10F, -1.05F, -0.18F}, // Right Front
            {-8.2F,  0.5F,  0.0F,  0.05F, -1.52F, -0.22F}, // Right Mid
            {-7.4F, -0.5F,  6.5F, -0.08F, -2.15F, -0.16F}  // Right Rear
    };

    // Strict bbox-packed non-overlapping 128x128 UV coordinates for all 18 tentacle segments
    private static final int[][] TENTACLE_BASE_UV = {
            {54, 51}, {0, 66}, {22, 74}, {96, 75}, {44, 76}, {66, 76}
    };
    private static final int[][] TENTACLE_MID_UV = {
            {32, 87}, {50, 87}, {68, 87}, {0, 93}, {86, 93}, {104, 93}
    };
    private static final int[][] TENTACLE_TIP_UV = {
            {112, 18}, {112, 26}, {18, 93}, {32, 96}, {46, 96}, {60, 96}
    };

    private final ModelPart bodyRoot;
    private final ModelPart torso;
    private final ModelPart dorsalCrestLeft;
    private final ModelPart dorsalCrestRight;
    private final ModelPart headUpper;
    private final ModelPart jawLower;
    private final ModelPart lureStalkBase;
    private final ModelPart lureStalkTip;
    private final ModelPart lureOrb;
    private final ModelPart pectoralLeft;
    private final ModelPart pectoralRight;
    private final ModelPart tailBase;
    private final ModelPart tailMid;
    private final ModelPart tailFluke;
    private final ModelPart[] tentacleBases = new ModelPart[TENTACLE_COUNT];
    private final ModelPart[] tentacleMids = new ModelPart[TENTACLE_COUNT];
    private final ModelPart[] tentacleTips = new ModelPart[TENTACLE_COUNT];

    public AbyssalTrenchBehemothModel(ModelPart root) {
        super(root);
        this.bodyRoot = root.getChild("body_root");
        this.torso = this.bodyRoot.getChild("torso");
        this.dorsalCrestLeft = this.torso.getChild("dorsal_crest_left");
        this.dorsalCrestRight = this.torso.getChild("dorsal_crest_right");
        this.headUpper = this.torso.getChild("head_upper");
        this.jawLower = this.headUpper.getChild("jaw_lower");
        this.lureStalkBase = this.headUpper.getChild("lure_stalk_base");
        this.lureStalkTip = this.lureStalkBase.getChild("lure_stalk_tip");
        this.lureOrb = this.lureStalkTip.getChild("lure_orb");
        this.pectoralLeft = this.torso.getChild("pectoral_left");
        this.pectoralRight = this.torso.getChild("pectoral_right");
        this.tailBase = this.torso.getChild("tail_base");
        this.tailMid = this.tailBase.getChild("tail_mid");
        this.tailFluke = this.tailMid.getChild("tail_fluke");

        for (int i = 0; i < TENTACLE_COUNT; i++) {
            this.tentacleBases[i] = this.torso.getChild("tentacle_" + i + "_base");
            this.tentacleMids[i] = this.tentacleBases[i].getChild("tentacle_" + i + "_mid");
            this.tentacleTips[i] = this.tentacleMids[i].getChild("tentacle_" + i + "_tip");
        }
    }

    public static LayerDefinition createBodyLayer() {
        MeshDefinition mesh = new MeshDefinition();
        PartDefinition root = mesh.getRoot();

        // Grounded at Y = 14.0 + 10.0 (belly bottom) = 24.0
        PartDefinition bodyRoot = root.addOrReplaceChild(
                "body_root",
                CubeListBuilder.create(),
                PartPose.offset(0.0F, 14.0F, 0.0F));

        // Armored abyssal carapace + ribbed benthic belly keel + dorsal spine ridge
        PartDefinition torso = bodyRoot.addOrReplaceChild(
                "torso",
                CubeListBuilder.create()
                        .texOffs(0, 0).addBox(-8.0F, -6.0F, -9.0F, 16.0F, 12.0F, 18.0F, CubeDeformation.NONE)
                        .texOffs(68, 0).addBox(-6.0F, 6.0F, -7.0F, 12.0F, 4.0F, 14.0F, CubeDeformation.NONE)
                        .texOffs(0, 30).addBox(-3.0F, -9.0F, -7.0F, 6.0F, 3.0F, 14.0F, CubeDeformation.NONE),
                PartPose.ZERO);

        // Twin sweeping bioluminescent dorsal fin-crests
        torso.addOrReplaceChild(
                "dorsal_crest_left",
                CubeListBuilder.create()
                        .texOffs(0, 47).addBox(-1.0F, -9.0F, -5.0F, 2.0F, 9.0F, 10.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(4.2F, -7.0F, -1.0F, -0.16F, 0.0F, 0.34F));

        torso.addOrReplaceChild(
                "dorsal_crest_right",
                CubeListBuilder.create()
                        .texOffs(78, 48).addBox(-1.0F, -9.0F, -5.0F, 2.0F, 9.0F, 10.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-4.2F, -7.0F, -1.0F, -0.16F, 0.0F, -0.34F));

        // Armored predator cranium + serrated glowing upper fang ridge
        PartDefinition headUpper = torso.addOrReplaceChild(
                "head_upper",
                CubeListBuilder.create()
                        .texOffs(68, 18).addBox(-6.0F, -4.5F, -10.0F, 12.0F, 6.0F, 10.0F, CubeDeformation.NONE)
                        .texOffs(96, 67).addBox(-5.0F, 1.5F, -9.6F, 10.0F, 2.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -1.5F, -9.0F));

        // Massive articulated bioluminescent snapping lower jaw + glowing gullet + lower fangs
        headUpper.addOrReplaceChild(
                "jaw_lower",
                CubeListBuilder.create()
                        .texOffs(78, 34).addBox(-5.5F, 0.0F, -9.5F, 11.0F, 4.0F, 10.0F, CubeDeformation.NONE)
                        .texOffs(88, 86).addBox(-4.5F, -2.0F, -9.2F, 9.0F, 2.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 3.0F, -0.8F));

        // 3-bone articulated angler-lantern antenna arching forward above the jaws
        PartDefinition lureBase = headUpper.addOrReplaceChild(
                "lure_stalk_base",
                CubeListBuilder.create()
                        .texOffs(120, 0).addBox(-1.0F, -8.0F, -1.0F, 2.0F, 8.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, -4.5F, -6.0F, -0.42F, 0.0F, 0.0F));

        PartDefinition lureTip = lureBase.addOrReplaceChild(
                "lure_stalk_tip",
                CubeListBuilder.create()
                        .texOffs(120, 10).addBox(-1.0F, -5.0F, -1.0F, 2.0F, 5.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, -8.0F, 0.0F, 1.08F, 0.0F, 0.0F));

        lureTip.addOrReplaceChild(
                "lure_orb",
                CubeListBuilder.create()
                        .texOffs(0, 77).addBox(-2.5F, -2.5F, -2.5F, 5.0F, 5.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -6.5F, 0.0F));

        // Broad gliding abyssal pectoral flippers
        torso.addOrReplaceChild(
                "pectoral_left",
                CubeListBuilder.create()
                        .texOffs(24, 65).addBox(0.0F, -1.0F, -3.5F, 11.0F, 2.0F, 7.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(8.0F, 2.5F, -3.5F, 0.10F, -0.20F, 0.24F));

        torso.addOrReplaceChild(
                "pectoral_right",
                CubeListBuilder.create()
                        .texOffs(60, 67).addBox(-11.0F, -1.0F, -3.5F, 11.0F, 2.0F, 7.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-8.0F, 2.5F, -3.5F, 0.10F, 0.20F, -0.24F));

        // 3-segment muscular sea-serpent tail + bioluminescent crescent fluke
        PartDefinition tailBase = torso.addOrReplaceChild(
                "tail_base",
                CubeListBuilder.create()
                        .texOffs(40, 34).addBox(-5.0F, -4.0F, 0.0F, 10.0F, 8.0F, 9.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -0.5F, 9.0F));

        PartDefinition tailMid = tailBase.addOrReplaceChild(
                "tail_mid",
                CubeListBuilder.create()
                        .texOffs(24, 51).addBox(-3.0F, -2.5F, 0.0F, 6.0F, 5.0F, 9.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.5F, 8.6F));

        tailMid.addOrReplaceChild(
                "tail_fluke",
                CubeListBuilder.create()
                        .texOffs(102, 48).addBox(-1.0F, -6.0F, 0.0F, 2.0F, 12.0F, 6.0F, CubeDeformation.NONE)
                        .texOffs(0, 87).addBox(-6.0F, -1.0F, 1.0F, 12.0F, 2.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.0F, 8.6F));

        // 6 Articulated 3-segment sweeping abyssal tentacles (18 bones total!)
        for (int i = 0; i < TENTACLE_COUNT; i++) {
            float[] a = TENTACLE_ANCHORS[i];
            PartDefinition base = torso.addOrReplaceChild(
                    "tentacle_" + i + "_base",
                    CubeListBuilder.create()
                            .texOffs(TENTACLE_BASE_UV[i][0], TENTACLE_BASE_UV[i][1])
                            .addBox(-1.5F, -1.5F, 0.0F, 3.0F, 3.0F, 8.0F, CubeDeformation.NONE),
                    PartPose.offsetAndRotation(a[0], a[1], a[2], a[3], a[4], a[5]));

            PartDefinition mid = base.addOrReplaceChild(
                    "tentacle_" + i + "_mid",
                    CubeListBuilder.create()
                            .texOffs(TENTACLE_MID_UV[i][0], TENTACLE_MID_UV[i][1])
                            .addBox(-1.0F, -1.0F, 0.0F, 2.0F, 2.0F, 7.0F, CubeDeformation.NONE),
                    PartPose.offset(0.0F, 0.0F, 7.6F));

            mid.addOrReplaceChild(
                    "tentacle_" + i + "_tip",
                    CubeListBuilder.create()
                            .texOffs(TENTACLE_TIP_UV[i][0], TENTACLE_TIP_UV[i][1])
                            .addBox(-0.5F, -1.0F, 0.0F, 1.0F, 2.0F, 6.0F, CubeDeformation.NONE),
                    PartPose.offset(0.0F, 0.0F, 6.6F));
        }

        return LayerDefinition.create(mesh, 128, 128);
    }

    @Override
    public void setupAnim(AbyssalTrenchBehemothRenderState state) {
        super.setupAnim(state);
        this.resetPose();

        float age = Float.isFinite(state.ageInTicks) ? state.ageInTicks : 0.0F;
        float walkPos = Float.isFinite(state.walkAnimationPos) ? state.walkAnimationPos : 0.0F;
        float walkSpeed = Float.isFinite(state.walkAnimationSpeed)
                ? Math.clamp(state.walkAnimationSpeed, 0.0F, 1.5F) : 0.0F;
        float windup = Float.isFinite(state.windupProgress) ? Math.clamp(state.windupProgress, 0.0F, 1.0F) : 0.0F;
        float jawSnap = Float.isFinite(state.jawSnapProgress) ? Math.clamp(state.jawSnapProgress, 0.0F, 1.0F) : 0.0F;
        float inkPulse = Float.isFinite(state.inkPulseProgress) ? Math.clamp(state.inkPulseProgress, 0.0F, 1.0F) : 0.0F;
        float sonar = Float.isFinite(state.sonarProgress) ? Math.clamp(state.sonarProgress, 0.0F, 1.0F) : 0.0F;
        float roar = Float.isFinite(state.roarProgress) ? Math.clamp(state.roarProgress, 0.0F, 1.0F) : 0.0F;
        float deathFactor = (Float.isFinite(state.deathTime) && state.deathTime > 0.0F)
                ? Math.clamp(state.deathTime / 20.0F, 0.0F, 1.0F) : 0.0F;
        float aliveScale = 1.0F - deathFactor;

        float phaseBoost = state.phase2Hadal ? 1.38F : 1.0F;
        float liquidBoost = state.inLiquid ? 1.30F : 1.0F;
        float jawArc = Mth.sin(jawSnap * Mth.PI) * aliveScale;
        float inkArc = Mth.sin(inkPulse * Mth.PI) * aliveScale;
        float sonarArc = Mth.sin(sonar * Mth.PI) * aliveScale;
        float roarArc = Mth.sin(roar * Mth.PI) * aliveScale;

        // Heavy benthic undulation, rearing slightly on sonar/roar & sinking gracefully on death
        float swimHeave = Mth.sin(age * 0.11F * phaseBoost) * (state.inLiquid ? 1.35F : 0.55F);
        this.bodyRoot.y += (swimHeave - roarArc * 1.8F - sonarArc * 1.1F) * aliveScale + deathFactor * 2.5F;
        this.bodyRoot.xRot = (-roarArc * 0.22F - sonarArc * 0.16F + inkArc * 0.14F) * aliveScale;
        this.bodyRoot.zRot = (Mth.sin(walkPos * 0.48F) * 0.07F * walkSpeed
                + (state.whirlpoolActive ? Mth.sin(age * 0.34F) * 0.10F : 0.0F)) * aliveScale;

        // Dorsal fin-crests flare outward dramatically during Sonar Shockwave, Whirlpool & Roar
        float crestFlare = (Mth.sin(age * 0.16F * phaseBoost) * 0.10F
                + windup * 0.32F + sonarArc * 0.48F + roarArc * 0.42F
                + (state.whirlpoolActive ? 0.26F : 0.0F)) * aliveScale;
        this.dorsalCrestLeft.zRot += crestFlare;
        this.dorsalCrestRight.zRot -= crestFlare;

        // Head look & wide bioluminescent jaw articulation
        float headYaw = Float.isFinite(state.yRot) ? Math.clamp(state.yRot, -42.0F, 42.0F) * Mth.DEG_TO_RAD : 0.0F;
        float headPitch = Float.isFinite(state.xRot) ? Math.clamp(state.xRot, -26.0F, 26.0F) * Mth.DEG_TO_RAD : 0.0F;
        this.headUpper.yRot = headYaw * aliveScale;
        this.headUpper.xRot = (headPitch - roarArc * 0.26F - sonarArc * 0.22F - windup * 0.14F) * aliveScale;

        // Jaw snaps wide open during bite, sonar screech, ink-pulse discharge, whirlpool suction & roar!
        float jawOpen = 0.10F
                + Mth.sin(age * 0.14F * phaseBoost) * 0.06F
                + windup * 0.48F
                + jawArc * 0.82F
                + inkArc * 0.65F
                + sonarArc * 0.92F
                + roarArc * 0.88F
                + (state.whirlpoolActive ? 0.55F + Mth.sin(age * 0.42F) * 0.12F : 0.0F);
        this.jawLower.xRot = Math.clamp(jawOpen, 0.0F, 1.15F) * aliveScale;

        // Angler trench-lantern antenna sway + pulsing orb spin
        float lureWave = Mth.sin(age * 0.15F * phaseBoost) * 0.14F;
        this.lureStalkBase.xRot += (lureWave - windup * 0.25F + sonarArc * 0.36F) * aliveScale;
        this.lureStalkBase.zRot = Mth.cos(age * 0.12F * phaseBoost) * 0.12F * aliveScale;
        this.lureStalkTip.xRot += (Mth.sin(age * 0.15F * phaseBoost - 0.75F) * 0.18F + inkArc * 0.32F) * aliveScale;
        this.lureOrb.yRot = age * (state.phase2Hadal ? 0.16F : 0.09F) * aliveScale;
        this.lureOrb.zRot = Mth.sin(age * 0.20F * phaseBoost) * 0.18F * aliveScale;

        // Broad pectoral flippers row rhythmically in liquid or brace during surges
        float finRow = (Mth.sin(age * 0.14F * liquidBoost) * 0.22F
                + Mth.sin(walkPos * 0.55F) * 0.28F * walkSpeed
                + inkArc * 0.42F + sonarArc * 0.38F) * aliveScale;
        this.pectoralLeft.zRot += finRow;
        this.pectoralRight.zRot -= finRow;
        this.pectoralLeft.yRot -= (Mth.cos(age * 0.14F * liquidBoost) * 0.18F + windup * 0.22F) * aliveScale;
        this.pectoralRight.yRot += (Mth.cos(age * 0.14F * liquidBoost) * 0.18F + windup * 0.22F) * aliveScale;

        // 3-segment sea-serpent tail propulsion wave
        float tailFreq = 0.16F * phaseBoost * liquidBoost;
        float tailAmp = (0.18F + walkSpeed * 0.24F + (state.inLiquid ? 0.12F : 0.0F)
                + (state.whirlpoolActive ? 0.16F : 0.0F)) * aliveScale;
        this.tailBase.yRot = Mth.sin(age * tailFreq) * tailAmp;
        this.tailMid.yRot = Mth.sin(age * tailFreq - 0.90F) * tailAmp * 1.25F;
        this.tailFluke.yRot = Mth.sin(age * tailFreq - 1.80F) * tailAmp * 1.55F;
        this.tailFluke.xRot = (Mth.cos(age * tailFreq) * 0.12F + sonarArc * 0.22F) * aliveScale;

        // 6 Articulated 3-segment abyssal tentacles (18 bones): sweeping kraken whip kinematics!
        float tentFreq = (state.whirlpoolActive ? 0.30F : 0.16F) * phaseBoost;
        float tentAmp = (state.whirlpoolActive ? 0.36F : 0.22F)
                * (1.0F + inkArc * 0.65F + sonarArc * 0.60F + roarArc * 0.50F) * aliveScale;
        for (int i = 0; i < TENTACLE_COUNT; i++) {
            float side = (i < 3) ? 1.0F : -1.0F;
            float tPhase = age * tentFreq + i * 1.0472F;

            this.tentacleBases[i].yRot += (Mth.sin(tPhase) * tentAmp
                    + side * (inkArc * 0.48F - windup * 0.28F + sonarArc * 0.38F)) * aliveScale;
            this.tentacleBases[i].xRot += (Mth.cos(tPhase * 0.85F) * tentAmp * 0.78F
                    + roarArc * 0.30F + (state.whirlpoolActive ? 0.24F : 0.0F)) * aliveScale;

            this.tentacleMids[i].yRot = Mth.sin(tPhase - 0.85F) * tentAmp * 1.32F;
            this.tentacleMids[i].xRot = Mth.cos(tPhase * 0.85F - 0.75F) * tentAmp * 1.02F;

            this.tentacleTips[i].yRot = Mth.sin(tPhase - 1.70F) * tentAmp * 1.65F;
            this.tentacleTips[i].xRot = Mth.cos(tPhase * 0.85F - 1.50F) * tentAmp * 1.25F;
        }
    }

    public ModelPart getHeadUpper() {
        return this.headUpper;
    }

    public ModelPart getJawLower() {
        return this.jawLower;
    }

    public ModelPart getLureOrb() {
        return this.lureOrb;
    }

    public ModelPart getDorsalCrestLeft() {
        return this.dorsalCrestLeft;
    }

    public ModelPart getPectoralLeft() {
        return this.pectoralLeft;
    }

    public ModelPart getTailFluke() {
        return this.tailFluke;
    }

    public ModelPart getTentacleBase(int idx) {
        return this.tentacleBases[idx];
    }

    public ModelPart getTentacleMid(int idx) {
        return this.tentacleMids[idx];
    }

    public ModelPart getTentacleTip(int idx) {
        return this.tentacleTips[idx];
    }
}
