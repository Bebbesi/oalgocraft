package com.latexcraft.v3.mob.aqua.reef.client;

import com.latexcraft.v3.mob.aqua.reef.PhosphorNautilusEntity;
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
 * Sculpted MC 26.4 {@link EntityModel} for {@code latexcraft:v3_phosphor_nautilus}
 * (64x64 non-overlapping Box UV, 28 cubes across 19 articulated bones, zero Z-fighting, zero
 * per-frame allocations).
 *
 * <p>Features an armored multi-chambered logarithmic spiral shell with raised dorsal keel and
 * umbilicus bosses, protective shell hood, twin protruding luminous eyes, articulated ventral
 * siphon jet nozzle, and 8 articulated 2-segment tentacles (16 tentacle bones) tipped with
 * bioluminescent phosphor bulbs.
 */
public final class PhosphorNautilusModel extends EntityModel<PhosphorNautilusRenderState> {

    public static final ModelLayerLocation LAYER_LOCATION = new ModelLayerLocation(
            Identifier.fromNamespaceAndPath("latexcraft", PhosphorNautilusEntity.ENTITY_ID), "main");

    public static final int TENTACLE_COUNT = 8;

    // 8-point symmetric radial tentacle crown around aperture: (x, y, restYaw, restPitch)
    private static final float[][] TENTACLE_ANCHORS = {
            { 1.2F, -1.6F, -0.18F, -0.26F},
            { 2.3F, -0.4F, -0.32F, -0.06F},
            { 2.1F,  1.1F, -0.28F,  0.14F},
            { 0.9F,  2.0F, -0.14F,  0.28F},
            {-1.2F, -1.6F,  0.18F, -0.26F},
            {-2.3F, -0.4F,  0.32F, -0.06F},
            {-2.1F,  1.1F,  0.28F,  0.14F},
            {-0.9F,  2.0F,  0.14F,  0.28F}
    };

    private static final int[][] BASE_UVS = {
            {0, 32}, {10, 32}, {20, 32}, {30, 32},
            {40, 32}, {50, 32}, {0, 38}, {10, 38}
    };

    private static final int[][] TIP_UVS = {
            {0, 44}, {8, 44}, {16, 44}, {24, 44},
            {32, 44}, {40, 44}, {48, 44}, {56, 44}
    };

    private final ModelPart body;
    private final ModelPart headHood;
    private final ModelPart siphon;
    private final ModelPart[] tentacleBases = new ModelPart[TENTACLE_COUNT];
    private final ModelPart[] tentacleTips = new ModelPart[TENTACLE_COUNT];

    public PhosphorNautilusModel(ModelPart root) {
        super(root);
        this.body = root.getChild("body");
        this.headHood = this.body.getChild("head_hood");
        this.siphon = this.headHood.getChild("siphon");
        for (int i = 0; i < TENTACLE_COUNT; i++) {
            this.tentacleBases[i] = this.headHood.getChild("tentacle_" + i);
            this.tentacleTips[i] = this.tentacleBases[i].getChild("tip_" + i);
        }
    }

    public static LayerDefinition createBodyLayer() {
        MeshDefinition mesh = new MeshDefinition();
        PartDefinition root = mesh.getRoot();

        // Armored 5-part logarithmic spiral shell + dorsal keel + twin umbilicus bosses
        PartDefinition body = root.addOrReplaceChild(
                "body",
                CubeListBuilder.create()
                        .texOffs(0, 0).addBox(-3.0F, -5.0F, 1.0F, 6.0F, 8.0F, 5.0F, CubeDeformation.NONE)
                        .texOffs(22, 0).addBox(-2.5F, -8.0F, -2.0F, 5.0F, 3.0F, 7.0F, CubeDeformation.NONE)
                        .texOffs(0, 13).addBox(-3.5F, -5.0F, -3.0F, 7.0F, 5.0F, 4.0F, CubeDeformation.NONE)
                        .texOffs(22, 13).addBox(-2.5F, 0.0F, -1.0F, 5.0F, 3.0F, 5.0F, CubeDeformation.NONE)
                        .texOffs(46, 0).addBox(-1.0F, -10.1F, -1.5F, 2.0F, 2.0F, 6.0F, CubeDeformation.NONE)
                        .texOffs(46, 8).addBox(3.5F, -4.0F, -2.0F, 1.0F, 3.0F, 3.0F, CubeDeformation.NONE)
                        .texOffs(54, 8).addBox(-4.5F, -4.0F, -2.0F, 1.0F, 3.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 16.0F, 0.0F));

        // Cephalopod mantle, armored hood visor & twin luminous phosphor eyes
        PartDefinition headHood = body.addOrReplaceChild(
                "head_hood",
                CubeListBuilder.create()
                        .texOffs(0, 22).addBox(-3.0F, -2.0F, -4.0F, 6.0F, 5.0F, 4.0F, CubeDeformation.NONE)
                        .texOffs(20, 22).addBox(-3.0F, -4.1F, -4.1F, 6.0F, 2.0F, 4.0F, CubeDeformation.NONE)
                        .texOffs(42, 14).addBox(3.05F, -1.2F, -3.0F, 1.0F, 2.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(48, 14).addBox(-4.05F, -1.2F, -3.0F, 1.0F, 2.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -0.8F, -3.1F));

        // Articulated ventral siphon jet nozzle
        headHood.addOrReplaceChild(
                "siphon",
                CubeListBuilder.create()
                        .texOffs(42, 22).addBox(-1.0F, -0.5F, -3.0F, 2.0F, 2.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, 2.6F, -2.0F, 0.25F, 0.0F, 0.0F));

        // 8 articulated 2-segment tentacles with glowing phosphor tips
        for (int i = 0; i < TENTACLE_COUNT; i++) {
            float[] a = TENTACLE_ANCHORS[i];
            PartDefinition base = headHood.addOrReplaceChild(
                    "tentacle_" + i,
                    CubeListBuilder.create()
                            .texOffs(BASE_UVS[i][0], BASE_UVS[i][1])
                            .addBox(-0.5F, -0.5F, -4.0F, 1.0F, 1.0F, 4.0F, CubeDeformation.NONE),
                    PartPose.offsetAndRotation(a[0], a[1], -4.1F, a[3], a[2], 0.0F));

            base.addOrReplaceChild(
                    "tip_" + i,
                    CubeListBuilder.create()
                            .texOffs(TIP_UVS[i][0], TIP_UVS[i][1])
                            .addBox(-0.5F, -0.5F, -3.0F, 1.0F, 1.0F, 3.0F, CubeDeformation.NONE),
                    PartPose.offset(0.0F, 0.0F, -4.1F));
        }

        return LayerDefinition.create(mesh, 64, 64);
    }

    @Override
    public void setupAnim(PhosphorNautilusRenderState state) {
        super.setupAnim(state);
        this.resetPose();

        float age = Float.isFinite(state.ageInTicks) ? state.ageInTicks : 0.0F;
        float jetPulse = Float.isFinite(state.jetPulse) ? Math.clamp(state.jetPulse, 0.0F, 1.0F) : 0.0F;
        float pitch = Float.isFinite(state.verticalPitch) ? Math.clamp(state.verticalPitch, -0.45F, 0.45F) : 0.0F;
        float strike = Float.isFinite(state.strikeProgress) ? Math.clamp(state.strikeProgress, 0.0F, 1.0F) : 0.0F;
        float deathFactor = (Float.isFinite(state.deathTime) && state.deathTime > 0.0F)
                ? Math.clamp(state.deathTime / 18.0F, 0.0F, 1.0F) : 0.0F;
        float alive = 1.0F - deathFactor;

        float strikeArc = Mth.sin(strike * Mth.PI);
        float waveSpeed = state.provoked ? 0.34F : 0.18F;
        float phase = age * waveSpeed;

        // Buoyant shell bobbing + jet pulse pitch kick
        this.body.y += (Mth.sin(age * 0.13F) * 0.90F - jetPulse * 0.45F) * alive;
        this.body.xRot += (pitch + Mth.sin(age * 0.13F - 0.5F) * 0.10F - jetPulse * 0.16F + strikeArc * 0.20F) * alive;
        this.body.zRot += Mth.cos(age * 0.10F) * 0.08F * alive;

        // Subtle hood retraction on siphon jet + forward strike thrust
        this.headHood.z += (jetPulse * 0.55F - strikeArc * 0.75F) * alive;
        this.siphon.xRot += (jetPulse * 0.26F + Mth.sin(age * 0.25F) * 0.08F) * alive;

        // 8 articulated 2-segment tentacles: sinuous phase-staggered curling + flare on tentacle strike
        float streamline = jetPulse * 0.38F - strikeArc * 0.35F;
        for (int i = 0; i < TENTACLE_COUNT; i++) {
            float tPhase = phase + i * (Mth.TWO_PI / TENTACLE_COUNT);
            float sideSign = (i < 4) ? -1.0F : 1.0F;

            float basePitch = Mth.sin(tPhase) * (0.20F + (state.provoked ? 0.08F : 0.0F)) * alive;
            float baseYaw = Mth.cos(tPhase * 0.85F) * 0.16F * alive;
            this.tentacleBases[i].xRot += basePitch - TENTACLE_ANCHORS[i][3] * streamline * alive;
            this.tentacleBases[i].yRot += baseYaw - TENTACLE_ANCHORS[i][2] * streamline * alive;

            // Phosphor tips trail gracefully behind base segment
            this.tentacleTips[i].xRot = (Mth.sin(tPhase - 0.95F) * 0.34F + strikeArc * 0.22F) * alive;
            this.tentacleTips[i].yRot = (Mth.cos(tPhase - 0.95F) * 0.26F + sideSign * 0.06F) * alive;
        }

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
