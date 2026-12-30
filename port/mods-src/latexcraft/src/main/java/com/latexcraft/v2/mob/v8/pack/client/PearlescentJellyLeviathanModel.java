package com.latexcraft.v2.mob.v8.pack.client;

import com.latexcraft.v2.mob.v8.pack.PearlescentJellyLeviathanEntity;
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
 * Articulated giant medusa model for {@code latexcraft:pearlescent_jelly_leviathan} (128x128
 * zero-overlap Box-UV, 16 cubes: 3-tier pulsing pearlescent dome + glowing nucleus + 6 articulated
 * 2-segment trailing oral tentacles [12 bones], zero per-frame allocations).
 */
public final class PearlescentJellyLeviathanModel extends EntityModel<PearlescentJellyLeviathanRenderState> {

    public static final int TENTACLE_COUNT = 6;

    public static final ModelLayerLocation LAYER_LOCATION = new ModelLayerLocation(
            Identifier.fromNamespaceAndPath("latexcraft", PearlescentJellyLeviathanEntity.ENTITY_ID), "main");

    public static final Identifier TEXTURE_LOCATION = Identifier.fromNamespaceAndPath(
            "latexcraft", "textures/entity/v8/" + PearlescentJellyLeviathanEntity.ENTITY_ID + ".png");

    public static final Identifier EMISSIVE_TEXTURE_LOCATION = Identifier.fromNamespaceAndPath(
            "latexcraft", "textures/entity/v8/" + PearlescentJellyLeviathanEntity.ENTITY_ID + "_emissive.png");

    private static final int[][] TENT_UP_UV = {
            {120, 0}, {120, 12}, {64, 19}, {72, 19}, {80, 19}, {88, 19}
    };
    private static final int[][] TENT_LO_UV = {
            {96, 19}, {100, 19}, {104, 19}, {108, 19}, {112, 19}, {116, 19}
    };
    private static final float[][] TENT_POS = {
            { 5.0F, 0.0F}, { 2.5F,  4.3F}, {-2.5F,  4.3F},
            {-5.0F, 0.0F}, {-2.5F, -4.3F}, { 2.5F, -4.3F}
    };

    private final ModelPart bellRoot;
    private final ModelPart innerCore;
    private final ModelPart[] tentacleUppers = new ModelPart[TENTACLE_COUNT];
    private final ModelPart[] tentacleLowers = new ModelPart[TENTACLE_COUNT];

    public PearlescentJellyLeviathanModel(ModelPart root) {
        super(root);
        this.bellRoot = root.getChild("bell_root");
        this.innerCore = this.bellRoot.getChild("inner_core");
        for (int i = 0; i < TENTACLE_COUNT; i++) {
            this.tentacleUppers[i] = this.bellRoot.getChild("tent_" + i + "_up");
            this.tentacleLowers[i] = this.tentacleUppers[i].getChild("tent_" + i + "_lo");
        }
    }

    public static LayerDefinition createBodyLayer() {
        MeshDefinition mesh = new MeshDefinition();
        PartDefinition root = mesh.getRoot();

        // Stepped iridescent pearlescent bell dome (top crown -> mid dome -> wide rim)
        PartDefinition bellRoot = root.addOrReplaceChild(
                "bell_root",
                CubeListBuilder.create()
                        .texOffs(0, 19).addBox(-5.0F, -12.0F, -5.0F, 10.0F, 4.0F, 10.0F, CubeDeformation.NONE)
                        .texOffs(64, 0).addBox(-7.0F, -8.0F, -7.0F, 14.0F, 5.0F, 14.0F, CubeDeformation.NONE)
                        .texOffs(0, 0).addBox(-8.0F, -3.0F, -8.0F, 16.0F, 3.0F, 16.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 9.0F, 0.0F));

        bellRoot.addOrReplaceChild(
                "inner_core",
                CubeListBuilder.create()
                        .texOffs(40, 19).addBox(-3.0F, -1.0F, -3.0F, 6.0F, 6.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -1.0F, 0.0F));

        for (int i = 0; i < TENTACLE_COUNT; i++) {
            PartDefinition up = bellRoot.addOrReplaceChild(
                    "tent_" + i + "_up",
                    CubeListBuilder.create()
                            .texOffs(TENT_UP_UV[i][0], TENT_UP_UV[i][1])
                            .addBox(-1.0F, 0.0F, -1.0F, 2.0F, 10.0F, 2.0F, CubeDeformation.NONE),
                    PartPose.offset(TENT_POS[i][0], 0.0F, TENT_POS[i][1]));

            up.addOrReplaceChild(
                    "tent_" + i + "_lo",
                    CubeListBuilder.create()
                            .texOffs(TENT_LO_UV[i][0], TENT_LO_UV[i][1])
                            .addBox(-0.5F, 0.0F, -0.5F, 1.0F, 9.0F, 1.0F, CubeDeformation.NONE),
                    PartPose.offset(0.0F, 9.6F, 0.0F));
        }

        return LayerDefinition.create(mesh, 128, 128);
    }

    @Override
    public void setupAnim(PearlescentJellyLeviathanRenderState state) {
        super.setupAnim(state);
        this.resetPose();

        float age = Float.isFinite(state.ageInTicks) ? state.ageInTicks : 0.0F;
        float charge = Float.isFinite(state.pulseCharge) ? Math.clamp(state.pulseCharge, 0.0F, 1.0F) : 0.0F;
        float flash = Float.isFinite(state.pulseFlash) ? Math.clamp(state.pulseFlash, 0.0F, 1.0F) : 0.0F;
        float deathFactor = (Float.isFinite(state.deathTime) && state.deathTime > 0.0F)
                ? Math.clamp(state.deathTime / 20.0F, 0.0F, 1.0F) : 0.0F;
        float alive = 1.0F - deathFactor;

        float flashArc = Mth.sin(flash * Mth.PI) * alive;
        float pulseFreq = state.inLiquid ? 0.14F : 0.10F;
        float bellPulse = Mth.sin(age * pulseFreq);

        // Rhythmic medusa propulsion heave + radial bell expansion/contraction!
        this.bellRoot.y += (bellPulse * 1.85F - flashArc * 1.5F) * alive;
        float horizScale = 1.0F + (bellPulse * 0.08F - charge * 0.12F + flashArc * 0.18F) * alive;
        float vertScale = 1.0F + (-bellPulse * 0.07F + charge * 0.14F - flashArc * 0.12F) * alive;
        this.bellRoot.xScale = horizScale;
        this.bellRoot.zScale = horizScale;
        this.bellRoot.yScale = vertScale;
        this.bellRoot.xRot = Mth.sin(age * 0.07F) * 0.10F * alive;
        this.bellRoot.zRot = Mth.cos(age * 0.06F) * 0.10F * alive;

        this.innerCore.yRot = age * (0.09F + charge * 0.18F) * alive;

        // 6 articulated 2-segment trailing oral tentacles swaying gracefully in currents
        float tentAmp = (0.20F + charge * 0.16F + flashArc * 0.36F) * alive;
        for (int i = 0; i < TENTACLE_COUNT; i++) {
            float ph = age * (pulseFreq * 1.15F) + i * 1.0472F;
            float flareOut = (bellPulse * 0.12F + flashArc * 0.38F) * alive;
            float dirX = TENT_POS[i][0] * 0.18F;
            float dirZ = TENT_POS[i][1] * 0.18F;

            this.tentacleUppers[i].xRot = Mth.sin(ph) * tentAmp + dirZ * flareOut;
            this.tentacleUppers[i].zRot = Mth.cos(ph) * tentAmp - dirX * flareOut;
            this.tentacleLowers[i].xRot = Mth.sin(ph - 0.95F) * tentAmp * 1.35F;
            this.tentacleLowers[i].zRot = Mth.cos(ph - 0.95F) * tentAmp * 1.35F;
        }
    }

    public ModelPart getBellRoot() {
        return this.bellRoot;
    }

    public ModelPart getTentacleLower(int idx) {
        return this.tentacleLowers[idx];
    }
}
