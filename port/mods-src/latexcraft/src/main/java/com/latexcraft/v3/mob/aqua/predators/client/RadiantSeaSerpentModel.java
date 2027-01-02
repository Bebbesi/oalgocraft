package com.latexcraft.v3.mob.aqua.predators.client;

import com.latexcraft.v3.mob.aqua.predators.RadiantSeaSerpentEntity;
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
 * MC 26.4 articulated 9-segment deep-trench apex sea serpent {@link EntityModel} for
 * {@code latexcraft:v3_radiant_sea_serpent} (128x128 non-overlapping Box UV, zero per-frame allocs).
 *
 * <p>Features a sculpted dragon-serpent head with swept electro-crest horns, luminous cheek
 * barbels, snapping fanged lower jaw, 9 chained undulating spine segments ({@code seg_1..seg_9})
 * crowned with radiant dorsal shock-sails, twin anterior &amp; mid-body glide fins, and a twin-plume
 * radiant caudal fan.
 */
public class RadiantSeaSerpentModel extends EntityModel<RadiantSeaSerpentRenderState> {

    public static final ModelLayerLocation LAYER_LOCATION = new ModelLayerLocation(
            Identifier.fromNamespaceAndPath("latexcraft", RadiantSeaSerpentEntity.ENTITY_ID), "main");

    public static final int SEGMENT_COUNT = 9;

    private final ModelPart bodyRoot;
    private final ModelPart head;
    private final ModelPart lowerJaw;
    private final ModelPart hornLeft;
    private final ModelPart hornRight;
    private final ModelPart barbelLeft;
    private final ModelPart barbelRight;
    private final ModelPart finLeft1;
    private final ModelPart finRight1;
    private final ModelPart finLeft4;
    private final ModelPart finRight4;
    private final ModelPart[] segments = new ModelPart[SEGMENT_COUNT];

    public RadiantSeaSerpentModel(ModelPart root) {
        super(root);
        this.bodyRoot = root.getChild("body_root");
        this.head = this.bodyRoot.getChild("head");
        this.lowerJaw = this.head.getChild("lower_jaw");
        this.hornLeft = this.head.getChild("horn_left");
        this.hornRight = this.head.getChild("horn_right");
        this.barbelLeft = this.head.getChild("barbel_left");
        this.barbelRight = this.head.getChild("barbel_right");

        ModelPart cursor = this.bodyRoot.getChild("seg_1");
        this.segments[0] = cursor;
        this.finLeft1 = cursor.getChild("fin_left_1");
        this.finRight1 = cursor.getChild("fin_right_1");
        for (int i = 1; i < SEGMENT_COUNT; i++) {
            cursor = cursor.getChild("seg_" + (i + 1));
            this.segments[i] = cursor;
        }
        this.finLeft4 = this.segments[3].getChild("fin_left_4");
        this.finRight4 = this.segments[3].getChild("fin_right_4");
    }

    public static LayerDefinition createBodyLayer() {
        MeshDefinition mesh = new MeshDefinition();
        PartDefinition root = mesh.getRoot();

        PartDefinition bodyRoot = root.addOrReplaceChild(
                "body_root",
                CubeListBuilder.create(),
                PartPose.offset(0.0F, 16.0F, -16.0F));

        // Sculpted deep-trench dragon-serpent head + snout + hinged fanged jaw
        PartDefinition head = bodyRoot.addOrReplaceChild(
                "head",
                CubeListBuilder.create()
                        .texOffs(0, 0).addBox(-3.5F, -3.0F, -8.0F, 7.0F, 6.0F, 8.0F, CubeDeformation.NONE)
                        .texOffs(32, 0).addBox(-2.5F, -2.1F, -14.1F, 5.0F, 4.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.0F, -0.15F));

        head.addOrReplaceChild(
                "lower_jaw",
                CubeListBuilder.create()
                        .texOffs(56, 0).addBox(-2.5F, 0.0F, -8.0F, 5.0F, 2.0F, 8.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, 2.0F, -5.2F, 0.14F, 0.0F, 0.0F));

        // Twin swept-back glowing electro-crest horns
        head.addOrReplaceChild(
                "horn_left",
                CubeListBuilder.create()
                        .texOffs(84, 0).addBox(-0.5F, -1.0F, 0.0F, 1.0F, 2.0F, 7.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(2.8F, -2.8F, -3.2F, 0.42F, 0.24F, 0.16F));

        head.addOrReplaceChild(
                "horn_right",
                CubeListBuilder.create()
                        .texOffs(102, 0).addBox(-0.5F, -1.0F, 0.0F, 1.0F, 2.0F, 7.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-2.8F, -2.8F, -3.2F, 0.42F, -0.24F, -0.16F));

        // Twin bioluminescent whisker barbels
        head.addOrReplaceChild(
                "barbel_left",
                CubeListBuilder.create()
                        .texOffs(84, 10).addBox(-0.5F, -0.5F, 0.0F, 1.0F, 1.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(2.6F, 1.2F, -10.5F, -0.20F, 0.55F, 0.10F));

        head.addOrReplaceChild(
                "barbel_right",
                CubeListBuilder.create()
                        .texOffs(100, 10).addBox(-0.5F, -0.5F, 0.0F, 1.0F, 1.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-2.6F, 1.2F, -10.5F, -0.20F, -0.55F, -0.10F));

        // 9 chained undulating deep-trench serpent segments with dorsal shock-sails
        PartDefinition seg1 = bodyRoot.addOrReplaceChild(
                "seg_1",
                CubeListBuilder.create()
                        .texOffs(0, 24).addBox(-3.0F, -3.0F, 0.0F, 6.0F, 6.0F, 8.0F, CubeDeformation.NONE)
                        .texOffs(30, 24).addBox(-0.5F, -8.1F, 0.5F, 1.0F, 5.0F, 7.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.0F, 0.0F));

        seg1.addOrReplaceChild(
                "fin_left_1",
                CubeListBuilder.create()
                        .texOffs(0, 16).addBox(0.0F, -0.5F, -2.0F, 8.0F, 1.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(3.15F, 1.3F, 2.5F, 0.05F, -0.34F, 0.22F));

        seg1.addOrReplaceChild(
                "fin_right_1",
                CubeListBuilder.create()
                        .texOffs(28, 16).addBox(-8.0F, -0.5F, -2.0F, 8.0F, 1.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-3.15F, 1.3F, 2.5F, 0.05F, 0.34F, -0.22F));

        PartDefinition seg2 = seg1.addOrReplaceChild(
                "seg_2",
                CubeListBuilder.create()
                        .texOffs(48, 24).addBox(-3.0F, -3.0F, 0.0F, 6.0F, 6.0F, 8.0F, CubeDeformation.NONE)
                        .texOffs(78, 24).addBox(-0.5F, -8.1F, 0.5F, 1.0F, 5.0F, 7.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.0F, 8.1F));

        PartDefinition seg3 = seg2.addOrReplaceChild(
                "seg_3",
                CubeListBuilder.create()
                        .texOffs(96, 24).addBox(-2.5F, -2.5F, 0.0F, 5.0F, 5.0F, 8.0F, CubeDeformation.NONE)
                        .texOffs(0, 40).addBox(-0.5F, -7.6F, 0.5F, 1.0F, 5.0F, 7.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.0F, 8.1F));

        PartDefinition seg4 = seg3.addOrReplaceChild(
                "seg_4",
                CubeListBuilder.create()
                        .texOffs(18, 40).addBox(-2.5F, -2.5F, 0.0F, 5.0F, 5.0F, 8.0F, CubeDeformation.NONE)
                        .texOffs(46, 40).addBox(-0.5F, -6.6F, 0.5F, 1.0F, 4.0F, 7.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.0F, 8.1F));

        seg4.addOrReplaceChild(
                "fin_left_4",
                CubeListBuilder.create()
                        .texOffs(56, 16).addBox(0.0F, -0.5F, -1.5F, 6.0F, 1.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(2.65F, 0.9F, 2.5F, 0.04F, -0.36F, 0.18F));

        seg4.addOrReplaceChild(
                "fin_right_4",
                CubeListBuilder.create()
                        .texOffs(78, 16).addBox(-6.0F, -0.5F, -1.5F, 6.0F, 1.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-2.65F, 0.9F, 2.5F, 0.04F, 0.36F, -0.18F));

        PartDefinition seg5 = seg4.addOrReplaceChild(
                "seg_5",
                CubeListBuilder.create()
                        .texOffs(64, 40).addBox(-2.0F, -2.5F, 0.0F, 4.0F, 5.0F, 8.0F, CubeDeformation.NONE)
                        .texOffs(90, 40).addBox(-0.5F, -6.6F, 0.5F, 1.0F, 4.0F, 7.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.0F, 8.1F));

        PartDefinition seg6 = seg5.addOrReplaceChild(
                "seg_6",
                CubeListBuilder.create()
                        .texOffs(0, 56).addBox(-2.0F, -2.0F, 0.0F, 4.0F, 4.0F, 7.0F, CubeDeformation.NONE)
                        .texOffs(24, 56).addBox(-0.5F, -6.1F, 0.5F, 1.0F, 4.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.0F, 8.1F));

        PartDefinition seg7 = seg6.addOrReplaceChild(
                "seg_7",
                CubeListBuilder.create()
                        .texOffs(40, 56).addBox(-1.5F, -2.0F, 0.0F, 3.0F, 4.0F, 7.0F, CubeDeformation.NONE)
                        .texOffs(62, 56).addBox(-0.5F, -5.1F, 0.5F, 1.0F, 3.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.0F, 7.1F));

        PartDefinition seg8 = seg7.addOrReplaceChild(
                "seg_8",
                CubeListBuilder.create()
                        .texOffs(78, 56).addBox(-1.5F, -1.5F, 0.0F, 3.0F, 3.0F, 7.0F, CubeDeformation.NONE)
                        .texOffs(100, 56).addBox(-0.5F, -4.6F, 0.5F, 1.0F, 3.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.0F, 7.1F));

        seg8.addOrReplaceChild(
                "seg_9",
                CubeListBuilder.create()
                        .texOffs(0, 72).addBox(-1.0F, -1.0F, 0.0F, 2.0F, 2.0F, 7.0F, CubeDeformation.NONE)
                        .texOffs(20, 72).addBox(-0.5F, -6.2F, 6.2F, 1.0F, 6.0F, 9.0F, CubeDeformation.NONE)
                        .texOffs(42, 72).addBox(-0.5F, 0.3F, 6.5F, 1.0F, 5.0F, 8.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.0F, 7.1F));

        return LayerDefinition.create(mesh, 128, 128);
    }

    @Override
    public void setupAnim(RadiantSeaSerpentRenderState state) {
        super.setupAnim(state);
        this.resetPose();

        float age = Float.isFinite(state.ageInTicks) ? state.ageInTicks : 0.0F;
        float speed = Float.isFinite(state.swimSpeed) ? Math.clamp(state.swimSpeed, 0.0F, 2.0F) : 0.0F;
        float pitch = Float.isFinite(state.verticalPitch) ? Math.clamp(state.verticalPitch, -0.55F, 0.55F) : 0.0F;
        float coilCharge = Float.isFinite(state.coilCharge) ? Math.clamp(state.coilCharge, 0.0F, 1.0F) : 0.0F;
        float shockProg = Float.isFinite(state.shockProgress) ? Math.clamp(state.shockProgress, 0.0F, 1.0F) : 0.0F;
        float bite = Float.isFinite(state.biteProgress) ? Math.clamp(state.biteProgress, 0.0F, 1.0F) : 0.0F;

        float shockPulse = state.shockActive ? Mth.sin(shockProg * Mth.PI) : 0.0F;
        float waveRate = 0.22F + speed * 0.14F + coilCharge * 0.12F + shockPulse * 0.16F;
        float phase = age * waveRate;
        float baseAmp = (state.inLiquid ? 0.19F : 0.13F) + speed * 0.08F + shockPulse * 0.14F;

        // Buoyant gliding posture + shock-coil tremor
        this.bodyRoot.xRot += pitch * 0.70F;
        this.bodyRoot.y += Mth.sin(age * 0.12F) * (state.inLiquid ? 0.80F : 0.22F);
        this.bodyRoot.zRot += Mth.sin(phase) * 0.10F + shockPulse * Mth.sin(age * 1.4F) * 0.12F;

        // Regal head poise, flared electro-crest horns, trailing barbels, and jaw strike
        this.head.yRot -= Mth.sin(phase) * 0.10F;
        float crestFlare = coilCharge * 0.28F + shockPulse * 0.32F;
        this.hornLeft.xRot += crestFlare;
        this.hornRight.xRot += crestFlare;
        float barbelSway = Mth.sin(age * 0.26F) * 0.18F + coilCharge * 0.15F;
        this.barbelLeft.yRot += barbelSway;
        this.barbelRight.yRot -= barbelSway;

        float jawOpen = 0.08F * Mth.sin(age * 0.14F) + coilCharge * 0.35F + shockPulse * 0.45F
                + Mth.sin(bite * Mth.PI) * 0.62F;
        this.lowerJaw.xRot += Math.clamp(jawOpen, -0.15F, 0.90F);

        // 9-segment cascading sinusoidal wave + tightening shock-coil bias when charging
        float coilBias = coilCharge * 0.24F;
        for (int i = 0; i < SEGMENT_COUNT; i++) {
            float segPhase = phase - i * 0.62F;
            float segGain = 0.48F + i * 0.12F;
            this.segments[i].yRot += Mth.sin(segPhase) * baseAmp * segGain + coilBias;
            this.segments[i].xRot += Mth.cos(segPhase * 0.5F) * 0.06F * segGain;
        }

        // Anterior & mid-body glide fin feathering
        float finBeat1 = Mth.sin(phase - 0.30F) * 0.28F;
        float finBeat4 = Mth.sin(phase - 2.10F) * 0.32F;
        this.finLeft1.zRot += finBeat1;
        this.finRight1.zRot -= finBeat1;
        this.finLeft4.zRot += finBeat4;
        this.finRight4.zRot -= finBeat4;
    }

    /** Exposes spine segments for deterministic JUnit kinematics verification. */
    public ModelPart getSegment(int index) {
        return this.segments[index];
    }
}
