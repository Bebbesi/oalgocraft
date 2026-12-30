package com.latexcraft.v2.mob.v4.aquatic.client;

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
 * MC 26.4 graceful 3-segment articulated koi model for {@code latexcraft:luminous_koi_swimmer}
 * (64x64 non-overlapping Box UV, zero Z-fighting, zero per-frame allocations).
 */
public class LuminousKoiSwimmerModel extends EntityModel<LuminousKoiSwimmerRenderState> {

    public static final ModelLayerLocation LAYER_LOCATION =
            new ModelLayerLocation(Identifier.fromNamespaceAndPath("latexcraft", "luminous_koi_swimmer"), "main");
    public static final Identifier TEXTURE_LOCATION =
            Identifier.fromNamespaceAndPath("latexcraft", "textures/entity/v4/luminous_koi_swimmer.png");
    public static final Identifier EMISSIVE_TEXTURE_LOCATION =
            Identifier.fromNamespaceAndPath("latexcraft", "textures/entity/v4/luminous_koi_swimmer_emissive.png");

    private final ModelPart body;
    private final ModelPart barbelLeft;
    private final ModelPart barbelRight;
    private final ModelPart pectoralLeft;
    private final ModelPart pectoralRight;
    private final ModelPart midTail;
    private final ModelPart pelvicLeft;
    private final ModelPart pelvicRight;
    private final ModelPart tailPeduncle;
    private final ModelPart caudalFin;

    public LuminousKoiSwimmerModel(ModelPart root) {
        super(root);
        this.body = root.getChild("body");
        this.barbelLeft = this.body.getChild("barbel_left");
        this.barbelRight = this.body.getChild("barbel_right");
        this.pectoralLeft = this.body.getChild("pectoral_left");
        this.pectoralRight = this.body.getChild("pectoral_right");
        this.midTail = this.body.getChild("mid_tail");
        this.pelvicLeft = this.midTail.getChild("pelvic_left");
        this.pelvicRight = this.midTail.getChild("pelvic_right");
        this.tailPeduncle = this.midTail.getChild("tail_peduncle");
        this.caudalFin = this.tailPeduncle.getChild("caudal_fin");
    }

    public static LayerDefinition createBodyLayer() {
        MeshDefinition mesh = new MeshDefinition();
        PartDefinition root = mesh.getRoot();

        // Segment 1: Pearlescent head + main koi torso + flowing dorsal ribbon (0 coplanar overlaps)
        PartDefinition body = root.addOrReplaceChild(
                "body",
                CubeListBuilder.create()
                        .texOffs(0, 0).addBox(-2.0F, -2.0F, -4.0F, 4.0F, 4.0F, 4.0F, CubeDeformation.NONE)
                        .texOffs(0, 8).addBox(-2.5F, -2.5F, 0.0F, 5.0F, 5.0F, 6.0F, CubeDeformation.NONE)
                        .texOffs(22, 8).addBox(-0.5F, -5.5F, 0.0F, 1.0F, 3.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 20.5F, -2.0F));

        body.addOrReplaceChild(
                "barbel_left",
                CubeListBuilder.create()
                        .texOffs(16, 0).addBox(-0.5F, -0.5F, -3.0F, 1.0F, 1.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(1.6F, 1.2F, -3.5F, 0.25F, -0.35F, 0.0F));

        body.addOrReplaceChild(
                "barbel_right",
                CubeListBuilder.create()
                        .texOffs(16, 0).addBox(-0.5F, -0.5F, -3.0F, 1.0F, 1.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-1.6F, 1.2F, -3.5F, 0.25F, 0.35F, 0.0F));

        body.addOrReplaceChild(
                "pectoral_left",
                CubeListBuilder.create()
                        .texOffs(24, 0).addBox(0.0F, -0.5F, 0.0F, 4.0F, 1.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(2.5F, 1.2F, 0.5F, 0.0F, -0.22F, 0.30F));

        body.addOrReplaceChild(
                "pectoral_right",
                CubeListBuilder.create()
                        .texOffs(24, 0).addBox(-4.0F, -0.5F, 0.0F, 4.0F, 1.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-2.5F, 1.2F, 0.5F, 0.0F, 0.22F, -0.30F));

        // Segment 2: Articulated mid-tail + delicate pelvic fins
        PartDefinition midTail = body.addOrReplaceChild(
                "mid_tail",
                CubeListBuilder.create()
                        .texOffs(0, 19).addBox(-2.0F, -2.0F, 0.0F, 4.0F, 4.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.0F, 6.0F));

        midTail.addOrReplaceChild(
                "pelvic_left",
                CubeListBuilder.create()
                        .texOffs(18, 19).addBox(0.0F, -0.5F, 0.0F, 2.0F, 1.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(2.0F, 1.5F, 1.2F, 0.0F, -0.20F, 0.42F));

        midTail.addOrReplaceChild(
                "pelvic_right",
                CubeListBuilder.create()
                        .texOffs(18, 19).addBox(-2.0F, -0.5F, 0.0F, 2.0F, 1.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-2.0F, 1.5F, 1.2F, 0.0F, 0.20F, -0.42F));

        // Segment 3: Tapered tail peduncle + forked silk caudal veil fin
        PartDefinition tailPeduncle = midTail.addOrReplaceChild(
                "tail_peduncle",
                CubeListBuilder.create()
                        .texOffs(0, 28).addBox(-1.0F, -1.5F, 0.0F, 2.0F, 3.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.0F, 5.0F));

        PartDefinition caudalFin = tailPeduncle.addOrReplaceChild(
                "caudal_fin",
                CubeListBuilder.create(),
                PartPose.offset(0.0F, 0.0F, 4.0F));

        caudalFin.addOrReplaceChild(
                "caudal_upper",
                CubeListBuilder.create()
                        .texOffs(12, 28).addBox(-0.5F, -3.2F, 0.0F, 1.0F, 3.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, -0.2F, 0.0F, 0.24F, 0.0F, 0.0F));

        caudalFin.addOrReplaceChild(
                "caudal_lower",
                CubeListBuilder.create()
                        .texOffs(24, 28).addBox(-0.5F, 0.2F, 0.0F, 1.0F, 3.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, 0.2F, 0.0F, -0.24F, 0.0F, 0.0F));

        return LayerDefinition.create(mesh, 64, 64);
    }

    @Override
    public void setupAnim(LuminousKoiSwimmerRenderState state) {
        super.setupAnim(state);
        this.resetPose();

        float age = Float.isFinite(state.ageInTicks) ? state.ageInTicks : 0.0F;
        float speed = Float.isFinite(state.swimSpeed) ? Math.clamp(state.swimSpeed, 0.0F, 2.0F) : 0.0F;
        float pitch = Float.isFinite(state.verticalPitch) ? Math.clamp(state.verticalPitch, -0.55F, 0.55F) : 0.0F;
        float bank = Float.isFinite(state.bankRoll) ? Math.clamp(state.bankRoll, -0.55F, 0.55F) : 0.0F;
        float deathFactor = state.deathTime > 0.0F ? Math.clamp(state.deathTime / 18.0F, 0.0F, 1.0F) : 0.0F;
        float alive = 1.0F - deathFactor;

        boolean inLiquid = state.inLiquid;
        float waveRate = inLiquid ? (0.28F + speed * 0.22F) : 0.72F;
        float phase = age * waveRate;
        float amp = (inLiquid ? (0.16F + speed * 0.14F) : 0.42F) * alive;

        // 3-segment travelling-wave S-curve propulsion
        this.body.y += Mth.sin(age * 0.14F) * 0.32F * alive;
        this.body.xRot += pitch * alive;
        this.body.yRot += Mth.sin(phase) * amp * 0.38F;
        this.body.zRot += (inLiquid ? bank : (Mth.HALF_PI * 0.85F + Mth.sin(phase) * 0.22F)) * alive;

        this.midTail.yRot += Mth.sin(phase - 0.85F) * amp * 0.95F;
        this.tailPeduncle.yRot += Mth.sin(phase - 1.70F) * amp * 1.25F;
        this.caudalFin.yRot += Mth.sin(phase - 2.45F) * amp * 1.45F;

        // Flowing pectoral/pelvic feathering & whisker drift
        float finFlutter = Mth.sin(age * 0.26F) * 0.20F * alive;
        this.pectoralLeft.zRot += finFlutter;
        this.pectoralRight.zRot -= finFlutter;
        this.pectoralLeft.yRot += Mth.cos(age * 0.22F) * 0.12F * alive;
        this.pectoralRight.yRot -= Mth.cos(age * 0.22F) * 0.12F * alive;
        this.pelvicLeft.zRot += finFlutter * 0.7F;
        this.pelvicRight.zRot -= finFlutter * 0.7F;

        float whiskerSway = Mth.sin(age * 0.20F) * 0.14F * alive;
        this.barbelLeft.yRot += whiskerSway;
        this.barbelRight.yRot -= whiskerSway;

        if (deathFactor > 0.001F) {
            this.body.zRot += Mth.PI * deathFactor;
        }
    }
}
