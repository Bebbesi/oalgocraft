package com.latexcraft.v2.client.model;

import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.entity.sentinel.ModMobSentinelV2;
import net.minecraft.client.model.EntityModel;
import net.minecraft.client.model.geom.ModelLayerLocation;
import net.minecraft.client.model.geom.ModelPart;
import net.minecraft.client.model.geom.PartPose;
import net.minecraft.client.model.geom.builders.CubeDeformation;
import net.minecraft.client.model.geom.builders.CubeListBuilder;
import net.minecraft.client.model.geom.builders.LayerDefinition;
import net.minecraft.client.model.geom.builders.MeshDefinition;
import net.minecraft.client.model.geom.builders.PartDefinition;
import net.minecraft.client.renderer.entity.state.LivingEntityRenderState;
import net.minecraft.resources.Identifier;
import net.minecraft.util.Mth;

/**
 * MC 26.4 {@link EntityModel} for {@code latexcraft:spire_sentinel} (128x128 Box UV).
 *
 * <p>Hovering chrome-and-obsidian octahedral construct crowned with crystalline spire needles,
 * a pulsing rose-violet optical iris, and three independently spinning counter-rotating armored
 * shield rings that accelerate and contract toward the core while charging its volley beam.
 */
public class SpireSentinelModel<S extends LivingEntityRenderState> extends EntityModel<S> {

    public static final ModelLayerLocation LAYER_LOCATION =
            new ModelLayerLocation(ModIdsV2.id(ModMobSentinelV2.ENTITY_ID), "main");

    public static final Identifier TEXTURE_LOCATION =
            ModIdsV2.id("textures/entity/" + ModMobSentinelV2.ENTITY_ID + ".png");

    public static final Identifier EMISSIVE_TEXTURE_LOCATION =
            ModIdsV2.id("textures/entity/" + ModMobSentinelV2.ENTITY_ID + "_emissive.png");

    public interface SentinelAnimState {
        default float getChargeProgress() {
            return 0.0F;
        }

        default boolean isFiringVolley() {
            return false;
        }

        default float getHoverPitch() {
            return 0.0F;
        }

        default float getHoverRoll() {
            return 0.0F;
        }
    }

    private final ModelPart rootPart;
    private final ModelPart coreBody;
    private final ModelPart eyeIris;
    private final ModelPart ringAlpha;
    private final ModelPart ringBeta;
    private final ModelPart ringGamma;

    public SpireSentinelModel(ModelPart root) {
        super(root);
        this.rootPart = root.getChild("root");
        this.coreBody = this.rootPart.getChild("core_body");
        this.eyeIris = this.coreBody.getChild("eye_iris");
        this.ringAlpha = this.coreBody.getChild("ring_alpha");
        this.ringBeta = this.coreBody.getChild("ring_beta");
        this.ringGamma = this.coreBody.getChild("ring_gamma");
    }

    public static LayerDefinition createBodyLayer() {
        MeshDefinition mesh = new MeshDefinition();
        PartDefinition rootDef = mesh.getRoot();

        PartDefinition root = rootDef.addOrReplaceChild(
                "root", CubeListBuilder.create(), PartPose.offset(0.0F, 9.0F, 0.0F));

        // Sculpted stepped chrome-and-obsidian octahedral spire body
        PartDefinition coreBody = root.addOrReplaceChild(
                "core_body",
                CubeListBuilder.create()
                        // Equatorial chrome-obsidian octagon hub
                        .texOffs(0, 0).addBox(-6.0F, -4.0F, -6.0F, 12.0F, 8.0F, 12.0F, CubeDeformation.NONE)
                        // Upper faceted tiers + brushed steel cross ribs + needle finial
                        .texOffs(76, 14).addBox(-4.5F, -9.0F, -4.5F, 9.0F, 5.0F, 9.0F, CubeDeformation.NONE)
                        .texOffs(0, 34).addBox(-5.5F, -8.0F, -1.5F, 11.0F, 4.0F, 3.0F, CubeDeformation.NONE)
                        .texOffs(48, 0).addBox(-1.5F, -8.0F, -5.5F, 3.0F, 4.0F, 11.0F, CubeDeformation.NONE)
                        .texOffs(100, 28).addBox(-2.5F, -15.0F, -2.5F, 5.0F, 6.0F, 5.0F, CubeDeformation.NONE)
                        .texOffs(112, 18).addBox(-1.0F, -20.0F, -1.0F, 2.0F, 5.0F, 2.0F, CubeDeformation.NONE)
                        // Lower faceted tiers + stabilizing ribs + bottom emitter needle
                        .texOffs(76, 0).addBox(-4.5F, 4.0F, -4.5F, 9.0F, 5.0F, 9.0F, CubeDeformation.NONE)
                        .texOffs(28, 38).addBox(-5.5F, 5.0F, -1.5F, 11.0F, 3.0F, 3.0F, CubeDeformation.NONE)
                        .texOffs(48, 15).addBox(-1.5F, 5.0F, -5.5F, 3.0F, 3.0F, 11.0F, CubeDeformation.NONE)
                        .texOffs(28, 20).addBox(-2.5F, 9.0F, -2.5F, 5.0F, 6.0F, 5.0F, CubeDeformation.NONE)
                        .texOffs(112, 18).addBox(-1.0F, 15.0F, -1.0F, 2.0F, 5.0F, 2.0F, CubeDeformation.NONE),
                PartPose.ZERO);

        // Glowing rose-violet optical aperture iris on front face
        coreBody.addOrReplaceChild(
                "eye_iris",
                CubeListBuilder.create()
                        .texOffs(48, 29).addBox(-3.5F, -3.5F, -1.0F, 7.0F, 7.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(66, 29).addBox(-2.0F, -2.0F, -1.8F, 4.0F, 4.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.0F, -6.0F));

        // Orbiting Shield Ring 1 (inner tilted chrome-obsidian shield ring, radius ~11 px)
        coreBody.addOrReplaceChild(
                "ring_alpha",
                CubeListBuilder.create()
                        .texOffs(100, 39).addBox(-5.0F, -1.5F, -12.0F, 10.0F, 3.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(100, 39).addBox(-5.0F, -1.5F, 10.0F, 10.0F, 3.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(76, 28).addBox(-12.0F, -1.5F, -5.0F, 2.0F, 3.0F, 10.0F, CubeDeformation.NONE)
                        .texOffs(76, 28).addBox(10.0F, -1.5F, -5.0F, 2.0F, 3.0F, 10.0F, CubeDeformation.NONE)
                        .texOffs(112, 11).addBox(-11.5F, -2.0F, -11.5F, 3.0F, 4.0F, 3.0F, CubeDeformation.NONE)
                        .texOffs(112, 11).addBox(8.5F, -2.0F, -11.5F, 3.0F, 4.0F, 3.0F, CubeDeformation.NONE)
                        .texOffs(112, 11).addBox(-11.5F, -2.0F, 8.5F, 3.0F, 4.0F, 3.0F, CubeDeformation.NONE)
                        .texOffs(112, 11).addBox(8.5F, -2.0F, 8.5F, 3.0F, 4.0F, 3.0F, CubeDeformation.NONE),
                PartPose.rotation(0.42F, 0.0F, 0.30F));

        // Orbiting Shield Ring 2 (middle counter-rotating ring, radius ~14.5 px)
        coreBody.addOrReplaceChild(
                "ring_beta",
                CubeListBuilder.create()
                        .texOffs(0, 41).addBox(-6.0F, -1.0F, -15.5F, 12.0F, 2.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(0, 41).addBox(-6.0F, -1.0F, 13.5F, 12.0F, 2.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(0, 20).addBox(-15.5F, -1.0F, -6.0F, 2.0F, 2.0F, 12.0F, CubeDeformation.NONE)
                        .texOffs(0, 20).addBox(13.5F, -1.0F, -6.0F, 2.0F, 2.0F, 12.0F, CubeDeformation.NONE),
                PartPose.rotation(-0.54F, 0.65F, -0.38F));

        // Orbiting Shield Ring 3 (outer gyroscope pylon ring, radius ~16.5 px)
        coreBody.addOrReplaceChild(
                "ring_gamma",
                CubeListBuilder.create()
                        .texOffs(112, 0).addBox(-1.5F, -4.0F, -17.5F, 3.0F, 8.0F, 3.0F, CubeDeformation.NONE)
                        .texOffs(120, 18).addBox(-1.0F, -6.5F, -17.0F, 2.0F, 3.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(112, 0).addBox(-1.5F, -4.0F, 14.5F, 3.0F, 8.0F, 3.0F, CubeDeformation.NONE)
                        .texOffs(120, 18).addBox(-1.0F, -6.5F, 15.0F, 2.0F, 3.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(112, 0).addBox(-17.5F, -4.0F, -1.5F, 3.0F, 8.0F, 3.0F, CubeDeformation.NONE)
                        .texOffs(120, 18).addBox(-17.0F, -6.5F, -1.0F, 2.0F, 3.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(112, 0).addBox(14.5F, -4.0F, -1.5F, 3.0F, 8.0F, 3.0F, CubeDeformation.NONE)
                        .texOffs(120, 18).addBox(15.0F, -6.5F, -1.0F, 2.0F, 3.0F, 2.0F, CubeDeformation.NONE),
                PartPose.rotation(0.95F, 0.35F, 0.24F));

        return LayerDefinition.create(mesh, 128, 128);
    }

    @Override
    public void setupAnim(S state) {
        this.resetPose();

        float charge = 0.0F;
        boolean firing = false;
        float hoverPitch = 0.0F;
        float hoverRoll = 0.0F;
        if (state instanceof SentinelAnimState anim) {
            charge = Math.clamp(anim.getChargeProgress(), 0.0F, 1.0F);
            firing = anim.isFiringVolley();
            hoverPitch = Float.isFinite(anim.getHoverPitch()) ? anim.getHoverPitch() : 0.0F;
            hoverRoll = Float.isFinite(anim.getHoverRoll()) ? anim.getHoverRoll() : 0.0F;
        }
        setupSentinelAnim(
                state.ageInTicks,
                state.yRot,
                state.xRot,
                charge,
                firing,
                state.deathTime,
                state.walkAnimationSpeed,
                hoverPitch,
                hoverRoll);
    }

    /** Backwards-compatible 6-arg overload delegating to full hover-tilt kinematics. */
    public void setupSentinelAnim(
            float ageInTicks,
            float yRotDeg,
            float xRotDeg,
            float chargeProgress,
            boolean firingVolley,
            float deathTime) {
        setupSentinelAnim(ageInTicks, yRotDeg, xRotDeg, chargeProgress, firingVolley, deathTime, 0.0F, 0.0F, 0.0F);
    }

    /**
     * Multi-phase gyroscopic halo kinematics: eye-height-aligned zero-G figure-8 hover float,
     * sleek aerial glide pitch &amp; banking roll tilt, 3 counter-rotating energy halo rings that
     * accelerate 4.2x and focus tightly around the glowing optical iris during laser beam charge,
     * damped recoil pulse on firing, and ring de-orbit scatter on death.
     */
    public void setupSentinelAnim(
            float ageInTicks,
            float yRotDeg,
            float xRotDeg,
            float chargeProgress,
            boolean firingVolley,
            float deathTime,
            float walkSpeedRaw,
            float hoverPitchRaw,
            float hoverRollRaw) {
        float age = Float.isFinite(ageInTicks) ? ageInTicks : 0.0F;
        float charge = Math.clamp(Float.isFinite(chargeProgress) ? chargeProgress : 0.0F, 0.0F, 1.0F);
        float walkSpeed = Math.clamp(Float.isFinite(walkSpeedRaw) ? walkSpeedRaw : 0.0F, 0.0F, 1.0F);
        float hoverPitch = Math.clamp(Float.isFinite(hoverPitchRaw) ? hoverPitchRaw : 0.0F, -0.32F, 0.36F);
        float hoverRoll = Math.clamp(Float.isFinite(hoverRollRaw) ? hoverRollRaw : 0.0F, -0.38F, 0.38F);
        float deathFactor = deathTime > 0.0F ? Math.clamp(deathTime / 18.0F, 0.0F, 1.0F) : 0.0F;
        float aliveScale = 1.0F - deathFactor;
        float intensity = (firingVolley ? 1.0F : charge) * aliveScale;

        // 1. Eye-height-aligned zero-G figure-8 hover float & sleek directional hover tilt
        float headYaw = Float.isFinite(yRotDeg) ? Math.clamp(yRotDeg, -70.0F, 70.0F) * Mth.DEG_TO_RAD : 0.0F;
        float headPitch = Float.isFinite(xRotDeg) ? Math.clamp(xRotDeg, -40.0F, 40.0F) * Mth.DEG_TO_RAD : 0.0F;

        float hoverBob = (Mth.sin(age * 0.11F) * 2.05F + Mth.sin(age * 0.22F) * 0.28F) * aliveScale;
        float hoverDriftX = Mth.sin(age * 0.065F) * 0.72F * aliveScale;
        float sleekPitch = (hoverPitch + walkSpeed * 0.18F) * aliveScale;
        float sleekRoll = (hoverRoll - headYaw * 0.15F + Mth.cos(age * 0.065F) * 0.055F) * aliveScale;

        // -1.8px baseline lift aligns eye_iris cleanly to eyeHeight (1.05 blocks) & clears bottom needle
        this.rootPart.y += (-1.8F * aliveScale) + hoverBob;
        this.rootPart.x += hoverDriftX;
        this.coreBody.yRot = headYaw * 0.85F * aliveScale;
        this.coreBody.xRot = headPitch * 0.65F * aliveScale + sleekPitch;
        this.coreBody.zRot = Math.clamp(sleekRoll, -0.42F, 0.42F);

        // 2. Damped firing recoil kickback + high-frequency optical beam lock tremor
        if (firingVolley && aliveScale > 0.05F) {
            float recoil = (Mth.sin(age * 1.4F) * 0.5F + 0.5F) * aliveScale;
            this.coreBody.z += recoil * 1.35F;
            this.coreBody.xRot -= recoil * 0.085F;
        } else if (charge > 0.35F && aliveScale > 0.05F) {
            float lockHum = Mth.sin(age * 1.65F) * 0.018F * charge * aliveScale;
            this.coreBody.zRot += lockHum;
        }

        // 3. Optical iris dilation & convergence while charging/firing
        float irisPulse = 0.08F * Mth.sin(age * (0.25F + intensity * 0.75F)) * aliveScale;
        float irisScale = 1.0F + irisPulse + intensity * 0.30F;
        this.eyeIris.xScale = irisScale;
        this.eyeIris.yScale = irisScale;
        this.eyeIris.z += (firingVolley ? -0.85F : -charge * 0.45F) * aliveScale;

        // 4. 3 independent counter-rotating orbiting energy halo rings (4.2x spin boost, contraction & bank lag)
        float spinBoost = 1.0F + intensity * 3.2F;
        float ringScale = 1.0F - intensity * 0.20F;
        float outerScale = 1.0F - intensity * 0.15F;

        this.ringAlpha.yRot = age * 0.095F * spinBoost * (0.25F + 0.75F * aliveScale);
        this.ringAlpha.xRot += (Mth.sin(age * 0.055F) * (0.18F + intensity * 0.14F) - sleekPitch * 0.28F) * aliveScale;
        this.ringAlpha.zRot -= sleekRoll * 0.22F;
        this.ringAlpha.xScale = ringScale;
        this.ringAlpha.yScale = ringScale;
        this.ringAlpha.zScale = ringScale;

        this.ringBeta.yRot = -age * 0.125F * spinBoost * (0.25F + 0.75F * aliveScale);
        this.ringBeta.zRot += (Mth.cos(age * 0.065F) * (0.22F + intensity * 0.16F) - sleekRoll * 0.34F) * aliveScale;
        this.ringBeta.xScale = ringScale;
        this.ringBeta.yScale = ringScale;
        this.ringBeta.zScale = ringScale;

        this.ringGamma.yRot = age * 0.075F * spinBoost * (0.25F + 0.75F * aliveScale);
        this.ringGamma.xRot += (Mth.cos(age * 0.048F) * 0.28F - sleekPitch * 0.38F) * aliveScale;
        this.ringGamma.zRot += (Mth.sin(age * 0.04F) * 0.16F - sleekRoll * 0.42F) * aliveScale;
        this.ringGamma.xScale = outerScale;
        this.ringGamma.yScale = outerScale;
        this.ringGamma.zScale = outerScale;

        // 5. Death power-down: graceful crash descent & energy ring de-orbit scatter
        if (deathFactor > 0.001F) {
            float ease = deathFactor * deathFactor * (3.0F - 2.0F * deathFactor);
            float scatter = 1.0F + ease * 0.38F;
            this.rootPart.y += ease * 6.5F;
            this.coreBody.xRot += ease * 0.55F;
            this.coreBody.zRot += ease * 0.42F;
            this.ringAlpha.xScale = scatter;
            this.ringAlpha.zScale = scatter;
            this.ringBeta.xScale = scatter;
            this.ringBeta.zScale = scatter;
            this.ringGamma.xScale = scatter;
            this.ringGamma.zScale = scatter;
        }
    }

    public ModelPart getCoreBody() {
        return this.coreBody;
    }

    public ModelPart getRingAlpha() {
        return this.ringAlpha;
    }

    public ModelPart getRingBeta() {
        return this.ringBeta;
    }

    public ModelPart getRingGamma() {
        return this.ringGamma;
    }

    public ModelPart getEyeIris() {
        return this.eyeIris;
    }
}
