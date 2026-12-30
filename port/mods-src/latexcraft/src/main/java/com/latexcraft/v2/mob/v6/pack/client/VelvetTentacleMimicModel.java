package com.latexcraft.v2.mob.v6.pack.client;

import com.latexcraft.v2.mob.v6.pack.VelvetTentacleMimicEntity;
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
 * MC 26.4 articulated ambush botanical-tentacle horror {@link EntityModel} for
 * {@code latexcraft:velvet_tentacle_mimic} (128x128 non-overlapping Box UV, 24 cubes,
 * zero Z-fighting, zero per-frame allocations).
 *
 * <p>Features an anchored velvet calyx with 4 spreading root claws, a glowing inner rose eye-core,
 * 4 blooming velvet maw petals ({@code petal_0..petal_3}), and 4 articulated 3-segment whipping
 * tendrils ({@code tentacle_0..tentacle_3} × {@code base/mid/tip}) that fold tightly when dormant
 * and lash outward during ambushes.
 */
public class VelvetTentacleMimicModel extends EntityModel<VelvetTentacleMimicRenderState> {
    public static final ModelLayerLocation LAYER_LOCATION = new ModelLayerLocation(
            Identifier.fromNamespaceAndPath("latexcraft", VelvetTentacleMimicEntity.ENTITY_ID), "main");

    public static final int TENTACLE_COUNT = 4;
    public static final int PETAL_COUNT = 4;

    private final ModelPart rootBase;
    private final ModelPart stalk;
    private final ModelPart budCore;
    private final ModelPart eyePupil;
    private final ModelPart[] petals = new ModelPart[PETAL_COUNT];
    private final ModelPart[] tentacleBases = new ModelPart[TENTACLE_COUNT];
    private final ModelPart[] tentacleMids = new ModelPart[TENTACLE_COUNT];
    private final ModelPart[] tentacleTips = new ModelPart[TENTACLE_COUNT];
    private final ModelPart[] rootClaws = new ModelPart[4];

    public VelvetTentacleMimicModel(ModelPart root) {
        super(root);
        this.rootBase = root.getChild("root_base");
        this.stalk = this.rootBase.getChild("stalk");
        this.budCore = this.stalk.getChild("bud_core");
        this.eyePupil = this.budCore.getChild("eye_pupil");

        for (int i = 0; i < PETAL_COUNT; i++) {
            this.petals[i] = this.stalk.getChild("petal_" + i);
        }
        for (int i = 0; i < TENTACLE_COUNT; i++) {
            ModelPart base = this.stalk.getChild("tentacle_" + i + "_base");
            ModelPart mid = base.getChild("tentacle_" + i + "_mid");
            ModelPart tip = mid.getChild("tentacle_" + i + "_tip");
            this.tentacleBases[i] = base;
            this.tentacleMids[i] = mid;
            this.tentacleTips[i] = tip;
        }
        for (int i = 0; i < 4; i++) {
            this.rootClaws[i] = this.rootBase.getChild("root_claw_" + i);
        }
    }

    public static LayerDefinition createBodyLayer() {
        MeshDefinition mesh = new MeshDefinition();
        PartDefinition root = mesh.getRoot();

        // Bulbous velvety calyx base anchored cleanly at Y=24.0
        PartDefinition rootBase = root.addOrReplaceChild("root_base",
                CubeListBuilder.create()
                        .texOffs(0, 0).addBox(-5.0F, -5.0F, -5.0F, 10.0F, 5.0F, 10.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 24.0F, 0.0F));

        // 4 spreading ground root-claws at diagonal corners
        float[][] clawOffsets = {
                {-4.2F, -1.0F, -4.2F, -0.7854F},
                { 4.2F, -1.0F, -4.2F,  0.7854F},
                { 4.2F, -1.0F,  4.2F,  2.3562F},
                {-4.2F, -1.0F,  4.2F, -2.3562F}
        };
        for (int i = 0; i < 4; i++) {
            rootBase.addOrReplaceChild("root_claw_" + i,
                    CubeListBuilder.create()
                            .texOffs(i * 16, 44).addBox(-1.0F, -1.0F, -5.0F, 2.0F, 2.0F, 5.0F, CubeDeformation.NONE),
                    PartPose.offsetAndRotation(
                            clawOffsets[i][0], clawOffsets[i][1], clawOffsets[i][2],
                            0.18F, clawOffsets[i][3], 0.0F));
        }

        // Ribbed deep-plum velvet stem supporting the flower-maw
        PartDefinition stalk = rootBase.addOrReplaceChild("stalk",
                CubeListBuilder.create()
                        .texOffs(40, 0).addBox(-3.5F, -7.0F, -3.5F, 7.0F, 7.0F, 7.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -5.1F, 0.0F));

        // Glowing rose-magenta inner core + abyssal gaze pupil
        PartDefinition budCore = stalk.addOrReplaceChild("bud_core",
                CubeListBuilder.create()
                        .texOffs(68, 0).addBox(-3.0F, -6.0F, -3.0F, 6.0F, 6.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -7.1F, 0.0F));

        budCore.addOrReplaceChild("eye_pupil",
                CubeListBuilder.create()
                        .texOffs(92, 0).addBox(-1.5F, -1.5F, -1.0F, 3.0F, 3.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -3.0F, -3.15F));

        // 4 articulated blooming velvet maw petals (N/W/S/E around bud_core)
        float[][] petalPoses = {
                { 0.0F, -7.1F, -3.6F,  0.0F},
                {-3.6F, -7.1F,  0.0F,  Mth.HALF_PI},
                { 0.0F, -7.1F,  3.6F,  Mth.PI},
                { 3.6F, -7.1F,  0.0F, -Mth.HALF_PI}
        };
        for (int i = 0; i < PETAL_COUNT; i++) {
            stalk.addOrReplaceChild("petal_" + i,
                    CubeListBuilder.create()
                            .texOffs(i * 16, 18).addBox(-3.5F, -9.0F, -1.0F, 7.0F, 9.0F, 1.0F, CubeDeformation.NONE),
                    PartPose.offsetAndRotation(
                            petalPoses[i][0], petalPoses[i][1], petalPoses[i][2],
                            0.0F, petalPoses[i][3], 0.0F));
        }

        // 4 articulated 3-segment whipping tendrils mounted diagonally around upper calyx
        float[][] tentaclePoses = {
                {-3.2F, -6.8F, -3.2F, -0.7854F},
                { 3.2F, -6.8F, -3.2F,  0.7854F},
                { 3.2F, -6.8F,  3.2F,  2.3562F},
                {-3.2F, -6.8F,  3.2F, -2.3562F}
        };
        for (int i = 0; i < TENTACLE_COUNT; i++) {
            PartDefinition base = stalk.addOrReplaceChild("tentacle_" + i + "_base",
                    CubeListBuilder.create()
                            .texOffs(i * 10, 32).addBox(-1.0F, -6.0F, -1.0F, 2.0F, 6.0F, 2.0F, CubeDeformation.NONE),
                    PartPose.offsetAndRotation(
                            tentaclePoses[i][0], tentaclePoses[i][1], tentaclePoses[i][2],
                            0.0F, tentaclePoses[i][3], 0.0F));

            PartDefinition mid = base.addOrReplaceChild("tentacle_" + i + "_mid",
                    CubeListBuilder.create()
                            .texOffs(40 + i * 10, 32).addBox(-1.0F, -6.0F, -1.0F, 2.0F, 6.0F, 2.0F, CubeDeformation.NONE),
                    PartPose.offset(0.0F, -6.1F, 0.0F));

            mid.addOrReplaceChild("tentacle_" + i + "_tip",
                    CubeListBuilder.create()
                            .texOffs(80 + i * 6, 32).addBox(-0.5F, -6.0F, -0.5F, 1.0F, 6.0F, 1.0F, CubeDeformation.NONE),
                    PartPose.offset(0.0F, -6.1F, 0.0F));
        }

        return LayerDefinition.create(mesh, 128, 128);
    }

    @Override
    public void setupAnim(VelvetTentacleMimicRenderState state) {
        super.setupAnim(state);
        this.resetPose();

        float age = Float.isFinite(state.ageInTicks) ? state.ageInTicks : 0.0F;
        float walkPos = Float.isFinite(state.walkAnimationPos) ? state.walkAnimationPos : 0.0F;
        float walkSpeed = Float.isFinite(state.walkAnimationSpeed) ? Math.clamp(state.walkAnimationSpeed, 0.0F, 1.5F) : 0.0F;
        float unfurl = Float.isFinite(state.unfurlRatio) ? Math.clamp(state.unfurlRatio, 0.0F, 1.0F) : 0.0F;
        float lash = Float.isFinite(state.lashProgress) ? Math.clamp(state.lashProgress, 0.0F, 1.0F) : 0.0F;
        float headYaw = Float.isFinite(state.yRot) ? Math.clamp(state.yRot, -55.0F, 55.0F) * Mth.DEG_TO_RAD : 0.0F;
        float headPitch = Float.isFinite(state.xRot) ? Math.clamp(state.xRot, -35.0F, 35.0F) * Mth.DEG_TO_RAD : 0.0F;

        float lashArc = Mth.sin(lash * Mth.PI);

        // Creeping root-claw scuttle when chasing prey
        for (int i = 0; i < 4; i++) {
            float sign = ((i & 1) == 0) ? 1.0F : -1.0F;
            this.rootClaws[i].xRot += Mth.sin(walkPos * 0.85F + i * 1.57F) * walkSpeed * 0.35F;
            this.rootClaws[i].yRot += sign * Mth.cos(walkPos * 0.85F + i * 1.57F) * walkSpeed * 0.25F;
        }

        // Botanical stem sway + lunge lean on tentacle lash
        this.stalk.xRot += Mth.sin(age * 0.12F) * 0.05F + lashArc * 0.24F;
        this.stalk.zRot += Mth.cos(age * 0.10F) * 0.05F;

        // Inner abyssal eye-core rises and tracks prey when unfurled
        this.budCore.y -= unfurl * 1.4F;
        this.budCore.yRot += headYaw * 0.75F;
        this.budCore.xRot += headPitch * 0.45F;
        this.eyePupil.z -= lashArc * 0.45F;

        // 4 velvet maw petals: -0.20 rad closed dormant bud -> +0.86 rad wide open ambush bloom
        float petalOpen = Mth.lerp(unfurl, -0.20F, 0.86F) + lashArc * 0.20F;
        for (int i = 0; i < PETAL_COUNT; i++) {
            this.petals[i].xRot += petalOpen + Mth.sin(age * 0.16F + i * 1.57F) * (0.04F + unfurl * 0.07F);
        }

        // 4 articulated 3-segment whipping tendrils: coiled tight when dormant, sinuous whip when active
        for (int i = 0; i < TENTACLE_COUNT; i++) {
            float phase = age * (0.18F + unfurl * 0.14F) + i * 1.57F;
            boolean frontTendril = (i == 0 || i == 1);
            float lashReach = frontTendril ? lashArc * 0.78F : lashArc * 0.30F;

            // Dormant curls inward (negative xRot); unfurled flares outward (positive xRot)
            float baseTilt = Mth.lerp(unfurl, -0.18F, 0.62F) + lashReach * 0.65F;
            float midTilt = Mth.lerp(unfurl, -0.45F, 0.48F) + lashReach * 0.45F;
            float tipTilt = Mth.lerp(unfurl, -0.62F, 0.36F) - lashReach * 0.55F;

            this.tentacleBases[i].xRot += baseTilt + Mth.sin(phase) * (0.06F + unfurl * 0.18F);
            this.tentacleBases[i].zRot += Mth.cos(phase * 0.85F) * (0.04F + unfurl * 0.14F);

            this.tentacleMids[i].xRot += midTilt + Mth.sin(phase - 0.85F) * (0.08F + unfurl * 0.24F);
            this.tentacleMids[i].zRot += Mth.cos(phase * 0.85F - 0.85F) * (0.05F + unfurl * 0.18F);

            this.tentacleTips[i].xRot += tipTilt + Mth.sin(phase - 1.70F) * (0.10F + unfurl * 0.32F);
            this.tentacleTips[i].zRot += Mth.cos(phase * 0.85F - 1.70F) * (0.06F + unfurl * 0.22F);
        }
    }
}
