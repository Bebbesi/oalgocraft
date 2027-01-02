package com.latexcraft.v3.mob.volcanic.client;

import com.latexcraft.v3.mob.volcanic.VolcanicImmunityHelper;
import com.latexcraft.v3.mob.volcanic.VolcanicMobsIds;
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
 * Bespoke MC 26.4 {@link EntityModel} for {@code latexcraft:v3_cinder_ember_wisp} (64x64
 * zero-overlap Box-UV, 12 cubes).
 *
 * <p>Floating volcanic spark-latex sprite featuring a hooded glossy obsidian cowl over an
 * incandescent cinder heart, swept flame-ribbon wings, trailing ember-ash wisp tail, and 3
 * counter-orbiting volcanic crystal shards.
 */
public final class CinderEmberWispModel extends EntityModel<CinderEmberWispRenderState> {

    public static final ModelLayerLocation LAYER_LOCATION =
            new ModelLayerLocation(VolcanicMobsIds.id(VolcanicMobsIds.V3_CINDER_EMBER_WISP), "main");

    public static final Identifier TEXTURE_LOCATION =
            VolcanicMobsIds.id("textures/entity/v3/" + VolcanicMobsIds.V3_CINDER_EMBER_WISP + ".png");

    public static final Identifier EMISSIVE_TEXTURE_LOCATION =
            VolcanicMobsIds.id("textures/entity/v3/" + VolcanicMobsIds.V3_CINDER_EMBER_WISP + "_emissive.png");

    private final ModelPart rootPart;
    private final ModelPart core;
    private final ModelPart wingLeft;
    private final ModelPart wingRight;
    private final ModelPart tail;
    private final ModelPart orbitRing;
    private final ModelPart shard1;
    private final ModelPart shard2;
    private final ModelPart shard3;

    public CinderEmberWispModel(ModelPart root) {
        super(root);
        this.rootPart = root.getChild("root");
        this.core = this.rootPart.getChild("core");
        this.wingLeft = this.core.getChild("wing_left");
        this.wingRight = this.core.getChild("wing_right");
        this.tail = this.core.getChild("tail");
        this.orbitRing = this.rootPart.getChild("orbit_ring");
        this.shard1 = this.orbitRing.getChild("shard_1");
        this.shard2 = this.orbitRing.getChild("shard_2");
        this.shard3 = this.orbitRing.getChild("shard_3");
    }

    public static LayerDefinition createBodyLayer() {
        MeshDefinition mesh = new MeshDefinition();
        PartDefinition rootDef = mesh.getRoot();

        PartDefinition root = rootDef.addOrReplaceChild(
                "root", CubeListBuilder.create(), PartPose.offset(0.0F, 14.0F, 0.0F));

        PartDefinition core = root.addOrReplaceChild(
                "core",
                CubeListBuilder.create()
                        .texOffs(0, 0).addBox(-3.0F, -3.0F, -3.0F, 6.0F, 6.0F, 6.0F, CubeDeformation.NONE)
                        .texOffs(24, 0).addBox(-4.0F, -5.5F, -3.5F, 8.0F, 5.0F, 7.0F, CubeDeformation.NONE)
                        .texOffs(0, 12).addBox(-2.0F, -9.5F, -2.0F, 4.0F, 4.0F, 4.0F, CubeDeformation.NONE)
                        .texOffs(54, 0).addBox(-2.5F, -2.0F, -3.6F, 2.0F, 2.0F, 1.0F, CubeDeformation.NONE)
                        .texOffs(54, 4).addBox(0.5F, -2.0F, -3.6F, 2.0F, 2.0F, 1.0F, CubeDeformation.NONE),
                PartPose.ZERO
        );

        core.addOrReplaceChild(
                "wing_left",
                CubeListBuilder.create()
                        .texOffs(16, 12).addBox(0.0F, -3.0F, -0.5F, 8.0F, 5.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(3.5F, -1.5F, 0.5F, 0.0F, -0.25F, -0.15F)
        );

        core.addOrReplaceChild(
                "wing_right",
                CubeListBuilder.create()
                        .texOffs(34, 12).addBox(-8.0F, -3.0F, -0.5F, 8.0F, 5.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-3.5F, -1.5F, 0.5F, 0.0F, 0.25F, 0.15F)
        );

        core.addOrReplaceChild(
                "tail",
                CubeListBuilder.create()
                        .texOffs(0, 20).addBox(-2.0F, 0.0F, -1.5F, 4.0F, 5.0F, 3.0F, CubeDeformation.NONE)
                        .texOffs(14, 20).addBox(-1.0F, 5.0F, -1.0F, 2.0F, 4.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, 3.0F, 0.5F, 0.22F, 0.0F, 0.0F)
        );

        PartDefinition orbitRing = root.addOrReplaceChild(
                "orbit_ring", CubeListBuilder.create(), PartPose.ZERO);

        orbitRing.addOrReplaceChild(
                "shard_1",
                CubeListBuilder.create()
                        .texOffs(22, 20).addBox(-1.0F, -2.5F, -1.0F, 2.0F, 5.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offset(7.5F, -1.5F, 0.0F)
        );
        orbitRing.addOrReplaceChild(
                "shard_2",
                CubeListBuilder.create()
                        .texOffs(30, 20).addBox(-1.0F, -2.5F, -1.0F, 2.0F, 5.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offset(-4.0F, 1.0F, 6.5F)
        );
        orbitRing.addOrReplaceChild(
                "shard_3",
                CubeListBuilder.create()
                        .texOffs(38, 20).addBox(-1.0F, -2.5F, -1.0F, 2.0F, 5.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offset(-4.0F, -0.5F, -6.5F)
        );

        return LayerDefinition.create(mesh, 64, 64);
    }

    @Override
    public void setupAnim(CinderEmberWispRenderState state) {
        super.setupAnim(state);
        this.resetPose();

        float age = Float.isFinite(state.ageInTicks) ? state.ageInTicks : 0.0F;
        float headYaw = Float.isFinite(state.yRot) ? Math.clamp(state.yRot, -55.0F, 55.0F) * Mth.DEG_TO_RAD : 0.0F;
        float headPitch = Float.isFinite(state.xRot) ? Math.clamp(state.xRot, -35.0F, 35.0F) * Mth.DEG_TO_RAD : 0.0F;

        this.rootPart.y += VolcanicImmunityHelper.computeWispHoverOffset(age, state.darting);
        this.core.yRot = headYaw * 0.65F;
        this.core.xRot = headPitch * 0.55F + (state.darting ? 0.32F : 0.06F);

        float flapRate = state.darting ? 0.68F : 0.28F;
        float flapAmp = state.darting ? 0.58F : 0.32F;
        float flap = Mth.sin(age * flapRate) * flapAmp;
        this.wingLeft.yRot -= flap;
        this.wingRight.yRot += flap;
        this.wingLeft.zRot += flap * 0.45F;
        this.wingRight.zRot -= flap * 0.45F;

        this.tail.xRot += (state.darting ? 0.42F : 0.14F) + Mth.sin(age * 0.26F) * 0.16F;

        // Orbiting obsidian-ember shards
        float orbitSpeed = state.darting ? 0.20F : 0.09F;
        this.orbitRing.yRot = age * orbitSpeed;
        this.orbitRing.xRot = Mth.sin(age * 0.07F) * 0.22F;
        this.shard1.y += Mth.sin(age * 0.22F) * 0.85F;
        this.shard2.y += Mth.sin(age * 0.22F + 2.09F) * 0.85F;
        this.shard3.y += Mth.sin(age * 0.22F + 4.19F) * 0.85F;
    }
}
