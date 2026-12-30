package com.latexcraft.v2.mob.v3.boss.client;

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
 * Towering eldritch glossy-obsidian MC 26.4 {@link EntityModel} for Boss 1
 * {@code latexcraft:abyssal_tentacle_sovereign} (128x128 zero-overlap Box UV).
 *
 * <p>Features a sculpted obsidian sovereign torso with glowing eldritch chest core, horned
 * rose-crystal sovereign crown, articulated snapping jaw, clawed arms, and <b>8 massive articulated
 * 3-segment tentacles (24 tentacle bones)</b> animated via multi-harmonic travelling-wave
 * kinematics across Phase 1 &amp; Phase 2 combat states.
 */
public final class AbyssalTentacleSovereignModel
        extends EntityModel<AbyssalTentacleSovereignRenderState> {

    public static final ModelLayerLocation LAYER_LOCATION = new ModelLayerLocation(
            Identifier.fromNamespaceAndPath("latexcraft", "abyssal_tentacle_sovereign"), "main");

    public static final Identifier TEXTURE = Identifier.fromNamespaceAndPath(
            "latexcraft", "textures/entity/v3/abyssal_tentacle_sovereign.png");
    public static final Identifier EMISSIVE_TEXTURE = Identifier.fromNamespaceAndPath(
            "latexcraft", "textures/entity/v3/abyssal_tentacle_sovereign_eyes.png");

    public static final int TENTACLE_COUNT = 8;
    public static final int SEGMENTS_PER_TENTACLE = 3;

    private final ModelPart pelvis;
    private final ModelPart torso;
    private final ModelPart neck;
    private final ModelPart head;
    private final ModelPart jaw;
    private final ModelPart crownHornRight;
    private final ModelPart crownHornLeft;
    private final ModelPart rightArm;
    private final ModelPart rightForearm;
    private final ModelPart leftArm;
    private final ModelPart leftForearm;

    private final ModelPart[] tentacleBase = new ModelPart[TENTACLE_COUNT];
    private final ModelPart[] tentacleMid = new ModelPart[TENTACLE_COUNT];
    private final ModelPart[] tentacleTip = new ModelPart[TENTACLE_COUNT];

    public AbyssalTentacleSovereignModel(ModelPart root) {
        super(root);
        ModelPart modelRoot = root.getChild("root");
        this.pelvis = modelRoot.getChild("pelvis");
        this.torso = this.pelvis.getChild("torso");
        this.neck = this.torso.getChild("neck");
        this.head = this.neck.getChild("head");
        this.jaw = this.head.getChild("jaw");
        this.crownHornRight = this.head.getChild("crown_horn_right");
        this.crownHornLeft = this.head.getChild("crown_horn_left");
        this.rightArm = this.torso.getChild("right_arm");
        this.rightForearm = this.rightArm.getChild("right_forearm");
        this.leftArm = this.torso.getChild("left_arm");
        this.leftForearm = this.leftArm.getChild("left_forearm");

        for (int i = 0; i < 4; i++) {
            String baseName = "tentacle_" + i + "_base";
            this.tentacleBase[i] = this.pelvis.getChild(baseName);
            this.tentacleMid[i] = this.tentacleBase[i].getChild("tentacle_" + i + "_mid");
            this.tentacleTip[i] = this.tentacleMid[i].getChild("tentacle_" + i + "_tip");
        }
        for (int i = 4; i < TENTACLE_COUNT; i++) {
            String baseName = "tentacle_" + i + "_base";
            this.tentacleBase[i] = this.torso.getChild(baseName);
            this.tentacleMid[i] = this.tentacleBase[i].getChild("tentacle_" + i + "_mid");
            this.tentacleTip[i] = this.tentacleMid[i].getChild("tentacle_" + i + "_tip");
        }
    }

    public static LayerDefinition createBodyLayer() {
        MeshDefinition mesh = new MeshDefinition();
        PartDefinition rootDef = mesh.getRoot();

        PartDefinition modelRoot = rootDef.addOrReplaceChild("root",
                CubeListBuilder.create(),
                PartPose.offset(0.0F, 24.0F, 0.0F));

        // Floating sovereign eldritch mantle skirt core (Y = 24 - 18 = 6 -> 18px above floor)
        PartDefinition pelvis = modelRoot.addOrReplaceChild("pelvis",
                CubeListBuilder.create()
                        .texOffs(49, 0).addBox(-6.0F, -4.0F, -5.0F, 12.0F, 8.0F, 10.0F, CubeDeformation.NONE)
                        .texOffs(35, 94).addBox(-3.0F, -3.0F, -6.1F, 6.0F, 7.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -18.0F, 0.0F));

        // Broad armored obsidian torso + royal collar + glowing eldritch sternum core + dorsal crystal crest
        PartDefinition torso = pelvis.addOrReplaceChild("torso",
                CubeListBuilder.create()
                        .texOffs(0, 0).addBox(-7.0F, -14.0F, -5.0F, 14.0F, 14.0F, 10.0F, CubeDeformation.NONE)
                        .texOffs(37, 25).addBox(-9.0F, -16.0F, -6.0F, 18.0F, 4.0F, 12.0F, CubeDeformation.NONE)
                        .texOffs(18, 94).addBox(-3.0F, -10.0F, -6.8F, 6.0F, 6.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(85, 58).addBox(-2.0F, -12.0F, 5.1F, 4.0F, 10.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -4.0F, 0.0F));

        PartDefinition neck = torso.addOrReplaceChild("neck",
                CubeListBuilder.create()
                        .texOffs(104, 71).addBox(-3.0F, -4.0F, -3.0F, 6.0F, 4.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -16.0F, 0.0F));

        // Sovereign helm + rose-crystal diadem & spires (strictly non-overlapping Y intervals!)
        PartDefinition head = neck.addOrReplaceChild("head",
                CubeListBuilder.create()
                        .texOffs(0, 25).addBox(-4.5F, -9.0F, -4.5F, 9.0F, 9.0F, 9.0F, CubeDeformation.NONE)
                        .texOffs(17, 44).addBox(-5.0F, -11.0F, -5.0F, 10.0F, 2.0F, 10.0F, CubeDeformation.NONE)
                        .texOffs(0, 83).addBox(-1.5F, -18.0F, -4.5F, 3.0F, 7.0F, 3.0F, CubeDeformation.NONE)
                        .texOffs(75, 94).addBox(-3.6F, -15.0F, 2.2F, 2.0F, 4.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(84, 94).addBox(1.6F, -15.0F, 2.2F, 2.0F, 4.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -4.0F, 0.0F));

        head.addOrReplaceChild("crown_horn_right",
                CubeListBuilder.create()
                        .texOffs(98, 58).addBox(-1.5F, -8.0F, -1.5F, 3.0F, 8.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-4.6F, -11.0F, -0.5F, -0.20F, 0.0F, -0.38F));

        head.addOrReplaceChild("crown_horn_left",
                CubeListBuilder.create()
                        .texOffs(111, 58).addBox(-1.5F, -8.0F, -1.5F, 3.0F, 8.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(4.6F, -11.0F, -0.5F, -0.20F, 0.0F, 0.38F));

        head.addOrReplaceChild("jaw",
                CubeListBuilder.create()
                        .texOffs(50, 94).addBox(-3.5F, 0.0F, -4.6F, 7.0F, 2.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -0.8F, -0.2F));

        // Armored sovereign arms + elongated obsidian claw blades
        PartDefinition rArm = torso.addOrReplaceChild("right_arm",
                CubeListBuilder.create()
                        .texOffs(58, 44).addBox(-3.0F, -2.5F, -3.5F, 5.0F, 5.0F, 7.0F, CubeDeformation.NONE)
                        .texOffs(108, 44).addBox(-2.0F, 2.5F, -2.0F, 4.0F, 8.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-10.2F, -13.0F, 0.0F, -0.14F, 0.0F, 0.14F));
        rArm.addOrReplaceChild("right_forearm",
                CubeListBuilder.create()
                        .texOffs(98, 25).addBox(-2.0F, 0.0F, -2.0F, 4.0F, 9.0F, 4.0F, CubeDeformation.NONE)
                        .texOffs(49, 83).addBox(-1.0F, 9.0F, -2.4F, 2.0F, 5.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, 10.5F, 0.0F, -0.34F, 0.0F, 0.0F));

        PartDefinition lArm = torso.addOrReplaceChild("left_arm",
                CubeListBuilder.create()
                        .texOffs(83, 44).addBox(-2.0F, -2.5F, -3.5F, 5.0F, 5.0F, 7.0F, CubeDeformation.NONE)
                        .texOffs(0, 58).addBox(-2.0F, 2.5F, -2.0F, 4.0F, 8.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(10.2F, -13.0F, 0.0F, -0.14F, 0.0F, -0.14F));
        lArm.addOrReplaceChild("left_forearm",
                CubeListBuilder.create()
                        .texOffs(0, 44).addBox(-2.0F, 0.0F, -2.0F, 4.0F, 9.0F, 4.0F, CubeDeformation.NONE)
                        .texOffs(62, 83).addBox(-1.0F, 9.0F, -2.4F, 2.0F, 5.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, 10.5F, 0.0F, -0.34F, 0.0F, 0.0F));

        // 4 Massive Lower Sovereign Skirt Tentacles (tentacle_0..3 -> 12 bones)
        float[][] lowerOffsets = {
                {-5.4F, 3.2F, -4.2F},
                { 5.4F, 3.2F, -4.2F},
                {-5.4F, 3.2F,  4.2F},
                { 5.4F, 3.2F,  4.2F}
        };
        float[][] lowerRots = {
                {-0.32F,  0.48F,  0.34F},
                {-0.32F, -0.48F, -0.34F},
                { 0.36F, -0.48F,  0.38F},
                { 0.36F,  0.48F, -0.38F}
        };
        int[][] lowerBaseUv = {{17, 58}, {34, 58}, {51, 58}, {68, 58}};
        int[][] lowerMidUv  = {{ 0, 71}, {13, 71}, {26, 71}, {39, 71}};
        int[][] lowerTipUv  = {{75, 83}, {84, 83}, {93, 83}, {102, 83}};

        for (int i = 0; i < 4; i++) {
            float sgn = (i % 2 == 0) ? 1.0F : -1.0F;
            PartDefinition tb = pelvis.addOrReplaceChild("tentacle_" + i + "_base",
                    CubeListBuilder.create()
                            .texOffs(lowerBaseUv[i][0], lowerBaseUv[i][1])
                            .addBox(-2.0F, 0.0F, -2.0F, 4.0F, 8.0F, 4.0F, CubeDeformation.NONE),
                    PartPose.offsetAndRotation(
                            lowerOffsets[i][0], lowerOffsets[i][1], lowerOffsets[i][2],
                            lowerRots[i][0], lowerRots[i][1], lowerRots[i][2]));
            PartDefinition tm = tb.addOrReplaceChild("tentacle_" + i + "_mid",
                    CubeListBuilder.create()
                            .texOffs(lowerMidUv[i][0], lowerMidUv[i][1])
                            .addBox(-1.5F, 0.0F, -1.5F, 3.0F, 8.0F, 3.0F, CubeDeformation.NONE),
                    PartPose.offsetAndRotation(0.0F, 8.0F, 0.0F, 0.16F, 0.0F, sgn * 0.24F));
            tm.addOrReplaceChild("tentacle_" + i + "_tip",
                    CubeListBuilder.create()
                            .texOffs(lowerTipUv[i][0], lowerTipUv[i][1])
                            .addBox(-1.0F, 0.0F, -1.0F, 2.0F, 7.0F, 2.0F, CubeDeformation.NONE),
                    PartPose.offsetAndRotation(0.0F, 8.0F, 0.0F, 0.24F, 0.0F, sgn * 0.28F));
        }

        // 4 Massive Upper Dorsal Halo Strike Tentacles (tentacle_4..7 -> 12 bones, 24 total!)
        float[][] upperOffsets = {
                {-6.0F, -12.5F, 4.8F},
                { 6.0F, -12.5F, 4.8F},
                {-5.2F,  -6.5F, 5.0F},
                { 5.2F,  -6.5F, 5.0F}
        };
        float[][] upperRots = {
                {-0.46F,  0.22F, -0.52F},
                {-0.46F, -0.22F,  0.52F},
                {-0.72F,  0.34F, -0.82F},
                {-0.72F, -0.34F,  0.82F}
        };
        int[][] upperBaseUv = {{52, 71}, {65, 71}, {78, 71}, {91, 71}};
        int[][] upperMidUv  = {{13, 83}, {22, 83}, {31, 83}, {40, 83}};
        int[][] upperTipUv  = {{111, 83}, {120, 83}, {0, 94}, {9, 94}};

        for (int k = 0; k < 4; k++) {
            int idx = 4 + k;
            float sgn = (k % 2 == 0) ? -1.0F : 1.0F;
            PartDefinition tb = torso.addOrReplaceChild("tentacle_" + idx + "_base",
                    CubeListBuilder.create()
                            .texOffs(upperBaseUv[k][0], upperBaseUv[k][1])
                            .addBox(-1.5F, -8.0F, -1.5F, 3.0F, 8.0F, 3.0F, CubeDeformation.NONE),
                    PartPose.offsetAndRotation(
                            upperOffsets[k][0], upperOffsets[k][1], upperOffsets[k][2],
                            upperRots[k][0], upperRots[k][1], upperRots[k][2]));
            PartDefinition tm = tb.addOrReplaceChild("tentacle_" + idx + "_mid",
                    CubeListBuilder.create()
                            .texOffs(upperMidUv[k][0], upperMidUv[k][1])
                            .addBox(-1.0F, -8.0F, -1.0F, 2.0F, 8.0F, 2.0F, CubeDeformation.NONE),
                    PartPose.offsetAndRotation(0.0F, -8.0F, 0.0F, 0.42F, 0.0F, sgn * 0.22F));
            tm.addOrReplaceChild("tentacle_" + idx + "_tip",
                    CubeListBuilder.create()
                            .texOffs(upperTipUv[k][0], upperTipUv[k][1])
                            .addBox(-1.0F, -7.0F, -1.0F, 2.0F, 7.0F, 2.0F, CubeDeformation.NONE),
                    PartPose.offsetAndRotation(0.0F, -8.0F, 0.0F, 0.48F, 0.0F, sgn * 0.16F));
        }

        return LayerDefinition.create(mesh, 128, 128);
    }

    @Override
    public void setupAnim(AbyssalTentacleSovereignRenderState state) {
        super.setupAnim(state);
        this.resetPose();

        float age = Float.isFinite(state.ageInTicks) ? state.ageInTicks : 0.0F;
        float walkPos = Float.isFinite(state.walkAnimationPos) ? state.walkAnimationPos : 0.0F;
        float walkSpeed = Float.isFinite(state.walkAnimationSpeed)
                ? Math.clamp(state.walkAnimationSpeed, 0.0F, 1.0F) : 0.0F;
        float deathFactor = (Float.isFinite(state.deathTime) && state.deathTime > 0.0F)
                ? Math.clamp(state.deathTime / 20.0F, 0.0F, 1.0F) : 0.0F;
        float alive = 1.0F - deathFactor;

        float windup = Float.isFinite(state.windupProgress) ? Math.clamp(state.windupProgress, 0.0F, 1.0F) * alive : 0.0F;
        float slam = Float.isFinite(state.slamProgress)
                ? Mth.sin(Math.clamp(state.slamProgress, 0.0F, 1.0F) * Mth.PI) * alive : 0.0F;
        float pulse = Float.isFinite(state.pulseProgress)
                ? Mth.sin(Math.clamp(state.pulseProgress, 0.0F, 1.0F) * Mth.PI) * alive : 0.0F;
        float shockwave = Float.isFinite(state.shockwaveProgress)
                ? Mth.sin(Math.clamp(state.shockwaveProgress, 0.0F, 1.0F) * Mth.PI) * alive : 0.0F;
        float roar = Float.isFinite(state.roarProgress)
                ? Mth.sin(Math.clamp(state.roarProgress, 0.0F, 1.0F) * Mth.PI) * alive : 0.0F;
        float rageScale = state.phase2Enraged ? 1.42F : 1.0F;
        float vortex = state.vortexActive ? alive : 0.0F;

        // 1. Floating eldritch hover rhythm + head tracking + jaw roar/snarl
        float hover = Mth.sin(age * 0.11F * rageScale) * 1.15F * alive;
        this.pelvis.y += hover - windup * 2.2F - roar * 1.8F + shockwave * 1.6F;
        this.pelvis.zRot += Mth.cos(age * 0.08F) * 0.045F * alive;
        this.torso.xRot += (0.06F + walkSpeed * 0.12F - windup * 0.24F + slam * 0.34F - roar * 0.28F + shockwave * 0.22F) * alive;

        float headYaw = Float.isFinite(state.yRot) ? Math.clamp(state.yRot, -50.0F, 50.0F) * Mth.DEG_TO_RAD : 0.0F;
        float headPitch = Float.isFinite(state.xRot) ? Math.clamp(state.xRot, -35.0F, 35.0F) * Mth.DEG_TO_RAD : 0.0F;
        this.head.yRot = headYaw * alive;
        this.head.xRot = (headPitch - roar * 0.32F - windup * 0.18F) * alive;
        this.jaw.xRot = (0.10F + Math.max(0.0F, Mth.sin(age * 0.18F)) * 0.12F + roar * 0.62F + slam * 0.36F + vortex * 0.32F) * alive;
        this.crownHornRight.zRot -= (roar * 0.14F + vortex * 0.10F);
        this.crownHornLeft.zRot += (roar * 0.14F + vortex * 0.10F);

        // 2. Sovereign clawed arms: majestic sway, overhead windup, slam crash, vortex spread
        float armWave = Mth.sin(age * 0.13F * rageScale) * 0.14F * alive;
        float armStride = Mth.cos(walkPos * 0.62F) * 0.32F * walkSpeed * alive;
        this.rightArm.xRot += armWave + armStride - windup * 1.15F + slam * 0.85F - vortex * 0.55F - roar * 0.45F;
        this.leftArm.xRot += -armWave - armStride - windup * 1.15F + slam * 0.85F - vortex * 0.55F - roar * 0.45F;
        this.rightArm.zRot += (0.12F + vortex * 0.52F + pulse * 0.44F + shockwave * 0.55F + roar * 0.38F) * alive;
        this.leftArm.zRot -= (0.12F + vortex * 0.52F + pulse * 0.44F + shockwave * 0.55F + roar * 0.38F) * alive;
        this.rightForearm.xRot -= (0.18F + windup * 0.45F + vortex * 0.30F) * alive;
        this.leftForearm.xRot -= (0.18F + windup * 0.45F + vortex * 0.30F) * alive;

        // 3. Lower 4 skirt tentacles (tentacle_0..3): undulating royal propulsion + shockwave flare
        float waveSpeed = 0.18F * rageScale + vortex * 0.14F;
        for (int i = 0; i < 4; i++) {
            float sideSign = (i % 2 == 0) ? 1.0F : -1.0F;
            float phase = age * waveSpeed + i * 1.57F + walkPos * 0.55F * walkSpeed;
            float w1 = Mth.sin(phase) * (0.20F + walkSpeed * 0.18F) * alive;
            float w2 = Mth.sin(phase - 0.95F) * (0.28F + walkSpeed * 0.22F) * alive;
            float w3 = Mth.sin(phase - 1.90F) * (0.36F + walkSpeed * 0.25F) * alive;

            this.tentacleBase[i].xRot += w1 + pulse * 0.25F;
            this.tentacleBase[i].zRot += sideSign * (Mth.cos(phase) * 0.14F + shockwave * 0.38F + vortex * 0.26F) * alive;
            this.tentacleMid[i].xRot += w2 - shockwave * 0.24F;
            this.tentacleMid[i].zRot += sideSign * (Mth.cos(phase - 0.85F) * 0.18F + vortex * 0.22F) * alive;
            this.tentacleTip[i].xRot += w3;
            this.tentacleTip[i].zRot += sideSign * Mth.cos(phase - 1.70F) * 0.24F * alive;
        }

        // 4. Upper 4 dorsal halo tentacles (tentacle_4..7): sinister crown writhing + whip slam + vortex spiral
        for (int k = 0; k < 4; k++) {
            int idx = 4 + k;
            float sideSign = (k % 2 == 0) ? -1.0F : 1.0F;
            float phase = age * (waveSpeed * 1.18F) + k * 1.45F;
            float s1 = Mth.sin(phase) * 0.22F * alive;
            float s2 = Mth.sin(phase - 1.05F) * 0.32F * alive;
            float s3 = Mth.sin(phase - 2.10F) * 0.42F * alive;

            // Whip forward over shoulders during slam, coil high on windup, whirl outward on vortex!
            this.tentacleBase[idx].xRot += s1 - windup * 0.55F + slam * 1.18F + pulse * 0.42F;
            this.tentacleBase[idx].zRot += sideSign * (Mth.cos(phase) * 0.18F + vortex * 0.42F + roar * 0.34F) * alive;
            this.tentacleBase[idx].yRot += sideSign * vortex * Mth.sin(age * 0.32F + k) * 0.35F;

            this.tentacleMid[idx].xRot += s2 - windup * 0.32F + slam * 0.52F + shockwave * 0.45F;
            this.tentacleMid[idx].zRot += sideSign * Mth.cos(phase - 0.9F) * 0.22F * alive;
            this.tentacleTip[idx].xRot += s3 + slam * 0.35F;
            this.tentacleTip[idx].zRot += sideSign * Mth.cos(phase - 1.8F) * 0.28F * alive;
        }

        // 5. Dramatic melting/splaying sovereign death collapse
        if (deathFactor > 0.001F) {
            float ease = deathFactor * deathFactor * (3.0F - 2.0F * deathFactor);
            this.pelvis.y += 11.5F * ease;
            this.torso.xRot += 0.52F * ease;
            this.head.xRot += 0.48F * ease;
            this.jaw.xRot += 0.55F * ease;
            this.rightArm.zRot += 0.78F * ease;
            this.leftArm.zRot -= 0.78F * ease;
            for (int i = 0; i < 4; i++) {
                float sideSign = (i % 2 == 0) ? 1.0F : -1.0F;
                this.tentacleBase[i].zRot += sideSign * 0.75F * ease;
                this.tentacleMid[i].zRot += sideSign * 0.35F * ease;
            }
            for (int k = 0; k < 4; k++) {
                int idx = 4 + k;
                float sideSign = (k % 2 == 0) ? -1.0F : 1.0F;
                this.tentacleBase[idx].xRot -= 0.65F * ease;
                this.tentacleBase[idx].zRot += sideSign * 0.62F * ease;
            }
        }
    }
}
