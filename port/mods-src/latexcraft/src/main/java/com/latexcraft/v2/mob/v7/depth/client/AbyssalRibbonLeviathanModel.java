package com.latexcraft.v2.mob.v7.depth.client;

import com.latexcraft.v2.mob.v7.depth.AbyssalRibbonLeviathanEntity;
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
 * MC 26.4 articulated 7-segment oarfish-serpent {@link EntityModel} for
 * {@code latexcraft:abyssal_ribbon_leviathan} (128x128 non-overlapping Box UV, 0 per-frame allocs).
 */
public class AbyssalRibbonLeviathanModel extends EntityModel<AbyssalRibbonLeviathanRenderState> {
    public static final ModelLayerLocation LAYER_LOCATION = new ModelLayerLocation(
            Identifier.fromNamespaceAndPath("latexcraft", AbyssalRibbonLeviathanEntity.ENTITY_ID), "main");

    private final ModelPart head;
    private final ModelPart crownRight;
    private final ModelPart crownLeft;
    private final ModelPart finRight;
    private final ModelPart finLeft;
    private final ModelPart seg1;
    private final ModelPart seg2;
    private final ModelPart seg3;
    private final ModelPart seg4;
    private final ModelPart seg5;
    private final ModelPart seg6;
    private final ModelPart seg7;

    public AbyssalRibbonLeviathanModel(ModelPart root) {
        super(root);
        this.head = root.getChild("head");
        this.crownRight = this.head.getChild("crown_r");
        this.crownLeft = this.head.getChild("crown_l");
        this.seg1 = this.head.getChild("seg_1");
        this.finRight = this.seg1.getChild("fin_r");
        this.finLeft = this.seg1.getChild("fin_l");
        this.seg2 = this.seg1.getChild("seg_2");
        this.seg3 = this.seg2.getChild("seg_3");
        this.seg4 = this.seg3.getChild("seg_4");
        this.seg5 = this.seg4.getChild("seg_5");
        this.seg6 = this.seg5.getChild("seg_6");
        this.seg7 = this.seg6.getChild("seg_7");
    }

    public static LayerDefinition createBodyLayer() {
        MeshDefinition mesh = new MeshDefinition();
        PartDefinition root = mesh.getRoot();

        // Regal oarfish-serpent head & sleek lower jaw
        PartDefinition head = root.addOrReplaceChild("head",
                CubeListBuilder.create()
                        .texOffs(0, 0).addBox(-2.5F, -2.5F, -6.0F, 5.0F, 5.0F, 6.0F, CubeDeformation.NONE)
                        .texOffs(24, 0).addBox(-2.0F, 2.6F, -5.2F, 4.0F, 2.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 16.5F, -10.0F));

        // Twin royal crimson-rose sweeping oarfish crown plumes
        head.addOrReplaceChild("crown_r",
                CubeListBuilder.create()
                        .texOffs(44, 0).addBox(-0.5F, -6.0F, -1.0F, 1.0F, 6.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-1.8F, -2.6F, -2.2F, -0.58F, -0.15F, -0.22F));

        head.addOrReplaceChild("crown_l",
                CubeListBuilder.create()
                        .texOffs(52, 0).addBox(-0.5F, -6.0F, -1.0F, 1.0F, 6.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(1.8F, -2.6F, -2.2F, -0.58F, 0.15F, 0.22F));

        // 7 chained undulating serpentine ribbon segments with bioluminescent dorsal ribbon fins
        PartDefinition seg1 = head.addOrReplaceChild("seg_1",
                CubeListBuilder.create()
                        .texOffs(0, 14).addBox(-2.0F, -3.0F, 0.0F, 4.0F, 6.0F, 7.0F, CubeDeformation.NONE)
                        .texOffs(24, 14).addBox(-0.5F, -7.1F, 0.5F, 1.0F, 4.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.0F, 0.1F));

        // Twin graceful pectoral ribbon streamers
        seg1.addOrReplaceChild("fin_r",
                CubeListBuilder.create()
                        .texOffs(60, 0).addBox(-6.0F, -0.5F, -2.0F, 6.0F, 1.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-2.15F, 1.4F, 2.8F, 0.08F, 0.32F, -0.24F));

        seg1.addOrReplaceChild("fin_l",
                CubeListBuilder.create()
                        .texOffs(82, 0).addBox(0.0F, -0.5F, -2.0F, 6.0F, 1.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(2.15F, 1.4F, 2.8F, 0.08F, -0.32F, 0.24F));

        PartDefinition seg2 = seg1.addOrReplaceChild("seg_2",
                CubeListBuilder.create()
                        .texOffs(40, 14).addBox(-2.0F, -3.0F, 0.0F, 4.0F, 6.0F, 7.0F, CubeDeformation.NONE)
                        .texOffs(64, 14).addBox(-0.5F, -7.1F, 0.5F, 1.0F, 4.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.0F, 7.1F));

        PartDefinition seg3 = seg2.addOrReplaceChild("seg_3",
                CubeListBuilder.create()
                        .texOffs(80, 14).addBox(-1.5F, -2.5F, 0.0F, 3.0F, 5.0F, 7.0F, CubeDeformation.NONE)
                        .texOffs(102, 14).addBox(-0.5F, -6.6F, 0.5F, 1.0F, 4.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.0F, 7.1F));

        PartDefinition seg4 = seg3.addOrReplaceChild("seg_4",
                CubeListBuilder.create()
                        .texOffs(0, 30).addBox(-1.5F, -2.5F, 0.0F, 3.0F, 5.0F, 7.0F, CubeDeformation.NONE)
                        .texOffs(22, 30).addBox(-0.5F, -6.6F, 0.5F, 1.0F, 4.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.0F, 7.1F));

        PartDefinition seg5 = seg4.addOrReplaceChild("seg_5",
                CubeListBuilder.create()
                        .texOffs(40, 30).addBox(-1.0F, -2.0F, 0.0F, 2.0F, 4.0F, 7.0F, CubeDeformation.NONE)
                        .texOffs(60, 30).addBox(-0.5F, -5.1F, 0.5F, 1.0F, 3.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.0F, 7.1F));

        PartDefinition seg6 = seg5.addOrReplaceChild("seg_6",
                CubeListBuilder.create()
                        .texOffs(78, 30).addBox(-1.0F, -2.0F, 0.0F, 2.0F, 4.0F, 6.0F, CubeDeformation.NONE)
                        .texOffs(96, 30).addBox(-0.5F, -5.1F, 0.5F, 1.0F, 3.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.0F, 7.1F));

        seg6.addOrReplaceChild("seg_7",
                CubeListBuilder.create()
                        .texOffs(0, 46).addBox(-1.0F, -1.5F, 0.0F, 2.0F, 3.0F, 6.0F, CubeDeformation.NONE)
                        .texOffs(18, 46).addBox(-0.5F, -2.5F, 6.1F, 1.0F, 5.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.0F, 6.1F));

        return LayerDefinition.create(mesh, 128, 128);
    }

    @Override
    public void setupAnim(AbyssalRibbonLeviathanRenderState state) {
        super.setupAnim(state);
        this.resetPose();

        float age = Float.isFinite(state.ageInTicks) ? state.ageInTicks : 0.0F;
        float speed = Float.isFinite(state.swimSpeed) ? Math.clamp(state.swimSpeed, 0.0F, 2.0F) : 0.0F;
        float pitch = Float.isFinite(state.verticalPitch) ? Math.clamp(state.verticalPitch, -0.55F, 0.55F) : 0.0F;
        float flare = Float.isFinite(state.finFlare) ? Math.clamp(state.finFlare, 0.0F, 1.0F) : 0.0F;
        float surge = Float.isFinite(state.surgeProgress) ? Math.clamp(state.surgeProgress, 0.0F, 1.0F) : 0.0F;

        float waveRate = 0.24F + speed * 0.16F + flare * 0.08F;
        float amp = (state.inLiquid ? 0.22F : 0.15F) + speed * 0.08F + Mth.sin(surge * Mth.PI) * 0.12F;

        this.head.y += Mth.sin(age * 0.14F) * 0.9F;
        this.head.xRot += pitch * 0.55F;
        this.head.yRot += Mth.sin(age * waveRate) * 0.10F;

        float plume = Mth.sin(age * 0.20F) * 0.10F + flare * 0.24F;
        this.crownRight.xRot -= plume;
        this.crownLeft.xRot -= plume;

        float finBeat = Mth.sin(age * (waveRate * 1.15F)) * 0.28F;
        this.finRight.zRot += finBeat;
        this.finLeft.zRot -= finBeat;

        // Smooth sinusoidal serpentine wave cascading across all 7 segments
        this.seg1.yRot += Mth.sin(age * waveRate - 0.55F) * amp * 0.65F;
        this.seg2.yRot += Mth.sin(age * waveRate - 1.15F) * amp * 0.85F;
        this.seg3.yRot += Mth.sin(age * waveRate - 1.75F) * amp * 1.00F;
        this.seg4.yRot += Mth.sin(age * waveRate - 2.35F) * amp * 1.12F;
        this.seg5.yRot += Mth.sin(age * waveRate - 2.95F) * amp * 1.24F;
        this.seg6.yRot += Mth.sin(age * waveRate - 3.55F) * amp * 1.35F;
        this.seg7.yRot += Mth.sin(age * waveRate - 4.15F) * amp * 1.48F;
    }
}
