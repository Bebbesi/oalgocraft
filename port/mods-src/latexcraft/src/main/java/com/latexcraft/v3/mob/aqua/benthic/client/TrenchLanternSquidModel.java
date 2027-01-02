package com.latexcraft.v3.mob.aqua.benthic.client;

import com.latexcraft.v3.mob.aqua.benthic.TrenchLanternSquidEntity;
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
 * Articulated MC 26.4 {@link EntityModel} for {@code latexcraft:v3_trench_lantern_squid}
 * (128x128 strict non-overlapping Box-UV, 34 cubes, 0 per-frame allocations).
 *
 * <p>Sculpted torpedo mantle with dorsal photophore crest, ventral jet-propulsion siphon, twin
 * sweeping lateral hydrofoil fins, bulbous cephalopod head with oversized abyssal eyes, and
 * 8 articulated 2-segment tentacles tipped with glowing lantern photophore bulbs.
 */
public final class TrenchLanternSquidModel extends EntityModel<TrenchLanternSquidRenderState> {

    public static final ModelLayerLocation LAYER_LOCATION = new ModelLayerLocation(
            Identifier.fromNamespaceAndPath("latexcraft", TrenchLanternSquidEntity.ENTITY_ID), "main");

    public static final Identifier TEXTURE_LOCATION = Identifier.fromNamespaceAndPath(
            "latexcraft", "textures/entity/v3/" + TrenchLanternSquidEntity.ENTITY_ID + ".png");

    public static final Identifier EMISSIVE_TEXTURE_LOCATION = Identifier.fromNamespaceAndPath(
            "latexcraft", "textures/entity/v3/" + TrenchLanternSquidEntity.ENTITY_ID + "_emissive.png");

    public static final int TENTACLE_COUNT = 8;

    // 8-point radial crown around front head: (x, y, restYaw, restPitch)
    private static final float[][] TENTACLE_ANCHORS = {
            { 2.2F, -1.8F, -0.26F, -0.24F},
            { 2.8F, -0.4F, -0.34F, -0.05F},
            { 2.4F,  1.2F, -0.28F,  0.16F},
            { 1.1F,  2.2F, -0.14F,  0.28F},
            {-1.1F,  2.2F,  0.14F,  0.28F},
            {-2.4F,  1.2F,  0.28F,  0.16F},
            {-2.8F, -0.4F,  0.34F, -0.05F},
            {-2.2F, -1.8F,  0.26F, -0.24F}
    };

    private static final int[][] BASE_UVS = {
            {0, 32}, {17, 32}, {34, 32}, {51, 32}, {68, 32}, {85, 32}, {102, 32}, {0, 42}
    };
    private static final int[][] TIP_UVS = {
            {20, 42}, {33, 42}, {46, 42}, {59, 42}, {72, 42}, {85, 42}, {98, 42}, {111, 42}
    };
    private static final int[][] PHOTOPHORE_UVS = {
            {0, 52}, {10, 52}, {20, 52}, {30, 52}, {40, 52}, {50, 52}, {60, 52}, {70, 52}
    };

    private final ModelPart body;
    private final ModelPart finLeft;
    private final ModelPart finRight;
    private final ModelPart head;
    private final ModelPart[] tentacleBases = new ModelPart[TENTACLE_COUNT];
    private final ModelPart[] tentacleTips = new ModelPart[TENTACLE_COUNT];
    private final ModelPart[] photophores = new ModelPart[TENTACLE_COUNT];

    public TrenchLanternSquidModel(ModelPart root) {
        super(root);
        this.body = root.getChild("body");
        this.finLeft = this.body.getChild("fin_left");
        this.finRight = this.body.getChild("fin_right");
        this.head = this.body.getChild("head");
        for (int i = 0; i < TENTACLE_COUNT; i++) {
            this.tentacleBases[i] = this.head.getChild("tentacle_" + i);
            this.tentacleTips[i] = this.tentacleBases[i].getChild("tentacle_tip_" + i);
            this.photophores[i] = this.tentacleTips[i].getChild("photophore_" + i);
        }
    }

    public static LayerDefinition createBodyLayer() {
        MeshDefinition mesh = new MeshDefinition();
        PartDefinition root = mesh.getRoot();

        // Sculpted 3-tier glossy-obsidian mantle cone + glowing dorsal lantern crest + ventral siphon
        PartDefinition body = root.addOrReplaceChild(
                "body",
                CubeListBuilder.create()
                        .texOffs(0, 0).addBox(-4.0F, -4.0F, -2.0F, 8.0F, 8.0F, 10.0F, CubeDeformation.NONE)
                        .texOffs(38, 0).addBox(-3.0F, -3.0F, 8.0F, 6.0F, 6.0F, 6.0F, CubeDeformation.NONE)
                        .texOffs(64, 0).addBox(-1.5F, -1.5F, 14.0F, 3.0F, 3.0F, 4.0F, CubeDeformation.NONE)
                        .texOffs(80, 0).addBox(-1.0F, -6.0F, -1.0F, 2.0F, 2.0F, 9.0F, CubeDeformation.NONE)
                        .texOffs(104, 0).addBox(-1.5F, 4.0F, -2.0F, 3.0F, 2.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 15.0F, 0.0F));

        // Twin broad hydrofoil lateral mantle fins
        body.addOrReplaceChild(
                "fin_left",
                CubeListBuilder.create()
                        .texOffs(0, 20).addBox(0.0F, -0.5F, -4.0F, 7.0F, 1.0F, 8.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(4.0F, -1.0F, 7.5F, 0.0F, -0.18F, -0.10F));

        body.addOrReplaceChild(
                "fin_right",
                CubeListBuilder.create()
                        .texOffs(32, 20).addBox(-7.0F, -0.5F, -4.0F, 7.0F, 1.0F, 8.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-4.0F, -1.0F, 7.5F, 0.0F, 0.18F, 0.10F));

        // Cephalopod head + twin oversized bioluminescent deep-trench eyes
        PartDefinition head = body.addOrReplaceChild(
                "head",
                CubeListBuilder.create()
                        .texOffs(64, 14).addBox(-3.5F, -3.0F, -6.0F, 7.0F, 6.0F, 6.0F, CubeDeformation.NONE)
                        .texOffs(92, 14).addBox(3.5F, -1.5F, -4.5F, 2.0F, 3.0F, 3.0F, CubeDeformation.NONE)
                        .texOffs(104, 14).addBox(-5.5F, -1.5F, -4.5F, 2.0F, 3.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.2F, -2.0F));

        // 8 articulated 2-segment tentacles, each tipped with a glowing lantern photophore bulb
        for (int i = 0; i < TENTACLE_COUNT; i++) {
            float[] a = TENTACLE_ANCHORS[i];
            PartDefinition base = head.addOrReplaceChild(
                    "tentacle_" + i,
                    CubeListBuilder.create()
                            .texOffs(BASE_UVS[i][0], BASE_UVS[i][1])
                            .addBox(-1.0F, -1.0F, -6.0F, 2.0F, 2.0F, 6.0F, CubeDeformation.NONE),
                    PartPose.offsetAndRotation(a[0], a[1], -6.0F, a[3], a[2], 0.0F));

            PartDefinition tip = base.addOrReplaceChild(
                    "tentacle_tip_" + i,
                    CubeListBuilder.create()
                            .texOffs(TIP_UVS[i][0], TIP_UVS[i][1])
                            .addBox(-0.5F, -0.5F, -5.0F, 1.0F, 1.0F, 5.0F, CubeDeformation.NONE),
                    PartPose.offset(0.0F, 0.0F, -6.0F));

            tip.addOrReplaceChild(
                    "photophore_" + i,
                    CubeListBuilder.create()
                            .texOffs(PHOTOPHORE_UVS[i][0], PHOTOPHORE_UVS[i][1])
                            .addBox(-1.0F, -1.0F, -2.0F, 2.0F, 2.0F, 2.0F, CubeDeformation.NONE),
                    PartPose.offset(0.0F, 0.0F, -5.0F));
        }

        return LayerDefinition.create(mesh, 128, 128);
    }

    @Override
    public void setupAnim(TrenchLanternSquidRenderState state) {
        super.setupAnim(state);
        this.resetPose();

        float age = Float.isFinite(state.ageInTicks) ? state.ageInTicks : 0.0F;
        float jetPulse = Float.isFinite(state.jetPulse) ? Math.clamp(state.jetPulse, 0.0F, 1.0F) : 0.0F;
        float safePitch = Float.isFinite(state.verticalPitch) ? Math.clamp(state.verticalPitch, -0.45F, 0.45F) : 0.0F;
        float deathFactor = (Float.isFinite(state.deathTime) && state.deathTime > 0.0F)
                ? Math.clamp(state.deathTime / 18.0F, 0.0F, 1.0F) : 0.0F;
        float aliveScale = 1.0F - deathFactor;

        float waveSpeed = state.startled ? 0.42F : 0.20F;
        float phase = age * waveSpeed;

        // Buoyant deep-trench hover + rhythmic jet propulsion surge
        this.body.y += (Mth.sin(age * 0.13F) * 0.90F - jetPulse * 0.55F) * aliveScale;
        this.body.xRot = (safePitch + Mth.sin(age * 0.13F - 0.5F) * 0.10F - jetPulse * 0.18F) * aliveScale;
        this.body.zRot = Mth.cos(age * 0.09F) * 0.07F * aliveScale;

        // Sweeping hydrofoil lateral fins beat during jet bursts
        float finBeat = (Mth.sin(age * 0.24F) * 0.22F + jetPulse * 0.34F) * aliveScale;
        this.finLeft.zRot += finBeat;
        this.finRight.zRot -= finBeat;

        // Subtle head compression into mantle during siphon jet thrust
        this.head.z += (jetPulse * 0.55F + (state.startled ? 0.45F : 0.0F)) * aliveScale;

        // 8 phase-staggered tentacles + lantern photophore tips
        float streamline = jetPulse * 0.46F + (state.startled ? 0.24F : 0.0F);
        for (int i = 0; i < TENTACLE_COUNT; i++) {
            float tPhase = phase + i * (Mth.TWO_PI / TENTACLE_COUNT);
            float sideSign = (i < 4) ? -1.0F : 1.0F;

            this.tentacleBases[i].xRot += (Mth.sin(tPhase) * 0.22F - TENTACLE_ANCHORS[i][3] * streamline) * aliveScale;
            this.tentacleBases[i].yRot += (Mth.cos(tPhase * 0.85F) * 0.18F - TENTACLE_ANCHORS[i][2] * streamline) * aliveScale;

            this.tentacleTips[i].xRot = Mth.sin(tPhase - 0.95F) * 0.34F * aliveScale;
            this.tentacleTips[i].yRot = (Mth.cos(tPhase - 0.95F) * 0.24F + sideSign * 0.05F) * aliveScale;

            // Photophore lanterns sway gently at tentacle tips
            this.photophores[i].xRot = Mth.sin(tPhase - 1.6F) * 0.18F * aliveScale;
        }

        if (deathFactor > 0.001F) {
            float ease = deathFactor * deathFactor * (3.0F - 2.0F * deathFactor);
            this.body.zRot += Mth.HALF_PI * ease;
            this.body.y += 3.2F * ease;
        }
    }

    public ModelPart getTentacleBase(int index) {
        return this.tentacleBases[index];
    }

    public ModelPart getTentacleTip(int index) {
        return this.tentacleTips[index];
    }

    public ModelPart getPhotophore(int index) {
        return this.photophores[index];
    }
}
