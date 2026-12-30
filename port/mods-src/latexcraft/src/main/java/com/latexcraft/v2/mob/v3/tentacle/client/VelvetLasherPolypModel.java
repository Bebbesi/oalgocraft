package com.latexcraft.v2.mob.v3.tentacle.client;

import net.minecraft.client.model.EntityModel;
import net.minecraft.client.model.geom.ModelLayerLocation;
import net.minecraft.client.model.geom.ModelPart;
import net.minecraft.client.model.geom.PartPose;
import net.minecraft.client.model.geom.builders.CubeListBuilder;
import net.minecraft.client.model.geom.builders.LayerDefinition;
import net.minecraft.client.model.geom.builders.MeshDefinition;
import net.minecraft.client.model.geom.builders.PartDefinition;
import net.minecraft.resources.Identifier;
import net.minecraft.util.Mth;

/**
 * Articulated MC 26.4 model for {@code latexcraft:velvet_lasher_polyp} using a non-overlapping
 * 64x64 Box-UV atlas and Bliss-calibrated emissive maw/whip overlay.
 *
 * <p>Features a grounded velvet-magenta root calyx with 4 buttress roots, muscular swaying stalk,
 * glowing bioluminescent maw core enclosed by 4 articulated fanged petal jaws, and <b>6 articulated
 * 3-segment whip-tentacles</b> (18 tentacle bones) that coil tightly in ambush and uncoil to lash
 * out with whip-crack propagation.
 */
public class VelvetLasherPolypModel extends EntityModel<VelvetLasherPolypRenderState> {

    public static final int WHIP_COUNT = 6;
    public static final int SEGMENTS_PER_WHIP = 3;

    public static final ModelLayerLocation LAYER_LOCATION = new ModelLayerLocation(
            Identifier.fromNamespaceAndPath("latexcraft", "velvet_lasher_polyp"),
            "main");

    public static final Identifier TEXTURE_LOCATION =
            Identifier.fromNamespaceAndPath("latexcraft", "textures/entity/v3/velvet_lasher_polyp.png");

    public static final Identifier EMISSIVE_TEXTURE_LOCATION =
            Identifier.fromNamespaceAndPath("latexcraft", "textures/entity/v3/velvet_lasher_polyp_emissive.png");

    private static final int[][] WHIP_BASE_UVS = {
        {0, 26}, {8, 26}, {16, 26}, {24, 26}, {32, 26}, {40, 26}
    };
    private static final int[][] WHIP_MID_UVS = {
        {0, 35}, {6, 35}, {12, 35}, {18, 35}, {24, 35}, {30, 35}
    };
    private static final int[][] WHIP_TIP_UVS = {
        {0, 43}, {4, 43}, {8, 43}, {12, 43}, {16, 43}, {20, 43}
    };

    private final ModelPart rootPart;
    private final ModelPart rootBulb;
    private final ModelPart stalkNeck;
    private final ModelPart mawCore;
    private final ModelPart[] petals = new ModelPart[4];
    private final ModelPart[] whipBase = new ModelPart[WHIP_COUNT];
    private final ModelPart[] whipMid = new ModelPart[WHIP_COUNT];
    private final ModelPart[] whipTip = new ModelPart[WHIP_COUNT];

    public VelvetLasherPolypModel(ModelPart root) {
        super(root);
        this.rootPart = root.getChild("root");
        this.rootBulb = this.rootPart.getChild("root_bulb");
        this.stalkNeck = this.rootBulb.getChild("stalk_neck");
        this.mawCore = this.stalkNeck.getChild("maw_core");

        this.petals[0] = this.mawCore.getChild("petal_north");
        this.petals[1] = this.mawCore.getChild("petal_south");
        this.petals[2] = this.mawCore.getChild("petal_east");
        this.petals[3] = this.mawCore.getChild("petal_west");

        for (int i = 0; i < WHIP_COUNT; i++) {
            this.whipBase[i] = this.stalkNeck.getChild("whip_" + i + "_base");
            this.whipMid[i] = this.whipBase[i].getChild("whip_" + i + "_mid");
            this.whipTip[i] = this.whipMid[i].getChild("whip_" + i + "_tip");
        }
    }

    public static LayerDefinition createBodyLayer() {
        MeshDefinition mesh = new MeshDefinition();
        PartDefinition partRoot = mesh.getRoot();

        PartDefinition root = partRoot.addOrReplaceChild(
                "root",
                CubeListBuilder.create(),
                PartPose.offset(0.0F, 24.0F, 0.0F));

        // Grounded bulbous velvet-magenta root calyx (10x5x10)
        PartDefinition bulb = root.addOrReplaceChild(
                "root_bulb",
                CubeListBuilder.create()
                        .texOffs(0, 0).addBox(-5.0F, -5.0F, -5.0F, 10.0F, 5.0F, 10.0F),
                PartPose.offset(0.0F, 0.0F, 0.0F));

        // 4 Ground-anchoring root buttress tendrils strictly outside x/z = +/-5 (zero overlap)
        bulb.addOrReplaceChild(
                "root_tendril_0",
                CubeListBuilder.create().texOffs(0, 52).addBox(-1.0F, 0.0F, -4.0F, 2.0F, 2.0F, 4.0F),
                PartPose.offsetAndRotation(0.0F, -2.0F, -5.0F, 0.0F, 0.0F, 0.0F));
        bulb.addOrReplaceChild(
                "root_tendril_1",
                CubeListBuilder.create().texOffs(12, 52).addBox(-1.0F, 0.0F, -4.0F, 2.0F, 2.0F, 4.0F),
                PartPose.offsetAndRotation(0.0F, -2.0F, 5.0F, 0.0F, Mth.PI, 0.0F));
        bulb.addOrReplaceChild(
                "root_tendril_2",
                CubeListBuilder.create().texOffs(24, 52).addBox(-1.0F, 0.0F, -4.0F, 2.0F, 2.0F, 4.0F),
                PartPose.offsetAndRotation(5.0F, -2.0F, 0.0F, 0.0F, -Mth.HALF_PI, 0.0F));
        bulb.addOrReplaceChild(
                "root_tendril_3",
                CubeListBuilder.create().texOffs(36, 52).addBox(-1.0F, 0.0F, -4.0F, 2.0F, 2.0F, 4.0F),
                PartPose.offsetAndRotation(-5.0F, -2.0F, 0.0F, 0.0F, Mth.HALF_PI, 0.0F));

        // Muscular swaying polyp stalk strictly above root_bulb (y = -6..0)
        PartDefinition stalk = bulb.addOrReplaceChild(
                "stalk_neck",
                CubeListBuilder.create()
                        .texOffs(40, 0).addBox(-3.0F, -6.0F, -3.0F, 6.0F, 6.0F, 6.0F),
                PartPose.offset(0.0F, -5.0F, 0.0F));

        // Glowing inner bioluminescent maw core strictly above stalk_neck (y = -4..0)
        PartDefinition maw = stalk.addOrReplaceChild(
                "maw_core",
                CubeListBuilder.create()
                        .texOffs(0, 15).addBox(-3.0F, -4.0F, -3.0F, 6.0F, 4.0F, 6.0F),
                PartPose.offset(0.0F, -6.0F, 0.0F));

        // 4 Articulated fanged petal jaws hinged strictly outside +/-3.1 (zero coplanar Z-fighting)
        maw.addOrReplaceChild(
                "petal_north",
                CubeListBuilder.create().texOffs(24, 15).addBox(-2.0F, -5.0F, -1.0F, 4.0F, 5.0F, 1.0F),
                PartPose.offsetAndRotation(0.0F, -2.0F, -3.1F, -0.35F, 0.0F, 0.0F));
        maw.addOrReplaceChild(
                "petal_south",
                CubeListBuilder.create().texOffs(34, 15).addBox(-2.0F, -5.0F, -1.0F, 4.0F, 5.0F, 1.0F),
                PartPose.offsetAndRotation(0.0F, -2.0F, 3.1F, -0.35F, Mth.PI, 0.0F));
        maw.addOrReplaceChild(
                "petal_east",
                CubeListBuilder.create().texOffs(44, 15).addBox(-2.0F, -5.0F, -1.0F, 4.0F, 5.0F, 1.0F),
                PartPose.offsetAndRotation(3.1F, -2.0F, 0.0F, -0.35F, -Mth.HALF_PI, 0.0F));
        maw.addOrReplaceChild(
                "petal_west",
                CubeListBuilder.create().texOffs(54, 15).addBox(-2.0F, -5.0F, -1.0F, 4.0F, 5.0F, 1.0F),
                PartPose.offsetAndRotation(-3.1F, -2.0F, 0.0F, -0.35F, Mth.HALF_PI, 0.0F));

        // 6 Articulated 3-segment whip-tentacles (18 tentacle bones) rising radially from stalk
        float radius = 3.6F;
        for (int i = 0; i < WHIP_COUNT; i++) {
            float az = (float) Math.toRadians(i * 60.0);
            float ox = Mth.sin(az) * radius;
            float oz = -Mth.cos(az) * radius;

            PartDefinition base = stalk.addOrReplaceChild(
                    "whip_" + i + "_base",
                    CubeListBuilder.create()
                            .texOffs(WHIP_BASE_UVS[i][0], WHIP_BASE_UVS[i][1])
                            .addBox(-1.0F, -6.0F, -1.0F, 2.0F, 6.0F, 2.0F),
                    PartPose.offsetAndRotation(ox, -4.0F, oz, -0.42F, az, 0.0F));

            PartDefinition mid = base.addOrReplaceChild(
                    "whip_" + i + "_mid",
                    CubeListBuilder.create()
                            .texOffs(WHIP_MID_UVS[i][0], WHIP_MID_UVS[i][1])
                            .addBox(-1.0F, -6.0F, -0.5F, 2.0F, 6.0F, 1.0F),
                    PartPose.offsetAndRotation(0.0F, -6.0F, 0.0F, 0.34F, 0.0F, 0.0F));

            mid.addOrReplaceChild(
                    "whip_" + i + "_tip",
                    CubeListBuilder.create()
                            .texOffs(WHIP_TIP_UVS[i][0], WHIP_TIP_UVS[i][1])
                            .addBox(-0.5F, -6.0F, -0.5F, 1.0F, 6.0F, 1.0F),
                    PartPose.offsetAndRotation(0.0F, -6.0F, 0.0F, 0.38F, 0.0F, 0.0F));
        }

        return LayerDefinition.create(mesh, 64, 64);
    }

    @Override
    public void setupAnim(VelvetLasherPolypRenderState state) {
        this.resetPose();

        float age = Float.isFinite(state.ageInTicks) ? state.ageInTicks : 0.0F;
        float yRotDeg = Float.isFinite(state.yRot) ? Math.clamp(state.yRot, -55.0F, 55.0F) : 0.0F;
        float xRotDeg = Float.isFinite(state.xRot) ? Math.clamp(state.xRot, -35.0F, 35.0F) : 0.0F;
        float coil = state.coiled ? 1.0F : 0.0F;
        float charge = Math.clamp(Float.isFinite(state.lashChargeProgress) ? state.lashChargeProgress : 0.0F, 0.0F, 1.0F);
        float strike = Math.clamp(Float.isFinite(state.lashStrikeProgress) ? state.lashStrikeProgress : 0.0F, 0.0F, 1.0F);
        float death = Float.isFinite(state.deathTime) ? Math.max(0.0F, state.deathTime) : 0.0F;

        float t = age * 0.13F;
        float strikeWave = Mth.sin(strike * Mth.PI);
        float active = 1.0F - coil;

        // Stalk posture: compresses tightly when coiled in ambush, rises and sways menacingly when active
        this.stalkNeck.y += coil * 2.4F - charge * 1.1F + strikeWave * 0.85F;
        this.stalkNeck.yRot += yRotDeg * Mth.DEG_TO_RAD * 0.55F * active;
        this.stalkNeck.xRot += Mth.sin(t * 0.85F) * 0.08F * active
                + xRotDeg * Mth.DEG_TO_RAD * 0.35F * active
                - charge * 0.24F
                + strikeWave * 0.38F;
        this.stalkNeck.zRot += Mth.cos(t * 0.72F) * 0.07F * active;

        // Glowing maw breathing pulse
        float mawPulse = 1.0F + (0.04F + 0.07F * charge + 0.08F * strikeWave) * Mth.sin(t * 2.5F);
        this.mawCore.xScale = mawPulse;
        this.mawCore.zScale = mawPulse;

        // 4 Fanged petal jaws: seal shut over maw when coiled, flare wide during ambush/lash!
        float petalBase = coil * 0.88F - active * 0.30F - charge * 0.34F - strikeWave * 0.42F;
        for (int p = 0; p < 4; p++) {
            float flutter = Mth.sin(t * 1.9F + p * 1.5708F) * (0.04F + 0.09F * active);
            this.petals[p].xRot += petalBase + flutter;
        }

        // 6 Articulated 3-segment whip-tentacles: tightly spiraled bud when coiled,
        // high-arching multi-harmonic whip strikes when active!
        float wt = t * (1.05F + 0.60F * active + 0.50F * charge);
        float amp = 0.06F + 0.20F * active + 0.12F * charge;

        for (int i = 0; i < WHIP_COUNT; i++) {
            float phi = i * 1.0471976F;
            float w0 = Mth.sin(wt + phi) + 0.35F * Mth.sin(2.2F * wt + 1.5F * phi);
            float w1 = Mth.sin(wt + phi - 0.80F) + 0.40F * Mth.sin(2.2F * wt + 1.5F * phi - 1.35F);
            float w2 = Mth.sin(wt + phi - 1.60F) + 0.46F * Mth.sin(2.2F * wt + 1.5F * phi - 2.50F);

            // Staggered whip-crack strike wave propagating from base -> mid -> tip
            float whipCrack0 = Mth.sin(Math.clamp(strike * 1.35F, 0.0F, 1.0F) * Mth.PI);
            float whipCrack1 = Mth.sin(Math.clamp((strike - 0.12F) * 1.35F, 0.0F, 1.0F) * Mth.PI);
            float whipCrack2 = Mth.sin(Math.clamp((strike - 0.24F) * 1.35F, 0.0F, 1.0F) * Mth.PI);

            // Positive xRot curls whip INWARD toward center; negative xRot lashes OUTWARD!
            this.whipBase[i].xRot += coil * 0.68F + charge * 0.44F - whipCrack0 * 1.05F + w0 * amp * 0.80F;
            this.whipBase[i].zRot += coil * 0.26F + Mth.cos(wt * 0.9F + phi) * amp * 0.45F;

            this.whipMid[i].xRot += coil * 0.72F + charge * 0.48F - whipCrack1 * 0.92F + w1 * amp * 1.15F;
            this.whipMid[i].zRot += Mth.cos(wt * 0.9F + phi - 0.85F) * amp * 0.62F;

            this.whipTip[i].xRot += coil * 0.76F + charge * 0.35F - whipCrack2 * 0.85F + w2 * amp * 1.45F;
            this.whipTip[i].zRot += Mth.cos(wt * 0.9F + phi - 1.70F) * amp * 0.78F;
        }

        // Death wilt: stalk collapses downward and whips splay limp on the ground
        if (death > 0.0F) {
            float d = Math.clamp(death / 20.0F, 0.0F, 1.0F);
            this.stalkNeck.y += d * 4.5F;
            this.stalkNeck.xRot += d * 0.65F;
            for (int p = 0; p < 4; p++) {
                this.petals[p].xRot -= d * 0.55F;
            }
            for (int i = 0; i < WHIP_COUNT; i++) {
                this.whipBase[i].xRot -= d * 0.85F;
                this.whipMid[i].xRot -= d * 0.35F;
            }
        }
    }

    public ModelPart getStalkNeck() {
        return this.stalkNeck;
    }

    public ModelPart getPetal(int index) {
        return this.petals[index];
    }

    public ModelPart getWhipBase(int index) {
        return this.whipBase[index];
    }

    public ModelPart getWhipMid(int index) {
        return this.whipMid[index];
    }

    public ModelPart getWhipTip(int index) {
        return this.whipTip[index];
    }
}
