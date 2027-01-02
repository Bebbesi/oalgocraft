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
 * {@code latexcraft:v3_neon_jellyfish_drifter} (64x64 strictly non-overlapping integer Box UV,
 * 26 articulated parts).
 *
 * <p>Features a stepped translucent pulsing dome bell with hollow 4-wall neon fluted skirt,
 * glowing suspended {@code oral_core} with 4 fluttering frilled inner {@code oral_arm_0..3}, and
 * <strong>6 articulated 3-segment trailing neon tendrils</strong> ({@code upper -> mid -> tip},
 * 18 tendril segments) arranged at 60-degree intervals with multi-harmonic wave physics.
 */
public class NeonJellyfishDrifterV3Model extends EntityModel<NeonJellyfishDrifterV3RenderState> {

    public static final ModelLayerLocation LAYER_LOCATION =
            new ModelLayerLocation(PelagicAquaIdsV3.id(PelagicAquaIdsV3.NEON_JELLYFISH_DRIFTER), "main");

    public static final int TENDRIL_COUNT = 6;
    public static final int ORAL_ARM_COUNT = 4;
    public static final float TENDRIL_RING_RADIUS = 3.8F;
    public static final float ORAL_ARM_RADIUS = 1.55F;

    private final ModelPart body;
    private final ModelPart bell;
    private final ModelPart oralCore;
    private final ModelPart[] oralArms = new ModelPart[ORAL_ARM_COUNT];
    private final ModelPart tendrilRing;
    private final ModelPart[] tendrilUpper = new ModelPart[TENDRIL_COUNT];
    private final ModelPart[] tendrilMid = new ModelPart[TENDRIL_COUNT];
    private final ModelPart[] tendrilTip = new ModelPart[TENDRIL_COUNT];

    public NeonJellyfishDrifterV3Model(ModelPart root) {
        super(root, RenderTypes::entityTranslucent);
        this.body = root.getChild("body");
        this.bell = this.body.getChild("bell");
        this.oralCore = this.bell.getChild("oral_core");
        for (int i = 0; i < ORAL_ARM_COUNT; i++) {
            this.oralArms[i] = this.oralCore.getChild("oral_arm_" + i);
        }
        this.tendrilRing = this.body.getChild("tendril_ring");
        for (int i = 0; i < TENDRIL_COUNT; i++) {
            ModelPart upper = this.tendrilRing.getChild("tendril_" + i + "_upper");
            ModelPart mid = upper.getChild("tendril_" + i + "_mid");
            ModelPart tip = mid.getChild("tendril_" + i + "_tip");
            this.tendrilUpper[i] = upper;
            this.tendrilMid[i] = mid;
            this.tendrilTip[i] = tip;
        }
    }

    public static LayerDefinition createBodyLayer() {
        MeshDefinition mesh = new MeshDefinition();
        PartDefinition root = mesh.getRoot();

        PartDefinition body = root.addOrReplaceChild(
                "body",
                CubeListBuilder.create(),
                PartPose.offset(0.0F, 11.0F, 0.0F)
        );

        // Translucent 3-tier sculpted umbrella bell + hollow 4-sided fluted neon margin skirt
        PartDefinition bell = body.addOrReplaceChild(
                "bell",
                CubeListBuilder.create()
                        // Main dome mid-tier (0,0 -> 40x14)
                        .texOffs(0, 0).addBox(-5.0F, -4.0F, -5.0F, 10.0F, 4.0F, 10.0F, CubeDeformation.NONE)
                        // Upper bell crown (0,14 -> 32x10)
                        .texOffs(0, 14).addBox(-4.0F, -6.0F, -4.0F, 8.0F, 2.0F, 8.0F, CubeDeformation.NONE)
                        // Sculpted bell apex cap (40,0 -> 16x5)
                        .texOffs(40, 0).addBox(-2.0F, -7.0F, -2.0F, 4.0F, 1.0F, 4.0F, CubeDeformation.NONE)
                        // Hollow 4-wall fluted neon skirt margin (zero Z-fighting)
                        .texOffs(32, 14).addBox(-6.0F, 0.0F, -6.0F, 12.0F, 2.0F, 1.0F, CubeDeformation.NONE)
                        .texOffs(32, 17).addBox(-6.0F, 0.0F, 5.0F, 12.0F, 2.0F, 1.0F, CubeDeformation.NONE)
                        .texOffs(40, 20).addBox(-6.0F, 0.0F, -5.0F, 1.0F, 2.0F, 10.0F, CubeDeformation.NONE)
                        .texOffs(0, 24).addBox(5.0F, 0.0F, -5.0F, 1.0F, 2.0F, 10.0F, CubeDeformation.NONE),
                PartPose.ZERO
        );

        // Glowing suspended inner nucleus + 4 frilled inner oral arms
        PartDefinition oralCore = bell.addOrReplaceChild(
                "oral_core",
                CubeListBuilder.create()
                        .texOffs(40, 5).addBox(-2.0F, 0.25F, -2.0F, 4.0F, 3.0F, 4.0F, CubeDeformation.NONE),
                PartPose.ZERO
        );

        for (int i = 0; i < ORAL_ARM_COUNT; i++) {
            float angle = (Mth.TWO_PI * i) / (float) ORAL_ARM_COUNT + (Mth.PI * 0.25F);
            float ox = Mth.cos(angle) * ORAL_ARM_RADIUS;
            float oz = Mth.sin(angle) * ORAL_ARM_RADIUS;
            oralCore.addOrReplaceChild(
                    "oral_arm_" + i,
                    CubeListBuilder.create()
                            .texOffs(22 + i * 4, 24).addBox(-0.5F, 0.0F, -0.5F, 1.0F, 6.0F, 1.0F, CubeDeformation.NONE),
                    PartPose.offsetAndRotation(ox, 2.5F, oz, 0.0F, -angle, 0.0F)
            );
        }

        // Separate tendril ring parent so bell squash/stretch preserves crisp tendril cross-section
        PartDefinition tendrilRing = body.addOrReplaceChild(
                "tendril_ring",
                CubeListBuilder.create(),
                PartPose.offset(0.0F, 1.5F, 0.0F)
        );

        // 6 articulated 3-segment trailing neon tendrils arranged symmetrically at 60-degree spacing
        for (int i = 0; i < TENDRIL_COUNT; i++) {
            float angle = (Mth.TWO_PI * i) / (float) TENDRIL_COUNT;
            float rx = Mth.cos(angle) * TENDRIL_RING_RADIUS;
            float rz = Mth.sin(angle) * TENDRIL_RING_RADIUS;

            PartDefinition upper = tendrilRing.addOrReplaceChild(
                    "tendril_" + i + "_upper",
                    CubeListBuilder.create()
                            .texOffs(i * 8, 37).addBox(-1.0F, 0.0F, -1.0F, 2.0F, 5.0F, 2.0F, CubeDeformation.NONE),
                    PartPose.offsetAndRotation(rx, 0.0F, rz, 0.0F, -angle, 0.0F)
            );

            PartDefinition mid = upper.addOrReplaceChild(
                    "tendril_" + i + "_mid",
                    CubeListBuilder.create()
                            .texOffs(i * 6, 45).addBox(-0.5F, 0.0F, -0.5F, 1.0F, 5.0F, 1.0F, CubeDeformation.NONE),
                    PartPose.offset(0.0F, 5.0F, 0.0F)
            );

            mid.addOrReplaceChild(
                    "tendril_" + i + "_tip",
                    CubeListBuilder.create()
                            .texOffs(i * 6, 52).addBox(-0.5F, 0.0F, -0.5F, 1.0F, 4.0F, 1.0F, CubeDeformation.NONE),
                    PartPose.offset(0.0F, 5.0F, 0.0F)
            );
        }

        return LayerDefinition.create(mesh, 64, 64);
    }

    public ModelPart getTendrilUpper(int index) {
        return this.tendrilUpper[index];
    }

    public ModelPart getTendrilMid(int index) {
        return this.tendrilMid[index];
    }

    public ModelPart getTendrilTip(int index) {
        return this.tendrilTip[index];
    }

    public List<ModelPart> articulatedParts() {
        List<ModelPart> parts = new ArrayList<>(4 + ORAL_ARM_COUNT + TENDRIL_COUNT * 3);
        parts.add(this.body);
        parts.add(this.bell);
        parts.add(this.oralCore);
        parts.add(this.tendrilRing);
        for (int i = 0; i < ORAL_ARM_COUNT; i++) {
            parts.add(this.oralArms[i]);
        }
        for (int i = 0; i < TENDRIL_COUNT; i++) {
            parts.add(this.tendrilUpper[i]);
            parts.add(this.tendrilMid[i]);
            parts.add(this.tendrilTip[i]);
        }
        return parts;
    }

    @Override
    public void setupAnim(NeonJellyfishDrifterV3RenderState state) {
        super.setupAnim(state);
        this.resetPose();

        float age = Float.isFinite(state.ageInTicks) ? state.ageInTicks : 0.0F;
        float intensity = Float.isFinite(state.pulseIntensity)
                ? Math.clamp(state.pulseIntensity, 0.25F, 1.45F)
                : 0.75F;
        float drift = Float.isFinite(state.driftSpeed) ? Math.clamp(state.driftSpeed, 0.0F, 1.5F) : 0.0F;
        float stingNorm = Float.isFinite(state.stingProgress)
                ? Math.clamp(state.stingProgress, 0.0F, 1.0F)
                : 0.0F;
        float tiltX = Float.isFinite(state.tiltX) ? Math.clamp(state.tiltX, -0.40F, 0.40F) : 0.0F;
        float tiltZ = Float.isFinite(state.tiltZ) ? Math.clamp(state.tiltZ, -0.40F, 0.40F) : 0.0F;
        float deathFactor = Float.isFinite(state.deathTime) && state.deathTime > 0.0F
                ? Math.clamp(state.deathTime / 18.0F, 0.0F, 1.0F)
                : 0.0F;
        float alive = 1.0F - deathFactor;

        float pulseFreq = (state.inLiquid ? 0.175F : 0.13F) + (state.defensiveGlow ? 0.05F : 0.0F);
        float pulsePhase = age * pulseFreq;
        float pulseWave = Mth.sin(pulsePhase);
        float stingBurst = Mth.sin(stingNorm * Mth.PI) * alive;

        // Buoyant bob and gentle pelagic roll
        this.body.y += Mth.cos(pulsePhase - 0.55F) * (1.20F * intensity) * alive;
        this.body.xRot = (tiltX + Mth.sin(age * 0.052F) * 0.07F) * alive;
        this.body.zRot = (tiltZ + Mth.cos(age * 0.046F) * 0.07F) * alive;
        this.body.yRot = (age * 0.016F) * alive;

        // Volume-preserving bell contraction/expansion
        float radialDelta = (-pulseWave * 0.13F * intensity - stingBurst * 0.10F) * alive;
        float verticalDelta = (pulseWave * 0.15F * intensity + stingBurst * 0.14F) * alive;
        this.bell.xScale = Math.clamp(1.0F + radialDelta, 0.78F, 1.25F);
        this.bell.zScale = Math.clamp(1.0F + radialDelta, 0.78F, 1.25F);
        this.bell.yScale = Math.clamp(1.0F + verticalDelta, 0.80F, 1.28F);

        // Counter-pulsing glowing inner nucleus & swaying frilled oral arms
        float coreScale = 1.0F + (Mth.sin(pulsePhase + 0.75F) * 0.10F + stingBurst * 0.18F) * alive;
        this.oralCore.xScale = coreScale;
        this.oralCore.yScale = coreScale;
        this.oralCore.zScale = coreScale;
        for (int i = 0; i < ORAL_ARM_COUNT; i++) {
            float armPhase = age * 0.19F + i * (Mth.HALF_PI);
            this.oralArms[i].zRot = (-0.08F + Mth.sin(armPhase) * 0.18F) * alive;
            this.oralArms[i].xRot = Mth.cos(armPhase * 0.8F) * 0.14F * alive;
        }

        // 6 articulated 3-segment trailing neon tendrils with travelling harmonic waves
        float waveSpeed = 0.21F + drift * 0.12F + (state.defensiveGlow ? 0.07F : 0.0F);
        for (int i = 0; i < TENDRIL_COUNT; i++) {
            float phi = i * (Mth.TWO_PI / (float) TENDRIL_COUNT);
            float tPhase = age * waveSpeed + phi;
            float harm2 = age * (waveSpeed * 1.62F) - phi * 0.5F;

            float flareBase = (0.14F + Mth.sin(pulsePhase - 0.60F) * 0.18F * intensity + stingBurst * 0.40F) * alive;
            float upperRadial = flareBase + (Mth.sin(tPhase) * 0.22F + Mth.sin(harm2) * 0.06F) * alive;
            float midRadial = (Mth.sin(tPhase - 0.85F) * 0.34F + Mth.sin(harm2 - 0.70F) * 0.09F - stingBurst * 0.28F) * alive;
            float tipRadial = (Mth.sin(tPhase - 1.70F) * 0.44F + Mth.sin(harm2 - 1.40F) * 0.12F + stingBurst * 0.36F) * alive;

            float upperTang = (Mth.cos(tPhase * 0.85F + 0.4F) * 0.16F + drift * 0.12F) * alive;
            float midTang = Mth.cos(tPhase * 0.85F - 0.45F) * 0.26F * alive;
            float tipTang = Mth.cos(tPhase * 0.85F - 1.30F) * 0.36F * alive;

            this.tendrilUpper[i].zRot = -upperRadial;
            this.tendrilUpper[i].xRot = upperTang;

            this.tendrilMid[i].zRot = -midRadial;
            this.tendrilMid[i].xRot = midTang;

            this.tendrilTip[i].zRot = -tipRadial;
            this.tendrilTip[i].xRot = tipTang;
        }

        if (deathFactor > 0.001F) {
            float ease = deathFactor * deathFactor * (3.0F - 2.0F * deathFactor);
            this.body.y += 5.2F * ease;
            this.body.zRot += 0.60F * ease;
            this.bell.yScale = Math.clamp(this.bell.yScale - 0.22F * ease, 0.60F, 1.30F);
            this.bell.xScale = Math.clamp(this.bell.xScale + 0.16F * ease, 0.70F, 1.35F);
            this.bell.zScale = Math.clamp(this.bell.zScale + 0.16F * ease, 0.70F, 1.35F);
        }
    }
}
