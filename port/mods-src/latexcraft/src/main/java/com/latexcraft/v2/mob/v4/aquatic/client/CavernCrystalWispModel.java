package com.latexcraft.v2.mob.v4.aquatic.client;

import net.minecraft.client.model.EntityModel;
import net.minecraft.client.model.geom.ModelLayerLocation;
import net.minecraft.client.model.geom.ModelPart;
import net.minecraft.client.model.geom.PartPose;
import net.minecraft.client.model.geom.builders.CubeDeformation;
import net.minecraft.client.model.geom.builders.CubeListBuilder;
import net.minecraft.client.model.geom.builders.LayerDefinition;
import net.minecraft.client.model.geom.builders.MeshDefinition;
import net.minecraft.client.model.geom.builders.PartDefinition;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.resources.Identifier;
import net.minecraft.util.Mth;

/**
 * MC 26.4 translucent crystal lantern wisp model for {@code latexcraft:cavern_crystal_wisp}
 * (64x64 non-overlapping Box UV, zero Z-fighting, zero per-frame allocations).
 *
 * <p>Features a faceted translucent violet-cyan lantern core with crown spire, hanging crystal
 * pendant, twin crystal lantern wings, a 4-shard orbiting crystal halo, and a counter-rotating
 * upper twin-spark crown.
 */
public class CavernCrystalWispModel extends EntityModel<CavernCrystalWispRenderState> {

    public static final ModelLayerLocation LAYER_LOCATION =
            new ModelLayerLocation(Identifier.fromNamespaceAndPath("latexcraft", "cavern_crystal_wisp"), "main");
    public static final Identifier TEXTURE_LOCATION =
            Identifier.fromNamespaceAndPath("latexcraft", "textures/entity/v4/cavern_crystal_wisp.png");
    public static final Identifier EMISSIVE_TEXTURE_LOCATION =
            Identifier.fromNamespaceAndPath("latexcraft", "textures/entity/v4/cavern_crystal_wisp_emissive.png");

    private final ModelPart core;
    private final ModelPart wingLeft;
    private final ModelPart wingRight;
    private final ModelPart orbitRing;
    private final ModelPart shard0;
    private final ModelPart shard1;
    private final ModelPart shard2;
    private final ModelPart shard3;
    private final ModelPart upperOrbit;

    public CavernCrystalWispModel(ModelPart root) {
        super(root, RenderTypes::entityTranslucent);
        this.core = root.getChild("core");
        this.wingLeft = this.core.getChild("wing_left");
        this.wingRight = this.core.getChild("wing_right");
        this.orbitRing = this.core.getChild("orbit_ring");
        this.shard0 = this.orbitRing.getChild("shard_0");
        this.shard1 = this.orbitRing.getChild("shard_1");
        this.shard2 = this.orbitRing.getChild("shard_2");
        this.shard3 = this.orbitRing.getChild("shard_3");
        this.upperOrbit = this.core.getChild("upper_orbit");
    }

    public static LayerDefinition createBodyLayer() {
        MeshDefinition mesh = new MeshDefinition();
        PartDefinition root = mesh.getRoot();

        // Floating translucent crystal lantern core + crown spire + lower pendant (0 coplanar overlap)
        PartDefinition core = root.addOrReplaceChild(
                "core",
                CubeListBuilder.create()
                        .texOffs(0, 0).addBox(-2.5F, -3.0F, -2.5F, 5.0F, 6.0F, 5.0F, CubeDeformation.NONE)
                        .texOffs(20, 0).addBox(-1.5F, -7.0F, -1.5F, 3.0F, 4.0F, 3.0F, CubeDeformation.NONE)
                        .texOffs(32, 0).addBox(-1.5F, 3.0F, -1.5F, 3.0F, 4.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 15.0F, 0.0F));

        // Delicate fluttering side crystal lantern fins
        core.addOrReplaceChild(
                "wing_left",
                CubeListBuilder.create()
                        .texOffs(44, 0).addBox(0.0F, -2.0F, -1.5F, 1.0F, 4.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(3.0F, -0.5F, 0.0F, 0.0F, 0.0F, 0.28F));

        core.addOrReplaceChild(
                "wing_right",
                CubeListBuilder.create()
                        .texOffs(44, 0).addBox(-1.0F, -2.0F, -1.5F, 1.0F, 4.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-3.0F, -0.5F, 0.0F, 0.0F, 0.0F, -0.28F));

        // 4 orbiting faceted violet/cyan shards around the lantern core
        PartDefinition orbitRing = core.addOrReplaceChild(
                "orbit_ring",
                CubeListBuilder.create(),
                PartPose.ZERO);

        orbitRing.addOrReplaceChild(
                "shard_0",
                CubeListBuilder.create()
                        .texOffs(0, 12).addBox(-1.0F, -2.0F, -1.0F, 2.0F, 4.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(6.2F, -0.5F, 0.0F, 0.15F, 0.0F, 0.24F));

        orbitRing.addOrReplaceChild(
                "shard_1",
                CubeListBuilder.create()
                        .texOffs(8, 12).addBox(-1.0F, -2.0F, -1.0F, 2.0F, 4.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-6.2F, 0.5F, 0.0F, -0.15F, 0.0F, -0.24F));

        orbitRing.addOrReplaceChild(
                "shard_2",
                CubeListBuilder.create()
                        .texOffs(16, 12).addBox(-1.0F, -2.0F, -1.0F, 2.0F, 4.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, 0.3F, 6.2F, 0.24F, 0.0F, -0.15F));

        orbitRing.addOrReplaceChild(
                "shard_3",
                CubeListBuilder.create()
                        .texOffs(24, 12).addBox(-1.0F, -2.0F, -1.0F, 2.0F, 4.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, -0.3F, -6.2F, -0.24F, 0.0F, 0.15F));

        // Counter-rotating upper twin crystal spark halo
        PartDefinition upperOrbit = core.addOrReplaceChild(
                "upper_orbit",
                CubeListBuilder.create(),
                PartPose.offset(0.0F, -4.8F, 0.0F));

        upperOrbit.addOrReplaceChild(
                "sat_a",
                CubeListBuilder.create()
                        .texOffs(32, 12).addBox(-0.5F, -1.0F, -0.5F, 1.0F, 2.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offset(4.2F, 0.0F, 0.0F));

        upperOrbit.addOrReplaceChild(
                "sat_b",
                CubeListBuilder.create()
                        .texOffs(32, 12).addBox(-0.5F, -1.0F, -0.5F, 1.0F, 2.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offset(-4.2F, 0.0F, 0.0F));

        return LayerDefinition.create(mesh, 64, 64);
    }

    @Override
    public void setupAnim(CavernCrystalWispRenderState state) {
        super.setupAnim(state);
        this.resetPose();

        float age = Float.isFinite(state.ageInTicks) ? state.ageInTicks : 0.0F;
        float speed = Float.isFinite(state.driftSpeed) ? Math.clamp(state.driftSpeed, 0.0F, 2.0F) : 0.0F;
        float deathFactor = state.deathTime > 0.0F ? Math.clamp(state.deathTime / 18.0F, 0.0F, 1.0F) : 0.0F;
        float alive = 1.0F - deathFactor;

        float orbitRate = (state.excited ? 0.11F : 0.055F) + speed * 0.03F;
        float hoverBob = Mth.sin(age * 0.10F) * 1.15F * alive;
        float driftTilt = Math.min(0.28F, speed * 0.16F) * alive;

        this.core.y += hoverBob + deathFactor * 5.0F;
        this.core.xRot += driftTilt;
        this.core.zRot += Mth.cos(age * 0.08F) * 0.06F * alive;

        // Delicate crystal wing shimmer
        float wingBeat = Mth.sin(age * (state.excited ? 0.36F : 0.18F)) * 0.22F * alive;
        this.wingLeft.zRot += wingBeat;
        this.wingRight.zRot -= wingBeat;

        // Serene dual counter-rotating shard orbits with individual bob & tumble
        this.orbitRing.yRot = age * orbitRate * alive;
        this.orbitRing.xRot = Mth.sin(age * 0.05F) * 0.18F * alive;
        this.orbitRing.zRot = Mth.cos(age * 0.045F) * 0.14F * alive;

        this.shard0.y += Mth.sin(age * 0.16F) * 0.75F * alive;
        this.shard1.y += Mth.sin(age * 0.16F + Mth.HALF_PI) * 0.75F * alive;
        this.shard2.y += Mth.sin(age * 0.16F + Mth.PI) * 0.75F * alive;
        this.shard3.y += Mth.sin(age * 0.16F + Mth.PI * 1.5F) * 0.75F * alive;

        this.upperOrbit.yRot = -age * (orbitRate * 1.55F) * alive;
        this.upperOrbit.zRot = Mth.sin(age * 0.07F) * 0.20F * alive;
    }
}
