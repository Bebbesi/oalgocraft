package com.latexcraft.v3.mob.aqua.reef.client;

import com.latexcraft.v3.mob.aqua.reef.CrystalReefSeahorseEntity;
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
 * Sculpted MC 26.4 {@link EntityModel} for {@code latexcraft:v3_crystal_reef_seahorse}
 * (64x64 non-overlapping Box UV, 22 cubes across 16 articulated bones, zero Z-fighting, zero
 * per-frame allocations).
 *
 * <p>Features an upright faceted crystalline torso, glowing multi-blade dorsal crest, delicate
 * leafy dorsal/ventral/cheek fronds, S-curved neck, coronet-crowned tubular snout, fluttering
 * pectoral crystal fins, and a 4-segment curled prehensile seahorse tail with caudal leaf frond.
 */
public final class CrystalReefSeahorseModel extends EntityModel<CrystalReefSeahorseRenderState> {

    public static final ModelLayerLocation LAYER_LOCATION = new ModelLayerLocation(
            Identifier.fromNamespaceAndPath("latexcraft", CrystalReefSeahorseEntity.ENTITY_ID), "main");

    private final ModelPart body;
    private final ModelPart dorsalCrest;
    private final ModelPart leafFrondDorsal;
    private final ModelPart leafFrondBelly;
    private final ModelPart neck;
    private final ModelPart head;
    private final ModelPart cheekFrondRight;
    private final ModelPart cheekFrondLeft;
    private final ModelPart pectoralFinRight;
    private final ModelPart pectoralFinLeft;
    private final ModelPart tail1;
    private final ModelPart tail2;
    private final ModelPart tail3;
    private final ModelPart tail4;

    public CrystalReefSeahorseModel(ModelPart root) {
        super(root);
        this.body = root.getChild("body");
        this.dorsalCrest = this.body.getChild("dorsal_crest");
        this.leafFrondDorsal = this.body.getChild("leaf_frond_dorsal");
        this.leafFrondBelly = this.body.getChild("leaf_frond_belly");
        this.neck = this.body.getChild("neck");
        this.head = this.neck.getChild("head");
        this.cheekFrondRight = this.head.getChild("cheek_frond_right");
        this.cheekFrondLeft = this.head.getChild("cheek_frond_left");
        this.pectoralFinRight = this.body.getChild("pectoral_fin_right");
        this.pectoralFinLeft = this.body.getChild("pectoral_fin_left");
        this.tail1 = this.body.getChild("tail_1");
        this.tail2 = this.tail1.getChild("tail_2");
        this.tail3 = this.tail2.getChild("tail_3");
        this.tail4 = this.tail3.getChild("tail_4");
    }

    public static LayerDefinition createBodyLayer() {
        MeshDefinition mesh = new MeshDefinition();
        PartDefinition root = mesh.getRoot();

        // Upright crystalline seahorse torso + faceted ventral keel
        PartDefinition body = root.addOrReplaceChild(
                "body",
                CubeListBuilder.create()
                        .texOffs(0, 0).addBox(-2.0F, -4.0F, -2.0F, 4.0F, 8.0F, 4.0F, CubeDeformation.NONE)
                        .texOffs(16, 0).addBox(-1.0F, -3.0F, -3.1F, 2.0F, 6.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 14.5F, 0.0F));

        // Glowing 3-blade crystalline dorsal crest ridge
        body.addOrReplaceChild(
                "dorsal_crest",
                CubeListBuilder.create()
                        .texOffs(24, 0).addBox(-0.5F, -3.5F, 0.0F, 1.0F, 7.0F, 3.0F, CubeDeformation.NONE)
                        .texOffs(32, 0).addBox(-0.5F, -5.2F, 1.2F, 1.0F, 3.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(32, 5).addBox(-0.5F, 2.2F, 1.2F, 1.0F, 3.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -0.5F, 2.1F));

        // Ornate leafy dorsal & ventral crystal fronds
        body.addOrReplaceChild(
                "leaf_frond_dorsal",
                CubeListBuilder.create()
                        .texOffs(38, 0).addBox(-0.5F, -4.0F, 0.0F, 1.0F, 4.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, -3.6F, 2.2F, 0.36F, 0.0F, 0.0F));

        body.addOrReplaceChild(
                "leaf_frond_belly",
                CubeListBuilder.create()
                        .texOffs(48, 0).addBox(-0.5F, 0.0F, -3.0F, 1.0F, 3.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, 2.6F, -2.2F, -0.28F, 0.0F, 0.0F));

        // Graceful S-curved neck + crystalline nape fin
        PartDefinition neck = body.addOrReplaceChild(
                "neck",
                CubeListBuilder.create()
                        .texOffs(0, 12).addBox(-1.5F, -4.0F, -1.5F, 3.0F, 4.0F, 3.0F, CubeDeformation.NONE)
                        .texOffs(12, 12).addBox(-0.5F, -3.5F, 1.6F, 1.0F, 3.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, -4.1F, -0.3F, 0.20F, 0.0F, 0.0F));

        // Sculpted seahorse head, tubular trumpet snout, flared tip & crystal coronet crown
        PartDefinition head = neck.addOrReplaceChild(
                "head",
                CubeListBuilder.create()
                        .texOffs(18, 12).addBox(-2.0F, -4.0F, -2.5F, 4.0F, 4.0F, 4.0F, CubeDeformation.NONE)
                        .texOffs(34, 12).addBox(-1.0F, -2.3F, -6.6F, 2.0F, 2.0F, 4.0F, CubeDeformation.NONE)
                        .texOffs(46, 12).addBox(-1.0F, -2.4F, -7.7F, 2.0F, 2.0F, 1.0F, CubeDeformation.NONE)
                        .texOffs(52, 12).addBox(-1.5F, -6.1F, -1.5F, 3.0F, 2.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, -4.1F, -0.3F, -0.16F, 0.0F, 0.0F));

        // Delicate leafy cheek fronds
        head.addOrReplaceChild(
                "cheek_frond_right",
                CubeListBuilder.create()
                        .texOffs(0, 20).addBox(-3.0F, -1.5F, -0.5F, 3.0F, 3.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-2.1F, -1.8F, -0.6F, 0.0F, 0.42F, -0.10F));

        head.addOrReplaceChild(
                "cheek_frond_left",
                CubeListBuilder.create()
                        .texOffs(8, 20).addBox(0.0F, -1.5F, -0.5F, 3.0F, 3.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(2.1F, -1.8F, -0.6F, 0.0F, -0.42F, 0.10F));

        // Fluttering twin pectoral crystal-membrane fins
        body.addOrReplaceChild(
                "pectoral_fin_right",
                CubeListBuilder.create()
                        .texOffs(16, 20).addBox(-4.0F, -1.5F, -0.5F, 4.0F, 3.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-2.15F, -1.8F, 0.2F, 0.08F, 0.46F, -0.14F));

        body.addOrReplaceChild(
                "pectoral_fin_left",
                CubeListBuilder.create()
                        .texOffs(26, 20).addBox(0.0F, -1.5F, -0.5F, 4.0F, 3.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(2.15F, -1.8F, 0.2F, 0.08F, -0.46F, 0.14F));

        // 4-segment curled prehensile seahorse tail + leafy caudal frond
        PartDefinition tail1 = body.addOrReplaceChild(
                "tail_1",
                CubeListBuilder.create()
                        .texOffs(0, 26).addBox(-1.5F, 0.0F, -1.5F, 3.0F, 3.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, 4.1F, 0.4F, 0.24F, 0.0F, 0.0F));

        PartDefinition tail2 = tail1.addOrReplaceChild(
                "tail_2",
                CubeListBuilder.create()
                        .texOffs(12, 26).addBox(-1.0F, 0.0F, -1.0F, 2.0F, 3.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, 3.1F, 0.0F, 0.44F, 0.0F, 0.0F));

        PartDefinition tail3 = tail2.addOrReplaceChild(
                "tail_3",
                CubeListBuilder.create()
                        .texOffs(20, 26).addBox(-1.0F, 0.0F, -1.0F, 2.0F, 3.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, 3.1F, 0.0F, 0.60F, 0.0F, 0.0F));

        tail3.addOrReplaceChild(
                "tail_4",
                CubeListBuilder.create()
                        .texOffs(28, 26).addBox(-0.5F, 0.0F, -0.5F, 1.0F, 3.0F, 1.0F, CubeDeformation.NONE)
                        .texOffs(32, 26).addBox(-0.5F, 1.6F, 0.6F, 1.0F, 3.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, 3.1F, 0.0F, 0.76F, 0.0F, 0.0F));

        return LayerDefinition.create(mesh, 64, 64);
    }

    @Override
    public void setupAnim(CrystalReefSeahorseRenderState state) {
        super.setupAnim(state);
        this.resetPose();

        float age = Float.isFinite(state.ageInTicks) ? state.ageInTicks : 0.0F;
        float speed = Float.isFinite(state.swimSpeed) ? Math.clamp(state.swimSpeed, 0.0F, 2.0F) : 0.0F;
        float pitch = Float.isFinite(state.verticalPitch) ? Math.clamp(state.verticalPitch, -0.45F, 0.45F) : 0.0F;
        float glow = Float.isFinite(state.crestGlow) ? Math.clamp(state.crestGlow, 0.0F, 1.0F) : 0.25F;
        float headYaw = Float.isFinite(state.yRot) ? Math.clamp(state.yRot, -45.0F, 45.0F) * Mth.DEG_TO_RAD : 0.0F;
        float headPitch = Float.isFinite(state.xRot) ? Math.clamp(state.xRot, -32.0F, 32.0F) * Mth.DEG_TO_RAD : 0.0F;
        float deathFactor = (Float.isFinite(state.deathTime) && state.deathTime > 0.0F)
                ? Math.clamp(state.deathTime / 18.0F, 0.0F, 1.0F) : 0.0F;
        float alive = 1.0F - deathFactor;

        float liquidFactor = state.inLiquid ? 1.0F : 0.55F;
        float flutterRate = 0.42F + speed * 0.26F + glow * 0.14F;

        // Delicate upright seahorse buoyancy & gentle side sway
        this.body.y += Mth.sin(age * 0.18F) * 0.85F * liquidFactor * alive;
        this.body.xRot += (pitch * 0.35F + speed * 0.12F) * alive;
        this.body.zRot += Mth.sin(age * 0.13F) * 0.07F * alive;

        // Rapid hummingbird-like dorsal crest shimmer & leafy frond drift
        this.dorsalCrest.yRot += Mth.sin(age * (flutterRate * 1.45F)) * (0.24F + glow * 0.18F) * alive;
        this.leafFrondDorsal.xRot += Mth.sin(age * 0.22F) * 0.18F * alive;
        this.leafFrondDorsal.yRot += Mth.cos(age * 0.20F) * 0.16F * alive;
        this.leafFrondBelly.xRot += Mth.sin(age * 0.22F + 1.1F) * 0.16F * alive;
        this.leafFrondBelly.yRot += Mth.cos(age * 0.18F + 0.7F) * 0.14F * alive;

        // Neck & head tracking with dainty cheek frond flutter
        this.neck.xRot += Mth.sin(age * 0.18F - 0.5F) * 0.06F * alive;
        this.neck.yRot += headYaw * 0.35F * alive;
        this.head.xRot += headPitch * 0.65F * alive;
        this.head.yRot += headYaw * 0.65F * alive;

        float cheekWave = Mth.sin(age * (flutterRate * 0.85F)) * (0.18F + glow * 0.12F) * alive;
        this.cheekFrondRight.yRot += cheekWave;
        this.cheekFrondLeft.yRot -= cheekWave;

        // Mirror-symmetric fluttering pectoral crystal fins
        float finBeat = Mth.sin(age * flutterRate) * (0.38F + speed * 0.18F) * alive;
        float finSweep = Mth.cos(age * flutterRate) * 0.20F * alive;
        this.pectoralFinRight.zRot += finBeat;
        this.pectoralFinRight.yRot += finSweep;
        this.pectoralFinLeft.zRot -= finBeat;
        this.pectoralFinLeft.yRot -= finSweep;

        // Cascading 4-segment prehensile seahorse tail curl/uncurl
        float relax = -speed * 0.18F * alive;
        this.tail1.xRot += relax + Mth.sin(age * 0.20F) * 0.10F * alive;
        this.tail1.yRot += Mth.sin(age * 0.17F) * 0.10F * alive;
        this.tail2.xRot += relax * 0.85F + Mth.sin(age * 0.20F - 0.75F) * 0.14F * alive;
        this.tail2.yRot += Mth.sin(age * 0.17F - 0.75F) * 0.14F * alive;
        this.tail3.xRot += relax * 0.75F + Mth.sin(age * 0.20F - 1.50F) * 0.18F * alive;
        this.tail3.yRot += Mth.sin(age * 0.17F - 1.50F) * 0.18F * alive;
        this.tail4.xRot += relax * 0.65F + Mth.sin(age * 0.20F - 2.25F) * 0.22F * alive;
        this.tail4.yRot += Mth.sin(age * 0.17F - 2.25F) * 0.22F * alive;

        // Gentle side roll on death
        if (deathFactor > 0.001F) {
            float ease = deathFactor * deathFactor * (3.0F - 2.0F * deathFactor);
            this.body.zRot += Mth.HALF_PI * ease;
            this.body.y += 2.5F * ease;
        }
    }

    public ModelPart getPectoralFinRight() {
        return this.pectoralFinRight;
    }

    public ModelPart getPectoralFinLeft() {
        return this.pectoralFinLeft;
    }
}
