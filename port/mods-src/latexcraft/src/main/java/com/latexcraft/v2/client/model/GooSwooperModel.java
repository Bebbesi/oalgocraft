package com.latexcraft.v2.client.model;

import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.entity.swooper.ModMobSwooperV2;
import com.latexcraft.v2.entity.swooper.client.GooSwooperRenderState;
import net.minecraft.client.model.EntityModel;
import net.minecraft.client.model.geom.ModelLayerLocation;
import net.minecraft.client.model.geom.ModelPart;
import net.minecraft.client.model.geom.PartPose;
import net.minecraft.client.model.geom.builders.CubeDeformation;
import net.minecraft.client.model.geom.builders.CubeListBuilder;
import net.minecraft.client.model.geom.builders.LayerDefinition;
import net.minecraft.client.model.geom.builders.MeshDefinition;
import net.minecraft.client.model.geom.builders.PartDefinition;
import net.minecraft.util.Mth;

/**
 * MC 26.4 aerial winged predator EntityModel for {@code latexcraft:goo_swooper} (128x128 Box UV).
 *
 * <p>Features an aerodynamic thorax with glowing iridescent ribcage, horned predatory head &amp;
 * snapping jaw, wide two-segment articulated iridescent membrane wings with clawed wingtips,
 * tucked talons, and a 3-segment barbed tail.
 */
public class GooSwooperModel extends EntityModel<GooSwooperRenderState> {
    public static final ModelLayerLocation LAYER_LOCATION =
            new ModelLayerLocation(ModIdsV2.id(ModMobSwooperV2.ENTITY_ID), "main");

    private final ModelPart body;
    private final ModelPart neck;
    private final ModelPart head;
    private final ModelPart jaw;
    private final ModelPart wingRightInner;
    private final ModelPart wingRightOuter;
    private final ModelPart wingLeftInner;
    private final ModelPart wingLeftOuter;
    private final ModelPart talons;
    private final ModelPart tailBase;
    private final ModelPart tailMid;
    private final ModelPart tailTip;

    public GooSwooperModel(ModelPart root) {
        super(root);
        this.body = root.getChild("body");
        this.neck = this.body.getChild("neck");
        this.head = this.neck.getChild("head");
        this.jaw = this.head.getChild("jaw");
        this.wingRightInner = this.body.getChild("wing_right_inner");
        this.wingRightOuter = this.wingRightInner.getChild("wing_right_outer");
        this.wingLeftInner = this.body.getChild("wing_left_inner");
        this.wingLeftOuter = this.wingLeftInner.getChild("wing_left_outer");
        this.talons = this.body.getChild("talons");
        this.tailBase = this.body.getChild("tail_base");
        this.tailMid = this.tailBase.getChild("tail_mid");
        this.tailTip = this.tailMid.getChild("tail_tip");
    }

    public static LayerDefinition createBodyLayer() {
        MeshDefinition mesh = new MeshDefinition();
        PartDefinition root = mesh.getRoot();

        PartDefinition body = root.addOrReplaceChild("body",
                CubeListBuilder.create()
                        .texOffs(0, 0).addBox(-3.0F, -2.5F, -5.0F, 6.0F, 5.0F, 10.0F, CubeDeformation.NONE)
                        .texOffs(34, 0).addBox(-1.0F, -4.0F, -3.5F, 2.0F, 2.0F, 8.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 15.0F, 0.0F));

        PartDefinition neck = body.addOrReplaceChild("neck",
                CubeListBuilder.create()
                        .texOffs(56, 0).addBox(-2.0F, -1.8F, -3.2F, 4.0F, 3.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -0.5F, -4.8F));

        PartDefinition head = neck.addOrReplaceChild("head",
                CubeListBuilder.create()
                        .texOffs(74, 0).addBox(-2.5F, -2.5F, -5.0F, 5.0F, 4.0F, 5.0F, CubeDeformation.NONE)
                        .texOffs(96, 0).addBox(-1.5F, -1.2F, -7.8F, 3.0F, 2.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -0.5F, -3.0F));

        head.addOrReplaceChild("jaw",
                CubeListBuilder.create()
                        .texOffs(110, 0).addBox(-1.5F, 0.0F, -5.0F, 3.0F, 2.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.8F, -2.5F));

        head.addOrReplaceChild("horn_right",
                CubeListBuilder.create()
                        .texOffs(56, 9).addBox(-0.5F, -1.5F, 0.0F, 1.0F, 2.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-2.2F, -2.0F, -1.8F, 0.42F, -0.22F, -0.18F));

        head.addOrReplaceChild("horn_left",
                CubeListBuilder.create()
                        .texOffs(70, 9).addBox(-0.5F, -1.5F, 0.0F, 1.0F, 2.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(2.2F, -2.0F, -1.8F, 0.42F, 0.22F, 0.18F));

        // Wide 2-segment articulated right iridescent membrane wing
        PartDefinition wingRightInner = body.addOrReplaceChild("wing_right_inner",
                CubeListBuilder.create()
                        .texOffs(0, 18).addBox(-11.0F, -1.0F, -2.0F, 11.0F, 2.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(0, 24).addBox(-11.0F, 0.0F, 0.0F, 11.0F, 1.0F, 8.0F, CubeDeformation.NONE),
                PartPose.offset(-3.0F, -1.5F, -2.0F));

        wingRightInner.addOrReplaceChild("wing_right_outer",
                CubeListBuilder.create()
                        .texOffs(40, 18).addBox(-10.0F, -0.8F, -1.0F, 10.0F, 2.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(40, 24).addBox(-10.0F, 0.0F, 1.0F, 10.0F, 1.0F, 7.0F, CubeDeformation.NONE)
                        .texOffs(76, 18).addBox(-11.5F, -0.8F, -2.0F, 2.0F, 1.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offset(-11.0F, 0.0F, -1.0F));

        // Wide 2-segment articulated left iridescent membrane wing
        PartDefinition wingLeftInner = body.addOrReplaceChild("wing_left_inner",
                CubeListBuilder.create()
                        .texOffs(0, 36).addBox(0.0F, -1.0F, -2.0F, 11.0F, 2.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(0, 42).addBox(0.0F, 0.0F, 0.0F, 11.0F, 1.0F, 8.0F, CubeDeformation.NONE),
                PartPose.offset(3.0F, -1.5F, -2.0F));

        wingLeftInner.addOrReplaceChild("wing_left_outer",
                CubeListBuilder.create()
                        .texOffs(40, 36).addBox(0.0F, -0.8F, -1.0F, 10.0F, 2.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(40, 42).addBox(0.0F, 0.0F, 1.0F, 10.0F, 1.0F, 7.0F, CubeDeformation.NONE)
                        .texOffs(76, 36).addBox(9.5F, -0.8F, -2.0F, 2.0F, 1.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offset(11.0F, 0.0F, -1.0F));

        // Tucked aerial predator talons
        body.addOrReplaceChild("talons",
                CubeListBuilder.create()
                        .texOffs(76, 54).addBox(-2.5F, 0.0F, -1.0F, 2.0F, 3.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(86, 54).addBox(-2.5F, 2.5F, -2.5F, 2.0F, 1.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(96, 54).addBox(0.5F, 0.0F, -1.0F, 2.0F, 3.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(106, 54).addBox(0.5F, 2.5F, -2.5F, 2.0F, 1.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, 2.2F, 1.5F, 0.52F, 0.0F, 0.0F));

        // 3-segment glowing barbed tail
        PartDefinition tailBase = body.addOrReplaceChild("tail_base",
                CubeListBuilder.create()
                        .texOffs(0, 54).addBox(-1.5F, -1.5F, 0.0F, 3.0F, 3.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -0.5F, 4.8F));

        PartDefinition tailMid = tailBase.addOrReplaceChild("tail_mid",
                CubeListBuilder.create()
                        .texOffs(20, 54).addBox(-1.0F, -1.0F, 0.0F, 2.0F, 2.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.0F, 5.6F));

        tailMid.addOrReplaceChild("tail_tip",
                CubeListBuilder.create()
                        .texOffs(38, 54).addBox(-1.0F, -1.0F, 0.0F, 2.0F, 2.0F, 5.0F, CubeDeformation.NONE)
                        .texOffs(54, 54).addBox(-2.5F, -0.5F, 3.0F, 5.0F, 1.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.0F, 5.6F));

        return LayerDefinition.create(mesh, 128, 128);
    }

    @Override
    public void setupAnim(GooSwooperRenderState state) {
        super.setupAnim(state);
        this.resetPose();

        float age = Float.isFinite(state.ageInTicks) ? state.ageInTicks : 0.0F;
        float deathFactor = state.deathTime > 0.0F
                ? Math.clamp(state.deathTime / 18.0F, 0.0F, 1.0F)
                : 0.0F;
        float aliveScale = 1.0F - deathFactor;

        float flapSpeed = state.diving ? 0.58F : 0.30F;
        float flapPhase = age * flapSpeed;

        // 1. Head looks toward prey
        float headYaw = Float.isFinite(state.yRot) ? Math.clamp(state.yRot, -45.0F, 45.0F) * Mth.DEG_TO_RAD * 0.7F : 0.0F;
        float headPitch = Float.isFinite(state.xRot) ? Math.clamp(state.xRot, -35.0F, 35.0F) * Mth.DEG_TO_RAD * 0.6F : 0.0F;
        this.head.yRot = headYaw * aliveScale;
        this.head.xRot = headPitch * aliveScale;

        float strikeNorm = Float.isFinite(state.strikeProgress) ? Math.clamp(state.strikeProgress, 0.0F, 1.0F) : 0.0F;
        float strike = Mth.sin(strikeNorm * Mth.PI) * aliveScale;
        float windup = Float.isFinite(state.diveWindupProgress)
                ? Math.clamp(state.diveWindupProgress, 0.0F, 1.0F) * aliveScale
                : 0.0F;
        float safePitch = Float.isFinite(state.verticalPitch) ? Math.clamp(state.verticalPitch, -0.55F, 0.55F) : 0.0F;
        float safeBank = Float.isFinite(state.bankRoll) ? Math.clamp(state.bankRoll, -0.55F, 0.55F) : 0.0F;
        float activeBank = (safeBank + Mth.sin(age * 0.09F) * 0.14F - headYaw * 0.24F) * aliveScale;

        if (windup > 0.02F) {
            // 2. Pre-dive shriek flare telegraph: rears upward, throws wings high & wide, snaps jaw
            float flare = Mth.sin(windup * Mth.HALF_PI);
            float tremor = Mth.sin(age * 0.85F) * 0.08F * flare;
            this.body.xRot = -0.38F * flare;
            this.body.y -= 1.6F * flare;
            this.body.zRot = activeBank * 0.35F;
            this.neck.xRot = -0.22F * flare;
            this.wingRightInner.zRot = 0.74F * flare + tremor;
            this.wingLeftInner.zRot = -0.74F * flare - tremor;
            this.wingRightOuter.zRot = -0.26F * flare;
            this.wingLeftOuter.zRot = 0.26F * flare;
            this.wingRightInner.yRot = -0.20F * flare;
            this.wingLeftInner.yRot = 0.20F * flare;
            this.talons.xRot = -0.28F * flare;
            this.jaw.xRot = 0.58F * flare;
        } else if (state.diving) {
            // 3. Peregrine dive-bomb posture: nose pitched sharply down, wings swept tightly, flare on strike
            this.body.xRot = (0.58F + Math.clamp(safePitch, -0.25F, 0.35F) - strike * 0.22F) * aliveScale;
            this.body.y += Mth.sin(flapPhase) * 0.35F * aliveScale;
            this.body.zRot = Math.clamp(activeBank * 0.75F, -0.42F, 0.42F);
            this.neck.xRot = (-0.24F + strike * 0.16F) * aliveScale;
            this.head.zRot = -this.body.zRot * 0.45F;

            float flutter = Mth.sin(flapPhase) * 0.14F * aliveScale;
            this.wingRightInner.yRot = (0.56F - strike * 0.34F) * aliveScale;
            this.wingLeftInner.yRot = (-0.56F + strike * 0.34F) * aliveScale;
            this.wingRightInner.zRot = (0.36F + flutter - strike * 0.28F) * aliveScale;
            this.wingLeftInner.zRot = (-0.36F - flutter + strike * 0.28F) * aliveScale;
            this.wingRightOuter.zRot = (-0.54F + flutter * 0.8F + strike * 0.30F) * aliveScale;
            this.wingLeftOuter.zRot = (0.54F - flutter * 0.8F - strike * 0.30F) * aliveScale;

            this.talons.xRot = (-0.45F - strike * 0.65F) * aliveScale;
            this.jaw.xRot = (0.38F + strike * 0.46F) * aliveScale;
        } else {
            // 4. Fluid aerodynamic wingbeat: asymmetric power downstroke + folded drag-shedding upstroke
            float powerStroke = Mth.sin(flapPhase) + 0.24F * Mth.sin(2.0F * flapPhase - 0.55F);
            float outerWave = Mth.sin(flapPhase - 0.92F) + 0.20F * Mth.sin(2.0F * flapPhase - 1.85F);
            float recoveryFold = Math.clamp((0.35F - Mth.cos(flapPhase)) * 0.65F, 0.0F, 1.0F);

            float innerFlap = powerStroke * 0.54F * aliveScale;
            float outerLag = (outerWave * 0.48F - recoveryFold * 0.20F) * aliveScale;
            float sweep = (0.12F + Mth.cos(flapPhase) * 0.13F + recoveryFold * 0.08F) * aliveScale;

            // Phase-lagged lift heave & coupled aerodynamic pitch/bank stabilization
            this.body.y += Mth.cos(flapPhase - 0.35F) * 1.25F * aliveScale;
            this.body.xRot = (Math.clamp(safePitch * 0.55F, -0.34F, 0.34F)
                    + Mth.sin(flapPhase - 0.20F) * 0.075F) * aliveScale;
            this.body.zRot = Math.clamp(activeBank, -0.58F, 0.58F);
            this.neck.xRot = (-this.body.xRot * 0.45F - Mth.sin(flapPhase - 0.35F) * 0.05F) * aliveScale;
            this.head.zRot = -this.body.zRot * 0.38F;

            this.wingRightInner.zRot = innerFlap;
            this.wingLeftInner.zRot = -innerFlap;
            this.wingRightOuter.zRot = outerLag;
            this.wingLeftOuter.zRot = -outerLag;
            this.wingRightInner.yRot = sweep;
            this.wingLeftInner.yRot = -sweep;
            this.wingRightInner.xRot = Mth.cos(flapPhase) * 0.12F * aliveScale;
            this.wingLeftInner.xRot = Mth.cos(flapPhase) * 0.12F * aliveScale;

            this.talons.xRot = (0.55F + Mth.sin(flapPhase - 0.3F) * 0.10F - strike * 0.82F) * aliveScale;
            this.jaw.xRot = (0.08F + Math.max(0.0F, Mth.sin(age * 0.16F)) * 0.10F) * aliveScale + strike * 0.50F;
        }

        // Flowing 3-segment barbed tail wave + rudder counter-steer into aerial banks
        float rudder = -this.body.zRot * 0.45F;
        this.tailBase.xRot = (-0.10F + Mth.sin(flapPhase - 0.45F) * 0.18F - this.body.xRot * 0.22F) * aliveScale;
        this.tailMid.xRot = Mth.sin(flapPhase - 1.15F) * 0.24F * aliveScale;
        this.tailTip.xRot = Mth.sin(flapPhase - 1.85F) * 0.30F * aliveScale;
        this.tailBase.yRot = Mth.cos(age * 0.12F) * 0.14F * aliveScale + rudder * 0.6F;
        this.tailMid.yRot = Mth.cos(age * 0.12F - 0.7F) * 0.18F * aliveScale + rudder * 0.8F;
        this.tailTip.yRot = Mth.cos(age * 0.12F - 1.4F) * 0.22F * aliveScale + rudder;
        this.tailBase.zRot = -this.body.zRot * 0.25F;

        // 5. Aerial death tumble collapse
        if (deathFactor > 0.001F) {
            float ease = deathFactor * deathFactor * (3.0F - 2.0F * deathFactor);
            this.body.y += 4.6F * ease;
            this.body.xRot += 0.48F * ease;
            this.neck.xRot += 0.55F * ease;
            this.jaw.xRot += 0.48F * ease;
            this.wingRightInner.zRot -= 0.92F * ease;
            this.wingLeftInner.zRot += 0.92F * ease;
            this.wingRightOuter.zRot -= 0.75F * ease;
            this.wingLeftOuter.zRot += 0.75F * ease;
            this.tailBase.xRot += 0.52F * ease;
            this.tailMid.xRot += 0.36F * ease;
        }
    }
}
