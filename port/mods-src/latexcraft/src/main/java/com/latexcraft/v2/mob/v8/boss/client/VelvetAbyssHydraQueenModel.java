package com.latexcraft.v2.mob.v8.boss.client;

import com.latexcraft.v2.mob.v8.boss.VelvetAbyssHydraQueenEntity;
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
 * MC 26.4 {@link EntityModel} for Boss 10 {@code latexcraft:velvet_abyss_hydra_queen} (128x128
 * strict non-overlapping Box UV across all 57 sculpted cubes, zero coplanar Z-fighting, grounded
 * {@code Y=24.0} velvet-plum keel, zero per-frame allocations).
 *
 * <p>Features <b>43 articulated bones</b>:
 * <ul>
 *   <li>Armored velvet-obsidian torso &amp; plum ventral keel + <b>3 articulated glowing dorsal
 *       crests</b> + <b>4 aquatic flippers</b> (front pectoral &amp; rear pelvic).</li>
 *   <li><b>3 independent sinuous Hydra necks, horned heads &amp; wide-hinging jaws (12 bones)</b>:
 *       Left Frost-Cyan head, Center Royal Amethyst Alpha Queen (crowned with sculpted rose-gold
 *       diadem), and Right Crimson Venom head.</li>
 *   <li><b>6 articulated 3-segment barbed tendrils (18 bones)</b> with physically sculpted
 *       bioluminescent tip barbs sweeping symmetrically from the queen's flanks.</li>
 *   <li><b>4-segment sweeping abyssal sea-serpent tail</b> terminating in a crescent caudal fin.</li>
 * </ul>
 */
public final class VelvetAbyssHydraQueenModel extends EntityModel<VelvetAbyssHydraQueenRenderState> {

    public static final ModelLayerLocation LAYER_LOCATION = new ModelLayerLocation(
            Identifier.fromNamespaceAndPath("latexcraft", VelvetAbyssHydraQueenEntity.ENTITY_ID), "main");

    public static final int HEAD_COUNT = 3;
    public static final int TENDRIL_COUNT = 6;
    public static final int TENDRIL_SEGMENTS = 3;
    public static final int ARTICULATED_BONE_COUNT = 43;

    private static final String[] HEAD_TAGS = {"left", "center", "right"};

    // 6 symmetric lateral barbed tendril anchors on torso: (x, y, z, restPitch, restYaw, restRoll)
    private static final float[][] TENDRIL_ANCHORS = {
            { 7.8F, -1.5F, -5.5F,  0.14F,  1.02F,  0.18F}, // Left Front
            { 8.2F,  0.4F,  0.5F,  0.06F,  1.52F,  0.22F}, // Left Mid
            { 7.4F, -0.6F,  6.2F, -0.08F,  2.14F,  0.16F}, // Left Rear
            {-7.8F, -1.5F, -5.5F,  0.14F, -1.02F, -0.18F}, // Right Front
            {-8.2F,  0.4F,  0.5F,  0.06F, -1.52F, -0.22F}, // Right Mid
            {-7.4F, -0.6F,  6.2F, -0.08F, -2.14F, -0.16F}  // Right Rear
    };

    // Strict zero-overlap 128x128 UV coordinates for all 18 tendril segments + 6 sculpted tip barbs
    private static final int[][] TENDRIL_BASE_UV = {
            {70, 74}, {90, 74}, {0, 80}, {20, 80}, {70, 84}, {90, 84}
    };
    private static final int[][] TENDRIL_MID_UV = {
            {34, 26}, {110, 74}, {110, 82}, {110, 90}, {64, 94}, {80, 94}
    };
    private static final int[][] TENDRIL_TIP_UV = {
            {50, 26}, {114, 33}, {114, 41}, {96, 94}, {0, 98}, {14, 98}
    };
    private static final int[][] TENDRIL_BARB_UV = {
            {118, 28}, {30, 75}, {40, 85}, {50, 85}, {60, 85}, {52, 98}
    };

    private final ModelPart bodyRoot;
    private final ModelPart torso;
    private final ModelPart dorsalCrestFront;
    private final ModelPart dorsalCrestMid;
    private final ModelPart dorsalCrestRear;
    private final ModelPart flipperFrontLeft;
    private final ModelPart flipperFrontRight;
    private final ModelPart flipperRearLeft;
    private final ModelPart flipperRearRight;
    private final ModelPart tailBase;
    private final ModelPart tailMid;
    private final ModelPart tailTip;
    private final ModelPart tailFin;

    // 3 Independent sinuous necks, heads & wide-hinging jaws (0=left, 1=center alpha, 2=right)
    private final ModelPart[] neckLower = new ModelPart[HEAD_COUNT];
    private final ModelPart[] neckUpper = new ModelPart[HEAD_COUNT];
    private final ModelPart[] head = new ModelPart[HEAD_COUNT];
    private final ModelPart[] jaw = new ModelPart[HEAD_COUNT];

    // 6 Articulated 3-segment barbed tendrils
    private final ModelPart[] tendrilBase = new ModelPart[TENDRIL_COUNT];
    private final ModelPart[] tendrilMid = new ModelPart[TENDRIL_COUNT];
    private final ModelPart[] tendrilTip = new ModelPart[TENDRIL_COUNT];

    public VelvetAbyssHydraQueenModel(ModelPart root) {
        super(root);
        this.bodyRoot = root.getChild("body_root");
        this.torso = this.bodyRoot.getChild("torso");
        this.dorsalCrestFront = this.torso.getChild("dorsal_crest_front");
        this.dorsalCrestMid = this.torso.getChild("dorsal_crest_mid");
        this.dorsalCrestRear = this.torso.getChild("dorsal_crest_rear");
        this.flipperFrontLeft = this.torso.getChild("flipper_front_left");
        this.flipperFrontRight = this.torso.getChild("flipper_front_right");
        this.flipperRearLeft = this.torso.getChild("flipper_rear_left");
        this.flipperRearRight = this.torso.getChild("flipper_rear_right");
        this.tailBase = this.torso.getChild("tail_base");
        this.tailMid = this.tailBase.getChild("tail_mid");
        this.tailTip = this.tailMid.getChild("tail_tip");
        this.tailFin = this.tailTip.getChild("tail_fin");

        for (int i = 0; i < HEAD_COUNT; i++) {
            String tag = HEAD_TAGS[i];
            this.neckLower[i] = this.torso.getChild("neck_" + tag + "_lower");
            this.neckUpper[i] = this.neckLower[i].getChild("neck_" + tag + "_upper");
            this.head[i] = this.neckUpper[i].getChild("head_" + tag);
            this.jaw[i] = this.head[i].getChild("jaw_" + tag);
        }

        for (int i = 0; i < TENDRIL_COUNT; i++) {
            this.tendrilBase[i] = this.torso.getChild("tendril_" + i + "_base");
            this.tendrilMid[i] = this.tendrilBase[i].getChild("tendril_" + i + "_mid");
            this.tendrilTip[i] = this.tendrilMid[i].getChild("tendril_" + i + "_tip");
        }
    }

    public static LayerDefinition createBodyLayer() {
        MeshDefinition mesh = new MeshDefinition();
        PartDefinition root = mesh.getRoot();

        // Grounded cleanly at Y = 15.0 + 9.0 (keel bottom) = 24.0
        PartDefinition bodyRoot = root.addOrReplaceChild(
                "body_root",
                CubeListBuilder.create(),
                PartPose.offset(0.0F, 15.0F, 0.0F));

        // Armored velvet-obsidian Hydra chassis + royal plum ribbed keel
        PartDefinition torso = bodyRoot.addOrReplaceChild(
                "torso",
                CubeListBuilder.create()
                        .texOffs(0, 0).addBox(-8.0F, -5.0F, -8.0F, 16.0F, 10.0F, 16.0F, CubeDeformation.NONE)
                        .texOffs(64, 0).addBox(-6.0F, 5.0F, -7.0F, 12.0F, 4.0F, 14.0F, CubeDeformation.NONE),
                PartPose.ZERO);

        // 3 Articulated glowing sovereign dorsal fin-crests along the spine
        torso.addOrReplaceChild(
                "dorsal_crest_front",
                CubeListBuilder.create()
                        .texOffs(108, 49).addBox(-1.0F, -7.0F, -3.0F, 2.0F, 7.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, -5.0F, -4.5F, -0.22F, 0.0F, 0.0F));

        torso.addOrReplaceChild(
                "dorsal_crest_mid",
                CubeListBuilder.create()
                        .texOffs(80, 18).addBox(-1.0F, -9.0F, -3.5F, 2.0F, 9.0F, 7.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, -5.0F, 1.5F, -0.30F, 0.0F, 0.0F));

        torso.addOrReplaceChild(
                "dorsal_crest_rear",
                CubeListBuilder.create()
                        .texOffs(16, 56).addBox(-1.0F, -6.0F, -3.0F, 2.0F, 6.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, -4.8F, 7.0F, -0.38F, 0.0F, 0.0F));

        // 4 Aquatic Flippers (broad front pectorals + rear pelvic stabilizers)
        torso.addOrReplaceChild(
                "flipper_front_left",
                CubeListBuilder.create()
                        .texOffs(0, 90).addBox(0.0F, -1.0F, -3.0F, 10.0F, 2.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(8.0F, 2.6F, -3.5F, 0.08F, -0.22F, 0.24F));

        torso.addOrReplaceChild(
                "flipper_front_right",
                CubeListBuilder.create()
                        .texOffs(32, 90).addBox(-10.0F, -1.0F, -3.0F, 10.0F, 2.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-8.0F, 2.6F, -3.5F, 0.08F, 0.22F, -0.24F));

        torso.addOrReplaceChild(
                "flipper_rear_left",
                CubeListBuilder.create()
                        .texOffs(28, 98).addBox(0.0F, -1.0F, -2.5F, 7.0F, 2.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(7.5F, 3.2F, 4.8F, 0.06F, -0.36F, 0.20F));

        torso.addOrReplaceChild(
                "flipper_rear_right",
                CubeListBuilder.create()
                        .texOffs(52, 102).addBox(-7.0F, -1.0F, -2.5F, 7.0F, 2.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-7.5F, 3.2F, 4.8F, 0.06F, 0.36F, -0.20F));

        // 4-Segment sweeping velvet-abyssal sea-serpent tail + crescent caudal fin
        PartDefinition tailBase = torso.addOrReplaceChild(
                "tail_base",
                CubeListBuilder.create()
                        .texOffs(0, 41).addBox(-4.5F, -3.5F, 0.0F, 9.0F, 7.0F, 8.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.0F, 8.0F));

        PartDefinition tailMid = tailBase.addOrReplaceChild(
                "tail_mid",
                CubeListBuilder.create()
                        .texOffs(34, 50).addBox(-3.0F, -2.5F, 0.0F, 6.0F, 5.0F, 8.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.4F, 7.6F));

        PartDefinition tailTip = tailMid.addOrReplaceChild(
                "tail_tip",
                CubeListBuilder.create()
                        .texOffs(48, 74).addBox(-2.0F, -2.0F, 0.0F, 4.0F, 4.0F, 7.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.3F, 7.6F));

        tailTip.addOrReplaceChild(
                "tail_fin",
                CubeListBuilder.create()
                        .texOffs(64, 18).addBox(-1.0F, -5.5F, 0.0F, 2.0F, 11.0F, 6.0F, CubeDeformation.NONE)
                        .texOffs(76, 102).addBox(-5.0F, -1.0F, 1.2F, 10.0F, 2.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.0F, 6.6F));

        // 3 Independent Elemental Hydra Heads (12 articulated bones total)
        // Left: Frost-Cyan Head
        addHydraHead(torso, "left",
                5.4F, -3.2F, -7.2F, 0.34F, 0.34F, 0.30F,
                9.0F, 8.0F,
                68, 49, 108, 62, 80, 34, 78, 63, 118, 14, 118, 21,
                false);
        // Center: Taller Royal Amethyst Alpha Queen Head w/ sculpted Queen's Velvet Crown
        addHydraHead(torso, "center",
                0.0F, -4.4F, -7.8F, 0.24F, 0.0F, 0.0F,
                10.0F, 9.0F,
                98, 18, 0, 56, 0, 26, 48, 63, 116, 0, 116, 7,
                true);
        // Right: Crimson Venom Head
        addHydraHead(torso, "right",
                -5.4F, -3.2F, -7.2F, 0.34F, -0.34F, -0.30F,
                9.0F, 8.0F,
                88, 49, 32, 63, 34, 35, 0, 69, 68, 35, 68, 42,
                false);

        // 6 Articulated 3-segment barbed velvet-abyssal tendrils (18 bones total)
        for (int i = 0; i < TENDRIL_COUNT; i++) {
            float[] a = TENDRIL_ANCHORS[i];
            PartDefinition base = torso.addOrReplaceChild(
                    "tendril_" + i + "_base",
                    CubeListBuilder.create()
                            .texOffs(TENDRIL_BASE_UV[i][0], TENDRIL_BASE_UV[i][1])
                            .addBox(-1.5F, -1.5F, 0.0F, 3.0F, 3.0F, 7.0F, CubeDeformation.NONE),
                    PartPose.offsetAndRotation(a[0], a[1], a[2], a[3], a[4], a[5]));

            PartDefinition mid = base.addOrReplaceChild(
                    "tendril_" + i + "_mid",
                    CubeListBuilder.create()
                            .texOffs(TENDRIL_MID_UV[i][0], TENDRIL_MID_UV[i][1])
                            .addBox(-1.0F, -1.0F, 0.0F, 2.0F, 2.0F, 6.0F, CubeDeformation.NONE),
                    PartPose.offset(0.0F, 0.0F, 6.6F));

            mid.addOrReplaceChild(
                    "tendril_" + i + "_tip",
                    CubeListBuilder.create()
                            .texOffs(TENDRIL_TIP_UV[i][0], TENDRIL_TIP_UV[i][1])
                            .addBox(-0.5F, -1.0F, 0.0F, 1.0F, 2.0F, 6.0F, CubeDeformation.NONE)
                            .texOffs(TENDRIL_BARB_UV[i][0], TENDRIL_BARB_UV[i][1])
                            .addBox(-1.5F, -0.5F, 3.4F, 3.0F, 1.0F, 2.0F, CubeDeformation.NONE),
                    PartPose.offset(0.0F, 0.0F, 5.6F));
        }

        return LayerDefinition.create(mesh, 128, 128);
    }

    private static void addHydraHead(
            PartDefinition torso,
            String tag,
            float bx, float by, float bz,
            float brx, float bry, float brz,
            float lowerLen, float upperLen,
            int nLowU, int nLowV,
            int nUpU, int nUpV,
            int headU, int headV,
            int jawU, int jawV,
            int hornLU, int hornLV,
            int hornRU, int hornRV,
            boolean isCenterAlpha
    ) {
        PartDefinition lower = torso.addOrReplaceChild(
                "neck_" + tag + "_lower",
                CubeListBuilder.create()
                        .texOffs(nLowU, nLowV)
                        .addBox(-2.5F, -lowerLen, -2.5F, 5.0F, lowerLen, 5.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(bx, by, bz, brx, bry, brz));

        PartDefinition upper = lower.addOrReplaceChild(
                "neck_" + tag + "_upper",
                CubeListBuilder.create()
                        .texOffs(nUpU, nUpV)
                        .addBox(-2.0F, -upperLen, -2.0F, 4.0F, upperLen, 4.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, -(lowerLen - 0.5F), 0.0F, 0.22F, 0.0F, -brz * 0.45F));

        CubeListBuilder headCubes = CubeListBuilder.create()
                .texOffs(headU, headV).addBox(-4.0F, -5.0F, -8.5F, 8.0F, 6.0F, 9.0F, CubeDeformation.NONE)
                .texOffs(hornLU, hornLV).addBox(-4.3F, -9.8F, -1.2F, 2.0F, 5.0F, 2.0F, CubeDeformation.NONE)
                .texOffs(hornRU, hornRV).addBox(2.3F, -9.8F, -1.2F, 2.0F, 5.0F, 2.0F, CubeDeformation.NONE);
        if (isCenterAlpha) {
            headCubes.texOffs(110, 98).addBox(-3.0F, -9.6F, -4.6F, 6.0F, 5.0F, 2.0F, CubeDeformation.NONE);
        }

        PartDefinition headPart = upper.addOrReplaceChild(
                "head_" + tag,
                headCubes,
                PartPose.offsetAndRotation(0.0F, -(upperLen - 0.6F), -0.4F, -0.48F, 0.0F, -brz * 0.42F));

        headPart.addOrReplaceChild(
                "jaw_" + tag,
                CubeListBuilder.create()
                        .texOffs(jawU, jawV).addBox(-3.5F, 0.0F, -7.8F, 7.0F, 3.0F, 8.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, 0.8F, -0.2F, 0.12F, 0.0F, 0.0F));
    }

    @Override
    public void setupAnim(VelvetAbyssHydraQueenRenderState state) {
        super.setupAnim(state);
        this.resetPose();

        float age = Float.isFinite(state.ageInTicks) ? state.ageInTicks : 0.0F;
        float walkPos = Float.isFinite(state.walkAnimationPos) ? state.walkAnimationPos : 0.0F;
        float walkSpeed = Float.isFinite(state.walkAnimationSpeed)
                ? Math.clamp(state.walkAnimationSpeed, 0.0F, 1.5F) : 0.0F;
        float windup = Float.isFinite(state.windupProgress) ? Math.clamp(state.windupProgress, 0.0F, 1.0F) : 0.0F;
        float biteL = Float.isFinite(state.leftBiteProgress) ? Math.clamp(state.leftBiteProgress, 0.0F, 1.0F) : 0.0F;
        float biteC = Float.isFinite(state.centerBiteProgress) ? Math.clamp(state.centerBiteProgress, 0.0F, 1.0F) : 0.0F;
        float biteR = Float.isFinite(state.rightBiteProgress) ? Math.clamp(state.rightBiteProgress, 0.0F, 1.0F) : 0.0F;
        float nova = Float.isFinite(state.tendrilNovaProgress) ? Math.clamp(state.tendrilNovaProgress, 0.0F, 1.0F) : 0.0F;
        float tidal = Float.isFinite(state.tidalSurgeProgress) ? Math.clamp(state.tidalSurgeProgress, 0.0F, 1.0F) : 0.0F;
        float roar = Float.isFinite(state.roarProgress) ? Math.clamp(state.roarProgress, 0.0F, 1.0F) : 0.0F;
        float deathFactor = (Float.isFinite(state.deathTime) && state.deathTime > 0.0F)
                ? Math.clamp(state.deathTime / 20.0F, 0.0F, 1.0F) : 0.0F;
        float aliveScale = 1.0F - deathFactor;

        float phaseBoost = state.phase2Awakened ? 1.36F : 1.0F;
        float liquidBoost = state.inLiquid ? 1.28F : 1.0F;
        float novaArc = Mth.sin(nova * Mth.PI) * aliveScale;
        float tidalArc = Mth.sin(tidal * Mth.PI) * aliveScale;
        float roarArc = Mth.sin(roar * Mth.PI) * aliveScale;

        // Sovereign serpentine undulation, rearing on Tidal Surge / Roar, sinking gracefully on death
        float heave = Mth.sin(age * 0.11F * phaseBoost) * (state.inLiquid ? 1.45F : 0.55F);
        this.bodyRoot.y += (heave - roarArc * 2.0F - tidalArc * 1.6F) * aliveScale + deathFactor * 2.8F;
        this.bodyRoot.xRot = (-roarArc * 0.24F - tidalArc * 0.22F + novaArc * 0.14F) * aliveScale;
        this.bodyRoot.zRot = (Mth.sin(walkPos * 0.46F) * 0.07F * walkSpeed
                + (state.breathActive ? Mth.sin(age * 0.30F) * 0.06F : 0.0F)) * aliveScale;

        // Glowing dorsal crest wave ripple along spine
        float crestPulse = (windup * 0.30F + tidalArc * 0.44F + roarArc * 0.40F
                + (state.breathActive ? 0.24F : 0.0F)) * aliveScale;
        this.dorsalCrestFront.xRot -= crestPulse + Mth.sin(age * 0.18F * phaseBoost) * 0.09F * aliveScale;
        this.dorsalCrestMid.xRot -= crestPulse * 1.15F + Mth.sin(age * 0.18F * phaseBoost - 0.7F) * 0.11F * aliveScale;
        this.dorsalCrestRear.xRot -= crestPulse * 0.95F + Mth.sin(age * 0.18F * phaseBoost - 1.4F) * 0.10F * aliveScale;

        // 3 Independent Sinuous Hydra Necks, Heads & Wide-Hinging Jaws!
        float lookYaw = Float.isFinite(state.yRot) ? Math.clamp(state.yRot, -46.0F, 46.0F) * Mth.DEG_TO_RAD : 0.0F;
        float lookPitch = Float.isFinite(state.xRot) ? Math.clamp(state.xRot, -28.0F, 28.0F) * Mth.DEG_TO_RAD : 0.0F;

        for (int i = 0; i < HEAD_COUNT; i++) {
            float biteProg = (i == 0) ? biteL : (i == 1 ? biteC : biteR);
            float biteArc = Mth.sin(biteProg * Mth.PI) * aliveScale;
            float phaseOff = i * 2.0944F;
            float sway0 = Mth.sin(age * 0.13F * phaseBoost + phaseOff) * aliveScale;
            float sway1 = Mth.sin(age * 0.13F * phaseBoost + phaseOff - 0.85F) * aliveScale;
            float sideFan = (i == 0) ? 0.26F : (i == 2 ? -0.26F : 0.0F);
            float breathFan = state.breathActive ? sideFan : 0.0F;

            this.neckLower[i].xRot += (sway0 * 0.11F + biteArc * 0.44F - windup * 0.22F
                    - roarArc * 0.24F - tidalArc * 0.20F + (state.breathActive ? 0.18F : 0.0F)) * aliveScale
                    + deathFactor * 0.40F;
            this.neckLower[i].yRot += (Mth.cos(age * 0.10F * phaseBoost + phaseOff) * 0.12F
                    + lookYaw * 0.24F + breathFan) * aliveScale;

            this.neckUpper[i].xRot += (sway1 * 0.15F + biteArc * 0.36F - windup * 0.16F - roarArc * 0.18F) * aliveScale;
            this.neckUpper[i].zRot += sway0 * 0.09F;

            this.head[i].yRot += (lookYaw * 0.56F + sway1 * 0.12F + breathFan * 0.65F) * aliveScale;
            this.head[i].xRot += (lookPitch * 0.52F - biteArc * 0.22F - roarArc * 0.26F - tidalArc * 0.22F) * aliveScale;

            float jawOpen = 0.08F
                    + Mth.sin(age * 0.16F * phaseBoost + phaseOff) * 0.06F
                    + windup * 0.42F
                    + biteArc * 0.88F
                    + roarArc * 0.85F
                    + tidalArc * 0.78F
                    + (state.breathActive ? 0.72F + Mth.sin(age * 0.44F + phaseOff) * 0.10F : 0.0F);
            this.jaw[i].xRot = Math.clamp(jawOpen, 0.0F, 1.15F) * aliveScale + deathFactor * 0.25F;
        }

        // 4 Aquatic Flippers rowing gracefully in water/latex & bracing during surges
        float frontRow = (Mth.sin(age * 0.15F * liquidBoost) * 0.24F
                + Mth.sin(walkPos * 0.54F) * 0.28F * walkSpeed
                + tidalArc * 0.48F + novaArc * 0.34F) * aliveScale;
        this.flipperFrontLeft.zRot += frontRow;
        this.flipperFrontRight.zRot -= frontRow;
        this.flipperFrontLeft.yRot -= (Mth.cos(age * 0.15F * liquidBoost) * 0.18F + windup * 0.20F) * aliveScale;
        this.flipperFrontRight.yRot += (Mth.cos(age * 0.15F * liquidBoost) * 0.18F + windup * 0.20F) * aliveScale;

        float rearRow = (Mth.sin(age * 0.15F * liquidBoost - 1.1F) * 0.20F
                + Mth.sin(walkPos * 0.54F - 1.0F) * 0.22F * walkSpeed
                + tidalArc * 0.35F) * aliveScale;
        this.flipperRearLeft.zRot += rearRow;
        this.flipperRearRight.zRot -= rearRow;

        // 4-Segment sweeping velvet-abyssal tail propulsion wave
        float tailFreq = 0.16F * phaseBoost * liquidBoost;
        float tailAmp = (0.18F + walkSpeed * 0.22F + (state.inLiquid ? 0.14F : 0.0F)
                + tidalArc * 0.22F) * aliveScale;
        this.tailBase.yRot = Mth.sin(age * tailFreq) * tailAmp;
        this.tailMid.yRot = Mth.sin(age * tailFreq - 0.85F) * tailAmp * 1.22F;
        this.tailTip.yRot = Mth.sin(age * tailFreq - 1.70F) * tailAmp * 1.45F;
        this.tailFin.yRot = Mth.sin(age * tailFreq - 2.55F) * tailAmp * 1.65F;
        this.tailFin.xRot = (Mth.cos(age * tailFreq) * 0.12F + tidalArc * 0.24F) * aliveScale;

        // 6 Articulated 3-segment barbed tendrils (18 bones): kraken-whip constricting nova kinematics!
        float tendFreq = (state.breathActive ? 0.24F : 0.17F) * phaseBoost;
        float tendAmp = (0.24F + novaArc * 0.42F + tidalArc * 0.34F + roarArc * 0.28F) * aliveScale;
        for (int i = 0; i < TENDRIL_COUNT; i++) {
            float side = (i < 3) ? 1.0F : -1.0F;
            float tPhase = age * tendFreq + i * 1.0472F;

            this.tendrilBase[i].yRot += (Mth.sin(tPhase) * tendAmp
                    + side * (novaArc * 0.62F - windup * 0.32F + tidalArc * 0.44F)) * aliveScale;
            this.tendrilBase[i].xRot += (Mth.cos(tPhase * 0.88F) * tendAmp * 0.78F
                    + roarArc * 0.32F + novaArc * 0.28F) * aliveScale;

            this.tendrilMid[i].yRot = Mth.sin(tPhase - 0.88F) * tendAmp * 1.32F;
            this.tendrilMid[i].xRot = Mth.cos(tPhase * 0.88F - 0.75F) * tendAmp * 1.04F;

            this.tendrilTip[i].yRot = Mth.sin(tPhase - 1.76F) * tendAmp * 1.68F;
            this.tendrilTip[i].xRot = Mth.cos(tPhase * 0.88F - 1.50F) * tendAmp * 1.28F;
        }
    }

    public ModelPart getDorsalCrestMid() {
        return this.dorsalCrestMid;
    }

    public ModelPart getNeckLower(int idx) {
        return this.neckLower[idx];
    }

    public ModelPart getHead(int idx) {
        return this.head[idx];
    }

    public ModelPart getJaw(int idx) {
        return this.jaw[idx];
    }

    public ModelPart getFlipperFrontLeft() {
        return this.flipperFrontLeft;
    }

    public ModelPart getTailFin() {
        return this.tailFin;
    }

    public ModelPart getTendrilBase(int idx) {
        return this.tendrilBase[idx];
    }

    public ModelPart getTendrilMid(int idx) {
        return this.tendrilMid[idx];
    }

    public ModelPart getTendrilTip(int idx) {
        return this.tendrilTip[idx];
    }
}
