package com.latexcraft.v2.mob.v3.aquatic.client;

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
import net.minecraft.resources.Identifier;
import net.minecraft.util.Mth;

/**
 * MC 26.4 {@link EntityModel} for {@code latexcraft:goo_jellyfish} (64x64 non-overlapping Box UV).
 *
 * <p>Features a stepped translucent-look dome bell ({@code bell_mid}, {@code bell_crown},
 * {@code bell_apex}) with a hollow 4-sided fluted bell skirt revealing a glowing suspended
 * {@code inner_core} nucleus, plus <strong>6 articulated 3-segment undulating tentacles</strong>
 * (18 tentacle bones) arranged at 60-degree intervals with phase-offset multi-harmonic sinusoidal
 * wave physics.
 */
public class GooJellyfishModel extends EntityModel<GooJellyfishRenderState> {
    public static final ModelLayerLocation LAYER_LOCATION =
            new ModelLayerLocation(Identifier.fromNamespaceAndPath("latexcraft", "goo_jellyfish"), "main");

    public static final int TENTACLE_COUNT = 6;
    public static final float TENTACLE_RING_RADIUS = 3.5F;

    private final ModelPart body;
    private final ModelPart bell;
    private final ModelPart innerCore;
    private final ModelPart tentacleRing;
    private final ModelPart[] tentacleUpper = new ModelPart[TENTACLE_COUNT];
    private final ModelPart[] tentacleMid = new ModelPart[TENTACLE_COUNT];
    private final ModelPart[] tentacleTip = new ModelPart[TENTACLE_COUNT];

    public GooJellyfishModel(ModelPart root) {
        super(root, RenderTypes::entityTranslucent);
        this.body = root.getChild("body");
        this.bell = this.body.getChild("bell");
        this.innerCore = this.bell.getChild("inner_core");
        this.tentacleRing = this.body.getChild("tentacle_ring");
        for (int i = 0; i < TENTACLE_COUNT; i++) {
            ModelPart upper = this.tentacleRing.getChild("tentacle_" + i + "_upper");
            ModelPart mid = upper.getChild("tentacle_" + i + "_mid");
            ModelPart tip = mid.getChild("tentacle_" + i + "_tip");
            this.tentacleUpper[i] = upper;
            this.tentacleMid[i] = mid;
            this.tentacleTip[i] = tip;
        }
    }

    public static LayerDefinition createBodyLayer() {
        MeshDefinition mesh = new MeshDefinition();
        PartDefinition root = mesh.getRoot();

        // Master floating anchor (Y=12 leaves Y=14..24 open for 6 long trailing tentacles)
        PartDefinition body = root.addOrReplaceChild(
                "body",
                CubeListBuilder.create(),
                PartPose.offset(0.0F, 12.0F, 0.0F));

        // Layered translucent-look dome umbrella + hollow 4-wall fluted bell skirt (zero Z-fighting)
        PartDefinition bell = body.addOrReplaceChild(
                "bell",
                CubeListBuilder.create()
                        // Main dome mid-section (Y = -4..0)
                        .texOffs(0, 0).addBox(-5.0F, -4.0F, -5.0F, 10.0F, 4.0F, 10.0F, CubeDeformation.NONE)
                        // Stepped upper crown (Y = -6..-4, strictly non-coplanar)
                        .texOffs(0, 14).addBox(-3.5F, -6.0F, -3.5F, 7.0F, 2.0F, 7.0F, CubeDeformation.NONE)
                        // Sculpted dome apex cap (Y = -7..-6)
                        .texOffs(40, 0).addBox(-2.0F, -7.0F, -2.0F, 4.0F, 1.0F, 4.0F, CubeDeformation.NONE)
                        // Hollow 4-sided fluted margin skirt (Y = 0..2, cleanly flush below bell mid)
                        .texOffs(28, 14).addBox(-6.0F, 0.0F, -6.0F, 12.0F, 2.0F, 1.0F, CubeDeformation.NONE)
                        .texOffs(28, 17).addBox(-6.0F, 0.0F, 5.0F, 12.0F, 2.0F, 1.0F, CubeDeformation.NONE)
                        .texOffs(28, 20).addBox(-6.0F, 0.0F, -5.0F, 1.0F, 2.0F, 10.0F, CubeDeformation.NONE)
                        .texOffs(0, 23).addBox(5.0F, 0.0F, -5.0F, 1.0F, 2.0F, 10.0F, CubeDeformation.NONE),
                PartPose.ZERO);

        // Glowing bioluminescent inner nucleus suspended cleanly inside the hollow skirt cavity (Y = 0.25..3.25)
        bell.addOrReplaceChild(
                "inner_core",
                CubeListBuilder.create()
                        .texOffs(40, 5).addBox(-2.0F, 0.25F, -2.0F, 4.0F, 3.0F, 4.0F, CubeDeformation.NONE),
                PartPose.ZERO);

        // Separate tentacle ring parent so bell squash/stretch never distorts tentacle thickness
        PartDefinition tentacleRing = body.addOrReplaceChild(
                "tentacle_ring",
                CubeListBuilder.create(),
                PartPose.offset(0.0F, 1.0F, 0.0F));

        // 6 articulated 3-segment undulating tentacles arranged symmetrically at 60-degree intervals
        for (int i = 0; i < TENTACLE_COUNT; i++) {
            float angle = (Mth.TWO_PI * i) / (float) TENTACLE_COUNT;
            float rx = Mth.cos(angle) * TENTACLE_RING_RADIUS;
            float rz = Mth.sin(angle) * TENTACLE_RING_RADIUS;

            PartDefinition upper = tentacleRing.addOrReplaceChild(
                    "tentacle_" + i + "_upper",
                    CubeListBuilder.create()
                            .texOffs(i * 8, 36).addBox(-1.0F, 0.0F, -1.0F, 2.0F, 4.0F, 2.0F, CubeDeformation.NONE),
                    PartPose.offsetAndRotation(rx, 0.0F, rz, 0.0F, -angle, 0.0F));

            PartDefinition mid = upper.addOrReplaceChild(
                    "tentacle_" + i + "_mid",
                    CubeListBuilder.create()
                            .texOffs(i * 6, 42).addBox(-0.5F, 0.0F, -0.5F, 1.0F, 4.0F, 1.0F, CubeDeformation.NONE),
                    PartPose.offset(0.0F, 4.0F, 0.0F));

            mid.addOrReplaceChild(
                    "tentacle_" + i + "_tip",
                    CubeListBuilder.create()
                            .texOffs(i * 6, 48).addBox(-0.5F, 0.0F, -0.5F, 1.0F, 4.0F, 1.0F, CubeDeformation.NONE),
                    PartPose.offset(0.0F, 4.0F, 0.0F));
        }

        return LayerDefinition.create(mesh, 64, 64);
    }

    public ModelPart getTentacleUpper(int index) {
        return this.tentacleUpper[index];
    }

    public ModelPart getTentacleMid(int index) {
        return this.tentacleMid[index];
    }

    public ModelPart getTentacleTip(int index) {
        return this.tentacleTip[index];
    }

    public List<ModelPart> articulatedParts() {
        List<ModelPart> parts = new ArrayList<>(4 + TENTACLE_COUNT * 3);
        parts.add(this.body);
        parts.add(this.bell);
        parts.add(this.innerCore);
        parts.add(this.tentacleRing);
        for (int i = 0; i < TENTACLE_COUNT; i++) {
            parts.add(this.tentacleUpper[i]);
            parts.add(this.tentacleMid[i]);
            parts.add(this.tentacleTip[i]);
        }
        return parts;
    }

    @Override
    public void setupAnim(GooJellyfishRenderState state) {
        super.setupAnim(state);
        this.resetPose();

        float age = Float.isFinite(state.ageInTicks) ? state.ageInTicks : 0.0F;
        float intensity = Float.isFinite(state.pulseIntensity)
                ? Math.clamp(state.pulseIntensity, 0.2F, 1.5F)
                : 0.75F;
        float drift = Float.isFinite(state.driftSpeed) ? Math.clamp(state.driftSpeed, 0.0F, 1.5F) : 0.0F;
        float stingNorm = Float.isFinite(state.stingProgress) ? Math.clamp(state.stingProgress, 0.0F, 1.0F) : 0.0F;
        float tiltX = Float.isFinite(state.tiltX) ? Math.clamp(state.tiltX, -0.45F, 0.45F) : 0.0F;
        float tiltZ = Float.isFinite(state.tiltZ) ? Math.clamp(state.tiltZ, -0.45F, 0.45F) : 0.0F;
        float deathFactor = Float.isFinite(state.deathTime) && state.deathTime > 0.0F
                ? Math.clamp(state.deathTime / 18.0F, 0.0F, 1.0F)
                : 0.0F;
        float alive = 1.0F - deathFactor;

        // Rhythmic medusa propulsion bell pulse (contraction compresses X/Z and elongates Y, then relaxes wide)
        float pulseFreq = state.inLiquid ? 0.175F : 0.145F;
        float pulsePhase = age * pulseFreq;
        float pulseWave = Mth.sin(pulsePhase);
        float stingBurst = Mth.sin(stingNorm * Mth.PI) * alive;

        // Buoyant vertical bob synchronized slightly behind peak bell contraction
        this.body.y += Mth.cos(pulsePhase - 0.55F) * (1.25F * intensity) * alive;
        this.body.xRot = (tiltX + Mth.sin(age * 0.055F) * 0.07F) * alive;
        this.body.zRot = (tiltZ + Mth.cos(age * 0.048F) * 0.07F) * alive;
        this.body.yRot = (age * 0.018F) * alive;

        // Volume-preserving bell squash & stretch
        float radialDelta = (-pulseWave * 0.12F * intensity - stingBurst * 0.10F) * alive;
        float verticalDelta = (pulseWave * 0.14F * intensity + stingBurst * 0.14F) * alive;
        this.bell.xScale = Math.clamp(1.0F + radialDelta, 0.78F, 1.24F);
        this.bell.zScale = Math.clamp(1.0F + radialDelta, 0.78F, 1.24F);
        this.bell.yScale = Math.clamp(1.0F + verticalDelta, 0.80F, 1.28F);

        // Gently counter-pulsing bioluminescent inner nucleus
        float coreScale = 1.0F + (Mth.sin(pulsePhase + 0.75F) * 0.10F + stingBurst * 0.18F) * alive;
        this.innerCore.xScale = coreScale;
        this.innerCore.yScale = coreScale;
        this.innerCore.zScale = coreScale;

        // 6 articulated 3-segment undulating tentacles with phase-offset multi-harmonic sinusoidal waves!
        // Local frame of each tentacle_i_upper is rotated by yRot = -angle so +X points radially outward
        // and +Z points tangentially around the bell. Thus zRot controls radial flare/undulation and
        // xRot controls tangential serpentine sway!
        float waveSpeed = 0.21F + drift * 0.12F;
        for (int i = 0; i < TENTACLE_COUNT; i++) {
            float phi = i * (Mth.TWO_PI / (float) TENTACLE_COUNT);
            float tPhase = age * waveSpeed + phi;
            float harm2 = age * (waveSpeed * 1.65F) - phi * 0.5F;

            // Radial propulsion flare + travelling primary & harmonic wave down upper -> mid -> tip
            float flareBase = (0.14F + Mth.sin(pulsePhase - 0.65F) * 0.18F * intensity + stingBurst * 0.42F) * alive;

            float upperRadial = flareBase + (Mth.sin(tPhase) * 0.22F + Mth.sin(harm2) * 0.06F) * alive;
            float midRadial = (Mth.sin(tPhase - 0.85F) * 0.34F + Mth.sin(harm2 - 0.7F) * 0.09F - stingBurst * 0.32F) * alive;
            float tipRadial = (Mth.sin(tPhase - 1.70F) * 0.44F + Mth.sin(harm2 - 1.4F) * 0.12F + stingBurst * 0.38F) * alive;

            float upperTang = (Mth.cos(tPhase * 0.85F + 0.4F) * 0.16F + drift * 0.12F) * alive;
            float midTang = Mth.cos(tPhase * 0.85F - 0.45F) * 0.26F * alive;
            float tipTang = Mth.cos(tPhase * 0.85F - 1.30F) * 0.36F * alive;

            // Notice +zRot tilts local +Y tip toward -X (inward), so negative zRot flares outward (+X)
            this.tentacleUpper[i].zRot = -upperRadial;
            this.tentacleUpper[i].xRot = upperTang;

            this.tentacleMid[i].zRot = -midRadial;
            this.tentacleMid[i].xRot = midTang;

            this.tentacleTip[i].zRot = -tipRadial;
            this.tentacleTip[i].xRot = tipTang;
        }

        // Deflated drifting collapse on death
        if (deathFactor > 0.001F) {
            float ease = deathFactor * deathFactor * (3.0F - 2.0F * deathFactor);
            this.body.y += 5.5F * ease;
            this.body.zRot += 0.65F * ease;
            this.bell.yScale = Math.clamp(this.bell.yScale - 0.22F * ease, 0.60F, 1.30F);
            this.bell.xScale = Math.clamp(this.bell.xScale + 0.16F * ease, 0.70F, 1.35F);
            this.bell.zScale = Math.clamp(this.bell.zScale + 0.16F * ease, 0.70F, 1.35F);
        }
    }
}
