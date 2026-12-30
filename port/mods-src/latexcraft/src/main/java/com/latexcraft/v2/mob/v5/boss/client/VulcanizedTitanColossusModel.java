package com.latexcraft.v2.mob.v5.boss.client;

import com.latexcraft.v2.mob.v5.boss.VulcanizedTitanColossusMath;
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
 * MC 26.4 colossal 4.2-block siege titan model for {@code latexcraft:vulcanized_titan_colossus}
 * (128x128 non-overlapping Box UV, zero Z-fighting, zero per-frame allocations).
 *
 * <p>Anatomy grounded at {@code Y = 24.0} and towering to {@code Y = -43.0} ({@code 67px = 4.19}
 * blocks): armored pelvis &amp; 3-segment hydraulic tread legs, vaulted basalt-and-chrome chest with
 * glowing molten amber furnace core, twin dorsal smokestacks, armored chrome siege helm with
 * molten visor, giant telescoping hydraulic piston fists, and <b>4 articulated 3-segment magma-pipe
 * tether tendrils (12 bones)</b>.
 */
public class VulcanizedTitanColossusModel extends EntityModel<VulcanizedTitanColossusRenderState> {

    public static final ModelLayerLocation LAYER_LOCATION =
            new ModelLayerLocation(Identifier.fromNamespaceAndPath("latexcraft", "vulcanized_titan_colossus"), "main");
    public static final Identifier TEXTURE_LOCATION =
            Identifier.fromNamespaceAndPath("latexcraft", "textures/entity/v5/vulcanized_titan_colossus.png");
    public static final Identifier EMISSIVE_TEXTURE_LOCATION =
            Identifier.fromNamespaceAndPath("latexcraft", "textures/entity/v5/vulcanized_titan_colossus_emissive.png");

    private static final String[] TENDRIL_NAMES = {"tendril_ul", "tendril_ur", "tendril_ll", "tendril_lr"};

    private final ModelPart pelvis;
    private final ModelPart legLeft;
    private final ModelPart shinLeft;
    private final ModelPart legRight;
    private final ModelPart shinRight;
    private final ModelPart torso;
    private final ModelPart head;
    private final ModelPart stackLeft;
    private final ModelPart stackRight;
    private final ModelPart armLeft;
    private final ModelPart forearmLeft;
    private final ModelPart fistLeft;
    private final ModelPart armRight;
    private final ModelPart forearmRight;
    private final ModelPart fistRight;

    // 4 articulated 3-segment magma-pipe tether tendrils = 12 bones
    private final ModelPart[] tendrilSeg0 = new ModelPart[4];
    private final ModelPart[] tendrilSeg1 = new ModelPart[4];
    private final ModelPart[] tendrilSeg2 = new ModelPart[4];

    public VulcanizedTitanColossusModel(ModelPart root) {
        super(root);
        this.pelvis = root.getChild("pelvis");
        this.legLeft = this.pelvis.getChild("leg_left");
        this.shinLeft = this.legLeft.getChild("shin_left");
        this.legRight = this.pelvis.getChild("leg_right");
        this.shinRight = this.legRight.getChild("shin_right");

        this.torso = this.pelvis.getChild("torso");
        this.head = this.torso.getChild("head");
        this.stackLeft = this.torso.getChild("stack_left");
        this.stackRight = this.torso.getChild("stack_right");

        this.armLeft = this.torso.getChild("arm_left");
        this.forearmLeft = this.armLeft.getChild("forearm_left");
        this.fistLeft = this.forearmLeft.getChild("fist_left");

        this.armRight = this.torso.getChild("arm_right");
        this.forearmRight = this.armRight.getChild("forearm_right");
        this.fistRight = this.forearmRight.getChild("fist_right");

        for (int i = 0; i < 4; i++) {
            String tn = TENDRIL_NAMES[i];
            this.tendrilSeg0[i] = this.torso.getChild(tn + "_s0");
            this.tendrilSeg1[i] = this.tendrilSeg0[i].getChild(tn + "_s1");
            this.tendrilSeg2[i] = this.tendrilSeg1[i].getChild(tn + "_s2");
        }
    }

    public static LayerDefinition createBodyLayer() {
        MeshDefinition mesh = new MeshDefinition();
        PartDefinition root = mesh.getRoot();

        // Pelvis at Y=0.0 -> legs extend +4 + 9 + 8 + 3 = 24.0 exact floor contact!
        PartDefinition pelvis = root.addOrReplaceChild(
                "pelvis",
                CubeListBuilder.create()
                        .texOffs(0, 0).addBox(-8.0F, -4.0F, -6.0F, 16.0F, 8.0F, 12.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.0F, 0.0F));

        // Heavy 3-segment hydraulic tread legs
        addTitanLeg(pelvis, "leg_left", "shin_left", "foot_left", 5.5F);
        addTitanLeg(pelvis, "leg_right", "shin_right", "foot_right", -5.5F);

        // Colossal vaulted basalt-and-chrome chest + protruding molten amber furnace core + dorsal reactor pack
        PartDefinition torso = pelvis.addOrReplaceChild(
                "torso",
                CubeListBuilder.create()
                        .texOffs(0, 33).addBox(-11.0F, -22.0F, -8.0F, 22.0F, 22.0F, 16.0F, CubeDeformation.NONE)
                        .texOffs(76, 33).addBox(-5.0F, -16.0F, -10.0F, 10.0F, 12.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(76, 47).addBox(-8.0F, -19.0F, 8.0F, 16.0F, 16.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -4.0F, 0.0F));

        // Twin dorsal pressure smokestacks rising to Y=-43.0 (67px = 4.19 blocks tall!)
        torso.addOrReplaceChild(
                "stack_left",
                CubeListBuilder.create()
                        .texOffs(0, 71).addBox(-2.5F, -14.0F, -2.5F, 5.0F, 14.0F, 5.0F, CubeDeformation.NONE)
                        .texOffs(20, 71).addBox(-3.0F, -17.0F, -3.0F, 6.0F, 3.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(7.5F, -22.0F, 5.0F, -0.08F, 0.0F, 0.08F));

        torso.addOrReplaceChild(
                "stack_right",
                CubeListBuilder.create()
                        .texOffs(0, 71).addBox(-2.5F, -14.0F, -2.5F, 5.0F, 14.0F, 5.0F, CubeDeformation.NONE)
                        .texOffs(20, 71).addBox(-3.0F, -17.0F, -3.0F, 6.0F, 3.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-7.5F, -22.0F, 5.0F, -0.08F, 0.0F, -0.08F));

        // Armored chrome siege helm + dorsal crest + articulated jaw vent
        torso.addOrReplaceChild(
                "head",
                CubeListBuilder.create()
                        .texOffs(44, 71).addBox(-5.0F, -10.0F, -5.0F, 10.0F, 10.0F, 10.0F, CubeDeformation.NONE)
                        .texOffs(84, 71).addBox(-2.0F, -13.0F, -4.0F, 4.0F, 3.0F, 7.0F, CubeDeformation.NONE)
                        .texOffs(106, 71).addBox(-4.0F, -4.0F, -6.0F, 8.0F, 4.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -22.0F, -3.0F));

        // Giant hydraulic piston arms & telescoping pile-driver fists
        addHydraulicArm(torso, "arm_left", "forearm_left", "fist_left", true);
        addHydraulicArm(torso, "arm_right", "forearm_right", "fist_right", false);

        // 4 articulated 3-segment magma-pipe tether tendrils (12 bones) emerging from dorsal reactor pack
        addMagmaTendril(torso, "tendril_ul", 5.5F, -16.0F, 13.0F, 0.35F, 0.42F);
        addMagmaTendril(torso, "tendril_ur", -5.5F, -16.0F, 13.0F, 0.35F, -0.42F);
        addMagmaTendril(torso, "tendril_ll", 5.5F, -8.0F, 13.0F, -0.18F, 0.56F);
        addMagmaTendril(torso, "tendril_lr", -5.5F, -8.0F, 13.0F, -0.18F, -0.56F);

        return LayerDefinition.create(mesh, 128, 128);
    }

    private static void addTitanLeg(
            PartDefinition pelvis, String legName, String shinName, String footName, float xOff) {
        PartDefinition leg = pelvis.addOrReplaceChild(
                legName,
                CubeListBuilder.create()
                        .texOffs(56, 0).addBox(-3.5F, 0.0F, -3.5F, 7.0F, 9.0F, 7.0F, CubeDeformation.NONE),
                PartPose.offset(xOff, 4.0F, 0.0F));

        PartDefinition shin = leg.addOrReplaceChild(
                shinName,
                CubeListBuilder.create()
                        .texOffs(84, 0).addBox(-4.0F, 0.0F, -4.0F, 8.0F, 8.0F, 8.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 9.0F, 0.0F));

        shin.addOrReplaceChild(
                footName,
                CubeListBuilder.create()
                        .texOffs(0, 20).addBox(-4.5F, 0.0F, -6.0F, 9.0F, 3.0F, 10.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 8.0F, 0.0F));
    }

    private static void addHydraulicArm(
            PartDefinition torso, String armName, String forearmName, String fistName, boolean left) {
        float anchorX = left ? 11.5F : -11.5F;
        float pauldronMinX = left ? 0.0F : -8.0F;
        float upperMinX = left ? 1.0F : -7.0F;
        float forearmX = left ? 4.0F : -4.0F;

        PartDefinition arm = torso.addOrReplaceChild(
                armName,
                CubeListBuilder.create()
                        .texOffs(0, 91).addBox(pauldronMinX, -5.0F, -6.0F, 8.0F, 8.0F, 12.0F, CubeDeformation.NONE)
                        .texOffs(40, 91).addBox(upperMinX, 3.0F, -3.0F, 6.0F, 10.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offset(anchorX, -18.5F, 0.0F));

        PartDefinition forearm = arm.addOrReplaceChild(
                forearmName,
                CubeListBuilder.create()
                        .texOffs(64, 91).addBox(-2.5F, 0.0F, -2.5F, 5.0F, 5.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offset(forearmX, 13.0F, 0.0F));

        forearm.addOrReplaceChild(
                fistName,
                CubeListBuilder.create()
                        .texOffs(84, 91).addBox(-4.5F, 0.0F, -4.5F, 9.0F, 10.0F, 9.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 5.0F, 0.0F));
    }

    private static void addMagmaTendril(
            PartDefinition torso, String prefix, float x, float y, float z, float xRot, float yRot) {
        PartDefinition s0 = torso.addOrReplaceChild(
                prefix + "_s0",
                CubeListBuilder.create()
                        .texOffs(0, 111).addBox(-2.0F, -2.0F, 0.0F, 4.0F, 4.0F, 8.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(x, y, z, xRot, yRot, 0.0F));

        PartDefinition s1 = s0.addOrReplaceChild(
                prefix + "_s1",
                CubeListBuilder.create()
                        .texOffs(24, 111).addBox(-1.5F, -1.5F, 0.0F, 3.0F, 3.0F, 8.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, 0.0F, 8.0F, -0.32F, 0.0F, 0.0F));

        s1.addOrReplaceChild(
                prefix + "_s2",
                CubeListBuilder.create()
                        .texOffs(46, 111).addBox(-1.0F, -1.0F, 0.0F, 2.0F, 2.0F, 7.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, 0.0F, 8.0F, -0.28F, 0.0F, 0.0F));
    }

    @Override
    public void setupAnim(VulcanizedTitanColossusRenderState state) {
        super.setupAnim(state);
        this.resetPose();

        float age = Float.isFinite(state.ageInTicks) ? state.ageInTicks : 0.0F;
        float walkPos = Float.isFinite(state.walkAnimationPos) ? state.walkAnimationPos : 0.0F;
        float walkSpeed = Float.isFinite(state.walkAnimationSpeed)
                ? Math.clamp(state.walkAnimationSpeed, 0.0F, 1.0F)
                : 0.0F;
        float deathFactor = state.deathTime > 0.0F ? Math.clamp(state.deathTime / 20.0F, 0.0F, 1.0F) : 0.0F;
        float alive = 1.0F - deathFactor;

        boolean meltdown = state.bossPhase >= VulcanizedTitanColossusMath.PHASE_2_MELTDOWN;
        float headYaw = Float.isFinite(state.yRot)
                ? Math.clamp(state.yRot, -45.0F, 45.0F) * Mth.DEG_TO_RAD * 0.72F
                : 0.0F;
        float headPitch = Float.isFinite(state.xRot)
                ? Math.clamp(state.xRot, -25.0F, 25.0F) * Mth.DEG_TO_RAD * 0.55F
                : 0.0F;
        this.head.yRot = headYaw * alive;
        this.head.xRot = headPitch * alive;

        // Heavy siege stomp walk gait + furnace breathing heave
        float gait = walkPos * 0.48F;
        float stride = Mth.cos(gait) * 0.46F * walkSpeed * alive;
        float breath = Mth.sin(age * (meltdown ? 0.22F : 0.11F)) * alive;

        this.pelvis.y += Math.abs(Mth.sin(gait)) * -0.95F * walkSpeed * alive;
        this.torso.xRot += 0.05F * alive + breath * 0.035F;
        this.torso.zRot += Mth.sin(gait) * 0.065F * walkSpeed * alive;

        this.legLeft.xRot += stride;
        this.legRight.xRot -= stride;
        this.shinLeft.xRot += Math.max(0.0F, stride) * 0.48F;
        this.shinRight.xRot += Math.max(0.0F, -stride) * 0.48F;

        this.armLeft.xRot -= stride * 0.72F;
        this.armRight.xRot += stride * 0.72F;
        this.forearmLeft.xRot -= 0.16F * alive;
        this.forearmRight.xRot -= 0.16F * alive;

        // Smokestack pressure tremor (stronger during Phase 2 Meltdown!)
        float stackJitter = (meltdown ? 0.045F : 0.015F) * Mth.sin(age * 0.75F) * alive;
        this.stackLeft.zRot += stackJitter;
        this.stackRight.zRot -= stackJitter;

        // 4 Articulated 3-Segment Magma-Pipe Tether Tendrils (12 bones, multi-harmonic kinematics!)
        float waveSpeed = meltdown ? 0.28F : 0.15F;
        float waveAmp = (meltdown ? 0.26F : 0.15F) * alive;
        for (int i = 0; i < 4; i++) {
            float sideSign = (i % 2 == 0) ? 1.0F : -1.0F;
            float phase = age * waveSpeed + i * 1.35F;
            this.tendrilSeg0[i].xRot += Mth.sin(phase) * waveAmp * 0.75F;
            this.tendrilSeg0[i].yRot += sideSign * Mth.cos(phase * 0.8F) * waveAmp * 0.60F;

            this.tendrilSeg1[i].xRot += Mth.sin(phase - 0.85F) * waveAmp * 1.10F;
            this.tendrilSeg1[i].yRot += sideSign * Mth.cos(phase * 0.8F - 0.7F) * waveAmp * 0.85F;

            this.tendrilSeg2[i].xRot += Mth.sin(phase - 1.65F) * waveAmp * 1.35F;
            this.tendrilSeg2[i].yRot += sideSign * Mth.cos(phase * 0.8F - 1.4F) * waveAmp * 1.05F;
        }

        // Alternating melee piston haymaker
        float punch = Float.isFinite(state.punchProgress)
                ? Math.clamp(state.punchProgress, 0.0F, 1.0F) * alive
                : 0.0F;
        if (punch > 0.001F && state.attackState == VulcanizedTitanColossusMath.ATTACK_IDLE) {
            float swing = Mth.sin(punch * Mth.PI);
            ModelPart activeArm = state.punchLeft ? this.armLeft : this.armRight;
            ModelPart activeFist = state.punchLeft ? this.fistLeft : this.fistRight;
            float sign = state.punchLeft ? 1.0F : -1.0F;
            activeArm.xRot -= 1.45F * swing;
            activeFist.y += 2.2F * swing; // hydraulic piston extension!
            this.torso.yRot += sign * 0.24F * swing;
        }

        // Boss Special Attack Animations
        float prog = Float.isFinite(state.attackProgress)
                ? Math.clamp(state.attackProgress, 0.0F, 1.0F) * alive
                : 0.0F;
        if (prog > 0.001F && state.attackState != VulcanizedTitanColossusMath.ATTACK_IDLE) {
            if (state.attackState == VulcanizedTitanColossusMath.ATTACK_FISSURE_SLAM) {
                float raise = prog < 0.48F ? (prog / 0.48F) : Math.max(0.0F, 1.0F - (prog - 0.48F) / 0.14F);
                float impact = prog >= 0.48F
                        ? Mth.sin(Math.clamp((prog - 0.48F) / 0.52F, 0.0F, 1.0F) * Mth.PI)
                        : 0.0F;
                this.torso.xRot += -0.30F * raise + 0.48F * impact;
                this.armLeft.xRot = -2.35F * raise + 0.65F * impact;
                this.armRight.xRot = -2.35F * raise + 0.65F * impact;
                this.fistLeft.y += 3.2F * impact;
                this.fistRight.y += 3.2F * impact;
            } else if (state.attackState == VulcanizedTitanColossusMath.ATTACK_MOLTEN_SHOCKWAVE) {
                float flare = Mth.sin(prog * Mth.PI);
                this.torso.xRot -= 0.22F * flare;
                this.armLeft.zRot -= 1.15F * flare;
                this.armRight.zRot += 1.15F * flare;
                this.fistLeft.y += 1.8F * flare;
                this.fistRight.y += 1.8F * flare;
            } else if (state.attackState == VulcanizedTitanColossusMath.ATTACK_MELTDOWN_RINGS) {
                float pulse = Math.abs(Mth.sin(prog * Mth.PI * 3.0F));
                this.torso.xRot += 0.26F * pulse - 0.12F;
                this.armLeft.xRot = -1.65F * (1.0F - pulse) + 0.55F * pulse;
                this.armRight.xRot = -1.65F * (1.0F - pulse) + 0.55F * pulse;
                this.fistLeft.y += 2.8F * pulse;
                this.fistRight.y += 2.8F * pulse;
            }
        }

        // Massive titan collapse on death
        if (deathFactor > 0.001F) {
            float ease = deathFactor * deathFactor * (3.0F - 2.0F * deathFactor);
            this.pelvis.y += 11.5F * ease;
            this.torso.xRot += 0.72F * ease;
            this.armLeft.xRot -= 0.95F * ease;
            this.armRight.xRot -= 0.95F * ease;
            this.head.xRot += 0.45F * ease;
        }
    }
}
