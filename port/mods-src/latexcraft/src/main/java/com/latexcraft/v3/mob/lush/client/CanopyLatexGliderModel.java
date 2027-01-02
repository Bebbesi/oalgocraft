package com.latexcraft.v3.mob.lush.client;

import com.latexcraft.ModIds;
import com.latexcraft.v3.mob.lush.CanopyLatexGliderEntity;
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
 * Articulated MC 26.4 {@link EntityModel} for {@code latexcraft:v3_canopy_latex_glider}
 * (128x128 non-overlapping Box UV, dual 2-stage patagium wings, keeled rudder tail, zero per-frame
 * allocations).
 *
 * <p>Smoothly blends between graceful outstretched canopy gliding with aerodynamic banking roll
 * and brisk wingbeat climbs / defensive swoops.
 */
public final class CanopyLatexGliderModel extends EntityModel<CanopyLatexGliderRenderState> {

    public static final ModelLayerLocation LAYER_LOCATION =
            new ModelLayerLocation(ModIds.id(CanopyLatexGliderEntity.ENTITY_ID), "main");

    private final ModelPart body;
    private final ModelPart head;
    private final ModelPart rightEar;
    private final ModelPart leftEar;
    private final ModelPart wingRInner;
    private final ModelPart wingROuter;
    private final ModelPart wingLInner;
    private final ModelPart wingLOuter;
    private final ModelPart hindR;
    private final ModelPart hindL;
    private final ModelPart tailBase;
    private final ModelPart tailFin;

    public CanopyLatexGliderModel(ModelPart root) {
        super(root);
        this.body = root.getChild("body");
        this.head = this.body.getChild("head");
        this.rightEar = this.head.getChild("right_ear");
        this.leftEar = this.head.getChild("left_ear");
        this.wingRInner = this.body.getChild("wing_r_inner");
        this.wingROuter = this.wingRInner.getChild("wing_r_outer");
        this.wingLInner = this.body.getChild("wing_l_inner");
        this.wingLOuter = this.wingLInner.getChild("wing_l_outer");
        this.hindR = this.body.getChild("hind_r");
        this.hindL = this.body.getChild("hind_l");
        this.tailBase = this.body.getChild("tail_base");
        this.tailFin = this.tailBase.getChild("tail_fin");
    }

    public static LayerDefinition createBodyLayer() {
        MeshDefinition mesh = new MeshDefinition();
        PartDefinition root = mesh.getRoot();

        PartDefinition body = root.addOrReplaceChild(
                "body",
                CubeListBuilder.create()
                        .texOffs(0, 0).addBox(-3.0F, -2.0F, -5.0F, 6.0F, 4.0F, 10.0F, CubeDeformation.NONE)
                        .texOffs(36, 0).addBox(-1.5F, -2.7F, -3.5F, 3.0F, 1.0F, 7.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 17.5F, 0.0F)
        );

        PartDefinition head = body.addOrReplaceChild(
                "head",
                CubeListBuilder.create()
                        .texOffs(60, 0).addBox(-2.5F, -2.2F, -4.2F, 5.0F, 4.0F, 5.0F, CubeDeformation.NONE)
                        .texOffs(84, 0).addBox(-1.5F, -0.6F, -6.4F, 3.0F, 2.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -0.4F, -5.2F)
        );

        head.addOrReplaceChild(
                "right_ear",
                CubeListBuilder.create()
                        .texOffs(100, 0).addBox(-1.0F, -4.0F, -0.5F, 2.0F, 4.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-1.8F, -2.0F, -1.5F, -0.18F, 0.14F, -0.32F)
        );

        head.addOrReplaceChild(
                "left_ear",
                CubeListBuilder.create()
                        .texOffs(110, 0).addBox(-1.0F, -4.0F, -0.5F, 2.0F, 4.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(1.8F, -2.0F, -1.5F, -0.18F, -0.14F, 0.32F)
        );

        // Right 2-stage glossy membrane wing
        PartDefinition wingRInner = body.addOrReplaceChild(
                "wing_r_inner",
                CubeListBuilder.create()
                        .texOffs(0, 18).addBox(-9.0F, -0.5F, -3.0F, 9.0F, 1.0F, 9.0F, CubeDeformation.NONE)
                        .texOffs(40, 18).addBox(-9.0F, -1.0F, -3.5F, 9.0F, 2.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offset(-3.0F, -0.5F, -2.5F)
        );
        wingRInner.addOrReplaceChild(
                "wing_r_outer",
                CubeListBuilder.create()
                        .texOffs(0, 32).addBox(-8.0F, -0.5F, -2.0F, 8.0F, 1.0F, 7.0F, CubeDeformation.NONE)
                        .texOffs(34, 32).addBox(-8.0F, -0.8F, -2.5F, 8.0F, 1.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offset(-9.0F, 0.0F, -1.0F)
        );

        // Left 2-stage glossy membrane wing
        PartDefinition wingLInner = body.addOrReplaceChild(
                "wing_l_inner",
                CubeListBuilder.create()
                        .texOffs(0, 44).addBox(0.0F, -0.5F, -3.0F, 9.0F, 1.0F, 9.0F, CubeDeformation.NONE)
                        .texOffs(40, 44).addBox(0.0F, -1.0F, -3.5F, 9.0F, 2.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offset(3.0F, -0.5F, -2.5F)
        );
        wingLInner.addOrReplaceChild(
                "wing_l_outer",
                CubeListBuilder.create()
                        .texOffs(0, 58).addBox(0.0F, -0.5F, -2.0F, 8.0F, 1.0F, 7.0F, CubeDeformation.NONE)
                        .texOffs(34, 58).addBox(0.0F, -0.8F, -2.5F, 8.0F, 1.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offset(9.0F, 0.0F, -1.0F)
        );

        // Trailing streamlined hind limbs
        body.addOrReplaceChild(
                "hind_r",
                CubeListBuilder.create()
                        .texOffs(66, 18).addBox(-1.0F, -0.5F, 0.0F, 2.0F, 1.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-2.2F, 0.5F, 4.2F, -0.08F, -0.12F, 0.0F)
        );
        body.addOrReplaceChild(
                "hind_l",
                CubeListBuilder.create()
                        .texOffs(84, 18).addBox(-1.0F, -0.5F, 0.0F, 2.0F, 1.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(2.2F, 0.5F, 4.2F, -0.08F, 0.12F, 0.0F)
        );

        // 2-segment keeled glider rudder tail
        PartDefinition tailBase = body.addOrReplaceChild(
                "tail_base",
                CubeListBuilder.create()
                        .texOffs(66, 32).addBox(-1.0F, -0.8F, 0.0F, 2.0F, 2.0F, 7.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -0.2F, 5.0F)
        );
        tailBase.addOrReplaceChild(
                "tail_fin",
                CubeListBuilder.create()
                        .texOffs(66, 46).addBox(-2.5F, -0.5F, 0.0F, 5.0F, 1.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.0F, 6.8F)
        );

        return LayerDefinition.create(mesh, 128, 128);
    }

    @Override
    public void setupAnim(CanopyLatexGliderRenderState state) {
        super.setupAnim(state);
        this.resetPose();

        float age = Float.isFinite(state.ageInTicks) ? state.ageInTicks : 0.0F;
        float deathFactor = state.deathTime > 0.0F
                ? Math.clamp(state.deathTime / 18.0F, 0.0F, 1.0F)
                : 0.0F;
        float alive = 1.0F - deathFactor;

        float bank = Float.isFinite(state.bankRoll) ? Math.clamp(state.bankRoll, -0.60F, 0.60F) : 0.0F;
        float headYaw = Float.isFinite(state.yRot) ? Math.clamp(state.yRot, -50.0F, 50.0F) * Mth.DEG_TO_RAD : 0.0F;
        float headPitch = Float.isFinite(state.xRot) ? Math.clamp(state.xRot, -35.0F, 35.0F) * Mth.DEG_TO_RAD : 0.0F;

        this.body.zRot = bank * alive;
        this.body.y += Mth.sin(age * 0.14F) * 0.55F * alive;
        this.head.yRot = headYaw * 0.65F * alive;
        this.head.xRot = headPitch * 0.65F * alive;

        // Subtle ear radar twitch
        float earTwitch = Mth.sin(age * 0.20F) * 0.06F * alive;
        this.rightEar.zRot -= earTwitch;
        this.leftEar.zRot += earTwitch;

        // Graceful gliding vs brisk wingbeat flapping vs defensive swoop fold
        if (state.swooping) {
            float flap = Mth.sin(age * 0.62F) * alive;
            float swoop = Float.isFinite(state.swoopProgress)
                    ? Mth.sin(Math.clamp(state.swoopProgress, 0.0F, 1.0F) * Mth.PI) * alive
                    : 0.0F;
            this.body.xRot += 0.24F * alive + 0.22F * swoop;
            this.wingRInner.zRot = (0.28F + flap * 0.52F - swoop * 0.35F);
            this.wingROuter.zRot = (0.22F + Mth.sin(age * 0.62F - 0.7F) * 0.45F);
            this.wingLInner.zRot = -(0.28F + flap * 0.52F - swoop * 0.35F);
            this.wingLOuter.zRot = -(0.22F + Mth.sin(age * 0.62F - 0.7F) * 0.45F);
        } else if (state.gliding) {
            float microTrim = Mth.sin(age * 0.16F) * 0.07F * alive;
            this.wingRInner.zRot = (-0.08F + microTrim) * alive;
            this.wingROuter.zRot = (0.10F + microTrim * 0.8F) * alive;
            this.wingLInner.zRot = (0.08F - microTrim) * alive;
            this.wingLOuter.zRot = (-0.10F - microTrim * 0.8F) * alive;
        } else {
            float beat = Mth.sin(age * 0.44F) * alive;
            float lag = Mth.sin(age * 0.44F - 0.75F) * alive;
            this.wingRInner.zRot = beat * 0.58F;
            this.wingROuter.zRot = lag * 0.44F;
            this.wingLInner.zRot = -beat * 0.58F;
            this.wingLOuter.zRot = -lag * 0.44F;
        }

        // Counter-banking tail rudder & hind stabilizer
        this.tailBase.yRot = -bank * 0.55F * alive + Mth.sin(age * 0.14F) * 0.08F * alive;
        this.tailFin.yRot = -bank * 0.45F * alive + Mth.sin(age * 0.14F - 0.6F) * 0.10F * alive;
        this.tailBase.xRot = Mth.cos(age * 0.14F) * 0.06F * alive;
        this.hindR.xRot += Mth.sin(age * 0.16F) * 0.08F * alive;
        this.hindL.xRot -= Mth.sin(age * 0.16F) * 0.08F * alive;

        // Smooth death fold
        if (deathFactor > 0.001F) {
            float ease = deathFactor * deathFactor * (3.0F - 2.0F * deathFactor);
            this.body.y += 4.5F * ease;
            this.wingRInner.zRot = 0.85F * ease;
            this.wingLInner.zRot = -0.85F * ease;
            this.wingROuter.zRot = 0.65F * ease;
            this.wingLOuter.zRot = -0.65F * ease;
        }
    }
}
