package com.latexcraft.v3.mob.aqua.ambient.client;

import com.latexcraft.v3.mob.aqua.ambient.OpalescentKoiShoalEntity;
import java.util.List;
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
 * MC 26.4 sculpted 4-segment articulated koi {@link EntityModel} for
 * {@code latexcraft:v3_opalescent_koi_shoal} (64x64 non-overlapping Box UV, zero per-frame allocs).
 *
 * <p>Features an opalescent pearl-crested head with twin undulating sensory barbels, flowing
 * translucent dorsal veil &amp; ventral keel, sweeping pectoral/pelvic ribbon fins, and a
 * multi-segment forked silk caudal tail driven by a travelling S-wave propulsion curve.
 */
public class OpalescentKoiShoalModel extends EntityModel<OpalescentKoiShoalRenderState> {

    public static final ModelLayerLocation LAYER_LOCATION = new ModelLayerLocation(
            Identifier.fromNamespaceAndPath("latexcraft", OpalescentKoiShoalEntity.ENTITY_ID), "main");

    private final ModelPart body;
    private final ModelPart barbelLeft;
    private final ModelPart barbelRight;
    private final ModelPart pectoralLeft;
    private final ModelPart pectoralRight;
    private final ModelPart midTail;
    private final ModelPart pelvicLeft;
    private final ModelPart pelvicRight;
    private final ModelPart tailPeduncle;
    private final ModelPart caudalFin;
    private final ModelPart caudalUpper;
    private final ModelPart caudalLower;
    private final ModelPart caudalRibbon;
    private final List<ModelPart> articulated;

    public OpalescentKoiShoalModel(ModelPart root) {
        super(root);
        this.body = root.getChild("body");
        this.barbelLeft = this.body.getChild("barbel_left");
        this.barbelRight = this.body.getChild("barbel_right");
        this.pectoralLeft = this.body.getChild("pectoral_left");
        this.pectoralRight = this.body.getChild("pectoral_right");
        this.midTail = this.body.getChild("mid_tail");
        this.pelvicLeft = this.midTail.getChild("pelvic_left");
        this.pelvicRight = this.midTail.getChild("pelvic_right");
        this.tailPeduncle = this.midTail.getChild("tail_peduncle");
        this.caudalFin = this.tailPeduncle.getChild("caudal_fin");
        this.caudalUpper = this.caudalFin.getChild("caudal_upper");
        this.caudalLower = this.caudalFin.getChild("caudal_lower");
        this.caudalRibbon = this.caudalFin.getChild("caudal_ribbon");
        this.articulated = List.of(
                this.body,
                this.barbelLeft,
                this.barbelRight,
                this.pectoralLeft,
                this.pectoralRight,
                this.midTail,
                this.pelvicLeft,
                this.pelvicRight,
                this.tailPeduncle,
                this.caudalFin,
                this.caudalUpper,
                this.caudalLower,
                this.caudalRibbon
        );
    }

    public static LayerDefinition createBodyLayer() {
        MeshDefinition mesh = new MeshDefinition();
        PartDefinition root = mesh.getRoot();

        // Segment 1: Sculpted head, pearl crown crest, sleek koi torso, flowing dorsal veil & keel
        PartDefinition body = root.addOrReplaceChild(
                "body",
                CubeListBuilder.create()
                        .texOffs(0, 0).addBox(-1.5F, -1.5F, -3.5F, 3.0F, 3.0F, 4.0F, CubeDeformation.NONE)
                        .texOffs(16, 0).addBox(-1.0F, -2.0F, -3.0F, 2.0F, 1.0F, 3.0F, CubeDeformation.NONE)
                        .texOffs(0, 8).addBox(-2.0F, -2.0F, 0.5F, 4.0F, 4.0F, 5.0F, CubeDeformation.NONE)
                        .texOffs(20, 8).addBox(-0.5F, -5.0F, 0.5F, 1.0F, 3.0F, 6.0F, CubeDeformation.NONE)
                        .texOffs(36, 8).addBox(-1.0F, 2.0F, 1.0F, 2.0F, 1.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 20.8F, -2.0F));

        body.addOrReplaceChild(
                "barbel_left",
                CubeListBuilder.create()
                        .texOffs(28, 0).addBox(-0.5F, -0.5F, -3.0F, 1.0F, 1.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(1.3F, 0.9F, -3.1F, 0.22F, -0.38F, 0.0F));

        body.addOrReplaceChild(
                "barbel_right",
                CubeListBuilder.create()
                        .texOffs(38, 0).addBox(-0.5F, -0.5F, -3.0F, 1.0F, 1.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-1.3F, 0.9F, -3.1F, 0.22F, 0.38F, 0.0F));

        body.addOrReplaceChild(
                "pectoral_left",
                CubeListBuilder.create()
                        .texOffs(0, 19).addBox(0.0F, -0.5F, 0.0F, 4.0F, 1.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(2.0F, 1.0F, 0.8F, 0.0F, -0.25F, 0.28F));

        body.addOrReplaceChild(
                "pectoral_right",
                CubeListBuilder.create()
                        .texOffs(16, 19).addBox(-4.0F, -0.5F, 0.0F, 4.0F, 1.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-2.0F, 1.0F, 0.8F, 0.0F, 0.25F, -0.28F));

        // Segment 2: Tapered mid-tail with trailing dorsal fin and delicate pelvic ribbons
        PartDefinition midTail = body.addOrReplaceChild(
                "mid_tail",
                CubeListBuilder.create()
                        .texOffs(0, 25).addBox(-1.5F, -1.5F, 0.0F, 3.0F, 3.0F, 4.0F, CubeDeformation.NONE)
                        .texOffs(16, 25).addBox(-0.5F, -3.5F, 0.5F, 1.0F, 2.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.0F, 5.5F));

        midTail.addOrReplaceChild(
                "pelvic_left",
                CubeListBuilder.create()
                        .texOffs(26, 25).addBox(0.0F, -0.5F, 0.0F, 2.0F, 1.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(1.5F, 1.2F, 0.8F, 0.0F, -0.22F, 0.42F));

        midTail.addOrReplaceChild(
                "pelvic_right",
                CubeListBuilder.create()
                        .texOffs(36, 25).addBox(-2.0F, -0.5F, 0.0F, 2.0F, 1.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-1.5F, 1.2F, 0.8F, 0.0F, 0.22F, -0.42F));

        // Segment 3: Tail peduncle + Segment 4: Forked opalescent veil caudal fin
        PartDefinition tailPeduncle = midTail.addOrReplaceChild(
                "tail_peduncle",
                CubeListBuilder.create()
                        .texOffs(0, 34).addBox(-1.0F, -1.0F, 0.0F, 2.0F, 2.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.0F, 4.0F));

        PartDefinition caudalFin = tailPeduncle.addOrReplaceChild(
                "caudal_fin",
                CubeListBuilder.create(),
                PartPose.offset(0.0F, 0.0F, 3.0F));

        caudalFin.addOrReplaceChild(
                "caudal_upper",
                CubeListBuilder.create()
                        .texOffs(12, 34).addBox(-0.5F, -3.0F, 0.0F, 1.0F, 3.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, -0.2F, 0.0F, 0.28F, 0.0F, 0.0F));

        caudalFin.addOrReplaceChild(
                "caudal_lower",
                CubeListBuilder.create()
                        .texOffs(26, 34).addBox(-0.5F, 0.0F, 0.0F, 1.0F, 3.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, 0.2F, 0.0F, -0.28F, 0.0F, 0.0F));

        caudalFin.addOrReplaceChild(
                "caudal_ribbon",
                CubeListBuilder.create()
                        .texOffs(40, 34).addBox(-0.5F, -1.0F, 0.5F, 1.0F, 2.0F, 4.0F, CubeDeformation.NONE),
                PartPose.ZERO);

        return LayerDefinition.create(mesh, 64, 64);
    }

    public List<ModelPart> articulatedParts() {
        return this.articulated;
    }

    @Override
    public void setupAnim(OpalescentKoiShoalRenderState state) {
        super.setupAnim(state);
        this.resetPose();

        float age = Float.isFinite(state.ageInTicks) ? state.ageInTicks : 0.0F;
        float speed = Float.isFinite(state.swimSpeed) ? Math.clamp(state.swimSpeed, 0.0F, 2.0F) : 0.0F;
        float pitch = Float.isFinite(state.verticalPitch) ? Math.clamp(state.verticalPitch, -0.55F, 0.55F) : 0.0F;
        float bank = Float.isFinite(state.bankRoll) ? Math.clamp(state.bankRoll, -0.55F, 0.55F) : 0.0F;
        float deathFactor = Float.isFinite(state.deathTime) && state.deathTime > 0.0F
                ? Math.clamp(state.deathTime / 18.0F, 0.0F, 1.0F)
                : 0.0F;
        float alive = 1.0F - deathFactor;

        boolean inLiquid = state.inLiquid;
        float surgeBoost = state.shoalSurging ? 0.18F : 0.0F;
        float waveRate = inLiquid ? (0.30F + speed * 0.22F + surgeBoost) : 0.74F;
        float phase = age * waveRate;
        float amp = (inLiquid ? (0.16F + speed * 0.14F + surgeBoost * 0.45F) : 0.42F) * alive;

        // 4-segment travelling S-wave propulsion with graceful lagoon banking
        this.body.y += Mth.sin(age * 0.15F) * 0.30F * alive;
        this.body.xRot += pitch * alive;
        this.body.yRot += Mth.sin(phase) * amp * 0.36F;
        this.body.zRot += (inLiquid ? bank : (Mth.HALF_PI * 0.85F + Mth.sin(phase) * 0.24F)) * alive;

        this.midTail.yRot += Mth.sin(phase - 0.85F) * amp * 0.96F;
        this.tailPeduncle.yRot += Mth.sin(phase - 1.70F) * amp * 1.28F;
        this.caudalFin.yRot += Mth.sin(phase - 2.45F) * amp * 1.48F;
        this.caudalRibbon.yRot += Mth.sin(phase - 2.95F) * amp * 0.35F;

        // Mirror-symmetric silk pectoral & pelvic fin feathering
        float finWave = Mth.sin(age * 0.28F) * (0.20F + speed * 0.08F) * alive;
        float finYaw = Mth.cos(age * 0.22F) * 0.12F * alive;
        this.pectoralLeft.zRot += finWave;
        this.pectoralRight.zRot -= finWave;
        this.pectoralLeft.yRot += finYaw;
        this.pectoralRight.yRot -= finYaw;
        this.pelvicLeft.zRot += finWave * 0.72F;
        this.pelvicRight.zRot -= finWave * 0.72F;

        // Gentle trailing sensory whiskers
        float barbelWave = Mth.sin(age * 0.21F) * 0.15F * alive;
        this.barbelLeft.yRot += barbelWave;
        this.barbelRight.yRot -= barbelWave;

        if (deathFactor > 0.001F) {
            this.body.zRot += Mth.PI * deathFactor;
        }
    }
}
