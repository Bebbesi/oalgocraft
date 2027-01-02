package com.latexcraft.v3.mob.fanatic.client;

import com.latexcraft.ModIds;
import com.latexcraft.v3.mob.fanatic.ModMobFanaticsV3;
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
 * Articulated MC 26.4 {@link EntityModel} for {@code latexcraft:v3_fanatic_cenobite_warden}
 * (128x128 Box UV + emissive visor/reliquary/shield/flail overlay).
 *
 * <p>Towering rubber-steel temple guardian with crowned cathedral mitre-helm, armored respirator
 * slit visor, massive bolted shoulder pauldrons, glowing crimson reliquary cuirass core, left-arm
 * tower buckler shield, and right-arm articulated 3-part heavy rubber-chain flail.
 */
public class FanaticCenobiteWardenModel extends EntityModel<FanaticCenobiteWardenRenderState> {

    public static final ModelLayerLocation LAYER_LOCATION =
            new ModelLayerLocation(ModIds.id(ModMobFanaticsV3.V3_FANATIC_CENOBITE_WARDEN), "main");

    public static final Identifier TEXTURE_LOCATION =
            ModIds.id("textures/entity/" + ModMobFanaticsV3.V3_FANATIC_CENOBITE_WARDEN + ".png");

    public static final Identifier EMISSIVE_TEXTURE_LOCATION =
            ModIds.id("textures/entity/" + ModMobFanaticsV3.V3_FANATIC_CENOBITE_WARDEN + "_emissive.png");

    private final ModelPart head;
    private final ModelPart body;
    private final ModelPart rightArm;
    private final ModelPart chainUpper;
    private final ModelPart chainLower;
    private final ModelPart flailHead;
    private final ModelPart leftArm;
    private final ModelPart rightLeg;
    private final ModelPart leftLeg;

    public FanaticCenobiteWardenModel(ModelPart root) {
        super(root);
        this.head = root.getChild("head");
        this.body = root.getChild("body");
        this.rightArm = root.getChild("right_arm");
        this.chainUpper = this.rightArm.getChild("chain_upper");
        this.chainLower = this.chainUpper.getChild("chain_lower");
        this.flailHead = this.chainLower.getChild("flail_head");
        this.leftArm = root.getChild("left_arm");
        this.rightLeg = root.getChild("right_leg");
        this.leftLeg = root.getChild("left_leg");
    }

    public static LayerDefinition createBodyLayer() {
        MeshDefinition mesh = new MeshDefinition();
        PartDefinition root = mesh.getRoot();

        // HEAD: crowned cathedral mitre-helm + glowing crimson furnace slit visor + twin heavy filters
        root.addOrReplaceChild(
                "head",
                CubeListBuilder.create()
                        .texOffs(0, 0).addBox(-4.5F, -8.5F, -4.5F, 9.0F, 9.0F, 9.0F, CubeDeformation.NONE)
                        .texOffs(38, 0).addBox(-3.5F, -13.5F, -3.5F, 7.0F, 5.0F, 7.0F, CubeDeformation.NONE)
                        .texOffs(68, 0).addBox(-1.0F, -16.5F, -2.0F, 2.0F, 4.0F, 5.0F, CubeDeformation.NONE)
                        .texOffs(84, 0).addBox(-4.0F, -5.5F, -5.2F, 8.0F, 2.0F, 1.0F, CubeDeformation.NONE)
                        .texOffs(84, 5).addBox(-2.5F, -3.2F, -6.8F, 5.0F, 4.0F, 3.0F, CubeDeformation.NONE)
                        .texOffs(102, 5).addBox(2.5F, -2.8F, -6.2F, 2.0F, 3.0F, 3.0F, CubeDeformation.NONE)
                        .texOffs(114, 5).addBox(-4.5F, -2.8F, -6.2F, 2.0F, 3.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -6.0F, -0.5F));

        // BODY: towering armored cuirass + gorget + glowing reliquary core + back generator + tassets
        root.addOrReplaceChild(
                "body",
                CubeListBuilder.create()
                        .texOffs(0, 20).addBox(-6.0F, 0.0F, -3.5F, 12.0F, 15.0F, 7.0F, CubeDeformation.NONE)
                        .texOffs(40, 20).addBox(-6.5F, -1.5F, -4.5F, 13.0F, 3.0F, 9.0F, CubeDeformation.NONE)
                        .texOffs(86, 20).addBox(-3.0F, 3.0F, -4.4F, 6.0F, 6.0F, 1.0F, CubeDeformation.NONE)
                        .texOffs(102, 20).addBox(-4.5F, 1.5F, 3.5F, 9.0F, 10.0F, 3.0F, CubeDeformation.NONE)
                        .texOffs(40, 34).addBox(-4.5F, 14.5F, -4.0F, 9.0F, 7.0F, 1.0F, CubeDeformation.NONE)
                        .texOffs(62, 34).addBox(-5.0F, 14.5F, 3.5F, 10.0F, 8.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -6.0F, 0.0F));

        // RIGHT ARM: hulking pauldron + armored gauntlet + articulated 3-part rubber-chain flail
        PartDefinition rightArm = root.addOrReplaceChild(
                "right_arm",
                CubeListBuilder.create()
                        .texOffs(0, 44).addBox(-3.0F, -2.0F, -3.0F, 5.0F, 14.0F, 6.0F, CubeDeformation.NONE)
                        .texOffs(24, 44).addBox(-4.8F, -4.0F, -4.2F, 8.0F, 6.0F, 8.0F, CubeDeformation.NONE)
                        .texOffs(58, 44).addBox(-3.4F, 7.5F, -3.4F, 6.0F, 6.0F, 7.0F, CubeDeformation.NONE),
                PartPose.offset(-8.5F, -3.5F, 0.0F));

        PartDefinition chainUpper = rightArm.addOrReplaceChild(
                "chain_upper",
                CubeListBuilder.create()
                        .texOffs(86, 44).addBox(-1.0F, 0.0F, -1.0F, 2.0F, 6.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offset(-0.5F, 12.5F, -1.0F));

        PartDefinition chainLower = chainUpper.addOrReplaceChild(
                "chain_lower",
                CubeListBuilder.create()
                        .texOffs(96, 44).addBox(-1.0F, 0.0F, -1.0F, 2.0F, 6.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 5.5F, 0.0F));

        chainLower.addOrReplaceChild(
                "flail_head",
                CubeListBuilder.create()
                        .texOffs(86, 54).addBox(-3.0F, -1.0F, -3.0F, 6.0F, 6.0F, 6.0F, CubeDeformation.NONE)
                        .texOffs(86, 68).addBox(-4.0F, 1.0F, -1.0F, 8.0F, 2.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 5.5F, 0.0F));

        // LEFT ARM: giant pauldron + rubber-steel cathedral tower buckler shield
        root.addOrReplaceChild(
                "left_arm",
                CubeListBuilder.create()
                        .texOffs(0, 68).addBox(-2.0F, -2.0F, -3.0F, 5.0F, 14.0F, 6.0F, CubeDeformation.NONE)
                        .texOffs(24, 68).addBox(-3.2F, -4.0F, -4.2F, 8.0F, 6.0F, 8.0F, CubeDeformation.NONE)
                        .texOffs(58, 68).addBox(2.5F, 1.0F, -4.5F, 2.0F, 13.0F, 9.0F, CubeDeformation.NONE),
                PartPose.offset(8.5F, -3.5F, 0.0F));

        // LEGS & HEAVY GREAVES
        root.addOrReplaceChild(
                "right_leg",
                CubeListBuilder.create()
                        .texOffs(0, 94).addBox(-2.5F, 0.0F, -2.5F, 5.0F, 15.0F, 5.0F, CubeDeformation.NONE)
                        .texOffs(22, 94).addBox(-3.0F, 6.5F, -3.2F, 6.0F, 8.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offset(-3.2F, 9.0F, 0.0F));

        root.addOrReplaceChild(
                "left_leg",
                CubeListBuilder.create()
                        .texOffs(50, 94).addBox(-2.5F, 0.0F, -2.5F, 5.0F, 15.0F, 5.0F, CubeDeformation.NONE)
                        .texOffs(72, 94).addBox(-3.0F, 6.5F, -3.2F, 6.0F, 8.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offset(3.2F, 9.0F, 0.0F));

        return LayerDefinition.create(mesh, 128, 128);
    }

    @Override
    public void setupAnim(FanaticCenobiteWardenRenderState state) {
        this.resetPose();

        float age = safe(state.ageInTicks);
        float walkPos = safe(state.walkAnimationPos);
        float walkSpeed = Math.clamp(safe(state.walkAnimationSpeed), 0.0F, 1.5F);
        float windup = Math.clamp(safe(state.windupProgress), 0.0F, 1.0F);
        float melee = Math.clamp(safe(state.meleeProgress), 0.0F, 1.0F);
        float slam = Math.clamp(safe(state.slamImpactProgress), 0.0F, 1.0F);

        this.head.yRot = safe(state.yRot) * Mth.DEG_TO_RAD;
        this.head.xRot = safe(state.xRot) * Mth.DEG_TO_RAD;

        // Heavy stomping stride
        float legSwing = Mth.cos(walkPos * 0.55F) * 0.85F * walkSpeed;
        this.rightLeg.xRot = legSwing;
        this.leftLeg.xRot = -legSwing;
        this.body.zRot = Mth.sin(walkPos * 0.55F) * 0.05F * walkSpeed;

        // Heavy pendulum flail sway
        float sway = Mth.sin(age * 0.09F) * 0.14F + legSwing * 0.35F;
        this.rightArm.xRot = -legSwing * 0.55F - 0.12F;
        this.leftArm.xRot = legSwing * 0.35F - 0.25F;
        this.leftArm.yRot = 0.22F; // Shield braced slightly forward
        this.chainUpper.xRot = 0.18F + sway;
        this.chainLower.xRot = 0.16F - sway * 0.65F;
        this.flailHead.yRot = age * 0.06F;

        // Overhead rubber-chain slam windup telegraph
        if (windup > 0.001F) {
            float spin = age * 0.48F;
            this.body.xRot = -0.18F * windup;
            this.rightArm.xRot = Mth.lerp(windup, this.rightArm.xRot, -2.75F);
            this.rightArm.zRot = 0.28F * windup;
            this.leftArm.xRot = Mth.lerp(windup, this.leftArm.xRot, -0.85F);
            this.chainUpper.xRot = Mth.lerp(windup, this.chainUpper.xRot, 0.72F + Mth.sin(spin) * 0.35F);
            this.chainLower.xRot = Mth.lerp(windup, this.chainLower.xRot, 0.58F + Mth.cos(spin) * 0.35F);
            this.flailHead.yRot = spin * 1.5F;
        }

        // Violent ground-slam impact follow-through
        if (slam > 0.001F) {
            float smash = Mth.sin(slam * Mth.PI);
            this.body.xRot = 0.42F * smash;
            this.rightArm.xRot = Mth.lerp(smash, this.rightArm.xRot, -0.52F);
            this.chainUpper.xRot = -0.42F * smash;
            this.chainLower.xRot = -0.35F * smash;
            this.leftArm.xRot = -0.95F * smash;
        }

        // Heavy melee swing
        if (melee > 0.001F) {
            float arc = Mth.sin(melee * Mth.PI);
            this.body.yRot = Mth.sin(melee * Mth.TWO_PI) * 0.25F;
            this.rightArm.xRot = -1.60F * arc;
            this.rightArm.yRot = -0.42F * arc;
            this.chainUpper.xRot = -0.45F * arc;
            this.chainLower.xRot = -0.30F * arc;
        }

        if (state.deathTime > 0.0F) {
            float d = Math.clamp(safe(state.deathTime) / 18.0F, 0.0F, 1.0F);
            this.head.y += d * 6.0F;
            this.body.y += d * 6.0F;
            this.rightArm.y += d * 6.0F;
            this.leftArm.y += d * 6.0F;
            this.body.xRot += d * 0.85F;
        }
    }

    private static float safe(float v) {
        return Float.isFinite(v) ? v : 0.0F;
    }

    public ModelPart getRightArm() {
        return this.rightArm;
    }

    public ModelPart getChainUpper() {
        return this.chainUpper;
    }

    public ModelPart getFlailHead() {
        return this.flailHead;
    }
}
