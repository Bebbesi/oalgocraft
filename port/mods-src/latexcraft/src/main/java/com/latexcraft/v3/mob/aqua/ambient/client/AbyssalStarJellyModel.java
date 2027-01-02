package com.latexcraft.v3.mob.aqua.ambient.client;

import com.latexcraft.v3.mob.aqua.ambient.AbyssalStarJellyEntity;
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
 * MC 26.4 sculpted 5-pointed star-shaped bioluminescent medusa {@link EntityModel} for
 * {@code latexcraft:v3_abyssal_star_jelly} (64x64 non-overlapping Box UV, zero per-frame allocs).
 *
 * <p>Features a stepped translucent star-umbrella crown with <strong>5 radially sculpted star-arm
 * lobes</strong> at 72-degree intervals, a counter-pulsing cyan/violet {@code astral_core} nucleus,
 * <strong>5 articulated 2-segment trailing star-tip tentacles</strong>, and <strong>5 delicate
 * inner oral ribbon frills</strong> (24 articulated parts).
 */
public class AbyssalStarJellyModel extends EntityModel<AbyssalStarJellyRenderState> {

    public static final ModelLayerLocation LAYER_LOCATION = new ModelLayerLocation(
            Identifier.fromNamespaceAndPath("latexcraft", AbyssalStarJellyEntity.ENTITY_ID), "main");

    public static final int STAR_ARMS = 5;
    public static final float TENTACLE_RING_RADIUS = 5.2F;
    public static final float ORAL_RING_RADIUS = 1.8F;

    private final ModelPart body;
    private final ModelPart bell;
    private final ModelPart astralCore;
    private final ModelPart[] starArms = new ModelPart[STAR_ARMS];
    private final ModelPart tentacleRing;
    private final ModelPart[] tentacleUpper = new ModelPart[STAR_ARMS];
    private final ModelPart[] tentacleTip = new ModelPart[STAR_ARMS];
    private final ModelPart[] oralFrills = new ModelPart[STAR_ARMS];
    private final List<ModelPart> articulated;

    public AbyssalStarJellyModel(ModelPart root) {
        super(root, RenderTypes::entityTranslucent);
        this.body = root.getChild("body");
        this.bell = this.body.getChild("bell");
        this.astralCore = this.bell.getChild("astral_core");
        for (int i = 0; i < STAR_ARMS; i++) {
            this.starArms[i] = this.bell.getChild("star_arm_" + i);
        }
        this.tentacleRing = this.body.getChild("tentacle_ring");
        for (int i = 0; i < STAR_ARMS; i++) {
            ModelPart upper = this.tentacleRing.getChild("tentacle_" + i + "_upper");
            ModelPart tip = upper.getChild("tentacle_" + i + "_tip");
            this.tentacleUpper[i] = upper;
            this.tentacleTip[i] = tip;
            this.oralFrills[i] = this.tentacleRing.getChild("oral_frill_" + i);
        }

        List<ModelPart> parts = new ArrayList<>(4 + STAR_ARMS * 4);
        parts.add(this.body);
        parts.add(this.bell);
        parts.add(this.astralCore);
        parts.add(this.tentacleRing);
        for (int i = 0; i < STAR_ARMS; i++) {
            parts.add(this.starArms[i]);
            parts.add(this.tentacleUpper[i]);
            parts.add(this.tentacleTip[i]);
            parts.add(this.oralFrills[i]);
        }
        this.articulated = List.copyOf(parts);
    }

    public static LayerDefinition createBodyLayer() {
        MeshDefinition mesh = new MeshDefinition();
        PartDefinition root = mesh.getRoot();

        PartDefinition body = root.addOrReplaceChild(
                "body",
                CubeListBuilder.create(),
                PartPose.offset(0.0F, 12.5F, 0.0F));

        // Central stepped astral umbrella dome
        PartDefinition bell = body.addOrReplaceChild(
                "bell",
                CubeListBuilder.create()
                        .texOffs(0, 0).addBox(-3.5F, -3.5F, -3.5F, 7.0F, 3.0F, 7.0F, CubeDeformation.NONE)
                        .texOffs(28, 0).addBox(-2.5F, -5.5F, -2.5F, 5.0F, 2.0F, 5.0F, CubeDeformation.NONE)
                        .texOffs(48, 0).addBox(-1.5F, -6.5F, -1.5F, 3.0F, 1.0F, 3.0F, CubeDeformation.NONE),
                PartPose.ZERO);

        // Luminous pulsing cyan/violet inner astral nucleus beneath the dome
        bell.addOrReplaceChild(
                "astral_core",
                CubeListBuilder.create()
                        .texOffs(0, 11).addBox(-2.0F, -0.5F, -2.0F, 4.0F, 3.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.2F, 0.0F));

        // 5 sculpted star-arm lobes radiating at 72-degree intervals for an unmistakable star silhouette
        for (int i = 0; i < STAR_ARMS; i++) {
            float angle = (Mth.TWO_PI * i) / (float) STAR_ARMS;
            bell.addOrReplaceChild(
                    "star_arm_" + i,
                    CubeListBuilder.create()
                            .texOffs(i * 12, 19).addBox(2.5F, -1.0F, -1.5F, 3.0F, 2.0F, 3.0F, CubeDeformation.NONE)
                            .texOffs(i * 8, 25).addBox(5.5F, -0.5F, -1.0F, 2.0F, 1.0F, 2.0F, CubeDeformation.NONE),
                    PartPose.offsetAndRotation(0.0F, -1.5F, 0.0F, 0.0F, -angle, 0.0F));
        }

        // Separate tentacle ring so bell squash/stretch never distorts filament proportions
        PartDefinition tentacleRing = body.addOrReplaceChild(
                "tentacle_ring",
                CubeListBuilder.create(),
                PartPose.offset(0.0F, 0.4F, 0.0F));

        for (int i = 0; i < STAR_ARMS; i++) {
            float angle = (Mth.TWO_PI * i) / (float) STAR_ARMS;
            float rx = Mth.cos(angle) * TENTACLE_RING_RADIUS;
            float rz = Mth.sin(angle) * TENTACLE_RING_RADIUS;

            PartDefinition upper = tentacleRing.addOrReplaceChild(
                    "tentacle_" + i + "_upper",
                    CubeListBuilder.create()
                            .texOffs(i * 6, 30).addBox(-0.5F, 0.0F, -0.5F, 1.0F, 5.0F, 1.0F, CubeDeformation.NONE),
                    PartPose.offsetAndRotation(rx, 0.0F, rz, 0.0F, -angle, 0.0F));

            upper.addOrReplaceChild(
                    "tentacle_" + i + "_tip",
                    CubeListBuilder.create()
                            .texOffs(i * 6, 38).addBox(-0.5F, 0.0F, -0.5F, 1.0F, 4.0F, 1.0F, CubeDeformation.NONE),
                    PartPose.offset(0.0F, 5.0F, 0.0F));

            float oralAngle = angle + (Mth.PI / (float) STAR_ARMS);
            float ox = Mth.cos(oralAngle) * ORAL_RING_RADIUS;
            float oz = Mth.sin(oralAngle) * ORAL_RING_RADIUS;
            tentacleRing.addOrReplaceChild(
                    "oral_frill_" + i,
                    CubeListBuilder.create()
                            .texOffs(32 + i * 6, 30).addBox(-0.5F, 0.0F, -0.5F, 1.0F, 4.0F, 1.0F, CubeDeformation.NONE),
                    PartPose.offsetAndRotation(ox, 0.2F, oz, 0.0F, -oralAngle, 0.0F));
        }

        return LayerDefinition.create(mesh, 64, 64);
    }

    public ModelPart getStarArm(int index) {
        return this.starArms[index];
    }

    public ModelPart getTentacleUpper(int index) {
        return this.tentacleUpper[index];
    }

    public ModelPart getTentacleTip(int index) {
        return this.tentacleTip[index];
    }

    public List<ModelPart> articulatedParts() {
        return this.articulated;
    }

    @Override
    public void setupAnim(AbyssalStarJellyRenderState state) {
        super.setupAnim(state);
        this.resetPose();

        float age = Float.isFinite(state.ageInTicks) ? state.ageInTicks : 0.0F;
        float strength = Float.isFinite(state.pulseStrength)
                ? Math.clamp(state.pulseStrength, 0.40F, 1.40F)
                : 0.75F;
        float drift = Float.isFinite(state.driftSpeed) ? Math.clamp(state.driftSpeed, 0.0F, 1.5F) : 0.0F;
        float tiltX = Float.isFinite(state.tiltX) ? Math.clamp(state.tiltX, -0.40F, 0.40F) : 0.0F;
        float tiltZ = Float.isFinite(state.tiltZ) ? Math.clamp(state.tiltZ, -0.40F, 0.40F) : 0.0F;
        float deathFactor = Float.isFinite(state.deathTime) && state.deathTime > 0.0F
                ? Math.clamp(state.deathTime / 18.0F, 0.0F, 1.0F)
                : 0.0F;
        float alive = 1.0F - deathFactor;

        // Gentle cyan/violet rhythmic star-bell propulsion pulse
        float pulseFreq = state.inLiquid ? 0.16F : 0.13F;
        float pulsePhase = age * pulseFreq;
        float pulseWave = Mth.sin(pulsePhase);

        this.body.y += Mth.cos(pulsePhase - 0.50F) * (1.15F * strength) * alive;
        this.body.xRot = (tiltX + Mth.sin(age * 0.05F) * 0.06F) * alive;
        this.body.zRot = (tiltZ + Mth.cos(age * 0.045F) * 0.06F) * alive;
        this.body.yRot = (age * 0.022F) * alive;

        // Volume-preserving star bell contraction & expansion
        float radialDelta = (-pulseWave * 0.11F * strength) * alive;
        float verticalDelta = (pulseWave * 0.13F * strength) * alive;
        this.bell.xScale = Math.clamp(1.0F + radialDelta, 0.80F, 1.22F);
        this.bell.zScale = Math.clamp(1.0F + radialDelta, 0.80F, 1.22F);
        this.bell.yScale = Math.clamp(1.0F + verticalDelta, 0.82F, 1.24F);

        // Counter-pulsing glowing cyan/violet astral core
        float coreScale = 1.0F + Mth.sin(pulsePhase + 0.80F) * 0.12F * strength * alive;
        this.astralCore.xScale = coreScale;
        this.astralCore.yScale = coreScale;
        this.astralCore.zScale = coreScale;

        // Articulated star-arm undulation + 5 phase-offset 2-segment tentacles & oral frills
        float waveSpeed = 0.20F + drift * 0.11F;
        for (int i = 0; i < STAR_ARMS; i++) {
            float phi = (Mth.TWO_PI * i) / (float) STAR_ARMS;
            float tPhase = age * waveSpeed + phi;

            // Star lobes gently flap up/down in sync with bell pulse + subtle phase ripple
            this.starArms[i].zRot = (Mth.sin(pulsePhase - 0.35F + phi * 0.25F) * 0.20F * strength) * alive;

            float flareBase = (0.12F + Mth.sin(pulsePhase - 0.60F) * 0.16F * strength) * alive;
            float upperRadial = flareBase + Mth.sin(tPhase) * 0.22F * alive;
            float tipRadial = Mth.sin(tPhase - 0.95F) * 0.38F * alive;
            float upperTang = (Mth.cos(tPhase * 0.85F) * 0.14F + drift * 0.10F) * alive;
            float tipTang = Mth.cos(tPhase * 0.85F - 0.90F) * 0.28F * alive;

            this.tentacleUpper[i].zRot = -upperRadial;
            this.tentacleUpper[i].xRot = upperTang;
            this.tentacleTip[i].zRot = -tipRadial;
            this.tentacleTip[i].xRot = tipTang;

            this.oralFrills[i].zRot = -(0.06F + Mth.sin(tPhase + 0.6F) * 0.18F) * alive;
            this.oralFrills[i].xRot = Mth.cos(tPhase + 0.4F) * 0.16F * alive;
        }

        if (deathFactor > 0.001F) {
            float ease = deathFactor * deathFactor * (3.0F - 2.0F * deathFactor);
            this.body.y += 5.0F * ease;
            this.body.zRot += 0.55F * ease;
            this.bell.yScale = Math.clamp(this.bell.yScale - 0.20F * ease, 0.62F, 1.25F);
        }
    }
}
