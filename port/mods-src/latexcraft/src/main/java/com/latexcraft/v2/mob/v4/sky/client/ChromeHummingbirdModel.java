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
 * MC 26.4 {@link EntityModel} for {@code latexcraft:chrome_hummingbird} (64x64 non-overlapping Box
 * UV).
 *
 * <p>Features a sleek metallic-chrome avian body with glowing iridescent throat gorget, crested
 * head, long slender needle beak, rapid-beating swept chrome wings with primary pinions, twin
 * forked iridescent tail feathers, and tucked miniature perch claws.
 */
public class ChromeHummingbirdModel extends EntityModel<ChromeHummingbirdRenderState> {
    public static final ModelLayerLocation LAYER_LOCATION =
            new ModelLayerLocation(Identifier.fromNamespaceAndPath("latexcraft", "chrome_hummingbird"), "main");

    private final ModelPart body;
    private final ModelPart head;
    private final ModelPart beak;
    private final ModelPart wingRight;
    private final ModelPart wingLeft;
    private final ModelPart tailRight;
    private final ModelPart tailLeft;
    private final ModelPart feet;

    public ChromeHummingbirdModel(ModelPart root) {
        super(root);
        this.body = root.getChild("body");
        this.head = this.body.getChild("head");
        this.beak = this.head.getChild("beak");
        this.wingRight = this.body.getChild("wing_right");
        this.wingLeft = this.body.getChild("wing_left");
        this.tailRight = this.body.getChild("tail_right");
        this.tailLeft = this.body.getChild("tail_left");
        this.feet = this.body.getChild("feet");
    }

    public static LayerDefinition createBodyLayer() {
        MeshDefinition mesh = new MeshDefinition();
        PartDefinition root = mesh.getRoot();

        // Sleek metallic teardrop torso + iridescent throat gorget (strictly non-coplanar)
        PartDefinition body = root.addOrReplaceChild(
                "body",
                CubeListBuilder.create()
                        .texOffs(0, 0).addBox(-1.5F, -1.5F, -2.5F, 3.0F, 3.0F, 5.0F, CubeDeformation.NONE)
                        .texOffs(16, 0).addBox(-1.0F, 0.0F, -3.5F, 2.0F, 1.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 19.5F, 0.0F));

        // Petite crested avian head + long needle beak
        PartDefinition head = body.addOrReplaceChild(
                "head",
                CubeListBuilder.create()
                        .texOffs(22, 0).addBox(-1.5F, -2.0F, -2.5F, 3.0F, 3.0F, 3.0F, CubeDeformation.NONE)
                        .texOffs(34, 0).addBox(-0.5F, -3.0F, -1.5F, 1.0F, 1.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -1.0F, -2.5F));

        head.addOrReplaceChild(
                "beak",
                CubeListBuilder.create()
                        .texOffs(42, 0).addBox(-0.5F, -0.5F, -5.0F, 1.0F, 1.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -0.5F, -2.5F));

        // Rapid-beating narrow swept chrome wings + primary pinion tips
        body.addOrReplaceChild(
                "wing_right",
                CubeListBuilder.create()
                        .texOffs(0, 8).addBox(-7.0F, -0.5F, -1.5F, 7.0F, 1.0F, 3.0F, CubeDeformation.NONE)
                        .texOffs(20, 8).addBox(-9.0F, -0.5F, -0.5F, 2.0F, 1.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offset(-1.5F, -0.75F, -0.5F));

        body.addOrReplaceChild(
                "wing_left",
                CubeListBuilder.create()
                        .texOffs(0, 12).addBox(0.0F, -0.5F, -1.5F, 7.0F, 1.0F, 3.0F, CubeDeformation.NONE)
                        .texOffs(20, 12).addBox(7.0F, -0.5F, -0.5F, 2.0F, 1.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offset(1.5F, -0.75F, -0.5F));

        // Twin forked iridescent tail feathers
        body.addOrReplaceChild(
                "tail_right",
                CubeListBuilder.create()
                        .texOffs(0, 16).addBox(-0.5F, -0.5F, 0.0F, 1.0F, 1.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-0.6F, 0.0F, 2.5F, -0.10F, -0.22F, 0.0F));

        body.addOrReplaceChild(
                "tail_left",
                CubeListBuilder.create()
                        .texOffs(12, 16).addBox(-0.5F, -0.5F, 0.0F, 1.0F, 1.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.6F, 0.0F, 2.5F, -0.10F, 0.22F, 0.0F));

        // Tucked miniature metallic perch claws
        body.addOrReplaceChild(
                "feet",
                CubeListBuilder.create()
                        .texOffs(28, 8).addBox(-1.0F, 0.0F, -0.5F, 1.0F, 1.0F, 1.0F, CubeDeformation.NONE)
                        .texOffs(32, 8).addBox(0.25F, 0.0F, -0.5F, 1.0F, 1.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 1.5F, 0.5F));

        return LayerDefinition.create(mesh, 64, 64);
    }

    public List<ModelPart> articulatedParts() {
        return List.of(
                this.body,
                this.head,
                this.beak,
                this.wingRight,
                this.wingLeft,
                this.tailRight,
                this.tailLeft,
                this.feet
        );
    }

    @Override
    public void setupAnim(ChromeHummingbirdRenderState state) {
        super.setupAnim(state);
        this.resetPose();

        float age = Float.isFinite(state.ageInTicks) ? state.ageInTicks : 0.0F;
        float dart = Float.isFinite(state.dartSpeed) ? Math.clamp(state.dartSpeed, 0.0F, 2.0F) : 0.0F;
        float deathFactor = Float.isFinite(state.deathTime) && state.deathTime > 0.0F
                ? Math.clamp(state.deathTime / 18.0F, 0.0F, 1.0F)
                : 0.0F;
        float alive = 1.0F - deathFactor;

        // Rapid hummingbird figure-8 wingbeat blur
        float beatFreq = state.hovering ? 1.48F : (1.10F + dart * 0.22F);
        float phase = age * beatFreq;
        float wingZ = Mth.sin(phase) * 0.92F * alive;
        float wingY = Mth.cos(phase) * 0.36F * alive;

        // Upright hovering posture vs streamlined darting posture
        float bodyTilt = state.hovering ? -0.44F : (-0.12F + dart * 0.08F);
        this.body.y += Mth.sin(age * 0.32F) * 0.48F * alive;
        this.body.xRot = bodyTilt * alive;

        this.wingRight.zRot = wingZ;
        this.wingLeft.zRot = -wingZ;
        this.wingRight.yRot = wingY;
        this.wingLeft.yRot = -wingY;

        // Compensating upright head + gentle nectar-sipping dip
        float headYaw = Float.isFinite(state.yRot) ? Math.clamp(state.yRot, -35.0F, 35.0F) * Mth.DEG_TO_RAD * 0.55F : 0.0F;
        float sipDip = state.sipping ? (0.28F + Mth.sin(age * 0.55F) * 0.16F) : 0.0F;
        this.head.xRot = (-bodyTilt * 0.72F + sipDip) * alive;
        this.head.yRot = headYaw * alive;

        // Stabilizing forked tail fan
        float tailPitch = (state.hovering ? -0.34F : -0.08F) + Mth.sin(age * 0.28F) * 0.08F;
        float tailFan = state.hovering ? 0.32F : 0.18F;
        this.tailRight.xRot = tailPitch * alive;
        this.tailLeft.xRot = tailPitch * alive;
        this.tailRight.yRot = -tailFan * alive;
        this.tailLeft.yRot = tailFan * alive;

        if (deathFactor > 0.001F) {
            float ease = deathFactor * deathFactor * (3.0F - 2.0F * deathFactor);
            this.body.y += 3.2F * ease;
            this.body.xRot += 0.52F * ease;
            this.wingRight.zRot -= 0.75F * ease;
            this.wingLeft.zRot += 0.75F * ease;
        }
    }
}
