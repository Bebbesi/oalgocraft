package com.latexcraft.v2.mob.v4.sky.client;

import java.util.List;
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
 * MC 26.4 {@link EntityModel} for {@code latexcraft:velvet_glow_moth} (64x64 non-overlapping Box UV).
 *
 * <p>Features a plush velvety thorax and segmented abdomen, head with twin delicate articulated
 * plumed antennae, and symmetric articulated 2-pair wings ({@code forewing} + scalloped trailing
 * {@code hindwing}) animated with aerodynamic phase lag.
 */
public class VelvetGlowMothModel extends EntityModel<VelvetGlowMothRenderState> {
    public static final ModelLayerLocation LAYER_LOCATION =
            new ModelLayerLocation(Identifier.fromNamespaceAndPath("latexcraft", "velvet_glow_moth"), "main");

    private final ModelPart body;
    private final ModelPart head;
    private final ModelPart antennaRight;
    private final ModelPart antennaLeft;
    private final ModelPart forewingRight;
    private final ModelPart forewingLeft;
    private final ModelPart hindwingRight;
    private final ModelPart hindwingLeft;

    public VelvetGlowMothModel(ModelPart root) {
        super(root);
        this.body = root.getChild("body");
        this.head = this.body.getChild("head");
        this.antennaRight = this.head.getChild("antenna_right");
        this.antennaLeft = this.head.getChild("antenna_left");
        this.forewingRight = this.body.getChild("forewing_right");
        this.forewingLeft = this.body.getChild("forewing_left");
        this.hindwingRight = this.body.getChild("hindwing_right");
        this.hindwingLeft = this.body.getChild("hindwing_left");
    }

    public static LayerDefinition createBodyLayer() {
        MeshDefinition mesh = new MeshDefinition();
        PartDefinition root = mesh.getRoot();

        // Plush thorax & tapered abdomen (strictly non-coplanar abutting at Z=2.0)
        PartDefinition body = root.addOrReplaceChild(
                "body",
                CubeListBuilder.create()
                        .texOffs(0, 0).addBox(-1.5F, -1.5F, -3.0F, 3.0F, 3.0F, 5.0F, CubeDeformation.NONE)
                        .texOffs(16, 0).addBox(-1.0F, -1.0F, 2.0F, 2.0F, 2.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 19.0F, 0.0F));

        // Moth head + twin articulated feathery antennae
        PartDefinition head = body.addOrReplaceChild(
                "head",
                CubeListBuilder.create()
                        .texOffs(28, 0).addBox(-1.5F, -1.25F, -2.0F, 3.0F, 2.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -0.25F, -3.0F));

        head.addOrReplaceChild(
                "antenna_right",
                CubeListBuilder.create()
                        .texOffs(38, 0).addBox(-0.5F, -0.5F, -4.0F, 1.0F, 1.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-1.0F, -1.0F, -1.5F, -0.45F, 0.28F, 0.0F));

        head.addOrReplaceChild(
                "antenna_left",
                CubeListBuilder.create()
                        .texOffs(48, 0).addBox(-0.5F, -0.5F, -4.0F, 1.0F, 1.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(1.0F, -1.0F, -1.5F, -0.45F, -0.28F, 0.0F));

        // Broad ornate forewings (pair 1)
        body.addOrReplaceChild(
                "forewing_right",
                CubeListBuilder.create()
                        .texOffs(0, 8).addBox(-9.0F, -0.5F, -3.0F, 9.0F, 1.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offset(-1.5F, -0.5F, -1.5F));

        body.addOrReplaceChild(
                "forewing_left",
                CubeListBuilder.create()
                        .texOffs(0, 15).addBox(0.0F, -0.5F, -3.0F, 9.0F, 1.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offset(1.5F, -0.5F, -1.5F));

        // Scalloped swallowtail hindwings (pair 2, cleanly offset below & behind forewings)
        body.addOrReplaceChild(
                "hindwing_right",
                CubeListBuilder.create()
                        .texOffs(0, 22).addBox(-6.0F, -0.5F, 0.0F, 6.0F, 1.0F, 5.0F, CubeDeformation.NONE)
                        .texOffs(30, 8).addBox(-4.0F, -0.5F, 5.0F, 2.0F, 1.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offset(-1.5F, 0.25F, 1.5F));

        body.addOrReplaceChild(
                "hindwing_left",
                CubeListBuilder.create()
                        .texOffs(0, 28).addBox(0.0F, -0.5F, 0.0F, 6.0F, 1.0F, 5.0F, CubeDeformation.NONE)
                        .texOffs(30, 12).addBox(2.0F, -0.5F, 5.0F, 2.0F, 1.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offset(1.5F, 0.25F, 1.5F));

        return LayerDefinition.create(mesh, 64, 64);
    }

    public List<ModelPart> articulatedParts() {
        return List.of(
                this.body,
                this.head,
                this.antennaRight,
                this.antennaLeft,
                this.forewingRight,
                this.forewingLeft,
                this.hindwingRight,
                this.hindwingLeft
        );
    }

    @Override
    public void setupAnim(VelvetGlowMothRenderState state) {
        super.setupAnim(state);
        this.resetPose();

        float age = Float.isFinite(state.ageInTicks) ? state.ageInTicks : 0.0F;
        float speed = Float.isFinite(state.flightSpeed) ? Math.clamp(state.flightSpeed, 0.0F, 1.5F) : 0.0F;
        float pitch = Float.isFinite(state.verticalPitch) ? Math.clamp(state.verticalPitch, -0.45F, 0.45F) : 0.0F;
        float deathFactor = Float.isFinite(state.deathTime) && state.deathTime > 0.0F
                ? Math.clamp(state.deathTime / 18.0F, 0.0F, 1.0F)
                : 0.0F;
        float alive = 1.0F - deathFactor;

        // Soft silk-moth flutter with aerodynamic phase lag between forewings and hindwings
        float freq = (state.orbitingLight ? 0.62F : 0.48F) + speed * 0.18F;
        float phase = age * freq;

        float foreFlap = Mth.sin(phase) * 0.72F * alive;
        float hindFlap = Mth.sin(phase - 0.55F) * 0.58F * alive;
        float foreTwist = Mth.cos(phase) * 0.14F * alive;

        this.body.y += Mth.cos(phase) * 0.85F * alive;
        this.body.xRot = (pitch - 0.08F + Mth.sin(phase - 0.4F) * 0.06F) * alive;
        this.body.zRot = Mth.sin(age * 0.12F) * 0.10F * alive;

        this.forewingRight.zRot = foreFlap;
        this.forewingLeft.zRot = -foreFlap;
        this.forewingRight.xRot = foreTwist;
        this.forewingLeft.xRot = foreTwist;

        this.hindwingRight.zRot = hindFlap;
        this.hindwingLeft.zRot = -hindFlap;
        this.hindwingRight.xRot = -foreTwist * 0.6F;
        this.hindwingLeft.xRot = -foreTwist * 0.6F;

        // Delicate fluttering plumed antennae
        float antTwitch = Mth.sin(age * 0.42F) * 0.14F * alive;
        this.antennaRight.xRot = -0.45F + antTwitch;
        this.antennaLeft.xRot = -0.45F - antTwitch;
        this.antennaRight.yRot = 0.28F + Mth.cos(age * 0.26F) * 0.10F * alive;
        this.antennaLeft.yRot = -0.28F - Mth.cos(age * 0.26F) * 0.10F * alive;

        if (deathFactor > 0.001F) {
            float ease = deathFactor * deathFactor * (3.0F - 2.0F * deathFactor);
            this.body.y += 3.5F * ease;
            this.forewingRight.zRot -= 0.78F * ease;
            this.forewingLeft.zRot += 0.78F * ease;
            this.hindwingRight.zRot -= 0.55F * ease;
            this.hindwingLeft.zRot += 0.55F * ease;
        }
    }
}
