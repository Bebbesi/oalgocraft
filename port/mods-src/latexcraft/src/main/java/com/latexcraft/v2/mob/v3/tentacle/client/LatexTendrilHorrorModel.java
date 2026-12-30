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
 * Articulated MC 26.4 model for {@code latexcraft:latex_tendril_horror} using a non-overlapping
 * 64x64 Box-UV atlas and Bliss-calibrated emissive overlay.
 *
 * <p>Features a hovering glossy-black latex teardrop core, 3-eyed ocular crown, dorsal crest,
 * cheek fins, lower mantle, and <b>6 articulated 3-segment writhing tentacles</b> (18 tentacle
 * bones) animated via multi-harmonic travelling wave kinematics.
 */
public class LatexTendrilHorrorModel extends EntityModel<LatexTendrilHorrorRenderState> {

    public static final int TENTACLE_COUNT = 6;
    public static final int SEGMENTS_PER_TENTACLE = 3;

    public static final ModelLayerLocation LAYER_LOCATION = new ModelLayerLocation(
            Identifier.fromNamespaceAndPath("latexcraft", "latex_tendril_horror"),
            "main");

    public static final Identifier TEXTURE_LOCATION =
            Identifier.fromNamespaceAndPath("latexcraft", "textures/entity/v3/latex_tendril_horror.png");

    public static final Identifier EMISSIVE_TEXTURE_LOCATION =
            Identifier.fromNamespaceAndPath("latexcraft", "textures/entity/v3/latex_tendril_horror_emissive.png");

    private static final int[][] BASE_UVS = {
        {0, 28}, {12, 28}, {24, 28}, {36, 28}, {48, 28}, {0, 38}
    };
    private static final int[][] MID_UVS = {
        {12, 38}, {20, 38}, {28, 38}, {36, 38}, {44, 38}, {52, 38}
    };
    private static final int[][] TIP_UVS = {
        {0, 48}, {6, 48}, {12, 48}, {18, 48}, {24, 48}, {30, 48}
    };

    private final ModelPart rootPart;
    private final ModelPart coreBody;
    private final ModelPart ocularCrown;
    private final ModelPart dorsalCrest;
    private final ModelPart cheekFinLeft;
    private final ModelPart cheekFinRight;
    private final ModelPart lowerMantle;
    private final ModelPart[] tentacleBase = new ModelPart[TENTACLE_COUNT];
    private final ModelPart[] tentacleMid = new ModelPart[TENTACLE_COUNT];
    private final ModelPart[] tentacleTip = new ModelPart[TENTACLE_COUNT];

    public LatexTendrilHorrorModel(ModelPart root) {
        super(root);
        this.rootPart = root.getChild("root");
        this.coreBody = this.rootPart.getChild("core_body");
        this.ocularCrown = this.coreBody.getChild("ocular_crown");
        this.dorsalCrest = this.coreBody.getChild("dorsal_crest");
        this.cheekFinLeft = this.coreBody.getChild("cheek_fin_left");
        this.cheekFinRight = this.coreBody.getChild("cheek_fin_right");
        this.lowerMantle = this.coreBody.getChild("lower_mantle");

        for (int i = 0; i < TENTACLE_COUNT; i++) {
            this.tentacleBase[i] = this.coreBody.getChild("tentacle_" + i + "_base");
            this.tentacleMid[i] = this.tentacleBase[i].getChild("tentacle_" + i + "_mid");
            this.tentacleTip[i] = this.tentacleMid[i].getChild("tentacle_" + i + "_tip");
        }
    }

    public static LayerDefinition createBodyLayer() {
        MeshDefinition mesh = new MeshDefinition();
        PartDefinition partRoot = mesh.getRoot();

        PartDefinition root = partRoot.addOrReplaceChild(
                "root",
                CubeListBuilder.create(),
                PartPose.offset(0.0F, 24.0F, 0.0F));

        // Central hovering glossy-black latex core (8x9x8)
        PartDefinition core = root.addOrReplaceChild(
                "core_body",
                CubeListBuilder.create()
                        .texOffs(0, 0).addBox(-4.0F, -5.0F, -4.0F, 8.0F, 9.0F, 8.0F),
                PartPose.offset(0.0F, -14.0F, 0.0F));

        // Tri-ocular brow crown seated cleanly above core (y = -9..-5, zero overlap)
        core.addOrReplaceChild(
                "ocular_crown",
                CubeListBuilder.create()
                        .texOffs(32, 0).addBox(-3.0F, -4.0F, -3.0F, 6.0F, 4.0F, 6.0F),
                PartPose.offset(0.0F, -5.0F, -1.0F));

        // Dorsal aerodynamic latex ridge fin behind core (z = 4..8, zero overlap)
        core.addOrReplaceChild(
                "dorsal_crest",
                CubeListBuilder.create()
                        .texOffs(32, 10).addBox(-1.0F, -2.0F, 0.0F, 2.0F, 6.0F, 4.0F),
                PartPose.offset(0.0F, -4.0F, 4.0F));

        // Flanking glossy cheek fins strictly outside x = +/-4 (zero overlap)
        core.addOrReplaceChild(
                "cheek_fin_left",
                CubeListBuilder.create()
                        .texOffs(44, 10).addBox(-2.0F, -2.0F, -1.5F, 2.0F, 5.0F, 3.0F),
                PartPose.offsetAndRotation(-4.0F, -3.0F, -1.0F, 0.0F, 0.18F, -0.14F));

        core.addOrReplaceChild(
                "cheek_fin_right",
                CubeListBuilder.create()
                        .texOffs(54, 10).addBox(0.0F, -2.0F, -1.5F, 2.0F, 5.0F, 3.0F),
                PartPose.offsetAndRotation(4.0F, -3.0F, -1.0F, 0.0F, -0.18F, 0.14F));

        // Tapered lower mantle skirt strictly below y = 4 (y = 4..8, zero overlap)
        core.addOrReplaceChild(
                "lower_mantle",
                CubeListBuilder.create()
                        .texOffs(0, 17).addBox(-3.0F, 0.0F, -3.0F, 6.0F, 4.0F, 6.0F),
                PartPose.offset(0.0F, 4.0F, 0.0F));

        // 6 Articulated 3-segment writhing tentacles (18 tentacle bones) arranged radially around core
        float radius = 4.6F;
        for (int i = 0; i < TENTACLE_COUNT; i++) {
            float az = (float) Math.toRadians(i * 60.0 + 30.0);
            float ox = Mth.sin(az) * radius;
            float oz = -Mth.cos(az) * radius;

            PartDefinition base = core.addOrReplaceChild(
                    "tentacle_" + i + "_base",
                    CubeListBuilder.create()
                            .texOffs(BASE_UVS[i][0], BASE_UVS[i][1])
                            .addBox(-1.5F, 0.0F, -1.5F, 3.0F, 6.0F, 3.0F),
                    PartPose.offsetAndRotation(ox, 2.0F, oz, -0.32F, az, 0.0F));

            PartDefinition mid = base.addOrReplaceChild(
                    "tentacle_" + i + "_mid",
                    CubeListBuilder.create()
                            .texOffs(MID_UVS[i][0], MID_UVS[i][1])
                            .addBox(-1.0F, 0.0F, -1.0F, 2.0F, 6.0F, 2.0F),
                    PartPose.offsetAndRotation(0.0F, 6.0F, 0.0F, 0.24F, 0.0F, 0.0F));

            mid.addOrReplaceChild(
                    "tentacle_" + i + "_tip",
                    CubeListBuilder.create()
                            .texOffs(TIP_UVS[i][0], TIP_UVS[i][1])
                            .addBox(-1.0F, 0.0F, -0.5F, 2.0F, 5.0F, 1.0F),
                    PartPose.offsetAndRotation(0.0F, 6.0F, 0.0F, 0.28F, 0.0F, 0.0F));
        }

        return LayerDefinition.create(mesh, 64, 64);
    }

    @Override
    public void setupAnim(LatexTendrilHorrorRenderState state) {
        this.resetPose();

        float age = Float.isFinite(state.ageInTicks) ? state.ageInTicks : 0.0F;
        float walkSpeed = Math.clamp(Float.isFinite(state.walkAnimationSpeed) ? state.walkAnimationSpeed : 0.0F, 0.0F, 1.0F);
        float yRotDeg = Float.isFinite(state.yRot) ? Math.clamp(state.yRot, -60.0F, 60.0F) : 0.0F;
        float xRotDeg = Float.isFinite(state.xRot) ? Math.clamp(state.xRot, -45.0F, 45.0F) : 0.0F;
        float grab = Math.clamp(Float.isFinite(state.grabProgress) ? state.grabProgress : 0.0F, 0.0F, 1.0F);
        float strike = Math.clamp(Float.isFinite(state.strikeProgress) ? state.strikeProgress : 0.0F, 0.0F, 1.0F);
        float death = Float.isFinite(state.deathTime) ? Math.max(0.0F, state.deathTime) : 0.0F;

        float t = age * 0.14F;
        float strikeWave = Mth.sin(strike * Mth.PI);

        // Hover float oscillation + stalk forward lean + grab/strike dynamics
        this.coreBody.y += Mth.sin(t * 0.85F) * 1.45F - grab * 1.35F + strikeWave * 1.10F;
        this.coreBody.xRot += 0.08F * walkSpeed + Mth.sin(t * 0.65F) * 0.06F - grab * 0.16F + strikeWave * 0.28F;
        this.coreBody.zRot += Mth.cos(t * 0.55F) * 0.07F;

        // Head / ocular crown gaze tracking + fin flutter
        this.ocularCrown.yRot += yRotDeg * Mth.DEG_TO_RAD * 0.65F;
        this.ocularCrown.xRot += xRotDeg * Mth.DEG_TO_RAD * 0.55F - grab * 0.14F;
        this.dorsalCrest.xRot += Mth.sin(t * 1.4F) * 0.12F + grab * 0.20F;
        this.cheekFinLeft.zRot -= Mth.sin(t * 1.7F) * 0.12F + grab * 0.25F;
        this.cheekFinRight.zRot += Mth.sin(t * 1.7F) * 0.12F + grab * 0.25F;
        this.lowerMantle.yScale = 1.0F + 0.06F * Mth.sin(t * 2.1F);

        // Multi-harmonic travelling wave kinematics across all 6 x 3 = 18 tentacle bones
        float speedBoost = 1.0F + 0.35F * walkSpeed + 0.55F * grab;
        float wt = t * 1.25F * speedBoost;
        float amp = 0.22F + 0.10F * walkSpeed + 0.14F * grab;

        for (int i = 0; i < TENTACLE_COUNT; i++) {
            float phi = i * 1.0471976F; // 60 deg phase stagger

            // Primary + 2nd harmonic travelling wave with downstream phase lag
            float w0 = Mth.sin(wt + phi) + 0.36F * Mth.sin(2.15F * wt + 1.70F * phi);
            float w1 = Mth.sin(wt + phi - 0.85F) + 0.42F * Mth.sin(2.15F * wt + 1.70F * phi - 1.40F);
            float w2 = Mth.sin(wt + phi - 1.70F) + 0.48F * Mth.sin(2.15F * wt + 1.70F * phi - 2.60F);

            // Orthogonal lateral sway for 3D figure-8 Lissajous motion
            float lat0 = Mth.cos(wt * 0.85F + phi * 1.3F);
            float lat1 = Mth.cos(wt * 0.85F + phi * 1.3F - 0.90F);
            float lat2 = Mth.cos(wt * 0.85F + phi * 1.3F - 1.80F);

            // Grab telegraph flares tentacles wide upward; strike snaps them inward in constriction!
            float radialFlare = -grab * 0.62F + strikeWave * 0.86F;

            this.tentacleBase[i].xRot += w0 * amp * 0.78F + radialFlare;
            this.tentacleBase[i].zRot += lat0 * amp * 0.48F;

            this.tentacleMid[i].xRot += w1 * amp * 1.15F - grab * 0.28F + strikeWave * 0.54F;
            this.tentacleMid[i].zRot += lat1 * amp * 0.65F;

            this.tentacleTip[i].xRot += w2 * amp * 1.50F + strikeWave * 0.42F;
            this.tentacleTip[i].zRot += lat2 * amp * 0.82F;
        }

        // Death collapse: hover fails and core slumps downward with limp splayed tentacles
        if (death > 0.0F) {
            float d = Math.clamp(death / 20.0F, 0.0F, 1.0F);
            this.coreBody.y += d * 10.5F;
            this.coreBody.xRot += d * 0.55F;
            for (int i = 0; i < TENTACLE_COUNT; i++) {
                this.tentacleBase[i].xRot -= d * 0.75F;
                this.tentacleMid[i].xRot += d * 0.35F;
                this.tentacleTip[i].xRot += d * 0.25F;
            }
        }
    }

    public ModelPart getCoreBody() {
        return this.coreBody;
    }

    public ModelPart getTentacleBase(int index) {
        return this.tentacleBase[index];
    }

    public ModelPart getTentacleMid(int index) {
        return this.tentacleMid[index];
    }

    public ModelPart getTentacleTip(int index) {
        return this.tentacleTip[index];
    }
}
