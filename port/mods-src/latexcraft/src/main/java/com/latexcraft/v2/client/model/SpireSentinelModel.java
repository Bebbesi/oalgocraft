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

        float age = state.ageInTicks;
        float charge = 0.0F;
        boolean firing = false;
        if (state instanceof SentinelAnimState anim) {
            charge = Math.clamp(anim.getChargeProgress(), 0.0F, 1.0F);
            firing = anim.isFiringVolley();
        }
        float intensity = firing ? 1.0F : charge;

        // Zero-G hovering bob & subtle look tracking
        this.rootPart.y += Mth.sin(age * 0.11F) * 2.2F;
        this.coreBody.yRot = Math.clamp(state.yRot, -70.0F, 70.0F) * Mth.DEG_TO_RAD * 0.85F;
        this.coreBody.xRot = Math.clamp(state.xRot, -40.0F, 40.0F) * Mth.DEG_TO_RAD * 0.65F;

        // Optical iris dilation & tremor while charging/firing
        float irisScale = 1.0F + 0.08F * Mth.sin(age * 0.25F) + intensity * 0.24F;
        this.eyeIris.xScale = irisScale;
        this.eyeIris.yScale = irisScale;
        this.eyeIris.z += firing ? -0.6F : -intensity * 0.35F;

        // 3 independent counter-rotating orbiting shield rings (spin 3.5x faster & contract while charging!)
        float spinBoost = 1.0F + intensity * 2.6F;
        float ringScale = 1.0F - intensity * 0.16F;

        this.ringAlpha.yRot = age * 0.085F * spinBoost;
        this.ringAlpha.xRot += Mth.sin(age * 0.05F) * 0.18F;
        this.ringAlpha.xScale = ringScale;
        this.ringAlpha.yScale = ringScale;
        this.ringAlpha.zScale = ringScale;

        this.ringBeta.yRot = -age * 0.115F * spinBoost;
        this.ringBeta.zRot += Mth.cos(age * 0.06F) * 0.22F;
        this.ringBeta.xScale = ringScale;
        this.ringBeta.yScale = ringScale;
        this.ringBeta.zScale = ringScale;

        this.ringGamma.yRot = age * 0.065F * spinBoost;
        this.ringGamma.xRot += Mth.cos(age * 0.045F) * 0.25F;
        this.ringGamma.xScale = 1.0F - intensity * 0.12F;
        this.ringGamma.yScale = 1.0F - intensity * 0.12F;
        this.ringGamma.zScale = 1.0F - intensity * 0.12F;
    }
}
