package com.latexcraft.v2.mob.v3.aquatic.client;

import com.latexcraft.v2.mob.v3.aquatic.ObsidianEelSerpentEntity;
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
 * MC 26.4 {@link EntityModel} for {@code latexcraft:obsidian_eel_serpent} (64x64 Box UV, zero UV
 * overlap, zero coplanar Z-fighting).
 *
 * <p>Articulates a horned obsidian cranium, snapping fanged lower jaw, glowing rose-gold pectoral
 * and mid-body lateral fins, and a 7-segment chained spine ({@code seg_1..seg_7}) driven by a
 * smooth progressive travelling-wave swimming equation.
 */
public class ObsidianEelSerpentModel extends EntityModel<ObsidianEelSerpentRenderState> {
    public static final ModelLayerLocation LAYER_LOCATION = new ModelLayerLocation(
            Identifier.fromNamespaceAndPath("latexcraft", ObsidianEelSerpentEntity.ENTITY_ID), "main");

    public static final int SEGMENT_COUNT = 7;

    private final ModelPart bodyRoot;
    private final ModelPart head;
    private final ModelPart jaw;
    private final ModelPart[] segments = new ModelPart[SEGMENT_COUNT];
    private final ModelPart finLeft1;
    private final ModelPart finRight1;
    private final ModelPart finLeft3;
    private final ModelPart finRight3;

    public ObsidianEelSerpentModel(ModelPart root) {
        super(root);
        this.bodyRoot = root.getChild("body_root");
        this.head = this.bodyRoot.getChild("head");
        this.jaw = this.head.getChild("jaw");

        ModelPart cursor = this.bodyRoot.getChild("seg_1");
        this.segments[0] = cursor;
        this.finLeft1 = cursor.getChild("fin_left_1");
        this.finRight1 = cursor.getChild("fin_right_1");

        for (int i = 1; i < SEGMENT_COUNT; i++) {
            cursor = cursor.getChild("seg_" + (i + 1));
            this.segments[i] = cursor;
        }
        this.finLeft3 = this.segments[2].getChild("fin_left_3");
        this.finRight3 = this.segments[2].getChild("fin_right_3");
    }

    public static LayerDefinition createBodyLayer() {
        MeshDefinition mesh = new MeshDefinition();
        PartDefinition root = mesh.getRoot();

        PartDefinition bodyRoot = root.addOrReplaceChild(
                "body_root",
                CubeListBuilder.create(),
                PartPose.offset(0.0F, 19.0F, -10.0F));

        // Horned obsidian head + snout + articulated snapping jaw
        PartDefinition head = bodyRoot.addOrReplaceChild(
                "head",
                CubeListBuilder.create()
                        .texOffs(0, 0).addBox(-2.5F, -2.0F, -5.0F, 5.0F, 4.0F, 5.0F, CubeDeformation.NONE)
                        .texOffs(20, 0).addBox(-1.5F, -1.2F, -8.0F, 3.0F, 2.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.0F, 0.0F));

        head.addOrReplaceChild(
                "jaw",
                CubeListBuilder.create()
                        .texOffs(32, 0).addBox(-1.5F, 0.0F, -5.0F, 3.0F, 1.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.9F, -2.5F));

        head.addOrReplaceChild(
                "horn_left",
                CubeListBuilder.create()
                        .texOffs(48, 0).addBox(-0.5F, -1.0F, 0.0F, 1.0F, 1.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(2.2F, -1.8F, -2.0F, 0.38F, 0.24F, 0.18F));

        head.addOrReplaceChild(
                "horn_right",
                CubeListBuilder.create()
                        .texOffs(48, 6).addBox(-0.5F, -1.0F, 0.0F, 1.0F, 1.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-2.2F, -1.8F, -2.0F, 0.38F, -0.24F, -0.18F));

        // Segment 1 (front torso + glowing rose-gold pectoral fins + dorsal crest)
        PartDefinition seg1 = bodyRoot.addOrReplaceChild(
                "seg_1",
                CubeListBuilder.create()
                        .texOffs(0, 10).addBox(-2.0F, -2.0F, 0.0F, 4.0F, 4.0F, 6.0F, CubeDeformation.NONE)
                        .texOffs(36, 12).addBox(-0.5F, -3.0F, 0.5F, 1.0F, 1.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.0F, 0.0F));

        seg1.addOrReplaceChild(
                "fin_left_1",
                CubeListBuilder.create()
                        .texOffs(20, 10).addBox(0.0F, -0.5F, 0.0F, 4.0F, 1.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(2.1F, 0.2F, 1.5F, 0.0F, -0.26F, 0.16F));

        seg1.addOrReplaceChild(
                "fin_right_1",
                CubeListBuilder.create()
                        .texOffs(20, 16).addBox(-4.0F, -0.5F, 0.0F, 4.0F, 1.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-2.1F, 0.2F, 1.5F, 0.0F, 0.26F, -0.16F));

        // Segment 2
        PartDefinition seg2 = seg1.addOrReplaceChild(
                "seg_2",
                CubeListBuilder.create()
                        .texOffs(0, 21).addBox(-2.0F, -2.0F, 0.0F, 4.0F, 4.0F, 6.0F, CubeDeformation.NONE)
                        .texOffs(36, 19).addBox(-0.5F, -3.0F, 0.5F, 1.0F, 1.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.0F, 5.8F));

        // Segment 3 (mid-body + secondary glowing rose-gold lateral fins)
        PartDefinition seg3 = seg2.addOrReplaceChild(
                "seg_3",
                CubeListBuilder.create()
                        .texOffs(0, 32).addBox(-1.5F, -1.5F, 0.0F, 3.0F, 3.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.0F, 5.8F));

        seg3.addOrReplaceChild(
                "fin_left_3",
                CubeListBuilder.create()
                        .texOffs(20, 22).addBox(0.0F, -0.5F, 0.0F, 3.0F, 1.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(1.6F, 0.1F, 1.5F, 0.0F, -0.32F, 0.14F));

        seg3.addOrReplaceChild(
                "fin_right_3",
                CubeListBuilder.create()
                        .texOffs(20, 28).addBox(-3.0F, -0.5F, 0.0F, 3.0F, 1.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-1.6F, 0.1F, 1.5F, 0.0F, 0.32F, -0.14F));

        // Segment 4
        PartDefinition seg4 = seg3.addOrReplaceChild(
                "seg_4",
                CubeListBuilder.create()
                        .texOffs(0, 42).addBox(-1.5F, -1.5F, 0.0F, 3.0F, 3.0F, 6.0F, CubeDeformation.NONE)
                        .texOffs(36, 26).addBox(-0.5F, -2.5F, 0.5F, 1.0F, 1.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.0F, 5.8F));

        // Segment 5
        PartDefinition seg5 = seg4.addOrReplaceChild(
                "seg_5",
                CubeListBuilder.create()
                        .texOffs(0, 52).addBox(-1.0F, -1.5F, 0.0F, 2.0F, 3.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.0F, 5.8F));

        // Segment 6
        PartDefinition seg6 = seg5.addOrReplaceChild(
                "seg_6",
                CubeListBuilder.create()
                        .texOffs(18, 34).addBox(-1.0F, -1.0F, 0.0F, 2.0F, 2.0F, 5.0F, CubeDeformation.NONE)
                        .texOffs(36, 33).addBox(-0.5F, -2.0F, 0.5F, 1.0F, 1.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.0F, 4.8F));

        // Segment 7 (tail tip + swept non-overlapping rose-gold caudal fin)
        seg6.addOrReplaceChild(
                "seg_7",
                CubeListBuilder.create()
                        .texOffs(18, 42).addBox(-0.5F, -1.0F, 0.0F, 1.0F, 2.0F, 4.0F, CubeDeformation.NONE)
                        .texOffs(18, 49).addBox(-0.5F, -2.0F, 4.0F, 1.0F, 4.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.0F, 4.8F));

        return LayerDefinition.create(mesh, 64, 64);
    }

    @Override
    public void setupAnim(ObsidianEelSerpentRenderState state) {
        super.setupAnim(state);
        this.resetPose();

        float age = Float.isFinite(state.ageInTicks) ? state.ageInTicks : 0.0F;
        float walkSpeed = Float.isFinite(state.walkAnimationSpeed)
                ? Math.clamp(state.walkAnimationSpeed, 0.0F, 1.5F) : 0.0F;
        float deathFactor = (Float.isFinite(state.deathTime) && state.deathTime > 0.0F)
                ? Math.clamp(state.deathTime / 18.0F, 0.0F, 1.0F) : 0.0F;
        float aliveScale = 1.0F - deathFactor;

        float swimFreq = state.lunging ? 0.36F : (0.20F + walkSpeed * 0.10F);
        float phase = age * swimFreq;
        float baseAmp = (state.lunging ? 0.30F : (0.17F + walkSpeed * 0.12F)) * aliveScale;

        // Body pitch, gentle buoyant bob, and serpentine banking roll
        float safePitch = Float.isFinite(state.verticalPitch) ? Math.clamp(state.verticalPitch, -0.55F, 0.55F) : 0.0F;
        this.bodyRoot.xRot = safePitch * aliveScale;
        this.bodyRoot.y += Mth.sin(age * 0.14F) * (state.submerged ? 0.65F : 0.15F) * aliveScale;
        this.bodyRoot.zRot = Mth.sin(phase) * 0.12F * aliveScale;

        // Predatory head look + snapping fanged jaw
        float headYaw = Float.isFinite(state.yRot) ? Math.clamp(state.yRot, -45.0F, 45.0F) * Mth.DEG_TO_RAD * 0.65F : 0.0F;
        float headPitch = Float.isFinite(state.xRot) ? Math.clamp(state.xRot, -30.0F, 30.0F) * Mth.DEG_TO_RAD * 0.55F : 0.0F;
        this.head.yRot = (headYaw - Mth.sin(phase) * 0.12F) * aliveScale;
        this.head.xRot = headPitch * aliveScale;

        float biteNorm = Float.isFinite(state.biteProgress) ? Math.clamp(state.biteProgress, 0.0F, 1.0F) : 0.0F;
        float bite = Mth.sin(biteNorm * Mth.PI) * aliveScale;
        this.jaw.xRot = (0.08F + Math.max(0.0F, Mth.sin(age * 0.18F)) * 0.08F) * aliveScale
                + (state.lunging ? 0.22F * aliveScale : 0.0F)
                + bite * 0.62F;

        // Smooth progressive travelling-wave kinematics along all 7 articulated segments
        for (int i = 0; i < SEGMENT_COUNT; i++) {
            float segPhase = phase - i * 0.72F;
            float segScale = 0.55F + i * 0.13F;
            this.segments[i].yRot = Mth.sin(segPhase) * baseAmp * segScale;
            this.segments[i].xRot = Mth.cos(segPhase * 0.5F) * 0.06F * segScale * aliveScale;
        }

        // Rose-gold lateral fin feathering in sync with travelling wave
        float finWave1 = Mth.sin(phase - 0.35F) * 0.28F * aliveScale;
        float finWave3 = Mth.sin(phase - 1.75F) * 0.32F * aliveScale;
        this.finLeft1.zRot += finWave1;
        this.finRight1.zRot -= finWave1;
        this.finLeft1.yRot += Mth.cos(phase - 0.35F) * 0.18F * aliveScale;
        this.finRight1.yRot -= Mth.cos(phase - 0.35F) * 0.18F * aliveScale;

        this.finLeft3.zRot += finWave3;
        this.finRight3.zRot -= finWave3;

        // Smooth death roll & slack uncoiling
        if (deathFactor > 0.001F) {
            float ease = deathFactor * deathFactor * (3.0F - 2.0F * deathFactor);
            this.bodyRoot.zRot += Mth.PI * 0.85F * ease;
            this.bodyRoot.y += 2.2F * ease;
            this.jaw.xRot += 0.42F * ease;
        }
    }

    /** Exposes segment parts for JUnit wave-kinematics verification. */
    public ModelPart getSegment(int index) {
        return this.segments[index];
    }

    public ModelPart getJaw() {
        return this.jaw;
    }
}
