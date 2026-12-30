package com.latexcraft.v2.client.model;

import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.entity.drone.client.LatexDroneRenderState;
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
import net.minecraft.util.Mth;

/**
 * Upgraded MC 26.4 EntityModel for {@code latexcraft:latex_drone} (industrial containment drone,
 * 128x128 non-overlapping Box UV with twin comm-antennae, pressurized dorsal latex tank, armored
 * pauldrons, and dual patrol-cyan / alert-crimson emissive visor &amp; tank layer support).
 */
public class LatexDroneModel<S extends LivingEntityRenderState> extends EntityModel<S> {
    public static final ModelLayerLocation LAYER_LOCATION =
            new ModelLayerLocation(ModIdsV2.id(ModIdsV2.LATEX_DRONE), "main");

    private final ModelPart rootPart;
    private final ModelPart pelvis;
    private final ModelPart torso;
    private final ModelPart head;
    private final ModelPart coreTank;
    private final ModelPart rightVent;
    private final ModelPart leftVent;
    private final ModelPart rightArm;
    private final ModelPart rightForearm;
    private final ModelPart rightClawOuter;
    private final ModelPart rightClawInner;
    private final ModelPart leftArm;
    private final ModelPart leftForearm;
    private final ModelPart leftClawOuter;
    private final ModelPart leftClawInner;
    private final ModelPart rightLeg;
    private final ModelPart rightShin;
    private final ModelPart rightFoot;
    private final ModelPart leftLeg;
    private final ModelPart leftShin;
    private final ModelPart leftFoot;

    public LatexDroneModel(ModelPart root) {
        super(root);
        this.rootPart = root.getChild("root");
        this.pelvis = this.rootPart.getChild("pelvis");
        this.torso = this.pelvis.getChild("torso");
        this.head = this.torso.getChild("head");
        this.coreTank = this.torso.getChild("core_tank");
        this.rightVent = this.torso.getChild("right_vent");
        this.leftVent = this.torso.getChild("left_vent");
        this.rightArm = this.torso.getChild("right_arm");
        this.rightForearm = this.rightArm.getChild("right_forearm");
        this.rightClawOuter = this.rightForearm.getChild("right_claw_outer");
        this.rightClawInner = this.rightForearm.getChild("right_claw_inner");
        this.leftArm = this.torso.getChild("left_arm");
        this.leftForearm = this.leftArm.getChild("left_forearm");
        this.leftClawOuter = this.leftForearm.getChild("left_claw_outer");
        this.leftClawInner = this.leftForearm.getChild("left_claw_inner");
        this.rightLeg = this.pelvis.getChild("right_leg");
        this.rightShin = this.rightLeg.getChild("right_shin");
        this.rightFoot = this.rightShin.getChild("right_foot");
        this.leftLeg = this.pelvis.getChild("left_leg");
        this.leftShin = this.leftLeg.getChild("left_shin");
        this.leftFoot = this.leftShin.getChild("left_foot");
    }

    public static LayerDefinition createBodyLayer() {
        MeshDefinition meshdefinition = new MeshDefinition();
        PartDefinition partdefinition = meshdefinition.getRoot();

        PartDefinition partRoot = partdefinition.addOrReplaceChild("root",
                CubeListBuilder.create(),
                PartPose.offset(0.0F, 24.0F, 0.0F));

        PartDefinition partPelvis = partRoot.addOrReplaceChild("pelvis",
                CubeListBuilder.create()
                        .texOffs(0, 0).addBox(-3.0F, -2.0F, -2.0F, 6.0F, 3.0F, 4.0F, CubeDeformation.NONE)
                        .texOffs(22, 0).addBox(-2.0F, -1.5F, -2.8F, 4.0F, 3.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -13.0F, 0.0F));

        PartDefinition partTorso = partPelvis.addOrReplaceChild("torso",
                CubeListBuilder.create()
                        .texOffs(34, 0).addBox(-4.0F, -9.0F, -2.5F, 8.0F, 9.0F, 5.0F, CubeDeformation.NONE)
                        .texOffs(62, 0).addBox(-3.0F, -8.5F, -3.6F, 6.0F, 6.0F, 1.0F, CubeDeformation.NONE)
                        .texOffs(78, 0).addBox(-5.0F, -10.0F, -3.0F, 10.0F, 2.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -2.0F, 0.0F));

        partTorso.addOrReplaceChild("right_vent",
                CubeListBuilder.create()
                        .texOffs(0, 16).addBox(-1.5F, -3.0F, -2.0F, 3.0F, 4.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-5.5F, -9.5F, 0.0F, 0.0F, 0.0F, 0.2094F));

        partTorso.addOrReplaceChild("left_vent",
                CubeListBuilder.create()
                        .texOffs(16, 16).addBox(-1.5F, -3.0F, -2.0F, 3.0F, 4.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(5.5F, -9.5F, 0.0F, 0.0F, 0.0F, -0.2094F));

        partTorso.addOrReplaceChild("core_tank",
                CubeListBuilder.create()
                        .texOffs(34, 16).addBox(-3.0F, -3.5F, 0.0F, 6.0F, 7.0F, 4.0F, CubeDeformation.NONE)
                        .texOffs(56, 16).addBox(-3.0F, -4.2F, -0.3F, 6.0F, 1.0F, 5.0F, new CubeDeformation(0.2F))
                        .texOffs(80, 16).addBox(-3.0F, 3.2F, -0.3F, 6.0F, 1.0F, 5.0F, new CubeDeformation(0.2F))
                        .texOffs(104, 16).addBox(-3.6F, -4.0F, -1.0F, 1.0F, 4.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(112, 16).addBox(2.6F, -4.0F, -1.0F, 1.0F, 4.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -5.0F, 2.5F));

        partTorso.addOrReplaceChild("head",
                CubeListBuilder.create()
                        .texOffs(0, 30).addBox(-2.0F, -1.5F, -2.0F, 4.0F, 2.0F, 4.0F, CubeDeformation.NONE)
                        .texOffs(18, 30).addBox(-3.0F, -5.0F, -3.0F, 6.0F, 5.0F, 6.0F, CubeDeformation.NONE)
                        .texOffs(44, 30).addBox(-2.0F, -5.6F, -3.25F, 4.0F, 1.0F, 6.0F, CubeDeformation.NONE)
                        .texOffs(66, 30).addBox(-3.0F, -4.0F, -3.7F, 6.0F, 3.0F, 1.0F, new CubeDeformation(0.1F))
                        .texOffs(82, 30).addBox(-3.8F, -4.0F, -1.5F, 1.0F, 3.0F, 3.0F, CubeDeformation.NONE)
                        .texOffs(92, 30).addBox(2.8F, -4.0F, -1.5F, 1.0F, 3.0F, 3.0F, CubeDeformation.NONE)
                        .texOffs(102, 30).addBox(-3.6F, -7.8F, 0.2F, 1.0F, 4.0F, 1.0F, CubeDeformation.NONE)
                        .texOffs(108, 30).addBox(2.6F, -7.8F, 0.2F, 1.0F, 4.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -10.0F, 0.0F));

        PartDefinition partRightArm = partTorso.addOrReplaceChild("right_arm",
                CubeListBuilder.create()
                        .texOffs(0, 44).addBox(-1.5F, -1.5F, -1.5F, 3.0F, 3.0F, 3.0F, new CubeDeformation(0.25F))
                        .texOffs(14, 44).addBox(-1.5F, 1.0F, -1.5F, 3.0F, 5.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-5.5F, -8.0F, 0.0F, -0.1396F, 0.0F, 0.1047F));

        PartDefinition partRightForearm = partRightArm.addOrReplaceChild("right_forearm",
                CubeListBuilder.create()
                        .texOffs(28, 44).addBox(-1.5F, 0.0F, -1.5F, 3.0F, 5.0F, 3.0F, CubeDeformation.NONE)
                        .texOffs(42, 44).addBox(-1.5F, 4.5F, -1.5F, 3.0F, 1.0F, 3.0F, new CubeDeformation(0.25F)),
                PartPose.offsetAndRotation(0.0F, 6.0F, 0.0F, -0.384F, 0.0F, 0.0F));

        partRightForearm.addOrReplaceChild("right_claw_outer",
                CubeListBuilder.create()
                        .texOffs(56, 44).addBox(-0.6F, 0.0F, -1.0F, 1.0F, 4.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-0.9F, 5.0F, 0.0F, 0.0F, 0.0F, -0.2094F));

        partRightForearm.addOrReplaceChild("right_claw_inner",
                CubeListBuilder.create()
                        .texOffs(64, 44).addBox(-0.4F, 0.0F, -1.0F, 1.0F, 4.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.9F, 5.0F, 0.0F, 0.0F, 0.0F, 0.2094F));

        PartDefinition partLeftArm = partTorso.addOrReplaceChild("left_arm",
                CubeListBuilder.create()
                        .texOffs(0, 56).addBox(-1.5F, -1.5F, -1.5F, 3.0F, 3.0F, 3.0F, new CubeDeformation(0.25F))
                        .texOffs(14, 56).addBox(-1.5F, 1.0F, -1.5F, 3.0F, 5.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(5.5F, -8.0F, 0.0F, -0.1396F, 0.0F, -0.1047F));

        PartDefinition partLeftForearm = partLeftArm.addOrReplaceChild("left_forearm",
                CubeListBuilder.create()
                        .texOffs(28, 56).addBox(-1.5F, 0.0F, -1.5F, 3.0F, 5.0F, 3.0F, CubeDeformation.NONE)
                        .texOffs(42, 56).addBox(-1.5F, 4.5F, -1.5F, 3.0F, 1.0F, 3.0F, new CubeDeformation(0.25F)),
                PartPose.offsetAndRotation(0.0F, 6.0F, 0.0F, -0.384F, 0.0F, 0.0F));

        partLeftForearm.addOrReplaceChild("left_claw_outer",
                CubeListBuilder.create()
                        .texOffs(56, 56).addBox(-0.4F, 0.0F, -1.0F, 1.0F, 4.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.9F, 5.0F, 0.0F, 0.0F, 0.0F, 0.2094F));

        partLeftForearm.addOrReplaceChild("left_claw_inner",
                CubeListBuilder.create()
                        .texOffs(64, 56).addBox(-0.6F, 0.0F, -1.0F, 1.0F, 4.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-0.9F, 5.0F, 0.0F, 0.0F, 0.0F, -0.2094F));

        PartDefinition partRightLeg = partPelvis.addOrReplaceChild("right_leg",
                CubeListBuilder.create()
                        .texOffs(0, 68).addBox(-1.5F, 0.0F, -2.0F, 3.0F, 6.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-2.5F, 0.0F, 0.0F, -0.2793F, 0.0F, 0.0F));

        PartDefinition partRightShin = partRightLeg.addOrReplaceChild("right_shin",
                CubeListBuilder.create()
                        .texOffs(16, 68).addBox(-1.0F, 0.0F, -1.5F, 2.0F, 6.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, 6.0F, 0.0F, 0.5934F, 0.0F, 0.0F));

        partRightShin.addOrReplaceChild("right_foot",
                CubeListBuilder.create()
                        .texOffs(28, 68).addBox(-1.5F, -0.5F, -2.5F, 3.0F, 2.0F, 5.0F, CubeDeformation.NONE)
                        .texOffs(46, 68).addBox(-1.5F, 0.5F, -4.0F, 3.0F, 1.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, 5.5F, 0.0F, -0.3142F, 0.0F, 0.0F));

        PartDefinition partLeftLeg = partPelvis.addOrReplaceChild("left_leg",
                CubeListBuilder.create()
                        .texOffs(60, 68).addBox(-1.5F, 0.0F, -2.0F, 3.0F, 6.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(2.5F, 0.0F, 0.0F, -0.2793F, 0.0F, 0.0F));

        PartDefinition partLeftShin = partLeftLeg.addOrReplaceChild("left_shin",
                CubeListBuilder.create()
                        .texOffs(76, 68).addBox(-1.0F, 0.0F, -1.5F, 2.0F, 6.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, 6.0F, 0.0F, 0.5934F, 0.0F, 0.0F));

        partLeftShin.addOrReplaceChild("left_foot",
                CubeListBuilder.create()
                        .texOffs(88, 68).addBox(-1.5F, -0.5F, -2.5F, 3.0F, 2.0F, 5.0F, CubeDeformation.NONE)
                        .texOffs(106, 68).addBox(-1.5F, 0.5F, -4.0F, 3.0F, 1.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, 5.5F, 0.0F, -0.3142F, 0.0F, 0.0F));

        return LayerDefinition.create(meshdefinition, 128, 128);
    }

    @Override
    public void setupAnim(S state) {
        super.setupAnim(state);
        this.resetPose();

        float age = Float.isFinite(state.ageInTicks) ? state.ageInTicks : 0.0F;
        float walkPos = Float.isFinite(state.walkAnimationPos) ? state.walkAnimationPos : 0.0F;
        float walkSpeed = Float.isFinite(state.walkAnimationSpeed)
                ? Math.clamp(state.walkAnimationSpeed, 0.0F, 1.0F)
                : 0.0F;
        float deathFactor = state.deathTime > 0.0F
                ? Math.clamp(state.deathTime / 18.0F, 0.0F, 1.0F)
                : 0.0F;
        float aliveScale = 1.0F - deathFactor;

        boolean alert = state instanceof LatexDroneRenderState droneState && droneState.scannerAlert;
        boolean charging = state instanceof LatexDroneRenderState droneState && droneState.spitCharging;
        float chargeProg = state instanceof LatexDroneRenderState droneState
                && Float.isFinite(droneState.spitChargeProgress)
                ? Math.clamp(droneState.spitChargeProgress, 0.0F, 1.0F) * aliveScale
                : 0.0F;
        if (charging && chargeProg < 0.2F) {
            chargeProg = 0.25F * aliveScale;
        }

        // 1. Head tracking + crisp optical visor scanner sweep (locks rigid during combat alert)
        float headYaw = Float.isFinite(state.yRot) ? Math.clamp(state.yRot, -55.0F, 55.0F) * Mth.DEG_TO_RAD : 0.0F;
        float headPitch = Float.isFinite(state.xRot) ? Math.clamp(state.xRot, -35.0F, 35.0F) * Mth.DEG_TO_RAD : 0.0F;
        float sweep = alert ? 0.0F : Mth.sin(age * 0.075F) * 0.14F * (1.0F - walkSpeed);
        this.head.yRot = (headYaw + sweep) * aliveScale;
        this.head.xRot = headPitch * aliveScale;

        // 2. Idle hydraulic hum, combat forward-lean & vent vibration
        float idlePulse = Mth.sin(age * (alert ? 0.22F : 0.12F)) * aliveScale;
        this.pelvis.y += idlePulse * 0.35F + Math.abs(Mth.sin(walkPos * 0.6662F)) * 0.75F * walkSpeed * aliveScale;
        this.torso.xRot += 0.04F * idlePulse + (0.12F * walkSpeed + (alert ? 0.08F : 0.0F)) * aliveScale;
        this.torso.zRot += Mth.sin(walkPos * 0.6662F) * 0.04F * walkSpeed * aliveScale;
        this.rightVent.zRot += idlePulse * (alert ? 0.06F : 0.03F);
        this.leftVent.zRot -= idlePulse * (alert ? 0.06F : 0.03F);
        this.coreTank.xRot += idlePulse * 0.025F;

        // 3. Digitigrade armored leg stride
        float legSwing = Mth.cos(walkPos * 0.6662F) * 0.78F * walkSpeed * aliveScale;
        this.rightLeg.xRot += legSwing;
        this.leftLeg.xRot -= legSwing;
        this.rightShin.xRot -= Math.max(0.0F, -legSwing) * 0.65F;
        this.leftShin.xRot -= Math.max(0.0F, legSwing) * 0.65F;
        this.rightFoot.xRot -= legSwing * 0.35F;
        this.leftFoot.xRot += legSwing * 0.35F;

        // 4. Articulated hydraulic arm swing + alert defensive guard + spit-charge brace telegraph
        float armSwing = Mth.cos(walkPos * 0.6662F + Mth.PI) * 0.65F * walkSpeed * aliveScale;
        float guardLift = alert ? -0.26F * aliveScale : 0.0F;
        this.rightArm.xRot += armSwing + idlePulse * 0.05F + guardLift - chargeProg * 0.72F;
        this.leftArm.xRot -= armSwing - idlePulse * 0.05F - guardLift + chargeProg * 0.72F;
        this.rightForearm.xRot -= (0.12F * walkSpeed + 0.04F * idlePulse) * aliveScale + chargeProg * 0.25F;
        this.leftForearm.xRot -= (0.12F * walkSpeed - 0.04F * idlePulse) * aliveScale + chargeProg * 0.25F;

        float pincerGrip = ((0.08F + 0.06F * Mth.sin(age * 0.18F)) + 0.12F * walkSpeed) * aliveScale;
        float chargeFlare = chargeProg * 0.38F;
        this.rightClawOuter.zRot += chargeFlare - pincerGrip;
        this.rightClawInner.zRot -= chargeFlare - pincerGrip;
        this.leftClawOuter.zRot -= chargeFlare - pincerGrip;
        this.leftClawInner.zRot += chargeFlare - pincerGrip;

        if (chargeProg > 0.02F) {
            this.torso.xRot -= 0.10F * chargeProg;
            this.coreTank.xRot += 0.08F * chargeProg + Mth.sin(age * 0.9F) * 0.03F * chargeProg;
        }

        // 5. Kinetic strike / containment lunge recoil when active
        if (state.ticksSinceKineticHitFeedback > 0.0F && aliveScale > 0.05F) {
            float strike = Math.clamp(state.ticksSinceKineticHitFeedback / 10.0F, 0.0F, 1.0F);
            applyAttackProgress((1.0F - strike) * aliveScale);
        }

        // 6. Mechanical power-down death collapse
        if (deathFactor > 0.001F) {
            float ease = deathFactor * deathFactor * (3.0F - 2.0F * deathFactor);
            this.pelvis.y += 6.0F * ease;
            this.torso.xRot += 0.58F * ease;
            this.head.xRot += 0.62F * ease;
            this.rightArm.xRot -= 0.45F * ease;
            this.leftArm.xRot -= 0.45F * ease;
            this.rightArm.zRot += 0.42F * ease;
            this.leftArm.zRot -= 0.42F * ease;
            this.rightClawOuter.zRot += 0.42F * ease;
            this.rightClawInner.zRot -= 0.42F * ease;
            this.leftClawOuter.zRot -= 0.42F * ease;
            this.leftClawInner.zRot += 0.42F * ease;
        }
    }

    /**
     * Optional explicit attack-lunge pose helper (progress in {@code [0, 1]}) for custom
     * render states driving containment claw grab / melee swipe animations.
     */
    public void applyAttackProgress(float progress) {
        float p = Math.clamp(progress, 0.0F, 1.0F);
        float lunge = Mth.sin(p * Mth.PI);
        this.torso.xRot += 0.24F * lunge;
        this.rightArm.xRot -= 1.15F * lunge;
        this.leftArm.xRot -= 0.95F * lunge;
        this.rightForearm.xRot -= 0.35F * lunge;
        this.leftForearm.xRot -= 0.35F * lunge;
        this.rightClawOuter.zRot += 0.35F * lunge;
        this.rightClawInner.zRot -= 0.35F * lunge;
        this.leftClawOuter.zRot -= 0.35F * lunge;
        this.leftClawInner.zRot += 0.35F * lunge;
    }
}
