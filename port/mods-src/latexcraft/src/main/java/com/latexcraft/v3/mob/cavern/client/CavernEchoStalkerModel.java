package com.latexcraft.v3.mob.cavern.client;

import com.latexcraft.v3.mob.cavern.CavernMobsIdsV3;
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
 * Articulated MC 26.4 EntityModel for {@code latexcraft:v3_cavern_echo_stalker} (128x128 strict
 * zero-overlap Box-UV).
 *
 * <p>Tall, lanky hunched subterranean hunter featuring 6 protruding bioluminescent rib arches,
 * glowing acoustic sternum cavity, eyeless faceted sonar-crest skull with flaring acoustic fins,
 * elongated dual-jointed sickle-claw arms, and digitigrade cave-stalker legs grounded at {@code Y=24}.
 */
public final class CavernEchoStalkerModel extends EntityModel<CavernEchoStalkerRenderState> {

    public static final ModelLayerLocation LAYER_LOCATION =
            new ModelLayerLocation(CavernMobsIdsV3.id(CavernMobsIdsV3.CAVERN_ECHO_STALKER), "main");

    public static final Identifier TEXTURE_LOCATION =
            CavernMobsIdsV3.id("textures/entity/" + CavernMobsIdsV3.CAVERN_ECHO_STALKER + ".png");

    public static final Identifier EMISSIVE_TEXTURE_LOCATION =
            CavernMobsIdsV3.id("textures/entity/" + CavernMobsIdsV3.CAVERN_ECHO_STALKER + "_emissive.png");

    private final ModelPart pelvis;
    private final ModelPart spine;
    private final ModelPart ribcage;
    private final ModelPart neck;
    private final ModelPart head;
    private final ModelPart jaw;
    private final ModelPart rightSonarFin;
    private final ModelPart leftSonarFin;
    private final ModelPart rightArm;
    private final ModelPart rightForearm;
    private final ModelPart leftArm;
    private final ModelPart leftForearm;
    private final ModelPart rightThigh;
    private final ModelPart rightShin;
    private final ModelPart leftThigh;
    private final ModelPart leftShin;

    public CavernEchoStalkerModel(ModelPart root) {
        super(root);
        this.pelvis = root.getChild("pelvis");
        this.spine = this.pelvis.getChild("spine");
        this.ribcage = this.spine.getChild("ribcage");
        this.neck = this.ribcage.getChild("neck");
        this.head = this.neck.getChild("head");
        this.jaw = this.head.getChild("jaw");
        this.rightSonarFin = this.head.getChild("right_sonar_fin");
        this.leftSonarFin = this.head.getChild("left_sonar_fin");
        this.rightArm = this.ribcage.getChild("right_arm");
        this.rightForearm = this.rightArm.getChild("right_forearm");
        this.leftArm = this.ribcage.getChild("left_arm");
        this.leftForearm = this.leftArm.getChild("left_forearm");
        this.rightThigh = this.pelvis.getChild("right_thigh");
        this.rightShin = this.rightThigh.getChild("right_shin");
        this.leftThigh = this.pelvis.getChild("left_thigh");
        this.leftShin = this.leftThigh.getChild("left_shin");
    }

    public static LayerDefinition createBodyLayer() {
        MeshDefinition mesh = new MeshDefinition();
        PartDefinition root = mesh.getRoot();

        // Ground is Y=24.0; feet land at 8.5 + 1.0 + 7.5 + 7.0 = 24.0
        PartDefinition pelvis = root.addOrReplaceChild(
                "pelvis",
                CubeListBuilder.create()
                        .texOffs(0, 0).addBox(-3.0F, -1.5F, -2.0F, 6.0F, 3.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 8.5F, 0.0F));

        PartDefinition spine = pelvis.addOrReplaceChild(
                "spine",
                CubeListBuilder.create()
                        .texOffs(22, 0).addBox(-2.0F, -6.0F, -2.0F, 4.0F, 6.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, -1.5F, 0.2F, 0.14F, 0.0F, 0.0F));

        PartDefinition ribcage = spine.addOrReplaceChild(
                "ribcage",
                CubeListBuilder.create()
                        .texOffs(40, 0).addBox(-3.0F, -9.0F, -2.5F, 6.0F, 9.0F, 5.0F, CubeDeformation.NONE)
                        .texOffs(64, 0).addBox(-1.0F, -9.0F, 2.2F, 2.0F, 9.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(74, 0).addBox(-1.5F, -7.0F, -3.2F, 3.0F, 5.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, -6.0F, -0.4F, 0.18F, 0.0F, 0.0F));

        // 6 Protruding Bioluminescent Rib Arches (3 right, 3 left)
        ribcage.addOrReplaceChild("rib_r1",
                CubeListBuilder.create().texOffs(72, 18).addBox(-1.5F, -1.0F, -5.0F, 2.0F, 2.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-3.0F, -7.4F, 1.2F, 0.08F, -0.16F, -0.18F));
        ribcage.addOrReplaceChild("rib_r2",
                CubeListBuilder.create().texOffs(90, 18).addBox(-1.5F, -1.0F, -5.0F, 2.0F, 2.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-3.2F, -4.8F, 1.2F, 0.05F, -0.14F, -0.14F));
        ribcage.addOrReplaceChild("rib_r3",
                CubeListBuilder.create().texOffs(108, 18).addBox(-1.5F, -1.0F, -4.5F, 2.0F, 2.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-2.9F, -2.3F, 1.0F, 0.02F, -0.12F, -0.10F));

        ribcage.addOrReplaceChild("rib_l1",
                CubeListBuilder.create().texOffs(0, 34).addBox(-0.5F, -1.0F, -5.0F, 2.0F, 2.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(3.0F, -7.4F, 1.2F, 0.08F, 0.16F, 0.18F));
        ribcage.addOrReplaceChild("rib_l2",
                CubeListBuilder.create().texOffs(18, 34).addBox(-0.5F, -1.0F, -5.0F, 2.0F, 2.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(3.2F, -4.8F, 1.2F, 0.05F, 0.14F, 0.14F));
        ribcage.addOrReplaceChild("rib_l3",
                CubeListBuilder.create().texOffs(36, 34).addBox(-0.5F, -1.0F, -4.5F, 2.0F, 2.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(2.9F, -2.3F, 1.0F, 0.02F, 0.12F, 0.10F));

        PartDefinition neck = ribcage.addOrReplaceChild(
                "neck",
                CubeListBuilder.create()
                        .texOffs(84, 0).addBox(-1.5F, -3.5F, -1.5F, 3.0F, 4.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, -8.8F, -0.8F, 0.16F, 0.0F, 0.0F));

        // Eyeless faceted acoustic crest cranium + snapping jaw + twin sonar fins
        PartDefinition head = neck.addOrReplaceChild(
                "head",
                CubeListBuilder.create()
                        .texOffs(0, 18).addBox(-3.0F, -4.5F, -4.2F, 6.0F, 5.0F, 7.0F, CubeDeformation.NONE)
                        .texOffs(98, 0).addBox(-1.5F, -6.5F, -2.2F, 3.0F, 2.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, -3.4F, -0.4F, -0.34F, 0.0F, 0.0F));

        head.addOrReplaceChild(
                "jaw",
                CubeListBuilder.create()
                        .texOffs(28, 18).addBox(-2.5F, 0.0F, -3.8F, 5.0F, 2.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.2F, -0.5F));

        head.addOrReplaceChild(
                "right_sonar_fin",
                CubeListBuilder.create()
                        .texOffs(48, 18).addBox(-4.0F, -2.0F, -0.5F, 4.0F, 4.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-2.9F, -2.8F, 0.2F, 0.0F, 0.42F, -0.18F));

        head.addOrReplaceChild(
                "left_sonar_fin",
                CubeListBuilder.create()
                        .texOffs(60, 18).addBox(0.0F, -2.0F, -0.5F, 4.0F, 4.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(2.9F, -2.8F, 0.2F, 0.0F, -0.42F, 0.18F));

        // Lanky 2-segment arms ending in curved crescent sickle claws
        PartDefinition rightArm = ribcage.addOrReplaceChild(
                "right_arm",
                CubeListBuilder.create()
                        .texOffs(54, 34).addBox(-1.5F, -1.0F, -1.5F, 3.0F, 10.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-4.4F, -7.8F, -0.3F, -0.18F, 0.0F, 0.12F));
        rightArm.addOrReplaceChild(
                "right_forearm",
                CubeListBuilder.create()
                        .texOffs(82, 34).addBox(-1.0F, 0.0F, -1.0F, 2.0F, 9.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(0, 52).addBox(-0.5F, 7.2F, -6.8F, 1.0F, 3.0F, 8.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, 8.8F, 0.0F, -0.42F, 0.0F, -0.06F));

        PartDefinition leftArm = ribcage.addOrReplaceChild(
                "left_arm",
                CubeListBuilder.create()
                        .texOffs(68, 34).addBox(-1.5F, -1.0F, -1.5F, 3.0F, 10.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(4.4F, -7.8F, -0.3F, -0.18F, 0.0F, -0.12F));
        leftArm.addOrReplaceChild(
                "left_forearm",
                CubeListBuilder.create()
                        .texOffs(92, 34).addBox(-1.0F, 0.0F, -1.0F, 2.0F, 9.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(20, 52).addBox(-0.5F, 7.2F, -6.8F, 1.0F, 3.0F, 8.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, 8.8F, 0.0F, -0.42F, 0.0F, 0.06F));

        // 2-Segment digitigrade cave-stalker legs
        PartDefinition rightThigh = pelvis.addOrReplaceChild(
                "right_thigh",
                CubeListBuilder.create()
                        .texOffs(40, 52).addBox(-1.0F, 0.0F, -1.5F, 2.0F, 8.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-2.6F, 1.0F, 0.2F, -0.14F, 0.0F, 0.04F));
        rightThigh.addOrReplaceChild(
                "right_shin",
                CubeListBuilder.create()
                        .texOffs(64, 52).addBox(-1.0F, 0.0F, -1.0F, 2.0F, 7.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(84, 52).addBox(-1.5F, 6.0F, -2.8F, 3.0F, 1.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, 7.5F, 0.2F, 0.14F, 0.0F, -0.04F));

        PartDefinition leftThigh = pelvis.addOrReplaceChild(
                "left_thigh",
                CubeListBuilder.create()
                        .texOffs(52, 52).addBox(-1.0F, 0.0F, -1.5F, 2.0F, 8.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(2.6F, 1.0F, 0.2F, -0.14F, 0.0F, -0.04F));
        leftThigh.addOrReplaceChild(
                "left_shin",
                CubeListBuilder.create()
                        .texOffs(74, 52).addBox(-1.0F, 0.0F, -1.0F, 2.0F, 7.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(100, 52).addBox(-1.5F, 6.0F, -2.8F, 3.0F, 1.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, 7.5F, 0.2F, 0.14F, 0.0F, 0.04F));

        return LayerDefinition.create(mesh, 128, 128);
    }

    @Override
    public void setupAnim(CavernEchoStalkerRenderState state) {
        super.setupAnim(state);
        this.resetPose();

        float age = Float.isFinite(state.ageInTicks) ? state.ageInTicks : 0.0F;
        float walkPos = Float.isFinite(state.walkAnimationPos) ? state.walkAnimationPos : 0.0F;
        float walkSpeed = Float.isFinite(state.walkAnimationSpeed)
                ? Math.clamp(state.walkAnimationSpeed, 0.0F, 1.0F)
                : 0.0F;
        float alert = Float.isFinite(state.alertLevel) ? Math.clamp(state.alertLevel, 0.0F, 1.0F) : 0.0F;
        float lungeNorm = Float.isFinite(state.lungeProgress) ? Math.clamp(state.lungeProgress, 0.0F, 1.0F) : 0.0F;
        float slashNorm = Float.isFinite(state.slashProgress) ? Math.clamp(state.slashProgress, 0.0F, 1.0F) : 0.0F;
        float deathFactor = state.deathTime > 0.0F ? Math.clamp(state.deathTime / 18.0F, 0.0F, 1.0F) : 0.0F;
        float alive = 1.0F - deathFactor;

        // 1. Eerie hunched breathing & blind sonar head-cocking
        float breath = Mth.sin(age * 0.13F) * alive;
        this.pelvis.y += breath * 0.30F;
        this.ribcage.xRot += (breath * 0.04F) + (alert * 0.14F * alive);

        float headYaw = Float.isFinite(state.yRot) ? Math.clamp(state.yRot, -55.0F, 55.0F) * Mth.DEG_TO_RAD : 0.0F;
        float headPitch = Float.isFinite(state.xRot) ? Math.clamp(state.xRot, -35.0F, 35.0F) * Mth.DEG_TO_RAD : 0.0F;
        float blindTilt = Mth.sin(age * 0.09F) * (0.14F + alert * 0.10F) * alive;
        this.neck.yRot += headYaw * 0.35F * alive;
        this.head.yRot = headYaw * 0.65F * alive;
        this.head.xRot += headPitch * alive;
        this.head.zRot = blindTilt;

        // Acoustic ear-fins flare rhythmically during sonar pulses
        float pulseFlare = state.echoPulsing
                ? (0.28F + 0.18F * Mth.sin(age * 0.95F)) * alive
                : (0.06F * Mth.sin(age * 0.18F)) * alive;
        this.rightSonarFin.yRot -= pulseFlare;
        this.leftSonarFin.yRot += pulseFlare;
        this.jaw.xRot += (0.06F + alert * 0.16F + (state.echoPulsing ? 0.12F * Math.abs(Mth.sin(age * 0.85F)) : 0.0F)) * alive;

        // 2. Spindly digitigrade stalk stride
        float stride = Mth.cos(walkPos * 0.6662F) * 0.85F * walkSpeed * alive;
        this.rightThigh.xRot += stride;
        this.leftThigh.xRot -= stride;
        this.rightShin.xRot += Math.max(0.0F, -stride) * 0.55F;
        this.leftShin.xRot += Math.max(0.0F, stride) * 0.55F;
        this.spine.yRot += Mth.sin(walkPos * 0.6662F) * 0.10F * walkSpeed * alive;
        this.rightArm.xRot -= stride * 0.55F;
        this.leftArm.xRot += stride * 0.55F;

        // 3. Airborne lunging dive pose
        float lungeArc = Mth.sin(lungeNorm * Mth.PI) * alive;
        if (lungeArc > 0.01F) {
            this.spine.xRot += 0.38F * lungeArc;
            this.pelvis.y -= 1.2F * lungeArc;
            this.rightArm.xRot -= 1.18F * lungeArc;
            this.leftArm.xRot -= 1.18F * lungeArc;
            this.rightForearm.xRot -= 0.35F * lungeArc;
            this.leftForearm.xRot -= 0.35F * lungeArc;
            this.jaw.xRot += 0.48F * lungeArc;
        }

        // 4. Sweeping twin-sickle slash arc
        float slashArc = Mth.sin(slashNorm * Mth.PI) * alive;
        if (slashArc > 0.01F) {
            this.ribcage.yRot += 0.36F * slashArc;
            this.rightArm.xRot -= 1.25F * slashArc;
            this.rightArm.zRot -= 0.32F * slashArc;
            this.leftArm.xRot -= 0.82F * slashArc;
            this.leftArm.zRot += 0.28F * slashArc;
            this.jaw.xRot += 0.36F * slashArc;
        }

        // 5. Eased death collapse
        if (deathFactor > 0.001F) {
            float ease = deathFactor * deathFactor * (3.0F - 2.0F * deathFactor);
            this.pelvis.y += 11.0F * ease;
            this.pelvis.xRot += 1.25F * ease;
            this.spine.xRot += 0.25F * ease;
            this.rightArm.zRot += 0.55F * ease;
            this.leftArm.zRot -= 0.55F * ease;
            this.jaw.xRot += 0.45F * ease;
        }
    }
}
