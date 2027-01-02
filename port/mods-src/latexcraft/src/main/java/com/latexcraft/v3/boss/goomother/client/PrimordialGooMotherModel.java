package com.latexcraft.v3.boss.goomother.client;

import com.latexcraft.v3.boss.goomother.GooMotherIds;
import com.latexcraft.v3.boss.goomother.GooMotherPhaseMath;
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
 * Immense 6-block subterranean boss {@link EntityModel} for Giant Boss #6 —
 * <b>The Primordial Goo-Mother Hive</b> ({@code latexcraft:v3_primordial_goomother}).
 *
 * <p>128x128 zero-overlap Box UV geometry (47 articulated bones rendered at 2.0x scale to stand
 * ~6.0 blocks tall and ~6.5 blocks wide):
 * <ul>
 *   <li>Massive terraced obsidian-goo carapace base, bulbous hive dome, armored buttress ribs,
 *       upper carapace dome, and 4-spined apex spore chimney crown.</li>
 *   <li><b>6 pulsing bioluminescent brood sacs</b> ({@code brood_sac_0..5}) swelling asynchronously
 *       around the carapace and flaring before Brood-Spawn Pods &amp; Acidic Spore Rain.</li>
 *   <li><b>Multi-jaw central maw assembly</b> ({@code maw_collar}, glowing {@code maw_gullet}, and
 *       4 independently hinged fang mandibles: top, bottom, left, right) that flare wide during
 *       Phase 3 Abyssal Maw Gravity Pull.</li>
 *   <li><b>10 articulated 3-segment writhing tendrils</b> ({@code tendril_0..9}, 30 tendril bones:
 *       6 lower seismic floor-eruption tendrils + 4 upper dorsal crown lashers) driven by
 *       multi-harmonic travelling waves across all 3 combat phases.</li>
 * </ul>
 */
public final class PrimordialGooMotherModel extends EntityModel<PrimordialGooMotherRenderState> {

    public static final ModelLayerLocation LAYER_LOCATION = new ModelLayerLocation(
            GooMotherIds.id(GooMotherIds.BOSS_ENTITY_ID), "main");

    public static final Identifier TEXTURE = Identifier.fromNamespaceAndPath(
            GooMotherIds.MOD_ID, "textures/entity/v3/" + GooMotherIds.BOSS_ENTITY_ID + ".png");

    public static final Identifier EMISSIVE_TEXTURE = Identifier.fromNamespaceAndPath(
            GooMotherIds.MOD_ID, "textures/entity/v3/" + GooMotherIds.BOSS_ENTITY_ID + "_emissive.png");

    public static final int BROOD_SAC_COUNT = 6;
    public static final int LOWER_TENDRIL_COUNT = 6;
    public static final int UPPER_TENDRIL_COUNT = 4;
    public static final int TENDRIL_COUNT = GooMotherPhaseMath.TENDRIL_COUNT; // 10
    public static final int SEGMENTS_PER_TENTACLE = 3;

    // 6 Lower Seismic Anchor Tendril radial angles (degrees around Y)
    private static final float[] LOWER_ANGLES_DEG = {-34.0F, 34.0F, -90.0F, 90.0F, -146.0F, 146.0F};
    // 4 Upper Dorsal Crown Lasher Tendril radial angles (degrees around Y)
    private static final float[] UPPER_ANGLES_DEG = {-45.0F, 45.0F, -135.0F, 135.0F};

    private final ModelPart rootGroup;
    private final ModelPart carapaceBase;
    private final ModelPart carapaceDome;
    private final ModelPart carapaceUpperDome;
    private final ModelPart broodCrown;
    private final ModelPart mawCollar;
    private final ModelPart mawGullet;
    private final ModelPart mawJawTop;
    private final ModelPart mawJawBottom;
    private final ModelPart mawJawLeft;
    private final ModelPart mawJawRight;

    private final ModelPart[] broodSacs = new ModelPart[BROOD_SAC_COUNT];
    private final ModelPart[] tendrilBase = new ModelPart[TENDRIL_COUNT];
    private final ModelPart[] tendrilMid = new ModelPart[TENDRIL_COUNT];
    private final ModelPart[] tendrilTip = new ModelPart[TENDRIL_COUNT];

    public PrimordialGooMotherModel(ModelPart root) {
        super(root);
        this.rootGroup = root.getChild("root");
        this.carapaceBase = this.rootGroup.getChild("carapace_base");
        this.carapaceDome = this.carapaceBase.getChild("carapace_dome");
        this.carapaceUpperDome = this.carapaceDome.getChild("carapace_upper_dome");
        this.broodCrown = this.carapaceUpperDome.getChild("brood_crown");

        this.mawCollar = this.carapaceDome.getChild("maw_collar");
        this.mawGullet = this.mawCollar.getChild("maw_gullet");
        this.mawJawTop = this.mawCollar.getChild("maw_jaw_top");
        this.mawJawBottom = this.mawCollar.getChild("maw_jaw_bottom");
        this.mawJawLeft = this.mawCollar.getChild("maw_jaw_left");
        this.mawJawRight = this.mawCollar.getChild("maw_jaw_right");

        for (int i = 0; i < BROOD_SAC_COUNT; i++) {
            this.broodSacs[i] = this.carapaceDome.getChild("brood_sac_" + i);
        }

        for (int i = 0; i < LOWER_TENDRIL_COUNT; i++) {
            this.tendrilBase[i] = this.carapaceBase.getChild("tendril_" + i + "_base");
            this.tendrilMid[i] = this.tendrilBase[i].getChild("tendril_" + i + "_mid");
            this.tendrilTip[i] = this.tendrilMid[i].getChild("tendril_" + i + "_tip");
        }

        for (int k = 0; k < UPPER_TENDRIL_COUNT; k++) {
            int idx = LOWER_TENDRIL_COUNT + k;
            this.tendrilBase[idx] = this.carapaceUpperDome.getChild("tendril_" + idx + "_base");
            this.tendrilMid[idx] = this.tendrilBase[idx].getChild("tendril_" + idx + "_mid");
            this.tendrilTip[idx] = this.tendrilMid[idx].getChild("tendril_" + idx + "_tip");
        }
    }

    public static LayerDefinition createBodyLayer() {
        MeshDefinition mesh = new MeshDefinition();
        PartDefinition rootDef = mesh.getRoot();

        // Ground anchor at Y = 24.0F
        PartDefinition modelRoot = rootDef.addOrReplaceChild(
                "root",
                CubeListBuilder.create(),
                PartPose.offset(0.0F, 24.0F, 0.0F)
        );

        // 1. Broad terraced obsidian-goo pedestal mantle (flush with floor Y = 0 -> world Y = 24)
        PartDefinition carapaceBase = modelRoot.addOrReplaceChild(
                "carapace_base",
                CubeListBuilder.create()
                        .texOffs(0, 0).addBox(-10.0F, -8.0F, -10.0F, 20.0F, 8.0F, 20.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.0F, 0.0F)
        );

        // 2. Massive bulbous obsidian-goo central carapace dome + 4 corner armored buttress plates
        PartDefinition carapaceDome = carapaceBase.addOrReplaceChild(
                "carapace_dome",
                CubeListBuilder.create()
                        .texOffs(0, 28).addBox(-9.0F, -14.0F, -9.0F, 18.0F, 14.0F, 18.0F, CubeDeformation.NONE)
                        .texOffs(56, 60).addBox(-10.6F, -12.0F, -7.5F, 4.0F, 10.0F, 4.0F, CubeDeformation.NONE)
                        .texOffs(56, 60).mirror(true).addBox(6.6F, -12.0F, -7.5F, 4.0F, 10.0F, 4.0F, CubeDeformation.NONE).mirror(false)
                        .texOffs(56, 60).addBox(-10.6F, -12.0F, 3.5F, 4.0F, 10.0F, 4.0F, CubeDeformation.NONE)
                        .texOffs(56, 60).mirror(true).addBox(6.6F, -12.0F, 3.5F, 4.0F, 10.0F, 4.0F, CubeDeformation.NONE).mirror(false),
                PartPose.offset(0.0F, -8.0F, 0.0F)
        );

        // 3. Bulbous upper hive dome
        PartDefinition carapaceUpperDome = carapaceDome.addOrReplaceChild(
                "carapace_upper_dome",
                CubeListBuilder.create()
                        .texOffs(0, 60).addBox(-7.0F, -10.0F, -7.0F, 14.0F, 10.0F, 14.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -14.0F, 0.0F)
        );

        // 4. Apex brood crown + central glowing spore vent + 4 radial obsidian horn spires
        carapaceUpperDome.addOrReplaceChild(
                "brood_crown",
                CubeListBuilder.create()
                        .texOffs(80, 0).addBox(-5.0F, -8.0F, -5.0F, 10.0F, 8.0F, 10.0F, CubeDeformation.NONE)
                        .texOffs(80, 18).addBox(-3.0F, -13.0F, -3.0F, 6.0F, 6.0F, 6.0F, CubeDeformation.NONE)
                        .texOffs(104, 18).addBox(-6.4F, -15.0F, -1.5F, 3.0F, 9.0F, 3.0F, CubeDeformation.NONE)
                        .texOffs(104, 18).mirror(true).addBox(3.4F, -15.0F, -1.5F, 3.0F, 9.0F, 3.0F, CubeDeformation.NONE).mirror(false)
                        .texOffs(104, 18).addBox(-1.5F, -15.0F, -6.4F, 3.0F, 9.0F, 3.0F, CubeDeformation.NONE)
                        .texOffs(104, 18).addBox(-1.5F, -15.0F, 3.4F, 3.0F, 9.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -10.0F, 0.0F)
        );

        // 5. Multi-Jaw Central Maw Assembly mounted prominently on the front carapace face
        PartDefinition mawCollar = carapaceDome.addOrReplaceChild(
                "maw_collar",
                CubeListBuilder.create()
                        .texOffs(72, 41).addBox(-6.0F, -5.0F, -5.0F, 12.0F, 8.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -6.2F, -8.2F)
        );

        // Pulsing bioluminescent abyssal gullet inside the central maw
        mawCollar.addOrReplaceChild(
                "maw_gullet",
                CubeListBuilder.create()
                        .texOffs(80, 30).addBox(-4.0F, -3.5F, -2.6F, 8.0F, 7.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.5F, -2.8F)
        );

        // 4 Radially Hinged Toothed Obsidian Jaws (top, bottom, left, right)
        mawCollar.addOrReplaceChild(
                "maw_jaw_top",
                CubeListBuilder.create()
                        .texOffs(72, 55).addBox(-5.0F, -3.0F, -6.0F, 10.0F, 3.0F, 6.0F, CubeDeformation.NONE)
                        .texOffs(80, 91).addBox(-3.6F, -0.2F, -5.6F, 2.0F, 3.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(80, 91).addBox(1.6F, -0.2F, -5.6F, 2.0F, 3.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, -2.6F, -3.6F, -0.14F, 0.0F, 0.0F)
        );

        mawCollar.addOrReplaceChild(
                "maw_jaw_bottom",
                CubeListBuilder.create()
                        .texOffs(72, 64).addBox(-5.0F, 0.0F, -6.0F, 10.0F, 3.0F, 6.0F, CubeDeformation.NONE)
                        .texOffs(80, 91).addBox(-3.6F, -2.8F, -5.6F, 2.0F, 3.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(80, 91).addBox(1.6F, -2.8F, -5.6F, 2.0F, 3.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, 3.0F, -3.6F, 0.18F, 0.0F, 0.0F)
        );

        mawCollar.addOrReplaceChild(
                "maw_jaw_left",
                CubeListBuilder.create()
                        .texOffs(104, 55).addBox(0.0F, -4.0F, -6.0F, 3.0F, 8.0F, 6.0F, CubeDeformation.NONE)
                        .texOffs(80, 91).addBox(-1.6F, -1.5F, -5.6F, 2.0F, 3.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(4.6F, 0.2F, -3.6F, 0.0F, -0.16F, 0.0F)
        );

        mawCollar.addOrReplaceChild(
                "maw_jaw_right",
                CubeListBuilder.create()
                        .texOffs(104, 69).addBox(-3.0F, -4.0F, -6.0F, 3.0F, 8.0F, 6.0F, CubeDeformation.NONE)
                        .texOffs(80, 91).addBox(-0.4F, -1.5F, -5.6F, 2.0F, 3.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-4.6F, 0.2F, -3.6F, 0.0F, 0.16F, 0.0F)
        );

        // 6. Six Pulsing Bioluminescent Brood Sacs nestled around the bulbous carapace
        float[][] sacPos = {
                {-9.2F, -11.8F, -3.2F},
                { 9.2F, -11.8F, -3.2F},
                {-9.6F,  -8.4F,  4.2F},
                { 9.6F,  -8.4F,  4.2F},
                {-4.8F, -12.6F,  9.2F},
                { 4.8F, -12.6F,  9.2F}
        };
        float[][] sacRot = {
                { 0.10F,  0.30F, -0.32F},
                { 0.10F, -0.30F,  0.32F},
                {-0.12F, -0.22F, -0.40F},
                {-0.12F,  0.22F,  0.40F},
                {-0.36F,  0.18F, -0.18F},
                {-0.36F, -0.18F,  0.18F}
        };
        for (int i = 0; i < BROOD_SAC_COUNT; i++) {
            boolean magentaDominant = (i % 2) == 0;
            int sacU = magentaDominant ? 0 : 24;
            int capU = magentaDominant ? 48 : 64;
            carapaceDome.addOrReplaceChild(
                    "brood_sac_" + i,
                    CubeListBuilder.create()
                            .texOffs(sacU, 84).addBox(-3.0F, -3.5F, -3.0F, 6.0F, 7.0F, 6.0F, CubeDeformation.NONE)
                            .texOffs(capU, 84).addBox(-2.0F, -5.2F, -2.0F, 4.0F, 3.0F, 4.0F, CubeDeformation.NONE),
                    PartPose.offsetAndRotation(
                            sacPos[i][0], sacPos[i][1], sacPos[i][2],
                            sacRot[i][0], sacRot[i][1], sacRot[i][2]
                    )
            );
        }

        // 7. Six Massive Lower Seismic Anchor / Floor-Eruption Tendrils (tendril_0..5 -> 18 bones)
        for (int i = 0; i < LOWER_TENDRIL_COUNT; i++) {
            float rad = LOWER_ANGLES_DEG[i] * Mth.DEG_TO_RAD;
            float ox = Mth.sin(rad) * 10.2F;
            float oz = -Mth.cos(rad) * 10.2F;
            boolean magenta = (i % 2) == 0;
            int baseU = magenta ? 0 : 16;
            int midU = magenta ? 32 : 44;
            int tipU = magenta ? 56 : 64;

            PartDefinition tb = carapaceBase.addOrReplaceChild(
                    "tendril_" + i + "_base",
                    CubeListBuilder.create()
                            .texOffs(baseU, 98).addBox(-2.0F, -10.0F, -2.0F, 4.0F, 10.0F, 4.0F, CubeDeformation.NONE),
                    PartPose.offsetAndRotation(ox, -4.5F, oz, -0.92F, -rad, 0.0F)
            );
            PartDefinition tm = tb.addOrReplaceChild(
                    "tendril_" + i + "_mid",
                    CubeListBuilder.create()
                            .texOffs(midU, 98).addBox(-1.5F, -10.0F, -1.5F, 3.0F, 10.0F, 3.0F, CubeDeformation.NONE),
                    PartPose.offsetAndRotation(0.0F, -9.5F, 0.0F, -0.62F, 0.0F, 0.0F)
            );
            tm.addOrReplaceChild(
                    "tendril_" + i + "_tip",
                    CubeListBuilder.create()
                            .texOffs(tipU, 98).addBox(-1.0F, -9.0F, -1.0F, 2.0F, 9.0F, 2.0F, CubeDeformation.NONE),
                    PartPose.offsetAndRotation(0.0F, -9.5F, 0.0F, -0.44F, 0.0F, 0.0F)
            );
        }

        // 8. Four Towering Upper Dorsal Crown Lasher Tendrils (tendril_6..9 -> 12 bones; 30 total!)
        for (int k = 0; k < UPPER_TENDRIL_COUNT; k++) {
            int idx = LOWER_TENDRIL_COUNT + k;
            float rad = UPPER_ANGLES_DEG[k] * Mth.DEG_TO_RAD;
            float ox = Mth.sin(rad) * 6.8F;
            float oz = -Mth.cos(rad) * 6.8F;
            boolean magenta = (k % 2) == 0;
            int baseU = magenta ? 72 : 84;
            int midU = magenta ? 96 : 104;

            PartDefinition tb = carapaceUpperDome.addOrReplaceChild(
                    "tendril_" + idx + "_base",
                    CubeListBuilder.create()
                            .texOffs(baseU, 98).addBox(-1.5F, -9.0F, -1.5F, 3.0F, 9.0F, 3.0F, CubeDeformation.NONE),
                    PartPose.offsetAndRotation(ox, -8.5F, oz, -0.44F, -rad, 0.0F)
            );
            PartDefinition tm = tb.addOrReplaceChild(
                    "tendril_" + idx + "_mid",
                    CubeListBuilder.create()
                            .texOffs(midU, 98).addBox(-1.0F, -9.0F, -1.0F, 2.0F, 9.0F, 2.0F, CubeDeformation.NONE),
                    PartPose.offsetAndRotation(0.0F, -8.5F, 0.0F, 0.48F, 0.0F, 0.0F)
            );
            tm.addOrReplaceChild(
                    "tendril_" + idx + "_tip",
                    CubeListBuilder.create()
                            .texOffs(112, 98).addBox(-1.5F, -6.0F, -1.5F, 3.0F, 6.0F, 3.0F, CubeDeformation.NONE),
                    PartPose.offsetAndRotation(0.0F, -8.5F, 0.0F, 0.46F, 0.0F, 0.0F)
            );
        }

        return LayerDefinition.create(mesh, 128, 128);
    }

    @Override
    public void setupAnim(PrimordialGooMotherRenderState state) {
        super.setupAnim(state);
        this.resetPose();

        float age = Float.isFinite(state.ageInTicks) ? state.ageInTicks : 0.0F;
        float walkPos = Float.isFinite(state.walkAnimationPos) ? state.walkAnimationPos : 0.0F;
        float walkSpeed = Float.isFinite(state.walkAnimationSpeed)
                ? Math.clamp(state.walkAnimationSpeed, 0.0F, 1.0F) : 0.0F;
        float deathFactor = (Float.isFinite(state.deathTime) && state.deathTime > 0.0F)
                ? Math.clamp(state.deathTime / 20.0F, 0.0F, 1.0F) : 0.0F;
        float alive = 1.0F - deathFactor;

        int phase = Math.clamp(state.phaseIndex, GooMotherPhaseMath.PHASE_1, GooMotherPhaseMath.PHASE_3);
        float phaseTempo = 1.0F + (phase - 1) * 0.24F + (state.rampageActive ? 0.35F : 0.0F);

        float windup = Float.isFinite(state.windupProgress) ? Math.clamp(state.windupProgress, 0.0F, 1.0F) * alive : 0.0F;
        float eruption = Float.isFinite(state.eruptionProgress)
                ? Mth.sin(Math.clamp(state.eruptionProgress, 0.0F, 1.0F) * Mth.PI) * alive : 0.0F;
        float floodwave = Float.isFinite(state.floodwaveProgress)
                ? Mth.sin(Math.clamp(state.floodwaveProgress, 0.0F, 1.0F) * Mth.PI) * alive : 0.0F;
        float broodPod = Float.isFinite(state.broodPodProgress)
                ? Mth.sin(Math.clamp(state.broodPodProgress, 0.0F, 1.0F) * Mth.PI) * alive : 0.0F;
        float sporeRain = Float.isFinite(state.sporeRainProgress)
                ? Mth.sin(Math.clamp(state.sporeRainProgress, 0.0F, 1.0F) * Mth.PI) * alive : 0.0F;
        float roar = Float.isFinite(state.roarProgress)
                ? Mth.sin(Math.clamp(state.roarProgress, 0.0F, 1.0F) * Mth.PI) * alive : 0.0F;
        float gravityPull = state.gravityPullActive ? alive : 0.0F;

        // 1. Monolithic cavern hive breathing, seismic heave & squat/slam kinematics
        float breathe = Mth.sin(age * 0.09F * phaseTempo) * 0.045F * alive;
        this.carapaceDome.xScale = 1.0F + breathe + floodwave * 0.14F + broodPod * 0.10F - gravityPull * 0.05F;
        this.carapaceDome.yScale = 1.0F - breathe * 0.65F - windup * 0.10F + eruption * 0.12F + roar * 0.10F;
        this.carapaceDome.zScale = 1.0F + breathe + floodwave * 0.14F + broodPod * 0.10F - gravityPull * 0.05F;
        this.carapaceDome.zRot += Mth.sin(walkPos * 0.45F) * 0.06F * walkSpeed * alive;
        this.carapaceUpperDome.y += (Mth.sin(age * 0.12F * phaseTempo) * 0.55F - roar * 1.4F + sporeRain * 0.85F) * alive;
        this.broodCrown.yRot += age * (0.012F * phaseTempo + (gravityPull * 0.04F)) * alive;
        this.broodCrown.yScale = 1.0F + (sporeRain * 0.22F + roar * 0.14F);

        // 2. Multi-Jaw Central Maw tracking, chomping, roar & Abyssal Gravity Pull vacuum flare
        float lookYaw = Float.isFinite(state.yRot) ? Math.clamp(state.yRot, -35.0F, 35.0F) * Mth.DEG_TO_RAD : 0.0F;
        float lookPitch = Float.isFinite(state.xRot) ? Math.clamp(state.xRot, -25.0F, 25.0F) * Mth.DEG_TO_RAD : 0.0F;
        this.mawCollar.yRot = lookYaw * 0.55F * alive;
        this.mawCollar.xRot = lookPitch * 0.45F * alive;

        float jawChomp = (0.08F + Math.max(0.0F, Mth.sin(age * 0.16F * phaseTempo)) * 0.12F
                + roar * 0.55F + floodwave * 0.34F + gravityPull * 0.72F + Mth.sin(age * 0.85F) * 0.08F * gravityPull) * alive;
        this.mawJawTop.xRot -= jawChomp;
        this.mawJawBottom.xRot += jawChomp;
        this.mawJawLeft.yRot -= jawChomp * 0.92F;
        this.mawJawRight.yRot += jawChomp * 0.92F;

        float gulletPulse = 1.0F + (0.08F * Mth.sin(age * 0.24F * phaseTempo) + gravityPull * 0.26F + roar * 0.18F) * alive;
        this.mawGullet.xScale = gulletPulse;
        this.mawGullet.yScale = gulletPulse;

        // 3. Six Pulsing Bioluminescent Brood Sacs (asynchronous organic throbbing)
        for (int i = 0; i < BROOD_SAC_COUNT; i++) {
            float p = Mth.sin(age * (0.14F * phaseTempo) + i * 1.05F);
            float swell = 1.0F + (0.08F * p + broodPod * 0.28F + sporeRain * 0.20F + floodwave * 0.16F) * alive;
            this.broodSacs[i].xScale = swell;
            this.broodSacs[i].yScale = 1.0F + (0.06F * -p + broodPod * 0.22F + sporeRain * 0.18F) * alive;
            this.broodSacs[i].zScale = swell;
        }

        // 4. Six Lower Seismic Anchor / Floor-Eruption Tendrils (tendril_0..5)
        float waveRate = 0.16F * phaseTempo + (gravityPull * 0.14F);
        for (int i = 0; i < LOWER_TENDRIL_COUNT; i++) {
            float phaseOff = age * waveRate + i * 1.047F + walkPos * 0.50F * walkSpeed;
            float w1 = Mth.sin(phaseOff) * (0.16F + walkSpeed * 0.20F) * alive;
            float w2 = Mth.sin(phaseOff - 0.95F) * (0.24F + walkSpeed * 0.22F) * alive;
            float w3 = Mth.sin(phaseOff - 1.90F) * (0.34F + walkSpeed * 0.25F) * alive;

            // Coil upward on windup, slam down into cavern floor on eruption, sweep outward on floodwave!
            this.tendrilBase[i].xRot += w1 + windup * 0.52F - eruption * 0.68F + floodwave * 0.26F;
            this.tendrilBase[i].zRot += Mth.cos(phaseOff) * (0.14F + gravityPull * 0.22F) * alive;
            this.tendrilMid[i].xRot += w2 + windup * 0.34F - eruption * 0.48F;
            this.tendrilMid[i].zRot += Mth.cos(phaseOff - 0.85F) * 0.18F * alive;
            this.tendrilTip[i].xRot += w3 - eruption * 0.38F + gravityPull * 0.24F;
            this.tendrilTip[i].zRot += Mth.cos(phaseOff - 1.70F) * 0.24F * alive;
        }

        // 5. Four Towering Upper Dorsal Crown Lasher Tendrils (tendril_6..9)
        for (int k = 0; k < UPPER_TENDRIL_COUNT; k++) {
            int idx = LOWER_TENDRIL_COUNT + k;
            float phaseOff = age * (waveRate * 1.18F) + k * 1.57F;
            float s1 = Mth.sin(phaseOff) * 0.22F * alive;
            float s2 = Mth.sin(phaseOff - 1.05F) * 0.32F * alive;
            float s3 = Mth.sin(phaseOff - 2.10F) * 0.42F * alive;

            this.tendrilBase[idx].xRot += s1 - windup * 0.46F + eruption * 0.96F + sporeRain * 0.32F;
            this.tendrilBase[idx].zRot += Mth.cos(phaseOff) * (0.20F + roar * 0.28F + gravityPull * 0.34F) * alive;
            this.tendrilMid[idx].xRot += s2 - windup * 0.28F + eruption * 0.46F + gravityPull * 0.35F;
            this.tendrilMid[idx].zRot += Mth.cos(phaseOff - 0.90F) * 0.24F * alive;
            this.tendrilTip[idx].xRot += s3 + floodwave * 0.38F;
            this.tendrilTip[idx].zRot += Mth.cos(phaseOff - 1.80F) * 0.30F * alive;
        }

        // 6. Dramatic collapsing brood-hive melt on defeat
        if (deathFactor > 0.001F) {
            float ease = deathFactor * deathFactor * (3.0F - 2.0F * deathFactor);
            this.carapaceBase.yScale = 1.0F - 0.42F * ease;
            this.carapaceDome.yScale = 1.0F - 0.55F * ease;
            this.carapaceDome.xScale = 1.0F + 0.32F * ease;
            this.carapaceDome.zScale = 1.0F + 0.32F * ease;
            this.mawJawTop.xRot -= 0.45F * ease;
            this.mawJawBottom.xRot += 0.45F * ease;
            for (int i = 0; i < TENDRIL_COUNT; i++) {
                this.tendrilBase[i].xRot -= 0.58F * ease;
                this.tendrilMid[i].xRot -= 0.35F * ease;
            }
        }
    }
}
