package com.latexcraft.v2.mob.v3.aquatic.client;

import com.latexcraft.v2.mob.v3.aquatic.PearlescentNautilusEntity;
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
 * MC 26.4 {@link EntityModel} for {@code latexcraft:pearlescent_nautilus} (64x64 Box UV, zero UV
 * overlap, zero coplanar Z-fighting).
 *
 * <p>Features a sculpted multi-chambered pearlescent spiral shell with twin umbilicus bosses,
 * armored hood, luminous cyan eyes, and 6 articulated 2-segment waving tentacles ({@code 12}
 * tentacle bones) arranged radially around the front hood.
 */
public class PearlescentNautilusModel extends EntityModel<PearlescentNautilusRenderState> {
    public static final ModelLayerLocation LAYER_LOCATION = new ModelLayerLocation(
            Identifier.fromNamespaceAndPath("latexcraft", PearlescentNautilusEntity.ENTITY_ID), "main");

    public static final int TENTACLE_COUNT = 6;

    // 6-point symmetric radial crown around front hood: (x, y, restYaw, restPitch)
    private static final float[][] TENTACLE_ANCHORS = {
            { 1.8F, -1.0F, -0.26F, -0.20F},
            { 2.3F,  0.5F, -0.34F,  0.04F},
            { 1.4F,  1.8F, -0.20F,  0.24F},
            {-1.8F, -1.0F,  0.26F, -0.20F},
            {-2.3F,  0.5F,  0.34F,  0.04F},
            {-1.4F,  1.8F,  0.20F,  0.24F}
    };

    private static final int[][] BASE_UVS = {
            {0, 34}, {12, 34}, {24, 34}, {36, 34}, {48, 34}, {0, 41}
    };
    private static final int[][] TIP_UVS = {
            {12, 41}, {22, 41}, {32, 41}, {42, 41}, {52, 41}, {0, 48}
    };

    private final ModelPart body;
    private final ModelPart headHood;
    private final ModelPart[] tentacleBases = new ModelPart[TENTACLE_COUNT];
    private final ModelPart[] tentacleTips = new ModelPart[TENTACLE_COUNT];

    public PearlescentNautilusModel(ModelPart root) {
        super(root);
        this.body = root.getChild("body");
        this.headHood = this.body.getChild("head_hood");
        for (int i = 0; i < TENTACLE_COUNT; i++) {
            this.tentacleBases[i] = this.headHood.getChild("tentacle_" + i);
            this.tentacleTips[i] = this.tentacleBases[i].getChild("tip_" + i);
        }
    }

    public static LayerDefinition createBodyLayer() {
        MeshDefinition mesh = new MeshDefinition();
        PartDefinition root = mesh.getRoot();

        // Sculpted 4-chamber logarithmic spiral shell + raised twin umbilicus hubs (zero overlapping boxes!)
        PartDefinition body = root.addOrReplaceChild(
                "body",
                CubeListBuilder.create()
                        .texOffs(0, 0).addBox(-3.0F, -5.0F, 1.0F, 6.0F, 8.0F, 5.0F, CubeDeformation.NONE)
                        .texOffs(22, 0).addBox(-2.5F, -8.0F, -2.0F, 5.0F, 3.0F, 7.0F, CubeDeformation.NONE)
                        .texOffs(0, 14).addBox(-3.5F, -5.0F, -3.0F, 7.0F, 5.0F, 4.0F, CubeDeformation.NONE)
                        .texOffs(22, 11).addBox(-2.5F, 0.0F, -1.0F, 5.0F, 3.0F, 5.0F, CubeDeformation.NONE)
                        .texOffs(46, 0).addBox(3.5F, -4.0F, -2.0F, 1.0F, 3.0F, 3.0F, CubeDeformation.NONE)
                        .texOffs(46, 7).addBox(-4.5F, -4.0F, -2.0F, 1.0F, 3.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 16.0F, 0.0F));

        // Soft mantle hood + armored visor + twin glowing cyan eyes
        PartDefinition headHood = body.addOrReplaceChild(
                "head_hood",
                CubeListBuilder.create()
                        .texOffs(0, 24).addBox(-3.0F, -2.0F, -4.0F, 6.0F, 5.0F, 4.0F, CubeDeformation.NONE)
                        .texOffs(20, 24).addBox(-2.5F, -3.0F, -3.5F, 5.0F, 1.0F, 3.0F, CubeDeformation.NONE)
                        .texOffs(42, 14).addBox(3.0F, -1.0F, -3.0F, 1.0F, 2.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(42, 19).addBox(-4.0F, -1.0F, -3.0F, 1.0F, 2.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -1.0F, -3.0F));

        // 6 articulated 2-segment waving tentacles arranged radially around the front hood
        for (int i = 0; i < TENTACLE_COUNT; i++) {
            float[] a = TENTACLE_ANCHORS[i];
            PartDefinition base = headHood.addOrReplaceChild(
                    "tentacle_" + i,
                    CubeListBuilder.create()
                            .texOffs(BASE_UVS[i][0], BASE_UVS[i][1])
                            .addBox(-0.5F, -0.5F, -5.0F, 1.0F, 1.0F, 5.0F, CubeDeformation.NONE),
                    PartPose.offsetAndRotation(a[0], a[1], -4.0F, a[3], a[2], 0.0F));

            base.addOrReplaceChild(
                    "tip_" + i,
                    CubeListBuilder.create()
                            .texOffs(TIP_UVS[i][0], TIP_UVS[i][1])
                            .addBox(-0.5F, -0.5F, -4.0F, 1.0F, 1.0F, 4.0F, CubeDeformation.NONE),
                    PartPose.offset(0.0F, 0.0F, -5.0F));
        }

        return LayerDefinition.create(mesh, 64, 64);
    }

    @Override
    public void setupAnim(PearlescentNautilusRenderState state) {
        super.setupAnim(state);
        this.resetPose();

        float age = Float.isFinite(state.ageInTicks) ? state.ageInTicks : 0.0F;
        float jetPulse = Float.isFinite(state.jetPulse) ? Math.clamp(state.jetPulse, 0.0F, 1.0F) : 0.0F;
        float deathFactor = (Float.isFinite(state.deathTime) && state.deathTime > 0.0F)
                ? Math.clamp(state.deathTime / 18.0F, 0.0F, 1.0F) : 0.0F;
        float aliveScale = 1.0F - deathFactor;

        float waveSpeed = state.startled ? 0.38F : 0.19F;
        float phase = age * waveSpeed;

        // Rhythmic buoyant shell bobbing, gentle roll, and siphon jet pitch
        float safePitch = Float.isFinite(state.verticalPitch) ? Math.clamp(state.verticalPitch, -0.45F, 0.45F) : 0.0F;
        this.body.y += (Mth.sin(age * 0.12F) * 0.95F - jetPulse * 0.45F) * aliveScale;
        this.body.xRot = (safePitch + Mth.sin(age * 0.12F - 0.6F) * 0.10F - jetPulse * 0.16F) * aliveScale;
        this.body.zRot = Mth.cos(age * 0.09F) * 0.08F * aliveScale;

        // Subtle hood retraction during startled/jet burst
        this.headHood.z += (jetPulse * 0.65F + (state.startled ? 0.55F : 0.0F)) * aliveScale;

        // 6 articulated 2-segment tentacles: phase-staggered sinuous wave + streamline tuck on jet pulse
        float streamline = jetPulse * 0.42F + (state.startled ? 0.25F : 0.0F);
        for (int i = 0; i < TENTACLE_COUNT; i++) {
            float tPhase = phase + i * (Mth.TWO_PI / TENTACLE_COUNT);
            float sideSign = (i < 3) ? -1.0F : 1.0F;

            float basePitchWave = Mth.sin(tPhase) * 0.22F * aliveScale;
            float baseYawWave = Mth.cos(tPhase * 0.85F) * 0.16F * aliveScale;
            this.tentacleBases[i].xRot += basePitchWave - TENTACLE_ANCHORS[i][3] * streamline * aliveScale;
            this.tentacleBases[i].yRot += baseYawWave - TENTACLE_ANCHORS[i][2] * streamline * aliveScale;

            // Tip lags smoothly behind base segment for graceful underwater curling
            this.tentacleTips[i].xRot = Mth.sin(tPhase - 0.95F) * 0.34F * aliveScale;
            this.tentacleTips[i].yRot = (Mth.cos(tPhase - 0.95F) * 0.26F + sideSign * 0.06F) * aliveScale;
        }

        // Death tumble onto shell side
        if (deathFactor > 0.001F) {
            float ease = deathFactor * deathFactor * (3.0F - 2.0F * deathFactor);
            this.body.zRot += Mth.HALF_PI * ease;
            this.body.y += 3.0F * ease;
            this.headHood.z += 1.2F * ease;
        }
    }

    public ModelPart getTentacleBase(int index) {
        return this.tentacleBases[index];
    }

    public ModelPart getTentacleTip(int index) {
        return this.tentacleTips[index];
    }
}
