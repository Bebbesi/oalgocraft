package com.latexcraft.v3.mob.aqua.pelagic.client;

import com.latexcraft.v3.mob.aqua.pelagic.PelagicAquaIdsV3;
import java.util.ArrayList;
import java.util.List;
import net.minecraft.client.model.EntityModel;
import net.minecraft.client.model.geom.ModelLayerLocation;
import net.minecraft.client.model.geom.ModelPart;
import net.minecraft.client.model.geom.PartPose;
import net.minecraft.client.model.geom.builders.CubeDeformation;
import net.minecraft.client.model.geom.builders.CubeListBuilder;
import net.minecraft.client.model.geom.builders.LayerDefinition;
import net.minecraft.client.model.geom.builders.MeshDefinition;
import net.minecraft.client.model.geom.builders.PartDefinition;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.util.Mth;

/**
 * MC 26.4 articulated translucent {@link EntityModel} for
 * {@code latexcraft:v3_phantom_comb_jelly} (64x64 strictly non-overlapping integer Box UV,
 * 18 articulated parts).
 *
 * <p>Features a delicate translucent ovoid ctenophore mantle with sculpted aboral crown, glowing
 * suspended {@code inner_prism_core}, twin fluttering scalloped oral lobes, <strong>8 radial
 * animated rainbow-cyan bioluminescent comb-cilia ribs</strong> ({@code comb_rib_0..7}) driven by
 * sequential metachronal ripple waves, and twin delicate 2-segment trailing tentilla filaments.
 */
public class PhantomCombJellyV3Model extends EntityModel<PhantomCombJellyV3RenderState> {

    public static final ModelLayerLocation LAYER_LOCATION =
            new ModelLayerLocation(PelagicAquaIdsV3.id(PelagicAquaIdsV3.PHANTOM_COMB_JELLY), "main");

    public static final int COMB_RIB_COUNT = 8;
    public static final float COMB_RIB_RADIUS = 4.35F;

    private final ModelPart body;
    private final ModelPart mantle;
    private final ModelPart innerPrismCore;
    private final ModelPart oralLobeRight;
    private final ModelPart oralLobeLeft;
    private final ModelPart[] combRibs = new ModelPart[COMB_RIB_COUNT];
    private final ModelPart tentillumRightUpper;
    private final ModelPart tentillumRightTip;
    private final ModelPart tentillumLeftUpper;
    private final ModelPart tentillumLeftTip;

    public PhantomCombJellyV3Model(ModelPart root) {
        super(root, RenderTypes::entityTranslucent);
        this.body = root.getChild("body");
        this.mantle = this.body.getChild("mantle");
        this.innerPrismCore = this.mantle.getChild("inner_prism_core");
        this.oralLobeRight = this.body.getChild("oral_lobe_right");
        this.oralLobeLeft = this.body.getChild("oral_lobe_left");
        for (int i = 0; i < COMB_RIB_COUNT; i++) {
            this.combRibs[i] = this.body.getChild("comb_rib_" + i);
        }
        this.tentillumRightUpper = this.body.getChild("tentillum_right_upper");
        this.tentillumRightTip = this.tentillumRightUpper.getChild("tentillum_right_tip");
        this.tentillumLeftUpper = this.body.getChild("tentillum_left_upper");
        this.tentillumLeftTip = this.tentillumLeftUpper.getChild("tentillum_left_tip");
    }

    public static LayerDefinition createBodyLayer() {
        MeshDefinition mesh = new MeshDefinition();
        PartDefinition root = mesh.getRoot();

        PartDefinition body = root.addOrReplaceChild(
                "body",
                CubeListBuilder.create(),
                PartPose.offset(0.0F, 14.0F, 0.0F)
        );

        // Translucent ovoid ctenophore mantle (0,0 -> 32x16) + aboral crown (32,0 -> 24x8)
        PartDefinition mantle = body.addOrReplaceChild(
                "mantle",
                CubeListBuilder.create()
                        .texOffs(0, 0).addBox(-4.0F, -5.0F, -4.0F, 8.0F, 8.0F, 8.0F, CubeDeformation.NONE)
                        .texOffs(32, 0).addBox(-3.0F, -7.0F, -3.0F, 6.0F, 2.0F, 6.0F, CubeDeformation.NONE),
                PartPose.ZERO
        );

        // Suspended iridescent central prism core (32,8 -> 16x9)
        mantle.addOrReplaceChild(
                "inner_prism_core",
                CubeListBuilder.create()
                        .texOffs(32, 8).addBox(-2.0F, -3.0F, -2.0F, 4.0F, 5.0F, 4.0F, CubeDeformation.NONE),
                PartPose.ZERO
        );

        // Twin delicate scalloped oral lobes flanking lower body (0,17) & (15,17)
        body.addOrReplaceChild(
                "oral_lobe_right",
                CubeListBuilder.create()
                        .texOffs(0, 17).addBox(-1.0F, 0.0F, -3.0F, 1.0F, 5.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-3.5F, 2.5F, 0.0F, 0.0F, 0.0F, 0.14F)
        );

        body.addOrReplaceChild(
                "oral_lobe_left",
                CubeListBuilder.create()
                        .texOffs(15, 17).addBox(0.0F, 0.0F, -3.0F, 1.0F, 5.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(3.5F, 2.5F, 0.0F, 0.0F, 0.0F, -0.14F)
        );

        // 8 radial animated rainbow-cyan bioluminescent comb-cilia ribs at 45-degree spacing (i*5, 30)
        for (int i = 0; i < COMB_RIB_COUNT; i++) {
            float angle = (Mth.TWO_PI * i) / (float) COMB_RIB_COUNT;
            float rx = Mth.cos(angle) * COMB_RIB_RADIUS;
            float rz = Mth.sin(angle) * COMB_RIB_RADIUS;
            body.addOrReplaceChild(
                    "comb_rib_" + i,
                    CubeListBuilder.create()
                            .texOffs(i * 5, 30).addBox(-0.5F, -4.5F, -0.5F, 1.0F, 9.0F, 1.0F, CubeDeformation.NONE),
                    PartPose.offsetAndRotation(rx, -1.0F, rz, 0.0F, -angle, 0.0F)
            );
        }

        // Twin delicate 2-segment trailing tentilla filaments
        PartDefinition tentRightUpper = body.addOrReplaceChild(
                "tentillum_right_upper",
                CubeListBuilder.create()
                        .texOffs(0, 42).addBox(-0.5F, 0.0F, -0.5F, 1.0F, 5.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offset(-2.2F, 3.0F, 1.5F)
        );
        tentRightUpper.addOrReplaceChild(
                "tentillum_right_tip",
                CubeListBuilder.create()
                        .texOffs(6, 42).addBox(-0.5F, 0.0F, -0.5F, 1.0F, 5.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 5.0F, 0.0F)
        );

        PartDefinition tentLeftUpper = body.addOrReplaceChild(
                "tentillum_left_upper",
                CubeListBuilder.create()
                        .texOffs(12, 42).addBox(-0.5F, 0.0F, -0.5F, 1.0F, 5.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offset(2.2F, 3.0F, 1.5F)
        );
        tentLeftUpper.addOrReplaceChild(
                "tentillum_left_tip",
                CubeListBuilder.create()
                        .texOffs(18, 42).addBox(-0.5F, 0.0F, -0.5F, 1.0F, 5.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 5.0F, 0.0F)
        );

        return LayerDefinition.create(mesh, 64, 64);
    }

    public ModelPart getCombRib(int index) {
        return this.combRibs[index];
    }

    public List<ModelPart> articulatedParts() {
        List<ModelPart> parts = new ArrayList<>(9 + COMB_RIB_COUNT);
        parts.add(this.body);
        parts.add(this.mantle);
        parts.add(this.innerPrismCore);
        parts.add(this.oralLobeRight);
        parts.add(this.oralLobeLeft);
        for (int i = 0; i < COMB_RIB_COUNT; i++) {
            parts.add(this.combRibs[i]);
        }
        parts.add(this.tentillumRightUpper);
        parts.add(this.tentillumRightTip);
        parts.add(this.tentillumLeftUpper);
        parts.add(this.tentillumLeftTip);
        return parts;
    }

    @Override
    public void setupAnim(PhantomCombJellyV3RenderState state) {
        super.setupAnim(state);
        this.resetPose();

        float age = Float.isFinite(state.ageInTicks) ? state.ageInTicks : 0.0F;
        float drift = Float.isFinite(state.driftSpeed) ? Math.clamp(state.driftSpeed, 0.0F, 1.5F) : 0.0F;
        float tiltX = Float.isFinite(state.tiltX) ? Math.clamp(state.tiltX, -0.35F, 0.35F) : 0.0F;
        float tiltZ = Float.isFinite(state.tiltZ) ? Math.clamp(state.tiltZ, -0.35F, 0.35F) : 0.0F;
        float deathFactor = Float.isFinite(state.deathTime) && state.deathTime > 0.0F
                ? Math.clamp(state.deathTime / 18.0F, 0.0F, 1.0F)
                : 0.0F;
        float alive = 1.0F - deathFactor;

        float ciliaSpeed = (state.startled ? 0.36F : 0.20F) + drift * 0.10F;
        float bobPhase = age * 0.11F;

        // Serene hovering drift + slow luminescent rotation
        this.body.y += Mth.sin(bobPhase) * 0.95F * alive;
        this.body.xRot = (tiltX + Mth.sin(age * 0.045F) * 0.06F) * alive;
        this.body.zRot = (tiltZ + Mth.cos(age * 0.042F) * 0.06F) * alive;
        this.body.yRot = (age * (state.startled ? 0.040F : 0.018F)) * alive;

        // Subtle gelatinous breathing on mantle and shimmering central prism core
        float breath = Mth.sin(age * 0.14F) * 0.055F * alive;
        this.mantle.xScale = 1.0F + breath;
        this.mantle.zScale = 1.0F + breath;
        this.mantle.yScale = 1.0F - breath * 0.85F;

        float corePulse = 1.0F + Mth.sin(age * 0.24F) * (state.startled ? 0.16F : 0.09F) * alive;
        this.innerPrismCore.xScale = corePulse;
        this.innerPrismCore.yScale = corePulse;
        this.innerPrismCore.zScale = corePulse;
        this.innerPrismCore.yRot = (-age * 0.045F) * alive;

        // Delicate scalloped oral lobe flutter
        float lobeWave = Mth.sin(age * (0.16F + drift * 0.08F)) * (0.20F + (state.startled ? 0.14F : 0.0F)) * alive;
        this.oralLobeRight.zRot = 0.14F + lobeWave;
        this.oralLobeLeft.zRot = -0.14F - lobeWave;
        this.oralLobeRight.xRot = Mth.cos(age * 0.13F) * 0.08F * alive;
        this.oralLobeLeft.xRot = -Mth.cos(age * 0.13F) * 0.08F * alive;

        // 8 radial bioluminescent comb-cilia ribs with sequential metachronal ripple wave!
        for (int i = 0; i < COMB_RIB_COUNT; i++) {
            float ribPhase = age * ciliaSpeed - i * (Mth.TWO_PI / (float) COMB_RIB_COUNT);
            float ripple = Mth.sin(ribPhase);
            float ripple2 = Mth.cos(ribPhase * 1.5F);
            ModelPart rib = this.combRibs[i];
            rib.y += ripple * 0.38F * alive;
            rib.zRot = (ripple * 0.14F + ripple2 * 0.05F) * alive;
            float radialShimmer = 1.0F + (0.14F + (state.startled ? 0.14F : 0.0F)) * (0.5F + 0.5F * ripple) * alive;
            rib.xScale = radialShimmer;
            rib.zScale = radialShimmer;
        }

        // Twin trailing tentilla ribbons
        float tPhase = age * 0.18F;
        this.tentillumRightUpper.xRot = (0.18F + drift * 0.25F + Mth.sin(tPhase) * 0.22F) * alive;
        this.tentillumRightTip.xRot = (Mth.sin(tPhase - 0.90F) * 0.34F) * alive;
        this.tentillumRightUpper.zRot = (Mth.cos(tPhase * 0.8F) * 0.16F) * alive;

        this.tentillumLeftUpper.xRot = (0.18F + drift * 0.25F + Mth.sin(tPhase + 1.2F) * 0.22F) * alive;
        this.tentillumLeftTip.xRot = (Mth.sin(tPhase + 0.30F) * 0.34F) * alive;
        this.tentillumLeftUpper.zRot = (-Mth.cos(tPhase * 0.8F) * 0.16F) * alive;

        if (deathFactor > 0.001F) {
            float ease = deathFactor * deathFactor * (3.0F - 2.0F * deathFactor);
            this.body.y += 4.5F * ease;
            this.body.zRot += 0.52F * ease;
            this.mantle.yScale = Math.clamp(this.mantle.yScale - 0.20F * ease, 0.62F, 1.25F);
        }
    }
}
