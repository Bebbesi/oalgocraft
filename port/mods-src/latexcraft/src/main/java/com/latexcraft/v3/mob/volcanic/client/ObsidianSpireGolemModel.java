package com.latexcraft.v3.mob.volcanic.client;

import com.latexcraft.v3.mob.volcanic.VolcanicMobsIds;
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
 * Bespoke MC 26.4 {@link EntityModel} for {@code latexcraft:v3_obsidian_spire_golem} (128x128
 * zero-overlap Box-UV, 24 cubes).
 *
 * <p>Towering jagged obsidian-rubber sentinel crowned with dorsal obsidian spires, a pulsing chest
 * magma furnace core, spiked shoulder pauldrons, colossal articulated slam-gauntlets, and armored
 * pillar legs executing a full 3-phase heavy seismic slam animation.
 */
public final class ObsidianSpireGolemModel extends EntityModel<ObsidianSpireGolemRenderState> {

    public static final ModelLayerLocation LAYER_LOCATION =
            new ModelLayerLocation(VolcanicMobsIds.id(VolcanicMobsIds.V3_OBSIDIAN_SPIRE_GOLEM), "main");

    public static final Identifier TEXTURE_LOCATION =
            VolcanicMobsIds.id("textures/entity/v3/" + VolcanicMobsIds.V3_OBSIDIAN_SPIRE_GOLEM + ".png");

    public static final Identifier EMISSIVE_TEXTURE_LOCATION =
            VolcanicMobsIds.id("textures/entity/v3/" + VolcanicMobsIds.V3_OBSIDIAN_SPIRE_GOLEM + "_emissive.png");

    private final ModelPart pelvis;
    private final ModelPart torso;
    private final ModelPart spireLeft;
    private final ModelPart spireRight;
    private final ModelPart head;
    private final ModelPart rightArm;
    private final ModelPart rightForearm;
    private final ModelPart leftArm;
    private final ModelPart leftForearm;
    private final ModelPart rightLeg;
    private final ModelPart leftLeg;

    public ObsidianSpireGolemModel(ModelPart root) {
        super(root);
        ModelPart rootPart = root.getChild("root");
        this.pelvis = rootPart.getChild("pelvis");
        this.torso = this.pelvis.getChild("torso");
        this.spireLeft = this.torso.getChild("spire_left");
        this.spireRight = this.torso.getChild("spire_right");
        this.head = this.torso.getChild("head");
        this.rightArm = this.torso.getChild("right_arm");
        this.rightForearm = this.rightArm.getChild("right_forearm");
        this.leftArm = this.torso.getChild("left_arm");
        this.leftForearm = this.leftArm.getChild("left_forearm");
        this.rightLeg = this.pelvis.getChild("right_leg");
        this.leftLeg = this.pelvis.getChild("left_leg");
    }

    public static LayerDefinition createBodyLayer() {
        MeshDefinition mesh = new MeshDefinition();
        PartDefinition rootDef = mesh.getRoot();

        PartDefinition root = rootDef.addOrReplaceChild(
                "root", CubeListBuilder.create(), PartPose.offset(0.0F, 24.0F, 0.0F));

        PartDefinition pelvis = root.addOrReplaceChild(
                "pelvis",
                CubeListBuilder.create()
                        .texOffs(0, 0).addBox(-7.0F, -3.0F, -5.0F, 14.0F, 6.0F, 10.0F, CubeDeformation.NONE)
                        .texOffs(48, 0).addBox(-3.0F, -2.0F, -6.0F, 6.0F, 4.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -16.0F, 0.0F)
        );

        PartDefinition torso = pelvis.addOrReplaceChild(
                "torso",
                CubeListBuilder.create()
                        .texOffs(0, 16).addBox(-11.0F, -16.0F, -7.0F, 22.0F, 16.0F, 14.0F, CubeDeformation.NONE)
                        .texOffs(72, 0).addBox(-9.0F, -15.0F, -8.5F, 18.0F, 10.0F, 3.0F, CubeDeformation.NONE)
                        .texOffs(72, 13).addBox(-4.0F, -12.0F, -9.2F, 8.0F, 6.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(92, 13).addBox(-2.5F, -26.0F, 2.0F, 5.0F, 13.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -3.0F, 0.0F)
        );

        torso.addOrReplaceChild(
                "spire_left",
                CubeListBuilder.create()
                        .texOffs(112, 13).addBox(-2.0F, -10.0F, -2.0F, 4.0F, 11.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(6.0F, -14.0F, 2.5F, 0.15F, 0.0F, 0.28F)
        );

        torso.addOrReplaceChild(
                "spire_right",
                CubeListBuilder.create()
                        .texOffs(72, 21).addBox(-2.0F, -10.0F, -2.0F, 4.0F, 11.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-6.0F, -14.0F, 2.5F, 0.15F, 0.0F, -0.28F)
        );

        torso.addOrReplaceChild(
                "head",
                CubeListBuilder.create()
                        .texOffs(0, 46).addBox(-5.0F, -8.0F, -5.0F, 10.0F, 8.0F, 10.0F, CubeDeformation.NONE)
                        .texOffs(40, 46).addBox(-5.5F, -6.0F, -6.0F, 11.0F, 3.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(40, 51).addBox(-1.5F, -12.0F, -4.0F, 3.0F, 4.0F, 8.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -16.5F, -2.0F)
        );

        // Right arm & colossal slam-gauntlet
        PartDefinition rightArm = torso.addOrReplaceChild(
                "right_arm",
                CubeListBuilder.create()
                        .texOffs(0, 64).addBox(-8.0F, -5.0F, -6.0F, 9.0F, 9.0F, 12.0F, CubeDeformation.NONE)
                        .texOffs(42, 64).addBox(-7.0F, -11.0F, -2.0F, 3.0F, 6.0F, 4.0F, CubeDeformation.NONE)
                        .texOffs(56, 64).addBox(-6.5F, 4.0F, -4.0F, 6.0F, 10.0F, 8.0F, CubeDeformation.NONE),
                PartPose.offset(-11.5F, -13.0F, 0.0F)
        );

        rightArm.addOrReplaceChild(
                "right_forearm",
                CubeListBuilder.create()
                        .texOffs(84, 36).addBox(-5.0F, 0.0F, -5.0F, 10.0F, 14.0F, 10.0F, CubeDeformation.NONE)
                        .texOffs(84, 60).addBox(-4.0F, 11.0F, -6.5F, 8.0F, 3.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-3.5F, 13.0F, 0.0F, -0.16F, 0.0F, 0.0F)
        );

        // Left arm & colossal slam-gauntlet
        PartDefinition leftArm = torso.addOrReplaceChild(
                "left_arm",
                CubeListBuilder.create()
                        .texOffs(0, 85).addBox(-1.0F, -5.0F, -6.0F, 9.0F, 9.0F, 12.0F, CubeDeformation.NONE)
                        .texOffs(42, 85).addBox(4.0F, -11.0F, -2.0F, 3.0F, 6.0F, 4.0F, CubeDeformation.NONE)
                        .texOffs(56, 85).addBox(0.5F, 4.0F, -4.0F, 6.0F, 10.0F, 8.0F, CubeDeformation.NONE),
                PartPose.offset(11.5F, -13.0F, 0.0F)
        );

        leftArm.addOrReplaceChild(
                "left_forearm",
                CubeListBuilder.create()
                        .texOffs(84, 66).addBox(-5.0F, 0.0F, -5.0F, 10.0F, 14.0F, 10.0F, CubeDeformation.NONE)
                        .texOffs(84, 90).addBox(-4.0F, 11.0F, -6.5F, 8.0F, 3.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(3.5F, 13.0F, 0.0F, -0.16F, 0.0F, 0.0F)
        );

        // Armored obsidian pillar legs grounded cleanly at Y=24.0
        pelvis.addOrReplaceChild(
                "right_leg",
                CubeListBuilder.create()
                        .texOffs(84, 96).addBox(-4.5F, 0.0F, -4.5F, 9.0F, 14.0F, 9.0F, CubeDeformation.NONE)
                        .texOffs(0, 108).addBox(-5.0F, 4.0F, -5.8F, 10.0F, 4.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offset(-5.0F, 2.0F, 0.0F)
        );

        pelvis.addOrReplaceChild(
                "left_leg",
                CubeListBuilder.create()
                        .texOffs(42, 104).addBox(-4.5F, 0.0F, -4.5F, 9.0F, 14.0F, 9.0F, CubeDeformation.NONE)
                        .texOffs(0, 114).addBox(-5.0F, 4.0F, -5.8F, 10.0F, 4.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offset(5.0F, 2.0F, 0.0F)
        );

        return LayerDefinition.create(mesh, 128, 128);
    }

    @Override
    public void setupAnim(ObsidianSpireGolemRenderState state) {
        super.setupAnim(state);
        this.resetPose();

        float age = Float.isFinite(state.ageInTicks) ? state.ageInTicks : 0.0F;
        float walkPos = Float.isFinite(state.walkAnimationPos) ? state.walkAnimationPos : 0.0F;
        float walkAmt = Float.isFinite(state.walkAnimationSpeed) ? Math.clamp(state.walkAnimationSpeed, 0.0F, 1.0F) : 0.0F;
        float slam = Float.isFinite(state.slamProgress) ? Math.clamp(state.slamProgress, 0.0F, 1.0F) : 0.0F;
        float swing = Float.isFinite(state.meleeSwingProgress) ? Math.clamp(state.meleeSwingProgress, 0.0F, 1.0F) : 0.0F;
        float headYaw = Float.isFinite(state.yRot) ? Math.clamp(state.yRot, -50.0F, 50.0F) * Mth.DEG_TO_RAD : 0.0F;
        float headPitch = Float.isFinite(state.xRot) ? Math.clamp(state.xRot, -28.0F, 28.0F) * Mth.DEG_TO_RAD : 0.0F;

        // Heavy stomping stride
        float stride = Mth.cos(walkPos * 0.52F) * 0.78F * walkAmt;
        float sway = Mth.sin(walkPos * 0.52F);
        this.rightLeg.xRot = stride;
        this.leftLeg.xRot = -stride;
        this.pelvis.y += (Math.abs(Mth.cos(walkPos * 0.52F)) * 0.9F) * walkAmt;
        this.torso.zRot = sway * 0.085F * walkAmt;
        this.torso.yRot = Mth.cos(walkPos * 0.52F) * 0.12F * walkAmt;

        // Overheated volcanic tremor in dorsal obsidian spires
        float breath = Mth.sin(age * (state.overheated ? 0.28F : 0.09F));
        this.pelvis.y += breath * 0.22F;
        if (state.overheated) {
            float tremor = Mth.sin(age * 1.4F) * 0.04F;
            this.spireLeft.zRot += tremor;
            this.spireRight.zRot -= tremor;
        }

        this.head.yRot = headYaw - this.torso.yRot * 0.45F;
        this.head.xRot = headPitch;

        this.rightArm.xRot = -stride * 0.72F - 0.10F;
        this.leftArm.xRot = stride * 0.72F - 0.10F;
        this.rightArm.zRot = 0.10F + breath * 0.025F;
        this.leftArm.zRot = -0.10F - breath * 0.025F;

        // Haymaker punch
        if (swing > 0.001F) {
            float drive = Mth.sin(swing * Mth.PI);
            this.torso.yRot -= 0.45F * drive;
            this.rightArm.xRot = Mth.lerp(drive, this.rightArm.xRot, -1.85F);
            this.rightForearm.xRot -= 0.42F * drive;
        }

        // 3-phase Heavy Obsidian Spire Slam
        if (slam > 0.001F) {
            if (slam < 0.55F) {
                float up = slam / 0.55F;
                float ease = up * up * (3.0F - 2.0F * up);
                float tremor = Mth.sin(age * 1.5F) * 0.05F * ease;
                this.torso.xRot = -0.36F * ease;
                this.rightArm.xRot = Mth.lerp(ease, this.rightArm.xRot, -2.90F) + tremor;
                this.leftArm.xRot = Mth.lerp(ease, this.leftArm.xRot, -2.90F) - tremor;
                this.rightForearm.xRot = -0.45F * ease;
                this.leftForearm.xRot = -0.45F * ease;
            } else if (slam < 0.76F) {
                float smash = (slam - 0.55F) / 0.21F;
                float impact = Mth.sin(smash * Mth.HALF_PI);
                this.pelvis.y += impact * 4.2F;
                this.torso.xRot = Mth.lerp(impact, -0.36F, 0.64F);
                this.rightArm.xRot = Mth.lerp(impact, -2.90F, -0.92F);
                this.leftArm.xRot = Mth.lerp(impact, -2.90F, -0.92F);
            } else {
                float rec = (slam - 0.76F) / 0.24F;
                float smooth = 1.0F - (rec * rec * (3.0F - 2.0F * rec));
                this.pelvis.y += smooth * 4.2F;
                this.torso.xRot = 0.64F * smooth;
                this.rightArm.xRot = Mth.lerp(smooth, this.rightArm.xRot, -0.92F);
                this.leftArm.xRot = Mth.lerp(smooth, this.leftArm.xRot, -0.92F);
            }
        }
    }
}
