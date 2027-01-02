package com.latexcraft.v3.mob.lush.client;

import com.latexcraft.ModIds;
import com.latexcraft.v3.mob.lush.AmberSapBeetleEntity;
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
 * Articulated MC 26.4 {@link EntityModel} for {@code latexcraft:v3_amber_sap_beetle}
 * (128x128 non-overlapping Box UV, flush {@code Y=24.0} 6-leg stance, zero per-frame allocations).
 *
 * <p>Features twin split iridescent amber elytra shells, a glowing dorsal amber sap reservoir dome
 * that breathes with stored sap level, sap-scooping mandibles, swaying antennae, and 6 legs driven
 * by an authentic insect alternating tripod gait.
 */
public final class AmberSapBeetleModel extends EntityModel<AmberSapBeetleRenderState> {

    public static final ModelLayerLocation LAYER_LOCATION =
            new ModelLayerLocation(ModIds.id(AmberSapBeetleEntity.ENTITY_ID), "main");

    public static final int LEG_COUNT = 6;

    private final ModelPart bodyRoot;
    private final ModelPart elytraLeft;
    private final ModelPart elytraRight;
    private final ModelPart amberSac;
    private final ModelPart head;
    private final ModelPart mandibleLeft;
    private final ModelPart mandibleRight;
    private final ModelPart antennaLeft;
    private final ModelPart antennaRight;
    private final ModelPart[] legs = new ModelPart[LEG_COUNT];

    public AmberSapBeetleModel(ModelPart root) {
        super(root);
        this.bodyRoot = root.getChild("body_root");
        this.elytraLeft = this.bodyRoot.getChild("elytra_left");
        this.elytraRight = this.bodyRoot.getChild("elytra_right");
        this.amberSac = this.bodyRoot.getChild("amber_sac");
        this.head = this.bodyRoot.getChild("head");
        this.mandibleLeft = this.head.getChild("mandible_left");
        this.mandibleRight = this.head.getChild("mandible_right");
        this.antennaLeft = this.head.getChild("antenna_left");
        this.antennaRight = this.head.getChild("antenna_right");

        this.legs[0] = this.bodyRoot.getChild("leg_l0");
        this.legs[1] = this.bodyRoot.getChild("leg_l1");
        this.legs[2] = this.bodyRoot.getChild("leg_l2");
        this.legs[3] = this.bodyRoot.getChild("leg_r0");
        this.legs[4] = this.bodyRoot.getChild("leg_r1");
        this.legs[5] = this.bodyRoot.getChild("leg_r2");
    }

    public static LayerDefinition createBodyLayer() {
        MeshDefinition mesh = new MeshDefinition();
        PartDefinition root = mesh.getRoot();

        // Ground at Y=24.0: body_root (19.5) + leg offset (-0.5) + leg drop (5.0) = 24.0
        PartDefinition bodyRoot = root.addOrReplaceChild(
                "body_root",
                CubeListBuilder.create()
                        .texOffs(0, 0).addBox(-4.5F, -2.0F, -5.0F, 9.0F, 4.0F, 11.0F, CubeDeformation.NONE)
                        .texOffs(44, 0).addBox(-4.0F, -3.4F, -5.8F, 8.0F, 3.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 19.5F, 0.0F)
        );

        bodyRoot.addOrReplaceChild(
                "elytra_left",
                CubeListBuilder.create()
                        .texOffs(0, 18).addBox(0.0F, -2.2F, 0.0F, 4.0F, 3.0F, 8.0F, CubeDeformation.NONE),
                PartPose.offset(0.2F, -2.6F, -1.0F)
        );

        bodyRoot.addOrReplaceChild(
                "elytra_right",
                CubeListBuilder.create()
                        .texOffs(28, 18).addBox(-4.0F, -2.2F, 0.0F, 4.0F, 3.0F, 8.0F, CubeDeformation.NONE),
                PartPose.offset(-0.2F, -2.6F, -1.0F)
        );

        bodyRoot.addOrReplaceChild(
                "amber_sac",
                CubeListBuilder.create()
                        .texOffs(56, 18).addBox(-2.5F, -1.6F, -2.5F, 5.0F, 3.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -4.6F, 2.5F)
        );

        bodyRoot.addOrReplaceChild(
                "amber_crest",
                CubeListBuilder.create()
                        .texOffs(80, 18).addBox(-1.0F, -2.0F, -1.0F, 2.0F, 2.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, -3.8F, -3.5F, 0.22F, 0.0F, 0.0F)
        );

        PartDefinition head = bodyRoot.addOrReplaceChild(
                "head",
                CubeListBuilder.create()
                        .texOffs(74, 0).addBox(-3.0F, -2.0F, -3.5F, 6.0F, 4.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -0.8F, -5.8F)
        );

        head.addOrReplaceChild(
                "mandible_left",
                CubeListBuilder.create()
                        .texOffs(98, 0).addBox(-0.8F, -0.6F, -4.0F, 2.0F, 1.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(1.8F, 0.4F, -3.2F, 0.08F, 0.28F, 0.0F)
        );

        head.addOrReplaceChild(
                "mandible_right",
                CubeListBuilder.create()
                        .texOffs(98, 8).addBox(-1.2F, -0.6F, -4.0F, 2.0F, 1.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-1.8F, 0.4F, -3.2F, 0.08F, -0.28F, 0.0F)
        );

        head.addOrReplaceChild(
                "antenna_left",
                CubeListBuilder.create()
                        .texOffs(98, 16).addBox(-0.5F, -0.5F, -4.5F, 1.0F, 1.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(1.8F, -1.6F, -2.8F, -0.40F, -0.34F, 0.0F)
        );

        head.addOrReplaceChild(
                "antenna_right",
                CubeListBuilder.create()
                        .texOffs(98, 24).addBox(-0.5F, -0.5F, -4.5F, 1.0F, 1.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-1.8F, -1.6F, -2.8F, -0.40F, 0.34F, 0.0F)
        );

        // 6 outward-splayed jointed legs contacting Y = 24.0 cleanly
        addLeftLeg(bodyRoot, "leg_l0", 0, 34, 0, 40, 4.2F, -0.5F, -3.2F, 0.22F);
        addLeftLeg(bodyRoot, "leg_l1", 16, 34, 16, 40, 4.4F, -0.5F, 0.4F, 0.0F);
        addLeftLeg(bodyRoot, "leg_l2", 32, 34, 32, 40, 4.2F, -0.5F, 3.8F, -0.24F);

        addRightLeg(bodyRoot, "leg_r0", 48, 34, 48, 40, -4.2F, -0.5F, -3.2F, -0.22F);
        addRightLeg(bodyRoot, "leg_r1", 64, 34, 64, 40, -4.4F, -0.5F, 0.4F, 0.0F);
        addRightLeg(bodyRoot, "leg_r2", 80, 34, 80, 40, -4.2F, -0.5F, 3.8F, 0.24F);

        return LayerDefinition.create(mesh, 128, 128);
    }

    private static void addLeftLeg(
            PartDefinition parent, String name,
            int u1, int v1, int u2, int v2,
            float ox, float oy, float oz, float yRot
    ) {
        parent.addOrReplaceChild(
                name,
                CubeListBuilder.create()
                        .texOffs(u1, v1).addBox(0.0F, -0.5F, -1.0F, 4.0F, 1.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(u2, v2).addBox(3.0F, 0.0F, -0.8F, 1.0F, 5.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(ox, oy, oz, 0.0F, yRot, 0.0F)
        );
    }

    private static void addRightLeg(
            PartDefinition parent, String name,
            int u1, int v1, int u2, int v2,
            float ox, float oy, float oz, float yRot
    ) {
        parent.addOrReplaceChild(
                name,
                CubeListBuilder.create()
                        .texOffs(u1, v1).addBox(-4.0F, -0.5F, -1.0F, 4.0F, 1.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(u2, v2).addBox(-4.0F, 0.0F, -0.8F, 1.0F, 5.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(ox, oy, oz, 0.0F, yRot, 0.0F)
        );
    }

    @Override
    public void setupAnim(AmberSapBeetleRenderState state) {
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
        float alive = 1.0F - deathFactor;

        float headYaw = Float.isFinite(state.yRot) ? Math.clamp(state.yRot, -45.0F, 45.0F) * Mth.DEG_TO_RAD : 0.0F;
        float headPitch = Float.isFinite(state.xRot) ? Math.clamp(state.xRot, -25.0F, 25.0F) * Mth.DEG_TO_RAD : 0.0F;
        this.head.yRot = headYaw * 0.70F * alive;
        this.head.xRot = headPitch * 0.65F * alive;

        // Dorsal amber sap-sac gentle pulse scaled by stored sap fullness
        float sapBoost = 0.08F + Math.clamp(state.sapLevel, 0, AmberSapBeetleEntity.MAX_SAP_LEVEL) * 0.04F;
        this.amberSac.y += Mth.sin(age * 0.14F) * sapBoost * alive;

        // Authentic alternating insect tripod gait (L0+R1+L2 vs R0+L1+R2)
        float gaitSpeed = state.startled ? 1.45F : 1.0F;
        float phase = walkPos * 1.15F * gaitSpeed;
        float swingA = Mth.sin(phase) * 0.42F * walkSpeed * alive;
        float swingB = -swingA;
        float liftA = Math.max(0.0F, Mth.cos(phase)) * 0.24F * walkSpeed * alive;
        float liftB = Math.max(0.0F, -Mth.cos(phase)) * 0.24F * walkSpeed * alive;

        // Left legs (0, 1, 2)
        this.legs[0].yRot += swingA;
        this.legs[0].zRot -= liftA;
        this.legs[1].yRot += swingB;
        this.legs[1].zRot -= liftB;
        this.legs[2].yRot += swingA;
        this.legs[2].zRot -= liftA;

        // Right legs (3, 4, 5)
        this.legs[3].yRot -= swingB;
        this.legs[3].zRot += liftB;
        this.legs[4].yRot -= swingA;
        this.legs[4].zRot += liftA;
        this.legs[5].yRot -= swingB;
        this.legs[5].zRot += liftB;

        // Rhythmic sap-harvesting mandible scoop & head bob
        float mandibleSnap = state.harvesting
                ? (Mth.sin(age * 0.55F) * 0.24F * alive)
                : (Mth.sin(age * 0.16F) * 0.07F * alive);
        this.mandibleLeft.yRot -= mandibleSnap;
        this.mandibleRight.yRot += mandibleSnap;
        if (state.harvesting && alive > 0.05F) {
            this.head.xRot += 0.22F * alive + Mth.sin(age * 0.45F) * 0.10F * alive;
        }

        // Expressive antenna sweeps
        float antWave = Mth.sin(age * (state.harvesting ? 0.36F : 0.18F)) * 0.16F * alive;
        this.antennaLeft.xRot += antWave;
        this.antennaRight.xRot -= antWave;

        // Startled elytra flutter
        if (state.startled && alive > 0.05F) {
            float flutter = (0.14F + Math.abs(Mth.sin(age * 0.72F)) * 0.18F) * alive;
            this.elytraLeft.yRot += flutter;
            this.elytraRight.yRot -= flutter;
            this.elytraLeft.xRot += flutter * 0.45F;
            this.elytraRight.xRot += flutter * 0.45F;
        }

        // Smooth death curl
        if (deathFactor > 0.001F) {
            float ease = deathFactor * deathFactor * (3.0F - 2.0F * deathFactor);
            this.bodyRoot.y += 2.6F * ease;
            this.bodyRoot.zRot += 0.35F * ease;
            for (int i = 0; i < 3; i++) {
                this.legs[i].zRot += 0.52F * ease;
                this.legs[i + 3].zRot -= 0.52F * ease;
            }
        }
    }
}
