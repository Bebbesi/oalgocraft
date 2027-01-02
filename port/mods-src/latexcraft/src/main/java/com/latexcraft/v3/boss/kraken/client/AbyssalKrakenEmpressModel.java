package com.latexcraft.v3.boss.kraken.client;

import com.latexcraft.v3.boss.kraken.KrakenEmpressMath;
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
 * MC 26.4 {@link EntityModel} for Giant Boss #3 {@code latexcraft:v3_abyssal_kraken_empress}
 * (strict 100% zero-overlap {@code 128x128} Box UV across all 57 sculpted cubes, zero Z-fighting,
 * zero per-frame allocations).
 *
 * <p>Features <b>49 articulated bones</b> scaled to gigantic titan proportions (~4.4 blocks tall,
 * ~5.8 blocks tentacle sweep span):
 * <ul>
 *   <li>Armored cephalopod head core, dual protruding bioluminescent eyes, articulated upper/lower
 *       chitinous abyssal beak, and propulsion siphon tube (7 bones).</li>
 *   <li>Towering bioluminescent mantle base + domed crest + twin dorsal ridge crests + broad
 *       undulating cephalopod hydro-fins (6 bones).</li>
 *   <li>Imperial Empress crown ring + 3 glowing diadem spires (4 bones).</li>
 *   <li><b>8 multi-joint 4-segment articulated tentacles (32 bones)</b> arranged radially around
 *       the collar with sculpted glowing tip paddles and phase-responsive Lash, Whirlpool Vortex,
 *       Ink Wave, Orb Barrage, and Deep-Trench Tempest kinematics.</li>
 * </ul>
 */
public final class AbyssalKrakenEmpressModel extends EntityModel<AbyssalKrakenEmpressRenderState> {

    public static final ModelLayerLocation LAYER_LOCATION = new ModelLayerLocation(
            Identifier.fromNamespaceAndPath("latexcraft", KrakenEmpressMath.ENTITY_ID), "main");

    public static final int TENTACLE_COUNT = 8;
    public static final int TENTACLE_SEGMENTS = 4;
    public static final int ARTICULATED_BONE_COUNT = 49;
    public static final float TITAN_MODEL_SCALE = 1.35F;

    // 8 radial collar anchor angles (degrees around Y) so all 8 tentacles form a symmetric Empress ring
    private static final float[] TENTACLE_ANGLES_DEG = {
            22.5F, 67.5F, 112.5F, 157.5F, 202.5F, 247.5F, 292.5F, 337.5F
    };

    // Strict zero-overlap 128x128 Box UV tables for all 8 x 4 tentacle joints + 8 glowing tip paddles
    static final int[][] TENTACLE_BASE_UV = {
            {0, 63}, {24, 63}, {48, 63}, {72, 63},
            {0, 75}, {24, 75}, {48, 75}, {72, 75}
    };
    static final int[][] TENTACLE_MID_UV = {
            {0, 87}, {22, 87}, {44, 87}, {66, 87},
            {88, 87}, {0, 98}, {22, 98}, {44, 98}
    };
    static final int[][] TENTACLE_FORE_UV = {
            {66, 98}, {84, 98}, {102, 98}, {0, 109},
            {18, 109}, {36, 109}, {54, 109}, {72, 109}
    };
    static final int[][] TENTACLE_TIP_UV = {
            {0, 118}, {18, 118}, {36, 118}, {54, 118},
            {72, 118}, {90, 118}, {108, 118}, {96, 63}
    };
    static final int[][] TENTACLE_PADDLE_UV = {
            {96, 71}, {110, 71}, {96, 75}, {110, 75},
            {96, 79}, {110, 79}, {96, 83}, {110, 83}
    };

    private final ModelPart bodyRoot;
    private final ModelPart headCore;
    private final ModelPart eyeLeft;
    private final ModelPart eyeRight;
    private final ModelPart siphonJet;
    private final ModelPart beakUpper;
    private final ModelPart beakLower;
    private final ModelPart mantleBase;
    private final ModelPart mantleDome;
    private final ModelPart mantleCrestLeft;
    private final ModelPart mantleCrestRight;
    private final ModelPart mantleFinLeft;
    private final ModelPart mantleFinRight;
    private final ModelPart crownRing;
    private final ModelPart crownSpireCenter;
    private final ModelPart crownSpireLeft;
    private final ModelPart crownSpireRight;

    private final ModelPart[] tentacleBase = new ModelPart[TENTACLE_COUNT];
    private final ModelPart[] tentacleMid = new ModelPart[TENTACLE_COUNT];
    private final ModelPart[] tentacleFore = new ModelPart[TENTACLE_COUNT];
    private final ModelPart[] tentacleTip = new ModelPart[TENTACLE_COUNT];

    public AbyssalKrakenEmpressModel(ModelPart root) {
        super(root);
        this.bodyRoot = root.getChild("body_root");
        this.headCore = this.bodyRoot.getChild("head_core");
        this.eyeLeft = this.headCore.getChild("eye_left");
        this.eyeRight = this.headCore.getChild("eye_right");
        this.siphonJet = this.headCore.getChild("siphon_jet");
        this.beakUpper = this.headCore.getChild("beak_upper");
        this.beakLower = this.headCore.getChild("beak_lower");

        this.mantleBase = this.headCore.getChild("mantle_base");
        this.mantleDome = this.mantleBase.getChild("mantle_dome");
        this.mantleCrestLeft = this.mantleDome.getChild("mantle_crest_left");
        this.mantleCrestRight = this.mantleDome.getChild("mantle_crest_right");
        this.mantleFinLeft = this.mantleDome.getChild("mantle_fin_left");
        this.mantleFinRight = this.mantleDome.getChild("mantle_fin_right");

        this.crownRing = this.mantleBase.getChild("crown_ring");
        this.crownSpireCenter = this.crownRing.getChild("crown_spire_center");
        this.crownSpireLeft = this.crownRing.getChild("crown_spire_left");
        this.crownSpireRight = this.crownRing.getChild("crown_spire_right");

        for (int i = 0; i < TENTACLE_COUNT; i++) {
            this.tentacleBase[i] = this.headCore.getChild("tentacle_" + i + "_base");
            this.tentacleMid[i] = this.tentacleBase[i].getChild("tentacle_" + i + "_mid");
            this.tentacleFore[i] = this.tentacleMid[i].getChild("tentacle_" + i + "_fore");
            this.tentacleTip[i] = this.tentacleFore[i].getChild("tentacle_" + i + "_tip");
        }
    }

    public static LayerDefinition createBodyLayer() {
        MeshDefinition mesh = new MeshDefinition();
        PartDefinition root = mesh.getRoot();

        // Anchored cleanly at ground plane Y = 24.0 so TITAN_MODEL_SCALE expands upward cleanly
        PartDefinition bodyRoot = root.addOrReplaceChild(
                "body_root",
                CubeListBuilder.create(),
                PartPose.offset(0.0F, 24.0F, 0.0F));

        // Central armored cephalopod head hub & collar
        PartDefinition headCore = bodyRoot.addOrReplaceChild(
                "head_core",
                CubeListBuilder.create()
                        .texOffs(0, 0).addBox(-7.0F, -5.0F, -7.0F, 14.0F, 10.0F, 14.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -20.0F, 0.0F));

        // Dual sculpted bioluminescent deep-sea Empress eyes
        headCore.addOrReplaceChild(
                "eye_left",
                CubeListBuilder.create()
                        .texOffs(56, 0).addBox(-1.0F, -2.0F, -2.0F, 3.0F, 4.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(6.6F, -1.2F, -4.6F, 0.0F, -0.22F, 0.0F));

        headCore.addOrReplaceChild(
                "eye_right",
                CubeListBuilder.create()
                        .texOffs(70, 0).addBox(-2.0F, -2.0F, -2.0F, 3.0F, 4.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-6.6F, -1.2F, -4.6F, 0.0F, 0.22F, 0.0F));

        // Articulated hydro-jet siphon tube at rear collar
        headCore.addOrReplaceChild(
                "siphon_jet",
                CubeListBuilder.create()
                        .texOffs(84, 0).addBox(-2.0F, -2.0F, 0.0F, 4.0F, 4.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, 1.5F, 6.4F, -0.26F, 0.0F, 0.0F));

        // Articulated chitinous abyssal beak jaws
        headCore.addOrReplaceChild(
                "beak_upper",
                CubeListBuilder.create()
                        .texOffs(104, 0).addBox(-3.0F, -1.0F, -4.5F, 6.0F, 3.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, 2.2F, -5.6F, 0.14F, 0.0F, 0.0F));

        headCore.addOrReplaceChild(
                "beak_lower",
                CubeListBuilder.create()
                        .texOffs(56, 8).addBox(-2.5F, 0.0F, -4.2F, 5.0F, 3.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, 4.2F, -5.0F, 0.10F, 0.0F, 0.0F));

        // Towering bioluminescent cephalopod mantle + upper dome
        PartDefinition mantleBase = headCore.addOrReplaceChild(
                "mantle_base",
                CubeListBuilder.create()
                        .texOffs(0, 24).addBox(-8.0F, -12.0F, -8.0F, 16.0F, 12.0F, 16.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, -4.6F, 0.6F, -0.14F, 0.0F, 0.0F));

        PartDefinition mantleDome = mantleBase.addOrReplaceChild(
                "mantle_dome",
                CubeListBuilder.create()
                        .texOffs(64, 16).addBox(-6.0F, -12.0F, -6.0F, 12.0F, 12.0F, 12.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, -11.4F, 0.6F, -0.12F, 0.0F, 0.0F));

        // Sculpted flanking photophore ridge crests
        mantleDome.addOrReplaceChild(
                "mantle_crest_left",
                CubeListBuilder.create()
                        .texOffs(64, 40).addBox(0.0F, -3.0F, -3.0F, 3.0F, 6.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(5.6F, -5.4F, 0.2F, 0.0F, -0.18F, -0.22F));

        mantleDome.addOrReplaceChild(
                "mantle_crest_right",
                CubeListBuilder.create()
                        .texOffs(82, 40).addBox(-3.0F, -3.0F, -3.0F, 3.0F, 6.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-5.6F, -5.4F, 0.2F, 0.0F, 0.18F, 0.22F));

        // Broad undulating cephalopod lateral hydro-fins
        mantleDome.addOrReplaceChild(
                "mantle_fin_left",
                CubeListBuilder.create()
                        .texOffs(0, 52).addBox(0.0F, -1.0F, -4.5F, 12.0F, 2.0F, 9.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(5.8F, -8.8F, 1.0F, 0.10F, -0.26F, -0.28F));

        mantleDome.addOrReplaceChild(
                "mantle_fin_right",
                CubeListBuilder.create()
                        .texOffs(42, 52).addBox(-12.0F, -1.0F, -4.5F, 12.0F, 2.0F, 9.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-5.8F, -8.8F, 1.0F, 0.10F, 0.26F, 0.28F));

        // Imperial Empress Bioluminescent Crown & 3 Diadem Spires
        PartDefinition crownRing = mantleBase.addOrReplaceChild(
                "crown_ring",
                CubeListBuilder.create()
                        .texOffs(84, 52).addBox(-7.0F, -3.0F, -2.0F, 14.0F, 3.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, -9.8F, -6.2F, 0.18F, 0.0F, 0.0F));

        crownRing.addOrReplaceChild(
                "crown_spire_center",
                CubeListBuilder.create()
                        .texOffs(100, 40).addBox(-1.5F, -9.0F, -1.5F, 3.0F, 9.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, -2.6F, -0.2F, 0.10F, 0.0F, 0.0F));

        crownRing.addOrReplaceChild(
                "crown_spire_left",
                CubeListBuilder.create()
                        .texOffs(112, 40).addBox(-1.0F, -8.0F, -1.0F, 2.0F, 8.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(5.2F, -2.4F, 0.2F, 0.06F, -0.18F, 0.24F));

        crownRing.addOrReplaceChild(
                "crown_spire_right",
                CubeListBuilder.create()
                        .texOffs(120, 40).addBox(-1.0F, -8.0F, -1.0F, 2.0F, 8.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-5.2F, -2.4F, 0.2F, 0.06F, 0.18F, -0.24F));

        // 8 Multi-Joint 4-Segment Articulated Tentacles (32 articulated bones + 8 sculpted tip paddles)
        for (int i = 0; i < TENTACLE_COUNT; i++) {
            float rad = TENTACLE_ANGLES_DEG[i] * Mth.DEG_TO_RAD;
            float ax = Mth.sin(rad) * 6.2F;
            float az = -Mth.cos(rad) * 6.2F;
            // Orient local +Z outward radially from collar center
            float outYaw = Mth.PI - rad;

            PartDefinition base = headCore.addOrReplaceChild(
                    "tentacle_" + i + "_base",
                    CubeListBuilder.create()
                            .texOffs(TENTACLE_BASE_UV[i][0], TENTACLE_BASE_UV[i][1])
                            .addBox(-2.0F, -2.0F, 0.0F, 4.0F, 4.0F, 8.0F, CubeDeformation.NONE),
                    PartPose.offsetAndRotation(ax, 3.8F, az, -0.68F, outYaw, 0.0F));

            PartDefinition mid = base.addOrReplaceChild(
                    "tentacle_" + i + "_mid",
                    CubeListBuilder.create()
                            .texOffs(TENTACLE_MID_UV[i][0], TENTACLE_MID_UV[i][1])
                            .addBox(-1.5F, -1.5F, 0.0F, 3.0F, 3.0F, 8.0F, CubeDeformation.NONE),
                    PartPose.offsetAndRotation(0.0F, 0.0F, 7.6F, -0.34F, 0.0F, 0.0F));

            PartDefinition fore = mid.addOrReplaceChild(
                    "tentacle_" + i + "_fore",
                    CubeListBuilder.create()
                            .texOffs(TENTACLE_FORE_UV[i][0], TENTACLE_FORE_UV[i][1])
                            .addBox(-1.0F, -1.0F, 0.0F, 2.0F, 2.0F, 7.0F, CubeDeformation.NONE),
                    PartPose.offsetAndRotation(0.0F, 0.0F, 7.6F, 0.42F, 0.0F, 0.0F));

            fore.addOrReplaceChild(
                    "tentacle_" + i + "_tip",
                    CubeListBuilder.create()
                            .texOffs(TENTACLE_TIP_UV[i][0], TENTACLE_TIP_UV[i][1])
                            .addBox(-1.0F, -0.5F, 0.0F, 2.0F, 1.0F, 7.0F, CubeDeformation.NONE)
                            .texOffs(TENTACLE_PADDLE_UV[i][0], TENTACLE_PADDLE_UV[i][1])
                            .addBox(-2.0F, -0.5F, 3.6F, 4.0F, 1.0F, 3.0F, CubeDeformation.NONE),
                    PartPose.offsetAndRotation(0.0F, 0.0F, 6.6F, 0.36F, 0.0F, 0.0F));
        }

        return LayerDefinition.create(mesh, 128, 128);
    }

    @Override
    public void setupAnim(AbyssalKrakenEmpressRenderState state) {
        super.setupAnim(state);
        this.resetPose();

        float age = Float.isFinite(state.ageInTicks) ? state.ageInTicks : 0.0F;
        float walkSpeed = Float.isFinite(state.walkAnimationSpeed)
                ? Math.clamp(state.walkAnimationSpeed, 0.0F, 1.5F) : 0.0F;
        float windup = Float.isFinite(state.windupProgress) ? Math.clamp(state.windupProgress, 0.0F, 1.0F) : 0.0F;
        float lash = Float.isFinite(state.lashProgress) ? Math.clamp(state.lashProgress, 0.0F, 1.0F) : 0.0F;
        float ink = Float.isFinite(state.inkWaveProgress) ? Math.clamp(state.inkWaveProgress, 0.0F, 1.0F) : 0.0F;
        float orb = Float.isFinite(state.orbBarrageProgress) ? Math.clamp(state.orbBarrageProgress, 0.0F, 1.0F) : 0.0F;
        float roar = Float.isFinite(state.roarProgress) ? Math.clamp(state.roarProgress, 0.0F, 1.0F) : 0.0F;
        float deathFactor = (Float.isFinite(state.deathTime) && state.deathTime > 0.0F)
                ? Math.clamp(state.deathTime / 20.0F, 0.0F, 1.0F) : 0.0F;
        float alive = 1.0F - deathFactor;

        int phase = Math.clamp(state.phase, KrakenEmpressMath.PHASE_1, KrakenEmpressMath.PHASE_3);
        float phaseBoost = 1.0F + (phase - 1) * 0.24F;
        float liquidBoost = state.inLiquid ? 1.22F : 1.0F;

        float lashArc = Mth.sin(lash * Mth.PI) * alive;
        float inkArc = Mth.sin(ink * Mth.PI) * alive;
        float orbArc = Mth.sin(orb * Mth.PI) * alive;
        float roarArc = Mth.sin(roar * Mth.PI) * alive;
        float whirlSpin = state.whirlpoolActive ? alive : 0.0F;
        float tempestBoost = state.tempestActive ? alive : 0.0F;

        // Uniform titanic boss scale around feet anchor
        this.bodyRoot.xScale = TITAN_MODEL_SCALE;
        this.bodyRoot.yScale = TITAN_MODEL_SCALE;
        this.bodyRoot.zScale = TITAN_MODEL_SCALE;

        // Buoyant deep-sea hovering bob, rearing during Tempest/Roar, spinning smoothly on Whirlpool
        float bob = Mth.sin(age * 0.095F * phaseBoost) * (state.inLiquid ? 1.8F : 0.9F);
        this.bodyRoot.y += (bob - roarArc * 2.4F - tempestBoost * 2.6F) * alive + deathFactor * 5.2F;
        this.bodyRoot.xRot = (-roarArc * 0.18F - tempestBoost * 0.22F + inkArc * 0.16F) * alive + deathFactor * 0.35F;
        if (whirlSpin > 0.01F) {
            this.bodyRoot.yRot += (age * 0.38F) * whirlSpin;
        }

        // Subtle head look tracking
        float lookYaw = Float.isFinite(state.yRot) ? Math.clamp(state.yRot, -42.0F, 42.0F) * Mth.DEG_TO_RAD : 0.0F;
        float lookPitch = Float.isFinite(state.xRot) ? Math.clamp(state.xRot, -24.0F, 24.0F) * Mth.DEG_TO_RAD : 0.0F;
        this.headCore.yRot += lookYaw * 0.45F * alive;
        this.headCore.xRot += lookPitch * 0.35F * alive;

        // Rhythmic cephalopod mantle jet-contraction pulse (expands on Ink Wave / Tempest / Windup)
        float mantleBreath = (Mth.sin(age * 0.14F * phaseBoost) * 0.065F
                + windup * 0.12F + inkArc * 0.16F + tempestBoost * 0.14F) * alive;
        this.mantleBase.xScale = 1.0F + mantleBreath;
        this.mantleBase.zScale = 1.0F + mantleBreath;
        this.mantleBase.yScale = 1.0F - mantleBreath * 0.45F;
        this.mantleBase.xRot += (-0.08F * Mth.cos(age * 0.12F) - roarArc * 0.18F + inkArc * 0.14F) * alive;

        this.mantleDome.xScale = 1.0F + mantleBreath * 0.85F;
        this.mantleDome.zScale = 1.0F + mantleBreath * 0.85F;

        // Hydro-fins sweeping gracefully like an abyssal squid/manta
        float finFlap = (Mth.sin(age * 0.18F * phaseBoost * liquidBoost) * 0.34F
                + walkSpeed * 0.18F + tempestBoost * 0.42F + whirlSpin * 0.30F) * alive;
        this.mantleFinLeft.zRot += finFlap;
        this.mantleFinRight.zRot -= finFlap;
        this.mantleFinLeft.yRot -= Mth.cos(age * 0.18F * phaseBoost) * 0.16F * alive;
        this.mantleFinRight.yRot += Mth.cos(age * 0.18F * phaseBoost) * 0.16F * alive;

        // Imperial crown flares subtly during Phase 2/3 & Tempest
        float crownPulse = (Mth.sin(age * 0.15F * phaseBoost) * 0.06F + roarArc * 0.22F + tempestBoost * 0.20F) * alive;
        this.crownSpireCenter.xRot += crownPulse;
        this.crownSpireLeft.zRot += crownPulse * 1.1F;
        this.crownSpireRight.zRot -= crownPulse * 1.1F;

        // Chitinous beak gaping wide on Roar, Ink-Latex Wave, and Orb Barrage
        float beakOpen = (0.06F + Mth.sin(age * 0.16F) * 0.05F
                + windup * 0.35F + inkArc * 0.72F + orbArc * 0.56F + roarArc * 0.78F + tempestBoost * 0.45F) * alive;
        this.beakUpper.xRot -= Math.clamp(beakOpen * 0.45F, 0.0F, 0.48F);
        this.beakLower.xRot += Math.clamp(beakOpen * 0.92F, 0.0F, 0.95F);

        // Propulsion siphon flares during swimming & Ink Wave
        this.siphonJet.xScale = 1.0F + (inkArc * 0.35F + walkSpeed * 0.14F) * alive;
        this.siphonJet.yScale = 1.0F + (inkArc * 0.35F + walkSpeed * 0.14F) * alive;

        // 8 Articulated 4-Joint Tentacles: sweeping sinusoidal propulsion + Lash + Whirlpool + Tempest!
        float tentFreq = (0.14F + (phase - 1) * 0.035F) * liquidBoost;
        float baseAmp = (0.20F + walkSpeed * 0.14F + tempestBoost * 0.30F) * alive;
        for (int i = 0; i < TENTACLE_COUNT; i++) {
            float tPhase = age * tentFreq + i * 0.7854F; // 45-deg progressive wave around all 8 tentacles
            float wave0 = Mth.sin(tPhase);
            float wave1 = Mth.sin(tPhase - 0.75F);
            float wave2 = Mth.sin(tPhase - 1.50F);
            float wave3 = Mth.sin(tPhase - 2.25F);

            // Lash: coil inward on windup, whip violently outward & sideways on lashArc!
            float lashPitch = (lashArc * 0.82F - windup * 0.38F + tempestBoost * 0.48F + orbArc * 0.36F) * alive;
            float lashSweep = (lashArc * 0.65F + whirlSpin * 0.72F) * alive;

            this.tentacleBase[i].xRot += (wave0 * baseAmp + lashPitch) - deathFactor * 0.52F;
            this.tentacleBase[i].yRot += (Mth.cos(tPhase * 0.82F) * baseAmp * 0.75F + lashSweep);

            this.tentacleMid[i].xRot += (wave1 * baseAmp * 1.25F + lashArc * 0.46F + tempestBoost * 0.28F - windup * 0.25F) * alive
                    - deathFactor * 0.35F;
            this.tentacleMid[i].yRot += (Mth.cos(tPhase * 0.82F - 0.70F) * baseAmp * 0.95F + whirlSpin * 0.45F) * alive;

            this.tentacleFore[i].xRot += (wave2 * baseAmp * 1.48F - lashArc * 0.35F + orbArc * 0.25F) * alive;
            this.tentacleFore[i].yRot += (Mth.cos(tPhase * 0.82F - 1.40F) * baseAmp * 1.15F + whirlSpin * 0.35F) * alive;

            this.tentacleTip[i].xRot += (wave3 * baseAmp * 1.72F + lashArc * 0.42F) * alive;
            this.tentacleTip[i].yRot += (Mth.cos(tPhase * 0.82F - 2.10F) * baseAmp * 1.35F) * alive;
        }
    }

    public ModelPart getBodyRoot() {
        return this.bodyRoot;
    }

    public ModelPart getHeadCore() {
        return this.headCore;
    }

    public ModelPart getMantleBase() {
        return this.mantleBase;
    }

    public ModelPart getMantleDome() {
        return this.mantleDome;
    }

    public ModelPart getCrownRing() {
        return this.crownRing;
    }

    public ModelPart getBeakUpper() {
        return this.beakUpper;
    }

    public ModelPart getBeakLower() {
        return this.beakLower;
    }

    public ModelPart getTentacleBase(int idx) {
        return this.tentacleBase[idx];
    }

    public ModelPart getTentacleMid(int idx) {
        return this.tentacleMid[idx];
    }

    public ModelPart getTentacleFore(int idx) {
        return this.tentacleFore[idx];
    }

    public ModelPart getTentacleTip(int idx) {
        return this.tentacleTip[idx];
    }
}
