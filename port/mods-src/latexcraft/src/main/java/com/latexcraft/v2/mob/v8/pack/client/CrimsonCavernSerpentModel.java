package com.latexcraft.v2.mob.v8.pack.client;

import com.latexcraft.v2.mob.v8.pack.CrimsonCavernSerpentEntity;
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
 * Articulated 8-segment sinuous crimson viper model for {@code latexcraft:crimson_cavern_serpent}
 * (128x128 zero-overlap Box-UV, 12 cubes, grounded {@code Y=24.0}, flared cobra hood + snapping
 * jaw + chained segments {@code seg_1..seg_8}, zero per-frame allocations).
 */
public final class CrimsonCavernSerpentModel extends EntityModel<CrimsonCavernSerpentRenderState> {

    public static final int SEGMENT_COUNT = 8;

    public static final ModelLayerLocation LAYER_LOCATION = new ModelLayerLocation(
            Identifier.fromNamespaceAndPath("latexcraft", CrimsonCavernSerpentEntity.ENTITY_ID), "main");

    public static final Identifier TEXTURE_LOCATION = Identifier.fromNamespaceAndPath(
            "latexcraft", "textures/entity/v8/" + CrimsonCavernSerpentEntity.ENTITY_ID + ".png");

    public static final Identifier EMISSIVE_TEXTURE_LOCATION = Identifier.fromNamespaceAndPath(
            "latexcraft", "textures/entity/v8/" + CrimsonCavernSerpentEntity.ENTITY_ID + "_emissive.png");

    private static final int[][] SEG_UV = {
            {30, 0}, {56, 0}, {82, 0}, {82, 11}, {106, 0}, {106, 11}, {26, 12}, {46, 12}
    };
    private static final float[][] SEG_SIZE = {
            {6, 5, 7}, {6, 5, 7}, {5, 4, 7}, {5, 4, 7}, {4, 4, 7}, {4, 3, 7}, {3, 3, 7}, {2, 2, 7}
    };

    private final ModelPart rootNeck;
    private final ModelPart head;
    private final ModelPart jaw;
    private final ModelPart hoodLeft;
    private final ModelPart hoodRight;
    private final ModelPart[] segments = new ModelPart[SEGMENT_COUNT];

    public CrimsonCavernSerpentModel(ModelPart root) {
        super(root);
        this.rootNeck = root.getChild("seg_1");
        this.segments[0] = this.rootNeck;
        this.head = this.rootNeck.getChild("head");
        this.jaw = this.head.getChild("jaw");
        this.hoodLeft = this.rootNeck.getChild("hood_left");
        this.hoodRight = this.rootNeck.getChild("hood_right");

        ModelPart parent = this.rootNeck;
        for (int i = 1; i < SEGMENT_COUNT; i++) {
            this.segments[i] = parent.getChild("seg_" + (i + 1));
            parent = this.segments[i];
        }
    }

    public static LayerDefinition createBodyLayer() {
        MeshDefinition mesh = new MeshDefinition();
        PartDefinition root = mesh.getRoot();

        // Chained 8-segment viper starting with seg_1 grounded at Y=21.5 (half-height 2.5 -> bottom Y=24.0)
        PartDefinition seg1 = root.addOrReplaceChild(
                "seg_1",
                CubeListBuilder.create()
                        .texOffs(SEG_UV[0][0], SEG_UV[0][1])
                        .addBox(-3.0F, -2.5F, -3.5F, 6.0F, 5.0F, 7.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 21.5F, -6.0F));

        PartDefinition head = seg1.addOrReplaceChild(
                "head",
                CubeListBuilder.create()
                        .texOffs(0, 0).addBox(-3.5F, -3.0F, -8.0F, 7.0F, 4.0F, 8.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -1.0F, -3.2F));

        head.addOrReplaceChild(
                "jaw",
                CubeListBuilder.create()
                        .texOffs(0, 12).addBox(-3.0F, 0.0F, -7.0F, 6.0F, 2.0F, 7.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 1.0F, -0.5F));

        seg1.addOrReplaceChild(
                "hood_left",
                CubeListBuilder.create()
                        .texOffs(64, 12).addBox(0.0F, -2.5F, -1.0F, 4.0F, 5.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(2.8F, -0.5F, -2.0F, 0.0F, -0.22F, 0.0F));

        seg1.addOrReplaceChild(
                "hood_right",
                CubeListBuilder.create()
                        .texOffs(64, 19).addBox(-4.0F, -2.5F, -1.0F, 4.0F, 5.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-2.8F, -0.5F, -2.0F, 0.0F, 0.22F, 0.0F));

        PartDefinition parent = seg1;
        for (int i = 1; i < SEGMENT_COUNT; i++) {
            float w = SEG_SIZE[i][0];
            float h = SEG_SIZE[i][1];
            float d = SEG_SIZE[i][2];
            float yOff = (SEG_SIZE[i - 1][1] - h) * 0.5F;
            float zOff = (i == 1) ? 3.2F : 6.4F;
            parent = parent.addOrReplaceChild(
                    "seg_" + (i + 1),
                    CubeListBuilder.create()
                            .texOffs(SEG_UV[i][0], SEG_UV[i][1])
                            .addBox(-w * 0.5F, -h * 0.5F, 0.0F, w, h, d, CubeDeformation.NONE),
                    PartPose.offset(0.0F, yOff, zOff));
        }

        return LayerDefinition.create(mesh, 128, 128);
    }

    @Override
    public void setupAnim(CrimsonCavernSerpentRenderState state) {
        super.setupAnim(state);
        this.resetPose();

        float age = Float.isFinite(state.ageInTicks) ? state.ageInTicks : 0.0F;
        float walkPos = Float.isFinite(state.walkAnimationPos) ? state.walkAnimationPos : 0.0F;
        float walkSpeed = Float.isFinite(state.walkAnimationSpeed)
                ? Math.clamp(state.walkAnimationSpeed, 0.0F, 1.5F) : 0.0F;
        float coil = Float.isFinite(state.coilCharge) ? Math.clamp(state.coilCharge, 0.0F, 1.0F) : 0.0F;
        float strike = Float.isFinite(state.strikeProgress) ? Math.clamp(state.strikeProgress, 0.0F, 1.0F) : 0.0F;
        float deathFactor = (Float.isFinite(state.deathTime) && state.deathTime > 0.0F)
                ? Math.clamp(state.deathTime / 20.0F, 0.0F, 1.0F) : 0.0F;
        float alive = 1.0F - deathFactor;

        float strikeArc = Mth.sin(strike * Mth.PI) * alive;

        // Cobra rearing on coil charge & explosive forward dart on strike
        this.rootNeck.y += (-coil * 4.5F + strikeArc * 1.2F) * alive;
        this.rootNeck.z += (coil * 2.5F - strikeArc * 4.2F) * alive;
        this.rootNeck.xRot = (-coil * 0.55F + strikeArc * 0.28F) * alive;

        float headYaw = Float.isFinite(state.yRot) ? Math.clamp(state.yRot, -48.0F, 48.0F) * Mth.DEG_TO_RAD : 0.0F;
        float headPitch = Float.isFinite(state.xRot) ? Math.clamp(state.xRot, -30.0F, 30.0F) * Mth.DEG_TO_RAD : 0.0F;
        this.head.yRot = headYaw * alive;
        this.head.xRot = (headPitch + coil * 0.45F - strikeArc * 0.25F) * alive;

        // Wide viper jaw opening & hood flare during coil + strike!
        this.jaw.xRot = Math.clamp(0.06F + coil * 0.62F + strikeArc * 0.92F, 0.0F, 1.10F) * alive;
        float hoodFlare = (coil * 0.58F + strikeArc * 0.42F + Mth.sin(age * 0.16F) * 0.06F) * alive;
        this.hoodLeft.yRot -= hoodFlare;
        this.hoodRight.yRot += hoodFlare;

        // 8-segment traveling sinusoidal slither wave
        float phase = walkPos * 0.75F + age * 0.16F;
        float amp = (0.14F + walkSpeed * 0.30F + coil * 0.18F) * alive;
        for (int i = 1; i < SEGMENT_COUNT; i++) {
            this.segments[i].yRot = Mth.sin(phase - i * 0.78F) * amp;
            if (i == 1) {
                this.segments[i].xRot = (coil * 0.45F) * alive;
            }
        }
    }

    public ModelPart getSegment(int index) {
        return this.segments[index];
    }

    public ModelPart getJaw() {
        return this.jaw;
    }
}
