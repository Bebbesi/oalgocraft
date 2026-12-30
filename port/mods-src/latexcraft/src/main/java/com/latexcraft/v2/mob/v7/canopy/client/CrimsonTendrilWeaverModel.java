package com.latexcraft.v2.mob.v7.canopy.client;

import com.latexcraft.v2.mob.v7.canopy.CrimsonTendrilWeaverEntity;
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
 * MC 26.4 articulated 8-tendril crimson horror {@link EntityModel} for
 * {@code latexcraft:crimson_tendril_weaver} (128x128 non-overlapping Box UV, 27 cubes,
 * zero Z-fighting, zero per-frame allocations).
 */
public class CrimsonTendrilWeaverModel extends EntityModel<CrimsonTendrilWeaverRenderState> {
    public static final ModelLayerLocation LAYER_LOCATION = new ModelLayerLocation(
            Identifier.fromNamespaceAndPath("latexcraft", CrimsonTendrilWeaverEntity.ENTITY_ID), "main");

    public static final int TENDRIL_COUNT = 8;
    public static final int SPINE_COUNT = 4;

    private final ModelPart mantleCore;
    private final ModelPart upperThorax;
    private final ModelPart weaverHead;
    private final ModelPart jawLeft;
    private final ModelPart jawRight;
    private final ModelPart[] tendrilBases = new ModelPart[TENDRIL_COUNT];
    private final ModelPart[] tendrilTips = new ModelPart[TENDRIL_COUNT];
    private final ModelPart[] spines = new ModelPart[SPINE_COUNT];

    public CrimsonTendrilWeaverModel(ModelPart root) {
        super(root);
        this.mantleCore = root.getChild("mantle_core");
        this.upperThorax = this.mantleCore.getChild("upper_thorax");
        this.weaverHead = this.upperThorax.getChild("weaver_head");
        this.jawLeft = this.weaverHead.getChild("jaw_l");
        this.jawRight = this.weaverHead.getChild("jaw_r");
        for (int i = 0; i < TENDRIL_COUNT; i++) {
            ModelPart base = this.mantleCore.getChild("tendril_" + i + "_base");
            this.tendrilBases[i] = base;
            this.tendrilTips[i] = base.getChild("tendril_" + i + "_tip");
        }
        for (int i = 0; i < SPINE_COUNT; i++) {
            this.spines[i] = this.upperThorax.getChild("spine_" + i);
        }
    }

    public static LayerDefinition createBodyLayer() {
        MeshDefinition mesh = new MeshDefinition();
        PartDefinition root = mesh.getRoot();

        // Central bulbous crimson-obsidian mantle hovering cleanly atop 4 lower crawling tendrils
        PartDefinition mantleCore = root.addOrReplaceChild("mantle_core",
                CubeListBuilder.create()
                        .texOffs(0, 0).addBox(-5.0F, -8.0F, -5.0F, 10.0F, 8.0F, 10.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 16.0F, 0.0F));

        // Armored ribbed upper thorax
        PartDefinition upperThorax = mantleCore.addOrReplaceChild("upper_thorax",
                CubeListBuilder.create()
                        .texOffs(40, 0).addBox(-4.0F, -6.0F, -4.0F, 8.0F, 6.0F, 8.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -8.1F, 0.0F));

        // Hooded weaver head + glowing crimson-gold ocular triad + snapping mandibles
        PartDefinition weaverHead = upperThorax.addOrReplaceChild("weaver_head",
                CubeListBuilder.create()
                        .texOffs(72, 0).addBox(-3.5F, -7.0F, -3.5F, 7.0F, 7.0F, 7.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -6.1F, -0.5F));

        weaverHead.addOrReplaceChild("crown_crest",
                CubeListBuilder.create()
                        .texOffs(100, 0).addBox(-2.5F, -4.0F, -2.5F, 5.0F, 4.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -7.1F, 0.2F));

        weaverHead.addOrReplaceChild("eye_gem",
                CubeListBuilder.create()
                        .texOffs(120, 0).addBox(-1.5F, -1.0F, -0.5F, 3.0F, 2.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -3.8F, -3.65F));

        weaverHead.addOrReplaceChild("jaw_l",
                CubeListBuilder.create()
                        .texOffs(100, 9).addBox(-1.0F, -1.0F, -3.0F, 2.0F, 3.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-2.2F, -1.2F, -3.4F, 0.15F, 0.22F, 0.0F));

        weaverHead.addOrReplaceChild("jaw_r",
                CubeListBuilder.create()
                        .texOffs(110, 9).addBox(-1.0F, -1.0F, -3.0F, 2.0F, 3.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(2.2F, -1.2F, -3.4F, 0.15F, -0.22F, 0.0F));

        // 4 dorsal glowing crimson resin spines
        float[][] spinePoses = {
                {-2.8F, -5.8F, -2.4F, -0.28F, -0.35F},
                { 2.8F, -5.8F, -2.4F, -0.28F,  0.35F},
                {-2.8F, -5.8F,  2.4F,  0.32F, -0.35F},
                { 2.8F, -5.8F,  2.4F,  0.32F,  0.35F}
        };
        for (int i = 0; i < SPINE_COUNT; i++) {
            upperThorax.addOrReplaceChild("spine_" + i,
                    CubeListBuilder.create()
                            .texOffs(80 + i * 10, 22).addBox(-1.0F, -4.0F, -1.0F, 2.0F, 4.0F, 2.0F, CubeDeformation.NONE),
                    PartPose.offsetAndRotation(
                            spinePoses[i][0], spinePoses[i][1], spinePoses[i][2],
                            spinePoses[i][3], 0.0F, spinePoses[i][4]));
        }

        // 8 articulated 2-segment crimson tendrils:
        //   0..3 = 4 lower spider-like crawling tendrils gripping ground at Y=24
        //   4..7 = 4 upper whipping snare tendrils poised for combat ambush
        for (int i = 0; i < TENDRIL_COUNT; i++) {
            boolean upper = i >= 4;
            int idx = upper ? (i - 4) : i;
            float angle = (idx * Mth.HALF_PI) + (upper ? 0.3927F : 0.7854F);
            float rad = upper ? 4.8F : 4.6F;
            float ox = Mth.cos(angle) * rad;
            float oz = Mth.sin(angle) * rad;
            float oy = upper ? -6.2F : -1.2F;
            float basePitch = upper ? -0.95F : 2.38F;

            PartDefinition base = mantleCore.addOrReplaceChild("tendril_" + i + "_base",
                    CubeListBuilder.create()
                            .texOffs(i * 10, 22).addBox(-1.0F, -8.0F, -1.0F, 2.0F, 8.0F, 2.0F, CubeDeformation.NONE),
                    PartPose.offsetAndRotation(ox, oy, oz, basePitch, -angle + Mth.HALF_PI, 0.0F));

            base.addOrReplaceChild("tendril_" + i + "_tip",
                    CubeListBuilder.create()
                            .texOffs(i * 8, 36).addBox(-0.5F, -7.0F, -0.5F, 1.0F, 7.0F, 1.0F, CubeDeformation.NONE),
                    PartPose.offsetAndRotation(0.0F, -8.1F, 0.0F, upper ? 0.55F : -0.65F, 0.0F, 0.0F));
        }

        return LayerDefinition.create(mesh, 128, 128);
    }

    @Override
    public void setupAnim(CrimsonTendrilWeaverRenderState state) {
        super.setupAnim(state);
        this.resetPose();

        float age = Float.isFinite(state.ageInTicks) ? state.ageInTicks : 0.0F;
        float walkPos = Float.isFinite(state.walkAnimationPos) ? state.walkAnimationPos : 0.0F;
        float walkSpeed = Float.isFinite(state.walkAnimationSpeed) ? Math.clamp(state.walkAnimationSpeed, 0.0F, 1.5F) : 0.0F;
        float flare = Float.isFinite(state.aggroFlare) ? Math.clamp(state.aggroFlare, 0.0F, 1.0F) : 0.0F;
        float lash = Float.isFinite(state.lashProgress) ? Math.clamp(state.lashProgress, 0.0F, 1.0F) : 0.0F;
        float headYaw = Float.isFinite(state.yRot) ? Math.clamp(state.yRot, -55.0F, 55.0F) * Mth.DEG_TO_RAD : 0.0F;
        float headPitch = Float.isFinite(state.xRot) ? Math.clamp(state.xRot, -35.0F, 35.0F) * Mth.DEG_TO_RAD : 0.0F;

        float lashArc = Mth.sin(lash * Mth.PI);

        // Mantle breathing bob & forward lunge on tendril snare
        this.mantleCore.y += Mth.sin(age * 0.14F) * 0.45F - lashArc * 1.1F;
        this.upperThorax.xRot += Mth.sin(age * 0.12F) * 0.06F + lashArc * 0.28F;
        this.weaverHead.yRot += headYaw;
        this.weaverHead.xRot += headPitch - flare * 0.10F;

        // Mandibles chitter faster when hunting
        float jawChitter = Mth.sin(age * (0.28F + flare * 0.35F)) * (0.12F + flare * 0.18F) + lashArc * 0.28F;
        this.jawLeft.yRot += jawChitter;
        this.jawRight.yRot -= jawChitter;

        // Subtle dorsal spine pulse
        for (int i = 0; i < SPINE_COUNT; i++) {
            this.spines[i].xRot += Mth.sin(age * 0.16F + i * 1.2F) * 0.08F;
        }

        // 8 articulated crimson tendrils (0..3 crawling legs, 4..7 whipping snare arms)
        for (int i = 0; i < TENDRIL_COUNT; i++) {
            float phase = i * 0.85F;
            if (i < 4) {
                float stride = Mth.sin(walkPos * 0.90F + phase) * walkSpeed * 0.42F;
                float idle = Mth.sin(age * 0.12F + phase) * 0.08F;
                this.tendrilBases[i].xRot += stride + idle;
                this.tendrilTips[i].xRot += -stride * 0.65F + Mth.cos(age * 0.14F + phase) * 0.12F;
            } else {
                float whipWave = Mth.sin(age * (0.18F + flare * 0.12F) + phase) * (0.22F + flare * 0.18F);
                float tipLag = Mth.sin(age * (0.18F + flare * 0.12F) + phase - 0.9F) * (0.30F + flare * 0.24F);
                this.tendrilBases[i].xRot += whipWave - flare * 0.26F - lashArc * 0.65F;
                this.tendrilTips[i].xRot += tipLag + lashArc * 0.85F;
            }
        }
    }
}
