package com.latexcraft.v3.mob.crystal.client;

import com.latexcraft.v3.mob.crystal.CrystalMobsV3Ids;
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
 * Articulated MC 26.4 model for {@code latexcraft:v3_chrome_drone_automaton} (64x64 strict
 * zero-overlap Box-UV, 16 cubes: chamfered chrome-latex central security orb, recessed glowing
 * front optic iris, dorsal antenna fin, hover-repulsor thruster core, twin side stun-bolt emitter
 * pods, and two counter-rotating gyroscopic stabilizer rings).
 */
public final class ChromeDroneAutomatonModel extends EntityModel<ChromeDroneAutomatonRenderState> {

    public static final ModelLayerLocation LAYER_LOCATION = new ModelLayerLocation(
            CrystalMobsV3Ids.id(CrystalMobsV3Ids.CHROME_DRONE_AUTOMATON), "main");

    public static final Identifier TEXTURE_LOCATION = CrystalMobsV3Ids.id(
            "textures/entity/v3/" + CrystalMobsV3Ids.CHROME_DRONE_AUTOMATON + ".png");

    public static final Identifier EMISSIVE_TEXTURE_LOCATION = CrystalMobsV3Ids.id(
            "textures/entity/v3/" + CrystalMobsV3Ids.CHROME_DRONE_AUTOMATON + "_emissive.png");

    private final ModelPart coreOrb;
    private final ModelPart emitterLeft;
    private final ModelPart emitterRight;
    private final ModelPart gyroRingA;
    private final ModelPart gyroRingB;

    public ChromeDroneAutomatonModel(ModelPart root) {
        super(root);
        this.coreOrb = root.getChild("core_orb");
        this.emitterLeft = this.coreOrb.getChild("emitter_left");
        this.emitterRight = this.coreOrb.getChild("emitter_right");
        this.gyroRingA = this.coreOrb.getChild("gyro_ring_a");
        this.gyroRingB = this.coreOrb.getChild("gyro_ring_b");
    }

    public static LayerDefinition createBodyLayer() {
        MeshDefinition mesh = new MeshDefinition();
        PartDefinition root = mesh.getRoot();

        // Central chamfered hovering chrome-latex security orb
        PartDefinition coreOrb = root.addOrReplaceChild(
                "core_orb",
                CubeListBuilder.create()
                        .texOffs(0, 0).addBox(-4.0F, -4.0F, -4.0F, 8.0F, 8.0F, 8.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 15.0F, 0.0F));

        coreOrb.addOrReplaceChild(
                "shell_top",
                CubeListBuilder.create()
                        .texOffs(32, 0).addBox(-3.0F, -5.0F, -3.0F, 6.0F, 1.0F, 6.0F, CubeDeformation.NONE),
                PartPose.ZERO);

        coreOrb.addOrReplaceChild(
                "shell_bottom",
                CubeListBuilder.create()
                        .texOffs(32, 7).addBox(-3.0F, 4.0F, -3.0F, 6.0F, 1.0F, 6.0F, CubeDeformation.NONE),
                PartPose.ZERO);

        coreOrb.addOrReplaceChild(
                "optic_lens",
                CubeListBuilder.create()
                        .texOffs(0, 16).addBox(-2.0F, -2.0F, -5.0F, 4.0F, 4.0F, 2.0F, CubeDeformation.NONE),
                PartPose.ZERO);

        coreOrb.addOrReplaceChild(
                "antenna_fin",
                CubeListBuilder.create()
                        .texOffs(12, 16).addBox(-0.5F, -9.0F, -1.0F, 1.0F, 4.0F, 4.0F, CubeDeformation.NONE),
                PartPose.ZERO);

        coreOrb.addOrReplaceChild(
                "thruster_core",
                CubeListBuilder.create()
                        .texOffs(22, 16).addBox(-1.5F, 5.0F, -1.5F, 3.0F, 2.0F, 3.0F, CubeDeformation.NONE),
                PartPose.ZERO);

        // Twin side stun-latex bolt emitter pods
        coreOrb.addOrReplaceChild(
                "emitter_left",
                CubeListBuilder.create()
                        .texOffs(0, 24).addBox(-1.0F, -1.5F, -3.5F, 2.0F, 3.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offset(5.5F, 0.5F, -0.5F));

        coreOrb.addOrReplaceChild(
                "emitter_right",
                CubeListBuilder.create()
                        .texOffs(16, 24).addBox(-1.0F, -1.5F, -3.5F, 2.0F, 3.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offset(-5.5F, 0.5F, -0.5F));

        // Outer horizontal-tilted gyroscopic ring (4 segments, zero UV overlap)
        coreOrb.addOrReplaceChild(
                "gyro_ring_a",
                CubeListBuilder.create()
                        .texOffs(0, 34).addBox(-6.0F, -0.5F, -7.0F, 12.0F, 1.0F, 1.0F, CubeDeformation.NONE)
                        .texOffs(26, 34).addBox(-6.0F, -0.5F, 6.0F, 12.0F, 1.0F, 1.0F, CubeDeformation.NONE)
                        .texOffs(0, 36).addBox(6.0F, -0.5F, -6.0F, 1.0F, 1.0F, 12.0F, CubeDeformation.NONE)
                        .texOffs(26, 36).addBox(-7.0F, -0.5F, -6.0F, 1.0F, 1.0F, 12.0F, CubeDeformation.NONE),
                PartPose.rotation(0.28F, 0.0F, -0.18F));

        // Inner vertical counter-rotating gyroscopic ring (4 segments, zero UV overlap)
        coreOrb.addOrReplaceChild(
                "gyro_ring_b",
                CubeListBuilder.create()
                        .texOffs(0, 50).addBox(-5.0F, -6.0F, -0.5F, 10.0F, 1.0F, 1.0F, CubeDeformation.NONE)
                        .texOffs(22, 50).addBox(-5.0F, 5.0F, -0.5F, 10.0F, 1.0F, 1.0F, CubeDeformation.NONE)
                        .texOffs(0, 52).addBox(5.0F, -5.0F, -0.5F, 1.0F, 10.0F, 1.0F, CubeDeformation.NONE)
                        .texOffs(4, 52).addBox(-6.0F, -5.0F, -0.5F, 1.0F, 10.0F, 1.0F, CubeDeformation.NONE),
                PartPose.rotation(0.0F, 0.35F, 0.16F));

        return LayerDefinition.create(mesh, 64, 64);
    }

    @Override
    public void setupAnim(ChromeDroneAutomatonRenderState state) {
        super.setupAnim(state);
        this.resetPose();

        float age = Float.isFinite(state.ageInTicks) ? state.ageInTicks : 0.0F;
        float pitch = Float.isFinite(state.xRot) ? Math.clamp(state.xRot * Mth.DEG_TO_RAD, -0.55F, 0.55F) : 0.0F;

        // Smooth hovering levitation bob + slight forward pitch toward target
        this.coreOrb.y += Mth.sin(age * 0.16F) * 1.15F;
        this.coreOrb.xRot = pitch * 0.55F;

        // Counter-rotating gyroscopic rings speed up when locking on to fire a stun-latex bolt
        float spinRate = state.lockingOn ? 0.22F : 0.085F;
        this.gyroRingA.yRot = age * spinRate;
        this.gyroRingA.zRot = -0.18F + Mth.sin(age * 0.10F) * 0.14F;
        this.gyroRingB.yRot = -age * (spinRate * 1.25F);
        this.gyroRingB.xRot = Mth.cos(age * 0.12F) * 0.22F;

        // Crisp muzzle recoil kick when firing stun-latex bolts
        float recoil = state.recoilTicks > 0 ? Math.min(state.recoilTicks, 8) * 0.22F : 0.0F;
        this.emitterLeft.z += recoil;
        this.emitterRight.z += recoil;
        if (state.lockingOn) {
            this.emitterLeft.xRot = -0.12F;
            this.emitterRight.xRot = -0.12F;
        }
    }
}
