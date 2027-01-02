package com.latexcraft.v3.boss.juggernaut.client;

import com.latexcraft.v3.boss.juggernaut.JuggernautBossIds;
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
 * MC 26.4 {@link EntityModel} for Giant Boss #4 {@code latexcraft:v3_ferro_juggernaut}
 * (128x128 zero-overlap Box UV, grounded flush at {@code Y = 24.0}, spanning {@code 65.5px} and
 * rendered at {@code 1.35x} scale for an exact {@code 5.5-block} industrial mech silhouette,
 * <b>35 articulated bones</b>, zero per-frame allocations).
 *
 * <p>Anatomy: riveted ferro-steel &amp; vulcanized-rubber chassis, glowing furnace reactor chest
 * with animated twin blast shutters, dorsal boiler manifold, dual pumping dorsal/hip/leg/arm
 * hydraulic pistons, twin shoulder steam turbines with spinning rotors, shoulder-mounted Twin
 * Pressurized Latex Cannons, armored siege helm with amber optic visor, heavy 3-segment seismic
 * tread legs, shield-gauntlet forearms, crusher fists, and telescoping Pilebunker Rams.
 */
public final class FerroPolymerJuggernautModel extends EntityModel<FerroPolymerJuggernautRenderState> {

    public static final ModelLayerLocation LAYER_LOCATION = new ModelLayerLocation(
            Identifier.fromNamespaceAndPath(JuggernautBossIds.MOD_ID, JuggernautBossIds.ENTITY_ID), "main");

    public static final Identifier TEXTURE_LOCATION = Identifier.fromNamespaceAndPath(
            JuggernautBossIds.MOD_ID, "textures/entity/v3/" + JuggernautBossIds.ENTITY_ID + ".png");

    public static final Identifier EMISSIVE_TEXTURE_LOCATION = Identifier.fromNamespaceAndPath(
            JuggernautBossIds.MOD_ID, "textures/entity/v3/" + JuggernautBossIds.ENTITY_ID + "_emissive.png");

    public static final int ARTICULATED_BONE_COUNT = 35;
    public static final float RENDER_SCALE = 1.35F;

    private final ModelPart pelvis;
    private final ModelPart hipPistonLeft;
    private final ModelPart hipPistonRight;

    private final ModelPart legLeftThigh;
    private final ModelPart legLeftShin;
    private final ModelPart legLeftFoot;
    private final ModelPart legLeftPiston;

    private final ModelPart legRightThigh;
    private final ModelPart legRightShin;
    private final ModelPart legRightFoot;
    private final ModelPart legRightPiston;

    private final ModelPart torso;
    private final ModelPart reactorCore;
    private final ModelPart reactorShutterTop;
    private final ModelPart reactorShutterBottom;
    private final ModelPart dorsalFurnacePack;
    private final ModelPart head;

    private final ModelPart pistonDorsalLeft;
    private final ModelPart pistonDorsalRight;

    private final ModelPart turbineLeftHousing;
    private final ModelPart turbineLeftRotor;
    private final ModelPart turbineRightHousing;
    private final ModelPart turbineRightRotor;

    private final ModelPart cannonLeft;
    private final ModelPart cannonRight;

    private final ModelPart armLeftUpper;
    private final ModelPart armLeftForearm;
    private final ModelPart armLeftPiston;
    private final ModelPart fistLeft;
    private final ModelPart pilebunkerLeft;

    private final ModelPart armRightUpper;
    private final ModelPart armRightForearm;
    private final ModelPart armRightPiston;
    private final ModelPart fistRight;
    private final ModelPart pilebunkerRight;

    public FerroPolymerJuggernautModel(ModelPart root) {
        super(root);
        this.pelvis = root.getChild("pelvis");
        this.hipPistonLeft = this.pelvis.getChild("hip_piston_left");
        this.hipPistonRight = this.pelvis.getChild("hip_piston_right");

        this.legLeftThigh = this.pelvis.getChild("leg_left_thigh");
        this.legLeftShin = this.legLeftThigh.getChild("leg_left_shin");
        this.legLeftFoot = this.legLeftShin.getChild("leg_left_foot");
        this.legLeftPiston = this.legLeftShin.getChild("leg_left_piston");

        this.legRightThigh = this.pelvis.getChild("leg_right_thigh");
        this.legRightShin = this.legRightThigh.getChild("leg_right_shin");
        this.legRightFoot = this.legRightShin.getChild("leg_right_foot");
        this.legRightPiston = this.legRightShin.getChild("leg_right_piston");

        this.torso = this.pelvis.getChild("torso");
        this.reactorCore = this.torso.getChild("reactor_core");
        this.reactorShutterTop = this.reactorCore.getChild("reactor_shutter_top");
        this.reactorShutterBottom = this.reactorCore.getChild("reactor_shutter_bottom");
        this.dorsalFurnacePack = this.torso.getChild("dorsal_furnace_pack");
        this.head = this.torso.getChild("head");

        this.pistonDorsalLeft = this.torso.getChild("piston_dorsal_left");
        this.pistonDorsalRight = this.torso.getChild("piston_dorsal_right");

        this.turbineLeftHousing = this.torso.getChild("turbine_left_housing");
        this.turbineLeftRotor = this.turbineLeftHousing.getChild("turbine_left_rotor");
        this.turbineRightHousing = this.torso.getChild("turbine_right_housing");
        this.turbineRightRotor = this.turbineRightHousing.getChild("turbine_right_rotor");

        this.cannonLeft = this.torso.getChild("cannon_left");
        this.cannonRight = this.torso.getChild("cannon_right");

        this.armLeftUpper = this.torso.getChild("arm_left_upper");
        this.armLeftForearm = this.armLeftUpper.getChild("arm_left_forearm");
        this.armLeftPiston = this.armLeftForearm.getChild("arm_left_piston");
        this.fistLeft = this.armLeftForearm.getChild("fist_left");
        this.pilebunkerLeft = this.fistLeft.getChild("pilebunker_left");

        this.armRightUpper = this.torso.getChild("arm_right_upper");
        this.armRightForearm = this.armRightUpper.getChild("arm_right_forearm");
        this.armRightPiston = this.armRightForearm.getChild("arm_right_piston");
        this.fistRight = this.armRightForearm.getChild("fist_right");
        this.pilebunkerRight = this.fistRight.getChild("pilebunker_right");
    }

    public static LayerDefinition createBodyLayer() {
        MeshDefinition mesh = new MeshDefinition();
        PartDefinition root = mesh.getRoot();

        // 1. Armored Ferro-Rubber Pelvis (pivot Y = 3.0 -> legs extend 3 + 8 + 7 + 3 = 24.0 exact floor contact!)
        PartDefinition pelvis = root.addOrReplaceChild(
                "pelvis",
                CubeListBuilder.create()
                        .texOffs(0, 37).addBox(-8.0F, -4.0F, -6.0F, 16.0F, 7.0F, 12.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 3.0F, 0.0F));

        // 2..3. Dual Hydraulic Hip Stabilizer Pistons
        pelvis.addOrReplaceChild(
                "hip_piston_left",
                CubeListBuilder.create()
                        .texOffs(111, 59).addBox(-1.0F, -4.0F, -1.0F, 2.0F, 8.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offset(8.8F, -0.5F, 0.0F));

        pelvis.addOrReplaceChild(
                "hip_piston_right",
                CubeListBuilder.create()
                        .texOffs(111, 59).mirror().addBox(-1.0F, -4.0F, -1.0F, 2.0F, 8.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offset(-8.8F, -0.5F, 0.0F));

        // 4..11. Twin 4-Bone Armored Rubber-Steel Seismic Tread Legs
        addMechLeg(pelvis, "leg_left", 6.2F, false);
        addMechLeg(pelvis, "leg_right", -6.2F, true);

        // 12. Colossal Riveted Mech Chassis Torso (world Y = -1.0 .. -21.0)
        PartDefinition torso = pelvis.addOrReplaceChild(
                "torso",
                CubeListBuilder.create()
                        .texOffs(0, 0).addBox(-11.0F, -20.0F, -8.0F, 22.0F, 20.0F, 16.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -4.0F, 0.0F));

        // 13..15. Glowing Furnace Reactor Chest Core & Articulated Blast Shutters
        PartDefinition reactorCore = torso.addOrReplaceChild(
                "reactor_core",
                CubeListBuilder.create()
                        .texOffs(78, 23).addBox(-5.0F, -5.0F, -2.5F, 10.0F, 10.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -10.2F, -7.8F));

        reactorCore.addOrReplaceChild(
                "reactor_shutter_top",
                CubeListBuilder.create()
                        .texOffs(105, 23).addBox(-4.5F, -1.0F, -0.5F, 9.0F, 3.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -4.2F, -2.7F));

        reactorCore.addOrReplaceChild(
                "reactor_shutter_bottom",
                CubeListBuilder.create()
                        .texOffs(105, 28).addBox(-4.5F, -2.0F, -0.5F, 9.0F, 3.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 4.2F, -2.7F));

        // 16. Dorsal Pressurized Boiler & Molten-Latex Furnace Pack
        torso.addOrReplaceChild(
                "dorsal_furnace_pack",
                CubeListBuilder.create()
                        .texOffs(78, 0).addBox(-8.0F, -8.0F, 0.0F, 16.0F, 16.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -11.0F, 8.0F));

        // 17. Cowled Industrial Siege Helm with Glowing Amber Visor Slit
        torso.addOrReplaceChild(
                "head",
                CubeListBuilder.create()
                        .texOffs(57, 37).addBox(-5.0F, -8.0F, -5.0F, 10.0F, 8.0F, 10.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -20.0F, -2.0F));

        // 18..19. Dual Heavy Dorsal Hydraulic Drive Pistons
        torso.addOrReplaceChild(
                "piston_dorsal_left",
                CubeListBuilder.create()
                        .texOffs(111, 42).addBox(-2.0F, -6.0F, -2.0F, 4.0F, 12.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offset(7.8F, -14.5F, 11.2F));

        torso.addOrReplaceChild(
                "piston_dorsal_right",
                CubeListBuilder.create()
                        .texOffs(111, 42).mirror().addBox(-2.0F, -6.0F, -2.0F, 4.0F, 12.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offset(-7.8F, -14.5F, 11.2F));

        // 20..23. Twin Towering Shoulder Steam Turbines + Spinning Blade Rotors (top at Y = -41.5 -> 5.53 blocks at 1.35x!)
        addShoulderTurbine(torso, "turbine_left", 11.2F, false);
        addShoulderTurbine(torso, "turbine_right", -11.2F, true);

        // 24..25. Shoulder-Mounted Twin Pressurized Latex Cannons
        torso.addOrReplaceChild(
                "cannon_left",
                CubeListBuilder.create()
                        .texOffs(76, 57).addBox(-2.5F, -2.5F, -10.0F, 5.0F, 5.0F, 12.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(9.6F, -21.5F, -4.0F, 0.04F, -0.05F, 0.0F));

        torso.addOrReplaceChild(
                "cannon_right",
                CubeListBuilder.create()
                        .texOffs(76, 57).mirror().addBox(-2.5F, -2.5F, -10.0F, 5.0F, 5.0F, 12.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-9.6F, -21.5F, -4.0F, 0.04F, 0.05F, 0.0F));

        // 26..35. Twin 5-Bone Hydraulic Crusher Arms, Shield Gauntlets, Fists & Pilebunker Rams
        addMechArm(torso, "left", 13.8F, false);
        addMechArm(torso, "right", -13.8F, true);

        return LayerDefinition.create(mesh, 128, 128);
    }

    private static void addMechLeg(PartDefinition pelvis, String prefix, float xOffset, boolean mirror) {
        CubeListBuilder thighCube = CubeListBuilder.create().texOffs(39, 78);
        if (mirror) thighCube.mirror();
        thighCube.addBox(-3.5F, 0.0F, -4.0F, 7.0F, 8.0F, 8.0F, CubeDeformation.NONE);

        PartDefinition thigh = pelvis.addOrReplaceChild(
                prefix + "_thigh",
                thighCube,
                PartPose.offset(xOffset, 3.0F, 0.0F));

        CubeListBuilder shinCube = CubeListBuilder.create().texOffs(70, 78);
        if (mirror) shinCube.mirror();
        shinCube.addBox(-4.0F, 0.0F, -4.5F, 8.0F, 7.0F, 9.0F, CubeDeformation.NONE);

        PartDefinition shin = thigh.addOrReplaceChild(
                prefix + "_shin",
                shinCube,
                PartPose.offset(0.0F, 8.0F, 0.4F));

        CubeListBuilder footCube = CubeListBuilder.create().texOffs(0, 96);
        if (mirror) footCube.mirror();
        footCube.addBox(-5.0F, 0.0F, -6.5F, 10.0F, 3.0F, 12.0F, CubeDeformation.NONE);

        shin.addOrReplaceChild(
                prefix + "_foot",
                footCube,
                PartPose.offset(0.0F, 7.0F, -0.4F));

        CubeListBuilder pistonCube = CubeListBuilder.create().texOffs(98, 42);
        if (mirror) pistonCube.mirror();
        pistonCube.addBox(-1.5F, -3.0F, -1.5F, 3.0F, 8.0F, 3.0F, CubeDeformation.NONE);

        shin.addOrReplaceChild(
                prefix + "_piston",
                pistonCube,
                PartPose.offset(0.0F, 1.5F, 4.8F));
    }

    private static void addShoulderTurbine(PartDefinition torso, String prefix, float xOffset, boolean mirror) {
        CubeListBuilder housing = CubeListBuilder.create();
        housing.texOffs(72, 96);
        if (mirror) housing.mirror();
        housing.addBox(-3.5F, -10.0F, -4.0F, 7.0F, 10.0F, 8.0F, CubeDeformation.NONE);
        housing.texOffs(103, 96);
        if (mirror) housing.mirror();
        housing.addBox(-2.5F, -20.0F, -2.5F, 5.0F, 10.0F, 5.0F, CubeDeformation.NONE);

        PartDefinition turb = torso.addOrReplaceChild(
                prefix + "_housing",
                housing,
                PartPose.offsetAndRotation(xOffset, -20.5F, 2.5F, -0.08F, 0.0F, mirror ? -0.10F : 0.10F));

        CubeListBuilder rotor = CubeListBuilder.create().texOffs(105, 33);
        if (mirror) rotor.mirror();
        rotor.addBox(-3.0F, -3.0F, -1.0F, 6.0F, 6.0F, 2.0F, CubeDeformation.NONE);

        turb.addOrReplaceChild(
                prefix + "_rotor",
                rotor,
                PartPose.offset(0.0F, -5.0F, -4.3F));
    }

    private static void addMechArm(PartDefinition torso, String side, float xOffset, boolean mirror) {
        CubeListBuilder upper = CubeListBuilder.create();
        upper.texOffs(0, 57);
        if (mirror) upper.mirror();
        upper.addBox(mirror ? -5.5F : -3.5F, -4.5F, -5.5F, 9.0F, 8.0F, 11.0F, CubeDeformation.NONE);
        upper.texOffs(45, 96);
        if (mirror) upper.mirror();
        upper.addBox(mirror ? -3.5F : -2.5F, 3.5F, -3.5F, 6.0F, 9.0F, 7.0F, CubeDeformation.NONE);

        PartDefinition armUpper = torso.addOrReplaceChild(
                "arm_" + side + "_upper",
                upper,
                PartPose.offsetAndRotation(xOffset, -16.0F, 0.0F, -0.16F, 0.0F, mirror ? 0.12F : -0.12F));

        CubeListBuilder forearmCube = CubeListBuilder.create().texOffs(41, 57);
        if (mirror) forearmCube.mirror();
        forearmCube.addBox(-4.0F, 0.0F, -4.5F, 8.0F, 11.0F, 9.0F, CubeDeformation.NONE);

        PartDefinition forearm = armUpper.addOrReplaceChild(
                "arm_" + side + "_forearm",
                forearmCube,
                PartPose.offsetAndRotation(mirror ? -0.5F : 0.5F, 12.0F, 0.0F, -0.28F, 0.0F, 0.0F));

        CubeListBuilder armPiston = CubeListBuilder.create().texOffs(45, 113);
        if (mirror) armPiston.mirror();
        armPiston.addBox(-1.0F, -5.0F, -1.5F, 2.0F, 10.0F, 3.0F, CubeDeformation.NONE);

        forearm.addOrReplaceChild(
                "arm_" + side + "_piston",
                armPiston,
                PartPose.offset(mirror ? -4.3F : 4.3F, 4.0F, 0.0F));

        CubeListBuilder fistCube = CubeListBuilder.create().texOffs(0, 78);
        if (mirror) fistCube.mirror();
        fistCube.addBox(-4.5F, 0.0F, -5.0F, 9.0F, 7.0F, 10.0F, CubeDeformation.NONE);

        PartDefinition fist = forearm.addOrReplaceChild(
                "fist_" + side,
                fistCube,
                PartPose.offset(0.0F, 10.8F, 0.0F));

        CubeListBuilder pilebunker = CubeListBuilder.create().texOffs(104, 78);
        if (mirror) pilebunker.mirror();
        pilebunker.addBox(-2.0F, -2.0F, -7.0F, 4.0F, 4.0F, 8.0F, CubeDeformation.NONE);

        fist.addOrReplaceChild(
                "pilebunker_" + side,
                pilebunker,
                PartPose.offset(0.0F, 3.5F, -4.6F));
    }

    @Override
    public void setupAnim(FerroPolymerJuggernautRenderState state) {
        super.setupAnim(state);
        this.resetPose();

        float age = Float.isFinite(state.ageInTicks) ? state.ageInTicks : 0.0F;
        float walkPos = Float.isFinite(state.walkAnimationPos) ? state.walkAnimationPos : 0.0F;
        float walkSpeed = Float.isFinite(state.walkAnimationSpeed)
                ? Math.clamp(state.walkAnimationSpeed, 0.0F, 1.5F) : 0.0F;
        float windup = Float.isFinite(state.windupProgress) ? Math.clamp(state.windupProgress, 0.0F, 1.0F) : 0.0F;
        float stomp = Float.isFinite(state.stompProgress) ? Math.clamp(state.stompProgress, 0.0F, 1.0F) : 0.0F;
        float charge = Float.isFinite(state.chargeProgress) ? Math.clamp(state.chargeProgress, 0.0F, 1.0F) : 0.0F;
        float cannon = Float.isFinite(state.cannonProgress) ? Math.clamp(state.cannonProgress, 0.0F, 1.0F) : 0.0F;
        float overdrive = Float.isFinite(state.overdriveProgress) ? Math.clamp(state.overdriveProgress, 0.0F, 1.0F) : 0.0F;
        float roar = Float.isFinite(state.phaseRoarProgress) ? Math.clamp(state.phaseRoarProgress, 0.0F, 1.0F) : 0.0F;
        float headYaw = Float.isFinite(state.yRot) ? Math.clamp(state.yRot, -70.0F, 70.0F) * Mth.DEG_TO_RAD : 0.0F;
        float headPitch = Float.isFinite(state.xRot) ? Math.clamp(state.xRot, -40.0F, 40.0F) * Mth.DEG_TO_RAD : 0.0F;
        float deathTime = Float.isFinite(state.deathTime) ? Math.clamp(state.deathTime, 0.0F, 40.0F) : 0.0F;

        int phase = Math.clamp(state.bossPhase, 1, 3);
        boolean shielding = state.shieldingStance;
        boolean charging = state.pilebunkerCharging;
        boolean venting = state.overdriveVenting;

        float tempo = phase >= 3 ? 1.55F : (phase == 2 ? 1.22F : 1.0F);
        float stompCurve = stomp > 0.0F ? Mth.sin(stomp * Mth.PI) : 0.0F;
        float chargeCurve = charging ? 1.0F : (charge > 0.0F ? Mth.sin(charge * Mth.PI) : 0.0F);
        float cannonRecoil = cannon > 0.0F ? Mth.sin(cannon * Mth.PI * 3.0F) * 0.5F + 0.5F : 0.0F;
        float roarCurve = roar > 0.0F ? Mth.sin(roar * Mth.PI) : 0.0F;
        float overdriveCurve = venting ? 1.0F : (overdrive > 0.0F ? Mth.sin(overdrive * Mth.PI) : 0.0F);

        // Heavy industrial stride & hydraulic torso bob
        float strideSin = Mth.sin(walkPos * 0.55F) * walkSpeed;
        float strideCos = Mth.cos(walkPos * 0.55F) * walkSpeed;
        float idlePulse = Mth.sin(age * 0.12F * tempo);

        this.pelvis.y = 3.0F + Math.abs(strideSin) * 1.1F + windup * 1.8F - stompCurve * 2.2F;
        this.torso.xRot = 0.05F
                + walkSpeed * 0.08F
                + chargeCurve * 0.34F
                + windup * 0.14F
                - roarCurve * 0.28F
                - overdriveCurve * 0.24F;
        this.torso.yRot = strideSin * 0.14F;

        // Siege helm tracking + roar tilt
        this.head.yRot = headYaw * 0.72F;
        this.head.xRot = headPitch * 0.55F - roarCurve * 0.30F - overdriveCurve * 0.20F;

        // Armored Rubber-Steel Legs + Seismic Stomp hydraulic lift/slam
        float leftLegAngle = strideSin * 0.58F - stompCurve * 0.95F;
        float rightLegAngle = -strideSin * 0.58F + stompCurve * 0.22F;
        this.legLeftThigh.xRot = leftLegAngle;
        this.legRightThigh.xRot = rightLegAngle;
        this.legLeftShin.xRot = Math.max(0.0F, -leftLegAngle * 0.65F) + stompCurve * 0.55F;
        this.legRightShin.xRot = Math.max(0.0F, -rightLegAngle * 0.65F);
        this.legLeftFoot.xRot = -(this.legLeftThigh.xRot + this.legLeftShin.xRot) * 0.65F;
        this.legRightFoot.xRot = -(this.legRightThigh.xRot + this.legRightShin.xRot) * 0.65F;

        // Dual Hydraulic Pistons pumping on legs, hips, and dorsal boiler
        float pistonPump = Mth.sin(age * 0.22F * tempo) * (1.2F + overdriveCurve * 1.6F);
        this.legLeftPiston.y = 1.5F - this.legLeftShin.xRot * 2.0F;
        this.legRightPiston.y = 1.5F - this.legRightShin.xRot * 2.0F;
        this.hipPistonLeft.y = -0.5F + strideCos * 1.2F;
        this.hipPistonRight.y = -0.5F - strideCos * 1.2F;
        this.pistonDorsalLeft.y = -14.5F + pistonPump;
        this.pistonDorsalRight.y = -14.5F - pistonPump;

        // Glowing Furnace Reactor Chest & Articulated Blast Shutters
        float shutterOpen = shielding
                ? -1.4F
                : (overdriveCurve * 2.2F + roarCurve * 1.8F + (phase >= 3 ? 1.1F : 0.0F) + idlePulse * 0.35F);
        this.reactorShutterTop.y = -4.2F - shutterOpen;
        this.reactorShutterBottom.y = 4.2F + shutterOpen;
        this.reactorCore.z = -7.8F - (overdriveCurve * 0.9F + (phase >= 3 ? 0.45F : 0.0F));

        // Twin Shoulder Steam Turbines: continuous spinning rotors (hyper-spin during Phase 3 Overdrive!)
        float rotorSpeed = (phase >= 3 || venting) ? 0.42F : (phase == 2 ? 0.24F : 0.12F);
        this.turbineLeftRotor.zRot = age * rotorSpeed;
        this.turbineRightRotor.zRot = -age * rotorSpeed;
        float turbineJitter = venting ? Mth.sin(age * 1.2F) * 0.06F : 0.0F;
        this.turbineLeftHousing.zRot = 0.10F + overdriveCurve * 0.14F + turbineJitter;
        this.turbineRightHousing.zRot = -0.10F - overdriveCurve * 0.14F - turbineJitter;

        // Twin Pressurized Latex Cannons: elevate and kick back sharply on volley fire
        this.cannonLeft.z = -4.0F + cannonRecoil * 3.6F;
        this.cannonRight.z = -4.0F + cannonRecoil * 3.6F;
        this.cannonLeft.xRot = 0.04F - cannonRecoil * 0.22F - windup * 0.14F;
        this.cannonRight.xRot = 0.04F - cannonRecoil * 0.22F - windup * 0.14F;

        // Colossal Crusher Arms, Shield Gauntlets & Pilebunker Rams
        if (shielding) {
            // Industrial Shielding Stance: fold reinforced gauntlets tightly across furnace chest
            this.armLeftUpper.xRot = -1.05F;
            this.armRightUpper.xRot = -1.05F;
            this.armLeftUpper.yRot = 0.62F;
            this.armRightUpper.yRot = -0.62F;
            this.armLeftUpper.zRot = 0.35F;
            this.armRightUpper.zRot = -0.35F;
            this.armLeftForearm.xRot = -0.85F;
            this.armRightForearm.xRot = -0.85F;
        } else {
            float armSwing = -strideSin * 0.50F;
            float flareOut = overdriveCurve * 0.62F + roarCurve * 0.55F;
            this.armLeftUpper.xRot = -0.16F + armSwing - chargeCurve * 1.28F - windup * 0.85F + stompCurve * 1.15F;
            this.armRightUpper.xRot = -0.16F - armSwing - chargeCurve * 1.28F - windup * 0.85F + stompCurve * 1.15F;
            this.armLeftUpper.zRot = -0.12F - flareOut - windup * 0.25F;
            this.armRightUpper.zRot = 0.12F + flareOut + windup * 0.25F;
            this.armLeftForearm.xRot = -0.28F - chargeCurve * 0.32F - windup * 0.35F;
            this.armRightForearm.xRot = -0.28F - chargeCurve * 0.32F - windup * 0.35F;
        }

        // Outer arm hydraulic drive pistons & telescoping Pilebunker Rams
        float bunkerThrust = chargeCurve * 4.5F + stompCurve * 1.8F;
        this.pilebunkerLeft.z = -4.6F - bunkerThrust;
        this.pilebunkerRight.z = -4.6F - bunkerThrust;
        this.armLeftPiston.y = 4.0F - bunkerThrust * 0.45F + idlePulse * 0.45F;
        this.armRightPiston.y = 4.0F - bunkerThrust * 0.45F - idlePulse * 0.45F;

        // Catastrophic reactor collapse on defeat
        if (deathTime > 0.0F) {
            float d = Math.clamp(deathTime / 20.0F, 0.0F, 1.0F);
            this.pelvis.y += d * 7.5F;
            this.torso.xRot += d * 1.15F;
            this.armLeftUpper.zRot -= d * 0.65F;
            this.armRightUpper.zRot += d * 0.65F;
        }
    }

    public ModelPart getPelvis() { return this.pelvis; }
    public ModelPart getTorso() { return this.torso; }
    public ModelPart getHead() { return this.head; }
    public ModelPart getReactorCore() { return this.reactorCore; }
    public ModelPart getReactorShutterTop() { return this.reactorShutterTop; }
    public ModelPart getReactorShutterBottom() { return this.reactorShutterBottom; }
    public ModelPart getPistonDorsalLeft() { return this.pistonDorsalLeft; }
    public ModelPart getPistonDorsalRight() { return this.pistonDorsalRight; }
    public ModelPart getTurbineLeftRotor() { return this.turbineLeftRotor; }
    public ModelPart getTurbineRightRotor() { return this.turbineRightRotor; }
    public ModelPart getCannonLeft() { return this.cannonLeft; }
    public ModelPart getCannonRight() { return this.cannonRight; }
    public ModelPart getArmLeftUpper() { return this.armLeftUpper; }
    public ModelPart getArmRightUpper() { return this.armRightUpper; }
    public ModelPart getPilebunkerLeft() { return this.pilebunkerLeft; }
    public ModelPart getPilebunkerRight() { return this.pilebunkerRight; }
    public ModelPart getLegLeftThigh() { return this.legLeftThigh; }
    public ModelPart getLegRightThigh() { return this.legRightThigh; }
}
