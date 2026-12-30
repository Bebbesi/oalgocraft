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

        // Body center at Y=16.0; 8 arched legs land cleanly at Y=24.0
        PartDefinition body = root.addOrReplaceChild("body",
                CubeListBuilder.create()
                        .texOffs(72, 0).addBox(-2.0F, -1.5F, -0.5F, 4.0F, 3.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 16.0F, 0.0F));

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

        // 8 Articulated 2-Segment Bent Arachnid Legs (4 symmetric pairs)
        float[] zOffsets = {-5.4F, -3.2F, -1.0F, 1.2F};
        float[] yAngles = {-0.62F, -0.22F, 0.22F, 0.62F};

        for (int i = 0; i < 4; i++) {
            int femurU = i * 22;
            int rightTibiaU = i * 10;
            int leftTibiaU = 44 + i * 10;

            PartDefinition rf = body.addOrReplaceChild("leg_r" + (i + 1),
                    CubeListBuilder.create()
                            .texOffs(femurU, 36).addBox(-8.0F, -1.0F, -1.0F, 8.0F, 2.0F, 2.0F, CubeDeformation.NONE),
                    PartPose.offsetAndRotation(-3.6F, 0.0F, zOffsets[i], 0.0F, yAngles[i], 0.42F));
            rf.addOrReplaceChild("leg_r" + (i + 1) + "_tibia",
                    CubeListBuilder.create()
                            .texOffs(rightTibiaU, 78).addBox(-1.0F, 0.0F, -1.0F, 2.0F, 11.0F, 2.0F, CubeDeformation.NONE),
                    PartPose.offsetAndRotation(-7.5F, 0.0F, 0.0F, 0.0F, 0.0F, -0.68F));

            PartDefinition lf = body.addOrReplaceChild("leg_l" + (i + 1),
                    CubeListBuilder.create()
                            .texOffs(femurU, 56).addBox(0.0F, -1.0F, -1.0F, 8.0F, 2.0F, 2.0F, CubeDeformation.NONE),
                    PartPose.offsetAndRotation(3.6F, 0.0F, zOffsets[i], 0.0F, -yAngles[i], -0.42F));
            lf.addOrReplaceChild("leg_l" + (i + 1) + "_tibia",
                    CubeListBuilder.create()
                            .texOffs(leftTibiaU, 78).addBox(-1.0F, 0.0F, -1.0F, 2.0F, 11.0F, 2.0F, CubeDeformation.NONE),
                    PartPose.offsetAndRotation(7.5F, 0.0F, 0.0F, 0.0F, 0.0F, 0.68F));
        }

        return LayerDefinition.create(mesh, 128, 128);
    }

    @Override
    public void setupAnim(RubberWeaverRenderState state) {
        super.setupAnim(state);
        this.resetPose();

        float age = state.ageInTicks;
        float walkPos = state.walkAnimationPos;
        float walkSpeed = Math.clamp(state.walkAnimationSpeed, 0.0F, 1.0F);

        // Cephalothorax tracks prey subtly
        this.cephalothorax.yRot = Math.clamp(state.yRot, -40.0F, 40.0F) * Mth.DEG_TO_RAD * 0.6F;
        this.cephalothorax.xRot = Math.clamp(state.xRot, -25.0F, 25.0F) * Mth.DEG_TO_RAD * 0.5F;

        // Pressurized abdomen breathing + spit charge / recoil heave
        float pulse = Mth.sin(age * 0.16F);
        float recoil = Mth.sin(Math.clamp(state.spitRecoilProgress, 0.0F, 1.0F) * Mth.PI);
        float chargeLift = state.spitCharging ? (0.22F + 0.08F * Mth.sin(age * 0.55F)) : 0.0F;
        this.abdomen.xRot += pulse * 0.05F + chargeLift - recoil * 0.30F;
        this.body.y += pulse * 0.25F + (state.spitCharging ? -0.6F : 0.0F);

        // Mandibles & pedipalps: venomous clicking + wide bite flare
        float bite = Mth.sin(Math.clamp(state.biteProgress, 0.0F, 1.0F) * Mth.PI);
        float click = Mth.sin(age * 0.32F) * 0.10F + (state.spitCharging ? 0.22F : 0.0F) + bite * 0.45F;
        this.mandibleRight.yRot += click;
        this.mandibleLeft.yRot -= click;
        this.mandibleRight.xRot -= bite * 0.35F;
        this.mandibleLeft.xRot -= bite * 0.35F;
        this.pedipalpRight.xRot += Mth.cos(age * 0.24F) * 0.14F - bite * 0.25F;
        this.pedipalpLeft.xRot += Mth.sin(age * 0.24F) * 0.14F - bite * 0.25F;

        // Alternating tetrapod arachnid gait across all 8 legs
        float gait = walkPos * 0.95F;
        for (int i = 0; i < 4; i++) {
            float phaseR = gait + (i % 2 == 0 ? 0.0F : Mth.PI) + i * 0.35F;
            float phaseL = gait + (i % 2 == 0 ? Mth.PI : 0.0F) + i * 0.35F;

            float swingR = Mth.cos(phaseR) * 0.34F * walkSpeed;
            float liftR = Math.max(0.0F, Mth.sin(phaseR)) * 0.28F * walkSpeed;
            this.rightFemurs[i].yRot += swingR;
            this.rightFemurs[i].zRot += liftR + pulse * 0.02F;
            this.rightTibias[i].zRot -= liftR * 0.65F;

            float swingL = Mth.cos(phaseL) * 0.34F * walkSpeed;
            float liftL = Math.max(0.0F, Mth.sin(phaseL)) * 0.28F * walkSpeed;
            this.leftFemurs[i].yRot -= swingL;
            this.leftFemurs[i].zRot -= liftL + pulse * 0.02F;
            this.leftTibias[i].zRot += liftL * 0.65F;
        }
    }
}
