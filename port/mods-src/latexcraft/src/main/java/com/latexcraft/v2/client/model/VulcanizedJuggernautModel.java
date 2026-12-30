package com.latexcraft.v2.client.model;

import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.entity.juggernaut.ModMobJuggernautV2;
import net.minecraft.client.model.EntityModel;
import net.minecraft.client.model.geom.ModelLayerLocation;
import net.minecraft.client.model.geom.ModelPart;
import net.minecraft.client.model.geom.PartPose;
import net.minecraft.client.model.geom.builders.CubeDeformation;
import net.minecraft.client.model.geom.builders.CubeListBuilder;
import net.minecraft.client.model.geom.builders.LayerDefinition;
import net.minecraft.client.model.geom.builders.MeshDefinition;
import net.minecraft.client.model.geom.builders.PartDefinition;
import net.minecraft.client.renderer.entity.state.LivingEntityRenderState;
import net.minecraft.resources.Identifier;
import net.minecraft.util.Mth;

/**
 * MC 26.4 {@link EntityModel} for {@code latexcraft:vulcanized_juggernaut} (128x128 Box UV).
 *
 * <p>Heavy rubber-steel biomechanical brute featuring massive spiked shoulder pauldrons, twin
 * pressurized glowing latex back-tanks with feed hoses, hydraulic piston forearms with colossal
 * pile-driver gauntlets, recessed armored visor head, and seismic ground-slam / haymaker punch
 * kinematics.
 */
public class VulcanizedJuggernautModel<S extends LivingEntityRenderState> extends EntityModel<S> {

    public static final ModelLayerLocation LAYER_LOCATION =
            new ModelLayerLocation(ModIdsV2.id(ModMobJuggernautV2.ENTITY_ID), "main");

    public static final Identifier TEXTURE_LOCATION =
            ModIdsV2.id("textures/entity/" + ModMobJuggernautV2.ENTITY_ID + ".png");

    public static final Identifier EMISSIVE_TEXTURE_LOCATION =
            ModIdsV2.id("textures/entity/" + ModMobJuggernautV2.ENTITY_ID + "_emissive.png");

    public interface JuggernautAnimState {
        default float getSlamProgress() {
            return 0.0F;
        }

        default float getMeleeSwingProgress() {
            return 0.0F;
        }

        default boolean isPressureVenting() {
            return false;
        }
    }

    private final ModelPart rootPart;
    private final ModelPart pelvis;
    private final ModelPart torso;
    private final ModelPart backTanks;
    private final ModelPart head;
    private final ModelPart rightArm;
    private final ModelPart rightForearm;
    private final ModelPart leftArm;
    private final ModelPart leftForearm;
    private final ModelPart rightLeg;
    private final ModelPart leftLeg;

    public VulcanizedJuggernautModel(ModelPart root) {
        super(root);
        this.rootPart = root.getChild("root");
        this.pelvis = this.rootPart.getChild("pelvis");
        this.torso = this.pelvis.getChild("torso");
        this.backTanks = this.torso.getChild("back_tanks");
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

        // Pelvis & armored utility belt
        PartDefinition pelvis = root.addOrReplaceChild(
                "pelvis",
                CubeListBuilder.create()
                        .texOffs(0, 49).addBox(-7.0F, -3.0F, -5.0F, 14.0F, 6.0F, 10.0F, CubeDeformation.NONE)
                        .texOffs(0, 79).addBox(-4.0F, 0.0F, -6.0F, 8.0F, 5.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(106, 12).addBox(-8.5F, -2.0F, -3.0F, 2.0F, 4.0F, 6.0F, CubeDeformation.NONE)
                        .texOffs(106, 12).mirror(true).addBox(6.5F, -2.0F, -3.0F, 2.0F, 4.0F, 6.0F, CubeDeformation.NONE)
                        .mirror(false),
                PartPose.offset(0.0F, -15.0F, 0.0F));

        // Massive vulcanized barrel torso + sloped breastplate + glowing reactor gauge
        PartDefinition torso = pelvis.addOrReplaceChild(
                "torso",
                CubeListBuilder.create()
                        .texOffs(0, 0).addBox(-10.0F, -15.0F, -7.0F, 20.0F, 15.0F, 14.0F, CubeDeformation.NONE)
                        .texOffs(86, 61).addBox(-9.0F, -15.0F, -8.5F, 18.0F, 9.0F, 3.0F, CubeDeformation.NONE)
                        .texOffs(110, 31).addBox(-3.0F, -13.0F, -9.5F, 6.0F, 5.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(0, 65).addBox(-6.0F, -18.0F, -5.0F, 12.0F, 4.0F, 10.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -3.0F, 0.0F));

        // Twin pressurized glowing latex back-tanks + steel manifold + shoulder feed hoses
        torso.addOrReplaceChild(
                "back_tanks",
                CubeListBuilder.create()
                        .texOffs(0, 29).addBox(-7.5F, -2.0F, 0.0F, 6.0F, 14.0F, 6.0F, CubeDeformation.NONE)
                        .texOffs(0, 29).mirror(true).addBox(1.5F, -2.0F, 0.0F, 6.0F, 14.0F, 6.0F, CubeDeformation.NONE)
                        .mirror(false)
                        .texOffs(48, 47).addBox(-6.5F, -5.0F, 1.0F, 4.0F, 3.0F, 4.0F, CubeDeformation.NONE)
                        .texOffs(48, 47).addBox(2.5F, -5.0F, 1.0F, 4.0F, 3.0F, 4.0F, CubeDeformation.NONE)
                        .texOffs(42, 84).addBox(-6.0F, 3.5F, 5.0F, 12.0F, 3.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(110, 22).addBox(-6.0F, -4.5F, -5.0F, 3.0F, 3.0F, 6.0F, CubeDeformation.NONE)
                        .texOffs(110, 22).mirror(true).addBox(3.0F, -4.5F, -5.0F, 3.0F, 3.0F, 6.0F, CubeDeformation.NONE)
                        .mirror(false),
                PartPose.offset(0.0F, -13.0F, 7.0F));

        // Recessed juggernaut helm with glowing T-visor, breathing grille & steel mohawk crest
        torso.addOrReplaceChild(
                "head",
                CubeListBuilder.create()
                        .texOffs(24, 29).addBox(-5.0F, -8.0F, -5.0F, 10.0F, 8.0F, 10.0F, CubeDeformation.NONE)
                        .texOffs(70, 85).addBox(-5.5F, -6.0F, -6.2F, 11.0F, 3.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(110, 38).addBox(-3.5F, -3.0F, -6.4F, 7.0F, 3.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(86, 73).addBox(-1.5F, -10.5F, -4.5F, 3.0F, 3.0F, 9.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -17.0F, -1.5F));

        // Right arm: massive spiked pauldron + hydraulic piston + colossal pile-driver gauntlet
        PartDefinition rightArm = torso.addOrReplaceChild(
                "right_arm",
                CubeListBuilder.create()
                        .texOffs(68, 23).addBox(-8.5F, -5.0F, -6.0F, 9.0F, 9.0F, 12.0F, CubeDeformation.NONE)
                        .texOffs(116, 0).addBox(-8.5F, -9.5F, -3.5F, 3.0F, 5.0F, 3.0F, CubeDeformation.NONE)
                        .texOffs(116, 0).addBox(-7.5F, -8.5F, 1.5F, 3.0F, 5.0F, 3.0F, CubeDeformation.NONE)
                        .texOffs(64, 44).addBox(-6.5F, 3.0F, -4.0F, 6.0F, 9.0F, 8.0F, CubeDeformation.NONE)
                        .texOffs(106, 0).addBox(-8.0F, 2.5F, -1.5F, 2.0F, 9.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offset(-10.5F, -12.0F, 0.0F));

        rightArm.addOrReplaceChild(
                "right_forearm",
                CubeListBuilder.create()
                        .texOffs(68, 0).addBox(-4.5F, 0.0F, -5.0F, 9.0F, 13.0F, 10.0F, CubeDeformation.NONE)
                        .texOffs(44, 77).addBox(-5.0F, 9.0F, -6.2F, 10.0F, 4.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-3.5F, 11.5F, 0.0F, -0.18F, 0.0F, 0.0F));

        // Left arm (mirrored)
        PartDefinition leftArm = torso.addOrReplaceChild(
                "left_arm",
                CubeListBuilder.create()
                        .texOffs(68, 23).mirror(true).addBox(-0.5F, -5.0F, -6.0F, 9.0F, 9.0F, 12.0F, CubeDeformation.NONE)
                        .texOffs(116, 0).mirror(true).addBox(5.5F, -9.5F, -3.5F, 3.0F, 5.0F, 3.0F, CubeDeformation.NONE)
                        .texOffs(116, 0).mirror(true).addBox(4.5F, -8.5F, 1.5F, 3.0F, 5.0F, 3.0F, CubeDeformation.NONE)
                        .texOffs(64, 44).mirror(true).addBox(0.5F, 3.0F, -4.0F, 6.0F, 9.0F, 8.0F, CubeDeformation.NONE)
                        .texOffs(106, 0).mirror(true).addBox(6.0F, 2.5F, -1.5F, 2.0F, 9.0F, 3.0F, CubeDeformation.NONE)
                        .mirror(false),
                PartPose.offset(10.5F, -12.0F, 0.0F));

        leftArm.addOrReplaceChild(
                "left_forearm",
                CubeListBuilder.create()
                        .texOffs(68, 0).mirror(true).addBox(-4.5F, 0.0F, -5.0F, 9.0F, 13.0F, 10.0F, CubeDeformation.NONE)
                        .texOffs(44, 77).mirror(true).addBox(-5.0F, 9.0F, -6.2F, 10.0F, 4.0F, 3.0F, CubeDeformation.NONE)
                        .mirror(false),
                PartPose.offsetAndRotation(3.5F, 11.5F, 0.0F, -0.18F, 0.0F, 0.0F));

        // Heavy stomping armored legs
        pelvis.addOrReplaceChild(
                "right_leg",
                CubeListBuilder.create()
                        .texOffs(92, 44).addBox(-4.0F, 0.0F, -4.5F, 8.0F, 7.0F, 9.0F, CubeDeformation.NONE)
                        .texOffs(20, 79).addBox(-4.5F, 4.5F, -5.5F, 9.0F, 4.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(48, 61).addBox(-4.5F, 7.0F, -5.0F, 9.0F, 6.0F, 10.0F, CubeDeformation.NONE),
                PartPose.offset(-5.0F, 2.0F, 0.0F));

        pelvis.addOrReplaceChild(
                "left_leg",
                CubeListBuilder.create()
                        .texOffs(92, 44).mirror(true).addBox(-4.0F, 0.0F, -4.5F, 8.0F, 7.0F, 9.0F, CubeDeformation.NONE)
                        .texOffs(20, 79).mirror(true).addBox(-4.5F, 4.5F, -5.5F, 9.0F, 4.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(48, 61).mirror(true).addBox(-4.5F, 7.0F, -5.0F, 9.0F, 6.0F, 10.0F, CubeDeformation.NONE)
                        .mirror(false),
                PartPose.offset(5.0F, 2.0F, 0.0F));

        return LayerDefinition.create(mesh, 128, 128);
    }

    @Override
    public void setupAnim(S state) {
        this.resetPose();

        float age = state.ageInTicks;
        float walkPos = state.walkAnimationPos;
        float walkSpeed = Math.min(1.0F, state.walkAnimationSpeed);

        float slamProgress = 0.0F;
        float swingProgress = 0.0F;
        boolean venting = false;
        if (state instanceof JuggernautAnimState anim) {
            slamProgress = Math.clamp(anim.getSlamProgress(), 0.0F, 1.0F);
            swingProgress = Math.clamp(anim.getMeleeSwingProgress(), 0.0F, 1.0F);
            venting = anim.isPressureVenting();
        }

        // Head tracking
        this.head.yRot = Math.clamp(state.yRot, -55.0F, 55.0F) * Mth.DEG_TO_RAD;
        this.head.xRot = Math.clamp(state.xRot, -30.0F, 30.0F) * Mth.DEG_TO_RAD;

        // Heavy stomping gait + shoulder roll
        float stride = Mth.cos(walkPos * 0.55F) * 0.85F * walkSpeed;
        this.rightLeg.xRot = stride;
        this.leftLeg.xRot = -stride;
        this.pelvis.y += Math.abs(Mth.sin(walkPos * 0.55F)) * 1.4F * walkSpeed;
        this.torso.zRot = Mth.sin(walkPos * 0.55F) * 0.07F * walkSpeed;
        this.torso.yRot = Mth.cos(walkPos * 0.55F) * 0.11F * walkSpeed;

        // Idle breathing + hydraulic pressure pump on twin back tanks
        float breath = Mth.sin(age * (venting ? 0.24F : 0.09F));
        this.torso.xRot += 0.06F + breath * (venting ? 0.045F : 0.025F);
        float tankPulse = 1.0F + breath * (venting ? 0.055F : 0.02F);
        this.backTanks.xScale = tankPulse;
        this.backTanks.zScale = tankPulse;

        this.rightArm.xRot = -stride * 0.75F - 0.08F;
        this.leftArm.xRot = stride * 0.75F - 0.08F;
        this.rightArm.zRot = 0.10F + breath * 0.03F;
        this.leftArm.zRot = -0.10F - breath * 0.03F;

        // Melee haymaker punch
        if (swingProgress > 0.001F) {
            float punch = Mth.sin(swingProgress * Mth.PI);
            this.torso.yRot -= punch * 0.42F;
            this.rightArm.xRot = Mth.lerp(punch, this.rightArm.xRot, -1.85F);
            this.rightArm.yRot = -0.35F * punch;
            this.rightForearm.xRot = -0.55F * punch;
            this.leftArm.xRot += 0.45F * punch;
        }

        // Seismic twin-gauntlet ground slam (0..0.58 windup overhead -> 0.58..0.82 violent smash -> recovery)
        if (slamProgress > 0.001F) {
            if (slamProgress < 0.58F) {
                float up = slamProgress / 0.58F;
                float ease = up * up * (3.0F - 2.0F * up);
                this.torso.xRot = Mth.lerp(ease, this.torso.xRot, -0.32F);
                this.rightArm.xRot = Mth.lerp(ease, this.rightArm.xRot, -2.85F);
                this.leftArm.xRot = Mth.lerp(ease, this.leftArm.xRot, -2.85F);
                this.rightArm.zRot = Mth.lerp(ease, this.rightArm.zRot, 0.22F);
                this.leftArm.zRot = Mth.lerp(ease, this.leftArm.zRot, -0.22F);
                this.rightForearm.xRot = -0.42F * ease;
                this.leftForearm.xRot = -0.42F * ease;
                this.head.xRot -= 0.25F * ease;
            } else {
                float down = Math.clamp((slamProgress - 0.58F) / 0.42F, 0.0F, 1.0F);
                float impact = Mth.sin(down * Mth.PI);
                this.pelvis.y += impact * 3.8F;
                this.torso.xRot = Mth.lerp(impact, 0.12F, 0.62F);
                this.rightArm.xRot = Mth.lerp(impact, -0.4F, -1.05F);
                this.leftArm.xRot = Mth.lerp(impact, -0.4F, -1.05F);
                this.rightForearm.xRot = -0.15F;
                this.leftForearm.xRot = -0.15F;
            }
        }
    }
}
