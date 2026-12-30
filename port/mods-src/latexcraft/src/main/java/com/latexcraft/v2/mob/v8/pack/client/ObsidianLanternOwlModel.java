package com.latexcraft.v2.mob.v8.pack.client;

import com.latexcraft.v2.mob.v8.pack.ObsidianLanternOwlEntity;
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
 * Articulated MC 26.4 winged model for {@code latexcraft:obsidian_lantern_owl} (64x64 zero-overlap
 * Box-UV, 13 cubes, glowing chest lantern plumage, 2-segment wingspan, tufted swiveling owl head,
 * zero per-frame allocations).
 */
public final class ObsidianLanternOwlModel extends EntityModel<ObsidianLanternOwlRenderState> {

    public static final ModelLayerLocation LAYER_LOCATION = new ModelLayerLocation(
            Identifier.fromNamespaceAndPath("latexcraft", ObsidianLanternOwlEntity.ENTITY_ID), "main");

    public static final Identifier TEXTURE_LOCATION = Identifier.fromNamespaceAndPath(
            "latexcraft", "textures/entity/v8/" + ObsidianLanternOwlEntity.ENTITY_ID + ".png");

    public static final Identifier EMISSIVE_TEXTURE_LOCATION = Identifier.fromNamespaceAndPath(
            "latexcraft", "textures/entity/v8/" + ObsidianLanternOwlEntity.ENTITY_ID + "_emissive.png");

    private final ModelPart body;
    private final ModelPart head;
    private final ModelPart wingLeftInner;
    private final ModelPart wingLeftOuter;
    private final ModelPart wingRightInner;
    private final ModelPart wingRightOuter;
    private final ModelPart tailFan;

    public ObsidianLanternOwlModel(ModelPart root) {
        super(root);
        this.body = root.getChild("body");
        this.head = this.body.getChild("head");
        this.wingLeftInner = this.body.getChild("wing_left_inner");
        this.wingLeftOuter = this.wingLeftInner.getChild("wing_left_outer");
        this.wingRightInner = this.body.getChild("wing_right_inner");
        this.wingRightOuter = this.wingRightInner.getChild("wing_right_outer");
        this.tailFan = this.body.getChild("tail_fan");
    }

    public static LayerDefinition createBodyLayer() {
        MeshDefinition mesh = new MeshDefinition();
        PartDefinition root = mesh.getRoot();

        PartDefinition body = root.addOrReplaceChild(
                "body",
                CubeListBuilder.create()
                        .texOffs(0, 0).addBox(-3.5F, -4.0F, -3.0F, 7.0F, 8.0F, 6.0F, CubeDeformation.NONE)
                        .texOffs(50, 0).addBox(-2.5F, -2.0F, -4.2F, 5.0F, 4.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 15.0F, 0.0F));

        PartDefinition head = body.addOrReplaceChild(
                "head",
                CubeListBuilder.create()
                        .texOffs(26, 0).addBox(-3.0F, -5.0F, -3.0F, 6.0F, 5.0F, 6.0F, CubeDeformation.NONE)
                        .texOffs(0, 14).addBox(-1.0F, -2.2F, -4.6F, 2.0F, 2.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -4.0F, -0.5F));

        head.addOrReplaceChild(
                "tuft_left",
                CubeListBuilder.create()
                        .texOffs(58, 6).addBox(-1.0F, -3.0F, -0.5F, 2.0F, 3.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(2.4F, -4.8F, -1.2F, 0.0F, 0.0F, 0.28F));

        head.addOrReplaceChild(
                "tuft_right",
                CubeListBuilder.create()
                        .texOffs(8, 14).addBox(-1.0F, -3.0F, -0.5F, 2.0F, 3.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-2.4F, -4.8F, -1.2F, 0.0F, 0.0F, -0.28F));

        PartDefinition wingLIn = body.addOrReplaceChild(
                "wing_left_inner",
                CubeListBuilder.create()
                        .texOffs(26, 11).addBox(0.0F, -0.5F, -3.0F, 8.0F, 1.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offset(3.5F, -1.8F, 0.0F));

        wingLIn.addOrReplaceChild(
                "wing_left_outer",
                CubeListBuilder.create()
                        .texOffs(28, 18).addBox(0.0F, -0.5F, -2.5F, 7.0F, 1.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offset(7.8F, 0.0F, 0.2F));

        PartDefinition wingRIn = body.addOrReplaceChild(
                "wing_right_inner",
                CubeListBuilder.create()
                        .texOffs(0, 18).addBox(-8.0F, -0.5F, -3.0F, 8.0F, 1.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offset(-3.5F, -1.8F, 0.0F));

        wingRIn.addOrReplaceChild(
                "wing_right_outer",
                CubeListBuilder.create()
                        .texOffs(28, 24).addBox(-7.0F, -0.5F, -2.5F, 7.0F, 1.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offset(-7.8F, 0.0F, 0.2F));

        body.addOrReplaceChild(
                "tail_fan",
                CubeListBuilder.create()
                        .texOffs(0, 25).addBox(-3.0F, -0.5F, 0.0F, 6.0F, 1.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, 3.0F, 2.8F, -0.25F, 0.0F, 0.0F));

        body.addOrReplaceChild(
                "talon_left",
                CubeListBuilder.create()
                        .texOffs(50, 6).addBox(-1.0F, 0.0F, -1.0F, 2.0F, 3.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offset(1.6F, 4.0F, 0.2F));

        body.addOrReplaceChild(
                "talon_right",
                CubeListBuilder.create()
                        .texOffs(54, 11).addBox(-1.0F, 0.0F, -1.0F, 2.0F, 3.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offset(-1.6F, 4.0F, 0.2F));

        return LayerDefinition.create(mesh, 64, 64);
    }

    @Override
    public void setupAnim(ObsidianLanternOwlRenderState state) {
        super.setupAnim(state);
        this.resetPose();

        float age = Float.isFinite(state.ageInTicks) ? state.ageInTicks : 0.0F;
        float bank = Float.isFinite(state.bankRoll) ? Math.clamp(state.bankRoll, -0.6F, 0.6F) : 0.0F;
        float deathFactor = (Float.isFinite(state.deathTime) && state.deathTime > 0.0F)
                ? Math.clamp(state.deathTime / 20.0F, 0.0F, 1.0F) : 0.0F;
        float alive = 1.0F - deathFactor;

        this.body.y += Mth.sin(age * 0.22F) * 0.95F * alive;
        this.body.xRot = (state.gliding ? 0.35F : 0.18F) * alive;
        this.body.zRot = bank * alive;

        // Swiveling owl head (wide natural owl neck rotation!)
        float headYaw = Float.isFinite(state.yRot) ? Math.clamp(state.yRot, -75.0F, 75.0F) * Mth.DEG_TO_RAD : 0.0F;
        float headPitch = Float.isFinite(state.xRot) ? Math.clamp(state.xRot, -35.0F, 35.0F) * Mth.DEG_TO_RAD : 0.0F;
        this.head.yRot = headYaw * alive;
        this.head.xRot = (headPitch - this.body.xRot * 0.55F) * alive;

        float flap = state.gliding
                ? Mth.sin(age * 0.14F) * 0.12F
                : Mth.sin(age * 0.42F) * 0.68F;
        float outerLag = state.gliding
                ? Mth.sin(age * 0.14F - 0.6F) * 0.10F
                : Mth.sin(age * 0.42F - 0.85F) * 0.52F;

        this.wingLeftInner.zRot = flap * alive;
        this.wingLeftOuter.zRot = outerLag * alive;
        this.wingRightInner.zRot = -flap * alive;
        this.wingRightOuter.zRot = -outerLag * alive;

        this.tailFan.xRot += Mth.sin(age * 0.22F) * 0.16F * alive;
    }

    public ModelPart getWingLeftInner() {
        return this.wingLeftInner;
    }

    public ModelPart getWingLeftOuter() {
        return this.wingLeftOuter;
    }
}
