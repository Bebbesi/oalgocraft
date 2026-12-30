package com.latexcraft.v2.mob.v6.pack.client;

import com.latexcraft.v2.mob.v6.pack.ObsidianCaveCentipedeEntity;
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
 * MC 26.4 articulated 10-segment deep-cave horror {@link EntityModel} for
 * {@code latexcraft:obsidian_cave_centipede} (128x128 non-overlapping Box UV, 47 cubes,
 * zero Z-fighting, zero per-frame allocations).
 *
 * <p>Features an armored obsidian head with snapping venom mandibles and twin sensory antennae,
 * 10 chained body segments ({@code seg_1..seg_10}) with dorsal spines and 20 metachronally waving
 * legs ({@code leg_r1..leg_r10}, {@code leg_l1..leg_l10}), and twin barbed tail cerci.
 */
public class ObsidianCaveCentipedeModel extends EntityModel<ObsidianCaveCentipedeRenderState> {
    public static final ModelLayerLocation LAYER_LOCATION = new ModelLayerLocation(
            Identifier.fromNamespaceAndPath("latexcraft", ObsidianCaveCentipedeEntity.ENTITY_ID), "main");

    public static final int SEGMENT_COUNT = ObsidianCaveCentipedeEntity.SEGMENT_COUNT;

    private static final float[] SEG_WIDTHS = {7.0F, 8.0F, 8.0F, 8.0F, 8.0F, 8.0F, 7.0F, 7.0F, 6.0F, 5.0F};
    private static final float[] SEG_HEIGHTS = {4.0F, 4.0F, 4.0F, 4.0F, 4.0F, 4.0F, 4.0F, 4.0F, 4.0F, 3.0F};
    private static final float[] SEG_TOP_Y = {-2.8F, -3.0F, -3.0F, -3.0F, -3.0F, -3.0F, -2.8F, -2.8F, -2.5F, -2.2F};

    private final ModelPart bodyAnchor;
    private final ModelPart head;
    private final ModelPart mandibleRight;
    private final ModelPart mandibleLeft;
    private final ModelPart antennaRight;
    private final ModelPart antennaLeft;
    private final ModelPart[] segments = new ModelPart[SEGMENT_COUNT];
    private final ModelPart[] legsRight = new ModelPart[SEGMENT_COUNT];
    private final ModelPart[] legsLeft = new ModelPart[SEGMENT_COUNT];
    private final ModelPart cercusRight;
    private final ModelPart cercusLeft;

    public ObsidianCaveCentipedeModel(ModelPart root) {
        super(root);
        this.bodyAnchor = root.getChild("body_anchor");
        this.head = this.bodyAnchor.getChild("head");
        this.mandibleRight = this.head.getChild("mandible_right");
        this.mandibleLeft = this.head.getChild("mandible_left");
        this.antennaRight = this.head.getChild("antenna_right");
        this.antennaLeft = this.head.getChild("antenna_left");

        ModelPart cursor = this.bodyAnchor;
        for (int i = 0; i < SEGMENT_COUNT; i++) {
            int idx = i + 1;
            ModelPart seg = cursor.getChild("seg_" + idx);
            this.segments[i] = seg;
            this.legsRight[i] = seg.getChild("leg_r" + idx);
            this.legsLeft[i] = seg.getChild("leg_l" + idx);
            cursor = seg;
        }
        ModelPart lastSeg = this.segments[SEGMENT_COUNT - 1];
        this.cercusRight = lastSeg.getChild("cercus_right");
        this.cercusLeft = lastSeg.getChild("cercus_left");
    }

    public static LayerDefinition createBodyLayer() {
        MeshDefinition mesh = new MeshDefinition();
        PartDefinition root = mesh.getRoot();

        // Low-slung armored anchor hovering at Y=21.0 so angled legs grip Y=24 floor cleanly
        PartDefinition bodyAnchor = root.addOrReplaceChild("body_anchor",
                CubeListBuilder.create(),
                PartPose.offset(0.0F, 21.0F, -10.0F));

        // Armored volcanic-obsidian head carapace + snapping mandibles + sweeping antennae
        PartDefinition head = bodyAnchor.addOrReplaceChild("head",
                CubeListBuilder.create()
                        .texOffs(0, 0).addBox(-4.0F, -3.0F, -5.0F, 8.0F, 5.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.0F, -5.2F));

        head.addOrReplaceChild("mandible_right",
                CubeListBuilder.create()
                        .texOffs(26, 0).addBox(-1.0F, -1.0F, -5.0F, 2.0F, 2.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-2.6F, 0.6F, -5.1F, 0.0F, 0.25F, 0.0F));

        head.addOrReplaceChild("mandible_left",
                CubeListBuilder.create()
                        .texOffs(40, 0).addBox(-1.0F, -1.0F, -5.0F, 2.0F, 2.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(2.6F, 0.6F, -5.1F, 0.0F, -0.25F, 0.0F));

        head.addOrReplaceChild("antenna_right",
                CubeListBuilder.create()
                        .texOffs(54, 0).addBox(-0.5F, -0.5F, -7.0F, 1.0F, 1.0F, 7.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-2.5F, -2.2F, -5.1F, -0.22F, 0.38F, 0.0F));

        head.addOrReplaceChild("antenna_left",
                CubeListBuilder.create()
                        .texOffs(70, 0).addBox(-0.5F, -0.5F, -7.0F, 1.0F, 1.0F, 7.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(2.5F, -2.2F, -5.1F, -0.22F, -0.38F, 0.0F));

        // 10 chained articulated body segments (seg_1..seg_10), each with unique Box UV,
        // obsidian dorsal ridge spine, and opposing articulated legs
        PartDefinition parent = bodyAnchor;
        for (int i = 0; i < SEGMENT_COUNT; i++) {
            int idx = i + 1;
            float w = SEG_WIDTHS[i];
            float h = SEG_HEIGHTS[i];
            float topY = SEG_TOP_Y[i];
            float halfW = w * 0.5F;

            int segU = (i % 5) * 24;
            int segV = (i < 5) ? 12 : 22;
            int spineU = i * 10;
            int legU = i * 12;

            float zOff = (i == 0) ? -5.0F : 4.2F;
            PartDefinition seg = parent.addOrReplaceChild("seg_" + idx,
                    CubeListBuilder.create()
                            .texOffs(segU, segV).addBox(-halfW, topY, 0.0F, w, h, 4.0F, CubeDeformation.NONE)
                            .texOffs(spineU, 32).addBox(-1.0F, topY - 1.1F, 1.0F, 2.0F, 1.0F, 2.0F, CubeDeformation.NONE),
                    PartPose.offset(0.0F, 0.0F, zOff));

            seg.addOrReplaceChild("leg_r" + idx,
                    CubeListBuilder.create()
                            .texOffs(legU, 38).addBox(-5.0F, -0.5F, -0.5F, 5.0F, 1.0F, 1.0F, CubeDeformation.NONE),
                    PartPose.offsetAndRotation(-halfW - 0.15F, 0.2F, 2.0F, 0.0F, 0.0F, -0.52F));

            seg.addOrReplaceChild("leg_l" + idx,
                    CubeListBuilder.create()
                            .texOffs(legU, 42).addBox(0.0F, -0.5F, -0.5F, 5.0F, 1.0F, 1.0F, CubeDeformation.NONE),
                    PartPose.offsetAndRotation(halfW + 0.15F, 0.2F, 2.0F, 0.0F, 0.0F, 0.52F));

            parent = seg;
        }

        // Twin barbed tail cerci on final segment (seg_10)
        parent.addOrReplaceChild("cercus_right",
                CubeListBuilder.create()
                        .texOffs(86, 0).addBox(-0.5F, -0.5F, 0.0F, 1.0F, 1.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-1.8F, -0.6F, 4.1F, 0.18F, -0.32F, 0.0F));

        parent.addOrReplaceChild("cercus_left",
                CubeListBuilder.create()
                        .texOffs(100, 0).addBox(-0.5F, -0.5F, 0.0F, 1.0F, 1.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(1.8F, -0.6F, 4.1F, 0.18F, 0.32F, 0.0F));

        return LayerDefinition.create(mesh, 128, 128);
    }

    @Override
    public void setupAnim(ObsidianCaveCentipedeRenderState state) {
        super.setupAnim(state);
        this.resetPose();

        float age = Float.isFinite(state.ageInTicks) ? state.ageInTicks : 0.0F;
        float walkPos = Float.isFinite(state.walkAnimationPos) ? state.walkAnimationPos : 0.0F;
        float walkSpeed = Float.isFinite(state.walkAnimationSpeed) ? Math.clamp(state.walkAnimationSpeed, 0.0F, 1.5F) : 0.0F;
        float coil = Float.isFinite(state.coilCharge) ? Math.clamp(state.coilCharge, 0.0F, 1.0F) : 0.0F;
        float bite = Float.isFinite(state.biteProgress) ? Math.clamp(state.biteProgress, 0.0F, 1.0F) : 0.0F;
        float headYaw = Float.isFinite(state.yRot) ? Math.clamp(state.yRot, -45.0F, 45.0F) * Mth.DEG_TO_RAD : 0.0F;
        float headPitch = Float.isFinite(state.xRot) ? Math.clamp(state.xRot, -35.0F, 35.0F) * Mth.DEG_TO_RAD : 0.0F;

        float biteArc = Mth.sin(bite * Mth.PI);

        // Cobra strike coil rears the anterior segments + head upward before lunging
        this.bodyAnchor.y -= coil * 2.4F;
        this.bodyAnchor.xRot += coil * 0.22F;

        this.head.yRot += headYaw * 0.65F;
        this.head.xRot += headPitch * 0.55F - coil * 0.36F + biteArc * 0.28F;

        // Snapping venom mandibles: flare wide during coil, clamp shut during bite
        float jawAngle = coil * 0.42F - biteArc * 0.68F + Mth.sin(age * 0.16F) * 0.05F;
        this.mandibleRight.yRot += jawAngle;
        this.mandibleLeft.yRot -= jawAngle;

        // Sweeping sensory antennae
        float antWave = Mth.sin(age * 0.24F) * 0.18F;
        this.antennaRight.yRot += antWave + coil * 0.20F;
        this.antennaRight.xRot += Mth.cos(age * 0.21F) * 0.12F;
        this.antennaLeft.yRot -= antWave + coil * 0.20F;
        this.antennaLeft.xRot += Mth.sin(age * 0.21F) * 0.12F;

        // Travelling S-wave spine undulation + metachronal 20-leg ripple across all 10 segments
        float waveAmp = 0.08F + walkSpeed * 0.18F;
        float phaseBase = walkPos * 0.78F + age * 0.10F;
        for (int i = 0; i < SEGMENT_COUNT; i++) {
            float segPhase = phaseBase - i * 0.62F;
            ModelPart seg = this.segments[i];
            seg.yRot += Mth.sin(segPhase) * waveAmp;
            if (i < 3) {
                seg.xRot -= coil * (0.14F - i * 0.04F);
            } else {
                seg.xRot += Mth.cos(segPhase) * 0.03F;
            }

            float legPhase = walkPos * 1.15F + age * 0.14F - i * 0.55F;
            float strideYaw = Mth.sin(legPhase) * (0.12F + walkSpeed * 0.46F);
            float liftRoll = Math.max(0.0F, Mth.cos(legPhase)) * (0.06F + walkSpeed * 0.26F);

            this.legsRight[i].yRot += strideYaw;
            this.legsRight[i].zRot += liftRoll;
            this.legsLeft[i].yRot -= strideYaw;
            this.legsLeft[i].zRot -= liftRoll;
        }

        // Tail cerci tremble
        float cerciSway = Mth.sin(age * 0.22F) * 0.14F;
        this.cercusRight.yRot += cerciSway;
        this.cercusLeft.yRot -= cerciSway;
    }
}
