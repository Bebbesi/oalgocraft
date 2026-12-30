package com.latexcraft.v2.mob.v6.boss.client;

import com.latexcraft.v2.mob.v6.boss.PrismaticGeodeMatriarchEntity;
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
 * MC 26.4 {@link EntityModel} for Boss 8 {@code latexcraft:prismatic_geode_matriarch} (128x128
 * zero-overlap Box UV, zero coplanar Z-fighting, 27 articulated bones, zero per-frame allocations).
 *
 * <p>Hovering crystal-arachnid &amp; seraphic cave queen featuring:
 * <ul>
 *   <li>Faceted obsidian-geode armored thorax, glowing prismatic heart sternum, crystal-ridged
 *       arachnid abdomen, high gothic collar, and crowned 4-eyed head ({@code 4} core bones).</li>
 *   <li>6 articulated 2-segment crystal-arachnid limbs ({@code 12} leg bones).</li>
 *   <li>4 sweeping layered crystalline seraph wings ({@code 4} wing bones).</li>
 *   <li>1 tilted orbital ring bearing 6 orbiting faceted amethyst/rose/cyan prism shards
 *       ({@code 7} orbital bones).</li>
 * </ul>
 */
public final class PrismaticGeodeMatriarchModel extends EntityModel<PrismaticGeodeMatriarchRenderState> {

    public static final ModelLayerLocation LAYER_LOCATION = new ModelLayerLocation(
            Identifier.fromNamespaceAndPath("latexcraft", PrismaticGeodeMatriarchEntity.ENTITY_ID), "main");

    public static final int LEG_COUNT = 6;
    public static final int PRISM_SHARD_COUNT = 6;
    public static final float ORBIT_RADIUS = 16.5F;

    // 6 symmetric crystal-arachnid leg anchors on thorax: (x, y, z, restYaw, restRoll)
    private static final float[][] LEG_ANCHORS = {
            { 5.0F, 1.5F, -2.6F,  0.52F,  0.42F},
            { 5.2F, 2.0F,  0.4F,  0.04F,  0.48F},
            { 5.0F, 2.5F,  3.2F, -0.46F,  0.42F},
            {-5.0F, 1.5F, -2.6F, -0.52F, -0.42F},
            {-5.2F, 2.0F,  0.4F, -0.04F, -0.48F},
            {-5.0F, 2.5F,  3.2F,  0.46F, -0.42F}
    };

    private final ModelPart bodyRoot;
    private final ModelPart geodeAbdomen;
    private final ModelPart head;
    private final ModelPart prismaticCrown;
    private final ModelPart wingUpperLeft;
    private final ModelPart wingUpperRight;
    private final ModelPart wingLowerLeft;
    private final ModelPart wingLowerRight;
    private final ModelPart[] legUppers = new ModelPart[LEG_COUNT];
    private final ModelPart[] legLowers = new ModelPart[LEG_COUNT];
    private final ModelPart prismOrbitRing;
    private final ModelPart[] prismShards = new ModelPart[PRISM_SHARD_COUNT];

    public PrismaticGeodeMatriarchModel(ModelPart root) {
        super(root);
        this.bodyRoot = root.getChild("body_root");
        this.geodeAbdomen = this.bodyRoot.getChild("geode_abdomen");
        this.head = this.bodyRoot.getChild("head");
        this.prismaticCrown = this.head.getChild("prismatic_crown");
        this.wingUpperLeft = this.bodyRoot.getChild("wing_upper_left");
        this.wingUpperRight = this.bodyRoot.getChild("wing_upper_right");
        this.wingLowerLeft = this.bodyRoot.getChild("wing_lower_left");
        this.wingLowerRight = this.bodyRoot.getChild("wing_lower_right");
        this.prismOrbitRing = this.bodyRoot.getChild("prism_orbit_ring");

        for (int i = 0; i < LEG_COUNT; i++) {
            this.legUppers[i] = this.bodyRoot.getChild("leg_" + i + "_upper");
            this.legLowers[i] = this.legUppers[i].getChild("leg_" + i + "_lower");
        }
        for (int i = 0; i < PRISM_SHARD_COUNT; i++) {
            this.prismShards[i] = this.prismOrbitRing.getChild("prism_shard_" + i);
        }
    }

    public static LayerDefinition createBodyLayer() {
        MeshDefinition mesh = new MeshDefinition();
        PartDefinition root = mesh.getRoot();

        // Hovering queen thorax, glowing sternum prism core, high gothic collar & crystalline pauldrons
        PartDefinition bodyRoot = root.addOrReplaceChild(
                "body_root",
                CubeListBuilder.create()
                        .texOffs(0, 0).addBox(-5.0F, -7.0F, -4.0F, 10.0F, 11.0F, 8.0F, CubeDeformation.NONE)
                        .texOffs(38, 0).addBox(-2.0F, -5.0F, -5.2F, 4.0F, 5.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(52, 0).addBox(-6.0F, -12.0F, 2.4F, 12.0F, 6.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(82, 0).addBox(5.0F, -7.5F, -2.5F, 4.0F, 4.0F, 5.0F, CubeDeformation.NONE)
                        .texOffs(102, 0).addBox(-9.0F, -7.5F, -2.5F, 4.0F, 4.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 4.0F, 0.0F));

        // Crystal-arachnid queen geode abdomen with dorsal amethyst crystal cluster & prism tail tip
        bodyRoot.addOrReplaceChild(
                "geode_abdomen",
                CubeListBuilder.create()
                        .texOffs(0, 22).addBox(-6.0F, -1.0F, -2.0F, 12.0F, 10.0F, 12.0F, CubeDeformation.NONE)
                        .texOffs(50, 22).addBox(-3.0F, -6.0F, 1.0F, 6.0F, 5.0F, 8.0F, CubeDeformation.NONE)
                        .texOffs(80, 22).addBox(-3.0F, 1.5F, 10.0F, 6.0F, 5.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, 4.2F, 3.0F, -0.22F, 0.0F, 0.0F));

        // Sculpted 4-eyed obsidian-crystal visage with paired crystalline mandibles
        PartDefinition head = bodyRoot.addOrReplaceChild(
                "head",
                CubeListBuilder.create()
                        .texOffs(0, 46).addBox(-4.0F, -8.0F, -4.0F, 8.0F, 8.0F, 8.0F, CubeDeformation.NONE)
                        .texOffs(34, 46).addBox(1.6F, -2.2F, -5.8F, 2.0F, 3.0F, 3.0F, CubeDeformation.NONE)
                        .texOffs(46, 46).addBox(-3.6F, -2.2F, -5.8F, 2.0F, 3.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -7.8F, -0.5F));

        // Towering prismatic amethyst crown atop head
        head.addOrReplaceChild(
                "prismatic_crown",
                CubeListBuilder.create()
                        .texOffs(58, 46).addBox(-4.0F, -2.0F, -4.0F, 8.0F, 2.0F, 8.0F, CubeDeformation.NONE)
                        .texOffs(92, 46).addBox(-1.0F, -9.0F, -1.0F, 2.0F, 7.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(102, 46).addBox(2.5F, -7.0F, -1.0F, 2.0F, 5.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(112, 46).addBox(-4.5F, -7.0F, -1.0F, 2.0F, 5.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -8.0F, 0.0F));

        // 4 Swept layered crystalline seraph wings
        bodyRoot.addOrReplaceChild(
                "wing_upper_left",
                CubeListBuilder.create()
                        .texOffs(0, 66).addBox(0.0F, -4.0F, -0.5F, 16.0F, 7.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(4.5F, -5.5F, 3.2F, 0.14F, -0.32F, -0.26F));

        bodyRoot.addOrReplaceChild(
                "wing_upper_right",
                CubeListBuilder.create()
                        .texOffs(36, 66).addBox(-16.0F, -4.0F, -0.5F, 16.0F, 7.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-4.5F, -5.5F, 3.2F, 0.14F, 0.32F, 0.26F));

        bodyRoot.addOrReplaceChild(
                "wing_lower_left",
                CubeListBuilder.create()
                        .texOffs(72, 66).addBox(0.0F, -2.5F, -0.5F, 12.0F, 5.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(4.2F, -0.6F, 3.4F, 0.08F, -0.44F, 0.22F));

        bodyRoot.addOrReplaceChild(
                "wing_lower_right",
                CubeListBuilder.create()
                        .texOffs(100, 66).addBox(-12.0F, -2.5F, -0.5F, 12.0F, 5.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-4.2F, -0.6F, 3.4F, 0.08F, 0.44F, -0.22F));

        // 6 Articulated 2-segment crystal-arachnid limbs (12 leg bones!)
        for (int i = 0; i < LEG_COUNT; i++) {
            boolean leftSide = i < 3;
            int row = leftSide ? 76 : 82;
            int col = (i % 3) * 26;
            float[] a = LEG_ANCHORS[i];
            float boxX = leftSide ? 0.0F : -10.0F;
            float kneeX = leftSide ? 9.6F : -9.6F;
            float kneeRoll = leftSide ? 0.34F : -0.34F;

            PartDefinition upper = bodyRoot.addOrReplaceChild(
                    "leg_" + i + "_upper",
                    CubeListBuilder.create()
                            .texOffs(col, row).addBox(boxX, -1.0F, -1.0F, 10.0F, 2.0F, 2.0F, CubeDeformation.NONE),
                    PartPose.offsetAndRotation(a[0], a[1], a[2], 0.0F, a[3], a[4]));

            upper.addOrReplaceChild(
                    "leg_" + i + "_lower",
                    CubeListBuilder.create()
                            .texOffs(i * 10, 90).addBox(-1.0F, 0.0F, -1.0F, 2.0F, 12.0F, 2.0F, CubeDeformation.NONE),
                    PartPose.offsetAndRotation(kneeX, 0.0F, 0.0F, 0.0F, 0.0F, kneeRoll));
        }

        // Tilted celestial orbital ring bearing 6 faceted orbiting amethyst prism shards (7 bones!)
        PartDefinition orbitRing = bodyRoot.addOrReplaceChild(
                "prism_orbit_ring",
                CubeListBuilder.create(),
                PartPose.offsetAndRotation(0.0F, -2.5F, 0.0F, 0.18F, 0.0F, 0.08F));

        for (int i = 0; i < PRISM_SHARD_COUNT; i++) {
            float angle = (float) ((Math.PI * 2.0 * i) / PRISM_SHARD_COUNT);
            float sx = Mth.cos(angle) * ORBIT_RADIUS;
            float sz = Mth.sin(angle) * ORBIT_RADIUS;
            orbitRing.addOrReplaceChild(
                    "prism_shard_" + i,
                    CubeListBuilder.create()
                            .texOffs(i * 14, 108).addBox(-1.5F, -3.5F, -1.5F, 3.0F, 7.0F, 3.0F, CubeDeformation.NONE)
                            .texOffs(i * 10, 120).addBox(-1.0F, -6.5F, -1.0F, 2.0F, 3.0F, 2.0F, CubeDeformation.NONE),
                    PartPose.offsetAndRotation(sx, 0.0F, sz, 0.0F, -angle, 0.15F));
        }

        return LayerDefinition.create(mesh, 128, 128);
    }

    @Override
    public void setupAnim(PrismaticGeodeMatriarchRenderState state) {
        super.setupAnim(state);
        this.resetPose();

        float age = Float.isFinite(state.ageInTicks) ? state.ageInTicks : 0.0F;
        float walkPos = Float.isFinite(state.walkAnimationPos) ? state.walkAnimationPos : 0.0F;
        float walkSpeed = Float.isFinite(state.walkAnimationSpeed)
                ? Math.clamp(state.walkAnimationSpeed, 0.0F, 1.5F) : 0.0F;
        float windup = Float.isFinite(state.windupProgress) ? Math.clamp(state.windupProgress, 0.0F, 1.0F) : 0.0F;
        float spike = Float.isFinite(state.spikeProgress) ? Math.clamp(state.spikeProgress, 0.0F, 1.0F) : 0.0F;
        float beam = Float.isFinite(state.beamProgress) ? Math.clamp(state.beamProgress, 0.0F, 1.0F) : 0.0F;
        float nova = Float.isFinite(state.novaProgress) ? Math.clamp(state.novaProgress, 0.0F, 1.0F) : 0.0F;
        float roar = Float.isFinite(state.roarProgress) ? Math.clamp(state.roarProgress, 0.0F, 1.0F) : 0.0F;
        float deathFactor = (Float.isFinite(state.deathTime) && state.deathTime > 0.0F)
                ? Math.clamp(state.deathTime / 20.0F, 0.0F, 1.0F) : 0.0F;
        float alive = 1.0F - deathFactor;

        float phaseSpeed = state.phase2Ascendant ? 1.65F : 1.0F;
        float spikeArc = Mth.sin(spike * Mth.PI) * alive;
        float beamArc = Mth.sin(beam * Mth.PI) * alive;
        float novaArc = Mth.sin(nova * Mth.PI) * alive;
        float roarArc = Mth.sin(roar * Mth.PI) * alive;

        // Hovering levitation & combat posture lean
        this.bodyRoot.y += (Mth.sin(age * 0.11F * phaseSpeed) * 1.15F - roarArc * 1.8F - novaArc * 1.4F) * alive;
        this.bodyRoot.xRot = (walkSpeed * 0.08F - roarArc * 0.22F + spikeArc * 0.16F) * alive;
        this.bodyRoot.zRot = Mth.sin(age * 0.07F) * 0.04F * alive;

        // Abdomen subtle crystalline breathing pulse
        this.geodeAbdomen.xRot += (Mth.sin(age * 0.14F * phaseSpeed) * 0.09F - novaArc * 0.28F) * alive;

        // Head look & prismatic crown resonance
        float headYaw = Float.isFinite(state.yRot) ? Math.clamp(state.yRot, -48.0F, 48.0F) * Mth.DEG_TO_RAD : 0.0F;
        float headPitch = Float.isFinite(state.xRot) ? Math.clamp(state.xRot, -30.0F, 30.0F) * Mth.DEG_TO_RAD : 0.0F;
        this.head.yRot = headYaw * alive;
        this.head.xRot = (headPitch - roarArc * 0.24F) * alive;
        this.prismaticCrown.y -= (Mth.sin(age * 0.18F * phaseSpeed) * 0.35F + windup * 0.85F) * alive;

        // 4 Layered crystalline seraph wings flapping & flaring during attacks
        float wingBeat = Mth.sin(age * 0.20F * phaseSpeed) * (0.28F + walkSpeed * 0.12F) * alive;
        float wingFlare = (windup * 0.42F + beamArc * 0.48F + novaArc * 0.55F + roarArc * 0.62F) * alive;
        this.wingUpperLeft.yRot -= (wingBeat + wingFlare);
        this.wingUpperRight.yRot += (wingBeat + wingFlare);
        this.wingUpperLeft.zRot -= wingFlare * 0.35F;
        this.wingUpperRight.zRot += wingFlare * 0.35F;

        float lowerBeat = Mth.sin(age * 0.20F * phaseSpeed - 0.65F) * 0.24F * alive;
        this.wingLowerLeft.yRot -= (lowerBeat + wingFlare * 0.75F);
        this.wingLowerRight.yRot += (lowerBeat + wingFlare * 0.75F);

        // 6 Articulated 2-segment crystal-arachnid limbs with alternating hover/skitter gait
        for (int i = 0; i < LEG_COUNT; i++) {
            boolean leftSide = i < 3;
            float sideSign = leftSide ? 1.0F : -1.0F;
            float phaseOffset = (i % 3) * 1.15F + (leftSide ? 0.0F : Mth.PI);
            float gait = Mth.sin(walkPos * 0.70F + phaseOffset) * (0.22F * walkSpeed + 0.07F) * alive;
            float hoverCurl = Mth.cos(age * 0.12F * phaseSpeed + phaseOffset) * 0.10F * alive;
            float combatLift = (spikeArc * 0.42F + novaArc * 0.35F) * alive;

            this.legUppers[i].yRot += gait * sideSign;
            this.legUppers[i].zRot += sideSign * (hoverCurl - combatLift);
            this.legLowers[i].zRot += sideSign * (combatLift * 0.65F - hoverCurl * 0.85F);
        }

        // Orbiting amethyst prism shard ring rotation + individual shard harmonic bob & attack flare
        float spinRate = (state.beamTelegraphing ? 0.14F : 0.065F) * phaseSpeed;
        this.prismOrbitRing.yRot = age * spinRate * alive;
        this.prismOrbitRing.xRot += Mth.sin(age * 0.08F) * 0.10F * alive;

        float radialScale = 1.0F + (novaArc * 0.42F + windup * 0.18F - (state.beamTelegraphing ? 0.14F : 0.0F)) * alive;
        for (int i = 0; i < PRISM_SHARD_COUNT; i++) {
            ModelPart shard = this.prismShards[i];
            float baseAngle = (float) ((Math.PI * 2.0 * i) / PRISM_SHARD_COUNT);
            float r = ORBIT_RADIUS * radialScale;
            shard.x = Mth.cos(baseAngle) * r;
            shard.z = Mth.sin(baseAngle) * r;
            shard.y = Mth.sin(age * 0.18F * phaseSpeed + i * 1.05F) * 1.85F * alive;
            shard.xRot = Mth.sin(age * 0.15F + i) * 0.28F * alive;
            shard.zRot = (0.15F + Mth.cos(age * 0.14F + i * 0.8F) * 0.22F) * alive;
        }
    }

    // Read-only bone accessors for standalone JUnit animation verification
    public ModelPart getBodyRoot() {
        return bodyRoot;
    }

    public ModelPart getGeodeAbdomen() {
        return geodeAbdomen;
    }

    public ModelPart getHead() {
        return head;
    }

    public ModelPart getPrismaticCrown() {
        return prismaticCrown;
    }

    public ModelPart getWingUpperLeft() {
        return wingUpperLeft;
    }

    public ModelPart getWingUpperRight() {
        return wingUpperRight;
    }

    public ModelPart getLegUpper(int index) {
        return legUppers[index];
    }

    public ModelPart getLegLower(int index) {
        return legLowers[index];
    }

    public ModelPart getPrismOrbitRing() {
        return prismOrbitRing;
    }

    public ModelPart getPrismShard(int index) {
        return prismShards[index];
    }
}
