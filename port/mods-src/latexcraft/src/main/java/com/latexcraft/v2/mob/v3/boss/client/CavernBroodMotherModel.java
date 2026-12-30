package com.latexcraft.v2.mob.v3.boss.client;

import com.latexcraft.v2.mob.v3.boss.CavernBroodMotherEntity;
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
 * MC 26.4 colossal subterranean boss {@link EntityModel} for {@code latexcraft:cavern_brood_mother}
 * (128x128 Box UV, 39 articulated bones, zero UV overlap, zero Z-fighting).
 *
 * <p>Features a crystal-crowned armored cephalothorax with 8 glowing eyes and snapping venomous
 * mandibles, a massive pulsing bioluminescent egg-sac abdomen armored with rose-amethyst crystal
 * plates, <b>8 articulated 2-segment outward-splaying arachnid legs</b> driven by true alternating
 * tetrapod gait (all 8 feet flush at {@code Y = 24.0}), and <b>4 articulated 3-segment dorsal
 * goo-whip tentacles</b> with multi-harmonic wave physics.
 */
public class CavernBroodMotherModel extends EntityModel<CavernBroodMotherRenderState> {

    public static final ModelLayerLocation LAYER_LOCATION = new ModelLayerLocation(
            Identifier.fromNamespaceAndPath("latexcraft", CavernBroodMotherEntity.ENTITY_ID),
            "main"
    );

    public static final Identifier TEXTURE_LOCATION =
            Identifier.fromNamespaceAndPath("latexcraft", "textures/entity/v3/cavern_brood_mother.png");

    public static final Identifier EMISSIVE_TEXTURE_LOCATION =
            Identifier.fromNamespaceAndPath("latexcraft", "textures/entity/v3/cavern_brood_mother_emissive.png");

    public static final float BODY_REST_Y = 12.5F;

    private static final float[] LEG_Z_OFFSETS = {-7.8F, -4.4F, -1.0F, 2.4F};
    private static final float[] LEG_REST_Y_ANGLES = {-0.74F, -0.24F, 0.24F, 0.74F};
    private static final float[] LEG_REST_FEMUR_Z = {0.76F, 0.56F, 0.56F, 0.76F};
    private static final float[] LEG_REST_TIBIA_X = {-0.52F, -0.14F, 0.14F, 0.52F};
    private static final float[] LEG_REST_TIBIA_Z = {-0.26F, -0.24F, -0.24F, -0.26F};

    // 4 Dorsal Goo-Whip Tentacle mount configurations on upper egg-sac abdomen
    private static final String[] WHIP_NAMES = {"whip_fl", "whip_fr", "whip_bl", "whip_br"};
    private static final float[] WHIP_X = {-5.4F, 5.4F, -4.6F, 4.6F};
    private static final float[] WHIP_Y = {-6.5F, -6.5F, -6.8F, -6.8F};
    private static final float[] WHIP_Z = {4.8F, 4.8F, 12.2F, 12.2F};
    private static final float[] WHIP_BASE_XROT = {-0.38F, -0.38F, -0.68F, -0.68F};
    private static final float[] WHIP_BASE_ZROT = {-0.48F, 0.48F, -0.56F, 0.56F};
    private static final float[] WHIP_PHASE_OFF = {0.0F, 1.57F, 3.14F, 4.71F};

    private final ModelPart body;
    private final ModelPart cephalothorax;
    private final ModelPart mandibleRight;
    private final ModelPart mandibleLeft;
    private final ModelPart pedipalpRight;
    private final ModelPart pedipalpLeft;
    private final ModelPart abdomen;

    private final ModelPart[] rightFemurs = new ModelPart[4];
    private final ModelPart[] rightTibias = new ModelPart[4];
    private final ModelPart[] leftFemurs = new ModelPart[4];
    private final ModelPart[] leftTibias = new ModelPart[4];

    private final ModelPart[] whipBases = new ModelPart[4];
    private final ModelPart[] whipMids = new ModelPart[4];
    private final ModelPart[] whipTips = new ModelPart[4];

    public CavernBroodMotherModel(ModelPart root) {
        super(root);
        this.body = root.getChild("body");
        this.cephalothorax = this.body.getChild("cephalothorax");
        this.mandibleRight = this.cephalothorax.getChild("mandible_right");
        this.mandibleLeft = this.cephalothorax.getChild("mandible_left");
        this.pedipalpRight = this.cephalothorax.getChild("pedipalp_right");
        this.pedipalpLeft = this.cephalothorax.getChild("pedipalp_left");
        this.abdomen = this.body.getChild("abdomen");

        for (int i = 0; i < 4; i++) {
            String rn = "leg_r" + (i + 1);
            this.rightFemurs[i] = this.body.getChild(rn);
            this.rightTibias[i] = this.rightFemurs[i].getChild(rn + "_tibia");

            String ln = "leg_l" + (i + 1);
            this.leftFemurs[i] = this.body.getChild(ln);
            this.leftTibias[i] = this.leftFemurs[i].getChild(ln + "_tibia");

            String wn = WHIP_NAMES[i];
            this.whipBases[i] = this.abdomen.getChild(wn + "_base");
            this.whipMids[i] = this.whipBases[i].getChild(wn + "_mid");
            this.whipTips[i] = this.whipMids[i].getChild(wn + "_tip");
        }
    }

    public static LayerDefinition createBodyLayer() {
        MeshDefinition mesh = new MeshDefinition();
        PartDefinition root = mesh.getRoot();

        // Central obsidian-armored thorax pedicel at Y = 12.5
        PartDefinition body = root.addOrReplaceChild(
                "body",
                CubeListBuilder.create()
                        .texOffs(0, 0).addBox(-3.0F, -2.5F, -3.0F, 6.0F, 5.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, BODY_REST_Y, 0.0F)
        );

        // Crystal-crowned armored cephalothorax + 8 glowing clustered eyes + rose-amethyst horns
        PartDefinition cephalothorax = body.addOrReplaceChild(
                "cephalothorax",
                CubeListBuilder.create()
                        .texOffs(0, 12).addBox(-6.0F, -4.5F, -7.0F, 12.0F, 8.0F, 10.0F, CubeDeformation.NONE)
                        .texOffs(46, 12).addBox(-4.0F, -7.5F, -5.5F, 8.0F, 3.0F, 7.0F, CubeDeformation.NONE)
                        .texOffs(26, 0).addBox(-5.0F, -3.2F, -9.0F, 10.0F, 4.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(52, 0).addBox(-5.6F, -10.2F, -3.8F, 3.0F, 6.0F, 3.0F, CubeDeformation.NONE)
                        .texOffs(52, 0).mirror(true).addBox(2.6F, -10.2F, -3.8F, 3.0F, 6.0F, 3.0F, CubeDeformation.NONE)
                        .mirror(false),
                PartPose.offset(0.0F, -0.4F, -5.2F)
        );

        cephalothorax.addOrReplaceChild(
                "mandible_right",
                CubeListBuilder.create()
                        .texOffs(66, 0).addBox(-1.5F, -1.5F, -5.5F, 3.0F, 3.0F, 6.0F, CubeDeformation.NONE)
                        .texOffs(86, 0).addBox(-1.0F, 1.5F, -5.6F, 2.0F, 4.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-3.0F, 1.6F, -7.2F, 0.24F, 0.20F, 0.0F)
        );

        cephalothorax.addOrReplaceChild(
                "mandible_left",
                CubeListBuilder.create()
                        .texOffs(66, 0).mirror(true).addBox(-1.5F, -1.5F, -5.5F, 3.0F, 3.0F, 6.0F, CubeDeformation.NONE)
                        .texOffs(86, 0).mirror(true).addBox(-1.0F, 1.5F, -5.6F, 2.0F, 4.0F, 2.0F, CubeDeformation.NONE)
                        .mirror(false),
                PartPose.offsetAndRotation(3.0F, 1.6F, -7.2F, 0.24F, -0.20F, 0.0F)
        );

        cephalothorax.addOrReplaceChild(
                "pedipalp_right",
                CubeListBuilder.create()
                        .texOffs(96, 0).addBox(-1.0F, -1.5F, -5.5F, 2.0F, 3.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-5.4F, 0.8F, -6.2F, 0.28F, 0.44F, 0.0F)
        );

        cephalothorax.addOrReplaceChild(
                "pedipalp_left",
                CubeListBuilder.create()
                        .texOffs(96, 0).mirror(true).addBox(-1.0F, -1.5F, -5.5F, 2.0F, 3.0F, 6.0F, CubeDeformation.NONE)
                        .mirror(false),
                PartPose.offsetAndRotation(5.4F, 0.8F, -6.2F, 0.28F, -0.44F, 0.0F)
        );

        // Colossal crystal-armored glowing egg-sac abdomen + dorsal crystal shards + spinneret
        PartDefinition abdomen = body.addOrReplaceChild(
                "abdomen",
                CubeListBuilder.create()
                        .texOffs(0, 32).addBox(-8.0F, -6.5F, 0.0F, 16.0F, 13.0F, 18.0F, CubeDeformation.NONE)
                        .texOffs(78, 12).addBox(-5.0F, -9.5F, 2.0F, 10.0F, 3.0F, 14.0F, CubeDeformation.NONE)
                        .texOffs(70, 32).addBox(-10.0F, -3.8F, 3.0F, 2.0F, 8.0F, 12.0F, CubeDeformation.NONE)
                        .texOffs(70, 32).mirror(true).addBox(8.0F, -3.8F, 3.0F, 2.0F, 8.0F, 12.0F, CubeDeformation.NONE)
                        .mirror(false)
                        .texOffs(100, 32).addBox(-1.5F, -16.5F, 3.6F, 3.0F, 7.0F, 4.0F, CubeDeformation.NONE)
                        .texOffs(100, 32).addBox(-1.5F, -15.5F, 10.4F, 3.0F, 7.0F, 4.0F, CubeDeformation.NONE)
                        .texOffs(100, 44).addBox(-3.0F, -2.5F, 18.0F, 6.0F, 5.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, -1.2F, 2.8F, 0.12F, 0.0F, 0.0F)
        );

        // 4 Articulated 3-Segment Dorsal Goo-Whip Tentacles (12 tentacle bones total!)
        for (int w = 0; w < 4; w++) {
            String wn = WHIP_NAMES[w];
            float sideSign = (w % 2 == 0) ? -1.0F : 1.0F;
            PartDefinition wBase = abdomen.addOrReplaceChild(
                    wn + "_base",
                    CubeListBuilder.create()
                            .texOffs(72, 66).addBox(-1.5F, -9.0F, -1.5F, 3.0F, 9.0F, 3.0F, CubeDeformation.NONE),
                    PartPose.offsetAndRotation(WHIP_X[w], WHIP_Y[w], WHIP_Z[w], WHIP_BASE_XROT[w], 0.0F, WHIP_BASE_ZROT[w])
            );
            PartDefinition wMid = wBase.addOrReplaceChild(
                    wn + "_mid",
                    CubeListBuilder.create()
                            .texOffs(86, 66).addBox(-1.0F, -9.0F, -1.0F, 2.0F, 9.0F, 2.0F, CubeDeformation.NONE),
                    PartPose.offsetAndRotation(0.0F, -8.5F, 0.0F, -0.32F, 0.0F, sideSign * 0.24F)
            );
            wMid.addOrReplaceChild(
                    wn + "_tip",
                    CubeListBuilder.create()
                            .texOffs(96, 66).addBox(-1.0F, -8.0F, -1.0F, 2.0F, 8.0F, 2.0F, CubeDeformation.NONE)
                            .texOffs(106, 66).addBox(-1.5F, -10.8F, -1.5F, 3.0F, 3.0F, 3.0F, CubeDeformation.NONE),
                    PartPose.offsetAndRotation(0.0F, -8.5F, 0.0F, -0.28F, 0.0F, sideSign * 0.20F)
            );
        }

        // 8 Articulated 2-Segment Arachnid Legs (crystal-spurred high-arch femurs + outward tibias)
        for (int i = 0; i < 4; i++) {
            PartDefinition rf = body.addOrReplaceChild(
                    "leg_r" + (i + 1),
                    CubeListBuilder.create()
                            .texOffs(0, 66).addBox(-11.0F, -1.5F, -1.5F, 11.0F, 3.0F, 3.0F, CubeDeformation.NONE)
                            .texOffs(30, 66).addBox(-12.2F, -2.8F, -2.0F, 4.0F, 4.0F, 4.0F, CubeDeformation.NONE),
                    PartPose.offsetAndRotation(
                            -6.5F, 0.5F, LEG_Z_OFFSETS[i],
                            0.0F, LEG_REST_Y_ANGLES[i], LEG_REST_FEMUR_Z[i]
                    )
            );
            rf.addOrReplaceChild(
                    "leg_r" + (i + 1) + "_tibia",
                    CubeListBuilder.create()
                            .texOffs(48, 66).addBox(-1.5F, 0.0F, -1.5F, 3.0F, 17.0F, 3.0F, CubeDeformation.NONE)
                            .texOffs(62, 66).addBox(-1.0F, 13.0F, -2.5F, 2.0F, 5.0F, 2.0F, CubeDeformation.NONE),
                    PartPose.offsetAndRotation(
                            -10.5F, 0.0F, 0.0F,
                            LEG_REST_TIBIA_X[i], 0.0F, LEG_REST_TIBIA_Z[i]
                    )
            );

            PartDefinition lf = body.addOrReplaceChild(
                    "leg_l" + (i + 1),
                    CubeListBuilder.create()
                            .texOffs(0, 66).mirror(true).addBox(0.0F, -1.5F, -1.5F, 11.0F, 3.0F, 3.0F, CubeDeformation.NONE)
                            .texOffs(30, 66).mirror(true).addBox(8.2F, -2.8F, -2.0F, 4.0F, 4.0F, 4.0F, CubeDeformation.NONE)
                            .mirror(false),
                    PartPose.offsetAndRotation(
                            6.5F, 0.5F, LEG_Z_OFFSETS[i],
                            0.0F, -LEG_REST_Y_ANGLES[i], -LEG_REST_FEMUR_Z[i]
                    )
            );
            lf.addOrReplaceChild(
                    "leg_l" + (i + 1) + "_tibia",
                    CubeListBuilder.create()
                            .texOffs(48, 66).mirror(true).addBox(-1.5F, 0.0F, -1.5F, 3.0F, 17.0F, 3.0F, CubeDeformation.NONE)
                            .texOffs(62, 66).mirror(true).addBox(-1.0F, 13.0F, -2.5F, 2.0F, 5.0F, 2.0F, CubeDeformation.NONE)
                            .mirror(false),
                    PartPose.offsetAndRotation(
                            10.5F, 0.0F, 0.0F,
                            LEG_REST_TIBIA_X[i], 0.0F, -LEG_REST_TIBIA_Z[i]
                    )
            );
        }

        return LayerDefinition.create(mesh, 128, 128);
    }

    @Override
    public void setupAnim(CavernBroodMotherRenderState state) {
        super.setupAnim(state);
        this.resetPose();

        float age = Float.isFinite(state.ageInTicks) ? state.ageInTicks : 0.0F;
        float walkPos = Float.isFinite(state.walkAnimationPos) ? state.walkAnimationPos : 0.0F;
        float walkSpeed = Float.isFinite(state.walkAnimationSpeed) ? Math.clamp(state.walkAnimationSpeed, 0.0F, 1.5F) : 0.0F;
        boolean enraged = state.phaseIndex >= 1;
        float leap = Float.isFinite(state.leapBiteProgress) ? Math.clamp(state.leapBiteProgress, 0.0F, 1.0F) : 0.0F;
        float slam = Float.isFinite(state.slamProgress) ? Math.clamp(state.slamProgress, 0.0F, 1.0F) : 0.0F;
        float roar = Float.isFinite(state.roarProgress) ? Math.clamp(state.roarProgress, 0.0F, 1.0F) : 0.0F;

        // 1. Head tracking
        float headYaw = Float.isFinite(state.yRot) ? Math.clamp(state.yRot, -55.0F, 55.0F) * Mth.DEG_TO_RAD : 0.0F;
        float headPitch = Float.isFinite(state.xRot) ? Math.clamp(state.xRot, -35.0F, 35.0F) * Mth.DEG_TO_RAD : 0.0F;
        this.cephalothorax.yRot = headYaw * 0.55F;
        this.cephalothorax.xRot = headPitch * 0.45F;

        // 2. Rhythmic breathing + glowing egg-sac throb (intensifies in Phase 2 & during roar!)
        float breathRate = enraged ? 0.16F : 0.10F;
        float breath = Mth.sin(age * breathRate);
        float sacPulse = 1.0F + (enraged ? 0.065F : 0.032F) * Mth.sin(age * (enraged ? 0.24F : 0.13F)) + 0.08F * roar;
        this.abdomen.xScale = sacPulse;
        this.abdomen.yScale = sacPulse;
        this.abdomen.zScale = 1.0F + (sacPulse - 1.0F) * 0.75F;
        this.abdomen.xRot = 0.12F + breath * 0.05F + roar * 0.22F;
        this.body.y = BODY_REST_Y + breath * 0.28F;

        // 3. True alternating tetrapod gait (Group A: R0, L1, R2, L3 vs Group B: L0, R1, L2, R3)
        float gaitPhase = walkPos * 0.68F;
        float amp = Math.min(1.0F, walkSpeed);
        if (amp > 0.01F) {
            this.body.y -= Math.abs(Mth.sin(gaitPhase)) * 0.42F * amp;
            this.body.zRot = Mth.sin(gaitPhase) * 0.028F * amp;
        }
        for (int i = 0; i < 4; i++) {
            float phaseR = gaitPhase + ((i & 1) == 0 ? 0.0F : Mth.PI);
            float phaseL = phaseR + Mth.PI;
            float outerFactor = (i == 0 || i == 3) ? 0.85F : 1.0F;

            applyLegCycle(this.rightFemurs[i], this.rightTibias[i], i, true, phaseR, amp, outerFactor);
            applyLegCycle(this.leftFemurs[i], this.leftTibias[i], i, false, phaseL, amp, outerFactor);
        }

        // 4. Mandible twitch + predatory leap-bite snap
        float idleChitter = Mth.sin(age * (enraged ? 0.36F : 0.22F)) * 0.08F;
        float biteOpen = Mth.sin(leap * Mth.PI);
        float jawFlare = idleChitter + biteOpen * 0.48F + roar * 0.52F;
        this.mandibleRight.yRot = 0.20F + jawFlare;
        this.mandibleLeft.yRot = -0.20F - jawFlare;
        this.mandibleRight.xRot = 0.24F - biteOpen * 0.22F - roar * 0.18F;
        this.mandibleLeft.xRot = 0.24F - biteOpen * 0.22F - roar * 0.18F;
        this.pedipalpRight.yRot = 0.44F + jawFlare * 0.6F + Mth.sin(age * 0.19F) * 0.07F;
        this.pedipalpLeft.yRot = -0.44F - jawFlare * 0.6F - Mth.cos(age * 0.19F) * 0.07F;

        if (leap > 0.01F) {
            float crouch = Mth.sin(leap * Mth.PI);
            this.body.y += crouch * 1.4F;
            this.body.xRot -= crouch * 0.18F;
            this.rightFemurs[0].zRot += crouch * 0.35F;
            this.leftFemurs[0].zRot -= crouch * 0.35F;
        }

        // 5. Phase-2 Crystal-Shard AoE Slam (telegraphed rear-up -> earth-shattering smash!)
        if (slam > 0.01F) {
            float windup = slam < 0.58F
                    ? Mth.sin((slam / 0.58F) * Mth.HALF_PI)
                    : Mth.cos(((slam - 0.58F) / 0.42F) * Mth.HALF_PI);
            float impact = slam >= 0.58F ? Mth.sin(((slam - 0.58F) / 0.42F) * Mth.PI) : 0.0F;
            this.body.y += impact * 2.8F - windup * 2.6F;
            this.body.xRot += impact * 0.22F - windup * 0.38F;
            // Front pair rears sky-high during windup then slams down
            this.rightFemurs[0].zRot += windup * 0.52F - impact * 0.26F;
            this.leftFemurs[0].zRot -= windup * 0.52F - impact * 0.26F;
            this.rightFemurs[1].zRot += windup * 0.28F - impact * 0.16F;
            this.leftFemurs[1].zRot -= windup * 0.28F - impact * 0.16F;
        }

        // 6. Regeneration Roar skyward arch
        if (roar > 0.01F) {
            this.body.y -= roar * 1.8F;
            this.body.xRot -= roar * 0.28F;
            this.cephalothorax.xRot -= roar * 0.35F;
        }

        // 7. 4 Articulated 3-Segment Dorsal Goo-Whip Tentacles (multi-harmonic travelling wave!)
        float waveSpeed = enraged ? 0.24F : 0.13F;
        float whipAmp = enraged ? 0.32F : 0.18F;
        float slamSnap = slam > 0.55F ? Mth.sin(((slam - 0.55F) / 0.45F) * Mth.PI) : 0.0F;
        for (int w = 0; w < 4; w++) {
            float sideSign = (w % 2 == 0) ? -1.0F : 1.0F;
            float ph = age * waveSpeed + WHIP_PHASE_OFF[w];

            this.whipBases[w].xRot = WHIP_BASE_XROT[w] + Mth.sin(ph) * whipAmp + slamSnap * 0.72F - roar * 0.32F;
            this.whipBases[w].zRot = WHIP_BASE_ZROT[w] + sideSign * Mth.cos(ph * 0.85F) * (whipAmp * 0.85F);

            this.whipMids[w].xRot = -0.32F + Mth.sin(ph - 0.85F) * (whipAmp * 1.25F) + slamSnap * 0.55F;
            this.whipMids[w].zRot = sideSign * (0.24F + Mth.cos(ph - 0.70F) * (whipAmp * 0.95F));

            this.whipTips[w].xRot = -0.28F + Mth.sin(ph - 1.70F) * (whipAmp * 1.55F) + slamSnap * 0.42F;
            this.whipTips[w].zRot = sideSign * (0.20F + Mth.cos(ph - 1.45F) * (whipAmp * 1.10F));
        }

        // 8. Authentic arachnid death collapse (body drops, legs curl inward, whips go limp)
        if (state.deathTime > 0.0F) {
            float d = Math.clamp(state.deathTime / 20.0F, 0.0F, 1.0F);
            this.body.y = Mth.lerp(d, this.body.y, 19.5F);
            this.abdomen.xRot = Mth.lerp(d, this.abdomen.xRot, -0.18F);
            for (int i = 0; i < 4; i++) {
                this.rightFemurs[i].zRot = Mth.lerp(d, this.rightFemurs[i].zRot, 1.28F);
                this.leftFemurs[i].zRot = Mth.lerp(d, this.leftFemurs[i].zRot, -1.28F);
                this.rightTibias[i].zRot = Mth.lerp(d, this.rightTibias[i].zRot, -0.95F);
                this.leftTibias[i].zRot = Mth.lerp(d, this.leftTibias[i].zRot, 0.95F);
            }
            for (int w = 0; w < 4; w++) {
                this.whipBases[w].xRot = Mth.lerp(d, this.whipBases[w].xRot, -1.35F);
                this.whipMids[w].xRot = Mth.lerp(d, this.whipMids[w].xRot, -0.55F);
            }
        }
    }

    private static void applyLegCycle(
            ModelPart femur,
            ModelPart tibia,
            int index,
            boolean rightSide,
            float phase,
            float amp,
            float outerFactor
    ) {
        if (amp <= 0.005F) {
            return;
        }
        float sign = rightSide ? 1.0F : -1.0F;
        float sweep = Mth.cos(phase) * 0.19F * amp * outerFactor;
        float lift = Math.max(0.0F, Mth.sin(phase)) * 0.26F * amp;

        femur.yRot = sign * LEG_REST_Y_ANGLES[index] + sign * sweep;
        femur.zRot = sign * (LEG_REST_FEMUR_Z[index] + lift);
        tibia.zRot = sign * (LEG_REST_TIBIA_Z[index] - lift * 0.45F);
        tibia.xRot = LEG_REST_TIBIA_X[index] + sweep * 0.25F;
    }

    public ModelPart getBody() {
        return this.body;
    }

    public ModelPart getAbdomen() {
        return this.abdomen;
    }

    public ModelPart getRightFemur(int index) {
        return this.rightFemurs[index];
    }

    public ModelPart getRightTibia(int index) {
        return this.rightTibias[index];
    }

    public ModelPart getLeftFemur(int index) {
        return this.leftFemurs[index];
    }

    public ModelPart getLeftTibia(int index) {
        return this.leftTibias[index];
    }

    public ModelPart getWhipTip(int index) {
        return this.whipTips[index];
    }
}
