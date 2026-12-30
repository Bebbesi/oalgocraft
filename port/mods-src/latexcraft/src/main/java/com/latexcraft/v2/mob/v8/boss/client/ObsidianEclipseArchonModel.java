package com.latexcraft.v2.mob.v8.boss.client;

import com.latexcraft.v2.mob.v8.boss.ObsidianEclipseArchonEntity;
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
 * MC 26.4 {@link EntityModel} for Boss 9 {@code latexcraft:obsidian_eclipse_archon} (128x128
 * zero-overlap Box UV, zero coplanar Z-fighting, grounded {@code Y=24.0} obsidian mantle hem,
 * 29 articulated bones, zero per-frame allocations).
 *
 * <p>Towering winged obsidian-gold archon with floating rotating eclipse halo &amp; 4 solar-gold
 * corona rays, twin articulated arms wielding sweeping solar-rose crescent blades, twin 6-bone
 * articulated eclipse wings (12 wing bones), and 4 sweeping obsidian-gold cloak tail-streamers.
 */
public final class ObsidianEclipseArchonModel extends EntityModel<ObsidianEclipseArchonRenderState> {

    public static final ModelLayerLocation LAYER_LOCATION = new ModelLayerLocation(
            Identifier.fromNamespaceAndPath("latexcraft", ObsidianEclipseArchonEntity.ENTITY_ID), "main");

    public static final int ARTICULATED_BONE_COUNT = 29;
    public static final int FEATHERS_PER_WING = 3;
    public static final int STREAMER_COUNT = 4;

    private final ModelPart bodyRoot;
    private final ModelPart head;
    private final ModelPart eclipseHalo;
    private final ModelPart haloCoronaTop;
    private final ModelPart haloCoronaBottom;
    private final ModelPart haloCoronaLeft;
    private final ModelPart haloCoronaRight;

    private final ModelPart armLeftUpper;
    private final ModelPart armLeftForearm;
    private final ModelPart bladeLeft;
    private final ModelPart armRightUpper;
    private final ModelPart armRightForearm;
    private final ModelPart bladeRight;

    private final ModelPart wingLeftRoot;
    private final ModelPart wingLeftMid;
    private final ModelPart wingLeftTip;
    private final ModelPart[] wingLeftFeathers = new ModelPart[FEATHERS_PER_WING];

    private final ModelPart wingRightRoot;
    private final ModelPart wingRightMid;
    private final ModelPart wingRightTip;
    private final ModelPart[] wingRightFeathers = new ModelPart[FEATHERS_PER_WING];

    private final ModelPart[] streamers = new ModelPart[STREAMER_COUNT];

    public ObsidianEclipseArchonModel(ModelPart root) {
        super(root);
        this.bodyRoot = root.getChild("body_root");
        this.head = this.bodyRoot.getChild("head");
        this.eclipseHalo = this.head.getChild("eclipse_halo");
        this.haloCoronaTop = this.eclipseHalo.getChild("halo_corona_top");
        this.haloCoronaBottom = this.eclipseHalo.getChild("halo_corona_bottom");
        this.haloCoronaLeft = this.eclipseHalo.getChild("halo_corona_left");
        this.haloCoronaRight = this.eclipseHalo.getChild("halo_corona_right");

        this.armLeftUpper = this.bodyRoot.getChild("arm_left_upper");
        this.armLeftForearm = this.armLeftUpper.getChild("arm_left_forearm");
        this.bladeLeft = this.armLeftForearm.getChild("blade_left");

        this.armRightUpper = this.bodyRoot.getChild("arm_right_upper");
        this.armRightForearm = this.armRightUpper.getChild("arm_right_forearm");
        this.bladeRight = this.armRightForearm.getChild("blade_right");

        this.wingLeftRoot = this.bodyRoot.getChild("wing_left_root");
        this.wingLeftMid = this.wingLeftRoot.getChild("wing_left_mid");
        this.wingLeftTip = this.wingLeftMid.getChild("wing_left_tip");
        this.wingLeftFeathers[0] = this.wingLeftRoot.getChild("wing_left_feather_1");
        this.wingLeftFeathers[1] = this.wingLeftMid.getChild("wing_left_feather_2");
        this.wingLeftFeathers[2] = this.wingLeftTip.getChild("wing_left_feather_3");

        this.wingRightRoot = this.bodyRoot.getChild("wing_right_root");
        this.wingRightMid = this.wingRightRoot.getChild("wing_right_mid");
        this.wingRightTip = this.wingRightMid.getChild("wing_right_tip");
        this.wingRightFeathers[0] = this.wingRightRoot.getChild("wing_right_feather_1");
        this.wingRightFeathers[1] = this.wingRightMid.getChild("wing_right_feather_2");
        this.wingRightFeathers[2] = this.wingRightTip.getChild("wing_right_feather_3");

        this.streamers[0] = this.bodyRoot.getChild("streamer_left_outer");
        this.streamers[1] = this.bodyRoot.getChild("streamer_left_inner");
        this.streamers[2] = this.bodyRoot.getChild("streamer_right_inner");
        this.streamers[3] = this.bodyRoot.getChild("streamer_right_outer");
    }

    public static LayerDefinition createBodyLayer() {
        MeshDefinition mesh = new MeshDefinition();
        PartDefinition root = mesh.getRoot();

        // 1. Central Archon Torso & Pleated Obsidian Mantle (hem flush at Y = 1.0 + 23.0 = 24.0)
        PartDefinition bodyRoot = root.addOrReplaceChild(
                "body_root",
                CubeListBuilder.create()
                        .texOffs(0, 0).addBox(-7.0F, 13.0F, -6.0F, 14.0F, 10.0F, 12.0F, CubeDeformation.NONE)
                        .texOffs(54, 0).addBox(-5.0F, 5.0F, -4.0F, 10.0F, 8.0F, 8.0F, CubeDeformation.NONE)
                        .texOffs(0, 24).addBox(-5.0F, -7.0F, -3.0F, 10.0F, 12.0F, 6.0F, CubeDeformation.NONE)
                        .texOffs(34, 24).addBox(-2.0F, -5.0F, -4.05F, 4.0F, 4.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(48, 24).addBox(-6.0F, -12.0F, 2.0F, 12.0F, 5.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 1.0F, 0.0F));

        // 2. Hooded Obsidian Archon Helm & Golden Solar Diadem
        PartDefinition head = bodyRoot.addOrReplaceChild(
                "head",
                CubeListBuilder.create()
                        .texOffs(92, 0).addBox(-4.0F, -8.0F, -4.0F, 8.0F, 8.0F, 8.0F, CubeDeformation.NONE)
                        .texOffs(78, 24).addBox(-3.0F, -9.5F, -4.6F, 6.0F, 3.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -7.5F, 0.0F));

        // 3..7. Floating Rotating Obsidian Eclipse Disc & 4 Articulated Solar-Gold Corona Rays
        PartDefinition eclipseHalo = head.addOrReplaceChild(
                "eclipse_halo",
                CubeListBuilder.create()
                        .texOffs(96, 24).addBox(-5.0F, -5.0F, -1.0F, 10.0F, 10.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -11.5F, 3.2F));

        eclipseHalo.addOrReplaceChild(
                "halo_corona_top",
                CubeListBuilder.create()
                        .texOffs(32, 66).addBox(-1.0F, -6.5F, -1.0F, 2.0F, 6.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -5.2F, 0.0F));

        eclipseHalo.addOrReplaceChild(
                "halo_corona_bottom",
                CubeListBuilder.create()
                        .texOffs(42, 66).addBox(-1.0F, 0.5F, -1.0F, 2.0F, 5.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 5.2F, 0.0F));

        eclipseHalo.addOrReplaceChild(
                "halo_corona_left",
                CubeListBuilder.create()
                        .texOffs(52, 66).addBox(0.5F, -1.0F, -1.0F, 6.0F, 2.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offset(5.2F, 0.0F, 0.0F));

        eclipseHalo.addOrReplaceChild(
                "halo_corona_right",
                CubeListBuilder.create()
                        .texOffs(70, 66).addBox(-6.5F, -1.0F, -1.0F, 6.0F, 2.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offset(-5.2F, 0.0F, 0.0F));

        // 8..10. Left Armored Arm + Forearm + Solar-Rose Crescent Blade
        PartDefinition armLeftUpper = bodyRoot.addOrReplaceChild(
                "arm_left_upper",
                CubeListBuilder.create()
                        .texOffs(34, 32).addBox(-1.5F, -2.5F, -3.0F, 5.0F, 4.0F, 6.0F, CubeDeformation.NONE)
                        .texOffs(0, 44).addBox(-1.0F, 1.0F, -1.5F, 3.0F, 8.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(6.5F, -5.5F, 0.0F, -0.35F, 0.0F, -0.18F));

        PartDefinition armLeftForearm = armLeftUpper.addOrReplaceChild(
                "arm_left_forearm",
                CubeListBuilder.create()
                        .texOffs(14, 44).addBox(-1.5F, 0.0F, -1.5F, 3.0F, 8.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.5F, 8.5F, 0.0F, -0.42F, 0.0F, 0.0F));

        armLeftForearm.addOrReplaceChild(
                "blade_left",
                CubeListBuilder.create()
                        .texOffs(56, 44).addBox(-1.0F, -9.0F, -1.0F, 2.0F, 18.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(76, 44).addBox(-0.5F, -13.0F, -11.5F, 1.0F, 5.0F, 11.0F, CubeDeformation.NONE)
                        .texOffs(0, 66).addBox(-0.5F, -10.0F, -16.5F, 1.0F, 4.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, 7.2F, -1.5F, 0.48F, -0.10F, 0.0F));

        // 11..13. Right Armored Arm + Forearm + Solar-Rose Crescent Blade
        PartDefinition armRightUpper = bodyRoot.addOrReplaceChild(
                "arm_right_upper",
                CubeListBuilder.create()
                        .texOffs(58, 32).addBox(-3.5F, -2.5F, -3.0F, 5.0F, 4.0F, 6.0F, CubeDeformation.NONE)
                        .texOffs(28, 44).addBox(-2.0F, 1.0F, -1.5F, 3.0F, 8.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-6.5F, -5.5F, 0.0F, -0.35F, 0.0F, 0.18F));

        PartDefinition armRightForearm = armRightUpper.addOrReplaceChild(
                "arm_right_forearm",
                CubeListBuilder.create()
                        .texOffs(42, 44).addBox(-1.5F, 0.0F, -1.5F, 3.0F, 8.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-0.5F, 8.5F, 0.0F, -0.42F, 0.0F, 0.0F));

        armRightForearm.addOrReplaceChild(
                "blade_right",
                CubeListBuilder.create()
                        .texOffs(66, 44).addBox(-1.0F, -9.0F, -1.0F, 2.0F, 18.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(102, 44).addBox(-0.5F, -13.0F, -11.5F, 1.0F, 5.0F, 11.0F, CubeDeformation.NONE)
                        .texOffs(16, 66).addBox(-0.5F, -10.0F, -16.5F, 1.0F, 4.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, 7.2F, -1.5F, 0.48F, 0.10F, 0.0F));

        // 14..19. Left Articulated 6-Bone Eclipse Wing (Root -> Mid -> Tip + 3 Feathers)
        PartDefinition wingLeftRoot = bodyRoot.addOrReplaceChild(
                "wing_left_root",
                CubeListBuilder.create()
                        .texOffs(32, 75).addBox(0.0F, -2.0F, -1.0F, 10.0F, 4.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(3.5F, -5.5F, 3.2F, 0.14F, -0.34F, -0.26F));

        wingLeftRoot.addOrReplaceChild(
                "wing_left_feather_1",
                CubeListBuilder.create()
                        .texOffs(0, 87).addBox(-1.5F, 0.0F, -0.5F, 3.0F, 14.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(5.5F, 1.8F, 0.2F, 0.18F, 0.0F, -0.14F));

        PartDefinition wingLeftMid = wingLeftRoot.addOrReplaceChild(
                "wing_left_mid",
                CubeListBuilder.create()
                        .texOffs(88, 66).addBox(0.0F, -1.5F, -1.0F, 12.0F, 3.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(9.6F, -0.4F, 0.0F, 0.0F, -0.22F, -0.24F));

        wingLeftMid.addOrReplaceChild(
                "wing_left_feather_2",
                CubeListBuilder.create()
                        .texOffs(10, 87).addBox(-1.5F, 0.0F, -0.5F, 3.0F, 13.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(6.0F, 1.2F, 0.2F, 0.16F, 0.0F, -0.18F));

        PartDefinition wingLeftTip = wingLeftMid.addOrReplaceChild(
                "wing_left_tip",
                CubeListBuilder.create()
                        .texOffs(0, 82).addBox(0.0F, -1.0F, -0.5F, 10.0F, 2.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(11.6F, -0.2F, 0.0F, 0.0F, -0.18F, 0.18F));

        wingLeftTip.addOrReplaceChild(
                "wing_left_feather_3",
                CubeListBuilder.create()
                        .texOffs(20, 87).addBox(-1.5F, 0.0F, -0.5F, 3.0F, 11.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(4.8F, 0.8F, 0.0F, 0.12F, 0.0F, -0.22F));

        // 20..25. Right Articulated 6-Bone Eclipse Wing (Mirror of Left)
        PartDefinition wingRightRoot = bodyRoot.addOrReplaceChild(
                "wing_right_root",
                CubeListBuilder.create()
                        .texOffs(58, 75).addBox(-10.0F, -2.0F, -1.0F, 10.0F, 4.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-3.5F, -5.5F, 3.2F, 0.14F, 0.34F, 0.26F));

        wingRightRoot.addOrReplaceChild(
                "wing_right_feather_1",
                CubeListBuilder.create()
                        .texOffs(30, 87).addBox(-1.5F, 0.0F, -0.5F, 3.0F, 14.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-5.5F, 1.8F, 0.2F, 0.18F, 0.0F, 0.14F));

        PartDefinition wingRightMid = wingRightRoot.addOrReplaceChild(
                "wing_right_mid",
                CubeListBuilder.create()
                        .texOffs(88, 73).addBox(-12.0F, -1.5F, -1.0F, 12.0F, 3.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-9.6F, -0.4F, 0.0F, 0.0F, 0.22F, 0.24F));

        wingRightMid.addOrReplaceChild(
                "wing_right_feather_2",
                CubeListBuilder.create()
                        .texOffs(40, 87).addBox(-1.5F, 0.0F, -0.5F, 3.0F, 13.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-6.0F, 1.2F, 0.2F, 0.16F, 0.0F, 0.18F));

        PartDefinition wingRightTip = wingRightMid.addOrReplaceChild(
                "wing_right_tip",
                CubeListBuilder.create()
                        .texOffs(24, 82).addBox(-10.0F, -1.0F, -0.5F, 10.0F, 2.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-11.6F, -0.2F, 0.0F, 0.0F, 0.18F, -0.18F));

        wingRightTip.addOrReplaceChild(
                "wing_right_feather_3",
                CubeListBuilder.create()
                        .texOffs(50, 87).addBox(-1.5F, 0.0F, -0.5F, 3.0F, 11.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-4.8F, 0.8F, 0.0F, 0.12F, 0.0F, 0.22F));

        // 26..29. Four Articulated Sweeping Obsidian-Gold Mantle Tail-Streamers
        bodyRoot.addOrReplaceChild(
                "streamer_left_outer",
                CubeListBuilder.create()
                        .texOffs(62, 87).addBox(-1.5F, 0.0F, -0.5F, 3.0F, 14.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(4.6F, 4.5F, 4.4F, 0.42F, 0.22F, -0.12F));

        bodyRoot.addOrReplaceChild(
                "streamer_left_inner",
                CubeListBuilder.create()
                        .texOffs(72, 87).addBox(-1.5F, 0.0F, -0.5F, 3.0F, 16.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(1.8F, 5.0F, 4.8F, 0.34F, 0.08F, -0.04F));

        bodyRoot.addOrReplaceChild(
                "streamer_right_inner",
                CubeListBuilder.create()
                        .texOffs(82, 87).addBox(-1.5F, 0.0F, -0.5F, 3.0F, 16.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-1.8F, 5.0F, 4.8F, 0.34F, -0.08F, 0.04F));

        bodyRoot.addOrReplaceChild(
                "streamer_right_outer",
                CubeListBuilder.create()
                        .texOffs(92, 87).addBox(-1.5F, 0.0F, -0.5F, 3.0F, 14.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-4.6F, 4.5F, 4.4F, 0.42F, -0.22F, 0.12F));

        return LayerDefinition.create(mesh, 128, 128);
    }

    @Override
    public void setupAnim(ObsidianEclipseArchonRenderState state) {
        super.setupAnim(state);
        this.resetPose();

        float age = Float.isFinite(state.ageInTicks) ? state.ageInTicks : 0.0F;
        float walkPos = Float.isFinite(state.walkAnimationPos) ? state.walkAnimationPos : 0.0F;
        float walkSpeed = Float.isFinite(state.walkAnimationSpeed)
                ? Math.clamp(state.walkAnimationSpeed, 0.0F, 1.5F) : 0.0F;
        float windup = Float.isFinite(state.windupProgress) ? Math.clamp(state.windupProgress, 0.0F, 1.0F) : 0.0F;
        float slash = Float.isFinite(state.slashProgress) ? Math.clamp(state.slashProgress, 0.0F, 1.0F) : 0.0F;
        float meteor = Float.isFinite(state.meteorProgress) ? Math.clamp(state.meteorProgress, 0.0F, 1.0F) : 0.0F;
        float roar = Float.isFinite(state.roarProgress) ? Math.clamp(state.roarProgress, 0.0F, 1.0F) : 0.0F;
        float headYaw = Float.isFinite(state.yRot) ? Math.clamp(state.yRot, -75.0F, 75.0F) * Mth.DEG_TO_RAD : 0.0F;
        float headPitch = Float.isFinite(state.xRot) ? Math.clamp(state.xRot, -45.0F, 45.0F) * Mth.DEG_TO_RAD : 0.0F;
        float deathTime = Float.isFinite(state.deathTime) ? Math.clamp(state.deathTime, 0.0F, 40.0F) : 0.0F;

        boolean phase2 = state.phase2Eclipse;
        boolean vortex = state.vortexActive;
        float tempo = phase2 ? 1.38F : 1.0F;

        // Regal levitating glide hover & slight forward lean when marching
        float hover = Mth.sin(age * 0.10F * tempo) * 1.15F;
        this.bodyRoot.y = 1.0F + hover - (vortex ? 1.4F : 0.0F) - (roar > 0.0F ? Mth.sin(roar * Mth.PI) * 1.8F : 0.0F);
        this.bodyRoot.xRot = 0.06F + walkSpeed * 0.14F - (roar > 0.0F ? Mth.sin(roar * Mth.PI) * 0.28F : 0.0F);

        // Head look & roar tilt
        this.head.yRot = headYaw * 0.72F;
        this.head.xRot = headPitch * 0.65F - (roar > 0.0F ? Mth.sin(roar * Mth.PI) * 0.35F : 0.0F);

        // Rotating floating obsidian eclipse halo + breathing solar-gold corona rays
        float haloSpin = age * (phase2 ? 0.095F : 0.052F) + (vortex ? age * 0.08F : 0.0F);
        this.eclipseHalo.zRot = haloSpin;
        this.eclipseHalo.y = -11.5F + Mth.sin(age * 0.14F * tempo) * 0.9F;
        float coronaPulse = 0.8F + Mth.sin(age * 0.18F * tempo) * 0.7F + (phase2 ? 0.9F : 0.0F);
        this.haloCoronaTop.y = -5.2F - coronaPulse;
        this.haloCoronaBottom.y = 5.2F + coronaPulse;
        this.haloCoronaLeft.x = 5.2F + coronaPulse;
        this.haloCoronaRight.x = -5.2F - coronaPulse;

        // Twin Crescent Blade Arms: windup raise -> sweeping cross-slash -> meteor skyward invocation
        float slashArc = slash > 0.0F ? Mth.sin(slash * Mth.PI) : 0.0F;
        float meteorLift = meteor > 0.0F ? Mth.sin(meteor * Mth.PI) : 0.0F;
        float walkSwing = Mth.cos(walkPos * 0.66F) * 0.22F * walkSpeed;

        this.armLeftUpper.xRot = -0.35F + walkSwing - windup * 1.15F + slashArc * 1.55F - meteorLift * 1.35F - (vortex ? 0.75F : 0.0F);
        this.armRightUpper.xRot = -0.35F - walkSwing - windup * 1.15F + slashArc * 1.55F - meteorLift * 1.35F - (vortex ? 0.75F : 0.0F);
        this.armLeftUpper.zRot = -0.18F - windup * 0.45F - (vortex ? 0.55F : 0.0F) - (roar > 0.0F ? Mth.sin(roar * Mth.PI) * 0.55F : 0.0F);
        this.armRightUpper.zRot = 0.18F + windup * 0.45F + (vortex ? 0.55F : 0.0F) + (roar > 0.0F ? Mth.sin(roar * Mth.PI) * 0.55F : 0.0F);

        this.armLeftForearm.xRot = -0.42F - windup * 0.35F + slashArc * 0.48F;
        this.armRightForearm.xRot = -0.42F - windup * 0.35F + slashArc * 0.48F;

        this.bladeLeft.xRot = 0.48F + slashArc * 0.95F - meteorLift * 0.42F;
        this.bladeRight.xRot = 0.48F + slashArc * 0.95F - meteorLift * 0.42F;

        // Articulated 12-bone Eclipse Wings (multi-harmonic majestic wingbeat + roar/vortex flare)
        float flap = Mth.sin(age * 0.13F * tempo) * (phase2 ? 0.34F : 0.24F);
        float flapLag = Mth.sin(age * 0.13F * tempo - 0.65F) * (phase2 ? 0.30F : 0.20F);
        float flapTip = Mth.sin(age * 0.13F * tempo - 1.25F) * (phase2 ? 0.28F : 0.18F);
        float flare = (vortex ? 0.36F : 0.0F) + (roar > 0.0F ? Mth.sin(roar * Mth.PI) * 0.42F : 0.0F);

        this.wingLeftRoot.yRot = -0.34F - flap - flare;
        this.wingLeftRoot.zRot = -0.26F - flap * 0.55F;
        this.wingLeftMid.yRot = -0.22F - flapLag * 0.90F;
        this.wingLeftMid.zRot = -0.24F - flapLag * 0.45F;
        this.wingLeftTip.yRot = -0.18F - flapTip * 0.85F;

        this.wingRightRoot.yRot = 0.34F + flap + flare;
        this.wingRightRoot.zRot = 0.26F + flap * 0.55F;
        this.wingRightMid.yRot = 0.22F + flapLag * 0.90F;
        this.wingRightMid.zRot = 0.24F + flapLag * 0.45F;
        this.wingRightTip.yRot = 0.18F + flapTip * 0.85F;

        for (int i = 0; i < FEATHERS_PER_WING; i++) {
            float fWave = Mth.sin(age * 0.16F * tempo - i * 0.55F) * 0.22F;
            this.wingLeftFeathers[i].xRot = 0.16F + fWave + (vortex ? 0.22F : 0.0F);
            this.wingRightFeathers[i].xRot = 0.16F + fWave + (vortex ? 0.22F : 0.0F);
        }

        // Four sweeping obsidian-gold cloak tail-streamers rippling behind the Archon
        for (int i = 0; i < STREAMER_COUNT; i++) {
            float sWave = Mth.sin(age * 0.14F * tempo + i * 0.95F) * (0.24F + walkSpeed * 0.22F);
            this.streamers[i].xRot = 0.36F + sWave + (vortex ? 0.32F : 0.0F);
            this.streamers[i].zRot = (i < 2 ? -0.08F : 0.08F) + Mth.cos(age * 0.11F + i) * 0.10F;
        }

        // Dramatic collapse on death
        if (deathTime > 0.0F) {
            float d = Math.clamp(deathTime / 20.0F, 0.0F, 1.0F);
            this.bodyRoot.xRot += d * 1.15F;
            this.bodyRoot.y += d * 5.0F;
            this.wingLeftRoot.zRot += d * 0.75F;
            this.wingRightRoot.zRot -= d * 0.75F;
        }
    }

    public ModelPart getBodyRoot() { return this.bodyRoot; }
    public ModelPart getHead() { return this.head; }
    public ModelPart getEclipseHalo() { return this.eclipseHalo; }
    public ModelPart getArmLeftUpper() { return this.armLeftUpper; }
    public ModelPart getArmRightUpper() { return this.armRightUpper; }
    public ModelPart getBladeLeft() { return this.bladeLeft; }
    public ModelPart getBladeRight() { return this.bladeRight; }
    public ModelPart getWingLeftRoot() { return this.wingLeftRoot; }
    public ModelPart getWingRightRoot() { return this.wingRightRoot; }
    public ModelPart getWingLeftTip() { return this.wingLeftTip; }
    public ModelPart getWingRightTip() { return this.wingRightTip; }
    public ModelPart getWingLeftFeather(int i) { return this.wingLeftFeathers[i]; }
    public ModelPart getWingRightFeather(int i) { return this.wingRightFeathers[i]; }
    public ModelPart getStreamer(int i) { return this.streamers[i]; }
}
