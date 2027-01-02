package com.latexcraft.v3.boss.seraph.client;

import com.latexcraft.v3.boss.seraph.PrismaticSeraphIds;
import com.latexcraft.v3.boss.seraph.PrismaticSeraphMath;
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
 * MC 26.4 {@link EntityModel} for Giant Boss #5: {@code latexcraft:v3_prismatic_seraph}
 * (strict zero-overlap 128x128 Box UV across all 56 sculpted cubes, zero coplanar Z-fighting,
 * zero per-frame allocations).
 *
 * <p>Features <b>31 articulated bones</b>:
 * <ul>
 *   <li>Sculpted obsidian-violet resin-armored seraph torso, sternum prism core, waist, back
 *       pylon &amp; 4 billowing crystalline-resin skirt tassets.</li>
 *   <li>Seraphic veiled crystalline helm with 3-spire gilded prism diadem.</li>
 *   <li><b>2 counter-rotating floating geometric halo rings</b> ({@code halo_outer} 8-piece
 *       octagonal spire ring + {@code halo_inner} 4-piece diamond prism ring).</li>
 *   <li><b>6 articulated iridescent crystal-glass wings</b> (Upper Archangel, Mid Seraph, Lower
 *       Swept Pinion pairs — 2 articulated segments per wing = 12 wing bones!).</li>
 *   <li>Sculpted pauldrons, articulated casting &amp; weapon arms, towering <b>Radiant Prism
 *       Lance</b>, and <b>2 orbital crown satellite prisms</b>.</li>
 * </ul>
 */
public final class PrismaticSeraphModel extends EntityModel<PrismaticSeraphRenderState> {

    public static final ModelLayerLocation LAYER_LOCATION =
            new ModelLayerLocation(PrismaticSeraphIds.id(PrismaticSeraphIds.ENTITY_ID), "main");

    public static final int WING_COUNT = 6;
    public static final int ARTICULATED_BONE_COUNT = 31;

    private final ModelPart bodyRoot;
    private final ModelPart torso;
    private final ModelPart skirtFront;
    private final ModelPart skirtBack;
    private final ModelPart skirtLeft;
    private final ModelPart skirtRight;
    private final ModelPart neck;
    private final ModelPart head;
    private final ModelPart haloOuter;
    private final ModelPart haloInner;

    // 6 Articulated crystal-glass wings (0=upperL, 1=upperR, 2=midL, 3=midR, 4=lowerL, 5=lowerR)
    private final ModelPart[] wingRoot = new ModelPart[WING_COUNT];
    private final ModelPart[] wingOuter = new ModelPart[WING_COUNT];

    private final ModelPart shoulderLeft;
    private final ModelPart armLeftUpper;
    private final ModelPart armLeftLower;
    private final ModelPart shoulderRight;
    private final ModelPart armRightUpper;
    private final ModelPart armRightLower;
    private final ModelPart radiantLance;

    private final ModelPart orbitPrismLeft;
    private final ModelPart orbitPrismRight;

    public PrismaticSeraphModel(ModelPart root) {
        super(root);
        this.bodyRoot = root.getChild("body_root");
        this.torso = this.bodyRoot.getChild("torso");
        this.skirtFront = this.torso.getChild("skirt_front");
        this.skirtBack = this.torso.getChild("skirt_back");
        this.skirtLeft = this.torso.getChild("skirt_left");
        this.skirtRight = this.torso.getChild("skirt_right");

        this.neck = this.torso.getChild("neck");
        this.head = this.neck.getChild("head");
        this.haloOuter = this.torso.getChild("halo_outer");
        this.haloInner = this.torso.getChild("halo_inner");

        this.wingRoot[0] = this.torso.getChild("wing_upper_left_root");
        this.wingOuter[0] = this.wingRoot[0].getChild("wing_upper_left_outer");
        this.wingRoot[1] = this.torso.getChild("wing_upper_right_root");
        this.wingOuter[1] = this.wingRoot[1].getChild("wing_upper_right_outer");
        this.wingRoot[2] = this.torso.getChild("wing_mid_left_root");
        this.wingOuter[2] = this.wingRoot[2].getChild("wing_mid_left_outer");
        this.wingRoot[3] = this.torso.getChild("wing_mid_right_root");
        this.wingOuter[3] = this.wingRoot[3].getChild("wing_mid_right_outer");
        this.wingRoot[4] = this.torso.getChild("wing_lower_left_root");
        this.wingOuter[4] = this.wingRoot[4].getChild("wing_lower_left_outer");
        this.wingRoot[5] = this.torso.getChild("wing_lower_right_root");
        this.wingOuter[5] = this.wingRoot[5].getChild("wing_lower_right_outer");

        this.shoulderLeft = this.torso.getChild("shoulder_left");
        this.armLeftUpper = this.shoulderLeft.getChild("arm_left_upper");
        this.armLeftLower = this.armLeftUpper.getChild("arm_left_lower");

        this.shoulderRight = this.torso.getChild("shoulder_right");
        this.armRightUpper = this.shoulderRight.getChild("arm_right_upper");
        this.armRightLower = this.armRightUpper.getChild("arm_right_lower");
        this.radiantLance = this.armRightLower.getChild("radiant_lance");

        this.orbitPrismLeft = this.torso.getChild("orbit_prism_left");
        this.orbitPrismRight = this.torso.getChild("orbit_prism_right");
    }

    public static LayerDefinition createBodyLayer() {
        MeshDefinition mesh = new MeshDefinition();
        PartDefinition root = mesh.getRoot();

        // Towering hovering seraph chassis (feet plane Y=24; skirt floats gracefully at Y~20, crown Y~-35)
        PartDefinition bodyRoot = root.addOrReplaceChild(
                "body_root",
                CubeListBuilder.create(),
                PartPose.offset(0.0F, -2.0F, 0.0F)
        );

        // Sculpted obsidian-violet resin cuirass + sternum prism core + waist + dorsal wing pylon
        PartDefinition torso = bodyRoot.addOrReplaceChild(
                "torso",
                CubeListBuilder.create()
                        .texOffs(8, 0).addBox(-6.0F, -12.0F, -4.0F, 12.0F, 12.0F, 8.0F, CubeDeformation.NONE)
                        .texOffs(112, 42).addBox(-2.5F, -10.5F, -5.2F, 5.0F, 7.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(52, 31).addBox(-4.0F, 0.0F, -3.0F, 8.0F, 6.0F, 6.0F, CubeDeformation.NONE)
                        .texOffs(110, 17).addBox(-3.0F, -11.0F, 4.0F, 6.0F, 10.0F, 3.0F, CubeDeformation.NONE),
                PartPose.ZERO
        );

        // 4 Flowing articulated crystalline-resin seraph tassets / robes
        torso.addOrReplaceChild(
                "skirt_front",
                CubeListBuilder.create()
                        .texOffs(94, 17).addBox(-3.5F, 0.0F, -0.5F, 7.0F, 15.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, 5.6F, -3.1F, -0.10F, 0.0F, 0.0F)
        );
        torso.addOrReplaceChild(
                "skirt_back",
                CubeListBuilder.create()
                        .texOffs(76, 0).addBox(-4.0F, 0.0F, -0.5F, 8.0F, 17.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, 5.6F, 3.1F, 0.16F, 0.0F, 0.0F)
        );
        torso.addOrReplaceChild(
                "skirt_left",
                CubeListBuilder.create()
                        .texOffs(48, 0).addBox(-0.5F, 0.0F, -3.0F, 1.0F, 14.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(4.1F, 5.6F, 0.0F, 0.0F, 0.0F, -0.14F)
        );
        torso.addOrReplaceChild(
                "skirt_right",
                CubeListBuilder.create()
                        .texOffs(62, 0).addBox(-0.5F, 0.0F, -3.0F, 1.0F, 14.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-4.1F, 5.6F, 0.0F, 0.0F, 0.0F, 0.14F)
        );

        // Neck + Veiled crystalline seraph helm + 3-spire gilded prism diadem
        PartDefinition neck = torso.addOrReplaceChild(
                "neck",
                CubeListBuilder.create()
                        .texOffs(0, 54).addBox(-2.0F, -4.0F, -2.0F, 4.0F, 4.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -12.0F, 0.0F)
        );
        neck.addOrReplaceChild(
                "head",
                CubeListBuilder.create()
                        .texOffs(94, 0).addBox(-4.0F, -9.0F, -4.0F, 8.0F, 9.0F, 8.0F, CubeDeformation.NONE)
                        .texOffs(42, 33).addBox(-1.5F, -15.5F, -4.4F, 3.0F, 7.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(32, 44).addBox(2.8F, -13.5F, -2.5F, 2.0F, 6.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(16, 54).addBox(-4.8F, -13.5F, -2.5F, 2.0F, 6.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -3.5F, 0.0F)
        );

        // Floating Geometric Halo Ring 1 (Outer 8-piece gilded/prismatic crystal octagon + cardinal spires)
        torso.addOrReplaceChild(
                "halo_outer",
                CubeListBuilder.create()
                        .texOffs(102, 82).addBox(-5.0F, -13.0F, -1.0F, 10.0F, 2.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(26, 80).addBox(-5.0F, 11.0F, -1.0F, 10.0F, 2.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(0, 26).addBox(11.0F, -5.0F, -1.0F, 2.0F, 10.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(110, 30).addBox(-13.0F, -5.0F, -1.0F, 2.0F, 10.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(56, 62).addBox(-1.5F, -17.0F, -1.0F, 3.0F, 4.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(56, 68).addBox(-1.5F, 13.0F, -1.0F, 3.0F, 4.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(66, 69).addBox(13.0F, -1.5F, -1.0F, 4.0F, 3.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(102, 73).addBox(-17.0F, -1.5F, -1.0F, 4.0F, 3.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -19.5F, 6.2F)
        );

        // Floating Geometric Halo Ring 2 (Inner counter-rotating 4-facet iridescent diamond crystal ring)
        torso.addOrReplaceChild(
                "halo_inner",
                CubeListBuilder.create()
                        .texOffs(66, 83).addBox(-3.0F, -8.0F, -1.0F, 6.0F, 2.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(50, 80).addBox(-3.0F, 6.0F, -1.0F, 6.0F, 2.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(24, 54).addBox(6.0F, -3.0F, -1.0F, 2.0F, 6.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(70, 61).addBox(-8.0F, -3.0F, -1.0F, 2.0F, 6.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, -19.5F, 8.2F, 0.0F, 0.0F, Mth.PI * 0.25F)
        );

        // ---------------------------------------------------------------------
        // 6 Articulated Iridescent Crystal-Glass Wings (3 pairs x 2 segments)
        // ---------------------------------------------------------------------

        // Pair 1: Towering Upper Archangel Crystal Wings
        PartDefinition wingULRoot = torso.addOrReplaceChild(
                "wing_upper_left_root",
                CubeListBuilder.create()
                        .texOffs(0, 75).addBox(0.0F, -2.0F, -1.0F, 16.0F, 3.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(42, 43).addBox(1.0F, 1.0F, -0.5F, 15.0F, 9.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(3.0F, -10.5F, 5.2F, 0.06F, -0.32F, -0.44F)
        );
        wingULRoot.addOrReplaceChild(
                "wing_upper_left_outer",
                CubeListBuilder.create()
                        .texOffs(74, 44).addBox(0.0F, -1.5F, -0.5F, 18.0F, 8.0F, 1.0F, CubeDeformation.NONE)
                        .texOffs(102, 78).addBox(6.0F, -4.5F, -0.5F, 12.0F, 3.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(15.6F, -0.5F, 0.0F, 0.0F, -0.20F, 0.16F)
        );

        PartDefinition wingURRoot = torso.addOrReplaceChild(
                "wing_upper_right_root",
                CubeListBuilder.create()
                        .texOffs(36, 75).addBox(-16.0F, -2.0F, -1.0F, 16.0F, 3.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(0, 44).addBox(-16.0F, 1.0F, -0.5F, 15.0F, 9.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-3.0F, -10.5F, 5.2F, 0.06F, 0.32F, 0.44F)
        );
        wingURRoot.addOrReplaceChild(
                "wing_upper_right_outer",
                CubeListBuilder.create()
                        .texOffs(32, 53).addBox(-18.0F, -1.5F, -0.5F, 18.0F, 8.0F, 1.0F, CubeDeformation.NONE)
                        .texOffs(0, 80).addBox(-18.0F, -4.5F, -0.5F, 12.0F, 3.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-15.6F, -0.5F, 0.0F, 0.0F, 0.20F, -0.16F)
        );

        // Pair 2: Sweeping Mid Seraph Crystal Wings
        PartDefinition wingMLRoot = torso.addOrReplaceChild(
                "wing_mid_left_root",
                CubeListBuilder.create()
                        .texOffs(72, 75).addBox(0.0F, -1.5F, -1.0F, 13.0F, 2.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(70, 53).addBox(0.5F, 0.5F, -0.5F, 13.0F, 7.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(3.0F, -6.5F, 5.8F, 0.04F, -0.44F, -0.06F)
        );
        wingMLRoot.addOrReplaceChild(
                "wing_mid_left_outer",
                CubeListBuilder.create()
                        .texOffs(78, 61).addBox(0.0F, -1.0F, -0.5F, 15.0F, 6.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(12.8F, -0.4F, 0.0F, 0.0F, -0.18F, 0.14F)
        );

        PartDefinition wingMRRoot = torso.addOrReplaceChild(
                "wing_mid_right_root",
                CubeListBuilder.create()
                        .texOffs(72, 79).addBox(-13.0F, -1.5F, -1.0F, 13.0F, 2.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(98, 53).addBox(-13.5F, 0.5F, -0.5F, 13.0F, 7.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-3.0F, -6.5F, 5.8F, 0.04F, 0.44F, 0.06F)
        );
        wingMRRoot.addOrReplaceChild(
                "wing_mid_right_outer",
                CubeListBuilder.create()
                        .texOffs(0, 62).addBox(-15.0F, -1.0F, -0.5F, 15.0F, 6.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-12.8F, -0.4F, 0.0F, 0.0F, 0.18F, -0.14F)
        );

        // Pair 3: Graceful Lower Pinion Crystal Wings
        PartDefinition wingLLRoot = torso.addOrReplaceChild(
                "wing_lower_left_root",
                CubeListBuilder.create()
                        .texOffs(32, 62).addBox(0.0F, -1.0F, -0.5F, 11.0F, 6.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(2.8F, -2.2F, 6.0F, 0.02F, -0.52F, 0.34F)
        );
        wingLLRoot.addOrReplaceChild(
                "wing_lower_left_outer",
                CubeListBuilder.create()
                        .texOffs(0, 69).addBox(0.0F, -1.0F, -0.5F, 13.0F, 5.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(10.6F, 0.2F, 0.0F, 0.0F, -0.16F, 0.18F)
        );

        PartDefinition wingLRRoot = torso.addOrReplaceChild(
                "wing_lower_right_root",
                CubeListBuilder.create()
                        .texOffs(78, 68).addBox(-11.0F, -1.0F, -0.5F, 11.0F, 6.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-2.8F, -2.2F, 6.0F, 0.02F, 0.52F, -0.34F)
        );
        wingLRRoot.addOrReplaceChild(
                "wing_lower_right_outer",
                CubeListBuilder.create()
                        .texOffs(28, 69).addBox(-13.0F, -1.0F, -0.5F, 13.0F, 5.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-10.6F, 0.2F, 0.0F, 0.0F, 0.16F, -0.18F)
        );

        // ---------------------------------------------------------------------
        // Sculpted Resin-Armored Arms & Towering Radiant Prism Lance
        // ---------------------------------------------------------------------

        PartDefinition shoulderLeft = torso.addOrReplaceChild(
                "shoulder_left",
                CubeListBuilder.create()
                        .texOffs(52, 20).addBox(-2.5F, -2.5F, -3.0F, 5.0F, 5.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(8.2F, -9.8F, 0.0F, 0.0F, 0.0F, -0.18F)
        );
        PartDefinition armLeftUpper = shoulderLeft.addOrReplaceChild(
                "arm_left_upper",
                CubeListBuilder.create()
                        .texOffs(76, 18).addBox(-2.0F, 0.0F, -2.0F, 4.0F, 9.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.2F, 2.0F, 0.0F, -0.20F, 0.0F, -0.10F)
        );
        armLeftUpper.addOrReplaceChild(
                "arm_left_lower",
                CubeListBuilder.create()
                        .texOffs(24, 20).addBox(-1.5F, 0.0F, -2.0F, 3.0F, 9.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, 8.6F, 0.0F, -0.35F, 0.0F, 0.08F)
        );

        PartDefinition shoulderRight = torso.addOrReplaceChild(
                "shoulder_right",
                CubeListBuilder.create()
                        .texOffs(8, 33).addBox(-2.5F, -2.5F, -3.0F, 5.0F, 5.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-8.2F, -9.8F, 0.0F, 0.0F, 0.0F, 0.18F)
        );
        PartDefinition armRightUpper = shoulderRight.addOrReplaceChild(
                "arm_right_upper",
                CubeListBuilder.create()
                        .texOffs(8, 20).addBox(-2.0F, 0.0F, -2.0F, 4.0F, 9.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-0.2F, 2.0F, 0.0F, -0.45F, 0.0F, 0.12F)
        );
        PartDefinition armRightLower = armRightUpper.addOrReplaceChild(
                "arm_right_lower",
                CubeListBuilder.create()
                        .texOffs(38, 20).addBox(-1.5F, 0.0F, -2.0F, 3.0F, 9.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, 8.6F, 0.0F, -0.42F, 0.0F, -0.06F)
        );

        // Radiant Prism Lance (38 units long along local Y, tilted forward into combat stance)
        armRightLower.addOrReplaceChild(
                "radiant_lance",
                CubeListBuilder.create()
                        .texOffs(0, 0).addBox(-1.0F, -16.0F, -1.0F, 2.0F, 24.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(102, 68).addBox(-3.5F, -17.0F, -1.5F, 7.0F, 2.0F, 3.0F, CubeDeformation.NONE)
                        .texOffs(80, 31).addBox(-2.5F, -26.0F, -1.0F, 5.0F, 9.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(118, 30).addBox(-1.5F, -34.0F, -1.0F, 3.0F, 8.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(110, 61).addBox(-1.5F, 8.0F, -1.5F, 3.0F, 4.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, 8.0F, -1.0F, -1.28F, 0.0F, 0.0F)
        );

        // 2 Floating Orbital Crown Satellites flanking the Seraph
        torso.addOrReplaceChild(
                "orbit_prism_left",
                CubeListBuilder.create()
                        .texOffs(30, 33).addBox(-1.5F, -4.0F, -1.5F, 3.0F, 8.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offset(14.0F, -14.0F, -1.5F)
        );
        torso.addOrReplaceChild(
                "orbit_prism_right",
                CubeListBuilder.create()
                        .texOffs(94, 33).addBox(-1.5F, -4.0F, -1.5F, 3.0F, 8.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offset(-14.0F, -14.0F, -1.5F)
        );

        return LayerDefinition.create(mesh, 128, 128);
    }

    @Override
    public void setupAnim(PrismaticSeraphRenderState state) {
        super.setupAnim(state);
        this.resetPose();

        float age = Float.isFinite(state.ageInTicks) ? state.ageInTicks : 0.0F;
        int phase = Math.clamp(state.phase, PrismaticSeraphMath.PHASE_1, PrismaticSeraphMath.PHASE_3);
        int action = state.actionState;
        float actProg = Float.isFinite(state.actionProgress) ? Math.clamp(state.actionProgress, 0.0F, 1.0F) : 0.0F;
        float bankRoll = Float.isFinite(state.bankRoll) ? Math.clamp(state.bankRoll, -0.65F, 0.65F) : 0.0F;
        float shiftProg = Float.isFinite(state.phaseShiftProgress) ? Math.clamp(state.phaseShiftProgress, 0.0F, 1.0F) : 0.0F;
        float novaProg = Float.isFinite(state.supernovaImpactProgress) ? Math.clamp(state.supernovaImpactProgress, 0.0F, 1.0F) : 0.0F;
        float lanceProg = Float.isFinite(state.lanceStrikeProgress) ? Math.clamp(state.lanceStrikeProgress, 0.0F, 1.0F) : 0.0F;
        float deathFactor = (Float.isFinite(state.deathTime) && state.deathTime > 0.0F)
                ? Math.clamp(state.deathTime / 20.0F, 0.0F, 1.0F) : 0.0F;
        float alive = 1.0F - deathFactor;

        float phaseSpeed = phase >= PrismaticSeraphMath.PHASE_3 ? 1.55F : (phase == PrismaticSeraphMath.PHASE_2 ? 1.26F : 1.0F);
        float shiftArc = Mth.sin(shiftProg * Mth.PI) * alive;
        float novaArc = Mth.sin(novaProg * Mth.PI) * alive;
        float lanceArc = Mth.sin(lanceProg * Mth.PI) * alive;
        float actArc = Mth.sin(actProg * Mth.PI) * alive;

        boolean isDash = action == PrismaticSeraphMath.ACTION_LANCE_DASH;
        boolean isBarrage = action == PrismaticSeraphMath.ACTION_SHARD_BARRAGE;
        boolean isLaser = action == PrismaticSeraphMath.ACTION_LASER_SWEEP;
        boolean isDecoy = action == PrismaticSeraphMath.ACTION_REFRACTIVE_DECOYS;
        boolean isAscent = action == PrismaticSeraphMath.ACTION_SUPERNOVA_ASCENT;
        boolean isDive = action == PrismaticSeraphMath.ACTION_SUPERNOVA_DIVE;

        // 1. Aerial hover bob, forward flight pitch, banking roll & supernova dive tilt
        float hoverBob = Mth.sin(age * 0.12F * phaseSpeed) * 2.1F;
        this.bodyRoot.y += (hoverBob - (isAscent ? 3.5F * actProg : 0.0F) - shiftArc * 2.4F) * alive + deathFactor * 6.5F;
        float bodyPitch = 0.08F + (isDash ? 0.48F * actArc : 0.0F)
                + (isDive ? 0.72F : 0.0F)
                - (isAscent ? 0.22F * actProg : 0.0F)
                - shiftArc * 0.18F;
        this.bodyRoot.xRot = bodyPitch * alive + deathFactor * 0.65F;
        this.bodyRoot.zRot = (bankRoll + (isLaser ? Mth.sin(age * 0.25F) * 0.10F : 0.0F)) * alive;

        // 2. Head tracking
        float lookYaw = Float.isFinite(state.yRot) ? Math.clamp(state.yRot, -50.0F, 50.0F) * Mth.DEG_TO_RAD : 0.0F;
        float lookPitch = Float.isFinite(state.xRot) ? Math.clamp(state.xRot, -32.0F, 32.0F) * Mth.DEG_TO_RAD : 0.0F;
        this.head.yRot = lookYaw * 0.75F * alive;
        this.head.xRot = (lookPitch * 0.65F - shiftArc * 0.24F) * alive + deathFactor * 0.45F;

        // 3. Counter-rotating Floating Geometric Halo Rings (accelerating with phase & active abilities!)
        float haloBoost = phaseSpeed + (isLaser || isAscent || isDive ? 1.8F : 0.0F) + shiftArc * 2.0F;
        this.haloOuter.zRot = age * 0.055F * haloBoost;
        this.haloOuter.y += Mth.sin(age * 0.14F) * 0.85F * alive;
        this.haloInner.zRot = Mth.PI * 0.25F - age * 0.095F * haloBoost;
        this.haloInner.y += Mth.cos(age * 0.16F) * 0.75F * alive;

        // 4. 6 Articulated Iridescent Crystal-Glass Wings (staggered 3-tier majestic archangel flap!)
        float flapFreq = 0.20F * phaseSpeed + (isAscent ? 0.14F : 0.0F);
        float flareBoost = (isBarrage || isLaser || isDecoy || isAscent ? 0.34F * actArc : 0.0F)
                + shiftArc * 0.45F + novaArc * 0.38F;
        float tuckBoost = isDive ? 0.55F : (isDash ? 0.28F * actArc : 0.0F);

        for (int pair = 0; pair < 3; pair++) {
            float phaseLag = pair * 0.68F;
            float baseAmp = (0.34F - pair * 0.05F) * alive;
            float flap = Mth.sin(age * flapFreq - phaseLag) * baseAmp;
            float outerLag = Mth.sin(age * flapFreq - phaseLag - 0.75F) * (baseAmp * 1.25F);

            int leftIdx = pair * 2;
            int rightIdx = pair * 2 + 1;

            // Left wing (+X)
            this.wingRoot[leftIdx].yRot += (-flap * 0.85F + flareBoost - tuckBoost) * alive - deathFactor * 0.55F;
            this.wingRoot[leftIdx].zRot += (flap * 0.65F - flareBoost * 0.35F + tuckBoost * 0.45F) * alive + deathFactor * 0.50F;
            this.wingOuter[leftIdx].yRot += (-outerLag * 0.70F - tuckBoost * 0.35F) * alive;
            this.wingOuter[leftIdx].zRot += (outerLag * 0.55F) * alive;

            // Right wing (-X) mirrored cleanly
            this.wingRoot[rightIdx].yRot += (flap * 0.85F - flareBoost + tuckBoost) * alive + deathFactor * 0.55F;
            this.wingRoot[rightIdx].zRot += (-flap * 0.65F + flareBoost * 0.35F - tuckBoost * 0.45F) * alive - deathFactor * 0.50F;
            this.wingOuter[rightIdx].yRot += (outerLag * 0.70F + tuckBoost * 0.35F) * alive;
            this.wingOuter[rightIdx].zRot += (-outerLag * 0.55F) * alive;
        }

        // 5. Flowing Seraph Skirt Tassets billowing in 3D flight
        float skirtWave = Mth.sin(age * 0.16F * phaseSpeed) * 0.12F * alive;
        this.skirtFront.xRot += (skirtWave + (isDash || isDive ? 0.25F : 0.0F)) * alive;
        this.skirtBack.xRot += (-skirtWave + 0.16F + (isDash || isDive ? 0.38F : 0.0F)) * alive;
        this.skirtLeft.zRot += (-skirtWave * 0.8F - flareBoost * 0.22F) * alive;
        this.skirtRight.zRot += (skirtWave * 0.8F + flareBoost * 0.22F) * alive;

        // 6. Sculpted Arms & Towering Radiant Prism Lance Choreography
        float castRaise = (isBarrage || isLaser || isDecoy ? actArc * 1.15F : 0.0F) + shiftArc * 1.05F;
        this.armLeftUpper.xRot += (-castRaise - Mth.sin(age * 0.14F) * 0.10F) * alive;
        this.armLeftUpper.zRot += (-castRaise * 0.35F) * alive;
        this.armLeftLower.xRot += (-castRaise * 0.30F) * alive;

        float rightArmPitch = -Mth.cos(age * 0.14F) * 0.10F
                - (isDash ? 1.15F * actArc : 0.0F)
                - lanceArc * 0.75F
                - (isAscent ? 1.45F * actProg : 0.0F)
                + (isDive ? 0.65F : 0.0F)
                - shiftArc * 0.90F;
        this.armRightUpper.xRot += rightArmPitch * alive;
        this.armRightLower.xRot += (-lanceArc * 0.45F - (isDash ? 0.35F * actArc : 0.0F)) * alive;
        this.radiantLance.xRot += ((isDive ? 1.35F : 0.0F) - (isDash ? 0.25F * actArc : 0.0F)
                + (isLaser ? Mth.sin(age * 0.30F) * 0.18F : 0.0F)) * alive;

        // 7. Floating Orbital Crown Satellites (widen & spin during Laser Sweep & Phase 2/3)
        float satOrbit = age * (0.11F * phaseSpeed + (isLaser ? 0.22F : 0.0F));
        float satRadius = (isLaser ? 7.5F : (isDecoy ? 6.0F : 2.2F)) * alive;
        this.orbitPrismLeft.x += Mth.cos(satOrbit) * satRadius;
        this.orbitPrismLeft.y += Mth.sin(satOrbit * 1.4F) * 2.4F * alive;
        this.orbitPrismLeft.z += Mth.sin(satOrbit) * satRadius;
        this.orbitPrismLeft.yRot = satOrbit * 2.0F;

        this.orbitPrismRight.x -= Mth.cos(satOrbit) * satRadius;
        this.orbitPrismRight.y -= Mth.sin(satOrbit * 1.4F) * 2.4F * alive;
        this.orbitPrismRight.z -= Mth.sin(satOrbit) * satRadius;
        this.orbitPrismRight.yRot = -satOrbit * 2.0F;
    }

    public ModelPart getBodyRoot() {
        return this.bodyRoot;
    }

    public ModelPart getHead() {
        return this.head;
    }

    public ModelPart getHaloOuter() {
        return this.haloOuter;
    }

    public ModelPart getHaloInner() {
        return this.haloInner;
    }

    public ModelPart getWingRoot(int idx) {
        return this.wingRoot[idx];
    }

    public ModelPart getWingOuter(int idx) {
        return this.wingOuter[idx];
    }

    public ModelPart getRadiantLance() {
        return this.radiantLance;
    }

    public ModelPart getOrbitPrismLeft() {
        return this.orbitPrismLeft;
    }

    public ModelPart getOrbitPrismRight() {
        return this.orbitPrismRight;
    }
}
