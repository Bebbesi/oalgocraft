package com.latexcraft.v2.mob.v5.hunter.client;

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
 * Articulated MC 26.4 winged wyvern model for {@code latexcraft:obsidian_sky_wyvern} using a
 * non-overlapping 64x64 Box-UV atlas and Bliss-safe emissive overlay (zero Z-fighting, zero
 * per-frame allocations in {@link #setupAnim}).
 */
public class ObsidianSkyWyvernModel extends EntityModel<ObsidianSkyWyvernRenderState> {

    public static final ModelLayerLocation LAYER_LOCATION = new ModelLayerLocation(
            Identifier.fromNamespaceAndPath("latexcraft", "obsidian_sky_wyvern"),
            "main");

    public static final Identifier TEXTURE_LOCATION =
            Identifier.fromNamespaceAndPath("latexcraft", "textures/entity/v5/obsidian_sky_wyvern.png");

    public static final Identifier EMISSIVE_TEXTURE_LOCATION =
            Identifier.fromNamespaceAndPath("latexcraft", "textures/entity/v5/obsidian_sky_wyvern_emissive.png");

    private final ModelPart rootPart;
    private final ModelPart body;
    private final ModelPart neck;
    private final ModelPart head;
    private final ModelPart jaw;
    private final ModelPart wingLeftInner;
    private final ModelPart wingLeftOuter;
    private final ModelPart wingRightInner;
    private final ModelPart wingRightOuter;
    private final ModelPart talonLeft;
    private final ModelPart talonRight;
    private final ModelPart tailBase;
    private final ModelPart tailMid;
    private final ModelPart tailTip;

    public ObsidianSkyWyvernModel(ModelPart root) {
        super(root);
        this.rootPart = root.getChild("root");
        this.body = this.rootPart.getChild("body");
        this.neck = this.body.getChild("neck");
        this.head = this.neck.getChild("head");
        this.jaw = this.head.getChild("jaw");
        this.wingLeftInner = this.body.getChild("wing_left_inner");
        this.wingLeftOuter = this.wingLeftInner.getChild("wing_left_outer");
        this.wingRightInner = this.body.getChild("wing_right_inner");
        this.wingRightOuter = this.wingRightInner.getChild("wing_right_outer");
        this.talonLeft = this.body.getChild("talon_left");
        this.talonRight = this.body.getChild("talon_right");
        this.tailBase = this.body.getChild("tail_base");
        this.tailMid = this.tailBase.getChild("tail_mid");
        this.tailTip = this.tailMid.getChild("tail_tip");
    }

    public static LayerDefinition createBodyLayer() {
        MeshDefinition mesh = new MeshDefinition();
        PartDefinition partRoot = mesh.getRoot();

        PartDefinition root = partRoot.addOrReplaceChild(
                "root",
                CubeListBuilder.create(),
                PartPose.offset(0.0F, 24.0F, 0.0F));

        PartDefinition body = root.addOrReplaceChild(
                "body",
                CubeListBuilder.create()
                        .texOffs(0, 0).addBox(-3.0F, -2.5F, -6.0F, 6.0F, 5.0F, 12.0F),
                PartPose.offset(0.0F, -11.0F, 0.0F));

        // Rose-crystal dorsal ridge seated cleanly above body (y = -5.5..-2.5, zero overlap)
        body.addOrReplaceChild(
                "dorsal_crest",
                CubeListBuilder.create()
                        .texOffs(36, 0).addBox(-1.0F, -3.0F, -4.0F, 2.0F, 3.0F, 8.0F),
                PartPose.offset(0.0F, -2.5F, 0.0F));

        // Articulated serpentine neck -> horned draconic skull -> snapping jaw
        PartDefinition neck = body.addOrReplaceChild(
                "neck",
                CubeListBuilder.create()
                        .texOffs(0, 17).addBox(-2.0F, -2.0F, -5.0F, 4.0F, 4.0F, 5.0F),
                PartPose.offsetAndRotation(0.0F, -1.0F, -6.0F, -0.14F, 0.0F, 0.0F));

        PartDefinition head = neck.addOrReplaceChild(
                "head",
                CubeListBuilder.create()
                        .texOffs(18, 17).addBox(-2.5F, -2.5F, -6.0F, 5.0F, 4.0F, 6.0F),
                PartPose.offsetAndRotation(0.0F, -0.5F, -5.0F, 0.14F, 0.0F, 0.0F));

        head.addOrReplaceChild(
                "jaw",
                CubeListBuilder.create()
                        .texOffs(40, 17).addBox(-2.0F, 0.0F, -5.0F, 4.0F, 2.0F, 5.0F),
                PartPose.offsetAndRotation(0.0F, 1.5F, -0.5F, 0.08F, 0.0F, 0.0F));

        head.addOrReplaceChild(
                "horn_left",
                CubeListBuilder.create()
                        .texOffs(0, 27).addBox(-1.0F, -3.0F, 0.0F, 1.0F, 3.0F, 4.0F),
                PartPose.offsetAndRotation(-2.5F, -2.5F, -2.0F, 0.32F, -0.18F, -0.22F));

        head.addOrReplaceChild(
                "horn_right",
                CubeListBuilder.create()
                        .texOffs(10, 27).addBox(0.0F, -3.0F, 0.0F, 1.0F, 3.0F, 4.0F),
                PartPose.offsetAndRotation(2.5F, -2.5F, -2.0F, 0.32F, 0.18F, 0.22F));

        // Sweeping 2-segment articulated wings (40-pixel wingspan!)
        PartDefinition wli = body.addOrReplaceChild(
                "wing_left_inner",
                CubeListBuilder.create()
                        .texOffs(0, 36).addBox(-10.0F, -0.5F, 0.0F, 10.0F, 1.0F, 7.0F),
                PartPose.offsetAndRotation(-3.0F, -1.5F, -4.0F, 0.0F, 0.0F, 0.12F));

        wli.addOrReplaceChild(
                "wing_left_outer",
                CubeListBuilder.create()
                        .texOffs(0, 52).addBox(-10.0F, -0.5F, 0.0F, 10.0F, 1.0F, 6.0F),
                PartPose.offsetAndRotation(-10.0F, 0.0F, 0.5F, 0.0F, 0.0F, -0.18F));

        PartDefinition wri = body.addOrReplaceChild(
                "wing_right_inner",
                CubeListBuilder.create()
                        .texOffs(0, 44).addBox(0.0F, -0.5F, 0.0F, 10.0F, 1.0F, 7.0F),
                PartPose.offsetAndRotation(3.0F, -1.5F, -4.0F, 0.0F, 0.0F, -0.12F));

        wri.addOrReplaceChild(
                "wing_right_outer",
                CubeListBuilder.create()
                        .texOffs(32, 52).addBox(0.0F, -0.5F, 0.0F, 10.0F, 1.0F, 6.0F),
                PartPose.offsetAndRotation(10.0F, 0.0F, 0.5F, 0.0F, 0.0F, 0.18F));

        // Swept predatory talons below body
        body.addOrReplaceChild(
                "talon_left",
                CubeListBuilder.create()
                        .texOffs(20, 27).addBox(-1.0F, 0.0F, -1.0F, 2.0F, 5.0F, 2.0F),
                PartPose.offsetAndRotation(-2.6F, 2.5F, 1.0F, 0.45F, 0.0F, 0.0F));

        body.addOrReplaceChild(
                "talon_right",
                CubeListBuilder.create()
                        .texOffs(28, 27).addBox(-1.0F, 0.0F, -1.0F, 2.0F, 5.0F, 2.0F),
                PartPose.offsetAndRotation(2.6F, 2.5F, 1.0F, 0.45F, 0.0F, 0.0F));

        // 3-Segment whip tail tipped with glowing rose-crystal spade blade
        PartDefinition tailBase = body.addOrReplaceChild(
                "tail_base",
                CubeListBuilder.create()
                        .texOffs(36, 27).addBox(-1.5F, -1.5F, 0.0F, 3.0F, 3.0F, 6.0F),
                PartPose.offset(0.0F, 0.0F, 6.0F));

        PartDefinition tailMid = tailBase.addOrReplaceChild(
                "tail_mid",
                CubeListBuilder.create()
                        .texOffs(34, 36).addBox(-1.0F, -1.0F, 0.0F, 2.0F, 2.0F, 6.0F),
                PartPose.offset(0.0F, 0.0F, 6.0F));

        tailMid.addOrReplaceChild(
                "tail_tip",
                CubeListBuilder.create()
                        .texOffs(34, 44).addBox(-1.0F, -0.5F, 0.0F, 2.0F, 1.0F, 5.0F),
                PartPose.offset(0.0F, 0.0F, 6.0F));

        return LayerDefinition.create(mesh, 64, 64);
    }

    @Override
    public void setupAnim(ObsidianSkyWyvernRenderState state) {
        this.resetPose();

        float age = Float.isFinite(state.ageInTicks) ? state.ageInTicks : 0.0F;
        float yRotDeg = Float.isFinite(state.yRot) ? Math.clamp(state.yRot, -55.0F, 55.0F) : 0.0F;
        float xRotDeg = Float.isFinite(state.xRot) ? Math.clamp(state.xRot, -45.0F, 45.0F) : 0.0F;
        float charge = Math.clamp(Float.isFinite(state.diveChargeProgress) ? state.diveChargeProgress : 0.0F, 0.0F, 1.0F);
        float dive = state.diving ? 1.0F : 0.0F;
        float bank = Math.clamp(Float.isFinite(state.bankRoll) ? state.bankRoll : 0.0F, -0.65F, 0.65F);
        float death = Float.isFinite(state.deathTime) ? Math.max(0.0F, state.deathTime) : 0.0F;

        float flapFreq = 0.24F + 0.14F * charge;
        float t = age * flapFreq;
        float flapInner = Mth.sin(t);
        float flapOuter = Mth.sin(t - 0.68F);

        // Fuselage flight bob, banking roll, pre-dive pitch-up flare, or steep swoop-dive pitch-down
        this.body.y += Mth.sin(t) * 1.15F * (1.0F - dive * 0.7F) - charge * 1.6F;
        this.body.xRot += -charge * 0.42F + dive * 0.68F;
        this.body.zRot += bank * (1.0F - dive);

        // Head & snapping jaw tracking
        this.neck.yRot += yRotDeg * Mth.DEG_TO_RAD * 0.35F;
        this.head.yRot += yRotDeg * Mth.DEG_TO_RAD * 0.45F;
        this.head.xRot += xRotDeg * Mth.DEG_TO_RAD * 0.45F - charge * 0.22F;
        this.jaw.xRot += 0.06F + 0.08F * Mth.sin(t * 0.7F) + charge * 0.55F + dive * 0.48F;

        // Articulated 2-segment wings: deep powerful downstrokes in cruise, tucked swept deltas in dive!
        float wingAmp = (1.0F - dive * 0.80F) * (0.52F + 0.22F * charge);
        float innerAngle = flapInner * wingAmp - charge * 0.35F + dive * 0.28F;
        float outerAngle = flapOuter * (wingAmp * 0.85F) + dive * 0.35F;
        float sweepBack = dive * 0.65F;

        this.wingLeftInner.zRot += innerAngle;
        this.wingLeftInner.yRot += sweepBack;
        this.wingLeftOuter.zRot += outerAngle;

        this.wingRightInner.zRot -= innerAngle;
        this.wingRightInner.yRot -= sweepBack;
        this.wingRightOuter.zRot -= outerAngle;

        // Predatory talons tuck back in cruise and strike forward during swoop dive
        float talonAngle = -dive * 1.05F - charge * 0.35F;
        this.talonLeft.xRot += talonAngle;
        this.talonRight.xRot += talonAngle;

        // 3-Segment travelling S-wave tail
        float tw = age * 0.16F;
        this.tailBase.xRot += Mth.sin(tw) * 0.14F - dive * 0.22F;
        this.tailBase.yRot += Mth.cos(tw * 0.8F) * 0.12F;
        this.tailMid.xRot += Mth.sin(tw - 0.85F) * 0.18F;
        this.tailMid.yRot += Mth.cos(tw * 0.8F - 0.85F) * 0.16F;
        this.tailTip.xRot += Mth.sin(tw - 1.70F) * 0.22F;
        this.tailTip.yRot += Mth.cos(tw * 0.8F - 1.70F) * 0.20F;

        // Death spiral collapse
        if (death > 0.0F) {
            float d = Math.clamp(death / 20.0F, 0.0F, 1.0F);
            this.body.y += d * 9.5F;
            this.body.zRot += d * 1.1F;
            this.wingLeftInner.zRot -= d * 0.65F;
            this.wingRightInner.zRot += d * 0.65F;
        }
    }

    public ModelPart getBody() {
        return this.body;
    }

    public ModelPart getWingLeftInner() {
        return this.wingLeftInner;
    }

    public ModelPart getWingLeftOuter() {
        return this.wingLeftOuter;
    }

    public ModelPart getTailTip() {
        return this.tailTip;
    }
}
