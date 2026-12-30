package com.latexcraft.v2.mob.v8.mount.client;

import com.latexcraft.v2.mob.v8.mount.ObsidianVelvetSteedEntity;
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
 * Articulated MC 26.4 {@link EntityModel} for {@code latexcraft:obsidian_velvet_steed}:
 * 27 non-overlapping cubes on a {@code 128x128} Box UV atlas — sculpted obsidian-gold spirit
 * steed with velvet royal saddle, stirrups, diadem horn crest, glowing amethyst mane, 2-joint
 * galloping limbs, and a 3-segment flowing spirit tail. Zero per-frame allocations.
 */
public class ObsidianVelvetSteedModel extends EntityModel<ObsidianVelvetSteedRenderState> {
    public static final ModelLayerLocation LAYER_LOCATION = new ModelLayerLocation(
            Identifier.fromNamespaceAndPath("latexcraft", ObsidianVelvetSteedEntity.ENTITY_ID), "main");

    private final ModelPart body;
    private final ModelPart neckBase;
    private final ModelPart head;
    private final ModelPart earL;
    private final ModelPart earR;
    private final ModelPart legFlUpper;
    private final ModelPart legFlLower;
    private final ModelPart legFrUpper;
    private final ModelPart legFrLower;
    private final ModelPart legBlUpper;
    private final ModelPart legBlLower;
    private final ModelPart legBrUpper;
    private final ModelPart legBrLower;
    private final ModelPart tail1;
    private final ModelPart tail2;
    private final ModelPart tail3;
    private final ModelPart stirrupL;
    private final ModelPart stirrupR;

    public ObsidianVelvetSteedModel(ModelPart root) {
        super(root);
        this.body = root.getChild("body");
        this.neckBase = this.body.getChild("neck_base");
        this.head = this.neckBase.getChild("head");
        this.earL = this.head.getChild("ear_l");
        this.earR = this.head.getChild("ear_r");
        this.legFlUpper = this.body.getChild("leg_fl_upper");
        this.legFlLower = this.legFlUpper.getChild("leg_fl_lower");
        this.legFrUpper = this.body.getChild("leg_fr_upper");
        this.legFrLower = this.legFrUpper.getChild("leg_fr_lower");
        this.legBlUpper = this.body.getChild("leg_bl_upper");
        this.legBlLower = this.legBlUpper.getChild("leg_bl_lower");
        this.legBrUpper = this.body.getChild("leg_br_upper");
        this.legBrLower = this.legBrUpper.getChild("leg_br_lower");
        this.tail1 = this.body.getChild("tail_1");
        this.tail2 = this.tail1.getChild("tail_2");
        this.tail3 = this.tail2.getChild("tail_3");
        this.stirrupL = this.body.getChild("stirrup_l");
        this.stirrupR = this.body.getChild("stirrup_r");
    }

    public static LayerDefinition createBodyLayer() {
        MeshDefinition mesh = new MeshDefinition();
        PartDefinition root = mesh.getRoot();

        // Sleek muscular obsidian steed torso (y=11.0 => belly at 16, back at 6, hooves exact at 24.0)
        PartDefinition body = root.addOrReplaceChild("body",
                CubeListBuilder.create()
                        .texOffs(0, 0).addBox(-5.0F, -5.0F, -11.0F, 10.0F, 10.0F, 22.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 11.0F, 0.0F));

        // Obsidian-gold armored breastplate & rear croup fairing (0.5px proud to prevent Z-fighting)
        body.addOrReplaceChild("chest_plate",
                CubeListBuilder.create()
                        .texOffs(66, 0).addBox(-5.5F, -4.5F, -11.6F, 11.0F, 8.0F, 6.0F, CubeDeformation.NONE),
                PartPose.ZERO);

        body.addOrReplaceChild("croup_armor",
                CubeListBuilder.create()
                        .texOffs(28, 84).addBox(-5.5F, -5.4F, 4.6F, 11.0F, 5.0F, 7.0F, CubeDeformation.NONE),
                PartPose.ZERO);

        // Sculpted crimson-velvet & rose-gold royal saddle + pommel/cantle + hanging stirrups
        body.addOrReplaceChild("saddle_seat",
                CubeListBuilder.create()
                        .texOffs(66, 16).addBox(-5.5F, -6.2F, -4.5F, 11.0F, 3.0F, 10.0F, CubeDeformation.NONE),
                PartPose.ZERO);

        body.addOrReplaceChild("saddle_cantle",
                CubeListBuilder.create()
                        .texOffs(102, 0).addBox(-4.5F, -8.5F, 3.8F, 9.0F, 3.0F, 2.0F, CubeDeformation.NONE),
                PartPose.ZERO);

        body.addOrReplaceChild("saddle_pommel",
                CubeListBuilder.create()
                        .texOffs(102, 7).addBox(-3.5F, -8.4F, -5.2F, 7.0F, 3.0F, 2.0F, CubeDeformation.NONE),
                PartPose.ZERO);

        body.addOrReplaceChild("stirrup_l",
                CubeListBuilder.create()
                        .texOffs(110, 16).addBox(-0.6F, 0.0F, -1.0F, 1.0F, 7.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offset(-5.6F, -3.0F, 0.5F));

        body.addOrReplaceChild("stirrup_r",
                CubeListBuilder.create()
                        .texOffs(118, 16).addBox(-0.4F, 0.0F, -1.0F, 1.0F, 7.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offset(5.6F, -3.0F, 0.5F));

        // Sweeping arched neck + flowing glowing amethyst mane + regal horned head & bridle
        PartDefinition neckBase = body.addOrReplaceChild("neck_base",
                CubeListBuilder.create()
                        .texOffs(0, 34).addBox(-3.0F, -10.5F, -3.5F, 6.0F, 11.0F, 7.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, -2.5F, -8.8F, 0.44F, 0.0F, 0.0F));

        neckBase.addOrReplaceChild("mane_crest",
                CubeListBuilder.create()
                        .texOffs(94, 34).addBox(-1.0F, -11.5F, 2.6F, 2.0F, 12.0F, 4.0F, CubeDeformation.NONE),
                PartPose.ZERO);

        PartDefinition head = neckBase.addOrReplaceChild("head",
                CubeListBuilder.create()
                        .texOffs(28, 34).addBox(-3.0F, -5.0F, -6.5F, 6.0F, 6.0F, 8.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, -10.2F, -1.0F, -0.34F, 0.0F, 0.0F));

        head.addOrReplaceChild("snout",
                CubeListBuilder.create()
                        .texOffs(58, 34).addBox(-2.0F, -3.2F, -12.3F, 4.0F, 4.0F, 6.0F, CubeDeformation.NONE),
                PartPose.ZERO);

        head.addOrReplaceChild("bridle_band",
                CubeListBuilder.create()
                        .texOffs(0, 84).addBox(-2.5F, -2.4F, -10.8F, 5.0F, 2.0F, 7.0F, CubeDeformation.NONE),
                PartPose.ZERO);

        head.addOrReplaceChild("brow_crest",
                CubeListBuilder.create()
                        .texOffs(80, 34).addBox(-1.0F, -8.6F, -6.2F, 2.0F, 5.0F, 4.0F, CubeDeformation.NONE),
                PartPose.rotation(-0.35F, 0.0F, 0.0F));

        head.addOrReplaceChild("ear_l",
                CubeListBuilder.create()
                        .texOffs(108, 34).addBox(-1.0F, -4.0F, -1.0F, 2.0F, 4.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-2.2F, -4.8F, -0.2F, -0.15F, 0.0F, -0.18F));

        head.addOrReplaceChild("ear_r",
                CubeListBuilder.create()
                        .texOffs(118, 34).addBox(-1.0F, -4.0F, -1.0F, 2.0F, 4.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(2.2F, -4.8F, -0.2F, -0.15F, 0.0F, 0.18F));

        // 4 articulated 2-joint galloping limbs (11 + 6 + 7 = 24.0 exact ground contact!)
        PartDefinition legFlUpper = body.addOrReplaceChild("leg_fl_upper",
                CubeListBuilder.create()
                        .texOffs(0, 56).addBox(-2.0F, 0.0F, -2.0F, 4.0F, 7.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offset(-3.5F, 0.0F, -8.0F));
        legFlUpper.addOrReplaceChild("leg_fl_lower",
                CubeListBuilder.create()
                        .texOffs(0, 70).addBox(-1.5F, 0.0F, -1.5F, 3.0F, 7.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 6.0F, 0.0F));

        PartDefinition legFrUpper = body.addOrReplaceChild("leg_fr_upper",
                CubeListBuilder.create()
                        .texOffs(18, 56).addBox(-2.0F, 0.0F, -2.0F, 4.0F, 7.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offset(3.5F, 0.0F, -8.0F));
        legFrUpper.addOrReplaceChild("leg_fr_lower",
                CubeListBuilder.create()
                        .texOffs(18, 70).addBox(-1.5F, 0.0F, -1.5F, 3.0F, 7.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 6.0F, 0.0F));

        PartDefinition legBlUpper = body.addOrReplaceChild("leg_bl_upper",
                CubeListBuilder.create()
                        .texOffs(36, 56).addBox(-2.0F, 0.0F, -2.5F, 4.0F, 7.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offset(-3.5F, 0.0F, 8.2F));
        legBlUpper.addOrReplaceChild("leg_bl_lower",
                CubeListBuilder.create()
                        .texOffs(36, 70).addBox(-1.5F, 0.0F, -1.5F, 3.0F, 7.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 6.0F, 0.5F));

        PartDefinition legBrUpper = body.addOrReplaceChild("leg_br_upper",
                CubeListBuilder.create()
                        .texOffs(56, 56).addBox(-2.0F, 0.0F, -2.5F, 4.0F, 7.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offset(3.5F, 0.0F, 8.2F));
        legBrUpper.addOrReplaceChild("leg_br_lower",
                CubeListBuilder.create()
                        .texOffs(56, 70).addBox(-1.5F, 0.0F, -1.5F, 3.0F, 7.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 6.0F, 0.5F));

        // 3-segment flowing spirit ribbon tail
        PartDefinition tail1 = body.addOrReplaceChild("tail_1",
                CubeListBuilder.create()
                        .texOffs(78, 56).addBox(-1.5F, 0.0F, -1.5F, 3.0F, 7.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, -3.5F, 11.1F, 0.42F, 0.0F, 0.0F));
        PartDefinition tail2 = tail1.addOrReplaceChild("tail_2",
                CubeListBuilder.create()
                        .texOffs(92, 56).addBox(-1.5F, 0.0F, -1.5F, 3.0F, 8.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, 6.4F, 0.2F, 0.26F, 0.0F, 0.0F));
        tail2.addOrReplaceChild("tail_3",
                CubeListBuilder.create()
                        .texOffs(106, 56).addBox(-1.0F, 0.0F, -1.0F, 2.0F, 7.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, 7.4F, 0.2F, 0.22F, 0.0F, 0.0F));

        return LayerDefinition.create(mesh, 128, 128);
    }

    @Override
    public void setupAnim(ObsidianVelvetSteedRenderState state) {
        super.setupAnim(state);
        this.resetPose();

        float age = Float.isFinite(state.ageInTicks) ? state.ageInTicks : 0.0F;
        float limbPos = Float.isFinite(state.walkAnimationPos) ? state.walkAnimationPos : 0.0F;
        float limbSpeed = Float.isFinite(state.walkAnimationSpeed)
                ? Math.clamp(state.walkAnimationSpeed, 0.0F, 1.5F) : 0.0F;
        float rear = Float.isFinite(state.rearAnim) ? Math.clamp(state.rearAnim, 0.0F, 1.0F) : 0.0F;
        float headYaw = Float.isFinite(state.yRot) ? Math.clamp(state.yRot, -45.0F, 45.0F) * Mth.DEG_TO_RAD : 0.0F;
        float headPitch = Float.isFinite(state.xRot) ? Math.clamp(state.xRot, -30.0F, 30.0F) * Mth.DEG_TO_RAD : 0.0F;

        float sprintBoost = state.sprinting ? 1.28F : 1.0F;
        float strideFreq = state.sprinting ? 0.82F : 0.66F;
        float strideAmp = Math.min(0.88F, limbSpeed * 0.78F * sprintBoost);
        float phase = limbPos * strideFreq;

        // Torso dynamic gallop bounce, subtle latex-stride hover & jump rearing
        float gallopBounce = Math.abs(Mth.cos(phase)) * limbSpeed * (state.sprinting ? 1.35F : 0.75F);
        this.body.y -= gallopBounce + (rear * 2.2F) + (state.stridingLatex ? Mth.sin(age * 0.22F) * 0.35F : 0.0F);
        this.body.xRot -= (rear * 0.34F) + (Mth.sin(phase) * limbSpeed * (state.sprinting ? 0.08F : 0.03F));

        // Neck & head fluid gallop nod + rider look tracking
        this.neckBase.xRot += Mth.cos(phase) * limbSpeed * 0.14F - rear * 0.18F + Mth.sin(age * 0.07F) * 0.03F;
        this.neckBase.yRot += headYaw * 0.45F;
        this.head.yRot += headYaw * 0.55F;
        this.head.xRot += headPitch * 0.65F - Mth.cos(phase) * limbSpeed * 0.08F;

        // Alert ear flicks
        float earFlick = Mth.sin(age * 0.12F) * 0.07F;
        this.earL.zRot -= earFlick;
        this.earR.zRot += earFlick;

        // 4-beat articulated gallop limbs with realistic knee flexion
        float fl = Mth.cos(phase) * strideAmp;
        float fr = Mth.cos(phase + (state.sprinting ? 0.55F : Mth.PI)) * strideAmp;
        float bl = Mth.cos(phase + Mth.PI) * strideAmp;
        float br = Mth.cos(phase + (state.sprinting ? Mth.PI + 0.55F : 0.0F)) * strideAmp;

        this.legFlUpper.xRot += fl - rear * 0.72F;
        this.legFlLower.xRot += Math.max(0.0F, -fl * 0.85F) + rear * 0.95F;

        this.legFrUpper.xRot += fr - rear * 0.62F;
        this.legFrLower.xRot += Math.max(0.0F, -fr * 0.85F) + rear * 0.88F;

        this.legBlUpper.xRot += bl + rear * 0.25F;
        this.legBlLower.xRot += Math.max(0.0F, bl * 0.70F);

        this.legBrUpper.xRot += br + rear * 0.25F;
        this.legBrLower.xRot += Math.max(0.0F, br * 0.70F);

        // Stirrup pendulum sway
        float stirrupSway = Mth.sin(phase) * limbSpeed * 0.22F;
        this.stirrupL.xRot += stirrupSway;
        this.stirrupR.xRot -= stirrupSway;

        // 3-segment flowing spirit tail streaming behind gallop
        float tailLift = limbSpeed * (state.sprinting ? 0.75F : 0.42F);
        float tailWave = age * (state.sprinting ? 0.26F : 0.14F);
        this.tail1.xRot += tailLift + Mth.sin(tailWave) * 0.12F;
        this.tail2.xRot += tailLift * 0.35F + Mth.sin(tailWave - 0.70F) * 0.16F;
        this.tail3.xRot += Mth.sin(tailWave - 1.40F) * 0.20F;
        this.tail1.yRot += Mth.cos(tailWave * 0.65F) * 0.10F;
        this.tail2.yRot += Mth.cos(tailWave * 0.65F - 0.60F) * 0.14F;
        this.tail3.yRot += Mth.cos(tailWave * 0.65F - 1.20F) * 0.18F;
    }
}
