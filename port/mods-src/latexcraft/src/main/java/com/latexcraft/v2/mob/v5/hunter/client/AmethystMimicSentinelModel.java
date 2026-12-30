package com.latexcraft.v2.mob.v5.hunter.client;

import net.minecraft.client.model.EntityModel;
import net.minecraft.client.model.geom.ModelLayerLocation;
import net.minecraft.client.model.geom.ModelPart;
import net.minecraft.client.model.geom.PartPose;
import net.minecraft.client.model.geom.builders.CubeListBuilder;
import net.minecraft.client.model.geom.builders.LayerDefinition;
import net.minecraft.client.model.geom.builders.MeshDefinition;
import net.minecraft.client.model.geom.builders.PartDefinition;
import net.minecraft.resources.Identifier;
import net.minecraft.util.Mth;

/**
 * Articulated MC 26.4 floating tetrahedral crystal construct model for
 * {@code latexcraft:amethyst_mimic_sentinel} with 4 orbiting amethyst prism shards, zero
 * Z-fighting, non-overlapping 64x64 Box-UVs, and zero per-frame allocations in {@link #setupAnim}.
 */
public class AmethystMimicSentinelModel extends EntityModel<AmethystMimicSentinelRenderState> {

    public static final int SHARD_COUNT = 4;

    public static final ModelLayerLocation LAYER_LOCATION = new ModelLayerLocation(
            Identifier.fromNamespaceAndPath("latexcraft", "amethyst_mimic_sentinel"),
            "main");

    public static final Identifier TEXTURE_LOCATION =
            Identifier.fromNamespaceAndPath("latexcraft", "textures/entity/v5/amethyst_mimic_sentinel.png");

    public static final Identifier EMISSIVE_TEXTURE_LOCATION =
            Identifier.fromNamespaceAndPath("latexcraft", "textures/entity/v5/amethyst_mimic_sentinel_emissive.png");

    private static final float BASE_ORBIT_RADIUS = 9.5F;
    private static final int[] SHARD_UV_X = {0, 12, 24, 36};
    private static final float[] SHARD_DIR_X = {1.0F, 0.0F, -1.0F, 0.0F};
    private static final float[] SHARD_DIR_Z = {0.0F, 1.0F, 0.0F, -1.0F};

    private final ModelPart rootPart;
    private final ModelPart coreHub;
    private final ModelPart chevronLeft;
    private final ModelPart chevronRight;
    private final ModelPart orbitHub;
    private final ModelPart[] shards = new ModelPart[SHARD_COUNT];

    public AmethystMimicSentinelModel(ModelPart root) {
        super(root);
        this.rootPart = root.getChild("root");
        this.coreHub = this.rootPart.getChild("core_hub");
        this.chevronLeft = this.coreHub.getChild("chevron_left");
        this.chevronRight = this.coreHub.getChild("chevron_right");
        this.orbitHub = this.rootPart.getChild("orbit_hub");
        for (int i = 0; i < SHARD_COUNT; i++) {
            this.shards[i] = this.orbitHub.getChild("shard_" + i);
        }
    }

    public static LayerDefinition createBodyLayer() {
        MeshDefinition mesh = new MeshDefinition();
        PartDefinition partRoot = mesh.getRoot();

        PartDefinition root = partRoot.addOrReplaceChild(
                "root",
                CubeListBuilder.create(),
                PartPose.offset(0.0F, 24.0F, 0.0F));

        // Stepped crystalline bipyramid core (5 strictly stacked non-overlapping tiers!)
        PartDefinition core = root.addOrReplaceChild(
                "core_hub",
                CubeListBuilder.create()
                        .texOffs(0, 0).addBox(-4.0F, -3.0F, -4.0F, 8.0F, 6.0F, 8.0F)
                        .texOffs(32, 0).addBox(-2.5F, -7.0F, -2.5F, 5.0F, 4.0F, 5.0F)
                        .texOffs(52, 0).addBox(-1.0F, -10.0F, -1.0F, 2.0F, 3.0F, 2.0F)
                        .texOffs(32, 9).addBox(-2.5F, 3.0F, -2.5F, 5.0F, 4.0F, 5.0F)
                        .texOffs(52, 5).addBox(-1.0F, 7.0F, -1.0F, 2.0F, 3.0F, 2.0F),
                PartPose.offset(0.0F, -13.0F, 0.0F));

        // Flanking obsidian-amethyst shield chevrons with 0.5px gap outside core_mid (zero Z-fighting)
        core.addOrReplaceChild(
                "chevron_left",
                CubeListBuilder.create()
                        .texOffs(0, 30).addBox(-2.0F, -2.0F, -2.0F, 2.0F, 4.0F, 4.0F),
                PartPose.offset(-4.5F, 0.0F, 0.0F));

        core.addOrReplaceChild(
                "chevron_right",
                CubeListBuilder.create()
                        .texOffs(12, 30).addBox(0.0F, -2.0F, -2.0F, 2.0F, 4.0F, 4.0F),
                PartPose.offset(4.5F, 0.0F, 0.0F));

        // Orbiting ring hub carrying 4 sharp amethyst prism shards
        PartDefinition orbit = root.addOrReplaceChild(
                "orbit_hub",
                CubeListBuilder.create(),
                PartPose.offset(0.0F, -13.0F, 0.0F));

        for (int i = 0; i < SHARD_COUNT; i++) {
            float sx = SHARD_DIR_X[i] * BASE_ORBIT_RADIUS;
            float sz = SHARD_DIR_Z[i] * BASE_ORBIT_RADIUS;
            orbit.addOrReplaceChild(
                    "shard_" + i,
                    CubeListBuilder.create()
                            .texOffs(SHARD_UV_X[i], 18).addBox(-1.5F, -3.5F, -1.5F, 3.0F, 7.0F, 3.0F),
                    PartPose.offset(sx, 0.0F, sz));
        }

        return LayerDefinition.create(mesh, 64, 64);
    }

    @Override
    public void setupAnim(AmethystMimicSentinelRenderState state) {
        this.resetPose();

        float age = Float.isFinite(state.ageInTicks) ? state.ageInTicks : 0.0F;
        float yRotDeg = Float.isFinite(state.yRot) ? Math.clamp(state.yRot, -65.0F, 65.0F) : 0.0F;
        float xRotDeg = Float.isFinite(state.xRot) ? Math.clamp(state.xRot, -40.0F, 40.0F) : 0.0F;
        float charge = Math.clamp(Float.isFinite(state.pulseChargeProgress) ? state.pulseChargeProgress : 0.0F, 0.0F, 1.0F);
        float flash = Math.clamp(Float.isFinite(state.pulseFlashProgress) ? state.pulseFlashProgress : 0.0F, 0.0F, 1.0F);
        float death = Float.isFinite(state.deathTime) ? Math.max(0.0F, state.deathTime) : 0.0F;

        float t = age * 0.12F;
        float hover = Mth.sin(t) * 1.45F;

        // Floating octahedral core tracking + subtle harmonic vibration during pulse charge
        float tremor = (charge > 0.05F) ? Mth.sin(age * 1.8F) * 0.08F * charge : 0.0F;
        this.coreHub.y += hover - charge * 1.1F;
        this.coreHub.yRot += yRotDeg * Mth.DEG_TO_RAD * 0.75F;
        this.coreHub.xRot += xRotDeg * Mth.DEG_TO_RAD * 0.55F + Mth.cos(t * 0.7F) * 0.07F;
        this.coreHub.zRot += Mth.sin(t * 0.6F) * 0.07F + tremor;

        float coreScale = 1.0F + 0.08F * charge + 0.14F * flash;
        this.coreHub.xScale = coreScale;
        this.coreHub.yScale = coreScale;
        this.coreHub.zScale = coreScale;

        // Flanking chevrons flare outward during arcane pulse flash
        float chevSpread = -charge * 0.85F + flash * 1.9F;
        this.chevronLeft.x -= chevSpread;
        this.chevronRight.x += chevSpread;

        // 4 Orbiting Amethyst Prism Shards: accelerate spin and contract inward during charge,
        // blast wide outward on arcane pulse discharge!
        float orbitSpeed = 0.085F + 0.24F * charge + 0.15F * flash;
        this.orbitHub.y += hover * 0.75F;
        this.orbitHub.yRot += age * orbitSpeed;
        this.orbitHub.xRot += Mth.sin(t * 0.55F) * 0.16F;

        float radius = BASE_ORBIT_RADIUS - charge * 3.4F + flash * 3.8F;
        for (int i = 0; i < SHARD_COUNT; i++) {
            float phi = i * Mth.HALF_PI;
            ModelPart sh = this.shards[i];
            sh.x = SHARD_DIR_X[i] * radius;
            sh.z = SHARD_DIR_Z[i] * radius;
            sh.y = Mth.sin(t * 1.4F + phi) * 1.6F;
            sh.yRot = age * 0.11F + phi;
            sh.xRot = Mth.cos(t * 1.1F + phi) * 0.24F + charge * 0.45F;
            sh.zRot = Mth.sin(t * 1.1F + phi) * 0.24F;
        }

        // Death shatter drop
        if (death > 0.0F) {
            float d = Math.clamp(death / 20.0F, 0.0F, 1.0F);
            this.coreHub.y += d * 10.0F;
            this.coreHub.xRot += d * 0.85F;
            this.orbitHub.y += d * 11.0F;
            for (int i = 0; i < SHARD_COUNT; i++) {
                this.shards[i].x += SHARD_DIR_X[i] * d * 5.0F;
                this.shards[i].z += SHARD_DIR_Z[i] * d * 5.0F;
                this.shards[i].xRot += d * 1.2F;
            }
        }
    }

    public ModelPart getCoreHub() {
        return this.coreHub;
    }

    public ModelPart getOrbitHub() {
        return this.orbitHub;
    }

    public ModelPart getShard(int index) {
        return this.shards[index];
    }
}
