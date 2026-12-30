package com.latexcraft.v2.client.model;

import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.entity.weaver.ModMobWeaverV2;
import com.latexcraft.v2.entity.weaver.client.RubberWeaverRenderState;
import net.minecraft.client.model.EntityModel;
import net.minecraft.client.model.geom.ModelLayerLocation;
import net.minecraft.client.model.geom.ModelPart;
import net.minecraft.client.model.geom.PartPose;
import net.minecraft.client.model.geom.builders.CubeDeformation;
import net.minecraft.client.model.geom.builders.CubeListBuilder;
import net.minecraft.client.model.geom.builders.LayerDefinition;
import net.minecraft.client.model.geom.builders.MeshDefinition;
import net.minecraft.client.model.geom.builders.PartDefinition;
import net.minecraft.util.Mth;

/**
 * MC 26.4 8-legged biomechanical arachnid EntityModel for {@code latexcraft:rubber_weaver}
 * (128x128 Box UV).
 *
 * <p>Features an armored cephalothorax with 6 glowing clustered eyes, twin articulated glowing
 * mandibles and pedipalps, a bulbous glossy abdomen with pressurized violet ooze sacs and rear
 * spinneret, and 8 articulated two-segment bent arachnid legs.
 */
public class RubberWeaverModel extends EntityModel<RubberWeaverRenderState> {
    public static final ModelLayerLocation LAYER_LOCATION =
            new ModelLayerLocation(ModIdsV2.id(ModMobWeaverV2.ENTITY_ID), "main");

    public static final float BODY_REST_Y = 17.3F;
    private static final float[] LEG_Z_OFFSETS = {-6.4F, -4.4F, -2.4F, -0.4F};
    private static final float[] LEG_REST_Y_ANGLES = {-0.72F, -0.24F, 0.24F, 0.72F};
    private static final float[] LEG_REST_FEMUR_Z = {0.70F, 0.54F, 0.54F, 0.70F};
    private static final float[] LEG_REST_TIBIA_X = {-0.50F, -0.14F, 0.14F, 0.50F};
    private static final float[] LEG_REST_TIBIA_Z = {-0.22F, -0.21F, -0.21F, -0.22F};

    private final ModelPart body;
    private final ModelPart cephalothorax;
    private final ModelPart mandibleRight;
    private final ModelPart mandibleLeft;
    private final ModelPart pedipalpRight;
    private final ModelPart pedipalpLeft;
    private final ModelPart abdomen;

    private final ModelPart[] rightFemurs = new ModelPart[4];
    private final ModelPart[] rightTibias = new ModelPart[4];
    private final ModelPart[] leftFemurs = new ModelPart[4];
    private final ModelPart[] leftTibias = new ModelPart[4];

    public RubberWeaverModel(ModelPart root) {
        super(root);
        this.body = root.getChild("body");
        this.cephalothorax = this.body.getChild("cephalothorax");
        this.mandibleRight = this.cephalothorax.getChild("mandible_right");
        this.mandibleLeft = this.cephalothorax.getChild("mandible_left");
        this.pedipalpRight = this.cephalothorax.getChild("pedipalp_right");
        this.pedipalpLeft = this.cephalothorax.getChild("pedipalp_left");
        this.abdomen = this.body.getChild("abdomen");

        for (int i = 0; i < 4; i++) {
            String rn = "leg_r" + (i + 1);
            this.rightFemurs[i] = this.body.getChild(rn);
            this.rightTibias[i] = this.rightFemurs[i].getChild(rn + "_tibia");

            String ln = "leg_l" + (i + 1);
            this.leftFemurs[i] = this.body.getChild(ln);
            this.leftTibias[i] = this.leftFemurs[i].getChild(ln + "_tibia");
        }
    }

    public static LayerDefinition createBodyLayer() {
        MeshDefinition mesh = new MeshDefinition();
        PartDefinition root = mesh.getRoot();

        // Body center at Y=17.3; 8 high-arched, outward-splaying arachnid legs land cleanly at Y=24.0
        PartDefinition body = root.addOrReplaceChild("body",
                CubeListBuilder.create()
                        .texOffs(72, 0).addBox(-2.0F, -1.5F, -0.5F, 4.0F, 3.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, BODY_REST_Y, 0.0F));

        PartDefinition cephalothorax = body.addOrReplaceChild("cephalothorax",
                CubeListBuilder.create()
                        .texOffs(0, 0).addBox(-4.0F, -3.0F, -4.0F, 8.0F, 5.0F, 7.0F, CubeDeformation.NONE)
                        .texOffs(32, 0).addBox(-2.5F, -4.0F, -3.0F, 5.0F, 1.0F, 5.0F, CubeDeformation.NONE)
                        .texOffs(54, 0).addBox(-3.5F, -2.5F, -4.6F, 7.0F, 3.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.0F, -3.5F));

        cephalothorax.addOrReplaceChild("mandible_right",
                CubeListBuilder.create()
                        .texOffs(88, 0).addBox(-1.0F, -0.5F, -3.5F, 2.0F, 2.0F, 4.0F, CubeDeformation.NONE)
                        .texOffs(116, 0).addBox(-0.5F, 0.8F, -3.6F, 1.0F, 2.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-2.0F, 1.0F, -4.0F, 0.22F, 0.18F, 0.0F));

        cephalothorax.addOrReplaceChild("mandible_left",
                CubeListBuilder.create()
                        .texOffs(102, 0).addBox(-1.0F, -0.5F, -3.5F, 2.0F, 2.0F, 4.0F, CubeDeformation.NONE)
                        .texOffs(122, 0).addBox(-0.5F, 0.8F, -3.6F, 1.0F, 2.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(2.0F, 1.0F, -4.0F, 0.22F, -0.18F, 0.0F));

        cephalothorax.addOrReplaceChild("pedipalp_right",
                CubeListBuilder.create()
                        .texOffs(76, 27).addBox(-1.0F, -0.5F, -3.5F, 2.0F, 2.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-3.6F, 0.6F, -3.2F, 0.26F, 0.45F, 0.0F));

        cephalothorax.addOrReplaceChild("pedipalp_left",
                CubeListBuilder.create()
                        .texOffs(90, 27).addBox(-1.0F, -0.5F, -3.5F, 2.0F, 2.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(3.6F, 0.6F, -3.2F, 0.26F, -0.45F, 0.0F));

        body.addOrReplaceChild("abdomen",
                CubeListBuilder.create()
                        .texOffs(0, 14).addBox(-5.0F, -4.5F, 0.0F, 10.0F, 8.0F, 11.0F, CubeDeformation.NONE)
                        .texOffs(44, 14).addBox(-3.5F, -5.8F, 1.5F, 7.0F, 2.0F, 8.0F, CubeDeformation.NONE)
                        .texOffs(76, 14).addBox(-5.8F, -3.0F, 2.5F, 1.0F, 5.0F, 6.0F, CubeDeformation.NONE)
                        .texOffs(92, 14).addBox(4.8F, -3.0F, 2.5F, 1.0F, 5.0F, 6.0F, CubeDeformation.NONE)
                        .texOffs(108, 14).addBox(-2.0F, -1.5F, 10.8F, 4.0F, 3.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, -0.6F, 2.2F, 0.14F, 0.0F, 0.0F));

        // 8 Articulated 2-Segment Arachnid Legs anchored cleanly along the cephalothorax:
        // progressive ±0.72 / ±0.24 rad radial fan, high arched femurs, and outward-splaying tibias
        for (int i = 0; i < 4; i++) {
            int femurU = i * 22;
            int rightTibiaU = i * 10;
            int leftTibiaU = 44 + i * 10;

            PartDefinition rf = body.addOrReplaceChild("leg_r" + (i + 1),
                    CubeListBuilder.create()
                            .texOffs(femurU, 36).addBox(-8.0F, -1.0F, -1.0F, 8.0F, 2.0F, 2.0F, CubeDeformation.NONE),
                    PartPose.offsetAndRotation(
                            -3.6F, 0.0F, LEG_Z_OFFSETS[i],
                            0.0F, LEG_REST_Y_ANGLES[i], LEG_REST_FEMUR_Z[i]));
            rf.addOrReplaceChild("leg_r" + (i + 1) + "_tibia",
                    CubeListBuilder.create()
                            .texOffs(rightTibiaU, 78).addBox(-1.0F, 0.0F, -1.0F, 2.0F, 11.0F, 2.0F, CubeDeformation.NONE),
                    PartPose.offsetAndRotation(
                            -7.5F, 0.0F, 0.0F,
                            LEG_REST_TIBIA_X[i], 0.0F, LEG_REST_TIBIA_Z[i]));

            PartDefinition lf = body.addOrReplaceChild("leg_l" + (i + 1),
                    CubeListBuilder.create()
                            .texOffs(femurU, 56).addBox(0.0F, -1.0F, -1.0F, 8.0F, 2.0F, 2.0F, CubeDeformation.NONE),
                    PartPose.offsetAndRotation(
                            3.6F, 0.0F, LEG_Z_OFFSETS[i],
                            0.0F, -LEG_REST_Y_ANGLES[i], -LEG_REST_FEMUR_Z[i]));
            lf.addOrReplaceChild("leg_l" + (i + 1) + "_tibia",
                    CubeListBuilder.create()
                            .texOffs(leftTibiaU, 78).addBox(-1.0F, 0.0F, -1.0F, 2.0F, 11.0F, 2.0F, CubeDeformation.NONE),
                    PartPose.offsetAndRotation(
                            7.5F, 0.0F, 0.0F,
                            LEG_REST_TIBIA_X[i], 0.0F, -LEG_REST_TIBIA_Z[i]));
        }

        return LayerDefinition.create(mesh, 128, 128);
    }

    @Override
    public void setupAnim(RubberWeaverRenderState state) {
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

        // 1. Cephalothorax tracks prey subtly + skitter body tilt
        float headYaw = Float.isFinite(state.yRot) ? Math.clamp(state.yRot, -40.0F, 40.0F) * Mth.DEG_TO_RAD * 0.6F : 0.0F;
        float headPitch = Float.isFinite(state.xRot) ? Math.clamp(state.xRot, -25.0F, 25.0F) * Mth.DEG_TO_RAD * 0.5F : 0.0F;
        this.cephalothorax.yRot = headYaw * aliveScale;
        this.cephalothorax.xRot = headPitch * aliveScale;

        // 2. Pressurized abdomen breathing + synchronized walk bob/roll + web-spit wind-up telegraph
        float gait = walkPos * 0.92F;
        float walkBob = -Math.abs(Mth.sin(gait)) * 0.38F * walkSpeed * aliveScale;
        float walkRoll = Mth.sin(gait) * 0.025F * walkSpeed * aliveScale;
        float pulse = Mth.sin(age * 0.16F) * aliveScale;
        float chargeProg = state.spitCharging
                ? Math.clamp(Math.max(0.25F, state.spitChargeProgress), 0.0F, 1.0F) * aliveScale
                : 0.0F;
        float recoilNorm = Float.isFinite(state.spitRecoilProgress)
                ? Math.clamp(state.spitRecoilProgress, 0.0F, 1.0F)
                : 0.0F;
        float recoil = Mth.sin(recoilNorm * Mth.PI) * aliveScale;

        float chargeTremor = chargeProg > 0.01F ? Mth.sin(age * 0.85F) * 0.06F * chargeProg : 0.0F;
        this.abdomen.xRot += pulse * 0.055F + Math.abs(Mth.sin(gait)) * 0.04F * walkSpeed * aliveScale
                + chargeProg * 0.34F + chargeTremor - recoil * 0.36F;
        this.body.y += pulse * 0.18F + walkBob - chargeProg * 0.85F;
        this.body.xRot -= chargeProg * 0.14F - walkSpeed * 0.05F * aliveScale;
        this.body.zRot += walkRoll;

        // 3. Mandibles & pedipalps: rhythmic idle twitch, venomous clicking, telegraph spread + bite flare
        float biteNorm = Float.isFinite(state.biteProgress) ? Math.clamp(state.biteProgress, 0.0F, 1.0F) : 0.0F;
        float bite = Mth.sin(biteNorm * Mth.PI) * aliveScale;
        float click = (Mth.sin(age * 0.32F) * 0.10F) * aliveScale + chargeProg * 0.34F + bite * 0.52F;
        this.mandibleRight.yRot += click;
        this.mandibleLeft.yRot -= click;
        this.mandibleRight.xRot -= bite * 0.40F + chargeProg * 0.18F;
        this.mandibleLeft.xRot -= bite * 0.40F + chargeProg * 0.18F;
        float palpTwitchR = (Mth.cos(age * 0.24F) * 0.12F + Math.max(0.0F, Mth.sin(age * 0.11F) - 0.72F) * 0.28F) * aliveScale;
        float palpTwitchL = (Mth.sin(age * 0.24F) * 0.12F + Math.max(0.0F, Mth.cos(age * 0.13F) - 0.72F) * 0.28F) * aliveScale;
        this.pedipalpRight.xRot += palpTwitchR - bite * 0.28F - chargeProg * 0.36F;
        this.pedipalpLeft.xRot += palpTwitchL - bite * 0.28F - chargeProg * 0.36F;
        this.pedipalpRight.yRot += Mth.sin(age * 0.19F) * 0.08F * aliveScale;
        this.pedipalpLeft.yRot -= Mth.cos(age * 0.19F) * 0.08F * aliveScale;

        // 4. True alternating tetrapod arachnid gait:
        //    Group A (R0, L1, R2, L3) vs Group B (L0, R1, L2, R3), strictly 180 deg out of phase
        //    with zero per-leg phase drift so adjacent legs never cross or scissor.
        for (int i = 0; i < 4; i++) {
            float phaseR = (i % 2 == 0) ? gait : (gait + Mth.PI);
            float phaseL = (i % 2 == 0) ? (gait + Mth.PI) : gait;

            // Swing (sin > 0): lift femur, curl tibia slightly then reach outward to plant;
            // Stance (sin <= 0): foot planted firmly, sweeping smoothly backward to drive body forward.
            float swingR = Mth.cos(phaseR) * 0.20F * walkSpeed * aliveScale;
            float liftR = Math.max(0.0F, Mth.sin(phaseR)) * walkSpeed * aliveScale;
            float reachR = liftR * Math.max(0.0F, -Mth.cos(phaseR));
            float outerCompR = (i == 0 || i == 3) ? Math.abs(swingR) * 0.35F : 0.0F;

            this.rightFemurs[i].yRot += swingR;
            this.rightFemurs[i].zRot += liftR * 0.26F + outerCompR + pulse * 0.018F;
            this.rightTibias[i].zRot += -liftR * 0.16F + reachR * 0.10F - outerCompR * 0.5F - pulse * 0.012F;

            float swingL = Mth.cos(phaseL) * 0.20F * walkSpeed * aliveScale;
            float liftL = Math.max(0.0F, Mth.sin(phaseL)) * walkSpeed * aliveScale;
            float reachL = liftL * Math.max(0.0F, -Mth.cos(phaseL));
            float outerCompL = (i == 0 || i == 3) ? Math.abs(swingL) * 0.35F : 0.0F;

            this.leftFemurs[i].yRot -= swingL;
            this.leftFemurs[i].zRot -= liftL * 0.26F + outerCompL + pulse * 0.018F;
            this.leftTibias[i].zRot -= -liftL * 0.16F + reachL * 0.10F - outerCompL * 0.5F - pulse * 0.012F;
        }

        // Front leg pair raises & flares forward menacingly during web-spit wind-up telegraph
        if (chargeProg > 0.01F) {
            this.rightFemurs[0].yRot -= 0.14F * chargeProg;
            this.leftFemurs[0].yRot += 0.14F * chargeProg;
            this.rightFemurs[0].zRot += 0.40F * chargeProg;
            this.leftFemurs[0].zRot -= 0.40F * chargeProg;
            this.rightTibias[0].zRot -= 0.24F * chargeProg;
            this.leftTibias[0].zRot += 0.24F * chargeProg;
        }

        // 5. Classic arachnid death curl-in collapse (femurs lift, tibias curl inward underneath)
        if (deathFactor > 0.001F) {
            float ease = deathFactor * deathFactor * (3.0F - 2.0F * deathFactor);
            this.body.y += 4.2F * ease;
            this.abdomen.xRot -= 0.32F * ease;
            this.mandibleRight.xRot += 0.35F * ease;
            this.mandibleLeft.xRot += 0.35F * ease;
            for (int i = 0; i < 4; i++) {
                this.rightFemurs[i].zRot += 0.44F * ease;
                this.leftFemurs[i].zRot -= 0.44F * ease;
                this.rightTibias[i].zRot -= 0.95F * ease;
                this.leftTibias[i].zRot += 0.95F * ease;
            }
        }
    }
}
