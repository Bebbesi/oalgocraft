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

        float slamProgress = 0.0F;
        float swingProgress = 0.0F;
        boolean venting = false;
        if (state instanceof JuggernautAnimState anim) {
            slamProgress = Math.clamp(anim.getSlamProgress(), 0.0F, 1.0F);
            swingProgress = Math.clamp(anim.getMeleeSwingProgress(), 0.0F, 1.0F);
            venting = anim.isPressureVenting();
        }
        setupJuggernautAnim(
                state.ageInTicks,
                state.yRot,
                state.xRot,
                state.walkAnimationPos,
                state.walkAnimationSpeed,
                slamProgress,
                swingProgress,
                venting,
                state.deathTime);
    }

    /**
     * Multi-phase biomechanical kinematics: lumbering stomp stride, overpressurized tank throb,
     * haymaker punch, 3-phase seismic slam (wind-up -> impact smash -> hydraulic recovery), and
     * heavy death collapse.
     */
    public void setupJuggernautAnim(
            float ageInTicks,
            float yRotDeg,
            float xRotDeg,
            float walkPos,
            float walkSpeedRaw,
            float slamProgress,
            float swingProgress,
            boolean venting,
            float deathTime) {
        float age = Float.isFinite(ageInTicks) ? ageInTicks : 0.0F;
        float walkSpeed = Math.clamp(Float.isFinite(walkSpeedRaw) ? walkSpeedRaw : 0.0F, 0.0F, 1.0F);
        float slam = Math.clamp(Float.isFinite(slamProgress) ? slamProgress : 0.0F, 0.0F, 1.0F);
        float swing = Math.clamp(Float.isFinite(swingProgress) ? swingProgress : 0.0F, 0.0F, 1.0F);
        float deathFactor = deathTime > 0.0F ? Math.clamp(deathTime / 18.0F, 0.0F, 1.0F) : 0.0F;
        float aliveScale = 1.0F - deathFactor;

        // 1. Heavy stomping gait: heel-strike impact thud, lateral weight shift & broad shoulder sway
        float stepPhase = walkPos * 0.55F;
        float strideCos = Mth.cos(stepPhase);
        float strideSin = Mth.sin(stepPhase);
        float stride = strideCos * 0.85F * walkSpeed * aliveScale;
        float footPlantThud = strideCos * strideCos;

        this.rightLeg.xRot = stride;
        this.leftLeg.xRot = -stride;
        this.pelvis.y += (footPlantThud * 1.15F - 0.55F) * walkSpeed * aliveScale;
        this.pelvis.x += strideSin * 0.85F * walkSpeed * aliveScale;
        this.pelvis.zRot = strideSin * 0.065F * walkSpeed * aliveScale;
        this.torso.zRot = strideSin * 0.115F * walkSpeed * aliveScale;
        this.torso.yRot = strideCos * 0.155F * walkSpeed * aliveScale;

        // 2. Idle hydraulic breathing + overpressurized back-tank throb & tremor
        float breath = Mth.sin(age * (venting ? 0.28F : 0.09F)) * aliveScale;
        this.pelvis.y += breath * 0.24F;
        this.torso.xRot += (0.06F + footPlantThud * 0.075F * walkSpeed) * aliveScale
                + breath * (venting ? 0.05F : 0.025F);
        float tankPulse = 1.0F + breath * (venting ? 0.075F : 0.022F);
        this.backTanks.xScale = tankPulse;
        this.backTanks.zScale = tankPulse;
        if (venting && aliveScale > 0.05F) {
            this.backTanks.zRot += Mth.sin(age * 1.35F) * 0.032F * aliveScale;
            this.backTanks.xRot += Mth.cos(age * 1.15F) * 0.024F * aliveScale;
        }

        // 3. Stabilized armored head tracking + heavy footfall inertia nod
        float headYaw = Float.isFinite(yRotDeg) ? Math.clamp(yRotDeg, -55.0F, 55.0F) * Mth.DEG_TO_RAD : 0.0F;
        float headPitch = Float.isFinite(xRotDeg) ? Math.clamp(xRotDeg, -30.0F, 30.0F) * Mth.DEG_TO_RAD : 0.0F;
        this.head.yRot = headYaw * aliveScale - this.torso.yRot * 0.45F;
        this.head.xRot = (headPitch + footPlantThud * 0.055F * walkSpeed) * aliveScale;
        this.head.zRot = -this.torso.zRot * 0.45F;

        // 4. Heavy pendulum pile-driver arms & phase-lagged gauntlet forearm flex
        this.rightArm.xRot = -stride * 0.78F - 0.10F * aliveScale;
        this.leftArm.xRot = stride * 0.78F - 0.10F * aliveScale;
        this.rightArm.zRot = (0.12F + Math.max(0.0F, strideSin) * 0.065F * walkSpeed) * aliveScale + breath * 0.03F;
        this.leftArm.zRot = (-0.12F - Math.max(0.0F, -strideSin) * 0.065F * walkSpeed) * aliveScale - breath * 0.03F;
        this.rightForearm.xRot += (-Math.max(0.0F, stride) * 0.28F - 0.08F * walkSpeed) * aliveScale;
        this.leftForearm.xRot += (-Math.max(0.0F, -stride) * 0.28F - 0.08F * walkSpeed) * aliveScale;

        // 5. Crisp two-phase haymaker punch: heavy shoulder windup -> cross-hook drive -> follow-through
        if (swing > 0.001F && aliveScale > 0.05F) {
            if (swing < 0.30F) {
                float wind = Mth.sin((swing / 0.30F) * Mth.HALF_PI) * aliveScale;
                this.torso.yRot += 0.32F * wind;
                this.torso.zRot -= 0.08F * wind;
                this.rightArm.xRot = Mth.lerp(wind, this.rightArm.xRot, 0.42F);
                this.rightArm.zRot += 0.18F * wind;
                this.rightForearm.xRot -= 0.36F * wind;
                this.leftArm.xRot -= 0.32F * wind;
            } else if (swing < 0.68F) {
                float drive = Mth.sin(((swing - 0.30F) / 0.38F) * Mth.HALF_PI) * aliveScale;
                this.torso.yRot += Mth.lerp(drive, 0.32F * aliveScale, -0.56F * aliveScale);
                this.torso.zRot += Mth.lerp(drive, -0.08F * aliveScale, 0.10F * aliveScale);
                this.rightArm.xRot = Mth.lerp(drive, 0.42F * aliveScale, -1.94F * aliveScale);
                this.rightArm.yRot = -0.42F * drive;
                this.rightForearm.xRot = -0.62F * drive;
                this.leftArm.xRot += 0.48F * drive;
            } else {
                float u = (swing - 0.68F) / 0.32F;
                float fade = (1.0F - u * u * (3.0F - 2.0F * u)) * aliveScale;
                this.torso.yRot -= 0.56F * fade;
                this.rightArm.xRot = Mth.lerp(fade, this.rightArm.xRot, -1.94F);
                this.rightArm.yRot = -0.42F * fade;
                this.rightForearm.xRot = Mth.lerp(fade, this.rightForearm.xRot, -0.62F);
                this.leftArm.xRot += 0.48F * fade;
            }
        }

        // 6. 3-Phase Seismic Ground Slam (gated by aliveScale):
        // Phase A [0.00..0.52]: Telegraph rear-back wind-up + vibrating overhead gauntlets
        // Phase B [0.52..0.74]: Explosive seismic downward smash + shockwave impact recoil
        // Phase C [0.74..1.00]: Heavy hydraulic rise back to stance
        if (slam > 0.001F && aliveScale > 0.05F) {
            if (slam < 0.52F) {
                float up = slam / 0.52F;
                float ease = up * up * (3.0F - 2.0F * up) * aliveScale;
                float tremor = Mth.sin(age * 1.45F) * 0.06F * ease;
                this.pelvis.y += ease * 1.6F;
                this.torso.xRot = Mth.lerp(ease, this.torso.xRot, -0.38F);
                this.rightArm.xRot = Mth.lerp(ease, this.rightArm.xRot, -2.95F) + tremor;
                this.leftArm.xRot = Mth.lerp(ease, this.leftArm.xRot, -2.95F) - tremor;
                this.rightArm.zRot = Mth.lerp(ease, this.rightArm.zRot, 0.28F);
                this.leftArm.zRot = Mth.lerp(ease, this.leftArm.zRot, -0.28F);
                this.rightForearm.xRot = -0.48F * ease;
                this.leftForearm.xRot = -0.48F * ease;
                this.head.xRot -= 0.30F * ease;
                this.backTanks.xScale = 1.0F + 0.12F * ease;
                this.backTanks.zScale = 1.0F + 0.12F * ease;
            } else if (slam < 0.74F) {
                float smash = (slam - 0.52F) / 0.22F;
                float impact = Mth.sin(smash * Mth.HALF_PI) * aliveScale;
                float shudder = Mth.sin(smash * Mth.TWO_PI * 2.0F) * 0.08F * (1.0F - smash) * aliveScale;
                this.pelvis.y += Mth.lerp(impact, 1.6F * aliveScale, 4.6F * aliveScale);
                this.torso.xRot = Mth.lerp(impact, -0.38F * aliveScale, 0.68F * aliveScale) + shudder;
                this.rightArm.xRot = Mth.lerp(impact, -2.95F * aliveScale, -0.95F * aliveScale) + shudder;
                this.leftArm.xRot = Mth.lerp(impact, -2.95F * aliveScale, -0.95F * aliveScale) - shudder;
                this.rightArm.zRot = Mth.lerp(impact, 0.28F * aliveScale, 0.12F * aliveScale);
                this.leftArm.zRot = Mth.lerp(impact, -0.28F * aliveScale, -0.12F * aliveScale);
                this.rightForearm.xRot = -0.14F * aliveScale;
                this.leftForearm.xRot = -0.14F * aliveScale;
                this.head.xRot += 0.22F * impact;
            } else {
                float rec = (slam - 0.74F) / 0.26F;
                float smooth = (1.0F - (rec * rec * (3.0F - 2.0F * rec))) * aliveScale;
                this.pelvis.y += smooth * 4.6F;
                this.torso.xRot = Mth.lerp(smooth, this.torso.xRot, 0.68F);
                this.rightArm.xRot = Mth.lerp(smooth, this.rightArm.xRot, -0.95F);
                this.leftArm.xRot = Mth.lerp(smooth, this.leftArm.xRot, -0.95F);
            }
        }

        // 7. Heavy dead-weight collapse onto gauntlets
        if (deathFactor > 0.001F) {
            float ease = deathFactor * deathFactor * (3.0F - 2.0F * deathFactor);
            this.pelvis.y += ease * 7.5F;
            this.torso.xRot += ease * 0.85F;
            this.head.xRot += ease * 0.45F;
            this.rightArm.xRot = Mth.lerp(ease, this.rightArm.xRot, -1.15F);
            this.leftArm.xRot = Mth.lerp(ease, this.leftArm.xRot, -1.15F);
            this.rightLeg.xRot = Mth.lerp(ease, this.rightLeg.xRot, 0.55F);
            this.leftLeg.xRot = Mth.lerp(ease, this.leftLeg.xRot, -0.45F);
        }
    }

    public ModelPart getRightArm() {
        return this.rightArm;
    }

    public ModelPart getLeftArm() {
        return this.leftArm;
    }

    public ModelPart getRightForearm() {
        return this.rightForearm;
    }

    public ModelPart getLeftForearm() {
        return this.leftForearm;
    }

    public ModelPart getPelvis() {
        return this.pelvis;
    }

    public ModelPart getTorso() {
        return this.torso;
    }
}
