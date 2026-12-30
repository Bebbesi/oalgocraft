package com.latexcraft.v2.mob.v3.boss.client;

import com.latexcraft.v2.mob.v3.boss.ChromeArchitectWardenMath;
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
 * MC 26.4 {@link EntityModel} for Citadel Boss 3: {@code latexcraft:chrome_architect_warden}
 * (~3.2 blocks tall, non-overlapping {@code 128x128} Box-UV atlas + fullbright cyan emissive
 * {@code EyesLayer}).
 *
 * <p>Architecture:
 * <ul>
 *   <li>Armored obsidian-and-chrome chassis with recessed pulsing {@code reactor_core}</li>
 *   <li>Angular visor helm with brushed chrome crown crest &amp; twin com-antennae</li>
 *   <li>Articulated heavy pauldrons &amp; twin split-rail energy-arc arm cannons</li>
 *   <li>Articulated thigh/shin/sabaton mecha legs grounded flush at {@code Y = 24.0}</li>
 *   <li><b>4 articulated 3-segment back-mounted mechanical tether-tentacles</b> (12 articulated
 *       tentacle bones with segmented power rings &amp; glowing plasma pincer claws)</li>
 * </ul>
 */
public class ChromeArchitectWardenModel extends EntityModel<ChromeArchitectWardenRenderState> {

    public static final ModelLayerLocation LAYER_LOCATION = new ModelLayerLocation(
            Identifier.fromNamespaceAndPath("latexcraft", ChromeArchitectWardenMath.ENTITY_ID),
            "main");

    public static final Identifier TEXTURE = Identifier.fromNamespaceAndPath(
            "latexcraft", "textures/entity/v3/chrome_architect_warden.png");

    public static final Identifier EMISSIVE_TEXTURE = Identifier.fromNamespaceAndPath(
            "latexcraft", "textures/entity/v3/chrome_architect_warden_emissive.png");

    private final ModelPart rootPart;
    private final ModelPart pelvis;
    private final ModelPart torso;
    private final ModelPart reactorCore;
    private final ModelPart head;
    private final ModelPart rightShoulder;
    private final ModelPart rightCannon;
    private final ModelPart leftShoulder;
    private final ModelPart leftCannon;
    private final ModelPart rightLeg;
    private final ModelPart rightShin;
    private final ModelPart leftLeg;
    private final ModelPart leftShin;

    // 4 articulated back-mounted mechanical tether-tentacles (3 segments each = 12 bones!)
    private final ModelPart[] tetherBase;
    private final ModelPart[] tetherMid;
    private final ModelPart[] tetherTip;

    private static final String[] TETHER_NAMES = {
            "tether_tr", "tether_tl", "tether_br", "tether_bl"
    };
    private static final float[] TETHER_SIGN = {-1.0F, 1.0F, -1.0F, 1.0F};
    private static final boolean[] TETHER_IS_UPPER = {true, true, false, false};

    public ChromeArchitectWardenModel(ModelPart root) {
        super(root);
        this.rootPart = root.getChild("root");
        this.pelvis = this.rootPart.getChild("pelvis");
        this.torso = this.pelvis.getChild("torso");
        this.reactorCore = this.torso.getChild("reactor_core");
        this.head = this.torso.getChild("head");
        this.rightShoulder = this.torso.getChild("right_shoulder");
        this.rightCannon = this.rightShoulder.getChild("right_cannon");
        this.leftShoulder = this.torso.getChild("left_shoulder");
        this.leftCannon = this.leftShoulder.getChild("left_cannon");
        this.rightLeg = this.pelvis.getChild("right_leg");
        this.rightShin = this.rightLeg.getChild("right_shin");
        this.leftLeg = this.pelvis.getChild("left_leg");
        this.leftShin = this.leftLeg.getChild("left_shin");

        this.tetherBase = new ModelPart[4];
        this.tetherMid = new ModelPart[4];
        this.tetherTip = new ModelPart[4];
        for (int i = 0; i < 4; i++) {
            String prefix = TETHER_NAMES[i];
            this.tetherBase[i] = this.torso.getChild(prefix + "_base");
            this.tetherMid[i] = this.tetherBase[i].getChild(prefix + "_mid");
            this.tetherTip[i] = this.tetherMid[i].getChild(prefix + "_tip");
        }
    }

    public static LayerDefinition createBodyLayer() {
        MeshDefinition mesh = new MeshDefinition();
        PartDefinition rootDef = mesh.getRoot();

        PartDefinition root = rootDef.addOrReplaceChild(
                "root", CubeListBuilder.create(), PartPose.offset(0.0F, 24.0F, 0.0F));

        // Pelvis & armored hip skirts (strictly disjoint boxes, 0 Z-fighting)
        PartDefinition pelvis = root.addOrReplaceChild(
                "pelvis",
                CubeListBuilder.create()
                        .texOffs(76, 38).addBox(-7.0F, -3.0F, -5.0F, 14.0F, 6.0F, 10.0F, CubeDeformation.NONE)
                        .texOffs(0, 86).addBox(-3.0F, -2.0F, -6.0F, 6.0F, 4.0F, 1.0F, CubeDeformation.NONE)
                        .texOffs(104, 0).addBox(-9.0F, -2.0F, -4.0F, 2.0F, 5.0F, 8.0F, CubeDeformation.NONE)
                        .texOffs(104, 0).mirror(true).addBox(7.0F, -2.0F, -4.0F, 2.0F, 5.0F, 8.0F, CubeDeformation.NONE)
                        .mirror(false),
                PartPose.offset(0.0F, -20.0F, 0.0F));

        // Towering armored obsidian-and-chrome torso + spinal tether manifold
        PartDefinition torso = pelvis.addOrReplaceChild(
                "torso",
                CubeListBuilder.create()
                        .texOffs(0, 0).addBox(-10.0F, -16.0F, -6.0F, 20.0F, 16.0F, 12.0F, CubeDeformation.NONE)
                        .texOffs(104, 25).addBox(-10.0F, -15.0F, -8.0F, 6.0F, 10.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(104, 25).mirror(true).addBox(4.0F, -15.0F, -8.0F, 6.0F, 10.0F, 2.0F, CubeDeformation.NONE)
                        .mirror(false)
                        .texOffs(0, 74).addBox(-6.0F, -18.0F, -5.0F, 12.0F, 2.0F, 10.0F, CubeDeformation.NONE)
                        .texOffs(0, 28).addBox(-8.0F, -15.0F, 6.0F, 16.0F, 13.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -3.0F, 0.0F));

        // Pulsing recessed Architect Prime Core reactor
        torso.addOrReplaceChild(
                "reactor_core",
                CubeListBuilder.create()
                        .texOffs(40, 28).addBox(-3.5F, -3.5F, -1.5F, 7.0F, 7.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -10.0F, -6.5F));

        // Angular armored visor head with chrome crest fin & twin antennae
        torso.addOrReplaceChild(
                "head",
                CubeListBuilder.create()
                        .texOffs(64, 20).addBox(-5.0F, -8.0F, -5.0F, 10.0F, 8.0F, 10.0F, CubeDeformation.NONE)
                        .texOffs(96, 82).addBox(-5.5F, -6.0F, -7.0F, 11.0F, 3.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(0, 61).addBox(-1.5F, -11.0F, -5.0F, 3.0F, 3.0F, 10.0F, CubeDeformation.NONE)
                        .texOffs(120, 25).addBox(-6.0F, -10.0F, 0.0F, 1.0F, 6.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(120, 25).mirror(true).addBox(5.0F, -10.0F, 0.0F, 1.0F, 6.0F, 2.0F, CubeDeformation.NONE)
                        .mirror(false),
                PartPose.offset(0.0F, -18.0F, -1.0F));

        // Right articulated shoulder + twin-rail energy-arc arm cannon
        PartDefinition rightShoulder = torso.addOrReplaceChild(
                "right_shoulder",
                CubeListBuilder.create()
                        .texOffs(64, 0).addBox(-7.0F, -5.0F, -6.0F, 8.0F, 8.0F, 12.0F, CubeDeformation.NONE)
                        .texOffs(72, 82).addBox(-6.0F, -8.0F, -4.0F, 4.0F, 3.0F, 8.0F, CubeDeformation.NONE)
                        .texOffs(30, 55).addBox(-5.0F, 3.0F, -3.5F, 6.0F, 8.0F, 7.0F, CubeDeformation.NONE),
                PartPose.offset(-11.0F, -13.0F, 0.0F));

        rightShoulder.addOrReplaceChild(
                "right_cannon",
                CubeListBuilder.create()
                        .texOffs(40, 38).addBox(-4.0F, 0.0F, -5.0F, 8.0F, 7.0F, 10.0F, CubeDeformation.NONE)
                        .texOffs(44, 82).addBox(-3.0F, 7.0F, -4.0F, 6.0F, 4.0F, 8.0F, CubeDeformation.NONE)
                        .texOffs(56, 55).addBox(-2.0F, 11.0F, -4.0F, 4.0F, 5.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(56, 55).addBox(-2.0F, 11.0F, 2.0F, 4.0F, 5.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(30, 45).addBox(-1.5F, 11.0F, -1.0F, 3.0F, 4.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-2.0F, 11.0F, 0.0F, -0.32F, 0.0F, 0.0F));

        // Left articulated shoulder + mirrored twin-rail energy-arc arm cannon
        PartDefinition leftShoulder = torso.addOrReplaceChild(
                "left_shoulder",
                CubeListBuilder.create()
                        .texOffs(64, 0).mirror(true).addBox(-1.0F, -5.0F, -6.0F, 8.0F, 8.0F, 12.0F, CubeDeformation.NONE)
                        .texOffs(72, 82).mirror(true).addBox(2.0F, -8.0F, -4.0F, 4.0F, 3.0F, 8.0F, CubeDeformation.NONE)
                        .texOffs(30, 55).mirror(true).addBox(-1.0F, 3.0F, -3.5F, 6.0F, 8.0F, 7.0F, CubeDeformation.NONE)
                        .mirror(false),
                PartPose.offset(11.0F, -13.0F, 0.0F));

        leftShoulder.addOrReplaceChild(
                "left_cannon",
                CubeListBuilder.create()
                        .texOffs(40, 38).mirror(true).addBox(-4.0F, 0.0F, -5.0F, 8.0F, 7.0F, 10.0F, CubeDeformation.NONE)
                        .texOffs(44, 82).mirror(true).addBox(-3.0F, 7.0F, -4.0F, 6.0F, 4.0F, 8.0F, CubeDeformation.NONE)
                        .texOffs(56, 55).mirror(true).addBox(-2.0F, 11.0F, -4.0F, 4.0F, 5.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(56, 55).mirror(true).addBox(-2.0F, 11.0F, 2.0F, 4.0F, 5.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(30, 45).mirror(true).addBox(-1.5F, 11.0F, -1.0F, 3.0F, 4.0F, 2.0F, CubeDeformation.NONE)
                        .mirror(false),
                PartPose.offsetAndRotation(2.0F, 11.0F, 0.0F, -0.32F, 0.0F, 0.0F));

        // Heavy articulated mecha legs (20px pelvis - 3px hip - 8px thigh - 9px shin/foot = exact Y=24.0 floor!)
        PartDefinition rightLeg = pelvis.addOrReplaceChild(
                "right_leg",
                CubeListBuilder.create()
                        .texOffs(0, 45).addBox(-3.5F, 0.0F, -4.0F, 7.0F, 8.0F, 8.0F, CubeDeformation.NONE),
                PartPose.offset(-5.0F, 3.0F, 0.0F));

        rightLeg.addOrReplaceChild(
                "right_shin",
                CubeListBuilder.create()
                        .texOffs(76, 54).addBox(-4.0F, 0.0F, -4.0F, 8.0F, 7.0F, 8.0F, CubeDeformation.NONE)
                        .texOffs(56, 62).addBox(-3.0F, -1.0F, -6.0F, 6.0F, 4.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(56, 69).addBox(-4.5F, 7.0F, -6.0F, 9.0F, 2.0F, 11.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 8.0F, 0.0F));

        PartDefinition leftLeg = pelvis.addOrReplaceChild(
                "left_leg",
                CubeListBuilder.create()
                        .texOffs(0, 45).mirror(true).addBox(-3.5F, 0.0F, -4.0F, 7.0F, 8.0F, 8.0F, CubeDeformation.NONE)
                        .mirror(false),
                PartPose.offset(5.0F, 3.0F, 0.0F));

        leftLeg.addOrReplaceChild(
                "left_shin",
                CubeListBuilder.create()
                        .texOffs(76, 54).mirror(true).addBox(-4.0F, 0.0F, -4.0F, 8.0F, 7.0F, 8.0F, CubeDeformation.NONE)
                        .texOffs(56, 62).mirror(true).addBox(-3.0F, -1.0F, -6.0F, 6.0F, 4.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(56, 69).mirror(true).addBox(-4.5F, 7.0F, -6.0F, 9.0F, 2.0F, 11.0F, CubeDeformation.NONE)
                        .mirror(false),
                PartPose.offset(0.0F, 8.0F, 0.0F));

        // 4 Back-Mounted Articulated Mechanical Tether-Tentacles (12 bones total: base -> mid -> tip)
        float[][] tetherOffsets = {
                {-5.5F, -13.0F, 10.0F, 0.55F, -0.90F, 0.55F, -0.65F, 0.45F, -0.50F},
                { 5.5F, -13.0F, 10.0F, 0.55F,  0.90F, 0.55F,  0.65F, 0.45F,  0.50F},
                {-5.5F,  -6.0F, 10.0F, -0.18F, -1.10F, 0.32F, -0.65F, 0.28F, -0.45F},
                { 5.5F,  -6.0F, 10.0F, -0.18F,  1.10F, 0.32F,  0.65F, 0.28F,  0.45F}
        };

        for (int i = 0; i < 4; i++) {
            String prefix = TETHER_NAMES[i];
            float[] cfg = tetherOffsets[i];
            PartDefinition base = torso.addOrReplaceChild(
                    prefix + "_base",
                    CubeListBuilder.create()
                            .texOffs(96, 69).addBox(-2.0F, -2.0F, 0.0F, 4.0F, 4.0F, 9.0F, CubeDeformation.NONE),
                    PartPose.offsetAndRotation(cfg[0], cfg[1], cfg[2], cfg[3], cfg[4], 0.0F));

            PartDefinition mid = base.addOrReplaceChild(
                    prefix + "_mid",
                    CubeListBuilder.create()
                            .texOffs(104, 13).addBox(-1.5F, -1.5F, 0.0F, 3.0F, 3.0F, 9.0F, CubeDeformation.NONE),
                    PartPose.offsetAndRotation(0.0F, 0.0F, 9.0F, cfg[5], cfg[6], 0.0F));

            mid.addOrReplaceChild(
                    prefix + "_tip",
                    CubeListBuilder.create()
                            .texOffs(108, 54).addBox(-2.0F, -2.0F, 0.0F, 4.0F, 4.0F, 4.0F, CubeDeformation.NONE)
                            .texOffs(108, 62).addBox(-1.5F, -2.5F, 4.0F, 3.0F, 1.0F, 5.0F, CubeDeformation.NONE)
                            .texOffs(108, 62).addBox(-1.5F, 1.5F, 4.0F, 3.0F, 1.0F, 5.0F, CubeDeformation.NONE),
                    PartPose.offsetAndRotation(0.0F, 0.0F, 9.0F, cfg[7], cfg[8], 0.0F));
        }

        return LayerDefinition.create(mesh, 128, 128);
    }

    @Override
    public void setupAnim(ChromeArchitectWardenRenderState state) {
        this.resetPose();

        float age = safeFinite(state.ageInTicks, 0.0F);
        float walkPos = safeFinite(state.walkAnimationPos, 0.0F);
        float walkSpeed = Math.clamp(safeFinite(state.walkAnimationSpeed, 0.0F), 0.0F, 1.0F);
        float yRot = Math.clamp(safeFinite(state.yRot, 0.0F), -60.0F, 60.0F) * Mth.DEG_TO_RAD;
        float xRot = Math.clamp(safeFinite(state.xRot, 0.0F), -35.0F, 35.0F) * Mth.DEG_TO_RAD;
        float overdrive = Math.clamp(safeFinite(state.overdriveIntensity, 0.0F), 0.0F, 1.0F);
        float atkProg = Math.clamp(safeFinite(state.attackProgress, 0.0F), 0.0F, 1.0F);
        float sweepOffset = Math.clamp(safeFinite(state.beamSweepOffsetRad, 0.0F), -1.2F, 1.2F);
        float deathTime = Math.max(0.0F, safeFinite(state.deathTime, 0.0F));

        // 1. Head visor tracking + subtle overdrive servo hum
        this.head.yRot = yRot;
        this.head.xRot = xRot + Mth.sin(age * (0.09F + overdrive * 0.22F)) * (0.025F + overdrive * 0.02F);

        // 2. Heavy stomping mecha walk + articulated knee bend
        float stridePhase = walkPos * 0.52F;
        float legSwing = Mth.cos(stridePhase) * 0.68F * walkSpeed;
        this.rightLeg.xRot = legSwing;
        this.leftLeg.xRot = -legSwing;
        this.rightShin.xRot = Math.max(0.0F, -Mth.sin(stridePhase)) * 0.55F * walkSpeed;
        this.leftShin.xRot = Math.max(0.0F, Mth.sin(stridePhase)) * 0.55F * walkSpeed;
        this.pelvis.y += Math.abs(Mth.sin(stridePhase)) * 1.15F * walkSpeed;
        this.torso.zRot = Mth.sin(stridePhase) * 0.055F * walkSpeed;
        this.torso.yRot = Mth.cos(stridePhase) * 0.085F * walkSpeed;

        // 3. Reactor core throb & chassis idle breathing (accelerates strongly in Phase 2 Overdrive)
        float pulseFreq = 0.11F + overdrive * 0.26F;
        float pulse = Mth.sin(age * pulseFreq);
        this.torso.xRot = 0.04F + pulse * (0.022F + overdrive * 0.032F);
        float coreScale = 1.0F + pulse * (0.045F + overdrive * 0.095F);
        this.reactorCore.xScale = coreScale;
        this.reactorCore.yScale = coreScale;
        this.reactorCore.zScale = 1.0F + pulse * (0.05F + overdrive * 0.12F);

        // 4. Default arm cannon carriage (counter-swing with heavy stride)
        this.rightShoulder.xRot = -legSwing * 0.55F - 0.18F;
        this.leftShoulder.xRot = legSwing * 0.55F - 0.18F;
        this.rightShoulder.zRot = 0.10F + overdrive * 0.08F + pulse * 0.025F;
        this.leftShoulder.zRot = -0.10F - overdrive * 0.08F - pulse * 0.025F;
        this.rightCannon.xRot = -0.34F - overdrive * 0.12F;
        this.leftCannon.xRot = -0.34F - overdrive * 0.12F;

        // 5. Attack-specific twin-cannon & torso kinematics
        if (state.attackState == ChromeArchitectWardenMath.ATTACK_ARC_BEAM && atkProg > 0.001F) {
            float raiseEnv = Mth.sin(Math.min(1.0F, atkProg * 1.15F) * Mth.PI);
            float aimLift = Math.max(0.72F, raiseEnv);
            // Raise BOTH twin energy-arc arm cannons straight ahead and sweep smoothly across the target cone!
            this.torso.yRot += sweepOffset * 0.55F;
            this.rightShoulder.xRot = -1.28F * aimLift;
            this.leftShoulder.xRot = -1.28F * aimLift;
            this.rightShoulder.yRot = sweepOffset * 0.45F - 0.10F;
            this.leftShoulder.yRot = sweepOffset * 0.45F + 0.10F;
            float recoil = atkProg > 0.45F ? Mth.sin(age * 1.4F) * 0.08F : 0.0F;
            this.rightCannon.xRot = -0.25F + recoil;
            this.leftCannon.xRot = -0.25F - recoil;
        } else if (state.attackState == ChromeArchitectWardenMath.ATTACK_KNOCKBACK_SLAM && atkProg > 0.001F) {
            if (atkProg < 0.58F) {
                float windup = atkProg / 0.58F;
                float eased = windup * windup;
                this.torso.xRot -= 0.24F * eased;
                this.rightShoulder.xRot = -2.35F * eased;
                this.leftShoulder.xRot = -2.35F * eased;
                this.rightCannon.xRot = -0.55F * eased;
                this.leftCannon.xRot = -0.55F * eased;
            } else {
                float impactT = (atkProg - 0.58F) / 0.42F;
                float smash = 1.0F - impactT;
                this.torso.xRot += 0.42F * smash;
                this.pelvis.y += 2.2F * smash;
                this.rightShoulder.xRot = -0.35F - 0.55F * impactT;
                this.leftShoulder.xRot = -0.35F - 0.55F * impactT;
                this.rightCannon.xRot = -0.10F;
                this.leftCannon.xRot = -0.10F;
            }
        } else if (state.attackState == ChromeArchitectWardenMath.ATTACK_OVERLOAD_PULSE && atkProg > 0.001F) {
            float flare = Mth.sin(atkProg * Mth.PI);
            this.torso.xRot -= 0.18F * flare;
            this.rightShoulder.zRot = 0.72F * flare + 0.15F;
            this.leftShoulder.zRot = -0.72F * flare - 0.15F;
            this.rightShoulder.xRot = -0.75F * flare;
            this.leftShoulder.xRot = -0.75F * flare;
            this.reactorCore.xScale = 1.0F + 0.28F * flare;
            this.reactorCore.yScale = 1.0F + 0.28F * flare;
        }

        // 6. 4 Articulated 3-Segment Mechanical Tether-Tentacles (multi-harmonic travelling wave!)
        float waveFreq = 0.12F + overdrive * 0.18F;
        float waveAmp = 0.14F + overdrive * 0.15F;
        float attackFlare = state.attackState != ChromeArchitectWardenMath.ATTACK_IDLE
                ? Mth.sin(atkProg * Mth.PI) * 0.34F
                : 0.0F;

        for (int i = 0; i < 4; i++) {
            float sign = TETHER_SIGN[i];
            float phaseOff = i * 1.45F;
            float wBase = Mth.sin(age * waveFreq + phaseOff);
            float wMid = Mth.sin(age * waveFreq + phaseOff - 0.85F);
            float wTip = Mth.sin(age * waveFreq + phaseOff - 1.70F);

            float upperLift = TETHER_IS_UPPER[i] ? 0.16F : -0.06F;
            this.tetherBase[i].xRot += wBase * waveAmp + attackFlare * (TETHER_IS_UPPER[i] ? 0.8F : -0.4F);
            this.tetherBase[i].yRot += sign * (Mth.cos(age * waveFreq * 0.8F + phaseOff) * waveAmp * 0.85F + attackFlare * 0.65F);

            this.tetherMid[i].xRot += wMid * waveAmp * 1.25F + upperLift * overdrive;
            this.tetherMid[i].yRot += sign * wMid * waveAmp * 0.9F;

            this.tetherTip[i].xRot += wTip * waveAmp * 1.45F + attackFlare * 0.55F;
            this.tetherTip[i].yRot += sign * wTip * waveAmp * 1.1F;
            this.tetherTip[i].zRot = sign * Mth.sin(age * (waveFreq * 1.5F) + phaseOff) * (0.18F + overdrive * 0.20F);
        }

        // 7. Heavy mechanical collapse on death
        if (deathTime > 0.0F) {
            float d = Math.clamp(deathTime / 20.0F, 0.0F, 1.0F);
            float eased = d * d;
            this.rootPart.y += 10.0F * eased;
            this.pelvis.xRot = 1.25F * eased;
            this.rightShoulder.xRot = -0.6F * eased;
            this.leftShoulder.xRot = -0.6F * eased;
        }
    }

    private static float safeFinite(float value, float fallback) {
        return Float.isFinite(value) ? value : fallback;
    }
}
