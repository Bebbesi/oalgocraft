package com.latexcraft.v2.client.model;

import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.entity.hound.ModMobHoundV2;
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
 * MC 26.4 {@link EntityModel} for {@code latexcraft:abyssal_goo_hound} (128x128 Box UV).
 *
 * <p>Sleek pack-hunting glossy quadrupedal predator with razor rubberized dorsal ridge spines,
 * containment tracker collar, hinged snapping fanged maw, swept-back ears, articulated 2-segment
 * barbed whip tail, and bounding digitigrade gallop / pounce-leap kinematics.
 */
public class AbyssalGooHoundModel<S extends LivingEntityRenderState> extends EntityModel<S> {

    public static final ModelLayerLocation LAYER_LOCATION =
            new ModelLayerLocation(ModIdsV2.id(ModMobHoundV2.ENTITY_ID), "main");

    public static final Identifier TEXTURE_LOCATION =
            ModIdsV2.id("textures/entity/" + ModMobHoundV2.ENTITY_ID + ".png");

    public static final Identifier EMISSIVE_TEXTURE_LOCATION =
            ModIdsV2.id("textures/entity/" + ModMobHoundV2.ENTITY_ID + "_emissive.png");

    public interface HoundAnimState {
        default float getBiteProgress() {
            return 0.0F;
        }

        default float getHowlProgress() {
            return 0.0F;
        }

        default boolean isLeaping() {
            return false;
        }

        default boolean isHunting() {
            return false;
        }
    }

    private final ModelPart rootPart;
    private final ModelPart body;
    private final ModelPart head;
    private final ModelPart jaw;
    private final ModelPart rightEar;
    private final ModelPart leftEar;
    private final ModelPart tailBase;
    private final ModelPart tailTip;
    private final ModelPart frontRightLeg;
    private final ModelPart frontRightLower;
    private final ModelPart frontLeftLeg;
    private final ModelPart frontLeftLower;
    private final ModelPart backRightLeg;
    private final ModelPart backRightLower;
    private final ModelPart backLeftLeg;
    private final ModelPart backLeftLower;

    public AbyssalGooHoundModel(ModelPart root) {
        super(root);
        this.rootPart = root.getChild("root");
        this.body = this.rootPart.getChild("body");
        this.head = this.body.getChild("head");
        this.jaw = this.head.getChild("jaw");
        this.rightEar = this.head.getChild("right_ear");
        this.leftEar = this.head.getChild("left_ear");
        this.tailBase = this.body.getChild("tail_base");
        this.tailTip = this.tailBase.getChild("tail_tip");
        this.frontRightLeg = this.body.getChild("front_right_leg");
        this.frontRightLower = this.frontRightLeg.getChild("front_right_lower");
        this.frontLeftLeg = this.body.getChild("front_left_leg");
        this.frontLeftLower = this.frontLeftLeg.getChild("front_left_lower");
        this.backRightLeg = this.body.getChild("back_right_leg");
        this.backRightLower = this.backRightLeg.getChild("back_right_lower");
        this.backLeftLeg = this.body.getChild("back_left_leg");
        this.backLeftLower = this.backLeftLeg.getChild("back_left_lower");
    }

    public static LayerDefinition createBodyLayer() {
        MeshDefinition mesh = new MeshDefinition();
        PartDefinition rootDef = mesh.getRoot();

        PartDefinition root = rootDef.addOrReplaceChild(
                "root", CubeListBuilder.create(), PartPose.offset(0.0F, 24.0F, 0.0F));

        // Sleek muscular chest, athletic tapered hindquarters, steel collar & 5 spiky dorsal fins
        PartDefinition body = root.addOrReplaceChild(
                "body",
                CubeListBuilder.create()
                        .texOffs(0, 0).addBox(-4.5F, -4.0F, -9.0F, 9.0F, 8.0F, 9.0F, CubeDeformation.NONE)
                        .texOffs(36, 0).addBox(-3.5F, -3.0F, 0.0F, 7.0F, 6.0F, 9.0F, CubeDeformation.NONE)
                        .texOffs(68, 12).addBox(-4.0F, -4.5F, -10.5F, 8.0F, 7.0F, 2.0F, CubeDeformation.NONE)
                        // Swept-back spiky rubberized dorsal ridge spines
                        .texOffs(114, 10).addBox(-1.0F, -8.5F, -8.0F, 2.0F, 5.0F, 4.0F, CubeDeformation.NONE)
                        .texOffs(114, 10).addBox(-1.0F, -8.0F, -3.5F, 2.0F, 5.0F, 4.0F, CubeDeformation.NONE)
                        .texOffs(20, 17).addBox(-1.0F, -6.5F, 0.8F, 2.0F, 4.0F, 3.0F, CubeDeformation.NONE)
                        .texOffs(58, 22).addBox(-1.0F, -5.5F, 4.2F, 2.0F, 3.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -11.0F, 0.0F));

        // Predatory canine head with glowing slit eyes, snout, cheek fins, upper fangs & swept ears
        PartDefinition head = body.addOrReplaceChild(
                "head",
                CubeListBuilder.create()
                        .texOffs(68, 0).addBox(-3.5F, -4.0F, -5.5F, 7.0F, 6.0F, 6.0F, CubeDeformation.NONE)
                        .texOffs(88, 20).addBox(-2.5F, -2.0F, -10.5F, 5.0F, 3.0F, 5.0F, CubeDeformation.NONE)
                        .texOffs(58, 15).addBox(-4.2F, -1.5F, -4.0F, 1.0F, 3.0F, 4.0F, CubeDeformation.NONE)
                        .texOffs(58, 15).mirror(true).addBox(3.2F, -1.5F, -4.0F, 1.0F, 3.0F, 4.0F, CubeDeformation.NONE)
                        .mirror(false)
                        .texOffs(88, 12).addBox(-2.2F, 0.8F, -10.0F, 1.0F, 2.0F, 1.0F, CubeDeformation.NONE)
                        .texOffs(88, 12).addBox(1.2F, 0.8F, -10.0F, 1.0F, 2.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -2.0F, -10.0F));

        head.addOrReplaceChild(
                "right_ear",
                CubeListBuilder.create()
                        .texOffs(114, 19).addBox(-1.0F, -4.5F, -1.0F, 2.0F, 5.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-2.5F, -3.5F, -1.5F, -0.45F, 0.0F, -0.22F));

        head.addOrReplaceChild(
                "left_ear",
                CubeListBuilder.create()
                        .texOffs(114, 19).mirror(true).addBox(-1.0F, -4.5F, -1.0F, 2.0F, 5.0F, 2.0F, CubeDeformation.NONE)
                        .mirror(false),
                PartPose.offsetAndRotation(2.5F, -3.5F, -1.5F, -0.45F, 0.0F, 0.22F));

        // Hinged lower jaw with glowing maw inner tongue & fangs
        head.addOrReplaceChild(
                "jaw",
                CubeListBuilder.create()
                        .texOffs(0, 17).addBox(-2.0F, 0.0F, -6.0F, 4.0F, 2.0F, 6.0F, CubeDeformation.NONE)
                        .texOffs(88, 12).addBox(-1.8F, -1.2F, -5.4F, 1.0F, 2.0F, 1.0F, CubeDeformation.NONE)
                        .texOffs(88, 12).addBox(0.8F, -1.2F, -5.4F, 1.0F, 2.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, 0.8F, -4.2F, 0.14F, 0.0F, 0.0F));

        // Articulated 2-segment whip tail with barbed razor fin
        PartDefinition tailBase = body.addOrReplaceChild(
                "tail_base",
                CubeListBuilder.create()
                        .texOffs(94, 0).addBox(-1.5F, -1.5F, 0.0F, 3.0F, 3.0F, 7.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, -1.8F, 8.5F, 0.26F, 0.0F, 0.0F));

        tailBase.addOrReplaceChild(
                "tail_tip",
                CubeListBuilder.create()
                        .texOffs(94, 10).addBox(-1.0F, -1.0F, 0.0F, 2.0F, 2.0F, 8.0F, CubeDeformation.NONE)
                        .texOffs(36, 15).addBox(-0.5F, -3.0F, 2.5F, 1.0F, 4.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, 0.0F, 6.5F, 0.22F, 0.0F, 0.0F));

        // 4 Jointed digitigrade predator legs
        addLeg(body, "front_right_leg", "front_right_lower", -4.0F, 0.0F, -6.5F, false, 0.12F, -0.22F);
        addLeg(body, "front_left_leg", "front_left_lower", 4.0F, 0.0F, -6.5F, true, 0.12F, -0.22F);
        addLeg(body, "back_right_leg", "back_right_lower", -3.4F, 0.0F, 6.2F, false, -0.18F, 0.24F);
        addLeg(body, "back_left_leg", "back_left_lower", 3.4F, 0.0F, 6.2F, true, -0.18F, 0.24F);

        return LayerDefinition.create(mesh, 128, 128);
    }

    private static void addLeg(
            PartDefinition body,
            String upperName,
            String lowerName,
            float x,
            float y,
            float z,
            boolean mirror,
            float upperPitch,
            float lowerPitch) {
        PartDefinition upper = body.addOrReplaceChild(
                upperName,
                CubeListBuilder.create()
                        .texOffs(114, 0).mirror(mirror).addBox(-1.5F, -1.0F, -2.0F, 3.0F, 6.0F, 4.0F, CubeDeformation.NONE)
                        .mirror(false),
                PartPose.offsetAndRotation(x, y, z, upperPitch, 0.0F, 0.0F));

        upper.addOrReplaceChild(
                lowerName,
                CubeListBuilder.create()
                        .texOffs(48, 15).mirror(mirror).addBox(-1.0F, 0.0F, -1.5F, 2.0F, 6.0F, 3.0F, CubeDeformation.NONE)
                        .texOffs(68, 21).mirror(mirror).addBox(-1.5F, 4.5F, -2.8F, 3.0F, 2.0F, 4.0F, CubeDeformation.NONE)
                        .mirror(false),
                PartPose.offsetAndRotation(0.0F, 4.5F, 0.0F, lowerPitch, 0.0F, 0.0F));
    }

    @Override
    public void setupAnim(S state) {
        this.resetPose();

        float biteProgress = 0.0F;
        float howlProgress = 0.0F;
        boolean leaping = false;
        boolean hunting = false;
        if (state instanceof HoundAnimState anim) {
            biteProgress = Math.clamp(anim.getBiteProgress(), 0.0F, 1.0F);
            howlProgress = Math.clamp(anim.getHowlProgress(), 0.0F, 1.0F);
            leaping = anim.isLeaping();
            hunting = anim.isHunting();
        }
        setupHoundAnim(
                state.ageInTicks,
                state.yRot,
                state.xRot,
                state.walkAnimationPos,
                state.walkAnimationSpeed,
                biteProgress,
                howlProgress,
                leaping,
                hunting,
                state.deathTime);
    }

    /**
     * Multi-phase predator hound kinematics: low pack-hunt stalk/sprint crouch, bounding gallop,
     * mid-air pounce lunge stretch, jaw-snap bite, pack-rally howl, and death collapse.
     */
    public void setupHoundAnim(
            float ageInTicks,
            float yRotDeg,
            float xRotDeg,
            float walkPos,
            float walkSpeedRaw,
            float biteProgress,
            float howlProgress,
            boolean leaping,
            boolean hunting,
            float deathTime) {
        float age = Float.isFinite(ageInTicks) ? ageInTicks : 0.0F;
        float walkSpeed = Math.clamp(Float.isFinite(walkSpeedRaw) ? walkSpeedRaw : 0.0F, 0.0F, 1.0F);
        float bite = Math.clamp(Float.isFinite(biteProgress) ? biteProgress : 0.0F, 0.0F, 1.0F);
        float howl = Math.clamp(Float.isFinite(howlProgress) ? howlProgress : 0.0F, 0.0F, 1.0F);
        float deathFactor = deathTime > 0.0F ? Math.clamp(deathTime / 16.0F, 0.0F, 1.0F) : 0.0F;
        float aliveScale = 1.0F - deathFactor;

        // Smooth pack-hunt crouch factor (hunting locks full stalk crouch; sprinting blends smoothly)
        float stalkBlend = hunting ? 1.0F : Math.clamp((walkSpeed - 0.46F) / 0.28F, 0.0F, 1.0F);
        float activeStalk = stalkBlend * aliveScale;

        // 1. Sinuous predator head, torso & tail S-curve weave + idle pant breathing
        float idleBreath = Mth.sin(age * 0.16F) * aliveScale;
        float weavePhase = age * (0.16F + stalkBlend * 0.10F) + walkPos * 0.38F;
        float bodyYawWave = Mth.sin(weavePhase) * (0.045F + walkSpeed * 0.085F + stalkBlend * 0.045F) * aliveScale;
        float bodyRollWave = Mth.cos(weavePhase) * (0.032F + walkSpeed * 0.072F) * aliveScale;
        float headWeave = Mth.sin(weavePhase + 0.85F) * (0.075F + stalkBlend * 0.060F + walkSpeed * 0.060F) * aliveScale;

        this.body.y += idleBreath * 0.22F;
        this.body.yRot += bodyYawWave;
        this.body.zRot += bodyRollWave;

        float headYaw = Float.isFinite(yRotDeg) ? Math.clamp(yRotDeg, -60.0F, 60.0F) * Mth.DEG_TO_RAD : 0.0F;
        float headPitch = Float.isFinite(xRotDeg) ? Math.clamp(xRotDeg, -35.0F, 35.0F) * Mth.DEG_TO_RAD : 0.0F;
        this.head.yRot = headYaw * aliveScale - bodyYawWave * 0.55F + headWeave;
        this.head.xRot = headPitch * aliveScale + idleBreath * 0.035F;
        this.head.zRot = -bodyRollWave * 0.55F + Mth.cos(age * 0.11F) * 0.055F * aliveScale;
        this.jaw.xRot += (0.05F + idleBreath * 0.05F) * aliveScale;

        float earTwitch = Math.max(0.0F, Mth.sin(age * 0.095F) - 0.84F) * 1.9F * aliveScale;
        this.rightEar.zRot -= earTwitch;
        this.leftEar.zRot += earTwitch * 0.72F;

        // 2. Grounded low pack-hunt crouch posture (knee/hock flexion prevents paw floor-clip)
        if (activeStalk > 0.01F && !leaping) {
            this.body.y += 1.55F * activeStalk;
            this.body.xRot += 0.08F * activeStalk;
            this.head.y -= 0.45F * activeStalk;
            this.head.xRot -= 0.12F * activeStalk;
            this.rightEar.xRot -= 0.34F * activeStalk;
            this.leftEar.xRot -= 0.34F * activeStalk;
            this.tailBase.xRot -= 0.18F * activeStalk;
            this.frontRightLeg.xRot -= 0.28F * activeStalk;
            this.frontLeftLeg.xRot -= 0.28F * activeStalk;
            this.frontRightLower.xRot += 0.34F * activeStalk;
            this.frontLeftLower.xRot += 0.34F * activeStalk;
            this.backRightLeg.xRot += 0.26F * activeStalk;
            this.backLeftLeg.xRot += 0.26F * activeStalk;
            this.backRightLower.xRot -= 0.26F * activeStalk;
            this.backLeftLower.xRot -= 0.26F * activeStalk;
        }

        // 3. Bounding predator gallop vs mid-air pounce lunge stretch
        if (leaping && aliveScale > 0.05F) {
            this.body.xRot = -0.26F * aliveScale;
            this.body.y -= 1.6F * aliveScale;
            this.frontRightLeg.xRot = -1.12F * aliveScale;
            this.frontLeftLeg.xRot = -1.02F * aliveScale;
            this.frontRightLower.xRot = 0.38F * aliveScale;
            this.frontLeftLower.xRot = 0.38F * aliveScale;
            this.backRightLeg.xRot = 1.02F * aliveScale;
            this.backLeftLeg.xRot = 1.12F * aliveScale;
            this.backRightLower.xRot = -0.38F * aliveScale;
            this.backLeftLower.xRot = -0.38F * aliveScale;
            this.tailBase.xRot = -0.18F * aliveScale;
            this.tailTip.xRot = -0.12F * aliveScale;
            this.jaw.xRot += 0.58F * aliveScale;
            this.rightEar.xRot -= 0.42F * aliveScale;
            this.leftEar.xRot -= 0.42F * aliveScale;
        } else {
            float gallop = walkPos * (0.72F + stalkBlend * 0.08F);
            float strideAmp = (1.15F + stalkBlend * 0.13F) * walkSpeed * aliveScale;
            float fRight = Mth.cos(gallop) * strideAmp;
            float fLeft = Mth.cos(gallop + 0.55F) * strideAmp;
            float bRight = Mth.cos(gallop + Mth.PI) * strideAmp;
            float bLeft = Mth.cos(gallop + Mth.PI + 0.55F) * strideAmp;

            this.frontRightLeg.xRot += fRight;
            this.frontLeftLeg.xRot += fLeft;
            this.backRightLeg.xRot += bRight;
            this.backLeftLeg.xRot += bLeft;

            this.frontRightLower.xRot += Math.max(0.0F, -fRight) * 0.58F;
            this.frontLeftLower.xRot += Math.max(0.0F, -fLeft) * 0.58F;
            this.backRightLower.xRot -= Math.max(0.0F, bRight) * 0.48F;
            this.backLeftLower.xRot -= Math.max(0.0F, bLeft) * 0.48F;

            this.body.xRot += Mth.sin(gallop) * 0.14F * walkSpeed * aliveScale;
            this.body.y += Mth.cos(gallop) * 0.95F * walkSpeed * aliveScale;
        }

        // 4. Sinuous 2-segment whip-tail S-curve counterbalance (yaw + delayed pitch undulation)
        float tailAmp = (0.30F + walkSpeed * 0.26F + stalkBlend * 0.08F) * aliveScale;
        this.tailBase.yRot = Mth.sin(weavePhase - 0.85F) * tailAmp;
        this.tailTip.yRot = Mth.sin(weavePhase - 1.75F) * (tailAmp * 1.42F);
        this.tailBase.xRot += Mth.cos(weavePhase * 0.75F) * 0.11F * aliveScale;
        this.tailTip.xRot += Mth.cos(weavePhase * 0.75F - 0.95F) * 0.16F * aliveScale;

        // 5. Crisp predatory bite lunge & snap
        if (bite > 0.001F && aliveScale > 0.05F) {
            float snap = Mth.sin(bite * Mth.PI) * aliveScale;
            float thrust = Mth.sin(Math.clamp(bite * 1.15F, 0.0F, 1.0F) * Mth.PI) * aliveScale;
            this.head.z -= thrust * 2.6F;
            this.head.xRot += snap * 0.22F;
            this.jaw.xRot += snap * 0.84F;
            this.rightEar.xRot -= snap * 0.38F;
            this.leftEar.xRot -= snap * 0.38F;
            this.body.xRot += thrust * 0.08F;
        }

        // 6. Pack-rally bark / howl arc
        if (howl > 0.001F && aliveScale > 0.05F) {
            float h = Mth.sin(howl * Mth.PI) * aliveScale;
            this.head.xRot = Mth.lerp(h, this.head.xRot, -0.74F);
            this.jaw.xRot += h * 0.68F;
            this.rightEar.xRot -= h * 0.48F;
            this.leftEar.xRot -= h * 0.48F;
            this.tailBase.xRot += h * 0.38F;
            this.tailTip.xRot += h * 0.22F;
        }

        // 7. Smooth death collapse onto flank
        if (deathFactor > 0.001F) {
            float ease = deathFactor * deathFactor * (3.0F - 2.0F * deathFactor);
            this.body.y += ease * 6.5F;
            this.body.zRot += ease * 1.15F;
            this.jaw.xRot += ease * 0.32F;
            this.tailBase.xRot -= ease * 0.45F;
        }
    }

    public ModelPart getBody() {
        return this.body;
    }

    public ModelPart getHead() {
        return this.head;
    }

    public ModelPart getJaw() {
        return this.jaw;
    }

    public ModelPart getTailBase() {
        return this.tailBase;
    }

    public ModelPart getTailTip() {
        return this.tailTip;
    }
}
