package com.latexcraft.v2.mob.v6.pack.client;

import com.latexcraft.v2.mob.v6.pack.AbyssalSeahorseDrakeEntity;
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
 * MC 26.4 articulated aquatic dragon-seahorse {@link EntityModel} for
 * {@code latexcraft:abyssal_seahorse_drake} (64x64 non-overlapping Box UV, 19 cubes,
 * zero Z-fighting, zero per-frame allocations).
 *
 * <p>Features an upright ribbed drake torso, fluttering twin pectoral wings, glowing dorsal fin
 * crest, S-curved neck, trumpet-snouted horned dragon head with cheek fins, and an articulated
 * 4-segment curled prehensile tail ({@code tail_1..tail_4}).
 */
public class AbyssalSeahorseDrakeModel extends EntityModel<AbyssalSeahorseDrakeRenderState> {
    public static final ModelLayerLocation LAYER_LOCATION = new ModelLayerLocation(
            Identifier.fromNamespaceAndPath("latexcraft", AbyssalSeahorseDrakeEntity.ENTITY_ID), "main");

    private final ModelPart body;
    private final ModelPart dorsalFin;
    private final ModelPart neck;
    private final ModelPart head;
    private final ModelPart hornRight;
    private final ModelPart hornLeft;
    private final ModelPart cheekFinRight;
    private final ModelPart cheekFinLeft;
    private final ModelPart wingRight;
    private final ModelPart wingLeft;
    private final ModelPart tail1;
    private final ModelPart tail2;
    private final ModelPart tail3;
    private final ModelPart tail4;

    public AbyssalSeahorseDrakeModel(ModelPart root) {
        super(root);
        this.body = root.getChild("body");
        this.dorsalFin = this.body.getChild("dorsal_fin");
        this.neck = this.body.getChild("neck");
        this.head = this.neck.getChild("head");
        this.hornRight = this.head.getChild("horn_right");
        this.hornLeft = this.head.getChild("horn_left");
        this.cheekFinRight = this.head.getChild("cheek_fin_right");
        this.cheekFinLeft = this.head.getChild("cheek_fin_left");
        this.wingRight = this.body.getChild("wing_right");
        this.wingLeft = this.body.getChild("wing_left");
        this.tail1 = this.body.getChild("tail_1");
        this.tail2 = this.tail1.getChild("tail_2");
        this.tail3 = this.tail2.getChild("tail_3");
        this.tail4 = this.tail3.getChild("tail_4");
    }

    public static LayerDefinition createBodyLayer() {
        MeshDefinition mesh = new MeshDefinition();
        PartDefinition root = mesh.getRoot();

        // Upright ribbed dragon-seahorse torso + forward armored breastplate
        PartDefinition body = root.addOrReplaceChild("body",
                CubeListBuilder.create()
                        .texOffs(0, 0).addBox(-3.0F, -5.0F, -3.0F, 6.0F, 10.0F, 6.0F, CubeDeformation.NONE)
                        .texOffs(24, 0).addBox(-2.0F, -4.0F, -4.1F, 4.0F, 8.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 12.5F, 0.0F));

        // Bioluminescent fluttering dorsal fin crest
        body.addOrReplaceChild("dorsal_fin",
                CubeListBuilder.create()
                        .texOffs(34, 0).addBox(-0.5F, -4.0F, 0.0F, 1.0F, 8.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -1.0F, 3.1F));

        // Graceful S-curved drake neck + rear spine frill
        PartDefinition neck = body.addOrReplaceChild("neck",
                CubeListBuilder.create()
                        .texOffs(44, 0).addBox(-2.0F, -5.0F, -2.0F, 4.0F, 5.0F, 4.0F, CubeDeformation.NONE)
                        .texOffs(44, 9).addBox(-0.5F, -4.5F, 2.1F, 1.0F, 4.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, -5.1F, -0.5F, 0.18F, 0.0F, 0.0F));

        // Dragon-seahorse head with elongated trumpet snout & flared rim
        PartDefinition head = neck.addOrReplaceChild("head",
                CubeListBuilder.create()
                        .texOffs(0, 16).addBox(-2.5F, -4.0F, -4.0F, 5.0F, 4.0F, 5.0F, CubeDeformation.NONE)
                        .texOffs(20, 16).addBox(-1.5F, -2.2F, -9.1F, 3.0F, 2.0F, 5.0F, CubeDeformation.NONE)
                        .texOffs(36, 16).addBox(-2.0F, -2.7F, -10.2F, 4.0F, 3.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, -5.1F, -0.4F, -0.14F, 0.0F, 0.0F));

        // Twin swept crystal-drake crown horns
        head.addOrReplaceChild("horn_right",
                CubeListBuilder.create()
                        .texOffs(50, 9).addBox(-0.5F, -4.0F, -0.5F, 1.0F, 4.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-1.8F, -4.1F, -0.6F, -0.52F, -0.18F, -0.22F));

        head.addOrReplaceChild("horn_left",
                CubeListBuilder.create()
                        .texOffs(54, 9).addBox(-0.5F, -4.0F, -0.5F, 1.0F, 4.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(1.8F, -4.1F, -0.6F, -0.52F, 0.18F, 0.22F));

        // Delicate luminescent cheek fin flares
        head.addOrReplaceChild("cheek_fin_right",
                CubeListBuilder.create()
                        .texOffs(46, 16).addBox(-3.0F, -1.5F, 0.0F, 3.0F, 3.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-2.6F, -2.0F, -1.0F, 0.0F, 0.45F, 0.0F));

        head.addOrReplaceChild("cheek_fin_left",
                CubeListBuilder.create()
                        .texOffs(54, 16).addBox(0.0F, -1.5F, 0.0F, 3.0F, 3.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(2.6F, -2.0F, -1.0F, 0.0F, -0.45F, 0.0F));

        // Twin fluttering pectoral drake-wings cleanly clear of torso sides
        body.addOrReplaceChild("wing_right",
                CubeListBuilder.create()
                        .texOffs(0, 26).addBox(-7.0F, -2.5F, -0.5F, 7.0F, 5.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-3.15F, -2.2F, 0.5F, 0.10F, 0.42F, -0.18F));

        body.addOrReplaceChild("wing_left",
                CubeListBuilder.create()
                        .texOffs(16, 26).addBox(0.0F, -2.5F, -0.5F, 7.0F, 5.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(3.15F, -2.2F, 0.5F, 0.10F, -0.42F, 0.18F));

        // Articulated 4-segment curled prehensile seahorse tail
        PartDefinition tail1 = body.addOrReplaceChild("tail_1",
                CubeListBuilder.create()
                        .texOffs(0, 34).addBox(-2.0F, 0.0F, -2.0F, 4.0F, 4.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, 5.1F, 0.6F, 0.22F, 0.0F, 0.0F));

        PartDefinition tail2 = tail1.addOrReplaceChild("tail_2",
                CubeListBuilder.create()
                        .texOffs(16, 34).addBox(-1.5F, 0.0F, -1.5F, 3.0F, 4.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, 4.1F, 0.0F, 0.42F, 0.0F, 0.0F));

        PartDefinition tail3 = tail2.addOrReplaceChild("tail_3",
                CubeListBuilder.create()
                        .texOffs(28, 34).addBox(-1.0F, 0.0F, -1.0F, 2.0F, 4.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, 4.1F, 0.0F, 0.58F, 0.0F, 0.0F));

        tail3.addOrReplaceChild("tail_4",
                CubeListBuilder.create()
                        .texOffs(36, 34).addBox(-1.0F, 0.0F, -1.0F, 2.0F, 3.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(44, 34).addBox(-0.5F, 2.2F, 1.1F, 1.0F, 2.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, 4.1F, 0.0F, 0.72F, 0.0F, 0.0F));

        return LayerDefinition.create(mesh, 64, 64);
    }

    @Override
    public void setupAnim(AbyssalSeahorseDrakeRenderState state) {
        super.setupAnim(state);
        this.resetPose();

        float age = Float.isFinite(state.ageInTicks) ? state.ageInTicks : 0.0F;
        float speed = Float.isFinite(state.swimSpeed) ? Math.clamp(state.swimSpeed, 0.0F, 2.0F) : 0.0F;
        float pitch = Float.isFinite(state.verticalPitch) ? Math.clamp(state.verticalPitch, -0.55F, 0.55F) : 0.0F;
        float flare = Float.isFinite(state.crestFlare) ? Math.clamp(state.crestFlare, 0.0F, 1.0F) : 0.0F;
        float surge = Float.isFinite(state.surgeProgress) ? Math.clamp(state.surgeProgress, 0.0F, 1.0F) : 0.0F;
        float headYaw = Float.isFinite(state.yRot) ? Math.clamp(state.yRot, -45.0F, 45.0F) * Mth.DEG_TO_RAD : 0.0F;
        float headPitch = Float.isFinite(state.xRot) ? Math.clamp(state.xRot, -35.0F, 35.0F) * Mth.DEG_TO_RAD : 0.0F;

        float liquidBoost = state.inLiquid ? 1.0F : 0.72F;
        float flutterRate = 0.34F + speed * 0.22F + flare * 0.14F;
        float surgeArc = Mth.sin(surge * Mth.PI);

        // Graceful buoyant hover + forward tidal surge lean
        this.body.y += Mth.sin(age * 0.16F) * 1.15F * liquidBoost;
        this.body.xRot += pitch * 0.45F + speed * 0.14F + surgeArc * 0.38F;
        this.body.zRot += Mth.sin(age * 0.12F) * 0.06F;

        // Fluttering dorsal crest ripple
        this.dorsalFin.yRot += Mth.sin(age * (flutterRate * 1.25F)) * (0.18F + flare * 0.20F);
        this.dorsalFin.xRot += -flare * 0.12F;

        // Expressive S-curved neck & horned drake head tracking
        this.neck.xRot += Mth.sin(age * 0.16F - 0.5F) * 0.07F - surgeArc * 0.22F;
        this.neck.yRot += headYaw * 0.35F;
        this.head.xRot += headPitch * 0.65F - pitch * 0.25F + surgeArc * 0.16F;
        this.head.yRot += headYaw * 0.65F;

        float hornPulse = Mth.sin(age * 0.20F) * 0.04F + flare * 0.12F;
        this.hornRight.xRot -= hornPulse;
        this.hornLeft.xRot -= hornPulse;

        float cheekFlutter = Mth.sin(age * (flutterRate * 0.9F)) * 0.16F + flare * 0.22F;
        this.cheekFinRight.yRot += cheekFlutter;
        this.cheekFinLeft.yRot -= cheekFlutter;

        // Twin fluttering pectoral drake-wings
        float wingBeat = Mth.sin(age * flutterRate) * (0.42F + speed * 0.18F + flare * 0.15F);
        float wingSweep = Mth.cos(age * flutterRate) * 0.22F;
        this.wingRight.zRot += wingBeat;
        this.wingRight.yRot += wingSweep + surgeArc * 0.35F;
        this.wingLeft.zRot -= wingBeat;
        this.wingLeft.yRot -= wingSweep + surgeArc * 0.35F;

        // Cascading 4-segment prehensile tail curl/uncurl wave
        float tailRelax = -speed * 0.16F - surgeArc * 0.35F;
        this.tail1.xRot += tailRelax + Mth.sin(age * 0.20F) * 0.10F;
        this.tail1.yRot += Mth.sin(age * 0.18F) * 0.10F;
        this.tail2.xRot += tailRelax * 0.85F + Mth.sin(age * 0.20F - 0.7F) * 0.14F;
        this.tail2.yRot += Mth.sin(age * 0.18F - 0.7F) * 0.14F;
        this.tail3.xRot += tailRelax * 0.75F + Mth.sin(age * 0.20F - 1.4F) * 0.18F;
        this.tail3.yRot += Mth.sin(age * 0.18F - 1.4F) * 0.18F;
        this.tail4.xRot += tailRelax * 0.65F + Mth.sin(age * 0.20F - 2.1F) * 0.22F;
        this.tail4.yRot += Mth.sin(age * 0.18F - 2.1F) * 0.22F;
    }
}
