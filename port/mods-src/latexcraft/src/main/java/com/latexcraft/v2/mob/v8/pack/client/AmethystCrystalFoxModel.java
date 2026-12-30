package com.latexcraft.v2.mob.v8.pack.client;

import com.latexcraft.v2.mob.v8.pack.AmethystCrystalFoxEntity;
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
 * Articulated MC 26.4 model for {@code latexcraft:amethyst_crystal_fox} (64x64 zero-overlap
 * Box-UV, 14 cubes, grounded {@code Y=24.0}, 3-segment glowing amethyst brush tail, twitching ears,
 * zero per-frame allocations).
 */
public final class AmethystCrystalFoxModel extends EntityModel<AmethystCrystalFoxRenderState> {

    public static final ModelLayerLocation LAYER_LOCATION = new ModelLayerLocation(
            Identifier.fromNamespaceAndPath("latexcraft", AmethystCrystalFoxEntity.ENTITY_ID), "main");

    public static final Identifier TEXTURE_LOCATION = Identifier.fromNamespaceAndPath(
            "latexcraft", "textures/entity/v8/" + AmethystCrystalFoxEntity.ENTITY_ID + ".png");

    public static final Identifier EMISSIVE_TEXTURE_LOCATION = Identifier.fromNamespaceAndPath(
            "latexcraft", "textures/entity/v8/" + AmethystCrystalFoxEntity.ENTITY_ID + "_emissive.png");

    private final ModelPart body;
    private final ModelPart head;
    private final ModelPart earLeft;
    private final ModelPart earRight;
    private final ModelPart legFL;
    private final ModelPart legFR;
    private final ModelPart legBL;
    private final ModelPart legBR;
    private final ModelPart tailBase;
    private final ModelPart tailMid;
    private final ModelPart tailTip;

    public AmethystCrystalFoxModel(ModelPart root) {
        super(root);
        this.body = root.getChild("body");
        this.head = this.body.getChild("head");
        this.earLeft = this.head.getChild("ear_left");
        this.earRight = this.head.getChild("ear_right");
        this.legFL = this.body.getChild("leg_fl");
        this.legFR = this.body.getChild("leg_fr");
        this.legBL = this.body.getChild("leg_bl");
        this.legBR = this.body.getChild("leg_br");
        this.tailBase = this.body.getChild("tail_base");
        this.tailMid = this.tailBase.getChild("tail_mid");
        this.tailTip = this.tailMid.getChild("tail_tip");
    }

    public static LayerDefinition createBodyLayer() {
        MeshDefinition mesh = new MeshDefinition();
        PartDefinition root = mesh.getRoot();

        // Body at Y=16.5 -> legs start at Y=+2.5, height 5.0 -> paws flush at Y=24.0
        PartDefinition body = root.addOrReplaceChild(
                "body",
                CubeListBuilder.create()
                        .texOffs(0, 0).addBox(-3.0F, -2.5F, -5.0F, 6.0F, 5.0F, 10.0F, CubeDeformation.NONE)
                        .texOffs(18, 20).addBox(-3.5F, -2.0F, -5.8F, 7.0F, 4.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 16.5F, 0.0F));

        PartDefinition head = body.addOrReplaceChild(
                "head",
                CubeListBuilder.create()
                        .texOffs(32, 0).addBox(-3.0F, -3.5F, -5.5F, 6.0F, 5.0F, 6.0F, CubeDeformation.NONE)
                        .texOffs(18, 15).addBox(-1.5F, -1.0F, -8.3F, 3.0F, 2.0F, 3.0F, CubeDeformation.NONE)
                        .texOffs(56, 7).addBox(-1.0F, -5.2F, -3.5F, 2.0F, 2.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -1.5F, -5.2F));

        head.addOrReplaceChild(
                "ear_left",
                CubeListBuilder.create()
                        .texOffs(58, 18).addBox(-1.0F, -3.0F, -0.5F, 2.0F, 3.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(2.0F, -3.2F, -2.0F, 0.08F, 0.0F, 0.16F));

        head.addOrReplaceChild(
                "ear_right",
                CubeListBuilder.create()
                        .texOffs(58, 22).addBox(-1.0F, -3.0F, -0.5F, 2.0F, 3.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-2.0F, -3.2F, -2.0F, 0.08F, 0.0F, -0.16F));

        body.addOrReplaceChild(
                "leg_fl",
                CubeListBuilder.create()
                        .texOffs(38, 20).addBox(-1.0F, 0.0F, -1.0F, 2.0F, 5.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offset(1.8F, 2.5F, -3.2F));

        body.addOrReplaceChild(
                "leg_fr",
                CubeListBuilder.create()
                        .texOffs(0, 24).addBox(-1.0F, 0.0F, -1.0F, 2.0F, 5.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offset(-1.8F, 2.5F, -3.2F));

        body.addOrReplaceChild(
                "leg_bl",
                CubeListBuilder.create()
                        .texOffs(56, 0).addBox(-1.0F, 0.0F, -1.0F, 2.0F, 5.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offset(1.8F, 2.5F, 3.4F));

        body.addOrReplaceChild(
                "leg_br",
                CubeListBuilder.create()
                        .texOffs(50, 18).addBox(-1.0F, 0.0F, -1.0F, 2.0F, 5.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offset(-1.8F, 2.5F, 3.4F));

        // 3-segment fluffy glowing amethyst crystal brush tail
        PartDefinition tailBase = body.addOrReplaceChild(
                "tail_base",
                CubeListBuilder.create()
                        .texOffs(32, 11).addBox(-2.0F, -2.0F, 0.0F, 4.0F, 4.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, -0.5F, 4.8F, 0.25F, 0.0F, 0.0F));

        PartDefinition tailMid = tailBase.addOrReplaceChild(
                "tail_mid",
                CubeListBuilder.create()
                        .texOffs(0, 15).addBox(-2.0F, -2.0F, 0.0F, 4.0F, 4.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, 0.0F, 4.6F, 0.18F, 0.0F, 0.0F));

        tailMid.addOrReplaceChild(
                "tail_tip",
                CubeListBuilder.create()
                        .texOffs(50, 11).addBox(-1.5F, -1.5F, 0.0F, 3.0F, 3.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, 0.0F, 4.6F, 0.15F, 0.0F, 0.0F));

        return LayerDefinition.create(mesh, 64, 64);
    }

    @Override
    public void setupAnim(AmethystCrystalFoxRenderState state) {
        super.setupAnim(state);
        this.resetPose();

        float age = Float.isFinite(state.ageInTicks) ? state.ageInTicks : 0.0F;
        float walkPos = Float.isFinite(state.walkAnimationPos) ? state.walkAnimationPos : 0.0F;
        float walkSpeed = Float.isFinite(state.walkAnimationSpeed)
                ? Math.clamp(state.walkAnimationSpeed, 0.0F, 1.5F) : 0.0F;
        float pounce = Float.isFinite(state.pounceProgress) ? Math.clamp(state.pounceProgress, 0.0F, 1.0F) : 0.0F;
        float deathFactor = (Float.isFinite(state.deathTime) && state.deathTime > 0.0F)
                ? Math.clamp(state.deathTime / 20.0F, 0.0F, 1.0F) : 0.0F;
        float alive = 1.0F - deathFactor;

        float pounceArc = Mth.sin(pounce * Mth.PI) * alive;
        float bound = Mth.cos(walkPos * 0.72F) * 0.85F * walkSpeed * alive;

        this.body.y += (-pounceArc * 2.2F + Math.abs(Mth.sin(walkPos * 0.72F)) * -0.55F * walkSpeed) * alive;
        this.body.xRot = (-pounceArc * 0.30F) * alive;

        float headYaw = Float.isFinite(state.yRot) ? Math.clamp(state.yRot, -55.0F, 55.0F) * Mth.DEG_TO_RAD : 0.0F;
        float headPitch = Float.isFinite(state.xRot) ? Math.clamp(state.xRot, -35.0F, 35.0F) * Mth.DEG_TO_RAD : 0.0F;
        this.head.yRot = headYaw * alive;
        this.head.xRot = (headPitch + pounceArc * 0.18F) * alive;
        this.head.zRot = (state.curious ? 0.24F : Mth.sin(age * 0.07F) * 0.05F) * alive;

        float earTwitch = Mth.sin(age * 0.24F) * 0.12F * alive;
        this.earLeft.zRot += earTwitch + (state.curious ? 0.12F * alive : 0.0F);
        this.earRight.zRot -= earTwitch + (state.curious ? 0.12F * alive : 0.0F);

        this.legFL.xRot = bound - pounceArc * 0.65F;
        this.legFR.xRot = -bound - pounceArc * 0.65F;
        this.legBL.xRot = -bound + pounceArc * 0.55F;
        this.legBR.xRot = bound + pounceArc * 0.55F;

        // Happy amethyst crystal brush tail wag
        float wagFreq = state.curious ? 0.38F : 0.18F;
        float wagAmp = (state.curious ? 0.32F : 0.18F + walkSpeed * 0.12F) * alive;
        this.tailBase.yRot = Mth.sin(age * wagFreq) * wagAmp;
        this.tailBase.xRot += (Mth.cos(age * 0.14F) * 0.08F + pounceArc * 0.28F) * alive;
        this.tailMid.yRot = Mth.sin(age * wagFreq - 0.75F) * wagAmp * 1.25F;
        this.tailTip.yRot = Mth.sin(age * wagFreq - 1.50F) * wagAmp * 1.45F;
    }

    public ModelPart getTailTip() {
        return this.tailTip;
    }

    public ModelPart getHead() {
        return this.head;
    }
}
